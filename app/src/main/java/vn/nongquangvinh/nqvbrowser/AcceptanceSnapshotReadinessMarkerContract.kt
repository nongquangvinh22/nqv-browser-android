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
        val webViewHasWindowFocus: Boolean
    )

    /** Prefer a captured immutable snapshot; use live identity only for pending markers. */
    fun resolve(snapshot: Identity?, live: Identity): Identity = snapshot ?: live
}
