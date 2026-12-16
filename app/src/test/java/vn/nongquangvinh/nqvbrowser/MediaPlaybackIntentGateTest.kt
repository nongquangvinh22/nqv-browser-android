package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class MediaPlaybackIntentGateTest {
    @Test
    fun explicitPauseInvalidatesPlayingCallbackQueuedBeforePause() {
        val gate = MediaPlaybackIntentGate()
        val oldGeneration = gate.currentGeneration()
        val pauseGeneration = gate.explicitPause()

        assertEquals(oldGeneration + 1L, pauseGeneration)
        assertEquals(
            MediaPlaybackIntentGate.PlayingDecision.REJECTED_STALE_GENERATION,
            gate.evaluatePlayingEvent(oldGeneration, userInitiated = true)
        )
        assertTrue(gate.isUserPaused())
        assertFalse(gate.acceptsRecovery(pauseGeneration))
    }

    @Test
    fun passivePlayingEventCannotClearExplicitPauseLatch() {
        val gate = MediaPlaybackIntentGate()
        val generation = gate.explicitPause()

        assertEquals(
            MediaPlaybackIntentGate.PlayingDecision.REJECTED_USER_INTENT_LATCH,
            gate.evaluatePlayingEvent(generation, userInitiated = false)
        )
        assertTrue(gate.isUserPaused())
    }

    @Test
    fun explicitWebPlayGestureClearsPauseLatchAtCurrentGeneration() {
        val gate = MediaPlaybackIntentGate()
        val generation = gate.explicitPause()

        assertEquals(
            MediaPlaybackIntentGate.PlayingDecision.ACCEPTED_EXPLICIT_PLAY,
            gate.evaluatePlayingEvent(generation, userInitiated = true)
        )
        assertFalse(gate.isUserPaused())
        assertTrue(gate.acceptsRecovery(generation))
    }

    @Test
    fun notificationPlayAdvancesGenerationAndRejectsOlderCallbacks() {
        val gate = MediaPlaybackIntentGate()
        val pausedGeneration = gate.explicitPause()
        val playGeneration = gate.explicitPlay()

        assertEquals(pausedGeneration + 1L, playGeneration)
        assertFalse(gate.isUserPaused())
        assertEquals(
            MediaPlaybackIntentGate.PlayingDecision.REJECTED_STALE_GENERATION,
            gate.evaluatePlayingEvent(pausedGeneration, userInitiated = false)
        )
        assertEquals(
            MediaPlaybackIntentGate.PlayingDecision.ACCEPTED,
            gate.evaluatePlayingEvent(playGeneration, userInitiated = false)
        )
    }

    @Test
    fun unexpectedSystemPauseDoesNotCreateUserIntentLatch() {
        val gate = MediaPlaybackIntentGate()
        val generation = gate.currentGeneration()

        assertEquals(
            MediaPlaybackIntentGate.PlayingDecision.ACCEPTED,
            gate.evaluatePlayingEvent(generation, userInitiated = false)
        )
        assertTrue(gate.acceptsRecovery(generation))
        assertFalse(gate.isUserPaused())
    }

    @Test
    fun explicitStopBlocksOldCallbacksUntilUserPlayGesture() {
        val gate = MediaPlaybackIntentGate()
        val oldGeneration = gate.currentGeneration()
        val stopGeneration = gate.explicitStop()

        assertEquals(
            MediaPlaybackIntentGate.PlayingDecision.REJECTED_STALE_GENERATION,
            gate.evaluatePlayingEvent(oldGeneration, userInitiated = false)
        )
        assertFalse(gate.acceptsRecovery(stopGeneration))
        assertEquals(
            MediaPlaybackIntentGate.PlayingDecision.ACCEPTED_EXPLICIT_PLAY,
            gate.evaluatePlayingEvent(stopGeneration, userInitiated = true)
        )
        assertTrue(gate.acceptsRecovery(stopGeneration))
    }
}
