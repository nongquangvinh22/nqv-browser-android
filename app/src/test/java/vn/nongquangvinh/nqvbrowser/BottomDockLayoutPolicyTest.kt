package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class BottomDockLayoutPolicyTest {
    @Test
    fun geometryMatchesTheApprovedGlassCapsule() {
        assertTrue(BottomDockLayoutPolicy.acceptsMeasuredDockHeight(64))
        assertTrue(BottomDockLayoutPolicy.acceptsMeasuredDockHeight(62))
        assertTrue(BottomDockLayoutPolicy.acceptsMeasuredDockHeight(66))
        assertFalse(BottomDockLayoutPolicy.acceptsMeasuredDockHeight(56))
        assertFalse(BottomDockLayoutPolicy.acceptsMeasuredDockHeight(68))
        assertTrue(BottomDockLayoutPolicy.HEIGHT_DP == 64)
        assertTrue(BottomDockLayoutPolicy.RADIUS_DP == 32)
        assertTrue(BottomDockLayoutPolicy.EDGE_DP == 16)
    }

    @Test
    fun measuredBottomClearanceSubtractsTheSingleNavigationInsetExactlyOnce() {
        val rootHeightPx = 1_000
        val navigationInsetPx = 24
        val singleInsetBottomMarginPx = BottomDockLayoutPolicy.bottomMarginPx(
            density = 1f,
            systemBottomInsetPx = navigationInsetPx
        )
        assertTrue("layout clearance is 16dp plus one 24dp system inset", singleInsetBottomMarginPx == 40)

        val measuredClearancePx = BottomDockLayoutPolicy.measuredBottomClearancePx(
            rootHeightPx = rootHeightPx,
            dockBottomPx = rootHeightPx - singleInsetBottomMarginPx,
            systemBottomInsetPx = navigationInsetPx
        )
        assertTrue("visible clearance above navigation controls remains 16dp", measuredClearancePx == 16)
        assertTrue(BottomDockLayoutPolicy.acceptsMeasuredBottomClearancePx(measuredClearancePx, 1f))
    }

    @Test
    fun doubleInsetWouldFailTheApprovedSixteenDpClearance() {
        val rootHeightPx = 1_000
        val navigationInsetPx = 24
        val singleInsetMarginPx = BottomDockLayoutPolicy.bottomMarginPx(1f, navigationInsetPx)
        val doubleInsetMarginPx = singleInsetMarginPx + navigationInsetPx
        val measuredClearanceAfterDoubleInset = BottomDockLayoutPolicy.measuredBottomClearancePx(
            rootHeightPx = rootHeightPx,
            dockBottomPx = rootHeightPx - doubleInsetMarginPx,
            systemBottomInsetPx = navigationInsetPx
        )
        assertTrue("double-applying 24dp leaves 40dp instead of 16dp", measuredClearanceAfterDoubleInset == 40)
        assertFalse(
            "a 40dp measured base clearance must never satisfy the 16dp dock contract",
            BottomDockLayoutPolicy.acceptsMeasuredBottomClearancePx(measuredClearanceAfterDoubleInset, 1f)
        )
    }

    @Test
    fun dockPageHostClearanceDoesNotMutateTheFixedDockClearance() {
        val insetPx = 24
        val dockBottomMarginBeforeSettings = BottomDockLayoutPolicy.bottomMarginPx(1f, insetPx)
        val settingsPageHostBottomMargin = BottomDockLayoutPolicy.pageHostBottomMarginPx(1f, insetPx)
        val modalPageHostBottomMargin = BottomDockLayoutPolicy.pageHostBottomMarginPx(1f, insetPx)
        assertTrue(dockBottomMarginBeforeSettings == 40)
        assertTrue(settingsPageHostBottomMargin == 112)
        assertTrue(modalPageHostBottomMargin == settingsPageHostBottomMargin)
        assertTrue(BottomDockLayoutPolicy.bottomMarginPx(1f, insetPx) == dockBottomMarginBeforeSettings)
    }

    @Test
    fun dockControlsKeepTheExisting48dpAcceptanceThreshold() {
        assertTrue(BottomDockLayoutPolicy.acceptsTouchTarget(48, 48))
        assertTrue(BottomDockLayoutPolicy.acceptsTouchTarget(52, 48))
        assertFalse(BottomDockLayoutPolicy.acceptsTouchTarget(47, 48))
        assertFalse(BottomDockLayoutPolicy.acceptsTouchTarget(48, 47))
    }

    @Test
    fun sevenDockSlotsRemainInApprovedOrder() {
        assertTrue(BottomDockLayoutPolicy.hasApprovedSlotOrder(
            listOf("back", "forward", "shield", "address", "reload", "tabs", "menu")
        ))
        assertFalse(BottomDockLayoutPolicy.hasApprovedSlotOrder(
            listOf("back", "forward", "address", "shield", "reload", "tabs", "menu")
        ))
    }

    @Test
    fun dockClearanceIncludesOnlyTheActualSystemBottomInset() {
        assertTrue(BottomDockLayoutPolicy.bottomMarginPx(1f, 24) == 40)
        assertTrue(BottomDockLayoutPolicy.bottomMarginPx(3f, 72) == 120)
        assertTrue(BottomDockLayoutPolicy.bottomMarginPx(3f, 0) == 48)
        assertTrue(BottomDockLayoutPolicy.pageHostBottomMarginPx(1f, 24) == 112)
    }

    @Test
    fun visualTokensRemainConsistent() {
        assertTrue(BottomDockLayoutPolicy.ICON_DP == 36)
        assertTrue(BottomDockLayoutPolicy.ADDRESS_HEIGHT_DP == 40)
        assertTrue(BottomDockLayoutPolicy.BUTTON_GAP_DP == 8)
        assertTrue(BottomDockLayoutPolicy.VIDEO_TOOLBAR_HEIGHT_DP == 52)
        assertTrue(BottomDockLayoutPolicy.VIDEO_TOOLBAR_GAP_DP == 12)
        assertTrue(BottomDockLayoutPolicy.PAGE_END_PADDING_DP == 108)
    }
}
