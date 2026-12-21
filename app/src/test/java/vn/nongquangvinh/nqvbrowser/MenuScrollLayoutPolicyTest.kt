package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class MenuScrollLayoutPolicyTest {

    @Test
    fun menuDiagnosticMarkerRegistryMatchesTheLiveHarnessClassifier() {
        assertEquals("MENU_SCROLL_STATE", MenuScrollLayoutPolicy.DIAGNOSTIC_STATE_MARKER)
        assertEquals("MENU_SCROLL_OFFSET", MenuScrollLayoutPolicy.DIAGNOSTIC_OFFSET_MARKER)
        assertEquals("MENU_SCROLL_GEOMETRY", MenuScrollLayoutPolicy.DIAGNOSTIC_GEOMETRY_MARKER)
        assertEquals("MENU_SCROLL_GEOMETRY_INVALID", MenuScrollLayoutPolicy.DIAGNOSTIC_GEOMETRY_INVALID_MARKER)
        assertEquals("MENU_WINDOW_DISMISSED_BEFORE_ACTION", MenuScrollLayoutPolicy.DIAGNOSTIC_DISPATCH_MARKER)
        assertEquals("layout", MenuScrollLayoutPolicy.DIAGNOSTIC_EVENT_LAYOUT)
        assertEquals("dismissed", MenuScrollLayoutPolicy.DIAGNOSTIC_EVENT_DISMISSED)
    }

    @Test
    fun menuContentHasPositiveScrollRangeAndRevealsShareAndFinalAction() {
        val metrics = MenuScrollLayoutPolicy.measure(
            viewportHeightPx = 640,
            contentHeightPx = 1840
        )
        assertEquals(1200, metrics.maxScrollY)
        assertTrue(metrics.hasScrollableRange)
        // The same production predicate gates the post-layout geometry-ready result.
        assertTrue(metrics.canRevealChildBottom(1030))
        assertTrue(metrics.canRevealChildBottom(1810))
        assertTrue(
            MenuScrollLayoutPolicy.acceptsMeasuredGeometry(
                metrics,
                shareBottomPx = 1030,
                finalActionBottomPx = 1810,
                windowHeightPx = 1100,
                sheetHeightPx = 1000,
                scrollHeightPx = 640,
                bottomClearanceDp = MenuScrollLayoutPolicy.CONTENT_BOTTOM_CLEARANCE_DP,
                scrollBottomPx = 2050,
                dockTopPx = 2200,
                dockClearancePx = 150,
                dockClearanceRequiredPx = 44,
                navigationInsetBottomPx = 66
            )
        )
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
    fun menuWindowLiftUsesActualDockTopAndNavigationInsetCoordinates() {
        val requiredGap = 44 // 16dp at 440dpi.
        assertEquals(45, MenuScrollLayoutPolicy.requiredWindowLiftPx(2115, 2114, requiredGap))
        assertEquals(59, MenuScrollLayoutPolicy.requiredWindowLiftPx(2129, 2114, requiredGap))
        assertEquals(29, MenuScrollLayoutPolicy.requiredWindowLiftPx(2129, 2144, requiredGap))
        assertEquals(0, MenuScrollLayoutPolicy.requiredWindowLiftPx(2050, 2114, requiredGap))
        assertTrue(MenuScrollLayoutPolicy.acceptsMenuDockClearance(2070, 2114, requiredGap))
        assertFalse(MenuScrollLayoutPolicy.acceptsMenuDockClearance(2115, 2114, requiredGap))
        assertFalse(MenuScrollLayoutPolicy.acceptsMenuDockClearance(2129, 2114, requiredGap))
    }

    @Test
    fun menuGestureUsesNonClickableLeftGutterAndStaysAboveFixedDock() {
        assertEquals(40, MenuScrollLayoutPolicy.GESTURE_GUTTER_DP)
        assertTrue(
            MenuScrollLayoutPolicy.acceptsGestureGutter(
                viewportLeftPx = 38, contentLeftPx = 158, gestureXPx = 115,
                safeInsetPx = 72, screenWidthPx = 1080
            )
        )
        assertFalse(
            MenuScrollLayoutPolicy.acceptsGestureGutter(
                viewportLeftPx = 38, contentLeftPx = 92, gestureXPx = 80,
                safeInsetPx = 72, screenWidthPx = 1080
            )
        )
        assertFalse(
            MenuScrollLayoutPolicy.acceptsGestureGutter(
                viewportLeftPx = 38, contentLeftPx = 158, gestureXPx = 1030,
                safeInsetPx = 72, screenWidthPx = 1080
            )
        )
        assertTrue(MenuScrollLayoutPolicy.acceptsMenuDockClearance(2129, 2200, 36))
        assertFalse(MenuScrollLayoutPolicy.acceptsMenuDockClearance(2129, 2140, 36))
    }

    @Test
    fun unscrollableOrUnmeasuredMenuGeometryFailsClosed() {
        val unmeasured = MenuScrollLayoutPolicy.measure(viewportHeightPx = 0, contentHeightPx = 0)
        val fits = MenuScrollLayoutPolicy.measure(viewportHeightPx = 800, contentHeightPx = 800)
        assertFalse(unmeasured.hasScrollableRange)
        assertFalse(fits.hasScrollableRange)
        assertFalse(fits.canRevealChildBottom(900))
        // Missing Share/final-action geometry and zero range must not publish readiness.
        assertFalse(
            MenuScrollLayoutPolicy.acceptsMeasuredGeometry(
                unmeasured,
                shareBottomPx = 100,
                finalActionBottomPx = 200,
                windowHeightPx = 1100,
                sheetHeightPx = 1000,
                scrollHeightPx = 640,
                bottomClearanceDp = MenuScrollLayoutPolicy.CONTENT_BOTTOM_CLEARANCE_DP,
                scrollBottomPx = 2050,
                dockTopPx = 2200,
                dockClearancePx = 150,
                dockClearanceRequiredPx = 44,
                navigationInsetBottomPx = 66
            )
        )
        assertFalse(
            MenuScrollLayoutPolicy.acceptsMeasuredGeometry(
                MenuScrollLayoutPolicy.measure(640, 1840),
                shareBottomPx = null,
                finalActionBottomPx = 1810,
                windowHeightPx = 1100,
                sheetHeightPx = 1000,
                scrollHeightPx = 640,
                bottomClearanceDp = MenuScrollLayoutPolicy.CONTENT_BOTTOM_CLEARANCE_DP,
                scrollBottomPx = 2050,
                dockTopPx = 2200,
                dockClearancePx = 150,
                dockClearanceRequiredPx = 44,
                navigationInsetBottomPx = 66
            )
        )
        assertFalse(
            MenuScrollLayoutPolicy.acceptsMeasuredGeometry(
                MenuScrollLayoutPolicy.measure(640, 1840),
                shareBottomPx = 1030,
                finalActionBottomPx = null,
                windowHeightPx = 1100,
                sheetHeightPx = 1000,
                scrollHeightPx = 640,
                bottomClearanceDp = MenuScrollLayoutPolicy.CONTENT_BOTTOM_CLEARANCE_DP,
                scrollBottomPx = 2050,
                dockTopPx = 2200,
                dockClearancePx = 150,
                dockClearanceRequiredPx = 44,
                navigationInsetBottomPx = 66
            )
        )
        assertFalse(
            MenuScrollLayoutPolicy.acceptsMeasuredGeometry(
                fits,
                shareBottomPx = 100,
                finalActionBottomPx = 700,
                windowHeightPx = 1100,
                sheetHeightPx = 1000,
                scrollHeightPx = 640,
                bottomClearanceDp = MenuScrollLayoutPolicy.CONTENT_BOTTOM_CLEARANCE_DP,
                scrollBottomPx = 2050,
                dockTopPx = 2200,
                dockClearancePx = 150,
                dockClearanceRequiredPx = 44,
                navigationInsetBottomPx = 66
            )
        )
    }

    @Test
    fun menuMeasuredGeometryRejectsInvalidWindowShareAndLastItemBounds() {
        val metrics = MenuScrollLayoutPolicy.measure(
            viewportHeightPx = 640,
            contentHeightPx = 1840
        )

        fun accepts(
            shareBottomPx: Int?,
            finalActionBottomPx: Int?,
            windowHeightPx: Int = 1100,
            sheetHeightPx: Int = 1000,
            scrollHeightPx: Int = 640,
            bottomClearanceDp: Int = MenuScrollLayoutPolicy.CONTENT_BOTTOM_CLEARANCE_DP,
            scrollBottomPx: Int = 2050,
            dockTopPx: Int = 2200,
            dockClearancePx: Int = dockTopPx - scrollBottomPx,
            dockClearanceRequiredPx: Int = 44,
            navigationInsetBottomPx: Int = 66
        ) = MenuScrollLayoutPolicy.acceptsMeasuredGeometry(
            metrics,
            shareBottomPx = shareBottomPx,
            finalActionBottomPx = finalActionBottomPx,
            windowHeightPx = windowHeightPx,
            sheetHeightPx = sheetHeightPx,
            scrollHeightPx = scrollHeightPx,
            bottomClearanceDp = bottomClearanceDp,
            scrollBottomPx = scrollBottomPx,
            dockTopPx = dockTopPx,
            dockClearancePx = dockClearancePx,
            dockClearanceRequiredPx = dockClearanceRequiredPx,
            navigationInsetBottomPx = navigationInsetBottomPx
        )

        assertTrue(accepts(1030, 1810))
        assertFalse(accepts(1030, 1810, windowHeightPx = 0))
        assertFalse(accepts(1030, 1810, windowHeightPx = 900, sheetHeightPx = 1000))
        assertFalse(accepts(1030, 1810, sheetHeightPx = 0))
        assertFalse(accepts(1030, 1810, scrollHeightPx = 639))
        assertFalse(accepts(1030, 1810, scrollHeightPx = 1001))
        assertFalse(accepts(1030, 1810, bottomClearanceDp = 31))
        assertFalse(accepts(1841, 1810))
        assertFalse(accepts(1030, 1841))
        assertFalse(accepts(null, 1810))
        assertFalse(accepts(1030, 1810, dockClearancePx = -1))
        assertFalse(accepts(1030, 1810, dockClearancePx = 43))
        assertFalse(accepts(1030, 1810, dockClearanceRequiredPx = 0))
        assertFalse(accepts(1030, 1810, navigationInsetBottomPx = -1))
        assertFalse(accepts(1030, 1810, dockTopPx = 2144, dockClearancePx = 150))
    }
}
