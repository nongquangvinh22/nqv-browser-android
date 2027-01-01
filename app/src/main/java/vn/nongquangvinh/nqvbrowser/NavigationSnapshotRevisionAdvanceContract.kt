package vn.nongquangvinh.nqvbrowser

/**
 * Confirms a cache-revision advance without replacing the immutable snapshot already
 * selected for publication. A newer cache revision is coalesced only when both cache
 * generations still describe the same live Activity/process/tab/page/focus owner.
 *
 * Cache revision is a publication counter; it is not an owner identity. UI-state,
 * lifecycle, process, navigation, page, modal and profile changes remain strict.
 * Only the owner's validated WebView/address/IME focus transition may be rebased.
 */
internal object NavigationSnapshotRevisionAdvanceContract {
    data class CacheVersion(
        val requestId: String,
        val ready: Boolean,
        val privateMode: Boolean,
        val revision: Long,
        val payloadRevision: Long,
        val capturedAtElapsedRealtimeMs: Long,
        val owner: AcceptanceActivityOwnerStateContract.Snapshot
    )

    data class Decision(
        val allowed: Boolean,
        val revisionAdvanced: Boolean,
        val reason: String,
        val ownerChanged: Boolean
    )

    fun evaluate(
        captured: CacheVersion?,
        current: CacheVersion?,
        expectedCacheRequestId: String,
        currentOwner: AcceptanceActivityOwnerStateContract.Snapshot?,
        nowElapsedRealtimeMs: Long,
        maxCacheAgeMs: Long,
        cacheTextMatchesCandidate: Boolean
    ): Decision {
        fun reject(reason: String, ownerChanged: Boolean = false) =
            Decision(false, false, reason, ownerChanged)

        val liveOwner = currentOwner ?: return reject("live-owner-missing", ownerChanged = true)
        val capturedCache = captured ?: return reject("captured-cache-missing")
        val currentCache = current ?: return reject("current-cache-missing")

        if (expectedCacheRequestId.isBlank() ||
            capturedCache.requestId != expectedCacheRequestId ||
            currentCache.requestId != expectedCacheRequestId
        ) return reject("cache-request-id-stale")
        if (!capturedCache.ready || !currentCache.ready) {
            return reject("cache-not-ready")
        }
        if (capturedCache.revision <= 0L || currentCache.revision <= 0L ||
            capturedCache.payloadRevision != capturedCache.revision ||
            currentCache.payloadRevision != currentCache.revision
        ) return reject("cache-revision-invalid")
        if (currentCache.revision < capturedCache.revision) {
            return reject("cache-revision-regressed")
        }
        if (currentCache.revision == capturedCache.revision && !cacheTextMatchesCandidate) {
            return reject("cache-payload-replaced-without-revision")
        }
        if (capturedCache.privateMode != currentCache.privateMode) {
            return reject("profile-mode-changed", ownerChanged = true)
        }

        // Cache revision may advance while a same-page cache-only refinement is written.
        // UI revision is not interchangeable with that cache counter: it must remain
        // identical across both payloads and the live owner for this coalescing path.
        if (capturedCache.owner.uiStateRevision <= 0L ||
            capturedCache.owner.uiStateRevision != currentCache.owner.uiStateRevision ||
            capturedCache.owner.uiStateRevision != liveOwner.uiStateRevision
        ) return reject("ui-state-revision-changed", ownerChanged = true)

        val capturedOwnerDecision = NavigationSnapshotCacheOwnerRebaseContract.evaluate(
            cachedRequestId = capturedCache.requestId,
            expectedCacheRequestId = expectedCacheRequestId,
            cacheReady = capturedCache.ready,
            cacheRevision = capturedCache.revision,
            payloadRevision = capturedCache.payloadRevision,
            capturedAtElapsedRealtimeMs = capturedCache.capturedAtElapsedRealtimeMs,
            cachedOwner = capturedCache.owner,
            currentOwner = liveOwner,
            nowElapsedRealtimeMs = nowElapsedRealtimeMs,
            maxCacheAgeMs = maxCacheAgeMs
        )
        if (!capturedOwnerDecision.allowed) {
            return reject(
                capturedOwnerDecision.reason,
                isOwnerIdentityFailure(capturedOwnerDecision.reason)
            )
        }

        val currentOwnerDecision = NavigationSnapshotCacheOwnerRebaseContract.evaluate(
            cachedRequestId = currentCache.requestId,
            expectedCacheRequestId = expectedCacheRequestId,
            cacheReady = currentCache.ready,
            cacheRevision = currentCache.revision,
            payloadRevision = currentCache.payloadRevision,
            capturedAtElapsedRealtimeMs = currentCache.capturedAtElapsedRealtimeMs,
            cachedOwner = currentCache.owner,
            currentOwner = liveOwner,
            nowElapsedRealtimeMs = nowElapsedRealtimeMs,
            maxCacheAgeMs = maxCacheAgeMs
        )
        if (!currentOwnerDecision.allowed) {
            return reject(
                currentOwnerDecision.reason,
                isOwnerIdentityFailure(currentOwnerDecision.reason)
            )
        }

        if (capturedOwnerDecision.normalizedOwner != currentOwnerDecision.normalizedOwner) {
            return reject("owner-normalization-diverged", ownerChanged = true)
        }

        val advanced = currentCache.revision > capturedCache.revision
        return Decision(
            allowed = true,
            revisionAdvanced = advanced,
            reason = if (advanced) "same-owner-cache-revision-advanced" else "same-owner-cache-unchanged",
            ownerChanged = false
        )
    }

    private fun isOwnerIdentityFailure(reason: String): Boolean = reason in setOf(
        "owner-state-missing",
        "activity-identity-changed",
        "process-identity-changed",
        "activity-lifecycle-changed",
        "active-tab-identity-changed",
        "webview-instance-changed",
        "page-identity-changed"
    )
}
