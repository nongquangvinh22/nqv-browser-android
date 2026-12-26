package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class NqvLiquidTouchStylingPolicyTest {
    @Test
    fun atomicClickTargetsRemainUnwrappedInsideVerticalScrollViews() {
        assertFalse(NqvLiquidTouchStylingPolicy.shouldWrapAtomicClickTarget(insideScrollableAncestor = true))
    }

    @Test
    fun atomicClickTargetsRemainUnwrappedInsideHorizontalScrollViews() {
        assertFalse(NqvLiquidTouchStylingPolicy.shouldWrapAtomicClickTarget(insideScrollableAncestor = true))
    }

    @Test
    fun atomicClickTargetsOutsideScrollViewsKeepGlassWrappers() {
        assertTrue(NqvLiquidTouchStylingPolicy.shouldWrapAtomicClickTarget(insideScrollableAncestor = false))
    }
}
