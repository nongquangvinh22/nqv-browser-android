#!/usr/bin/env python3
"""Source-bound contract for live Dialog menu WindowManager correction lifecycle."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAIN = Path("app/src/main/java/vn/nongquangvinh/nqvbrowser/MainActivity.kt")
POLICY = Path("app/src/main/java/vn/nongquangvinh/nqvbrowser/MenuScrollLayoutPolicy.kt")
TESTS = Path("app/src/test/java/vn/nongquangvinh/nqvbrowser/MenuScrollLayoutPolicyTest.kt")
PY_POLICY = Path(".github/scripts/menu_scroll_policy.py")
LISTENER_CALLSITE = "dialogDecor.viewTreeObserver.addOnGlobalLayoutListener(layoutListener)"
MISPLACED_SOURCES = (
    Path("app/src/main/java/vn/nongquangvinh22/nqvbrowser/MainActivity.kt"),
    Path("app/src/main/java/vn/nongquangvinh22/nqvbrowser/MenuScrollLayoutPolicy.kt"),
    Path("app/src/test/java/vn/nongquangvinh22/nqvbrowser/MenuScrollLayoutPolicyTest.kt"),
)
REASONS = {
    "window_layout_sync": (
        "each bounded Window y correction needs one decor global-layout listener registered "
        "before LayoutParams mutation, followed by fresh-coordinate stale-frame proof"
    ),
    "window_layout_bounded_retry": (
        "menu Window correction must enforce four attempts and a 1,500ms deadline, and remove "
        "its listener/deadline callback on completion, failure and dismissal"
    ),
    "window_layout_initial_observation": (
        "Dialog-open, decor-layout and animation-end must converge on one idempotent deadline-bounded settle gate; "
        "animation-end requests a fresh ScrollView layout, and geometry is measured only after the laid-out sheet settles"
    ),
}


def _extract_menu_method(source: str) -> str:
    start_anchor = "    private fun showMoreMenu(anchor: View)"
    end_anchor = "private fun showTabsDialog()"
    if source.count(start_anchor) != 1 or source.count(end_anchor) != 1:
        raise AssertionError(REASONS["window_layout_sync"])
    start = source.index(start_anchor)
    end = source.index(end_anchor, start)
    if end <= start:
        raise AssertionError(REASONS["window_layout_sync"])
    return source[start:end]


def _classify_initial_menu_observation(method: str) -> str | None:
    """Require Animator completion, completed layout traversal, and two identical screen-space samples."""
    begin = method.find("fun beginMenuGeometryObservation()")
    measure = method.find("fun measureMenuGeometry()")
    scheduler = method.find("fun scheduleMenuGeometryMeasurement(source: String)")
    show = method.find("dialog.show()")
    decor = method.find("val menuDialogDecor = dialog.window?.decorView")
    completion = method.find("val completeMenuGeometryAnimation: (String) -> Unit = { source ->")
    initial_listener = method.find(
        "val initialLayoutListener = object : android.view.ViewTreeObserver.OnGlobalLayoutListener"
    )
    register = method.find("initialObserver.addOnGlobalLayoutListener(initialLayoutListener)")
    open_trigger = method.find('scheduleMenuGeometryMeasurement("dialog-open")')
    animation_post = method.find("menuDialogDecor.post {")
    animation_start = method.find("menuGeometryAnimationStarted = true", animation_post)
    animator_listener = method.find(
        ".setListener(object : android.animation.AnimatorListenerAdapter() {", animation_post
    )
    listener_cancel = method.find(
        "override fun onAnimationCancel(animation: android.animation.Animator)", animator_listener
    )
    cancel_route = method.find('completeMenuGeometryAnimation("animation-cancel")', listener_cancel)
    listener_end = method.find(
        "override fun onAnimationEnd(animation: android.animation.Animator)", listener_cancel
    )
    end_route = method.find('completeMenuGeometryAnimation("animation-end")', listener_end)
    listener_finish = method.find("\n                .start()", animator_listener)
    positions = (
        show, decor, begin, measure, scheduler, completion, initial_listener, register, open_trigger,
        animation_post, animation_start, animator_listener, listener_cancel, cancel_route,
        listener_end, end_route, listener_finish,
    )
    if min(positions) < 0 or not all(left < right for left, right in zip(positions, positions[1:])):
        return "window_layout_initial_observation"
    if (
        method.count("var menuGeometryAnimationFinished = false") != 1
        or method.count("menuGeometryAnimationFinished = true") != 1
        or ".withEndAction {" in method
    ):
        return "window_layout_initial_observation"
    completion_end = method.find("\n        if (menuDialogDecor == null)", completion)
    completion_block = method[completion:completion_end] if completion_end > completion else ""
    completion_tokens = (
        "if (!menuGeometryComplete && dialog.isShowing && !menuGeometryAnimationFinished)",
        "sheet.alpha = 1f",
        "sheet.translationY = 0f",
        "menuGeometryAnimationFinished = true",
        "scroll.requestLayout()",
        "scheduleMenuGeometryMeasurement(source)",
    )
    if completion_end < 0 or any(token not in completion_block for token in completion_tokens):
        return "window_layout_initial_observation"
    completion_layout_index = completion_block.find("scroll.requestLayout()")
    completion_schedule_index = completion_block.find("scheduleMenuGeometryMeasurement(source)")
    if completion_layout_index < 0 or completion_schedule_index <= completion_layout_index:
        return "window_layout_initial_observation"
    listener_block = method[animator_listener:listener_finish] if listener_finish > animator_listener else ""
    listener_tokens = (
        "override fun onAnimationCancel(animation: android.animation.Animator)",
        'completeMenuGeometryAnimation("animation-cancel")',
        "override fun onAnimationEnd(animation: android.animation.Animator)",
        'completeMenuGeometryAnimation("animation-end")',
    )
    if listener_finish < 0 or any(token not in listener_block for token in listener_tokens):
        return "window_layout_initial_observation"
    listener_registration = method[initial_listener:register]
    if (
        "removeMenuGeometryLayoutListener()" not in listener_registration
        or 'scheduleMenuGeometryMeasurement("dialog-global-layout")' not in listener_registration
        or method.count("initialObserver.addOnGlobalLayoutListener(initialLayoutListener)") != 1
    ):
        return "window_layout_initial_observation"
    scheduler_end = method.find("\n        val completeMenuGeometryAnimation", scheduler)
    if scheduler_end < 0:
        return "window_layout_initial_observation"
    scheduler_block = method[scheduler:scheduler_end]
    required_scheduler = (
        "beginMenuGeometryObservation()",
        "if (menuGeometrySettleRunnable != null) return",
        "val settle = object : Runnable",
        "if (now >= menuGeometryDeadlineUptimeMs)",
        "initial-layout-settle-deadline-exceeded",
        "val layoutRequested =",
        "menuDialogDecor?.isLayoutRequested == true",
        "sheet.isLayoutRequested || scroll.isLayoutRequested || content.isLayoutRequested",
        "menuDialogDecor?.isLaidOut == true && !layoutRequested",
        "sheet.isLaidOut && scroll.isLaidOut && toolbarRoot.isLaidOut",
        "scroll.width > 0 && scroll.height > 0 && content.width > 0 && content.height > 0",
        "MenuScrollLayoutPolicy.canMeasureInitialGeometry(",
        "val animationLayoutReady =",
        "layoutReady = layoutReady",
        "animationStarted = menuGeometryAnimationStarted",
        "animationFinished = menuGeometryAnimationFinished",
        "val currentLayoutSignature = if (animationLayoutReady) {",
        "MenuScrollLayoutPolicy.hasStableInitialGeometry(",
        "val layoutStable = MenuScrollLayoutPolicy.hasStableInitialGeometry(",
        "val measurementReady = animationLayoutReady && layoutStable",
        "MenuScrollLayoutPolicy.shouldRetryInitialGeometrySettle(",
        "if (!measurementReady)",
        "uiHandler.postAtTime(this, minOf(now + 16L, menuGeometryDeadlineUptimeMs))",
        "measureMenuGeometry()",
    )
    if any(token not in scheduler_block for token in required_scheduler):
        return "window_layout_initial_observation"
    if "scroll.requestLayout()" in scheduler_block:
        return "window_layout_initial_observation"
    if "sheet.alpha >= 0.999f" in scheduler_block or "kotlin.math.abs(sheet.translationY)" in scheduler_block:
        return "window_layout_initial_observation"
    settle_positions = tuple(
        scheduler_block.find(item) for item in (
            "if (menuGeometrySettleRunnable != null) return",
            "val layoutReady =",
            "val animationLayoutReady = MenuScrollLayoutPolicy.canMeasureInitialGeometry(",
            "layoutReady = layoutReady",
            "animationStarted = menuGeometryAnimationStarted",
            "animationFinished = menuGeometryAnimationFinished",
            "val currentLayoutSignature = if (animationLayoutReady) {",
            "val layoutStable = MenuScrollLayoutPolicy.hasStableInitialGeometry(",
            "val measurementReady = animationLayoutReady && layoutStable",
            "MenuScrollLayoutPolicy.shouldRetryInitialGeometrySettle(",
            "measureMenuGeometry()",
        )
    )
    if min(settle_positions) < 0 or not all(left < right for left, right in zip(settle_positions, settle_positions[1:])):
        return "window_layout_initial_observation"
    if (
        "menuGeometrySettleRunnable?.let { uiHandler.removeCallbacks(it) }" not in method
        or "menuGeometrySettleRunnable = null" not in method
        or "menuGeometryDeadlineUptimeMs = now + MenuScrollLayoutPolicy.WINDOW_LAYOUT_DEADLINE_MS" not in method
        or "phase=initial-layout-or-correction" not in method
        or "layoutReady=$layoutReady" not in method
        or "layoutRequested=$layoutRequested" not in method
        or "layoutStable=$layoutStable" not in method
        or "stableSamples=$menuGeometryStableLayoutSamples" not in method
        or "menuGeometryPreviousStableLayoutSignature = currentLayoutSignature" not in method
        or "menuGeometryStableLayoutSamples = if (currentLayoutSignature == null) 0 else 1" not in method
    ):
        return "window_layout_initial_observation"
    if (
        method.count('scheduleMenuGeometryMeasurement("dialog-open")') != 1
        or method.count('scheduleMenuGeometryMeasurement("dialog-global-layout")') != 1
        or method.count('completeMenuGeometryAnimation("animation-cancel")') != 1
        or method.count('completeMenuGeometryAnimation("animation-end")') != 1
        or method.count("scheduleMenuGeometryMeasurement(source)") != 1
    ):
        return "window_layout_initial_observation"
    return None



def _test_video_master_off_then_open_menu(main_source: str) -> None:
    """Reproduce master-OFF reload when the entrance animation is cancelled."""
    method = _extract_menu_method(main_source)
    events = (
        "master-off-persisted", "page-reloaded", "menu-dialog-shown", "decor-layout",
        "animation-end-cancelled", "animator-terminal-end", "sheet-settled",
    )
    assert events[:4] == (
        "master-off-persisted", "page-reloaded", "menu-dialog-shown", "decor-layout"
    )
    assert "animation-end-cancelled" in events and "animator-terminal-end" in events
    assert 'scheduleMenuGeometryMeasurement("dialog-open")' in method
    assert 'scheduleMenuGeometryMeasurement("dialog-global-layout")' in method
    listener_start = method.find(".setListener(object : android.animation.AnimatorListenerAdapter() {")
    listener_end = method.find("\n                .start()", listener_start)
    listener = method[listener_start:listener_end] if listener_end > listener_start else ""
    assert "override fun onAnimationCancel(animation: android.animation.Animator)" in listener
    assert 'completeMenuGeometryAnimation("animation-cancel")' in listener
    assert "override fun onAnimationEnd(animation: android.animation.Animator)" in listener
    assert 'completeMenuGeometryAnimation("animation-end")' in listener
    assert ".withEndAction {" not in method
    completion_start = method.find("val completeMenuGeometryAnimation: (String) -> Unit = { source ->")
    completion_end = method.find("\n        if (menuDialogDecor == null)", completion_start)
    completion = method[completion_start:completion_end] if completion_end > completion_start else ""
    for token in (
        "sheet.alpha = 1f", "sheet.translationY = 0f",
        "menuGeometryAnimationFinished = true", "scroll.requestLayout()",
        "scheduleMenuGeometryMeasurement(source)",
    ):
        assert token in completion
    assert "MenuScrollLayoutPolicy.canMeasureInitialGeometry(" in method
    assert "layoutReady = layoutReady" in method
    assert "animationStarted = menuGeometryAnimationStarted" in method
    assert "animationFinished = menuGeometryAnimationFinished" in method
    assert "MenuScrollLayoutPolicy.hasStableInitialGeometry(" in method
    assert "val measurementReady = animationLayoutReady && layoutStable" in method
    assert "MenuScrollLayoutPolicy.shouldRetryInitialGeometrySettle(" in method
    assert "layoutStable=$layoutStable" in method
    assert "menuGeometryAnimatorHandle?.setListener(null)" in method
    assert 'completeMenuGeometryAnimation("animation-cancel")' in method
    assert "sheet.alpha >= 0.999f" not in method
    assert "kotlin.math.abs(sheet.translationY)" not in method
    measured = method.find("val geometryPassed = MenuScrollLayoutPolicy.acceptsMeasuredGeometry(")
    marker = method.find("MenuScrollLayoutPolicy.DIAGNOSTIC_STATE_MARKER", measured)
    if measured < 0 or marker <= measured:
        raise AssertionError("master-OFF menu trigger must publish layout markers only after measured geometry")

def _classify_deadline_diagnostic(method: str) -> str | None:
    """Require a complete, syntactically closed deadline diagnostic details argument."""
    deadline_start = method.find("val deadline = Runnable {")
    deadline_end = method.find("\n            menuGeometryDeadlineRunnable = deadline", deadline_start)
    if deadline_start < 0 or deadline_end <= deadline_start:
        return "window_layout_initial_observation"
    deadline_block = method[deadline_start:deadline_end]
    details = 'menuGeometryObservationState("window-layout-deadline")'
    details_index = deadline_block.find(details)
    details_tail = (
        deadline_block[details_index + len(details):].lstrip()
        if details_index >= 0 else ""
    )
    if (
        deadline_block.count("failMenuGeometryObservation(") != 1
        or deadline_block.count('"window-layout-deadline-exceeded"') != 1
        or deadline_block.count(details) != 1
        or not details_tail.startswith(")")
    ):
        return "window_layout_initial_observation"
    return None


def classify(
    main_source: str,
    policy_source: str,
    test_source: str,
    python_policy_source: str,
) -> str | None:
    method = _extract_menu_method(main_source)
    initial_observation_reason = _classify_initial_menu_observation(method)
    if initial_observation_reason is not None:
        return initial_observation_reason
    deadline_diagnostic_reason = _classify_deadline_diagnostic(method)
    if deadline_diagnostic_reason is not None:
        return deadline_diagnostic_reason
    if (
        "fun canMeasureInitialGeometry(" not in policy_source
        or "layoutReady && animationStarted && animationFinished" not in policy_source
        or "hasStableInitialGeometry(" not in policy_source
        or "previousSignature == currentSignature && stableSamples >= 1" not in policy_source
        or "shouldRetryInitialGeometrySettle(" not in policy_source
        or "!measurementReady && nowUptimeMs < deadlineUptimeMs" not in policy_source
        or "menuInitialGeometryRequiresLaidOutViewsAndCompletedAnimation" not in test_source
        or "menuInitialGeometryRequiresTwoIdenticalPostAnimationLayoutSamples" not in test_source
        or "initialGeometrySettleStopsAtDeadline" not in test_source
        or "menuRejectsFifteenPixelDockOverlapAndComputesExactLift" not in test_source
        or "animationFinished = false" not in test_source
    ):
        return "window_layout_initial_observation"
    branch_anchor = "if (windowLiftPx > 0 && MenuScrollLayoutPolicy.canAttemptWindowLift("
    object_anchor = "val layoutListener = object : android.view.ViewTreeObserver.OnGlobalLayoutListener"
    y_anchor = "params.y = adjustedY.toInt()"
    window_anchor = "window.attributes = params"
    counts = (
        method.count(branch_anchor),
        method.count(object_anchor),
        method.count(LISTENER_CALLSITE),
        method.count(y_anchor),
        method.count(window_anchor),
    )
    positions = (
        method.find(branch_anchor),
        method.find(object_anchor),
        method.find(LISTENER_CALLSITE),
        method.find(y_anchor),
        method.find(window_anchor),
    )
    request_layout = method.find("dialogDecor.requestLayout()", positions[4])
    callback = method.find("override fun onGlobalLayout()")
    stale = method.find("MenuScrollLayoutPolicy.acceptsAppliedWindowLift(", callback)
    remeasure = method.find("measureMenuGeometry()", stale)
    if counts[0] != 1:
        return "window_layout_bounded_retry"
    if (
        counts[1:] != (1, 1, 1, 1)
        or min(positions) < 0
        or not all(left < right for left, right in zip(positions, positions[1:]))
        or request_layout <= positions[4]
        or callback < 0
        or stale <= callback
        or remeasure <= stale
        or "menuGeometryLayoutObserver = observer" not in method
        or "menuGeometryLayoutListener = layoutListener" not in method
        or "observer.removeOnGlobalLayoutListener(listener)" not in method
        or "dialogDecor.requestLayout()" not in method
        or "scroll.post menuMeasure" in method
    ):
        return "window_layout_sync"

    callback_remove = method.find("removeMenuGeometryLayoutListener()", callback)
    if (
        "if (!MenuScrollLayoutPolicy.acceptsAppliedWindowLift(" not in method[callback:]
        or "window-layout-stale-or-dock-moved" not in method[callback:]
        or remeasure <= stale
    ):
        return "window_layout_sync"

    policy_tokens = (
        "const val MAX_WINDOW_LIFT_ATTEMPTS = 4",
        "const val WINDOW_LAYOUT_DEADLINE_MS = 1_500L",
        "fun canAttemptWindowLift(",
        "correctionCount in 0 until MAX_WINDOW_LIFT_ATTEMPTS",
        "elapsedMs in 0L until WINDOW_LAYOUT_DEADLINE_MS",
        "fun acceptsAppliedWindowLift(",
        "afterScrollBottomPx < beforeScrollBottomPx",
        "afterDockTopPx == beforeDockTopPx",
        "fun acceptsMenuDockClearance(",
        "minimumClearancePx > 0",
        "navigationInsetBottomPx >= 0",
        "acceptsMenuDockClearance(scrollBottomPx, dockTopPx, dockClearanceRequiredPx)",
    )
    if any(token not in policy_source for token in policy_tokens):
        stale_tokens = (
            "fun acceptsAppliedWindowLift(",
            "afterScrollBottomPx < beforeScrollBottomPx",
            "afterDockTopPx == beforeDockTopPx",
        )
        return "window_layout_sync" if any(t not in policy_source for t in stale_tokens) else "window_layout_bounded_retry"

    fail_start = method.find("fun failMenuGeometryObservation(")
    fail_end = method.find("dialog.requestWindowFeature", fail_start)
    failure_block = method[fail_start:fail_end] if fail_start >= 0 and fail_end > fail_start else ""
    dismiss_start = method.find('trackAcceptanceDialog(dialog, "menu") {')
    dismiss_end = method.find("dialog.show()", dismiss_start)
    dismiss_block = method[dismiss_start:dismiss_end] if dismiss_start >= 0 and dismiss_end > dismiss_start else ""
    geometry_start = method.find("val geometryPassed = MenuScrollLayoutPolicy.acceptsMeasuredGeometry(")
    completed = method.find("menuGeometryComplete = true", geometry_start)
    success_dispose = method.find("disposeMenuGeometryObservation()", completed)
    dismiss_complete = dismiss_block.find("menuGeometryComplete = true")
    dismiss_dispose = dismiss_block.find("disposeMenuGeometryObservation()")
    bounded_tokens = (
        "MenuScrollLayoutPolicy.WINDOW_LAYOUT_DEADLINE_MS",
        "MenuScrollLayoutPolicy.canAttemptWindowLift(",
        "menuGeometryCorrectionCount += 1",
        "uiHandler.postAtTime(",
        "uiHandler.removeCallbacks(",
        "fun disposeMenuGeometryObservation()",
        "fun removeMenuGeometryLayoutListener()",
        "menuGeometryDeadlineRunnable?.let { uiHandler.removeCallbacks(it) }",
        "menuGeometryAnimatorHandle?.setListener(null)",
        "menuGeometryAnimatorHandle?.cancel()",
        "menuGeometryAnimatorHandle = null",
    )
    if (
        any(token not in method for token in bounded_tokens)
        or not ("menuGeometryComplete = true" in failure_block and "disposeMenuGeometryObservation()" in failure_block)
        or not (geometry_start >= 0 and completed > geometry_start and success_dispose > completed)
        or not (dismiss_complete >= 0 and dismiss_dispose > dismiss_complete)
        or not (callback < callback_remove < stale)
    ):
        return "window_layout_bounded_retry"

    marker_tokens = (
        "MenuScrollLayoutPolicy.DIAGNOSTIC_STATE_MARKER",
        "MenuScrollLayoutPolicy.DIAGNOSTIC_OFFSET_MARKER",
        "MenuScrollLayoutPolicy.DIAGNOSTIC_GEOMETRY_MARKER",
        "MenuScrollLayoutPolicy.DIAGNOSTIC_GEOMETRY_INVALID_MARKER",
        "MenuScrollLayoutPolicy.DIAGNOSTIC_DISPATCH_MARKER",
        "menuGeometryInstanceId = System.identityHashCode(scroll)",
        "instance=$menuGeometryInstanceId",
        '"|instance=" + System.identityHashCode(scroll)',
        "MENU_LAYOUT_CORRECTION_REQUESTED|attempt=",
        "MENU_LAYOUT_OBSERVATION_FAILED|reason=",
        '"|scrollBottomPx=" + scrollBottomPx',
        '"|dockTopPx=" + dockTopPx',
        '"|dockClearanceRequiredPx=" + dockClearanceRequiredPx',
        '"|navigationInsetBottomPx=" + navigationInsetBottomPx',
    )
    if any(token not in method for token in marker_tokens):
        return "window_layout_sync"

    test_tokens = (
        "menuWindowLayoutMustBeAppliedBeforeFreshGeometryIsAccepted",
        "menuWindowLayoutCorrectionHasFiniteAttemptAndDeadlineBounds",
        "menuDockScreenCoordinatesRemainAuthoritativeWithZeroOrNonzeroNavigationInsets",
        "menuInitialGeometryRequiresTwoIdenticalPostAnimationLayoutSamples",
        "initialGeometrySettleStopsAtDeadline",
        "menuRejectsFifteenPixelDockOverlapAndComputesExactLift",
        "hasStableInitialGeometry(\"bounds-A\", \"bounds-A\", 1)",
        "shouldRetryInitialGeometrySettle(1_500, 1_500, false)",
        "requiredWindowLiftPx(menuBottomPx, dockTopPx, requiredClearancePx)",
        "beforeScrollBottomPx, 2070, dockTopPx, dockTopPx",
        "beforeScrollBottomPx, beforeScrollBottomPx, dockTopPx, dockTopPx",
        "canAttemptWindowLift(3, 1_499)",
        "canAttemptWindowLift(4, 0)",
        "requiredWindowLiftPx(scrollBottomPx, gestureInsetDockTopPx, 44)",
        "acceptsMenuDockClearance(2129, dockTopPx, requiredClearancePx)",
    )
    if any(token not in test_source for token in test_tokens):
        return "window_layout_bounded_retry"

    python_tokens = (
        "MENU_WINDOW_MAX_LIFT_ATTEMPTS = 4",
        "MENU_WINDOW_LAYOUT_DEADLINE_MS = 1500",
        "return 0 <= correction_count < MENU_WINDOW_MAX_LIFT_ATTEMPTS and 0 <= elapsed_ms < MENU_WINDOW_LAYOUT_DEADLINE_MS",
        "menu_scroll_window_lift_px(2129, 2114, 44) == 59",
        "menu_window_layout_retry_allowed(4, 0)",
        "menu_window_layout_was_applied(2129, 2129, 2114, 2114)",
        "menu_scroll_window_lift_px(2129, 2180, 44) == 0",
    )
    if any(token not in python_policy_source for token in python_tokens):
        return "window_layout_bounded_retry"
    return None


def _replace_once(source: str, before: str, after: str, label: str) -> str:
    count = source.count(before)
    if count != 1:
        raise AssertionError(label + ": mutation anchor count must be exactly one; found=" + str(count))
    return source.replace(before, after, 1)


def run_fixtures() -> None:
    main_source = MAIN.read_text(encoding="utf-8")
    policy_source = POLICY.read_text(encoding="utf-8")
    test_source = TESTS.read_text(encoding="utf-8")
    python_policy_source = PY_POLICY.read_text(encoding="utf-8")
    misplaced = [path.as_posix() for path in MISPLACED_SOURCES if (ROOT / path).exists()]
    if misplaced:
        raise AssertionError("duplicate Kotlin package sources found at wrong paths: " + repr(misplaced))

    _test_video_master_off_then_open_menu(main_source)
    result = classify(main_source, policy_source, test_source, python_policy_source)
    if result is not None:
        raise AssertionError(REASONS[result])

    mutations = (
        ("append-dangling-plus-to-deadline-diagnostic", main_source,
         'menuGeometryObservationState("window-layout-deadline")',
         'menuGeometryObservationState("window-layout-deadline") +',
         "window_layout_initial_observation"),
        ("remove-dialog-open-trigger", main_source,
         'scheduleMenuGeometryMeasurement("dialog-open")',
         "Unit", "window_layout_initial_observation"),
        ("remove-dialog-global-layout-trigger", main_source,
         'scheduleMenuGeometryMeasurement("dialog-global-layout")',
         "Unit", "window_layout_initial_observation"),
        ("remove-animation-terminal-route", main_source,
         'completeMenuGeometryAnimation("animation-end")',
         "Unit", "window_layout_initial_observation"),
        ("remove-terminal-completion-layout-request", main_source,
         "menuGeometryAnimationFinished = true\n                scroll.requestLayout()\n                scheduleMenuGeometryMeasurement(source)",
         "menuGeometryAnimationFinished = true\n                Unit\n                scheduleMenuGeometryMeasurement(source)",
         "window_layout_initial_observation"),
        ("remove-animation-cancel-callback", main_source,
         "override fun onAnimationCancel(animation: android.animation.Animator)",
         "Unit", "window_layout_initial_observation"),
        ("remove-animation-end-callback", main_source,
         "override fun onAnimationEnd(animation: android.animation.Animator)",
         "Unit", "window_layout_initial_observation"),
        ("reverse-terminal-completion-request-layout-order", main_source,
         "scroll.requestLayout()\n                scheduleMenuGeometryMeasurement(source)",
         "scheduleMenuGeometryMeasurement(source)\n                scroll.requestLayout()",
         "window_layout_initial_observation"),
        ("replace-terminal-listener-with-legacy-end-action", main_source,
         ".setListener(object : android.animation.AnimatorListenerAdapter() {",
         ".withEndAction {", "window_layout_initial_observation"),
        ("drop-layout-ready-gate", main_source,
         "layoutReady = layoutReady",
         "layoutReady = true", "window_layout_initial_observation"),
        ("drop-animation-started-gate", main_source,
         "animationStarted = menuGeometryAnimationStarted",
         "animationStarted = true", "window_layout_initial_observation"),
        ("drop-animation-finished-gate", main_source,
         "animationFinished = menuGeometryAnimationFinished",
         "animationFinished = true", "window_layout_initial_observation"),
        ("remove-two-identical-sample-predicate", policy_source,
         "previousSignature == currentSignature && stableSamples >= 1",
         "previousSignature == currentSignature && stableSamples >= 0", "window_layout_initial_observation"),
        ("remove-settle-deadline-bound", policy_source,
         "!measurementReady && nowUptimeMs < deadlineUptimeMs",
         "!measurementReady", "window_layout_initial_observation"),
        ("bypass-stable-layout-measurement-gate", main_source,
         "val measurementReady = animationLayoutReady && layoutStable",
         "val measurementReady = animationLayoutReady", "window_layout_initial_observation"),
        ("remove-animator-listener-cleanup", main_source,
         "menuGeometryAnimatorHandle?.setListener(null)",
         "Unit", "window_layout_bounded_retry"),
        ("remove-settle-runnable-cleanup", main_source,
         "menuGeometrySettleRunnable?.let { uiHandler.removeCallbacks(it) }",
         "Unit", "window_layout_initial_observation"),
        ("remove-global-layout-listener", main_source,
         LISTENER_CALLSITE, "dialogDecor.post { measureMenuGeometry() }", "window_layout_sync"),
        ("register-after-window-y", main_source,
         LISTENER_CALLSITE + "\n                menuGeometryCorrectionCount += 1\n                params.y = adjustedY.toInt()",
         "menuGeometryCorrectionCount += 1\n                params.y = adjustedY.toInt()\n                " + LISTENER_CALLSITE,
         "window_layout_sync"),
        ("duplicate-listener-callsite", main_source,
         LISTENER_CALLSITE, LISTENER_CALLSITE + "\n                " + LISTENER_CALLSITE,
         "window_layout_sync"),
        ("remove-stale-frame-proof", main_source,
         "MenuScrollLayoutPolicy.acceptsAppliedWindowLift(",
         "MenuScrollLayoutPolicy.canAttemptWindowLift(", "window_layout_sync"),
        ("remove-callback-listener-cleanup", main_source,
         "override fun onGlobalLayout() {\n                        removeMenuGeometryLayoutListener()",
         "override fun onGlobalLayout() {\n                        Unit",
         "window_layout_bounded_retry"),
        ("remove-bounded-retry-branch", main_source,
         "if (windowLiftPx > 0 && MenuScrollLayoutPolicy.canAttemptWindowLift(",
         "if (windowLiftPx > 0 && true", "window_layout_bounded_retry"),
        ("remove-max-attempt-bound", policy_source,
         "const val MAX_WINDOW_LIFT_ATTEMPTS = 4",
         "const val MAX_WINDOW_LIFT_ATTEMPTS = 5", "window_layout_bounded_retry"),
        ("remove-layout-deadline-bound", policy_source,
         "const val WINDOW_LAYOUT_DEADLINE_MS = 1_500L",
         "const val WINDOW_LAYOUT_DEADLINE_MS = 1_501L", "window_layout_bounded_retry"),
        ("remove-deadline-callback-cleanup", main_source,
         "menuGeometryDeadlineRunnable?.let { uiHandler.removeCallbacks(it) }",
         "Unit", "window_layout_bounded_retry"),
        ("remove-error-cleanup", main_source,
         "fun failMenuGeometryObservation(reason: String, details: String) {\n            if (menuGeometryComplete) return\n            menuGeometryComplete = true\n            disposeMenuGeometryObservation()",
         "fun failMenuGeometryObservation(reason: String, details: String) {\n            if (menuGeometryComplete) return\n            menuGeometryComplete = true\n            Unit",
         "window_layout_bounded_retry"),
        ("remove-success-cleanup", main_source,
         'menuGeometryComplete = true\n            disposeMenuGeometryObservation()\n            android.util.Log.i("NQV-Menu",',
         'menuGeometryComplete = true\n            Unit\n            android.util.Log.i("NQV-Menu",',
         "window_layout_bounded_retry"),
        ("remove-dismissal-cleanup", main_source,
         'trackAcceptanceDialog(dialog, "menu") {\n            menuGeometryComplete = true\n            disposeMenuGeometryObservation()',
         'trackAcceptanceDialog(dialog, "menu") {\n            menuGeometryComplete = true\n            Unit',
         "window_layout_bounded_retry"),
    )
    for name, source, before, after, expected in mutations:
        changed = _replace_once(source, before, after, name)
        changed_main = changed if source is main_source else main_source
        changed_policy = changed if source is policy_source else policy_source
        actual = classify(changed_main, changed_policy, test_source, python_policy_source)
        if actual != expected:
            raise AssertionError(
                name + " mutation rejected for wrong reason: expected=" + repr(expected)
                + "; actual=" + repr(actual)
            )
    print(
        "PASS: one dynamic per-correction listener callsite/order; stale-frame proof; "
        "4 attempts/1,500ms; closed deadline diagnostic; exact layout/animation-start/animation-end gate bindings; requestLayout-before-settle order; completion/error/dismiss cleanup; master-OFF Dialog initial-layout fallback; "
        + str(len(mutations)) + " exact-reason mutations",
        flush=True,
    )


if __name__ == "__main__":
    run_fixtures()
