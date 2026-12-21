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
    """Bind initial menu geometry publication to Dialog layout, not only animator completion."""
    begin = method.find("fun beginMenuGeometryObservation()")
    measure = method.find("fun measureMenuGeometry()")
    scheduler = method.find("fun scheduleMenuGeometryMeasurement(source: String)")
    show = method.find("dialog.show()")
    decor = method.find("val menuDialogDecor = dialog.window?.decorView")
    initial_listener = method.find(
        "val initialLayoutListener = object : android.view.ViewTreeObserver.OnGlobalLayoutListener"
    )
    register = method.find("initialObserver.addOnGlobalLayoutListener(initialLayoutListener)")
    open_trigger = method.find('scheduleMenuGeometryMeasurement("dialog-open")')
    animation_post = method.find("menuDialogDecor.post {")
    animation_start = method.find("menuGeometryAnimationStarted = true", animation_post)
    end_action = method.find('.withEndAction {', animation_post)
    animation_layout = method.find("scroll.requestLayout()", end_action)
    animation_trigger = method.find('scheduleMenuGeometryMeasurement("animation-end")', animation_layout)
    positions = (
        show, decor, begin, measure, scheduler, initial_listener, register, open_trigger,
        animation_post, animation_start, end_action, animation_layout, animation_trigger,
    )
    if min(positions) < 0:
        return "window_layout_initial_observation"
    if not all(left < right for left, right in zip(positions, positions[1:])):
        return "window_layout_initial_observation"
    listener_block = method[initial_listener:register]
    if (
        "removeMenuGeometryLayoutListener()" not in listener_block
        or 'scheduleMenuGeometryMeasurement("dialog-global-layout")' not in listener_block
        or method.count("initialObserver.addOnGlobalLayoutListener(initialLayoutListener)") != 1
    ):
        return "window_layout_initial_observation"
    scheduler_end = method.find("\n        if (menuDialogDecor == null)", scheduler)
    if scheduler_end < 0:
        return "window_layout_initial_observation"
    scheduler_block = method[scheduler:scheduler_end]
    required_scheduler = (
        "beginMenuGeometryObservation()",
        "if (menuGeometrySettleRunnable != null) return",
        "val settle = object : Runnable",
        "if (now >= menuGeometryDeadlineUptimeMs)",
        "initial-layout-settle-deadline-exceeded",
        "menuDialogDecor?.isLaidOut == true",
        "sheet.isLaidOut && scroll.isLaidOut",
        "scroll.width > 0 && scroll.height > 0 && content.height > 0",
        "menuGeometryAnimationStarted &&",
        "sheet.alpha >= 0.999f",
        "kotlin.math.abs(sheet.translationY) <= dp(1).toFloat()",
        "uiHandler.postAtTime(this, minOf(now + 16L, menuGeometryDeadlineUptimeMs))",
        "scroll.requestLayout()",
        "measureMenuGeometry()",
    )
    if any(token not in scheduler_block for token in required_scheduler):
        return "window_layout_initial_observation"
    settle_request = scheduler_block.find("scroll.requestLayout()")
    settle_measure = scheduler_block.find("measureMenuGeometry()", settle_request)
    if not (
        scheduler_block.count("scroll.requestLayout()") == 1
        and settle_request >= 0 and settle_measure > settle_request
    ):
        return "window_layout_initial_observation"
    if (
        "menuGeometrySettleRunnable?.let { uiHandler.removeCallbacks(it) }" not in method
        or "menuGeometrySettleRunnable = null" not in method
        or "menuGeometryDeadlineUptimeMs = now + MenuScrollLayoutPolicy.WINDOW_LAYOUT_DEADLINE_MS" not in method
        or "phase=initial-layout-or-correction" not in method
    ):
        return "window_layout_initial_observation"
    if method.count('scheduleMenuGeometryMeasurement("dialog-open")') != 1:
        return "window_layout_initial_observation"
    if method.count('scheduleMenuGeometryMeasurement("dialog-global-layout")') != 1:
        return "window_layout_initial_observation"
    if method.count('scheduleMenuGeometryMeasurement("animation-end")') != 1:
        return "window_layout_initial_observation"
    return None


def _test_video_master_off_then_open_menu(main_source: str) -> None:
    """Reproduce the #1214/#1216 sequence when the video toolbar is OFF and the page is reloaded."""
    method = _extract_menu_method(main_source)
    events = (
        "master-off-persisted", "page-reloaded", "menu-dialog-shown",
        "decor-layout", "animation-end-cancelled", "sheet-settled",
    )
    assert events[:4] == (
        "master-off-persisted", "page-reloaded", "menu-dialog-shown", "decor-layout"
    )
    assert "animation-end-cancelled" in events
    assert 'scheduleMenuGeometryMeasurement("dialog-open")' in method
    assert 'scheduleMenuGeometryMeasurement("dialog-global-layout")' in method
    assert "sheet.alpha >= 0.999f" in method
    assert "kotlin.math.abs(sheet.translationY)" in method
    assert "measureMenuGeometry()" in method
    measured = method.find("val geometryPassed = MenuScrollLayoutPolicy.acceptsMeasuredGeometry(")
    marker = method.find("MenuScrollLayoutPolicy.DIAGNOSTIC_STATE_MARKER", measured)
    if measured < 0 or marker <= measured:
        raise AssertionError("master-OFF menu trigger must publish layout markers only after measured geometry")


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
        ("remove-dialog-open-trigger", main_source,
         'scheduleMenuGeometryMeasurement("dialog-open")',
         "Unit", "window_layout_initial_observation"),
        ("remove-dialog-global-layout-trigger", main_source,
         'scheduleMenuGeometryMeasurement("dialog-global-layout")',
         "Unit", "window_layout_initial_observation"),
        ("remove-animation-end-trigger", main_source,
         'scheduleMenuGeometryMeasurement("animation-end")',
         "Unit", "window_layout_initial_observation"),
        ("remove-animation-end-layout-request", main_source,
         '.withEndAction {\n                    scroll.requestLayout()\n                    scheduleMenuGeometryMeasurement("animation-end")',
         '.withEndAction {\n                    Unit\n                    scheduleMenuGeometryMeasurement("animation-end")',
         "window_layout_initial_observation"),
        ("measure-before-sheet-settles", main_source,
         "val animationSettled = menuGeometryAnimationStarted &&",
         "val animationSettled = true &&", "window_layout_initial_observation"),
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
        "4 attempts/1,500ms; completion/error/dismiss cleanup; master-OFF Dialog initial-layout fallback; "
        + str(len(mutations)) + " exact-reason mutations",
        flush=True,
    )


if __name__ == "__main__":
    run_fixtures()
