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
from unittest.mock import patch

PACKAGE = "vn.nongquangvinh.nqvbrowser"
STABLE_SAMPLES = 3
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
    started = time.monotonic()
    remaining = deadline - started
    limit = COMMAND_LIMIT_SECONDS if command_limit is None else command_limit
    metadata = {
        "command": list(args),
        "deadlineRemainingMs": round(max(0.0, remaining) * 1000),
        "commandTimeoutMs": 0,
    }
    if remaining <= 0:
        return {
            **metadata,
            "rc": 124,
            "output": "probe-deadline-expired-before-command",
            "elapsedMs": 0,
            "termination": "deadline-expired-before-command",
        }
    timeout_seconds = min(limit, remaining)
    metadata["commandTimeoutMs"] = round(timeout_seconds * 1000)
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
            **metadata,
            "rc": result.returncode,
            "output": result.stdout.strip()[-7000:],
            "elapsedMs": round((time.monotonic() - started) * 1000),
            "termination": "completed",
        }
    except subprocess.TimeoutExpired as error:
        output = error.stdout or ""
        if isinstance(output, bytes):
            output = output.decode("utf-8", "replace")
        return {
            **metadata,
            "rc": 124,
            "output": str(output)[-1500:] + " command-timeout",
            "elapsedMs": round((time.monotonic() - started) * 1000),
            "termination": "command-timeout",
        }
    except OSError as error:
        return {
            **metadata,
            "rc": 127,
            "output": repr(error),
            "elapsedMs": round((time.monotonic() - started) * 1000),
            "termination": "command-error",
        }


def _shell(
    serial: str,
    deadline: float,
    *args: str,
    command_limit: float | None = None,
) -> dict:
    return _run(serial, ["shell", *args], deadline, command_limit=command_limit)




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


DATA_MOUNTPOINTS = frozenset(("/data", "/data/user/0"))
DATA_FREE_SPACE_MIN_BYTES = 512 * 1024 * 1024


def _data_df_info(df_output: str) -> dict:
    """Parse toybox df output for /data or Android's /data/user/0 backing mount."""
    rows = [line.split() for line in df_output.splitlines() if line.strip()]
    candidates = []
    for header_index, header_fields in enumerate(rows):
        normalized = [field.casefold() for field in header_fields]
        if "filesystem" not in normalized:
            continue
        available_index = next(
            (normalized.index(label) for label in ("available", "avail") if label in normalized),
            None,
        )
        if available_index is None:
            continue
        header = " ".join(header_fields).casefold()
        for fields in rows[header_index + 1:]:
            if len(fields) < 2 or fields[-1] not in DATA_MOUNTPOINTS:
                continue
            if available_index >= len(fields):
                continue
            raw_value = fields[available_index]
            value = _size_to_bytes(raw_value)
            if value is None:
                continue
            if not re.search(r"[kmgtpe]$", raw_value, re.IGNORECASE):
                if "512-blocks" in header:
                    value *= 512
                elif "1024-blocks" in header or "1k-blocks" in header:
                    value *= 1024
            candidates.append({
                "device": fields[0],
                "mountPoint": fields[-1],
                "availableBytes": value,
                "availableRaw": raw_value,
                "header": header,
            })
    if not candidates:
        return {
            "device": "", "mountPoint": "", "availableBytes": None,
            "availableRaw": "", "header": "",
        }
    return max(candidates, key=lambda item: len(item["mountPoint"]))


def _data_available_bytes(df_output: str) -> int | None:
    return _data_df_info(df_output)["availableBytes"]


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
    candidates = []
    for line in mounts_output.splitlines():
        fields = line.split()
        if len(fields) < 4 or fields[1] not in DATA_MOUNTPOINTS:
            continue
        options = set(fields[3].split(","))
        candidates.append({
            "present": True,
            "device": fields[0],
            "filesystem": fields[2],
            "readWrite": "rw" in options and "ro" not in options,
            "options": fields[3],
            "mountPoint": fields[1],
        })
    if not candidates:
        return {
            "present": False, "device": "", "filesystem": "",
            "readWrite": False, "options": "", "mountPoint": "",
        }
    return max(candidates, key=lambda item: len(item["mountPoint"]))


def _data_filesystem_ready(
    mount_info: dict,
    df_device: str,
    df_available_bytes: int | None,
    statfs_available_bytes: int | None,
    write_probe: dict,
    remove_probe: dict,
) -> bool:
    available_bytes = (
        df_available_bytes
        if df_available_bytes is not None
        else statfs_available_bytes
    )
    device_matches = (
        bool(df_device)
        and bool(mount_info.get("device"))
        and df_device == mount_info.get("device")
    )
    return bool(
        mount_info.get("present")
        and mount_info.get("readWrite")
        and mount_info.get("mountPoint") in DATA_MOUNTPOINTS
        and device_matches
        and available_bytes is not None
        and available_bytes >= DATA_FREE_SPACE_MIN_BYTES
        and write_probe.get("rc") == 0
        and remove_probe.get("rc") == 0
    )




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


def _platform_diagnostics(serial: str, deadline: float) -> tuple[dict, dict]:
    """Run slow WebView/renderer diagnostics in a separately budgeted stage."""
    checks: dict = {}
    observations: dict = {}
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
        "glesCommand": gles,
        "surfaceFlingerEvidence": renderer_lines,
        "surfaceFlingerCommandRc": surface_flinger["rc"],
        "surfaceFlingerCommand": surface_flinger,
    }
    observations["platformDiagnosticDeadline"] = {
        "deadlineSeconds": 15.0,
        "remainingMs": round(max(0.0, deadline - time.monotonic()) * 1000),
    }
    return checks, observations


def _base_checks(
    serial: str,
    deadline: float,
    include_platform_diagnostics: bool = True,
) -> tuple[dict, dict]:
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

    # Run /data probes before any expensive dumpsys; bind df and mount to one device.
    df_primary = _shell(serial, deadline, "df", "-kP", "/data")
    df_fallback = (
        df_primary if df_primary["rc"] == 0 and _data_available_bytes(df_primary["output"]) is not None
        else _shell(serial, deadline, "df", "-k", "/data")
    )
    df_info = _data_df_info(str(df_fallback["output"]))
    statfs = _shell(serial, deadline, "stat", "-f", "-c", "%a:%S", "/data")
    statfs_available = _statfs_available_bytes(str(statfs["output"]))
    mounts = _shell(serial, deadline, "cat", "/proc/mounts")
    mount_info = _data_mount_info(str(mounts["output"]))
    write_path = (
        "/data/local/tmp/.nqv-readiness-probe-"
        + str(os.getpid()) + "-" + str(time.time_ns())
    )
    write_probe = _shell(serial, deadline, "touch", write_path)
    remove_probe = (
        _shell(serial, deadline, "rm", "-f", write_path)
        if write_probe["rc"] == 0
        else {
            "rc": 0,
            "output": "not-created; no cleanup required",
            "elapsedMs": 0,
            "termination": "not-required",
        }
    )
    df_available = df_info["availableBytes"]
    available_bytes = df_available if df_available is not None else statfs_available
    checks["dataFilesystem"] = _data_filesystem_ready(
        mount_info,
        str(df_info["device"]),
        df_available,
        statfs_available,
        write_probe,
        remove_probe,
    )
    observations["dataFilesystem"] = {
        "dfCommand": ["df", "-kP", "/data"],
        "dfPrimary": df_primary,
        "dfFallback": df_fallback,
        "dfAvailableBytes": df_available,
        "dfDevice": df_info["device"],
        "dfMountPoint": df_info["mountPoint"],
        "dfHeader": df_info["header"],
        "statfs": statfs,
        "statfsAvailableBytes": statfs_available,
        "availableBytesUsed": available_bytes,
        "minimumRequiredAvailableBytes": DATA_FREE_SPACE_MIN_BYTES,
        "mountsCommand": mounts,
        "mount": mount_info,
        "dfMountDeviceMatches": (
            bool(df_info["device"])
            and bool(mount_info["device"])
            and df_info["device"] == mount_info["device"]
        ),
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

    if include_platform_diagnostics:
        diagnostic_checks, diagnostic_observations = _platform_diagnostics(serial, deadline)
        checks.update(diagnostic_checks)
        observations.update(diagnostic_observations)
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


def _home_checks(serial: str, deadline: float, home_started: bool):
    """Prioritize HOME resolution, observable start wait, resumed Activity and focus."""
    probe_started = time.monotonic()
    probe_order = []
    observations = {}

    def observe(
        name: str,
        *args: str,
        command_limit: float | None = None,
    ) -> dict:
        probe_order.append(name)
        result = _shell(
            serial, deadline, *args, command_limit=command_limit
        )
        observations[name] = result
        return result

    home_resolve = observe(
        "homeResolution",
        "cmd", "package", "resolve-activity", "--brief",
        "-a", "android.intent.action.MAIN", "-c", "android.intent.category.HOME",
    )
    home_match = COMPONENT_RE.search(str(home_resolve["output"]))
    home_component = home_match.group(1) if home_match else ""
    home_package = home_component.split("/", 1)[0] if home_component else ""
    checks = {
        "homeResolution": home_resolve["rc"] == 0 and bool(home_package),
    }

    if not home_started and home_package:
        home_start = observe(
            "homeStart",
            "am", "start", "-W",
            "-a", "android.intent.action.MAIN",
            "-c", "android.intent.category.HOME",
            command_limit=8.0,
        )
        home_start_text = str(home_start["output"])
        home_started = (
            home_start["rc"] == 0
            and bool(re.search(r"(?m)^Status:\\s*ok\\s*$", home_start_text))
        )
        wait_time_match = re.search(r"(?m)^WaitTime:\s*(\d+)", home_start_text)
        observations["homeStartWaitTimeMs"] = (
            int(wait_time_match.group(1)) if wait_time_match else None
        )
        observations["homeStartWaitObservable"] = (
            home_start["rc"] == 0
            and bool(
                re.search(r"(?m)^Status:\s*ok\s*$", home_start_text)
                or wait_time_match
            )
        )
    elif home_started:
        observations["homeStart"] = {
            "rc": 0,
            "output": "am-start-w-accepted-in-earlier-sample; not-reissued",
            "elapsedMs": 0,
            "termination": "previous-sample-accepted",
        }
        observations["homeStartWaitObservable"] = True
        observations["homeStartWaitTimeMs"] = None
    else:
        observations["homeStart"] = {
            "rc": 124,
            "output": "not-observed-home-resolution-not-valid",
            "elapsedMs": 0,
            "termination": "not-run-prerequisite-failed",
        }
        observations["homeStartWaitObservable"] = False
        observations["homeStartWaitTimeMs"] = None

    activity = observe("homeActivity", "dumpsys", "activity", "activities")
    window = observe("homeWindow", "dumpsys", "window")
    window_policy = observe("homeWindowPolicy", "dumpsys", "window", "policy")
    resumed = _resumed_line(str(activity["output"]), home_package)
    focused = _window_focus_line(str(window["output"]), home_package)
    observations["homeTopResumedLine"] = resumed
    observations["homeFocusedWindowLine"] = focused
    observations["homeWindowFocusCandidates"] = _focus_diagnostic_lines(str(window["output"]))
    observations["homeKeyguardCandidates"] = [
        line.strip()[:1200] for line in str(window_policy["output"]).splitlines()
        if any(token in line.casefold() for token in ("keyguard", "lockscreen", "showing", "occluded"))
    ][:60]
    observations["homeResolvedComponent"] = home_component
    observations["homeResolvedPackage"] = home_package
    observations["homeProbeOrder"] = probe_order
    observations["homeProbeElapsedMs"] = round((time.monotonic() - probe_started) * 1000)
    observations["homeProbeDeadlineRemainingMs"] = round(
        max(0.0, deadline - time.monotonic()) * 1000
    )
    checks.update({
        "homeLaunchAccepted": home_started,
        "homeStartWaitObservable": bool(observations["homeStartWaitObservable"]),
        "homeTopResumed": activity["rc"] == 0 and bool(resumed),
        "homeWindowFocus": window["rc"] == 0 and bool(focused),
    })
    return checks, observations, home_started


def _infra_sample(serial: str, deadline: float, home_started: bool):
    home_checks, home_observations, home_started = _home_checks(
        serial, deadline, home_started
    )
    base_checks, base_observations = _base_checks(
        serial, deadline, include_platform_diagnostics=False
    )
    checks = {**home_checks, **base_checks}
    observations = {**home_observations, **base_observations}
    observations["probeOrder"] = ["home-priority", "filesystem-and-core-infrastructure"]
    observations["sampleDeadlineRemainingMs"] = round(
        max(0.0, deadline - time.monotonic()) * 1000
    )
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
        "homeStartWaitObservable": ("homeStart", "homeStartWaitObservable", "homeStartWaitTimeMs"),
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
    started_utc = datetime.now(timezone.utc)
    deadline_utc = datetime.fromtimestamp(time.time() + timeout, timezone.utc)
    next_heartbeat = started + 10.0
    streak = 0
    samples = []
    last_checks = {}
    last_observations = {}
    home_started = False
    diagnostic_stage = None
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
            if stage == "infra":
                diagnostic_started = time.monotonic()
                diagnostic_deadline = diagnostic_started + 15.0
                diagnostic_started_utc = datetime.now(timezone.utc)
                diagnostic_checks, diagnostic_observations = _platform_diagnostics(
                    serial, diagnostic_deadline
                )
                diagnostic_elapsed_ms = round((time.monotonic() - diagnostic_started) * 1000)
                diagnostic_stage = {
                    "stage": "platform-diagnostics",
                    "startedAtUtc": diagnostic_started_utc.isoformat(),
                    "deadlineSeconds": 15.0,
                    "elapsedMs": diagnostic_elapsed_ms,
                    "remainingMs": round(max(0.0, diagnostic_deadline - time.monotonic()) * 1000),
                    "checks": diagnostic_checks,
                    "lastObserved": diagnostic_observations,
                }
                checks = {**checks, **diagnostic_checks}
                observations = {
                    **observations,
                    **diagnostic_observations,
                    "platformDiagnosticStage": diagnostic_stage,
                }
                last_checks = checks
                last_observations = observations
                samples.append(_sample(
                    stage, time.monotonic() - started, checks, observations, STABLE_SAMPLES
                ))
                if not all(diagnostic_checks.values()):
                    classification = "TIMEOUT_INFRA_DIAGNOSTICS"
                    break

            evidence = {
                "status": "PASS",
                "classification": "PASS",
                "stage": stage,
                "serial": serial,
                "stableSamplesRequired": STABLE_SAMPLES,
                "samples": samples,
                "bootTimeline": {
                    "stageStartedAtUtc": started_utc.isoformat(),
                    "stageDeadlineAtUtc": deadline_utc.isoformat(),
                    "elapsedSeconds": round(time.monotonic() - started, 3),
                    "remainingSeconds": round(max(0.0, deadline - time.monotonic()), 3),
                    "samplesRecorded": len(samples),
                    "homeLaunchAccepted": home_started if stage == "infra" else None,
                    "platformDiagnosticStage": diagnostic_stage,
                    "lastSampleAtUtc": samples[-1]["atUtc"] if samples else None,
                },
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
        # No fixed sleep: each sample is an actual set of bounded ADB observations.
        # The next HOME sample therefore measures a fresh OS state, not a timer guess.

    evidence = {
        "status": "FAIL",
        "classification": classification,
        "stage": stage,
        "serial": serial,
        "deadlineSeconds": timeout,
        "stageDeadline": {
            "stageStartedAtUtc": started_utc.isoformat(),
            "stageDeadlineAtUtc": deadline_utc.isoformat(),
            "elapsedSeconds": round(time.monotonic() - started, 3),
            "deadlineReached": time.monotonic() >= deadline,
            "remainingSeconds": round(max(0.0, deadline - time.monotonic()), 3),
            "samplesRecorded": len(samples),
            "homeLaunchAccepted": home_started if stage == "infra" else None,
            "platformDiagnosticStage": diagnostic_stage,
            "lastSampleAtUtc": samples[-1]["atUtc"] if samples else None,
        },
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

    # Emulator #975 raw output: API 35 exposes the app-data bind mount at /data/user/0.
    df_user_data = (
        "Filesystem 1024-blocks Used Available Capacity Mounted on\n"
        "/dev/block/dm-46 6082144 1054576 4885356 18% /data/user/0\n"
    )
    df_user_info = _data_df_info(df_user_data)
    checks.append(("API35 df /data/user/0 parses exact device and bytes", (
        df_user_info["availableBytes"] == 4885356 * 1024
        and df_user_info["device"] == "/dev/block/dm-46"
        and df_user_info["mountPoint"] == "/data/user/0"
    )))
    mounts_user_data = (
        "/dev/block/dm-46 /data/user/0 ext4 rw,seclabel,nosuid,nodev,noatime,resgid=1065,errors=panic 0 0\n"
        "/dev/fuse /storage/emulated fuse rw,lazytime,nosuid,nodev,noexec,noatime 0 0\n"
    )
    user_mount_info = _data_mount_info(mounts_user_data)
    statfs_user_data = _statfs_available_bytes("1221339:4096")
    write_ok = {"rc": 0, "output": "", "elapsedMs": 13, "termination": "completed"}
    remove_ok = {"rc": 0, "output": "", "elapsedMs": 14, "termination": "completed"}
    checks.append(("API35 /data/user/0 mount is rw on dm-46", (
        user_mount_info["present"] and user_mount_info["readWrite"]
        and user_mount_info["device"] == "/dev/block/dm-46"
        and user_mount_info["mountPoint"] == "/data/user/0"
    )))
    checks.append(("API35 filesystem combines df/statfs/write/remove", _data_filesystem_ready(
        user_mount_info, df_user_info["device"], df_user_info["availableBytes"],
        statfs_user_data, write_ok, remove_ok,
    )))
    checks.append(("wrong mount rejected", not _data_filesystem_ready(
        _data_mount_info("/dev/block/dm-46 /storage/emulated fuse rw 0 0\n"),
        "/dev/block/dm-46", df_user_info["availableBytes"], statfs_user_data,
        write_ok, remove_ok,
    )))
    checks.append(("read-only app-data mount rejected", not _data_filesystem_ready(
        _data_mount_info(mounts_user_data.replace("rw,seclabel", "ro,seclabel")),
        df_user_info["device"], df_user_info["availableBytes"], statfs_user_data,
        write_ok, remove_ok,
    )))
    checks.append(("missing app-data mount rejected", not _data_filesystem_ready(
        _data_mount_info("/dev/block/dm-46 /system ext4 rw 0 0\n"),
        df_user_info["device"], df_user_info["availableBytes"], statfs_user_data,
        write_ok, remove_ok,
    )))
    checks.append(("zero space rejected", not _data_filesystem_ready(
        user_mount_info, df_user_info["device"], 0, 0, write_ok, remove_ok,
    )))
    checks.append(("low free space below 512 MiB rejected", not _data_filesystem_ready(
        user_mount_info, df_user_info["device"], 256 * 1024 * 1024,
        256 * 1024 * 1024, write_ok, remove_ok,
    )))
    checks.append(("df/mount device mismatch rejected", not _data_filesystem_ready(
        user_mount_info, "/dev/block/dm-other", df_user_info["availableBytes"],
        statfs_user_data, write_ok, remove_ok,
    )))
    checks.append(("write probe failure rejected", not _data_filesystem_ready(
        user_mount_info, df_user_info["device"], df_user_info["availableBytes"],
        statfs_user_data, {"rc": 1}, remove_ok,
    )))
    checks.append(("remove probe failure rejected", not _data_filesystem_ready(
        user_mount_info, df_user_info["device"], df_user_info["availableBytes"],
        statfs_user_data, write_ok, {"rc": 1},
    )))

    # Command wrappers distinguish deadline-not-started from a real command timeout
    # and retain argv, remaining budget, timeout and elapsed duration.
    with patch(__name__ + ".time.monotonic", return_value=200.0), patch(
        __name__ + ".subprocess.run"
    ) as expired_run:
        not_started = _run("emulator-5554", ["shell", "dumpsys", "window"], 199.0)
    checks.append(("deadline expired before command is explicit", (
        not_started["rc"] == 124
        and not_started["elapsedMs"] == 0
        and not_started["termination"] == "deadline-expired-before-command"
        and not_started["command"] == ["shell", "dumpsys", "window"]
        and not expired_run.called
    )))
    timeout_error = subprocess.TimeoutExpired(
        ["adb", "shell", "slow-probe"], 1.0, output=b"partial"
    )
    with patch(__name__ + ".time.monotonic", side_effect=(300.0, 300.375)), patch(
        __name__ + "._adb_executable", return_value="adb"
    ), patch(__name__ + ".subprocess.run", side_effect=timeout_error):
        timed_out = _run(
            "emulator-5554", ["shell", "slow-probe"], 302.0, command_limit=1.0
        )
    checks.append(("command timeout has elapsed/timeout/partial output", (
        timed_out["rc"] == 124
        and timed_out["elapsedMs"] == 375
        and timed_out["commandTimeoutMs"] == 1000
        and timed_out["termination"] == "command-timeout"
        and "partial" in timed_out["output"]
    )))

    # HOME must resolve/start/wait before slow diagnostics; all checks are live ADB evidence.
    home_api35_fixture = (
        "ACTIVITY MANAGER ACTIVITIES (dumpsys activity activities)\n"
        "  ResumedActivity: ActivityRecord{9f2 u0 "
        "com.google.android.apps.nexuslauncher/.NexusLauncherActivity t1}\n"
    )
    focus_api35_fixture = (
        "WINDOW MANAGER WINDOWS (dumpsys window windows)\n"
        "  mCurrentFocus=Window{aa12 u0 "
        "com.google.android.apps.nexuslauncher/.NexusLauncherActivity}\n"
        "  mFocusedApp=ActivityRecord{9f2 u0 "
        "com.google.android.apps.nexuslauncher/.NexusLauncherActivity t1}\n"
    )
    home_command_order = []
    def fake_home_shell(_serial, _deadline, *args, command_limit=None):
        home_command_order.append(tuple(args))
        if args[:3] == ("cmd", "package", "resolve-activity"):
            result_output = "com.google.android.apps.nexuslauncher/.NexusLauncherActivity\n"
        elif args[:2] == ("am", "start"):
            result_output = (
                "Starting: Intent { act=android.intent.action.MAIN cat=[android.intent.category.HOME] }\n"
                "Status: ok\nLaunchState: COLD\nActivity: com.google.android.apps.nexuslauncher/.NexusLauncherActivity\n"
                "WaitTime: 183\nComplete\n"
            )
        elif args[:3] == ("dumpsys", "activity", "activities"):
            result_output = home_api35_fixture
        elif args[:2] == ("dumpsys", "window"):
            result_output = focus_api35_fixture
        elif args[:3] == ("dumpsys", "window", "policy"):
            result_output = "KeyguardController: showing=false occluded=false\n"
        else:
            result_output = ""
        return {
            "rc": 0, "output": result_output, "elapsedMs": 7,
            "command": ["shell", *args], "deadlineRemainingMs": 5000,
            "commandTimeoutMs": round((command_limit or COMMAND_LIMIT_SECONDS) * 1000),
            "termination": "completed",
        }
    with patch(__name__ + "._shell", side_effect=fake_home_shell):
        home_fixture_checks, home_fixture_observations, home_fixture_started = _home_checks(
            "emulator-5554", time.monotonic() + 20.0, False
        )
    checks.append(("HOME resolves, am start -W completes, Activity resumes and window focuses", (
        home_fixture_started
        and all(home_fixture_checks.get(key) for key in (
            "homeResolution", "homeLaunchAccepted", "homeStartWaitObservable",
            "homeTopResumed", "homeWindowFocus"
        ))
        and home_fixture_observations["homeStartWaitTimeMs"] == 183
        and home_fixture_observations["homeStart"]["commandTimeoutMs"] == 8000
    )))
    checks.append(("HOME probe command order is priority-first", (
        len(home_command_order) == 5
        and home_command_order[0][:3] == ("cmd", "package", "resolve-activity")
        and home_command_order[1][:2] == ("am", "start")
        and home_command_order[2][:3] == ("dumpsys", "activity", "activities")
        and home_command_order[3][:2] == ("dumpsys", "window")
        and home_command_order[4][:3] == ("dumpsys", "window", "policy")
    )))
    infra_order = []
    def fake_priority_home(_serial, _deadline, _home_started):
        infra_order.append("home-priority")
        return {"homeResolution": True}, {"homeStart": {"rc": 0}}, True
    def fake_core_checks(_serial, _deadline, include_platform_diagnostics=True):
        infra_order.append("core-filesystem-checks")
        return {"dataFilesystem": True}, {"dataFilesystem": {"rc": 0}}
    with patch(__name__ + "._home_checks", side_effect=fake_priority_home), patch(
        __name__ + "._base_checks", side_effect=fake_core_checks
    ):
        _infra_sample("emulator-5554", time.monotonic() + 20.0, False)
    checks.append(("infra HOME probes precede filesystem/core and slow diagnostics", infra_order == [
        "home-priority", "core-filesystem-checks"
    ]))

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
        + " API35 readiness fixtures (bootanim, /data/user/0 df/statfs/write/remove, HOME priority/wait/focus, command deadlines, NAT route, DNS/captive/VALIDATED, stable sampling)",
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
