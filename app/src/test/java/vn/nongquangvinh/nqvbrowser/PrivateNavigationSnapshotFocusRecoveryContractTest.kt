package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PrivateNavigationSnapshotFocusRecoveryContractTest {
    private fun privateOwner(
        processName: String = "vn.nongquangvinh.nqvbrowser:private",
        expectedProcessName: String = "vn.nongquangvinh.nqvbrowser:private",
        processInstanceId: String = "private-process-2",
        expectedProcessInstanceId: String = "private-process-2",
        pid: Int = 5333,
        expectedPid: Int = 5333,
        activityName: String = "PrivateActivity",
        expectedActivityName: String = "PrivateActivity",
        activityInstanceId: Int = 139733618,
        expectedActivityInstanceId: Int = 139733618,
        isPrivateActivity: Boolean = true,
        isCurrentActivity: Boolean = true
    ) = PrivateNavigationSnapshotFocusRecoveryContract.Owner(
        isPrivateActivity = isPrivateActivity,
        isCurrentActivity = isCurrentActivity,
        processName = processName,
        expectedProcessName = expectedProcessName,
        processInstanceId = processInstanceId,
        expectedProcessInstanceId = expectedProcessInstanceId,
        pid = pid,
        expectedPid = expectedPid,
        activityName = activityName,
        expectedActivityName = expectedActivityName,
        activityInstanceId = activityInstanceId,
        expectedActivityInstanceId = expectedActivityInstanceId
    )

    private fun resumedPrivateRootLayout(
        webViewHasFocus: Boolean = false,
        webViewHasWindowFocus: Boolean = false,
        addressInputHasFocus: Boolean = false,
        imeVisible: Boolean = false,
        modalCount: Int = 0,
        suggestionPopupVisible: Boolean = false,
        windowHasFocus: Boolean = true,
        activeTabMatches: Boolean = true
    ) = PrivateNavigationSnapshotFocusRecoveryContract.ViewState(
        activityResumed = true,
        activityForeground = true,
        windowHasFocus = windowHasFocus,
        rootAttached = true,
        rootLaidOut = true,
        webViewAttached = true,
        webViewVisible = true,
        activeTabMatches = activeTabMatches,
        webViewHasFocus = webViewHasFocus,
        webViewHasWindowFocus = webViewHasWindowFocus,
        addressInputHasFocus = addressInputHasFocus,
        imeVisible = imeVisible,
        modalCount = modalCount,
        suggestionPopupVisible = suggestionPopupVisible
    )

    @Test
    fun privateRootLayoutWithResumedVisibleTabRequestsLostWebViewFocus() {
        val owner = privateOwner()
        val state = resumedPrivateRootLayout()
        assertTrue(PrivateNavigationSnapshotFocusRecoveryContract.isExactPrivateOwner(owner))
        assertTrue(PrivateNavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(owner, state))
    }

    @Test
    fun anonymousRecoveryRunnableMustUseTheEnclosingPrivateActivityIdentity() {
        val state = resumedPrivateRootLayout()

        // Class.simpleName for an anonymous Runnable is empty. That must remain a
        // hard owner rejection rather than silently weakening the private-process gate.
        val anonymousRunnableName = privateOwner(activityName = "")
        assertFalse(PrivateNavigationSnapshotFocusRecoveryContract.isExactPrivateOwner(anonymousRunnableName))
        assertFalse(
            PrivateNavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(
                anonymousRunnableName,
                state
            )
        )

        // The recovery callback must explicitly read the enclosing Activity's class.
        val enclosingActivityName = privateOwner(activityName = "PrivateActivity")
        assertTrue(PrivateNavigationSnapshotFocusRecoveryContract.isExactPrivateOwner(enclosingActivityName))
        assertTrue(
            PrivateNavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(
                enclosingActivityName,
                state
            )
        )
    }

    @Test
    fun stalePendingMarkerCannotBeTreatedAsPublishedSnapshot() {
        val failures = AcceptanceSnapshotReadinessContract.validate(
            state = "not-ready",
            processName = "vn.nongquangvinh.nqvbrowser:private",
            expectedProcessName = "vn.nongquangvinh.nqvbrowser:private",
            processInstanceId = "private-process-2",
            expectedProcessInstanceId = "private-process-2",
            pid = 5333,
            expectedPid = 5333,
            activityName = "PrivateActivity",
            expectedActivityName = "PrivateActivity",
            activityInstanceId = 139733618,
            expectedActivityInstanceId = 139733618,
            activityResumed = true,
            activityForeground = true,
            windowHasFocus = true,
            webViewHasFocus = false,
            webViewHasWindowFocus = false,
            cacheRequestId = "",
            cacheRevision = 0L,
            payloadRevision = -1L,
            capturedAtElapsedRealtimeMs = 0L,
            nowElapsedRealtimeMs = 200_312L,
            tabId = "",
            pageKind = "",
            modalCount = 0,
            modalKinds = emptyList()
        )
        assertTrue(failures.contains("snapshot-not-ready"))
        assertTrue(failures.contains("ui-state-revision-missing"))
        assertTrue(failures.contains("cache-revision-missing"))
        assertTrue(failures.contains("active-tab-missing"))
    }

    @Test
    fun privateProcessAndActivityInstanceMismatchCannotStealFocus() {
        val state = resumedPrivateRootLayout()
        assertFalse(
            PrivateNavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(
                privateOwner(processInstanceId = "stale-private-process"),
                state
            )
        )
        assertFalse(
            PrivateNavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(
                privateOwner(pid = 5332),
                state
            )
        )
        assertFalse(
            PrivateNavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(
                privateOwner(activityInstanceId = 139733617),
                state
            )
        )
        assertFalse(
            PrivateNavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(
                privateOwner(isCurrentActivity = false),
                state
            )
        )
    }

    @Test
    fun normalPrivateNormalTransitionUsesDisjointOwnerMarkers() {
        val normalMarker =
            PrivateNavigationSnapshotFocusRecoveryContract.readinessMarkerFileName(privateMode = false)
        val privateMarker =
            PrivateNavigationSnapshotFocusRecoveryContract.readinessMarkerFileName(privateMode = true)
        assertEquals("nqv-acceptance-snapshot-ready-main.json", normalMarker)
        assertEquals("nqv-acceptance-snapshot-ready-private.json", privateMarker)
        assertTrue(normalMarker != privateMarker)

        assertFalse(
            PrivateNavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(
                privateOwner(
                    processName = "vn.nongquangvinh.nqvbrowser",
                    expectedProcessName = "vn.nongquangvinh.nqvbrowser",
                    activityName = "MainActivity",
                    expectedActivityName = "MainActivity",
                    isPrivateActivity = false
                ),
                resumedPrivateRootLayout()
            )
        )
        assertTrue(
            PrivateNavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(
                privateOwner(),
                resumedPrivateRootLayout()
            )
        )
    }

    @Test
    fun requestFocusReturnTrueWithoutWindowFocusStillRequiresTouchFallback() {
        assertTrue(
            PrivateNavigationSnapshotFocusRecoveryContract.needsTouchFocusFallback(
                webViewHasFocus = true,
                webViewHasWindowFocus = false
            )
        )
        assertTrue(
            PrivateNavigationSnapshotFocusRecoveryContract.needsTouchFocusFallback(
                webViewHasFocus = false,
                webViewHasWindowFocus = true
            )
        )
        assertFalse(
            PrivateNavigationSnapshotFocusRecoveryContract.needsTouchFocusFallback(
                webViewHasFocus = true,
                webViewHasWindowFocus = true
            )
        )
    }

    @Test
    fun rootLayoutBeforeWebViewAttachIsRetryableNotARejectedOwner() {
        val owner = privateOwner()
        val state = resumedPrivateRootLayout(activeTabMatches = false)
            .copy(webViewAttached = false, webViewVisible = false)
        assertTrue(PrivateNavigationSnapshotFocusRecoveryContract.shouldRetryForViewReadiness(owner, state))
        assertFalse(PrivateNavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(owner, state))
    }

    @Test
    fun focusedAddressEditorWithoutImeRemainsItsOwnOwner() {
        val owner = privateOwner()
        val addressWithoutIme = resumedPrivateRootLayout(addressInputHasFocus = true, imeVisible = false)
        assertFalse(PrivateNavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(owner, addressWithoutIme))
        assertFalse(PrivateNavigationSnapshotFocusRecoveryContract.shouldRetryForViewReadiness(owner, addressWithoutIme))
    }

    @Test
    fun nonPrivateOrStaleOwnerCannotUseHandlerRecovery() {
        val state = resumedPrivateRootLayout()
        assertFalse(
            PrivateNavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(
                privateOwner(processName = "vn.nongquangvinh22.nqvbrowser:private"),
                state
            )
        )
        assertFalse(
            PrivateNavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(
                privateOwner(activityName = "MainActivity"),
                state
            )
        )
        assertFalse(
            PrivateNavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(
                privateOwner(processInstanceId = "", expectedProcessInstanceId = ""),
                state
            )
        )
    }

    @Test
    fun modalAndVisibleAddressImeKeepTheirOwnFocus() {
        val owner = privateOwner()
        assertFalse(
            PrivateNavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(
                owner,
                resumedPrivateRootLayout(modalCount = 1)
            )
        )
        assertFalse(
            PrivateNavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(
                owner,
                resumedPrivateRootLayout(addressInputHasFocus = true, imeVisible = true)
            )
        )
        assertFalse(
            PrivateNavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(
                owner,
                resumedPrivateRootLayout(suggestionPopupVisible = true)
            )
        )
    }

    @Test
    fun windowAndActiveTabMustBeRealBeforeFocusHandoff() {
        val owner = privateOwner()
        assertFalse(
            PrivateNavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(
                owner,
                resumedPrivateRootLayout(windowHasFocus = false)
            )
        )
        assertFalse(
            PrivateNavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(
                owner,
                resumedPrivateRootLayout(activeTabMatches = false)
            )
        )
    }
}
