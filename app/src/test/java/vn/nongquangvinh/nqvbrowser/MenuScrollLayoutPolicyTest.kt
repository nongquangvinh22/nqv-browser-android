package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class MenuScrollLayoutPolicyTest {

    @Test
    fun menuDiagnosticMarkerRegistryMatchesTheLiveHarnessClassifier() {
        assertEquals("MENU_SCROLL_OPENING", MenuScrollLayoutPolicy.DIAGNOSTIC_OPENING_MARKER)
        assertEquals("MENU_SCROLL_STATE", MenuScrollLayoutPolicy.DIAGNOSTIC_STATE_MARKER)
        assertEquals("MENU_SCROLL_OFFSET", MenuScrollLayoutPolicy.DIAGNOSTIC_OFFSET_MARKER)
        assertEquals("MENU_SCROLL_GEOMETRY", MenuScrollLayoutPolicy.DIAGNOSTIC_GEOMETRY_MARKER)
        assertEquals("MENU_SCROLL_GEOMETRY_INVALID", MenuScrollLayoutPolicy.DIAGNOSTIC_GEOMETRY_INVALID_MARKER)
        assertEquals("MENU_WINDOW_PLACEMENT_REQUESTED", MenuScrollLayoutPolicy.DIAGNOSTIC_WINDOW_PLACEMENT_REQUESTED_MARKER)
        assertEquals("MENU_WINDOW_PLACEMENT_VERIFIED", MenuScrollLayoutPolicy.DIAGNOSTIC_WINDOW_PLACEMENT_VERIFIED_MARKER)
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
    fun menuScrollBottomInsetUsesActualDockTopAndNavigationInsetCoordinates() {
        val requiredGap = 44 // 16dp at 440dpi.
        assertEquals(45, MenuScrollLayoutPolicy.requiredScrollBottomInsetPx(2115, 2114, requiredGap))
        assertEquals(59, MenuScrollLayoutPolicy.requiredScrollBottomInsetPx(2129, 2114, requiredGap))
        assertEquals(29, MenuScrollLayoutPolicy.requiredScrollBottomInsetPx(2129, 2144, requiredGap))
        assertEquals(0, MenuScrollLayoutPolicy.requiredScrollBottomInsetPx(2050, 2114, requiredGap))
        assertTrue(MenuScrollLayoutPolicy.acceptsMenuDockClearance(2070, 2114, requiredGap))
        assertFalse(MenuScrollLayoutPolicy.acceptsMenuDockClearance(2115, 2114, requiredGap))
        assertFalse(MenuScrollLayoutPolicy.acceptsMenuDockClearance(2129, 2114, requiredGap))
    }

    @Test
    fun menuScrollBottomInsetMustBeAppliedBeforeFreshGeometryIsAccepted() {
        val beforeScrollBottomPx = 2129
        val dockTopPx = 2114
        val requiredClearancePx = 44
        assertEquals(59, MenuScrollLayoutPolicy.requiredScrollBottomInsetPx(beforeScrollBottomPx, dockTopPx, requiredClearancePx))
        assertTrue(MenuScrollLayoutPolicy.acceptsAppliedScrollBottomInset(beforeScrollBottomPx, 2070, dockTopPx, dockTopPx))
        assertFalse(MenuScrollLayoutPolicy.acceptsAppliedScrollBottomInset(beforeScrollBottomPx, beforeScrollBottomPx, dockTopPx, dockTopPx))
        assertFalse(MenuScrollLayoutPolicy.acceptsAppliedScrollBottomInset(beforeScrollBottomPx, 2070, dockTopPx, dockTopPx - 1))
        assertTrue(MenuScrollLayoutPolicy.acceptsMenuDockClearance(2070, dockTopPx, requiredClearancePx))
        assertFalse(MenuScrollLayoutPolicy.acceptsMenuDockClearance(2129, dockTopPx, requiredClearancePx))
    }

    @Test
    fun menuScrollBottomInsetReobservationOnlyWaitsForSameDockPendingLayoutInsideDeadline() {
        assertTrue(MenuScrollLayoutPolicy.shouldRetryAppliedScrollBottomInsetObservation(2129, 2129, 2114, 2114, 1_000L, 1_500L))
        assertTrue(MenuScrollLayoutPolicy.shouldRetryAppliedScrollBottomInsetObservation(2129, 2129, 2114, 2114, 1_499L, 1_500L))
        assertFalse(MenuScrollLayoutPolicy.shouldRetryAppliedScrollBottomInsetObservation(2129, 2129, 2114, 2114, 1_500L, 1_500L))
        // Actual movement is handled only by acceptsAppliedScrollBottomInset.
        assertFalse(MenuScrollLayoutPolicy.shouldRetryAppliedScrollBottomInsetObservation(2129, 2070, 2114, 2114, 1_000L, 1_500L))
        assertFalse(MenuScrollLayoutPolicy.shouldRetryAppliedScrollBottomInsetObservation(2129, 2130, 2114, 2114, 1_000L, 1_500L))
        // A moving dock or invalid coordinate is never a pending sheet-layout update.
        assertFalse(MenuScrollLayoutPolicy.shouldRetryAppliedScrollBottomInsetObservation(2129, 2129, 2114, 2113, 1_000L, 1_500L))
        assertFalse(MenuScrollLayoutPolicy.shouldRetryAppliedScrollBottomInsetObservation(0, 0, 2114, 2114, 1_000L, 1_500L))
        assertFalse(MenuScrollLayoutPolicy.shouldRetryAppliedScrollBottomInsetObservation(2129, 2129, 2114, 2114, -1L, 1_500L))
    }

    @Test
    fun dialogPreplacementMovesOnlyTheBottomEdgeAndVerifiesFreshMeasuredBounds() {
        val placement = MenuScrollLayoutPolicy.planDialogPlacementAboveDock(
            scrollBottomPx = 2_129,
            dockTopPx = 2_114,
            windowTopPx = 100,
            windowBottomPx = 2_200,
            windowYOffsetPx = 66,
            requiredClearancePx = 44,
            minimumWindowHeightPx = 300
        )
        assertTrue(placement != null)
        val planned = placement!!
        assertEquals(59, planned.shiftUpPx)
        assertEquals(125, planned.yOffsetPx)
        assertEquals(2_041, planned.heightPx)
        assertTrue(
            MenuScrollLayoutPolicy.acceptsAppliedDialogPlacement(
                beforeWindowTopPx = 100,
                afterWindowTopPx = 100,
                beforeWindowBottomPx = 2_200,
                afterWindowBottomPx = 2_141,
                beforeScrollBottomPx = 2_129,
                afterScrollBottomPx = 2_070,
                beforeDockTopPx = 2_114,
                afterDockTopPx = 2_114,
                shiftUpPx = planned.shiftUpPx,
                requiredClearancePx = 44
            )
        )
        assertFalse(
            MenuScrollLayoutPolicy.acceptsAppliedDialogPlacement(
                100, 101, 2_200, 2_141, 2_129, 2_070, 2_114, 2_114, 59, 44
            )
        )
        assertFalse(
            MenuScrollLayoutPolicy.acceptsAppliedDialogPlacement(
                100, 100, 2_200, 2_141, 2_129, 2_070, 2_114, 2_115, 59, 44
            )
        )
    }

    @Test
    fun dialogPreplacementPreservesExistingFitAndRejectsInsufficientOrInvalidWindowSpace() {
        val alreadyFits = MenuScrollLayoutPolicy.planDialogPlacementAboveDock(
            scrollBottomPx = 2_050,
            dockTopPx = 2_114,
            windowTopPx = 100,
            windowBottomPx = 2_200,
            windowYOffsetPx = 66,
            requiredClearancePx = 44,
            minimumWindowHeightPx = 300
        )
        assertTrue(alreadyFits != null)
        assertEquals(0, alreadyFits!!.shiftUpPx)
        assertEquals(66, alreadyFits.yOffsetPx)
        assertEquals(2_100, alreadyFits.heightPx)

        assertTrue(
            MenuScrollLayoutPolicy.planDialogPlacementAboveDock(
                2_129, 2_114, 100, 450, 66, 44, 300
            ) == null
        )
        assertTrue(
            MenuScrollLayoutPolicy.planDialogPlacementAboveDock(
                2_129, 2_114, 100, 2_200, Int.MAX_VALUE, 44, 300
            ) == null
        )
        assertTrue(
            MenuScrollLayoutPolicy.planDialogPlacementAboveDock(
                0, 2_114, 100, 2_200, 66, 44, 300
            ) == null
        )
    }

    @Test
    fun menuInitialGeometryDeadlineStartsOnlyAfterEntranceAnimationStarts() {
        assertFalse(MenuScrollLayoutPolicy.shouldBeginInitialGeometryObservation(animationStarted = false))
        assertTrue(MenuScrollLayoutPolicy.shouldBeginInitialGeometryObservation(animationStarted = true))
    }

    @Test
    fun menuInitialGeometryRequiresLaidOutViewsAndCompletedAnimation() {
        assertFalse(MenuScrollLayoutPolicy.canMeasureInitialGeometry(layoutReady = false, animationStarted = true, animationFinished = true))
        assertFalse(MenuScrollLayoutPolicy.canMeasureInitialGeometry(layoutReady = true, animationStarted = false, animationFinished = true))
        assertFalse(MenuScrollLayoutPolicy.canMeasureInitialGeometry(layoutReady = true, animationStarted = true, animationFinished = false))
        assertTrue(MenuScrollLayoutPolicy.canMeasureInitialGeometry(layoutReady = true, animationStarted = true, animationFinished = true))
    }

    @Test
    fun menuInitialGeometryRequiresTwoIdenticalPostAnimationLayoutSamples() {
        assertFalse(MenuScrollLayoutPolicy.hasStableInitialGeometry(null, "bounds-A", 1))
        assertFalse(MenuScrollLayoutPolicy.hasStableInitialGeometry("bounds-A", "bounds-B", 1))
        assertFalse(MenuScrollLayoutPolicy.hasStableInitialGeometry("bounds-A", "bounds-A", 0))
        assertTrue(MenuScrollLayoutPolicy.hasStableInitialGeometry("bounds-A", "bounds-A", 1))
    }

    @Test
    fun initialGeometrySettleStopsAtDeadline() {
        assertTrue(MenuScrollLayoutPolicy.shouldRetryInitialGeometrySettle(1_499, 1_500, false))
        assertFalse(MenuScrollLayoutPolicy.shouldRetryInitialGeometrySettle(1_500, 1_500, false))
        assertFalse(MenuScrollLayoutPolicy.shouldRetryInitialGeometrySettle(1_501, 1_500, false))
        assertFalse(MenuScrollLayoutPolicy.shouldRetryInitialGeometrySettle(1_499, 1_500, true))
    }

    @Test
    fun initialGeometrySecondFrameMustArriveBeforeOriginalDeadline() {
        assertTrue(MenuScrollLayoutPolicy.shouldRetryInitialGeometrySettle(1_483, 1_500, false))
        assertFalse(MenuScrollLayoutPolicy.shouldRetryInitialGeometrySettle(1_500, 1_500, false))
        assertFalse(MenuScrollLayoutPolicy.hasStableInitialGeometry("bounds-A", "bounds-A", 0))
        assertTrue(MenuScrollLayoutPolicy.hasStableInitialGeometry("bounds-A", "bounds-A", 1))
    }

    @Test
    fun animationCompletionPrioritizesPendingSettleOnlyWhenPending() {
        assertFalse(MenuScrollLayoutPolicy.shouldPrioritizeInitialGeometrySettle(
            animationFinished = false, settleRunnablePending = true
        ))
        assertFalse(MenuScrollLayoutPolicy.shouldPrioritizeInitialGeometrySettle(
            animationFinished = true, settleRunnablePending = false
        ))
        assertTrue(MenuScrollLayoutPolicy.shouldPrioritizeInitialGeometrySettle(
            animationFinished = true, settleRunnablePending = true
        ))
    }

    @Test
    fun menuRejectsFifteenPixelDockOverlapAndAddsExactMeasuredSheetInset() {
        val menuBottomPx = 2_129
        val dockTopPx = 2_114
        val requiredClearancePx = 44
        val currentSheetBottomPaddingPx = 28
        val additionalInsetPx = MenuScrollLayoutPolicy.requiredScrollBottomInsetPx(
            menuBottomPx, dockTopPx, requiredClearancePx
        )
        assertFalse(MenuScrollLayoutPolicy.acceptsMenuDockClearance(menuBottomPx, dockTopPx, requiredClearancePx))
        assertEquals(59, additionalInsetPx)
        assertEquals(
            87,
            MenuScrollLayoutPolicy.correctedSheetBottomPaddingPx(
                currentSheetBottomPaddingPx, additionalInsetPx
            )
        )
        assertTrue(
            MenuScrollLayoutPolicy.acceptsAppliedScrollBottomInset(
                menuBottomPx, menuBottomPx - additionalInsetPx, dockTopPx, dockTopPx
            )
        )
        assertTrue(
            MenuScrollLayoutPolicy.acceptsMenuDockClearance(
                menuBottomPx - additionalInsetPx, dockTopPx, requiredClearancePx
            )
        )
        assertFalse(
            MenuScrollLayoutPolicy.acceptsAppliedScrollBottomInset(
                menuBottomPx, menuBottomPx, dockTopPx, dockTopPx
            )
        )
    }

    @Test
    fun correctedSheetBottomPaddingRejectsNegativeAndOverflowingValues() {
        assertEquals(28, MenuScrollLayoutPolicy.correctedSheetBottomPaddingPx(28, 0))
        var negativeRejected = false
        try {
            MenuScrollLayoutPolicy.correctedSheetBottomPaddingPx(28, -1)
        } catch (_: IllegalArgumentException) {
            negativeRejected = true
        }
        assertTrue(negativeRejected)
        var overflowRejected = false
        try {
            MenuScrollLayoutPolicy.correctedSheetBottomPaddingPx(Int.MAX_VALUE, 1)
        } catch (_: IllegalArgumentException) {
            overflowRejected = true
        }
        assertTrue(overflowRejected)
    }

    @Test
    fun menuScrollBottomInsetCorrectionHasFiniteAttemptAndDeadlineBounds() {
        assertTrue(MenuScrollLayoutPolicy.canAttemptScrollBottomInset(0, 0))
        assertTrue(MenuScrollLayoutPolicy.canAttemptScrollBottomInset(3, 1_499))
        assertFalse(MenuScrollLayoutPolicy.canAttemptScrollBottomInset(4, 0))
        assertFalse(MenuScrollLayoutPolicy.canAttemptScrollBottomInset(0, 1_500))
        assertFalse(MenuScrollLayoutPolicy.canAttemptScrollBottomInset(-1, 0))
        assertFalse(MenuScrollLayoutPolicy.canAttemptScrollBottomInset(1, -1))
    }

    @Test
    fun menuDockScreenCoordinatesRemainAuthoritativeWithZeroOrNonzeroNavigationInsets() {
        val scrollBottomPx = 2129
        val zeroInsetDockTopPx = 2114
        val gestureInsetDockTopPx = 2180
        assertEquals(59, MenuScrollLayoutPolicy.requiredScrollBottomInsetPx(scrollBottomPx, zeroInsetDockTopPx, 44))
        assertEquals(0, MenuScrollLayoutPolicy.requiredScrollBottomInsetPx(scrollBottomPx, gestureInsetDockTopPx, 44))
        assertTrue(MenuScrollLayoutPolicy.acceptsMenuDockClearance(2129, 2180, 44))
        assertFalse(MenuScrollLayoutPolicy.acceptsMenuDockClearance(2129, 2114, 44))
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
