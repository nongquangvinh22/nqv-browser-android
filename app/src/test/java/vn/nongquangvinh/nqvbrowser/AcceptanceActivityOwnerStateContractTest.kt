package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertTrue
import org.junit.Test

class AcceptanceActivityOwnerStateContractTest {
    private fun state(
        activityInstanceId: Int = 90517244,
        activityName: String = "MainActivity",
        processId: Int = 12141,
        processName: String = "vn.nongquangvinh.nqvbrowser",
        processInstanceId: String = "process-generation-1",
        lifecycleGeneration: Long = 7L,
        ownerStateSequence: Long = 12L,
        uiStateRevision: Long = 261L,
        activityResumed: Boolean = true,
        activityInBackground: Boolean = false,
        activityFinishing: Boolean = false,
        activityDestroyed: Boolean = false,
        activityWindowHasFocus: Boolean = true,
        activeTabId: String = "tab-current",
        pageKind: String = "website",
        pageUrl: String = "https://example.test/video",
        pageTitle: String = "Video",
        webViewInstanceId: Int = 7812,
        focusOwnerKind: String = "webview",
        focusOwnerInstanceId: Long = 7812L,
        focusOwnerHasFocus: Boolean = true,
        focusOwnerHasWindowFocus: Boolean = true,
        modalKinds: List<String> = emptyList(),
        modalInstanceIds: List<Long> = emptyList(),
        imeVisible: Boolean = false,
        addressInputHasFocus: Boolean = false,
        suggestionPopupVisible: Boolean = false,
        dockPageVisible: Boolean = false,
        activeTabNavigationGeneration: Long = 10L
    ) = AcceptanceActivityOwnerStateContract.Snapshot(
        activityInstanceId, activityName, processId, processName, processInstanceId,
        lifecycleGeneration, ownerStateSequence, uiStateRevision, activityResumed,
        activityInBackground, activityFinishing, activityDestroyed, activityWindowHasFocus,
        activeTabId, pageKind, pageUrl, pageTitle, webViewInstanceId,
        focusOwnerKind, focusOwnerInstanceId, focusOwnerHasFocus, focusOwnerHasWindowFocus,
        modalKinds, modalInstanceIds, imeVisible, addressInputHasFocus,
        suggestionPopupVisible, dockPageVisible, 1_628_798L
    ).copy(activeTabNavigationGeneration = activeTabNavigationGeneration)

    private fun failures(
        captured: AcceptanceActivityOwnerStateContract.Snapshot = state(),
        current: AcceptanceActivityOwnerStateContract.Snapshot? = state(),
        weakReferenceMatches: Boolean = true,
        currentRevision: Long = 261L
    ) = AcceptanceActivityOwnerStateContract.confirmationFailures(
        captured, current, weakReferenceMatches, currentRevision
    )

    @Test
    fun exactUnchangedOwnerAndPageCanConfirm() {
        assertTrue(failures().isEmpty())
    }

    @Test
    fun everyOwnerChangedSubconditionHasAnIndependentFailure() {
        val variants = listOf(
            state(activityInstanceId = 1) to "activity-instance-id-changed",
            state(activityName = "PrivateActivity") to "activity-name-changed",
            state(processId = 1) to "process-id-changed",
            state(processName = "other.process") to "process-name-changed",
            state(processInstanceId = "old-process") to "process-instance-id-changed",
            state(lifecycleGeneration = 9L, activeTabNavigationGeneration = 11L) to "lifecycle-generation-changed",
            state(activityResumed = false) to "activity-resumed-state-changed",
            state(activityInBackground = true) to "activity-no-longer-foreground",
            state(activityFinishing = true) to "activity-no-longer-foreground",
            state(activityDestroyed = true) to "activity-no-longer-foreground",
            state(uiStateRevision = 262L) to "ui-state-revision-changed",
            state(activeTabId = "different-tab") to "active-tab-identity-changed",
            state(pageKind = "home") to "page-kind-changed",
            state(pageUrl = "https://example.test/other") to "page-url-changed",
            state(pageTitle = "Other") to "page-title-changed",
            state(webViewInstanceId = 99) to "webview-instance-changed"
        )
        variants.forEach { (current, expected) ->
            assertTrue("missing $expected in ${failures(current = current)}", failures(current = current).contains(expected))
        }
        assertTrue(failures(weakReferenceMatches = false).contains("weak-reference-identity-mismatch"))
        assertTrue(failures(currentRevision = 262L).contains("ui-state-revision-changed"))
    }


    @Test
    fun readinessCommitRejectsAnyOwnerSnapshotSwapAfterValidation() {
        val captured = state()
        assertTrue(
            AcceptanceActivityOwnerStateContract.commitFailures(
                captured, captured, weakReferenceMatches = true
            ).isEmpty()
        )
        val paused = state(
            lifecycleGeneration = 8L,
            ownerStateSequence = 13L,
            activityResumed = false,
            activityInBackground = true,
            activityWindowHasFocus = false
        )
        val failures = AcceptanceActivityOwnerStateContract.commitFailures(
            captured, paused, weakReferenceMatches = true
        )
        assertTrue(failures.contains("lifecycle-generation-changed-before-commit"))
        assertTrue(failures.contains("foreground-state-changed-before-commit"))
        assertTrue(failures.contains("owner-state-sequence-changed-before-commit"))
    }

    @Test
    fun readinessCommitRejectsReferenceAndPageChangesWithoutBlockingMainLooper() {
        val captured = state()
        assertTrue(
            AcceptanceActivityOwnerStateContract.commitFailures(
                captured, state(), weakReferenceMatches = false
            ).contains("weak-reference-identity-changed-before-commit")
        )
        assertTrue(
            AcceptanceActivityOwnerStateContract.commitFailures(
                captured, state(pageUrl = "https://example.test/changed"),
                weakReferenceMatches = true
            ).contains("page-identity-changed-before-commit")
        )
    }
    @Test
    fun sameResumedActivityGenerationCanAdvanceWhileTabNavigationRemainsStable() {
        val captured = state(
            lifecycleGeneration = 10L,
            ownerStateSequence = 21L,
            activeTabNavigationGeneration = 10L
        )
        val resumed = state(
            lifecycleGeneration = 11L,
            ownerStateSequence = 22L,
            activeTabNavigationGeneration = 10L
        )
        val rebased = AcceptanceActivityOwnerStateContract.rebaseSameResumedActivityLifecycle(
            captured, resumed, weakReferenceMatches = true
        )
        assertTrue("same resumed Activity + same tab navigation must rebase", rebased != null)
        assertTrue(failures(captured, resumed).isEmpty())
        assertTrue(AcceptanceActivityOwnerStateContract.focusFailures(rebased!!, resumed).isEmpty())
        assertTrue(rebased.lifecycleGeneration == 11L)
        assertTrue(rebased.ownerStateSequence == 22L)
        assertTrue(rebased.activeTabNavigationGeneration == 10L)
    }

    @Test
    fun sameActivityOwnerSequenceCanAdvanceWithoutLifecycleChangeAndFocusStillFailsClosed() {
        val captured = state(
            lifecycleGeneration = 10L,
            ownerStateSequence = 21L,
            activeTabNavigationGeneration = 14L
        )
        val sequenceAdvanced = state(
            lifecycleGeneration = 10L,
            ownerStateSequence = 22L,
            activeTabNavigationGeneration = 14L
        )
        val rebased = AcceptanceActivityOwnerStateContract.rebaseSameResumedActivityLifecycle(
            captured, sequenceAdvanced, weakReferenceMatches = true
        )
        assertTrue("same Activity/process/tab may rebase a forward owner sequence", rebased != null)
        assertTrue(failures(captured, sequenceAdvanced).isEmpty())
        assertTrue(AcceptanceActivityOwnerStateContract.focusFailures(rebased!!, sequenceAdvanced).isEmpty())
        assertTrue(rebased.lifecycleGeneration == 10L)
        assertTrue(rebased.ownerStateSequence == 22L)
        assertTrue(rebased.activeTabNavigationGeneration == 14L)

        val focusChanged = sequenceAdvanced.copy(
            ownerStateSequence = 23L,
            focusOwnerHasFocus = false
        )
        val focusRebased = AcceptanceActivityOwnerStateContract.rebaseSameResumedActivityLifecycle(
            captured, focusChanged, weakReferenceMatches = true
        )
        assertTrue("same owner may be normalized before focus validation", focusRebased != null)
        assertTrue(
            "a real focus change must remain a snapshot failure",
            AcceptanceActivityOwnerStateContract.focusFailures(focusRebased!!, focusChanged)
                .contains("focus-owner-focus-state-changed")
        )
    }

    @Test
    fun lifecycleRebaseRejectsNonMonotonicOwnerSequenceEvenWhenActivityIsUnchanged() {
        val captured = state(lifecycleGeneration = 10L, ownerStateSequence = 21L)
        val regressed = state(lifecycleGeneration = 10L, ownerStateSequence = 20L)
        assertTrue(
            AcceptanceActivityOwnerStateContract.rebaseSameResumedActivityLifecycle(
                captured, regressed, weakReferenceMatches = true
            ) == null
        )
        val lifecycleWithoutSequence = state(lifecycleGeneration = 11L, ownerStateSequence = 21L)
        assertTrue(
            AcceptanceActivityOwnerStateContract.rebaseSameResumedActivityLifecycle(
                captured, lifecycleWithoutSequence, weakReferenceMatches = true
            ) == null
        )
    }

    @Test
    fun omniboxFocusAndImeShowHideRebaseOnlyTheCurrentInputFocusState() {
        val webView = state(
            ownerStateSequence = 40L,
            focusOwnerKind = "webview",
            focusOwnerInstanceId = 7812L,
            addressInputHasFocus = false,
            imeVisible = false
        )
        val address = state(
            ownerStateSequence = 41L,
            focusOwnerKind = "address",
            focusOwnerInstanceId = 9901L,
            addressInputHasFocus = true,
            imeVisible = false
        )
        val focusedAddress = AcceptanceActivityOwnerStateContract.rebaseSameResumedActivityLifecycle(
            webView, address, weakReferenceMatches = true
        )
        assertTrue("tapping the omnibox transfers focus from WebView to address", focusedAddress != null)
        assertTrue(AcceptanceActivityOwnerStateContract.focusFailures(focusedAddress!!, address).isEmpty())
        assertTrue(failures(webView, address).isEmpty())

        val imeShown = address.copy(
            ownerStateSequence = 43L,
            focusOwnerKind = "ime",
            imeVisible = true
        )
        val shown = AcceptanceActivityOwnerStateContract.rebaseSameResumedActivityLifecycle(
            address, imeShown, weakReferenceMatches = true
        )
        assertTrue("IME display keeps the same address EditText and Activity owner", shown != null)
        assertTrue(AcceptanceActivityOwnerStateContract.focusFailures(shown!!, imeShown).isEmpty())
        assertTrue(failures(address, imeShown).isEmpty())

        val imeHidden = imeShown.copy(
            ownerStateSequence = 44L,
            focusOwnerKind = "address",
            imeVisible = false
        )
        val hidden = AcceptanceActivityOwnerStateContract.rebaseSameResumedActivityLifecycle(
            imeShown, imeHidden, weakReferenceMatches = true
        )
        assertTrue("hiding IME while address retains focus is also valid", hidden != null)
        assertTrue(AcceptanceActivityOwnerStateContract.focusFailures(hidden!!, imeHidden).isEmpty())
    }

    @Test
    fun inputFocusRebaseRejectsUnrelatedRevisionModalAndInvalidFocusSignals() {
        val address = state(
            ownerStateSequence = 40L,
            focusOwnerKind = "address",
            focusOwnerInstanceId = 9901L,
            addressInputHasFocus = true,
            imeVisible = false
        )
        val ime = address.copy(
            ownerStateSequence = 41L,
            focusOwnerKind = "ime",
            imeVisible = true
        )
        val wrongRevision = ime.copy(uiStateRevision = address.uiStateRevision + 1L)
        assertTrue(
            "focus-only transitions must not move the browser UI revision",
            AcceptanceActivityOwnerStateContract.rebaseSameResumedActivityLifecycle(
                address, wrongRevision, weakReferenceMatches = true
            ) == null
        )
        val modal = ime.copy(
            focusOwnerKind = "modal",
            focusOwnerInstanceId = 9922L,
            modalKinds = listOf("tabs"),
            modalInstanceIds = listOf(9922L)
        )
        assertTrue(
            "a modal is not an IME/input-focus transition",
            AcceptanceActivityOwnerStateContract.rebaseSameResumedActivityLifecycle(
                address, modal, weakReferenceMatches = true
            ) == null
        )
        val lostWindow = ime.copy(activityWindowHasFocus = false)
        assertTrue(
            "input focus cannot rebase after Activity window focus is lost",
            AcceptanceActivityOwnerStateContract.rebaseSameResumedActivityLifecycle(
                address, lostWindow, weakReferenceMatches = true
            ) == null
        )
        val unfocusedIme = ime.copy(focusOwnerHasFocus = false)
        assertTrue(
            AcceptanceActivityOwnerStateContract.rebaseSameResumedActivityLifecycle(
                address, unfocusedIme, weakReferenceMatches = true
            ) == null
        )
    }

    @Test
    fun inputFocusRebaseStillRejectsActivityProcessAndTabIdentityChanges() {
        val address = state(
            ownerStateSequence = 40L,
            focusOwnerKind = "address",
            focusOwnerInstanceId = 9901L,
            addressInputHasFocus = true
        )
        val ime = address.copy(
            ownerStateSequence = 41L,
            focusOwnerKind = "ime",
            imeVisible = true
        )
        val wrongOwners = listOf(
            ime.copy(activityInstanceId = 1),
            ime.copy(processId = 1),
            ime.copy(processName = "other.process"),
            ime.copy(processInstanceId = "other-process"),
            ime.copy(activityResumed = false, activityInBackground = true),
            ime.copy(activeTabId = "other-tab"),
            ime.copy(activeTabNavigationGeneration = address.activeTabNavigationGeneration + 1L),
            ime.copy(pageUrl = "https://example.test/other"),
            ime.copy(webViewInstanceId = address.webViewInstanceId + 1)
        )
        wrongOwners.forEach { changed ->
            assertTrue(
                "input focus must not mask Activity/process/tab/page mutation: $changed",
                AcceptanceActivityOwnerStateContract.rebaseSameResumedActivityLifecycle(
                    address, changed, weakReferenceMatches = true
                ) == null
            )
        }
    }

    @Test
    fun lifecycleRebaseRejectsOwnerProcessTabBackgroundAndPublishChanges() {
        val captured = state(
            lifecycleGeneration = 10L,
            ownerStateSequence = 21L,
            activeTabNavigationGeneration = 10L
        )
        val resumed = state(
            lifecycleGeneration = 11L,
            ownerStateSequence = 22L,
            activeTabNavigationGeneration = 10L
        )
        val mustReject = listOf(
            state(activityInstanceId = 999, lifecycleGeneration = 11L, ownerStateSequence = 22L),
            state(processId = 999, lifecycleGeneration = 11L, ownerStateSequence = 22L),
            state(processName = "wrong.process", lifecycleGeneration = 11L, ownerStateSequence = 22L),
            state(processInstanceId = "wrong-process-instance", lifecycleGeneration = 11L, ownerStateSequence = 22L),
            state(activityResumed = false, activityInBackground = true, lifecycleGeneration = 11L, ownerStateSequence = 22L),
            state(activityInBackground = true, lifecycleGeneration = 11L, ownerStateSequence = 22L),
            state(activityFinishing = true, lifecycleGeneration = 11L, ownerStateSequence = 22L),
            state(activityDestroyed = true, lifecycleGeneration = 11L, ownerStateSequence = 22L),
            state(activeTabId = "tab-replaced", lifecycleGeneration = 11L, ownerStateSequence = 22L),
            state(activeTabNavigationGeneration = 11L, lifecycleGeneration = 11L, ownerStateSequence = 22L),
            state(pageUrl = "https://example.test/changed", lifecycleGeneration = 11L, ownerStateSequence = 22L),
            state(webViewInstanceId = 9911, lifecycleGeneration = 11L, ownerStateSequence = 22L),
            state(uiStateRevision = 262L, lifecycleGeneration = 11L, ownerStateSequence = 22L),
            state(lifecycleGeneration = 9L, ownerStateSequence = 22L)
        )
        mustReject.forEach { current ->
            assertTrue(
                "unexpected lifecycle rebase: current=$current",
                AcceptanceActivityOwnerStateContract.rebaseSameResumedActivityLifecycle(
                    captured, current, weakReferenceMatches = true
                ) == null
            )
        }
        assertTrue(
            AcceptanceActivityOwnerStateContract.rebaseSameResumedActivityLifecycle(
                captured, resumed, weakReferenceMatches = false
            ) == null
        )
    }

    @Test
    fun emulator1067SameOwnerFocusImeTransitionsReconcileAcrossBoundedAtomicWrites() {
        // #1067: readiness/cache revision 133, MainActivity 128825955, PID 24824.
        // Persisted sequence 98 was followed by sequence 99 with these exact changes.
        val persisted98 = state(
            activityInstanceId = 128825955,
            processId = 24824,
            processInstanceId = "02937a8d-cde5-4c31-a63e-aa4de934af1d",
            lifecycleGeneration = 3L,
            ownerStateSequence = 98L,
            uiStateRevision = 133L,
            activeTabId = "775bc084-fb76-4d2c-94ee-f932489d77d2",
            activeTabNavigationGeneration = 18L,
            focusOwnerKind = "address",
            focusOwnerInstanceId = 99001L,
            addressInputHasFocus = true,
            imeVisible = false
        )
        val ime99 = persisted98.copy(
            ownerStateSequence = 99L,
            focusOwnerKind = "ime",
            imeVisible = true,
            observedAtElapsedRealtimeMs = persisted98.observedAtElapsedRealtimeMs + 1L
        )
        val firstDecision = AcceptanceActivityOwnerStateContract.prepareForAtomicPublication(
            persisted98, ime99, weakReferenceMatches = true
        )
        assertTrue("address->IME transition at #1067 must be permitted: ${firstDecision.failures}", firstDecision.allowed)
        assertTrue(
            firstDecision.changedFields ==
                listOf("ownerStateSequence", "focusOwnerKind", "imeVisible")
        )
        assertTrue(
            AcceptanceActivityOwnerStateContract.focusFailures(firstDecision.normalized!!, ime99).isEmpty()
        )

        // Additional valid address/IME transitions arrive during successive repair writes.
        val address100 = ime99.copy(
            ownerStateSequence = 100L,
            focusOwnerKind = "address",
            imeVisible = false,
            observedAtElapsedRealtimeMs = ime99.observedAtElapsedRealtimeMs + 1L
        )
        val ime101 = address100.copy(
            ownerStateSequence = 101L,
            focusOwnerKind = "ime",
            imeVisible = true,
            observedAtElapsedRealtimeMs = address100.observedAtElapsedRealtimeMs + 1L
        )
        var normalized = persisted98
        var repairWrites = 0
        listOf(ime99, address100, ime101).forEach { observed ->
            val decision = AcceptanceActivityOwnerStateContract.prepareForAtomicPublication(
                normalized, observed, weakReferenceMatches = true
            )
            assertTrue("same-owner input-focus advance must rebase: $decision", decision.allowed)
            val next = decision.normalized ?: throw AssertionError("approved focus rebase returned no owner")
            assertTrue(AcceptanceActivityOwnerStateContract.focusFailures(next, observed).isEmpty())
            if (next.ownerStateSequence != normalized.ownerStateSequence) {
                assertTrue(repairWrites < AcceptanceActivityOwnerStateContract.MAX_ATOMIC_PUBLICATION_REBASE_WRITES)
                repairWrites += 1
            }
            normalized = next
        }
        assertTrue(repairWrites == 3)
        assertTrue(normalized.ownerStateSequence == 101L)
        assertTrue(
            AcceptanceActivityOwnerStateContract.prepareForAtomicPublication(
                normalized, ime101, weakReferenceMatches = true
            ).allowed
        )
    }

    @Test
    fun emulator1067RebaseRejectsOwnerModalDockFocusAndUnstableBeyondWriteLimit() {
        val persisted98 = state(
            activityInstanceId = 128825955,
            processId = 24824,
            processInstanceId = "02937a8d-cde5-4c31-a63e-aa4de934af1d",
            lifecycleGeneration = 3L,
            ownerStateSequence = 98L,
            uiStateRevision = 133L,
            activeTabId = "775bc084-fb76-4d2c-94ee-f932489d77d2",
            activeTabNavigationGeneration = 18L,
            focusOwnerKind = "address",
            focusOwnerInstanceId = 99001L,
            addressInputHasFocus = true
        )
        val ime99 = persisted98.copy(
            ownerStateSequence = 99L,
            focusOwnerKind = "ime",
            imeVisible = true
        )
        val invalidOwners = listOf(
            ime99.copy(activityInstanceId = 1),
            ime99.copy(processId = 1),
            ime99.copy(processInstanceId = "replacement-process"),
            ime99.copy(activeTabId = "replacement-tab"),
            ime99.copy(activeTabNavigationGeneration = 19L),
            ime99.copy(uiStateRevision = 134L),
            ime99.copy(
                focusOwnerKind = "modal",
                focusOwnerInstanceId = 99102L,
                activityWindowHasFocus = false,
                focusOwnerHasWindowFocus = false,
                modalKinds = listOf("settings"),
                modalInstanceIds = listOf(99102L)
            ),
            ime99.copy(dockPageVisible = true),
            ime99.copy(focusOwnerHasFocus = false),
            ime99.copy(focusOwnerHasWindowFocus = false)
        )
        invalidOwners.forEach { invalid ->
            val decision = AcceptanceActivityOwnerStateContract.prepareForAtomicPublication(
                persisted98, invalid, weakReferenceMatches = true
            )
            assertTrue("invalid owner/modal/dock/focus state must fail closed: $decision", !decision.allowed)
        }
        assertTrue(
            !AcceptanceActivityOwnerStateContract.prepareForAtomicPublication(
                persisted98, ime99, weakReferenceMatches = false
            ).allowed
        )

        // A fresh valid input-focus advance on every write consumes the finite budget.
        val unstableOwners = listOf(
            ime99,
            ime99.copy(ownerStateSequence = 100L, focusOwnerKind = "address", imeVisible = false),
            ime99.copy(ownerStateSequence = 101L, focusOwnerKind = "ime", imeVisible = true),
            ime99.copy(ownerStateSequence = 102L, focusOwnerKind = "address", imeVisible = false)
        )
        var expected = persisted98
        var writes = 0
        var failure: String? = null
        for (observed in unstableOwners) {
            val decision = AcceptanceActivityOwnerStateContract.prepareForAtomicPublication(
                expected, observed, weakReferenceMatches = true
            )
            assertTrue("only legitimate input-focus movement is admitted: $decision", decision.allowed)
            val next = decision.normalized ?: throw AssertionError("approved rebase returned no owner")
            if (next.ownerStateSequence != expected.ownerStateSequence) {
                if (writes >= AcceptanceActivityOwnerStateContract.MAX_ATOMIC_PUBLICATION_REBASE_WRITES) {
                    failure = "owner-state-did-not-stabilize-within-bounded-rebase"
                    break
                }
                writes += 1
                expected = next
            }
        }
        assertTrue(writes == AcceptanceActivityOwnerStateContract.MAX_ATOMIC_PUBLICATION_REBASE_WRITES)
        assertTrue(failure == "owner-state-did-not-stabilize-within-bounded-rebase")
    }

    @Test
    fun emulator1057SameOwnerSequenceAdvanceAfterAtomicWriteIsRebased() {
        // #1057: cache revision 311, Activity 15154103, PID 15890, lifecycle 3.
        // The AtomicFile read-back raced only owner sequence 443 -> 444.
        val captured = state(
            activityInstanceId = 15154103,
            processId = 15890,
            processInstanceId = "318303b1-2909-4474-8907-fdf58055fe52",
            lifecycleGeneration = 3L,
            ownerStateSequence = 443L,
            uiStateRevision = 262L,
            activeTabId = "be95b7cc-9974-4915-b22b-fd4f6eb3f982",
            activeTabNavigationGeneration = 6L,
            pageUrl = "https://nqv-fixture.test/browser-fixture.html",
            focusOwnerKind = "webview",
            focusOwnerInstanceId = 7812L
        )
        val observed = captured.copy(
            ownerStateSequence = 444L,
            observedAtElapsedRealtimeMs = captured.observedAtElapsedRealtimeMs + 1L
        )
        val decision = AcceptanceActivityOwnerStateContract.prepareForAtomicPublication(
            captured, observed, weakReferenceMatches = true
        )

        assertTrue("sequence-only owner swap must be normalized: \${decision.failures}", decision.allowed)
        assertTrue(decision.changedFields == listOf("ownerStateSequence"))
        assertTrue(decision.normalized?.activityInstanceId == 15154103)
        assertTrue(decision.normalized?.processId == 15890)
        assertTrue(decision.normalized?.lifecycleGeneration == 3L)
        assertTrue(decision.normalized?.ownerStateSequence == 444L)
        assertTrue(
            AcceptanceActivityOwnerStateContract.focusFailures(decision.normalized!!, observed).isEmpty()
        )
    }

    @Test
    fun emulator1057PublicationRebaseRejectsOwnerTabModalAndInvalidFocusChanges() {
        val captured = state(
            activityInstanceId = 15154103,
            processId = 15890,
            processInstanceId = "318303b1-2909-4474-8907-fdf58055fe52",
            lifecycleGeneration = 3L,
            ownerStateSequence = 443L,
            uiStateRevision = 262L,
            activeTabId = "be95b7cc-9974-4915-b22b-fd4f6eb3f982",
            activeTabNavigationGeneration = 6L,
            focusOwnerKind = "webview",
            focusOwnerInstanceId = 7812L
        )
        val rejected = listOf(
            captured.copy(ownerStateSequence = 444L, processId = 15891),
            captured.copy(ownerStateSequence = 444L, processInstanceId = "replaced-process"),
            captured.copy(ownerStateSequence = 444L, activityInstanceId = 15154104),
            captured.copy(ownerStateSequence = 444L, activeTabId = "replaced-tab"),
            captured.copy(ownerStateSequence = 444L, activeTabNavigationGeneration = 7L),
            captured.copy(
                ownerStateSequence = 444L,
                focusOwnerKind = "modal",
                focusOwnerInstanceId = 9922L,
                activityWindowHasFocus = false,
                modalKinds = listOf("tabs"),
                modalInstanceIds = listOf(9922L)
            ),
            captured.copy(ownerStateSequence = 444L, focusOwnerHasFocus = false),
            captured.copy(ownerStateSequence = 444L, focusOwnerHasWindowFocus = false)
        )
        rejected.forEach { observed ->
            val decision = AcceptanceActivityOwnerStateContract.prepareForAtomicPublication(
                captured, observed, weakReferenceMatches = true
            )
            assertTrue(
                "owner/focus/modal change must fail closed: observed=$observed decision=$decision",
                !decision.allowed
            )
        }
        val missingWeakReference = AcceptanceActivityOwnerStateContract.prepareForAtomicPublication(
            captured, captured.copy(ownerStateSequence = 444L), weakReferenceMatches = false
        )
        assertTrue(!missingWeakReference.allowed)
    }

    @Test
    fun genuineBackgroundFinishingAndDestroyedStatesRemainRejected() {
        assertTrue(failures(current = state(activityResumed = false, activityInBackground = true))
            .contains("activity-no-longer-foreground"))
        assertTrue(failures(current = state(activityFinishing = true))
            .contains("activity-no-longer-foreground"))
        assertTrue(failures(current = state(activityDestroyed = true))
            .contains("activity-no-longer-foreground"))
    }

    @Test
    fun focusModalAndImeDifferencesAreSnapshotInvalidNotOwnerChanged() {
        val captured = state()
        val modal = state(
            activityWindowHasFocus = false,
            focusOwnerKind = "modal",
            focusOwnerInstanceId = 944L,
            modalKinds = listOf("tabs"),
            modalInstanceIds = listOf(944L)
        )
        assertTrue(failures(captured, modal).isEmpty())
        val focusFailures = AcceptanceActivityOwnerStateContract.focusFailures(captured, modal)
        assertTrue(focusFailures.contains("activity-window-focus-changed"))
        assertTrue(focusFailures.contains("focus-owner-kind-changed"))
        assertTrue(focusFailures.contains("modal-identity-state-changed"))

        val ime = state(
            focusOwnerKind = "ime",
            focusOwnerInstanceId = 955L,
            imeVisible = true,
            addressInputHasFocus = true
        )
        assertTrue(failures(captured, ime).isEmpty())
        assertTrue(AcceptanceActivityOwnerStateContract.focusFailures(captured, ime).contains("ime-visibility-changed"))
    }

    @Test
    fun focusOwnerAndModalMustRemainExactlyIdenticalForPayloadConfirmation() {
        val captured = state(
            focusOwnerKind = "modal", focusOwnerInstanceId = 91L,
            modalKinds = listOf("tabs"), modalInstanceIds = listOf(91L)
        )
        val current = state(
            focusOwnerKind = "modal", focusOwnerInstanceId = 92L,
            modalKinds = listOf("tabs"), modalInstanceIds = listOf(92L)
        )
        val invalid = AcceptanceActivityOwnerStateContract.focusFailures(captured, current)
        assertTrue(invalid.contains("focus-owner-instance-changed"))
        assertTrue(invalid.contains("modal-identity-state-changed"))
    }
}
