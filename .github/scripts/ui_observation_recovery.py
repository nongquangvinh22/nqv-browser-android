#!/usr/bin/env python3
"""Deterministic budget and classification helpers for emulator UI recovery."""
from __future__ import annotations

import ast
import difflib
import math
import re
from pathlib import Path
from menu_scroll_policy import (
    menu_scroll_contract_reason,
    run_fixtures as run_menu_scroll_policy_fixtures,
    validate_menu_scroll_contract_reasons,
)


MIN_UI_ATTEMPT_SECONDS = 1.25
LAUNCHER_PACKAGE = "com.google.android.apps.nexuslauncher"
LAUNCHER_OBSERVATION_TIMEOUT_SECONDS = 12.0
# One short, deadline-bounded sample before retrying a transient non-idle input state.
LAUNCHER_READINESS_SAMPLE_INTERVAL_SECONDS = 0.2
LAUNCHER_OBSERVATION_ATTEMPTS = 2
LAUNCHER_MIN_ATTEMPT_SECONDS = 3.25
LAUNCHER_COMMAND_TIMEOUT_SECONDS = 4.0
LAUNCHER_RETRY_BACKOFF_SECONDS = (0.25,)
LAUNCHER_RETRY_RECOVERY_RESERVE_SECONDS = 3.5
LAUNCHER_FINAL_RECHECK_RESERVE_SECONDS = 1.0
LAUNCHER_MAX_GESTURES = 2

# A complete generic hierarchy attempt must include dump + pull + XML parse.
# The 3.25s floor is backed by the measured 2.359s dump plus pull/parse overhead.
UI_SNAPSHOT_MIN_ATTEMPT_SECONDS = LAUNCHER_MIN_ATTEMPT_SECONDS
# The fallback has a hard 2s foreground-owner probe and at least 2.75s for
# pidof + receiver marker + resumed-Activity marker, plus a small command margin.
# Fast dumpsys reads must keep polling through an Activity handoff without ending
# the owner phase early; the absolute owner deadline remains the controlling bound.
APP_VIEW_OWNER_PROBE_MAX_SECONDS = 2.0
APP_VIEW_OWNER_PROBE_MAX_ATTEMPTS = 12
APP_VIEW_OWNER_PROBE_ATTEMPT_MAX_SECONDS = 0.90
APP_VIEW_OWNER_PROBE_RETRY_BACKOFF_SECONDS = 0.10
APP_VIEW_MARKER_READ_MINIMUM_SECONDS = 2.75
APP_VIEW_FALLBACK_MINIMUM_SECONDS = 5.0
# Preserve the app-declared 2.20s Main-Looper start watchdog, a 250ms poll
# tail, and a bounded result-read window inside the original fallback deadline.
APP_VIEW_SNAPSHOT_MAIN_LOOPER_START_SECONDS = 2.20
APP_VIEW_SNAPSHOT_PROGRESS_POLL_TAIL_SECONDS = 0.25
APP_VIEW_SNAPSHOT_RESULT_READ_RESERVE_SECONDS = 1.25
# A Web-DOM sample publishes native nodes first and appends DOM nodes from
# the evaluateJavascript callback, so its result window also funds that
# callback. Bounded destination windows are shorter than watchdog+poll+
# this reserve; see app_view_bounded_progress_cap_eligible (#1596).
APP_VIEW_WEB_DOM_RESULT_READ_RESERVE_SECONDS = 3.5
APP_VIEW_SNAPSHOT_RETRY_RESULT_READ_RESERVE_SECONDS = 0.25
APP_VIEW_SNAPSHOT_RETRY_DISPATCH_RESERVE_SECONDS = 0.20
APP_VIEW_SNAPSHOT_PROGRESS_MAX_SECONDS = 16.0
UI_OBSERVATION_GRACE_CUSHION_SECONDS = 0.5
UI_OBSERVATION_GRACE_MAX_SECONDS = (
    UI_SNAPSHOT_MIN_ATTEMPT_SECONDS
    + APP_VIEW_FALLBACK_MINIMUM_SECONDS
    + UI_OBSERVATION_GRACE_CUSHION_SECONDS
)
MAX_PROGRESS_GRACE_GRANTS_PER_SECTION = 20
UI_AUTOMATOR_OBSERVATION_REQUIRED_SECONDS = (
    UI_SNAPSHOT_MIN_ATTEMPT_SECONDS
    + APP_VIEW_FALLBACK_MINIMUM_SECONDS
    + UI_OBSERVATION_GRACE_CUSHION_SECONDS
)
APP_VIEW_DIRECT_FALLBACK_REQUIRED_SECONDS = (
    APP_VIEW_FALLBACK_MINIMUM_SECONDS
    + UI_OBSERVATION_GRACE_CUSHION_SECONDS
)
# A second menu sample can reuse only the exact owner/receiver identities from
# the immediately preceding app-owned snapshot. The new nonce still has its own
# Main-Looper watchdog, progress tail, result-read reserve and bounded dispatch.
APP_VIEW_WARM_SNAPSHOT_DISPATCH_RECEIPT_RESERVE_SECONDS = 0.50
APP_VIEW_WARM_SNAPSHOT_CUSHION_SECONDS = 0.20
# One complete snapshot: Main-Looper watchdog + poll tail + result-read reserve
# + one bounded dispatch/receipt call. Do not gate on a hypothetical HWUI retry,
# worst-case owner-poll count, or a cushion; clamp each actual operation to deadline.
APP_VIEW_WARM_SNAPSHOT_MIN_SINGLE_DISPATCH_SECONDS = (
    APP_VIEW_SNAPSHOT_MAIN_LOOPER_START_SECONDS
    + APP_VIEW_SNAPSHOT_PROGRESS_POLL_TAIL_SECONDS
    + APP_VIEW_SNAPSHOT_RESULT_READ_RESERVE_SECONDS
    + APP_VIEW_WARM_SNAPSHOT_DISPATCH_RECEIPT_RESERVE_SECONDS
)
# Enforce the verified warm second-sample reserve: one complete dispatch plus
# the measured 200ms owner-revalidation cushion. The dispatch-only floor above
# remains distinct and applies after owner/receiver revalidation.
APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS = (
    APP_VIEW_WARM_SNAPSHOT_MIN_SINGLE_DISPATCH_SECONDS
    + APP_VIEW_WARM_SNAPSHOT_CUSHION_SECONDS
)
# #1563: cold stall (3.609s) + quiescence + sample1 (2.743s) + poll left
# 3.007s, below the 4.40s reserve, so the budget gate terminally refused
# the second sample before dispatch even though every step of a warm
# dispatch is deadline-capped and a renewed stall fails closed at the
# original deadline. The final-sample floor is the reserve minus the
# Main-Looper watchdog: cushion + dispatch/receipt + poll tail +
# result-read reserve. It only funds one last same-owner dispatch when
# exactly one closed sample is already proven; the reserve itself, the
# two-sample proof and owner revalidation are unchanged.
APP_VIEW_FINAL_SAMPLE_MIN_SECONDS = (
    APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS
    - APP_VIEW_SNAPSHOT_MAIN_LOOPER_START_SECONDS
)
MENU_CLOSED_PROOF_POLL_SECONDS = 0.20
MENU_NONOBSERVATION_COOLDOWN_SECONDS = 0.45
MENU_NONOBSERVATION_GUARD_SECONDS = 0.05


def menu_observation_proof_samples_needed(
    expected_state: str | None,
    last_state: str,
    closed_streak: int = 0,
) -> int:
    """Samples still required to prove the waiter's decisive state.

    #1602: theme-toggle/tab-grid scroll waits expect ``open``, but the
    waiter reported zero closed samples needed, so no proof reserve
    bounded the first attempt and every recovery gate fell back to
    the full warm reserve. A slow first non-observation could thus
    make recovery mathematically impossible before the caller
    deadline even though one open sample is decisive. Expected-open
    therefore needs one proof sample until it lands; expected-closed
    (and the conservative either-state waiter, where closed needs
    two) keeps the two-closed-sample proof. Owner/nonce checks and
    the original deadline are unchanged.
    """
    if expected_state not in (None, "open", "closed"):
        raise ValueError("menu expected state must be open, closed, or None")
    if last_state not in ("open", "closed", "unknown"):
        raise ValueError("menu last state must be open, closed, or unknown")
    if type(closed_streak) is not int or closed_streak < 0 or closed_streak > 2:
        raise ValueError("menu closed streak must be an integer from 0 to 2")
    if expected_state == "open":
        return 0 if last_state == "open" else 1
    if last_state != "closed":
        return 2
    return max(0, 2 - closed_streak)


def menu_closed_proof_reserve_seconds(
    samples_needed: int,
    previous_snapshot_verified: bool,
) -> float:
    """Reserve every still-required closed sample, not only the next one.

    #1585 exhausted the original 10s menu-close deadline with samples=0:
    each proven non-observation preserved only one warm/final dispatch, so
    repeated unavailable hierarchies consumed the budget needed for the
    two-sample proof. A verified owner funds later samples at the final
    floor; a cold first sample still needs the complete direct route.
    """
    if type(samples_needed) is not int or samples_needed < 0 or samples_needed > 2:
        raise ValueError("menu closed samples needed must be an integer from 0 to 2")
    if type(previous_snapshot_verified) is not bool:
        raise TypeError("menu closed proof owner verification must be boolean")
    if samples_needed == 0:
        return 0.0
    if previous_snapshot_verified:
        return (
            samples_needed * APP_VIEW_FINAL_SAMPLE_MIN_SECONDS
            + (samples_needed - 1) * MENU_CLOSED_PROOF_POLL_SECONDS
        )
    # Cold route floor already funds owner/marker/dispatch/progress/result
    # for the first sample; after it lands the owner is verified and the
    # second sample uses the warm final-sample floor inside that window.
    return APP_VIEW_DIRECT_FALLBACK_REQUIRED_SECONDS


def menu_closed_recovery_floor_seconds(
    samples_needed: int,
    previous_snapshot_verified: bool,
) -> float:
    """Floor for dispatching one recovery attempt after a non-observation.

    #1601 (764): tabs-and-thumbnails, tap "Tab mới", one partial
    unknown sample (sampleCount=1). The bounded attempt slice cut a
    transport non-observation at its reserve boundary, leaving
    exactly final-sample floor + poll + guard (2.45s), but every
    recovery gate then demanded the full two-sample proof reserve
    (4.60s) -- or reserve + 0.45s cooldown -- so the deferred
    transport recovery was terminal even though a deadline-capped
    recovery dispatch plus the final sample still fit. The proof
    reserve funds two samples from scratch; a recovery attempt is
    itself one of those samples, capped at the reserve-after
    boundary, so its dispatch floor is the final sample it must
    preserve after landing closed, plus poll and guard. Needed=1
    is the final dispatch itself (2.20s, no cooldown double-charge:
    cooldown sleep is slack-only above the reserve). Cold routes
    keep the complete direct gate. Two closed samples, owner/nonce
    revalidation and the original deadline are unchanged; below
    this floor recovery still fails closed.
    """
    if type(samples_needed) is not int or samples_needed < 0 or samples_needed > 2:
        raise ValueError("menu closed samples needed must be an integer from 0 to 2")
    if type(previous_snapshot_verified) is not bool:
        raise TypeError("menu closed recovery owner verification must be boolean")
    if samples_needed == 0:
        return 0.0
    if not previous_snapshot_verified:
        return APP_VIEW_DIRECT_FALLBACK_REQUIRED_SECONDS
    if samples_needed == 1:
        return APP_VIEW_FINAL_SAMPLE_MIN_SECONDS
    return (
        APP_VIEW_FINAL_SAMPLE_MIN_SECONDS
        + MENU_CLOSED_PROOF_POLL_SECONDS
        + MENU_NONOBSERVATION_GUARD_SECONDS
    )


def menu_closed_nonobservation_slice_seconds(
    remaining_seconds: float,
    samples_needed: int,
    previous_snapshot_verified: bool,
) -> float | None:
    """Bound one unavailable attempt while preserving the full proof.

    Return None when the proof reserve plus one bounded cooldown cannot
    fit; callers then keep their existing final-dispatch behaviour and
    still fail closed at the original deadline.
    """
    remaining = float(remaining_seconds)
    if not math.isfinite(remaining) or remaining < 0:
        raise ValueError("menu non-observation remaining budget must be finite")
    reserve = menu_closed_proof_reserve_seconds(
        samples_needed, previous_snapshot_verified
    )
    if reserve <= 0.0:
        return None
    slice_seconds = (
        remaining
        - reserve
        - MENU_NONOBSERVATION_COOLDOWN_SECONDS
        - MENU_NONOBSERVATION_GUARD_SECONDS
    )
    if slice_seconds + 0.000000001 >= MENU_NONOBSERVATION_COOLDOWN_SECONDS:
        return slice_seconds
    # #1587: samples=1/lastState=unknown. One slow unknown sample left
    # remaining just above the two-sample reserve, so the extra-attempt
    # slice collapsed to None and the next attempt ran uncapped to the
    # original deadline, stranding the waiter at one sample. When the
    # remaining budget is the proof reserve itself, this attempt is one
    # of the required samples: cap it so the reserve for the samples
    # still needed after it (plus their poll and the guard) survives.
    # #1593: the same samples=1/unknown shape recurred below the
    # reserve, where None again meant every consumer (layout gate,
    # owner/identity/progress/result phases) ran uncapped to the
    # deadline and burned the second sample. Below the reserve the
    # attempt is still capped at the same reserve-after boundary; a
    # fast sample can still land and leave the final-sample floor,
    # while a slow phase is cut off instead of eating the proof.
    # Only a cap too small to dispatch anything returns None.
    if samples_needed == 1:
        reserve_cap = remaining - MENU_NONOBSERVATION_GUARD_SECONDS
    else:
        # After this sample lands the owner is verified, so later
        # samples fund at the warm final-sample floor even on a cold
        # first route.
        reserve_cap = (
            remaining
            - menu_closed_proof_reserve_seconds(samples_needed - 1, True)
            - MENU_CLOSED_PROOF_POLL_SECONDS
            - MENU_NONOBSERVATION_GUARD_SECONDS
        )
    if reserve_cap + 0.000000001 < 0.12:
        return None
    return reserve_cap


def menu_closed_attempt_phase_timeout(
    boundary_remaining_seconds: float,
    phase_max_seconds: float,
) -> float | None:
    """Cap one attempt phase at the non-observation attempt boundary.

    #1598 (761): one title-only unknown sample (samples=1,
    lastState=unknown, target menu-state:closed in
    settings-background-preferences) left the two-sample proof to the
    recovery attempt, but only owner/readiness, identity, progress
    fallback and result reads honoured the attempt slice. Warm/cold
    dispatch, receipt reconciliation and a progress wait whose
    fallback cap had already collapsed below 0.12s still ran to the
    original deadline, burning the reserve for the samples still
    needed and exhausting the waiter at that one unknown sample.
    Every phase of a bounded attempt now gets at most the time left
    to its attempt boundary; at/past the boundary it does not start
    (None) and the caller raises the typed non-observation so the
    waiter recovers inside the preserved reserve. A phase that
    publishes inside the boundary is classified normally; the
    deadline, two-sample proof and owner/nonce checks are unchanged.
    """
    boundary_remaining = float(boundary_remaining_seconds)
    phase_max = float(phase_max_seconds)
    if (
        not math.isfinite(boundary_remaining)
        or not math.isfinite(phase_max)
        or phase_max <= 0.0
    ):
        raise ValueError("menu attempt phase budget must be finite and positive")
    if boundary_remaining <= 0.05:
        return None
    return min(phase_max, boundary_remaining)


def menu_closed_layout_slice_seconds(
    remaining_seconds: float,
    samples_needed: int,
    previous_snapshot_verified: bool,
) -> float | None:
    """Bound the pre-snapshot layout gate, which produces no sample.

    #1593: the layout gate reused the sample-attempt slice, whose
    reserve-mode cap spends into the proof reserve because the attempt
    itself is one required sample. The layout wait is not a sample:
    every second it spends above the slack is stolen from the two
    closed samples still needed, and below the reserve its None slice
    left the gate uncapped to the deadline. A non-sample phase may
    spend only slack above the full proof reserve plus the guard;
    at or below the reserve it gets zero seconds and the caller
    dispatches the snapshot instead of waiting. Needed=0 keeps the
    caller's existing full-deadline behaviour (None).
    """
    remaining = float(remaining_seconds)
    if not math.isfinite(remaining) or remaining < 0:
        raise ValueError("menu layout remaining budget must be finite")
    reserve = menu_closed_proof_reserve_seconds(
        samples_needed, previous_snapshot_verified
    )
    if reserve <= 0.0:
        return None
    return max(0.0, remaining - reserve - MENU_NONOBSERVATION_GUARD_SECONDS)


def menu_identity_poll_slice_seconds(
    remaining_seconds: float,
    floor_seconds: float,
    dispatch_floor_seconds: float,
    identity_margin_seconds: float,
) -> float:
    """Bound identity polling without double-charging its own cushion.

    #1588: one raw-closed sample left the final-sample reserve, but the
    identity deadline subtracted the full floor (which already contains
    the owner/readiness cushion) plus the recovery margin. At the 2.20s
    floor that made the identity window negative, so no second sample
    was ever dispatched. Preserve the recovery reserve when it leaves
    more than the cushion component; otherwise grant that cushion while
    never spending the post-identity dispatch floor. A failed poll still
    fails closed through the existing owner/nonce/recovery gates.
    """
    remaining = float(remaining_seconds)
    floor = float(floor_seconds)
    dispatch_floor = float(dispatch_floor_seconds)
    identity_margin = float(identity_margin_seconds)
    if (
        not math.isfinite(remaining)
        or not math.isfinite(floor)
        or not math.isfinite(dispatch_floor)
        or not math.isfinite(identity_margin)
        or remaining < 0.0
        or floor <= 0.0
        or dispatch_floor <= 0.0
        or dispatch_floor > floor
        or identity_margin < 0.0
    ):
        raise ValueError("menu identity poll budget must be finite and ordered")
    success_slice = remaining - dispatch_floor
    recovery_slice = remaining - floor - identity_margin
    cushion_slice = floor - dispatch_floor
    return min(success_slice, max(recovery_slice, cushion_slice))


def app_view_warm_snapshot_receipt_reconcile_timeout(remaining_seconds: float) -> float | None:
    """Reserve the complete 3.70s snapshot progress/read window before a receipt-only read."""
    remaining = float(remaining_seconds)
    if not math.isfinite(remaining) or remaining < 0:
        raise ValueError("warm receipt reconciliation budget must be finite and non-negative")
    progress_and_result_reserve = (
        APP_VIEW_SNAPSHOT_MAIN_LOOPER_START_SECONDS
        + APP_VIEW_SNAPSHOT_PROGRESS_POLL_TAIL_SECONDS
        + APP_VIEW_SNAPSHOT_RESULT_READ_RESERVE_SECONDS
    )
    receipt_budget = remaining - progress_and_result_reserve
    if receipt_budget <= 0.05:
        return None
    return min(APP_VIEW_WARM_SNAPSHOT_CUSHION_SECONDS, receipt_budget)


def ui_observation_app_view_progress_eligible(
    node_count: int,
    web_dom_node_count: int | None = None,
    require_web_dom: bool = False,
) -> bool:
    """Count progress only when a fresh app-owned snapshot satisfies its caller's evidence needs."""
    if type(node_count) is not int:
        raise TypeError("app-view hierarchy node count must be an integer")
    if node_count < 0:
        raise ValueError("app-view hierarchy node count cannot be negative")
    if type(require_web_dom) is not bool:
        raise TypeError("require_web_dom must be a boolean")
    if require_web_dom:
        if type(web_dom_node_count) is not int:
            raise TypeError("required WebView DOM node count must be an integer")
        if web_dom_node_count < 0:
            raise ValueError("WebView DOM node count cannot be negative")
        return node_count > 0 and web_dom_node_count > 0
    return node_count > 0


def ui_observation_progress_grace_available(
    grace_used: bool,
    progress_count: int,
    progress_count_at_last_grant: int,
    progress_grants_used: int,
    max_progress_grants: int = MAX_PROGRESS_GRACE_GRANTS_PER_SECTION,
) -> bool:
    """Permit the first grace, then require fresh measured progress for each bounded grant."""
    values = (
        progress_count, progress_count_at_last_grant,
        progress_grants_used, max_progress_grants,
    )
    if any(type(value) is not int for value in values):
        raise TypeError("observation progress counters must be integers")
    if min(values) < 0 or max_progress_grants <= 0:
        raise ValueError("observation progress counters/grant cap must be non-negative and capped")
    if progress_count < progress_count_at_last_grant:
        raise ValueError("observation progress generation cannot move backwards")
    if not grace_used:
        return True
    return (
        progress_grants_used < max_progress_grants
        and progress_count > progress_count_at_last_grant
    )


def ui_attempt_timeout(remaining_seconds: float, attempts_remaining: int,
                       command_timeout: float,
                       minimum_attempt_seconds: float = MIN_UI_ATTEMPT_SECONDS) -> float | None:
    """Allocate fairly across attempts that fit, not retries that cannot start."""
    values = (remaining_seconds, command_timeout, minimum_attempt_seconds)
    if any(not math.isfinite(float(value)) for value in values):
        raise ValueError("UI recovery budgets must be finite")
    if attempts_remaining <= 0:
        raise ValueError("attempts_remaining must be positive")
    if remaining_seconds <= 0 or command_timeout <= 0 or minimum_attempt_seconds <= 0:
        return None
    if remaining_seconds < minimum_attempt_seconds:
        return None
    attempts_that_fit = max(
        1,
        int(math.floor(float(remaining_seconds) / float(minimum_attempt_seconds))),
    )
    planned_attempts = min(int(attempts_remaining), attempts_that_fit)
    fair_share = float(remaining_seconds) / planned_attempts
    if fair_share < float(minimum_attempt_seconds):
        return None
    return min(float(command_timeout), fair_share)


# #1600: a caller poll loop (require_text/assert_tab_title) owned a short
# deadline, but every ui_tree() inside it carried its own 90s total budget,
# so nested retries multiplied past the phase budget while the heartbeat
# stayed fresh. Caller polls must slice their own remaining budget fairly
# across the attempts still to come; one observation may never spend the
# whole caller window, and below one complete snapshot attempt the poll
# fails closed instead of dispatching an unstartable observation.
def caller_bounded_observation_seconds(
    remaining_seconds: float,
    attempts_remaining: int,
    requested_cap_seconds: float = 90.0,
) -> float | None:
    if type(attempts_remaining) is not int:
        raise TypeError("caller poll attempts_remaining must be an integer")
    values = (remaining_seconds, requested_cap_seconds)
    if any(type(value) is bool or not math.isfinite(float(value)) for value in values):
        raise ValueError("caller poll budgets must be finite numbers")
    if attempts_remaining <= 0 or float(requested_cap_seconds) <= 0:
        raise ValueError("caller poll attempts/cap must be positive")
    return ui_attempt_timeout(
        float(remaining_seconds),
        attempts_remaining,
        float(requested_cap_seconds),
        UI_SNAPSHOT_MIN_ATTEMPT_SECONDS,
    )


# A fresh heartbeat only proves the watchdog thread is alive. #1600 burned
# a 390s phase with heartbeat age 0, so progress age is classified
# separately: retries that produce no checkpoint/verified observation do
# not refresh progress, and a stale progress age is named in evidence
# instead of reading as a healthy phase.
PHASE_PROGRESS_STALL_SECONDS = 120.0
PHASE_HEARTBEAT_STALE_SECONDS = 40.0


def phase_progress_outcome(
    heartbeat_age_seconds: float,
    progress_age_seconds: float,
    stall_after_seconds: float = PHASE_PROGRESS_STALL_SECONDS,
) -> str:
    values = (heartbeat_age_seconds, progress_age_seconds, stall_after_seconds)
    if any(type(value) is bool or not math.isfinite(float(value)) for value in values):
        raise ValueError("phase progress ages must be finite numbers")
    if min(float(value) for value in values) < 0 or float(stall_after_seconds) <= 0:
        raise ValueError("phase progress ages cannot be negative; stall bound must be positive")
    if float(heartbeat_age_seconds) > PHASE_HEARTBEAT_STALE_SECONDS:
        return "heartbeat-stale"
    if float(progress_age_seconds) >= float(stall_after_seconds):
        return "progress-stalled"
    return "progressing"


# #769 live timeline: menu-settings-branding-and-scroll burned its whole
# 420.1s section while still progressing (progress age 5.8s); a screencap
# timeout was retried with a fresh 30s budget per attempt and every retry
# re-ran an unbounded wait_for_device recovery, so one evidence capture
# could spend 3 x 30s plus recovery sleeps inside a section that also owes
# 17 menu rows, Settings scrolls and 16 captures. Transport retries must
# share ONE total budget: each attempt gets a fair slice of what remains,
# recovery/sleep spend from the same slice, and below one minimum attempt
# the caller fails closed instead of dispatching an unstartable retry.
TRANSPORT_ATTEMPT_MIN_SECONDS = 2.0
TRANSPORT_RECOVERY_MAX_SECONDS = 5.0


def bounded_transport_attempt_seconds(
    total_remaining_seconds: float,
    attempts_remaining: int,
    per_attempt_cap_seconds: float,
    minimum_attempt_seconds: float = TRANSPORT_ATTEMPT_MIN_SECONDS,
) -> float | None:
    if type(attempts_remaining) is not int:
        raise TypeError("transport attempts_remaining must be an integer")
    values = (
        total_remaining_seconds, per_attempt_cap_seconds,
        minimum_attempt_seconds,
    )
    if any(type(value) is bool or not math.isfinite(float(value)) for value in values):
        raise ValueError("transport budgets must be finite numbers")
    if attempts_remaining <= 0 or float(per_attempt_cap_seconds) <= 0:
        raise ValueError("transport attempts/cap must be positive")
    if float(minimum_attempt_seconds) <= 0:
        raise ValueError("transport minimum attempt must be positive")
    if float(total_remaining_seconds) < float(minimum_attempt_seconds):
        return None
    fair_slice = float(total_remaining_seconds) / attempts_remaining
    if fair_slice < float(minimum_attempt_seconds):
        # Fewer attempts than nominal still fit; fund one real attempt
        # with everything left rather than fragmenting below the floor.
        return min(float(per_attempt_cap_seconds), float(total_remaining_seconds))
    return min(float(per_attempt_cap_seconds), fair_slice)


def transport_recovery_budget_seconds(attempt_slice_seconds: float) -> float:
    """Recovery may spend at most half a slice, keeping a command floor."""
    if type(attempt_slice_seconds) is bool or not math.isfinite(float(attempt_slice_seconds)):
        raise ValueError("transport attempt slice must be a finite number")
    if float(attempt_slice_seconds) <= 0:
        raise ValueError("transport attempt slice must be positive")
    return max(
        0.0,
        min(
            TRANSPORT_RECOVERY_MAX_SECONDS,
            float(attempt_slice_seconds) - TRANSPORT_ATTEMPT_MIN_SECONDS,
        ),
    )


def ui_observation_grace_seconds(
    remaining_seconds: float,
    minimum_attempt_seconds: float = UI_SNAPSHOT_MIN_ATTEMPT_SECONDS,
    fallback_seconds: float = APP_VIEW_FALLBACK_MINIMUM_SECONDS,
    cushion_seconds: float = UI_OBSERVATION_GRACE_CUSHION_SECONDS,
    maximum_grace_seconds: float = UI_OBSERVATION_GRACE_MAX_SECONDS,
    grace_available: bool = True,
) -> float | None:
    """Grant one finite observation reserve only when the section is short of a complete cycle."""
    values = (
        remaining_seconds, minimum_attempt_seconds, fallback_seconds,
        cushion_seconds, maximum_grace_seconds,
    )
    if any(not math.isfinite(float(value)) for value in values):
        raise ValueError("UI observation grace budgets must be finite")
    if min(float(minimum_attempt_seconds), float(fallback_seconds)) <= 0:
        raise ValueError("UI observation attempt/fallback budgets must be positive")
    if remaining_seconds < 0 or cushion_seconds < 0 or maximum_grace_seconds < 0:
        raise ValueError("UI observation remaining/grace budgets cannot be negative")
    required = (
        float(minimum_attempt_seconds)
        + float(fallback_seconds)
        + float(cushion_seconds)
    )
    if remaining_seconds >= required:
        return 0.0
    if not grace_available:
        return None
    extension = required - float(remaining_seconds)
    if extension <= 0:
        return 0.0
    if extension > float(maximum_grace_seconds):
        return None
    return extension


def ui_observation_plan(remaining_seconds: float, grace_available: bool = True) -> tuple[str, float]:
    """Select a complete observation route for one UI-tree operation."""
    remaining = float(remaining_seconds)
    if not math.isfinite(remaining):
        raise ValueError("UI observation route budgets must be finite")
    if remaining < 0:
        raise ValueError("UI observation remaining budget cannot be negative")
    if remaining >= UI_AUTOMATOR_OBSERVATION_REQUIRED_SECONDS:
        return "uiautomator", 0.0
    # A fresh app-owned View snapshot has its own foreground-owner and marker
    # validation. Prefer it directly when its 5s owner+marker window and 0.5s
    # cushion fit; this is per observation, not a reusable section grace.
    if remaining >= APP_VIEW_DIRECT_FALLBACK_REQUIRED_SECONDS:
        return "app-view", 0.0
    extension = ui_observation_grace_seconds(
        remaining,
        grace_available=grace_available,
    )
    if extension is None:
        return "unavailable", 0.0
    return "uiautomator-grace", extension


def menu_transition_observation_plan(
    remaining_seconds: float,
    previous_snapshot_verified: bool = False,
    final_sample_dispatch: bool = False,
) -> tuple[str, float]:
    """Require 4.40s for a verified same-owner sample and 5.50s for a cold route.

    #1563 final-sample exception: with one closed sample already proven
    against a verified owner, a last warm dispatch may use the 2.20s
    final-sample floor inside the original deadline; every step stays
    deadline-capped and failure remains fail-closed.
    """
    remaining = float(remaining_seconds)
    if not math.isfinite(remaining):
        raise ValueError("menu transition observation budgets must be finite")
    if remaining < 0:
        raise ValueError("menu transition observation budget cannot be negative")
    if type(previous_snapshot_verified) is not bool:
        raise TypeError("previous menu snapshot verification must be a boolean")
    if type(final_sample_dispatch) is not bool:
        raise TypeError("final menu sample dispatch must be a boolean")
    if previous_snapshot_verified and remaining >= APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS:
        return ("app-view-warm", 0.0)
    if remaining >= APP_VIEW_DIRECT_FALLBACK_REQUIRED_SECONDS:
        return ("app-view", 0.0)
    if (
        final_sample_dispatch
        and previous_snapshot_verified
        and remaining >= APP_VIEW_FINAL_SAMPLE_MIN_SECONDS
    ):
        return ("app-view-warm", 0.0)
    return ("unavailable", 0.0)


def menu_destination_retry_floor_seconds(
    ready_samples: int,
    previous_snapshot_verified: bool,
    focus_reserve_seconds: float,
) -> float:
    """Reserve the whole remaining destination proof across a retry sleep.

    #1590: the waiter slept above a floor of focus + one final sample
    even after a non-ready sample had reset the ready streak to zero,
    so the sleep itself consumed the second required ready sample
    (remaining 6.75s -> sleep 0.06s -> budget refused every dispatch
    as owner/nonce unverified). The floor must fund every sample the
    proof still needs: two final-floor samples against a verified
    owner, or a cold direct sample plus its warm second sample.
    """
    focus_reserve = float(focus_reserve_seconds)
    if not math.isfinite(focus_reserve) or focus_reserve <= 0:
        raise ValueError("menu destination focus reserve must be finite and positive")
    if type(previous_snapshot_verified) is not bool:
        raise TypeError("previous destination snapshot verification must be boolean")
    if type(ready_samples) is not int or ready_samples < 0:
        raise TypeError("destination ready samples must be a non-negative integer")
    if previous_snapshot_verified and ready_samples >= 1:
        return focus_reserve + APP_VIEW_FINAL_SAMPLE_MIN_SECONDS
    if previous_snapshot_verified:
        return focus_reserve + 2 * APP_VIEW_FINAL_SAMPLE_MIN_SECONDS
    return (
        focus_reserve
        + APP_VIEW_DIRECT_FALLBACK_REQUIRED_SECONDS
        + APP_VIEW_FINAL_SAMPLE_MIN_SECONDS
    )


def app_view_final_sample_eligible(
    final_sample_dispatch: bool,
    warm_candidate: bool,
    has_absolute_deadline: bool,
) -> bool:
    """Decide whether one warm dispatch may use the final-sample floor.

    #1591: the destination waiter funded recovery/final windows of
    2.20-3.80s and forwarded final_sample_dispatch, but the snapshot
    only honoured the floor for the menu-close waiter's defer/retry
    machinery, so every such window was refused pre-dispatch against
    the 4.20s single-dispatch gate and the destination stayed
    owner/nonce unverified. Eligibility is the caller's final-sample
    assertion plus a verified warm owner inside an absolute deadline;
    which waiter owns recovery does not change the dispatch floor.
    Cold, non-final and deadline-free calls keep the full gates.
    """
    for value in (final_sample_dispatch, warm_candidate, has_absolute_deadline):
        if type(value) is not bool:
            raise TypeError("final sample eligibility inputs must be boolean")
    return bool(final_sample_dispatch and warm_candidate and has_absolute_deadline)


def app_view_final_sample_progress_cap_seconds(
    remaining_seconds: float,
) -> float | None:
    """Cap one final-sample progress wait inside its funded window.

    #1592: a 2.20s final window contains the 0.20s owner cushion,
    0.50s dispatch/receipt, 0.25s poll tail and 1.25s result-read
    reserve exactly, so any owner/dispatch overhead pushed the old
    progress cap (remaining - 1.25s) below its 0.12s minimum and the
    dispatched nonce was abandoned before it could publish. Progress
    publication means the result file is already written; the result
    read itself stays bounded by the same absolute deadline and
    fails closed, so the final wait may use the 0.25s retry
    result-read reserve instead of double-charging the full reserve.
    Below the minimum cap return None (fail closed); the deadline,
    two-sample proof and owner/nonce checks are unchanged.
    """
    remaining = float(remaining_seconds)
    if not math.isfinite(remaining) or remaining < 0:
        raise ValueError("final sample progress budget must be finite and non-negative")
    cap = remaining - APP_VIEW_SNAPSHOT_RETRY_RESULT_READ_RESERVE_SECONDS
    if cap + 1e-9 >= 0.12:
        return cap
    return None


def app_view_bounded_progress_cap_eligible(
    require_web_dom: bool,
    final_sample: bool,
) -> bool:
    """Decide whether a bounded snapshot may cap its progress wait in-window.

    #1596: "Tab mới" is a home destination, so every destination sample
    requires Web DOM. Its first funded window is the 4.40s warm reserve,
    but the progress gate demanded watchdog 2.20s + poll tail 0.25s +
    Web-DOM result reserve 3.50s = 5.95s at progress start, after the
    owner cushion and dispatch/receipt had already spent part of the
    window. That first sample could therefore never publish: it always
    raised progress-budget-unavailable and the destination stayed
    owner/nonce unverified, leaving only shrinking final-sample
    recovery windows for the two-sample proof. Native progress
    publication precedes the DOM callback and the result/DOM read
    stays bounded by the same attempt deadline, so a Web-DOM sample
    may use the same in-window progress cap as a final sample. The
    DOM records, owner/nonce receipt, two ready samples and focus
    proof are unchanged; a late DOM callback still fails closed.
    Non-Web-DOM, non-final samples keep the full reserve gate.
    """
    for value in (require_web_dom, final_sample):
        if type(value) is not bool:
            raise TypeError("bounded progress cap inputs must be boolean")
    return bool(require_web_dom or final_sample)


def menu_destination_attempt_budget(
    remaining_seconds: float,
    previous_snapshot_verified: bool,
    ready_samples: int,
    focus_reserve_seconds: float,
    destination_attempts: int = 0,
) -> tuple[float, bool] | None:
    """Bound one destination sample without burning the proof reserve (#1566).

    The destination waiter previously gave every sample the whole remaining
    deadline and never reused the verified owner, so each of the two
    required samples paid the cold owner/readiness route (readiness alone
    polls up to 8s) inside the original 25s tap deadline; a slow first
    sample left no funded second sample or focus check and the evidence
    stayed pending/destination-not-observed with zero processed samples.

    Return (attempt_window, final_sample): the attempt deadline is
    now+attempt_window. A non-final attempt must still leave the 4.40s
    warm second-sample reserve plus the focus reserve after it; a final
    attempt (one ready sample against a verified owner) must leave only
    the focus reserve. Cold attempts keep the 5.50s direct gate and
    verified-owner attempts the 4.40s warm reserve inside their window.
    Below those floors return None (fail closed); no deadline is extended.
    """
    remaining = float(remaining_seconds)
    focus_reserve = float(focus_reserve_seconds)
    if not math.isfinite(remaining) or remaining < 0:
        raise ValueError("menu destination remaining budget must be finite and non-negative")
    if not math.isfinite(focus_reserve) or focus_reserve <= 0:
        raise ValueError("menu destination focus reserve must be finite and positive")
    if type(previous_snapshot_verified) is not bool:
        raise TypeError("previous destination snapshot verification must be a boolean")
    if type(ready_samples) is not int or ready_samples < 0:
        raise TypeError("destination ready samples must be a non-negative integer")
    if type(destination_attempts) is not int or destination_attempts < 0:
        raise TypeError("destination attempts must be a non-negative integer")
    if previous_snapshot_verified and ready_samples >= 1:
        # #1583: one ready sample against a verified owner is the
        # destination analogue of the menu-close final sample. The
        # caller forwards final_sample_dispatch, so a layout gate or
        # proven non-observation that leaves only the 2.20s floor
        # still funds one deadline-capped dispatch; below it, fail
        # closed. The focus reserve and original deadline are intact.
        # #1590: cap at one complete warm dispatch. A slower sample
        # that burns the whole slack leaves no recovery attempt when
        # it lands non-ready and resets the streak; capping keeps a
        # funded recovery inside the same deadline, fail-closed.
        window = min(
            remaining - focus_reserve,
            APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS,
        )
        if window + 1e-9 >= APP_VIEW_FINAL_SAMPLE_MIN_SECONDS:
            return (window, True)
        return None
    attempt_required = (
        APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS
        if previous_snapshot_verified
        else APP_VIEW_DIRECT_FALLBACK_REQUIRED_SECONDS
    )
    if destination_attempts >= 1:
        # #1589: a non-ready first sample (unverified owner/nonce,
        # pending markers, or a proven non-observation) resets the
        # ready streak, so proof still needs two ready samples. The
        # old budget only funded recovery when one ready sample was
        # already banked; after a slow first attempt it left one
        # warm sample plus focus and then refused every dispatch.
        # Fund the recovery first-ready sample at the final-sample
        # floor against a verified owner, reserving the second
        # ready sample and focus check. After a hard owner change,
        # fund one cold sample capped at its direct gate; it may
        # spend the final-sample reserve only when that reserve
        # cannot fund the cold gate at all, and still fails closed
        # if it consumes the window. No deadline is extended and
        # two ready samples plus focus remain mandatory.
        recovery_window = (
            remaining - APP_VIEW_FINAL_SAMPLE_MIN_SECONDS - focus_reserve
        )
        if previous_snapshot_verified:
            if recovery_window + 1e-9 >= APP_VIEW_FINAL_SAMPLE_MIN_SECONDS:
                # #1590: do not let this recovery sample burn the
                # reserve for one more recovery (two final samples +
                # focus + guard) when the budget can fund both; at
                # the exact 6.75s floor it still dispatches at the
                # final-sample floor and fails closed below it.
                return (
                    min(
                        recovery_window,
                        APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS,
                        max(
                            APP_VIEW_FINAL_SAMPLE_MIN_SECONDS,
                            remaining
                            - 2 * APP_VIEW_FINAL_SAMPLE_MIN_SECONDS
                            - focus_reserve
                            - MENU_NONOBSERVATION_GUARD_SECONDS,
                        ),
                    ),
                    True,
                )
            return None
        if recovery_window >= attempt_required:
            return (attempt_required, False)
        cold_window = remaining - focus_reserve
        if cold_window >= attempt_required:
            return (attempt_required, False)
        return None
    # Preserve the full recovery proof (warm first-ready sample +
    # final ready sample + focus) after the first attempt whenever
    # the first attempt can still meet its own route gate. Only
    # when that is impossible fall back to the previous best-effort
    # reserve (one warm sample + focus).
    recovery_reserve = (
        APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS
        + APP_VIEW_FINAL_SAMPLE_MIN_SECONDS
        + focus_reserve
    )
    # #1590: cap the first sample at its complete route requirement.
    # Extra slack given to one slow sample is slack stolen from the
    # recovery proof after a non-ready landing; keeping it funds an
    # additional recovery attempt inside the original deadline.
    window = remaining - recovery_reserve
    if window >= attempt_required:
        return (min(window, attempt_required), False)
    window = remaining - APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS - focus_reserve
    if window >= attempt_required:
        return (min(window, attempt_required), False)
    return None


def app_view_owner_probe_timeout(remaining_seconds: float) -> float | None:
    """Cap one foreground-owner read while preserving a separate marker-read window."""
    remaining = float(remaining_seconds)
    if not math.isfinite(remaining):
        raise ValueError("app-view fallback budgets must be finite")
    owner_budget = remaining - APP_VIEW_MARKER_READ_MINIMUM_SECONDS
    if owner_budget <= 0.05:
        return None
    return min(APP_VIEW_OWNER_PROBE_MAX_SECONDS, owner_budget)


def app_view_owner_probe_attempt_timeout(
    remaining_seconds: float, attempts_remaining: int
) -> float | None:
    """Bound one one-shot owner read and its next poll inside the same 2s phase."""
    remaining = float(remaining_seconds)
    if not math.isfinite(remaining):
        raise ValueError("app-view owner probe budgets must be finite")
    if type(attempts_remaining) is not int:
        raise TypeError("owner probe attempts remaining must be an integer")
    if attempts_remaining < 0 or attempts_remaining > APP_VIEW_OWNER_PROBE_MAX_ATTEMPTS:
        raise ValueError("owner probe attempts remaining is outside the 12-poll policy")
    if attempts_remaining == 0 or remaining <= 0.05:
        return None
    retry_reserve = (
        APP_VIEW_OWNER_PROBE_RETRY_BACKOFF_SECONDS if attempts_remaining > 1 else 0.0
    )
    attempt_budget = remaining - retry_reserve
    if attempt_budget <= 0.05:
        return None
    return min(APP_VIEW_OWNER_PROBE_ATTEMPT_MAX_SECONDS, attempt_budget)


def app_view_owner_probe_deadline(
    started_at: float,
    fallback_deadline: float,
    result_read_reserve_seconds: float = APP_VIEW_MARKER_READ_MINIMUM_SECONDS,
) -> float:
    """Cap owner discovery while reserving the caller's exact post-owner read window."""
    started = float(started_at)
    deadline = float(fallback_deadline)
    reserve = float(result_read_reserve_seconds)
    if (
        not math.isfinite(started)
        or not math.isfinite(deadline)
        or not math.isfinite(reserve)
    ):
        raise ValueError("app-view owner probe deadlines and reserves must be finite")
    if started < 0 or deadline < 0 or reserve < 0:
        raise ValueError("app-view owner probe timestamps and reserves cannot be negative")
    return max(
        started,
        min(
            started + APP_VIEW_OWNER_PROBE_MAX_SECONDS,
            deadline - reserve,
        ),
    )


def app_view_snapshot_progress_timeout(
    remaining_seconds: float,
    result_read_reserve_seconds: float = APP_VIEW_SNAPSHOT_RESULT_READ_RESERVE_SECONDS,
) -> float | None:
    """Reserve the app's full Main-Looper start watchdog and a bounded result-read tail."""
    remaining = float(remaining_seconds)
    result_reserve = float(result_read_reserve_seconds)
    if not math.isfinite(remaining) or not math.isfinite(result_reserve):
        raise ValueError("app-view snapshot progress budgets must be finite")
    if remaining < 0 or result_reserve < 0:
        raise ValueError("app-view snapshot progress budgets cannot be negative")
    progress_budget = remaining - result_reserve
    required_progress = (
        APP_VIEW_SNAPSHOT_MAIN_LOOPER_START_SECONDS
        + APP_VIEW_SNAPSHOT_PROGRESS_POLL_TAIL_SECONDS
    )
    if progress_budget + 0.000001 < required_progress:
        return None
    return min(APP_VIEW_SNAPSHOT_PROGRESS_MAX_SECONDS, progress_budget)


def app_view_marker_budget_ready(marker_remaining_seconds: float) -> bool:
    """Require the independent receiver/Activity marker window after owner probing."""
    remaining = float(marker_remaining_seconds)
    if not math.isfinite(remaining):
        raise ValueError("app-view marker budgets must be finite")
    return remaining >= APP_VIEW_MARKER_READ_MINIMUM_SECONDS


def app_view_fallback_budget_ready(remaining_seconds: float) -> bool:
    """Require the complete owner-probe and marker window before starting app-view fallback."""
    remaining = float(remaining_seconds)
    if not math.isfinite(remaining):
        raise ValueError("app-view fallback budgets must be finite")
    if remaining < APP_VIEW_FALLBACK_MINIMUM_SECONDS:
        return False
    owner_timeout = app_view_owner_probe_timeout(remaining)
    if owner_timeout is None:
        return False
    return remaining - owner_timeout >= APP_VIEW_MARKER_READ_MINIMUM_SECONDS


def app_view_warm_snapshot_budget_ready(remaining_seconds: float) -> bool:
    """Require the full 4.40s verified warm-sample reserve, including its 200ms cushion."""
    remaining = float(remaining_seconds)
    if not math.isfinite(remaining):
        raise ValueError("warm app-view snapshot budgets must be finite")
    return remaining >= APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS


def app_view_snapshot_start_stall_retry_allowed(
    progress: dict | None,
    readiness: dict,
    expected_activity: str,
    expected_process: str,
    remaining_seconds: float,
    retry_count: int = 0,
    final_sample_floor: bool = False,
    recovery_floor_seconds: float | None = None,
) -> bool:
    """Allow one fresh-nonce retry only for the measured foreground HWUI start stall."""
    remaining = float(remaining_seconds)
    if not math.isfinite(remaining) or remaining < 0:
        raise ValueError("app-view snapshot retry budget must be finite and non-negative")
    if type(retry_count) is not int or retry_count < 0:
        raise ValueError("app-view snapshot retry count must be a non-negative integer")
    if retry_count != 0:
        return False
    if not isinstance(progress, dict) or not isinstance(readiness, dict):
        return False
    if readiness.get("accepted") is not True:
        return False
    if progress.get("kind") != "ui-tree" or progress.get("state") != "write-failed":
        return False
    request_id = str(progress.get("requestId") or "")
    if not request_id.startswith("nqv-view-"):
        return False
    detail = str(progress.get("detail") or "")
    if not detail.startswith("main-looper-start-deadline-exceeded;"):
        return False
    if "HardwareRenderer.nSyncAndDrawFrame" not in detail:
        return False
    if progress.get("callbackEvent") != "none" or progress.get("callbackStartedAtElapsedRealtimeMs") is not None:
        return False
    if progress.get("activity") != expected_activity:
        return False
    if progress.get("processName") != expected_process:
        return False
    if progress.get("activityResumed") is not True or progress.get("activityForeground") is not True:
        return False
    if progress.get("activityInBackground") is not False:
        return False
    if progress.get("activityFinishing") is not False or progress.get("activityDestroyed") is not False:
        return False
    try:
        progress_pid = int(progress.get("processId"))
        readiness_pid = int(readiness.get("pid"))
        progress_activity = int(progress.get("activityInstanceId"))
        readiness_activity = int(readiness.get("activityInstanceId"))
        lifecycle_generation = int(progress.get("activityLifecycleGeneration"))
        owner_sequence = int(progress.get("activityOwnerStateSequence"))
        ui_revision = int(progress.get("uiStateRevision"))
    except (TypeError, ValueError):
        return False
    if progress_pid <= 1 or progress_pid != readiness_pid:
        return False
    if progress_activity <= 0 or progress_activity != readiness_activity:
        return False
    if lifecycle_generation <= 0 or owner_sequence <= 0 or ui_revision <= 0:
        return False
    if not str(readiness.get("processInstanceId") or ""):
        return False
    if progress.get("processInstanceId") != readiness.get("processInstanceId"):
        return False
    if recovery_floor_seconds is not None and (
        type(recovery_floor_seconds) is bool
        or not math.isfinite(float(recovery_floor_seconds))
        or float(recovery_floor_seconds) <= 0
    ):
        raise ValueError("HWUI recovery floor must be finite and positive")
    required_retry_budget = (
        # #1601: bounded menu-close recovery dispatch floor; the
        # generic watchdog+tail+result+dispatch sum (2.90s) terminally
        # refused the 2.45s boundary recovery attempt.
        float(recovery_floor_seconds)
        if recovery_floor_seconds is not None
        # #1565: proven final sample + bounded cooldown.
        else APP_VIEW_FINAL_SAMPLE_MIN_SECONDS + 0.45
        if final_sample_floor
        else APP_VIEW_SNAPSHOT_MAIN_LOOPER_START_SECONDS
        + APP_VIEW_SNAPSHOT_PROGRESS_POLL_TAIL_SECONDS
        + APP_VIEW_SNAPSHOT_RETRY_RESULT_READ_RESERVE_SECONDS
        + APP_VIEW_SNAPSHOT_RETRY_DISPATCH_RESERVE_SECONDS
    )
    return remaining + 0.000001 >= required_retry_budget



def app_view_snapshot_retry_dispatch_timeout(remaining_seconds: float) -> float | None:
    """Allocate one dispatch attempt while preserving the same-nonce receipt read."""
    remaining = float(remaining_seconds)
    if not math.isfinite(remaining) or remaining < 0:
        raise ValueError("app-view retry dispatch budget must be finite and non-negative")
    dispatch_budget = remaining - APP_VIEW_SNAPSHOT_RETRY_RESULT_READ_RESERVE_SECONDS
    if dispatch_budget <= 0.05:
        return None
    return min(APP_VIEW_SNAPSHOT_RETRY_DISPATCH_RESERVE_SECONDS, dispatch_budget)


def app_view_snapshot_retry_receipt_timeout(remaining_seconds: float) -> float | None:
    """Allocate one receipt read from the original operation deadline without retries."""
    remaining = float(remaining_seconds)
    if not math.isfinite(remaining) or remaining < 0:
        raise ValueError("app-view retry receipt budget must be finite and non-negative")
    if remaining <= 0.05:
        return None
    return min(APP_VIEW_SNAPSHOT_RETRY_RESULT_READ_RESERVE_SECONDS, remaining)

def classify_ui_observation_outcome(
    valid_hierarchy_observed: bool, assertion_failed: bool = False,
) -> str:
    """Only a real hierarchy can make a UI assertion eligible to fail."""
    if not valid_hierarchy_observed:
        return "TIMEOUT_UI_OBSERVATION"
    return "FAIL_ASSERT" if assertion_failed else "ASSERTION_ELIGIBLE"


def launcher_attempt_timeout(remaining_seconds: float, attempts_remaining: int,
                             command_timeout: float = LAUNCHER_COMMAND_TIMEOUT_SECONDS) -> float | None:
    """Budget a complete dump while retaining recovery or final-state recheck time."""
    if attempts_remaining <= 0:
        raise ValueError("attempts_remaining must be positive")
    reserve = (
        LAUNCHER_RETRY_RECOVERY_RESERVE_SECONDS
        if attempts_remaining > 1
        else LAUNCHER_FINAL_RECHECK_RESERVE_SECONDS
    )
    attempt_budget = max(0.0, float(remaining_seconds) - reserve)
    return ui_attempt_timeout(
        attempt_budget,
        attempts_remaining,
        command_timeout,
        minimum_attempt_seconds=LAUNCHER_MIN_ATTEMPT_SECONDS,
    )




def _field_values(dump: str, field: str) -> list[str]:
    pattern = re.compile(
        r"^\s*" + re.escape(field) + r"\s*[:=]\s*(.*?)\s*$",
        re.IGNORECASE,
    )
    return [
        match.group(1).strip()
        for line in dump.splitlines()
        if (match := pattern.match(line))
    ]


def _launcher_dispatch_state(
    dispatch_enabled_values: list[str],
    dispatch_frozen_values: list[str],
) -> str:
    """Distinguish explicit dispatcher state from missing or ambiguous dump fields."""
    def parse_boolean(values: list[str]) -> bool | None:
        # dumpsys input may report the dispatcher fields once per display/
        # section. Unanimous duplicates are explicit evidence (live #1559:
        # DispatchEnabled true/true, DispatchFrozen false/false); missing,
        # unrecognized or conflicting values remain unreported.
        if not values:
            return None
        parsed = []
        for raw in values:
            value = str(raw).strip().casefold()
            if value in ("1", "true"):
                parsed.append(True)
            elif value in ("0", "false"):
                parsed.append(False)
            else:
                return None
        if len(set(parsed)) != 1:
            return None
        return parsed[0]

    dispatch_enabled = parse_boolean(dispatch_enabled_values)
    dispatch_frozen = parse_boolean(dispatch_frozen_values)
    if dispatch_enabled is None or dispatch_frozen is None:
        return "input-dispatch-state-unreported"
    if not dispatch_enabled:
        return "input-dispatch-disabled"
    if dispatch_frozen:
        return "input-dispatch-frozen"
    return "ready"


def _record_has_package(value: str, package: str) -> bool:
    return bool(re.search(re.escape(package) + r"/", value, re.IGNORECASE))


def _launcher_input_focus_line(dump: str, package: str) -> str:
    lines = dump.splitlines()
    section = re.compile(r"^\s*FocusedWindows?\s*:\s*(.*?)\s*$", re.IGNORECASE)
    direct = re.compile(
        r"^\s*(?:FocusedWindow|Focused\s+Window|Input\s+Focus)\s*[:=]\s*(.*?)\s*$",
        re.IGNORECASE,
    )
    display_id = re.compile(r"\bdisplayId\s*=\s*(\d+)\b", re.IGNORECASE)
    for index, line in enumerate(lines):
        direct_match = direct.match(line)
        if direct_match:
            value = direct_match.group(1)
            display = display_id.search(value)
            if _record_has_package(value, package) and (
                display is None or display.group(1) == "0"
            ):
                return line.strip()
            continue
        section_match = section.match(line)
        if section_match is None:
            continue
        value = section_match.group(1)
        display = display_id.search(value)
        if _record_has_package(value, package) and (
            display is None or display.group(1) == "0"
        ):
            return line.strip()
        header_indent = len(line) - len(line.lstrip())
        for candidate in lines[index + 1:]:
            if candidate.strip():
                candidate_indent = len(candidate) - len(candidate.lstrip())
                if candidate_indent <= header_indent:
                    break
                candidate_display = display_id.search(candidate)
                if (
                    candidate_display is not None
                    and candidate_display.group(1) == "0"
                    and _record_has_package(candidate, package)
                ):
                    return candidate.strip()
    return ""




def _launcher_process_name_matches(value: str, launcher_package: str) -> bool:
    """Match the full launcher process name, including an Android named process suffix."""
    pattern = (
        r"(?<![A-Za-z0-9_.])" + re.escape(launcher_package)
        + r"(?::[A-Za-z0-9_.-]+)?(?=$|[/\s])"
    )
    return bool(re.search(pattern, value))


def _launcher_activity_process_pids(
    activity_manager_dump: str, launcher_package: str
) -> tuple[int, ...]:
    """Read process IDs only from ActivityManager ProcessRecord rows for this package."""
    found = set()
    for line in activity_manager_dump.splitlines():
        if "ProcessRecord" not in line or not _launcher_process_name_matches(
            line, launcher_package
        ):
            continue
        match = re.search(r"ProcessRecord\{\s*\S+\s+(\d+)\s*[:\s]", line)
        if match is None:
            match = re.search(r"\bpid\s*[=:]\s*(\d+)\b", line, re.IGNORECASE)
        if match is None:
            continue
        pid = int(match.group(1))
        if pid > 1:
            found.add(pid)
    return tuple(sorted(found))


def parse_launcher_ps_processes(ps_dump: str, launcher_package: str) -> dict:
    """Parse Android ps by its emitted header, supporting API-level column layouts."""
    lines = [line for line in ps_dump.splitlines() if line.strip()]
    header_index = next((
        index for index, line in enumerate(lines)
        if "PID" in [field.upper() for field in line.split()]
    ), None)
    launcher_pids = set()
    stale_uiautomator_pids = set()
    rows_seen = 0
    parser = "header-columns"

    if header_index is not None:
        columns = [field.upper() for field in lines[header_index].split()]
        pid_column = columns.index("PID")
        command_column = next((
            columns.index(field)
            for field in ("ARGS", "CMDLINE", "COMMAND", "CMD", "NAME")
            if field in columns
        ), None)
        if command_column is None:
            return {
                "format": "header-without-command-column",
                "pids": (), "staleUiAutomatorPids": (), "rows": 0,
            }
        for line in lines[header_index + 1:]:
            fields = line.split(None, max(len(columns) - 1, 0))
            if len(fields) <= max(pid_column, command_column):
                continue
            try:
                pid = int(fields[pid_column])
            except (TypeError, ValueError):
                continue
            if pid <= 1:
                continue
            rows_seen += 1
            command = " ".join(fields[command_column:])
            if _launcher_process_name_matches(command, launcher_package):
                launcher_pids.add(pid)
            if "com.android.commands.uiautomator.Launcher" in command:
                stale_uiautomator_pids.add(pid)
    else:
        # Android variants without a header still expose PID in the first column.
        # Keep this fallback explicit in evidence rather than guessing fixed columns.
        parser = "headerless-pid-command"
        for line in lines:
            match = re.match(r"^\s*(\d+)\s+(.+?)\s*$", line)
            if match is None:
                continue
            pid = int(match.group(1))
            if pid <= 1:
                continue
            rows_seen += 1
            command = match.group(2)
            if _launcher_process_name_matches(command, launcher_package):
                launcher_pids.add(pid)
            if "com.android.commands.uiautomator.Launcher" in command:
                stale_uiautomator_pids.add(pid)

    return {
        "format": parser,
        "pids": tuple(sorted(launcher_pids)),
        "staleUiAutomatorPids": tuple(sorted(stale_uiautomator_pids)),
        "rows": rows_seen,
    }


def resolve_launcher_process_identity(
    *,
    launcher_package: str,
    pidof_output: str,
    pidof_returncode: int,
    activity_manager_dump: str,
    ps_dump: str,
    ps_probe_ok: bool = True,
) -> dict:
    """Resolve a live Launcher PID by cross-checking ActivityManager, ps and pidof."""
    pidof_tokens = (pidof_output or "").split()
    pidof_pids = set()
    if pidof_returncode == 0 and pidof_tokens:
        try:
            parsed = {int(token) for token in pidof_tokens}
        except ValueError:
            pidof_state = "invalid-output"
        else:
            pidof_pids = {pid for pid in parsed if pid > 1}
            pidof_state = "matched" if pidof_pids else "invalid-output"
    elif pidof_returncode == 1 and not pidof_tokens:
        pidof_state = "no-match"
    elif pidof_returncode in (126, 127):
        pidof_state = "unsupported"
    elif pidof_returncode == 0:
        pidof_state = "empty-success-output"
    else:
        pidof_state = "command-error"

    activity_pids = set(
        _launcher_activity_process_pids(activity_manager_dump, launcher_package)
    )
    ps_record = parse_launcher_ps_processes(ps_dump, launcher_package)
    ps_pids = set(ps_record["pids"])
    stale_pids = tuple(ps_record["staleUiAutomatorPids"])
    evidence = {
        "pidofState": pidof_state,
        "pidofPids": tuple(sorted(pidof_pids))[:4],
        "activityManagerPids": tuple(sorted(activity_pids))[:4],
        "psFormat": ps_record["format"],
        "psRows": ps_record["rows"],
        "psPids": tuple(sorted(ps_pids))[:4],
        "staleUiAutomatorPids": stale_pids,
    }

    if not ps_probe_ok:
        return {
            "status": "launcher-ps-probe-failed", "pid": "",
            "source": "none", "evidence": evidence,
            "staleUiAutomatorPids": stale_pids,
        }
    if ps_record["format"] == "header-without-command-column":
        return {
            "status": "launcher-ps-format-unrecognized", "pid": "",
            "source": "none", "evidence": evidence,
            "staleUiAutomatorPids": stale_pids,
        }

    # ActivityManager binds the resumed package to a process. ps independently
    # proves that PID still exists. pidof is corroborating, not the sole authority.
    candidates = activity_pids & ps_pids
    source = "activity-manager+ps"
    if not activity_pids:
        candidates = pidof_pids & ps_pids
        source = "pidof+ps"
    if pidof_pids and candidates and pidof_pids.isdisjoint(candidates):
        return {
            "status": "launcher-process-evidence-conflict", "pid": "",
            "source": source, "evidence": evidence,
            "staleUiAutomatorPids": stale_pids,
        }
    if pidof_pids:
        corroborated_pidof = candidates & pidof_pids
        if corroborated_pidof:
            candidates = corroborated_pidof
            source += "+pidof"
    if len(candidates) == 1:
        return {
            "status": "ready", "pid": str(next(iter(candidates))),
            "source": source, "evidence": evidence,
            "staleUiAutomatorPids": stale_pids,
        }
    if len(candidates) > 1:
        return {
            "status": "launcher-process-identity-ambiguous", "pid": "",
            "source": source, "evidence": evidence,
            "staleUiAutomatorPids": stale_pids,
        }
    status = (
        "launcher-process-evidence-conflict"
        if activity_pids or ps_pids or pidof_pids
        else "launcher-process-missing"
    )
    return {
        "status": status, "pid": "", "source": "none",
        "evidence": evidence, "staleUiAutomatorPids": stale_pids,
    }


def launcher_readiness_sample_progress(
    *,
    previous_pid: str,
    previous_signature: str,
    status: str,
    current_pid: str,
    current_signature: str,
    stable_count: int,
) -> tuple[int, bool]:
    """Count only consecutive identical ready samples; a PID change resets stability."""
    if status != "ready" or not current_pid or not current_signature:
        return 0, False
    if not previous_pid:
        return 1, False
    if current_pid != previous_pid:
        return 1, True
    if current_signature != previous_signature:
        return 1, False
    return stable_count + 1, False

def _launcher_touch_state_evidence(input_dump: str) -> tuple[str, str]:
    """Classify touch evidence across legacy and current InputDispatcher dump layouts."""
    lines = input_dump.splitlines()
    marker = re.compile(r"^\s*TouchStates(?:ByDisplay)?\s*:\s*(.*?)\s*$", re.IGNORECASE)
    other_top_level = re.compile(
        r"^\s*(?:DispatchEnabled|DispatchFrozen|FocusedWindows?|FocusedApplications|"
        r"PendingEvent|InboundQueue|RecentQueue|CursorStatesByDisplay|DragState|"
        r"WindowInfos|Connections)\s*[:=]",
        re.IGNORECASE,
    )
    active_evidence = re.compile(
        r"(?:\bdown\s*=\s*true\b|\bTouchState\b|"
        r"\bpointerIds\s*=\s*0x[0-9a-f]+\b|\bname\s*=\s*['\"])",
        re.IGNORECASE,
    )
    explicit_idle = re.compile(
        r"(?:<no displays touched>|no displays touched|<no touched windows>|"
        r"no touched windows|<none>|(?:^|\s)none(?:$|\s)|<empty>|"
        r"\bempty\b|Windows\s*:\s*<none>)",
        re.IGNORECASE,
    )
    sections = []
    for index, line in enumerate(lines):
        match = marker.match(line)
        if match is None:
            continue
        header_indent = len(line) - len(line.lstrip())
        parts = [match.group(1).strip()] if match.group(1).strip() else []
        for candidate in lines[index + 1:]:
            if not candidate.strip():
                continue
            candidate_indent = len(candidate) - len(candidate.lstrip())
            if candidate_indent <= header_indent or other_top_level.match(candidate):
                break
            if marker.match(candidate):
                break
            parts.append(candidate.strip())
        payload = " | ".join(parts)
        if active_evidence.search(payload):
            state = "active"
        elif explicit_idle.search(payload):
            state = "idle"
        elif any(re.match(r"^\d+\s*[:=]", part) for part in parts):
            # A per-display row means a touch-state entry exists; without an
            # explicit empty marker it must not be treated as idle.
            state = "active"
        else:
            state = "unreported"
        sections.append((state, payload))

    if not sections:
        return "unreported", "<not-reported>"
    states = {state for state, _ in sections if state != "unreported"}
    if states == {"active", "idle"}:
        return "conflict", " | ".join(payload for _, payload in sections)
    if "active" in states:
        return "active", " | ".join(payload for _, payload in sections)
    if "idle" in states:
        return "idle", " | ".join(payload for _, payload in sections)
    return "unreported", " | ".join(payload for _, payload in sections) or "<not-reported>"


def launcher_observation_readiness(
    *,
    launcher_package: str,
    adb_state: str,
    launcher_pid: str,
    activity_dump: str,
    window_dump: str,
    input_dump: str,
    uiautomator_probe_returncode: int,
    uiautomator_probe_output: str,
    stale_uiautomator_pids: tuple[int, ...] | list[int] = (),
    activity_probe_ok: bool = True,
    launcher_process_status: str = "ready",
    window_probe_ok: bool = True,
    input_probe_ok: bool = True,
) -> tuple[str, str]:
    """Require resumed/focused Launcher, idle InputDispatcher and executable UIA."""
    if adb_state.strip().casefold() != "device":
        return "adb-transport-unavailable", ""
    if launcher_process_status != "ready":
        return launcher_process_status, ""
    pid_match = re.fullmatch(r"\s*(\d+)\s*", launcher_pid or "")
    if pid_match is None or int(pid_match.group(1)) <= 1:
        return "launcher-process-missing", ""
    if not all((activity_probe_ok, window_probe_ok, input_probe_ok)):
        return "launcher-readiness-probe-failed", ""
    if (
        uiautomator_probe_returncode != 0
        or "uiautomator" not in uiautomator_probe_output.casefold()
    ):
        return "uiautomator-runner-unavailable", ""
    if stale_uiautomator_pids:
        return "uiautomator-worker-stale", ""

    resumed_pattern = re.compile(
        r"^\s*(?:topResumedActivity|mTopResumedActivity|mResumedActivity|ResumedActivity)\s*[:=]\s*(.*?)\s*$",
        re.IGNORECASE,
    )
    resumed = [
        match.group(1).strip()
        for line in activity_dump.splitlines()
        if (match := resumed_pattern.match(line))
    ]
    if not any(_record_has_package(value, launcher_package) for value in resumed):
        return "launcher-not-resumed", ""

    current_focus = _field_values(window_dump, "mCurrentFocus")
    if not current_focus:
        current_focus = _field_values(window_dump, "mFocusedWindow") or _field_values(
            window_dump, "FocusedWindow"
        )
    if any("application not responding" in value.casefold() for value in current_focus):
        if any(launcher_package.casefold() in value.casefold() for value in current_focus):
            return "launcher-anr", ""
        return "unexpected-focused-anr", ""
    focused_app = _field_values(window_dump, "mFocusedApp")
    if (
        len(current_focus) != 1
        or not _record_has_package(current_focus[0], launcher_package)
        or len(focused_app) != 1
        or not _record_has_package(focused_app[0], launcher_package)
    ):
        return "launcher-window-not-focused-or-dialog-present", ""

    dispatch_enabled = _field_values(input_dump, "DispatchEnabled")
    dispatch_frozen = _field_values(input_dump, "DispatchFrozen")
    dispatch_status = _launcher_dispatch_state(dispatch_enabled, dispatch_frozen)
    if dispatch_status != "ready":
        return dispatch_status, ""
    input_focus = _launcher_input_focus_line(input_dump, launcher_package)
    if not input_focus:
        return "input-focus-not-owned-by-launcher", ""

    pending = _field_values(input_dump, "PendingEvent")
    inbound = _field_values(input_dump, "InboundQueue")
    if pending and any(value.casefold() not in ("<none>", "none") for value in pending):
        return "input-pending-event", ""
    if inbound and any(value.casefold() not in ("<empty>", "empty") for value in inbound):
        return "input-inbound-queue-not-empty", ""
    touch_state_status, touch_payload = _launcher_touch_state_evidence(input_dump)
    if touch_state_status == "active":
        return "input-touch-state-active", ""
    if touch_state_status == "conflict":
        return "input-touch-state-conflict", ""

    # Some Android releases omit TouchStates when no touch display is active.
    # In that format, the independently checked resumed Activity, focused
    # Launcher window, enabled/unfrozen dispatcher, Launcher input-focus owner
    # and empty (or unreported) event queues are the corroborating idle proof.
    signature = "\n".join((
        "LauncherProcessPid=" + launcher_pid,
        next((line.strip() for line in activity_dump.splitlines() if resumed_pattern.match(line)), ""),
        "mCurrentFocus=" + current_focus[0],
        "mFocusedApp=" + focused_app[0],
        "InputFocus=" + input_focus,
        "DispatchEnabled=" + dispatch_enabled[0],
        "DispatchFrozen=" + dispatch_frozen[0],
        "PendingEvent=" + (pending[0] if pending else "<not-reported>"),
        "InboundQueue=" + (inbound[0] if inbound else "<not-reported>"),
        "TouchStateStatus=" + touch_state_status,
        "TouchState=" + touch_payload,
    ))
    return "ready", signature


def launcher_retry_recovery_decision(
    *,
    baseline_pid: str,
    baseline_signature: str,
    status: str,
    current_pid: str,
    current_signature: str,
    stale_uiautomator_pids: tuple[int, ...] | list[int] = (),
) -> str:
    """Retry only when Launcher PID, resumed/window/input owner and UIA worker are stable."""
    if status != "ready":
        return status or "launcher-readiness-unknown"
    if stale_uiautomator_pids:
        return "uiautomator-worker-still-running"
    if not baseline_pid or current_pid != baseline_pid:
        return "launcher-process-identity-changed"
    if not baseline_signature or current_signature != baseline_signature:
        return "launcher-owner-or-input-state-changed"
    return "retry-allowed"


def classify_launcher_hierarchy_payload(
    *,
    payload_bytes: int,
    root_tag: str,
    child_count: int,
    launcher_package: str,
    node_packages: list[str],
) -> str:
    """Reject empty, malformed and foreign/stale window trees before launcher assertions."""
    if payload_bytes < 128:
        return "empty-hierarchy"
    if root_tag != "hierarchy" or child_count <= 0:
        return "invalid-hierarchy"
    if launcher_package not in node_packages:
        return "foreign-or-stale-hierarchy"
    return "valid-launcher-hierarchy"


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




def validate_launcher_readiness_contract() -> None:
    """Shared AST, behavior and mutation contract for the pre-dump Launcher gate."""
    script = Path(__file__).with_name("verify-emulator-ui.sh").read_text(encoding="utf-8")
    policy = Path(__file__).read_text(encoding="utf-8")

    def member(text, start, end):
        first = re.search(r"(?m)^" + re.escape(start), text)
        if first is None:
            raise AssertionError("missing live launcher contract member " + start)
        tail = text[first.end():]
        last = re.search(r"(?m)^" + re.escape(end), tail)
        if last is None:
            raise AssertionError("missing live launcher contract end " + end)
        return text[first.start():first.start() + (first.end() - first.start()) + last.start()]

    wait_src = member(
        script, "def wait_for_launcher_observation_readiness(label):",
        "def recover_launcher_observation_after_timeout(",
    )
    probe_src = member(
        script,
        "def probe_launcher_observation_readiness(\n    label, deadline, command_timeout=2.5, cached_uia_path=None,",
        "def terminate_launcher_uiautomator_workers(",
    )
    probe_budget_src = member(
        script, "def launcher_readiness_probe_timeout(",
        "def _launcher_probe_section(",
    )
    sample_src = member(
        policy, "def launcher_readiness_sample_progress(",
        "def launcher_observation_readiness(",
    )
    readiness_src = member(
        policy, "def launcher_observation_readiness(",
        "def launcher_retry_recovery_decision(",
    )
    snapshot_src = member(
        script, "def uiautomator_snapshot(",
        "def _validate_acceptance_readiness(",
    )
    observe_src = member(
        script, "def observe_launcher_hierarchy(label):",
        "def launcher_state_from_hierarchy(",
    )

    def assigned_values(tree, name):
        values = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                targets = node.targets
                value = node.value
            elif isinstance(node, ast.AnnAssign):
                targets = [node.target]
                value = node.value
            else:
                continue
            if value is not None and any(
                isinstance(target, ast.Name) and target.id == name
                for target in targets
            ):
                values.append(value)
        return values

    def module_binding(source, name):
        tree = ast.parse(source)
        found = []
        for statement in tree.body:
            if isinstance(statement, ast.Assign):
                targets = statement.targets
                value = statement.value
            elif isinstance(statement, ast.AnnAssign):
                targets = [statement.target]
                value = statement.value
            else:
                continue
            if value is not None and any(
                isinstance(target, ast.Name) and target.id == name
                for target in targets
            ):
                found.append(value)
        if len(found) != 1:
            raise AssertionError(
                "Launcher policy must expose exactly one live module binding for " + name
            )
        return tree, found[0]

    def resolve_static_value(source, expression, trail=()):
        if isinstance(expression, ast.Constant):
            if type(expression.value) in (int, float, str, bool, type(None)):
                return expression.value
            raise ValueError("unsupported constant")
        if isinstance(expression, ast.Name):
            if expression.id in trail:
                raise ValueError("cyclic module binding")
            _, value = module_binding(source, expression.id)
            return resolve_static_value(source, value, trail + (expression.id,))
        if isinstance(expression, ast.UnaryOp):
            operand = resolve_static_value(source, expression.operand, trail)
            if isinstance(expression.op, ast.UAdd):
                return +operand
            if isinstance(expression.op, ast.USub):
                return -operand
            raise ValueError("unsupported unary operator")
        if isinstance(expression, ast.BinOp):
            left = resolve_static_value(source, expression.left, trail)
            right = resolve_static_value(source, expression.right, trail)
            operations = {
                ast.Add: lambda a, b: a + b,
                ast.Sub: lambda a, b: a - b,
                ast.Mult: lambda a, b: a * b,
                ast.Div: lambda a, b: a / b,
                ast.FloorDiv: lambda a, b: a // b,
                ast.Mod: lambda a, b: a % b,
            }
            operation = operations.get(type(expression.op))
            if operation is None:
                raise ValueError("unsupported binary operator")
            return operation(left, right)
        if isinstance(expression, (ast.Tuple, ast.List)):
            return [
                resolve_static_value(source, item, trail)
                for item in expression.elts
            ]
        if isinstance(expression, ast.Call) and isinstance(expression.func, ast.Name):
            name = expression.func.id
            if expression.keywords:
                raise ValueError("keyword arguments are not constant-folded")
            args = [
                resolve_static_value(source, item, trail)
                for item in expression.args
            ]
            if name == "float" and len(args) == 1:
                return float(args[0])
            if name == "int" and len(args) == 1:
                return int(args[0])
            if name == "sum" and len(args) == 1:
                return sum(args[0])
            if name == "min" and args:
                return min(args)
            if name == "max" and args:
                return max(args)
        raise ValueError("unsupported static expression")

    def require_module_value(source, name, expected):
        try:
            _, expression = module_binding(source, name)
            actual = resolve_static_value(source, expression)
        except (AssertionError, TypeError, ValueError, ZeroDivisionError) as error:
            raise AssertionError(
                "Launcher timing contract cannot resolve " + name + " to " + str(expected)
            ) from error
        if actual != expected or type(actual) not in (int, float):
            raise AssertionError(
                "Launcher timing contract changed: " + name + " must remain " + str(expected)
            )

    def replace_ast_node(source, node, replacement_source):
        lines = source.splitlines(keepends=True)
        if (
            getattr(node, "lineno", None) is None
            or getattr(node, "end_lineno", None) is None
            or getattr(node, "col_offset", None) is None
            or getattr(node, "end_col_offset", None) is None
        ):
            raise AssertionError("AST mutation target has no exact source span")
        start_offset = sum(len(line.encode("utf-8")) for line in lines[:node.lineno - 1])
        start_offset += node.col_offset
        end_offset = sum(len(line.encode("utf-8")) for line in lines[:node.end_lineno - 1])
        end_offset += node.end_col_offset
        raw = source.encode("utf-8")
        if end_offset <= start_offset or end_offset > len(raw):
            raise AssertionError("AST mutation target has an invalid source span")
        return (
            raw[:start_offset] + replacement_source.encode("utf-8") + raw[end_offset:]
        ).decode("utf-8")

    def mutate_module_value(source, name, value):
        _, expression = module_binding(source, name)
        return replace_ast_node(source, expression, repr(value))

    def mutate_local_assignment(source, name, value):
        tree = ast.parse(source)
        expressions = assigned_values(tree, name)
        if len(expressions) != 1:
            raise AssertionError(
                "Launcher mutation expected one live assignment to " + name
                + ", found " + str(len(expressions))
            )
        return replace_ast_node(source, expressions[0], value)

    def mutate_nonready_reset(source, name, replacement_source):
        tree = ast.parse(source)
        ready_test = ast.parse('record["status"] == "ready"', mode="eval").body
        branches = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.If)
            and ast.dump(node.test, include_attributes=False)
            == ast.dump(ready_test, include_attributes=False)
        ]
        if len(branches) != 1:
            raise AssertionError("Launcher reset mutation must identify one non-ready branch")
        values = []
        for statement in branches[0].orelse:
            for node in ast.walk(statement):
                if isinstance(node, ast.Assign):
                    targets, value = node.targets, node.value
                elif isinstance(node, ast.AnnAssign):
                    targets, value = [node.target], node.value
                else:
                    continue
                if value is not None and any(
                    isinstance(target, ast.Name) and target.id == name
                    for target in targets
                ):
                    values.append(value)
        if len(values) != 1:
            raise AssertionError(
                "Launcher non-ready reset mutation expected one live reset for "
                + name + ", found " + str(len(values))
            )
        return replace_ast_node(source, values[0], replacement_source)

    def mutate_if_test(source, condition, replacement_source):
        tree = ast.parse(source)
        expected = ast.parse(condition, mode="eval").body
        matches = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.If)
            and ast.dump(node.test, include_attributes=False)
            == ast.dump(expected, include_attributes=False)
        ]
        if len(matches) != 1:
            raise AssertionError(
                "Launcher AST mutation expected one live if-test for "
                + condition + ", found " + str(len(matches))
            )
        return replace_ast_node(source, matches[0].test, replacement_source)

    def mutate_raise_guard_if_test(source, condition, replacement_source):
        tree = ast.parse(source)
        expected = ast.parse(condition, mode="eval").body
        matches = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.If)
            and ast.dump(node.test, include_attributes=False)
            == ast.dump(expected, include_attributes=False)
            and any(
                isinstance(child, ast.Raise)
                for statement in node.body for child in ast.walk(statement)
            )
        ]
        if len(matches) != 1:
            raise AssertionError(
                "Launcher AST fail-closed mutation expected one raise-bearing if-test for "
                + condition + ", found " + str(len(matches))
            )
        return replace_ast_node(source, matches[0].test, replacement_source)

    def mutate_unique_node(source, selector, replacement_source, label):
        tree = ast.parse(source)
        matches = [node for node in ast.walk(tree) if selector(node)]
        if len(matches) != 1:
            raise AssertionError(
                label + " AST mutation expected one live node, found "
                + str(len(matches))
            )
        return replace_ast_node(source, matches[0], replacement_source)

    def expect_mutation_rejected(
        actual, mutate, checker, label, expected_reason, branch_evidence="contract"
    ):
        changed = mutate(actual)
        delta = list(difflib.unified_diff(
            actual.splitlines(), changed.splitlines(),
            fromfile="live", tofile="mutated", n=1, lineterm=""
        ))
        selected_node_diff = " | ".join(delta[:12])[:1800] or "<AST mutation produced no textual delta>"
        evidence = (
            "mutation=" + label
            + "; branch=" + branch_evidence
            + "; selectedNodeDiff=" + selected_node_diff
        )
        try:
            checker(changed)
        except AssertionError as rejection:
            diagnostic = str(rejection)
            reason_matches = (
                diagnostic == expected_reason
                or diagnostic.startswith(expected_reason + "; case=")
            )
            if not reason_matches:
                raise AssertionError(
                    label + " mutation rejected for the wrong reason; "
                    + evidence
                    + "; expectedReason=" + repr(expected_reason)
                    + "; actualException=AssertionError; actualReason=" + diagnostic
                ) from rejection
            print(
                "[launcher-mutation] PASS; " + evidence
                + "; observedReason=" + diagnostic,
                flush=True,
            )
        else:
            raise AssertionError(
                label + " mutation escaped its live contract checker; " + evidence
                + "; expectedReason=" + repr(expected_reason)
                + "; actualException=<none>"
            )

    # Exercise the semantic resolver with the declaration forms the live contract
    # is designed to support, including Final/AnnAssign and a derived budget.
    synthetic_budget = "\n".join((
        "BASE_TIMEOUT: Final[float] = 9.0",
        "RETRY_ALLOWANCE = 3.0",
        "LAUNCHER_OBSERVATION_TIMEOUT_SECONDS: Final[float] = BASE_TIMEOUT + RETRY_ALLOWANCE",
    )) + "\n"
    if synthetic_budget.splitlines() != [
        "BASE_TIMEOUT: Final[float] = 9.0",
        "RETRY_ALLOWANCE = 3.0",
        "LAUNCHER_OBSERVATION_TIMEOUT_SECONDS: Final[float] = BASE_TIMEOUT + RETRY_ALLOWANCE",
    ]:
        raise AssertionError(
            "synthetic Launcher timeout fixture must contain three real Python source lines"
        )
    synthetic_value = resolve_static_value(
        synthetic_budget,
        module_binding(synthetic_budget, "LAUNCHER_OBSERVATION_TIMEOUT_SECONDS")[1],
    )
    if synthetic_value != 12.0:
        raise AssertionError(
            "Launcher timeout resolver must evaluate Final annotated arithmetic bindings"
        )

    def synthetic_budget_contract(actual):
        try:
            value = resolve_static_value(
                actual,
                module_binding(actual, "LAUNCHER_OBSERVATION_TIMEOUT_SECONDS")[1],
            )
        except (AssertionError, TypeError, ValueError, ZeroDivisionError) as error:
            raise AssertionError(
                "synthetic Launcher timeout binding must resolve to 12.0"
            ) from error
        if value != 12.0:
            raise AssertionError(
                "synthetic Launcher timeout binding must resolve to 12.0"
            )

    expect_mutation_rejected(
        synthetic_budget,
        lambda actual: mutate_module_value(
            actual, "LAUNCHER_OBSERVATION_TIMEOUT_SECONDS", 12.5
        ),
        synthetic_budget_contract,
        "widen derived annotated Launcher timeout",
        "synthetic Launcher timeout binding must resolve to 12.0",
    )

    def wait_contract(actual):
        tree = ast.parse(actual)
        counts = assigned_values(tree, "stable_samples")
        if len(counts) != 1 or not isinstance(counts[0], ast.Constant) or counts[0].value != 2:
            raise AssertionError("pre-dump Launcher readiness must require exactly two stable samples")
        ready_test = ast.parse('record["status"] == "ready"', mode="eval").body
        ready = [node for node in ast.walk(tree) if isinstance(node, ast.If)
                 and ast.dump(node.test, include_attributes=False) == ast.dump(ready_test, include_attributes=False)]
        progress_calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
                          and isinstance(node.func, ast.Name) and node.func.id == "launcher_readiness_sample_progress"]
        if len(ready) != 1 or len(progress_calls) != 1 or not any(
            child is progress_calls[0] for statement in ready[0].body for child in ast.walk(statement)
        ):
            raise AssertionError("only validated ready samples may advance PID/owner/focus/input stability")
        threshold = ast.parse("stable_count >= stable_samples", mode="eval").body
        gates = [node for node in ast.walk(tree) if isinstance(node, ast.If)
                 and ast.dump(node.test, include_attributes=False) == ast.dump(threshold, include_attributes=False)
                 and any(isinstance(child, ast.Return) and isinstance(child.value, ast.Name)
                         and child.value.id == "record"
                         for statement in node.body for child in ast.walk(statement))]
        if len(gates) != 1:
            raise AssertionError("Launcher UIAutomator dump must wait for two consecutive stable samples")

        def require_raise(condition, message):
            expected = ast.parse(condition, mode="eval").body
            matches = [node for node in ast.walk(tree) if isinstance(node, ast.If)
                       and ast.dump(node.test, include_attributes=False) == ast.dump(expected, include_attributes=False)
                       and any(isinstance(child, ast.Raise) for statement in node.body for child in ast.walk(statement))]
            if len(matches) != 1:
                raise AssertionError(message)

        require_raise('stable_count > 0 and record["pid"] != previous_pid',
                      "Launcher PID change between stable samples must fail closed")
        require_raise('stable_count > 0 and record["signature"] != previous_signature',
                      "Launcher owner/focus/input change between stable samples must fail closed")
        require_raise("stable_count > 0",
                      "a non-transient non-ready Launcher sample after the first stable sample must fail closed")
        transient_bindings = assigned_values(tree, "retryable_transient_statuses")
        expected_transient = {
            "input-touch-state-active",
            "input-touch-state-conflict",
            "input-pending-event",
            "input-inbound-queue-not-empty",
            "input-dispatch-disabled",
            "input-dispatch-frozen",
            "input-dispatch-state-unreported",
        }
        if (
            len(transient_bindings) != 1
            or not isinstance(transient_bindings[0], ast.Set)
            or {
                item.value for item in transient_bindings[0].elts
                if isinstance(item, ast.Constant) and isinstance(item.value, str)
            } != expected_transient
        ):
            raise AssertionError("Launcher readiness must poll transient active/conflicting touch and event-queue states within the existing reserve")
        transient_branches = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.If)
            and ast.dump(node.test, include_attributes=False)
            == ast.dump(
                ast.parse('record["status"] in retryable_transient_statuses', mode="eval").body,
                include_attributes=False,
            )
        ]
        if len(transient_branches) != 1 or not all(
            any(
                isinstance(child, ast.Assign)
                and any(isinstance(target, ast.Name) and target.id == name for target in child.targets)
                and ast.dump(child.value, include_attributes=False)
                == ast.dump(ast.parse(value, mode="eval").body, include_attributes=False)
                for statement in transient_branches[0].body for child in ast.walk(statement)
            )
            for name, value in (
                ("stable_count", "0"),
                ("previous_pid", '""'),
                ("previous_signature", '""'),
            )
        ):
            raise AssertionError("transient input after a ready sample must reset consecutive stability and reacquire two samples")
        if any(
            isinstance(node, ast.Name) and node.id == "transient_failures"
            for node in ast.walk(tree)
        ):
            raise AssertionError("Launcher readiness must not cap transient polls at one backoff")

        deadlines = assigned_values(tree, "deadline")
        expected_deadline = ast.parse("time.monotonic() + 4.5", mode="eval").body
        if len(deadlines) != 1 or ast.dump(deadlines[0], include_attributes=False) != ast.dump(expected_deadline, include_attributes=False):
            raise AssertionError("Launcher stable sampling must retain the existing 4.5s reserve")
        delay_values = assigned_values(tree, "delay")
        expected_delay = ast.parse(
            "min(LAUNCHER_READINESS_SAMPLE_INTERVAL_SECONDS, max(0.0, remaining_after))",
            mode="eval",
        ).body
        if len(delay_values) != 1 or ast.dump(
            delay_values[0], include_attributes=False
        ) != ast.dump(expected_delay, include_attributes=False):
            raise AssertionError(
                "Launcher sample backoff must remain capped by the shared interval and remaining reserve"
            )
        bounded_sleep_calls = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "time"
            and node.func.attr == "sleep"
            and len(node.args) == 1
            and isinstance(node.args[0], ast.Name)
            and node.args[0].id == "delay"
        ]
        if len(bounded_sleep_calls) != 1:
            raise AssertionError(
                "Launcher sample backoff must sleep only for the deadline-bounded delay"
            )

        budget_calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Name) and node.func.id == "launcher_readiness_probe_timeout"]
        if len(budget_calls) != 2:
            raise AssertionError("Launcher readiness must budget current and next samples before backoff")
        probe_calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
                       and isinstance(node.func, ast.Name) and node.func.id == "probe_launcher_observation_readiness"]
        if len(probe_calls) != 1:
            raise AssertionError("Launcher readiness must launch exactly one bounded probe per sample iteration")
        timeout_values = [keyword.value for keyword in probe_calls[0].keywords if keyword.arg == "command_timeout"]
        if len(timeout_values) != 1 or not isinstance(timeout_values[0], ast.Name) or timeout_values[0].id != "probe_budget":
            raise AssertionError("Launcher readiness must pass its fair per-probe budget, never a remainder-derived subsecond timeout")

    def sample_contract(actual):
        tree = ast.parse(actual)
        checks = (
            ('status != "ready" or not current_pid or not current_signature', "(0, False)"),
            ("not previous_pid", "(1, False)"),
            ("current_pid != previous_pid", "(1, True)"),
            ("current_signature != previous_signature", "(1, False)"),
        )
        for condition, result in checks:
            test = ast.parse(condition, mode="eval").body
            expected = ast.parse(result, mode="eval").body
            hits = [
                node for node in ast.walk(tree)
                if isinstance(node, ast.If)
                and ast.dump(node.test, include_attributes=False)
                == ast.dump(test, include_attributes=False)
                and any(
                    isinstance(child, ast.Return)
                    and ast.dump(child.value, include_attributes=False)
                    == ast.dump(expected, include_attributes=False)
                    for statement in node.body for child in ast.walk(statement)
                )
            ]
            if len(hits) != 1:
                raise AssertionError(
                    "sample count must reset on missing readiness, PID changes, or owner/focus/input signature changes"
                )
        increment = ast.parse(
            "(stable_count + 1, False)", mode="eval"
        ).body
        if sum(
            1 for node in ast.walk(tree)
            if isinstance(node, ast.Return)
            and ast.dump(node.value, include_attributes=False)
            == ast.dump(increment, include_attributes=False)
        ) != 1:
            raise AssertionError(
                "only an identical consecutive Launcher sample may advance stability"
            )

    def signature_contract(actual):
        tree = ast.parse(actual)
        values = assigned_values(tree, "signature")
        if (
            len(values) != 1
            or not isinstance(values[0], ast.Call)
            or not isinstance(values[0].func, ast.Attribute)
            or values[0].func.attr != "join"
        ):
            raise AssertionError(
                "Launcher readiness must create one combined owner/focus/input signature"
            )
        constants = {
            node.value for node in ast.walk(values[0])
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
        }
        for token in (
            "LauncherProcessPid=", "mCurrentFocus=", "mFocusedApp=", "InputFocus=",
            "DispatchEnabled=", "DispatchFrozen=", "PendingEvent=", "InboundQueue=",
            "TouchStateStatus=", "TouchState=",
        ):
            if token not in constants:
                raise AssertionError(
                    "Launcher owner/focus/input signature missing " + token
                )
        names = {
            node.id for node in ast.walk(values[0]) if isinstance(node, ast.Name)
        }
        for name in (
            "launcher_pid", "activity_dump", "resumed_pattern", "current_focus",
            "focused_app", "input_focus", "dispatch_enabled", "dispatch_frozen",
            "pending", "inbound", "touch_state_status", "touch_payload",
        ):
            if name not in names:
                raise AssertionError(
                    "Launcher signature does not bind " + name
                )

    def package_contract(policy_source, probe_source):
        package = resolve_static_value(policy_source, module_binding(policy_source, "LAUNCHER_PACKAGE")[1])
        if package != "com.google.android.apps.nexuslauncher":
            raise AssertionError("LAUNCHER_PACKAGE must identify the configured NexusLauncher package")
        tree = ast.parse(probe_source)
        lines_values = assigned_values(tree, "probe_script_lines")
        if len(lines_values) != 1 or not isinstance(lines_values[0], ast.List):
            raise AssertionError("Launcher readiness must assemble one inspectable staged command list")
        commands = lines_values[0].elts
        script_values = assigned_values(tree, "probe_script")
        if len(script_values) != 1 or not isinstance(script_values[0], ast.Call):
            raise AssertionError("Launcher readiness must assemble one bounded guest probe script")
        join_call = script_values[0]
        if (not isinstance(join_call.func, ast.Attribute) or join_call.func.attr != "join"
            or len(join_call.args) != 1 or not isinstance(join_call.args[0], ast.Name)
            or join_call.args[0].id != "probe_script_lines"):
            raise AssertionError("Launcher probe must join the staged, individually inspectable shell command list")

        literals = [node.value for node in ast.walk(tree)
                    if isinstance(node, ast.Constant) and isinstance(node.value, str)]
        pidof_templates = []
        for item in commands:
            if not isinstance(item, ast.JoinedStr):
                continue
            static_parts = [part.value for part in item.values
                            if isinstance(part, ast.Constant) and isinstance(part.value, str)]
            for index, part in enumerate(item.values[:-1]):
                if isinstance(part, ast.Constant) and "pidof -s " in part.value:
                    nxt = item.values[index + 1]
                    if isinstance(nxt, ast.FormattedValue) and isinstance(nxt.value, ast.Name):
                        pidof_templates.append((item, nxt.value.id, "".join(static_parts)))
        if len(pidof_templates) != 1 or pidof_templates[0][1] != "LAUNCHER_PACKAGE":
            raise AssertionError("Launcher probe must execute pidof -s using the shared LAUNCHER_PACKAGE variable")
        if pidof_templates[0][2].count("pidof -s ") != 1 or "pid_output" not in pidof_templates[0][2] or "pid_rc" not in pidof_templates[0][2]:
            raise AssertionError("Launcher pidof must preserve separately delimited output and return-code markers")

        get_state_calls = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "_adb_raw"
            and node.args
            and isinstance(node.args[0], ast.List)
            and len(node.args[0].elts) == 1
            and isinstance(node.args[0].elts[0], ast.Constant)
            and node.args[0].elts[0].value == "get-state"
        ]
        parent_by_node = {
            child: parent
            for parent in ast.walk(tree)
            for child in ast.iter_child_nodes(parent)
        }

        def ancestors(node):
            result = []
            current = node
            while current in parent_by_node:
                current = parent_by_node[current]
                result.append(current)
            return result

        def belongs_to_body(node, owner, statements):
            current = node
            while current in parent_by_node and parent_by_node[current] is not owner:
                current = parent_by_node[current]
            return (
                parent_by_node.get(current) is owner
                and any(current is statement for statement in statements)
            )

        timeout_handlers = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.ExceptHandler)
            and isinstance(node.type, ast.Attribute)
            and isinstance(node.type.value, ast.Name)
            and node.type.value.id == "subprocess"
            and node.type.attr == "TimeoutExpired"
        ]
        transport_error_branches = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.If)
            and any(
                isinstance(child, ast.Name) and child.id == "transport_markers"
                for child in ast.walk(node.test)
            )
            and any(
                isinstance(child, ast.Compare)
                and isinstance(child.left, ast.Attribute)
                and isinstance(child.left.value, ast.Name)
                and child.left.value.id == "result"
                and child.left.attr == "returncode"
                and len(child.ops) == 1
                and isinstance(child.ops[0], ast.NotEq)
                and len(child.comparators) == 1
                and isinstance(child.comparators[0], ast.Constant)
                and child.comparators[0].value == 0
                for child in ast.walk(node.test)
            )
        ]
        timeout_diagnostic_calls = [
            call for call in get_state_calls
            if any(
                isinstance(parent, ast.ExceptHandler)
                and parent in timeout_handlers
                and belongs_to_body(call, parent, parent.body)
                for parent in ancestors(call)
            )
        ]
        transport_diagnostic_calls = [
            call for call in get_state_calls
            if any(
                belongs_to_body(call, branch, branch.body)
                for branch in transport_error_branches
            )
        ]

        expected_diagnostic_timeout = ast.parse(
            "min(0.12, diagnostic_remaining)", mode="eval"
        ).body
        bounded_timeout_calls = [
            call for call in get_state_calls
            if len(call.keywords) == 1
            and call.keywords[0].arg == "timeout"
            and ast.dump(call.keywords[0].value, include_attributes=False)
            == ast.dump(expected_diagnostic_timeout, include_attributes=False)
        ]
        remaining_diagnostic_bindings = assigned_values(
            tree, "diagnostic_remaining"
        )
        bounded_remaining_bindings = [
            value for value in remaining_diagnostic_bindings
            if isinstance(value, ast.Call)
            and isinstance(value.func, ast.Name)
            and value.func.id == "min"
            and len(value.args) == 2
            and isinstance(value.args[0], ast.BinOp)
            and isinstance(value.args[0].left, ast.Name)
            and value.args[0].left.id == "deadline"
            and isinstance(value.args[0].op, ast.Sub)
            and isinstance(value.args[0].right, ast.Call)
            and isinstance(value.args[0].right.func, ast.Attribute)
            and isinstance(value.args[0].right.func.value, ast.Name)
            and value.args[0].right.func.value.id == "time"
            and value.args[0].right.func.attr == "monotonic"
            and isinstance(value.args[1], ast.Call)
            and isinstance(value.args[1].func, ast.Name)
            and value.args[1].func.id == "check_acceptance_deadline"
        ]

        def has_diagnostic_floor_guard(call):
            return any(
                isinstance(parent, ast.If)
                and ast.dump(parent.test, include_attributes=False)
                == ast.dump(
                    ast.parse("diagnostic_remaining >= 0.02", mode="eval").body,
                    include_attributes=False,
                )
                and belongs_to_body(call, parent, parent.body)
                for parent in ancestors(call)
            )

        guarded_calls = timeout_diagnostic_calls + transport_diagnostic_calls
        if (
            len(get_state_calls) != 2
            or len(timeout_diagnostic_calls) != 1
            or len(transport_error_branches) != 1
            or len(transport_diagnostic_calls) != 1
            or len({id(call) for call in guarded_calls}) != 2
            or {id(call) for call in guarded_calls} != {id(call) for call in get_state_calls}
            or len(bounded_timeout_calls) != 2
            or len(remaining_diagnostic_bindings) != 3
            or len(bounded_remaining_bindings) != 2
            or sum(
                isinstance(value, ast.Constant)
                and type(value.value) is float
                and value.value == 0.0
                for value in remaining_diagnostic_bindings
            ) != 1
            or not all(has_diagnostic_floor_guard(call) for call in get_state_calls)
        ):
            raise AssertionError(
                "Launcher ADB get-state calls must be confined to the composite-timeout and explicit-transport-error branches, with deadline-clamped diagnostic budgets only"
            )

        for command in ("dumpsys activity activities", "dumpsys activity processes",
                        "dumpsys window displays", "dumpsys input",
                        "command -v uiautomator", "ps -A -o PID,ARGS"):
            if not any(command in literal for literal in literals):
                raise AssertionError("Launcher probe missing fresh process/owner/focus source " + command)
        for stage in ("__NQV_STAGE__PIDOF__", "__NQV_STAGE__ACTIVITY_ACTIVITIES__",
                      "__NQV_STAGE__WINDOW__", "__NQV_STAGE__INPUT__", "__NQV_STAGE__PS__"):
            if not any(stage in literal for literal in literals):
                raise AssertionError("Launcher probe missing command-stage evidence " + stage)

        fallback_guard = 'if [ -z "$pid_output" ] || [ "$pid_rc" -ne 0 ]; then'
        if fallback_guard not in literals or not any("activity_processes_rc=0;" in literal for literal in literals):
            raise AssertionError("Launcher ActivityManager processes dump must remain a fallback only when pidof is absent or unsuccessful")
        uia_cache_guards = [node for node in ast.walk(tree) if isinstance(node, ast.If)
                            and isinstance(node.test, ast.UnaryOp) and isinstance(node.test.op, ast.Not)
                            and isinstance(node.test.operand, ast.Name) and node.test.operand.id == "cached_uia_path"
                            and any(isinstance(child, ast.Constant) and isinstance(child.value, str)
                                    and "command -v uiautomator" in child.value
                                    for statement in node.body for child in ast.walk(statement))]
        if len(uia_cache_guards) != 1:
            raise AssertionError("Launcher UIAutomator executable path must be resolved once and cached across stable samples")
        ps_filter_nodes = []
        for node in ast.walk(tree):
            if isinstance(node, ast.BinOp):
                fragments = [child.value for child in ast.walk(node)
                             if isinstance(child, ast.Constant) and isinstance(child.value, str)]
                names = {child.id for child in ast.walk(node) if isinstance(child, ast.Name)}
                if ("ps_fields=$(printf" in "".join(fragments) and "grep -E" in "".join(fragments)
                    and "uiautomator" in "".join(fragments) and "LAUNCHER_PACKAGE" in names):
                    ps_filter_nodes.append(node)
        if len(ps_filter_nodes) != 1:
            raise AssertionError("Launcher ps evidence must be filtered to Launcher and UIAutomator processes")
        ps_output_sections = [
            literal for literal in literals if "__NQV_PS_BEGIN__" in literal
        ]
        if (
            len(ps_output_sections) != 1
            or '"$ps_fields"' not in ps_output_sections[0]
            or '"$ps_output"' in ps_output_sections[0]
        ):
            raise AssertionError(
                "Launcher ps probe must emit only the filtered Launcher/UIAutomator process table, not raw ps -A output"
            )

        calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
                 and isinstance(node.func, ast.Name)
                 and node.func.id in ("resolve_launcher_process_identity", "launcher_observation_readiness")]
        by_name = {}
        for call in calls:
            by_name.setdefault(call.func.id, []).append(call)
        required_names = {"resolve_launcher_process_identity", "launcher_observation_readiness"}
        if set(by_name) != required_names or any(len(by_name[name]) != 1 for name in by_name):
            raise AssertionError("Launcher probe must resolve PID evidence and validate owner/focus/input exactly once")
        for name, entries in by_name.items():
            args = [keyword.value for keyword in entries[0].keywords if keyword.arg == "launcher_package"]
            if len(args) != 1 or not isinstance(args[0], ast.Name) or args[0].id != "LAUNCHER_PACKAGE":
                raise AssertionError(name + " must use the shared Launcher package constant")

        resolver = by_name["resolve_launcher_process_identity"][0]
        keywords = {keyword.arg: keyword.value for keyword in resolver.keywords}
        for key, expression in (("pidof_output", 'pid_text if pid_rc == 0 else ""'),
                                ("pidof_returncode", "pid_rc if pid_rc is not None else 127")):
            if key not in keywords or ast.dump(keywords[key], include_attributes=False) != ast.dump(ast.parse(expression, mode="eval").body, include_attributes=False):
                raise AssertionError("Launcher resolver must receive the actual pidof output and return code")
        am_names = {node.id for node in ast.walk(keywords.get("activity_manager_dump", ast.Constant(None)))
                    if isinstance(node, ast.Name)}
        if not {"activity_dump", "activity_process_dump"}.issubset(am_names):
            raise AssertionError("Launcher PID resolution must corroborate Activity and conditional ActivityManager process records")
        ps_section_assignments = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.Assign)
            and any(
                isinstance(target, ast.Tuple)
                and len(target.elts) == 2
                and isinstance(target.elts[0], ast.Name)
                and target.elts[0].id == "ps_dump"
                and isinstance(target.elts[1], ast.Name)
                and target.elts[1].id == "ps_rc"
                for target in node.targets
            )
        ]
        expected_ps_section = ast.parse(
            '_launcher_probe_section(raw, "PS")', mode="eval"
        ).body
        expected_ps_dump_value = ast.parse(
            'ps_dump or ""', mode="eval"
        ).body
        expected_ps_probe_ok = ast.parse("ps_rc == 0", mode="eval").body
        ps_dump_value = keywords.get("ps_dump")
        ps_probe_ok_value = keywords.get("ps_probe_ok")
        if (
            len(ps_section_assignments) != 1
            or ast.dump(
                ps_section_assignments[0].value, include_attributes=False
            ) != ast.dump(expected_ps_section, include_attributes=False)
            or ps_dump_value is None
            or ast.dump(ps_dump_value, include_attributes=False)
            != ast.dump(expected_ps_dump_value, include_attributes=False)
            or ps_probe_ok_value is None
            or ast.dump(ps_probe_ok_value, include_attributes=False)
            != ast.dump(expected_ps_probe_ok, include_attributes=False)
        ):
            raise AssertionError(
                "Launcher PID resolution must receive the parsed filtered PS section and its probe status"
            )
        stale_bindings = assigned_values(tree, "stale_pids")
        if (len(stale_bindings) != 1 or not isinstance(stale_bindings[0], ast.Subscript)
            or not isinstance(stale_bindings[0].value, ast.Name) or stale_bindings[0].value.id != "process_identity"
            or not isinstance(stale_bindings[0].slice, ast.Constant)
            or stale_bindings[0].slice.value != "staleUiAutomatorPids"):
            raise AssertionError("Launcher probe must derive stale UIAutomator PIDs from process identity evidence")
        readiness_keywords = {keyword.arg: keyword.value for keyword in by_name["launcher_observation_readiness"][0].keywords}
        if not isinstance(readiness_keywords.get("stale_uiautomator_pids"), ast.Name) or readiness_keywords["stale_uiautomator_pids"].id != "stale_pids":
            raise AssertionError("Launcher readiness must receive stale UIAutomator process evidence")

    def probe_budget_contract(actual):
        namespace = {
            "math": math,
            "NQV_PROBE_MIN_SECONDS": 1.25,
            "NQV_PROBE_MAX_SECONDS": 2.5,
            "NQV_PROBE_DIAGNOSTIC_RESERVE_SECONDS": 0.15,
            "LAUNCHER_READINESS_SAMPLE_INTERVAL_SECONDS": 0.2,
        }
        try:
            exec(compile(actual, "<launcher-probe-budget-policy>", "exec"), namespace, namespace)
        except Exception as error:
            raise AssertionError("Launcher fair-share probe budget helper must execute independently: " + repr(error)) from error
        budget = namespace["launcher_readiness_probe_timeout"]
        for remaining, count, expected in ((4.5, 2, 2.075), (3.1, 2, 1.375), (2.275, 1, 2.125)):
            actual_budget = budget(remaining, count)
            if actual_budget is None or abs(actual_budget - expected) > 0.001:
                raise AssertionError("Launcher probe budget must share remaining time fairly across stable samples: "
                                     + repr((remaining, count, actual_budget, expected)))
        if budget(2.6, 2) is not None or budget(0.14, 1) is not None:
            raise AssertionError("Launcher probe budget must withhold undersized calls before spawning ADB")

    def budget_contract(policy_source, wait_source, snapshot_source, observe_source):
        expected_values = {
            "LAUNCHER_OBSERVATION_TIMEOUT_SECONDS": 12.0,
            "LAUNCHER_COMMAND_TIMEOUT_SECONDS": 4.0,
            "LAUNCHER_OBSERVATION_ATTEMPTS": 2,
            "LAUNCHER_MIN_ATTEMPT_SECONDS": 3.25,
            "LAUNCHER_RETRY_RECOVERY_RESERVE_SECONDS": 3.5,
            "LAUNCHER_FINAL_RECHECK_RESERVE_SECONDS": 1.0,
            "LAUNCHER_READINESS_SAMPLE_INTERVAL_SECONDS": 0.2,
        }
        for name, expected in expected_values.items():
            require_module_value(policy_source, name, expected)

        wait_tree = ast.parse(wait_source)
        deadlines = assigned_values(wait_tree, "deadline")
        expected_deadline = ast.parse(
            "time.monotonic() + 4.5", mode="eval"
        ).body
        if len(deadlines) != 1 or ast.dump(
            deadlines[0], include_attributes=False
        ) != ast.dump(expected_deadline, include_attributes=False):
            raise AssertionError(
                "Launcher stable sampling must retain the existing 4.5s reserve"
            )

        policy_tree = ast.parse(policy_source)
        functions = [
            node for node in policy_tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name == "launcher_attempt_timeout"
        ]
        if len(functions) != 1:
            raise AssertionError("Launcher attempt timeout policy is missing")
        function = functions[0]
        positional = [argument.arg for argument in function.args.args]
        defaults = function.args.defaults
        default_map = dict(zip(positional[-len(defaults):], defaults))
        command_default = default_map.get("command_timeout")
        if (
            not isinstance(command_default, ast.Name)
            or command_default.id != "LAUNCHER_COMMAND_TIMEOUT_SECONDS"
        ):
            raise AssertionError(
                "Launcher dump attempts must remain capped by the shared 4s command timeout"
            )

        snapshot_tree = ast.parse(snapshot_source)
        timeout_guards = [
            node for node in ast.walk(snapshot_tree)
            if isinstance(node, ast.Compare)
            and isinstance(node.left, ast.Name)
            and node.left.id == "total_timeout"
            and len(node.ops) == 1
            and isinstance(node.ops[0], ast.NotEq)
            and len(node.comparators) == 1
            and isinstance(node.comparators[0], ast.Name)
            and node.comparators[0].id == "LAUNCHER_OBSERVATION_TIMEOUT_SECONDS"
        ]
        if len(timeout_guards) != 1:
            raise AssertionError(
                "Launcher snapshot must enforce the shared total observation-timeout binding"
            )
        operation_budgets = assigned_values(snapshot_tree, "operation_budget")
        if (
            len(operation_budgets) != 1
            or not isinstance(operation_budgets[0], ast.Call)
            or not isinstance(operation_budgets[0].func, ast.Name)
            or operation_budgets[0].func.id != "min"
            or not any(
                isinstance(node, ast.Name) and node.id == "total_timeout"
                for node in ast.walk(operation_budgets[0])
            )
        ):
            raise AssertionError(
                "Launcher observation budget must be bounded by the shared total timeout"
            )
        attempt_counts = assigned_values(snapshot_tree, "attempt_count")
        expected_attempt_count = ast.parse(
            "LAUNCHER_OBSERVATION_ATTEMPTS if launcher_mode else attempts",
            mode="eval",
        ).body
        if (
            len(attempt_counts) != 1
            or ast.dump(attempt_counts[0], include_attributes=False)
            != ast.dump(expected_attempt_count, include_attributes=False)
        ):
            raise AssertionError(
                "Launcher snapshot must use the shared two-attempt limit"
            )

        launcher_attempt_calls = [
            node for node in ast.walk(snapshot_tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "launcher_attempt_timeout"
        ]
        if len(launcher_attempt_calls) != 1:
            raise AssertionError(
                "Launcher snapshot must allocate every dump through its capped attempt policy"
            )
        launcher_attempt_call = launcher_attempt_calls[0]
        if (
            len(launcher_attempt_call.args) != 3
            or not isinstance(launcher_attempt_call.args[2], ast.Name)
            or launcher_attempt_call.args[2].id != "command_timeout"
        ):
            raise AssertionError(
                "Launcher snapshot must pass the caller's command cap into each dump attempt"
            )

        observe_tree = ast.parse(observe_source)
        observe_calls = [
            node for node in ast.walk(observe_tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "uiautomator_snapshot"
        ]
        if len(observe_calls) != 1:
            raise AssertionError(
                "Launcher observation call-site must invoke one guarded UIAutomator snapshot"
            )
        observe_keywords = {
            keyword.arg: keyword.value for keyword in observe_calls[0].keywords
        }
        for keyword, expected_name, reason in (
            ("attempts", "LAUNCHER_OBSERVATION_ATTEMPTS",
             "Launcher observation call-site must use the shared two-dump limit"),
            ("command_timeout", "LAUNCHER_COMMAND_TIMEOUT_SECONDS",
             "Launcher external hierarchy call must use the shared 4s command cap"),
            ("total_timeout", "LAUNCHER_OBSERVATION_TIMEOUT_SECONDS",
             "Launcher external hierarchy call must use the shared 12s total timeout"),
            ("minimum_attempt_seconds", "LAUNCHER_MIN_ATTEMPT_SECONDS",
             "Launcher external hierarchy call must preserve the complete attempt minimum"),
            ("launcher_baseline", "readiness",
             "Launcher external hierarchy call must consume the fresh readiness baseline"),
        ):
            value = observe_keywords.get(keyword)
            if not isinstance(value, ast.Name) or value.id != expected_name:
                raise AssertionError(reason)

        attempt_policy = next(
            node for node in policy_tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name == "launcher_attempt_timeout"
        )
        attempt_tree = ast.Module(body=[attempt_policy], type_ignores=[])
        allocator_calls = [
            node for node in ast.walk(attempt_tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "ui_attempt_timeout"
        ]
        if (
            len(allocator_calls) != 1
            or len(allocator_calls[0].args) < 3
            or not isinstance(allocator_calls[0].args[2], ast.Name)
            or allocator_calls[0].args[2].id != "command_timeout"
        ):
            raise AssertionError(
                "Launcher attempt policy must carry the command cap into the shared fair allocator"
            )
        allocator_function = next(
            node for node in policy_tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name == "ui_attempt_timeout"
        )
        capped_returns = [
            node.value for node in ast.walk(allocator_function)
            if isinstance(node, ast.Return)
            and isinstance(node.value, ast.Call)
            and isinstance(node.value.func, ast.Name)
            and node.value.func.id == "min"
        ]
        if len(capped_returns) != 1 or ast.dump(
            capped_returns[0], include_attributes=False
        ) != ast.dump(
            ast.parse("min(float(command_timeout), fair_share)", mode="eval").body,
            include_attributes=False,
        ):
            raise AssertionError(
                "Shared UI attempt allocator must cap every dump at command_timeout"
            )

    def mutate_observe_keyword(source, keyword_name, replacement_source):
        tree = ast.parse(source)
        calls = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "uiautomator_snapshot"
        ]
        if len(calls) != 1:
            raise AssertionError("Launcher call-site mutation must identify one live snapshot call")
        values = [
            keyword.value for keyword in calls[0].keywords
            if keyword.arg == keyword_name
        ]
        if len(values) != 1:
            raise AssertionError(
                "Launcher call-site mutation must identify one keyword: " + keyword_name
            )
        return replace_ast_node(source, values[0], replacement_source)

    def launcher_wait_behavior_contract(wait_source, sample_source, probe_budget_source):
        class FakeClock:
            def __init__(self):
                self.value = 0.0
            def monotonic(self):
                return self.value
            def sleep(self, seconds):
                self.value += float(seconds)

        def execute_case(sequence):
            clock = FakeClock()
            calls = 0
            class FixtureObservationError(Exception):
                pass

            def probe(label, deadline, command_timeout=2.5, cached_uia_path=None):
                nonlocal calls
                value = sequence[min(calls, len(sequence) - 1)]
                calls += 1
                clock.value += 0.137
                if isinstance(value, str):
                    value = {
                        "status": value,
                        "pid": "1219",
                        "signature": "fixture-owner-focus-input",
                    }
                return {
                    "status": value["status"],
                    "pid": value.get("pid", "1219"),
                    "signature": value.get("signature", "fixture-owner-focus-input"),
                    "stalePids": (),
                    "processEvidence": {"pidofState": "matched"},
                    "uiaPath": "/system/bin/uiautomator",
                    "sampleCostMs": 137,
                    "commandStage": "complete",
                }

            namespace = {
                "math": math,
                "time": clock,
                "NQV_PROBE_MIN_SECONDS": 1.25,
                "NQV_PROBE_MAX_SECONDS": 2.5,
                "NQV_PROBE_DIAGNOSTIC_RESERVE_SECONDS": 0.15,
                "LAUNCHER_READINESS_SAMPLE_INTERVAL_SECONDS": 0.2,
                "UiObservationUnavailableError": FixtureObservationError,
                "check_acceptance_deadline": lambda label: 30.0,
                "probe_launcher_observation_readiness": probe,
                "print": lambda *args, **kwargs: None,
            }
            exec(compile(probe_budget_source, "<launcher-wait-budget>", "exec"), namespace, namespace)
            exec(compile(sample_source, "<launcher-wait-sample>", "exec"), namespace, namespace)
            exec(compile(wait_source, "<launcher-wait-state-machine>", "exec"), namespace, namespace)
            try:
                record = namespace["wait_for_launcher_observation_readiness"]("fixture")
                return record, calls, clock.value, None
            except FixtureObservationError as error:
                return None, calls, clock.value, str(error)

        active = "input-touch-state-active"
        conflict = "input-touch-state-conflict"
        pending = "input-pending-event"
        inbound = "input-inbound-queue-not-empty"
        dispatch_disabled = "input-dispatch-disabled"
        dispatch_frozen = "input-dispatch-frozen"
        unreported_dispatch = "input-dispatch-state-unreported"
        ready_a = {"status": "ready", "pid": "1219", "signature": "signature-A"}
        ready_b = {"status": "ready", "pid": "1219", "signature": "signature-B"}
        ready_other_pid = {"status": "ready", "pid": "1220", "signature": "signature-A"}

        def case_evidence(case_name, sequence, calls, elapsed, error):
            def as_record(value):
                if isinstance(value, str):
                    return {
                        "status": value, "pid": "1219",
                        "signature": "fixture-owner-focus-input",
                    }
                return {
                    "status": value["status"],
                    "pid": value.get("pid", "1219"),
                    "signature": value.get("signature", "fixture-owner-focus-input"),
                }

            stable_before_last = 0
            previous_pid = ""
            previous_signature = ""
            for value in sequence[:max(0, calls - 1)]:
                item = as_record(value)
                if item["status"] == "ready":
                    if previous_pid == item["pid"] and previous_signature == item["signature"]:
                        stable_before_last += 1
                    else:
                        stable_before_last = 1
                    previous_pid = item["pid"]
                    previous_signature = item["signature"]
                elif item["status"] in (active, conflict, pending, inbound, dispatch_disabled, dispatch_frozen, unreported_dispatch):
                    stable_before_last = 0
                    previous_pid = ""
                    previous_signature = ""
            last = as_record(sequence[min(max(calls - 1, 0), len(sequence) - 1)])
            stable_after = stable_before_last
            if last["status"] == "ready":
                if previous_pid == last["pid"] and previous_signature == last["signature"]:
                    stable_after += 1
                else:
                    stable_after = 1
            elif last["status"] in (active, conflict, pending, inbound, dispatch_disabled, dispatch_frozen, unreported_dispatch):
                stable_after = 0
            touch_state = (
                "active" if last["status"] == active else
                "conflict" if last["status"] == conflict else
                "unreported" if last["status"] in (pending, inbound) else
                "not-applicable"
            )
            return (
                "case=" + case_name
                + "; normalizedTouchState=" + touch_state
                + "; status=" + repr(last["status"])
                + "; signature=" + repr(last["signature"])
                + "; stable_count_before_last=" + str(stable_before_last)
                + "; stable_count_after_expected=" + str(stable_after)
                + "; reserve_remaining_ms=" + str(max(0, round((4.5 - elapsed) * 1000)))
                + "; calls=" + str(calls)
                + "; branch=wait_for_launcher_observation_readiness/non-ready-else"
                + "; error=" + repr(error)
            )

        touch_sequence = [active, active, ready_a, ready_a]
        record, calls, elapsed, error = execute_case(touch_sequence)
        if error is not None or record is None or calls != 4:
            raise AssertionError(
                "transient Launcher touch state must continue polling until two stable ready samples; "
                + case_evidence("active-active-ready-ready", touch_sequence, calls, elapsed, error)
            )

        after_ready_sequence = [ready_a, active, ready_a, ready_a]
        record, calls, elapsed, error = execute_case(after_ready_sequence)
        if error is not None or record is None or calls != 4:
            raise AssertionError(
                "transient input after one ready sample must reset stability and reacquire two consecutive samples; "
                + case_evidence("ready-active-ready-ready", after_ready_sequence, calls, elapsed, error)
            )

        for transient_status, case_name, description in (
            (pending, "ready-pending-ready-ready", "pending-event queue"),
            (inbound, "ready-inbound-queue-ready-ready", "inbound event queue"),
            (conflict, "ready-active-idle-conflict-ready-ready", "conflicting touch-state"),
            (dispatch_disabled, "ready-dispatch-disabled-ready-ready", "explicitly disabled input dispatcher"),
            (dispatch_frozen, "ready-dispatch-frozen-ready-ready", "explicitly frozen input dispatcher"),
            (unreported_dispatch, "ready-dispatch-unreported-ready-ready", "unreported dispatcher state (non-observation)"),
        ):
            sequence = [ready_a, transient_status, ready_a, ready_a]
            record, calls, elapsed, error = execute_case(sequence)
            if error is not None or record is None or calls != 4:
                raise AssertionError(
                    "transient " + description + " after a ready sample must reset stability and reacquire two samples; "
                    + case_evidence(case_name, sequence, calls, elapsed, error)
                )

        persistent_sequence = [active]
        record, calls, elapsed, error = execute_case(persistent_sequence)
        if (
            record is not None or error is None
            or not any(
                marker in error for marker in (
                    "launcher readiness could not reserve a complete",
                    "insufficient remaining budget for the next complete",
                )
            )
            or calls < 3 or elapsed >= 4.5
        ):
            raise AssertionError(
                "persistent active touch must fail only when the existing reserve can no longer fit two complete probes; "
                + case_evidence("persistent-active-until-reserve-exhausted", persistent_sequence, calls, elapsed, error)
            )

        # Live #1559 shape: first probe unreported with deadline/samples
        # remaining must poll (non-observation), then reacquire two stable
        # ready samples within the unchanged reserve.
        unreported_sequence = [unreported_dispatch, ready_a, ready_a]
        record, calls, elapsed, error = execute_case(unreported_sequence)
        if error is not None or record is None or calls != 3:
            raise AssertionError(
                "unreported dispatcher state with reserve remaining must poll until two stable ready samples; "
                + case_evidence("unreported-then-ready-ready", unreported_sequence, calls, elapsed, error)
            )
        persistent_unreported = [unreported_dispatch]
        record, calls, elapsed, error = execute_case(persistent_unreported)
        if (
            record is not None or error is None or calls < 3 or elapsed >= 4.5
            or not any(
                marker in error for marker in (
                    "launcher readiness could not reserve a complete",
                    "insufficient remaining budget for the next complete",
                )
            )
        ):
            raise AssertionError(
                "persistent unreported dispatcher state must fail closed only when the reserve cannot fit two complete probes; "
                + case_evidence("persistent-unreported-until-reserve-exhausted", persistent_unreported, calls, elapsed, error)
            )

        invalid_after_stable_sequence = [
            ready_a,
            {"status": "launcher-window-not-focused-or-dialog-present", "pid": "1219",
             "signature": "signature-A"},
            ready_a,
        ]
        record, calls, elapsed, error = execute_case(invalid_after_stable_sequence)
        expected_invalid_branch = (
            "Launcher readiness became invalid after the first stable sample"
        )
        if (
            record is not None or calls != 2 or error is None
            or expected_invalid_branch not in error
        ):
            raise AssertionError(
                "invalid-after-stable mutation did not preserve dedicated stable-count guard; case="
                + "ready-then-foreign-window-focus"
                + "; normalizedTouchState=not-applicable"
                + "; status=launcher-window-not-focused-or-dialog-present"
                + "; signature=signature-A"
                + "; stable_count_before_invalid=1"
                + "; reserve_remaining_ms=" + str(max(0, round((4.5 - elapsed) * 1000)))
                + "; calls=" + str(calls)
                + "; branch=wait_for_launcher_observation_readiness/non-ready-else/if-stable-count-positive"
                + "; expectedException=" + repr(expected_invalid_branch)
                + "; actualException=" + repr(error)
            )

        pid_sequence = [ready_a, ready_other_pid]
        record, calls, elapsed, error = execute_case(pid_sequence)
        if error is None or "Launcher PID changed between consecutive stable samples" not in error:
            raise AssertionError(
                "Launcher PID changes between stable samples must remain immediately fail-closed; "
                + case_evidence("pid-changed-between-stable-samples", pid_sequence, calls, elapsed, error)
            )
        owner_sequence = [ready_a, ready_b]
        record, calls, elapsed, error = execute_case(owner_sequence)
        if error is None or "owner/focus/input signature changed between" not in error:
            raise AssertionError(
                "Launcher owner/focus/input changes between stable samples must remain immediately fail-closed; "
                + case_evidence("owner-focus-signature-changed-between-samples", owner_sequence, calls, elapsed, error)
            )

    def readiness_behavior_contract(policy_source):
        namespace = {"__name__": "nqv_launcher_readiness_mutation_fixture"}
        exec(compile(policy_source, "<launcher-readiness-policy>", "exec"), namespace, namespace)
        package = namespace["LAUNCHER_PACKAGE"]
        readiness = namespace["launcher_observation_readiness"]
        activity = (
            "topResumedActivity=ActivityRecord{654 u0 "
            + package + "/.NexusLauncherActivity t7}"
        )
        focus = (
            "mCurrentFocus=Window{aa u0 " + package + "/.NexusLauncherActivity}\n"
            "mFocusedApp=ActivityRecord{654 u0 " + package + "/.NexusLauncherActivity t7}"
        )
        input_state = (
            "DispatchEnabled: 1\nDispatchFrozen: 0\nFocusedWindows:\n"
            "  displayId=0, name='aa " + package + "/.NexusLauncherActivity'\n"
            "TouchStatesByDisplay:\n  0: <no touched windows>"
        )
        common = {
            "launcher_package": package,
            "adb_state": "device",
            "launcher_pid": "4730",
            "activity_dump": activity,
            "input_dump": input_state,
            "uiautomator_probe_returncode": 0,
            "uiautomator_probe_output": "/system/bin/uiautomator",
        }

        def assert_case(
            case_name, expected_status, actual, input_text, *,
            require_signature=False, reason=""
        ):
            touch_status, touch_payload = namespace["_launcher_touch_state_evidence"](
                input_text
            )
            evidence = (
                "case=" + case_name
                + "; normalizedTouchState=" + touch_status + ":" + repr(touch_payload)
                + "; status=" + repr(actual[0])
                + "; signature=" + repr(actual[1])
                + "; stable_count=n/a; reserve_remaining_ms=n/a"
                + "; rawInput=" + repr(input_text[-1000:])
            )
            if actual[0] != expected_status or (require_signature and not actual[1]):
                raise AssertionError(
                    reason + "; " + evidence
                    + "; expectedStatus=" + repr(expected_status)
                )
            return actual
        valid_result = assert_case(
            "valid-multiline-idle-touch-state", "ready",
            readiness(**common, window_dump=focus), input_state,
            require_signature=True,
            reason="valid Launcher process/focus/input sample must remain ready and have a non-empty signature",
        )

        for case_name, api_input, expected_status in (
            (
                "dispatch-disabled-explicit",
                input_state.replace("DispatchEnabled: 1", "DispatchEnabled: 0"),
                "input-dispatch-disabled",
            ),
            (
                "dispatch-frozen-explicit",
                input_state.replace("DispatchFrozen: 0", "DispatchFrozen: 1"),
                "input-dispatch-frozen",
            ),
            (
                "dispatch-enabled-field-missing",
                input_state.replace("DispatchEnabled: 1\n", ""),
                "input-dispatch-state-unreported",
            ),
            (
                "dispatch-frozen-field-unrecognized",
                input_state.replace("DispatchFrozen: 0", "DispatchFrozen: maybe"),
                "input-dispatch-state-unreported",
            ),
            (
                "dispatch-enabled-duplicate-conflicting",
                input_state.replace(
                    "DispatchEnabled: 1",
                    "DispatchEnabled: 1\nDispatchEnabled: 0",
                ),
                "input-dispatch-state-unreported",
            ),
            (
                "dispatch-frozen-duplicate-conflicting",
                input_state.replace(
                    "DispatchFrozen: 0",
                    "DispatchFrozen: 0\nDispatchFrozen: 1",
                ),
                "input-dispatch-state-unreported",
            ),
            (
                "dispatch-disabled-duplicate-unanimous",
                input_state.replace(
                    "DispatchEnabled: 1",
                    "DispatchEnabled: 0\nDispatchEnabled: false",
                ),
                "input-dispatch-disabled",
            ),
            (
                "dispatch-frozen-duplicate-unanimous",
                input_state.replace(
                    "DispatchFrozen: 0",
                    "DispatchFrozen: 1\nDispatchFrozen: true",
                ),
                "input-dispatch-frozen",
            ),
        ):
            assert_case(
                case_name, expected_status,
                readiness(**{**common, "input_dump": api_input}, window_dump=focus),
                api_input,
                reason="only exact, unanimous dispatcher boolean fields may establish readiness or a transient state; conflicting duplicates fail closed",
            )
        # Live #1559 exact evidence: enabled true/true, frozen false/false.
        live_1559_input = input_state.replace(
            "DispatchEnabled: 1\nDispatchFrozen: 0",
            "DispatchEnabled: true\nDispatchEnabled: true\n"
            "DispatchFrozen: false\nDispatchFrozen: false",
        )
        assert_case(
            "live-1559-duplicate-unanimous-dispatch", "ready",
            readiness(**{**common, "input_dump": live_1559_input}, window_dump=focus),
            live_1559_input, require_signature=True,
            reason="unanimous duplicate dispatcher fields are explicit enabled/unfrozen evidence",
        )

        modern_idle_input = input_state.replace(
            "TouchStatesByDisplay:\n  0: <no touched windows>",
            "TouchStatesByDisplay: <no displays touched>",
        )
        legacy_idle_input = input_state.replace(
            "TouchStatesByDisplay:\n  0: <no touched windows>",
            "TouchStates: <no displays touched>",
        )
        for case_name, api_input in (
            ("modern-touchstates-by-display-idle", modern_idle_input),
            ("legacy-touchstates-idle", legacy_idle_input),
        ):
            api_result = assert_case(
                case_name, "ready",
                readiness(**{**common, "input_dump": api_input}, window_dump=focus),
                api_input, require_signature=True,
                reason="explicit Android TouchStates no-displays marker must be recognized as idle",
            )
            if "TouchStateStatus=idle" not in api_result[1]:
                raise AssertionError(
                    "case=" + case_name + "; explicit idle marker missing from signature; "
                    + "normalizedTouchState=" + repr(namespace["_launcher_touch_state_evidence"](api_input))
                    + "; status=" + repr(api_result[0]) + "; signature=" + repr(api_result[1])
                    + "; stable_count=n/a; reserve_remaining_ms=n/a"
                )

        unreported_input = input_state.replace(
            "TouchStatesByDisplay:\n  0: <no touched windows>", ""
        )
        unreported_result = assert_case(
            "touch-state-unreported-with-focus-proof", "ready",
            readiness(**{**common, "input_dump": unreported_input}, window_dump=focus),
            unreported_input, require_signature=True,
            reason="unreported Android touch-state format must use consistent independent focus/input evidence and retain a signature",
        )
        if "TouchStateStatus=unreported" not in unreported_result[1]:
            raise AssertionError(
                "case=touch-state-unreported-with-focus-proof; missing unreported signature marker; "
                + "normalizedTouchState=" + repr(namespace["_launcher_touch_state_evidence"](unreported_input))
                + "; status=" + repr(unreported_result[0]) + "; signature=" + repr(unreported_result[1])
                + "; stable_count=n/a; reserve_remaining_ms=n/a"
            )

        active_input = input_state.replace(
            "TouchStatesByDisplay:\n  0: <no touched windows>",
            "TouchStatesByDisplay:\n  0 : TouchState: down=true, split=false, deviceId=1, source=0x1002\n"
            "    Windows:\n      0: name='aa " + package + "/.NexusLauncherActivity', pointerIds=0x1",
        )
        assert_case(
            "multiline-touchstates-by-display-active", "input-touch-state-active",
            readiness(**{**common, "input_dump": active_input}, window_dump=focus),
            active_input,
            reason="a live per-display pointer/touch window must block Launcher readiness",
        )

        contradictory_input = active_input + "\nTouchStates: <no displays touched>"
        assert_case(
            "active-then-idle-conflict", "input-touch-state-conflict",
            readiness(**{**common, "input_dump": contradictory_input}, window_dump=focus),
            contradictory_input,
            reason="conflicting active and empty touch reports must fail closed",
        )
        assert_case(
            "stale-uiautomator-worker", "uiautomator-worker-stale",
            readiness(**common, window_dump=focus, stale_uiautomator_pids=[881]),
            input_state,
            reason="stale UIAutomator PID must block launcher observation",
        )
        retry_decision = namespace["launcher_retry_recovery_decision"]
        if retry_decision(
            baseline_pid="4730",
            baseline_signature="fixture-owner-focus-input",
            status="ready",
            current_pid="4730",
            current_signature="fixture-owner-focus-input",
            stale_uiautomator_pids=[881],
        ) != "uiautomator-worker-still-running":
            raise AssertionError(
                "launcher recovery must not retry while a stale UIAutomator worker remains"
            )
        anr_focus = (
            "mCurrentFocus=Window{Application Not Responding: " + package + "}\n"
            + focus
        )
        assert_case(
            "launcher-anr", "launcher-anr",
            readiness(**common, window_dump=anr_focus), input_state,
            reason="Launcher ANR must remain a distinct fail-closed readiness state",
        )
        dialog_focus = (
            "mCurrentFocus=Window{bb u0 com.android.permissioncontroller/.GrantPermissionsActivity}\n"
            + "mFocusedApp=ActivityRecord{654 u0 " + package + "/.NexusLauncherActivity t7}"
        )
        assert_case(
            "foreign-permission-dialog-focus",
            "launcher-window-not-focused-or-dialog-present",
            readiness(**common, window_dump=dialog_focus), input_state,
            reason="foreign permission/dialog focus must block launcher observation",
        )

        pending_input = input_state.replace(
            "TouchStatesByDisplay:",
            "PendingEvent: MotionEvent{action=ACTION_MOVE}\nTouchStatesByDisplay:", 1
        )
        assert_case(
            "pending-event-nonempty", "input-pending-event",
            readiness(**{**common, "input_dump": pending_input}, window_dump=focus),
            pending_input,
            reason="non-empty InputDispatcher pending event must remain transient",
        )
        inbound_input = input_state.replace(
            "TouchStatesByDisplay:", "InboundQueue: 1\nTouchStatesByDisplay:", 1
        )
        assert_case(
            "inbound-queue-nonempty", "input-inbound-queue-not-empty",
            readiness(**{**common, "input_dump": inbound_input}, window_dump=focus),
            inbound_input,
            reason="non-empty InputDispatcher inbound queue must remain transient",
        )
        foreign_input_focus = input_state.replace(
            "name='aa " + package + "/.NexusLauncherActivity'",
            "name='bb com.android.systemui/.SystemUI'",
        )
        assert_case(
            "input-focus-owner-changed", "input-focus-not-owned-by-launcher",
            readiness(**{**common, "input_dump": foreign_input_focus}, window_dump=focus),
            foreign_input_focus,
            reason="Launcher must fail closed when InputDispatcher focus is not owned by Launcher",
        )

    wait_contract(wait_src)
    sample_contract(sample_src)
    signature_contract(readiness_src)
    package_contract(policy, probe_src)
    probe_budget_contract(probe_budget_src)
    budget_contract(policy, wait_src, snapshot_src, observe_src)
    readiness_behavior_contract(policy)
    launcher_wait_behavior_contract(wait_src, sample_src, probe_budget_src)

    mutations = []

    def track(label):
        mutations.append(label)

    expect_mutation_rejected(
        wait_src,
        lambda actual: mutate_local_assignment(actual, "stable_samples", "1"),
        wait_contract,
        "lower stable sample count",
        "pre-dump Launcher readiness must require exactly two stable samples",
    )
    track("stable_samples=2")
    expect_mutation_rejected(
        wait_src,
        lambda actual: mutate_if_test(
            actual, "stable_count >= stable_samples", "True"
        ),
        wait_contract,
        "remove two-sample return gate",
        "Launcher UIAutomator dump must wait for two consecutive stable samples",
    )
    track("two-sample-return-gate")
    for condition, label, reason in (
        ('stable_count > 0 and record["pid"] != previous_pid',
         "Launcher PID change fail-closed",
         "Launcher PID change between stable samples must fail closed"),
        ('stable_count > 0 and record["signature"] != previous_signature',
         "Launcher owner/focus/input change fail-closed",
         "Launcher owner/focus/input change between stable samples must fail closed"),
    ):
        expect_mutation_rejected(
            wait_src,
            lambda actual, test=condition: (
                mutate_raise_guard_if_test(actual, test, "False")
                if test == "stable_count > 0"
                else mutate_if_test(actual, test, "False")
            ),
            wait_contract, label, reason,
        )
        track(label)

    expect_mutation_rejected(
        wait_src,
        lambda actual: mutate_raise_guard_if_test(
            actual, "stable_count > 0", "False"
        ),
        lambda changed: launcher_wait_behavior_contract(
            changed, sample_src, probe_budget_src
        ),
        "Launcher invalid-after-stable fail-closed",
        "invalid-after-stable mutation did not preserve dedicated stable-count guard",
        branch_evidence="wait_for_launcher_observation_readiness -> non-ready else -> raise-bearing if stable_count > 0",
    )
    track("Launcher invalid-after-stable fail-closed")

    expect_mutation_rejected(
        probe_budget_src,
        lambda actual: mutate_local_assignment(actual, "per_probe_budget", "available"),
        probe_budget_contract,
        "remove Launcher fair sharing across required samples",
        "Launcher probe budget must share remaining time fairly across stable samples: (4.5, 2, 2.5, 2.075)",
    )
    track("launcher-probe-fair-share")
    expect_mutation_rejected(
        probe_budget_src,
        lambda actual: mutate_if_test(actual, "per_probe_budget < minimum_probe_seconds", "False"),
        probe_budget_contract,
        "remove minimum complete Launcher probe floor",
        "Launcher probe budget must withhold undersized calls before spawning ADB",
    )
    track("launcher-probe-minimum")

    def mutate_wait_transient_active(source):
        tree = ast.parse(source)
        matches = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.Constant)
            and node.value == "input-touch-state-active"
        ]
        if len(matches) != 1:
            raise AssertionError("Launcher active-touch polling mutation must identify one retryable status")
        return replace_ast_node(source, matches[0], '"input-touch-state-terminal"')

    expect_mutation_rejected(
        wait_src,
        mutate_wait_transient_active,
        lambda changed: launcher_wait_behavior_contract(changed, sample_src, probe_budget_src),
        "remove transient Launcher active-touch polling",
        "transient Launcher touch state must continue polling until two stable ready samples",
    )
    track("touch-active-polling")

    def mutate_wait_transient_stable_reset(source):
        tree = ast.parse(source)
        expected_test = ast.parse(
            'record["status"] in retryable_transient_statuses', mode="eval"
        ).body
        branches = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.If)
            and ast.dump(node.test, include_attributes=False)
            == ast.dump(expected_test, include_attributes=False)
        ]
        if len(branches) != 1:
            raise AssertionError(
                "Launcher transient-reset mutation expected one live transient branch, found "
                + str(len(branches))
            )
        assignments = [
            node for statement in branches[0].body for node in ast.walk(statement)
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "stable_count"
                    for target in node.targets)
            and isinstance(node.value, ast.Constant) and node.value.value == 0
        ]
        if len(assignments) != 1:
            raise AssertionError(
                "Launcher transient-reset mutation expected one stable_count=0 assignment "
                + "inside the retryable transient branch, found " + str(len(assignments))
            )
        return replace_ast_node(source, assignments[0].value, "stable_count")

    expect_mutation_rejected(
        wait_src,
        mutate_wait_transient_stable_reset,
        lambda changed: launcher_wait_behavior_contract(changed, sample_src, probe_budget_src),
        "remove transient-after-ready stability reset",
        "transient input after one ready sample must reset stability and reacquire two consecutive samples",
        branch_evidence="transient-input branch; selected Assign(stable_count=0); mutant becomes stable_count=stable_count",
    )
    track("transient-after-ready-reset")

    def mutate_wait_transient_conflict(source):
        tree = ast.parse(source)
        matches = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.Constant)
            and node.value == "input-touch-state-conflict"
        ]
        if len(matches) != 1:
            raise AssertionError("Launcher conflicting-touch polling mutation must identify one retryable status")
        return replace_ast_node(source, matches[0], '"input-touch-state-terminal"')

    expect_mutation_rejected(
        wait_src,
        mutate_wait_transient_conflict,
        lambda changed: launcher_wait_behavior_contract(changed, sample_src, probe_budget_src),
        "remove transient Launcher conflicting touch-state polling",
        "transient conflicting touch-state after a ready sample must reset stability and reacquire two samples",
    )
    track("touch-conflict-polling")

    def mutate_wait_transient_unreported(source):
        tree = ast.parse(source)
        matches = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.Constant)
            and node.value == "input-dispatch-state-unreported"
        ]
        if len(matches) != 1:
            raise AssertionError("Launcher unreported-dispatch polling mutation must identify one retryable status")
        return replace_ast_node(source, matches[0], '"input-dispatch-state-terminal"')

    expect_mutation_rejected(
        wait_src,
        mutate_wait_transient_unreported,
        lambda changed: launcher_wait_behavior_contract(changed, sample_src, probe_budget_src),
        "remove transient Launcher unreported-dispatch polling",
        "transient unreported dispatcher state (non-observation) after a ready sample must reset stability and reacquire two samples",
    )
    track("dispatch-unreported-polling")

    def mutate_dispatch_unanimity(source):
        tree = ast.parse(source)
        matches = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.If)
            and ast.dump(node.test, include_attributes=False)
            == ast.dump(ast.parse("len(set(parsed)) != 1", mode="eval").body, include_attributes=False)
        ]
        if len(matches) != 1:
            raise AssertionError("Launcher dispatch unanimity mutation expected one guard")
        return replace_ast_node(source, matches[0].test, "False")

    expect_mutation_rejected(
        policy,
        mutate_dispatch_unanimity,
        readiness_behavior_contract,
        "accept conflicting duplicate dispatcher fields",
        "only exact, unanimous dispatcher boolean fields may establish readiness or a transient state; conflicting duplicates fail closed",
    )
    track("dispatch-duplicate-unanimity")

    def mutate_shell_literal(source, contains, replacement):
        tree = ast.parse(source)
        matches = [node for node in ast.walk(tree) if isinstance(node, ast.Constant)
                   and isinstance(node.value, str) and contains in node.value]
        if len(matches) != 1:
            raise AssertionError("Launcher shell-command mutation expected one string literal containing "
                                 + contains + ", found " + str(len(matches)))
        return replace_ast_node(source, matches[0], repr(replacement))

    def mutate_shell_literal_fragment(source, contains, old_fragment, new_fragment):
        tree = ast.parse(source)
        matches = [node for node in ast.walk(tree) if isinstance(node, ast.Constant)
                   and isinstance(node.value, str) and contains in node.value]
        if len(matches) != 1 or matches[0].value.count(old_fragment) != 1:
            raise AssertionError("Launcher shell-output mutation expected one unique fragment " + old_fragment)
        replacement = matches[0].value.replace(old_fragment, new_fragment, 1)
        return replace_ast_node(source, matches[0], repr(replacement))

    expect_mutation_rejected(
        probe_src,
        lambda actual: mutate_shell_literal(
            actual, 'if [ -z "$pid_output" ] || [ "$pid_rc" -ne 0 ]; then',
            'if [ -z "$pid_output" ]; then',
        ),
        lambda changed: package_contract(policy, changed),
        "run expensive ActivityManager process dump unconditionally on PID failure",
        "Launcher ActivityManager processes dump must remain a fallback only when pidof is absent or unsuccessful",
    )
    track("activity-process-dump-fallback-only")
    expect_mutation_rejected(
        probe_src,
        lambda actual: mutate_if_test(actual, "not cached_uia_path", "True"),
        lambda changed: package_contract(policy, changed),
        "disable cached UIAutomator executable path",
        "Launcher UIAutomator executable path must be resolved once and cached across stable samples",
    )
    track("uia-path-cache")
    expect_mutation_rejected(
        probe_src,
        lambda actual: mutate_shell_literal(actual, "ps_fields=$(printf", "ps_fields=$ps_output;"),
        lambda changed: package_contract(policy, changed),
        "remove Launcher and UIAutomator process filtering",
        "Launcher ps evidence must be filtered to Launcher and UIAutomator processes",
    )
    track("ps-process-filter")
    expect_mutation_rejected(
        probe_src,
        lambda actual: mutate_shell_literal_fragment(
            actual, "__NQV_PS_BEGIN__", '"$ps_fields"', '"$ps_output"'
        ),
        lambda changed: package_contract(policy, changed),
        "emit raw ps -A output instead of the filtered process table",
        "Launcher ps probe must emit only the filtered Launcher/UIAutomator process table, not raw ps -A output",
    )
    track("ps-process-filter-output")

    expect_mutation_rejected(
        sample_src,
        lambda actual: mutate_if_test(actual, "current_pid != previous_pid", "False"),
        sample_contract,
        "remove PID-change reset",
        "sample count must reset on missing readiness, PID changes, or owner/focus/input signature changes",
    )
    track("PID-change-reset")
    expect_mutation_rejected(
        sample_src,
        lambda actual: mutate_if_test(
            actual, "current_signature != previous_signature", "False"
        ),
        sample_contract,
        "remove owner/focus/input-signature reset",
        "sample count must reset on missing readiness, PID changes, or owner/focus/input signature changes",
    )
    track("owner-focus-input-reset")

    def pidof_template(source):
        tree = ast.parse(source)
        command_lists = assigned_values(tree, "probe_script_lines")
        if len(command_lists) != 1 or not isinstance(command_lists[0], ast.List):
            raise AssertionError("Launcher readiness must assemble one inspectable staged command list")
        found = [
            node for node in command_lists[0].elts
            if isinstance(node, ast.JoinedStr)
            and any(
                isinstance(part, ast.Constant)
                and isinstance(part.value, str)
                and "pidof -s " in part.value
                for part in node.values
            )
        ]
        if len(found) != 1:
            raise AssertionError("Launcher PIDOF mutation must identify exactly one live staged f-string")
        return found[0]

    expect_mutation_rejected(
        probe_src,
        lambda actual: replace_ast_node(actual, pidof_template(actual), 'f"true"'),
        lambda changed: package_contract(policy, changed),
        "remove PIDOF evidence",
        "Launcher probe must execute pidof -s using the shared LAUNCHER_PACKAGE variable",
    )
    track("pidof-evidence")
    expect_mutation_rejected(
        probe_src,
        lambda actual: replace_ast_node(
            actual,
            next(
                formatted.value
                for formatted in ast.walk(pidof_template(actual))
                if isinstance(formatted, ast.FormattedValue)
                and isinstance(formatted.value, ast.Name)
                and formatted.value.id == "LAUNCHER_PACKAGE"
            ),
            "WRONG_LAUNCHER_PACKAGE",
        ),
        lambda changed: package_contract(policy, changed),
        "change PIDOF package binding",
        "Launcher probe must execute pidof -s using the shared LAUNCHER_PACKAGE variable",
    )
    track("pidof-package-binding")
    expect_mutation_rejected(
        policy,
        lambda actual: mutate_module_value(
            actual, "LAUNCHER_PACKAGE", "com.android.launcher3"
        ),
        lambda changed: package_contract(changed, probe_src),
        "change shared Launcher package",
        "LAUNCHER_PACKAGE must identify the configured NexusLauncher package",
    )
    track("shared-package-value")

    def get_state_argument(source):
        tree = ast.parse(source)
        calls = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "_adb_raw"
            and node.args
            and isinstance(node.args[0], ast.List)
            and len(node.args[0].elts) == 1
            and isinstance(node.args[0].elts[0], ast.Constant)
            and node.args[0].elts[0].value == "get-state"
        ]
        if len(calls) != 2:
            raise AssertionError("Launcher get-state mutation must identify both bounded diagnostic calls")
        return calls[0].args[0].elts[0]

    expect_mutation_rejected(
        probe_src,
        lambda actual: replace_ast_node(
            actual, get_state_argument(actual), '"get-state-bypassed"'
        ),
        lambda changed: package_contract(policy, changed),
        "remove ADB get-state transport verification",
        "Launcher ADB get-state calls must be confined to the composite-timeout and explicit-transport-error branches, with deadline-clamped diagnostic budgets only",
    )
    track("get-state")

    expect_mutation_rejected(
        wait_src,
        lambda actual: mutate_local_assignment(
            actual, "deadline", "time.monotonic() + 4.6"
        ),
        lambda changed: budget_contract(policy, changed, snapshot_src, observe_src),
        "widen launcher readiness reserve",
        "Launcher stable sampling must retain the existing 4.5s reserve",
    )
    track("readiness-reserve-4.5s")
    expect_mutation_rejected(
        policy,
        lambda actual: mutate_module_value(
            actual, "LAUNCHER_OBSERVATION_TIMEOUT_SECONDS", 12.5
        ),
        lambda changed: budget_contract(changed, wait_src, snapshot_src, observe_src),
        "widen launcher observation window",
        "Launcher timing contract changed: LAUNCHER_OBSERVATION_TIMEOUT_SECONDS must remain 12.0",
    )
    track("total-timeout-12s")
    expect_mutation_rejected(
        policy,
        lambda actual: mutate_module_value(
            actual, "LAUNCHER_COMMAND_TIMEOUT_SECONDS", 4.5
        ),
        lambda changed: budget_contract(changed, wait_src, snapshot_src, observe_src),
        "widen per-dump timeout cap",
        "Launcher timing contract changed: LAUNCHER_COMMAND_TIMEOUT_SECONDS must remain 4.0",
    )
    track("per-dump-cap-4s")
    expect_mutation_rejected(
        observe_src,
        lambda actual: mutate_observe_keyword(actual, "command_timeout", "4.5"),
        lambda changed: budget_contract(policy, wait_src, snapshot_src, changed),
        "widen launcher call-site per-dump timeout cap",
        "Launcher external hierarchy call must use the shared 4s command cap",
    )
    track("callsite-per-dump-cap-4s")
    expect_mutation_rejected(
        observe_src,
        lambda actual: mutate_observe_keyword(actual, "attempts", "3"),
        lambda changed: budget_contract(policy, wait_src, snapshot_src, changed),
        "widen launcher call-site dump count",
        "Launcher observation call-site must use the shared two-dump limit",
    )
    track("callsite-two-dump-limit")
    expect_mutation_rejected(
        policy,
        lambda actual: mutate_module_value(
            actual, "LAUNCHER_OBSERVATION_ATTEMPTS", 3
        ),
        lambda changed: budget_contract(changed, wait_src, snapshot_src, observe_src),
        "widen launcher dump attempt count",
        "Launcher timing contract changed: LAUNCHER_OBSERVATION_ATTEMPTS must remain 2",
    )
    track("two-dump-limit")

    def launcher_readiness_function(tree):
        functions = [
            node for node in tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name == "launcher_observation_readiness"
        ]
        if len(functions) != 1:
            raise AssertionError(
                "Launcher readiness mutation must identify exactly one live readiness function"
            )
        return functions[0]

    def stale_worker_if(source):
        tree = ast.parse(source)
        readiness_function = launcher_readiness_function(tree)
        matches = []
        for node in ast.walk(readiness_function):
            if not (
                isinstance(node, ast.If)
                and isinstance(node.test, ast.Name)
                and node.test.id == "stale_uiautomator_pids"
            ):
                continue
            status_returns = [
                child for statement in node.body for child in ast.walk(statement)
                if isinstance(child, ast.Return)
                and isinstance(child.value, ast.Tuple)
                and child.value.elts
                and isinstance(child.value.elts[0], ast.Constant)
                and child.value.elts[0].value == "uiautomator-worker-stale"
            ]
            if len(status_returns) == 1:
                matches.append(node)
        if len(matches) != 1:
            raise AssertionError(
                "live Launcher readiness function must expose exactly one stale UiAutomator PID fail-closed branch"
            )
        return matches[0].test

    def anr_if_test(source):
        tree = ast.parse(source)
        readiness_function = launcher_readiness_function(tree)
        matches = [
            node for node in ast.walk(readiness_function)
            if isinstance(node, ast.If)
            and any(
                isinstance(child, ast.Constant)
                and isinstance(child.value, str)
                and child.value == "application not responding"
                for child in ast.walk(node.test)
            )
        ]
        if len(matches) != 1:
            raise AssertionError(
                "ANR mutation must identify one live Launcher Application-Not-Responding branch"
            )
        return matches[0].test

    def dialog_focus_test(source):
        tree = ast.parse(source)
        readiness_function = launcher_readiness_function(tree)
        matches = [
            node for node in ast.walk(readiness_function)
            if isinstance(node, ast.If)
            and any(
                isinstance(child, ast.Call)
                and isinstance(child.func, ast.Name)
                and child.func.id == "len"
                and any(
                    isinstance(arg, ast.Name) and arg.id == "current_focus"
                    for arg in child.args
                )
                for child in ast.walk(node.test)
            )
            and any(
                isinstance(child, ast.Name) and child.id == "focused_app"
                for child in ast.walk(node.test)
            )
        ]
        if len(matches) != 1:
            raise AssertionError(
                "dialog focus mutation must identify one live Launcher current-window/focused-app guard"
            )
        return matches[0].test

    expect_mutation_rejected(
        policy,
        lambda actual: replace_ast_node(
            actual, stale_worker_if(actual), "False"
        ),
        readiness_behavior_contract,
        "remove stale UIAutomator worker rejection",
        "stale UIAutomator PID must block launcher observation",
    )
    track("stale-uiautomator")
    expect_mutation_rejected(
        policy,
        lambda actual: replace_ast_node(actual, anr_if_test(actual), "False"),
        readiness_behavior_contract,
        "remove Launcher ANR classification",
        "Launcher ANR must remain a distinct fail-closed readiness state",
    )
    track("ANR-dialog-detection")
    expect_mutation_rejected(
        policy,
        lambda actual: replace_ast_node(actual, dialog_focus_test(actual), "False"),
        readiness_behavior_contract,
        "remove foreign dialog/window focus rejection",
        "foreign permission/dialog focus must block launcher observation",
    )
    track("foreign-dialog-focus")

    expect_mutation_rejected(
        policy,
        lambda actual: mutate_if_test(actual, 'touch_state_status == "active"', "False"),
        readiness_behavior_contract,
        "remove active Launcher touch-state rejection",
        "a live per-display pointer/touch window must block Launcher readiness",
    )
    track("touch-active-rejected")

    expected_mutations = {
        "stable_samples=2", "two-sample-return-gate",
        "Launcher PID change fail-closed",
        "Launcher owner/focus/input change fail-closed",
        "Launcher invalid-after-stable fail-closed",
        "launcher-probe-fair-share", "launcher-probe-minimum",
        "activity-process-dump-fallback-only", "uia-path-cache", "ps-process-filter",
        "ps-process-filter-output",
        "PID-change-reset", "owner-focus-input-reset",
        "pidof-evidence", "pidof-package-binding", "shared-package-value",
        "get-state", "readiness-reserve-4.5s", "total-timeout-12s",
        "per-dump-cap-4s", "callsite-per-dump-cap-4s", "callsite-two-dump-limit",
        "two-dump-limit", "stale-uiautomator", "ANR-dialog-detection",
        "foreign-dialog-focus", "touch-active-rejected", "touch-active-polling",
        "transient-after-ready-reset", "touch-conflict-polling",
        "dispatch-unreported-polling", "dispatch-duplicate-unanimity",
    }
    if set(mutations) != expected_mutations or len(mutations) != len(expected_mutations):
        raise AssertionError("Launcher AST mutation coverage incomplete: " + repr(mutations))
    print(
        "PASS: Launcher live-source AST/behavior mutations="
        + str(len(mutations)) + "/" + str(len(expected_mutations))
        + "; anchors resolve unique executable nodes; total timeout resolves aliases/Final/AnnAssign/arithmetic"
        + "; PIDOF/package; timeout-only ADB transport diagnosis; two stable samples; fair per-probe budget; "
        + "1.25s floor; 4.5s readiness reserve; 12s operation; conditional ActivityManager fallback; "
        + "cached UIA path; filtered ps; PID/owner/focus/input changes fail-closed; stale UIAutomator; ANR/dialog fail-closed",
        flush=True,
    )

def run_fixtures() -> int:
    run_menu_scroll_policy_fixtures()
    reason_keys = validate_menu_scroll_contract_reasons()
    if not {"safe_viewport_inset", "directional_edge_proof", "tap_measured_viewport_route"}.issubset(reason_keys):
        raise AssertionError("menu-scroll recovery preflight is missing a dedicated safe/edge/tap reason")
    if "positive safe inset" not in menu_scroll_contract_reason("safe_viewport_inset"):
        raise AssertionError("menu-scroll recovery preflight lost the safe-inset-specific reason")
    print("[fixtures][menu-scroll-policy] PASS measured viewport; unchanged signatures; both directions; stale/duplicate/dock/safe rejection", flush=True)
    assert ui_attempt_timeout(90.0, 10, 14.0) == 9.0
    # With 10 nominal attempts but only one complete minimum-size attempt left,
    # allocate the real attempt; never divide it into 10 unstartable fragments.
    assert ui_attempt_timeout(2.089, 10, 14.0) == 2.089
    assert ui_attempt_timeout(0.223, 10, 14.0) is None
    assert ui_attempt_timeout(0.036, 10, 14.0) is None
    assert ui_attempt_timeout(2.4, 10, 14.0) == 2.4
    assert ui_attempt_timeout(3.0, 1, 14.0) == 3.0
    assert ui_attempt_timeout(0.0, 1, 14.0) is None

    # #1601 live timeline: one partial unknown sample, needed=2,
    # verified owner. Attempt slice at the 4.60s proof reserve cuts a
    # transport non-observation leaving 2.45s; recovery must dispatch
    # there (floor 2.45), not terminally demand 4.60/5.05s. Boundary
    # sweep just above/at/below each floor; needed=1 is the final
    # dispatch floor with no cooldown double-charge; cold keeps 5.50s.
    assert abs(menu_closed_proof_reserve_seconds(2, True) - 4.60) < 0.001
    assert abs(menu_closed_recovery_floor_seconds(2, True) - 2.45) < 0.001
    live1601_slice = menu_closed_nonobservation_slice_seconds(4.60, 2, True)
    assert live1601_slice is not None
    assert abs((4.60 - live1601_slice) - menu_closed_recovery_floor_seconds(2, True)) < 0.001
    for remaining, eligible in ((2.451, True), (2.45, True), (2.449, False)):
        assert (remaining >= menu_closed_recovery_floor_seconds(2, True)) is eligible
    assert abs(menu_closed_recovery_floor_seconds(1, True) - 2.20) < 0.001
    for remaining, eligible in ((2.201, True), (2.20, True), (2.199, False)):
        assert (remaining >= menu_closed_recovery_floor_seconds(1, True)) is eligible
    assert abs(menu_closed_recovery_floor_seconds(2, False) - 5.50) < 0.001
    assert abs(menu_closed_recovery_floor_seconds(1, False) - 5.50) < 0.001
    assert menu_closed_recovery_floor_seconds(0, True) == 0.0
    for invalid_floor in ((3, True), (-1, True), (2.0, True), (2, 1)):
        try:
            menu_closed_recovery_floor_seconds(*invalid_floor)
        except (TypeError, ValueError):
            pass
        else:
            raise AssertionError(f"invalid recovery floor accepted: {invalid_floor!r}")
    print("[fixtures][menu-recovery-floor] PASS live1601 boundary 2.45 recovery; needed1 2.20; cold 5.50; below-floor fail-closed", flush=True)

    # #1602 live shape: expected-open (theme/tab-grid scroll) reported
    # zero proof samples, so the first attempt was uncapped and the
    # recovery gate demanded the full warm reserve before the caller
    # deadline. One decisive open sample must reserve/fund recovery
    # exactly like needed=1; closed/either-state keeps needed=2 until
    # the closed streak lands. Sweep every state cell and the slice
    # boundary above/at/below the preserved reserve.
    assert menu_observation_proof_samples_needed("open", "unknown") == 1
    assert menu_observation_proof_samples_needed("open", "closed", 2) == 1
    assert menu_observation_proof_samples_needed("open", "open") == 0
    assert menu_observation_proof_samples_needed("closed", "unknown") == 2
    assert menu_observation_proof_samples_needed(None, "open") == 2
    assert menu_observation_proof_samples_needed("closed", "closed", 1) == 1
    assert menu_observation_proof_samples_needed("closed", "closed", 2) == 0
    live1602_needed = menu_observation_proof_samples_needed("open", "unknown")
    assert abs(menu_closed_proof_reserve_seconds(live1602_needed, True) - 2.20) < 0.001
    assert abs(menu_closed_recovery_floor_seconds(live1602_needed, True) - 2.20) < 0.001
    live1602_slice = menu_closed_nonobservation_slice_seconds(
        8.0, live1602_needed, True,
    )
    assert live1602_slice is not None
    assert abs(live1602_slice - 5.30) < 0.001
    assert 8.0 - live1602_slice >= menu_closed_recovery_floor_seconds(
        live1602_needed, True,
    )
    cold1602_slice = menu_closed_nonobservation_slice_seconds(
        8.0, live1602_needed, False,
    )
    assert cold1602_slice is not None
    assert abs(cold1602_slice - 2.00) < 0.001
    assert 8.0 - cold1602_slice >= menu_closed_recovery_floor_seconds(
        live1602_needed, False,
    )
    for invalid_proof in (
        ("sideways", "unknown", 0), ("open", "sideways", 0),
        ("open", "unknown", -1), ("open", "unknown", 3),
        ("open", "unknown", 1.0),
    ):
        try:
            menu_observation_proof_samples_needed(*invalid_proof)
        except (TypeError, ValueError):
            pass
        else:
            raise AssertionError(f"invalid proof state accepted: {invalid_proof!r}")
    print("[fixtures][menu-open-proof] PASS live1602 expected-open needed1 reserve2.20 slice5.30 cold5.50; invalid fail-closed", flush=True)

    # #1600 live timeline: a 35-attempt caller poll inside a 390.2s phase
    # whose heartbeat stayed fresh (age 0). Unbounded, each ui_tree() could
    # spend 90s (35 x 90 = 3150s); caller slicing caps every attempt at its
    # fair share so the whole poll fits the phase it was granted.
    live1600_slice = caller_bounded_observation_seconds(390.2, 35)
    assert live1600_slice is not None
    assert abs(live1600_slice - 390.2 / 35) < 0.001
    assert live1600_slice * 35 <= 390.2 + 0.001
    # Boundary sweep around one complete snapshot attempt (3.25s floor):
    # just above funds one attempt, at funds exactly one, below fails closed.
    assert caller_bounded_observation_seconds(3.251, 35) == 3.251
    assert caller_bounded_observation_seconds(3.25, 35) == 3.25
    assert caller_bounded_observation_seconds(3.249, 35) is None
    assert caller_bounded_observation_seconds(0.0, 35) is None
    # A single remaining attempt may use the whole caller window, never more.
    assert caller_bounded_observation_seconds(390.2, 1) == 90.0
    assert caller_bounded_observation_seconds(45.0, 1) == 45.0
    for invalid_poll in ((390.2, 0), (390.2, -1), (390.2, 35.0), (float("nan"), 35)):
        try:
            caller_bounded_observation_seconds(*invalid_poll)
        except (TypeError, ValueError):
            pass
        else:
            raise AssertionError(f"invalid caller poll budget accepted: {invalid_poll!r}")
    # Heartbeat age 0 with 390.2s since progress is a stall, not health;
    # fresh progress is progressing; a stale heartbeat outranks both.
    assert phase_progress_outcome(0.0, 390.2) == "progress-stalled"
    assert phase_progress_outcome(0.0, 119.999) == "progressing"
    assert phase_progress_outcome(0.0, 120.0) == "progress-stalled"
    assert phase_progress_outcome(40.001, 0.0) == "heartbeat-stale"
    assert phase_progress_outcome(40.0, 0.0) == "progressing"
    for invalid_age in ((-1.0, 0.0), (0.0, float("inf")), (True, 0.0)):
        try:
            phase_progress_outcome(*invalid_age)
        except (TypeError, ValueError):
            pass
        else:
            raise AssertionError(f"invalid phase progress age accepted: {invalid_age!r}")
    print("[fixtures][caller-poll-budget] PASS live1600 390.2s/35 fair-slice; floor boundaries; heartbeat-fresh progress-stalled", flush=True)

    # #769 live timeline: 420.1s section, still progressing (age 5.8s),
    # screencap timeout. One capture owns a 30s TOTAL budget shared by
    # its 3 attempts plus recovery/sleep; the old per-attempt budget
    # allowed 3 x 30s before recovery overhead. Fair slices sum to the
    # total, recovery keeps the 2s command floor, below-floor fails
    # closed, and fresh progress stays "progressing" (not a stall).
    assert phase_progress_outcome(0.0, 5.8) == "progressing"
    live769_slice = bounded_transport_attempt_seconds(30.0, 3, 30.0)
    assert live769_slice == 10.0
    assert live769_slice * 3 <= 30.0
    assert bounded_transport_attempt_seconds(20.0, 2, 30.0) == 10.0
    assert bounded_transport_attempt_seconds(10.0, 1, 30.0) == 10.0
    assert bounded_transport_attempt_seconds(6.001, 3, 30.0) is not None
    assert bounded_transport_attempt_seconds(6.0, 3, 30.0) == 2.0
    assert bounded_transport_attempt_seconds(2.0, 3, 30.0) == 2.0
    assert bounded_transport_attempt_seconds(1.999, 3, 30.0) is None
    assert bounded_transport_attempt_seconds(0.0, 3, 30.0) is None
    assert transport_recovery_budget_seconds(10.0) == 5.0
    assert transport_recovery_budget_seconds(4.0) == 2.0
    assert transport_recovery_budget_seconds(2.0) == 0.0
    for invalid_transport in (
        (30.0, 0, 30.0), (30.0, 3.0, 30.0), (float("nan"), 3, 30.0),
        (30.0, 3, 0.0), (True, 3, 30.0),
    ):
        try:
            bounded_transport_attempt_seconds(*invalid_transport)
        except (TypeError, ValueError):
            pass
        else:
            raise AssertionError(
                f"invalid transport budget accepted: {invalid_transport!r}"
            )
    print("[fixtures][transport-total-budget] PASS live769 section420.1 progressing5.8 capture30 total/3 slice10 recovery-capped below-floor fail-closed", flush=True)

    # Two real launcher attempts fit the unchanged 12s dump window. Recovery
    # and a final state recheck are reserved before any subprocess is spawned.
    assert LAUNCHER_OBSERVATION_TIMEOUT_SECONDS == 12.0
    assert math.isfinite(LAUNCHER_READINESS_SAMPLE_INTERVAL_SECONDS)
    assert 0.0 < LAUNCHER_READINESS_SAMPLE_INTERVAL_SECONDS <= 0.25
    assert LAUNCHER_OBSERVATION_ATTEMPTS == 2
    assert LAUNCHER_COMMAND_TIMEOUT_SECONDS == 4.0
    first_attempt = launcher_attempt_timeout(12.0, 2)
    assert first_attempt == 4.0
    after_first_timeout_and_recheck = 12.0 - 4.0 - 2.0 - 0.25
    assert launcher_attempt_timeout(after_first_timeout_and_recheck, 1) == 4.0
    worst_case_after_recovery = 12.0 - 4.0 - LAUNCHER_RETRY_RECOVERY_RESERVE_SECONDS
    assert launcher_attempt_timeout(worst_case_after_recovery, 1) == 3.5
    assert worst_case_after_recovery - 3.5 >= LAUNCHER_FINAL_RECHECK_RESERVE_SECONDS
    assert launcher_attempt_timeout(6.5, 2) is None
    assert launcher_attempt_timeout(2.695, 1) is None

    launcher_pkg_fixture = LAUNCHER_PACKAGE
    launcher_activity_fixture = (
        "topResumedActivity=ActivityRecord{654 u0 "
        "com.google.android.apps.nexuslauncher/.NexusLauncherActivity t7}"
    )
    launcher_window_fixture = (
        "mCurrentFocus=Window{aa u0 com.google.android.apps.nexuslauncher/.NexusLauncherActivity}\n"
        "mFocusedApp=ActivityRecord{654 u0 com.google.android.apps.nexuslauncher/.NexusLauncherActivity t7}"
    )
    launcher_input_fixture = (
        "DispatchEnabled: 1\nDispatchFrozen: 0\nFocusedWindows:\n"
        "  displayId=0, name='aa com.google.android.apps.nexuslauncher/.NexusLauncherActivity'\n"
        "TouchStatesByDisplay:\n  0: <no touched windows>"
    )

    def assert_launcher_readiness_case(
        case_name, expected_status, *, require_signature=False,
        stable_count="n/a", reserve_remaining_ms="n/a", **kwargs
    ):
        result = launcher_observation_readiness(**kwargs)
        touch_status, touch_payload = _launcher_touch_state_evidence(
            kwargs.get("input_dump", "")
        )
        evidence = (
            "case=" + case_name
            + "; normalizedTouchState=" + touch_status + ":" + repr(touch_payload)
            + "; status=" + repr(result[0])
            + "; signature=" + repr(result[1])
            + "; stable_count=" + str(stable_count)
            + "; reserve_remaining_ms=" + str(reserve_remaining_ms)
            + "; rawInput=" + repr(kwargs.get("input_dump", "")[-1000:])
        )
        if result[0] != expected_status or (require_signature and not result[1]):
            raise AssertionError(
                "Launcher readiness fixture mismatch; expectedStatus="
                + repr(expected_status) + "; " + evidence
            )
        return result
    ready_status, ready_signature = assert_launcher_readiness_case(
        "baseline-multiline-idle-touch-state", "ready", require_signature=True,
        launcher_package=launcher_pkg_fixture, adb_state="device", launcher_pid="4730",
        activity_dump=launcher_activity_fixture, window_dump=launcher_window_fixture,
        input_dump=launcher_input_fixture, uiautomator_probe_returncode=0,
        uiautomator_probe_output="/system/bin/uiautomator",
    )
    assert launcher_retry_recovery_decision(
        baseline_pid="4730", baseline_signature=ready_signature, status="ready",
        current_pid="4730", current_signature=ready_signature,
    ) == "retry-allowed"

    process_dump_fixture = (
        "ACTIVITY MANAGER RUNNING PROCESSES\n"
        "  *APP* UID 10180 ProcessRecord{aa 4730:com.google.android.apps.nexuslauncher/u0a180}\n"
    )
    ps_header_fixture = (
        "PID ARGS\n"
        "4730 com.google.android.apps.nexuslauncher\n"
        "881 com.android.commands.uiautomator.Launcher\n"
    )
    pidof_empty_but_process_alive = resolve_launcher_process_identity(
        launcher_package=launcher_pkg_fixture,
        pidof_output="", pidof_returncode=1,
        activity_manager_dump=process_dump_fixture,
        ps_dump=ps_header_fixture,
    )
    assert pidof_empty_but_process_alive["status"] == "ready"
    assert pidof_empty_but_process_alive["pid"] == "4730"
    assert pidof_empty_but_process_alive["source"] == "activity-manager+ps"
    assert pidof_empty_but_process_alive["evidence"]["pidofState"] == "no-match"
    assert pidof_empty_but_process_alive["staleUiAutomatorPids"] == (881,)

    # API 37 ps layouts may add user/PPID/state columns; parse PID and ARGS by header.
    ps_api37_fixture = (
        "UID PID PPID C STIME TTY TIME ARGS\n"
        "u0_a180 4730 1 0 00:00 ? 00:00:02 com.google.android.apps.nexuslauncher\n"
        "u0_a000 881 1 0 00:00 ? 00:00:00 com.android.commands.uiautomator.Launcher\n"
    )
    api37_parsed = parse_launcher_ps_processes(ps_api37_fixture, launcher_pkg_fixture)
    assert api37_parsed["format"] == "header-columns"
    assert api37_parsed["pids"] == (4730,)
    assert api37_parsed["staleUiAutomatorPids"] == (881,)
    headerless_ps_fixture = (
        "4730 com.google.android.apps.nexuslauncher\n"
        "881 com.android.commands.uiautomator.Launcher\n"
    )
    headerless_parsed = parse_launcher_ps_processes(
        headerless_ps_fixture, launcher_pkg_fixture
    )
    assert headerless_parsed["format"] == "headerless-pid-command"
    assert headerless_parsed["pids"] == (4730,)
    assert headerless_parsed["staleUiAutomatorPids"] == (881,)

    # During restart, pidof may report the old PID while AMS and ps agree on new.
    restarted_process_dump = (
        "ProcessRecord{bb 5002:com.google.android.apps.nexuslauncher/u0a180}\n"
    )
    restarted_ps = "PID ARGS\n5002 com.google.android.apps.nexuslauncher\n"
    restart_mismatch = resolve_launcher_process_identity(
        launcher_package=launcher_pkg_fixture,
        pidof_output="4730", pidof_returncode=0,
        activity_manager_dump=restarted_process_dump, ps_dump=restarted_ps,
    )
    assert restart_mismatch["status"] == "launcher-process-evidence-conflict"
    restart_consistent = resolve_launcher_process_identity(
        launcher_package=launcher_pkg_fixture,
        pidof_output="5002", pidof_returncode=0,
        activity_manager_dump=restarted_process_dump, ps_dump=restarted_ps,
    )
    assert restart_consistent["status"] == "ready"
    assert restart_consistent["pid"] == "5002"
    restarted_progress, pid_changed = launcher_readiness_sample_progress(
        previous_pid="4730", previous_signature=ready_signature,
        status="ready", current_pid="5002", current_signature=ready_signature,
        stable_count=1,
    )
    assert restarted_progress == 1 and pid_changed is True

    stale_pid_conflict = resolve_launcher_process_identity(
        launcher_package=launcher_pkg_fixture,
        pidof_output="4730", pidof_returncode=0,
        activity_manager_dump=process_dump_fixture,
        ps_dump="PID ARGS\n4999 com.google.android.apps.nexuslauncher\n",
    )
    assert stale_pid_conflict["status"] == "launcher-process-evidence-conflict"
    no_launcher_process = resolve_launcher_process_identity(
        launcher_package=launcher_pkg_fixture,
        pidof_output="", pidof_returncode=1,
        activity_manager_dump="No running process records\n",
        ps_dump="PID ARGS\n1 init\n2 kthreadd\n",
    )
    assert no_launcher_process["status"] == "launcher-process-missing"
    assert launcher_readiness_sample_progress(
        previous_pid="", previous_signature="", status="ready",
        current_pid="4730", current_signature=ready_signature, stable_count=0,
    ) == (1, False)
    assert launcher_readiness_sample_progress(
        previous_pid="4730", previous_signature=ready_signature,
        status="ready", current_pid="4730",
        current_signature=ready_signature, stable_count=1,
    ) == (2, False)
    assert launcher_retry_recovery_decision(
        baseline_pid="4730", baseline_signature=ready_signature, status="ready",
        current_pid="4999", current_signature=ready_signature,
    ) == "launcher-process-identity-changed"
    assert launcher_retry_recovery_decision(
        baseline_pid="4730", baseline_signature=ready_signature, status="ready",
        current_pid="4730", current_signature=ready_signature + "-changed",
    ) == "launcher-owner-or-input-state-changed"
    assert launcher_retry_recovery_decision(
        baseline_pid="4730", baseline_signature=ready_signature, status="ready",
        current_pid="4730", current_signature=ready_signature,
        stale_uiautomator_pids=[881],
    ) == "uiautomator-worker-still-running"
    assert_launcher_readiness_case("adb-transport-unavailable", "adb-transport-unavailable", 
        launcher_package=launcher_pkg_fixture, adb_state="offline", launcher_pid="4730",
        activity_dump=launcher_activity_fixture, window_dump=launcher_window_fixture,
        input_dump=launcher_input_fixture, uiautomator_probe_returncode=0,
        uiautomator_probe_output="/system/bin/uiautomator",
    )
    assert_launcher_readiness_case("uiautomator-runner-unavailable", "uiautomator-runner-unavailable", 
        launcher_package=launcher_pkg_fixture, adb_state="device", launcher_pid="4730",
        activity_dump=launcher_activity_fixture, window_dump=launcher_window_fixture,
        input_dump=launcher_input_fixture, uiautomator_probe_returncode=127,
        uiautomator_probe_output="",
    )
    assert_launcher_readiness_case("launcher-process-missing", "launcher-process-missing", 
        launcher_package=launcher_pkg_fixture, adb_state="device", launcher_pid="",
        activity_dump=launcher_activity_fixture, window_dump=launcher_window_fixture,
        input_dump=launcher_input_fixture, uiautomator_probe_returncode=0,
        uiautomator_probe_output="/system/bin/uiautomator",
    )
    assert_launcher_readiness_case("launcher-process-missing-2", "launcher-process-missing", 
        launcher_package=launcher_pkg_fixture, adb_state="device", launcher_pid="",
        launcher_process_status="launcher-process-missing",
        activity_dump=launcher_activity_fixture, window_dump=launcher_window_fixture,
        input_dump=launcher_input_fixture, uiautomator_probe_returncode=0,
        uiautomator_probe_output="/system/bin/uiautomator",
    )
    assert_launcher_readiness_case("launcher-not-resumed", "launcher-not-resumed", 
        launcher_package=launcher_pkg_fixture, adb_state="device", launcher_pid="4730",
        activity_dump="topResumedActivity=ActivityRecord{654 u0 com.android.launcher3/.Launcher}",
        window_dump=launcher_window_fixture, input_dump=launcher_input_fixture,
        uiautomator_probe_returncode=0, uiautomator_probe_output="/system/bin/uiautomator",
    )
    assert_launcher_readiness_case("input-dispatch-frozen", "input-dispatch-frozen",
        launcher_package=launcher_pkg_fixture, adb_state="device", launcher_pid="4730",
        activity_dump=launcher_activity_fixture, window_dump=launcher_window_fixture,
        input_dump=launcher_input_fixture.replace("DispatchFrozen: 0", "DispatchFrozen: 1"),
        uiautomator_probe_returncode=0,
        uiautomator_probe_output="/system/bin/uiautomator",
    )
    assert_launcher_readiness_case("input-dispatch-disabled", "input-dispatch-disabled",
        launcher_package=launcher_pkg_fixture, adb_state="device", launcher_pid="4730",
        activity_dump=launcher_activity_fixture, window_dump=launcher_window_fixture,
        input_dump=launcher_input_fixture.replace("DispatchEnabled: 1", "DispatchEnabled: 0"),
        uiautomator_probe_returncode=0,
        uiautomator_probe_output="/system/bin/uiautomator",
    )
    assert_launcher_readiness_case("input-dispatch-state-unreported", "input-dispatch-state-unreported",
        launcher_package=launcher_pkg_fixture, adb_state="device", launcher_pid="4730",
        activity_dump=launcher_activity_fixture, window_dump=launcher_window_fixture,
        input_dump=launcher_input_fixture.replace("DispatchFrozen: 0", ""),
        uiautomator_probe_returncode=0,
        uiautomator_probe_output="/system/bin/uiautomator",
    )
    assert_launcher_readiness_case("launcher-anr", "launcher-anr", 
        launcher_package=launcher_pkg_fixture, adb_state="device", launcher_pid="4730",
        activity_dump=launcher_activity_fixture,
        window_dump="mCurrentFocus=Window{Application Not Responding: " + launcher_pkg_fixture + "}\n" + launcher_window_fixture,
        input_dump=launcher_input_fixture, uiautomator_probe_returncode=0,
        uiautomator_probe_output="/system/bin/uiautomator",
    )
    dialog_window = (
        "mCurrentFocus=Window{bb u0 com.android.permissioncontroller/.GrantPermissionsActivity}\n"
        + "mFocusedApp=" + launcher_window_fixture.split("mFocusedApp=", 1)[1]
    )
    assert_launcher_readiness_case("foreign-permission-dialog-focus", "launcher-window-not-focused-or-dialog-present", 
        launcher_package=launcher_pkg_fixture, adb_state="device", launcher_pid="4730",
        activity_dump=launcher_activity_fixture, window_dump=dialog_window,
        input_dump=launcher_input_fixture, uiautomator_probe_returncode=0,
        uiautomator_probe_output="/system/bin/uiautomator",
    )
    busy_input = launcher_input_fixture.replace(
        "0: <no touched windows>", "0: touched windows: Window{bb}"
    )
    assert_launcher_readiness_case("multiline-touched-window-is-active", "input-touch-state-active", 
        launcher_package=launcher_pkg_fixture, adb_state="device", launcher_pid="4730",
        activity_dump=launcher_activity_fixture, window_dump=launcher_window_fixture,
        input_dump=busy_input, uiautomator_probe_returncode=0,
        uiautomator_probe_output="/system/bin/uiautomator",
    )

    pending_input = launcher_input_fixture.replace(
        "TouchStatesByDisplay:",
        "PendingEvent: MotionEvent{action=ACTION_MOVE}\nTouchStatesByDisplay:", 1
    )
    assert_launcher_readiness_case(
        "pending-event-nonempty", "input-pending-event",
        launcher_package=launcher_pkg_fixture, adb_state="device", launcher_pid="4730",
        activity_dump=launcher_activity_fixture, window_dump=launcher_window_fixture,
        input_dump=pending_input, uiautomator_probe_returncode=0,
        uiautomator_probe_output="/system/bin/uiautomator",
    )
    inbound_input = launcher_input_fixture.replace(
        "TouchStatesByDisplay:",
        "InboundQueue: 1\nTouchStatesByDisplay:", 1
    )
    assert_launcher_readiness_case(
        "inbound-queue-nonempty", "input-inbound-queue-not-empty",
        launcher_package=launcher_pkg_fixture, adb_state="device", launcher_pid="4730",
        activity_dump=launcher_activity_fixture, window_dump=launcher_window_fixture,
        input_dump=inbound_input, uiautomator_probe_returncode=0,
        uiautomator_probe_output="/system/bin/uiautomator",
    )
    lost_input_focus = launcher_input_fixture.replace(
        "name='aa " + launcher_pkg_fixture + "/.NexusLauncherActivity'",
        "name='bb com.android.systemui/.SystemUI'",
    )
    assert_launcher_readiness_case(
        "input-focus-owner-changed", "input-focus-not-owned-by-launcher",
        launcher_package=launcher_pkg_fixture, adb_state="device", launcher_pid="4730",
        activity_dump=launcher_activity_fixture, window_dump=launcher_window_fixture,
        input_dump=lost_input_focus, uiautomator_probe_returncode=0,
        uiautomator_probe_output="/system/bin/uiautomator",
    )
    assert_launcher_readiness_case("stale-uiautomator-worker", "uiautomator-worker-stale", 
        launcher_package=launcher_pkg_fixture, adb_state="device", launcher_pid="4730",
        activity_dump=launcher_activity_fixture, window_dump=launcher_window_fixture,
        input_dump=launcher_input_fixture, uiautomator_probe_returncode=0,
        uiautomator_probe_output="/system/bin/uiautomator", stale_uiautomator_pids=[881],
    )
    assert classify_launcher_hierarchy_payload(
        payload_bytes=0, root_tag="", child_count=0,
        launcher_package=launcher_pkg_fixture, node_packages=[],
    ) == "empty-hierarchy"
    assert classify_launcher_hierarchy_payload(
        payload_bytes=1024, root_tag="view", child_count=2,
        launcher_package=launcher_pkg_fixture, node_packages=[launcher_pkg_fixture],
    ) == "invalid-hierarchy"
    assert classify_launcher_hierarchy_payload(
        payload_bytes=1024, root_tag="hierarchy", child_count=2,
        launcher_package=launcher_pkg_fixture, node_packages=["com.android.systemui"],
    ) == "foreign-or-stale-hierarchy"
    assert classify_launcher_hierarchy_payload(
        payload_bytes=1024, root_tag="hierarchy", child_count=2,
        launcher_package=launcher_pkg_fixture, node_packages=[launcher_pkg_fixture],
    ) == "valid-launcher-hierarchy"

    # First grace is available; every later section grace requires fresh measured progress.
    assert ui_observation_progress_grace_available(False, 0, 0, 0)
    assert not ui_observation_progress_grace_available(True, 0, 0, 1)
    assert ui_observation_progress_grace_available(True, 7, 0, 1)
    assert not ui_observation_progress_grace_available(True, 7, 7, 2)
    assert not ui_observation_progress_grace_available(
        True, 21, 20, MAX_PROGRESS_GRACE_GRANTS_PER_SECTION
    )

    # Regression fixtures for Emulator #1042: one finite section grace reserves
    # a real dump/pull/parse attempt and an independent app-view marker window.
    for observed_remaining in (2.089, 0.223, 0.036):
        extension = ui_observation_grace_seconds(observed_remaining)
        assert extension is not None
        assert extension <= UI_OBSERVATION_GRACE_MAX_SECONDS
        granted = observed_remaining + extension
        primary_budget = (
            granted - APP_VIEW_FALLBACK_MINIMUM_SECONDS
            - UI_OBSERVATION_GRACE_CUSHION_SECONDS
        )
        attempt = ui_attempt_timeout(
            primary_budget, 10, 14.0,
            minimum_attempt_seconds=UI_SNAPSHOT_MIN_ATTEMPT_SECONDS,
        )
        assert attempt is not None and attempt >= UI_SNAPSHOT_MIN_ATTEMPT_SECONDS
        assert granted - primary_budget >= (
            APP_VIEW_FALLBACK_MINIMUM_SECONDS + UI_OBSERVATION_GRACE_CUSHION_SECONDS
        )
        assert app_view_owner_probe_timeout(APP_VIEW_FALLBACK_MINIMUM_SECONDS) == 2.0
        assert APP_VIEW_FALLBACK_MINIMUM_SECONDS - APP_VIEW_OWNER_PROBE_MAX_SECONDS >= APP_VIEW_MARKER_READ_MINIMUM_SECONDS
        assert classify_ui_observation_outcome(False, False) == "TIMEOUT_UI_OBSERVATION"
        assert classify_ui_observation_outcome(True, True) == "FAIL_ASSERT"

    # Exact Emulator #1071 arithmetic: grace begins at 3.324s, but the
    # section has only 5.2s left when the dump decision is reached.
    remaining_before_1071 = 3.324
    extension_1071 = ui_observation_grace_seconds(remaining_before_1071)
    assert extension_1071 is not None and abs(extension_1071 - 5.426) < 0.001
    granted_1071 = remaining_before_1071 + extension_1071
    assert abs(granted_1071 - 8.75) < 0.001
    reserved_after_1071 = (
        APP_VIEW_FALLBACK_MINIMUM_SECONDS + UI_OBSERVATION_GRACE_CUSHION_SECONDS
    )
    full_dump_window_1071 = granted_1071 - reserved_after_1071
    full_dump_timeout_1071 = ui_attempt_timeout(
        full_dump_window_1071, 10, 14.0,
        minimum_attempt_seconds=UI_SNAPSHOT_MIN_ATTEMPT_SECONDS,
    )
    assert abs(full_dump_window_1071 - 3.25) < 0.001
    assert abs((full_dump_timeout_1071 or 0.0) - 3.25) < 0.001

    # Reproduce the observed old failure exactly: a 3.749s dump timeout left
    # 4.866s, below the required 5.0s owner+marker fallback window.
    old_dump_timeout_1071 = 3.749
    old_fallback_remaining_1071 = 4.866
    assert abs(old_dump_timeout_1071 - 3.749) < 0.001
    assert not app_view_fallback_budget_ready(old_fallback_remaining_1071)

    # At the measured late entry (5.2s), the 5.5s reserve withholds UIA before
    # spawn and immediately preserves enough time for a fresh app-owned snapshot.
    dump_start_remaining_1071 = 5.2
    delayed_primary_budget_1071 = max(
        0.0, dump_start_remaining_1071 - reserved_after_1071
    )
    delayed_dump_timeout_1071 = ui_attempt_timeout(
        delayed_primary_budget_1071, 10, 14.0,
        minimum_attempt_seconds=UI_SNAPSHOT_MIN_ATTEMPT_SECONDS,
    )
    assert delayed_dump_timeout_1071 is None
    assert app_view_fallback_budget_ready(dump_start_remaining_1071)
    delayed_owner_probe_1071 = app_view_owner_probe_timeout(dump_start_remaining_1071)
    assert delayed_owner_probe_1071 == APP_VIEW_OWNER_PROBE_MAX_SECONDS
    assert dump_start_remaining_1071 - delayed_owner_probe_1071 >= APP_VIEW_MARKER_READ_MINIMUM_SECONDS

    # If the dump starts immediately, it is capped at 3.25s and leaves 5.5s;
    # even the measured 134ms overhead leaves 5.366s for the fallback.
    fallback_after_overhead_1071 = granted_1071 - full_dump_timeout_1071 - 0.134
    assert abs(fallback_after_overhead_1071 - 5.366) < 0.001
    assert app_view_fallback_budget_ready(fallback_after_overhead_1071)
    assert classify_ui_observation_outcome(False, False) == "TIMEOUT_UI_OBSERVATION"
    assert classify_ui_observation_outcome(True, True) == "FAIL_ASSERT"

    # A section may spend its one observation grace only once. If unavailable,
    # a no-hierarchy result remains an observation timeout, never FAIL_ASSERT.
    assert ui_observation_grace_seconds(0.223, grace_available=False) is None
    assert ui_observation_grace_seconds(0.036, grace_available=False) is None
    assert app_view_owner_probe_timeout(2.74) is None
    assert APP_VIEW_OWNER_PROBE_MAX_ATTEMPTS == 12
    assert abs(APP_VIEW_OWNER_PROBE_ATTEMPT_MAX_SECONDS - 0.90) < 0.001
    assert abs(APP_VIEW_OWNER_PROBE_RETRY_BACKOFF_SECONDS - 0.10) < 0.001
    assert abs(app_view_owner_probe_attempt_timeout(2.0, 12) - 0.90) < 0.001
    assert abs(app_view_owner_probe_attempt_timeout(0.95, 12) - 0.85) < 0.001
    assert abs(app_view_owner_probe_attempt_timeout(0.90, 1) - 0.90) < 0.001
    assert app_view_owner_probe_attempt_timeout(0.15, 12) is None
    assert app_view_owner_probe_attempt_timeout(1.0, 0) is None
    try:
        app_view_owner_probe_attempt_timeout(2.0, 13)
    except ValueError:
        pass
    else:
        raise AssertionError("owner poll count above 12 must be rejected")

    # Warm-menu regression from Emulator #1519: reserve the 4.40s second-snapshot
    # window once. The old call subtracted 4.40s before entering a helper that
    # independently subtracted 2.75s, starving the first owner read to 0.103s.
    warm_owner_start = 1680.546
    warm_operation_deadline = 1687.899
    old_warm_owner_deadline = app_view_owner_probe_deadline(
        warm_owner_start,
        warm_operation_deadline - APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS,
    )
    old_warm_owner_remaining = min(
        old_warm_owner_deadline - warm_owner_start,
        warm_operation_deadline - warm_owner_start
        - APP_VIEW_MARKER_READ_MINIMUM_SECONDS
        - APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS,
    )
    assert abs(
        app_view_owner_probe_attempt_timeout(old_warm_owner_remaining, 12) - 0.103
    ) < 0.001

    warm_owner_deadline = app_view_owner_probe_deadline(
        warm_owner_start,
        warm_operation_deadline,
        result_read_reserve_seconds=APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS,
    )
    warm_owner_remaining = min(
        warm_owner_deadline - warm_owner_start,
        warm_operation_deadline - warm_owner_start - APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS,
    )
    assert abs(warm_owner_deadline - (warm_owner_start + APP_VIEW_OWNER_PROBE_MAX_SECONDS)) < 0.001
    assert abs(warm_owner_remaining - APP_VIEW_OWNER_PROBE_MAX_SECONDS) < 0.001
    assert abs(app_view_owner_probe_attempt_timeout(warm_owner_remaining, 12) - 0.90) < 0.001
    warm_first_read_elapsed = 0.15
    warm_second_read_remaining = min(
        warm_owner_deadline - warm_owner_start - warm_first_read_elapsed,
        warm_operation_deadline - warm_owner_start - warm_first_read_elapsed
        - APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS,
    )
    assert abs(app_view_owner_probe_attempt_timeout(warm_second_read_remaining, 11) - 0.90) < 0.001
    assert warm_operation_deadline - warm_owner_deadline >= APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS
    assert app_view_owner_probe_deadline(
        warm_owner_start, warm_operation_deadline
    ) >= warm_owner_deadline  # cold default keeps its smaller 2.75s marker reserve

    # An ambiguous warm compound-command timeout can reconcile only the same nonce's receipt.
    # The reconciliation must leave the complete 2.20s + 250ms + 1.25s read window intact.
    assert abs(app_view_warm_snapshot_receipt_reconcile_timeout(4.0) - 0.20) < 0.001
    assert abs(app_view_warm_snapshot_receipt_reconcile_timeout(3.76) - 0.06) < 0.001
    assert app_view_warm_snapshot_receipt_reconcile_timeout(3.75) is None
    assert app_view_warm_snapshot_receipt_reconcile_timeout(3.70) is None
    for invalid_receipt_budget in (float("nan"), float("inf"), -0.01):
        try:
            app_view_warm_snapshot_receipt_reconcile_timeout(invalid_receipt_budget)
        except ValueError:
            pass
        else:
            raise AssertionError("warm receipt reconciliation must reject invalid budgets")
    assert (
        4.0 - app_view_warm_snapshot_receipt_reconcile_timeout(4.0)
        >= APP_VIEW_SNAPSHOT_MAIN_LOOPER_START_SECONDS
        + APP_VIEW_SNAPSHOT_PROGRESS_POLL_TAIL_SECONDS
        + APP_VIEW_SNAPSHOT_RESULT_READ_RESERVE_SECONDS
    )

    # Model the #1298 Activity handoff: dumpsys is fast while PrivateActivity
    # remains in mStartingProcessActivities, so 10 observations have no resumed
    # owner and the 11th obtains the exact resumed owner. Polls remain one-shot.
    owner_probe_fallback_deadline = 104.75
    owner_probe_deadline_fixture = app_view_owner_probe_deadline(100.0, owner_probe_fallback_deadline)
    assert abs(owner_probe_deadline_fixture - 102.0) < 0.001
    owner_probe_now = 100.0
    owner_probe_timeouts = []
    owner_probe_outcomes = ("no-resumed-Activity",) * 10 + ("resumed-owner",)
    owner_probe_observed = []
    for owner_attempt in range(APP_VIEW_OWNER_PROBE_MAX_ATTEMPTS):
        owner_remaining = min(
            owner_probe_deadline_fixture - owner_probe_now,
            owner_probe_fallback_deadline - owner_probe_now - APP_VIEW_MARKER_READ_MINIMUM_SECONDS,
        )
        attempts_left = APP_VIEW_OWNER_PROBE_MAX_ATTEMPTS - owner_attempt
        attempt_timeout = app_view_owner_probe_attempt_timeout(owner_remaining, attempts_left)
        if attempt_timeout is None:
            break
        owner_probe_timeouts.append(attempt_timeout)
        owner_probe_now += 0.06  # bounded fast dumpsys observation
        owner_probe_observed.append(owner_probe_outcomes[owner_attempt])
        if owner_probe_outcomes[owner_attempt] == "resumed-owner":
            break
        if owner_attempt + 1 < APP_VIEW_OWNER_PROBE_MAX_ATTEMPTS:
            owner_probe_now += min(
                APP_VIEW_OWNER_PROBE_RETRY_BACKOFF_SECONDS,
                owner_probe_deadline_fixture - owner_probe_now,
            )
    assert owner_probe_observed == ["no-resumed-Activity"] * 10 + ["resumed-owner"]
    assert len(owner_probe_timeouts) == 11 and all(0.05 < value <= 0.90 for value in owner_probe_timeouts)
    assert owner_probe_now <= owner_probe_deadline_fixture + 0.000001
    assert owner_probe_fallback_deadline - owner_probe_now >= APP_VIEW_MARKER_READ_MINIMUM_SECONDS

    # Persistent absence never becomes a guessed owner or a success; all 12
    # bounded polls stop inside the same 2s deadline and retain the marker window.
    no_owner_now = 200.0
    no_owner_deadline = app_view_owner_probe_deadline(200.0, 204.75)
    no_owner_observations = []
    for owner_attempt in range(APP_VIEW_OWNER_PROBE_MAX_ATTEMPTS):
        remaining = min(
            no_owner_deadline - no_owner_now,
            204.75 - no_owner_now - APP_VIEW_MARKER_READ_MINIMUM_SECONDS,
        )
        attempts_left = APP_VIEW_OWNER_PROBE_MAX_ATTEMPTS - owner_attempt
        attempt_timeout = app_view_owner_probe_attempt_timeout(remaining, attempts_left)
        if attempt_timeout is None:
            break
        no_owner_observations.append("no-resumed-Activity")
        no_owner_now += 0.06
        if owner_attempt + 1 < APP_VIEW_OWNER_PROBE_MAX_ATTEMPTS:
            no_owner_now += min(
                APP_VIEW_OWNER_PROBE_RETRY_BACKOFF_SECONDS,
                no_owner_deadline - no_owner_now,
            )
    assert len(no_owner_observations) == 12
    assert set(no_owner_observations) == {"no-resumed-Activity"}
    assert no_owner_now <= no_owner_deadline + 0.000001
    assert 204.75 - no_owner_now >= APP_VIEW_MARKER_READ_MINIMUM_SECONDS

    # A slow/timed-out first read still recovers through a second independent read.
    timeout_now = 300.0
    timeout_deadline = app_view_owner_probe_deadline(300.0, 304.75)
    timeout_results = ("timeout", "resumed-owner")
    timeout_observed = []
    timeout_budgets = []
    for owner_attempt in range(APP_VIEW_OWNER_PROBE_MAX_ATTEMPTS):
        remaining = min(
            timeout_deadline - timeout_now,
            304.75 - timeout_now - APP_VIEW_MARKER_READ_MINIMUM_SECONDS,
        )
        attempts_left = APP_VIEW_OWNER_PROBE_MAX_ATTEMPTS - owner_attempt
        attempt_timeout = app_view_owner_probe_attempt_timeout(remaining, attempts_left)
        if attempt_timeout is None:
            break
        timeout_budgets.append(attempt_timeout)
        timeout_observed.append(timeout_results[owner_attempt])
        if timeout_results[owner_attempt] == "resumed-owner":
            timeout_now += 0.06
            break
        timeout_now += attempt_timeout
        if owner_attempt + 1 < APP_VIEW_OWNER_PROBE_MAX_ATTEMPTS:
            timeout_now += min(APP_VIEW_OWNER_PROBE_RETRY_BACKOFF_SECONDS, timeout_deadline - timeout_now)
    assert timeout_observed == ["timeout", "resumed-owner"]
    assert timeout_budgets == [0.90, 0.90]
    assert timeout_now <= timeout_deadline + 0.000001
    assert 304.75 - timeout_now >= APP_VIEW_MARKER_READ_MINIMUM_SECONDS

    # Exact Emulator #1086 budget: the first observation was seen at 7.318s;
    # the following observation arrived at 6.797s after the old one-shot grace
    # was spent. Both must use a fresh app-owned tree, not fail for lack of 8.75s.
    assert abs(UI_AUTOMATOR_OBSERVATION_REQUIRED_SECONDS - 8.75) < 0.001
    assert abs(APP_VIEW_DIRECT_FALLBACK_REQUIRED_SECONDS - 5.50) < 0.001
    assert ui_observation_plan(7.318, grace_available=True) == ("app-view", 0.0)
    assert ui_observation_plan(6.797, grace_available=False) == ("app-view", 0.0)
    assert app_view_fallback_budget_ready(6.797)
    assert app_view_owner_probe_timeout(6.797) == APP_VIEW_OWNER_PROBE_MAX_SECONDS
    assert app_view_marker_budget_ready(6.797 - APP_VIEW_OWNER_PROBE_MAX_SECONDS)
    assert ui_observation_plan(5.499, grace_available=False) == ("unavailable", 0.0)
    # Menu transitions keep the routes distinct: a verified same-owner second
    # sample needs 4.40s; a cold owner/marker route needs the full 5.50s window.
    # The 4.20s dispatch-only floor remains unchanged after warm owner revalidation.
    for menu_remaining in (10.0, 8.75, 5.50):
        assert menu_transition_observation_plan(menu_remaining) == ("app-view", 0.0)
    assert abs(APP_VIEW_WARM_SNAPSHOT_MIN_SINGLE_DISPATCH_SECONDS - 4.20) < 0.001
    assert abs(APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS - 4.40) < 0.001
    assert menu_transition_observation_plan(
        4.40, previous_snapshot_verified=True
    ) == ("app-view-warm", 0.0)
    assert menu_transition_observation_plan(
        4.399, previous_snapshot_verified=True
    ) == ("unavailable", 0.0)
    assert menu_transition_observation_plan(
        4.20, previous_snapshot_verified=True
    ) == ("unavailable", 0.0)
    assert app_view_warm_snapshot_budget_ready(4.40)
    assert not app_view_warm_snapshot_budget_ready(4.399)
    assert menu_transition_observation_plan(
        4.50, previous_snapshot_verified=False
    ) == ("unavailable", 0.0)
    assert menu_transition_observation_plan(5.499) == ("unavailable", 0.0)
    assert menu_transition_observation_plan(
        4.243, previous_snapshot_verified=False
    ) == ("unavailable", 0.0)
    assert menu_transition_observation_plan(4.199) == ("unavailable", 0.0)
    # #1563: stall+sample1 left 3.007s; only the proven final-sample
    # route may dispatch warm below the 4.40s reserve, never below the
    # 2.20s final-sample floor and never without a verified owner.
    assert abs(APP_VIEW_FINAL_SAMPLE_MIN_SECONDS - 2.20) < 0.001
    assert menu_transition_observation_plan(
        3.007, previous_snapshot_verified=True, final_sample_dispatch=True
    ) == ("app-view-warm", 0.0)
    assert menu_transition_observation_plan(
        3.007, previous_snapshot_verified=True
    ) == ("unavailable", 0.0)
    assert menu_transition_observation_plan(
        3.007, previous_snapshot_verified=False, final_sample_dispatch=True
    ) == ("unavailable", 0.0)
    assert menu_transition_observation_plan(
        2.199, previous_snapshot_verified=True, final_sample_dispatch=True
    ) == ("unavailable", 0.0)
    # #1585: samples=0 at the original deadline. The reserve must fund
    # both required closed samples plus their poll, and one unavailable
    # attempt may spend only the slack above that reserve + cooldown.
    assert abs(menu_closed_proof_reserve_seconds(2, True) - 4.60) < 0.001
    assert abs(menu_closed_proof_reserve_seconds(1, True) - 2.20) < 0.001
    assert abs(menu_closed_proof_reserve_seconds(2, False) - 5.50) < 0.001
    assert menu_closed_proof_reserve_seconds(0, True) == 0.0
    assert abs(
        menu_closed_nonobservation_slice_seconds(9.0, 2, True) - 3.90
    ) < 0.001
    # #1587: at/above the reserve the attempt is a required sample and
    # is capped to preserve the reserve for the sample after it, never
    # uncapped; below the reserve no attempt is funded.
    assert abs(
        menu_closed_nonobservation_slice_seconds(5.10, 2, True) - 2.65
    ) < 0.001
    assert abs(
        menu_closed_nonobservation_slice_seconds(4.60, 2, True) - 2.15
    ) < 0.001
    assert abs(
        menu_closed_nonobservation_slice_seconds(5.22, 2, True) - 2.77
    ) < 0.001
    assert abs(
        menu_closed_nonobservation_slice_seconds(2.20, 1, True) - 2.15
    ) < 0.001
    assert menu_closed_nonobservation_slice_seconds(9.0, 0, True) is None
    # #1593 boundary sweep just above / at / below the 4.60s reserve:
    # the attempt cap is continuous across the reserve and never
    # collapses to an uncapped None while a dispatch can still land.
    # Below the reserve a fast first sample still leaves the 2.20s
    # final floor + poll; a cap under the 0.12s dispatch minimum and
    # invalid budgets fail closed.
    for remaining_1593, cap_1593 in (
        (4.61, 2.16), (4.60, 2.15), (4.59, 2.14), (4.00, 1.55),
        (2.20, 2.15),
    ):
        needed_1593 = 1 if remaining_1593 == 2.20 else 2
        assert abs(
            menu_closed_nonobservation_slice_seconds(
                remaining_1593, needed_1593, True
            ) - cap_1593
        ) < 0.001
    assert menu_closed_nonobservation_slice_seconds(2.56, 2, True) is None
    assert menu_closed_nonobservation_slice_seconds(0.10, 1, True) is None
    for invalid_slice_budget in (float("nan"), float("inf"), -0.01):
        try:
            menu_closed_nonobservation_slice_seconds(
                invalid_slice_budget, 2, True
            )
        except ValueError:
            pass
        else:
            raise AssertionError("invalid menu slice budget was accepted")
    # #1593 layout gate: a non-sample phase spends only slack above
    # the full proof reserve; at/below the reserve it waits zero
    # seconds so the snapshot dispatch keeps the whole reserve.
    for remaining_1593, layout_1593 in (
        (9.0, 4.35), (5.10, 0.45), (4.66, 0.01), (4.65, 0.0),
        (4.60, 0.0), (4.00, 0.0), (2.20, 0.0),
    ):
        needed_1593 = 1 if remaining_1593 == 2.20 else 2
        assert abs(
            menu_closed_layout_slice_seconds(
                remaining_1593, needed_1593, True
            ) - layout_1593
        ) < 0.001
    assert menu_closed_layout_slice_seconds(9.0, 0, True) is None
    assert abs(
        menu_closed_layout_slice_seconds(9.0, 2, False) - 3.45
    ) < 0.001
    # #1598 live shape: title-only unknown sample, then the recovery
    # attempt's owner/readiness phases consume its slice. Dispatch,
    # receipt and progress phases at/past the attempt boundary must
    # not start (None -> typed non-observation, reserve preserved);
    # inside the boundary each phase is capped to the boundary, and
    # invalid budgets fail closed.
    assert menu_closed_attempt_phase_timeout(0.0, 0.50) is None
    assert menu_closed_attempt_phase_timeout(0.05, 3.0) is None
    assert menu_closed_attempt_phase_timeout(-1.0, 1.5) is None
    assert abs(menu_closed_attempt_phase_timeout(0.30, 0.50) - 0.30) < 0.001
    assert abs(menu_closed_attempt_phase_timeout(2.45, 3.0) - 2.45) < 0.001
    assert abs(menu_closed_attempt_phase_timeout(9.0, 0.50) - 0.50) < 0.001
    for invalid_phase_budget in (
        (float("nan"), 0.50), (float("inf"), 0.50),
        (1.0, 0.0), (1.0, -0.50), (1.0, float("nan")),
    ):
        try:
            menu_closed_attempt_phase_timeout(*invalid_phase_budget)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid menu attempt phase budget was accepted")
    # #1588: raw-closed sample1 leaves exactly the final-sample floor;
    # identity polling gets its 0.20s cushion and still leaves the 2.00s
    # dispatch floor. Ample budgets keep the recovery reserve, while a
    # budget below the dispatch floor grants no poll and fails closed.
    assert abs(menu_identity_poll_slice_seconds(
        APP_VIEW_FINAL_SAMPLE_MIN_SECONDS,
        APP_VIEW_FINAL_SAMPLE_MIN_SECONDS,
        APP_VIEW_FINAL_SAMPLE_MIN_SECONDS - APP_VIEW_WARM_SNAPSHOT_CUSHION_SECONDS,
        MENU_NONOBSERVATION_COOLDOWN_SECONDS,
    ) - APP_VIEW_WARM_SNAPSHOT_CUSHION_SECONDS) < 0.001
    assert abs(menu_identity_poll_slice_seconds(
        2.65, APP_VIEW_FINAL_SAMPLE_MIN_SECONDS,
        APP_VIEW_FINAL_SAMPLE_MIN_SECONDS - APP_VIEW_WARM_SNAPSHOT_CUSHION_SECONDS,
        MENU_NONOBSERVATION_COOLDOWN_SECONDS,
    ) - APP_VIEW_WARM_SNAPSHOT_CUSHION_SECONDS) < 0.001
    assert abs(menu_identity_poll_slice_seconds(
        10.0, APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS,
        APP_VIEW_WARM_SNAPSHOT_MIN_SINGLE_DISPATCH_SECONDS,
        MENU_NONOBSERVATION_COOLDOWN_SECONDS,
    ) - 5.15) < 0.001
    assert menu_identity_poll_slice_seconds(
        1.99, APP_VIEW_FINAL_SAMPLE_MIN_SECONDS,
        APP_VIEW_FINAL_SAMPLE_MIN_SECONDS - APP_VIEW_WARM_SNAPSHOT_CUSHION_SECONDS,
        0.0,
    ) < 0.0
    for invalid_identity_budget in (
        (float("nan"), 2.20, 2.00, 0.45),
        (2.20, 2.00, 2.20, 0.45),
        (2.20, 2.20, 2.00, -0.01),
    ):
        try:
            menu_identity_poll_slice_seconds(*invalid_identity_budget)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid identity poll budget was accepted")
    for invalid_needed in (-1, 3, 1.0, True):
        try:
            menu_closed_proof_reserve_seconds(invalid_needed, True)
        except (TypeError, ValueError):
            pass
        else:
            raise AssertionError("menu closed proof reserve must reject invalid sample counts")
    try:
        menu_transition_observation_plan(4.50, previous_snapshot_verified=1)
    except TypeError:
        pass
    else:
        raise AssertionError("warm menu route must require a boolean verified-owner proof")
    for invalid_menu_budget in (float("nan"), float("inf"), -0.001):
        try:
            menu_transition_observation_plan(invalid_menu_budget)
        except ValueError:
            pass
        else:
            raise AssertionError("menu transition observation budget must reject non-finite/negative values")
    # #1289 spent 4.5s on UIA, then 2.558s on owner/readiness, leaving 2.942s:
    # below the exact 3.70s progress + result-read window. Starting app-owned
    # immediately preserves 7.442s for that same progress phase.
    legacy_menu_progress_remaining = 10.0 - 4.5 - 2.558
    direct_menu_progress_remaining = 10.0 - 2.558
    assert abs(legacy_menu_progress_remaining - 2.942) < 0.001
    assert app_view_snapshot_progress_timeout(legacy_menu_progress_remaining) is None
    assert app_view_snapshot_progress_timeout(direct_menu_progress_remaining) is not None
    assert ui_observation_plan(9.0, grace_available=False) == ("uiautomator", 0.0)
    assert ui_observation_plan(3.324, grace_available=True) == ("uiautomator-grace", 5.426)
    assert ui_observation_plan(3.324, grace_available=False) == ("unavailable", 0.0)

    # Emulator #1110 exact budget: a 5.908s direct app-view succeeds with 76
    # validated nodes, consuming 1.412s and leaving 4.496s. The successful fresh
    # owner-validated hierarchy advances the progress generation, so a second
    # bounded grace can fund the next full 8.75s UIAutomator cycle.
    assert ui_observation_plan(5.908, grace_available=False) == ("app-view", 0.0)
    assert ui_observation_app_view_progress_eligible(76) is True
    assert ui_observation_app_view_progress_eligible(0) is False
    assert ui_observation_app_view_progress_eligible(14, 0, True) is False
    assert ui_observation_app_view_progress_eligible(14, 5, True) is True
    progress_after_1110_snapshot = 16
    assert ui_observation_progress_grace_available(
        True, progress_after_1110_snapshot, 15, 2
    ) is True
    assert ui_observation_plan(4.496, grace_available=False) == ("unavailable", 0.0)
    route_1110, extension_1110 = ui_observation_plan(
        4.496,
        grace_available=ui_observation_progress_grace_available(
            True, progress_after_1110_snapshot, 15, 2
        ),
    )
    assert route_1110 == "uiautomator-grace"
    assert abs(extension_1110 - 4.254) < 0.001
    assert ui_observation_plan(4.496 + extension_1110, grace_available=False) == ("uiautomator", 0.0)
    # A zero-node or unchanged/non-progress observation must never mint another grant.
    assert ui_observation_progress_grace_available(True, 15, 15, 2) is False
    assert ui_observation_plan(5.107, grace_available=False) == ("unavailable", 0.0)
    extension_1104 = ui_observation_grace_seconds(5.107, grace_available=True)
    assert extension_1104 is not None and abs(extension_1104 - 3.643) < 0.001
    assert ui_observation_plan(5.107 + extension_1104, grace_available=False) == ("uiautomator", 0.0)
    assert ui_observation_plan(5.50, grace_available=False) == ("app-view", 0.0)
    assert ui_observation_plan(5.499, grace_available=False) == ("unavailable", 0.0)
    assert ui_observation_plan(8.75, grace_available=False) == ("uiautomator", 0.0)
    assert ui_observation_plan(8.749, grace_available=False) == ("app-view", 0.0)

    # Mutations execute only the production policy definitions. Fixture literals and
    # comments are intentionally outside this source region, so anchors identify
    # one live implementation site rather than echoing their own test strings.
    source = open(__file__, encoding="utf-8").read()
    fixture_boundary = "\ndef run_fixtures() -> int:\n"
    if source.count(fixture_boundary) != 1:
        raise AssertionError("run_fixtures boundary must match exactly once")
    policy_source = source.split(fixture_boundary, 1)[0]
    if not policy_source.endswith("\n"):
        raise AssertionError("production policy source boundary is incomplete")

    policy_mutations_rejected = []

    def policy_mutation(token, replacement, label):
        matches = policy_source.count(token)
        if matches != 1:
            locations = [
                str(index + 1) for index, line in enumerate(policy_source.splitlines())
                if token in line
            ]
            raise AssertionError(
                label + " mutation expected one live-policy match, got " + str(matches)
                + "; sourceLines=" + repr(locations)
                + "; anchor=" + repr(token)
            )
        changed = policy_source.replace(token, replacement, 1)
        if changed == policy_source or token in changed:
            raise AssertionError(label + " mutation did not uniquely alter policy source")
        namespace = {"__name__": "nqv_observation_mutation_" + label.replace(" ", "_")}
        exec(compile(changed, "<" + label + ">", "exec"), namespace, namespace)
        return namespace

    def policy_ast_mutation_return(
        function_name, guard_name, expected_expression, replacement_expression, label
    ):
        """Mutate one context-selected live Return expression, never a substring shared by branches."""
        tree = ast.parse(policy_source, filename="<live-observation-policy>")
        functions = [
            node for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == function_name
        ]
        if len(functions) != 1:
            raise AssertionError(
                label + " AST mutation expected one live function " + function_name
                + ", found " + str(len(functions))
            )
        function = functions[0]
        guard_indexes = [
            index for index, statement in enumerate(function.body)
            if isinstance(statement, ast.If)
            and isinstance(statement.test, ast.Name)
            and statement.test.id == guard_name
        ]
        if len(guard_indexes) != 1:
            raise AssertionError(
                label + " AST mutation expected one direct " + guard_name
                + " guard in " + function_name + ", found " + str(len(guard_indexes))
            )

        expected_node = ast.parse(expected_expression, mode="eval").body
        replacement_node = ast.parse(replacement_expression, mode="eval").body
        candidates = [
            (index, statement)
            for index, statement in enumerate(function.body)
            if index > guard_indexes[0]
            and isinstance(statement, ast.Return)
            and statement.value is not None
            and ast.dump(statement.value, include_attributes=False)
                == ast.dump(expected_node, include_attributes=False)
        ]
        if len(candidates) != 1:
            raise AssertionError(
                label + " AST mutation expected one direct fallback Return after "
                + guard_name + ", found " + str(len(candidates))
            )

        target = candidates[0][1].value
        lines = policy_source.splitlines(keepends=True)
        target_line = lines[target.lineno - 1]
        encoded_line = target_line.encode("utf-8")
        try:
            selected_source = encoded_line[target.col_offset:target.end_col_offset].decode("utf-8")
            char_start = len(encoded_line[:target.col_offset].decode("utf-8"))
            char_end = len(encoded_line[:target.end_col_offset].decode("utf-8"))
        except UnicodeDecodeError as error:
            raise AssertionError(label + " AST mutation source range split a UTF-8 character") from error
        if selected_source != expected_expression:
            raise AssertionError(
                label + " AST mutation selected unexpected source: " + repr(selected_source)
            )

        lines[target.lineno - 1] = (
            target_line[:char_start] + replacement_expression + target_line[char_end:]
        )
        changed = "".join(lines)
        if changed == policy_source:
            raise AssertionError(label + " AST mutation did not change production policy source")

        changed_tree = ast.parse(changed, filename="<" + label + ">")
        changed_functions = [
            node for node in changed_tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == function_name
        ]
        if len(changed_functions) != 1:
            raise AssertionError(label + " AST mutation changed function uniqueness")
        changed_function = changed_functions[0]
        changed_fallbacks = [
            statement for index, statement in enumerate(changed_function.body)
            if index > guard_indexes[0]
            and isinstance(statement, ast.Return)
            and statement.value is not None
            and ast.dump(statement.value, include_attributes=False)
                == ast.dump(replacement_node, include_attributes=False)
        ]
        if len(changed_fallbacks) != 1:
            raise AssertionError(
                label + " AST mutation did not replace exactly the selected fallback Return"
            )

        namespace = {"__name__": "nqv_observation_mutation_" + label.replace(" ", "_")}
        exec(compile(changed_tree, "<" + label + ">", "exec"), namespace, namespace)
        return namespace

    def policy_ast_mutation_if_test(
        function_name, expected_expression, replacement_expression, label
    ):
        """Mutate one direct If test and verify that exact AST slot, not a duplicate sibling."""
        tree = ast.parse(policy_source, filename="<live-observation-policy>")
        functions = [
            node for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == function_name
        ]
        if len(functions) != 1:
            raise AssertionError(
                label + " AST mutation expected one live function " + function_name
                + ", found " + str(len(functions))
            )
        function = functions[0]
        expected_node = ast.parse(expected_expression, mode="eval").body
        replacement_node = ast.parse(replacement_expression, mode="eval").body
        matches = [
            (index, node)
            for index, node in enumerate(function.body)
            if isinstance(node, ast.If)
            and ast.dump(node.test, include_attributes=False)
                == ast.dump(expected_node, include_attributes=False)
        ]
        if len(matches) != 1:
            raise AssertionError(
                label + " AST mutation expected one direct If test in "
                + function_name + ", found " + str(len(matches))
            )
        target_index, target_statement = matches[0]
        target = target_statement.test

        # CPython AST columns are UTF-8 byte offsets. Apply the complete span
        # against the encoded policy source, including multi-line expressions.
        encoded_source = policy_source.encode("utf-8")
        line_offsets = []
        offset = 0
        for line in policy_source.splitlines(keepends=True):
            line_offsets.append(offset)
            offset += len(line.encode("utf-8"))
        if (
            not hasattr(target, "lineno")
            or not hasattr(target, "end_lineno")
            or not hasattr(target, "col_offset")
            or not hasattr(target, "end_col_offset")
            or target.lineno < 1
            or target.end_lineno > len(line_offsets)
        ):
            raise AssertionError(label + " AST mutation target has an invalid source span")
        target_start = line_offsets[target.lineno - 1] + target.col_offset
        target_end = line_offsets[target.end_lineno - 1] + target.end_col_offset
        if target_start < 0 or target_end <= target_start or target_end > len(encoded_source):
            raise AssertionError(label + " AST mutation source byte span is invalid")
        selected_source = encoded_source[target_start:target_end].decode("utf-8")
        if selected_source != expected_expression:
            raise AssertionError(
                label + " AST mutation selected unexpected source: " + repr(selected_source)
            )

        changed_bytes = (
            encoded_source[:target_start]
            + replacement_expression.encode("utf-8")
            + encoded_source[target_end:]
        )
        changed = changed_bytes.decode("utf-8")
        if changed == policy_source:
            raise AssertionError(label + " AST mutation did not change production policy source")
        changed_tree = ast.parse(changed, filename="<" + label + ">")
        changed_functions = [
            node for node in changed_tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == function_name
        ]
        if len(changed_functions) != 1:
            raise AssertionError(label + " AST mutation changed function uniqueness")

        # Verify the selected direct If at its original body index. The
        # replacement expression may already occur in a sibling branch
        # (warm-owner -> cold-route), so counting all equal tests is invalid.
        target_statement.test = replacement_node
        expected_function_ast = ast.dump(function, include_attributes=False)
        changed_function = changed_functions[0]
        if ast.dump(changed_function, include_attributes=False) != expected_function_ast:
            raise AssertionError(
                label + " AST mutation changed more than the selected If test"
            )
        if (
            target_index >= len(changed_function.body)
            or not isinstance(changed_function.body[target_index], ast.If)
            or ast.dump(
                changed_function.body[target_index].test,
                include_attributes=False,
            ) != ast.dump(replacement_node, include_attributes=False)
        ):
            raise AssertionError(
                label + " AST mutation did not replace the exact selected If test"
            )

        namespace = {"__name__": "nqv_observation_mutation_" + label.replace(" ", "_")}
        exec(compile(changed_tree, "<" + label + ">", "exec"), namespace, namespace)
        return namespace

    def require_policy(condition, reason):
        if not condition:
            raise AssertionError(reason)

    def expect_policy_rejection(label, namespace, checker, expected_reason):
        try:
            checker(namespace)
        except AssertionError as rejection:
            if str(rejection) != expected_reason:
                raise AssertionError(
                    label + " mutation rejected for the wrong reason: " + str(rejection)
                ) from rejection
        else:
            raise AssertionError(label + " mutation escaped its policy contract checker")
        policy_mutations_rejected.append(label)

    mutated_menu_transition_uia = policy_mutation(
        'return ("app-view", 0.0)',
        'return ("uiautomator", 0.0)',
        "menu-transition-ui-automator-route",
    )
    menu_transition_route_reason = "menu transitions must use the deadline-bound app-owned snapshot, not UIAutomator"
    expect_policy_rejection(
        "menu-transition-ui-automator-route",
        mutated_menu_transition_uia,
        lambda policy: require_policy(
            policy["menu_transition_observation_plan"](10.0) == ("app-view", 0.0),
            menu_transition_route_reason,
        ),
        menu_transition_route_reason,
    )

    mutated_direct = policy_ast_mutation_if_test(
        "ui_observation_plan",
        "remaining >= APP_VIEW_DIRECT_FALLBACK_REQUIRED_SECONDS",
        "False",
        "direct-route",
    )
    direct_route_reason = (
        "#1086 6.797s observation must select a fresh app-view route after grace is spent"
    )
    expect_policy_rejection(
        "direct-route",
        mutated_direct,
        lambda policy: require_policy(
            policy["ui_observation_plan"](6.797, False) == ("app-view", 0.0),
            direct_route_reason,
        ),
        direct_route_reason,
    )

    mutated_menu_transition_floor = policy_ast_mutation_if_test(
        "menu_transition_observation_plan",
        "remaining >= APP_VIEW_DIRECT_FALLBACK_REQUIRED_SECONDS",
        "remaining >= APP_VIEW_FALLBACK_MINIMUM_SECONDS",
        "menu-transition-floor",
    )

    mutated_menu_warm_owner_gate = policy_ast_mutation_if_test(
        "menu_transition_observation_plan",
        "previous_snapshot_verified and remaining >= APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS",
        "remaining >= APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS",
        "menu-transition-warm-owner-gate",
    )
    menu_warm_owner_reason = (
        "a warm menu route requires a verified prior owner; an unverified 4.40s sample stays below the 5.50s cold gate"
    )
    expect_policy_rejection(
        "menu-transition-warm-owner-gate",
        mutated_menu_warm_owner_gate,
        lambda policy: require_policy(
            policy["menu_transition_observation_plan"](4.40, False) == ("unavailable", 0.0),
            menu_warm_owner_reason,
        ),
        menu_warm_owner_reason,
    )
    menu_transition_floor_reason = (
        "menu transitions must retain the 5.50s complete cold owner/marker window"
    )
    expect_policy_rejection(
        "menu-transition-floor",
        mutated_menu_transition_floor,
        lambda policy: require_policy(
            policy["menu_transition_observation_plan"](5.499, False) == ("unavailable", 0.0),
            menu_transition_floor_reason,
        ),
        menu_transition_floor_reason,
    )

    direct_budget = (
        "APP_VIEW_DIRECT_FALLBACK_REQUIRED_SECONDS = (\n"
        "    APP_VIEW_FALLBACK_MINIMUM_SECONDS\n"
        "    + UI_OBSERVATION_GRACE_CUSHION_SECONDS\n"
        ")"
    )
    mutated_direct_cushion = policy_mutation(
        direct_budget,
        "APP_VIEW_DIRECT_FALLBACK_REQUIRED_SECONDS = APP_VIEW_FALLBACK_MINIMUM_SECONDS",
        "direct-cushion",
    )
    direct_cushion_reason = (
        "5.25s must remain below the 5.50s direct app-view floor"
    )
    expect_policy_rejection(
        "direct-cushion",
        mutated_direct_cushion,
        lambda policy: require_policy(
            policy["ui_observation_plan"](5.25, False) == ("unavailable", 0.0),
            direct_cushion_reason,
        ),
        direct_cushion_reason,
    )

    mutated_attempt = policy_mutation(
        "UI_SNAPSHOT_MIN_ATTEMPT_SECONDS = LAUNCHER_MIN_ATTEMPT_SECONDS",
        "UI_SNAPSHOT_MIN_ATTEMPT_SECONDS = 3.0",
        "attempt-minimum",
    )
    attempt_reason = (
        "8.74s must remain below the complete 8.75s UIAutomator observation cycle"
    )
    expect_policy_rejection(
        "attempt-minimum",
        mutated_attempt,
        lambda policy: require_policy(
            policy["ui_observation_plan"](8.74, False) == ("app-view", 0.0),
            attempt_reason,
        ),
        attempt_reason,
    )

    mutated_fallback = policy_mutation(
        "APP_VIEW_FALLBACK_MINIMUM_SECONDS = 5.0",
        "APP_VIEW_FALLBACK_MINIMUM_SECONDS = 4.75",
        "fallback-minimum",
    )
    fallback_reason = "app-view fallback must reserve the full 5.00s owner-plus-marker window"
    expect_policy_rejection(
        "fallback-minimum",
        mutated_fallback,
        lambda policy: require_policy(
            not policy["app_view_fallback_budget_ready"](4.9),
            fallback_reason,
        ),
        fallback_reason,
    )

    mutated_cushion = policy_mutation(
        "UI_OBSERVATION_GRACE_CUSHION_SECONDS = 0.5",
        "UI_OBSERVATION_GRACE_CUSHION_SECONDS = 0.0",
        "cushion-minimum",
    )
    cushion_reason = "one-shot observation grace must retain its 0.50s cushion"
    expect_policy_rejection(
        "cushion-minimum",
        mutated_cushion,
        lambda policy: require_policy(
            abs(policy["UI_OBSERVATION_GRACE_MAX_SECONDS"] - 8.75) < 0.001,
            cushion_reason,
        ),
        cushion_reason,
    )

    mutated_marker = policy_mutation(
        "APP_VIEW_MARKER_READ_MINIMUM_SECONDS = 2.75",
        "APP_VIEW_MARKER_READ_MINIMUM_SECONDS = 2.5",
        "marker-minimum",
    )
    marker_reason = "app-view marker read must reserve at least 2.75s"
    expect_policy_rejection(
        "marker-minimum",
        mutated_marker,
        lambda policy: require_policy(
            not policy["app_view_marker_budget_ready"](2.6),
            marker_reason,
        ),
        marker_reason,
    )

    mutated_owner_probe_cap = policy_mutation(
        "started + APP_VIEW_OWNER_PROBE_MAX_SECONDS",
        "started + APP_VIEW_MARKER_READ_MINIMUM_SECONDS",
        "owner-probe-cumulative-cap",
    )
    owner_probe_cap_reason = "owner probe must remain capped at two cumulative seconds"
    expect_policy_rejection(
        "owner-probe-cumulative-cap",
        mutated_owner_probe_cap,
        lambda policy: require_policy(
            abs(policy["app_view_owner_probe_deadline"](100.0, 106.0) - 102.0) < 0.001,
            owner_probe_cap_reason,
        ),
        owner_probe_cap_reason,
    )

    mutated_owner_probe_marker = policy_mutation(
        "deadline - reserve",
        "deadline",
        "owner-probe-marker-reserve",
    )
    owner_probe_marker_reason = (
        "cold owner probe must preserve its default 2.75s independent marker-read reserve"
    )
    expect_policy_rejection(
        "owner-probe-marker-reserve",
        mutated_owner_probe_marker,
        lambda policy: require_policy(
            abs(policy["app_view_owner_probe_deadline"](100.0, 104.0) - 101.25) < 0.001,
            owner_probe_marker_reason,
        ),
        owner_probe_marker_reason,
    )

    # A warm route supplies 4.40s explicitly; replacing the caller reserve with
    # the cold 2.75s default must be rejected by an exact, discriminating boundary.
    mutated_owner_probe_warm_reserve = policy_mutation(
        "deadline - reserve",
        "deadline - APP_VIEW_MARKER_READ_MINIMUM_SECONDS",
        "owner-probe-warm-reserve",
    )
    owner_probe_warm_reserve_reason = (
        "warm owner probe must honor the caller's exact 4.40s snapshot reserve, "
        "not fall back to the cold 2.75s marker reserve"
    )
    expect_policy_rejection(
        "owner-probe-warm-reserve",
        mutated_owner_probe_warm_reserve,
        lambda policy: require_policy(
            abs(
                policy["app_view_owner_probe_deadline"](
                    100.0, 105.5, result_read_reserve_seconds=4.40
                ) - 101.10
            ) < 0.001,
            owner_probe_warm_reserve_reason,
        ),
        owner_probe_warm_reserve_reason,
    )

    mutated_owner_probe_attempt_cap = policy_mutation(
        "APP_VIEW_OWNER_PROBE_ATTEMPT_MAX_SECONDS = 0.90",
        "APP_VIEW_OWNER_PROBE_ATTEMPT_MAX_SECONDS = 1.90",
        "owner-probe-attempt-cap",
    )
    owner_probe_attempt_cap_reason = "each foreground-owner ADB attempt must be capped at 0.90s"
    expect_policy_rejection(
        "owner-probe-attempt-cap", mutated_owner_probe_attempt_cap,
        lambda policy: require_policy(
            abs(policy["app_view_owner_probe_attempt_timeout"](2.0, 2) - 0.90) < 0.001,
            owner_probe_attempt_cap_reason,
        ),
        owner_probe_attempt_cap_reason,
    )

    mutated_owner_probe_early_stop = policy_mutation(
        "APP_VIEW_OWNER_PROBE_MAX_ATTEMPTS = 12",
        "APP_VIEW_OWNER_PROBE_MAX_ATTEMPTS = 2",
        "owner-probe-early-stop",
    )
    owner_probe_early_stop_reason = (
        "fast Activity handoff polling must allow up to 12 one-shot reads inside the existing 2s cap"
    )
    expect_policy_rejection(
        "owner-probe-early-stop", mutated_owner_probe_early_stop,
        lambda policy: require_policy(
            policy["APP_VIEW_OWNER_PROBE_MAX_ATTEMPTS"] == 12,
            owner_probe_early_stop_reason,
        ),
        owner_probe_early_stop_reason,
    )

    mutated_owner_probe_attempt_overflow = policy_mutation(
        "APP_VIEW_OWNER_PROBE_MAX_ATTEMPTS = 12",
        "APP_VIEW_OWNER_PROBE_MAX_ATTEMPTS = 13",
        "owner-probe-attempt-overflow",
    )
    owner_probe_attempt_overflow_reason = (
        "foreground-owner polling must reject an attempt cap above 12"
    )
    expect_policy_rejection(
        "owner-probe-attempt-overflow", mutated_owner_probe_attempt_overflow,
        lambda policy: require_policy(
            policy["APP_VIEW_OWNER_PROBE_MAX_ATTEMPTS"] == 12,
            owner_probe_attempt_overflow_reason,
        ),
        owner_probe_attempt_overflow_reason,
    )

    mutated_owner_probe_retry_backoff = policy_mutation(
        "APP_VIEW_OWNER_PROBE_RETRY_BACKOFF_SECONDS = 0.10",
        "APP_VIEW_OWNER_PROBE_RETRY_BACKOFF_SECONDS = 0.0",
        "owner-probe-retry-backoff",
    )
    owner_probe_retry_backoff_reason = "foreground-owner retry must reserve the fixed 0.10s backoff"
    expect_policy_rejection(
        "owner-probe-retry-backoff", mutated_owner_probe_retry_backoff,
        lambda policy: require_policy(
            abs(policy["app_view_owner_probe_attempt_timeout"](0.95, 2) - 0.85) < 0.001,
            owner_probe_retry_backoff_reason,
        ),
        owner_probe_retry_backoff_reason,
    )

    mutated_snapshot_result_reserve = policy_mutation(
        "APP_VIEW_SNAPSHOT_RESULT_READ_RESERVE_SECONDS = 1.25",
        "APP_VIEW_SNAPSHOT_RESULT_READ_RESERVE_SECONDS = 0.75",
        "snapshot-progress-result-read-reserve",
    )
    snapshot_reserve_reason = "app-view snapshot progress must preserve the full 1.25s result-read reserve"
    expect_policy_rejection(
        "snapshot-progress-result-read-reserve",
        mutated_snapshot_result_reserve,
        lambda policy: require_policy(
            abs(policy["app_view_snapshot_progress_timeout"](3.70) - 2.45) < 0.001,
            snapshot_reserve_reason,
        ),
        snapshot_reserve_reason,
    )

    mutated_snapshot_start_window = policy_mutation(
        "APP_VIEW_SNAPSHOT_MAIN_LOOPER_START_SECONDS = 2.20",
        "APP_VIEW_SNAPSHOT_MAIN_LOOPER_START_SECONDS = 2.00",
        "snapshot-progress-main-looper-window",
    )
    snapshot_start_reason = "app-view snapshot progress must preserve the 2.20s app Main-Looper watchdog plus poll tail"
    expect_policy_rejection(
        "snapshot-progress-main-looper-window",
        mutated_snapshot_start_window,
        lambda policy: require_policy(
            policy["app_view_snapshot_progress_timeout"](3.699) is None,
            snapshot_start_reason,
        ),
        snapshot_start_reason,
    )

    retry_progress_fixture = {
        "requestId": "nqv-view-1647582715532",
        "kind": "ui-tree",
        "state": "write-failed",
        "detail": (
            "main-looper-start-deadline-exceeded; timeoutMs=2200; queuedForMs=2204; "
            "activityResumed=true; mainThreadState=RUNNABLE; "
            "mainThreadStack=android.graphics.HardwareRenderer.nSyncAndDrawFrame:-2"
        ),
        "callbackEvent": "none",
        "callbackStartedAtElapsedRealtimeMs": None,
        "activity": "PrivateActivity",
        "activityInstanceId": 152512937,
        "activityResumed": True,
        "activityForeground": True,
        "activityInBackground": False,
        "activityFinishing": False,
        "activityDestroyed": False,
        "activityLifecycleGeneration": 1,
        "activityOwnerStateSequence": 30,
        "uiStateRevision": 22,
        "processId": 18496,
        "processName": "vn.nongquangvinh.nqvbrowser:private",
        "processInstanceId": "359ef2e0-8fe4-4972-b7ee-5c1d8c2fdd04",
    }
    retry_readiness_fixture = {
        "accepted": True,
        "pid": 18496,
        "activityInstanceId": 152512937,
        "processInstanceId": "359ef2e0-8fe4-4972-b7ee-5c1d8c2fdd04",
    }
    retry_policy_args = (
        retry_progress_fixture, retry_readiness_fixture, "PrivateActivity",
        "vn.nongquangvinh.nqvbrowser:private", 2.918,
    )
    assert APP_VIEW_SNAPSHOT_RETRY_RESULT_READ_RESERVE_SECONDS == 0.25
    assert APP_VIEW_SNAPSHOT_RETRY_DISPATCH_RESERVE_SECONDS == 0.20
    assert app_view_snapshot_retry_dispatch_timeout(2.918) == 0.20
    assert app_view_snapshot_retry_dispatch_timeout(0.45) == 0.20
    assert abs(app_view_snapshot_retry_dispatch_timeout(0.349) - 0.099) < 0.001
    assert app_view_snapshot_retry_dispatch_timeout(0.30) is None
    assert app_view_snapshot_retry_receipt_timeout(0.25) == 0.25
    assert abs(app_view_snapshot_retry_receipt_timeout(0.08) - 0.08) < 0.001
    assert app_view_snapshot_retry_receipt_timeout(0.05) is None
    assert app_view_snapshot_start_stall_retry_allowed(*retry_policy_args)
    assert not app_view_snapshot_start_stall_retry_allowed(
        *retry_policy_args[:4], 2.899
    ), "retry must not borrow time from the original transition deadline"
    assert not app_view_snapshot_start_stall_retry_allowed(
        *retry_policy_args, retry_count=1
    ), "only one exact-cause retry is allowed"
    wrong_retry_owner = dict(retry_progress_fixture, activity="MainActivity")
    assert not app_view_snapshot_start_stall_retry_allowed(
        wrong_retry_owner, retry_readiness_fixture, "PrivateActivity",
        "vn.nongquangvinh.nqvbrowser:private", 2.918
    )
    wrong_retry_process = dict(retry_progress_fixture, processName="vn.nongquangvinh.nqvbrowser")
    assert not app_view_snapshot_start_stall_retry_allowed(
        wrong_retry_process, retry_readiness_fixture, "PrivateActivity",
        "vn.nongquangvinh.nqvbrowser:private", 2.918
    )
    wrong_retry_pid = dict(retry_progress_fixture, processId=18495)
    assert not app_view_snapshot_start_stall_retry_allowed(
        wrong_retry_pid, retry_readiness_fixture, "PrivateActivity",
        "vn.nongquangvinh.nqvbrowser:private", 2.918
    )
    wrong_retry_activity_instance = dict(retry_progress_fixture, activityInstanceId=152512938)
    assert not app_view_snapshot_start_stall_retry_allowed(
        wrong_retry_activity_instance, retry_readiness_fixture, "PrivateActivity",
        "vn.nongquangvinh.nqvbrowser:private", 2.918
    )
    wrong_retry_generation = dict(retry_progress_fixture, processInstanceId="stale-generation")
    assert not app_view_snapshot_start_stall_retry_allowed(
        wrong_retry_generation, retry_readiness_fixture, "PrivateActivity",
        "vn.nongquangvinh.nqvbrowser:private", 2.918
    )
    no_longer_rendering = dict(
        retry_progress_fixture,
        detail="main-looper-start-deadline-exceeded; mainThreadStack=android.view.View.draw",
    )
    assert not app_view_snapshot_start_stall_retry_allowed(
        no_longer_rendering, retry_readiness_fixture, "PrivateActivity",
        "vn.nongquangvinh.nqvbrowser:private", 2.918
    )
    callback_started = dict(
        retry_progress_fixture, callbackEvent="started",
        callbackStartedAtElapsedRealtimeMs=1647582714000,
    )
    assert not app_view_snapshot_start_stall_retry_allowed(
        callback_started, retry_readiness_fixture, "PrivateActivity",
        "vn.nongquangvinh.nqvbrowser:private", 2.918
    )
    background_retry = dict(retry_progress_fixture, activityForeground=False)
    assert not app_view_snapshot_start_stall_retry_allowed(
        background_retry, retry_readiness_fixture, "PrivateActivity",
        "vn.nongquangvinh.nqvbrowser:private", 2.918
    )

    mutated_progress_evidence = policy_mutation(
        "progress_count > progress_count_at_last_grant",
        "progress_count >= progress_count_at_last_grant",
        "progress-evidence",
    )
    progress_evidence_reason = "a repeated section grace must require a new observed progress generation"
    expect_policy_rejection(
        "progress-evidence", mutated_progress_evidence,
        lambda policy: require_policy(
            not policy["ui_observation_progress_grace_available"](True, 0, 0, 1),
            progress_evidence_reason,
        ), progress_evidence_reason,
    )

    mutated_app_view_empty = policy_ast_mutation_return(
        "ui_observation_app_view_progress_eligible",
        "require_web_dom",
        "node_count > 0",
        "node_count >= 0",
        "app-view-empty-progress",
    )
    app_view_empty_reason = "empty app-view hierarchy must not advance observation progress"
    expect_policy_rejection(
        "app-view-empty-progress",
        mutated_app_view_empty,
        lambda policy: require_policy(
            not policy["ui_observation_app_view_progress_eligible"](0),
            app_view_empty_reason,
        ),
        app_view_empty_reason,
    )

    mutated_app_view_dom = policy_mutation(
        "return node_count > 0 and web_dom_node_count > 0",
        "return node_count > 0",
        "app-view-required-dom",
    )
    app_view_dom_reason = "native-only app-view snapshot must not advance a WebView-DOM observation"
    expect_policy_rejection(
        "app-view-required-dom",
        mutated_app_view_dom,
        lambda policy: require_policy(
            not policy["ui_observation_app_view_progress_eligible"](14, 0, True),
            app_view_dom_reason,
        ),
        app_view_dom_reason,
    )

    mutated_progress_cap = policy_mutation(
        "progress_grants_used < max_progress_grants",
        "progress_grants_used <= max_progress_grants",
        "progress-grant-cap",
    )
    progress_cap_reason = "progress-based observation grace must stop at its per-section grant cap"
    expect_policy_rejection(
        "progress-grant-cap", mutated_progress_cap,
        lambda policy: require_policy(
            not policy["ui_observation_progress_grace_available"](
                True, 21, 20, policy["MAX_PROGRESS_GRACE_GRANTS_PER_SECTION"]
            ), progress_cap_reason,
        ), progress_cap_reason,
    )

    mutated_launcher_reserve = policy_mutation(
        "reserve = (\n        LAUNCHER_RETRY_RECOVERY_RESERVE_SECONDS\n        if attempts_remaining > 1\n        else LAUNCHER_FINAL_RECHECK_RESERVE_SECONDS\n    )",
        "reserve = 0.0",
        "launcher-recovery-reserve",
    )
    launcher_reserve_reason = "launcher dump must reserve recovery and final recheck budget"
    expect_policy_rejection(
        "launcher-recovery-reserve", mutated_launcher_reserve,
        lambda policy: require_policy(
            policy["launcher_attempt_timeout"](6.5, 2) is None
            and policy["launcher_attempt_timeout"](2.695, 1) is None,
            launcher_reserve_reason,
        ), launcher_reserve_reason,
    )

    mutated_launcher_input = policy_mutation(
        "if not input_focus:",
        "if False:",
        "launcher-input-focus",
    )
    launcher_input_reason = "missing InputDispatcher focus owner must block launcher observation"
    expect_policy_rejection(
        "launcher-input-focus", mutated_launcher_input,
        lambda policy: require_policy(
            policy["launcher_observation_readiness"](
                launcher_package="com.google.android.apps.nexuslauncher",
                adb_state="device", launcher_pid="4730",
                activity_dump="topResumedActivity=com.google.android.apps.nexuslauncher/.NexusLauncherActivity",
                window_dump="mCurrentFocus=Window{aa u0 com.google.android.apps.nexuslauncher/.NexusLauncherActivity}\n"
                    "mFocusedApp=ActivityRecord{aa u0 com.google.android.apps.nexuslauncher/.NexusLauncherActivity}",
                input_dump="DispatchEnabled: 1\nDispatchFrozen: 0\nTouchStatesByDisplay: 0: <no touched windows>",
                uiautomator_probe_returncode=0, uiautomator_probe_output="/system/bin/uiautomator",
            )[0] != "ready",
            launcher_input_reason,
        ), launcher_input_reason,
    )

    mutated_launcher_hierarchy = policy_mutation(
        "if launcher_package not in node_packages:",
        "if False:",
        "launcher-hierarchy-owner",
    )
    launcher_hierarchy_reason = "foreign or stale launcher hierarchy must not pass owner validation"
    expect_policy_rejection(
        "launcher-hierarchy-owner", mutated_launcher_hierarchy,
        lambda policy: require_policy(
            policy["classify_launcher_hierarchy_payload"](
                payload_bytes=1024, root_tag="hierarchy", child_count=2,
                launcher_package="com.google.android.apps.nexuslauncher",
                node_packages=["com.android.systemui"],
            ) == "foreign-or-stale-hierarchy",
            launcher_hierarchy_reason,
        ), launcher_hierarchy_reason,
    )

    mutated_ps_binding = policy_mutation(
        """            command = " ".join(fields[command_column:])
            if _launcher_process_name_matches(command, launcher_package):
                launcher_pids.add(pid)""",
        """            command = " ".join(fields[command_column:])
            if False:
                launcher_pids.add(pid)""",
        "launcher-ps-process-match",
    )
    ps_binding_reason = "API 37 ps command columns must corroborate a live launcher PID"
    expect_policy_rejection(
        "launcher-ps-process-match", mutated_ps_binding,
        lambda policy: require_policy(
            policy["resolve_launcher_process_identity"](
                launcher_package=launcher_pkg_fixture,
                pidof_output="", pidof_returncode=1,
                activity_manager_dump=(
                    "ProcessRecord{aa 4730:com.google.android.apps.nexuslauncher/u0a180}"
                ),
                ps_dump="PID ARGS\n4730 com.google.android.apps.nexuslauncher\n",
            )["status"] == "ready",
            ps_binding_reason,
        ), ps_binding_reason,
    )

    mutated_pidof_conflict = policy_mutation(
        "if pidof_pids and candidates and pidof_pids.isdisjoint(candidates):",
        "if False:",
        "launcher-pidof-conflict",
    )
    pidof_conflict_reason = "a stale pidof PID must not override a different live ActivityManager/ps PID"
    expect_policy_rejection(
        "launcher-pidof-conflict", mutated_pidof_conflict,
        lambda policy: require_policy(
            policy["resolve_launcher_process_identity"](
                launcher_package=launcher_pkg_fixture,
                pidof_output="4730", pidof_returncode=0,
                activity_manager_dump=(
                    "ProcessRecord{bb 5002:com.google.android.apps.nexuslauncher/u0a180}"
                ),
                ps_dump="PID ARGS\n5002 com.google.android.apps.nexuslauncher\n",
            )["status"] == "launcher-process-evidence-conflict",
            pidof_conflict_reason,
        ), pidof_conflict_reason,
    )

    mutated_snapshot_retry_cap = policy_mutation(
        "if retry_count != 0:",
        "if False:",
        "snapshot-retry-one-only",
    )
    snapshot_retry_cap_reason = "a second HWUI snapshot retry must be rejected"
    expect_policy_rejection(
        "snapshot-retry-one-only", mutated_snapshot_retry_cap,
        lambda policy: require_policy(
            not policy["app_view_snapshot_start_stall_retry_allowed"](
                retry_progress_fixture, retry_readiness_fixture, "PrivateActivity",
                "vn.nongquangvinh.nqvbrowser:private", 2.918, retry_count=1
            ),
            snapshot_retry_cap_reason,
        ), snapshot_retry_cap_reason,
    )

    mutated_snapshot_retry_cause = policy_mutation(
        'if "HardwareRenderer.nSyncAndDrawFrame" not in detail:',
        "if False:",
        "snapshot-retry-render-cause",
    )
    snapshot_retry_cause_reason = "a non-HWUI failure must not enter render-stall retry"
    no_renderer_stack = dict(
        retry_progress_fixture,
        detail="main-looper-start-deadline-exceeded; mainThreadStack=android.view.View.draw",
    )
    expect_policy_rejection(
        "snapshot-retry-render-cause", mutated_snapshot_retry_cause,
        lambda policy: require_policy(
            not policy["app_view_snapshot_start_stall_retry_allowed"](
                no_renderer_stack, retry_readiness_fixture, "PrivateActivity",
                "vn.nongquangvinh.nqvbrowser:private", 2.918
            ),
            snapshot_retry_cause_reason,
        ), snapshot_retry_cause_reason,
    )

    mutated_snapshot_retry_owner = policy_mutation(
        'if progress.get("processInstanceId") != readiness.get("processInstanceId"):',
        "if False:",
        "snapshot-retry-owner-generation",
    )
    snapshot_retry_owner_reason = "a retry must remain bound to the exact readiness process generation"
    stale_generation = dict(retry_progress_fixture, processInstanceId="stale-generation")
    expect_policy_rejection(
        "snapshot-retry-owner-generation", mutated_snapshot_retry_owner,
        lambda policy: require_policy(
            not policy["app_view_snapshot_start_stall_retry_allowed"](
                stale_generation, retry_readiness_fixture, "PrivateActivity",
                "vn.nongquangvinh.nqvbrowser:private", 2.918
            ),
            snapshot_retry_owner_reason,
        ), snapshot_retry_owner_reason,
    )

    mutated_snapshot_retry_dispatch_reserve = policy_mutation(
        "dispatch_budget = remaining - APP_VIEW_SNAPSHOT_RETRY_RESULT_READ_RESERVE_SECONDS",
        "dispatch_budget = remaining",
        "snapshot-retry-dispatch-read-reserve",
    )
    snapshot_retry_dispatch_reserve_reason = (
        "render-stall retry dispatch must preserve the same-nonce receipt-read reserve"
    )
    expect_policy_rejection(
        "snapshot-retry-dispatch-read-reserve",
        mutated_snapshot_retry_dispatch_reserve,
        lambda policy: require_policy(
            policy["app_view_snapshot_retry_dispatch_timeout"](0.30) is None,
            snapshot_retry_dispatch_reserve_reason,
        ),
        snapshot_retry_dispatch_reserve_reason,
    )

    expected_mutations = {
        "direct-route", "direct-cushion", "attempt-minimum",
        "fallback-minimum", "cushion-minimum", "marker-minimum",
        "progress-evidence", "progress-grant-cap", "app-view-empty-progress",
        "app-view-required-dom", "launcher-recovery-reserve", "launcher-input-focus", "launcher-hierarchy-owner",
        "launcher-ps-process-match", "launcher-pidof-conflict",
        "owner-probe-cumulative-cap", "owner-probe-marker-reserve",
        "owner-probe-warm-reserve", "owner-probe-attempt-cap", "owner-probe-early-stop",
        "owner-probe-attempt-overflow", "owner-probe-retry-backoff",
        "snapshot-progress-result-read-reserve", "snapshot-progress-main-looper-window",
        "snapshot-retry-one-only", "snapshot-retry-render-cause", "snapshot-retry-owner-generation",
        "snapshot-retry-dispatch-read-reserve",
        "menu-transition-ui-automator-route", "menu-transition-floor",
        "menu-transition-warm-owner-gate",
    }
    if set(policy_mutations_rejected) != expected_mutations or len(policy_mutations_rejected) != 31:
        raise AssertionError(
            "policy mutation coverage incomplete: " + repr(policy_mutations_rejected)
        )

    # Measured #1018/#1145: the two dumps are capped at 4s each. A slow first
    # timeout is followed by bounded cleanup/readiness recheck, then a real
    # second attempt; the final attempt still leaves 1s for state diagnostics.
    first_allowance = launcher_attempt_timeout(12.0, 2)
    assert first_allowance == 4.0 and first_allowance >= 2.359 + 0.5
    remaining = 12.0
    attempts_remaining = 2
    observations = iter((("first-dump-timeout", 4.0), ("valid-hierarchy", 2.1)))
    outcomes = []
    for _ in range(2):
        allowance = launcher_attempt_timeout(remaining, attempts_remaining)
        assert allowance is not None
        outcome, elapsed = next(observations)
        assert elapsed <= allowance
        outcomes.append(outcome)
        remaining -= elapsed
        attempts_remaining -= 1
        if attempts_remaining:
            remaining -= 2.0  # bounded worker cleanup + full identity/focus/input recheck
            remaining -= LAUNCHER_RETRY_BACKOFF_SECONDS[0]
    assert outcomes == ["first-dump-timeout", "valid-hierarchy"]
    assert attempts_remaining == 0
    assert remaining >= LAUNCHER_FINAL_RECHECK_RESERVE_SECONDS

    # Persistent failures use exactly two attempts; no third nominal attempt is
    # advertised or silently starved, and no valid hierarchy is ever fabricated.
    remaining = 12.0
    attempts_remaining = 2
    failures = 0
    for elapsed in (4.0, 3.5):
        allowance = launcher_attempt_timeout(remaining, attempts_remaining)
        assert allowance is not None and elapsed <= allowance
        failures += 1
        remaining -= elapsed
        attempts_remaining -= 1
        if attempts_remaining:
            remaining -= LAUNCHER_RETRY_RECOVERY_RESERVE_SECONDS
    assert failures == 2 and attempts_remaining == 0
    assert remaining >= LAUNCHER_FINAL_RECHECK_RESERVE_SECONDS

    drawer_resources = [
        "com.google.android.apps.nexuslauncher:id/apps_view",
        "com.google.android.apps.nexuslauncher:id/apps_recycler_view",
    ]
    workspace_resources = [
        "com.google.android.apps.nexuslauncher:id/workspace",
        "com.google.android.apps.nexuslauncher:id/hotseat",
    ]
    packages = [launcher_pkg_fixture, launcher_pkg_fixture]
    assert classify_launcher_hierarchy(
        launcher_package=launcher_pkg_fixture,
        node_packages=packages,
        resource_ids=workspace_resources,
        visible_text="Search",
    ) == "home"
    assert launcher_drawer_outcome("home", 1) == "retry-gesture"
    assert launcher_drawer_outcome("home", 2) == "drawer-not-open"

    assert classify_launcher_hierarchy(
        launcher_package=launcher_pkg_fixture,
        node_packages=packages,
        resource_ids=drawer_resources,
        visible_text="Search apps",
    ) == "app-drawer"
    assert launcher_drawer_outcome("app-drawer", 2) == "target-not-found"
    assert launcher_drawer_outcome("app-drawer-target-visible", 1) == "pass"
    assert launcher_drawer_outcome("unknown", 1) == "observation-unavailable"
    assert classify_launcher_hierarchy(
        launcher_package=launcher_pkg_fixture,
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

    owner_started = 100.0
    if abs(app_view_owner_probe_deadline(owner_started, 106.0) - 102.0) > 0.001:
        raise AssertionError("cold owner discovery must retain its two-second cap and marker reserve")
    if abs(
        app_view_owner_probe_deadline(
            owner_started, 107.35,
            result_read_reserve_seconds=APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS,
        ) - 102.0
    ) > 0.001:
        raise AssertionError("warm owner discovery must preserve the exact 4.40s follow-up reserve")
    if abs(app_view_owner_probe_deadline(owner_started, 104.0) - 101.25) > 0.001:
        raise AssertionError("owner discovery must stop before the independent 2.75s marker window")
    if abs(app_view_owner_probe_deadline(owner_started, 102.0) - owner_started) > 0.001:
        raise AssertionError("owner discovery must not start when the marker window cannot fit")
    if abs(app_view_snapshot_progress_timeout(3.78) - 2.53) > 0.001:
        raise AssertionError("3.78s remaining must preserve 2.20s start + 250ms poll tail + 1.25s result read")
    if abs(app_view_snapshot_progress_timeout(3.70) - 2.45) > 0.001:
        raise AssertionError("exact snapshot progress boundary must retain 2.45s for progress")
    if app_view_snapshot_progress_timeout(3.699) is not None:
        raise AssertionError("insufficient snapshot progress/read budget must fail closed")
    if abs(app_view_snapshot_progress_timeout(20.0) - 16.0) > 0.001:
        raise AssertionError("snapshot progress timeout must keep its 16s cap")
    if abs(app_view_snapshot_progress_timeout(5.95, 3.5) - 2.45) > 0.001:
        raise AssertionError("visual DOM path must preserve its separate 3.5s result reserve")
    if app_view_snapshot_progress_timeout(5.949, 3.5) is not None:
        raise AssertionError("visual DOM path must fail closed below its complete progress window")
    for invalid_remaining, invalid_reserve in (
        (float("nan"), 1.25), (3.78, float("inf")), (-1.0, 1.25), (3.78, -1.0),
    ):
        try:
            app_view_snapshot_progress_timeout(invalid_remaining, invalid_reserve)
        except ValueError:
            pass
        else:
            raise AssertionError("snapshot progress budgets must reject non-finite or negative values")

    for invalid_started, invalid_deadline, invalid_reserve in (
        (float("nan"), 106.0, APP_VIEW_MARKER_READ_MINIMUM_SECONDS),
        (100.0, float("inf"), APP_VIEW_MARKER_READ_MINIMUM_SECONDS),
        (-1.0, 106.0, APP_VIEW_MARKER_READ_MINIMUM_SECONDS),
        (100.0, -1.0, APP_VIEW_MARKER_READ_MINIMUM_SECONDS),
        (100.0, 106.0, float("nan")),
        (100.0, 106.0, float("inf")),
        (100.0, 106.0, -0.1),
    ):
        try:
            app_view_owner_probe_deadline(
                invalid_started, invalid_deadline,
                result_read_reserve_seconds=invalid_reserve,
            )
        except ValueError:
            pass
        else:
            raise AssertionError("owner probe deadlines/reserves must reject non-finite or negative values")

    def unbounded_owner_probe_mutation(started_at, fallback_deadline):
        return max(
            float(started_at),
            float(fallback_deadline) - APP_VIEW_MARKER_READ_MINIMUM_SECONDS,
        )

    if unbounded_owner_probe_mutation(owner_started, 106.0) <= (
        owner_started + APP_VIEW_OWNER_PROBE_MAX_SECONDS
    ):
        raise AssertionError("unbounded owner-probe mutation did not exceed its two-second cap")
    print(
        "[ui-observation-policy] PASS cumulative owner probe <=2.00s; "
        "fast-Activity-transition-poll=11/12; persistent-no-owner-fail-closed; "
        "cold marker reserve=2.75s and explicit warm snapshot reserve=4.40s preserved; early-stop and overflow mutations rejected",
        flush=True,
    )

    validate_launcher_readiness_contract()

    print(
        "PASS: UI observations allocate only attempts that fit; #1042 budgets 2.089s/0.223s/0.036s; #1071 reserves 3.25s UIA + 5s app-view + 0.5s cushion "
        "receive one bounded section grace or TIMEOUT_UI_OBSERVATION; fallback preserves a "
        "separate 5s owner+marker window; zero hierarchy cannot become FAIL_ASSERT; "
        "valid-hierarchy assertion failures remain FAIL_ASSERT; "
        "launcher two-attempt/4s reserve + final-state recheck; "
        "launcher ANR/dialog/input/PID/worker/hierarchy fail-closed; "
        "launcher-observation=two-consecutive-identical-PID-owner-focus-input-samples; "
        "launcher/app-owned fallback and transport/ANR classifications remain strict; "
        "policy-mutations=31/31 exact-live-policy-match/correct-contract-rejection; "
        "section-progress-grace=requires-new-scroll-proof/capped-at-20",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(run_fixtures())
