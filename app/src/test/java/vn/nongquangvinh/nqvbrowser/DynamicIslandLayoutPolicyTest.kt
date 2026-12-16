package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertEquals
import org.junit.Test

class DynamicIslandLayoutPolicyTest {
    @Test
    fun defaultsRemainCompactAndReadable() {
        assertEquals(164, DynamicIslandLayoutPolicy.normalizeWidth(DynamicIslandLayoutPolicy.DEFAULT_WIDTH_DP))
        assertEquals(32, DynamicIslandLayoutPolicy.normalizeHeight(DynamicIslandLayoutPolicy.DEFAULT_HEIGHT_DP))
    }

    @Test
    fun widthIsClampedToSupportedBounds() {
        assertEquals(124, DynamicIslandLayoutPolicy.normalizeWidth(Int.MIN_VALUE))
        assertEquals(240, DynamicIslandLayoutPolicy.normalizeWidth(Int.MAX_VALUE))
        assertEquals(180, DynamicIslandLayoutPolicy.normalizeWidth(180))
    }

    @Test
    fun heightIsClampedToSupportedBounds() {
        assertEquals(28, DynamicIslandLayoutPolicy.normalizeHeight(Int.MIN_VALUE))
        assertEquals(48, DynamicIslandLayoutPolicy.normalizeHeight(Int.MAX_VALUE))
        assertEquals(36, DynamicIslandLayoutPolicy.normalizeHeight(36))
    }
}
