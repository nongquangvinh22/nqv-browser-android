package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class MenuScrollLayoutPolicyTest {
    @Test
    fun menuContentHasPositiveScrollRangeAndRevealsShareAndFinalAction() {
        val metrics = MenuScrollLayoutPolicy.measure(
            viewportHeightPx = 640,
            contentHeightPx = 1840
        )
        assertEquals(1200, metrics.maxScrollY)
        assertTrue(metrics.hasScrollableRange)
        // The share row and the final menu action both remain within the reachable range.
        assertTrue(metrics.canRevealChildBottom(1030))
        assertTrue(metrics.canRevealChildBottom(1810))
    }

    @Test
    fun menuAtEndCanRevealLastRowWithoutClippingItsBottom() {
        val metrics = MenuScrollLayoutPolicy.measure(
            viewportHeightPx = 640,
            contentHeightPx = 1840
        )
        val lastRowBottom = 1810
        val bottomAtMaximumScroll = lastRowBottom - metrics.maxScrollY
        assertTrue(bottomAtMaximumScroll <= metrics.viewportHeightPx)
        assertTrue(metrics.canRevealChildBottom(lastRowBottom))
        assertEquals(32, MenuScrollLayoutPolicy.CONTENT_BOTTOM_CLEARANCE_DP)
    }

    @Test
    fun unscrollableOrUnmeasuredMenuGeometryFailsClosed() {
        val unmeasured = MenuScrollLayoutPolicy.measure(viewportHeightPx = 0, contentHeightPx = 0)
        val fits = MenuScrollLayoutPolicy.measure(viewportHeightPx = 800, contentHeightPx = 800)
        assertFalse(unmeasured.hasScrollableRange)
        assertFalse(fits.hasScrollableRange)
        assertFalse(fits.canRevealChildBottom(900))
    }
}
