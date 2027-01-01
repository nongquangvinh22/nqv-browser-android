package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class NavigationSnapshotFocusRecoveryContractTest {
    private fun normalOwner(
        processName: String = "vn.nongquangvinh.nqvbrowser",
        expectedProcessName: String = "vn.nongquangvinh.nqvbrowser",
        processInstanceId: String = "normal-process-2",
        expectedProcessInstanceId: String = "normal-process-2",
        pid: Int = 2133,
        expectedPid: Int = 2133,
        activityName: String = "MainActivity",
        expectedActivityName: String = "MainActivity",
        activityInstanceId: Int = 203435820,
        expectedActivityInstanceId: Int = 203435820,
        isNormalActivity: Boolean = true,
        isCurrentActivity: Boolean = true
    ) = NavigationSnapshotFocusRecoveryContract.Owner(
        isNormalActivity = isNormalActivity,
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

    private fun visibleNormalHome(
        webViewHasFocus: Boolean = false,
        webViewHasWindowFocus: Boolean = false,
        dockPageVisible: Boolean = false,
        modalCount: Int = 0,
        suggestionPopupVisible: Boolean = false,
        addressInputHasFocus: Boolean = false,
        imeVisible: Boolean = false,
        windowHasFocus: Boolean = true
    ) = NavigationSnapshotFocusRecoveryContract.ViewState(
        activityResumed = true,
        activityForeground = true,
        windowHasFocus = windowHasFocus,
        rootAttached = true,
        rootLaidOut = true,
        dockPageVisible = dockPageVisible,
        modalCount = modalCount,
        suggestionPopupVisible = suggestionPopupVisible,
        activeTabMatches = true,
        webViewAttached = true,
        webViewVisible = true,
        webViewFocusable = true,
        webViewFocusableInTouchMode = true,
        webViewHasFocus = webViewHasFocus,
        webViewHasWindowFocus = webViewHasWindowFocus,
        addressInputHasFocus = addressInputHasFocus,
        imeVisible = imeVisible,
        fullscreenActive = false
    )

    @Test
    fun exactResumedMainActivityCanRecoverLostWebViewFocus() {
        val owner = normalOwner()
        assertTrue(NavigationSnapshotFocusRecoveryContract.isExactNormalOwner(owner))
        assertTrue(
            NavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(
                owner,
                visibleNormalHome()
            )
        )
    }

    @Test
    fun anonymousPrivateOrStaleOwnerCannotUseNormalRecovery() {
        val state = visibleNormalHome()
        assertFalse(
            NavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(
                normalOwner(activityName = ""),
                state
            )
        )
        assertFalse(
            NavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(
                normalOwner(isNormalActivity = false),
                state
            )
        )
        assertFalse(
            NavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(
                normalOwner(processName = "vn.nongquangvinh.nqvbrowser:private"),
                state
            )
        )
        assertFalse(
            NavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(
                normalOwner(isCurrentActivity = false),
                state
            )
        )
        assertFalse(
            NavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(
                normalOwner(processInstanceId = "stale-process"),
                state
            )
        )
        assertFalse(
            NavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(
                normalOwner(pid = 1),
                state
            )
        )
        assertFalse(
            NavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(
                normalOwner(activityInstanceId = 1),
                state
            )
        )
    }

    @Test
    fun dockPageModalSuggestionPopupAndVisibleImeKeepTheirFocus() {
        val owner = normalOwner()
        assertFalse(
            NavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(
                owner,
                visibleNormalHome(dockPageVisible = true)
            )
        )
        assertFalse(
            NavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(
                owner,
                visibleNormalHome(modalCount = 1)
            )
        )
        assertFalse(
            NavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(
                owner,
                visibleNormalHome(suggestionPopupVisible = true)
            )
        )
        assertFalse(
            NavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(
                owner,
                visibleNormalHome(addressInputHasFocus = true, imeVisible = true)
            )
        )
    }

    @Test
    fun unattachedHiddenOrInactiveWebViewCannotReceiveFocus() {
        val owner = normalOwner()
        val base = visibleNormalHome()
        val blockedStates = listOf(
            base.copy(rootAttached = false),
            base.copy(rootLaidOut = false),
            base.copy(activeTabMatches = false),
            base.copy(webViewAttached = false),
            base.copy(webViewVisible = false),
            base.copy(webViewFocusable = false),
            base.copy(webViewFocusableInTouchMode = false),
            base.copy(fullscreenActive = true),
            base.copy(windowHasFocus = false)
        )
        blockedStates.forEach { state ->
            assertFalse(NavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(owner, state))
        }
    }

    @Test
    fun visibleImeBlocksRecoveryEvenWhenNativeAddressFieldDoesNotOwnFocus() {
        assertFalse(
            NavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(
                normalOwner(),
                visibleNormalHome(addressInputHasFocus = false, imeVisible = true)
            )
        )
    }

    @Test
    fun alreadyFocusedWebViewDoesNotReceiveAnotherFocusRequest() {
        assertFalse(
            NavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(
                normalOwner(),
                visibleNormalHome(webViewHasFocus = true, webViewHasWindowFocus = true)
            )
        )
    }

    @Test
    fun addressFieldRemainsFocusOwnerWhenImeIsHidden() {
        assertTrue(
            NavigationSnapshotFocusRecoveryContract.requestRejectionReasons(
                normalOwner(),
                visibleNormalHome(addressInputHasFocus = true, imeVisible = false)
            ).contains("address-input-focused")
        )
        assertFalse(
            NavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(
                normalOwner(),
                visibleNormalHome(addressInputHasFocus = true, imeVisible = false)
            )
        )
        assertTrue(NavigationSnapshotFocusRecoveryContract.shouldClearAddressInputFocus(true, false))
        assertFalse(NavigationSnapshotFocusRecoveryContract.shouldClearAddressInputFocus(true, true))
    }

    @Test
    fun requestFocusSuccessWithoutWindowFocusStillUsesTouchFallback() {
        assertTrue(
            NavigationSnapshotFocusRecoveryContract.needsTouchFocusFallback(
                webViewHasFocus = true,
                webViewHasWindowFocus = false
            )
        )
        assertTrue(
            NavigationSnapshotFocusRecoveryContract.needsTouchFocusFallback(
                webViewHasFocus = false,
                webViewHasWindowFocus = true
            )
        )
        assertFalse(
            NavigationSnapshotFocusRecoveryContract.needsTouchFocusFallback(
                webViewHasFocus = true,
                webViewHasWindowFocus = true
            )
        )
    }

    @Test
    fun rejectionReasonsExposeOverlayAndImeBlockers() {
        val reasons = NavigationSnapshotFocusRecoveryContract.requestRejectionReasons(
            normalOwner(),
            visibleNormalHome(
                dockPageVisible = true,
                modalCount = 1,
                suggestionPopupVisible = true,
                addressInputHasFocus = true,
                imeVisible = true
            )
        )
        assertTrue(reasons.contains("dock-page-visible"))
        assertTrue(reasons.contains("modal-present"))
        assertTrue(reasons.contains("suggestion-popup-visible"))
        assertTrue(reasons.contains("ime-visible"))
    }
}
