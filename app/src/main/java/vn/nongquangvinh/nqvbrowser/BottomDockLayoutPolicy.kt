package vn.nongquangvinh.nqvbrowser

/**
 * Single source of truth for the fixed bottom browser dock geometry.
 *
 * Values are deliberately independent of device insets: the app lays out edge-to-edge
 * and applies a 16dp bottom margin, while the WebView keeps the full app viewport.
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

    fun acceptsMeasuredDockHeight(heightDp: Int): Boolean = heightDp in 62..66

    fun acceptsTouchTarget(widthDp: Int, heightDp: Int): Boolean =
        widthDp >= MIN_TOUCH_TARGET_DP && heightDp >= MIN_TOUCH_TARGET_DP
}
