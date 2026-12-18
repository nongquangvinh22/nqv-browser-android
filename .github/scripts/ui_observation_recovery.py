#!/usr/bin/env python3
"""Deterministic budget and classification helpers for emulator UI recovery."""
from __future__ import annotations

import math


MIN_UI_ATTEMPT_SECONDS = 1.25
LAUNCHER_OBSERVATION_TIMEOUT_SECONDS = 12.0
LAUNCHER_OBSERVATION_ATTEMPTS = 3
LAUNCHER_MIN_ATTEMPT_SECONDS = 3.25
LAUNCHER_COMMAND_TIMEOUT_SECONDS = 4.0
LAUNCHER_MAX_GESTURES = 2


def ui_attempt_timeout(remaining_seconds: float, attempts_remaining: int,
                       command_timeout: float,
                       minimum_attempt_seconds: float = MIN_UI_ATTEMPT_SECONDS) -> float | None:
    """Share the remaining observation budget fairly; yield rather than fake retries."""
    values = (remaining_seconds, command_timeout, minimum_attempt_seconds)
    if any(not math.isfinite(float(value)) for value in values):
        raise ValueError("UI recovery budgets must be finite")
    if attempts_remaining <= 0:
        raise ValueError("attempts_remaining must be positive")
    if remaining_seconds <= 0 or command_timeout <= 0 or minimum_attempt_seconds <= 0:
        return None
    fair_share = float(remaining_seconds) / int(attempts_remaining)
    if fair_share < float(minimum_attempt_seconds):
        return None
    return min(float(command_timeout), fair_share)


def launcher_attempt_timeout(remaining_seconds: float, attempts_remaining: int,
                             command_timeout: float = LAUNCHER_COMMAND_TIMEOUT_SECONDS) -> float | None:
    """Reserve enough per attempt for a measured ~2.36s dump plus XML pull/parse."""
    return ui_attempt_timeout(
        remaining_seconds,
        attempts_remaining,
        command_timeout,
        minimum_attempt_seconds=LAUNCHER_MIN_ATTEMPT_SECONDS,
    )


def classify_launcher_hierarchy(
    *,
    launcher_package: str,
    node_packages: list[str],
    resource_ids: list[str],
    visible_text: str,
    target_prefix: str = "NQV Brow",
) -> str:
    """Classify only explicit Launcher3 workspace/drawer accessibility markers."""
    launcher = launcher_package.casefold()
    if not launcher or launcher not in {item.casefold() for item in node_packages}:
        return "foreign-window"

    ids = [item.casefold() for item in resource_ids]
    text = visible_text.casefold()
    drawer_markers = (
        "apps_view",
        "apps_list_view",
        "apps_recycler_view",
        "all_apps",
        "search_container_all_apps",
        "search_box_input",
        "apps_search",
    )
    workspace_markers = ("workspace", "hotseat")
    drawer_visible = any(marker in resource_id for marker in drawer_markers for resource_id in ids)
    workspace_visible = any(marker in resource_id for marker in workspace_markers for resource_id in ids)

    if drawer_visible:
        return "app-drawer-target-visible" if target_prefix.casefold() in text else "app-drawer"
    if workspace_visible:
        return "home"
    return "unknown"


def launcher_drawer_outcome(state: str, gesture_attempt: int,
                            max_gestures: int = LAUNCHER_MAX_GESTURES) -> str:
    """Keep app-label failure separate from a drawer that never opened."""
    if state == "app-drawer-target-visible":
        return "pass"
    if state == "app-drawer":
        return "target-not-found"
    if state == "home":
        return "retry-gesture" if gesture_attempt < max_gestures else "drawer-not-open"
    return "observation-unavailable"


def app_owned_fallback_allowed(resumed_activity_line: str, app_package: str) -> bool:
    """App-owned snapshots are only meaningful while an NQV Activity is resumed."""
    line = resumed_activity_line.casefold()
    package = app_package.casefold()
    if not package or package not in line:
        return False
    return ".mainactivity" in line or ".privateactivity" in line


def diagnostic_timeout_budget(requested_seconds: float, suite_remaining_seconds: float,
                              minimum_seconds: float = 0.05) -> float:
    """Bound post-mortem commands by the suite hard deadline, not an expired feature phase."""
    requested = float(requested_seconds)
    suite_remaining = float(suite_remaining_seconds)
    if not math.isfinite(requested) or not math.isfinite(suite_remaining):
        raise ValueError("diagnostic budgets must be finite")
    if requested <= 0 or suite_remaining <= minimum_seconds:
        raise TimeoutError(
            "post-mortem diagnostic budget exhausted by suite hard deadline"
        )
    return min(requested, suite_remaining)


def classify_postmortem(adb_state: str, pid_probe_succeeded: bool,
                        app_pid: str, anr_evidence: bool) -> str:
    """Classify only what successful independent probes actually establish."""
    if anr_evidence:
        return "app-anr-evidence"
    state = adb_state.strip().casefold()
    if any(marker in state for marker in ("offline", "unauthorized", "no devices")):
        return "emulator-transport-unavailable"
    if state != "device":
        return "unknown-adb-state-probe-failed"
    if not pid_probe_succeeded:
        return "unknown-pid-probe-failed"
    if not app_pid.strip():
        return "app-process-not-running"
    return "app-process-alive-main-looper-unverified"


def run_fixtures() -> int:
    assert ui_attempt_timeout(90.0, 10, 14.0) == 9.0
    assert ui_attempt_timeout(2.4, 10, 14.0) is None
    assert ui_attempt_timeout(3.0, 1, 14.0) == 3.0
    assert ui_attempt_timeout(0.0, 1, 14.0) is None

    # Measured #1018: the dump consumed 2.359s; the old 3s outer wait gave a
    # single 2.4s attempt no time to pull/parse XML, then less than MIN_UI_ATTEMPT.
    first_allowance = launcher_attempt_timeout(
        LAUNCHER_OBSERVATION_TIMEOUT_SECONDS,
        LAUNCHER_OBSERVATION_ATTEMPTS,
    )
    assert first_allowance == 4.0 and first_allowance >= 2.359 + 0.5
    remaining = LAUNCHER_OBSERVATION_TIMEOUT_SECONDS
    attempts_remaining = LAUNCHER_OBSERVATION_ATTEMPTS
    observations = iter((
        ("transient-empty-after-slow-dump", 2.359 + 0.35),
        ("valid-hierarchy", 2.1),
    ))
    recovered = False
    attempts_started = 0
    for _ in range(LAUNCHER_OBSERVATION_ATTEMPTS):
        allowance = launcher_attempt_timeout(remaining, attempts_remaining)
        if allowance is None:
            break
        outcome, elapsed = next(observations)
        attempts_started += 1
        assert elapsed <= allowance
        remaining -= elapsed
        attempts_remaining -= 1
        if outcome == "valid-hierarchy":
            recovered = True
            break
        remaining -= 0.5  # state-aware transient-observation backoff
    assert recovered and attempts_started == 2

    # A persistent transport/observation failure does not fabricate a hierarchy.
    remaining = LAUNCHER_OBSERVATION_TIMEOUT_SECONDS
    attempts_remaining = LAUNCHER_OBSERVATION_ATTEMPTS
    failures = 0
    for elapsed in (2.359 + 0.35, 2.359 + 0.35, 2.359 + 0.35):
        allowance = launcher_attempt_timeout(remaining, attempts_remaining)
        if allowance is None:
            break
        assert elapsed <= allowance
        failures += 1
        remaining -= elapsed
        attempts_remaining -= 1
        if attempts_remaining:
            remaining -= 0.5
    assert failures == 3

    launcher_pkg = "com.google.android.apps.nexuslauncher"
    drawer_resources = [
        "com.google.android.apps.nexuslauncher:id/apps_view",
        "com.google.android.apps.nexuslauncher:id/apps_recycler_view",
    ]
    workspace_resources = [
        "com.google.android.apps.nexuslauncher:id/workspace",
        "com.google.android.apps.nexuslauncher:id/hotseat",
    ]
    packages = [launcher_pkg, launcher_pkg]
    assert classify_launcher_hierarchy(
        launcher_package=launcher_pkg,
        node_packages=packages,
        resource_ids=workspace_resources,
        visible_text="Search",
    ) == "home"
    assert launcher_drawer_outcome("home", 1) == "retry-gesture"
    assert launcher_drawer_outcome("home", 2) == "drawer-not-open"

    assert classify_launcher_hierarchy(
        launcher_package=launcher_pkg,
        node_packages=packages,
        resource_ids=drawer_resources,
        visible_text="Search apps",
    ) == "app-drawer"
    assert launcher_drawer_outcome("app-drawer", 2) == "target-not-found"
    assert launcher_drawer_outcome("app-drawer-target-visible", 1) == "pass"
    assert launcher_drawer_outcome("unknown", 1) == "observation-unavailable"
    assert classify_launcher_hierarchy(
        launcher_package=launcher_pkg,
        node_packages=["com.android.systemui"],
        resource_ids=drawer_resources,
        visible_text="NQV Brow",
    ) == "foreign-window"

    # Label missing from a valid app-drawer hierarchy remains a real assertion;
    # a drawer that never opened and a missing hierarchy are separate harness results.
    assert launcher_drawer_outcome("app-drawer", 1) != "pass"
    assert launcher_drawer_outcome("home", 2) == "drawer-not-open"
    assert launcher_drawer_outcome("unknown", 2) == "observation-unavailable"

    assert not app_owned_fallback_allowed(
        "topResumedActivity=ActivityRecord{u0 com.google.android.apps.nexuslauncher/.NexusLauncherActivity}",
        "vn.nongquangvinh.nqvbrowser",
    )
    assert app_owned_fallback_allowed(
        "topResumedActivity=ActivityRecord{u0 vn.nongquangvinh.nqvbrowser/.MainActivity}",
        "vn.nongquangvinh.nqvbrowser",
    )
    assert app_owned_fallback_allowed(
        "topResumedActivity=ActivityRecord{u0 vn.nongquangvinh.nqvbrowser/.PrivateActivity}",
        "vn.nongquangvinh.nqvbrowser",
    )

    # A transient first observation can recover on the next fairly-budgeted try.
    remaining = 6.0
    simulated_attempts = 2
    outcomes = iter(("timeout", "valid-hierarchy"))
    recovered = None
    attempts_started = 0
    while simulated_attempts:
        allowance = ui_attempt_timeout(remaining, simulated_attempts, 4.0)
        if allowance is None:
            break
        attempts_started += 1
        outcome = next(outcomes)
        if outcome == "valid-hierarchy":
            recovered = outcome
            break
        remaining -= allowance
        simulated_attempts -= 1
    assert recovered == "valid-hierarchy" and attempts_started == 2

    # A real persistent freeze/timeout remains a failure; no retry fabricates success.
    remaining = 6.0
    simulated_attempts = 2
    failures = 0
    while simulated_attempts:
        allowance = ui_attempt_timeout(remaining, simulated_attempts, 4.0)
        if allowance is None:
            break
        failures += 1
        remaining -= allowance
        simulated_attempts -= 1
    assert failures == 2 and simulated_attempts == 0

    assert diagnostic_timeout_budget(8.0, 120.0) == 8.0
    assert diagnostic_timeout_budget(8.0, 2.0) == 2.0
    try:
        diagnostic_timeout_budget(8.0, 0.01)
    except TimeoutError:
        pass
    else:
        raise AssertionError("diagnostics must stop at the suite hard deadline")

    assert classify_postmortem("device", True, "1234", False) == (
        "app-process-alive-main-looper-unverified"
    )
    assert classify_postmortem("device", True, "1234", True) == "app-anr-evidence"
    assert classify_postmortem("offline", True, "1234", False) == (
        "emulator-transport-unavailable"
    )
    assert classify_postmortem("unknown", True, "1234", False) == (
        "unknown-adb-state-probe-failed"
    )
    assert classify_postmortem("device", True, "", False) == "app-process-not-running"
    assert classify_postmortem("device", False, "", False) == "unknown-pid-probe-failed"

    print(
        "PASS: launcher observation receives 3 fair >=3.25s attempts within 12s; "
        "slow dump recovers when hierarchy arrives; drawer retries only after a valid "
        "workspace hierarchy; absent label in valid drawer remains FAIL_ASSERT; "
        "missing hierarchy is TIMEOUT_UI_OBSERVATION; app-owned fallback is foreground-only; "
        "existing transport/ANR classifications remain strict",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(run_fixtures())
