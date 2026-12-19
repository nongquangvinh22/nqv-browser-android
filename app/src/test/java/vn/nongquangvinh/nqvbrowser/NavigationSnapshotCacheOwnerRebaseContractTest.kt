package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test

class NavigationSnapshotCacheOwnerRebaseContractTest {
    private fun owner(
        activityInstanceId: Int = 99113794,
        activityName: String = "MainActivity",
        processId: Int = 15829,
        processName: String = "vn.nongquangvinh.nqvbrowser",
        processInstanceId: String = "6b557d6a-c17e-4dea-bce3-a52ab2230c3c",
        lifecycleGeneration: Long = 1L,
        ownerStateSequence: Long = 26L,
        uiStateRevision: Long = 18L,
        activeTabId: String = "f53d8533-9500-47c4-a379-698c0eb30bd5",
        activeTabNavigationGeneration: Long = 5L,
        pageKind: String = "home",
        pageUrl: String = "about:blank",
        pageTitle: String = "NQV Browser",
        webViewInstanceId: Int = 44821,
        activityResumed: Boolean = true,
        activityInBackground: Boolean = false,
        activityFinishing: Boolean = false,
        activityDestroyed: Boolean = false,
        activityWindowHasFocus: Boolean = true,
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
        observedAt: Long = 875_567L
    ) = AcceptanceActivityOwnerStateContract.Snapshot(
        activityInstanceId, activityName, processId, processName, processInstanceId,
        lifecycleGeneration, ownerStateSequence, uiStateRevision, activityResumed,
        activityInBackground, activityFinishing, activityDestroyed, activityWindowHasFocus,
        activeTabId, pageKind, pageUrl, pageTitle, webViewInstanceId,
        focusOwnerKind, focusOwnerInstanceId, focusOwnerHasFocus, focusOwnerHasWindowFocus,
        modalKinds, modalInstanceIds, imeVisible, addressInputHasFocus,
        suggestionPopupVisible, dockPageVisible, observedAt, activeTabNavigationGeneration
    )

    private val requestId = "nqv-live-navigation-cache"

    private fun evaluate(
        cached: AcceptanceActivityOwnerStateContract.Snapshot = owner(),
        current: AcceptanceActivityOwnerStateContract.Snapshot? = owner(
            ownerStateSequence = 27L, uiStateRevision = 19L, observedAt = 875_707L
        ),
        cacheRequestId: String = requestId,
        cacheReady: Boolean = true,
        cacheRevision: Long = 8L,
        payloadRevision: Long = 8L,
        capturedAt: Long = 875_567L,
        now: Long = 875_707L
    ) = NavigationSnapshotCacheOwnerRebaseContract.evaluate(
        cachedRequestId = cacheRequestId,
        expectedCacheRequestId = requestId,
        cacheReady = cacheReady,
        cacheRevision = cacheRevision,
        payloadRevision = payloadRevision,
        capturedAtElapsedRealtimeMs = capturedAt,
        cachedOwner = cached,
        currentOwner = current,
        nowElapsedRealtimeMs = now
    )

    @Test
    fun emulator1081AcknowledgedQueuedCachePublishesWithoutMainLooperFrame() {
        // #1081: ordered broadcast ACK=40ms; Main callback sat queued 2202ms
        // behind HardwareRenderer.nSyncAndDrawFrame. The 140ms immutable cache
        // is safe when only monotonic UI/owner counters have advanced.
        val result = evaluate()
        assertTrue("fresh same-owner cache must publish off-main: $result", result.allowed)
        assertEquals("same-page-owner-metadata-rebased", result.reason)
        assertEquals(19L, result.normalizedOwner?.uiStateRevision)
        assertEquals(27L, result.normalizedOwner?.ownerStateSequence)
        assertEquals(owner().pageUrl, result.normalizedOwner?.pageUrl)
        assertEquals(owner().activeTabId, result.normalizedOwner?.activeTabId)
    }

    @Test
    fun requestRevisionAndAgeRemainStrict() {
        assertEquals("cache-stale", evaluate(capturedAt = 860_706L).reason)
        assertEquals("cache-not-ready", evaluate(cacheReady = false).reason)
        assertEquals("cache-request-id-stale", evaluate(cacheRequestId = "old-request").reason)
        assertEquals("cache-revision-invalid", evaluate(payloadRevision = 7L).reason)
        assertEquals(
            "ui-state-revision-regressed",
            evaluate(current = owner(ownerStateSequence = 27L, uiStateRevision = 17L)).reason
        )
        assertEquals(
            "owner-state-sequence-regressed",
            evaluate(current = owner(ownerStateSequence = 25L, uiStateRevision = 19L)).reason
        )
    }

    @Test
    fun activityProcessTabLifecycleAndPageChangesRemainFailClosed() {
        val invalid = listOf(
            owner(activityInstanceId = 2),
            owner(activityName = "PrivateActivity"),
            owner(processId = 1),
            owner(processName = "other.process"),
            owner(processInstanceId = "replaced-process"),
            owner(lifecycleGeneration = 2L),
            owner(activeTabId = "different-tab"),
            owner(activeTabNavigationGeneration = 6L),
            owner(pageKind = "website", pageUrl = "https://example.test/"),
            owner(pageUrl = "about:other"),
            owner(pageTitle = "Different title"),
            owner(webViewInstanceId = 99),
            owner(activityResumed = false),
            owner(activityInBackground = true),
            owner(activityFinishing = true),
            owner(activityDestroyed = true)
        )
        invalid.forEach { captured ->
            assertFalse("invalid immutable cache owner was accepted: $captured", evaluate(cached = captured).allowed)
        }
        assertFalse(evaluate(current =
            owner(activityInstanceId = 2, ownerStateSequence = 27L, uiStateRevision = 19L)
        ).allowed)
        assertFalse(evaluate(current =
            owner(activeTabId = "different-tab", ownerStateSequence = 27L, uiStateRevision = 19L)
        ).allowed)
    }

    @Test
    fun modalFocusImeAndWindowDifferencesAreNeverNormalizedAway() {
        val variants = listOf(
            owner(modalKinds = listOf("settings"), modalInstanceIds = listOf(700L),
                focusOwnerKind = "modal", focusOwnerInstanceId = 700L),
            owner(focusOwnerHasFocus = false),
            owner(focusOwnerHasWindowFocus = false),
            owner(activityWindowHasFocus = false),
            owner(imeVisible = true, focusOwnerKind = "ime", addressInputHasFocus = true,
                focusOwnerInstanceId = 600L),
            owner(suggestionPopupVisible = true, focusOwnerKind = "suggestion",
                focusOwnerInstanceId = 601L),
            owner(dockPageVisible = true, focusOwnerKind = "dock-page-content",
                focusOwnerInstanceId = 602L)
        )
        variants.forEach { current ->
            assertEquals("focus-modal-ime-state-changed", evaluate(current = current).reason)
        }
    }

    @Test
    fun unchangedOwnerIsNotReportedAsProgress() {
        val result = evaluate(current = owner())
        assertTrue(result.allowed)
        assertEquals("same-page-owner-unchanged", result.reason)
        assertNotNull(result.normalizedOwner)
    }
}
