package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class NavigationSnapshotRevisionAdvanceContractTest {
    private val requestId = "nqv-live-navigation-cache"
    private val maxAgeMs = 15_000L

    private fun owner(
        activityInstanceId: Int = 9805475,
        processId: Int = 24688,
        processInstanceId: String = "6515c79d-c976-4091-b1cc-99a4c8081823",
        lifecycleGeneration: Long = 12L,
        ownerStateSequence: Long = 70L,
        uiStateRevision: Long = 18L,
        activityWindowHasFocus: Boolean = true,
        activeTabId: String = "tab-normal-1",
        pageKind: String = "website",
        pageUrl: String = "https://example.test/watch",
        pageTitle: String = "Example",
        webViewInstanceId: Int = 44821,
        focusOwnerKind: String = "webview",
        focusOwnerInstanceId: Long = 44821L,
        focusOwnerHasFocus: Boolean = true,
        focusOwnerHasWindowFocus: Boolean = true,
        modalKinds: List<String> = emptyList(),
        modalInstanceIds: List<Long> = emptyList(),
        imeVisible: Boolean = false,
        addressInputHasFocus: Boolean = false,
        suggestionPopupVisible: Boolean = false,
        dockPageVisible: Boolean = false,
        observedAt: Long = 1_000L
    ) = AcceptanceActivityOwnerStateContract.Snapshot(
        activityInstanceId = activityInstanceId,
        activityName = "MainActivity",
        processId = processId,
        processName = "vn.nongquangvinh.nqvbrowser",
        processInstanceId = processInstanceId,
        lifecycleGeneration = lifecycleGeneration,
        ownerStateSequence = ownerStateSequence,
        uiStateRevision = uiStateRevision,
        activityResumed = true,
        activityInBackground = false,
        activityFinishing = false,
        activityDestroyed = false,
        activityWindowHasFocus = activityWindowHasFocus,
        activeTabId = activeTabId,
        pageKind = pageKind,
        pageUrl = pageUrl,
        pageTitle = pageTitle,
        webViewInstanceId = webViewInstanceId,
        focusOwnerKind = focusOwnerKind,
        focusOwnerInstanceId = focusOwnerInstanceId,
        focusOwnerHasFocus = focusOwnerHasFocus,
        focusOwnerHasWindowFocus = focusOwnerHasWindowFocus,
        modalKinds = modalKinds,
        modalInstanceIds = modalInstanceIds,
        imeVisible = imeVisible,
        addressInputHasFocus = addressInputHasFocus,
        suggestionPopupVisible = suggestionPopupVisible,
        dockPageVisible = dockPageVisible,
        observedAtElapsedRealtimeMs = observedAt,
        activeTabNavigationGeneration = 5L
    )

    private fun cache(
        revision: Long,
        cacheOwner: AcceptanceActivityOwnerStateContract.Snapshot = owner(),
        request: String = requestId,
        ready: Boolean = true,
        privateMode: Boolean = false,
        payloadRevision: Long = revision,
        capturedAt: Long = 1_000L
    ) = NavigationSnapshotRevisionAdvanceContract.CacheVersion(
        requestId = request,
        ready = ready,
        privateMode = privateMode,
        revision = revision,
        payloadRevision = payloadRevision,
        capturedAtElapsedRealtimeMs = capturedAt,
        owner = cacheOwner
    )

    private fun evaluate(
        captured: NavigationSnapshotRevisionAdvanceContract.CacheVersion = cache(9L),
        current: NavigationSnapshotRevisionAdvanceContract.CacheVersion = cache(
            10L, cacheOwner = owner(ownerStateSequence = 71L, observedAt = 1_050L),
            capturedAt = 1_050L
        ),
        liveOwner: AcceptanceActivityOwnerStateContract.Snapshot =
            owner(ownerStateSequence = 71L, observedAt = 1_050L),
        cacheTextMatchesCandidate: Boolean = false,
        now: Long = 1_100L
    ) = NavigationSnapshotRevisionAdvanceContract.evaluate(
        captured = captured,
        current = current,
        expectedCacheRequestId = requestId,
        currentOwner = liveOwner,
        nowElapsedRealtimeMs = now,
        maxCacheAgeMs = maxAgeMs,
        cacheTextMatchesCandidate = cacheTextMatchesCandidate
    )

    @Test
    fun exactRevisionNineToTenSameOwnerIsCoalesced() {
        val decision = evaluate()
        assertTrue("same owner rev9->rev10 must be coalesced: $decision", decision.allowed)
        assertTrue(decision.revisionAdvanced)
        assertEquals("same-owner-cache-revision-advanced", decision.reason)
        assertFalse(decision.ownerChanged)
    }

    @Test
    fun sameRevisionReplacementWithoutMatchingSourcePayloadFailsClosed() {
        val result = evaluate(
            captured = cache(9L),
            current = cache(
                9L,
                cacheOwner = owner(ownerStateSequence = 71L, observedAt = 1_050L)
            ),
            cacheTextMatchesCandidate = false
        )
        assertFalse(result.allowed)
        assertEquals("cache-payload-replaced-without-revision", result.reason)
    }

    @Test
    fun activityProcessTabPageAndUiMutationsRemainFailClosed() {
        val candidates = listOf(
            owner(activityInstanceId = 9988, ownerStateSequence = 71L),
            owner(processId = 12, ownerStateSequence = 71L),
            owner(processInstanceId = "replacement-process", ownerStateSequence = 71L),
            owner(lifecycleGeneration = 13L, ownerStateSequence = 71L),
            owner(activeTabId = "tab-normal-2", ownerStateSequence = 71L),
            owner(pageKind = "home", pageUrl = "nqv://home", ownerStateSequence = 71L),
            owner(pageUrl = "https://example.test/changed", ownerStateSequence = 71L),
            owner(pageTitle = "Changed title", ownerStateSequence = 71L),
            owner(webViewInstanceId = 991, ownerStateSequence = 71L),
            owner(uiStateRevision = 19L, ownerStateSequence = 71L)
        )
        candidates.forEach { changed ->
            val result = evaluate(
                current = cache(10L, cacheOwner = changed, capturedAt = 1_050L),
                liveOwner = changed
            )
            assertFalse("real owner mutation was coalesced: $changed / $result", result.allowed)
            assertTrue("identity/UI mutation was not classified: $result", result.ownerChanged)
        }
    }

    @Test
    fun approvedAddressAndImeFocusTransitionsCoalesceForSameOwner() {
        // Reproduce the observed same-owner cache transition: revision 265 -> 266
        // while the same Activity/process/tab/page moves focus from WebView to address.
        val webViewOwner = owner(ownerStateSequence = 70L, observedAt = 1_000L)
        val focusedAddress = webViewOwner.copy(
            ownerStateSequence = 71L,
            focusOwnerKind = "address",
            focusOwnerInstanceId = 901L,
            addressInputHasFocus = true,
            observedAtElapsedRealtimeMs = 1_050L
        )
        val addressDecision = evaluate(
            captured = cache(265L, cacheOwner = webViewOwner),
            current = cache(266L, cacheOwner = focusedAddress, capturedAt = 1_050L),
            liveOwner = focusedAddress
        )
        assertTrue(
            "same Activity/process/tab/page WebView -> address focus transition must coalesce: $addressDecision",
            addressDecision.allowed
        )
        assertTrue(addressDecision.revisionAdvanced)
        assertEquals("same-owner-cache-revision-advanced", addressDecision.reason)

        // The same EditText remains the focus owner when Android transfers input to IME.
        val focusedIme = focusedAddress.copy(
            ownerStateSequence = 72L,
            focusOwnerKind = "ime",
            imeVisible = true,
            observedAtElapsedRealtimeMs = 1_060L
        )
        val imeDecision = evaluate(
            captured = cache(265L, cacheOwner = focusedAddress),
            current = cache(266L, cacheOwner = focusedIme, capturedAt = 1_060L),
            liveOwner = focusedIme,
            now = 1_100L
        )
        assertTrue(
            "same EditText address -> IME transition must coalesce: $imeDecision",
            imeDecision.allowed
        )
        assertTrue(imeDecision.revisionAdvanced)
        assertEquals("same-owner-cache-revision-advanced", imeDecision.reason)
    }


    @Test
    fun addressToWebViewFocusTransitionCoalescesForSameOwner() {
        val focusedAddress = owner(
            ownerStateSequence = 70L,
            focusOwnerKind = "address",
            focusOwnerInstanceId = 901L,
            addressInputHasFocus = true,
            observedAt = 1_000L
        )
        val restoredWebView = focusedAddress.copy(
            ownerStateSequence = 71L,
            focusOwnerKind = "webview",
            focusOwnerInstanceId = focusedAddress.webViewInstanceId.toLong(),
            addressInputHasFocus = false,
            imeVisible = false,
            observedAtElapsedRealtimeMs = 1_050L
        )
        val decision = evaluate(
            captured = cache(265L, cacheOwner = focusedAddress),
            current = cache(266L, cacheOwner = restoredWebView, capturedAt = 1_050L),
            liveOwner = restoredWebView
        )
        assertTrue("same-owner address -> WebView focus transition must coalesce: $decision", decision.allowed)
        assertTrue(decision.revisionAdvanced)
        assertEquals("same-owner-cache-revision-advanced", decision.reason)
    }

    @Test
    fun imeToAddressFocusTransitionCoalescesForSameEditText() {
        val focusedIme = owner(
            ownerStateSequence = 70L,
            focusOwnerKind = "ime",
            focusOwnerInstanceId = 901L,
            imeVisible = true,
            addressInputHasFocus = true,
            observedAt = 1_000L
        )
        val focusedAddress = focusedIme.copy(
            ownerStateSequence = 71L,
            focusOwnerKind = "address",
            imeVisible = false,
            observedAtElapsedRealtimeMs = 1_050L
        )
        val decision = evaluate(
            captured = cache(265L, cacheOwner = focusedIme),
            current = cache(266L, cacheOwner = focusedAddress, capturedAt = 1_050L),
            liveOwner = focusedAddress
        )
        assertTrue("same EditText IME -> address transition must coalesce: $decision", decision.allowed)
        assertTrue(decision.revisionAdvanced)
        assertEquals("same-owner-cache-revision-advanced", decision.reason)
    }

    @Test
    fun addressImeTransitionCannotSwitchEditTextOwner() {
        val focusedAddress = owner(
            ownerStateSequence = 70L,
            focusOwnerKind = "address",
            focusOwnerInstanceId = 901L,
            addressInputHasFocus = true,
            observedAt = 1_000L
        )
        val replacementIme = focusedAddress.copy(
            ownerStateSequence = 71L,
            focusOwnerKind = "ime",
            focusOwnerInstanceId = 902L,
            imeVisible = true,
            observedAtElapsedRealtimeMs = 1_050L
        )
        val decision = evaluate(
            captured = cache(265L, cacheOwner = focusedAddress),
            current = cache(266L, cacheOwner = replacementIme, capturedAt = 1_050L),
            liveOwner = replacementIme
        )
        assertFalse("address -> IME must retain the same EditText identity: $decision", decision.allowed)
        assertEquals("focus-modal-ime-state-changed", decision.reason)
    }

    @Test
    fun focusModalImeAndProfileChangesRemainFailClosed() {
        val invalidAddressFocus = owner(
            ownerStateSequence = 71L,
            focusOwnerKind = "address",
            focusOwnerInstanceId = 901L,
            focusOwnerHasWindowFocus = false,
            addressInputHasFocus = true,
            observedAt = 1_050L
        )
        val invalidImeOwner = owner(
            ownerStateSequence = 71L,
            focusOwnerKind = "ime",
            focusOwnerInstanceId = 901L,
            imeVisible = false,
            addressInputHasFocus = true,
            observedAt = 1_050L
        )
        val lostActivityWindowFocus = owner(
            ownerStateSequence = 71L,
            focusOwnerKind = "address",
            focusOwnerInstanceId = 901L,
            activityWindowHasFocus = false,
            addressInputHasFocus = true,
            observedAt = 1_050L
        )
        val imeWithoutAddressOwner = owner(
            ownerStateSequence = 71L,
            focusOwnerKind = "ime",
            focusOwnerInstanceId = 901L,
            imeVisible = true,
            addressInputHasFocus = false,
            observedAt = 1_050L
        )
        val withModal = owner(
            ownerStateSequence = 71L,
            focusOwnerKind = "modal",
            focusOwnerInstanceId = 902L,
            modalKinds = listOf("settings"),
            modalInstanceIds = listOf(902L),
            observedAt = 1_050L
        )
        val invalidAddressDecision = evaluate(
            current = cache(10L, cacheOwner = invalidAddressFocus, capturedAt = 1_050L),
            liveOwner = invalidAddressFocus
        )
        val invalidImeDecision = evaluate(
            current = cache(10L, cacheOwner = invalidImeOwner, capturedAt = 1_050L),
            liveOwner = invalidImeOwner
        )
        val lostActivityWindowDecision = evaluate(
            current = cache(10L, cacheOwner = lostActivityWindowFocus, capturedAt = 1_050L),
            liveOwner = lostActivityWindowFocus
        )
        val detachedImeDecision = evaluate(
            current = cache(10L, cacheOwner = imeWithoutAddressOwner, capturedAt = 1_050L),
            liveOwner = imeWithoutAddressOwner
        )
        val modalDecision = evaluate(
            current = cache(10L, cacheOwner = withModal, capturedAt = 1_050L),
            liveOwner = withModal
        )
        val profileDecision = evaluate(
            current = cache(
                10L,
                cacheOwner = owner(ownerStateSequence = 71L, observedAt = 1_050L),
                privateMode = true,
                capturedAt = 1_050L
            )
        )
        assertFalse(invalidAddressDecision.allowed)
        assertFalse(invalidImeDecision.allowed)
        assertFalse(lostActivityWindowDecision.allowed)
        assertFalse(detachedImeDecision.allowed)
        assertFalse(modalDecision.allowed)
        assertFalse(profileDecision.allowed)
        assertEquals("focus-modal-ime-state-changed", invalidAddressDecision.reason)
        assertEquals("focus-modal-ime-state-changed", invalidImeDecision.reason)
        assertEquals("focus-modal-ime-state-changed", lostActivityWindowDecision.reason)
        assertEquals("focus-modal-ime-state-changed", detachedImeDecision.reason)
        assertEquals("focus-modal-ime-state-changed", modalDecision.reason)
        assertEquals("profile-mode-changed", profileDecision.reason)
    }

    @Test
    fun staleUnreadyWrongNonceAndRevisionRegressionRemainFailClosed() {
        assertEquals("cache-stale", evaluate(now = 20_001L).reason)
        assertEquals(
            "cache-request-id-stale",
            evaluate(current = cache(10L, request = "old-cache")).reason
        )
        assertEquals(
            "cache-not-ready",
            evaluate(current = cache(10L, ready = false)).reason
        )
        assertEquals(
            "cache-revision-regressed",
            evaluate(current = cache(8L)).reason
        )
        assertEquals(
            "cache-revision-invalid",
            evaluate(current = cache(10L, payloadRevision = 9L)).reason
        )
    }

    @Test
    fun exactRevisionNineToTenSameOwnerPublishesInFirstBoundedAttemptWithoutDiscarding() {
        val publicationRequestId = "2209761072-a1"
        val capturedCache = cache(9L)
        val liveOwner = owner(ownerStateSequence = 71L, observedAt = 1_050L)
        val currentCache = cache(
            10L,
            cacheOwner = liveOwner,
            capturedAt = 1_050L
        )
        val candidate = NavigationSnapshotRevisionPublisher.VersionedSnapshot(
            9L,
            publicationRequestId
        )
        var writes = 0
        var confirmations = 0
        var discards = 0

        val result = NavigationSnapshotRevisionPublisher.publishStable(
            maxAttempts = 3,
            readLatest = { candidate },
            isUsable = { it.value == publicationRequestId && it.revision == 9L },
            write = { snapshot, _ ->
                writes++
                assertEquals(publicationRequestId, snapshot.value)
                assertEquals(9L, snapshot.revision)
            },
            confirm = { snapshot, _ ->
                confirmations++
                val decision = evaluate(
                    captured = capturedCache,
                    current = currentCache,
                    liveOwner = liveOwner
                )
                assertTrue("9->10 same-owner decision rejected: $decision", decision.allowed)
                assertTrue(decision.revisionAdvanced)
                assertEquals(publicationRequestId, snapshot.value)
                NavigationSnapshotRevisionPublisher.Confirmation(
                    NavigationSnapshotRevisionPublisher.ConfirmationState.STABLE,
                    10L
                )
            },
            discardStale = { _, _, _ -> discards++ }
        )

        assertTrue(result.published)
        assertEquals("published", result.reason)
        assertEquals(1, result.attempts)
        assertEquals(9L, result.revisionBefore)
        assertEquals(10L, result.revisionAfter)
        assertEquals(1, writes)
        assertEquals(1, confirmations)
        assertEquals(0, discards)
        assertEquals(publicationRequestId, result.snapshot?.value)
    }
}
