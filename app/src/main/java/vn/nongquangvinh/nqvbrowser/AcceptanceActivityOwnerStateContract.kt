package vn.nongquangvinh.nqvbrowser

/**
 * One immutable snapshot of the acceptance owner, published only from MainActivity's
 * main-thread lifecycle/UI boundary. Receiver and evidence-IO threads consume this
 * value and never sample Activity flags, active tabs, Views or WebViews directly.
 *
 * Activity lifecycleGeneration and activeTabNavigationGeneration are different clocks:
 * a pause/resume advances the former without implying a tab navigation.
 */
internal object AcceptanceActivityOwnerStateContract {
    const val MAX_ATOMIC_PUBLICATION_REBASE_WRITES = 3

    data class Snapshot(
        val activityInstanceId: Int,
        val activityName: String,
        val processId: Int,
        val processName: String,
        val processInstanceId: String,
        val lifecycleGeneration: Long,
        val ownerStateSequence: Long,
        val uiStateRevision: Long,
        val activityResumed: Boolean,
        val activityInBackground: Boolean,
        val activityFinishing: Boolean,
        val activityDestroyed: Boolean,
        val activityWindowHasFocus: Boolean,
        val activeTabId: String,
        val pageKind: String,
        val pageUrl: String,
        val pageTitle: String,
        val webViewInstanceId: Int,
        val focusOwnerKind: String,
        val focusOwnerInstanceId: Long,
        val focusOwnerHasFocus: Boolean,
        val focusOwnerHasWindowFocus: Boolean,
        val modalKinds: List<String>,
        val modalInstanceIds: List<Long>,
        val imeVisible: Boolean,
        val addressInputHasFocus: Boolean,
        val suggestionPopupVisible: Boolean,
        val dockPageVisible: Boolean,
        val observedAtElapsedRealtimeMs: Long,
        val activeTabNavigationGeneration: Long = -1L
    ) {
        val activityForeground: Boolean
            get() = activityResumed && !activityInBackground && !activityFinishing && !activityDestroyed
    }

    fun currentOwnerFailures(
        state: Snapshot?,
        expectedActivityInstanceId: Int,
        expectedActivityName: String,
        expectedProcessId: Int,
        expectedProcessName: String,
        expectedProcessInstanceId: String,
        expectedLifecycleGeneration: Long,
        expectedUiStateRevision: Long,
        expectedActiveTabId: String,
        weakReferenceMatches: Boolean
    ): List<String> {
        val failures = ArrayList<String>()
        if (state == null) return listOf("owner-state-missing")
        if (!weakReferenceMatches) failures += "weak-reference-identity-mismatch"
        if (state.activityInstanceId != expectedActivityInstanceId) failures += "activity-instance-id-mismatch"
        if (state.activityName != expectedActivityName) failures += "activity-name-mismatch"
        if (state.processId != expectedProcessId) failures += "process-id-mismatch"
        if (state.processName != expectedProcessName) failures += "process-name-mismatch"
        if (state.processInstanceId != expectedProcessInstanceId) failures += "process-instance-id-mismatch"
        if (state.lifecycleGeneration != expectedLifecycleGeneration) failures += "lifecycle-generation-mismatch"
        if (state.uiStateRevision != expectedUiStateRevision) failures += "ui-state-revision-mismatch"
        if (state.activeTabId != expectedActiveTabId) failures += "active-tab-identity-mismatch"
        if (state.ownerStateSequence <= 0L) failures += "owner-state-sequence-missing"
        if (!state.activityResumed) failures += "activity-not-resumed"
        if (state.activityInBackground) failures += "activity-in-background"
        if (state.activityFinishing) failures += "activity-finishing"
        if (state.activityDestroyed) failures += "activity-destroyed"
        return failures
    }

    /**
     * Rebind only the Activity epoch/owner sequence when the same foreground Activity,
     * process, UI revision, tab navigation, page and WebView remain current. A resume may
     * advance lifecycleGeneration; a same-epoch owner publication may advance only the
     * monotonic ownerStateSequence. Both clocks are normalized together in the returned
     * immutable copy, while focus/modal/IME differences remain independently validated.
     *
     * Background, replaced Activity/process, changed tab/navigation/page/WebView/revision,
     * regressed lifecycle generation or non-monotonic owner sequence fails closed.
     */
    /**
     * The Activity still owns the foreground browser surface when focus moves between
     * the WebView, the address EditText and the IME. Those transitions are owner-state
     * updates, not changes to the browser page/UI revision.
     */
    private fun isValidInputFocusState(state: Snapshot): Boolean {
        if (!state.activityForeground || !state.activityWindowHasFocus ||
            state.focusOwnerInstanceId <= 0L ||
            !state.focusOwnerHasFocus || !state.focusOwnerHasWindowFocus
        ) return false
        if (state.modalKinds.isNotEmpty() || state.modalInstanceIds.isNotEmpty() ||
            state.suggestionPopupVisible || state.dockPageVisible
        ) return false
        return when (state.focusOwnerKind) {
            "webview" -> !state.addressInputHasFocus && !state.imeVisible &&
                state.focusOwnerInstanceId ==
                    (state.webViewInstanceId.toLong() and 0xffffffffL).coerceAtLeast(1L)
            "address" -> state.addressInputHasFocus && !state.imeVisible
            "ime" -> state.addressInputHasFocus && state.imeVisible
            else -> false
        }
    }

    private fun isAllowedInputFocusTransition(
        captured: Snapshot,
        current: Snapshot
    ): Boolean {
        val capturedIsInputOwner =
            captured.focusOwnerKind == "address" || captured.focusOwnerKind == "ime"
        val currentIsInputOwner =
            current.focusOwnerKind == "address" || current.focusOwnerKind == "ime"
        if (!capturedIsInputOwner && !currentIsInputOwner) return false
        if (!isValidInputFocusState(captured) || !isValidInputFocusState(current)) return false
        if (captured.activityWindowHasFocus != current.activityWindowHasFocus ||
            captured.uiStateRevision != current.uiStateRevision
        ) return false
        // Address <-> IME is one EditText owner. WebView <-> address is a legitimate
        // focused-View identity change when the user taps or leaves the omnibox.
        if (capturedIsInputOwner && currentIsInputOwner &&
            captured.focusOwnerInstanceId != current.focusOwnerInstanceId
        ) return false
        return captured.focusOwnerKind != current.focusOwnerKind ||
            captured.focusOwnerInstanceId != current.focusOwnerInstanceId ||
            captured.focusOwnerHasFocus != current.focusOwnerHasFocus ||
            captured.focusOwnerHasWindowFocus != current.focusOwnerHasWindowFocus ||
            captured.imeVisible != current.imeVisible ||
            captured.addressInputHasFocus != current.addressInputHasFocus
    }

    /**
     * Rebase compares focus-owner identity, not transient validity signals.
     * Android may report the same focused View as unfocused while its identity
     * remains current. focusFailures() validates those signals after sequence
     * normalization; window, modal, suggestion and dock changes remain distinct.
     */
    private fun hasSameFocusState(first: Snapshot, second: Snapshot): Boolean =
        first.activityWindowHasFocus == second.activityWindowHasFocus &&
            first.focusOwnerKind == second.focusOwnerKind &&
            first.focusOwnerInstanceId == second.focusOwnerInstanceId &&
            first.modalKinds == second.modalKinds &&
            first.modalInstanceIds == second.modalInstanceIds &&
            first.suggestionPopupVisible == second.suggestionPopupVisible &&
            first.dockPageVisible == second.dockPageVisible

    fun rebaseSameResumedActivityLifecycle(
        captured: Snapshot,
        current: Snapshot?,
        weakReferenceMatches: Boolean
    ): Snapshot? {
        if (current == null || !weakReferenceMatches) return null
        if (captured.lifecycleGeneration < 0L ||
            current.lifecycleGeneration < captured.lifecycleGeneration
        ) return null
        if (captured.ownerStateSequence <= 0L ||
            current.ownerStateSequence < captured.ownerStateSequence
        ) return null
        val lifecycleAdvanced = current.lifecycleGeneration > captured.lifecycleGeneration
        val ownerSequenceAdvanced = current.ownerStateSequence > captured.ownerStateSequence

        if (captured.activityInstanceId <= 0 ||
            current.activityInstanceId != captured.activityInstanceId ||
            current.activityName != captured.activityName
        ) return null
        if (captured.processId <= 0 || current.processId != captured.processId ||
            current.processName != captured.processName ||
            captured.processInstanceId.isBlank() ||
            current.processInstanceId != captured.processInstanceId
        ) return null
        if (!captured.activityForeground || !current.activityForeground) return null
        if (captured.uiStateRevision <= 0L ||
            current.uiStateRevision != captured.uiStateRevision
        ) return null
        val inputFocusTransition = isAllowedInputFocusTransition(captured, current)
        if (!hasSameFocusState(captured, current) && !inputFocusTransition) return null
        // A lifecycle or approved input-focus transition must publish a newer owner
        // sequence in the same immutable owner snapshot.
        if ((lifecycleAdvanced || inputFocusTransition) && !ownerSequenceAdvanced) return null
        if (captured.activeTabId.isBlank() || current.activeTabId != captured.activeTabId) return null
        if (captured.activeTabNavigationGeneration < 0L ||
            current.activeTabNavigationGeneration != captured.activeTabNavigationGeneration
        ) return null
        if (current.pageKind != captured.pageKind ||
            current.pageUrl != captured.pageUrl ||
            current.pageTitle != captured.pageTitle ||
            current.webViewInstanceId != captured.webViewInstanceId
        ) return null

        if (!lifecycleAdvanced && !ownerSequenceAdvanced) return captured
        // A valid address/IME transition adopts its new focus owner. For an unchanged
        // owner whose focus flags changed, retain the captured flags so the dedicated
        // focus validator reports the real snapshot failure instead of hiding it.
        // Every successful rebase adopts the current sample timestamp so independent
        // cache generations normalize to the same immutable owner value.
        val normalizedFocusState = if (inputFocusTransition) current else captured
        return captured.copy(
            lifecycleGeneration = current.lifecycleGeneration,
            ownerStateSequence = current.ownerStateSequence,
            uiStateRevision = current.uiStateRevision,
            observedAtElapsedRealtimeMs = current.observedAtElapsedRealtimeMs,
            activityWindowHasFocus = normalizedFocusState.activityWindowHasFocus,
            focusOwnerKind = normalizedFocusState.focusOwnerKind,
            focusOwnerInstanceId = normalizedFocusState.focusOwnerInstanceId,
            focusOwnerHasFocus = normalizedFocusState.focusOwnerHasFocus,
            focusOwnerHasWindowFocus = normalizedFocusState.focusOwnerHasWindowFocus,
            modalKinds = normalizedFocusState.modalKinds,
            modalInstanceIds = normalizedFocusState.modalInstanceIds,
            imeVisible = normalizedFocusState.imeVisible,
            addressInputHasFocus = normalizedFocusState.addressInputHasFocus,
            suggestionPopupVisible = normalizedFocusState.suggestionPopupVisible,
            dockPageVisible = normalizedFocusState.dockPageVisible
        )
    }

    data class PublicationRebaseDecision(
        val normalized: Snapshot?,
        val changedFields: List<String>,
        val failures: List<String>
    ) {
        val allowed: Boolean
            get() = normalized != null && failures.isEmpty()
    }

    /**
     * Describe every state dimension that can advance the immutable owner reference.
     * observedAtElapsedRealtimeMs is intentionally excluded: sampling time alone is not
     * an owner change. These names are also emitted in publish-race diagnostics.
     */
    fun changedFields(captured: Snapshot, current: Snapshot?): List<String> {
        if (current == null) return listOf("ownerState")
        val changed = ArrayList<String>()
        if (captured.activityInstanceId != current.activityInstanceId) changed += "activityInstanceId"
        if (captured.activityName != current.activityName) changed += "activityName"
        if (captured.processId != current.processId) changed += "processId"
        if (captured.processName != current.processName) changed += "processName"
        if (captured.processInstanceId != current.processInstanceId) changed += "processInstanceId"
        if (captured.lifecycleGeneration != current.lifecycleGeneration) changed += "lifecycleGeneration"
        if (captured.ownerStateSequence != current.ownerStateSequence) changed += "ownerStateSequence"
        if (captured.uiStateRevision != current.uiStateRevision) changed += "uiStateRevision"
        if (captured.activityResumed != current.activityResumed) changed += "activityResumed"
        if (captured.activityInBackground != current.activityInBackground) changed += "activityInBackground"
        if (captured.activityFinishing != current.activityFinishing) changed += "activityFinishing"
        if (captured.activityDestroyed != current.activityDestroyed) changed += "activityDestroyed"
        if (captured.activityWindowHasFocus != current.activityWindowHasFocus) changed += "activityWindowHasFocus"
        if (captured.activeTabId != current.activeTabId) changed += "activeTabId"
        if (captured.activeTabNavigationGeneration != current.activeTabNavigationGeneration) {
            changed += "activeTabNavigationGeneration"
        }
        if (captured.pageKind != current.pageKind) changed += "pageKind"
        if (captured.pageUrl != current.pageUrl) changed += "pageUrl"
        if (captured.pageTitle != current.pageTitle) changed += "pageTitle"
        if (captured.webViewInstanceId != current.webViewInstanceId) changed += "webViewInstanceId"
        if (captured.focusOwnerKind != current.focusOwnerKind) changed += "focusOwnerKind"
        if (captured.focusOwnerInstanceId != current.focusOwnerInstanceId) changed += "focusOwnerInstanceId"
        if (captured.focusOwnerHasFocus != current.focusOwnerHasFocus) changed += "focusOwnerHasFocus"
        if (captured.focusOwnerHasWindowFocus != current.focusOwnerHasWindowFocus) changed += "focusOwnerHasWindowFocus"
        if (captured.modalKinds != current.modalKinds) changed += "modalKinds"
        if (captured.modalInstanceIds != current.modalInstanceIds) changed += "modalInstanceIds"
        if (captured.imeVisible != current.imeVisible) changed += "imeVisible"
        if (captured.addressInputHasFocus != current.addressInputHasFocus) changed += "addressInputHasFocus"
        if (captured.suggestionPopupVisible != current.suggestionPopupVisible) changed += "suggestionPopupVisible"
        if (captured.dockPageVisible != current.dockPageVisible) changed += "dockPageVisible"
        return changed
    }

    /**
     * Reconcile an owner-state publication that raced an AtomicFile write. A forward
     * sequence alone is not OWNER_CHANGED: normalize it only through the existing strict
     * same-Activity/process/tab/page/revision and focus-identity contract, then re-run
     * focusFailures so transiently invalid focus flags are never hidden.
     */
    fun prepareForAtomicPublication(
        captured: Snapshot,
        current: Snapshot?,
        weakReferenceMatches: Boolean
    ): PublicationRebaseDecision {
        val changed = changedFields(captured, current)
        if (current == null) {
            return PublicationRebaseDecision(
                null, changed, listOf("owner-state-missing-after-atomic-write")
            )
        }
        val normalized = rebaseSameResumedActivityLifecycle(
            captured, current, weakReferenceMatches
        ) ?: return PublicationRebaseDecision(
            null, changed, listOf("owner-identity-or-focus-structure-changed")
        )
        val focusProblems = focusFailures(normalized, current)
        if (focusProblems.isNotEmpty()) {
            return PublicationRebaseDecision(null, changed, focusProblems)
        }
        return PublicationRebaseDecision(normalized, changed, emptyList())
    }

    /**
     * OWNER_CHANGED is limited to Activity/process/lifecycle/tab/page/revision identity.
     * Focus, modal and IME differences are deliberately classified separately as
     * SNAPSHOT_INVALID by focusFailures().
     */
    fun confirmationFailures(
        captured: Snapshot,
        current: Snapshot?,
        weakReferenceMatches: Boolean,
        currentUiStateRevision: Long
    ): List<String> {
        val failures = ArrayList<String>()
        if (current == null) return listOf("owner-state-missing-at-confirm")
        if (!weakReferenceMatches) failures += "weak-reference-identity-mismatch"
        val normalized = rebaseSameResumedActivityLifecycle(
            captured, current, weakReferenceMatches
        ) ?: captured
        if (current.activityInstanceId != normalized.activityInstanceId) failures += "activity-instance-id-changed"
        if (current.activityName != normalized.activityName) failures += "activity-name-changed"
        if (current.processId != normalized.processId) failures += "process-id-changed"
        if (current.processName != normalized.processName) failures += "process-name-changed"
        if (current.processInstanceId != normalized.processInstanceId) failures += "process-instance-id-changed"
        if (current.lifecycleGeneration != normalized.lifecycleGeneration) failures += "lifecycle-generation-changed"
        if (current.activityResumed != captured.activityResumed || !current.activityResumed) {
            failures += "activity-resumed-state-changed"
        }
        if (!current.activityForeground) failures += "activity-no-longer-foreground"
        if (currentUiStateRevision != normalized.uiStateRevision ||
            current.uiStateRevision != normalized.uiStateRevision
        ) failures += "ui-state-revision-changed"
        if (current.activeTabId != captured.activeTabId) failures += "active-tab-identity-changed"
        if (current.activeTabNavigationGeneration != captured.activeTabNavigationGeneration) {
            failures += "active-tab-navigation-generation-changed"
        }
        if (current.pageKind != captured.pageKind) failures += "page-kind-changed"
        if (current.pageUrl != captured.pageUrl) failures += "page-url-changed"
        if (current.pageTitle != captured.pageTitle) failures += "page-title-changed"
        if (current.webViewInstanceId != captured.webViewInstanceId) failures += "webview-instance-changed"
        return failures
    }

    /**
     * A readiness file is committed only while the exact immutable owner snapshot
     * used for validation is still current. Object identity closes the read/validate/write
     * window without blocking Main Looper on disk I/O.
     */
    fun commitFailures(
        captured: Snapshot?,
        current: Snapshot?,
        weakReferenceMatches: Boolean
    ): List<String> {
        if (captured == null) return listOf("owner-state-capture-missing-before-commit")
        if (!weakReferenceMatches) return listOf("weak-reference-identity-changed-before-commit")
        if (current == null) return listOf("owner-state-missing-before-commit")
        if (current !== captured) {
            val failures = ArrayList<String>()
            if (current.activityInstanceId != captured.activityInstanceId) failures += "activity-instance-changed-before-commit"
            if (current.processId != captured.processId) failures += "process-id-changed-before-commit"
            if (current.processInstanceId != captured.processInstanceId) failures += "process-instance-changed-before-commit"
            if (current.lifecycleGeneration != captured.lifecycleGeneration) failures += "lifecycle-generation-changed-before-commit"
            if (current.ownerStateSequence != captured.ownerStateSequence) failures += "owner-state-sequence-changed-before-commit"
            if (current.activityResumed != captured.activityResumed ||
                current.activityInBackground != captured.activityInBackground ||
                current.activityFinishing != captured.activityFinishing ||
                current.activityDestroyed != captured.activityDestroyed
            ) failures += "foreground-state-changed-before-commit"
            if (current.uiStateRevision != captured.uiStateRevision) failures += "ui-state-revision-changed-before-commit"
            if (current.activeTabId != captured.activeTabId ||
                current.activeTabNavigationGeneration != captured.activeTabNavigationGeneration
            ) failures += "active-tab-changed-before-commit"
            if (current.pageKind != captured.pageKind || current.pageUrl != captured.pageUrl ||
                current.pageTitle != captured.pageTitle || current.webViewInstanceId != captured.webViewInstanceId
            ) failures += "page-identity-changed-before-commit"
            if (current.focusOwnerKind != captured.focusOwnerKind ||
                current.focusOwnerInstanceId != captured.focusOwnerInstanceId ||
                current.modalKinds != captured.modalKinds ||
                current.modalInstanceIds != captured.modalInstanceIds ||
                current.imeVisible != captured.imeVisible
            ) failures += "focus-modal-ime-changed-before-commit"
            if (failures.isEmpty()) failures += "owner-state-reference-changed-before-commit"
            return failures
        }
        return emptyList()
    }

    /** Focus/modal/IME differences invalidate the captured payload, never its owner identity. */
    fun focusFailures(captured: Snapshot, current: Snapshot?): List<String> {
        if (current == null) return listOf("focus-owner-state-missing-at-confirm")
        val failures = ArrayList<String>()
        if (current.ownerStateSequence != captured.ownerStateSequence) failures += "owner-state-sequence-changed"
        if (current.activityWindowHasFocus != captured.activityWindowHasFocus) failures += "activity-window-focus-changed"
        if (current.focusOwnerKind != captured.focusOwnerKind) failures += "focus-owner-kind-changed"
        if (current.focusOwnerInstanceId != captured.focusOwnerInstanceId) failures += "focus-owner-instance-changed"
        if (current.focusOwnerHasFocus != captured.focusOwnerHasFocus) failures += "focus-owner-focus-state-changed"
        if (current.focusOwnerHasWindowFocus != captured.focusOwnerHasWindowFocus) failures += "focus-owner-window-state-changed"
        if (current.modalKinds != captured.modalKinds || current.modalInstanceIds != captured.modalInstanceIds) {
            failures += "modal-identity-state-changed"
        }
        if (current.imeVisible != captured.imeVisible) failures += "ime-visibility-changed"
        if (current.addressInputHasFocus != captured.addressInputHasFocus) failures += "address-focus-changed"
        if (current.suggestionPopupVisible != captured.suggestionPopupVisible) failures += "suggestion-popup-state-changed"
        if (current.dockPageVisible != captured.dockPageVisible) failures += "dock-page-state-changed"
        return failures
    }
}
