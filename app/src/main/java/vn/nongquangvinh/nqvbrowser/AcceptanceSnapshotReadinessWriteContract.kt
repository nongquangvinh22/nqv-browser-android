package vn.nongquangvinh.nqvbrowser

/**
 * Revalidates a readiness marker at the asynchronous disk-write boundary.
 * The initial snapshot validator runs before enqueue; this policy prevents a delayed
 * callback from publishing for a process, Activity, tab, or UI/cache generation that
 * is no longer live when the executor reaches AtomicFile.
 */
internal object AcceptanceSnapshotReadinessWriteContract {
    data class Marker(
        val state: String,
        val processName: String,
        val processInstanceId: String,
        val pid: Int,
        val activityName: String,
        val activityInstanceId: Int,
        val tabId: String,
        val expectedTabId: String,
        val pageKind: String,
        val expectedPageKind: String,
        val uiStateRevision: Long,
        val cacheRequestId: String,
        val cacheCapturedAtElapsedRealtimeMs: Long,
        val cacheRevision: Long,
        val payloadRevision: Long,
        val writeSequence: Long,
        val writeEnqueuedAtElapsedRealtimeMs: Long,
        val focusOwnerKind: String = "",
        val focusOwnerInstanceId: Long = 0L,
        val focusOwnerHasFocus: Boolean = false,
        val focusOwnerHasWindowFocus: Boolean = false,
        val lifecycleGeneration: Long = 1L,
        val ownerStateSequence: Long = 1L
    )

    data class LiveOwner(
        val processName: String,
        val processInstanceId: String,
        val pid: Int,
        val activityName: String,
        val activityInstanceId: Int?,
        val activityResumed: Boolean,
        val activityForeground: Boolean,
        val uiStateRevision: Long,
        val activeTabId: String,
        val cacheRequestId: String,
        val cacheCapturedAtElapsedRealtimeMs: Long,
        val cacheRevision: Long,
        val cachePayloadRevision: Long,
        val cacheProcessName: String,
        val cacheProcessInstanceId: String,
        val cachePid: Int,
        val cacheActivityName: String,
        val cacheActivityInstanceId: Int,
        val cacheUiStateRevision: Long,
        val cacheTabId: String,
        val cachePageKind: String,
        val cacheReady: Boolean,
        val cacheFocusOwnerKind: String = "",
        val cacheFocusOwnerInstanceId: Long = 0L,
        val cacheFocusOwnerHasFocus: Boolean = false,
        val cacheFocusOwnerHasWindowFocus: Boolean = false,
        val lifecycleGeneration: Long = 1L,
        val cacheLifecycleGeneration: Long = 1L,
        val ownerStateSequence: Long = 1L,
        val cacheOwnerStateSequence: Long = 1L
    )

    data class Decision(val allowed: Boolean, val reason: String)

    /**
     * A queued marker rejected only because its tab/UI/cache generation moved must
     * cause a fresh capture for the current owner. Silently dropping that last write
     * can leave the sidecar permanently pending even though no stale data was written.
     * Identity/process/Activity failures remain terminal and must never be rebased.
     */
    fun shouldRefreshAfterSkippedLiveState(reason: String): Boolean = reason in setOf(
        "candidate-ui-state-revision-stale",
        "candidate-expected-tab-stale",
        "candidate-owner-state-sequence-stale",
        "live-cache-identity-or-revision-changed",
        "live-cache-owner-state-sequence-changed",
        "candidate-cache-revision-invalid"
    )

    fun evaluateLiveOwner(candidate: Marker, liveOwner: LiveOwner): Decision {
        fun reject(reason: String) = Decision(false, reason)

        if (candidate.state != "ready" && candidate.state != "not-ready") {
            return reject("candidate-state-invalid")
        }
        if (candidate.processName.isBlank() ||
            candidate.processName != liveOwner.processName ||
            candidate.processInstanceId.isBlank() ||
            candidate.processInstanceId != liveOwner.processInstanceId
        ) return reject("candidate-process-identity-stale")
        if (candidate.pid <= 0 || candidate.pid != liveOwner.pid) {
            return reject("candidate-pid-stale")
        }
        if (candidate.lifecycleGeneration <= 0L ||
            candidate.lifecycleGeneration != liveOwner.lifecycleGeneration
        ) return reject("candidate-lifecycle-generation-stale")
        if (candidate.ownerStateSequence <= 0L ||
            candidate.ownerStateSequence != liveOwner.ownerStateSequence
        ) return reject("candidate-owner-state-sequence-stale")
        if (candidate.activityName.isBlank() ||
            candidate.activityName != liveOwner.activityName ||
            candidate.activityInstanceId <= 0 ||
            liveOwner.activityInstanceId != candidate.activityInstanceId
        ) return reject("candidate-activity-identity-stale")
        if (candidate.uiStateRevision < 0L ||
            candidate.uiStateRevision != liveOwner.uiStateRevision
        ) return reject("candidate-ui-state-revision-stale")
        if (candidate.expectedTabId != liveOwner.activeTabId) {
            return reject("candidate-expected-tab-stale")
        }

        if (candidate.state == "ready") {
            if (candidate.focusOwnerKind !in setOf("webview", "modal", "suggestion", "ime", "dock-page", "address")) return reject("candidate-focus-owner-missing")
            if (candidate.focusOwnerInstanceId <= 0L) return reject("candidate-focus-owner-instance-missing")
            if (!candidate.focusOwnerHasFocus) return reject("candidate-focus-owner-not-focused")
            if (!candidate.focusOwnerHasWindowFocus) return reject("candidate-focus-owner-window-not-focused")
            if (liveOwner.cacheFocusOwnerKind != candidate.focusOwnerKind ||
                liveOwner.cacheFocusOwnerInstanceId != candidate.focusOwnerInstanceId ||
                liveOwner.cacheFocusOwnerHasFocus != candidate.focusOwnerHasFocus ||
                liveOwner.cacheFocusOwnerHasWindowFocus != candidate.focusOwnerHasWindowFocus
            ) return reject("live-cache-focus-owner-changed")
            if (!liveOwner.activityResumed || !liveOwner.activityForeground) {
                return reject("candidate-activity-not-foreground")
            }
            if (candidate.tabId.isBlank() || candidate.tabId != candidate.expectedTabId) {
                return reject("candidate-tab-identity-stale")
            }
            if (candidate.pageKind !in setOf("home", "website", "other") ||
                candidate.expectedPageKind != candidate.pageKind
            ) return reject("candidate-page-identity-invalid")
            if (candidate.cacheRequestId != AcceptanceSnapshotReadinessContract.CACHE_REQUEST_ID ||
                candidate.cacheCapturedAtElapsedRealtimeMs <= 0L ||
                candidate.cacheRevision <= 0L ||
                candidate.payloadRevision != candidate.cacheRevision
            ) return reject("candidate-cache-revision-invalid")
            if (liveOwner.cacheLifecycleGeneration != candidate.lifecycleGeneration) {
                return reject("live-cache-lifecycle-generation-changed")
            }
            if (liveOwner.cacheOwnerStateSequence != candidate.ownerStateSequence) {
                return reject("live-cache-owner-state-sequence-changed")
            }
            if (!liveOwner.cacheReady ||
                liveOwner.cacheRequestId != candidate.cacheRequestId ||
                liveOwner.cacheCapturedAtElapsedRealtimeMs != candidate.cacheCapturedAtElapsedRealtimeMs ||
                liveOwner.cacheRevision != candidate.cacheRevision ||
                liveOwner.cachePayloadRevision != candidate.payloadRevision ||
                liveOwner.cacheProcessName != candidate.processName ||
                liveOwner.cacheProcessInstanceId != candidate.processInstanceId ||
                liveOwner.cachePid != candidate.pid ||
                liveOwner.cacheActivityName != candidate.activityName ||
                liveOwner.cacheActivityInstanceId != candidate.activityInstanceId ||
                liveOwner.cacheUiStateRevision != candidate.uiStateRevision ||
                liveOwner.cacheTabId != candidate.tabId ||
                liveOwner.cachePageKind != candidate.pageKind
            ) return reject("live-cache-identity-or-revision-changed")
        }
        return Decision(true, "live-owner-identity-current")
    }

    /**
     * Allocate a sequence only after the caller has re-read the marker and validated
     * the candidate against the live owner while holding the marker file lock.
     * The persisted same-generation sequence is a floor in case the in-memory counter
     * was recreated or another writer used the marker before this process observed it.
     */
    fun nextWriteSequence(currentSequence: Long, existing: Marker?, candidate: Marker): Long {
        require(currentSequence >= 0L) { "currentSequence must be non-negative" }
        val existingSequenceFloor = if (
            existing != null &&
            existing.processName == candidate.processName &&
            existing.processInstanceId == candidate.processInstanceId &&
            existing.pid == candidate.pid
        ) {
            existing.writeSequence.coerceAtLeast(0L)
        } else {
            0L
        }
        val floor = maxOf(currentSequence, existingSequenceFloor)
        check(floor < Long.MAX_VALUE) { "readiness write sequence exhausted" }
        return floor + 1L
    }

    fun evaluate(candidate: Marker, existing: Marker?, liveOwner: LiveOwner): Decision {
        fun reject(reason: String) = Decision(false, reason)
        val liveDecision = evaluateLiveOwner(candidate, liveOwner)
        if (!liveDecision.allowed) return liveDecision
        if (candidate.writeSequence <= 0L || candidate.writeEnqueuedAtElapsedRealtimeMs <= 0L) {
            return reject("candidate-write-sequence-invalid")
        }

        if (existing != null) {
            val sameProcess = existing.processName == candidate.processName &&
                existing.processInstanceId == candidate.processInstanceId &&
                existing.pid == candidate.pid
            if (sameProcess) {
                // Sequence is process-wide, not Activity-local. This blocks a delayed
                // callback from a replaced Activity as well as an out-of-order write.
                if (existing.writeSequence >= candidate.writeSequence) {
                    return reject("existing-write-sequence-is-newer-or-equal")
                }
                if (existing.uiStateRevision > candidate.uiStateRevision) {
                    return reject("existing-ui-state-revision-is-newer")
                }
                if (existing.uiStateRevision == candidate.uiStateRevision &&
                    existing.expectedTabId != candidate.expectedTabId
                ) return reject("existing-tab-conflicts-at-same-ui-revision")
                if (candidate.state == "ready" && existing.state == "ready" &&
                    existing.uiStateRevision == candidate.uiStateRevision &&
                    existing.cacheRevision > candidate.cacheRevision
                ) return reject("existing-cache-revision-is-newer")
            }
            // A different process/PID is a prior process generation. It can only be
            // replaced by the candidate after the candidate itself matches the live owner.
        }
        return Decision(true, "current-owner-and-generation")
    }


    fun mayExpire(
        existing: Marker?,
        expectedProcessName: String,
        expectedProcessInstanceId: String,
        expectedPid: Int,
        expectedActivityName: String,
        expectedActivityInstanceId: Int,
        expectedWriteSequence: Long,
        expectedCacheRevision: Long,
        expectedCapturedAtElapsedRealtimeMs: Long,
        expectedUiStateRevision: Long,
        expectedLifecycleGeneration: Long,
        expectedOwnerStateSequence: Long
    ): Boolean {
        if (existing == null) return false
        return existing.state == "ready" &&
            existing.processName == expectedProcessName &&
            existing.processInstanceId == expectedProcessInstanceId &&
            existing.pid == expectedPid &&
            existing.activityName == expectedActivityName &&
            existing.activityInstanceId == expectedActivityInstanceId &&
            expectedWriteSequence > 0L &&
            existing.writeSequence == expectedWriteSequence &&
            existing.cacheRevision == expectedCacheRevision &&
            existing.cacheCapturedAtElapsedRealtimeMs == expectedCapturedAtElapsedRealtimeMs &&
            existing.uiStateRevision == expectedUiStateRevision &&
            existing.lifecycleGeneration == expectedLifecycleGeneration &&
            existing.ownerStateSequence == expectedOwnerStateSequence
    }
}
