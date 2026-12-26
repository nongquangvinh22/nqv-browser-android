package vn.nongquangvinh.nqvbrowser

/**
 * Readiness markers remain diagnostically useful while a cache refresh is pending.
 * A missing/new cache must not erase the live Activity, tab, dialog and focus-owner
 * identity that explains why the current generation is not ready yet.
 */
internal object AcceptanceSnapshotReadinessMarkerContract {
    data class Identity(
        val tabId: String,
        val pageKind: String,
        val webViewUrl: String,
        val webViewTitle: String,
        val effectiveWindowHasFocus: Boolean,
        val activityWindowHasFocus: Boolean,
        val modalWindowHasFocus: Boolean,
        val focusOwnerKind: String,
        val focusOwnerInstanceId: Long,
        val focusOwnerHasFocus: Boolean,
        val focusOwnerHasWindowFocus: Boolean,
        val focusOwnerModalKind: String,
        val modalKinds: List<String>,
        val modalInstanceIds: List<Long>,
        val addressInputHasFocus: Boolean,
        val imeVisible: Boolean,
        val suggestionPopupVisible: Boolean,
        val dockPageVisible: Boolean,
        val webViewHasFocus: Boolean,
        val webViewHasWindowFocus: Boolean,
        val dockPageHostInstanceId: Long = 0L,
        val dockPageFocusedDescendantInstanceId: Long = 0L,
        val dockPageFocusedDescendantHasFocus: Boolean = false
    )

    /**
     * A ready marker certifies the immutable captured owner. A pending/not-ready marker
     * describes the current live Activity so stale snapshot identity cannot hide the
     * owner needed to recover after modal dismissal or an IME transition.
     */
    fun resolve(
        snapshot: Identity?,
        live: Identity,
        snapshotValidatedReady: Boolean = snapshot != null
    ): Identity = if (snapshotValidatedReady) snapshot ?: live else live
}
