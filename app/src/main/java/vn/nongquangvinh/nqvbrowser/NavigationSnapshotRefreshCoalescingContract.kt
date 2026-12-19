package vn.nongquangvinh.nqvbrowser

/** Coalesces duplicate refreshes only for the same live UI/focus owner. */
internal object NavigationSnapshotRefreshCoalescingContract {
    data class Identity(
        val processInstanceId: String, val processId: Int, val activityInstanceId: Int,
        val resumeGeneration: Long, val tabId: String, val webViewInstanceId: Int,
        val pageUrl: String, val pageTitle: String, val webViewProgress: Int,
        val uiStateRevision: Long, val focusOwnerKind: String, val focusOwnerInstanceId: Long,
        val focusOwnerHasFocus: Boolean, val focusOwnerHasWindowFocus: Boolean,
        val activityWindowHasFocus: Boolean, val modalKinds: List<String>,
        val modalInstanceIds: List<Long>, val addressInputHasFocus: Boolean,
        val imeVisible: Boolean, val suggestionPopupVisible: Boolean, val dockPageVisible: Boolean,
        val rootWidth: Int, val rootHeight: Int, val webViewWidth: Int, val webViewHeight: Int,
        val toolbarVisible: Boolean
    )

    fun shouldCoalesce(active: Identity?, requested: Identity, refreshInFlight: Boolean): Boolean =
        refreshInFlight && active != null && active == requested
}
