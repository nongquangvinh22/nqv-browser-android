package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class MediaRecoveryAttemptGateTest {
    @Test
    fun permitsOnlyTwoRecoveryAttemptsForOneOwnerSession() {
        val gate = MediaRecoveryAttemptGate(maxAttempts = 2)
        gate.beginSession("tab-a")

        val first = gate.acquire("tab-a")
        val second = gate.acquire("tab-a")
        val third = gate.acquire("tab-a")

        assertTrue(first.allowed)
        assertEquals(1, first.attemptNumber)
        assertTrue(second.allowed)
        assertEquals(2, second.attemptNumber)
        assertFalse(third.allowed)
        assertEquals(2, third.attemptsUsed)
        assertTrue(third.firstLimitRejection)
    }

    @Test
    fun repeatedLimitRejectionsAreLoggedOnlyOnce() {
        val gate = MediaRecoveryAttemptGate(maxAttempts = 2)
        gate.acquire("tab-a")
        gate.acquire("tab-a")

        assertTrue(gate.acquire("tab-a").firstLimitRejection)
        assertFalse(gate.acquire("tab-a").firstLimitRejection)
    }

    @Test
    fun newOwnerGetsItsOwnRecoveryBudget() {
        val gate = MediaRecoveryAttemptGate(maxAttempts = 2)
        gate.acquire("tab-a")
        gate.acquire("tab-a")
        assertFalse(gate.acquire("tab-a").allowed)

        val newOwnerAttempt = gate.acquire("tab-b")
        assertTrue(newOwnerAttempt.allowed)
        assertEquals(1, newOwnerAttempt.attemptNumber)
    }

    @Test
    fun endingOwnerSessionResetsBudgetForNextPlaybackOnSameTab() {
        val gate = MediaRecoveryAttemptGate(maxAttempts = 2)
        gate.acquire("tab-a")
        gate.acquire("tab-a")
        gate.endSession("tab-a")

        val nextSession = gate.acquire("tab-a")
        assertTrue(nextSession.allowed)
        assertEquals(1, nextSession.attemptNumber)
    }

    @Test
    fun endingDifferentOwnerDoesNotResetCurrentSession() {
        val gate = MediaRecoveryAttemptGate(maxAttempts = 2)
        gate.acquire("tab-a")
        gate.endSession("tab-b")

        assertEquals(1, gate.attemptsFor("tab-a"))
    }
}
