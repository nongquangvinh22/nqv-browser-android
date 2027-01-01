package vn.nongquangvinh.nqvbrowser

/**
 * One policy for cache acceptance, idle refresh cadence, and ready-marker expiry.
 * Identity/tab/page/modal/focus invariants remain enforced by their existing contracts.
 */
internal object NavigationSnapshotFreshnessContract {
    const val MAX_CACHE_AGE_MS = 15_000L
    const val HEARTBEAT_INTERVAL_MS = 5_000L

    enum class Status {
        FRESH,
        CACHE_EXPIRED,
        UI_STATE_CHANGED,
        CACHE_REVISION_MISMATCH,
        CAPTURE_TIME_INVALID,
        OWNER_CHANGED
    }

    fun evaluate(
        capturedAtElapsedRealtimeMs: Long,
        nowElapsedRealtimeMs: Long,
        uiStateRevision: Long,
        expectedUiStateRevision: Long,
        cacheRevision: Long,
        payloadRevision: Long,
        ownerMatches: Boolean,
        maxCacheAgeMs: Long = MAX_CACHE_AGE_MS
    ): Status {
        if (!ownerMatches) return Status.OWNER_CHANGED
        if (cacheRevision <= 0L || payloadRevision != cacheRevision) {
            return Status.CACHE_REVISION_MISMATCH
        }
        if (uiStateRevision <= 0L || uiStateRevision != expectedUiStateRevision) {
            return Status.UI_STATE_CHANGED
        }
        if (capturedAtElapsedRealtimeMs <= 0L ||
            nowElapsedRealtimeMs < capturedAtElapsedRealtimeMs
        ) return Status.CAPTURE_TIME_INVALID
        if (nowElapsedRealtimeMs - capturedAtElapsedRealtimeMs > maxCacheAgeMs) {
            return Status.CACHE_EXPIRED
        }
        return Status.FRESH
    }

    fun expiryDelayMs(ageAtScheduleMs: Long, maxCacheAgeMs: Long = MAX_CACHE_AGE_MS): Long =
        (maxCacheAgeMs - ageAtScheduleMs.coerceAtLeast(0L) + 1L).coerceAtLeast(1L)
}
