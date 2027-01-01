package vn.nongquangvinh.nqvbrowser

/**
 * Geometry contract for the real menu ScrollView. contentHeightPx includes the
 * content container's bottom padding, so the measured range includes its end clearance.
 */
internal object MenuScrollLayoutPolicy {
    const val CONTENT_BOTTOM_CLEARANCE_DP = 32
    const val DOCK_CLEARANCE_DP = 16
    const val GESTURE_GUTTER_DP = 40
    const val MAX_SCROLL_BOTTOM_INSET_ATTEMPTS = 4
    const val WINDOW_LAYOUT_DEADLINE_MS = 1_500L

    data class DialogPlacement(
        val yOffsetPx: Int,
        val heightPx: Int,
        val shiftUpPx: Int
    )

    /**
     * Plan an exact bottom-edge correction using measured Dialog/ScrollView/dock coordinates.
     * Increasing the bottom gravity offset while reducing height by the same amount preserves
     * the Dialog top and moves only its bottom edge; a minimum content height is mandatory.
     */
    fun planDialogPlacementAboveDock(
        scrollBottomPx: Int,
        dockTopPx: Int,
        windowTopPx: Int,
        windowBottomPx: Int,
        windowYOffsetPx: Int,
        requiredClearancePx: Int,
        minimumWindowHeightPx: Int
    ): DialogPlacement? {
        if (
            scrollBottomPx <= 0 || dockTopPx <= 0 || windowTopPx < 0 ||
            windowBottomPx <= windowTopPx || windowYOffsetPx < 0 ||
            requiredClearancePx <= 0 || minimumWindowHeightPx <= 0
        ) return null

        val shiftLong = (
            scrollBottomPx.toLong() -
                (dockTopPx.toLong() - requiredClearancePx.toLong())
            ).coerceAtLeast(0L)
        if (shiftLong > Int.MAX_VALUE.toLong()) return null
        val shift = shiftLong.toInt()
        val currentHeight = windowBottomPx.toLong() - windowTopPx.toLong()
        val nextHeight = currentHeight - shiftLong
        val nextYOffset = windowYOffsetPx.toLong() + shiftLong
        if (
            nextHeight < minimumWindowHeightPx.toLong() ||
            nextHeight > Int.MAX_VALUE.toLong() ||
            nextYOffset > Int.MAX_VALUE.toLong()
        ) return null

        return DialogPlacement(
            yOffsetPx = nextYOffset.toInt(),
            heightPx = nextHeight.toInt(),
            shiftUpPx = shift
        )
    }

    /** Verify the actual post-layout Dialog, ScrollView, and stationary dock coordinates. */
    fun acceptsAppliedDialogPlacement(
        beforeWindowTopPx: Int,
        afterWindowTopPx: Int,
        beforeWindowBottomPx: Int,
        afterWindowBottomPx: Int,
        beforeScrollBottomPx: Int,
        afterScrollBottomPx: Int,
        beforeDockTopPx: Int,
        afterDockTopPx: Int,
        shiftUpPx: Int,
        requiredClearancePx: Int
    ): Boolean =
        beforeWindowTopPx >= 0 &&
            afterWindowTopPx == beforeWindowTopPx &&
            beforeWindowBottomPx > beforeWindowTopPx &&
            afterWindowBottomPx.toLong() == beforeWindowBottomPx.toLong() - shiftUpPx.toLong() &&
            beforeScrollBottomPx > 0 &&
            afterScrollBottomPx.toLong() == beforeScrollBottomPx.toLong() - shiftUpPx.toLong() &&
            beforeDockTopPx > 0 &&
            afterDockTopPx == beforeDockTopPx &&
            shiftUpPx > 0 &&
            requiredClearancePx > 0 &&
            afterScrollBottomPx.toLong() <= afterDockTopPx.toLong() - requiredClearancePx.toLong()

    fun canAttemptScrollBottomInset(correctionCount: Int, elapsedMs: Long): Boolean =
        correctionCount in 0 until MAX_SCROLL_BOTTOM_INSET_ATTEMPTS &&
            elapsedMs in 0L until WINDOW_LAYOUT_DEADLINE_MS

    /** The fixed observation budget begins only once the entrance animation has actually started. */
    fun shouldBeginInitialGeometryObservation(animationStarted: Boolean): Boolean =
        animationStarted

    /** Initial geometry requires a laid-out tree and the animator's authoritative end signal. */
    fun canMeasureInitialGeometry(
        layoutReady: Boolean,
        animationStarted: Boolean,
        animationFinished: Boolean
    ): Boolean = layoutReady && animationStarted && animationFinished

    /**
     * Require a second frame with the same measured screen-space signature. stableSamples is
     * the count of consecutive previous samples already observed for previousSignature.
     */
    fun hasStableInitialGeometry(
        previousSignature: String?,
        currentSignature: String?,
        stableSamples: Int
    ): Boolean =
        previousSignature != null && currentSignature != null &&
            previousSignature == currentSignature && stableSamples >= 1

    /** Retry only while the original absolute deadline remains and geometry is not ready. */
    fun shouldRetryInitialGeometrySettle(
        nowUptimeMs: Long,
        deadlineUptimeMs: Long,
        measurementReady: Boolean
    ): Boolean = !measurementReady && nowUptimeMs < deadlineUptimeMs

    /** Move the pending sampler to the front when the entrance Animator reaches its terminal callback. */
    fun shouldPrioritizeInitialGeometrySettle(
        animationFinished: Boolean,
        settleRunnablePending: Boolean
    ): Boolean = animationFinished && settleRunnablePending

    /** Accept only a completed decor layout that moves the ScrollView above a stationary dock. */
    fun acceptsAppliedScrollBottomInset(
        beforeScrollBottomPx: Int,
        afterScrollBottomPx: Int,
        beforeDockTopPx: Int,
        afterDockTopPx: Int
    ): Boolean =
        beforeScrollBottomPx > 0 && afterScrollBottomPx > 0 &&
            beforeDockTopPx > 0 && afterDockTopPx > 0 &&
            afterScrollBottomPx < beforeScrollBottomPx &&
            afterDockTopPx == beforeDockTopPx

    /**
     * A global-layout callback can precede the sheet padding change reaching measured ScrollView bounds.
     * Retry only the exact pending state: unchanged positive ScrollView bottom, unchanged
     * positive dock top, and the original absolute deadline still strictly in the future.
     */
    fun shouldRetryAppliedScrollBottomInsetObservation(
        beforeScrollBottomPx: Int,
        afterScrollBottomPx: Int,
        beforeDockTopPx: Int,
        afterDockTopPx: Int,
        nowUptimeMs: Long,
        deadlineUptimeMs: Long
    ): Boolean =
        beforeScrollBottomPx > 0 &&
            afterScrollBottomPx == beforeScrollBottomPx &&
            beforeDockTopPx > 0 &&
            afterDockTopPx == beforeDockTopPx &&
            nowUptimeMs >= 0L &&
            deadlineUptimeMs > nowUptimeMs

    const val DIAGNOSTIC_OPENING_MARKER = "MENU_SCROLL_OPENING"
    const val DIAGNOSTIC_STATE_MARKER = "MENU_SCROLL_STATE"
    const val DIAGNOSTIC_OFFSET_MARKER = "MENU_SCROLL_OFFSET"
    const val DIAGNOSTIC_GEOMETRY_MARKER = "MENU_SCROLL_GEOMETRY"
    const val DIAGNOSTIC_GEOMETRY_INVALID_MARKER = "MENU_SCROLL_GEOMETRY_INVALID"
    const val DIAGNOSTIC_WINDOW_PLACEMENT_REQUESTED_MARKER = "MENU_WINDOW_PLACEMENT_REQUESTED"
    const val DIAGNOSTIC_WINDOW_PLACEMENT_VERIFIED_MARKER = "MENU_WINDOW_PLACEMENT_VERIFIED"
    const val DIAGNOSTIC_DISPATCH_MARKER = "MENU_WINDOW_DISMISSED_BEFORE_ACTION"
    const val DIAGNOSTIC_EVENT_LAYOUT = "layout"
    const val DIAGNOSTIC_EVENT_DISMISSED = "dismissed"

    data class Metrics(
        val viewportHeightPx: Int,
        val contentHeightPx: Int,
        val maxScrollY: Int
    ) {
        val hasScrollableRange: Boolean
            get() = viewportHeightPx > 0 && contentHeightPx > viewportHeightPx && maxScrollY > 0

        fun canRevealChildBottom(childBottomPx: Int): Boolean =
            childBottomPx > 0 && viewportHeightPx > 0 &&
                childBottomPx <= viewportHeightPx + maxScrollY
    }

    fun acceptsGestureGutter(
        viewportLeftPx: Int,
        contentLeftPx: Int,
        gestureXPx: Int,
        safeInsetPx: Int,
        screenWidthPx: Int
    ): Boolean =
        viewportLeftPx >= 0 && contentLeftPx > viewportLeftPx &&
            safeInsetPx > 0 && screenWidthPx > 0 &&
            gestureXPx >= maxOf(viewportLeftPx, safeInsetPx) &&
            gestureXPx < contentLeftPx && gestureXPx <= screenWidthPx - safeInsetPx &&
            contentLeftPx - maxOf(viewportLeftPx, safeInsetPx) >= 48

    fun acceptsMenuDockClearance(
        menuBottomPx: Int,
        dockTopPx: Int,
        minimumClearancePx: Int
    ): Boolean =
        menuBottomPx > 0 && dockTopPx > 0 && minimumClearancePx > 0 &&
            menuBottomPx <= dockTopPx - minimumClearancePx

    /**
     * Calculate an overflow-safe addition to the sheet's bottom padding. Reducing the
     * weighted ScrollView height moves its measured screen-space bottom above the fixed
     * dock without changing the Dialog window position.
     */
    fun correctedSheetBottomPaddingPx(currentPaddingPx: Int, additionalInsetPx: Int): Int {
        require(currentPaddingPx >= 0) { "sheet bottom padding must be non-negative" }
        require(additionalInsetPx >= 0) { "additional ScrollView inset must be non-negative" }
        val correctedPadding = currentPaddingPx.toLong() + additionalInsetPx.toLong()
        require(correctedPadding <= Int.MAX_VALUE.toLong()) {
            "corrected sheet bottom padding exceeds Int range"
        }
        return correctedPadding.toInt()
    }

    /**
     * Return the exact positive additional inset needed to put the measured menu
     * bottom above the measured fixed-dock top. Both coordinates are getLocationOnScreen()
     * values, so navigation-bar inset changes are naturally reflected in dockTopPx.
     */
    fun requiredScrollBottomInsetPx(
        scrollBottomPx: Int,
        dockTopPx: Int,
        minimumClearancePx: Int
    ): Int {
        require(scrollBottomPx > 0) { "menu ScrollView bottom must be a positive screen coordinate" }
        require(dockTopPx > 0) { "fixed dock top must be a positive screen coordinate" }
        require(minimumClearancePx > 0) { "menu/dock clearance must be positive" }
        return (scrollBottomPx - (dockTopPx - minimumClearancePx)).coerceAtLeast(0)
    }

    fun measure(viewportHeightPx: Int, contentHeightPx: Int): Metrics {
        val viewport = viewportHeightPx.coerceAtLeast(0)
        val content = contentHeightPx.coerceAtLeast(0)
        return Metrics(
            viewportHeightPx = viewport,
            contentHeightPx = content,
            maxScrollY = (content - viewport).coerceAtLeast(0)
        )
    }

    /**
     * Fail closed until the measured ScrollView can reveal both the required Share row
     * and the final action. Missing targets or a zero scroll range are never accepted.
     */
    fun acceptsMeasuredGeometry(
        metrics: Metrics,
        shareBottomPx: Int?,
        finalActionBottomPx: Int?,
        windowHeightPx: Int,
        sheetHeightPx: Int,
        scrollHeightPx: Int,
        bottomClearanceDp: Int,
        scrollBottomPx: Int,
        dockTopPx: Int,
        dockClearancePx: Int,
        dockClearanceRequiredPx: Int,
        navigationInsetBottomPx: Int
    ): Boolean =
        windowHeightPx > 0 &&
            sheetHeightPx > 0 &&
            sheetHeightPx <= windowHeightPx &&
            scrollHeightPx > 0 &&
            scrollHeightPx >= metrics.viewportHeightPx &&
            scrollHeightPx <= sheetHeightPx &&
            bottomClearanceDp == CONTENT_BOTTOM_CLEARANCE_DP &&
            scrollBottomPx > 0 &&
            dockTopPx > 0 &&
            dockClearancePx == dockTopPx - scrollBottomPx &&
            dockClearanceRequiredPx >= 1 &&
            navigationInsetBottomPx >= 0 &&
            acceptsMenuDockClearance(scrollBottomPx, dockTopPx, dockClearanceRequiredPx) &&
            metrics.hasScrollableRange &&
            shareBottomPx?.let(metrics::canRevealChildBottom) == true &&
            finalActionBottomPx?.let(metrics::canRevealChildBottom) == true
}
