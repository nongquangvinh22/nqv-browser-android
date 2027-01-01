package vn.nongquangvinh.nqvbrowser

/**
 * Single source of truth for the fixed bottom browser dock geometry.
 *
 * The 64dp capsule remains fixed; only its clearance is composed with the actual
 * navigation/gesture inset. The WebView keeps the full app viewport.
 */
internal object BottomDockLayoutPolicy {
    const val HEIGHT_DP = 64
    const val RADIUS_DP = 32
    const val EDGE_DP = 16
    const val BUTTON_DP = 48
    const val MIN_TOUCH_TARGET_DP = 48
    const val ICON_DP = 36
    const val ADDRESS_HEIGHT_DP = 40
    const val MIN_ADDRESS_WIDTH_DP = 44
    const val BUTTON_GAP_DP = 8
    const val VIDEO_TOOLBAR_HEIGHT_DP = 52
    const val VIDEO_TOOLBAR_GAP_DP = 12
    const val PAGE_END_PADDING_DP = 108

    // Stable child tags let the production builder enforce the approved slot sequence.
    const val SLOT_BACK = "back"
    const val SLOT_FORWARD = "forward"
    const val SLOT_SHIELD = "shield"
    const val SLOT_ADDRESS = "address"
    const val SLOT_RELOAD = "reload"
    const val SLOT_TABS = "tabs"
    const val SLOT_MENU = "menu"
    val SLOT_ORDER = listOf(
        SLOT_BACK, SLOT_FORWARD, SLOT_SHIELD, SLOT_ADDRESS,
        SLOT_RELOAD, SLOT_TABS, SLOT_MENU
    )

    fun hasApprovedSlotOrder(actual: List<String>): Boolean = actual == SLOT_ORDER

    /**
     * The root is laid out behind transparent system bars. Its bottom-to-dock
     * distance therefore contains both this 16dp visual clearance and the
     * navigation/gesture inset. This helper removes that inset once for the
     * user-visible clearance measurement; it never changes layout geometry.
     */
    fun measuredBottomClearancePx(
        rootHeightPx: Int,
        dockBottomPx: Int,
        systemBottomInsetPx: Int
    ): Int = rootHeightPx - dockBottomPx - systemBottomInsetPx.coerceAtLeast(0)

    fun acceptsMeasuredBottomClearancePx(clearancePx: Int, density: Float): Boolean =
        density > 0f && clearancePx / density in 14f..18f

    fun bottomMarginPx(density: Float, systemBottomInsetPx: Int): Int =
        (EDGE_DP * density).toInt() + systemBottomInsetPx.coerceAtLeast(0)

    fun pageHostBottomMarginPx(density: Float, systemBottomInsetPx: Int): Int =
        ((HEIGHT_DP + EDGE_DP + 8) * density).toInt() + systemBottomInsetPx.coerceAtLeast(0)

    fun acceptsMeasuredDockHeight(heightDp: Int): Boolean = heightDp in 62..66

    fun acceptsTouchTarget(widthDp: Int, heightDp: Int): Boolean =
        widthDp >= MIN_TOUCH_TARGET_DP && heightDp >= MIN_TOUCH_TARGET_DP
}
