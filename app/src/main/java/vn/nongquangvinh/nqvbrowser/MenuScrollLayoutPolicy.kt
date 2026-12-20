package vn.nongquangvinh.nqvbrowser

/**
 * Geometry contract for the real menu ScrollView. contentHeightPx includes the
 * content container's bottom padding, so the measured range includes its end clearance.
 */
internal object MenuScrollLayoutPolicy {
    const val CONTENT_BOTTOM_CLEARANCE_DP = 32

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
        finalActionBottomPx: Int?
    ): Boolean =
        metrics.hasScrollableRange &&
            shareBottomPx?.let(metrics::canRevealChildBottom) == true &&
            finalActionBottomPx?.let(metrics::canRevealChildBottom) == true
}
