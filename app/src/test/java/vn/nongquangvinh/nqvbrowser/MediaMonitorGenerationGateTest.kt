package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class MediaMonitorGenerationGateTest {
    @Test
    fun currentMonitorTokenIsAccepted() {
        val gate = MediaMonitorGenerationGate()
        val token = gate.begin()
        assertTrue(gate.isCurrent(token))
    }

    @Test
    fun startingANewMonitorInvalidatesInFlightAsyncCallbacks() {
        val gate = MediaMonitorGenerationGate()
        val oldToken = gate.begin()
        val newToken = gate.begin()
        assertFalse(gate.isCurrent(oldToken))
        assertTrue(gate.isCurrent(newToken))
    }

    @Test
    fun stoppingMonitorInvalidatesOutstandingCallbacks() {
        val gate = MediaMonitorGenerationGate()
        val token = gate.begin()
        gate.invalidate()
        assertFalse(gate.isCurrent(token))
    }
}
