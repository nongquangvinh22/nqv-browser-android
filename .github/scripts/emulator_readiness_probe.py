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


OUTPUT_LIMIT_CHARS = 14000
OUTPUT_HEAD_CHARS = 9500
OUTPUT_TAIL_CHARS = OUTPUT_LIMIT_CHARS - OUTPUT_HEAD_CHARS
INFRA_HOME_BUDGET_SECONDS = 12.0
INFRA_COMMAND_LIMIT_SECONDS = 0.9
NETWORK_ROUTE_COMMAND_LIMIT_SECONDS = 1.2
NETWORK_PROPERTY_COMMAND_LIMIT_SECONDS = 0.75
NETWORK_DNS_COMMAND_LIMIT_SECONDS = 4.5
NETWORK_CONNECTIVITY_COMMAND_LIMIT_SECONDS = 2.5
# One batched adb shell reads all route/resolver evidence. Five sequential
# adb spawns per sample made three stable samples unfundable inside the
# 15s network gate on a slow emulator (attempt_count=2, TIMEOUT_NETWORK
# even with a live route/DNS), so the batch shares one bounded spawn.
NETWORK_ROUTE_RESOLVER_BATCH_LIMIT_SECONDS = 2.5
# A network sample may not start unless its fair slice can fund the batch,
# one DNS lookup and the connectivity read; slices are recomputed from the
# samples still needed so one slow sample cannot starve the stable streak.
NETWORK_MIN_SAMPLE_SLICE_SECONDS = 2.0
NETWORK_SAMPLE_BACKOFF_SECONDS = 0.25
HOME_RESOLVE_COMMAND_LIMIT_SECONDS = 0.8
HOME_START_COMMAND_LIMIT_SECONDS = 2.5
HOME_POLICY_COMMAND_LIMIT_SECONDS = 0.5
HOME_KEYEVENT_COMMAND_LIMIT_SECONDS = 0.5
HOME_STATE_COMMAND_LIMIT_SECONDS = 0.9
HOME_INPUT_COMMAND_LIMIT_SECONDS = 0.9
NEXUS_LAUNCHER_PACKAGE = "com.google.android.apps.nexuslauncher"
# HOME dumps are large; bound full samples and progressively space failed observations.
HOME_MAX_FULL_SAMPLES = 4
# One additional HOME sample is reserved only after a confirmed, successful
# Nexus Launcher ANR clear/restart. It uses the unchanged HOME deadline,
# sample reserve and backoff; it does not extend the phase budget.
HOME_ANR_EXTRA_STABILITY_SAMPLES = 1
HOME_SAMPLE_BACKOFF_SECONDS = (0.35, 0.75, 1.15)
HOME_ANR_RECOVERY_BUDGET_SECONDS = 4.0
HOME_ANR_SELF_CLEAR_INTERVALS_SECONDS = (0.20, 0.45)
HOME_ANR_STATUS_COMMAND_LIMIT_SECONDS = 0.75
HOME_ANR_ACTION_COMMAND_LIMIT_SECONDS = 0.9
HOME_DUMP_OUTPUT_LIMIT_CHARS = 48000
HOME_DUMP_OUTPUT_HEAD_CHARS = 24000
# Reserve the worst-case first HOME sample, including one bounded keyguard
# dismissal, optional MENU fallback, and a fresh post-dismissal owner snapshot.
HOME_FIRST_SAMPLE_RESERVE_SECONDS = (
    HOME_RESOLVE_COMMAND_LIMIT_SECONDS
    + HOME_START_COMMAND_LIMIT_SECONDS
    + (4 * HOME_STATE_COMMAND_LIMIT_SECONDS)
    + (2 * HOME_INPUT_COMMAND_LIMIT_SECONDS)
    + (3 * HOME_POLICY_COMMAND_LIMIT_SECONDS)
    + (3 * HOME_KEYEVENT_COMMAND_LIMIT_SECONDS)
    + 0.2
)
# Once the first sample is complete, no second keyguard dismissal is attempted.
HOME_NEXT_SAMPLE_RESERVE_SECONDS = (
    (2 * HOME_STATE_COMMAND_LIMIT_SECONDS)
    + HOME_INPUT_COMMAND_LIMIT_SECONDS
    + HOME_POLICY_COMMAND_LIMIT_SECONDS
    + 0.2
)


def _infra_phase_deadlines(
    stage_started: float,
    stage_deadline: float,
    home_budget_seconds: float = INFRA_HOME_BUDGET_SECONDS,
) -> tuple[float, float]:
    total_budget = max(0.0, stage_deadline - stage_started)
    bounded_home_budget = min(home_budget_seconds, total_budget * 0.40)
    return min(stage_deadline, stage_started + bounded_home_budget), stage_deadline


def _next_stable_streak(current: int, checks: dict, sample_complete: bool) -> int:
    return current + 1 if checks and all(checks.values()) and sample_complete else 0


def _home_sample_reserve_seconds(home_state: dict) -> float:
    """Do not start a sample unless all mandatory HOME observations can finish."""
    return (
        HOME_NEXT_SAMPLE_RESERVE_SECONDS
        if home_state.get("homeObservationSampleCompleted")
        else HOME_FIRST_SAMPLE_RESERVE_SECONDS
    )


def _home_sample_can_start(deadline: float, now: float, home_state: dict) -> bool:
    return deadline - now >= _home_sample_reserve_seconds(home_state)


def _bounded_output(
    output: str,
    limit: int = OUTPUT_LIMIT_CHARS,
    head_limit: int = OUTPUT_HEAD_CHARS,
) -> str:
    text = str(output or "").strip()
    if len(text) <= limit:
        return text

    # The omission marker is part of the limit, not extra text appended after it.
    omitted = max(0, len(text) - limit)
    marker = ""
    payload_limit = limit
    for _ in range(3):
        marker = (
            "\n...[readiness output truncated; omitted "
            + str(omitted) + " characters]...\n"
        )
        payload_limit = max(0, limit - len(marker))
        omitted = max(0, len(text) - payload_limit)
    marker = (
        "\n...[readiness output truncated; omitted "
        + str(omitted) + " characters]...\n"
    )
    payload_limit = max(0, limit - len(marker))
    head = min(head_limit, max(0, payload_limit - 1))
    tail = payload_limit - head
    bounded = text[:head] + marker + (text[-tail:] if tail else "")
    return bounded[:limit]


def _project_focus_dump(
    args: list[str], output: str
) -> tuple[str | None, dict | None]:
    """Project exact display-0 focus/resume records before bounding large dumpsys output."""
    command = tuple(args)
    raw_text = str(output or "")
    lines = raw_text.splitlines()

    if command == ("shell", "dumpsys", "window", "displays"):
        name = "window-display-focus-fields-v2"
        display_header = re.compile(
            r"^\s*Display:\s*mDisplayId\s*=\s*(\d+)\b",
            re.IGNORECASE,
        )
        focus_field = re.compile(
            r"^\s*(?:mCurrentFocus|mFocusedApp|mFocusedWindow|FocusedWindow)\s*[:=]",
            re.IGNORECASE,
        )
        display_ids = []
        selected = []
        active_display = None
        display_zero_sections = 0
        for line in lines:
            header = display_header.match(line)
            if header:
                active_display = int(header.group(1))
                display_ids.append(active_display)
                if active_display == 0:
                    display_zero_sections += 1
                    selected.append(line.rstrip())
                continue
            if active_display == 0 and focus_field.match(line):
                selected.append(line.rstrip())

        # Duplicate default-display sections are ambiguous: retain metadata,
        # but do not publish fields from an ambiguous source.
        if display_zero_sections != 1:
            selected = []
        return "\n".join(selected), {
            "name": name,
            "sourceChars": len(raw_text),
            "sourceLines": len(lines),
            "targetDisplayId": 0,
            "displayIds": sorted(set(display_ids)),
            "targetDisplaySections": display_zero_sections,
            "selectedLines": len(selected),
        }

    if command == ("shell", "dumpsys", "activity", "activities"):
        name = "activity-resumed-fields-v1"
        pattern = re.compile(
            r"^\s*(?:topResumedActivity|mTopResumedActivity|"
            r"mResumedActivity|ResumedActivity)\s*[:=]",
            re.IGNORECASE,
        )
        selected = [
            line.rstrip() for line in lines
            if pattern.match(line)
        ]
        return "\n".join(selected), {
            "name": name,
            "sourceChars": len(raw_text),
            "sourceLines": len(lines),
            "selectedLines": len(selected),
        }

    if command == ("shell", "dumpsys", "input"):
        name = "input-focused-windows-display-0-v2"
        marker = re.compile(
            r"^\s*FocusedWindows?\s*:\s*(.*?)\s*$",
            re.IGNORECASE,
        )
        direct_focus = re.compile(
            r"^\s*(?:FocusedWindow|Focused\s+Window|Input\s+Focus)\s*[:=]",
            re.IGNORECASE,
        )
        display_id_pattern = re.compile(r"\bdisplayId\s*=\s*(\d+)\b", re.IGNORECASE)

        def display_zero_owner(line: str) -> bool:
            display_match = display_id_pattern.search(line)
            return (
                display_match is not None
                and int(display_match.group(1)) == 0
                and COMPONENT_RE.search(line) is not None
            )

        selected_indexes: set[int] = set()
        focused_windows_sections = 0
        ignored_other_display_lines = 0
        index = 0
        while index < len(lines):
            line = lines[index]
            header = marker.match(line)
            if header:
                focused_windows_sections += 1
                selected_indexes.add(index)
                if display_zero_owner(line):
                    index += 1
                    continue
                header_indent = len(line) - len(line.lstrip())
                cursor = index + 1
                while cursor < len(lines):
                    candidate = lines[cursor]
                    if candidate.strip():
                        candidate_indent = len(candidate) - len(candidate.lstrip())
                        if candidate_indent <= header_indent:
                            break
                        if display_zero_owner(candidate):
                            selected_indexes.add(cursor)
                        elif display_id_pattern.search(candidate):
                            ignored_other_display_lines += 1
                    cursor += 1
                index = cursor
                continue
            if direct_focus.match(line):
                if display_zero_owner(line):
                    selected_indexes.add(index)
                elif display_id_pattern.search(line):
                    ignored_other_display_lines += 1
            index += 1

        selected = [lines[index].rstrip() for index in sorted(selected_indexes)]
        return "\n".join(selected), {
            "name": name,
            "sourceChars": len(raw_text),
            "sourceLines": len(lines),
            "targetDisplayId": 0,
            "focusedWindowsSections": focused_windows_sections,
            "ignoredOtherDisplayLines": ignored_other_display_lines,
            "selectedLines": len(selected),
        }

    return None, None


def _run(
    serial: str,
    args: list[str],
    deadline: float,
    command_limit: float | None = None,
    output_limit: int | None = None,
    output_head_limit: int | None = None,
) -> dict:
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
        raw_output = result.stdout or ""
        if isinstance(raw_output, bytes):
            raw_output = raw_output.decode("utf-8", "replace")
        projected_output, projection = _project_focus_dump(args, str(raw_output))
        captured_output = raw_output if projected_output is None else projected_output
        record = {
            **metadata,
            "rc": result.returncode,
            "output": _bounded_output(
                captured_output,
                limit=OUTPUT_LIMIT_CHARS if output_limit is None else output_limit,
                head_limit=OUTPUT_HEAD_CHARS if output_head_limit is None else output_head_limit,
            ),
            "elapsedMs": round((time.monotonic() - started) * 1000),
            "termination": "completed",
        }
        if projection is not None:
            record["outputProjection"] = projection
        return record
    except subprocess.TimeoutExpired as error:
        output = error.stdout or ""
        if isinstance(output, bytes):
            output = output.decode("utf-8", "replace")
        projected_output, projection = _project_focus_dump(args, str(output))
        captured_output = str(output) if projected_output is None else projected_output
        record = {
            **metadata,
            "rc": 124,
            "output": _bounded_output(
                captured_output,
                limit=OUTPUT_LIMIT_CHARS if output_limit is None else output_limit,
                head_limit=OUTPUT_HEAD_CHARS if output_head_limit is None else output_head_limit,
            ) + " command-timeout",
            "elapsedMs": round((time.monotonic() - started) * 1000),
            "termination": "command-timeout",
        }
        if projection is not None:
            record["outputProjection"] = projection
        return record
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
    output_limit: int | None = None,
    output_head_limit: int | None = None,
) -> dict:
    run_options = {"command_limit": command_limit}
    # Keep existing probe mocks/callers source-compatible: opt into extended raw
    # capture only when HOME explicitly supplies non-default output bounds.
    if output_limit is not None:
        run_options["output_limit"] = output_limit
    if output_head_limit is not None:
        run_options["output_head_limit"] = output_head_limit
    return _run(serial, ["shell", *args], deadline, **run_options)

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


def _component_package(value: str) -> str:
    match = COMPONENT_RE.search(value)
    return match.group(1).split("/", 1)[0] if match else ""


def _normalize_component(component: str) -> str:
    match = COMPONENT_RE.fullmatch(component.strip())
    if not match:
        return ""
    package, activity = match.group(1).split("/", 1)
    if activity.startswith("."):
        activity = package + activity
    return package + "/" + activity


def _resolved_home_component(output: str) -> str:
    """Accept one unambiguous component-only line; ignore diagnostic noise."""
    components = []
    for line in output.splitlines():
        candidate = line.strip().lstrip("\ufeff")
        if COMPONENT_RE.fullmatch(candidate):
            normalized = _normalize_component(candidate)
            if normalized and normalized not in components:
                components.append(normalized)
    return components[0] if len(components) == 1 else ""


def _started_component(output: str) -> str:
    """Parse and preserve the Activity field emitted by am start -W."""
    components = {}
    for line in output.splitlines():
        match = re.match(r"^\s*Activity:\s*(.*?)\s*$", line, re.IGNORECASE)
        if match:
            reported = match.group(1).strip()
            normalized = _normalize_component(reported)
            if normalized:
                components.setdefault(normalized, reported)
    return next(iter(components.values())) if len(components) == 1 else ""


def _resumed_line(dump: str, package: str) -> str:
    # Accept the API 35 ResumedActivity key and known older top-resumed aliases.
    markers = (
        "ResumedActivity", "mResumedActivity",
        "topResumedActivity", "mTopResumedActivity",
    )
    marker_pattern = "|".join(re.escape(marker) for marker in markers)
    pattern = re.compile(
        r"^\s*(?:" + marker_pattern + r")\s*[:=]\s*(.*?)\s*$",
        re.IGNORECASE,
    )
    for line in dump.splitlines():
        match = pattern.match(line)
        if match and _component_package(match.group(1)) == package:
            return line.strip()
    return ""


def _focus_window_records(dump: str) -> list[tuple[str, str, str]]:
    pattern = re.compile(
        r"^\s*(mCurrentFocus|mFocusedWindow|FocusedWindow)\s*[:=]\s*(.*?)\s*$",
        re.IGNORECASE,
    )
    records = []
    for line in dump.splitlines():
        match = pattern.match(line)
        if match:
            records.append((match.group(1), match.group(2).strip(), line.strip()))
    return records


def _focused_app_records(dump: str) -> list[tuple[str, str, str]]:
    pattern = re.compile(r"^\s*(mFocusedApp)\s*[:=]\s*(.*?)\s*$", re.IGNORECASE)
    records = []
    for line in dump.splitlines():
        match = pattern.match(line)
        if match:
            records.append((match.group(1), match.group(2).strip(), line.strip()))
    return records


def _focused_app_line(dump: str, package: str) -> str:
    records = _focused_app_records(dump)
    if not records or any(_component_package(value) != package for _, value, _ in records):
        return ""
    return records[0][2]


def _window_focus_line(dump: str, package: str) -> str:
    # A real focused-window record is mandatory. Explicit null/other-app focus
    # cannot be overridden by a matching mFocusedApp diagnostic.
    records = _focus_window_records(dump)
    if not records or any(_component_package(value) != package for _, value, _ in records):
        return ""
    app_records = _focused_app_records(dump)
    if app_records and any(_component_package(value) != package for _, value, _ in app_records):
        return ""
    return records[0][2]


def _current_focus_anr_record(dump: str) -> dict | None:
    """Recognize an ANR only when it is the current focused window on display 0."""
    for field, value, line in _focus_window_records(dump):
        if field.casefold() != "mcurrentfocus":
            continue
        match = re.search(
            r"\bApplication\s+Not\s+Responding\s*:\s*([A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+)\b",
            value,
            re.IGNORECASE,
        )
        if match:
            return {"field": field, "package": match.group(1), "value": value, "line": line}
    return None


def _capture_home_anr_diagnostics(serial: str, deadline: float, package: str) -> dict:
    """Take one bounded logcat and launcher process/CPU snapshot after a confirmed ANR."""
    evidence = {
        "capturedAtUtc": datetime.now(timezone.utc).isoformat(),
        "package": package,
        "commands": {},
    }
    evidence["commands"]["logcatAnr"] = _shell(
        serial, deadline, "logcat", "-d", "-b", "main", "-b", "system", "-b", "crash",
        "-v", "threadtime", "-t", "450", "-s",
        "ActivityManager:V", "ActivityTaskManager:V",
        "InputDispatcher:V", "WindowManager:V", "AndroidRuntime:E",
        command_limit=0.9, output_limit=10000, output_head_limit=6500,
    )
    pid = _shell(
        serial, deadline, "pidof", "-s", package,
        command_limit=0.45, output_limit=1000, output_head_limit=1000,
    )
    evidence["commands"]["launcherPid"] = pid
    match = re.search(r"(?m)^\s*(\d+)\s*$", str(pid.get("output", "")))
    if pid.get("rc") == 0 and match:
        evidence["commands"]["launcherProcessCpu"] = _shell(
            serial, deadline, "ps", "-p", match.group(1),
            "-o", "PID,PPID,STAT,%CPU,%MEM,ARGS",
            command_limit=0.65, output_limit=2500, output_head_limit=2500,
        )
    else:
        evidence["commands"]["launcherProcessCpu"] = {
            "rc": None,
            "termination": "not-run-no-verified-launcher-pid",
            "pidLookupRc": pid.get("rc"),
        }
    return evidence


def _home_anr_window_status(serial: str, deadline: float) -> dict:
    """Poll only WindowManager's compact display-0 projection during recovery."""
    command = _shell(
        serial, deadline, "dumpsys", "window", "displays",
        command_limit=HOME_ANR_STATUS_COMMAND_LIMIT_SECONDS,
        output_limit=4000, output_head_limit=4000,
    )
    return {
        "command": command,
        "currentFocusAnr": _current_focus_anr_record(str(command.get("output", ""))),
    }


def _recover_nexus_launcher_anr(
    serial: str,
    deadline: float,
    home_package: str,
    anr_record: dict,
    home_state: dict,
) -> dict:
    """Conditionally recover one confirmed Nexus Launcher ANR; never clear app data."""
    started = time.monotonic()
    recovery_deadline = min(deadline, started + HOME_ANR_RECOVERY_BUDGET_SECONDS)
    history = home_state.setdefault("homeAnrRecoveryHistory", [])
    result = {
        "trigger": "display-0-mCurrentFocus-Application-Not-Responding",
        "package": home_package,
        "maxForceStopRestartAttempts": 1,
        "attempts": [],
    }

    def finish(status: str) -> dict:
        result["status"] = status
        result["elapsedMs"] = round((time.monotonic() - started) * 1000)
        result["finishedAtUtc"] = datetime.now(timezone.utc).isoformat()
        history.append(result)
        home_state["homeAnrRecovery"] = result
        return result

    if home_package != NEXUS_LAUNCHER_PACKAGE or anr_record.get("package") != NEXUS_LAUNCHER_PACKAGE:
        return finish("not-eligible-package-mismatch")
    if int(home_state.get("homeAnrRestartAttempts", 0)) >= 1:
        return finish("exhausted-restart-limit-already-used")

    # Two state observations allow an ANR dialog to disappear naturally.
    # These polls avoid the much larger InputDispatcher dump entirely.
    for index, interval in enumerate(HOME_ANR_SELF_CLEAR_INTERVALS_SECONDS, start=1):
        remaining = recovery_deadline - time.monotonic()
        if remaining <= 0.05:
            return finish("unverified-recovery-budget-expired")
        wait_seconds = min(interval, max(0.0, remaining - 0.05))
        if wait_seconds:
            time.sleep(wait_seconds)
        status = _home_anr_window_status(serial, recovery_deadline)
        result["attempts"].append({
            "kind": "self-clear-observation",
            "index": index,
            "waitMs": round(wait_seconds * 1000),
            "windowStatus": status,
            "atUtc": datetime.now(timezone.utc).isoformat(),
        })
        command = status["command"]
        if command.get("rc") != 0 or command.get("termination") != "completed":
            return finish("unverified-self-clear-observation")
        current = status["currentFocusAnr"]
        if current is None:
            return finish("self-cleared-or-focus-transitioned")
        if current.get("package") != NEXUS_LAUNCHER_PACKAGE:
            return finish("unexpected-anr-owner-during-recovery")

    # Restart only after both observations confirm this exact ANR still owns focus.
    home_state["homeAnrRestartAttempts"] = int(home_state.get("homeAnrRestartAttempts", 0)) + 1
    force_stop = _shell(
        serial, recovery_deadline, "am", "force-stop", NEXUS_LAUNCHER_PACKAGE,
        command_limit=HOME_ANR_ACTION_COMMAND_LIMIT_SECONDS,
        output_limit=2000, output_head_limit=2000,
    )
    result["attempts"].append({
        "kind": "targeted-force-stop",
        "attempt": home_state["homeAnrRestartAttempts"],
        "command": force_stop,
        "atUtc": datetime.now(timezone.utc).isoformat(),
    })
    if force_stop.get("rc") != 0 or force_stop.get("termination") != "completed":
        return finish("force-stop-command-failed")

    start = _shell(
        serial, recovery_deadline,
        "am", "start", "-W", "-a", "android.intent.action.MAIN",
        "-c", "android.intent.category.HOME",
        command_limit=HOME_START_COMMAND_LIMIT_SECONDS,
        output_limit=3000, output_head_limit=3000,
    )
    start_text = str(start.get("output", ""))
    component = _started_component(start_text)
    status_ok = bool(re.search(r"(?im)^\s*Status:\s*ok\s*$", start_text))
    topmost = bool(re.search(
        r"(?im)^\s*Warning:\s*Activity not started, intent has been delivered to currently running top-most instance\.?\s*$",
        start_text,
    ))
    wait_match = re.search(r"(?im)^\s*WaitTime:\s*(\d+)\s*$", start_text)
    start_ok = (
        start.get("rc") == 0 and start.get("termination") == "completed"
        and (status_ok or topmost) and wait_match is not None
        and bool(re.search(r"(?im)^\s*Complete\s*$", start_text))
        and bool(component)
        and _normalize_component(component) == _normalize_component(str(home_state.get("homeComponent", "")))
    )
    result["attempts"].append({
        "kind": "targeted-home-restart",
        "command": start,
        "reportedComponent": component,
        "waitTimeMs": int(wait_match.group(1)) if wait_match else None,
        "accepted": start_ok,
        "atUtc": datetime.now(timezone.utc).isoformat(),
    })
    if not start_ok:
        return finish("launcher-restart-not-accepted")

    remaining = recovery_deadline - time.monotonic()
    if remaining <= 0.05:
        return finish("unverified-post-restart-observation")
    wait_seconds = min(0.25, max(0.0, remaining - 0.05))
    if wait_seconds:
        time.sleep(wait_seconds)
    post = _home_anr_window_status(serial, recovery_deadline)
    result["attempts"].append({
        "kind": "post-restart-anr-observation",
        "waitMs": round(wait_seconds * 1000),
        "windowStatus": post,
        "atUtc": datetime.now(timezone.utc).isoformat(),
    })
    command = post["command"]
    if command.get("rc") != 0 or command.get("termination") != "completed":
        return finish("unverified-post-restart-observation")
    current = post["currentFocusAnr"]
    if current and current.get("package") == NEXUS_LAUNCHER_PACKAGE:
        return finish("exhausted-anr-persists-after-restart")
    if current:
        return finish("unexpected-anr-owner-after-restart")
    return finish("restarted-anr-overlay-cleared")


def _home_sample_backoff_seconds(sample_index: int) -> float:
    if sample_index <= 0:
        return 0.0
    return HOME_SAMPLE_BACKOFF_SECONDS[min(sample_index - 1, len(HOME_SAMPLE_BACKOFF_SECONDS) - 1)]


def _home_anr_recovery_failure_classification(status: str) -> str:
    if status in (
        "exhausted-restart-limit-already-used",
        "exhausted-anr-persists-after-restart",
    ):
        return "FAIL_HOME_ANR_RECOVERY_EXHAUSTED"
    if status == "unexpected-anr-owner-during-recovery":
        return "FAIL_HOME_UNEXPECTED_ANR"
    if status in (
        "self-cleared-or-focus-transitioned",
        "restarted-anr-overlay-cleared",
    ):
        return ""
    return "FAIL_HOME_ANR_RECOVERY_UNVERIFIED"


def _home_sample_limit(home_state: dict) -> int:
    """Allow one final stable HOME sample only after verified ANR overlay clearance."""
    recovery = home_state.get("homeAnrRecovery")
    status = recovery.get("status") if isinstance(recovery, dict) else None
    if status in ("self-cleared-or-focus-transitioned", "restarted-anr-overlay-cleared"):
        return HOME_MAX_FULL_SAMPLES + HOME_ANR_EXTRA_STABILITY_SAMPLES
    return HOME_MAX_FULL_SAMPLES


def _infra_stability_failure_classification(
    home_streak: int,
    core_streak: int,
    home_samples: int,
    home_sample_limit: int,
    home_deadline_remaining: float,
    core_deadline_remaining: float,
) -> str:
    """Name the exact incomplete phase; a per-sample complete flag is not a phase pass."""
    if home_streak < STABLE_SAMPLES:
        if home_deadline_remaining <= 0:
            return "TIMEOUT_INFRA_HOME"
        if home_samples >= home_sample_limit:
            return "FAIL_HOME_STABILITY_SAMPLE_LIMIT"
        return "FAIL_HOME_STABILITY_RESERVE_EXHAUSTED"
    if core_streak < STABLE_SAMPLES:
        if core_deadline_remaining <= 0:
            return "TIMEOUT_INFRA_CORE"
        return "FAIL_CORE_STABILITY_INCOMPLETE"
    return ""


def _keyguard_showing(dump: str) -> bool | None:
    """Parse explicit keyguard booleans across API 35 policy-dump layouts."""
    lines = dump.splitlines()
    direct_state_pattern = re.compile(
        r"\b(?:m?keyguardshowing|m?keyguardisshowing|m?showinglockscreen)\s*[:=]\s*(true|false)\b",
        re.IGNORECASE,
    )
    scoped_state_pattern = re.compile(
        r"\b(?:m?isshowing|m?showing)\s*[:=]\s*(true|false)\b",
        re.IGNORECASE,
    )
    states = []
    for index, line in enumerate(lines):
        states.extend(
            match.group(1).casefold() == "true"
            for match in direct_state_pattern.finditer(line)
        )
        if "keyguard" in line.casefold() or "lockscreen" in line.casefold():
            # Older policy dumps put generic showing fields beneath a
            # keyguard delegate or monitor on following lines.
            for candidate in lines[index:min(len(lines), index + 8)]:
                states.extend(
                    match.group(1).casefold() == "true"
                    for match in scoped_state_pattern.finditer(candidate)
                )
    if not states:
        return None
    # A positive showing observation wins contradictory vendor fields.
    return any(states)

def _focus_diagnostic_lines(dump: str) -> list[str]:
    markers = (
        "resumedactivity", "topresumedactivity", "mcurrentfocus",
        "mfocusedwindow", "mfocusedapp", "focusedwindow", "focusedwindows", "display: mdisplayid=",
        "application not responding", "keyguard", "lockscreen", "showinglockscreen", "setupwizard",
    )
    return [
        line.strip()[:1200] for line in dump.splitlines()
        if any(marker in line.casefold() for marker in markers)
    ][:60]


def _input_focus_region(dump: str, package: str) -> str:
    """Return only the exact HOME owner reported for InputDispatcher display 0."""
    lines = dump.splitlines()
    display_id_pattern = re.compile(r"\bdisplayId\s*=\s*(\d+)\b", re.IGNORECASE)
    section_pattern = re.compile(r"^\s*FocusedWindows\s*:\s*(.*?)\s*$", re.IGNORECASE)
    direct_pattern = re.compile(
        r"^\s*(?:FocusedWindow|Focused\s+Window|Input\s+Focus)\s*[:=]\s*(.*?)\s*$",
        re.IGNORECASE,
    )

    def owns_display_zero(line: str) -> bool:
        display_match = display_id_pattern.search(line)
        if display_match is None or int(display_match.group(1)) != 0:
            return False
        return any(
            match.group(1).split("/", 1)[0] == package
            for match in COMPONENT_RE.finditer(line)
        )

    for index, line in enumerate(lines):
        direct = direct_pattern.match(line)
        if direct:
            if owns_display_zero(line):
                return "InputDispatcher displayId=0 " + line.strip()
            continue

        section = section_pattern.match(line)
        if not section:
            continue
        if owns_display_zero(line):
            return "InputDispatcher displayId=0 " + line.strip()

        header_indent = len(line) - len(line.lstrip())
        for candidate in lines[index + 1:]:
            if candidate.strip():
                candidate_indent = len(candidate) - len(candidate.lstrip())
                if candidate_indent <= header_indent:
                    break
                if owns_display_zero(candidate):
                    return "InputDispatcher displayId=0 " + candidate.strip()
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


def _statfs_record_bytes(record: dict) -> int | None:
    """An unrun/failed statfs command is unknown, never a numeric zero."""
    if record.get("rc") != 0 or record.get("termination") != "completed":
        return None
    return _statfs_available_bytes(str(record.get("output", "")))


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
    # Both df and statfs must be real completed observations of /data.
    # Choose the lower reading so a disagreement cannot inflate available space.
    available_bytes = (
        min(df_available_bytes, statfs_available_bytes)
        if df_available_bytes is not None and statfs_available_bytes is not None
        else None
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
        and write_probe.get("termination") == "completed"
        and remove_probe.get("rc") == 0
        and remove_probe.get("termination") == "completed"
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
        # A bare 'default' without a device/next-hop is not route evidence.
        if any(word in fields for word in ("dev", "via")):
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
        # Any network advertising CAPTIVE_PORTAL is a failure, even when
        # another simultaneous network reports NOT_CAPTIVE_PORTAL.
        "captivePortalObserved": captive,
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

    def probe(name: str, args: list[str], predicate) -> str:
        result = _run(
            serial, args, deadline,
            command_limit=INFRA_COMMAND_LIMIT_SECONDS,
        )
        observations[name] = result
        checks[name] = (
            result["rc"] == 0 and bool(predicate(str(result["output"])))
        )
        return str(result["output"])

    def shell(name: str, *args: str) -> dict:
        result = _shell(
            serial, deadline, *args,
            command_limit=INFRA_COMMAND_LIMIT_SECONDS,
        )
        observations[name] = result
        return result

    probe(
        "bootCompleted",
        ["shell", "getprop", "sys.boot_completed"],
        lambda value: value.strip() == "1",
    )
    guest_uptime = shell("guestUptime", "cat", "/proc/uptime")
    try:
        observations["guestUptimeSeconds"] = float(guest_uptime["output"].split()[0])
    except (IndexError, ValueError):
        observations["guestUptimeSeconds"] = None

    bootanim = probe(
        "bootAnimationService",
        ["shell", "getprop", "init.svc.bootanim"],
        lambda _value: True,
    )
    observations["bootAnimationExitDiagnostic"] = shell(
        "bootAnimationExitDiagnostic", "getprop", "service.bootanim.exit"
    )
    observations["devBootCompleteDiagnostic"] = shell(
        "devBootCompleteDiagnostic", "getprop", "dev.bootcomplete"
    )
    checks["bootAnimationStopped"] = _boot_animation_stopped(bootanim)
    observations["bootAnimationState"] = bootanim.strip()
    for service in ("package", "window", "input"):
        probe(
            service + "Manager",
            ["shell", "service", "check", service],
            lambda value: "found" in value.casefold(),
        )

    # Run the filesystem commands before nonessential diagnostics. Each ADB
    # command has its own bounded budget; an unrun command remains a failure.
    df_primary = shell("dfPrimary", "df", "-kP", "/data")
    if (
        df_primary["rc"] == 0
        and df_primary.get("termination") == "completed"
        and _data_available_bytes(df_primary["output"]) is not None
    ):
        df_fallback = df_primary
    else:
        df_fallback = shell("dfFallback", "df", "-k", "/data")
    df_info = (
        _data_df_info(str(df_fallback["output"]))
        if df_fallback["rc"] == 0 and df_fallback.get("termination") == "completed"
        else _data_df_info("")
    )
    statfs = shell("statfs", "stat", "-f", "-c", "%a:%S", "/data")
    statfs_available = _statfs_record_bytes(statfs)
    mounts = shell("mountsCommand", "cat", "/proc/mounts")
    mount_info = (
        _data_mount_info(str(mounts["output"]))
        if mounts["rc"] == 0 and mounts.get("termination") == "completed"
        else _data_mount_info("")
    )
    write_path = (
        "/data/local/tmp/.nqv-readiness-probe-"
        + str(os.getpid()) + "-" + str(time.time_ns())
    )
    write_probe = shell("writeProbe", "touch", write_path)
    if write_probe["rc"] == 0 and write_probe.get("termination") == "completed":
        remove_probe = shell("removeProbe", "rm", "-f", write_path)
    else:
        remove_probe = {
            "rc": 124,
            "output": "not-run-write-probe-did-not-complete",
            "elapsedMs": 0,
            "command": ["shell", "rm", "-f", write_path],
            "deadlineRemainingMs": round(max(0.0, deadline - time.monotonic()) * 1000),
            "commandTimeoutMs": 0,
            "termination": "not-required",
        }
        observations["removeProbe"] = remove_probe

    df_available = df_info["availableBytes"]
    available_bytes = (
        min(df_available, statfs_available)
        if df_available is not None and statfs_available is not None
        else None
    )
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
        "filesystemCommandEvidenceComplete": all(
            record.get("rc") == 0 and record.get("termination") == "completed"
            for record in (df_fallback, statfs, mounts, write_probe, remove_probe)
        ),
        "statfsAndDfBothObserved": (
            df_available is not None and statfs_available is not None
        ),
        "statfsDfAvailableBytes": {
            "df": df_available,
            "statfs": statfs_available,
            "conservativeMinimum": available_bytes,
        },
    }

    guest_epoch_text = probe(
        "guestClock",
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

    guest_memory = probe(
        "guestMemory",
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

    base_records = [
        observations["bootCompleted"],
        guest_uptime,
        observations["bootAnimationService"],
        observations["bootAnimationExitDiagnostic"],
        observations["devBootCompleteDiagnostic"],
        observations["packageManager"],
        observations["windowManager"],
        observations["inputManager"],
        df_primary,
        df_fallback,
        statfs,
        mounts,
        write_probe,
        remove_probe,
        observations["guestClock"],
        observations["guestMemory"],
    ]
    checks["baseCommandsComplete"] = all(
        record.get("rc") == 0 and record.get("termination") == "completed"
        for record in base_records
    )

    if include_platform_diagnostics:
        diagnostic_checks, diagnostic_observations = _platform_diagnostics(serial, deadline)
        checks.update(diagnostic_checks)
        observations.update(diagnostic_observations)
    observations["hostResources"] = _host_resources()
    observations["baseProbeDeadlineRemainingMs"] = round(
        max(0.0, deadline - time.monotonic()) * 1000
    )
    return checks, observations



NETWORK_ROUTE_RESOLVER_COMMANDS = (
    ("ipRouteDefault", "ip -4 route show default"),
    ("ipRouteMainTable", "ip -4 route show table main"),
    ("procNetRoute", "cat /proc/net/route"),
    ("dns1", "getprop net.dns1"),
    ("dns2", "getprop net.dns2"),
)


def _network_route_resolver_batch_command() -> str:
    parts = []
    for index, (_key, command) in enumerate(NETWORK_ROUTE_RESOLVER_COMMANDS):
        parts.append(command)
        parts.append(f"echo __NQV_NET_RC_{index}__:$?")
        if index + 1 < len(NETWORK_ROUTE_RESOLVER_COMMANDS):
            parts.append(f"echo __NQV_NET_NEXT_{index + 1}__")
    return "; ".join(parts)


def _parse_network_route_resolver_batch(batch: dict) -> dict:
    """Split one batched shell read back into per-command evidence records.

    A missing section marker or rc line is an incomplete observation, never
    a pass: that record stays rc=124/termination=batch-parse-failed so the
    networkCommandsComplete check fails closed.
    """
    output = str(batch.get("output", ""))
    sections = [output]
    for index in range(1, len(NETWORK_ROUTE_RESOLVER_COMMANDS)):
        marker = f"__NQV_NET_NEXT_{index}__"
        head, sep, tail = sections[-1].partition(marker)
        sections[-1] = head
        sections.append(tail if sep else "")
        if not sep:
            sections.extend([""] * (len(NETWORK_ROUTE_RESOLVER_COMMANDS) - len(sections)))
            break
    records = {}
    for index, (key, command) in enumerate(NETWORK_ROUTE_RESOLVER_COMMANDS):
        section = sections[index] if index < len(sections) else ""
        rc_match = re.search(rf"__NQV_NET_RC_{index}__:(-?\d+)", section)
        body = re.sub(rf"__NQV_NET_RC_{index}__:-?\d+\n?", "", section)
        if rc_match is None or batch.get("termination") != "completed":
            records[key] = {
                "rc": 124,
                "output": body,
                "elapsedMs": batch.get("elapsedMs", 0),
                "command": ["shell", command],
                "termination": "batch-parse-failed",
            }
        else:
            records[key] = {
                "rc": int(rc_match.group(1)),
                "output": body,
                "elapsedMs": batch.get("elapsedMs", 0),
                "command": ["shell", command],
                "termination": "completed",
            }
    return records


def _network_sample_slice(deadline: float, now: float, streak: int) -> float | None:
    """Fair slice for the next sample, or None when it cannot be funded.

    Remaining time is divided by the stable samples still needed, so a
    slow first observation cannot consume the budget of the samples that
    must follow it; below the minimum slice no sample is started and the
    last complete observation is preserved.
    """
    remaining = deadline - now
    needed = max(1, STABLE_SAMPLES - streak)
    slice_seconds = remaining / needed
    if slice_seconds < NETWORK_MIN_SAMPLE_SLICE_SECONDS:
        return None
    return slice_seconds

def _network_observations(serial: str, deadline: float) -> dict:
    started = time.monotonic()
    batch = _shell(
        serial, deadline, _network_route_resolver_batch_command(),
        command_limit=NETWORK_ROUTE_RESOLVER_BATCH_LIMIT_SECONDS,
    )
    records = _parse_network_route_resolver_batch(batch)
    ip_default = records["ipRouteDefault"]
    ip_main = records["ipRouteMainTable"]
    proc_route = records["procNetRoute"]
    dns1 = records["dns1"]
    dns2 = records["dns2"]
    route_present = any((
        ip_default["rc"] == 0 and ip_default.get("termination") == "completed"
        and _default_route(str(ip_default["output"])),
        ip_main["rc"] == 0 and ip_main.get("termination") == "completed"
        and _default_route(str(ip_main["output"])),
        proc_route["rc"] == 0 and proc_route.get("termination") == "completed"
        and _proc_net_route_default(str(proc_route["output"])),
    ))
    route_records = (ip_default, ip_main, proc_route)
    resolver_records = (dns1, dns2)
    return {
        "ipRouteDefault": ip_default,
        "ipRouteMainTable": ip_main,
        "procNetRoute": proc_route,
        "routeCommandEvidenceComplete": all(
            record["rc"] == 0 and record.get("termination") == "completed"
            for record in route_records
        ),
        "defaultRouteObserved": route_present,
        "dns1": dns1,
        "dns2": dns2,
        "dnsPropertyEvidenceComplete": all(
            record["rc"] == 0 and record.get("termination") == "completed"
            for record in resolver_records
        ),
        "routeAndResolverProbeElapsedMs": round((time.monotonic() - started) * 1000),
    }


def _network_sample(
    serial: str, deadline: float, host_name: str,
    sample_deadline: float | None = None,
) -> tuple[dict, dict]:
    started = time.monotonic()
    # One sample owns only its fair slice of the stage deadline; the DNS
    # lookup additionally preserves a connectivity-read reserve inside it.
    effective_deadline = deadline if sample_deadline is None else min(deadline, sample_deadline)
    observations = _network_observations(serial, effective_deadline)
    observations["networkSampleSlice"] = {
        "sliceMs": round(max(0.0, effective_deadline - started) * 1000),
        "stageRemainingMs": round(max(0.0, deadline - started) * 1000),
    }
    host_deadline = min(effective_deadline, started + 10.0)
    dns_limit = min(
        NETWORK_DNS_COMMAND_LIMIT_SECONDS,
        max(0.2, host_deadline - time.monotonic() - 0.8),
    )
    host = _run(
        serial, ["shell", "toybox", "host", "-t", "A", host_name],
        host_deadline, command_limit=dns_limit,
    )
    observations["dnsHostQuery"] = host
    dns_ok = _dns_resolution_ok(str(host["output"]), host["rc"])

    # ConnectivityService can be expensive on a cold emulator; run it after DNS
    # with its own bounded command limit and record whether it really completed.
    connectivity = _shell(
        serial, effective_deadline, "dumpsys", "connectivity",
        command_limit=NETWORK_CONNECTIVITY_COMMAND_LIMIT_SECONDS,
    )
    observations["connectivity"] = connectivity
    state = _connectivity_diagnostics(str(connectivity.get("output", "")))
    observations["connectivityState"] = state
    connectivity_observable = _connectivity_state_observable(connectivity)

    command_records = (
        observations["ipRouteDefault"], observations["ipRouteMainTable"],
        observations["procNetRoute"], observations["dns1"], observations["dns2"],
        host, connectivity,
    )
    commands_complete = all(
        record.get("rc") == 0 and record.get("termination") == "completed"
        for record in command_records
    )
    checks = {
        "guestDefaultRoute": observations["defaultRouteObserved"],
        "guestDnsResolution": dns_ok,
        "internetCapabilityAvailable": state["internetCapabilityObserved"],
        "connectivityStateObservable": connectivity_observable,
        "noCaptivePortal": not state["captivePortalObserved"],
        "networkCommandsComplete": commands_complete,
    }
    observations["networkStageTiming"] = {
        "elapsedMs": round((time.monotonic() - started) * 1000),
        "remainingDeadlineMs": round(max(0.0, deadline - time.monotonic()) * 1000),
        "hostLookupDeadlineSeconds": 10.0,
        "hostLookupElapsedMs": host.get("elapsedMs"),
        "connectivityElapsedMs": connectivity.get("elapsedMs"),
    }
    observations["networkGatePolicy"] = {
        "required": [
            "guestDefaultRoute", "guestDnsResolution",
            "internetCapabilityAvailable", "connectivityStateObservable",
            "noCaptivePortal", "networkCommandsComplete",
        ],
        "validatedConnectivityRequired": False,
        "validatedConnectivityObserved": state["validatedConnectivityObserved"],
        "validatedConnectivityReason": (
            "NET_CAPABILITY_VALIDATED is retained as diagnostic evidence. "
            "Each Internet-dependent acceptance section still requires a live "
            "default route and DNS resolution for that section's requested host, "
            "plus observable INTERNET/non-captive ConnectivityService state."
        ),
        "targetHost": host_name,
    }
    return checks, observations



def _home_checks(
    serial: str,
    deadline: float,
    home_started: bool,
    home_state: dict | None = None,
):
    """Launch HOME once; prioritize targeted Activity/Window/Input evidence before keyguard."""
    probe_started = time.monotonic()
    probe_order = []
    observations = {}
    if home_state is None:
        home_state = {}

    def observe(
        name: str,
        *args: str,
        command_limit: float | None = None,
        output_limit: int | None = None,
        output_head_limit: int | None = None,
    ) -> dict:
        probe_order.append(name)
        result = _shell(
            serial,
            deadline,
            *args,
            command_limit=command_limit,
            output_limit=output_limit,
            output_head_limit=output_head_limit,
        )
        observations[name] = result
        return result

    # Keep direct dumpsys commands and their real return codes. On API 35+
    # WindowManager focus moved to "window displays"; _run selects display-0
    # focus fields and InputDispatcher display-0 owners before applying caps.
    home_dump_capture = {
        "output_limit": HOME_DUMP_OUTPUT_LIMIT_CHARS,
        "output_head_limit": HOME_DUMP_OUTPUT_HEAD_CHARS,
    }

    if not home_state.get("homeStarted"):
        previous_dismiss_attempted = bool(home_state.get("keyguardDismissAttempted"))
        home_resolve = observe(
            "homeResolution",
            "cmd", "package", "resolve-activity", "--brief",
            "-a", "android.intent.action.MAIN", "-c", "android.intent.category.HOME",
            command_limit=HOME_RESOLVE_COMMAND_LIMIT_SECONDS,
        )
        home_component = (
            _resolved_home_component(str(home_resolve["output"]))
            if home_resolve["rc"] == 0 else ""
        )
        home_package = home_component.split("/", 1)[0] if home_component else ""
        home_started = False
        home_start = {
            "rc": 124,
            "output": "not-run-home-resolution-not-valid",
            "elapsedMs": 0,
            "command": [
                "shell", "am", "start", "-W",
                "-a", "android.intent.action.MAIN",
                "-c", "android.intent.category.HOME",
            ],
            "deadlineRemainingMs": round(max(0.0, deadline - time.monotonic()) * 1000),
            "commandTimeoutMs": 0,
            "termination": "not-run-prerequisite-failed",
        }
        start_status_accepted = False
        start_topmost_warning = False
        wait_time_ms = None
        start_wait_observable = False
        started_component = ""
        if home_component:
            home_start = observe(
                "homeStart", "am", "start", "-W",
                "-a", "android.intent.action.MAIN",
                "-c", "android.intent.category.HOME",
                command_limit=HOME_START_COMMAND_LIMIT_SECONDS,
            )
            home_start_text = str(home_start["output"])
            start_topmost_warning = bool(re.search(
                r"(?im)^\s*Warning:\s*Activity not started, intent has been delivered to currently running top-most instance\.?\s*$",
                home_start_text,
            ))
            status_ok = bool(re.search(
                r"(?im)^\s*Status:\s*ok\s*$", home_start_text
            ))
            start_status_accepted = home_start["rc"] == 0 and (
                status_ok or start_topmost_warning
            )
            wait_match = re.search(
                r"(?im)^\s*WaitTime:\s*(\d+)\s*$", home_start_text
            )
            started_component = _started_component(home_start_text)
            wait_time_ms = int(wait_match.group(1)) if wait_match else None
            start_wait_observable = (
                home_start["rc"] == 0
                and start_status_accepted
                and wait_match is not None
                and bool(re.search(r"(?im)^\s*Complete\s*$", home_start_text))
            )
            home_started = (
                start_status_accepted
                and start_wait_observable
                and bool(started_component)
                and _normalize_component(started_component) == _normalize_component(home_component)
            )
        home_state.update({
            "homeResolve": home_resolve,
            "homeComponent": home_component,
            "homePackage": home_package,
            "homeStart": home_start,
            "homeStarted": home_started,
            "homeStartStatusAccepted": start_status_accepted,
            "homeStartAlreadyTopMost": start_topmost_warning,
            "homeStartReportedActivity": started_component,
            "homeStartWaitTimeMs": wait_time_ms,
            "homeStartWaitObservable": start_wait_observable,
            "keyguardDismissAttempted": previous_dismiss_attempted,
        })
    else:
        home_resolve = home_state["homeResolve"]
        home_component = str(home_state.get("homeComponent", ""))
        home_package = str(home_state.get("homePackage", ""))
        home_start = home_state["homeStart"]
        home_started = bool(home_state.get("homeStarted"))
        start_status_accepted = bool(home_state.get("homeStartStatusAccepted"))
        start_topmost_warning = bool(home_state.get("homeStartAlreadyTopMost"))
        started_component = str(home_state.get("homeStartReportedActivity", ""))
        wait_time_ms = home_state.get("homeStartWaitTimeMs")
        start_wait_observable = bool(home_state.get("homeStartWaitObservable"))

    observations["homeResolution"] = home_resolve
    observations["homeStart"] = home_start
    observations["homeStartStatusAccepted"] = start_status_accepted
    observations["homeStartAlreadyTopMost"] = start_topmost_warning
    observations["homeStartReportedActivity"] = started_component
    observations["homeStartWaitTimeMs"] = wait_time_ms
    observations["homeStartWaitObservable"] = start_wait_observable
    checks = {
        "homeResolution": home_resolve["rc"] == 0 and bool(home_component),
        "homeLaunchAccepted": home_started,
        "homeStartWaitObservable": start_wait_observable,
    }

    # Priority observation order: top-resumed Activity, current/focused Window,
    # then InputDispatcher. No policy/network/filesystem probe can precede these.
    activity = observe(
        "homeActivity", "dumpsys", "activity", "activities",
        command_limit=HOME_STATE_COMMAND_LIMIT_SECONDS,
        **home_dump_capture,
    )
    window = observe(
        "homeWindow", "dumpsys", "window", "displays",
        command_limit=HOME_STATE_COMMAND_LIMIT_SECONDS,
        **home_dump_capture,
    )
    input_dump = observe(
        "homeInput", "dumpsys", "input",
        command_limit=HOME_INPUT_COMMAND_LIMIT_SECONDS,
        **home_dump_capture,
    )
    policy = observe(
        "homeWindowPolicy", "dumpsys", "window", "policy",
        command_limit=HOME_POLICY_COMMAND_LIMIT_SECONDS,
        **home_dump_capture,
    )
    initial_keyguard = (
        _keyguard_showing(str(policy["output"])) if policy["rc"] == 0 else None
    )
    dismissal = {
        "attempted": False,
        "alreadyAttempted": bool(home_state.get("keyguardDismissAttempted")),
        "initialState": (
            "showing" if initial_keyguard is True
            else "not-showing" if initial_keyguard is False else "unknown"
        ),
    }
    if (
        policy["rc"] == 0
        and initial_keyguard is not False
        and not home_state.get("keyguardDismissAttempted")
    ):
        dismissal["attempted"] = True
        home_state["keyguardDismissAttempted"] = True
        dismissal["wake"] = observe(
            "homeWake", "input", "keyevent", "KEYCODE_WAKEUP",
            command_limit=HOME_KEYEVENT_COMMAND_LIMIT_SECONDS,
        )
        dismissal["windowManagerDismiss"] = observe(
            "homeKeyguardDismiss", "wm", "dismiss-keyguard",
            command_limit=HOME_KEYEVENT_COMMAND_LIMIT_SECONDS,
        )
        after_wm = observe(
            "homeWindowPolicyAfterWmDismiss",
            "dumpsys", "window", "policy",
            command_limit=HOME_POLICY_COMMAND_LIMIT_SECONDS,
            **home_dump_capture,
        )
        after_wm_state = (
            _keyguard_showing(str(after_wm["output"])) if after_wm["rc"] == 0 else None
        )
        if after_wm_state is not False:
            dismissal["menuFallback"] = observe(
                "homeKeyguardMenuFallback", "input", "keyevent", "82",
                command_limit=HOME_KEYEVENT_COMMAND_LIMIT_SECONDS,
            )
            policy = observe(
                "homeWindowPolicyAfterFallback",
                "dumpsys", "window", "policy",
                command_limit=HOME_POLICY_COMMAND_LIMIT_SECONDS,
                **home_dump_capture,
            )
        else:
            policy = after_wm

        # Dismissal changes focus state; take a second, fresh targeted snapshot.
        observations["homeActivityBeforeKeyguardDismissal"] = activity
        observations["homeWindowBeforeKeyguardDismissal"] = window
        observations["homeInputBeforeKeyguardDismissal"] = input_dump
        activity = observe(
            "homeActivityAfterKeyguardDismissal", "dumpsys", "activity", "activities",
            command_limit=HOME_STATE_COMMAND_LIMIT_SECONDS,
            **home_dump_capture,
        )
        window = observe(
            "homeWindowAfterKeyguardDismissal", "dumpsys", "window", "displays",
            command_limit=HOME_STATE_COMMAND_LIMIT_SECONDS,
            **home_dump_capture,
        )
        input_dump = observe(
            "homeInputAfterKeyguardDismissal", "dumpsys", "input",
            command_limit=HOME_INPUT_COMMAND_LIMIT_SECONDS,
            **home_dump_capture,
        )

    final_keyguard = (
        _keyguard_showing(str(policy["output"])) if policy["rc"] == 0 else None
    )
    dismissal["finalState"] = (
        "showing" if final_keyguard is True
        else "not-showing" if final_keyguard is False else "unknown"
    )
    observations["homeKeyguardDismissal"] = dismissal
    observations["homeKeyguardPolicyInitial"] = (
        "showing" if initial_keyguard is True
        else "not-showing" if initial_keyguard is False else "unknown"
    )

    resumed = _resumed_line(str(activity["output"]), home_package)
    focused = _window_focus_line(str(window["output"]), home_package)
    focused_app = _focused_app_line(str(window["output"]), home_package)
    focused_app_records = _focused_app_records(str(window["output"]))
    focused_app_consistent = bool(focused_app_records) and bool(focused_app)
    input_focus = _input_focus_region(str(input_dump["output"]), home_package)
    anr_record = _current_focus_anr_record(str(window["output"])) if (
        window.get("rc") == 0 and window.get("termination") == "completed"
    ) else None
    home_anr_detected = (
        home_package == NEXUS_LAUNCHER_PACKAGE
        and anr_record is not None
        and anr_record.get("package") == NEXUS_LAUNCHER_PACKAGE
    )
    # Any current-focus ANR that is not the explicitly eligible Nexus HOME
    # overlay is unexpected (including a different resolved HOME package).
    other_package_anr = bool(anr_record is not None and not home_anr_detected)
    home_sample_index = int(home_state.get("homeSampleIndex", 0)) + 1
    home_state["homeSampleIndex"] = home_sample_index
    if home_anr_detected and not home_state.get("homeAnrFirstDetectedAtUtc"):
        home_state["homeAnrFirstDetectedAtUtc"] = datetime.now(timezone.utc).isoformat()
        home_state["homeAnrFirstDetectedSample"] = home_sample_index
        probe_started_at = home_state.get("probeStartedAtMonotonic")
        home_state["homeAnrFirstDetectedElapsedMs"] = (
            round((time.monotonic() - probe_started_at) * 1000)
            if isinstance(probe_started_at, (int, float)) else None
        )
    # The ANR overlay is diagnostic evidence, never a valid focused HOME window.
    # All three independent display-0 focus sources must still agree.
    window_focus_ok = (
        not home_anr_detected and not other_package_anr
        and bool(focused) and focused_app_consistent and bool(input_focus)
    )
    focus_source = (
        "nexus-launcher-anr" if home_anr_detected
        else "unexpected-package-anr" if other_package_anr
        else "window-manager+input-dispatcher"
        if window_focus_ok else "window-manager-input-disagreement"
    )

    observations["homeAnrDetected"] = home_anr_detected
    observations["homeAnrWindow"] = anr_record.get("line", "") if anr_record else ""
    observations["homeAnrPackage"] = anr_record.get("package", "") if anr_record else ""
    observations["homeAnrOtherPackageDetected"] = other_package_anr
    observations["homeAnrFirstDetectedAtUtc"] = home_state.get("homeAnrFirstDetectedAtUtc")
    observations["homeAnrFirstDetectedSample"] = home_state.get("homeAnrFirstDetectedSample")
    observations["homeAnrFirstDetectedElapsedMs"] = home_state.get("homeAnrFirstDetectedElapsedMs")
    observations["homeSampleIndex"] = home_sample_index
    observations["homeTopResumedLine"] = resumed
    observations["homeFocusedWindowLine"] = focused
    observations["homeFocusedAppLine"] = focused_app
    observations["homeFocusedAppConsistent"] = focused_app_consistent
    observations["homeInputFocusRegion"] = input_focus
    observations["homeFocusEvidenceSource"] = focus_source
    observations["homeWindowFocusCandidates"] = _focus_diagnostic_lines(str(window["output"]))
    observations["homeInputFocusCandidates"] = [
        line.strip()[:1200] for line in str(input_dump["output"]).splitlines()
        if "focus" in line.casefold()
    ][:60]
    observations["homeKeyguardCandidates"] = [
        line.strip()[:1200] for line in str(policy["output"]).splitlines()
        if any(token in line.casefold() for token in (
            "keyguard", "lockscreen", "showing", "occluded", "isshowing"
        ))
    ][:60]
    observations["homeKeyguardShowing"] = final_keyguard
    observations["homeKeyguardState"] = dismissal["finalState"]
    observations["homeResolvedComponent"] = home_component
    observations["homeResolvedPackage"] = home_package
    observations["homeProbeOrder"] = probe_order
    observations["homeProbeElapsedMs"] = round((time.monotonic() - probe_started) * 1000)
    observations["homeProbeDeadlineRemainingMs"] = round(
        max(0.0, deadline - time.monotonic()) * 1000
    )
    observations["homeProbeDeadlineRemainingMsAfterCommands"] = round(
        max(0.0, deadline - time.monotonic()) * 1000
    )
    observations["homeStartDisposition"] = (
        "delivered-to-existing-top-most" if start_topmost_warning
        else "started-or-resumed"
    )

    required_commands = [
        home_resolve, home_start, activity, window, input_dump, policy,
    ]
    if dismissal["attempted"]:
        required_commands.extend([
            dismissal.get("wake", {}),
            dismissal.get("windowManagerDismiss", {}),
            observations.get("homeWindowPolicyAfterWmDismiss", {}),
        ])
        if dismissal.get("menuFallback"):
            required_commands.extend([
                dismissal["menuFallback"],
                observations.get("homeWindowPolicyAfterFallback", {}),
            ])
        required_commands.extend([activity, window, input_dump])
    commands_complete = all(
        command.get("rc") == 0 and command.get("termination") == "completed"
        for command in required_commands
    )
    observations["homeObservationCommandsComplete"] = commands_complete
    home_state["homeObservationSampleCompleted"] = commands_complete
    checks.update({
        "homeTopResumed": activity["rc"] == 0 and bool(resumed),
        "homeFocusedAppConsistent": window["rc"] == 0 and focused_app_consistent,
        "homeWindowFocus": window["rc"] == 0 and input_dump["rc"] == 0 and window_focus_ok,
        "homeLauncherAnrClear": not home_anr_detected,
        "homeUnexpectedAnrClear": not other_package_anr,
        "homeKeyguardClear": policy["rc"] == 0 and final_keyguard is False,
        "homeObservationCommandsComplete": commands_complete,
    })
    return checks, observations, home_started


def _infra_sample(serial: str, deadline: float, home_started: bool, home_state=None):
    home_checks, home_observations, home_started = _home_checks(
        serial, deadline, home_started, home_state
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
        "homeLaunchAccepted": ("homeStart", "homeStartAlreadyTopMost", "homeStartDisposition"),
        "homeStartWaitObservable": ("homeStart", "homeStartWaitObservable", "homeStartWaitTimeMs"),
        "homeTopResumed": (
            "homeResolve", "homeStart", "homeActivity", "homeTopResumedLine",
            "homeProbeOrder", "homeProbeDeadlineRemainingMsAfterCommands",
        ),
        "homeWindowFocus": (
            "homeResolve", "homeStart", "homeWindow", "homeInput",
            "homeFocusedWindowLine", "homeWindowFocusCandidates",
            "homeInputFocusRegion", "homeFocusEvidenceSource",
            "homeAnrDetected", "homeAnrWindow", "homeAnrFirstDetectedAtUtc",
            "homeAnrFirstDetectedSample", "homeAnrFirstDetectedElapsedMs",
            "homeAnrDiagnostics", "homeAnrRecoveryHistory",
            "homeProbeOrder", "homeProbeDeadlineRemainingMsAfterCommands",
        ),
        "homeLauncherAnrClear": (
            "homeAnrDetected", "homeAnrWindow", "homeAnrDiagnostics",
            "homeAnrRecoveryHistory", "homeAnrFirstDetectedAtUtc",
        ),
        "homeUnexpectedAnrClear": (
            "homeAnrOtherPackageDetected", "homeAnrWindow",
            "homeWindow", "homeInput",
        ),
        "homeKeyguardClear": (
            "homeWindowPolicy", "homeKeyguardDismissal",
            "homeKeyguardPolicyInitial", "homeKeyguardCandidates",
        ),
        "homeObservationCommandsComplete": (
            "homeProbeOrder", "homeProbeDeadlineRemainingMs",
            "homeKeyguardDismissal", "homeInput",
        ),
        "homeStableSamples": (
            "stabilityGate", "phaseDeadlines", "homeAnrRecoveryHistory",
            "homeSampleSkippedForInsufficientReserve",
        ),
        "coreInfrastructureStableSamples": (
            "stabilityGate", "phaseDeadlines", "baseProbeDeadlineRemainingMs",
        ),
        "baseCommandsComplete": ("dataFilesystem", "baseProbeDeadlineRemainingMs"),
        "networkCommandsComplete": (
            "ipRouteDefault", "ipRouteMainTable", "procNetRoute",
            "dns1", "dns2", "dnsHostQuery", "connectivity",
            "networkStageTiming",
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
    samples = []
    last_checks = {}
    last_observations = {}
    home_started = False
    home_state = {}
    diagnostic_stage = None
    phase_timing = {}
    classification = {
        "infra": "TIMEOUT_INFRA",
        "app": "TIMEOUT_APP",
        "network": "TIMEOUT_NETWORK",
    }[stage]

    def record_sample(phase: str, checks: dict, observations: dict, streak: int,
                      complete: bool) -> None:
        sample = _sample(stage, time.monotonic() - started, checks, observations, streak)
        sample["phase"] = phase
        sample["complete"] = complete
        samples.append(sample)
        print(
            "[readiness][sample] stage=" + stage
            + " phase=" + phase
            + " stable=" + str(streak) + "/" + str(STABLE_SAMPLES)
            + " complete=" + str(complete)
            + " checks=" + json.dumps(checks, sort_keys=True),
            flush=True,
        )

    def heartbeat() -> None:
        nonlocal next_heartbeat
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

    def phase_record(name: str, phase_started: float, phase_deadline: float,
                     phase_started_utc: datetime, streak: int, phase_samples: int) -> dict:
        now = time.monotonic()
        return {
            "phase": name,
            "startedAtUtc": phase_started_utc.isoformat(),
            "deadlineAtUtc": datetime.fromtimestamp(
                phase_started_utc.timestamp() + (phase_deadline - phase_started),
                timezone.utc,
            ).isoformat(),
            "budgetSeconds": round(phase_deadline - phase_started, 3),
            "elapsedSeconds": round(now - phase_started, 3),
            "remainingSeconds": round(max(0.0, phase_deadline - now), 3),
            "samplesRecorded": phase_samples,
            "stableStreak": streak,
            "stableSamplesRequired": STABLE_SAMPLES,
        }

    if stage == "infra":
        # The HOME phase gets a bounded first slice but cannot consume the
        # core-infrastructure slice. If HOME passes early, core receives the
        # entire remaining stage budget; if HOME is slow, core still gets the
        # remainder after its own deadline.
        home_state["probeStartedAtMonotonic"] = started
        home_started_at = time.monotonic()
        home_deadline, core_deadline = _infra_phase_deadlines(
            home_started_at, deadline, INFRA_HOME_BUDGET_SECONDS
        )
        home_started_utc = datetime.now(timezone.utc)
        home_streak = 0
        home_samples = 0
        last_home_checks = {}
        last_home_observations = {}

        while time.monotonic() < home_deadline:
            remaining_home_budget = home_deadline - time.monotonic()
            required_reserve = _home_sample_reserve_seconds(home_state)
            if not _home_sample_can_start(home_deadline, time.monotonic(), home_state):
                last_home_observations["homeSampleSkippedForInsufficientReserve"] = {
                    "remainingMs": round(max(0.0, remaining_home_budget) * 1000),
                    "requiredReserveMs": round(required_reserve * 1000),
                    "reason": "preserve-last-complete-HOME-observation",
                }
                break
            checks, observations, home_started = _home_checks(
                serial, home_deadline, home_started, home_state
            )
            sample_completed_at = time.monotonic()
            commands_complete = checks.get("homeObservationCommandsComplete") is True
            sample_within_deadline = sample_completed_at <= home_deadline
            if commands_complete and not sample_within_deadline:
                observations["homeSampleCompletedAfterDeadline"] = {
                    "completedAtElapsedMs": round((sample_completed_at - home_started_at) * 1000),
                    "deadlineElapsedMs": round((home_deadline - home_started_at) * 1000),
                }
            complete = commands_complete and sample_within_deadline
            home_streak = _next_stable_streak(home_streak, checks, complete)
            home_samples += 1
            last_home_checks = checks
            last_home_observations = observations
            if home_state.get("homeAnrDiagnostics"):
                observations["homeAnrDiagnostics"] = home_state["homeAnrDiagnostics"]
            if home_state.get("homeAnrRecoveryHistory"):
                observations["homeAnrRecoveryHistory"] = home_state["homeAnrRecoveryHistory"]
            record_sample("home", checks, observations, home_streak, complete)

            if observations.get("homeAnrOtherPackageDetected") is True:
                classification = "FAIL_HOME_UNEXPECTED_ANR"
                print(
                    "[readiness][home-anr] detected=unexpected-current-focus-owner"
                    + " package=" + str(observations.get("homeAnrPackage", ""))
                    + " sample=" + str(observations.get("homeSampleIndex"))
                    + " raw=" + str(observations.get("homeAnrWindow", "")),
                    file=sys.stderr, flush=True,
                )
                break

            if observations.get("homeAnrDetected") is True:
                print(
                    "[readiness][home-anr] detected=true package=" + NEXUS_LAUNCHER_PACKAGE
                    + " firstAtUtc=" + str(observations.get("homeAnrFirstDetectedAtUtc"))
                    + " firstSample=" + str(observations.get("homeAnrFirstDetectedSample"))
                    + " firstElapsedMs=" + str(observations.get("homeAnrFirstDetectedElapsedMs"))
                    + " raw=" + str(observations.get("homeAnrWindow", "")),
                    file=sys.stderr, flush=True,
                )
                if not home_state.get("homeAnrDiagnostics"):
                    home_state["homeAnrDiagnostics"] = _capture_home_anr_diagnostics(
                        serial, home_deadline, NEXUS_LAUNCHER_PACKAGE
                    )
                recovery = _recover_nexus_launcher_anr(
                    serial, home_deadline, str(home_state.get("homePackage", "")),
                    {
                        "field": "mCurrentFocus",
                        "package": observations.get("homeAnrPackage", ""),
                        "line": observations.get("homeAnrWindow", ""),
                    },
                    home_state,
                )
                observations["homeAnrDiagnostics"] = home_state["homeAnrDiagnostics"]
                observations["homeAnrRecovery"] = recovery
                observations["homeAnrRecoveryHistory"] = home_state["homeAnrRecoveryHistory"]
                last_home_observations = observations
                diagnostic_summary = {
                    key: {
                        "rc": value.get("rc"),
                        "elapsedMs": value.get("elapsedMs"),
                        "termination": value.get("termination"),
                    }
                    for key, value in home_state["homeAnrDiagnostics"]["commands"].items()
                }
                print(
                    "[readiness][home-anr-recovery] status=" + recovery["status"]
                    + " elapsedMs=" + str(recovery.get("elapsedMs"))
                    + " attempts=" + json.dumps(
                        [item.get("kind") for item in recovery.get("attempts", [])]
                    )
                    + " diagnostics=" + json.dumps(diagnostic_summary, sort_keys=True),
                    file=sys.stderr, flush=True,
                )
                recovery_failure = _home_anr_recovery_failure_classification(recovery["status"])
                if recovery_failure:
                    classification = recovery_failure
                    break

            if home_streak >= STABLE_SAMPLES:
                break
            sample_limit = _home_sample_limit(home_state)
            if home_samples >= sample_limit:
                break
            backoff_seconds = _home_sample_backoff_seconds(home_samples)
            remaining_home = home_deadline - time.monotonic()
            if backoff_seconds > 0 and remaining_home > 0:
                actual_backoff = min(backoff_seconds, remaining_home)
                print(
                    "[readiness][home-backoff] sample=" + str(home_samples)
                    + "/" + str(sample_limit)
                    + " delayMs=" + str(round(actual_backoff * 1000))
                    + " reason=bounded-display0-observation-spacing",
                    flush=True,
                )
                time.sleep(actual_backoff)
            heartbeat()
        home_sample_limit = _home_sample_limit(home_state)
        phase_timing["home"] = phase_record(
            "home", home_started_at, home_deadline, home_started_utc,
            home_streak, home_samples,
        )
        phase_timing["home"]["maxFullSamples"] = home_sample_limit
        phase_timing["home"]["postAnrRecoveryExtraSamples"] = (
            home_sample_limit - HOME_MAX_FULL_SAMPLES
        )

        # Base checks run in a fresh budget slice after HOME, never inside the
        # HOME loop. Every sample must contain completed command evidence.
        core_started_at = time.monotonic()
        core_started_utc = datetime.now(timezone.utc)
        core_streak = 0
        core_samples = 0
        last_core_checks = {}
        last_core_observations = {}
        while time.monotonic() < core_deadline:
            core_checks, core_observations = _base_checks(
                serial, core_deadline, include_platform_diagnostics=False
            )
            sample_completed_at = time.monotonic()
            commands_complete = core_checks.get("baseCommandsComplete") is True
            sample_within_deadline = sample_completed_at <= core_deadline
            if commands_complete and not sample_within_deadline:
                core_observations["coreSampleCompletedAfterDeadline"] = {
                    "completedAtElapsedMs": round((sample_completed_at - started) * 1000),
                    "deadlineElapsedMs": round((core_deadline - started) * 1000),
                }
            complete = commands_complete and sample_within_deadline
            core_streak = _next_stable_streak(core_streak, core_checks, complete)
            core_samples += 1
            last_core_checks = core_checks
            last_core_observations = core_observations
            record_sample("core-infrastructure", core_checks, core_observations,
                          core_streak, complete)
            if core_streak >= STABLE_SAMPLES:
                break
            heartbeat()
        phase_timing["coreInfrastructure"] = phase_record(
            "core-infrastructure", core_started_at, core_deadline, core_started_utc,
            core_streak, core_samples,
        )
        home_stable = home_streak >= STABLE_SAMPLES
        core_stable = core_streak >= STABLE_SAMPLES
        infra_ready = home_stable and core_stable
        now_after_phases = time.monotonic()
        home_deadline_remaining = home_deadline - now_after_phases
        core_deadline_remaining = core_deadline - now_after_phases
        last_checks = {
            **last_home_checks,
            **last_core_checks,
            "homeStableSamples": home_stable,
            "coreInfrastructureStableSamples": core_stable,
        }
        last_observations = {
            **last_home_observations,
            **last_core_observations,
            "phaseDeadlines": phase_timing,
            "stabilityGate": {
                "requiredStableSamples": STABLE_SAMPLES,
                "home": {
                    "stableSamples": home_streak,
                    "samplesTaken": home_samples,
                    "sampleLimit": home_sample_limit,
                    "remainingDeadlineMs": round(max(0.0, home_deadline_remaining) * 1000),
                    "deadlineReached": home_deadline_remaining <= 0,
                    "postAnrRecoveryExtraSamples": (
                        home_sample_limit - HOME_MAX_FULL_SAMPLES
                    ),
                },
                "coreInfrastructure": {
                    "stableSamples": core_streak,
                    "samplesTaken": core_samples,
                    "remainingDeadlineMs": round(max(0.0, core_deadline_remaining) * 1000),
                    "deadlineReached": core_deadline_remaining <= 0,
                },
                "complete": infra_ready,
            },
        }
        if not infra_ready and classification == "TIMEOUT_INFRA":
            classification = _infra_stability_failure_classification(
                home_streak, core_streak, home_samples, home_sample_limit,
                home_deadline_remaining, core_deadline_remaining,
            )
        if infra_ready:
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
            last_checks.update(diagnostic_checks)
            last_observations.update(diagnostic_observations)
            last_observations["platformDiagnosticStage"] = diagnostic_stage
            if not all(diagnostic_checks.values()):
                classification = "TIMEOUT_INFRA_DIAGNOSTICS"
            else:
                classification = "PASS"

    else:
        streak = 0
        while time.monotonic() < deadline:
            if stage == "app":
                checks, observations = _base_checks(serial, deadline)
                resolved = _shell(
                    serial, deadline, "cmd", "package", "resolve-activity",
                    "--brief", PACKAGE,
                )
                observations["applicationResolve"] = resolved
                component_match = COMPONENT_RE.search(str(resolved["output"]))
                component = component_match.group(1) if component_match else ""
                if resolved["rc"] == 0 and component and (
                    PACKAGE not in component or "MainActivity" not in component
                ):
                    raise ProbeFailure(
                        "FAIL_ASSERT",
                        "Package resolves to an unexpected Activity: " + component,
                    )
                checks["applicationResolve"] = (
                    resolved["rc"] == 0 and PACKAGE in component
                    and "MainActivity" in component
                )
                activity = _shell(serial, deadline, "dumpsys", "activity", "activities")
                window = _shell(serial, deadline, "dumpsys", "window", "displays")
                input_dump = _shell(serial, deadline, "dumpsys", "input")
                memory = _shell(serial, deadline, "dumpsys", "meminfo", PACKAGE)
                observations["applicationActivity"] = activity
                observations["applicationWindow"] = window
                observations["applicationInput"] = input_dump
                observations["applicationMemory"] = memory
                resumed = _resumed_line(str(activity["output"]), PACKAGE)
                focused = _window_focus_line(str(window["output"]), PACKAGE)
                input_focus = _input_focus_region(str(input_dump["output"]), PACKAGE)
                observations["applicationTopResumedLine"] = resumed
                observations["applicationWindowFocusLine"] = focused
                observations["applicationInputFocus"] = input_focus
                checks["applicationTopResumed"] = bool(
                    activity["rc"] == 0 and resumed and "MainActivity" in resumed
                )
                checks["applicationWindowFocus"] = bool(window["rc"] == 0 and focused)
                checks["applicationInputFocus"] = bool(input_dump["rc"] == 0 and input_focus)
                checks["applicationCommandsComplete"] = all(
                    record.get("rc") == 0 and record.get("termination") == "completed"
                    for record in (resolved, activity, window, input_dump, memory)
                )
            else:
                slice_seconds = _network_sample_slice(deadline, time.monotonic(), streak)
                if slice_seconds is None:
                    last_observations = {
                        **last_observations,
                        "networkSampleSkippedForInsufficientSlice": {
                            "remainingMs": round(max(0.0, deadline - time.monotonic()) * 1000),
                            "requiredSliceMs": round(NETWORK_MIN_SAMPLE_SLICE_SECONDS * 1000),
                            "stableStreak": streak,
                            "reason": "preserve-last-complete-network-observation",
                        },
                    }
                    break
                checks, observations = _network_sample(
                    serial, deadline, host_name,
                    sample_deadline=time.monotonic() + slice_seconds,
                )

            complete = (
                checks.get("baseCommandsComplete", True)
                and checks.get("networkCommandsComplete", True)
                and checks.get("applicationCommandsComplete", True)
            )
            streak = _next_stable_streak(streak, checks, complete)
            last_checks = checks
            last_observations = observations
            record_sample(stage, checks, observations, streak, complete)
            if streak >= STABLE_SAMPLES:
                classification = "PASS"
                break
            if stage == "network":
                remaining = deadline - time.monotonic()
                if remaining > 0:
                    time.sleep(min(NETWORK_SAMPLE_BACKOFF_SECONDS, remaining))
            heartbeat()

    stage_passed = classification == "PASS"
    evidence = {
        "status": "PASS" if stage_passed else "FAIL",
        "classification": classification,
        "stage": stage,
        "serial": serial,
        "deadlineSeconds": timeout,
        "stableSamplesRequired": STABLE_SAMPLES,
        "stageDeadline": {
            "stageStartedAtUtc": started_utc.isoformat(),
            "stageDeadlineAtUtc": deadline_utc.isoformat(),
            "elapsedSeconds": round(time.monotonic() - started, 3),
            "deadlineReached": time.monotonic() >= deadline,
            "remainingSeconds": round(max(0.0, deadline - time.monotonic()), 3),
            "samplesRecorded": len(samples),
            "homeLaunchAccepted": home_started if stage == "infra" else None,
            "phaseDeadlines": phase_timing,
            "platformDiagnosticStage": diagnostic_stage,
            "lastSampleAtUtc": samples[-1]["atUtc"] if samples else None,
        },
        "samples": samples,
        "lastChecks": last_checks,
        "lastObserved": last_observations,
        "hostResources": _host_resources(),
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
        print(
            "[readiness][failure-classification] FAIL_HARNESS_ASSERT " + repr(error),
            file=sys.stderr, flush=True,
        )
        return 3

    if stage_passed:
        print(
            "[readiness][pass] stage=" + stage
            + " stableSamples=" + str(STABLE_SAMPLES)
            + " evidence=" + str(output),
            flush=True,
        )
        return 0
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
    checks.append(("unrun statfs is unknown rather than zero", (
        _statfs_record_bytes({
            "rc": 124,
            "output": "probe-deadline-expired-before-command",
            "termination": "deadline-expired-before-command",
        }) is None
    )))
    checks.append(("completed statfs zero remains a real zero-space observation", (
        _statfs_record_bytes({
            "rc": 0, "output": "0:4096", "termination": "completed",
        }) == 0
    )))
    checks.append(("filesystem refuses df bytes without a completed statfs reading", (
        not _data_filesystem_ready(
            user_mount_info, df_user_info["device"],
            df_user_info["availableBytes"], None, write_ok, remove_ok,
        )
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

    # Exercise the complete core ADB sequence, including real df/statfs/write/remove receipts.
    def run_base_fixture(statfs_override=None):
        command_order = []
        def fake_base_run(_serial, args, _deadline, command_limit=None):
            if args == ["shell", "getprop", "sys.boot_completed"]:
                key, output = "bootCompleted", "1\n"
            elif args == ["shell", "cat", "/proc/uptime"]:
                key, output = "guestUptime", "123.4 56.7\n"
            elif args == ["shell", "getprop", "init.svc.bootanim"]:
                key, output = "bootAnimationService", "stopped\n"
            elif args == ["shell", "getprop", "service.bootanim.exit"]:
                key, output = "bootAnimationExitDiagnostic", "1\n"
            elif args == ["shell", "getprop", "dev.bootcomplete"]:
                key, output = "devBootCompleteDiagnostic", "1\n"
            elif len(args) == 4 and args[:3] == ["shell", "service", "check"]:
                key, output = args[3] + "Manager", "Service " + args[3] + ": found\n"
            elif args == ["shell", "df", "-kP", "/data"]:
                key, output = "dfPrimary", df_user_data
            elif args == ["shell", "df", "-k", "/data"]:
                key, output = "dfFallback", df_user_data
            elif args == ["shell", "stat", "-f", "-c", "%a:%S", "/data"]:
                key, output = "statfs", "1221339:4096\n"
                if statfs_override is not None:
                    output = statfs_override.get("output", output)
                    if statfs_override.get("rc") != 0:
                        command_order.append(key)
                        return {
                            "rc": statfs_override["rc"],
                            "output": output,
                            "elapsedMs": statfs_override.get("elapsedMs", 0),
                            "command": list(args),
                            "deadlineRemainingMs": 12000,
                            "commandTimeoutMs": 1250,
                            "termination": statfs_override.get(
                                "termination", "deadline-expired-before-command"
                            ),
                        }
            elif args == ["shell", "cat", "/proc/mounts"]:
                key, output = "mountsCommand", mounts_user_data
            elif args[:2] == ["shell", "touch"]:
                key, output = "writeProbe", ""
            elif args[:3] == ["shell", "rm", "-f"]:
                key, output = "removeProbe", ""
            elif args == ["shell", "date", "+%s"]:
                key, output = "guestClock", str(int(time.time())) + "\n"
            elif args == ["shell", "cat", "/proc/meminfo"]:
                key, output = "guestMemory", (
                    "MemTotal:        2097152 kB\nMemAvailable:    1572864 kB\n"
                    "SwapTotal:             0 kB\nSwapFree:              0 kB\n"
                )
            else:
                raise AssertionError("Unexpected base ADB fixture command: " + repr(args))
            command_order.append(key)
            return {
                "rc": 0,
                "output": output,
                "elapsedMs": 8,
                "command": list(args),
                "deadlineRemainingMs": 12000,
                "commandTimeoutMs": round((command_limit or COMMAND_LIMIT_SECONDS) * 1000),
                "termination": "completed",
            }

        with patch(__name__ + "._run", side_effect=fake_base_run):
            result_checks, result_observations = _base_checks(
                "emulator-5554", time.monotonic() + 20.0,
                include_platform_diagnostics=False,
            )
        return result_checks, result_observations, command_order

    base_fixture_checks, base_fixture_observations, base_fixture_order = run_base_fixture()
    checks.append(("base filesystem performs df/statfs/mount/write/remove as real commands", (
        base_fixture_checks["dataFilesystem"]
        and base_fixture_checks["baseCommandsComplete"]
        and base_fixture_observations["dataFilesystem"]["filesystemCommandEvidenceComplete"]
        and base_fixture_observations["dataFilesystem"]["statfsAndDfBothObserved"]
        and base_fixture_order.index("dfPrimary") < base_fixture_order.index("statfs")
        and base_fixture_order.index("statfs") < base_fixture_order.index("mountsCommand")
        and base_fixture_order.index("mountsCommand") < base_fixture_order.index("writeProbe")
        and base_fixture_order.index("writeProbe") < base_fixture_order.index("removeProbe")
    )))
    base_unrun_statfs_checks, base_unrun_statfs_observations, _ = run_base_fixture({
        "rc": 124,
        "output": "probe-deadline-expired-before-command",
        "termination": "deadline-expired-before-command",
        "elapsedMs": 0,
    })
    checks.append(("base filesystem unrun statfs is unknown and never mistaken for zero", (
        not base_unrun_statfs_checks["dataFilesystem"]
        and not base_unrun_statfs_checks["baseCommandsComplete"]
        and base_unrun_statfs_observations["dataFilesystem"]["statfsAvailableBytes"] is None
    )))
    base_real_zero_checks, base_real_zero_observations, _ = run_base_fixture({
        "rc": 0, "output": "0:4096\n", "termination": "completed",
    })
    checks.append(("base filesystem real statfs zero is preserved and rejected", (
        not base_real_zero_checks["dataFilesystem"]
        and base_real_zero_observations["dataFilesystem"]["statfsAvailableBytes"] == 0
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
    oversized_dump = "HOME_TOP_RESUMED_MARKER" + ("x" * 18000) + "INPUT_FOCUS_TAIL_MARKER"
    bounded_dump = _bounded_output(oversized_dump)
    checks.append(("bounded dumpsys output retains head and tail markers within hard limit", (
        len(bounded_dump) == OUTPUT_LIMIT_CHARS
        and "HOME_TOP_RESUMED_MARKER" in bounded_dump
        and "INPUT_FOCUS_TAIL_MARKER" in bounded_dump
        and "readiness output truncated" in bounded_dump
    )))
    short_bounded_dump = _bounded_output("short", limit=10)
    checks.append(("bounded output preserves short values and enforces caller-supplied limits", (
        short_bounded_dump == "short"
        and len(_bounded_output("z" * 100, limit=20)) <= 20
    )))

    # HOME fixtures reflect filtered Android 15 dumps and Nexus top-most delivery.
    home_pkg = "com.google.android.apps.nexuslauncher"
    home_component = home_pkg + "/.NexusLauncherActivity"
    system_component = "com.android.systemui/.StatusBar"
    home_activity_dump = (
        "ACTIVITY MANAGER ACTIVITIES (dumpsys activity activities)\r\n"
        "  topResumedActivity=ActivityRecord{9f2 u0 " + home_component + " t1}\r\n"
        "  mResumedActivity: ActivityRecord{9f2 u0 " + home_component + " t1}\r\n"
        "  ResumedActivity: ActivityRecord{9f2 u0 " + home_component + " t1}\r\n"
        "  mFocusedActivity: ActivityRecord{9f2 u0 " + home_component + " t1}\r\n"
        "  unrelatedDiagnostic=not a resumed owner\r\n"
    )
    def api35_window_dump(current_focus, focused_app, secondary=None):
        lines = [
            "WINDOW MANAGER DISPLAY CONTENTS (dumpsys window displays)",
            " Display: mDisplayId=0",
            "  mCurrentFocus=" + current_focus,
            "  mFocusedApp=" + focused_app,
        ]
        if secondary is not None:
            display_id, secondary_focus, secondary_app = secondary
            lines.extend([
                " Display: mDisplayId=" + str(display_id),
                "  mCurrentFocus=" + secondary_focus,
                "  mFocusedApp=" + secondary_app,
            ])
        return "\r\n".join(lines) + "\r\n"

    home_window_dump = api35_window_dump(
        "Window{bb34 u0 " + home_component + "}",
        "ActivityRecord{9f2 u0 " + home_component + " t1}",
    )
    home_input_dump = (
        "Input Dispatcher State:\r\n"
        "  DispatchEnabled: 1\r\n"
        "  FocusedWindows:\r\n"
        "    displayId=0, name='ea186bc " + home_component + "'\r\n"
        "    displayId=2, name='aa77 " + system_component + "'\r\n"
        "  FocusRequests:\r\n"
        "    displayId=0, name='ea186bc " + home_component + "' result='OK'\r\n"
    )

    # API-35 WindowManager moved owner fields into one Display section.
    # Verify display 0 survives long raw dumps and secondary displays cannot
    # satisfy HOME ownership.
    focus_noise = (
        "WindowManager diagnostic noise with no ownership fields\r\n" * 3600
    )
    noisy_window_dump = (
        "WINDOW MANAGER DISPLAY CONTENTS\r\n" + focus_noise
        + api35_window_dump(
            "Window{bb34 u0 " + home_component + "}",
            "ActivityRecord{9f2 u0 " + home_component + " t1}",
            secondary=(
                2,
                "Window{aa77 u0 " + system_component + "}",
                "ActivityRecord{aa77 u0 " + system_component + " t2}",
            ),
        )
    )
    window_args = ["shell", "dumpsys", "window", "displays"]
    projected_window, window_projection = _project_focus_dump(
        window_args, noisy_window_dump
    )
    checks.append(("API35 WindowManager projection selects only display-0 focus fields after long noise", (
        projected_window is not None
        and "Display: mDisplayId=0" in projected_window
        and "mCurrentFocus=Window{bb34 u0 " + home_component + "}" in projected_window
        and "mFocusedApp=ActivityRecord{9f2 u0 " + home_component + " t1}" in projected_window
        and "Display: mDisplayId=2" not in projected_window
        and bool(_window_focus_line(projected_window, home_pkg))
        and bool(_focused_app_line(projected_window, home_pkg))
        and window_projection == {
            "name": "window-display-focus-fields-v2",
            "sourceChars": len(noisy_window_dump),
            "sourceLines": len(noisy_window_dump.splitlines()),
            "targetDisplayId": 0,
            "displayIds": [0, 2],
            "targetDisplaySections": 1,
            "selectedLines": 3,
        }
    )))
    noisy_activity_dump = (
        "ACTIVITY MANAGER ACTIVITIES\r\n" + focus_noise
        + "  topResumedActivity=ActivityRecord{9f2 u0 " + home_component + " t1}\r\n"
        + "  mResumedActivity: ActivityRecord{9f2 u0 " + home_component + " t1}\r\n"
    )
    projected_activity, activity_projection = _project_focus_dump(
        ["shell", "dumpsys", "activity", "activities"], noisy_activity_dump
    )
    checks.append(("API35 Activity projection preserves topResumed and mResumed fields with CRLF", (
        projected_activity is not None
        and bool(_resumed_line(projected_activity, home_pkg))
        and "mResumedActivity:" in projected_activity
        and activity_projection["selectedLines"] == 2
    )))
    noisy_input_dump = (
        "INPUT MANAGER STATE\r\n" + focus_noise
        + "  FocusedWindows:\r\n"
        + "    displayId=0, name='ea186bc " + home_component + "'\r\n"
        + "    displayId=2, name='aa77 " + system_component + "'\r\n"
        + "  FocusRequests:\r\n"
        + "    displayId=0, name='ea186bc " + home_component + "' result='OK'\r\n"
    )
    projected_input, input_projection = _project_focus_dump(
        ["shell", "dumpsys", "input"], noisy_input_dump
    )
    checks.append(("InputDispatcher projection keeps only the display-0 FocusedWindows owner", (
        projected_input is not None
        and bool(_input_focus_region(projected_input, home_pkg))
        and system_component not in projected_input
        and "FocusRequests" not in projected_input
        and input_projection["sourceChars"] > HOME_DUMP_OUTPUT_LIMIT_CHARS
        and input_projection["targetDisplayId"] == 0
        and input_projection["ignoredOtherDisplayLines"] == 1
        and input_projection["selectedLines"] == 2
        and len(projected_input) < 1000
    )))
    secondary_only_input = (
        "FocusedWindows:\r\n"
        "  displayId=2, name='ea186bc " + home_component + "'\r\n"
        "FocusRequests:\r\n"
    )
    projected_secondary_input, _ = _project_focus_dump(
        ["shell", "dumpsys", "input"], secondary_only_input
    )
    checks.append(("InputDispatcher focus on display 2 cannot satisfy display-0 HOME ownership", (
        projected_secondary_input == "FocusedWindows:"
        and not _input_focus_region(projected_secondary_input, home_pkg)
    )))

    anr_window_dump = api35_window_dump(
        "Window{c34e9ff u0 Application Not Responding: " + home_pkg + "}",
        "ActivityRecord{9f2 u0 " + home_component + " t1}",
    )
    projected_anr_window, _ = _project_focus_dump(window_args, anr_window_dump)
    anr_record_fixture = _current_focus_anr_record(projected_anr_window or "")
    checks.append(("Nexus Launcher ANR mCurrentFocus is detected but never accepted as a window owner", (
        anr_record_fixture is not None
        and anr_record_fixture["package"] == home_pkg
        and not _window_focus_line(projected_anr_window or "", home_pkg)
    )))
    foreign_anr_dump = api35_window_dump(
        "Window{cc12 u0 Application Not Responding: com.android.systemui}",
        "ActivityRecord{9f2 u0 " + home_component + " t1}",
    )
    projected_foreign_anr, _ = _project_focus_dump(window_args, foreign_anr_dump)
    foreign_anr_record = _current_focus_anr_record(projected_foreign_anr or "")
    checks.append(("SystemUI ANR is identified as foreign and cannot be treated as Nexus Launcher", (
        foreign_anr_record is not None
        and foreign_anr_record["package"] == "com.android.systemui"
        and not _window_focus_line(projected_foreign_anr or "", home_pkg)
    )))
    null_focus_dump = api35_window_dump(
        "null",
        "ActivityRecord{9f2 u0 " + home_component + " t1}",
    )
    projected_null_focus, _ = _project_focus_dump(window_args, null_focus_dump)
    system_ui_focus_dump = api35_window_dump(
        "Window{bb34 u0 " + system_component + "}",
        "ActivityRecord{9f2 u0 " + home_component + " t1}",
    )
    projected_system_ui_focus, _ = _project_focus_dump(window_args, system_ui_focus_dump)
    wrong_app_focus_dump = api35_window_dump(
        "Window{bb34 u0 " + home_component + "}",
        "ActivityRecord{abc u0 " + system_component + " t1}",
    )
    projected_wrong_app_focus, _ = _project_focus_dump(window_args, wrong_app_focus_dump)
    secondary_home_only = api35_window_dump(
        "Window{bb34 u0 " + system_component + "}",
        "ActivityRecord{bb34 u0 " + system_component + " t1}",
        secondary=(
            2,
            "Window{aa77 u0 " + home_component + "}",
            "ActivityRecord{aa77 u0 " + home_component + " t2}",
        ),
    )
    projected_secondary_home, secondary_home_projection = _project_focus_dump(
        window_args, secondary_home_only
    )
    no_display_focus, no_display_projection = _project_focus_dump(
        window_args, "WINDOW MANAGER DISPLAY CONTENTS\r\n" + focus_noise
    )
    duplicate_default_focus, duplicate_default_projection = _project_focus_dump(
        window_args,
        "Display: mDisplayId=0\r\n"
        "  mCurrentFocus=Window{bb34 u0 " + home_component + "}\r\n"
        "Display: mDisplayId=0\r\n"
        "  mFocusedApp=ActivityRecord{9f2 u0 " + home_component + " t1}\r\n",
    )
    checks.append(("WindowManager rejects null, SystemUI, mismatched app, secondary-only and duplicate display-0 owners", (
        projected_null_focus is not None
        and not _window_focus_line(projected_null_focus, home_pkg)
        and projected_system_ui_focus is not None
        and not _window_focus_line(projected_system_ui_focus, home_pkg)
        and projected_wrong_app_focus is not None
        and not _window_focus_line(projected_wrong_app_focus, home_pkg)
        and not _focused_app_line(projected_wrong_app_focus, home_pkg)
        and "Display: mDisplayId=0" in projected_secondary_home
        and system_component in projected_secondary_home
        and home_pkg not in projected_secondary_home
        and not _window_focus_line(projected_secondary_home, home_pkg)
        and secondary_home_projection["targetDisplaySections"] == 1
        and no_display_focus == ""
        and no_display_projection["targetDisplaySections"] == 0
        and duplicate_default_focus == ""
        and duplicate_default_projection["targetDisplaySections"] == 2
    )))
    checks.append(("window windows output is not accepted as the API35 focused-owner source", (
        _project_focus_dump(
            ["shell", "dumpsys", "window", "windows"],
            "mCurrentFocus=Window{bb34 u0 " + home_component + "}\r\n"
            "mFocusedApp=ActivityRecord{9f2 u0 " + home_component + " t1}\r\n",
        ) == (None, None)
    )))
    # Integration: projection runs inside _run before output cap, preserves the
    # original ADB exit code, and leaves source metadata for diagnostics.
    focus_completed = subprocess.CompletedProcess(
        args=["adb"], returncode=7, stdout=noisy_window_dump, stderr=""
    )
    with patch(__name__ + "._adb_executable", return_value="adb"), patch(
        __name__ + ".subprocess.run", return_value=focus_completed
    ):
        focused_record = _run(
            "emulator-5554",
            window_args,
            time.monotonic() + 5.0,
            command_limit=1.0,
        )
    checks.append(("ADB display-0 focus projection preserves real dumpsys rc and raw-source metadata", (
        focused_record["rc"] == 7
        and focused_record["termination"] == "completed"
        and focused_record["outputProjection"]["sourceChars"] == len(noisy_window_dump)
        and focused_record["outputProjection"]["targetDisplaySections"] == 1
        and focused_record["outputProjection"]["selectedLines"] == 3
        and bool(_window_focus_line(focused_record["output"], home_pkg))
    )))
    home_policy_unlocked = (
        "WINDOW MANAGER POLICY STATE (dumpsys window policy)\r\n"
        "  mKeyguardShowing=false\r\n"
        "  mKeyguardOccluded=false\r\n"
        "  KeyguardServiceDelegate\r\n"
        "    showing=false\r\n"
        "    occluded=false\r\n"
        "  KeyguardStateMonitor\r\n"
        "    mIsShowing=false\r\n"
    )
    home_policy_locked = (
        "WINDOW MANAGER POLICY STATE (dumpsys window policy)\r\n"
        "  mKeyguardShowing=true\r\n"
        "  mKeyguardOccluded=false\r\n"
        "  KeyguardServiceDelegate\r\n"
        "    showing=true\r\n"
        "    occluded=false\r\n"
        "  KeyguardStateMonitor\r\n"
        "    mIsShowing=true\r\n"
    )
    home_start_output = (
        "Starting: Intent { act=android.intent.action.MAIN cat=[android.intent.category.HOME] }\r\n"
        "Warning: Activity not started, intent has been delivered to currently running top-most instance.\r\n"
        "Status: ok\r\n"
        "LaunchState: UNKNOWN (0)\r\n"
        "Activity: " + home_component + "\r\n"
        "TotalTime: 0\r\n"
        "WaitTime: 12\r\n"
        "Complete\r\n"
    )
    home_fixture_defaults = {
        "resolve": {
            "rc": 0,
            "output": (
                "Package manager resolver diagnostics\r\n"
                "priority=0 preferredOrder=0 match=0x108000 specificIndex=-1 isDefault=true\r\n"
                + home_component + "\r\n"
            ),
        },
        "start": {"rc": 0, "output": home_start_output},
        "activity": {"rc": 0, "output": home_activity_dump},
        "window": {"rc": 0, "output": home_window_dump},
        "input": {"rc": 0, "output": home_input_dump},
        "policy": {"rc": 0, "output": home_policy_unlocked},
        "wake": {"rc": 0, "output": "WAKEUP sent"},
        "dismiss": {"rc": 0, "output": "Keyguard dismiss requested"},
        "menu": {"rc": 0, "output": "KEYCODE_MENU sent"},
    }

    def clone_fixture_value(value):
        if isinstance(value, list):
            return [dict(item) for item in value]
        return dict(value)

    def run_home_fixture(overrides=None, repeat=False, deadline_seconds=20.0):
        fixture = {
            key: clone_fixture_value(value)
            for key, value in home_fixture_defaults.items()
        }
        if overrides:
            for key, value in overrides.items():
                fixture[key] = clone_fixture_value(value)
        command_order = []
        home_state = {}

        def fake_home_shell(
            _serial,
            _deadline,
            *args,
            command_limit=None,
            output_limit=None,
            output_head_limit=None,
        ):
            if args[:3] == ("cmd", "package", "resolve-activity"):
                key = "resolve"
            elif args[:2] == ("am", "start"):
                key = "start"
            elif args[:3] == ("dumpsys", "activity", "activities"):
                key = "activity"
            elif args[:3] == ("dumpsys", "window", "displays"):
                key = "window"
            elif args[:2] == ("dumpsys", "input"):
                key = "input"
            elif args[:3] == ("dumpsys", "window", "policy"):
                key = "policy"
            elif args[:3] == ("input", "keyevent", "KEYCODE_WAKEUP"):
                key = "wake"
            elif args[:2] == ("wm", "dismiss-keyguard"):
                key = "dismiss"
            elif args[:3] == ("input", "keyevent", "82"):
                key = "menu"
            else:
                raise AssertionError("Unexpected HOME fixture command: " + repr(args))
            command_order.append(key)
            response_value = fixture[key]
            if isinstance(response_value, list):
                response = response_value.pop(0) if len(response_value) > 1 else response_value[0]
            else:
                response = response_value
            return {
                "rc": response["rc"],
                "output": response["output"],
                "elapsedMs": response.get("elapsedMs", 7),
                "command": ["shell", *args],
                "deadlineRemainingMs": 5000,
                "commandTimeoutMs": round((command_limit or COMMAND_LIMIT_SECONDS) * 1000),
                "termination": response.get("termination", "completed"),
            }

        with patch(__name__ + "._shell", side_effect=fake_home_shell):
            result_checks, result_observations, result_started = _home_checks(
                "emulator-5554", time.monotonic() + deadline_seconds, False, home_state
            )
            second_result = None
            if repeat:
                second_result = _home_checks(
                    "emulator-5554", time.monotonic() + deadline_seconds,
                    result_started, home_state,
                )
        return (
            result_checks, result_observations, result_started,
            command_order, home_state, second_result,
        )

    home_checks, home_observations, home_started, home_order, home_state, _ = run_home_fixture()
    checks.append(("Nexus HOME top-most warning is accepted with matching Activity and observable WaitTime", (
        home_started
        and home_checks["homeLaunchAccepted"]
        and home_checks["homeStartWaitObservable"]
        and home_observations["homeStartAlreadyTopMost"]
        and home_observations["homeStartDisposition"] == "delivered-to-existing-top-most"
        and home_observations["homeStartWaitTimeMs"] == 12
        and home_observations["homeStartReportedActivity"] == home_component
    )))
    checks.append(("HOME observation order runs Activity, Window, Input before keyguard", (
        home_order == ["resolve", "start", "activity", "window", "input", "policy"]
        and home_observations["homeProbeOrder"] == [
            "homeResolution", "homeStart", "homeActivity", "homeWindow",
            "homeInput", "homeWindowPolicy",
        ]
    )))
    checks.append(("HOME uses direct raw dumpsys commands without grep or shell pipelines", (
        home_observations["homeActivity"]["command"][1:] == ["dumpsys", "activity", "activities"]
        and home_observations["homeWindow"]["command"][1:] == ["dumpsys", "window", "displays"]
        and home_observations["homeInput"]["command"][1:] == ["dumpsys", "input"]
        and home_observations["homeWindowPolicy"]["command"][1:] == ["dumpsys", "window", "policy"]
        and "sh" not in home_observations["homeActivity"]["command"]
        and home_observations["homeActivity"]["output"].startswith("ACTIVITY MANAGER ACTIVITIES")
        and home_observations["homeWindow"]["output"].startswith("WINDOW MANAGER DISPLAY CONTENTS")
    )))
    checks.append(("HOME raw dumps retain bounded evidence while commands keep their own timeout", (
        home_observations["homeActivity"]["commandTimeoutMs"] == 900
        and home_observations["homeWindow"]["commandTimeoutMs"] == 900
        and home_observations["homeInput"]["commandTimeoutMs"] == 900
        and home_observations["homeWindowPolicy"]["commandTimeoutMs"] == 500
        and home_observations["homeStart"]["commandTimeoutMs"] == 2500
        and home_observations["homeActivity"]["output"]
        and home_observations["homeWindow"]["output"]
        and home_observations["homeInput"]["output"]
        and home_observations["homeWindowPolicy"]["output"]
    )))
    anr_home_checks, anr_home_observations, _, _, _, _ = run_home_fixture({
        "window": {"rc": 0, "output": anr_window_dump},
        "input": {"rc": 0, "output": "FocusedWindows:\r\n"},
    })
    checks.append(("Nexus ANR + mFocusedApp Nexus + InputDispatcher none is explicit and remains failed", (
        not anr_home_checks["homeWindowFocus"]
        and not anr_home_checks["homeLauncherAnrClear"]
        and anr_home_checks["homeUnexpectedAnrClear"]
        and anr_home_checks["homeFocusedAppConsistent"]
        and anr_home_observations["homeAnrDetected"] is True
        and anr_home_observations["homeAnrWindow"].startswith("mCurrentFocus=Window")
        and anr_home_observations["homeInputFocusRegion"] == ""
    )))
    foreign_anr_checks, foreign_anr_observations, _, _, _, _ = run_home_fixture({
        "window": {"rc": 0, "output": foreign_anr_dump},
        "input": {"rc": 0, "output": "FocusedWindows:\r\n"},
    })
    checks.append(("foreign SystemUI ANR fails closed and is not classified as Launcher recovery", (
        not foreign_anr_checks["homeWindowFocus"]
        and foreign_anr_checks["homeLauncherAnrClear"]
        and not foreign_anr_checks["homeUnexpectedAnrClear"]
        and foreign_anr_observations["homeAnrDetected"] is False
        and foreign_anr_observations["homeAnrOtherPackageDetected"] is True
        and foreign_anr_observations["homeAnrPackage"] == "com.android.systemui"
        and _home_anr_recovery_failure_classification("unexpected-anr-owner-during-recovery") == "FAIL_HOME_UNEXPECTED_ANR"
    )))
    self_clear_state = {"homeComponent": home_component}
    self_clear_calls = []
    def self_clear_shell(_serial, _deadline, *args, **kwargs):
        self_clear_calls.append(args)
        return {"rc": 0, "termination": "completed", "output": home_window_dump, "elapsedMs": 10}
    with patch(__name__ + "._shell", side_effect=self_clear_shell), patch(__name__ + ".time.sleep"):
        self_clear_result = _recover_nexus_launcher_anr(
            "emulator-5554", time.monotonic() + 5.0, home_pkg,
            {"package": home_pkg, "line": "mCurrentFocus=Application Not Responding"},
            self_clear_state,
        )
    checks.append(("ANR auto-clear is observed before recovery and does not force-stop Launcher", (
        self_clear_result["status"] == "self-cleared-or-focus-transitioned"
        and len(self_clear_calls) == 1
        and all(args[:2] != ("am", "force-stop") for args in self_clear_calls)
        and self_clear_result["attempts"][0]["windowStatus"]["command"]["rc"] == 0
    )))
    auto_clear_followup = run_home_fixture({
        "window": [
            {"rc": 0, "output": anr_window_dump},
            {"rc": 0, "output": home_window_dump},
        ],
        "input": [
            {"rc": 0, "output": "FocusedWindows:\r\n"},
            {"rc": 0, "output": home_input_dump},
        ],
    }, repeat=True)
    checks.append(("after ANR auto-clear a fresh sample still requires all three display-0 owners", (
        auto_clear_followup[1]["homeAnrDetected"] is True
        and auto_clear_followup[0]["homeWindowFocus"] is False
        and auto_clear_followup[5] is not None
        and auto_clear_followup[5][1]["homeAnrDetected"] is False
        and auto_clear_followup[5][0]["homeWindowFocus"] is True
        and bool(auto_clear_followup[5][1]["homeFocusedWindowLine"])
        and bool(auto_clear_followup[5][1]["homeFocusedAppLine"])
        and bool(auto_clear_followup[5][1]["homeInputFocusRegion"])
    )))
    persistent_state = {"homeComponent": home_component}
    persistent_calls = []
    def persistent_anr_shell(_serial, _deadline, *args, **kwargs):
        persistent_calls.append(args)
        if args[:3] == ("dumpsys", "window", "displays"):
            return {"rc": 0, "termination": "completed", "output": anr_window_dump, "elapsedMs": 10}
        if args[:2] == ("am", "force-stop"):
            return {"rc": 0, "termination": "completed", "output": "", "elapsedMs": 10}
        if args[:2] == ("am", "start"):
            return {"rc": 0, "termination": "completed", "output": home_start_output, "elapsedMs": 10}
        raise AssertionError("Unexpected persistent ANR fixture command: " + repr(args))
    with patch(__name__ + "._shell", side_effect=persistent_anr_shell), patch(__name__ + ".time.sleep"):
        persistent_result = _recover_nexus_launcher_anr(
            "emulator-5554", time.monotonic() + 8.0, home_pkg,
            {"package": home_pkg, "line": "mCurrentFocus=Application Not Responding"},
            persistent_state,
        )
        exhausted_again = _recover_nexus_launcher_anr(
            "emulator-5554", time.monotonic() + 8.0, home_pkg,
            {"package": home_pkg, "line": "mCurrentFocus=Application Not Responding"},
            persistent_state,
        )
    checks.append(("persistent Launcher ANR fails after exactly one targeted force-stop/restart", (
        persistent_result["status"] == "exhausted-anr-persists-after-restart"
        and exhausted_again["status"] == "exhausted-restart-limit-already-used"
        and _home_anr_recovery_failure_classification(persistent_result["status"]) == "FAIL_HOME_ANR_RECOVERY_EXHAUSTED"
        and _home_anr_recovery_failure_classification(exhausted_again["status"]) == "FAIL_HOME_ANR_RECOVERY_EXHAUSTED"
        and persistent_calls.count(("am", "force-stop", NEXUS_LAUNCHER_PACKAGE)) == 1
        and sum(1 for args in persistent_calls if args[:2] == ("am", "start")) == 1
        and persistent_state["homeAnrRestartAttempts"] == 1
        and persistent_result["attempts"][-1]["windowStatus"]["currentFocusAnr"]["package"] == home_pkg
    )))
    repeated_checks, repeated_observations, _, repeated_order, _, repeated_result = run_home_fixture(
        repeat=True
    )
    checks.append(("HOME launch receipt is reused while filtered OS ownership is freshly sampled", (
        repeated_order.count("resolve") == 1
        and repeated_order.count("start") == 1
        and repeated_order.count("activity") == 2
        and repeated_order.count("window") == 2
        and repeated_order.count("input") == 2
        and repeated_result is not None
        and repeated_result[0]["homeTopResumed"]
        and repeated_result[0]["homeWindowFocus"]
    )))

    missing_resolve_checks, _, missing_resolve_started, missing_resolve_order, _, _ = run_home_fixture({
        "resolve": {"rc": 0, "output": "Warning: HOME query returned no match\r\nNo activity found\r\n"},
    })
    checks.append(("HOME missing resolution fails closed and suppresses am start", (
        not missing_resolve_started
        and not missing_resolve_checks["homeResolution"]
        and not missing_resolve_checks["homeLaunchAccepted"]
        and "start" not in missing_resolve_order
    )))
    ambiguous_resolve_checks, _, ambiguous_resolve_started, ambiguous_resolve_order, _, _ = run_home_fixture({
        "resolve": {
            "rc": 0,
            "output": "resolver warning\r\ncom.android.launcher3/.Launcher\r\n"
                      "com.google.android.apps.nexuslauncher/.NexusLauncherActivity\r\n",
        },
    })
    checks.append(("HOME ambiguous resolver output is rejected", (
        not ambiguous_resolve_started
        and not ambiguous_resolve_checks["homeResolution"]
        and "start" not in ambiguous_resolve_order
    )))
    wrong_resolve_checks, wrong_resolve_observations, wrong_resolve_started, _, _, _ = run_home_fixture({
        "resolve": {"rc": 0, "output": "com.android.systemui/.KeyguardActivity\r\n"},
    })
    checks.append(("am start must report the exact resolved HOME component", (
        wrong_resolve_checks["homeResolution"]
        and not wrong_resolve_started
        and not wrong_resolve_checks["homeLaunchAccepted"]
        and wrong_resolve_observations["homeResolvedPackage"] == "com.android.systemui"
    )))

    rejected_start_checks, _, rejected_start_started, _, _, _ = run_home_fixture({
        "start": {
            "rc": 0,
            "output": "Starting: Intent { act=android.intent.action.MAIN }\r\n"
                      "Status: timeout\r\nWaitTime: 183\r\nComplete\r\n",
        },
    })
    checks.append(("am start timeout without top-most delivery warning is rejected", (
        not rejected_start_started
        and not rejected_start_checks["homeLaunchAccepted"]
        and not rejected_start_checks["homeStartWaitObservable"]
    )))
    failed_start_rc_checks, _, failed_start_rc_started, _, _, _ = run_home_fixture({
        "start": {"rc": 1, "output": home_start_output},
    })
    checks.append(("am start nonzero exit is rejected despite top-most warning", (
        not failed_start_rc_started
        and not failed_start_rc_checks["homeLaunchAccepted"]
        and not failed_start_rc_checks["homeStartWaitObservable"]
    )))
    wrong_started_checks, wrong_started_observations, wrong_started, _, _, _ = run_home_fixture({
        "start": {
            "rc": 0,
            "output": home_start_output.replace(
                home_component, "com.android.systemui/.KeyguardActivity"
            ),
        },
    })
    checks.append(("am start different Activity is rejected despite top-most warning", (
        not wrong_started
        and not wrong_started_checks["homeLaunchAccepted"]
        and wrong_started_observations["homeStartWaitObservable"]
    )))

    failed_activity_dump_checks, failed_activity_dump_observations, _, _, _, _ = run_home_fixture({
        "activity": {"rc": 1, "output": home_activity_dump},
    })
    checks.append(("nonzero dumpsys Activity status cannot pass from positive-looking output", (
        not failed_activity_dump_checks["homeTopResumed"]
        and not failed_activity_dump_checks["homeObservationCommandsComplete"]
        and failed_activity_dump_observations["homeActivity"]["rc"] == 1
    )))

    wrong_resumed_checks, wrong_resumed_observations, _, _, _, _ = run_home_fixture({
        "activity": {
            "rc": 0,
            "output": "topResumedActivity=ActivityRecord{abc u0 " + system_component + " t1}\r\n",
        },
    })
    checks.append(("different top-resumed Activity is rejected", (
        not wrong_resumed_checks["homeTopResumed"]
        and wrong_resumed_observations["homeTopResumedLine"] == ""
    )))
    checks.append(("NexusLauncherActivity is parsed from topResumedActivity", bool(_resumed_line(
        "topResumedActivity=ActivityRecord{abc u0 " + home_component + " t1}\r\n",
        home_pkg,
    ))))
    checks.append(("API35 mResumedActivity colon form is parsed with CRLF and noise", bool(_resumed_line(
        "ACTIVITY MANAGER ACTIVITIES\r\nnoise=ignore\r\nmResumedActivity: ActivityRecord{abc u0 "
        + home_component + " t1}\r\n",
        home_pkg,
    ))))
    checks.append(("resumed Activity package comparison is exact", not _resumed_line(
        "topResumedActivity=ActivityRecord{abc u0 com.google.android.apps.nexuslauncher.fake/.Launcher t1}\r\n",
        home_pkg,
    )))

    focus_null_checks, focus_null_observations, _, _, _, _ = run_home_fixture({
        "window": {
            "rc": 0,
            "output": api35_window_dump(
                "null",
                "ActivityRecord{9f2 u0 " + home_component + " t1}",
            ),
        },
    })
    checks.append(("null mCurrentFocus is rejected even when InputDispatcher reports Nexus HOME", (
        not focus_null_checks["homeWindowFocus"]
        and focus_null_observations["homeFocusedWindowLine"] == ""
        and focus_null_checks["homeFocusedAppConsistent"]
    )))
    focus_other_checks, _, _, _, _, _ = run_home_fixture({
        "window": {
            "rc": 0,
            "output": api35_window_dump(
                "Window{bb34 u0 " + system_component + "}",
                "ActivityRecord{9f2 u0 " + home_component + " t1}",
            ),
        },
    })
    checks.append(("display-0 focus owned by SystemUI is rejected despite Nexus mFocusedApp", (
        not focus_other_checks["homeWindowFocus"]
    )))
    focused_app_other_checks, focused_app_other_observations, _, _, _, _ = run_home_fixture({
        "window": {
            "rc": 0,
            "output": api35_window_dump(
                "Window{bb34 u0 " + home_component + "}",
                "ActivityRecord{abc u0 " + system_component + " t1}",
            ),
        },
    })
    checks.append(("mFocusedApp mismatch invalidates matching Nexus current window", (
        not focused_app_other_checks["homeWindowFocus"]
        and not focused_app_other_checks["homeFocusedAppConsistent"]
        and focused_app_other_observations["homeFocusedAppLine"] == ""
    )))
    app_only_focus_checks, _, _, _, _, _ = run_home_fixture({
        "window": {
            "rc": 0,
            "output": (
                "Display: mDisplayId=0\r\n"
                "  mFocusedApp=ActivityRecord{9f2 u0 " + home_component + " t1}\r\n"
            ),
        },
        "input": {"rc": 0, "output": "FocusedWindows:\r\n"},
    })
    checks.append(("mFocusedApp alone is not proof of a focused window", (
        not app_only_focus_checks["homeWindowFocus"]
    )))
    missing_current_window_checks, _, _, _, _, _ = run_home_fixture({
        "window": {
            "rc": 0,
            "output": (
                "Display: mDisplayId=0\r\n"
                "  mFocusedApp=ActivityRecord{9f2 u0 " + home_component + " t1}\r\n"
            ),
        },
    })
    checks.append(("mFocusedApp plus display-0 InputDispatcher cannot replace missing mCurrentFocus", (
        not missing_current_window_checks["homeWindowFocus"]
        and missing_current_window_checks["homeFocusedAppConsistent"]
    )))
    missing_focused_app_checks, _, _, _, _, _ = run_home_fixture({
        "window": {
            "rc": 0,
            "output": (
                "Display: mDisplayId=0\r\n"
                "  mCurrentFocus=Window{bb34 u0 " + home_component + "}\r\n"
            ),
        },
    })
    checks.append(("mCurrentFocus plus InputDispatcher cannot replace missing mFocusedApp", (
        not missing_focused_app_checks["homeWindowFocus"]
        and not missing_focused_app_checks["homeFocusedAppConsistent"]
    )))
    input_other_checks, _, _, _, _, _ = run_home_fixture({
        "window": {
            "rc": 0,
            "output": api35_window_dump(
                "Window{bb34 u0 " + home_component + "}",
                "ActivityRecord{9f2 u0 " + home_component + " t1}",
            ),
        },
        "input": {
            "rc": 0,
            "output": (
                "FocusedWindows:\r\n"
                "  displayId=0, name='aa u0 " + system_component + "'\r\n"
            ),
        },
    })
    checks.append(("InputDispatcher focus owned by another app on display 0 is rejected", (
        not input_other_checks["homeWindowFocus"]
    )))
    secondary_only_checks, _, _, _, _, _ = run_home_fixture({
        "window": {
            "rc": 0,
            "output": api35_window_dump(
                "Window{bb34 u0 " + system_component + "}",
                "ActivityRecord{bb34 u0 " + system_component + " t1}",
                secondary=(
                    2,
                    "Window{aa77 u0 " + home_component + "}",
                    "ActivityRecord{aa77 u0 " + home_component + " t2}",
                ),
            ),
        },
        "input": {
            "rc": 0,
            "output": (
                "FocusedWindows:\r\n"
                "  displayId=0, name='aa u0 " + system_component + "'\r\n"
                "  displayId=2, name='ea186bc " + home_component + "'\r\n"
            ),
        },
    })
    checks.append(("Nexus HOME on display 2 cannot override SystemUI ownership on display 0", (
        not secondary_only_checks["homeWindowFocus"]
        and not secondary_only_checks["homeFocusedAppConsistent"]
    )))
    checks.append(("InputDispatcher package match rejects a prefix package on display 0", (
        not _input_focus_region(
            "FocusedWindows:\n"
            "  displayId=0, name='Window{a u0 com.google.android.apps.nexuslauncher.fake/.Launcher}'",
            home_pkg,
        )
    )))

    keyguard_stuck_checks, keyguard_stuck_observations, _, keyguard_stuck_order, _, _ = run_home_fixture({
        "policy": {"rc": 0, "output": home_policy_locked},
    })
    checks.append(("visible keyguard remains fail-closed after one bounded dismissal sequence", (
        not keyguard_stuck_checks["homeKeyguardClear"]
        and keyguard_stuck_observations["homeKeyguardState"] == "showing"
        and keyguard_stuck_order.count("wake") == 1
        and keyguard_stuck_order.count("dismiss") == 1
        and keyguard_stuck_order.count("menu") == 1
        and keyguard_stuck_checks["homeObservationCommandsComplete"]
        and keyguard_stuck_order.index("activity") < keyguard_stuck_order.index("policy")
        and keyguard_stuck_order.index("window") < keyguard_stuck_order.index("policy")
    )))
    wm_dismissed_checks, wm_dismissed_observations, _, wm_dismissed_order, _, _ = run_home_fixture({
        "policy": [
            {"rc": 0, "output": home_policy_locked},
            {"rc": 0, "output": home_policy_unlocked},
        ],
    })
    checks.append(("wm dismiss-keyguard is verified by fresh policy and owner dumps", (
        wm_dismissed_checks["homeKeyguardClear"]
        and wm_dismissed_observations["homeKeyguardState"] == "not-showing"
        and wm_dismissed_order.count("wake") == 1
        and wm_dismissed_order.count("dismiss") == 1
        and wm_dismissed_order.count("activity") == 2
        and wm_dismissed_order.count("window") == 2
        and "menu" not in wm_dismissed_order
    )))
    menu_dismissed_checks, menu_dismissed_observations, _, menu_dismissed_order, _, _ = run_home_fixture({
        "policy": [
            {"rc": 0, "output": home_policy_locked},
            {"rc": 0, "output": home_policy_locked},
            {"rc": 0, "output": home_policy_unlocked},
        ],
    })
    checks.append(("KEYCODE_MENU fallback is verified by a fresh unlocked policy dump", (
        menu_dismissed_checks["homeKeyguardClear"]
        and menu_dismissed_observations["homeKeyguardState"] == "not-showing"
        and menu_dismissed_order.count("menu") == 1
    )))
    unknown_keyguard_checks, unknown_keyguard_observations, _, _, _, _ = run_home_fixture({
        "policy": {"rc": 0, "output": "policy dump completed\r\n"},
    })
    checks.append(("missing keyguard state is not treated as unlocked", (
        not unknown_keyguard_checks["homeKeyguardClear"]
        and unknown_keyguard_observations["homeKeyguardState"] == "unknown"
    )))
    checks.append(("keyguard parser recognizes multiline Android state", (
        _keyguard_showing(home_policy_locked) is True
        and _keyguard_showing(home_policy_unlocked) is False
        and _keyguard_showing("KeyguardServiceDelegate\r\n  mIsShowing=true\r\n") is True
        and _keyguard_showing("empty policy output") is None
    )))
    api35_keyguard_locked = (
        "WINDOW MANAGER POLICY STATE (dumpsys window policy)\r\n"
        "  mKeyguardShowing=true\r\n"
        "  mKeyguardOccluded=false\r\n"
        "  mKeyguardGoingAway=false\r\n"
    )
    api35_keyguard_unlocked = (
        "policy diagnostics: no state here\r\n"
        "  mKeyguardShowing=false\r\n"
        "  mKeyguardOccluded=false\r\n"
        "  mKeyguardGoingAway=false\r\n"
    )
    checks.append(("API35 keyguard parser reads mKeyguardShowing true/false amid CRLF noise", (
        _keyguard_showing(api35_keyguard_locked) is True
        and _keyguard_showing(api35_keyguard_unlocked) is False
        and _keyguard_showing("WINDOW POLICY\r\n  mKeyguardOccluded=false\r\n") is None
        and _keyguard_showing("WINDOW POLICY\r\n  unrelated showing=false\r\n") is None
    )))
    slow_activity_checks, slow_activity_observations, _, _, _, _ = run_home_fixture({
        "activity": {
            "rc": 124, "output": "partial activity dump command-timeout",
            "termination": "command-timeout", "elapsedMs": 700,
        },
    })
    checks.append(("slow Activity command cannot count as a complete HOME sample", (
        not slow_activity_checks["homeObservationCommandsComplete"]
        and not slow_activity_checks["homeTopResumed"]
        and slow_activity_observations["homeActivity"]["termination"] == "command-timeout"
    )))
    checks.append(("HOME observation backoff caps full dumpsys frequency without weakening stable streak", (
        HOME_MAX_FULL_SAMPLES == 4
        and [_home_sample_backoff_seconds(i) for i in range(5)] == [0.0, 0.35, 0.75, 1.15, 1.15]
        and HOME_ANR_RECOVERY_BUDGET_SECONDS == 4.0
        and HOME_ANR_SELF_CLEAR_INTERVALS_SECONDS == (0.20, 0.45)
        and STABLE_SAMPLES == 3
    )))
    recovered_home_state = {
        "homeObservationSampleCompleted": True,
        "homeAnrRecovery": {"status": "restarted-anr-overlay-cleared"},
    }
    self_cleared_home_state = {
        "homeAnrRecovery": {"status": "self-cleared-or-focus-transitioned"},
    }
    failed_anr_home_state = {
        "homeAnrRecovery": {"status": "exhausted-anr-persists-after-restart"},
    }
    checks.append(("only a verified ANR overlay clearance permits one bounded extra HOME sample", (
        _home_sample_limit({}) == HOME_MAX_FULL_SAMPLES
        and _home_sample_limit(recovered_home_state)
            == HOME_MAX_FULL_SAMPLES + HOME_ANR_EXTRA_STABILITY_SAMPLES
        and _home_sample_limit(self_cleared_home_state)
            == HOME_MAX_FULL_SAMPLES + HOME_ANR_EXTRA_STABILITY_SAMPLES
        and _home_sample_limit(failed_anr_home_state) == HOME_MAX_FULL_SAMPLES
        and HOME_ANR_EXTRA_STABILITY_SAMPLES == 1
        and INFRA_HOME_BUDGET_SECONDS == 12.0
    )))
    # Reproduce the observed #1157 sequence with measured sample/recovery/backoff
    # costs. The fifth full HOME observation fits the original 12s HOME slice.
    simulated_deadline = 12.0
    simulated_elapsed = 0.0
    simulated_home_samples = 0
    simulated_home_streak = 0
    simulated_state = {}
    if not _home_sample_can_start(
        simulated_deadline, simulated_elapsed, simulated_state
    ):
        raise AssertionError("first HOME sample must fit the unchanged phase reserve")
    simulated_elapsed += 0.783
    simulated_home_samples += 1
    simulated_home_state = {
        "homeObservationSampleCompleted": True,
        "homeAnrRecovery": {"status": "restarted-anr-overlay-cleared"},
    }
    simulated_elapsed += 1.464
    simulated_checks = (
        {"homeWindowFocus": False},
        {"homeWindowFocus": True},
        {"homeWindowFocus": True},
        {"homeWindowFocus": True},
    )
    simulated_costs = (0.547, 0.329, 0.301, 0.301)
    for check, cost in zip(simulated_checks, simulated_costs):
        simulated_elapsed += _home_sample_backoff_seconds(simulated_home_samples)
        if (
            simulated_home_samples >= _home_sample_limit(simulated_home_state)
            or not _home_sample_can_start(
                simulated_deadline, simulated_elapsed, simulated_home_state
            )
        ):
            break
        simulated_elapsed += cost
        simulated_home_samples += 1
        simulated_home_streak = _next_stable_streak(
            simulated_home_streak, check, True
        )
    simulated_home_deadline_remaining = simulated_deadline - simulated_elapsed
    checks.append(("confirmed ANR recovery obtains three consecutive HOME focus samples within 12s", (
        simulated_home_samples == 5
        and simulated_home_streak == STABLE_SAMPLES
        and simulated_elapsed < simulated_deadline
        and simulated_home_deadline_remaining
            >= _home_sample_reserve_seconds(simulated_home_state)
    )))
    checks.append(("HOME sample reserve prevents a partial last observation", (
        abs(_home_sample_reserve_seconds({}) - 11.9) < 1e-6
        and abs(_home_sample_reserve_seconds({"homeObservationSampleCompleted": True}) - 3.4) < 1e-6
        and _home_sample_can_start(100.0, 88.1, {}) is True
        and _home_sample_can_start(100.0, 88.1001, {}) is False
        and _home_sample_can_start(
            100.0, 96.61, {"homeObservationSampleCompleted": True}
        ) is False
        and _home_sample_can_start(
            100.0, 96.6, {"homeObservationSampleCompleted": True}
        ) is True
    )))

    # Core and HOME use separate slices of the same infra deadline; incomplete
    # samples reset streaks rather than contributing stability.
    home_deadline_fixture, core_deadline_fixture = _infra_phase_deadlines(100.0, 130.0, 12.0)
    checks.append(("infra phase budgets preserve 12s HOME and remaining 18s core slices", (
        home_deadline_fixture == 112.0 and core_deadline_fixture == 130.0
    )))
    checks.append(("core per-command caps fit 16-command fallback path inside 18s core slice", (
        INFRA_COMMAND_LIMIT_SECONDS == 0.9
        and 16 * INFRA_COMMAND_LIMIT_SECONDS <= 18.0
    )))
    short_home_deadline, short_core_deadline = _infra_phase_deadlines(10.0, 13.0, 12.0)
    checks.append(("short infra stages partition rather than overrun the deadline", (
        abs(short_home_deadline - 11.2) < 1e-6 and short_core_deadline == 13.0
    )))
    checks.append(("incomplete and failed observations reset stable streak", (
        _next_stable_streak(2, {"gate": True}, False) == 0
        and _next_stable_streak(2, {"gate": False}, True) == 0
        and _next_stable_streak(2, {"gate": True}, True) == 3
    )))
    checks.append(("core 3/3 cannot mask incomplete HOME stability and reports a failed gate", (
        _infra_stability_failure_classification(2, 3, 5, 5, 4.0, 18.0)
            == "FAIL_HOME_STABILITY_SAMPLE_LIMIT"
        and _infra_stability_failure_classification(2, 3, 5, 5, 0.0, 18.0)
            == "TIMEOUT_INFRA_HOME"
        and _infra_stability_failure_classification(3, 2, 5, 5, 4.0, 0.0)
            == "TIMEOUT_INFRA_CORE"
        and _infra_stability_failure_classification(3, 3, 5, 5, 4.0, 18.0) == ""
        and [
            name for name, passed in {
                "homeStableSamples": 2 >= STABLE_SAMPLES,
                "coreInfrastructureStableSamples": 3 >= STABLE_SAMPLES,
            }.items() if not passed
        ] == ["homeStableSamples"]
    )))

    # Android emulator NAT / network stack fixtures use realistic route and host output.
    android_emulator_route = "default via 10.0.2.2 dev eth0 proto static metric 100\n"
    android_emulator_proc_route = (
        "Iface Destination Gateway Flags RefCnt Use Metric Mask MTU Window IRTT\n"
        "eth0 00000000 0202000A 0003 0 0 100 00000000 0 0 0\n"
    )
    android_connectivity_without_validated = (
        "ConnectivityService:\n"
        "  NetworkAgentInfo{network{101} handle{...} created 100ms ago}\n"
        "  NetworkCapabilities: [ Transports: WIFI Capabilities: "
        "INTERNET&NOT_RESTRICTED&TRUSTED&NOT_VPN&NOT_CAPTIVE_PORTAL ]\n"
    )
    network_fixture_defaults = {
        "ipDefault": {"rc": 0, "output": android_emulator_route},
        "ipMain": {"rc": 0, "output": android_emulator_route},
        "procRoute": {"rc": 0, "output": android_emulator_proc_route},
        "dns1": {"rc": 0, "output": "10.0.2.3\n"},
        "dns2": {"rc": 0, "output": "10.0.2.4\n"},
        "host": {"rc": 0, "output": ""},
        "connectivity": {"rc": 0, "output": android_connectivity_without_validated},
    }

    def run_network_fixture(host_name, overrides=None):
        fixture = {
            key: dict(value) for key, value in network_fixture_defaults.items()
        }
        if overrides:
            for key, value in overrides.items():
                fixture[key] = dict(value)
        command_order = []

        def record(key, args, command_limit=None):
            command_order.append(key)
            response = fixture[key]
            return {
                "rc": response["rc"],
                "output": response["output"],
                "elapsedMs": response.get("elapsedMs", 9),
                "command": ["shell", *args],
                "deadlineRemainingMs": 9000,
                "commandTimeoutMs": round((command_limit or COMMAND_LIMIT_SECONDS) * 1000),
                "termination": response.get("termination", "completed"),
            }

        def fake_network_shell(_serial, _deadline, *args, command_limit=None):
            if args == (_network_route_resolver_batch_command(),):
                command_order.append("routeResolverBatch")
                keys = ["ipDefault", "ipMain", "procRoute", "dns1", "dns2"]
                parts = []
                for index, key in enumerate(keys):
                    parts.append(fixture[key]["output"])
                    parts.append(f"__NQV_NET_RC_{index}__:{fixture[key]['rc']}\n")
                    if index + 1 < len(keys):
                        parts.append(f"__NQV_NET_NEXT_{index + 1}__\n")
                return {
                    "rc": 0, "output": "".join(parts), "elapsedMs": 9,
                    "command": ["shell", *args], "deadlineRemainingMs": 9000,
                    "commandTimeoutMs": round((command_limit or COMMAND_LIMIT_SECONDS) * 1000),
                    "termination": "completed",
                }
            if args == ("dumpsys", "connectivity"):
                return record("connectivity", args, command_limit)
            raise AssertionError("Unexpected network fixture command: " + repr(args))

        def fake_network_run(_serial, args, _deadline, command_limit=None):
            if args[:5] != ["shell", "toybox", "host", "-t", "A"]:
                raise AssertionError("Unexpected network host command: " + repr(args))
            if args[-1] != host_name:
                raise AssertionError("Network gate queried the wrong target host: " + repr(args))
            return record("host", args, command_limit)

        with patch(__name__ + "._shell", side_effect=fake_network_shell), patch(
            __name__ + "._run", side_effect=fake_network_run
        ):
            result_checks, result_observations = _network_sample(
                "emulator-5554", time.monotonic() + 15.0, host_name
            )
        return result_checks, result_observations, command_order

    youtube_network_checks, youtube_network_observations, youtube_network_order = run_network_fixture(
        "www.youtube.com",
        {"host": {
            "rc": 0,
            "output": "www.youtube.com has address 142.250.72.14\n",
        }},
    )
    checks.append(("YouTube target host passes with NAT route and INTERNET but no VALIDATED", (
        all(youtube_network_checks.values())
        and youtube_network_observations["networkGatePolicy"]["targetHost"] == "www.youtube.com"
        and not youtube_network_observations["networkGatePolicy"]["validatedConnectivityObserved"]
        and youtube_network_observations["networkGatePolicy"]["validatedConnectivityRequired"] is False
    )))
    checks.append(("network commands are ordered batched-route/resolver then host then connectivity", (
        youtube_network_order == ["routeResolverBatch", "host", "connectivity"]
    )))
    _batch_records = _parse_network_route_resolver_batch({
        "rc": 0, "termination": "completed", "elapsedMs": 5,
        "output": "default via 10.0.2.2 dev eth0\n__NQV_NET_RC_0__:0\n",
    })
    checks.append(("truncated route/resolver batch fails closed per record", (
        _batch_records["ipRouteDefault"]["termination"] == "completed"
        and _batch_records["dns1"]["termination"] == "batch-parse-failed"
        and _batch_records["dns1"]["rc"] == 124
    )))
    checks.append(("network sample slice funds three stable samples in 15s", (
        _network_sample_slice(115.0, 100.0, 0) == 5.0
        and _network_sample_slice(115.0, 105.0, 1) == 5.0
        and _network_sample_slice(115.0, 113.5, 2) is None
        and _network_sample_slice(115.0, 100.0, 2) == 15.0
    )))
    suggest_network_checks, suggest_network_observations, _ = run_network_fixture(
        "suggestqueries.google.com",
        {"host": {
            "rc": 0,
            "output": "suggestqueries.google.com has address 142.250.72.1\n",
        }},
    )
    checks.append(("Suggest target host is independently resolved", (
        all(suggest_network_checks.values())
        and suggest_network_observations["networkGatePolicy"]["targetHost"] == "suggestqueries.google.com"
    )))
    no_route_checks, _, _ = run_network_fixture(
        "www.youtube.com",
        {
            "ipDefault": {"rc": 0, "output": "10.0.2.0/24 dev eth0 proto kernel\n"},
            "ipMain": {"rc": 0, "output": "10.0.2.0/24 dev eth0 proto kernel\n"},
            "procRoute": {
                "rc": 0,
                "output": (
                    "Iface Destination Gateway Flags RefCnt Use Metric Mask MTU Window IRTT\n"
                    "eth0 00000000 0202000A 0002 0 0 100 00000000 0 0 0\n"
                ),
            },
            "host": {"rc": 0, "output": "www.youtube.com has address 142.250.72.14\n"},
        },
    )
    checks.append(("network gate rejects absent default route despite DNS response", (
        not no_route_checks["guestDefaultRoute"]
    )))
    failed_dns_checks, _, _ = run_network_fixture(
        "www.youtube.com",
        {"host": {"rc": 0, "output": "Host www.youtube.com not found: 3(NXDOMAIN)\n"}},
    )
    checks.append(("network gate rejects DNS NXDOMAIN even when route exists", (
        failed_dns_checks["guestDefaultRoute"]
        and not failed_dns_checks["guestDnsResolution"]
    )))
    captive_network_checks, _, _ = run_network_fixture(
        "www.youtube.com",
        {
            "host": {"rc": 0, "output": "www.youtube.com has address 142.250.72.14\n"},
            "connectivity": {
                "rc": 0,
                "output": "NetworkAgentInfo{wifi} NetworkCapabilities: [ Capabilities: INTERNET&CAPTIVE_PORTAL ]",
            },
        },
    )
    checks.append(("network gate rejects captive portal while retaining host DNS evidence", (
        not captive_network_checks["noCaptivePortal"]
        and captive_network_checks["guestDnsResolution"]
    )))
    mixed_portal = _connectivity_diagnostics(
        "NetworkCapabilities: INTERNET&NOT_CAPTIVE_PORTAL\n"
        "OtherNetworkCapabilities: INTERNET&CAPTIVE_PORTAL"
    )
    checks.append(("any simultaneous captive network is still reported", mixed_portal["captivePortalObserved"]))
    incomplete_network_checks, incomplete_network_observations, _ = run_network_fixture(
        "www.youtube.com",
        {"connectivity": {
            "rc": 124, "output": "probe-deadline-expired-before-command",
            "termination": "deadline-expired-before-command", "elapsedMs": 0,
        }},
    )
    checks.append(("unrun ConnectivityService command makes network sample incomplete", (
        not incomplete_network_checks["networkCommandsComplete"]
        and not incomplete_network_checks["connectivityStateObservable"]
        and incomplete_network_observations["connectivity"]["elapsedMs"] == 0
    )))
    checks.append(("Android emulator NAT gateway and proc route identify the default route", (
        _default_route(android_emulator_route)
        and _proc_net_route_default(android_emulator_proc_route)
    )))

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
