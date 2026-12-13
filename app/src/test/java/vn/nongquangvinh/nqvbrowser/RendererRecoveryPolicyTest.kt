package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class RendererRecoveryPolicyTest {
    @Test
    fun firstAndSecondRendererLossAreRecoverable() {
        val first = RendererRecoveryPolicy.recordCrash(0, 0L, 10_000L)
        assertEquals(1, first.count)
        assertTrue(RendererRecoveryPolicy.shouldAutoRecover(first.count))

        val second = RendererRecoveryPolicy.recordCrash(first.count, first.startedAtElapsedMs, 12_000L)
        assertEquals(2, second.count)
        assertTrue(RendererRecoveryPolicy.shouldAutoRecover(second.count))
    }

    @Test
    fun thirdRendererLossWithinWindowStopsAutomaticReloads() {
        val third = RendererRecoveryPolicy.recordCrash(2, 10_000L, 14_000L)
        assertEquals(3, third.count)
        assertFalse(RendererRecoveryPolicy.shouldAutoRecover(third.count))
    }

    @Test
    fun expiredOrInvalidWindowStartsANewRecoveryWindow() {
        val expired = RendererRecoveryPolicy.recordCrash(2, 10_000L, 70_001L)
        assertEquals(1, expired.count)
        assertEquals(70_001L, expired.startedAtElapsedMs)

        val clockReset = RendererRecoveryPolicy.recordCrash(2, 90_000L, 80_000L)
        assertEquals(1, clockReset.count)
        assertEquals(80_000L, clockReset.startedAtElapsedMs)
    }

    @Test
    fun retryDelayIsBoundedAndExplicit() {
        assertEquals(1_500L, RendererRecoveryPolicy.RETRY_DELAY_MS)
        assertEquals(2, RendererRecoveryPolicy.MAX_RECOVERIES_PER_WINDOW)
    }
}
