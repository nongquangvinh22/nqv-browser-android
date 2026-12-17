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
