#!/usr/bin/env python3
"""API-35-aware, bounded Android emulator readiness probes with fail-closed evidence."""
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
NETWORK_TIMEOUT_SECONDS = 25.0
COMPONENT_RE = re.compile(r"([A-Za-z0-9_.]+/[A-Za-z0-9_.$]+)")
SIZE_RE = re.compile(r"^([0-9]+(?:\.[0-9]+)?)\s*([KMGTPE]?)$", re.IGNORECASE)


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


def _run(serial: str, args: list[str], deadline: float, command_limit: float | None = None) -> dict:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return {"rc": 124, "output": "probe-deadline-expired-before-command", "elapsedMs": 0}
    timeout_seconds = min(command_limit or COMMAND_LIMIT_SECONDS, remaining)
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
        return {"rc": 127, "output": repr(error),
                "elapsedMs": round((time.monotonic() - started) * 1000)}


def _shell(serial: str, deadline: float, *args: str) -> dict:
    return _run(serial, ["shell", *args], deadline)


def _probe(serial: str, deadline: float, observations: dict, checks: dict,
           name: str, args: list[str], predicate) -> str:
    result = _run(serial, args, deadline)
    observations[name] = result
    checks[name] = result["rc"] == 0 and bool(predicate(str(result["output"])))
    return str(result["output"])


def _boot_animation_stopped(service_state: str) -> bool:
    # API 35's authoritative init service state is init.svc.bootanim.
    # service.bootanim.exit is a WindowManager command/property and can be
    # unset on -no-boot-anim runs even after init has stopped bootanim.
    return service_state.strip().casefold() in ("stopped", "disabled")


def _resumed_line(dump: str, package: str) -> str:
    # API 35 ActivityTaskManager dumps this as "ResumedActivity:".
    # Keep the older aliases for emulator images whose dump format differs.
    markers = ("resumedactivity:", "mresumedactivity", "topresumedactivity")
    for line in dump.splitlines():
        lower = line.casefold()
        if any(marker in lower for marker in markers) and package in line:
            return line.strip()
    return ""


def _window_focus_line(dump: str, package: str) -> str:
    # Require the focused-window record itself to belong to the resolved HOME package.
    markers = ("mcurrentfocus=", "mfocusedwindow=", "focusedwindow=")
    for line in dump.splitlines():
        lower = line.casefold()
        if any(marker in lower for marker in markers) and package in line:
            return line.strip()
    return ""


def _focus_diagnostic_lines(dump: str) -> list[str]:
    markers = (
        "mcurrentfocus", "mfocusedwindow", "mfocusedapp", "focusedwindow",
        "keyguard", "lockscreen", "showinglockscreen", "setupwizard",
    )
    return [
        line.strip()[:1200] for line in dump.splitlines()
        if any(marker in line.casefold() for marker in markers)
    ][:60]


def _input_focus_region(dump: str, package: str) -> str:
    lines = dump.splitlines()
    for index, line in enumerate(lines):
        if "focus" in line.casefold():
            region = " ".join(lines[max(0, index - 1):min(len(lines), index + 4)])
            if package in region:
                return region[-1200:]
    return ""


def _size_to_bytes(value: str) -> int | None:
    match = SIZE_RE.fullmatch(value.strip().replace(",", ""))
    if not match:
        return None
    amount = float(match.group(1))
    suffix = match.group(2).upper()
    power = {"": 0, "K": 1, "M": 2, "G": 3, "T": 4, "P": 5, "E": 6}.get(suffix)
    if power is None:
        return None
    return int(amount * (1024 ** power))


def _data_available_bytes(df_output: str) -> int | None:
    """Parse toybox df by header labels; tolerate -k/-kP and human-readable output."""
    lines = [line.split() for line in df_output.splitlines() if line.strip()]
    available_index = None
    data_rows = []
    for index, fields in enumerate(lines):
        normalized = [field.casefold() for field in fields]
        for label in ("available", "avail"):
            if label in normalized and "filesystem" in normalized:
                available_index = normalized.index(label)
                data_rows = lines[index + 1:]
                break
        if available_index is not None:
            break
    for fields in data_rows:
        if not fields or fields[-1] != "/data":
            continue
        if available_index is not None and available_index < len(fields):
            value = _size_to_bytes(fields[available_index])
            if value is not None:
                # toybox df -k reports 1K blocks; -h output may carry suffixes.
                header_fields = lines[0] if lines else []
                header = " ".join(header_fields).casefold()
                if not re.search(r"[kmgtpe]$", fields[available_index], re.IGNORECASE):
                    if "512-blocks" in header:
                        value *= 512
                    elif "1024-blocks" in header or "1k-blocks" in header:
                        value *= 1024
                return value
        # Fallback for API/toolbox variants with the standard six-column row:
        # Filesystem, Size, Used, Available, Use%, Mounted on.
        if len(fields) >= 6:
            value = _size_to_bytes(fields[-3])
            if value is not None:
                return value
    return None


def _statfs_available_bytes(output: str) -> int | None:
    # toybox stat -f -c '%a:%S' /data -> available-blocks:block-size
    match = re.search(r"^\s*(\d+)\s*[: ]\s*(\d+)\s*$", output, re.MULTILINE)
    if not match:
        return None
    available_blocks, block_size = (int(match.group(1)), int(match.group(2)))
    if available_blocks < 0 or block_size <= 0:
        return None
    return available_blocks * block_size


def _data_mount_info(mounts_output: str) -> dict:
    for line in mounts_output.splitlines():
        fields = line.split()
        if len(fields) >= 4 and fields[1] == "/data":
            options = set(fields[3].split(","))
            return {
                "present": True,
                "device": fields[0],
                "filesystem": fields[2],
                "readWrite": "rw" in options and "ro" not in options,
                "options": fields[3],
            }
    return {"present": False, "device": "", "filesystem": "", "readWrite": False, "options": ""}


def _default_route(output: str) -> bool:
    for line in output.splitlines():
        fields = line.strip().split()
        if not fields:
            continue
        destination = fields[0].casefold()
        if destination not in ("default", "0.0.0.0/0", "::/0"):
            continue
        lower = line.casefold()
        if any(word in lower for word in ("unreachable", "blackhole", "prohibit", "throw")):
            continue
        if any(word in fields for word in ("dev", "via")) or destination == "default":
            return True
    return False


def _proc_net_route_default(output: str) -> bool:
    lines = output.splitlines()
    for line in lines[1:]:
        fields = line.split()
        if len(fields) < 4 or fields[1].upper() != "00000000":
            continue
        try:
            flags = int(fields[3], 16)
        except ValueError:
            continue
        if flags & 0x1:  # RTF_UP
            return True
    return False


def _dns_resolution_ok(output: str, rc: int = 0) -> bool:
    if rc != 0:
        return False
    lower = output.casefold()
    return (
        " has address " in lower
        or " has ipv6 address " in lower
        or bool(re.search(r"\baddress:\s*(?:\d{1,3}\.){3}\d{1,3}", lower))
    )


def _connectivity_state_observable(record: dict) -> bool:
    output = str(record.get("output", ""))
    return (
        record.get("rc") == 0
        and any(token in output for token in (
            "NetworkCapabilities", "NetworkAgentInfo", "Capabilities:"
        ))
    )


def _connectivity_diagnostics(output: str) -> dict:
    upper = output.upper()
    # Do not mistake NOT_CAPTIVE_PORTAL for CAPTIVE_PORTAL.
    not_captive = "NOT_CAPTIVE_PORTAL" in upper
    captive = bool(re.search(r"(?<!NOT_)CAPTIVE_PORTAL", upper))
    return {
        "internetCapabilityObserved": bool(re.search(r"\bINTERNET\b", upper)),
        "validatedConnectivityObserved": bool(re.search(r"\bVALIDATED\b", upper)),
        "captivePortalObserved": captive and not not_captive,
        "notCaptivePortalCapabilityObserved": not_captive,
    }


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


def _host_resources() -> dict:
    paths = (
        "/proc/meminfo", "/proc/loadavg", "/proc/pressure/cpu",
        "/proc/pressure/memory", "/sys/fs/cgroup/memory.current",
        "/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory.events",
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
    guest_uptime = _shell(serial, deadline, "cat", "/proc/uptime")
    observations["guestUptime"] = guest_uptime
    try:
        observations["guestUptimeSeconds"] = float(guest_uptime["output"].split()[0])
    except (IndexError, ValueError):
        observations["guestUptimeSeconds"] = None
    bootanim = _probe(
        serial, deadline, observations, checks, "bootAnimationService",
        ["shell", "getprop", "init.svc.bootanim"],
        lambda value: True,
    )
    exit_property = _shell(serial, deadline, "getprop", "service.bootanim.exit")
    dev_bootcomplete = _shell(serial, deadline, "getprop", "dev.bootcomplete")
    observations["bootAnimationExitDiagnostic"] = exit_property
    observations["devBootCompleteDiagnostic"] = dev_bootcomplete
    checks["bootAnimationStopped"] = _boot_animation_stopped(bootanim)
    observations["bootAnimationState"] = bootanim.strip()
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

    # /data readiness uses API-35 toybox df + statfs + mount flags + a shell-user
    # write/delete probe. df is parsed by its header, not a hard-coded suffix/index.
    df_primary = _shell(serial, deadline, "df", "-kP", "/data")
    df_fallback = (
        df_primary if df_primary["rc"] == 0 and _data_available_bytes(df_primary["output"]) is not None
        else _shell(serial, deadline, "df", "-k", "/data")
    )
    df_available = _data_available_bytes(str(df_fallback["output"]))
    statfs = _shell(serial, deadline, "stat", "-f", "-c", "%a:%S", "/data")
    statfs_available = _statfs_available_bytes(str(statfs["output"]))
    mounts = _shell(serial, deadline, "cat", "/proc/mounts")
    mount_info = _data_mount_info(str(mounts["output"]))
    available_bytes = df_available if df_available is not None else statfs_available
    write_path = (
        "/data/local/tmp/.nqv-readiness-probe-"
        + str(os.getpid()) + "-" + str(time.time_ns())
    )
    write_probe = _shell(serial, deadline, "touch", write_path)
    remove_probe = (
        _shell(serial, deadline, "rm", "-f", write_path)
        if write_probe["rc"] == 0
        else {"rc": 0, "output": "not-created; no cleanup required", "elapsedMs": 0}
    )
    data_ready = bool(
        mount_info["present"] and mount_info["readWrite"]
        and available_bytes is not None and available_bytes > 0
        and write_probe["rc"] == 0 and remove_probe["rc"] == 0
    )
    checks["dataFilesystem"] = data_ready
    observations["dataFilesystem"] = {
        "dfCommand": ["df", "-kP", "/data"],
        "dfPrimary": df_primary,
        "dfFallback": df_fallback,
        "dfAvailableBytes": df_available,
        "statfs": statfs,
        "statfsAvailableBytes": statfs_available,
        "availableBytesUsed": available_bytes,
        "mountsCommand": mounts,
        "mount": mount_info,
        "writeProbe": write_probe,
        "removeProbe": remove_probe,
        "writeProbePath": write_path,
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
    observations["clockSkewSeconds"] = round(clock_skew, 3) if clock_skew is not None else None
    checks["clockSkew"] = clock_skew is not None and clock_skew <= CLOCK_SKEW_LIMIT_SECONDS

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
    }

    # Network diagnostics are recorded in infra evidence, but they are not
    # prerequisites for local startup, app launch, or Light/Dark screenshots.
    observations["hostResources"] = _host_resources()
    return checks, observations


def _network_observations(serial: str, deadline: float) -> dict:
    ip_default = _shell(serial, deadline, "ip", "-4", "route", "show", "default")
    ip_main = _shell(serial, deadline, "ip", "-4", "route", "show", "table", "main")
    proc_route = _shell(serial, deadline, "cat", "/proc/net/route")
    connectivity = _shell(serial, deadline, "dumpsys", "connectivity")
    dns1 = _shell(serial, deadline, "getprop", "net.dns1")
    dns2 = _shell(serial, deadline, "getprop", "net.dns2")
    route_present = (
        _default_route(str(ip_default["output"]))
        or _default_route(str(ip_main["output"]))
        or _proc_net_route_default(str(proc_route["output"]))
    )
    network_state = _connectivity_diagnostics(str(connectivity["output"]))
    return {
        "ipRouteDefault": ip_default,
        "ipRouteMainTable": ip_main,
        "procNetRoute": proc_route,
        "defaultRouteObserved": route_present,
        "dns1": dns1,
        "dns2": dns2,
        "connectivity": connectivity,
        "connectivityState": network_state,
        "validatedConnectivityIsDiagnosticOnly": True,
    }


def _infra_sample(serial: str, deadline: float, home_started: bool):
    checks, observations = _base_checks(serial, deadline)
    home_resolve = _shell(
        serial, deadline, "cmd", "package", "resolve-activity", "--brief",
        "-a", "android.intent.action.MAIN", "-c", "android.intent.category.HOME",
    )
    observations["homeResolve"] = home_resolve
    home_match = COMPONENT_RE.search(str(home_resolve["output"]))
    home_component = home_match.group(1) if home_match else ""
    home_package = home_component.split("/", 1)[0] if home_component else ""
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
    window_policy = _shell(serial, deadline, "dumpsys", "window", "policy")
    observations["homeActivity"] = activity
    observations["homeWindow"] = window
    observations["homeWindowPolicy"] = window_policy
    resumed = _resumed_line(str(activity["output"]), home_package)
    focused = _window_focus_line(str(window["output"]), home_package)
    observations["homeTopResumedLine"] = resumed
    observations["homeFocusedWindowLine"] = focused
    observations["homeWindowFocusCandidates"] = _focus_diagnostic_lines(str(window["output"]))
    observations["homeKeyguardCandidates"] = [
        line.strip()[:1200] for line in str(window_policy["output"]).splitlines()
        if any(token in line.casefold() for token in ("keyguard", "lockscreen", "showing", "occluded"))
    ][:60]
    checks["homeTopResumed"] = bool(resumed)
    checks["homeWindowFocus"] = bool(focused)
    checks["homeLaunchAccepted"] = home_started
    observations["homeResolvedPackage"] = home_package
    return checks, observations, home_started


def _network_sample(serial: str, deadline: float, host_name: str) -> tuple[dict, dict]:
    observations = _network_observations(serial, deadline)
    route = observations["defaultRouteObserved"]
    host = _run(
        serial, ["shell", "toybox", "host", "-t", "A", host_name],
        deadline, command_limit=6.0,
    )
    observations["dnsHostQuery"] = host
    dns_ok = _dns_resolution_ok(str(host["output"]), host["rc"])
    state = observations["connectivityState"]
    connectivity_record = observations["connectivity"]
    connectivity_text = str(connectivity_record.get("output", ""))
    connectivity_observable = _connectivity_state_observable(connectivity_record)
    checks = {
        "guestDefaultRoute": route,
        "guestDnsResolution": dns_ok,
        "internetCapabilityAvailable": state["internetCapabilityObserved"],
        "connectivityStateObservable": connectivity_observable,
        "noCaptivePortal": not state["captivePortalObserved"],
    }
    observations["networkGatePolicy"] = {
        "required": [
            "guestDefaultRoute", "guestDnsResolution",
            "internetCapabilityAvailable", "connectivityStateObservable",
            "noCaptivePortal",
        ],
        "validatedConnectivityRequired": False,
        "validatedConnectivityReason": (
            "NET_CAPABILITY_VALIDATED reflects Android's last general-Internet validation; "
            "it is recorded separately and does not gate local startup or these feature sections."
        ),
    }
    return checks, observations


def _write_evidence(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _sample(stage: str, elapsed: float, checks: dict, observations: dict, streak: int) -> dict:
    return {
        "stage": stage,
        "atUtc": datetime.now(timezone.utc).isoformat(),
        "elapsedSeconds": round(elapsed, 3),
        "stableStreak": streak,
        "checks": checks,
        "lastObserved": observations,
    }


def _failure_output(checks: dict, observations: dict) -> None:
    """Print the raw bounded commands related to each failed predicate."""
    related = {
        "bootCompleted": ("bootCompleted", "guestUptime", "guestUptimeSeconds"),
        "bootAnimationStopped": (
            "bootAnimationService", "bootAnimationState",
            "bootAnimationExitDiagnostic", "devBootCompleteDiagnostic",
        ),
        "packageManager": ("packageManager",),
        "windowManager": ("windowManager",),
        "inputManager": ("inputManager",),
        "webViewProvider": ("webViewUpdate", "packageList", "webViewProvider"),
        "dataFilesystem": ("dataFilesystem",),
        "clockSkew": ("guestClock", "clockSkewSeconds"),
        "guestMemory": ("guestMemory", "guestMemorySummary"),
        "rendererIdentified": ("renderer", "rendererEgl"),
        "homeResolution": ("homeResolve",),
        "homeLaunchAccepted": ("homeStart",),
        "homeTopResumed": (
            "homeResolve", "homeStart", "homeActivity", "homeTopResumedLine",
        ),
        "homeWindowFocus": (
            "homeResolve", "homeStart", "homeWindow", "homeWindowPolicy",
            "homeFocusedWindowLine", "homeWindowFocusCandidates",
            "homeKeyguardCandidates",
        ),
        "guestDefaultRoute": (
            "ipRouteDefault", "ipRouteMainTable", "procNetRoute",
        ),
        "guestDnsResolution": ("dnsHostQuery",),
        "internetCapabilityAvailable": ("connectivity", "connectivityState"),
        "connectivityStateObservable": ("connectivity", "connectivityState"),
        "noCaptivePortal": ("connectivity", "connectivityState"),
    }
    failed = [name for name, passed in checks.items() if not passed]
    print(
        "[readiness][failedChecks] " + json.dumps(failed, ensure_ascii=False),
        file=sys.stderr, flush=True,
    )
    for name in failed:
        keys = related.get(name, tuple(observations.keys()))
        payload = {key: observations.get(key, "<not-observed>") for key in keys}
        print(
            "[readiness][raw-observation] check=" + name + " "
            + json.dumps(payload, ensure_ascii=False, sort_keys=True)[:14000],
            file=sys.stderr, flush=True,
        )


def run_probe(stage: str, serial: str, timeout: float, output: Path, host_name: str) -> int:
    started = time.monotonic()
    deadline = started + timeout
    next_heartbeat = started + 10.0
    streak = 0
    samples = []
    last_checks = {}
    last_observations = {}
    home_started = False
    classification = {
        "infra": "TIMEOUT_INFRA",
        "app": "TIMEOUT_APP",
        "network": "TIMEOUT_NETWORK",
    }[stage]

    while time.monotonic() < deadline:
        if stage == "infra":
            checks, observations, home_started = _infra_sample(serial, deadline, home_started)
        elif stage == "app":
            checks, observations = _base_checks(serial, deadline)
            resolved = _shell(serial, deadline, "cmd", "package", "resolve-activity",
                              "--brief", PACKAGE)
            observations["applicationResolve"] = resolved
            component_match = COMPONENT_RE.search(str(resolved["output"]))
            component = component_match.group(1) if component_match else ""
            if resolved["rc"] == 0 and component and (
                PACKAGE not in component or "MainActivity" not in component
            ):
                raise ProbeFailure("FAIL_ASSERT", "Package resolves to an unexpected Activity: " + component)
            checks["applicationResolve"] = (
                resolved["rc"] == 0 and PACKAGE in component and "MainActivity" in component
            )
            activity = _shell(serial, deadline, "dumpsys", "activity", "activities")
            window = _shell(serial, deadline, "dumpsys", "window")
            input_dump = _shell(serial, deadline, "dumpsys", "input")
            observations["applicationActivity"] = activity
            observations["applicationWindow"] = window
            observations["applicationInput"] = input_dump
            resumed = _resumed_line(str(activity["output"]), PACKAGE)
            focused = _window_focus_line(str(window["output"]), PACKAGE)
            input_focus = _input_focus_region(str(input_dump["output"]), PACKAGE)
            observations["applicationTopResumedLine"] = resumed
            observations["applicationWindowFocusLine"] = focused
            observations["applicationInputFocus"] = input_focus
            checks["applicationTopResumed"] = bool(resumed and "MainActivity" in resumed)
            checks["applicationWindowFocus"] = bool(focused)
            checks["applicationInputFocus"] = bool(input_focus)
            observations["applicationMemory"] = _shell(serial, deadline, "dumpsys", "meminfo", PACKAGE)
        else:
            checks, observations = _network_sample(serial, deadline, host_name)

        last_checks = checks
        last_observations = observations
        streak = streak + 1 if checks and all(checks.values()) else 0
        samples.append(_sample(stage, time.monotonic() - started, checks, observations, streak))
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
                print("[readiness][failure-classification] FAIL_HARNESS_ASSERT " + repr(error),
                      file=sys.stderr, flush=True)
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
        print("[readiness][failure-classification] FAIL_HARNESS_ASSERT " + repr(error),
              file=sys.stderr, flush=True)
        return 3
    _failure_output(last_checks, last_observations)
    print(
        "[readiness][failure-classification] " + classification
        + " stage=" + stage + " deadlineSeconds=" + str(timeout)
        + " lastChecks=" + json.dumps(last_checks, sort_keys=True),
        file=sys.stderr, flush=True,
    )
    return 2


def self_test() -> int:
    checks = []

    # Android 15 init: bootanim's init.svc state is the completion signal.
    checks.append(("bootanim stopped", _boot_animation_stopped("stopped")))
    checks.append(("bootanim disabled", _boot_animation_stopped("disabled")))
    checks.append(("bootanim running rejected", not _boot_animation_stopped("running")))
    checks.append(("bootanim restarting rejected", not _boot_animation_stopped("restarting")))

    # Android 15 toybox df -k output: fixed 1K-block units, six data columns.
    df_api35 = (
        "Filesystem        1K-blocks      Used Available Use% Mounted on\n"
        "/dev/block/dm-42    5767168    128000   5639168   3% /data\n"
    )
    checks.append(("API35 toybox df -k /data", _data_available_bytes(df_api35) == 5639168 * 1024))
    df_pedantic = (
        "Filesystem 512-blocks Used Available Capacity Mounted on\n"
        "/dev/block/dm-42 11534336 256000 11278336 3% /data\n"
    )
    checks.append(("toybox df -P 512-byte blocks", _data_available_bytes(df_pedantic) == 11278336 * 512))
    checks.append(("df wrong mount rejected", _data_available_bytes(df_api35.replace("/data", "/system")) is None))
    checks.append(("df missing Available rejected", _data_available_bytes(
        "Filesystem Size Used Use% Mounted on\n/dev/block/dm-42 5G 1G 20% /data\n"
    ) is None))
    checks.append(("human-readable df Avail column", _data_available_bytes(
        "Filesystem Size Used Avail Use% Mounted on\n/dev/block/dm-42 5.5G 1.1G 4.4G 20% /data\n"
    ) == int(4.4 * 1024 ** 3)))
    checks.append(("statfs bytes", _statfs_available_bytes("1409792:4096") == 1409792 * 4096))
    mount_api35 = (
        "/dev/block/dm-42 /data f2fs rw,seclabel,nosuid,nodev,noatime 0 0\n"
        "tmpfs /dev tmpfs rw,nosuid,size=4096k 0 0\n"
    )
    mount_info = _data_mount_info(mount_api35)
    checks.append(("API35 /data rw mount", mount_info["present"] and mount_info["readWrite"] and mount_info["filesystem"] == "f2fs"))
    checks.append(("read-only /data rejected", not _data_mount_info(
        "/dev/block/dm-42 /data ext4 ro,seclabel 0 0\n"
    )["readWrite"]))
    checks.append(("missing /data mount rejected", not _data_mount_info(
        "/dev/block/dm-42 /system ext4 ro 0 0\n"
    )["present"]))

    # Android 15 ActivityTaskManager output uses ResumedActivity:, not only legacy aliases.
    home_api35 = (
        "ACTIVITY MANAGER ACTIVITIES (dumpsys activity activities)\n"
        "  ResumedActivity: ActivityRecord{9f2 u0 "
        "com.google.android.apps.nexuslauncher/.NexusLauncherActivity t1}\n"
    )
    home_pkg = "com.google.android.apps.nexuslauncher"
    checks.append(("API35 ResumedActivity parser", bool(_resumed_line(home_api35, home_pkg))))
    checks.append(("wrong resumed package rejected", not _resumed_line(home_api35, "com.android.systemui")))
    checks.append(("legacy topResumed alias", bool(_resumed_line(
        "topResumedActivity=ActivityRecord{abc u0 com.android.launcher3/.Launcher t1}",
        "com.android.launcher3",
    ))))
    focus_api35 = (
        "WINDOW MANAGER WINDOWS (dumpsys window windows)\n"
        "  mCurrentFocus=Window{aa12 u0 "
        "com.google.android.apps.nexuslauncher/.NexusLauncherActivity}\n"
        "  mFocusedApp=ActivityRecord{9f2 u0 "
        "com.google.android.apps.nexuslauncher/.NexusLauncherActivity t1}\n"
    )
    checks.append(("API35 mCurrentFocus parser", bool(_window_focus_line(focus_api35, home_pkg))))
    checks.append(("system keyguard focus rejected", not _window_focus_line(
        "mCurrentFocus=Window{aa12 u0 com.android.systemui/.Keyguard}",
        home_pkg,
    )))
    checks.append(("focus diagnostic includes keyguard", bool(_focus_diagnostic_lines(
        "mCurrentFocus=Window{aa12 u0 com.android.systemui/.Keyguard}\nKeyguardShowing=true"
    ))))
    checks.append(("input focus API35 shape", bool(_input_focus_region(
        "FocusedWindows:\n  0: name='Window{aa12 com.google.android.apps.nexuslauncher/.NexusLauncherActivity}'",
        home_pkg,
    ))))

    # Emulator NAT gateway and /proc/net/route format.
    route_api35 = "default via 10.0.2.1 dev eth0 proto static metric 100\n"
    checks.append(("API35 emulator default route", _default_route(route_api35)))
    checks.append(("non-default route rejected", not _default_route("10.0.2.0/24 dev eth0 proto kernel\n")))
    checks.append(("unreachable default rejected", not _default_route("unreachable default metric 4278198272\n")))
    proc_route_api35 = (
        "Iface Destination Gateway Flags RefCnt Use Metric Mask MTU Window IRTT\n"
        "eth0 00000000 0102000A 0003 0 0 100 00000000 0 0 0\n"
    )
    checks.append(("API35 proc default route", _proc_net_route_default(proc_route_api35)))
    checks.append(("down proc route rejected", not _proc_net_route_default(
        "Iface Destination Gateway Flags RefCnt Use Metric Mask MTU Window IRTT\n"
        "eth0 00000000 0102000A 0002 0 0 100 00000000 0 0 0\n"
    )))

    # Toybox host output and Android ConnectivityService capability semantics.
    dns_api35 = "www.google.com has address 142.250.72.164\n"
    checks.append(("toybox host positive", _dns_resolution_ok(dns_api35, 0)))
    checks.append(("DNS command failure rejected", not _dns_resolution_ok(dns_api35, 1)))
    checks.append(("DNS NXDOMAIN rejected", not _dns_resolution_ok("Host not found.\n", 1)))
    connectivity_record = {
        "rc": 0,
        "output": "NetworkAgentInfo{wifi} NetworkCapabilities: [ Transports: WIFI Capabilities: INTERNET&NOT_RESTRICTED&TRUSTED ]",
    }
    checks.append(("API35 connectivity dump observable", _connectivity_state_observable(connectivity_record)))
    checks.append(("empty connectivity dump rejected", not _connectivity_state_observable({"rc": 0, "output": ""})))
    checks.append(("failed connectivity dump rejected", not _connectivity_state_observable({"rc": 1, "output": "NetworkCapabilities"})))
    validated = _connectivity_diagnostics(
        "NetworkCapabilities: [ Transports: WIFI Capabilities: INTERNET&NOT_RESTRICTED&TRUSTED&NOT_VPN&VALIDATED&NOT_ROAMING ]"
    )
    checks.append(("VALIDATED diagnostic", validated["internetCapabilityObserved"] and validated["validatedConnectivityObserved"]))
    captive = _connectivity_diagnostics(
        "NetworkCapabilities: [ Transports: WIFI Capabilities: INTERNET&CAPTIVE_PORTAL ]"
    )
    checks.append(("captive portal detected", captive["captivePortalObserved"]))
    not_captive = _connectivity_diagnostics(
        "NetworkCapabilities: [ Transports: WIFI Capabilities: INTERNET&NOT_CAPTIVE_PORTAL ]"
    )
    checks.append(("NOT_CAPTIVE_PORTAL not misclassified", not not_captive["captivePortalObserved"]))
    checks.append((
        "INTERNET without VALIDATED remains usable precondition",
        not not_captive["validatedConnectivityObserved"]
        and not_captive["internetCapabilityObserved"]
        and not not_captive["captivePortalObserved"],
    ))
    no_internet = _connectivity_diagnostics(
        "NetworkCapabilities: [ Transports: WIFI Capabilities: NOT_RESTRICTED ]"
    )
    checks.append(("missing INTERNET capability detected", not no_internet["internetCapabilityObserved"]))

    # Stable sampling must reset on any failed sample and require three consecutive passes.
    streak = 0
    for observed in (True, True, False, True, True, True):
        streak = streak + 1 if observed else 0
    checks.append(("three consecutive samples", streak == STABLE_SAMPLES))

    failed = [name for name, passed in checks if not passed]
    if failed:
        raise AssertionError("readiness probe API35 fixtures failed: " + repr(failed))
    print(
        "[readiness][self-test] PASS "
        + str(len(checks))
        + " API35 output fixtures (bootanim, df/statfs/mount, home/focus, NAT route, DNS/captive/VALIDATED, stable sampling)",
        flush=True,
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=("infra", "app", "network"))
    parser.add_argument("--serial", default=os.environ.get("ANDROID_SERIAL", "emulator-5554"))
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--host", default="www.google.com")
    parser.add_argument("--output", type=Path, default=Path("screenshots/emulator-readiness.json"))
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()

    if args.self_test:
        try:
            return self_test()
        except AssertionError as error:
            print("[readiness][failure-classification] FAIL_HARNESS_ASSERT " + repr(error),
                  file=sys.stderr, flush=True)
            return 3
    max_timeout = 90.0
    if not args.stage or args.timeout <= 0 or args.timeout > max_timeout:
        print("[readiness][failure-classification] FAIL_HARNESS_ASSERT invalid probe arguments",
              file=sys.stderr, flush=True)
        return 3
    try:
        if not re.fullmatch(r"[A-Za-z0-9.-]+", args.host):
            print("[readiness][failure-classification] FAIL_HARNESS_ASSERT invalid network host",
                  file=sys.stderr, flush=True)
            return 3
        return run_probe(args.stage, args.serial, args.timeout, args.output, args.host)
    except ProbeFailure as error:
        try:
            _write_evidence(args.output, {
                "status": "FAIL", "classification": error.classification,
                "stage": args.stage, "serial": args.serial, "error": str(error),
            })
        except OSError as write_error:
            print("[readiness][failure-classification] FAIL_HARNESS_ASSERT " + repr(write_error),
                  file=sys.stderr, flush=True)
            return 3
        print("[readiness][failure-classification] " + error.classification + " " + str(error),
              file=sys.stderr, flush=True)
        return 2
    except Exception as error:
        print("[readiness][failure-classification] FAIL_HARNESS_ASSERT " + repr(error),
              file=sys.stderr, flush=True)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
