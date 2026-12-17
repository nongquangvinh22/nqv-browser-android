package vn.nongquangvinh.nqvbrowser

/**
 * Focus recovery for the isolated PrivateActivity process.
 *
 * Activity RESUMED and decor-window focus do not imply that a WebView retained
 * descendant focus after FLAG_ACTIVITY_REORDER_TO_FRONT. This policy permits a
 * focus handoff only for the exact current private process/Activity and a visible,
 * attached active tab. It never weakens snapshot publication requirements.
 */
internal object PrivateNavigationSnapshotFocusRecoveryContract {
    data class Owner(
        val isPrivateActivity: Boolean,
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
        val webViewAttached: Boolean,
        val webViewVisible: Boolean,
        val activeTabMatches: Boolean,
        val webViewHasFocus: Boolean,
        val webViewHasWindowFocus: Boolean,
        val addressInputHasFocus: Boolean,
        val imeVisible: Boolean,
        val modalCount: Int,
        val suggestionPopupVisible: Boolean = false
    )

    fun readinessMarkerFileName(privateMode: Boolean): String =
        if (privateMode) {
            "nqv-acceptance-snapshot-ready-private.json"
        } else {
            "nqv-acceptance-snapshot-ready-main.json"
        }

    fun isExactPrivateOwner(owner: Owner): Boolean =
        owner.isPrivateActivity &&
            owner.isCurrentActivity &&
            owner.processName == owner.expectedProcessName &&
            owner.processName.endsWith(":private") &&
            owner.processInstanceId.isNotBlank() &&
            owner.processInstanceId == owner.expectedProcessInstanceId &&
            owner.pid > 0 &&
            owner.pid == owner.expectedPid &&
            owner.activityName == owner.expectedActivityName &&
            owner.activityName == "PrivateActivity" &&
            owner.activityInstanceId > 0 &&
            owner.activityInstanceId == owner.expectedActivityInstanceId

    fun shouldRetryForViewReadiness(owner: Owner, state: ViewState): Boolean =
        isExactPrivateOwner(owner) &&
            state.activityResumed &&
            state.activityForeground &&
            (!state.windowHasFocus || !state.rootAttached || !state.rootLaidOut ||
                !state.webViewAttached || !state.webViewVisible || !state.activeTabMatches)

    fun needsTouchFocusFallback(webViewHasFocus: Boolean, webViewHasWindowFocus: Boolean): Boolean =
        !webViewHasFocus || !webViewHasWindowFocus

    fun shouldRequestWebViewFocus(owner: Owner, state: ViewState): Boolean =
        isExactPrivateOwner(owner) &&
            state.activityResumed &&
            state.activityForeground &&
            state.windowHasFocus &&
            state.rootAttached &&
            state.rootLaidOut &&
            state.webViewAttached &&
            state.webViewVisible &&
            state.activeTabMatches &&
            (!state.webViewHasFocus || !state.webViewHasWindowFocus) &&
            state.modalCount == 0 &&
            !state.addressInputHasFocus &&
            !state.imeVisible &&
            !state.suggestionPopupVisible
}
