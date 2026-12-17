package vn.nongquangvinh.nqvbrowser

/**
 * Focus recovery policy for the normal MainActivity process.
 *
 * A focused Activity window does not imply that the visible WebView retained
 * descendant focus after native dock surfaces were dismissed. This policy only
 * authorizes a handoff to the exact active WebView when no user-owned overlay,
 * dialog, suggestion popup, fullscreen surface or visible address IME is active.
 * Cache publication continues through the independent strict readiness contract.
 */
internal object NavigationSnapshotFocusRecoveryContract {
    data class Owner(
        val isNormalActivity: Boolean,
        val isCurrentActivity: Boolean,
        val processName: String,
        val expectedProcessName: String,
        val processInstanceId: String,
        val expectedProcessInstanceId: String,
        val pid: Int,
        val expectedPid: Int,
        val activityName: String,
        val expectedActivityName: String,
        val activityInstanceId: Int,
        val expectedActivityInstanceId: Int
    )

    data class ViewState(
        val activityResumed: Boolean,
        val activityForeground: Boolean,
        val windowHasFocus: Boolean,
        val rootAttached: Boolean,
        val rootLaidOut: Boolean,
        val dockPageVisible: Boolean,
        val modalCount: Int,
        val suggestionPopupVisible: Boolean,
        val activeTabMatches: Boolean,
        val webViewAttached: Boolean,
        val webViewVisible: Boolean,
        val webViewFocusable: Boolean,
        val webViewFocusableInTouchMode: Boolean,
        val webViewHasFocus: Boolean,
        val webViewHasWindowFocus: Boolean,
        val addressInputHasFocus: Boolean,
        val imeVisible: Boolean,
        val fullscreenActive: Boolean
    )

    fun isExactNormalOwner(owner: Owner): Boolean =
        owner.isNormalActivity &&
            owner.isCurrentActivity &&
            owner.processName == owner.expectedProcessName &&
            owner.processInstanceId.isNotBlank() &&
            owner.processInstanceId == owner.expectedProcessInstanceId &&
            owner.pid > 0 &&
            owner.pid == owner.expectedPid &&
            owner.activityName == owner.expectedActivityName &&
            owner.activityName == "MainActivity" &&
            owner.activityInstanceId > 0 &&
            owner.activityInstanceId == owner.expectedActivityInstanceId

    fun requestRejectionReasons(owner: Owner, state: ViewState): List<String> {
        val failures = ArrayList<String>()
        if (!isExactNormalOwner(owner)) failures += "normal-owner-mismatch"
        if (!state.activityResumed) failures += "activity-not-resumed"
        if (!state.activityForeground) failures += "activity-not-foreground"
        if (!state.windowHasFocus) failures += "window-not-focused"
        if (!state.rootAttached || !state.rootLaidOut) failures += "root-not-ready"
        if (state.dockPageVisible) failures += "dock-page-visible"
        if (state.modalCount != 0) failures += "modal-present"
        if (state.suggestionPopupVisible) failures += "suggestion-popup-visible"
        if (!state.activeTabMatches) failures += "active-tab-mismatch"
        if (!state.webViewAttached) failures += "webview-detached"
        if (!state.webViewVisible) failures += "webview-not-visible"
        if (!state.webViewFocusable || !state.webViewFocusableInTouchMode) {
            failures += "webview-not-focusable"
        }
        if (state.addressInputHasFocus) failures += "address-input-focused"
        if (state.imeVisible) failures += "ime-visible"
        if (state.fullscreenActive) failures += "fullscreen-active"
        if (state.webViewHasFocus && state.webViewHasWindowFocus) failures += "webview-already-focused"
        return failures
    }

    fun shouldRequestWebViewFocus(owner: Owner, state: ViewState): Boolean =
        requestRejectionReasons(owner, state).isEmpty()

    fun shouldClearAddressInputFocus(addressInputHasFocus: Boolean, imeVisible: Boolean): Boolean =
        addressInputHasFocus && !imeVisible

    fun needsTouchFocusFallback(webViewHasFocus: Boolean, webViewHasWindowFocus: Boolean): Boolean =
        !webViewHasFocus || !webViewHasWindowFocus
}
