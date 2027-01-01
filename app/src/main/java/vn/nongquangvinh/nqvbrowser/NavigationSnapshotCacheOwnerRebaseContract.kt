package vn.nongquangvinh.nqvbrowser

/**
 * Re-publishes a fresh immutable cache only for the same Activity/process/tab/page/WebView.
 * Monotonic UI revision and owner sequence metadata may be rebased. Focus may change only
 * through the existing, validated WebView/address/IME owner-transition policy; modal,
 * suggestion, dock, stale or otherwise invalid focus state remains fail-closed.
 */
internal object NavigationSnapshotCacheOwnerRebaseContract {
    data class Decision(
        val allowed: Boolean,
        val reason: String,
        val normalizedOwner: AcceptanceActivityOwnerStateContract.Snapshot? = null
    )

    fun evaluate(
        cachedRequestId: String,
        expectedCacheRequestId: String,
        cacheReady: Boolean,
        cacheRevision: Long,
        payloadRevision: Long,
        capturedAtElapsedRealtimeMs: Long,
        cachedOwner: AcceptanceActivityOwnerStateContract.Snapshot,
        currentOwner: AcceptanceActivityOwnerStateContract.Snapshot?,
        nowElapsedRealtimeMs: Long,
        maxCacheAgeMs: Long = 15_000L
    ): Decision {
        fun reject(reason: String) = Decision(false, reason)
        val current = currentOwner ?: return reject("owner-state-missing")
        if (!cacheReady) return reject("cache-not-ready")
        if (expectedCacheRequestId.isBlank() || cachedRequestId != expectedCacheRequestId) {
            return reject("cache-request-id-stale")
        }
        if (cacheRevision <= 0L || payloadRevision != cacheRevision) {
            return reject("cache-revision-invalid")
        }
        if (capturedAtElapsedRealtimeMs <= 0L ||
            nowElapsedRealtimeMs < capturedAtElapsedRealtimeMs ||
            nowElapsedRealtimeMs - capturedAtElapsedRealtimeMs > maxCacheAgeMs
        ) return reject("cache-stale")

        if (cachedOwner.activityInstanceId <= 0 ||
            current.activityInstanceId != cachedOwner.activityInstanceId ||
            current.activityName != cachedOwner.activityName
        ) return reject("activity-identity-changed")
        if (cachedOwner.processId <= 0 ||
            current.processId != cachedOwner.processId ||
            current.processName != cachedOwner.processName ||
            cachedOwner.processInstanceId.isBlank() ||
            current.processInstanceId != cachedOwner.processInstanceId
        ) return reject("process-identity-changed")
        if (current.lifecycleGeneration != cachedOwner.lifecycleGeneration ||
            !current.activityResumed || !current.activityForeground ||
            !cachedOwner.activityResumed || !cachedOwner.activityForeground ||
            current.activityInBackground != cachedOwner.activityInBackground ||
            current.activityFinishing != cachedOwner.activityFinishing ||
            current.activityDestroyed != cachedOwner.activityDestroyed
        ) return reject("activity-lifecycle-changed")

        if (cachedOwner.activeTabId.isBlank() ||
            current.activeTabId != cachedOwner.activeTabId ||
            current.activeTabNavigationGeneration != cachedOwner.activeTabNavigationGeneration
        ) return reject("active-tab-identity-changed")
        if (cachedOwner.webViewInstanceId <= 0 ||
            current.webViewInstanceId != cachedOwner.webViewInstanceId
        ) return reject("webview-instance-changed")
        if (current.pageKind != cachedOwner.pageKind ||
            current.pageUrl != cachedOwner.pageUrl ||
            current.pageTitle != cachedOwner.pageTitle
        ) return reject("page-identity-changed")

        val focusStateUnchanged =
            current.activityWindowHasFocus == cachedOwner.activityWindowHasFocus &&
                current.focusOwnerKind == cachedOwner.focusOwnerKind &&
                current.focusOwnerInstanceId == cachedOwner.focusOwnerInstanceId &&
                current.focusOwnerHasFocus == cachedOwner.focusOwnerHasFocus &&
                current.focusOwnerHasWindowFocus == cachedOwner.focusOwnerHasWindowFocus &&
                current.modalKinds == cachedOwner.modalKinds &&
                current.modalInstanceIds == cachedOwner.modalInstanceIds &&
                current.imeVisible == cachedOwner.imeVisible &&
                current.addressInputHasFocus == cachedOwner.addressInputHasFocus &&
                current.suggestionPopupVisible == cachedOwner.suggestionPopupVisible &&
                current.dockPageVisible == cachedOwner.dockPageVisible

        if (cachedOwner.uiStateRevision <= 0L ||
            current.uiStateRevision < cachedOwner.uiStateRevision
        ) return reject("ui-state-revision-regressed")
        if (cachedOwner.ownerStateSequence <= 0L ||
            current.ownerStateSequence < cachedOwner.ownerStateSequence
        ) return reject("owner-state-sequence-regressed")

        // Metadata-only rebases keep the existing monotonic policy. A focus change
        // must pass the narrower shared Activity contract: only a valid WebView ↔
        // address or same-EditText address ↔ IME transition can be normalized. It
        // rejects modal/suggestion/dock changes and invalid focus/window/IME states.
        val normalized = if (focusStateUnchanged) {
            cachedOwner.copy(
                uiStateRevision = current.uiStateRevision,
                ownerStateSequence = current.ownerStateSequence,
                observedAtElapsedRealtimeMs = current.observedAtElapsedRealtimeMs
            )
        } else {
            AcceptanceActivityOwnerStateContract.rebaseSameResumedActivityLifecycle(
                captured = cachedOwner,
                current = current,
                weakReferenceMatches = true
            ) ?: return reject("focus-modal-ime-state-changed")
        }
        val focusFailures = AcceptanceActivityOwnerStateContract.focusFailures(
            captured = normalized,
            current = current
        )
        if (focusFailures.isNotEmpty()) return reject("focus-modal-ime-state-changed")
        return Decision(
            allowed = true,
            reason = if (
                normalized.uiStateRevision != cachedOwner.uiStateRevision ||
                normalized.ownerStateSequence != cachedOwner.ownerStateSequence
            ) "same-page-owner-metadata-rebased" else "same-page-owner-unchanged",
            normalizedOwner = normalized
        )
    }
}
