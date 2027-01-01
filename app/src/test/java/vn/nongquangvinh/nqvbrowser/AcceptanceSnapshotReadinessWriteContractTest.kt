package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class AcceptanceSnapshotReadinessWriteContractTest {
    private fun marker(
        state: String = "ready",
        processName: String = "vn.nongquangvinh.nqvbrowser",
        processInstanceId: String = "process-generation-2",
        pid: Int = 12339,
        activityName: String = "MainActivity",
        activityInstanceId: Int = 59512194,
        tabId: String = "tab-current",
        expectedTabId: String = tabId,
        pageKind: String = "website",
        expectedPageKind: String = pageKind,
        uiStateRevision: Long = 22L,
        cacheRequestId: String = AcceptanceSnapshotReadinessContract.CACHE_REQUEST_ID,
        cacheCapturedAt: Long = 60_000L,
        cacheRevision: Long = 42L,
        payloadRevision: Long = cacheRevision,
        writeSequence: Long = 8L,
        enqueuedAt: Long = 60_120L,
        focusOwnerKind: String = "webview",
        focusOwnerInstanceId: Long = 26738895L,
        focusOwnerHasFocus: Boolean = true,
        focusOwnerHasWindowFocus: Boolean = true,
        lifecycleGeneration: Long = 7L,
        ownerStateSequence: Long = 12L
    ) = AcceptanceSnapshotReadinessWriteContract.Marker(
        state, processName, processInstanceId, pid, activityName, activityInstanceId,
        tabId, expectedTabId, pageKind, expectedPageKind, uiStateRevision, cacheRequestId,
        cacheCapturedAt, cacheRevision, payloadRevision, writeSequence, enqueuedAt,
        focusOwnerKind, focusOwnerInstanceId, focusOwnerHasFocus, focusOwnerHasWindowFocus,
        lifecycleGeneration, ownerStateSequence
    )

    private fun live(
        processName: String = "vn.nongquangvinh.nqvbrowser",
        processInstanceId: String = "process-generation-2",
        pid: Int = 12339,
        activityName: String = "MainActivity",
        activityInstanceId: Int? = 59512194,
        activityResumed: Boolean = true,
        activityForeground: Boolean = true,
        uiStateRevision: Long = 22L,
        activeTabId: String = "tab-current",
        cacheRequestId: String = AcceptanceSnapshotReadinessContract.CACHE_REQUEST_ID,
        cacheCapturedAt: Long = 60_000L,
        cacheRevision: Long = 42L,
        cachePayloadRevision: Long = 42L,
        cacheProcessName: String = "vn.nongquangvinh.nqvbrowser",
        cacheProcessInstanceId: String = "process-generation-2",
        cachePid: Int = 12339,
        cacheActivityName: String = "MainActivity",
        cacheActivityInstanceId: Int = 59512194,
        cacheUiStateRevision: Long = 22L,
        cacheTabId: String = "tab-current",
        cachePageKind: String = "website",
        cacheReady: Boolean = true,
        cacheFocusOwnerKind: String = "webview",
        cacheFocusOwnerInstanceId: Long = 26738895L,
        cacheFocusOwnerHasFocus: Boolean = true,
        cacheFocusOwnerHasWindowFocus: Boolean = true,
        lifecycleGeneration: Long = 7L,
        cacheLifecycleGeneration: Long = 7L,
        ownerStateSequence: Long = 12L,
        cacheOwnerStateSequence: Long = 12L
    ) = AcceptanceSnapshotReadinessWriteContract.LiveOwner(
        processName, processInstanceId, pid, activityName, activityInstanceId,
        activityResumed, activityForeground, uiStateRevision, activeTabId, cacheRequestId,
        cacheCapturedAt, cacheRevision, cachePayloadRevision, cacheProcessName,
        cacheProcessInstanceId, cachePid, cacheActivityName, cacheActivityInstanceId,
        cacheUiStateRevision, cacheTabId, cachePageKind, cacheReady,
        cacheFocusOwnerKind, cacheFocusOwnerInstanceId, cacheFocusOwnerHasFocus, cacheFocusOwnerHasWindowFocus,
        lifecycleGeneration, cacheLifecycleGeneration, ownerStateSequence, cacheOwnerStateSequence
    )

    @Test
    fun currentReadyMarkerIsPublishableOnlyForExactLiveCacheIdentity() {
        val decision = AcceptanceSnapshotReadinessWriteContract.evaluate(marker(), null, live())
        assertTrue(decision.allowed)
        assertEquals("current-owner-and-generation", decision.reason)
    }

    @Test
    fun readyMarkerRejectsMissingOrUnfocusedOwnerIdentity() {
        val cases = listOf(
            marker(focusOwnerKind = "") to "candidate-focus-owner-missing",
            marker(focusOwnerInstanceId = 0L) to "candidate-focus-owner-instance-missing",
            marker(focusOwnerHasFocus = false) to "candidate-focus-owner-not-focused",
            marker(focusOwnerHasWindowFocus = false) to "candidate-focus-owner-window-not-focused"
        )
        cases.forEach { (candidate, expectedReason) ->
            val result = AcceptanceSnapshotReadinessWriteContract.evaluateLiveOwner(candidate, live())
            assertFalse(result.allowed)
            assertEquals(expectedReason, result.reason)
        }
    }

    @Test
    fun emulator1049FocusedDockPageContentPublishesForExactLiveOwnerAndCache() {
        val processInstance = "9c719512-a273-46bb-bc6d-7d9cb3ad35a8"
        val activityInstance = 221236184
        val tab = "c5fabe1d-1699-4456-b5bf-ab230419bced"
        val focusedViewId = 182697108L
        val capturedAt = 2_336_273L
        val candidate = marker(
            processInstanceId = processInstance,
            pid = 25218,
            activityInstanceId = activityInstance,
            tabId = tab,
            expectedTabId = tab,
            uiStateRevision = 59L,
            cacheCapturedAt = capturedAt,
            cacheRevision = 115L,
            payloadRevision = 115L,
            focusOwnerKind = "dock-page-content",
            focusOwnerInstanceId = focusedViewId,
            focusOwnerHasFocus = true,
            focusOwnerHasWindowFocus = true
        )
        val liveOwner = live(
            processInstanceId = processInstance,
            pid = 25218,
            activityInstanceId = activityInstance,
            uiStateRevision = 59L,
            activeTabId = tab,
            cacheCapturedAt = capturedAt,
            cacheRevision = 115L,
            cachePayloadRevision = 115L,
            cacheProcessInstanceId = processInstance,
            cachePid = 25218,
            cacheActivityInstanceId = activityInstance,
            cacheUiStateRevision = 59L,
            cacheTabId = tab,
            cacheFocusOwnerKind = "dock-page-content",
            cacheFocusOwnerInstanceId = focusedViewId,
            cacheFocusOwnerHasFocus = true,
            cacheFocusOwnerHasWindowFocus = true
        )
        val decision = AcceptanceSnapshotReadinessWriteContract.evaluateLiveOwner(candidate, liveOwner)
        assertTrue("the exact focused dock child must be accepted: \${decision.reason}", decision.allowed)
        assertTrue(AcceptanceSnapshotFocusOwnerContract.isReadinessOwnerKind("dock-page-content"))
        assertFalse(AcceptanceSnapshotFocusOwnerContract.isReadinessOwnerKind("dock-page"))
    }

    @Test
    fun passiveDockPageHostAliasIsNeverAReadyOwner() {
        val passiveHost = marker(
            focusOwnerKind = "dock-page",
            focusOwnerInstanceId = 701L
        )
        val livePassiveHost = live(
            cacheFocusOwnerKind = "dock-page",
            cacheFocusOwnerInstanceId = 701L
        )
        val decision = AcceptanceSnapshotReadinessWriteContract.evaluateLiveOwner(
            passiveHost, livePassiveHost
        )
        assertFalse(decision.allowed)
        assertEquals("candidate-focus-owner-missing", decision.reason)
    }

    @Test
    fun readyMarkerRequiresOwnerIdentityToMatchTheCurrentImmutableCache() {
        val result = AcceptanceSnapshotReadinessWriteContract.evaluateLiveOwner(
            marker(focusOwnerInstanceId = 111L), live(cacheFocusOwnerInstanceId = 222L)
        )
        assertFalse(result.allowed)
        assertEquals("live-cache-focus-owner-changed", result.reason)
    }

    @Test
    fun focusOrCacheSequenceMovementRequestsOneFreshMainThreadCapture() {
        assertTrue(
            AcceptanceSnapshotReadinessWriteContract.shouldRefreshAfterSkippedLiveState(
                "candidate-owner-state-sequence-stale"
            )
        )
        assertTrue(
            AcceptanceSnapshotReadinessWriteContract.shouldRefreshAfterSkippedLiveState(
                "live-cache-owner-state-sequence-changed"
            )
        )
        assertFalse(
            AcceptanceSnapshotReadinessWriteContract.shouldRefreshAfterSkippedLiveState(
                "candidate-lifecycle-generation-stale"
            )
        )
    }

    @Test
    fun emulator1093StaleCandidateIsSkippedThenFreshDockOwnerPublishesThroughSequence319() {
        // PID 25739, MainActivity 111437517, active tab d0746bbb; stale marker
        // 314/UI168/cache251 is skipped, 315/316 remain pending, then fresh UI170
        // cache252/253/254 publishes as 317/318/319. Looper stalls were 469/504ms.
        val processInstance = "530b1827-8475-4197-8b98-18eb1a241df5"
        val tab = "d0746bbb-9dd1-4507-8485-da6a83a8c634"
        val pid = 25739
        val activityInstance = 111437517
        val dockChild = 133869753L
        val existing314 = marker(
            processInstanceId = processInstance, pid = pid, activityInstanceId = activityInstance,
            tabId = tab, expectedTabId = tab, pageKind = "home", expectedPageKind = "home",
            uiStateRevision = 168L, cacheCapturedAt = 2_000_001L,
            cacheRevision = 251L, payloadRevision = 251L, writeSequence = 314L,
            focusOwnerKind = "dock-page-content", focusOwnerInstanceId = dockChild,
            ownerStateSequence = 283L
        )
        fun liveAt(revision: Long, at: Long) = live(
            processInstanceId = processInstance, pid = pid, activityInstanceId = activityInstance,
            uiStateRevision = 170L, activeTabId = tab, cacheCapturedAt = at,
            cacheRevision = revision, cachePayloadRevision = revision,
            cacheProcessInstanceId = processInstance, cachePid = pid,
            cacheActivityInstanceId = activityInstance, cacheUiStateRevision = 170L,
            cacheTabId = tab, cachePageKind = "home", cacheFocusOwnerKind = "dock-page-content",
            cacheFocusOwnerInstanceId = dockChild, ownerStateSequence = 284L, cacheOwnerStateSequence = 284L
        )
        val stale = AcceptanceSnapshotReadinessWriteContract.evaluateLiveOwner(
            existing314.copy(writeSequence = 0L), liveAt(252L, 2_000_010L)
        )
        assertFalse(stale.allowed)
        assertEquals("candidate-owner-state-sequence-stale", stale.reason)
        assertTrue(AcceptanceSnapshotReadinessWriteContract.shouldRefreshAfterSkippedLiveState(stale.reason))

        var sequence = 314L
        var existing = existing314
        fun publish(candidate: AcceptanceSnapshotReadinessWriteContract.Marker,
                    currentLive: AcceptanceSnapshotReadinessWriteContract.LiveOwner
        ): AcceptanceSnapshotReadinessWriteContract.Marker {
            val assigned = AcceptanceSnapshotReadinessWriteContract.nextWriteSequence(sequence, existing, candidate)
            val written = candidate.copy(writeSequence = assigned)
            val decision = AcceptanceSnapshotReadinessWriteContract.evaluate(written, existing, currentLive)
            assertTrue("same-owner bounded write must pass: $decision", decision.allowed)
            sequence = assigned
            existing = written
            return written
        }
        fun pending() = marker(
            state = "not-ready", processInstanceId = processInstance, pid = pid,
            activityInstanceId = activityInstance, tabId = tab, expectedTabId = tab,
            pageKind = "home", expectedPageKind = "home", uiStateRevision = 170L,
            cacheCapturedAt = 0L, cacheRevision = 0L, payloadRevision = -1L, writeSequence = 0L,
            focusOwnerKind = "dock-page-content", focusOwnerInstanceId = dockChild,
            ownerStateSequence = 284L
        )
        assertEquals(315L, publish(pending(), liveAt(252L, 2_000_010L)).writeSequence)
        assertEquals(316L, publish(pending(), liveAt(252L, 2_000_010L)).writeSequence)
        fun ready(revision: Long, at: Long) = marker(
            processInstanceId = processInstance, pid = pid, activityInstanceId = activityInstance,
            tabId = tab, expectedTabId = tab, pageKind = "home", expectedPageKind = "home",
            uiStateRevision = 170L, cacheCapturedAt = at,
            cacheRevision = revision, payloadRevision = revision, writeSequence = 0L,
            focusOwnerKind = "dock-page-content", focusOwnerInstanceId = dockChild,
            focusOwnerHasFocus = true, focusOwnerHasWindowFocus = true, ownerStateSequence = 284L
        )
        val seq317 = publish(ready(252L, 2_000_010L), liveAt(252L, 2_000_010L))
        val seq318 = publish(ready(253L, 2_000_020L), liveAt(253L, 2_000_020L))
        val seq319 = publish(ready(254L, 2_000_030L), liveAt(254L, 2_000_030L))
        assertEquals(317L, seq317.writeSequence)
        assertEquals(318L, seq318.writeSequence)
        assertEquals(319L, seq319.writeSequence)
        assertEquals(252L, seq317.cacheRevision)
        assertEquals(253L, seq318.cacheRevision)
        assertEquals(254L, seq319.cacheRevision)
        assertEquals(170L, seq319.uiStateRevision)
        assertEquals(dockChild, seq319.focusOwnerInstanceId)
        assertEquals("dock-page-content", seq319.focusOwnerKind)

        val replay314 = AcceptanceSnapshotReadinessWriteContract.evaluate(
            seq319.copy(writeSequence = 314L), seq319, liveAt(254L, 2_000_030L)
        )
        assertFalse(replay314.allowed)
        assertEquals("existing-write-sequence-is-newer-or-equal", replay314.reason)
        val mutations = listOf(
            seq319.copy(processInstanceId = "previous-process") to "candidate-process-identity-stale",
            seq319.copy(pid = pid + 1) to "candidate-pid-stale",
            seq319.copy(activityInstanceId = activityInstance + 1) to "candidate-activity-identity-stale",
            seq319.copy(expectedTabId = "previous-tab") to "candidate-expected-tab-stale",
            seq319.copy(ownerStateSequence = 283L) to "candidate-owner-state-sequence-stale",
            seq319.copy(focusOwnerHasFocus = false) to "candidate-focus-owner-not-focused",
            seq319.copy(focusOwnerInstanceId = dockChild + 1L) to "live-cache-focus-owner-changed"
        )
        mutations.forEach { (candidate, reason) ->
            val rejected = AcceptanceSnapshotReadinessWriteContract.evaluateLiveOwner(candidate, liveAt(254L, 2_000_030L))
            assertFalse("$reason should be fail-closed: $rejected", rejected.allowed)
            assertEquals(reason, rejected.reason)
        }
        val modalMismatch = AcceptanceSnapshotFocusOwnerContract.validate(
            effectiveWindowHasFocus = true, activityWindowHasFocus = true, modalWindowHasFocus = true,
            ownerKind = "dock-page-content", ownerInstanceId = dockChild,
            ownerHasFocus = true, ownerHasWindowFocus = true, ownerModalKind = "",
            modalKinds = listOf("tabs"), modalInstanceIds = listOf(7711L),
            webViewHasFocus = false, webViewHasWindowFocus = true,
            addressInputHasFocus = false, imeVisible = false, suggestionPopupVisible = false,
            dockPageVisible = true, dockPageHostInstanceId = 133869752L,
            dockPageFocusedDescendantInstanceId = dockChild,
            dockPageFocusedDescendantHasFocus = true
        )
        assertTrue(modalMismatch.contains("modal-focus-owner-mismatch"))
    }

    @Test
    fun staleActivityLifecycleGenerationCannotPublishAfterPauseResume() {
        val result = AcceptanceSnapshotReadinessWriteContract.evaluateLiveOwner(
            marker(lifecycleGeneration = 7L),
            live(lifecycleGeneration = 9L, cacheLifecycleGeneration = 9L)
        )
        assertFalse(result.allowed)
        assertEquals("candidate-lifecycle-generation-stale", result.reason)
    }

    @Test
    fun staleOwnerStateSequenceCannotPublishAgainstNewerImmutableSnapshot() {
        val result = AcceptanceSnapshotReadinessWriteContract.evaluateLiveOwner(
            marker(ownerStateSequence = 12L),
            live(ownerStateSequence = 14L, cacheOwnerStateSequence = 14L)
        )
        assertFalse(result.allowed)
        assertEquals("candidate-owner-state-sequence-stale", result.reason)
    }

    @Test
    fun liveCacheOwnerSequenceMustMatchTheCapturedReadinessMarker() {
        val result = AcceptanceSnapshotReadinessWriteContract.evaluateLiveOwner(
            marker(ownerStateSequence = 12L),
            live(ownerStateSequence = 12L, cacheOwnerStateSequence = 13L)
        )
        assertFalse(result.allowed)
        assertEquals("live-cache-owner-state-sequence-changed", result.reason)
    }

    @Test
    fun staleProcessInstanceCannotPublishAgainstCurrentProcess() {
        val result = AcceptanceSnapshotReadinessWriteContract.evaluate(
            marker(processInstanceId = "previous-process"), null, live()
        )
        assertFalse(result.allowed)
        assertEquals("candidate-process-identity-stale", result.reason)
    }

    @Test
    fun stalePidCannotPublishAgainstCurrentProcess() {
        val result = AcceptanceSnapshotReadinessWriteContract.evaluate(
            marker(pid = 12338), null, live()
        )
        assertFalse(result.allowed)
        assertEquals("candidate-pid-stale", result.reason)
    }

    @Test
    fun staleActivityInstanceCannotPublishAfterActivityReplacement() {
        val result = AcceptanceSnapshotReadinessWriteContract.evaluate(
            marker(activityInstanceId = 59512193), null, live()
        )
        assertFalse(result.allowed)
        assertEquals("candidate-activity-identity-stale", result.reason)
    }

    @Test
    fun staleTabCannotPublishAfterTabSwitch() {
        val result = AcceptanceSnapshotReadinessWriteContract.evaluate(
            marker(tabId = "tab-before", expectedTabId = "tab-before"),
            null,
            live(activeTabId = "tab-after", cacheTabId = "tab-after")
        )
        assertFalse(result.allowed)
        assertEquals("candidate-expected-tab-stale", result.reason)
    }

    @Test
    fun staleUiStateRevisionCannotPublishAfterUiTransition() {
        val result = AcceptanceSnapshotReadinessWriteContract.evaluate(
            marker(uiStateRevision = 21L), null, live()
        )
        assertFalse(result.allowed)
        assertEquals("candidate-ui-state-revision-stale", result.reason)
    }

    @Test
    fun staleCacheRevisionCannotPublishEvenWhenTabAndUiRevisionMatch() {
        val result = AcceptanceSnapshotReadinessWriteContract.evaluate(
            marker(cacheRevision = 41L, payloadRevision = 41L),
            null,
            live(cacheRevision = 42L, cachePayloadRevision = 42L)
        )
        assertFalse(result.allowed)
        assertEquals("live-cache-identity-or-revision-changed", result.reason)
    }

    @Test
    fun delayedSameOwnerWriteCannotReplaceNewerSequence() {
        val result = AcceptanceSnapshotReadinessWriteContract.evaluate(
            marker(writeSequence = 8L), marker(writeSequence = 9L), live()
        )
        assertFalse(result.allowed)
        assertEquals("existing-write-sequence-is-newer-or-equal", result.reason)
    }

    @Test
    fun delayedSameOwnerWriteCannotReplaceNewerUiOrConflictingTab() {
        val newerUi = AcceptanceSnapshotReadinessWriteContract.evaluate(
            marker(uiStateRevision = 22L),
            marker(uiStateRevision = 23L, writeSequence = 7L),
            live()
        )
        assertFalse(newerUi.allowed)
        assertEquals("existing-ui-state-revision-is-newer", newerUi.reason)

        val conflictingTab = AcceptanceSnapshotReadinessWriteContract.evaluate(
            marker(expectedTabId = "tab-current"),
            marker(expectedTabId = "tab-other", writeSequence = 7L),
            live()
        )
        assertFalse(conflictingTab.allowed)
        assertEquals("existing-tab-conflicts-at-same-ui-revision", conflictingTab.reason)
    }

    @Test
    fun newLiveProcessCanReplaceStalePreviousProcessMarkerWithResetSequence() {
        val oldMarker = marker(
            processInstanceId = "process-generation-1",
            pid = 2301,
            activityInstanceId = 59512193,
            writeSequence = 900L
        )
        val result = AcceptanceSnapshotReadinessWriteContract.evaluate(
            marker(writeSequence = 1L), oldMarker, live()
        )
        assertTrue(result.allowed)
    }

    @Test
    fun notReadyMarkerCanInvalidateCurrentGenerationWithoutReadyCache() {
        val pending = marker(
            state = "not-ready", tabId = "", expectedTabId = "tab-current",
            cacheCapturedAt = 0L, cacheRevision = 0L, payloadRevision = -1L, writeSequence = 9L
        )
        val result = AcceptanceSnapshotReadinessWriteContract.evaluate(
            pending, marker(writeSequence = 8L), live()
        )
        assertTrue(result.allowed)
    }

    @Test
    fun staleExpiryCannotInvalidateAReplacedReadinessMarker() {
        val current = marker(writeSequence = 12L)
        assertFalse(AcceptanceSnapshotReadinessWriteContract.mayExpire(
            current, current.processName, current.processInstanceId, current.pid,
            current.activityName, current.activityInstanceId, 11L,
            current.cacheRevision, current.cacheCapturedAtElapsedRealtimeMs,
            current.uiStateRevision, current.lifecycleGeneration, current.ownerStateSequence
        ))
    }

    @Test
    fun expiryRequiresExactProcessPidActivitySequenceCacheUiLifecycleAndOwnerIdentity() {
        val current = marker(writeSequence = 12L)
        fun mayExpire(
            processName: String = current.processName,
            processInstanceId: String = current.processInstanceId,
            pid: Int = current.pid,
            activityName: String = current.activityName,
            activityInstanceId: Int = current.activityInstanceId,
            sequence: Long = current.writeSequence,
            cacheRevision: Long = current.cacheRevision,
            capturedAt: Long = current.cacheCapturedAtElapsedRealtimeMs,
            uiRevision: Long = current.uiStateRevision,
            lifecycleGeneration: Long = current.lifecycleGeneration,
            ownerStateSequence: Long = current.ownerStateSequence,
            state: String = current.state
        ) = AcceptanceSnapshotReadinessWriteContract.mayExpire(
            current.copy(state = state),
            processName, processInstanceId, pid, activityName, activityInstanceId,
            sequence, cacheRevision, capturedAt, uiRevision, lifecycleGeneration, ownerStateSequence
        )

        assertTrue(mayExpire())
        assertFalse(mayExpire(processName = "vn.other.process"))
        assertFalse(mayExpire(processInstanceId = "old-process"))
        assertFalse(mayExpire(pid = current.pid + 1))
        assertFalse(mayExpire(activityName = "PrivateActivity"))
        assertFalse(mayExpire(activityInstanceId = current.activityInstanceId + 1))
        assertFalse(mayExpire(sequence = current.writeSequence - 1L))
        assertFalse(mayExpire(cacheRevision = current.cacheRevision + 1L))
        assertFalse(mayExpire(capturedAt = current.cacheCapturedAtElapsedRealtimeMs + 1L))
        assertFalse(mayExpire(uiRevision = current.uiStateRevision + 1L))
        assertFalse(mayExpire(lifecycleGeneration = current.lifecycleGeneration + 1L))
        assertFalse(mayExpire(ownerStateSequence = current.ownerStateSequence + 1L))
        assertFalse(mayExpire(state = "not-ready"))
    }

    @Test
    fun liveOwnerIdentityIsValidatedBeforeSequenceAllocation() {
        assertTrue(AcceptanceSnapshotReadinessWriteContract.evaluateLiveOwner(marker(), live()).allowed)
        assertEquals(
            "candidate-process-identity-stale",
            AcceptanceSnapshotReadinessWriteContract.evaluateLiveOwner(
                marker(processInstanceId = "previous-process"), live()
            ).reason
        )
        assertEquals(
            "candidate-pid-stale",
            AcceptanceSnapshotReadinessWriteContract.evaluateLiveOwner(marker(pid = 12338), live()).reason
        )
        assertEquals(
            "candidate-activity-identity-stale",
            AcceptanceSnapshotReadinessWriteContract.evaluateLiveOwner(
                marker(activityInstanceId = 59512193), live()
            ).reason
        )
        assertEquals(
            "candidate-expected-tab-stale",
            AcceptanceSnapshotReadinessWriteContract.evaluateLiveOwner(
                marker(expectedTabId = "tab-before"), live(activeTabId = "tab-after")
            ).reason
        )
        assertEquals(
            "candidate-ui-state-revision-stale",
            AcceptanceSnapshotReadinessWriteContract.evaluateLiveOwner(
                marker(uiStateRevision = 21L), live()
            ).reason
        )
        assertEquals(
            "live-cache-identity-or-revision-changed",
            AcceptanceSnapshotReadinessWriteContract.evaluateLiveOwner(
                marker(cacheRevision = 41L, payloadRevision = 41L),
                live(cacheRevision = 42L, cachePayloadRevision = 42L)
            ).reason
        )
    }

    @Test
    fun sameProcessSequenceAllocationAdvancesBeyondPersistedMarker() {
        val candidate = marker(writeSequence = 0L)
        val existing = marker(writeSequence = 12L)
        assertEquals(
            13L,
            AcceptanceSnapshotReadinessWriteContract.nextWriteSequence(
                currentSequence = 3L,
                existing = existing,
                candidate = candidate
            )
        )
        assertEquals(
            14L,
            AcceptanceSnapshotReadinessWriteContract.nextWriteSequence(
                currentSequence = 13L,
                existing = existing,
                candidate = candidate
            )
        )
    }

    @Test
    fun newProcessGenerationCanResetSequenceDespiteOlderHighSequence() {
        val candidate = marker(
            processInstanceId = "process-generation-3",
            pid = 12340,
            writeSequence = 0L
        )
        val previousProcess = marker(writeSequence = 900L)
        assertEquals(
            1L,
            AcceptanceSnapshotReadinessWriteContract.nextWriteSequence(
                currentSequence = 0L,
                existing = previousProcess,
                candidate = candidate
            )
        )
    }

    @Test(expected = IllegalStateException::class)
    fun sequenceAllocationFailsClosedAtLongOverflow() {
        AcceptanceSnapshotReadinessWriteContract.nextWriteSequence(
            currentSequence = Long.MAX_VALUE,
            existing = null,
            candidate = marker(writeSequence = 0L)
        )
    }


    @Test
    fun skippedOlderUiWriteIsRebasedToANewCurrentSnapshot() {
        val oldCandidate = marker(uiStateRevision = 98L, writeSequence = 0L)
        val liveAtSkip = live(uiStateRevision = 99L, cacheUiStateRevision = 99L)
        val skipped = AcceptanceSnapshotReadinessWriteContract.evaluateLiveOwner(
            oldCandidate,
            liveAtSkip
        )
        assertFalse(skipped.allowed)
        assertEquals("candidate-ui-state-revision-stale", skipped.reason)
        assertTrue(AcceptanceSnapshotReadinessWriteContract.shouldRefreshAfterSkippedLiveState(skipped.reason))

        // The replacement is newly captured for the current state, not a relabelled
        // copy of the rejected candidate.
        val freshLive = live(
            uiStateRevision = 99L,
            cacheRevision = 43L,
            cachePayloadRevision = 43L,
            cacheUiStateRevision = 99L
        )
        val freshCandidate = marker(
            uiStateRevision = 99L,
            cacheRevision = 43L,
            payloadRevision = 43L,
            writeSequence = 9L
        )
        val republished = AcceptanceSnapshotReadinessWriteContract.evaluate(
            freshCandidate,
            null,
            freshLive
        )
        assertTrue(republished.allowed)
        assertEquals("current-owner-and-generation", republished.reason)
    }

    @Test
    fun staleProcessAndActivityIdentitySkipsAreNeverRebased() {
        assertFalse(AcceptanceSnapshotReadinessWriteContract.shouldRefreshAfterSkippedLiveState(
            "candidate-process-identity-stale"
        ))
        assertFalse(AcceptanceSnapshotReadinessWriteContract.shouldRefreshAfterSkippedLiveState(
            "candidate-pid-stale"
        ))
        assertFalse(AcceptanceSnapshotReadinessWriteContract.shouldRefreshAfterSkippedLiveState(
            "candidate-activity-identity-stale"
        ))
    }

    @Test
    fun delayedReadyWriteCannotReplaceLatestNotReadyInvalidation() {
        val latestNotReady = marker(state = "not-ready", writeSequence = 19L)
        val delayedReady = marker(state = "ready", writeSequence = 18L)
        val result = AcceptanceSnapshotReadinessWriteContract.evaluate(delayedReady, latestNotReady, live())
        assertFalse(result.allowed)
        assertEquals("existing-write-sequence-is-newer-or-equal", result.reason)
    }

    @Test
    fun oldExpiryAndDelayedWriteCannotReplaceLatestMarker() {
        val oldMarker = marker(writeSequence = 8L, cacheRevision = 41L, payloadRevision = 41L)
        val latest = marker(writeSequence = 9L, cacheRevision = 42L, payloadRevision = 42L)
        assertFalse(AcceptanceSnapshotReadinessWriteContract.mayExpire(
            latest, oldMarker.processName, oldMarker.processInstanceId, oldMarker.pid,
            oldMarker.activityName, oldMarker.activityInstanceId, oldMarker.writeSequence,
            oldMarker.cacheRevision, oldMarker.cacheCapturedAtElapsedRealtimeMs, oldMarker.uiStateRevision,
            oldMarker.lifecycleGeneration, oldMarker.ownerStateSequence
        ))
        val delayed = AcceptanceSnapshotReadinessWriteContract.evaluate(
            oldMarker, latest, live(cacheRevision = 41L, cachePayloadRevision = 41L)
        )
        assertFalse(delayed.allowed)
        assertEquals("existing-write-sequence-is-newer-or-equal", delayed.reason)
    }

}
