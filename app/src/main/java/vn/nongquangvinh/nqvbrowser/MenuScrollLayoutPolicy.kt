package vn.nongquangvinh.nqvbrowser

/**
 * Geometry contract for the real menu ScrollView. contentHeightPx includes the
 * content container's bottom padding, so the measured range includes its end clearance.
 */
internal object MenuScrollLayoutPolicy {
    const val CONTENT_BOTTOM_CLEARANCE_DP = 32
    const val DOCK_CLEARANCE_DP = 16
    const val GESTURE_GUTTER_DP = 40

    const val DIAGNOSTIC_STATE_MARKER = "MENU_SCROLL_STATE"
    const val DIAGNOSTIC_OFFSET_MARKER = "MENU_SCROLL_OFFSET"
    const val DIAGNOSTIC_GEOMETRY_MARKER = "MENU_SCROLL_GEOMETRY"
    const val DIAGNOSTIC_GEOMETRY_INVALID_MARKER = "MENU_SCROLL_GEOMETRY_INVALID"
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
     * Return the exact positive WindowManager.LayoutParams.y correction needed to
     * put the measured menu bottom above the measured fixed-dock top. Both coordinates
     * are getLocationOnScreen() values, so navigation-bar inset changes are naturally
     * reflected in dockTopPx instead of being subtracted a second time.
     */
    fun requiredWindowLiftPx(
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
