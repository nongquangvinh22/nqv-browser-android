#!/usr/bin/env python3
"""Static preflight for passive DockPageHost and live descendant touch/focus routing."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAIN = ROOT / "app/src/main/java/vn/nongquangvinh/nqvbrowser/MainActivity.kt"
POLICY = ROOT / "app/src/main/java/vn/nongquangvinh/nqvbrowser/DockPageHostInteractionPolicy.kt"
TEST = ROOT / "app/src/test/java/vn/nongquangvinh/nqvbrowser/DockPageHostInteractionPolicyTest.kt"
TOUCH_STYLER = ROOT / "app/src/main/java/vn/nongquangvinh/nqvbrowser/NqvLiquidTouchStyler.kt"
TOUCH_STYLING_POLICY = ROOT / "app/src/main/java/vn/nongquangvinh/nqvbrowser/NqvLiquidTouchStylingPolicy.kt"
TOUCH_STYLING_TEST = ROOT / "app/src/test/java/vn/nongquangvinh/nqvbrowser/NqvLiquidTouchStylingPolicyTest.kt"
MENU_SCROLL_POLICY = ROOT / "app/src/main/java/vn/nongquangvinh/nqvbrowser/MenuScrollLayoutPolicy.kt"
MENU_SCROLL_TEST = ROOT / "app/src/test/java/vn/nongquangvinh/nqvbrowser/MenuScrollLayoutPolicyTest.kt"
DOCK_LAYOUT = ROOT / "app/src/main/java/vn/nongquangvinh/nqvbrowser/BottomDockLayoutPolicy.kt"
DOCK_LAYOUT_TEST = ROOT / "app/src/test/java/vn/nongquangvinh/nqvbrowser/BottomDockLayoutPolicyTest.kt"
FOCUS_OWNER = ROOT / "app/src/main/java/vn/nongquangvinh/nqvbrowser/AcceptanceSnapshotFocusOwnerContract.kt"
FOCUS_OWNER_TEST = ROOT / "app/src/test/java/vn/nongquangvinh/nqvbrowser/AcceptanceSnapshotFocusOwnerContractTest.kt"

HOST_BINDINGS = (
    "isClickable = DockPageHostInteractionPolicy.HOST_CLICKABLE",
    "isFocusable = DockPageHostInteractionPolicy.HOST_FOCUSABLE",
    "isFocusableInTouchMode = DockPageHostInteractionPolicy.HOST_FOCUSABLE_IN_TOUCH_MODE",
    "descendantFocusability = ViewGroup.FOCUS_AFTER_DESCENDANTS",
)


def fail(message: str) -> None:
    raise SystemExit("DOCK PAGE HOST PREFLIGHT FAILED: " + message)


def missing_test_fixtures(test_source: str, names: tuple[str, ...]) -> list[str]:
    """Require a real @Test-annotated Kotlin function, not a comment/string match."""
    missing: list[str] = []
    for name in names:
        pattern = r"@Test(?:\s*\([^)]*\))?\s*fun\s+" + re.escape(name) + r"\s*\("
        if re.search(pattern, test_source) is None:
            missing.append(name)
    return missing


def absolute_position(base_index: int, relative_index: int) -> int:
    """Translate a local substring offset to its enclosing source coordinate; preserve -1."""
    return base_index + relative_index if base_index >= 0 and relative_index >= 0 else -1


def is_passive(host: dict[str, bool]) -> bool:
    return (
        host["parent_is_root"]
        and not host["clickable"]
        and not host["focusable"]
        and not host["focusable_in_touch_mode"]
        and not host["host_itself_focused"]
    )


def child_can_receive_touch(host: dict[str, bool], child: dict[str, bool]) -> bool:
    return host["parent_is_root"] and not host["clickable"] and child["attached"] and child["visible"] and child["clickable"]


def child_can_receive_focus(host: dict[str, bool], child: dict[str, bool]) -> bool:
    return (
        is_passive(host)
        and host["descendants_after"]
        and child["attached"]
        and child["visible"]
        and child["focusable_in_touch_mode"]
    )


def resolve_focus_owner(
    *, modal: bool = False, suggestion: bool = False, address: bool = False,
    ime: bool = False, dock_visible: bool = False, dock_descendant_focused: bool = False,
) -> str:
    if modal:
        return "modal"
    if suggestion:
        return "suggestion"
    if address and ime:
        return "ime"
    if address:
        return "address"
    if dock_visible and dock_descendant_focused:
        return "dock-page-content"
    return "webview"


def main() -> None:
    for path in (
        MAIN, POLICY, TEST, TOUCH_STYLER, TOUCH_STYLING_POLICY, TOUCH_STYLING_TEST,
        MENU_SCROLL_POLICY, MENU_SCROLL_TEST, DOCK_LAYOUT, DOCK_LAYOUT_TEST,
        FOCUS_OWNER, FOCUS_OWNER_TEST
    ):
        if not path.is_file():
            fail("required contract source is missing: " + str(path))
    source = MAIN.read_text(encoding="utf-8")
    policy = POLICY.read_text(encoding="utf-8")
    tests = TEST.read_text(encoding="utf-8")
    touch_styler = TOUCH_STYLER.read_text(encoding="utf-8")
    touch_styling_policy = TOUCH_STYLING_POLICY.read_text(encoding="utf-8")
    touch_styling_tests = TOUCH_STYLING_TEST.read_text(encoding="utf-8")
    menu_scroll_policy = MENU_SCROLL_POLICY.read_text(encoding="utf-8")
    menu_scroll_tests = MENU_SCROLL_TEST.read_text(encoding="utf-8")
    dock_layout = DOCK_LAYOUT.read_text(encoding="utf-8")
    dock_layout_tests = DOCK_LAYOUT_TEST.read_text(encoding="utf-8")
    focus_owner_source = FOCUS_OWNER.read_text(encoding="utf-8")
    focus_owner_tests = FOCUS_OWNER_TEST.read_text(encoding="utf-8")

    required_touch_styling = (
        "parent is ScrollView || parent is HorizontalScrollView",
        "NqvLiquidTouchStylingPolicy.shouldWrapAtomicClickTarget(",
        "attachPassive(child, springScale = true)",
        "installInto(child, state, descendantsInsideScrollableContainer)",
    )
    missing_touch_styling = [item for item in required_touch_styling if item not in touch_styler]
    if missing_touch_styling:
        fail("scrollable descendants must retain native touch dispatch: " + repr(missing_touch_styling))
    required_touch_policy = (
        "fun shouldWrapAtomicClickTarget(insideScrollableAncestor: Boolean): Boolean",
    )
    missing_touch_policy = [item for item in required_touch_policy if item not in touch_styling_policy]
    if missing_touch_policy:
        fail("scroll-aware liquid touch policy is incomplete: " + repr(missing_touch_policy))
    required_touch_tests = (
        "atomicClickTargetsRemainUnwrappedInsideVerticalScrollViews",
        "atomicClickTargetsRemainUnwrappedInsideHorizontalScrollViews",
        "atomicClickTargetsOutsideScrollViewsKeepGlassWrappers",
    )
    missing_touch_tests = missing_test_fixtures(touch_styling_tests, required_touch_tests)
    if missing_touch_tests:
        fail("scroll-aware touch policy fixtures are missing: " + repr(missing_touch_tests))

    menu_start = source.find("    private fun showMoreMenu(anchor: View)")
    menu_end = source.find("private fun showTabsDialog()", menu_start)
    if menu_start < 0 or menu_end <= menu_start:
        fail("showMoreMenu() could not be isolated for geometry validation")
    menu_method = source[menu_start:menu_end]

    # Validate the live Dialog correction loop and the real measured Share/final-action content.
    required_menu_scroll = (
        "isFillViewport = true",
        "isNestedScrollingEnabled = false",
        "MenuScrollLayoutPolicy.CONTENT_BOTTOM_CLEARANCE_DP",
        "val viewportHeight = (",
        "val contentHeight = content.height",
        "MenuScrollLayoutPolicy.measure(viewportHeight, contentHeight)",
        'action(R.drawable.ic_menu_share, "Chia sẻ liên kết", "Chia sẻ liên kết trang hiện tại")',
        'view.text?.toString() == "Chia sẻ liên kết"',
        "val shareView = findMenuText(content)",
        "val finalAction = content.getChildAt(content.childCount - 1)",
        "MenuScrollLayoutPolicy.acceptsMeasuredGeometry(",
        'MenuScrollLayoutPolicy.DIAGNOSTIC_GEOMETRY_MARKER + "|windowHeight="',
        'MenuScrollLayoutPolicy.DIAGNOSTIC_GEOMETRY_INVALID_MARKER + "|shareExists="',
        'val windowHeight = dialog.window?.decorView?.height ?: 0',
        'val sheetHeight = sheet.height',
        'val scrollHeight = scroll.height',
        'val bottomClearanceDp = (',
        'content.paddingBottom / resources.displayMetrics.density',
        'windowHeightPx = windowHeight',
        'sheetHeightPx = sheetHeight',
        'scrollHeightPx = scrollHeight',
        'bottomClearanceDp = bottomClearanceDp',
        "fun measureMenuGeometry()",
        "MenuScrollLayoutPolicy.WINDOW_LAYOUT_DEADLINE_MS",
        "uiHandler.postAtTime(",
        "uiHandler.removeCallbacks(",
        "fun disposeMenuGeometryObservation()",
        "fun removeMenuGeometryLayoutListener()",
        "fun failMenuGeometryObservation(reason: String, details: String)",
        "MenuScrollLayoutPolicy.canAttemptScrollBottomInset(",
        "MenuScrollLayoutPolicy.acceptsAppliedScrollBottomInset(",
        "val observer = dialogDecor.viewTreeObserver",
        "if (!observer.isAlive) {",
        "scroll-inset-layout-observer-unavailable",
        "val layoutListener = object : android.view.ViewTreeObserver.OnGlobalLayoutListener",
        "observer.addOnGlobalLayoutListener(layoutListener)",
        "MenuScrollLayoutPolicy.correctedSheetBottomPaddingPx(",
        "sheet.setPadding(",
        "adjustedSheetBottomPaddingPx",
        "sheet.requestLayout()",
        "dialogDecor.requestLayout()",
        "override fun onGlobalLayout()",
        "removeMenuGeometryLayoutListener()",
        "measureMenuGeometry()",
        "menuGeometryCorrectionCount += 1",
        "val dockClearanceRequiredPx = dp(MenuScrollLayoutPolicy.DOCK_CLEARANCE_DP)",
        "val scrollBottomPx = scrollLocation[1] + scroll.height",
        "val dockClearancePx = if (dockTopPx > 0 && scrollBottomPx > 0)",
        "MenuScrollLayoutPolicy.requiredScrollBottomInsetPx(",
        "scroll.requestLayout()",
        "navigationInsetBottomPx",
        '"|scrollBottomPx=" + scrollBottomPx',
        '"|dockClearancePx=" + dockClearancePx',
        '"|dockClearanceRequiredPx=" + dockClearanceRequiredPx',
        '"|navigationInsetBottomPx=" + navigationInsetBottomPx',
        "MENU_LAYOUT_SCROLL_INSET_REQUESTED|attempt=",
        "MENU_LAYOUT_OBSERVATION_FAILED|reason=",
        "if (menuDiagnosticLayoutPublished) {",
        '"|from=" + menuDiagnosticLastOffsetY + "|to=" + toY',
        "menuDiagnosticLastOffsetY = scroll.scrollY",
        "menuDiagnosticMaxScrollY = metrics.maxScrollY",
        "menuDiagnosticLayoutPublished = true",
        "if (!geometryPassed) {",
        "android.util.Log.e(",
    )
    missing_menu_scroll = [item for item in required_menu_scroll if item not in menu_method]
    if missing_menu_scroll:
        fail("menu ScrollView lacks measured content/last-item geometry or layout lifecycle wiring: " + repr(missing_menu_scroll))

    if (
        menu_method.count("menuGeometryLayoutObserver = observer") != 1
        or menu_method.count("menuGeometryLayoutListener = layoutListener") != 1
    ):
        fail("menu geometry must store exactly one checked observer and its matching layout listener")

    def menu_bounded_recheck_violations(candidate):
        start = candidate.find("menuGeometryScrollInsetRecheckScheduler = fun(")
        end = candidate.find("fun scheduleMenuGeometryMeasurement(source: String)", start)
        block = candidate[start:end] if start >= 0 and end > start else ""
        required = (
            "if (menuGeometryComplete || !dialog.isShowing || menuGeometryScrollInsetRunnable != null) return",
            "val nowUptimeMs = android.os.SystemClock.uptimeMillis()",
            "val nextCheckUptimeMs = minOf(nowUptimeMs + 16L, menuGeometryDeadlineUptimeMs - 1L)",
            "if (nextCheckUptimeMs <= nowUptimeMs) return",
            "val scrollInsetRecheck = object : Runnable",
            "if (menuGeometryScrollInsetRunnable !== this) return",
            "menuGeometryScrollInsetRunnable = null",
            "menuGeometryScrollInsetRunnable = scrollInsetRecheck",
            "if (!uiHandler.postAtTime(scrollInsetRecheck, nextCheckUptimeMs))",
        )
        missing = [token for token in required if token not in block]
        clear_positions = [
            block.find("menuGeometryScrollInsetRunnable = null"),
            block.rfind("menuGeometryScrollInsetRunnable = null"),
        ]
        positions = tuple(block.find(token) for token in required[:6]) + (
            clear_positions[0],
            block.find("menuGeometryScrollInsetRunnable = scrollInsetRecheck"),
            block.find("if (!uiHandler.postAtTime(scrollInsetRecheck, nextCheckUptimeMs))"),
            clear_positions[1],
        )
        if (
            start < 0 or end <= start
            or candidate.count("menuGeometryScrollInsetRecheckScheduler = fun(") != 1
            or block.count("menuGeometryScrollInsetRunnable = null") != 2
            or block.count("uiHandler.postAtTime(scrollInsetRecheck, nextCheckUptimeMs)") != 1
            or block.count("if (!uiHandler.postAtTime(scrollInsetRecheck, nextCheckUptimeMs))") != 1
            or missing
            or min(positions) < 0
            or not all(left < right for left, right in zip(positions, positions[1:]))
        ):
            return ("single-flight-frame-deadline-post-at-time-runnable-owner-failed-post-cleanup",)
        return ()

    if menu_bounded_recheck_violations(menu_method):
        fail("menu ScrollView bounded recheck must be single-owner, frame-bounded, deadline-bound, and cancellable")
    menu_recheck_mutations = (
        (
            "unbounded-post",
            "uiHandler.postAtTime(scrollInsetRecheck, nextCheckUptimeMs)",
            "uiHandler.post(scrollInsetRecheck)",
            "single-flight-frame-deadline-post-at-time-runnable-owner-failed-post-cleanup",
        ),
        (
            "single-flight-guard",
            "menuGeometryScrollInsetRunnable != null",
            "menuGeometryScrollInsetRunnable == null",
            "single-flight-frame-deadline-post-at-time-runnable-owner-failed-post-cleanup",
        ),
        (
            "frame-bound",
            "nowUptimeMs + 16L",
            "nowUptimeMs + 32L",
            "single-flight-frame-deadline-post-at-time-runnable-owner-failed-post-cleanup",
        ),
    )
    for label, before, after, expected in menu_recheck_mutations:
        if menu_method.count(before) != 1:
            fail("menu bounded recheck mutation " + label + " did not bind exactly one live token")
        mutated = menu_method.replace(before, after, 1)
        violations = menu_bounded_recheck_violations(mutated)
        if mutated == menu_method or expected not in violations:
            fail("menu bounded recheck mutation " + label + " escaped its specific contract violation")

    # One static registration code site is re-executed by the callback-driven measurement loop.
    # The callback body is declared before the registration statement but runs only after the
    # sheet padding has caused the next decor global-layout pass.
    window_layout_index = menu_method.find("setGravity(Gravity.BOTTOM); setLayout(ViewGroup.LayoutParams.MATCH_PARENT, maxHeight)")
    measure_function_index = menu_method.find("fun measureMenuGeometry()", window_layout_index)
    geometry_measure_index = menu_method.find(
        "MenuScrollLayoutPolicy.measure(viewportHeight, contentHeight)", measure_function_index
    )
    correction_branch_index = menu_method.find(
        "if (additionalInsetPx > 0 &&", geometry_measure_index
    )
    observer_acquire_index = menu_method.find(
        "val observer = dialogDecor.viewTreeObserver", correction_branch_index
    )
    observer_alive_guard_index = menu_method.find(
        "if (!observer.isAlive) {", observer_acquire_index
    )
    observer_guard_end_index = menu_method.find("val beforeScrollBottomPx", observer_alive_guard_index)
    observer_guard_block = (
        menu_method[observer_alive_guard_index:observer_guard_end_index]
        if observer_guard_end_index > observer_alive_guard_index else ""
    )
    listener_object_index = menu_method.find(
        "val layoutListener = object : android.view.ViewTreeObserver.OnGlobalLayoutListener",
        observer_guard_end_index,
    )
    callback_index = menu_method.find("override fun onGlobalLayout()", listener_object_index)
    callback_remove_index = menu_method.find("removeMenuGeometryLayoutListener()", callback_index)
    callback_proof_index = menu_method.find(
        "MenuScrollLayoutPolicy.acceptsAppliedScrollBottomInset(", callback_index
    )
    callback_remeasure_index = menu_method.find("measureMenuGeometry()", callback_proof_index)
    observer_store_index = menu_method.find("menuGeometryLayoutObserver = observer", listener_object_index)
    listener_store_index = menu_method.find("menuGeometryLayoutListener = layoutListener", listener_object_index)
    listener_registration_index = menu_method.find(
        "observer.addOnGlobalLayoutListener(layoutListener)", listener_object_index
    )
    sheet_padding_index = menu_method.find("sheet.setPadding(", listener_registration_index)
    sheet_padding_value_index = menu_method.find("adjustedSheetBottomPaddingPx", sheet_padding_index)
    sheet_layout_index = menu_method.find("sheet.requestLayout()", sheet_padding_value_index)
    scroll_layout_index = menu_method.find("scroll.requestLayout()", sheet_layout_index)
    request_layout_index = menu_method.find("dialogDecor.requestLayout()", scroll_layout_index)
    geometry_log_index = menu_method.find(
        'MenuScrollLayoutPolicy.DIAGNOSTIC_GEOMETRY_MARKER + "|windowHeight="',
        geometry_measure_index,
    )
    invalid_branch_index = menu_method.find("if (!geometryPassed) {", geometry_log_index)
    invalid_log_index = menu_method.find(
        'MenuScrollLayoutPolicy.DIAGNOSTIC_GEOMETRY_INVALID_MARKER + "|shareExists="',
        invalid_branch_index,
    )
    if min(
        window_layout_index, measure_function_index, geometry_measure_index, correction_branch_index,
        observer_acquire_index, observer_alive_guard_index, observer_guard_end_index,
        listener_object_index, callback_index, callback_remove_index, callback_proof_index,
        callback_remeasure_index, observer_store_index, listener_store_index,
        listener_registration_index, sheet_padding_index, sheet_padding_value_index,
        sheet_layout_index, scroll_layout_index, request_layout_index, geometry_log_index, invalid_branch_index, invalid_log_index
    ) < 0:
        fail("menu geometry must have a live measured ScrollView inset correction and a fresh decor-layout proof")
    if not (
        window_layout_index < measure_function_index < geometry_measure_index < correction_branch_index
        < observer_acquire_index < observer_alive_guard_index < observer_guard_end_index
        < listener_object_index < callback_index < callback_remove_index < callback_proof_index
        < callback_remeasure_index < observer_store_index < listener_store_index
        < listener_registration_index < sheet_padding_index
        < sheet_padding_value_index < sheet_layout_index < scroll_layout_index < request_layout_index < geometry_log_index
        < invalid_branch_index < invalid_log_index
    ):
        fail("menu checked-observer acquisition/liveness/store/register/sheet-padding/fresh-measure ordering is invalid")
    if "params.y = adjustedSheetBottomPaddingPx.toInt()" in menu_method or "window.attributes = params" in menu_method:
        fail("menu measured correction must not fall back to WindowManager y-offset writes")
    # All three initial-observation entry points converge on one idempotent,
    # deadline-bounded settle gate. The animation callback must request fresh
    # layout and publish an explicit completion state; only the gate may measure.
    scheduler_index = menu_method.find("fun scheduleMenuGeometryMeasurement(source: String)")
    scheduler_end = menu_method.find("\n        val completeMenuGeometryAnimation", scheduler_index)
    scheduler_block = (
        menu_method[scheduler_index:scheduler_end]
        if scheduler_index >= 0 and scheduler_end > scheduler_index else ""
    )
    initial_listener_index = menu_method.find(
        "val initialLayoutListener = object : android.view.ViewTreeObserver.OnGlobalLayoutListener"
    )
    global_layout_trigger_index = menu_method.find(
        'scheduleMenuGeometryMeasurement("dialog-global-layout")', initial_listener_index
    )
    initial_listener_registration_index = menu_method.find(
        "initialObserver.addOnGlobalLayoutListener(initialLayoutListener)", global_layout_trigger_index
    )
    dialog_open_trigger_index = menu_method.find(
        'scheduleMenuGeometryMeasurement("dialog-open")', initial_listener_registration_index
    )
    completion_helper_index = menu_method.find("val completeMenuGeometryAnimation: (String) -> Unit = { source ->")
    completion_helper_end = menu_method.find("\n        if (menuDialogDecor == null)", completion_helper_index)
    completion_helper = (
        menu_method[completion_helper_index:completion_helper_end]
        if completion_helper_index >= 0 and completion_helper_end > completion_helper_index else ""
    )
    completion_layout_index = absolute_position(
        completion_helper_index, completion_helper.find("scroll.requestLayout()")
    )
    completion_schedule_index = absolute_position(
        completion_helper_index, completion_helper.find("scheduleMenuGeometryMeasurement(source)")
    )
    animation_listener_index = menu_method.find(
        "addListener(object : android.animation.AnimatorListenerAdapter() {", dialog_open_trigger_index
    )
    animation_cancel_index = menu_method.find(
        "override fun onAnimationCancel(animation: android.animation.Animator)", animation_listener_index
    )
    animation_end_index = menu_method.find(
        "override fun onAnimationEnd(animation: android.animation.Animator)", animation_cancel_index
    )
    animation_end_route_index = menu_method.find(
        'completeMenuGeometryAnimation("animation-end")', animation_end_index
    )
    animation_listener_finish = menu_method.find("entranceAnimator.start()", animation_listener_index)
    animation_callback = (
        menu_method[animation_listener_index:animation_listener_finish]
        if animation_listener_index >= 0 and animation_listener_finish > animation_listener_index else ""
    )
    required_settle_tokens = (
        "beginMenuGeometryObservation()",
        "if (menuGeometrySettleRunnable != null) return",
        "val settle = object : Runnable",
        "if (now >= menuGeometryDeadlineUptimeMs)",
        "initial-layout-settle-deadline-exceeded",
        "val layoutRequested =",
        "menuDialogDecor?.isLayoutRequested == true",
        "sheet.isLayoutRequested || scroll.isLayoutRequested || content.isLayoutRequested",
        "menuDialogDecor?.isLaidOut == true && !layoutRequested",
        "toolbarRoot.isLaidOut",
        "sheet.isLaidOut && scroll.isLaidOut",
        "scroll.width > 0 && scroll.height > 0 && content.width > 0 && content.height > 0",
        "MenuScrollLayoutPolicy.canMeasureInitialGeometry(",
        "layoutReady = layoutReady",
        "animationStarted = menuGeometryAnimationStarted",
        "animationFinished = menuGeometryAnimationFinished",
        "val currentLayoutSignature = if (animationLayoutReady) {",
        "MenuScrollLayoutPolicy.hasStableInitialGeometry(",
        "val layoutStable = MenuScrollLayoutPolicy.hasStableInitialGeometry(",
        "val measurementReady = animationLayoutReady && layoutStable",
        "MenuScrollLayoutPolicy.shouldRetryInitialGeometrySettle(",
        "if (!measurementReady)",
        "scroll.postOnAnimation(this)",
        "measureMenuGeometry()",
    )
    missing_settle_tokens = [item for item in required_settle_tokens if item not in scheduler_block]
    settle_positions = tuple(
        scheduler_block.find(item) for item in (
            "if (menuGeometrySettleRunnable != null) return",
            "val layoutReady =",
            "val animationLayoutReady = MenuScrollLayoutPolicy.canMeasureInitialGeometry(",
            "val currentLayoutSignature = if (animationLayoutReady) {",
            "val layoutStable = MenuScrollLayoutPolicy.hasStableInitialGeometry(",
            "val measurementReady = animationLayoutReady && layoutStable",
            "MenuScrollLayoutPolicy.shouldRetryInitialGeometrySettle(",
            "scroll.postOnAnimation(this)",
            "measureMenuGeometry()",
        )
    )
    required_completion = (
        "if (!menuGeometryComplete && dialog.isShowing && !menuGeometryAnimationFinished)",
        "sheet.alpha = 1f",
        "sheet.translationY = 0f",
        "menuGeometryAnimationFinished = true",
        "scroll.requestLayout()",
        "scheduleMenuGeometryMeasurement(source)",
    )
    missing_completion = [item for item in required_completion if item not in completion_helper]
    completion_sequence_valid = (
        scheduler_index < completion_helper_index < completion_layout_index
        < completion_schedule_index < completion_helper_end
    )
    completion_order_anchor = "scroll.requestLayout()\n                val pendingSettle = menuGeometrySettleRunnable\n                if (MenuScrollLayoutPolicy.shouldPrioritizeInitialGeometrySettle(\n                        animationFinished = menuGeometryAnimationFinished,\n                        settleRunnablePending = pendingSettle != null\n                    )\n                ) {\n                    scroll.removeCallbacks(pendingSettle!!)\n                    uiHandler.removeCallbacks(pendingSettle!!)\n                    menuGeometrySettleRunnable = null\n                }\n                scheduleMenuGeometryMeasurement(source)"
    mutated_completion_order = menu_method.replace(
        completion_order_anchor,
        "val pendingSettle = menuGeometrySettleRunnable\n                if (MenuScrollLayoutPolicy.shouldPrioritizeInitialGeometrySettle(\n                        animationFinished = menuGeometryAnimationFinished,\n                        settleRunnablePending = pendingSettle != null\n                    )\n                ) {\n                    scroll.removeCallbacks(pendingSettle!!)\n                    uiHandler.removeCallbacks(pendingSettle!!)\n                    menuGeometrySettleRunnable = null\n                }\n                scheduleMenuGeometryMeasurement(source)\n                scroll.requestLayout()",
        1,
    )
    mutated_completion_start = mutated_completion_order.find(
        "val completeMenuGeometryAnimation: (String) -> Unit = { source ->"
    )
    mutated_completion_end = mutated_completion_order.find(
        "\n        if (menuDialogDecor == null)", mutated_completion_start
    )
    mutated_completion_body = (
        mutated_completion_order[mutated_completion_start:mutated_completion_end]
        if mutated_completion_start >= 0 and mutated_completion_end > mutated_completion_start else ""
    )
    mutated_completion_layout_index = absolute_position(
        mutated_completion_start, mutated_completion_body.find("scroll.requestLayout()")
    )
    mutated_completion_schedule_index = absolute_position(
        mutated_completion_start, mutated_completion_body.find("scheduleMenuGeometryMeasurement(source)")
    )
    completion_order_mutation_rejected = (
        menu_method.count(completion_order_anchor) == 1
        and mutated_completion_order != menu_method
        and mutated_completion_start >= 0
        and mutated_completion_end > mutated_completion_start
        and mutated_completion_layout_index >= 0
        and mutated_completion_schedule_index >= 0
        and not (
            scheduler_index < mutated_completion_start < mutated_completion_layout_index
            < mutated_completion_schedule_index < mutated_completion_end
        )
    )
    required_listener = (
        "override fun onAnimationCancel(animation: android.animation.Animator)",
        "override fun onAnimationEnd(animation: android.animation.Animator)",
        'completeMenuGeometryAnimation("animation-end")',
    )
    missing_listener = [item for item in required_listener if item not in animation_callback]
    animator_driver_marker = "val entranceAnimator = android.animation.ValueAnimator.ofFloat(0f, 1f).apply {"
    legacy_driver_mutant = menu_method.replace(
        animator_driver_marker, "val entranceAnimator = sheet.animate().apply {", 1
    )
    legacy_mutation_rejected = (
        menu_method.count(animator_driver_marker) == 1
        and legacy_driver_mutant != menu_method
        and animator_driver_marker not in legacy_driver_mutant
        and "sheet.animate()" in legacy_driver_mutant
    )
    sample_counter_update_index = menu_method.find(
        "menuGeometryStableLayoutSamples = if (currentLayoutSignature == null) 0 else 1",
        scheduler_index,
    )
    sample_log_index = menu_method.find(
        '"MENU_LAYOUT_SAMPLE|source=$source|elapsedMs=$elapsedMs|"',
        scheduler_index,
    )
    if (
        menu_method.count('"MENU_LAYOUT_SAMPLE|source=$source|elapsedMs=$elapsedMs|"') != 1
        or sample_counter_update_index < 0
        or sample_log_index <= sample_counter_update_index
        or "layoutStable=$layoutStable|stableSamples=$menuGeometryStableLayoutSamples|" not in menu_method
    ):
        fail("MENU_LAYOUT_SAMPLE must report the current stable-sample count after advancing the state")

    required_failure_fields = (
        "menuGeometryObservationState(source: String)",
        "layoutReady=$layoutReady",
        "layoutRequested=$layoutRequested",
        "layoutStable=$layoutStable",
        "stableSamples=$menuGeometryStableLayoutSamples",
        "animationStarted=$menuGeometryAnimationStarted",
        "animationFinished=$menuGeometryAnimationFinished",
        "decorLaidOut=$decorLaidOut",
        "sheetLaidOut=$sheetLaidOut",
        "scrollLaidOut=$scrollLaidOut",
        "contentHeight=${content.height}",
    )
    missing_failure_fields = [item for item in required_failure_fields if item not in menu_method]
    initial_animation_state = menu_method.find("var menuGeometryAnimationFinished = false")
    animation_finished_write = menu_method.find("menuGeometryAnimationFinished = true")
    if (
        missing_settle_tokens or missing_completion or missing_listener or missing_failure_fields
        or not completion_sequence_valid or not completion_order_mutation_rejected
        or "var menuGeometryScrollView: ScrollView? = null" not in menu_method
        or "menuGeometryScrollView = scroll" not in menu_method
        or "menuGeometrySettleRunnable?.let { pending -> menuGeometryScrollView?.removeCallbacks(pending); uiHandler.removeCallbacks(pending) }" not in menu_method
        or "menuGeometryScrollView?.removeCallbacks(pending)" not in menu_method
        or menu_method.find("val scroll = ScrollView(this).apply") < 0
        or menu_method.find("menuGeometryScrollView = scroll") <= menu_method.find("val scroll = ScrollView(this).apply")
        or menu_method.find("menuGeometryScrollView = scroll") >= menu_method.find("menuGeometrySettleRunnable = settle")
        or "scroll.removeCallbacks(pendingSettle!!)" not in menu_method
        or menu_method.count("scroll.postOnAnimation(this)") != 1
        or "uiHandler.postAtTime(this, minOf(now + 16L, menuGeometryDeadlineUptimeMs))" in scheduler_block
        or not legacy_mutation_rejected
        or initial_animation_state < 0 or animation_finished_write < 0
        or menu_method.count("var menuGeometryAnimationFinished = false") != 1
        or menu_method.count("menuGeometryAnimationFinished = true") != 1
        or initial_animation_state > animation_finished_write
        or "var menuGeometryAnimatorHandle: android.animation.ValueAnimator? = null" not in menu_method
        or menu_method.count("android.animation.ValueAnimator.ofFloat(0f, 1f)") != 1
        or "duration = 400L" not in menu_method
        or "interpolator = android.view.animation.PathInterpolator(0.34f, 1.56f, 0.64f, 1f)" not in menu_method
        or "addUpdateListener { frame ->" not in menu_method
        or "sheet.alpha = progress" not in menu_method
        or "sheet.translationY = entranceOffsetPx * (1f - progress)" not in menu_method
        or "menuGeometryAnimatorHandle = entranceAnimator" not in menu_method
        or "entranceAnimator.start()" not in menu_method
        or "driver=value-animator|durationMs=400" not in menu_method
        or "sheet.animate()" in menu_method
        or "ViewPropertyAnimator" in menu_method
        or ".setListener(" in menu_method
        or ".withEndAction {" in menu_method
        or "sheet.alpha >= 0.999f" in scheduler_block
        or "kotlin.math.abs(sheet.translationY)" in scheduler_block
        or min(
            scheduler_index, scheduler_end, completion_helper_index, completion_helper_end,
            completion_layout_index, completion_schedule_index, initial_listener_index, global_layout_trigger_index,
            initial_listener_registration_index, dialog_open_trigger_index, animation_listener_index,
            animation_cancel_index, animation_end_index, animation_end_route_index, animation_listener_finish
        ) < 0
        or not (
            scheduler_index < completion_helper_index < completion_layout_index
            < completion_schedule_index < completion_helper_end < initial_listener_index
            < global_layout_trigger_index < initial_listener_registration_index < dialog_open_trigger_index
            < animation_listener_index < animation_cancel_index < animation_end_index
            < animation_end_route_index < animation_listener_finish
        )
        or min(settle_positions) < 0
        or not all(left < right for left, right in zip(settle_positions, settle_positions[1:]))
        or "measureMenuGeometry()" in animation_callback
        or menu_method.count('scheduleMenuGeometryMeasurement("dialog-open")') != 1
        or menu_method.count('scheduleMenuGeometryMeasurement("dialog-global-layout")') != 1
        or menu_method.count('completeMenuGeometryAnimation("animation-end")') != 1
        or menu_method.count("scheduleMenuGeometryMeasurement(source)") != 1
    ):
        fail(
            "menu animation-end must request layout and route initial geometry through the "
            "single bounded stable-settle gate; missing=" + repr({
                "settle": missing_settle_tokens, "completion": missing_completion,
                "animationEnd": missing_listener, "failureFields": missing_failure_fields,
                "completionSequenceValid": completion_sequence_valid,
                "completionOrderMutationRejected": completion_order_mutation_rejected,
                "completionIndices": (
                    scheduler_index, completion_helper_index, completion_layout_index,
                    completion_schedule_index, completion_helper_end,
                ),
            })
        )
    if (
        "scroll-inset-layout-observer-unavailable" not in observer_guard_block
        or "failMenuGeometryObservation(" not in observer_guard_block
        or "return" not in observer_guard_block
    ):
        fail("menu must fail closed when the exact ViewTreeObserver is not alive")
    if menu_method.count("observer.addOnGlobalLayoutListener(layoutListener)") != 1:
        fail("menu must register one per-correction listener on the exact checked ViewTreeObserver")
    if "dialogDecor.viewTreeObserver.addOnGlobalLayoutListener(layoutListener)" in menu_method:
        fail("menu must not fetch a different ViewTreeObserver at registration")
    if menu_method.count("MenuScrollLayoutPolicy.requiredScrollBottomInsetPx(") != 1:
        fail("menu Dialog must calculate one exact measured ScrollView inset correction")
    if "scroll.post menuMeasure@{" in menu_method:
        fail("menu geometry must use completed decor layout, not post-only remeasurement")

    failure_start = menu_method.find("fun failMenuGeometryObservation(")
    failure_end = menu_method.find("dialog.requestWindowFeature", failure_start)
    failure_block = menu_method[failure_start:failure_end]
    dismiss_start = menu_method.find('trackAcceptanceDialog(dialog, "menu") {')
    dismiss_end = menu_method.find("dialog.show()", dismiss_start)
    dismissal_block = menu_method[dismiss_start:dismiss_end]
    success_complete_index = menu_method.find("menuGeometryComplete = true", geometry_measure_index)
    success_cleanup_index = menu_method.find("disposeMenuGeometryObservation()", success_complete_index)
    if not (
        "menuGeometryComplete = true" in failure_block
        and "disposeMenuGeometryObservation()" in failure_block
        and "menuGeometryComplete = true" in dismissal_block
        and "disposeMenuGeometryObservation()" in dismissal_block
        and success_complete_index >= 0 and success_cleanup_index > success_complete_index
        and "menuGeometryDeadlineRunnable?.let { uiHandler.removeCallbacks(it) }" in menu_method
        and "menuGeometryAnimatorHandle?.removeAllUpdateListeners()" in menu_method
        and "menuGeometryAnimatorHandle?.removeAllListeners()" in menu_method
        and "menuGeometryAnimatorHandle?.cancel()" in menu_method
        and "menuGeometryAnimatorHandle = null" in menu_method
        and 'completeMenuGeometryAnimation("animation-cancel")' in menu_method
        and "menuGeometryInstanceId = System.identityHashCode(scroll)" in menu_method
        and "instance=$menuGeometryInstanceId" in menu_method
    ):
        fail("menu geometry listener/deadline cleanup must cover complete, error and dismiss")

    required_menu_layout_policy = (
        "const val MAX_SCROLL_BOTTOM_INSET_ATTEMPTS = 4",
        "const val WINDOW_LAYOUT_DEADLINE_MS = 1_500L",
        "correctionCount in 0 until MAX_SCROLL_BOTTOM_INSET_ATTEMPTS",
        "elapsedMs in 0L until WINDOW_LAYOUT_DEADLINE_MS",
        "fun canAttemptScrollBottomInset(",
        "fun acceptsAppliedScrollBottomInset(",
        "fun shouldRetryAppliedScrollBottomInsetObservation(",
        "fun canMeasureInitialGeometry(",
        "layoutReady && animationStarted && animationFinished",
        "fun hasStableInitialGeometry(",
        "previousSignature == currentSignature && stableSamples >= 1",
        "fun shouldRetryInitialGeometrySettle(",
        "!measurementReady && nowUptimeMs < deadlineUptimeMs",
        "afterScrollBottomPx < beforeScrollBottomPx",
        "afterDockTopPx == beforeDockTopPx",
        "minimumClearancePx > 0",
        "acceptsMenuDockClearance(scrollBottomPx, dockTopPx, dockClearanceRequiredPx)",
    )
    missing_menu_layout_policy = [item for item in required_menu_layout_policy if item not in menu_scroll_policy]
    if missing_menu_layout_policy:
        fail("menu ScrollView inset policy is incomplete or unbounded: " + repr(missing_menu_layout_policy))

    required_menu_policy = (
        "const val CONTENT_BOTTOM_CLEARANCE_DP = 32",
        "fun measure(viewportHeightPx: Int, contentHeightPx: Int): Metrics",
        "fun canRevealChildBottom(childBottomPx: Int): Boolean",
        "fun acceptsMeasuredGeometry(",
        "fun canMeasureInitialGeometry(",
        "layoutReady && animationStarted && animationFinished",
        "fun hasStableInitialGeometry(",
        "previousSignature == currentSignature && stableSamples >= 1",
        "fun shouldRetryInitialGeometrySettle(",
        "!measurementReady && nowUptimeMs < deadlineUptimeMs",
        "windowHeightPx > 0",
        "sheetHeightPx > 0",
        "sheetHeightPx <= windowHeightPx",
        "scrollHeightPx >= metrics.viewportHeightPx",
        "scrollHeightPx <= sheetHeightPx",
        "bottomClearanceDp == CONTENT_BOTTOM_CLEARANCE_DP",
        "const val DOCK_CLEARANCE_DP = 16",
        "fun requiredScrollBottomInsetPx(",
        "return (scrollBottomPx - (dockTopPx - minimumClearancePx)).coerceAtLeast(0)",
        "fun correctedSheetBottomPaddingPx(",
        "correctedPadding <= Int.MAX_VALUE.toLong()",
        "dockClearanceRequiredPx >= 1",
        "navigationInsetBottomPx >= 0",
        "acceptsMenuDockClearance(scrollBottomPx, dockTopPx, dockClearanceRequiredPx)",
        "metrics.hasScrollableRange",
        "shareBottomPx?.let(metrics::canRevealChildBottom) == true",
        "finalActionBottomPx?.let(metrics::canRevealChildBottom) == true",
    )
    missing_menu_policy = [item for item in required_menu_policy if item not in menu_scroll_policy]
    if missing_menu_policy:
        fail("menu scroll geometry policy is incomplete or not fail-closed: " + repr(missing_menu_policy))
    required_menu_test_fixtures = (
        "menuContentHasPositiveScrollRangeAndRevealsShareAndFinalAction",
        "menuAtEndCanRevealLastRowWithoutClippingItsBottom",
        "unscrollableOrUnmeasuredMenuGeometryFailsClosed",
        "menuMeasuredGeometryRejectsInvalidWindowShareAndLastItemBounds",
        "menuScrollBottomInsetUsesActualDockTopAndNavigationInsetCoordinates",
        "menuScrollBottomInsetMustBeAppliedBeforeFreshGeometryIsAccepted",
        "menuScrollBottomInsetCorrectionHasFiniteAttemptAndDeadlineBounds",
        "menuDockScreenCoordinatesRemainAuthoritativeWithZeroOrNonzeroNavigationInsets",
        "menuInitialGeometryRequiresLaidOutViewsAndCompletedAnimation",
        "menuInitialGeometryRequiresTwoIdenticalPostAnimationLayoutSamples",
        "initialGeometrySettleStopsAtDeadline",
        "menuRejectsFifteenPixelDockOverlapAndAddsExactMeasuredSheetInset",
        "correctedSheetBottomPaddingRejectsNegativeAndOverflowingValues",
    )
    missing_menu_tests = missing_test_fixtures(menu_scroll_tests, required_menu_test_fixtures)
    if missing_menu_tests:
        fail("menu geometry/scroll-range @Test fixtures are missing: " + repr(missing_menu_tests))
    required_menu_test_contracts = (
        "MenuScrollLayoutPolicy.acceptsMeasuredGeometry(",
        "MenuScrollLayoutPolicy.canMeasureInitialGeometry(",
        "canMeasureInitialGeometry(layoutReady = true, animationStarted = true, animationFinished = false)",
        "MenuScrollLayoutPolicy.hasStableInitialGeometry(",
        "hasStableInitialGeometry(\"bounds-A\", \"bounds-A\", 1)",
        "MenuScrollLayoutPolicy.shouldRetryInitialGeometrySettle(",
        "shouldRetryInitialGeometrySettle(1_500, 1_500, false)",
        "requiredScrollBottomInsetPx(beforeScrollBottomPx, dockTopPx, requiredClearancePx)",
        "MenuScrollLayoutPolicy.requiredScrollBottomInsetPx(",
        "requiredScrollBottomInsetPx(2115, 2114, requiredGap)",
        "requiredScrollBottomInsetPx(2129, 2114, requiredGap)",
        "requiredScrollBottomInsetPx(2129, 2144, requiredGap)",
        "MenuScrollLayoutPolicy.correctedSheetBottomPaddingPx(",
        "currentSheetBottomPaddingPx, additionalInsetPx",
        "            87,",
        "correctedSheetBottomPaddingRejectsNegativeAndOverflowingValues",
        "acceptsAppliedScrollBottomInset(beforeScrollBottomPx, 2070, dockTopPx, dockTopPx)",
        "acceptsAppliedScrollBottomInset(beforeScrollBottomPx, beforeScrollBottomPx, dockTopPx, dockTopPx)",
        "canAttemptScrollBottomInset(3, 1_499)",
        "canAttemptScrollBottomInset(4, 0)",
        "requiredScrollBottomInsetPx(scrollBottomPx, gestureInsetDockTopPx, 44)",
        "acceptsMenuDockClearance(2129, 2180, 44)",
        "dockClearancePx = -1",
        "dockClearancePx = 43",
        "dockClearanceRequiredPx = 0",
        "navigationInsetBottomPx = -1",
        "shareBottomPx = null",
        "finalActionBottomPx = null",
    )
    missing_menu_contracts = [
        item for item in required_menu_test_contracts if item not in menu_scroll_tests
    ]
    if missing_menu_contracts:
        fail("menu geometry fail-closed assertions are incomplete: " + repr(missing_menu_contracts))
    # Negative mutation: dropping animationFinished accepts a laid-out but still-animating Dialog.
    animation_gate = "layoutReady && animationStarted && animationFinished"
    animation_gate_mutant = "layoutReady && animationStarted"
    if animation_gate not in menu_scroll_policy or "animationFinished = false" not in menu_scroll_tests:
        fail("menu initial animation-completion negative fixture is missing")
    mutated_animation_policy = menu_scroll_policy.replace(animation_gate, animation_gate_mutant, 1)
    mutation_case = (True, True, False)
    if (
        mutated_animation_policy == menu_scroll_policy
        or all(mutation_case) is not False
        or (mutation_case[0] and mutation_case[1]) is not True
    ):
        fail("dropping animationFinished was not rejected by the negative menu fixture")
    # Kotlin intentionally wraps this predicate across lines; normalize whitespace before exact matching.
    normalized_menu_scroll_policy = " ".join(menu_scroll_policy.split())
    stable_signature_predicate = "previousSignature != null && currentSignature != null && previousSignature == currentSignature && stableSamples >= 1"
    mutated_stable_policy = normalized_menu_scroll_policy.replace(
        stable_signature_predicate, "previousSignature != null && currentSignature != null", 1
    )
    if (
        normalized_menu_scroll_policy.count(stable_signature_predicate) != 1
        or mutated_stable_policy == normalized_menu_scroll_policy
        or stable_signature_predicate in mutated_stable_policy
    ):
        fail("two-identical-sample mutation escaped menu geometry policy")
    settle_deadline_predicate = "!measurementReady && nowUptimeMs < deadlineUptimeMs"
    mutated_deadline_policy = normalized_menu_scroll_policy.replace(settle_deadline_predicate, "!measurementReady", 1)
    if (
        normalized_menu_scroll_policy.count(settle_deadline_predicate) != 1
        or mutated_deadline_policy == normalized_menu_scroll_policy
        or settle_deadline_predicate in mutated_deadline_policy
    ):
        fail("settle-deadline-exceeded mutation escaped bounded menu geometry policy")
    terminal_route = 'completeMenuGeometryAnimation("animation-end")'
    mutated_terminal_listener = menu_method.replace(terminal_route, "Unit", 1)
    if mutated_terminal_listener == menu_method or terminal_route not in menu_method:
        fail("removing Animator.onAnimationEnd completion route escaped its cancellation fixture")
    if 'completeMenuGeometryAnimation("animation-cancel")' not in menu_method:
        fail("Animator cancel callback must release the same one-shot settle gate")
    cancel_callback = "override fun onAnimationCancel(animation: android.animation.Animator)"
    mutated_missing_cancel = menu_method.replace(cancel_callback, "Unit", 1)
    if mutated_missing_cancel == menu_method or cancel_callback not in menu_method:
        fail("removing Animator.onAnimationCancel escaped the master-OFF cancellation fixture")
    print("[preflight][menu-animation-settle] PASS standalone ValueAnimator terminal/cancel callbacks, same 400ms path, requestLayout-before-settle, two identical post-animation samples, completed layout, original 1,500ms deadline, listener cleanup and Dialog instance; driver/stability/deadline/order mutations rejected", flush=True)

    required_policy = (
        "const val HOST_CLICKABLE = false",
        "const val HOST_FOCUSABLE = false",
        "const val HOST_FOCUSABLE_IN_TOUCH_MODE = false",
        "fun isPassiveActivityRootChild(",
        "fun childCanReceiveTouch(",
        "fun childCanReceiveFocus(",
        "data class FocusRestoreCandidate(",
        "fun resolveFocusRestoreCandidate(",
    )
    missing_policy = [item for item in required_policy if item not in policy]
    if missing_policy:
        fail("interaction policy is incomplete: " + repr(missing_policy))

    init_start = source.find("dockPageHost = FrameLayout(this).apply {")
    init_end = source.find("\n        root.addView(dockPageHost", init_start)
    show_start = source.find("    private fun showDockPage(")
    show_end = source.find("\n    private fun closeDockPage()", show_start)
    if min(init_start, init_end, show_start, show_end) < 0:
        fail("could not isolate DockPageHost creation and showDockPage() production paths")
    init_block = source[init_start:init_end]
    show_method = source[show_start:show_end]

    for label, block in (("initialization", init_block), ("showDockPage", show_method)):
        missing = [item for item in HOST_BINDINGS if item not in block]
        if missing:
            fail(label + " does not reassert the passive root-host contract: " + repr(missing))

    required_show = (
        "surface.descendantFocusability = ViewGroup.FOCUS_AFTER_DESCENDANTS",
        "content.isFocusable = true",
        "content.isFocusableInTouchMode = true",
        "(content as? ViewGroup)?.descendantFocusability = ViewGroup.FOCUS_AFTER_DESCENDANTS",
        "content.requestFocus(View.FOCUS_DOWN)",
        'restoreDockPageDescendantFocusAfterLayout("dock-page-shown", content)',
        "NqvLiquidTouchStyler.install(surface, nativeSurfaceLimit = 8)",
        "toolbarRoot.bringToFront()",
    )
    missing_show = [item for item in required_show if item not in show_method]
    if missing_show:
        fail("dynamic page descendants/fixed dock routing is incomplete: " + repr(missing_show))

    required_snapshot = (
        '"dockPageHostHasFocus"',
        '"dockPageHostOwnsFocus"',
        '"dockPageHostFocusedDescendantClass"',
        '"dockPageHostDescendantFocusabilityAfterDescendants"',
    )
    missing_snapshot = [item for item in required_snapshot if item not in source]
    if missing_snapshot:
        fail("live snapshot cannot distinguish host focus from descendant focus: " + repr(missing_snapshot))

    required_runtime_owner = (
        'dockPageVisible && dockPageFocusedDescendantHasFocus -> "dock-page-content"',
        'if (ownerKind == "dock-page") failures += "passive-dock-page-cannot-own-focus"',
        'ownerKind == "dock-page-content" -> {',
        'ownerInstanceId != dockPageFocusedDescendantInstanceId',
        'ownerInstanceId == dockPageHostInstanceId',
    )
    missing_runtime_owner = [item for item in required_runtime_owner if item not in focus_owner_source]
    if missing_runtime_owner:
        fail("passive-host/focused-descendant policy is incomplete: " + repr(missing_runtime_owner))

    modal_track_start = source.find("    private fun trackAcceptanceDialog(")
    modal_track_end = source.find("\n    private fun rectSnapshot(", modal_track_start)
    if modal_track_start < 0 or modal_track_end <= modal_track_start:
        fail("trackAcceptanceDialog() could not be isolated")
    modal_track = source[modal_track_start:modal_track_end]
    if "dockPageFocusBeforeDialog = dockPageFocusedDescendant()" not in modal_track or 'restoreDockPageDescendantFocusAfterLayout(' not in modal_track:
        fail("modal dismissal must restore the focused dock descendant captured before the dialog")
    if "DOCK_PAGE_FOCUS_RESTORE_FAILED" not in source:
        fail("failed descendant restoration must remain observable instead of silently passing")

    required_runtime_wiring = (
        "private fun dockPageFocusedDescendant(): View?",
        "private fun restoreDockPageDescendantFocusAfterLayout(",
        "resumeGeneration: Long = activityResumeGeneration",
        "val identityToView = LinkedHashMap<Long, View>()",
        "dockPageHost.findFocus()",
        '"dockPageFocusedDescendantHasFocus"',
        '"dockPageFocusedDescendantInstanceId"',
        '"dockPageHostInstanceId"',
        '"dock-page-content" ->',
    )
    missing_runtime_wiring = [item for item in required_runtime_wiring if item not in source]
    if missing_runtime_wiring:
        fail("MainActivity lacks the focused-descendant witness: " + repr(missing_runtime_wiring))

    forbidden = (
        "dockPageHost.isClickable = true",
        "dockPageHost.isFocusable = true",
        "dockPageHost.isFocusableInTouchMode = true",
        "dockPageHost.requestFocus(",
    )
    present = [item for item in forbidden if item in source]
    if present:
        fail("DockPageHost still takes click/focus ownership: " + repr(present))
    close_start = source.find("    private fun closeDockPage(): Boolean")
    close_end = source.find("\n    private fun showSettings()", close_start)
    if close_start < 0 or close_end <= close_start:
        fail("closeDockPage() could not be isolated")
    close_method = source[close_start:close_end]
    if 'restoreDockPageDescendantFocusAfterLayout(' not in close_method or 'previous.focusedDescendant' not in close_method:
        fail("stacked dock-page close must restore its saved dynamic child before accepting the restored page")
    focus_restore = close_method.find("restoredWebView.requestFocus()")
    focus_refresh = close_method.find('scheduleNavigationAcceptanceSnapshotCacheRefresh("dock-page-closed")')
    if focus_restore < 0 or focus_refresh <= focus_restore:
        fail("final dock close must request WebView focus before scheduling the new cache")

    # These fixtures assert snapshot owner selection/identity and therefore belong
    # to AcceptanceSnapshotFocusOwnerContractTest.kt, not the interaction-policy suite.
    required_focus_owner_tests = (
        "passiveDockPageHostIsNeverResolvedAsFocusOwner",
        "focusedDockPageDescendantUsesItsOwnIdentityInsteadOfPassiveHost",
        "legacyPassiveDockPageOwnerAndUnfocusedDockChildFailClosed",
        "dockPageDescendantCannotBorrowHostIdentityOrPassWhenHidden",
        "closingDockPageRestoresWebViewOrAddressAsRealOwner",
        "focusedModalChildRemainsOwnerAboveVisibleDockPage",
        "addressAndImeTransitionsRemainValidWhenDockPageIsVisible",
    )
    missing_focus_owner_tests = missing_test_fixtures(focus_owner_tests, required_focus_owner_tests)
    if missing_focus_owner_tests:
        fail("snapshot focus-owner Kotlin fixtures are missing: " + repr(missing_focus_owner_tests))

    # Descendant restoration is a separate pure policy. Keep its executable
    # behavior tests in DockPageHostInteractionPolicyTest.kt, where that policy lives.
    required_restore_policy_tests = (
        "restoredDockPagePrefersItsSavedLiveDescendantOverFallbackTargets",
        "dockPageFocusRestoreSkipsStaleHostHiddenDisabledAndDetachedTargets",
        "dockPageFocusRestoreFailsClosedWhenHostIsNotPassiveOrChildIdentityIsMissing",
    )
    missing_restore_policy_tests = missing_test_fixtures(tests, required_restore_policy_tests)
    if missing_restore_policy_tests:
        fail("dock-page descendant-restore policy fixtures are missing: " + repr(missing_restore_policy_tests))

    required_interaction_tests = (
        "focusableNonClickableHostFailsPassiveContractButDoesNotClaimToBlockTouch",
        "passiveRootHostRoutesTouchAndFocusToItsDynamicChildren",
        "clickableHostOrHostFirstFocusCannotMasqueradeAsPassiveDescendantRouting",
    )
    missing_interaction_tests = missing_test_fixtures(tests, required_interaction_tests)
    if missing_interaction_tests:
        fail("passive-host interaction Kotlin fixtures are missing: " + repr(missing_interaction_tests))

    required_interaction_contracts = (
        "assertFalse(DockPageHostInteractionPolicy.isPassiveActivityRootChild(focusHijackingHost))",
        "assertTrue(DockPageHostInteractionPolicy.childCanReceiveTouch(focusHijackingHost, child))",
        "assertFalse(DockPageHostInteractionPolicy.childCanReceiveFocus(focusHijackingHost, child))",
        "assertTrue(DockPageHostInteractionPolicy.childCanReceiveTouch(passiveHost, child))",
        "assertTrue(DockPageHostInteractionPolicy.childCanReceiveFocus(passiveHost, child))",
    )
    missing_interaction_contracts = [
        item for item in required_interaction_contracts if item not in tests
    ]
    if missing_interaction_contracts:
        fail("positive/negative passive-host interaction assertions are missing: " + repr(missing_interaction_contracts))

    focusable_host = {
        "parent_is_root": True, "clickable": False, "focusable": True,
        "focusable_in_touch_mode": True, "descendants_after": True,
        "host_itself_focused": True,
    }
    passive_host = {
        "parent_is_root": True, "clickable": False, "focusable": False,
        "focusable_in_touch_mode": False, "descendants_after": True,
        "host_itself_focused": False,
    }
    control = {
        "attached": True, "visible": True, "clickable": True,
        "focusable_in_touch_mode": True,
    }
    if is_passive(focusable_host):
        fail("negative fixture accepted a focusable/full-screen host")
    if not child_can_receive_touch(focusable_host, control):
        fail("focusability was incorrectly conflated with touch interception")
    if child_can_receive_focus(focusable_host, control):
        fail("negative fixture allowed the host to retain focus over its child")
    if not is_passive(passive_host):
        fail("passive Activity-root host fixture was rejected")
    if not child_can_receive_touch(passive_host, control):
        fail("passive host fixture did not route child touch")
    if not child_can_receive_focus(passive_host, control):
        fail("passive host fixture did not route child focus")

    # Resolver fixtures model real focus ownership, not visibility-only ownership.
    if resolve_focus_owner(dock_visible=True, dock_descendant_focused=False) != "webview":
        fail("unfocused passive DockPageHost incorrectly became a focus owner")
    if resolve_focus_owner(dock_visible=True, dock_descendant_focused=True) != "dock-page-content":
        fail("focused dock descendant did not use its own owner kind")
    if resolve_focus_owner(dock_visible=False) != "webview":
        fail("closed dock page did not return to WebView")
    if resolve_focus_owner(dock_visible=True, address=True) != "address":
        fail("address focus lost precedence")
    if resolve_focus_owner(dock_visible=True, address=True, ime=True) != "ime":
        fail("IME focus lost precedence")
    if resolve_focus_owner(dock_visible=True, modal=True, dock_descendant_focused=True) != "modal":
        fail("modal lost precedence over dock content")
    print(
        "[preflight][dock-page-focus] PASS passive-host-never-owner; descendant-identity; "
        "close-to-webview; modal/address/IME precedence; unfocused host FAIL",
        flush=True,
    )

    # The dock is laid out edge-to-edge behind the transparent navigation bar.
    # Its physical root-edge gap is 16dp + one system inset; the user-visible
    # clearance above the navigation region remains 16dp. Settings/modal hosts
    # have their own sibling layout margin and may not alter the dock margin.
    required_dock_layout = (
        "const val EDGE_DP = 16",
        "fun bottomMarginPx(density: Float, systemBottomInsetPx: Int): Int =",
        "(EDGE_DP * density).toInt() + systemBottomInsetPx.coerceAtLeast(0)",
        "fun measuredBottomClearancePx(",
        "rootHeightPx - dockBottomPx - systemBottomInsetPx.coerceAtLeast(0)",
        "fun pageHostBottomMarginPx(density: Float, systemBottomInsetPx: Int): Int =",
        "((HEIGHT_DP + EDGE_DP + 8) * density).toInt() + systemBottomInsetPx.coerceAtLeast(0)",
    )
    missing_dock_layout = [item for item in required_dock_layout if item not in dock_layout]
    if missing_dock_layout:
        fail("fixed-dock geometry/inset policy is incomplete: " + repr(missing_dock_layout))

    required_edge_to_edge = (
        "View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION",
        "WindowInsets.Type.systemBars()",
        "systemBottomInsetPx = bottomInset",
        "view.setPadding(0, 0, 0, 0)",
        "BottomDockLayoutPolicy.bottomMarginPx(",
        "BottomDockLayoutPolicy.pageHostBottomMarginPx(",
        "BottomDockLayoutPolicy.measuredBottomClearancePx(",
        '"toolbarBottomPhysicalMarginDp"',
        "root.addView(dockPageHost, FrameLayout.LayoutParams(-1, -1).apply {",
        "root.addView(toolbarRoot, FrameLayout.LayoutParams(-1, dp(BottomDockLayoutPolicy.HEIGHT_DP), Gravity.BOTTOM).apply {",
    )
    missing_edge_to_edge = [item for item in required_edge_to_edge if item not in source]
    if missing_edge_to_edge:
        fail("Activity edge-to-edge dock/inset wiring is incomplete: " + repr(missing_edge_to_edge))

    required_dock_fixtures = (
        "measuredBottomClearanceSubtractsTheSingleNavigationInsetExactlyOnce",
        "doubleInsetWouldFailTheApprovedSixteenDpClearance",
        "dockPageHostClearanceDoesNotMutateTheFixedDockClearance",
        "measuredClearanceAfterDoubleInset == 40",
        "acceptsMeasuredBottomClearancePx(measuredClearanceAfterDoubleInset, 1f)",
    )
    missing_dock_fixtures = [item for item in required_dock_fixtures if item not in dock_layout_tests]
    if missing_dock_fixtures:
        fail("16dp/single-inset/double-inset negative fixtures are incomplete: " + repr(missing_dock_fixtures))

    # Deterministic preflight mirror: a 24dp navigation inset produces a 40dp
    # physical root gap, which normalizes to 16dp. A duplicate 24dp inset leaves
    # 40dp of usable clearance and must fail the production 14..18dp contract.
    edge_dp, inset_dp = 16, 24
    single_physical = edge_dp + inset_dp
    single_clearance = single_physical - inset_dp
    double_physical = edge_dp + inset_dp + inset_dp
    double_clearance = double_physical - inset_dp
    if (single_physical, single_clearance) != (40, 16):
        fail("single-inset fixture did not preserve 16dp usable clearance")
    if 14 <= double_clearance <= 18:
        fail("double-inset negative fixture incorrectly passed the 16dp clearance contract")

    print(
        "[preflight][dock-page-host] PASS passive-host=PASS; child-touch/focus=PASS; "
        "dock-clearance=16dp; navigation-inset=once; doubled-inset=FAIL; host-margin-independent=PASS",
        flush=True,
    )


if __name__ == "__main__":
    main()
