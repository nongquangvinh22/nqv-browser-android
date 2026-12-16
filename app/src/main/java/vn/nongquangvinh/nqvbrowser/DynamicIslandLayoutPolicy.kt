package vn.nongquangvinh.nqvbrowser

/**
 * Safe user-adjustable bounds for the always-visible NQV protection island.
 */
internal object DynamicIslandLayoutPolicy {
    const val MIN_WIDTH_DP = 124
    const val DEFAULT_WIDTH_DP = 164
    const val MAX_WIDTH_DP = 240
    const val MIN_HEIGHT_DP = 28
    const val DEFAULT_HEIGHT_DP = 32
    const val MAX_HEIGHT_DP = 48

    fun normalizeWidth(value: Int): Int = value.coerceIn(MIN_WIDTH_DP, MAX_WIDTH_DP)
    fun normalizeHeight(value: Int): Int = value.coerceIn(MIN_HEIGHT_DP, MAX_HEIGHT_DP)
}
