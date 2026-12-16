package vn.nongquangvinh.nqvbrowser

/**
 * Serializes explicit playback intent against asynchronous WebView events.
 *
 * Pause/Stop invalidate previously captured callbacks. Passive playing/recovery
 * events cannot clear that latch; only an explicit Play action or trusted
 * in-page media gesture can do so. Unexpected system pauses do not set this gate.
 */
internal class MediaPlaybackIntentGate {
    enum class Mode { PLAYABLE, USER_PAUSED, USER_STOPPED }

    enum class PlayingDecision {
        ACCEPTED,
        ACCEPTED_EXPLICIT_PLAY,
        REJECTED_STALE_GENERATION,
        REJECTED_FUTURE_GENERATION,
        REJECTED_USER_INTENT_LATCH
    }

    data class Snapshot(val generation: Long, val mode: Mode)

    private var generation = 0L
    private var mode = Mode.PLAYABLE

    @Synchronized
    fun currentGeneration(): Long = generation

    @Synchronized
    fun snapshot(): Snapshot = Snapshot(generation, mode)

    @Synchronized
    fun isUserPaused(): Boolean = mode == Mode.USER_PAUSED

    @Synchronized
    fun blocksPassivePlayback(): Boolean = mode != Mode.PLAYABLE

    @Synchronized
    fun isCurrentGeneration(eventGeneration: Long): Boolean = eventGeneration == generation

    @Synchronized
    fun explicitPause(): Long {
        generation += 1L
        mode = Mode.USER_PAUSED
        return generation
    }

    @Synchronized
    fun explicitStop(): Long {
        generation += 1L
        mode = Mode.USER_STOPPED
        return generation
    }

    @Synchronized
    fun explicitPlay(): Long {
        generation += 1L
        mode = Mode.PLAYABLE
        return generation
    }

    @Synchronized
    fun evaluatePlayingEvent(eventGeneration: Long, userInitiated: Boolean): PlayingDecision {
        if (eventGeneration < generation) return PlayingDecision.REJECTED_STALE_GENERATION
        if (eventGeneration > generation) return PlayingDecision.REJECTED_FUTURE_GENERATION
        if (mode != Mode.PLAYABLE && !userInitiated) {
            return PlayingDecision.REJECTED_USER_INTENT_LATCH
        }
        if (mode != Mode.PLAYABLE && userInitiated) {
            mode = Mode.PLAYABLE
            return PlayingDecision.ACCEPTED_EXPLICIT_PLAY
        }
        return PlayingDecision.ACCEPTED
    }

    @Synchronized
    fun acceptsRecovery(eventGeneration: Long): Boolean =
        eventGeneration == generation && mode == Mode.PLAYABLE
}
