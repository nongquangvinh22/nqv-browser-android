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
        dockPageVisible: Boolean = false
    ) = AcceptanceActivityOwnerStateContract.Snapshot(
        activityInstanceId, activityName, processId, processName, processInstanceId,
        lifecycleGeneration, ownerStateSequence, uiStateRevision, activityResumed,
        activityInBackground, activityFinishing, activityDestroyed, activityWindowHasFocus,
        activeTabId, pageKind, pageUrl, pageTitle, webViewInstanceId,
        focusOwnerKind, focusOwnerInstanceId, focusOwnerHasFocus, focusOwnerHasWindowFocus,
        modalKinds, modalInstanceIds, imeVisible, addressInputHasFocus,
        suggestionPopupVisible, dockPageVisible, 1_628_798L
    )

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
            state(lifecycleGeneration = 9L) to "lifecycle-generation-changed",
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
    fun pauseThenResumeSameActivityCannotResurrectCapturedOwnerGeneration() {
        val captured = state(lifecycleGeneration = 7L, ownerStateSequence = 12L)
        // Same PID and Activity identity, but onPause + onResume advanced lifecycle generation.
        val resumed = state(lifecycleGeneration = 9L, ownerStateSequence = 15L)
        assertTrue(failures(captured, resumed).contains("lifecycle-generation-changed"))
        assertTrue(AcceptanceActivityOwnerStateContract.focusFailures(captured, resumed)
            .contains("owner-state-sequence-changed"))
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
