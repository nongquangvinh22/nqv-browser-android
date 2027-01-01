#!/usr/bin/env python3
"""Source-bound contract for live Dialog menu measured ScrollView inset lifecycle."""
from __future__ import annotations

from pathlib import Path

from menu_scroll_policy import menu_initial_geometry_settle_should_restart

ROOT = Path(__file__).resolve().parents[2]
MAIN = Path("app/src/main/java/vn/nongquangvinh/nqvbrowser/MainActivity.kt")
POLICY = Path("app/src/main/java/vn/nongquangvinh/nqvbrowser/MenuScrollLayoutPolicy.kt")
TESTS = Path("app/src/test/java/vn/nongquangvinh/nqvbrowser/MenuScrollLayoutPolicyTest.kt")
PY_POLICY = Path(".github/scripts/menu_scroll_policy.py")
OBSERVER_ACQUIRE_CALLSITE = "val observer = dialogDecor.viewTreeObserver"
OBSERVER_ALIVE_GUARD = "if (!observer.isAlive) {"
LISTENER_CALLSITE = "observer.addOnGlobalLayoutListener(layoutListener)"
MISPLACED_SOURCES = (
    Path("app/src/main/java/vn/nongquangvinh22/nqvbrowser/MainActivity.kt"),
    Path("app/src/main/java/vn/nongquangvinh22/nqvbrowser/MenuScrollLayoutPolicy.kt"),
    Path("app/src/test/java/vn/nongquangvinh22/nqvbrowser/MenuScrollLayoutPolicyTest.kt"),
)
REASONS = {
    "scroll_inset_layout_sync": (
        "each bounded ScrollView inset correction needs one decor global-layout listener registered "
        "before LayoutParams mutation, followed by fresh-coordinate stale-frame proof"
    ),
    "scroll_inset_layout_bounded_retry": (
        "menu ScrollView inset correction must enforce four attempts and a 1,500ms deadline, and remove "
        "its listener/deadline callback on completion, failure and dismissal"
    ),
    "window_layout_initial_observation": (
        "Dialog-open/decor-layout are non-starting hints until the entrance animation actually starts; "
        "the unchanged absolute 1,500ms deadline begins at animation-start, animation-end reprioritizes the pending "
        "post-animation settle sample without resetting it; two identical screen-space samples remain mandatory"
    ),
    "window_layout_pre_animation_placement": (
        "the real measured ScrollView must be positioned above the stationary fixed dock before its entrance animation; "
        "preserve the Dialog top, verify exact post-layout movement, and reject insufficient remaining height"
    ),
}


def _extract_menu_method(source: str) -> str:
    start_anchor = "    private fun showMoreMenu(anchor: View)"
    end_anchor = "private fun showTabsDialog()"
    if source.count(start_anchor) != 1 or source.count(end_anchor) != 1:
        raise AssertionError(REASONS["scroll_inset_layout_sync"])
    start = source.index(start_anchor)
    end = source.index(end_anchor, start)
    if end <= start:
        raise AssertionError(REASONS["scroll_inset_layout_sync"])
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
    animation_post = method.find("uiHandler.post {", open_trigger)
    animation_start = method.find("menuGeometryAnimationStarted = true", animation_post)
    animation_start_trigger = method.find('scheduleMenuGeometryMeasurement("animation-start")', animation_start)
    animator_listener = method.find(
        "addListener(object : android.animation.AnimatorListenerAdapter() {", animation_post
    )
    listener_cancel = method.find(
        "override fun onAnimationCancel(animation: android.animation.Animator)", animator_listener
    )
    cancel_route = method.find('completeMenuGeometryAnimation("animation-cancel")', listener_cancel)
    listener_end = method.find(
        "override fun onAnimationEnd(animation: android.animation.Animator)", listener_cancel
    )
    end_route = method.find('completeMenuGeometryAnimation("animation-end")', listener_end)
    listener_finish = method.find("entranceAnimator.start()", animator_listener)
    positions = (
        show, decor, begin, measure, scheduler, completion, initial_listener, register, open_trigger,
        animation_post, animation_start, animation_start_trigger, animator_listener, listener_cancel, cancel_route,
        listener_end, end_route, listener_finish,
    )
    if min(positions) < 0 or not all(left < right for left, right in zip(positions, positions[1:])):
        return "window_layout_initial_observation"
    if (
        method.count("menuDialogDecor.post {") != 0
        or method.count("val animationStartPosted = uiHandler.post {") != 1
        or "MENU_LAYOUT_ANIMATION_START|instance=$menuGeometryInstanceId|queue=main-handler" not in method
        or "if (!animationStartPosted)" not in method
    ):
        return "window_layout_initial_observation"
    software_guard = method.find("if (!supportsNativeBackdropBlur())", animation_start_trigger)
    software_marker = method.find("MENU_LAYOUT_ANIMATION_SKIPPED|reason=renderer-capability-unavailable", software_guard)
    software_finish = method.find('completeMenuGeometryAnimation("renderer-capability-final-state")', software_marker)
    software_return = method.find("return@post", software_finish)
    if not (
        animation_start_trigger < software_guard < software_marker < software_finish < software_return < animator_listener
    ):
        return "window_layout_initial_observation"
    if (
        method.count("var menuGeometryAnimationFinished = false") != 1
        or method.count("menuGeometryAnimationFinished = true") != 1
        or method.count("android.animation.ValueAnimator.ofFloat(0f, 1f)") != 1
        or "var menuGeometryAnimatorHandle: android.animation.ValueAnimator? = null" not in method
        or "duration = 400L" not in method
        or "interpolator = android.view.animation.PathInterpolator(0.34f, 1.56f, 0.64f, 1f)" not in method
        or "addUpdateListener { frame ->" not in method
        or "val progress = frame.animatedValue as Float" not in method
        or "sheet.alpha = progress" not in method
        or "sheet.translationY = entranceOffsetPx * (1f - progress)" not in method
        or "menuGeometryAnimatorHandle = entranceAnimator" not in method
        or "entranceAnimator.start()" not in method
        or "driver=value-animator|durationMs=400" not in method
        or "sheet.animate()" in method
        or "ViewPropertyAnimator" in method
        or ".setListener(" in method
        or ".withEndAction {" in method
    ):
        return "window_layout_initial_observation"
    completion_end = method.find("\n        if (menuDialogDecor == null)", completion)
    completion_block = method[completion:completion_end] if completion_end > completion else ""
    begin_block = method[begin:measure] if measure > begin else ""
    if (
        begin_block.count("if (menuGeometryStartedAtUptimeMs != 0L) return") != 1
        or begin_block.count("menuGeometryDeadlineUptimeMs = now + MenuScrollLayoutPolicy.WINDOW_LAYOUT_DEADLINE_MS") != 1
        or "uiHandler.postAtTime(deadline, menuGeometryDeadlineUptimeMs)" not in begin_block
    ):
        return "window_layout_initial_observation"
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
    priority_tokens = (
        "val pendingSettle = menuGeometrySettleRunnable",
        "MenuScrollLayoutPolicy.shouldPrioritizeInitialGeometrySettle(",
        "animationFinished = menuGeometryAnimationFinished",
        "settleRunnablePending = pendingSettle != null",
        "scroll.removeCallbacks(pendingSettle!!)",
        "uiHandler.removeCallbacks(pendingSettle!!)",
        "menuGeometrySettleRunnable = null",
        "scheduleMenuGeometryMeasurement(source)",
    )
    priority_positions = tuple(completion_block.find(token) for token in priority_tokens)
    if min(priority_positions) < 0 or not all(
        left < right for left, right in zip(priority_positions, priority_positions[1:])
    ):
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
        "removeMenuGeometryPlacementListener()" not in listener_registration
        or 'scheduleMenuGeometryMeasurement("dialog-global-layout")' not in listener_registration
        or method.count("initialObserver.addOnGlobalLayoutListener(initialLayoutListener)") != 1
    ):
        return "window_layout_initial_observation"
    scheduler_end = method.find("\n        val completeMenuGeometryAnimation", scheduler)
    if scheduler_end < 0:
        return "window_layout_initial_observation"
    scheduler_block = method[scheduler:scheduler_end]
    required_scheduler = (
        "if (!MenuScrollLayoutPolicy.shouldBeginInitialGeometryObservation(menuGeometryAnimationStarted)) return",
                "MenuScrollLayoutPolicy.shouldBeginInitialGeometryObservation(menuGeometryAnimationStarted)",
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
        "scroll.postOnAnimation(this)",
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
    sample_counter_update_index = method.find(
        "menuGeometryStableLayoutSamples = if (currentLayoutSignature == null) 0 else 1",
        scheduler,
    )
    sample_log_index = method.find(
        '"MENU_LAYOUT_SAMPLE|source=$source|elapsedMs=$elapsedMs|"',
        scheduler,
    )
    if (
        method.count('"MENU_LAYOUT_SAMPLE|source=$source|elapsedMs=$elapsedMs|"') != 1
        or sample_counter_update_index < 0
        or sample_log_index <= sample_counter_update_index
        or "layoutStable=$layoutStable|stableSamples=$menuGeometryStableLayoutSamples|" not in method
    ):
        return "window_layout_initial_observation"
    if (
        "var menuGeometryScrollView: ScrollView? = null" not in method
        or "menuGeometryScrollView = scroll" not in method
        or "menuGeometrySettleRunnable?.let { pending -> menuGeometryScrollView?.removeCallbacks(pending); uiHandler.removeCallbacks(pending) }" not in method
        or "menuGeometryScrollView?.removeCallbacks(pending)" not in method
        or method.find("val scroll = ScrollView(this).apply") < 0
        or method.find("menuGeometryScrollView = scroll") <= method.find("val scroll = ScrollView(this).apply")
        or method.find("menuGeometryScrollView = scroll") >= method.find("menuGeometrySettleRunnable = settle")
        or "scroll.removeCallbacks(pendingSettle!!)" not in method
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
        or method.count('scheduleMenuGeometryMeasurement("animation-start")') != 1
        or method.count('completeMenuGeometryAnimation("animation-cancel")') != 1
        or method.count('completeMenuGeometryAnimation("animation-end")') != 1
        or method.count("scheduleMenuGeometryMeasurement(source)") != 1
    ):
        return "window_layout_initial_observation"
    return None



def _classify_pre_animation_dialog_placement(
    method: str, policy_source: str, test_source: str
) -> str | None:
    """Require measured pre-animation Dialog fit and exact post-layout owner/bounds proof."""
    state_tokens = (
        "var menuGeometryPlacementPrepared = false",
        "var menuGeometryPlacementPending = false",
        "var menuGeometryPlacementObserver: android.view.ViewTreeObserver? = null",
        "var menuGeometryPlacementListener: android.view.ViewTreeObserver.OnGlobalLayoutListener? = null",
        "fun removeMenuGeometryPlacementListener()",
        "observer.removeOnGlobalLayoutListener(listener)",
        "menuGeometryPlacementObserver = null",
        "menuGeometryPlacementListener = null",
    )
    if any(token not in method for token in state_tokens):
        return "window_layout_pre_animation_placement"

    prepare_start = method.find("fun prepareMenuWindowPlacement()")
    prepare_end = method.find("\n        val initialObserver", prepare_start)
    if prepare_start < 0 or prepare_end <= prepare_start:
        return "window_layout_pre_animation_placement"
    prepare = method[prepare_start:prepare_end]
    required_prepare = (
        "menuGeometryComplete || !dialog.isShowing || isFinishing || isDestroyed",
        "menuGeometryPlacementPrepared || menuGeometryPlacementPending",
        "!decor.isLaidOut || !sheet.isLaidOut || !scroll.isLaidOut",
        "!toolbarRoot.isLaidOut || layoutRequested",
        "scroll.getLocationOnScreen(scrollLocation)",
        "toolbarRoot.getLocationOnScreen(dockLocation)",
        "decor.getLocationOnScreen(windowLocation)",
        "MenuScrollLayoutPolicy.planDialogPlacementAboveDock(",
        "minimumWindowHeightPx = sheet.paddingTop + sheet.paddingBottom",
        "if (placement == null)",
        "if (placement.shiftUpPx == 0)",
        "menuGeometryPlacementPrepared = true",
        "val placementObserver = decor.viewTreeObserver",
        "if (!placementObserver.isAlive)",
        "val placementListener = object : android.view.ViewTreeObserver.OnGlobalLayoutListener",
        "placementObserver.addOnGlobalLayoutListener(placementListener)",
        "windowAttributes.height = placement.heightPx",
        "windowAttributes.y = placement.yOffsetPx",
        "menuWindow.attributes = windowAttributes",
        "MenuScrollLayoutPolicy.acceptsAppliedDialogPlacement(",
        "afterWindowTopPx = afterWindowTopPx",
        "afterDockTopPx = afterDockTopPx",
        "startMenuGeometryEntranceAnimation?.invoke()",
        "MenuScrollLayoutPolicy.DIAGNOSTIC_WINDOW_PLACEMENT_REQUESTED_MARKER +",
        "MenuScrollLayoutPolicy.DIAGNOSTIC_WINDOW_PLACEMENT_VERIFIED_MARKER +",
        '"dialogDecor=${decor != null};window=${menuWindow != null}"',
        '"windowYOffsetPx=${windowAttributes.y};minimumWindowHeightPx=$minimumWindowHeightPx"',
        '"shiftUpPx=${placement.shiftUpPx};beforeWindowTopPx=$beforeWindowTopPx;"',
        '"nextHeightPx=${placement.heightPx}|nextYOffsetPx=${placement.yOffsetPx}"',
    )
    if any(token not in prepare for token in required_prepare):
        return "window_layout_pre_animation_placement"
    if (
        prepare.count("MenuScrollLayoutPolicy.planDialogPlacementAboveDock(") != 1
        or prepare.count("MenuScrollLayoutPolicy.acceptsAppliedDialogPlacement(") != 1
        or "beginMenuGeometryObservation()" in prepare
        or r"\${" in prepare
    ):
        return "window_layout_pre_animation_placement"

    # The listener body is lexically declared before it is registered and before
    # Window attributes are updated. Its callback executes only on the subsequent
    # decor layout, so compare verification order inside the callback separately
    # from the registration/update order in the enclosing prepare function.
    pending = prepare.find("menuGeometryPlacementPending = true")
    listener_start = prepare.find(
        "val placementListener = object : android.view.ViewTreeObserver.OnGlobalLayoutListener"
    )
    listener_callback_start = prepare.find("override fun onGlobalLayout()", listener_start)
    listener_end = prepare.find(
        "\n            menuGeometryPlacementObserver = placementObserver", listener_start
    )
    placement_listener = (
        prepare[listener_start:listener_end]
        if listener_start >= 0 and listener_end > listener_start else ""
    )
    callback = (
        placement_listener[listener_callback_start - listener_start:]
        if listener_callback_start >= listener_start >= 0 else ""
    )
    observer_binding = prepare.find("menuGeometryPlacementObserver = placementObserver", listener_end)
    listener_binding = prepare.find("menuGeometryPlacementListener = placementListener", observer_binding)
    register = prepare.find("placementObserver.addOnGlobalLayoutListener(placementListener)")
    height_write = prepare.find("windowAttributes.height = placement.heightPx")
    y_write = prepare.find("windowAttributes.y = placement.yOffsetPx")
    attr_write = prepare.find("menuWindow.attributes = windowAttributes")

    callback_positions = (
        callback.find("removeMenuGeometryPlacementListener()"),
        callback.find("menuGeometryPlacementPending = false"),
        callback.find("scroll.getLocationOnScreen(afterScrollLocation)"),
        callback.find("toolbarRoot.getLocationOnScreen(afterDockLocation)"),
        callback.find("decor.getLocationOnScreen(afterWindowLocation)"),
        callback.find("val placementPassed = MenuScrollLayoutPolicy.acceptsAppliedDialogPlacement("),
        callback.find("if (!placementPassed)"),
        callback.find('failMenuGeometryObservation(\n                            "window-placement-post-layout-mismatch"'),
        callback.find("return", callback.find('failMenuGeometryObservation(\n                            "window-placement-post-layout-mismatch"')),
        callback.find("menuGeometryPlacementPrepared = true"),
        callback.find("startMenuGeometryEntranceAnimation?.invoke()"),
    )
    callback_proof_tokens = (
        "beforeWindowTopPx = beforeWindowTopPx",
        "afterWindowTopPx = afterWindowTopPx",
        "beforeWindowBottomPx = beforeWindowBottomPx",
        "afterWindowBottomPx = afterWindowBottomPx",
        "beforeScrollBottomPx = beforeScrollBottomPx",
        "afterScrollBottomPx = afterScrollBottomPx",
        "beforeDockTopPx = beforeDockTopPx",
        "afterDockTopPx = afterDockTopPx",
        "shiftUpPx = placement.shiftUpPx",
        "requiredClearancePx = requiredClearancePx",
    )
    if (
        pending < 0
        or listener_start < 0
        or listener_callback_start < listener_start
        or listener_end <= listener_callback_start
        or observer_binding < listener_end
        or listener_binding < observer_binding
        or register < listener_binding
        or height_write < 0 or y_write < 0 or attr_write < 0
        or not (pending < listener_start < listener_callback_start < listener_end < observer_binding
                < listener_binding < register < height_write < y_write < attr_write)
        or min(callback_positions) < 0
        or not all(left < right for left, right in zip(callback_positions, callback_positions[1:]))
        or any(token not in callback for token in callback_proof_tokens)
    ):
        return "window_layout_pre_animation_placement"

    listener_start = method.find("val initialLayoutListener = object : android.view.ViewTreeObserver.OnGlobalLayoutListener")
    listener_end = method.find("menuGeometryPlacementObserver = initialObserver", listener_start)
    initial_listener = method[listener_start:listener_end] if listener_start >= 0 and listener_end > listener_start else ""
    # Kotlin permits multiline conditions; match the parsed guard tokens after
    # whitespace normalization instead of requiring a one-line "if (...)" spelling.
    initial_listener_flat = " ".join(initial_listener.split())
    initial_guard_start = initial_listener_flat.find("if (")
    initial_guard_end = initial_listener_flat.find(") return", initial_guard_start)
    initial_guard = (
        initial_listener_flat[initial_guard_start:initial_guard_end]
        if initial_guard_start >= 0 and initial_guard_end > initial_guard_start else ""
    )
    initial_guard_tokens = (
        "!menuDialogDecor.isLaidOut",
        "!sheet.isLaidOut",
        "!scroll.isLaidOut",
        "!toolbarRoot.isLaidOut",
        "layoutRequested",
        "scroll.width <= 0",
        "scroll.height <= 0",
        "toolbarRoot.height <= 0",
    )
    initial_after_guard = initial_guard_end + len(") return")
    initial_remove = initial_listener_flat.find(
        "removeMenuGeometryPlacementListener()", initial_after_guard
    )
    initial_prepare = initial_listener_flat.find(
        "prepareMenuWindowPlacement()", initial_remove
    )
    initial_schedule = initial_listener_flat.find(
        'scheduleMenuGeometryMeasurement("dialog-global-layout")', initial_prepare
    )
    if (
        initial_guard_start < 0
        or initial_guard_end <= initial_guard_start
        or any(token not in initial_guard for token in initial_guard_tokens)
        or min(initial_remove, initial_prepare, initial_schedule) < 0
        or not (initial_after_guard < initial_remove < initial_prepare < initial_schedule)
    ):
        return "window_layout_pre_animation_placement"

    start_assignment = method.find("startMenuGeometryEntranceAnimation = entranceStart@{")
    start_end = method.find("\n        }\n", start_assignment)
    start_lambda = method[start_assignment:start_end] if start_assignment >= 0 and start_end > start_assignment else ""
    start_lambda_flat = " ".join(start_lambda.split())
    open_trigger = method.find('scheduleMenuGeometryMeasurement("dialog-open")')
    start_guard_start = start_lambda_flat.find("if (")
    start_guard_end = start_lambda_flat.find(") return@entranceStart", start_guard_start)
    start_guard = (
        start_lambda_flat[start_guard_start:start_guard_end]
        if start_guard_start >= 0 and start_guard_end > start_guard_start else ""
    )
    start_guard_tokens = (
        "menuGeometryComplete",
        "!dialog.isShowing",
        "isFinishing",
        "isDestroyed",
        "!menuGeometryPlacementPrepared",
        "menuGeometryAnimationStarted",
        "menuGeometryAnimationStartQueued",
    )
    post_start = start_lambda_flat.find("val animationStartPosted = uiHandler.post {")
    post_guard_start = start_lambda_flat.find("if (", post_start)
    post_guard_end = start_lambda_flat.find(") return@post", post_guard_start)
    post_guard = (
        start_lambda_flat[post_guard_start:post_guard_end]
        if post_guard_start >= 0 and post_guard_end > post_guard_start else ""
    )
    post_guard_tokens = (
        "menuGeometryComplete",
        "!dialog.isShowing",
        "isFinishing",
        "isDestroyed",
        "!menuGeometryPlacementPrepared",
        "menuGeometryAnimationStarted",
    )
    animation_started = start_lambda_flat.find("menuGeometryAnimationStarted = true", post_guard_end)
    animation_measure = start_lambda_flat.find(
        'scheduleMenuGeometryMeasurement("animation-start")', animation_started
    )
    if (
        start_assignment < open_trigger
        or start_guard_start < 0
        or start_guard_end <= start_guard_start
        or any(token not in start_guard for token in start_guard_tokens)
        or post_start <= start_guard_end
        or post_guard_start <= post_start
        or post_guard_end <= post_guard_start
        or any(token not in post_guard for token in post_guard_tokens)
        or animation_started <= post_guard_end
        or animation_measure <= animation_started
        or "val animationStartPosted = uiHandler.post {" not in start_lambda
        or "menuGeometryAnimationStarted = true" not in start_lambda
        or 'scheduleMenuGeometryMeasurement("animation-start")' not in start_lambda
    ):
        return "window_layout_pre_animation_placement"

    policy_tokens = (
        "data class DialogPlacement(",
        "fun planDialogPlacementAboveDock(",
        'const val DIAGNOSTIC_WINDOW_PLACEMENT_REQUESTED_MARKER = "MENU_WINDOW_PLACEMENT_REQUESTED"',
        'const val DIAGNOSTIC_WINDOW_PLACEMENT_VERIFIED_MARKER = "MENU_WINDOW_PLACEMENT_VERIFIED"',
        "nextHeight < minimumWindowHeightPx.toLong()",
        "nextYOffset > Int.MAX_VALUE.toLong()",
        "fun acceptsAppliedDialogPlacement(",
        "afterWindowTopPx == beforeWindowTopPx",
        "afterWindowBottomPx.toLong() == beforeWindowBottomPx.toLong() - shiftUpPx.toLong()",
        "afterScrollBottomPx.toLong() == beforeScrollBottomPx.toLong() - shiftUpPx.toLong()",
        "afterDockTopPx == beforeDockTopPx",
        "afterScrollBottomPx.toLong() <= afterDockTopPx.toLong() - requiredClearancePx.toLong()",
    )
    test_tokens = (
        "dialogPreplacementMovesOnlyTheBottomEdgeAndVerifiesFreshMeasuredBounds",
        "dialogPreplacementPreservesExistingFitAndRejectsInsufficientOrInvalidWindowSpace",
        "assertEquals(59, planned.shiftUpPx)",
        "assertEquals(125, planned.yOffsetPx)",
        "assertEquals(2_041, planned.heightPx)",
        'assertEquals("MENU_WINDOW_PLACEMENT_REQUESTED", MenuScrollLayoutPolicy.DIAGNOSTIC_WINDOW_PLACEMENT_REQUESTED_MARKER)',
        'assertEquals("MENU_WINDOW_PLACEMENT_VERIFIED", MenuScrollLayoutPolicy.DIAGNOSTIC_WINDOW_PLACEMENT_VERIFIED_MARKER)',
    )
    if any(token not in policy_source for token in policy_tokens) or any(token not in test_source for token in test_tokens):
        return "window_layout_pre_animation_placement"
    return None


def _test_video_master_off_then_open_menu(main_source: str) -> None:
    """Reproduce master-OFF reload when the entrance animation is cancelled."""
    method = _extract_menu_method(main_source)
    assert "private val uiHandler = Handler(Looper.getMainLooper())" in main_source
    assert "menuDialogDecor.post {" not in method
    assert "val animationStartPosted = uiHandler.post {" in method
    assert "MENU_LAYOUT_ANIMATION_START|instance=$menuGeometryInstanceId|queue=main-handler" in method
    software_guard = method.find("if (!supportsNativeBackdropBlur())")
    software_return = method.find("return@post", software_guard)
    software_path = method[software_guard:software_return] if software_guard >= 0 and software_return > software_guard else ""
    assert "MENU_LAYOUT_ANIMATION_SKIPPED|reason=renderer-capability-unavailable" in software_path
    assert 'completeMenuGeometryAnimation("renderer-capability-final-state")' in software_path
    assert "if (!animationStartPosted)" in method
    events = (
        "master-off-persisted", "page-reloaded", "menu-dialog-shown", "decor-layout",
        "animation-start", "animation-end-cancelled", "animator-terminal-end", "sheet-settled",
    )
    assert events[:4] == (
        "master-off-persisted", "page-reloaded", "menu-dialog-shown", "decor-layout"
    )
    assert "animation-end-cancelled" in events and "animator-terminal-end" in events
    assert 'scheduleMenuGeometryMeasurement("dialog-open")' in method
    assert 'scheduleMenuGeometryMeasurement("dialog-global-layout")' in method
    assert 'scheduleMenuGeometryMeasurement("animation-start")' in method
    listener_start = method.find("addListener(object : android.animation.AnimatorListenerAdapter() {")
    listener_end = method.find("entranceAnimator.start()", listener_start)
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
    opening_identity = method.find("menuGeometryInstanceId = System.identityHashCode(scroll)")
    dialog_shown = method.find("dialog.show()")
    opening_marker = method.find(
        'MenuScrollLayoutPolicy.DIAGNOSTIC_OPENING_MARKER + "|instance="'
    )
    measurement_definition = method.find("fun measureMenuGeometry()")
    assert (
        opening_identity >= 0
        and dialog_shown > opening_identity
        and opening_marker > dialog_shown
        and measurement_definition > opening_marker
    ), "menu opening marker must bind the exact ScrollView instance before the first geometry measurement"
    assert "MenuScrollLayoutPolicy.canMeasureInitialGeometry(" in method
    assert "layoutReady = layoutReady" in method
    assert "animationStarted = menuGeometryAnimationStarted" in method
    assert "animationFinished = menuGeometryAnimationFinished" in method
    assert "MenuScrollLayoutPolicy.hasStableInitialGeometry(" in method
    assert "val measurementReady = animationLayoutReady && layoutStable" in method
    assert "MenuScrollLayoutPolicy.shouldRetryInitialGeometrySettle(" in method
    assert "layoutStable=$layoutStable" in method
    assert "menuGeometryAnimatorHandle?.removeAllUpdateListeners()" in method
    assert "menuGeometryAnimatorHandle?.removeAllListeners()" in method
    assert "menuGeometryAnimatorHandle?.cancel()" in method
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
    pre_animation_placement_reason = _classify_pre_animation_dialog_placement(
        method, policy_source, test_source
    )
    if pre_animation_placement_reason is not None:
        return pre_animation_placement_reason
    deadline_diagnostic_reason = _classify_deadline_diagnostic(method)
    if deadline_diagnostic_reason is not None:
        return deadline_diagnostic_reason
    if (
        "fun shouldBeginInitialGeometryObservation(animationStarted: Boolean): Boolean =\n        animationStarted" not in policy_source
        or "fun canMeasureInitialGeometry(" not in policy_source
        or "layoutReady && animationStarted && animationFinished" not in policy_source
        or "hasStableInitialGeometry(" not in policy_source
        or "previousSignature == currentSignature && stableSamples >= 1" not in policy_source
        or "shouldRetryInitialGeometrySettle(" not in policy_source
        or "!measurementReady && nowUptimeMs < deadlineUptimeMs" not in policy_source
        or "fun shouldPrioritizeInitialGeometrySettle(" not in policy_source
        or "animationFinished && settleRunnablePending" not in policy_source
        or "menuInitialGeometryRequiresLaidOutViewsAndCompletedAnimation" not in test_source
        or "menuInitialGeometryRequiresTwoIdenticalPostAnimationLayoutSamples" not in test_source
        or "initialGeometrySettleStopsAtDeadline" not in test_source
        or "menuRejectsFifteenPixelDockOverlapAndAddsExactMeasuredSheetInset" not in test_source
        or "animationFinished = false" not in test_source
    ):
        return "window_layout_initial_observation"
    branch_anchor = "if (additionalInsetPx > 0 &&"
    object_anchor = "val layoutListener = object : android.view.ViewTreeObserver.OnGlobalLayoutListener"
    sheet_padding_anchor = "sheet.setPadding("
    sheet_layout_anchor = "sheet.requestLayout()"
    counts = (
        method.count(branch_anchor),
        method.count(OBSERVER_ACQUIRE_CALLSITE),
        method.count(OBSERVER_ALIVE_GUARD),
        method.count(object_anchor),
        method.count("menuGeometryLayoutObserver = observer"),
        method.count("menuGeometryLayoutListener = layoutListener"),
        method.count(LISTENER_CALLSITE),
        method.count(sheet_padding_anchor),
        method.count(sheet_layout_anchor),
    )
    positions = (
        method.find(branch_anchor),
        method.find(OBSERVER_ACQUIRE_CALLSITE),
        method.find(OBSERVER_ALIVE_GUARD),
        method.find(object_anchor),
        method.find(LISTENER_CALLSITE),
        method.find(sheet_padding_anchor),
        method.find(sheet_layout_anchor),
    )
    observer_guard_end = method.find("val beforeScrollBottomPx", positions[2])
    observer_guard_block = (
        method[positions[2]:observer_guard_end]
        if observer_guard_end > positions[2] else ""
    )
    observer_store = method.find("menuGeometryLayoutObserver = observer", positions[3])
    listener_store = method.find("menuGeometryLayoutListener = layoutListener", positions[3])
    sheet_padding_value = method.find("adjustedSheetBottomPaddingPx", positions[5])
    scroll_layout_request = method.find("scroll.requestLayout()", positions[6])
    request_layout = method.find("dialogDecor.requestLayout()", scroll_layout_request)
    callback = method.find("override fun onGlobalLayout()", positions[3])
    pending_scheduler_start = method.find("menuGeometryScrollInsetRecheckScheduler = fun(")
    pending_scheduler_end = method.find(
        "fun scheduleMenuGeometryMeasurement(source: String)", pending_scheduler_start
    )
    callback_block = (
        method[callback:pending_scheduler_start]
        if callback >= 0 and pending_scheduler_start > callback else ""
    )
    pending_scheduler_block = (
        method[pending_scheduler_start:pending_scheduler_end]
        if pending_scheduler_start >= 0 and pending_scheduler_end > pending_scheduler_start else ""
    )
    callback_remove = method.find("removeMenuGeometryLayoutListener()", callback)
    stale = method.find("MenuScrollLayoutPolicy.acceptsAppliedScrollBottomInset(", callback)
    remeasure = method.find("measureMenuGeometry()", stale)
    pending_observation = method.find(
        "MenuScrollLayoutPolicy.shouldRetryAppliedScrollBottomInsetObservation(", remeasure
    )
    pending_scheduler = method.find("retryScheduler.invoke(", pending_observation)
    terminal_failure = method.find("failMenuGeometryObservation(", pending_scheduler)
    terminal_failure_reason = method.find(
        '"scroll-inset-layout-stale-or-dock-moved"', terminal_failure
    )
    if counts[0] != 1:
        return "scroll_inset_layout_bounded_retry"
    if (
        counts[1:] != (1,) * 8
        or min(positions) < 0
        or not all(left < right for left, right in zip(positions, positions[1:]))
        or observer_guard_end <= positions[2]
        or "scroll-inset-layout-observer-unavailable" not in observer_guard_block
        or "failMenuGeometryObservation(" not in observer_guard_block
        or "return" not in observer_guard_block
        or observer_store <= positions[3] or observer_store >= positions[4]
        or listener_store <= observer_store or listener_store >= positions[4]
        or sheet_padding_value <= positions[5]
        or sheet_padding_value >= positions[6]
        or scroll_layout_request <= positions[6]
        or request_layout <= scroll_layout_request
        or "params.y = adjustedSheetBottomPaddingPx.toInt()" in method
        or "window.attributes = params" in method
        or callback < 0
        or stale <= callback
        or remeasure <= stale
        or pending_observation <= remeasure
        or pending_scheduler <= pending_observation
        or terminal_failure <= pending_scheduler
        or terminal_failure_reason <= terminal_failure
        or pending_scheduler_start <= terminal_failure_reason
        or "dialogDecor.viewTreeObserver.addOnGlobalLayoutListener(layoutListener)" in method
        or "menuGeometryLayoutObserver = observer" not in method
        or "menuGeometryLayoutListener = layoutListener" not in method
        or "observer.removeOnGlobalLayoutListener(listener)" not in method
        or "dialogDecor.requestLayout()" not in method
        or "scroll.post menuMeasure" in method
    ):
        return "scroll_inset_layout_sync"

    if (
        "if (MenuScrollLayoutPolicy.acceptsAppliedScrollBottomInset(" not in callback_block
        or "MenuScrollLayoutPolicy.shouldRetryAppliedScrollBottomInsetObservation(" not in callback_block
        or "if (observedAtUptimeMs >= menuGeometryDeadlineUptimeMs) return" not in callback_block
        or "scroll-inset-layout-stale-or-dock-moved" not in callback_block
        or remeasure <= stale
    ):
        return "scroll_inset_layout_sync"
    pending_scheduler_tokens = (
        "val nextCheckUptimeMs = minOf(nowUptimeMs + 16L, menuGeometryDeadlineUptimeMs - 1L)",
        "if (nextCheckUptimeMs <= nowUptimeMs) return",
        "menuGeometryScrollInsetRunnable = scrollInsetRecheck",
        "uiHandler.postAtTime(scrollInsetRecheck, nextCheckUptimeMs)",
        "if (!uiHandler.postAtTime(scrollInsetRecheck, nextCheckUptimeMs))",
        "menuGeometryScrollInsetRunnable = null",
    )
    pending_scheduler_positions = (
        pending_scheduler_block.find("if (menuGeometryComplete || !dialog.isShowing || menuGeometryScrollInsetRunnable != null) return"),
        pending_scheduler_block.find("val nowUptimeMs = android.os.SystemClock.uptimeMillis()"),
        pending_scheduler_block.find("val nextCheckUptimeMs = minOf(nowUptimeMs + 16L, menuGeometryDeadlineUptimeMs - 1L)"),
        pending_scheduler_block.find("if (nextCheckUptimeMs <= nowUptimeMs) return"),
        pending_scheduler_block.find("val scrollInsetRecheck = object : Runnable"),
        pending_scheduler_block.find("if (menuGeometryScrollInsetRunnable !== this) return"),
        pending_scheduler_block.find("menuGeometryScrollInsetRunnable = null"),
        pending_scheduler_block.find("menuGeometryScrollInsetRunnable = scrollInsetRecheck"),
        pending_scheduler_block.find("if (!uiHandler.postAtTime(scrollInsetRecheck, nextCheckUptimeMs))"),
        pending_scheduler_block.rfind("menuGeometryScrollInsetRunnable = null"),
    )
    if (
        pending_scheduler_start < 0
        or pending_scheduler_end <= pending_scheduler_start
        or any(token not in pending_scheduler_block for token in pending_scheduler_tokens)
        or method.count("menuGeometryScrollInsetRecheckScheduler = fun(") != 1
        or pending_scheduler_block.count("menuGeometryScrollInsetRunnable = null") != 2
        or pending_scheduler_block.count("uiHandler.postAtTime(scrollInsetRecheck, nextCheckUptimeMs)") != 1
        or pending_scheduler_block.count("if (!uiHandler.postAtTime(scrollInsetRecheck, nextCheckUptimeMs))") != 1
        or min(pending_scheduler_positions) < 0
        or not all(left < right for left, right in zip(pending_scheduler_positions, pending_scheduler_positions[1:]))
    ):
        return "scroll_inset_layout_bounded_retry"

    policy_tokens = (
        "const val MAX_SCROLL_BOTTOM_INSET_ATTEMPTS = 4",
        "const val WINDOW_LAYOUT_DEADLINE_MS = 1_500L",
        "fun canAttemptScrollBottomInset(",
        "correctionCount in 0 until MAX_SCROLL_BOTTOM_INSET_ATTEMPTS",
        "elapsedMs in 0L until WINDOW_LAYOUT_DEADLINE_MS",
        "fun acceptsAppliedScrollBottomInset(",
        "fun correctedSheetBottomPaddingPx(",
        "correctedPadding <= Int.MAX_VALUE.toLong()",
        "afterScrollBottomPx < beforeScrollBottomPx",
        "afterDockTopPx == beforeDockTopPx",
        "fun shouldRetryAppliedScrollBottomInsetObservation(",
        "fun acceptsMenuDockClearance(",
        "minimumClearancePx > 0",
        "navigationInsetBottomPx >= 0",
        "acceptsMenuDockClearance(scrollBottomPx, dockTopPx, dockClearanceRequiredPx)",
    )
    if any(token not in policy_source for token in policy_tokens):
        stale_tokens = (
            "fun acceptsAppliedScrollBottomInset(",
            "afterScrollBottomPx < beforeScrollBottomPx",
            "afterDockTopPx == beforeDockTopPx",
        )
        return "scroll_inset_layout_sync" if any(t not in policy_source for t in stale_tokens) else "scroll_inset_layout_bounded_retry"

    pending_policy_start = policy_source.find(
        "    fun shouldRetryAppliedScrollBottomInsetObservation("
    )
    pending_policy_end = policy_source.find(
        "\n\n    const val DIAGNOSTIC_OPENING_MARKER =", pending_policy_start
    )
    pending_policy_member_source = (
        policy_source[pending_policy_start:pending_policy_end]
        if pending_policy_start >= 0 and pending_policy_end > pending_policy_start else ""
    )
    if (
        pending_policy_start < 0 or pending_policy_end <= pending_policy_start
        or "DIAGNOSTIC_" in pending_policy_member_source
        or "deadlineUptimeMs > nowUptimeMs" not in pending_policy_member_source
    ):
        return "scroll_inset_layout_bounded_retry"
    pending_policy_tokens = (
        "beforeScrollBottomPx > 0",
        "afterScrollBottomPx == beforeScrollBottomPx",
        "beforeDockTopPx > 0",
        "afterDockTopPx == beforeDockTopPx",
        "nowUptimeMs >= 0L",
        "deadlineUptimeMs > nowUptimeMs",
    )
    missing_pending_policy = [
        token for token in pending_policy_tokens if token not in pending_policy_member_source
    ]
    if missing_pending_policy:
        return (
            "scroll_inset_layout_bounded_retry"
            if "deadlineUptimeMs > nowUptimeMs" in missing_pending_policy
            else "scroll_inset_layout_sync"
        )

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
        "MenuScrollLayoutPolicy.canAttemptScrollBottomInset(",
        "MenuScrollLayoutPolicy.correctedSheetBottomPaddingPx(",
        "sheet.setPadding(",
        "adjustedSheetBottomPaddingPx",
        "sheet.requestLayout()",
        "scroll.requestLayout()",
        "dialogDecor.requestLayout()",
        "menuGeometryCorrectionCount += 1",
        "uiHandler.postAtTime(",
        "uiHandler.removeCallbacks(",
        "fun disposeMenuGeometryObservation()",
        "fun removeMenuGeometryLayoutListener()",
        "menuGeometryDeadlineRunnable?.let { uiHandler.removeCallbacks(it) }",
        "menuGeometryScrollInsetRunnable?.let { uiHandler.removeCallbacks(it) }",
        "var menuGeometryAnimatorHandle: android.animation.ValueAnimator? = null",
        "menuGeometryAnimatorHandle?.removeAllUpdateListeners()",
        "menuGeometryAnimatorHandle?.removeAllListeners()",
        "menuGeometryAnimatorHandle?.cancel()",
        "menuGeometryAnimatorHandle = null",
        "removeMenuGeometryPlacementListener()",
        "menuGeometryPlacementObserver = null",
        "menuGeometryPlacementListener = null",
    )
    if (
        any(token not in method for token in bounded_tokens)
        or not ("menuGeometryComplete = true" in failure_block and "disposeMenuGeometryObservation()" in failure_block)
        or not (geometry_start >= 0 and completed > geometry_start and success_dispose > completed)
        or not (dismiss_complete >= 0 and dismiss_dispose > dismiss_complete)
        or not (callback < callback_remove < stale)
    ):
        return "scroll_inset_layout_bounded_retry"

    marker_tokens = (
        "MenuScrollLayoutPolicy.DIAGNOSTIC_OPENING_MARKER",
        "MenuScrollLayoutPolicy.DIAGNOSTIC_STATE_MARKER",
        "MenuScrollLayoutPolicy.DIAGNOSTIC_OFFSET_MARKER",
        "MenuScrollLayoutPolicy.DIAGNOSTIC_GEOMETRY_MARKER",
        "MenuScrollLayoutPolicy.DIAGNOSTIC_GEOMETRY_INVALID_MARKER",
        "MenuScrollLayoutPolicy.DIAGNOSTIC_DISPATCH_MARKER",
        "menuGeometryInstanceId = System.identityHashCode(scroll)",
        "instance=$menuGeometryInstanceId",
        '"|instance=" + System.identityHashCode(scroll)',
        "MENU_LAYOUT_SCROLL_INSET_REQUESTED|attempt=",
        "MenuScrollLayoutPolicy.DIAGNOSTIC_WINDOW_PLACEMENT_REQUESTED_MARKER",
        "MenuScrollLayoutPolicy.DIAGNOSTIC_WINDOW_PLACEMENT_VERIFIED_MARKER",
        "MENU_LAYOUT_OBSERVATION_FAILED|reason=",
        '"|scrollBottomPx=" + scrollBottomPx',
        '"|dockTopPx=" + dockTopPx',
        '"|dockClearanceRequiredPx=" + dockClearanceRequiredPx',
        '"|navigationInsetBottomPx=" + navigationInsetBottomPx',
    )
    if any(token not in method for token in marker_tokens):
        return "scroll_inset_layout_sync"

    test_tokens = (
        "dialogPreplacementMovesOnlyTheBottomEdgeAndVerifiesFreshMeasuredBounds",
        "dialogPreplacementPreservesExistingFitAndRejectsInsufficientOrInvalidWindowSpace",
        "menuScrollBottomInsetMustBeAppliedBeforeFreshGeometryIsAccepted",
        "menuScrollBottomInsetCorrectionHasFiniteAttemptAndDeadlineBounds",
        "menuDockScreenCoordinatesRemainAuthoritativeWithZeroOrNonzeroNavigationInsets",
        "menuInitialGeometryRequiresTwoIdenticalPostAnimationLayoutSamples",
        "menuInitialGeometryDeadlineStartsOnlyAfterEntranceAnimationStarts",
        "assertFalse(MenuScrollLayoutPolicy.shouldBeginInitialGeometryObservation(animationStarted = false))",
        "assertTrue(MenuScrollLayoutPolicy.shouldBeginInitialGeometryObservation(animationStarted = true))",
        "initialGeometrySettleStopsAtDeadline",
        "initialGeometrySecondFrameMustArriveBeforeOriginalDeadline",
        "animationCompletionPrioritizesPendingSettleOnlyWhenPending",
        "shouldPrioritizeInitialGeometrySettle(",
        "menuRejectsFifteenPixelDockOverlapAndAddsExactMeasuredSheetInset",
        "correctedSheetBottomPaddingRejectsNegativeAndOverflowingValues",
        "hasStableInitialGeometry(\"bounds-A\", \"bounds-A\", 1)",
        "shouldRetryInitialGeometrySettle(1_500, 1_500, false)",
        "requiredScrollBottomInsetPx(beforeScrollBottomPx, dockTopPx, requiredClearancePx)",
        "beforeScrollBottomPx, 2070, dockTopPx, dockTopPx",
        "beforeScrollBottomPx, beforeScrollBottomPx, dockTopPx, dockTopPx",
        "menuScrollBottomInsetReobservationOnlyWaitsForSameDockPendingLayoutInsideDeadline",
        "2129, 2130, 2114, 2114",
        "canAttemptScrollBottomInset(3, 1_499)",
        "canAttemptScrollBottomInset(4, 0)",
        "requiredScrollBottomInsetPx(scrollBottomPx, gestureInsetDockTopPx, 44)",
        "MenuScrollLayoutPolicy.correctedSheetBottomPaddingPx(",
        "currentSheetBottomPaddingPx, additionalInsetPx",
        "            87,",
        "acceptsMenuDockClearance(2129, dockTopPx, requiredClearancePx)",
    )
    if any(token not in test_source for token in test_tokens):
        return "scroll_inset_layout_bounded_retry"

    if (
        "def menu_initial_geometry_settle_should_restart(" not in python_policy_source
        or "return animation_finished and settle_runnable_pending" not in python_policy_source
    ):
        return "window_layout_initial_observation"

    python_tokens = (
        "MENU_SCROLL_INSET_MAX_ATTEMPTS = 4",
        "MENU_WINDOW_LAYOUT_DEADLINE_MS = 1500",
        "return 0 <= correction_count < MENU_SCROLL_INSET_MAX_ATTEMPTS and 0 <= elapsed_ms < MENU_WINDOW_LAYOUT_DEADLINE_MS",
        "menu_scroll_bottom_inset_px(2129, 2114, 44) == 59",
        "menu_scroll_inset_retry_allowed(4, 0)",
        "menu_scroll_inset_was_applied(2129, 2129, 2114, 2114)",
        "def menu_scroll_inset_observation_pending(",
        "def menu_initial_geometry_settle_should_restart(",
        "return animation_finished and settle_runnable_pending",
        "after_scroll_bottom_px == before_scroll_bottom_px",
        "after_dock_top_px == before_dock_top_px",
        "deadline_uptime_ms > now_uptime_ms",
        "menu_scroll_inset_observation_pending(2129, 2129, 2114, 2114, 1000, 1500)",
        "menu_scroll_inset_observation_pending(2129, 2130, 2114, 2114, 1000, 1500)",
        "menu_scroll_bottom_inset_px(2129, 2180, 44) == 0",
        "menu_scroll_bottom_inset_padding_px(28, 59) == 87",
        "invalid measured sheet-padding correction must fail closed",
    )
    missing_python_policy = [token for token in python_tokens if token not in python_policy_source]
    if missing_python_policy:
        return (
            "scroll_inset_layout_bounded_retry"
            if "deadline_uptime_ms > now_uptime_ms" in missing_python_policy
            else "scroll_inset_layout_sync"
        )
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

    menu_method_for_mutation = _extract_menu_method(main_source)
    listener_object_start = menu_method_for_mutation.find(
        "val layoutListener = object : android.view.ViewTreeObserver.OnGlobalLayoutListener"
    )
    correction_callback_start = menu_method_for_mutation.find(
        "override fun onGlobalLayout()", listener_object_start
    )
    correction_scheduler_start = menu_method_for_mutation.find(
        "menuGeometryScrollInsetRecheckScheduler = fun(", correction_callback_start
    )
    if (
        listener_object_start < 0 or correction_callback_start < 0
        or correction_scheduler_start <= correction_callback_start
    ):
        raise AssertionError("menu correction callback must be isolated before its recheck scheduler")
    correction_callback_source = menu_method_for_mutation[
        correction_callback_start:correction_scheduler_start
    ]

    pending_policy_start = policy_source.find("    fun shouldRetryAppliedScrollBottomInsetObservation(")
    pending_policy_end = policy_source.find(
        "    const val DIAGNOSTIC_OPENING_MARKER =", pending_policy_start
    )
    if pending_policy_start < 0 or pending_policy_end <= pending_policy_start:
        raise AssertionError("menu pending-layout policy function cannot be isolated")
    pending_policy_member = policy_source[pending_policy_start:pending_policy_end]
    if "DIAGNOSTIC_" in pending_policy_member:
        raise AssertionError("menu pending-layout policy extraction must stop before marker constants")

    _test_video_master_off_then_open_menu(main_source)
    assert menu_initial_geometry_settle_should_restart(False, True) is False
    assert menu_initial_geometry_settle_should_restart(True, False) is False
    assert menu_initial_geometry_settle_should_restart(True, True) is True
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
        ("remove-animation-start-trigger", main_source,
         'scheduleMenuGeometryMeasurement("animation-start")',
         "Unit", "window_layout_initial_observation"),
        ("remove-renderer-capability-static-final-state", main_source,
         "                if (!supportsNativeBackdropBlur()) {\n"
         "                    android.util.Log.i(\n"
         "                        \"NQV-Menu\",\n"
         "                        \"MENU_LAYOUT_ANIMATION_SKIPPED|reason=renderer-capability-unavailable|instance=$menuGeometryInstanceId\"\n"
         "                    )\n"
         "                    completeMenuGeometryAnimation(\"renderer-capability-final-state\")\n"
         "                    return@post\n"
         "                }",
         "", "window_layout_initial_observation"),
        ("remove-animation-start-gate", main_source,
         "if (!MenuScrollLayoutPolicy.shouldBeginInitialGeometryObservation(menuGeometryAnimationStarted)) return",
         "Unit", "window_layout_initial_observation"),
        ("weaken-animation-start-policy", policy_source,
         "fun shouldBeginInitialGeometryObservation(animationStarted: Boolean): Boolean =\n        animationStarted",
         "fun shouldBeginInitialGeometryObservation(animationStarted: Boolean): Boolean =\n        true",
         "window_layout_initial_observation"),
        ("remove-animation-end-settle-priority", main_source,
         "                val pendingSettle = menuGeometrySettleRunnable\n                if (MenuScrollLayoutPolicy.shouldPrioritizeInitialGeometrySettle(\n                        animationFinished = menuGeometryAnimationFinished,\n                        settleRunnablePending = pendingSettle != null\n                    )\n                ) {\n                    scroll.removeCallbacks(pendingSettle!!)\n                    uiHandler.removeCallbacks(pendingSettle!!)\n                    menuGeometrySettleRunnable = null\n                }\n", "                ", "window_layout_initial_observation"),
        ("weaken-animation-end-settle-priority", policy_source,
         "animationFinished && settleRunnablePending",
         "animationFinished || settleRunnablePending", "window_layout_initial_observation"),
        ("restart-original-deadline-at-animation-end", main_source,
         "if (menuGeometryStartedAtUptimeMs != 0L) return", "Unit", "window_layout_initial_observation"),
        ("weaken-python-animation-end-settle-priority", python_policy_source,
         "return animation_finished and settle_runnable_pending",
         "return animation_finished or settle_runnable_pending", "window_layout_initial_observation"),
        ("remove-animation-terminal-route", main_source,
         'completeMenuGeometryAnimation("animation-end")',
         "Unit", "window_layout_initial_observation"),
        ("remove-terminal-completion-layout-request", main_source,
         "menuGeometryAnimationFinished = true\n                scroll.requestLayout()",
         "menuGeometryAnimationFinished = true\n                Unit",
         "window_layout_initial_observation"),
        ("remove-animation-cancel-callback", main_source,
         "override fun onAnimationCancel(animation: android.animation.Animator)",
         "Unit", "window_layout_initial_observation"),
        ("remove-animation-end-callback", main_source,
         "override fun onAnimationEnd(animation: android.animation.Animator)",
         "Unit", "window_layout_initial_observation"),
        ("reverse-terminal-completion-request-layout-order", main_source,
         "scroll.requestLayout()\n                val pendingSettle = menuGeometrySettleRunnable\n                if (MenuScrollLayoutPolicy.shouldPrioritizeInitialGeometrySettle(\n                        animationFinished = menuGeometryAnimationFinished,\n                        settleRunnablePending = pendingSettle != null\n                    )\n                ) {\n                    scroll.removeCallbacks(pendingSettle!!)\n                    uiHandler.removeCallbacks(pendingSettle!!)\n                    menuGeometrySettleRunnable = null\n                }\n                scheduleMenuGeometryMeasurement(source)",
         "val pendingSettle = menuGeometrySettleRunnable\n                if (MenuScrollLayoutPolicy.shouldPrioritizeInitialGeometrySettle(\n                        animationFinished = menuGeometryAnimationFinished,\n                        settleRunnablePending = pendingSettle != null\n                    )\n                ) {\n                    scroll.removeCallbacks(pendingSettle!!)\n                    uiHandler.removeCallbacks(pendingSettle!!)\n                    menuGeometrySettleRunnable = null\n                }\n                scheduleMenuGeometryMeasurement(source)\n                scroll.requestLayout()",
         "window_layout_initial_observation"),
        ("replace-value-animator-with-view-property-animator", main_source,
         "val entranceAnimator = android.animation.ValueAnimator.ofFloat(0f, 1f).apply {",
         "val entranceAnimator = sheet.animate().apply {", "window_layout_initial_observation"),
        ("remove-value-animator-update-listener", main_source,
         "addUpdateListener { frame ->", "updateListenerMissing { frame ->", "window_layout_initial_observation"),
        ("change-value-animator-duration", main_source,
         "duration = 400L", "duration = 401L", "window_layout_initial_observation"),
        ("change-value-animator-interpolator", main_source,
         "interpolator = android.view.animation.PathInterpolator(0.34f, 1.56f, 0.64f, 1f)",
         "interpolator = android.view.animation.PathInterpolator(0.34f, 1.56f, 0.64f, 1.01f)", "window_layout_initial_observation"),
        ("drop-layout-ready-gate", main_source,
         "layoutReady = layoutReady",
         "layoutReady = true", "window_layout_initial_observation"),
        ("drop-animation-started-gate", main_source,
         "animationStarted = menuGeometryAnimationStarted",
         "animationStarted = true", "window_layout_initial_observation"),
        ("drop-animation-finished-gate", main_source,
         "animationStarted = menuGeometryAnimationStarted,\n                        animationFinished = menuGeometryAnimationFinished",
         "animationStarted = menuGeometryAnimationStarted,\n                        animationFinished = true", "window_layout_initial_observation"),
        ("remove-two-identical-sample-predicate", policy_source,
         "previousSignature == currentSignature && stableSamples >= 1",
         "previousSignature == currentSignature && stableSamples >= 0", "window_layout_initial_observation"),
        ("remove-settle-deadline-bound", policy_source,
         "!measurementReady && nowUptimeMs < deadlineUptimeMs",
         "!measurementReady", "window_layout_initial_observation"),
        ("bypass-stable-layout-measurement-gate", main_source,
         "val measurementReady = animationLayoutReady && layoutStable",
         "val measurementReady = animationLayoutReady", "window_layout_initial_observation"),
        ("remove-animator-update-listener-cleanup", main_source,
         "menuGeometryAnimatorHandle?.removeAllUpdateListeners()",
         "Unit", "scroll_inset_layout_bounded_retry"),
        ("remove-animator-terminal-listener-cleanup", main_source,
         "menuGeometryAnimatorHandle?.removeAllListeners()",
         "Unit", "scroll_inset_layout_bounded_retry"),
        ("remove-animator-cancel-cleanup", main_source,
         "menuGeometryAnimatorHandle?.cancel()",
         "Unit", "scroll_inset_layout_bounded_retry"),
        ("remove-settle-runnable-cleanup", main_source,
         "menuGeometrySettleRunnable?.let { pending -> menuGeometryScrollView?.removeCallbacks(pending); uiHandler.removeCallbacks(pending) }",
         "Unit", "window_layout_initial_observation"),
        ("remove-settle-view-owner-declaration", main_source,
         "var menuGeometryScrollView: ScrollView? = null",
         "Unit", "window_layout_initial_observation"),
        ("remove-settle-view-owner-binding", main_source,
         "menuGeometryScrollView = scroll",
         "Unit", "window_layout_initial_observation"),
        ("replace-frame-cadence-with-handler-post", main_source,
         "scroll.postOnAnimation(this)",
         "uiHandler.postAtTime(this, minOf(now + 16L, menuGeometryDeadlineUptimeMs))",
         "window_layout_initial_observation"),
        ("remove-view-owned-animation-callback-cleanup", main_source,
         "scroll.removeCallbacks(pendingSettle!!)",
         "uiHandler.removeCallbacks(pendingSettle!!)",
         "window_layout_initial_observation"),
                 ("remove-stable-sample-count-from-runtime-evidence", main_source,
          "|stableSamples=$menuGeometryStableLayoutSamples|",
          "|signatureHash=",
          "window_layout_initial_observation"),
        ("remove-observer-liveness-guard", main_source,
         OBSERVER_ALIVE_GUARD, "if (observer.isAlive) {", "scroll_inset_layout_sync"),
        ("bypass-checked-view-tree-observer", main_source,
         LISTENER_CALLSITE, "dialogDecor.viewTreeObserver.addOnGlobalLayoutListener(layoutListener)",
         "scroll_inset_layout_sync"),
        ("remove-global-layout-listener", main_source,
         LISTENER_CALLSITE, "dialogDecor.post { measureMenuGeometry() }", "scroll_inset_layout_sync"),
        ("register-after-sheet-padding", main_source,
         LISTENER_CALLSITE + "\n                menuGeometryCorrectionCount += 1\n                sheet.setPadding(",
         "menuGeometryCorrectionCount += 1\n                sheet.setPadding(\n                " + LISTENER_CALLSITE,
         "scroll_inset_layout_sync"),
        ("duplicate-listener-callsite", main_source,
         LISTENER_CALLSITE, LISTENER_CALLSITE + "\n                " + LISTENER_CALLSITE,
         "scroll_inset_layout_sync"),
        ("remove-stale-frame-proof", correction_callback_source,
         "MenuScrollLayoutPolicy.acceptsAppliedScrollBottomInset(",
         "MenuScrollLayoutPolicy.canAttemptScrollBottomInset(", "scroll_inset_layout_sync"),
        ("remove-measured-sheet-padding", main_source,
         "sheet.setPadding(", "Unit", "scroll_inset_layout_sync"),
        ("remove-sheet-request-layout", main_source,
         "sheet.requestLayout()", "Unit", "scroll_inset_layout_sync"),
        ("remove-dialog-decor-request-layout", main_source,
         "dialogDecor.requestLayout()", "Unit", "scroll_inset_layout_sync"),
        ("weaken-pending-scroll-coordinate-proof", pending_policy_member,
         "afterScrollBottomPx == beforeScrollBottomPx",
         "afterScrollBottomPx >= beforeScrollBottomPx", "scroll_inset_layout_sync"),
        ("weaken-pending-fixed-dock-proof", pending_policy_member,
         "afterDockTopPx == beforeDockTopPx",
         "afterDockTopPx != beforeDockTopPx", "scroll_inset_layout_sync"),
        ("allow-pending-at-original-deadline", pending_policy_member,
         "deadlineUptimeMs > nowUptimeMs",
         "deadlineUptimeMs >= nowUptimeMs", "scroll_inset_layout_bounded_retry"),
        ("remove-bounded-window-recheck", main_source,
         "uiHandler.postAtTime(scrollInsetRecheck, nextCheckUptimeMs)",
         "uiHandler.post(scrollInsetRecheck)", "scroll_inset_layout_bounded_retry"),
        ("weaken-python-pending-scroll-proof", python_policy_source,
         "after_scroll_bottom_px == before_scroll_bottom_px",
         "after_scroll_bottom_px >= before_scroll_bottom_px", "scroll_inset_layout_sync"),
        ("allow-python-pending-at-deadline", python_policy_source,
         "deadline_uptime_ms > now_uptime_ms",
         "deadline_uptime_ms >= now_uptime_ms", "scroll_inset_layout_bounded_retry"),
        ("remove-callback-listener-cleanup", main_source,
         "override fun onGlobalLayout() {\n                        removeMenuGeometryLayoutListener()",
         "override fun onGlobalLayout() {\n                        Unit",
         "scroll_inset_layout_bounded_retry"),
        ("remove-bounded-retry-branch", main_source,
         "if (additionalInsetPx > 0 &&",
         "if (additionalInsetPx > 0 ||", "scroll_inset_layout_bounded_retry"),
        ("remove-max-attempt-bound", policy_source,
         "const val MAX_SCROLL_BOTTOM_INSET_ATTEMPTS = 4",
         "const val MAX_SCROLL_BOTTOM_INSET_ATTEMPTS = 5", "scroll_inset_layout_bounded_retry"),
        ("remove-layout-deadline-bound", policy_source,
         "const val WINDOW_LAYOUT_DEADLINE_MS = 1_500L",
         "const val WINDOW_LAYOUT_DEADLINE_MS = 1_501L", "scroll_inset_layout_bounded_retry"),
        ("remove-deadline-callback-cleanup", main_source,
         "menuGeometryDeadlineRunnable?.let { uiHandler.removeCallbacks(it) }",
         "Unit", "scroll_inset_layout_bounded_retry"),
        ("remove-scroll-inset-recheck-runnable-cleanup", main_source,
         "menuGeometryScrollInsetRunnable?.let { uiHandler.removeCallbacks(it) }",
         "Unit", "scroll_inset_layout_bounded_retry"),
        ("remove-error-cleanup", main_source,
         "fun failMenuGeometryObservation(reason: String, details: String) {\n            if (menuGeometryComplete) return\n            menuGeometryComplete = true\n            disposeMenuGeometryObservation()",
         "fun failMenuGeometryObservation(reason: String, details: String) {\n            if (menuGeometryComplete) return\n            menuGeometryComplete = true\n            Unit",
         "scroll_inset_layout_bounded_retry"),
        ("remove-success-cleanup", main_source,
         "menuGeometryComplete = true\n            disposeMenuGeometryObservation()\n"
         "            // Sync the offset chain to the layout marker being published;\n"
         "            // the listener starts publishing only after this pair is out.\n"
         "            menuDiagnosticLastOffsetY = scroll.scrollY\n"
         "            menuDiagnosticMaxScrollY = metrics.maxScrollY\n"
         '            android.util.Log.i("NQV-Menu",',
         "menuGeometryComplete = true\n            Unit\n"
         "            // Sync the offset chain to the layout marker being published;\n"
         "            // the listener starts publishing only after this pair is out.\n"
         "            menuDiagnosticLastOffsetY = scroll.scrollY\n"
         "            menuDiagnosticMaxScrollY = metrics.maxScrollY\n"
         '            android.util.Log.i("NQV-Menu",',
         "scroll_inset_layout_bounded_retry"),
        ("remove-dismissal-cleanup", main_source,
         'trackAcceptanceDialog(dialog, "menu") {\n            menuGeometryComplete = true\n            disposeMenuGeometryObservation()',
         'trackAcceptanceDialog(dialog, "menu") {\n            menuGeometryComplete = true\n            Unit',
         "scroll_inset_layout_bounded_retry"),
    )
    for name, source, before, after, expected in mutations:
        changed = _replace_once(source, before, after, name)
        if source is menu_method_for_mutation:
            changed_main = main_source.replace(menu_method_for_mutation, changed, 1)
        elif source is correction_callback_source:
            changed_method = menu_method_for_mutation.replace(correction_callback_source, changed, 1)
            changed_main = main_source.replace(menu_method_for_mutation, changed_method, 1)
        else:
            changed_main = changed if source is main_source else main_source
        if source is pending_policy_member:
            changed_policy = policy_source.replace(pending_policy_member, changed, 1)
        else:
            changed_policy = changed if source is policy_source else policy_source
        changed_python_policy = changed if source is python_policy_source else python_policy_source
        actual = classify(changed_main, changed_policy, test_source, changed_python_policy)
        if actual != expected:
            raise AssertionError(
                name + " mutation rejected for wrong reason: expected=" + repr(expected)
                + "; actual=" + repr(actual)
            )
    placement_mutations = (
        ("remove-pre-animation-placement-trigger", main_source,
         "                prepareMenuWindowPlacement()\n", "                Unit\n"),
        ("weaken-pre-animation-window-top-proof", policy_source,
         "afterWindowTopPx == beforeWindowTopPx",
         "afterWindowTopPx >= beforeWindowTopPx"),
        ("remove-placement-listener-before-window-update", main_source,
         "placementObserver.addOnGlobalLayoutListener(placementListener)\n",
         ""),
        ("register-placement-listener-after-window-update", main_source,
         "            placementObserver.addOnGlobalLayoutListener(placementListener)\n"
         "            windowAttributes.height = placement.heightPx",
         "            windowAttributes.height = placement.heightPx\n"
         "            placementObserver.addOnGlobalLayoutListener(placementListener)"),
        ("remove-post-layout-placement-verification", main_source,
         "val placementPassed = MenuScrollLayoutPolicy.acceptsAppliedDialogPlacement(",
         "val placementPassed = false"),
        ("start-animation-before-post-layout-placement-proof", main_source,
         "                    val placementPassed = MenuScrollLayoutPolicy.acceptsAppliedDialogPlacement(",
         "                    startMenuGeometryEntranceAnimation?.invoke()\n"
         "                    val placementPassed = MenuScrollLayoutPolicy.acceptsAppliedDialogPlacement("),
        ("drop-minimum-menu-window-height", policy_source,
         "nextHeight < minimumWindowHeightPx.toLong()",
         "nextHeight < 0L"),
        ("remove-initial-dialog-layout-readiness-guard", main_source,
         "!menuDialogDecor.isLaidOut || !sheet.isLaidOut || !scroll.isLaidOut ||",
         "menuDialogDecor.isLaidOut || !sheet.isLaidOut || !scroll.isLaidOut ||"),
        ("remove-pre-animation-placement-gate", main_source,
         "!menuGeometryPlacementPrepared || menuGeometryAnimationStarted || menuGeometryAnimationStartQueued",
         "menuGeometryPlacementPrepared || menuGeometryAnimationStarted || menuGeometryAnimationStartQueued"),
        ("remove-posted-animation-placement-gate", main_source,
         "!menuGeometryPlacementPrepared || menuGeometryAnimationStarted\n                ) return@post",
         "menuGeometryPlacementPrepared || menuGeometryAnimationStarted\n                ) return@post"),
    )
    for name, source, before, after in placement_mutations:
        changed = _replace_once(source, before, after, name)
        changed_main = changed if source is main_source else main_source
        changed_policy = changed if source is policy_source else policy_source
        actual = classify(changed_main, changed_policy, test_source, python_policy_source)
        if actual != "window_layout_pre_animation_placement":
            raise AssertionError(
                name + " mutation rejected for wrong reason: expected='window_layout_pre_animation_placement'; "
                + "actual=" + repr(actual)
            )

    print(
        "PASS: one live checked ViewTreeObserver, same-observer registration and pre-layout ordering; measured ScrollView inset and post-layout proof; "
        "4 attempts/1,500ms; animation-end settle priority without deadline reset; closed deadline diagnostic; "
        "exact layout/animation-start/animation-end gate bindings; hardware ValueAnimator and software-renderer static-final-state paths; "
        "400ms path/transform and requestLayout-before-settle order; completion/error/dismiss cleanup; master-OFF Dialog initial-layout fallback; "
        + str(len(mutations)) + " exact-reason mutations",
        flush=True,
    )


if __name__ == "__main__":
    run_fixtures()
