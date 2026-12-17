#!/usr/bin/env python3
"""Deterministic budget and classification helpers for emulator UI recovery."""
from __future__ import annotations

import math


MIN_UI_ATTEMPT_SECONDS = 1.25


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
        "PASS: fair UIAutomator attempt budgets; transient recovery; persistent timeout "
        "remains failure; phase-independent/suite-bounded postmortem; truthful PID/ANR/ADB classification",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(run_fixtures())
