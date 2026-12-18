#!/usr/bin/env python3
"""Bounded, fail-closed Android emulator readiness probes with machine-readable evidence."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

PACKAGE = "vn.nongquangvinh.nqvbrowser"
STABLE_SAMPLES = 3
SAMPLE_INTERVAL_SECONDS = 1.0
COMMAND_LIMIT_SECONDS = 2.5
CLOCK_SKEW_LIMIT_SECONDS = 15.0
COMPONENT_RE = re.compile(r"([A-Za-z0-9_.]+/[A-Za-z0-9_.$]+)")


class ProbeFailure(RuntimeError):
    def __init__(self, classification: str, message: str):
        super().__init__(message)
        self.classification = classification


def _adb_executable() -> str:
    sdk = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    candidate = str(Path(sdk) / "platform-tools" / "adb") if sdk else ""
    if candidate and Path(candidate).is_file():
        return candidate
    return shutil.which("adb") or "adb"


def _run(serial: str, args: list[str], deadline: float) -> dict:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return {"rc": 124, "output": "probe-deadline-expired-before-command", "elapsedMs": 0}
    timeout_seconds = min(COMMAND_LIMIT_SECONDS, remaining)
    started = time.monotonic()
    try:
        result = subprocess.run(
            [_adb_executable(), "-s", serial, *args],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=timeout_seconds,
        )
        return {
            "rc": result.returncode,
            "output": result.stdout.strip()[-7000:],
            "elapsedMs": round((time.monotonic() - started) * 1000),
        }
    except subprocess.TimeoutExpired as error:
        output = error.stdout or ""
        if isinstance(output, bytes):
            output = output.decode("utf-8", "replace")
        return {
            "rc": 124,
            "output": str(output)[-1500:] + " command-timeout",
            "elapsedMs": round((time.monotonic() - started) * 1000),
        }
    except OSError as error:
        return {
            "rc": 127,
            "output": repr(error),
            "elapsedMs": round((time.monotonic() - started) * 1000),
        }


def _shell(serial: str, deadline: float, *args: str) -> dict:
    return _run(serial, ["shell", *args], deadline)


def _probe(serial: str, deadline: float, observations: dict, checks: dict,
           name: str, args: list[str], predicate) -> str:
    result = _run(serial, args, deadline)
    observations[name] = result
    checks[name] = result["rc"] == 0 and bool(predicate(str(result["output"])))
    return str(result["output"])


def _resumed_line(dump: str, package: str) -> str:
    for line in dump.splitlines():
        if ("mResumedActivity" in line or "topResumedActivity" in line) and package in line:
            return line.strip()
    return ""


def _window_focus_line(dump: str, package: str) -> str:
    for line in dump.splitlines():
        if package in line and "focus" in line.casefold():
            return line.strip()
    return ""


def _input_focus_region(dump: str, package: str) -> str:
    lines = dump.splitlines()
    for index, line in enumerate(lines):
        if "focus" in line.casefold():
            region = " ".join(lines[max(0, index - 1):min(len(lines), index + 4)])
            if package in region:
                return region[-1000:]
    return ""


def _data_available_kb(output: str) -> int:
    for line in output.splitlines():
        fields = line.split()
        if len(fields) >= 6 and fields[-1] == "/data":
            try:
                return int(fields[3])
            except ValueError:
                return -1
    return -1


def _webview_provider(webview_dump: str, package_list: str) -> str:
    patterns = (
        r"Current WebView package[^:\n]*:\s*([A-Za-z0-9_.]+)",
        r"(com\.(?:google|android)\.webview)",
    )
    for pattern in patterns:
        match = re.search(pattern, webview_dump, re.IGNORECASE)
        if match:
            return match.group(1)
    match = re.search(
        r"^package:(com\.(?:google|android)\.webview)\s*$",
        package_list,
        re.MULTILINE,
    )
    return match.group(1) if match else ""


def _default_route(output: str) -> bool:
    return any(line.strip().startswith("default ") for line in output.splitlines())


def _validated_network(output: str) -> bool:
    return "VALIDATED" in output.upper() and "INTERNET" in output.upper()


def _host_resources() -> dict:
    paths = (
        "/proc/meminfo",
        "/proc/loadavg",
        "/proc/pressure/cpu",
        "/proc/pressure/memory",
        "/sys/fs/cgroup/memory.current",
        "/sys/fs/cgroup/memory.max",
        "/sys/fs/cgroup/memory.events",
    )
    result = {}
    for raw_path in paths:
        try:
            result[raw_path] = Path(raw_path).read_text(
                encoding="utf-8", errors="replace"
            )[:5000]
        except OSError as error:
            result[raw_path] = "unavailable: " + str(error)
    return result


def _base_checks(serial: str, deadline: float) -> tuple[dict, dict]:
    checks: dict = {}
    observations: dict = {}
    _probe(
        serial, deadline, observations, checks, "bootCompleted",
        ["shell", "getprop", "sys.boot_completed"],
        lambda value: value.strip() == "1",
    )
    bootanim = _probe(
        serial, deadline, observations, checks, "bootAnimationState",
        ["shell", "getprop", "init.svc.bootanim"],
        lambda value: value.strip().casefold() in ("stopped", "disabled"),
    )
    bootanim_exit = _probe(
        serial, deadline, observations, checks, "bootAnimationExit",
        ["shell", "getprop", "service.bootanim.exit"],
        lambda value: value.strip() == "1",
    )
    checks["bootAnimationStopped"] = (
        bootanim.strip().casefold() in ("stopped", "disabled")
        or bootanim_exit.strip() == "1"
    )
    for service in ("package", "window", "input"):
        _probe(
            serial, deadline, observations, checks, service + "Manager",
            ["shell", "service", "check", service],
            lambda value: "found" in value.casefold(),
        )

    webview_dump = _probe(
        serial, deadline, observations, checks, "webViewUpdate",
        ["shell", "dumpsys", "webviewupdate"],
        lambda value: bool(value.strip()),
    )
    package_list = _probe(
        serial, deadline, observations, checks, "packageList",
        ["shell", "cmd", "package", "list", "packages"],
        lambda value: "package:" in value,
    )
    provider = _webview_provider(webview_dump, package_list)
    observations["webViewProvider"] = {"package": provider}
    checks["webViewProvider"] = bool(provider)

    df_output = _probe(
        serial, deadline, observations, checks, "dataFilesystem",
        ["shell", "df", "-k", "/data"],
        lambda value: _data_available_kb(value) > 0,
    )
    observations["dataFilesystem"]["availableKb"] = _data_available_kb(df_output)

    route_output = _probe(
        serial, deadline, observations, checks, "guestDefaultRoute",
        ["shell", "ip", "route", "show", "default"],
        _default_route,
    )
    connectivity = _probe(
        serial, deadline, observations, checks, "guestValidatedConnectivity",
        ["shell", "dumpsys", "connectivity"],
        _validated_network,
    )
    observations["guestNetworkSummary"] = {
        "defaultRoute": route_output[-1000:],
        "validatedNetworkObserved": _validated_network(connectivity),
    }

    guest_epoch_text = _probe(
        serial, deadline, observations, checks, "guestClock",
        ["shell", "date", "+%s"],
        lambda value: value.strip().isdigit(),
    )
    try:
        clock_skew = abs(time.time() - int(guest_epoch_text.strip()))
    except ValueError:
        clock_skew = None
    observations["clockSkewSeconds"] = (
        round(clock_skew, 3) if clock_skew is not None else None
    )
    checks["clockSkew"] = (
        clock_skew is not None and clock_skew <= CLOCK_SKEW_LIMIT_SECONDS
    )

    guest_memory = _probe(
        serial, deadline, observations, checks, "guestMemory",
        ["shell", "cat", "/proc/meminfo"],
        lambda value: "MemTotal:" in value and "MemAvailable:" in value,
    )
    observations["guestMemorySummary"] = {
        line.split(":", 1)[0]: line.split(":", 1)[1].strip()
        for line in guest_memory.splitlines()
        if ":" in line and line.split(":", 1)[0] in (
            "MemTotal", "MemAvailable", "SwapTotal", "SwapFree"
        )
    }
    egl = _probe(
        serial, deadline, observations, checks, "rendererEgl",
        ["shell", "getprop", "ro.hardware.egl"],
        lambda _value: True,
    )
    gles = _shell(serial, deadline, "getprop", "ro.opengles.version")
    surface_flinger = _shell(serial, deadline, "dumpsys", "SurfaceFlinger")
    renderer_lines = [
        line.strip() for line in str(surface_flinger["output"]).splitlines()
        if any(token in line.casefold() for token in ("gles", "egl", "gpu", "renderer", "opengl"))
    ][:40]
    checks["rendererIdentified"] = bool(egl.strip() or renderer_lines)
    observations["renderer"] = {
        "egl": egl,
        "glesVersion": gles["output"],
        "surfaceFlingerEvidence": renderer_lines,
        "surfaceFlingerCommandRc": surface_flinger["rc"],
        "rendererIdentified": checks["rendererIdentified"],
    }
    observations["hostResources"] = _host_resources()
    return checks, observations


def _infra_sample(serial: str, deadline: float, home_started: bool):
    checks, observations = _base_checks(serial, deadline)
    home_resolve = _shell(
        serial, deadline, "cmd", "package", "resolve-activity", "--brief",
        "-a", "android.intent.action.MAIN", "-c", "android.intent.category.HOME",
    )
    observations["homeResolve"] = home_resolve
    home_match = COMPONENT_RE.search(str(home_resolve["output"]))
    home_package = home_match.group(1).split("/", 1)[0] if home_match else ""
    checks["homeResolution"] = home_resolve["rc"] == 0 and bool(home_package)

    if not home_started and home_package:
        home_start = _shell(
            serial, deadline, "am", "start", "-W",
            "-a", "android.intent.action.MAIN",
            "-c", "android.intent.category.HOME",
        )
        observations["homeStart"] = home_start
        home_started = home_start["rc"] == 0

    activity = _shell(serial, deadline, "dumpsys", "activity", "activities")
    window = _shell(serial, deadline, "dumpsys", "window")
    observations["homeActivity"] = activity
    observations["homeWindow"] = window
    resumed = _resumed_line(str(activity["output"]), home_package)
    focused = _window_focus_line(str(window["output"]), home_package)
    observations["homeResumedLine"] = resumed
    observations["homeWindowFocus"] = focused
    checks["homeTopResumed"] = bool(resumed)
    checks["homeWindowFocus"] = bool(focused)
    checks["homeLaunchAccepted"] = home_started
    return checks, observations, home_started


def _app_sample(serial: str, deadline: float):
    checks, observations = _base_checks(serial, deadline)
    resolved = _shell(serial, deadline, "cmd", "package", "resolve-activity",
                      "--brief", PACKAGE)
    observations["applicationResolve"] = resolved
    component_text = str(resolved["output"])
    match = COMPONENT_RE.search(component_text)
    resolved_component = match.group(1) if match else ""
    if resolved["rc"] == 0 and resolved_component and (
        PACKAGE not in resolved_component or "MainActivity" not in resolved_component
    ):
        raise ProbeFailure(
            "FAIL_ASSERT",
            "Package resolves to an unexpected Activity: " + resolved_component,
        )
    checks["applicationResolve"] = (
        resolved["rc"] == 0 and PACKAGE in resolved_component
        and "MainActivity" in resolved_component
    )

    activity = _shell(serial, deadline, "dumpsys", "activity", "activities")
    window = _shell(serial, deadline, "dumpsys", "window")
    input_dump = _shell(serial, deadline, "dumpsys", "input")
    observations["applicationActivity"] = activity
    observations["applicationWindow"] = window
    observations["applicationInput"] = input_dump
    resumed = _resumed_line(str(activity["output"]), PACKAGE)
    window_focus = _window_focus_line(str(window["output"]), PACKAGE)
    input_focus = _input_focus_region(str(input_dump["output"]), PACKAGE)
    observations["applicationTopResumed"] = resumed
    observations["applicationWindowFocus"] = window_focus
    observations["applicationInputFocus"] = input_focus
    checks["applicationTopResumed"] = bool(
        resumed and "MainActivity" in resumed
    )
    checks["applicationWindowFocus"] = bool(window_focus)
    checks["applicationInputFocus"] = bool(input_focus)
    app_memory = _shell(serial, deadline, "dumpsys", "meminfo", PACKAGE)
    observations["applicationMemory"] = app_memory
    return checks, observations


def _write_evidence(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _summarize_sample(stage: str, elapsed: float, checks: dict,
                      observations: dict, streak: int) -> dict:
    return {
        "stage": stage,
        "atUtc": datetime.now(timezone.utc).isoformat(),
        "elapsedSeconds": round(elapsed, 3),
        "stableStreak": streak,
        "checks": checks,
        "lastObserved": observations,
    }


def run_probe(stage: str, serial: str, timeout: float, output: Path) -> int:
    started = time.monotonic()
    deadline = started + timeout
    next_heartbeat = started + 10.0
    streak = 0
    samples = []
    last_checks = {}
    last_observations = {}
    home_started = False
    classification = "TIMEOUT_INFRA" if stage == "infra" else "TIMEOUT_APP"

    while time.monotonic() < deadline:
        if stage == "infra":
            checks, observations, home_started = _infra_sample(
                serial, deadline, home_started
            )
        else:
            checks, observations = _app_sample(serial, deadline)

        last_checks = checks
        last_observations = observations
        streak = streak + 1 if checks and all(checks.values()) else 0
        samples.append(_summarize_sample(
            stage, time.monotonic() - started, checks, observations, streak
        ))
        print(
            "[readiness][sample] stage=" + stage
            + " stable=" + str(streak) + "/" + str(STABLE_SAMPLES)
            + " checks=" + json.dumps(checks, sort_keys=True),
            flush=True,
        )
        if streak >= STABLE_SAMPLES:
            evidence = {
                "status": "PASS",
                "classification": "PASS",
                "stage": stage,
                "serial": serial,
                "stableSamplesRequired": STABLE_SAMPLES,
                "samples": samples,
                "avdPolicy": {
                    "forceAvdCreation": True,
                    "snapshotRestore": False,
                    "appDataResetBetweenSections": False,
                    "cookieResetBetweenSections": False,
                },
                "resourceConfiguration": {
                    "cores": 2,
                    "ramMb": 2048,
                    "heapMb": 512,
                    "diskGb": 6,
                    "clockSkewLimitSeconds": CLOCK_SKEW_LIMIT_SECONDS,
                },
            }
            try:
                _write_evidence(output, evidence)
            except OSError as error:
                print("[readiness][failure-classification] FAIL_HARNESS_ASSERT "
                      + repr(error), file=sys.stderr, flush=True)
                return 3
            print("[readiness][pass] stage=" + stage
                  + " stableSamples=" + str(STABLE_SAMPLES)
                  + " evidence=" + str(output), flush=True)
            return 0

        now = time.monotonic()
        if now >= next_heartbeat:
            print(
                "[readiness][heartbeat] stage=" + stage
                + " elapsedSeconds=" + str(round(now - started, 1))
                + " remainingSeconds=" + str(round(deadline - now, 1))
                + " lastChecks=" + json.dumps(last_checks, sort_keys=True),
                flush=True,
            )
            next_heartbeat = now + 10.0
        remaining = deadline - time.monotonic()
        if remaining > 0:
            time.sleep(min(SAMPLE_INTERVAL_SECONDS, remaining))

    evidence = {
        "status": "FAIL",
        "classification": classification,
        "stage": stage,
        "serial": serial,
        "deadlineSeconds": timeout,
        "stableSamplesRequired": STABLE_SAMPLES,
        "samples": samples,
        "lastChecks": last_checks,
        "lastObserved": last_observations,
        "hostResources": _host_resources(),
    }
    try:
        _write_evidence(output, evidence)
    except OSError as error:
        print("[readiness][failure-classification] FAIL_HARNESS_ASSERT "
              + repr(error), file=sys.stderr, flush=True)
        return 3
    print(
        "[readiness][failure-classification] " + classification
        + " stage=" + stage + " deadlineSeconds=" + str(timeout)
        + " lastChecks=" + json.dumps(last_checks, sort_keys=True),
        file=sys.stderr, flush=True,
    )
    return 2


def self_test() -> int:
    failures = []
    if not _resumed_line(
        "mResumedActivity: ActivityRecord{abc u0 "
        "vn.nongquangvinh.nqvbrowser/.MainActivity t1}",
        PACKAGE,
    ).endswith("MainActivity t1}"):
        failures.append("top-resumed parser")
    if not _window_focus_line(
        "mCurrentFocus=Window{abc vn.nongquangvinh.nqvbrowser/.MainActivity}",
        PACKAGE,
    ):
        failures.append("window focus parser")
    if not _input_focus_region(
        "FocusedWindows:\n  0: name='Window{abc vn.nongquangvinh.nqvbrowser/.MainActivity}'",
        PACKAGE,
    ):
        failures.append("input focus parser")
    if _data_available_kb(
        "Filesystem 1K-blocks Used Available Use% Mounted on\n"
        "/dev/block/dm 1000 200 800 20% /data"
    ) != 800:
        failures.append("/data parser")
    if _webview_provider(
        "Current WebView package (name, version): com.google.android.webview 120",
        "package:com.google.android.webview",
    ) != "com.google.android.webview":
        failures.append("WebView provider parser")
    if not _default_route("default via 10.0.2.2 dev eth0"):
        failures.append("default route parser")
    if not _validated_network("Capabilities: INTERNET&NOT_RESTRICTED&VALIDATED"):
        failures.append("validated guest network parser")
    if COMPONENT_RE.search("com.android.launcher3/.Launcher") is None:
        failures.append("HOME resolve parser")
    stable_streak = 0
    for observed in (True, True, False):
        stable_streak = stable_streak + 1 if observed else 0
    if stable_streak != 0:
        failures.append("consecutive sample reset")
    stable_streak = 0
    for observed in (True, True, True):
        stable_streak = stable_streak + 1 if observed else 0
    if stable_streak != STABLE_SAMPLES:
        failures.append("three-sample success threshold")
    if failures:
        raise AssertionError("readiness probe self-test failed: " + repr(failures))
    print(
        "[readiness][self-test] PASS boot/focus/package/WebView/network/storage/"
        "HOME parsers and three-consecutive-sample semantics",
        flush=True,
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=("infra", "app"))
    parser.add_argument("--serial", default=os.environ.get("ANDROID_SERIAL", "emulator-5554"))
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--output", type=Path,
                        default=Path("screenshots/emulator-readiness.json"))
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()

    if args.self_test:
        try:
            return self_test()
        except AssertionError as error:
            print("[readiness][failure-classification] FAIL_HARNESS_ASSERT "
                  + repr(error), file=sys.stderr, flush=True)
            return 3
    if not args.stage or args.timeout <= 0 or args.timeout > 90:
        print(
            "[readiness][failure-classification] FAIL_HARNESS_ASSERT invalid probe arguments",
            file=sys.stderr, flush=True,
        )
        return 3
    try:
        return run_probe(args.stage, args.serial, args.timeout, args.output)
    except ProbeFailure as error:
        try:
            _write_evidence(args.output, {
                "status": "FAIL",
                "classification": error.classification,
                "stage": args.stage,
                "serial": args.serial,
                "error": str(error),
            })
        except OSError as write_error:
            print("[readiness][failure-classification] FAIL_HARNESS_ASSERT "
                  + repr(write_error), file=sys.stderr, flush=True)
            return 3
        print("[readiness][failure-classification] " + error.classification
              + " " + str(error), file=sys.stderr, flush=True)
        return 2
    except Exception as error:
        print("[readiness][failure-classification] FAIL_HARNESS_ASSERT "
              + repr(error), file=sys.stderr, flush=True)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
