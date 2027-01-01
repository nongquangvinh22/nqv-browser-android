package vn.nongquangvinh.nqvbrowser

/**
 * Focus belongs to the visible interactive surface, never a passive Activity-root container.
 * DockPageHost is only a layout host; its real focused descendant may own focus by identity.
 */
internal object AcceptanceSnapshotFocusOwnerContract {
    private val readinessOwnerKinds = setOf(
        "webview", "modal", "address", "ime", "suggestion", "dock-page-content"
    )

    /** Only a concrete, focused interaction surface may be published as ready. */
    fun isReadinessOwnerKind(ownerKind: String): Boolean = ownerKind in readinessOwnerKinds
    fun resolveOwnerKind(
        modalVisible: Boolean,
        suggestionPopupVisible: Boolean,
        addressInputHasFocus: Boolean,
        imeVisible: Boolean,
        dockPageVisible: Boolean,
        dockPageFocusedDescendantHasFocus: Boolean = false
    ): String = when {
        modalVisible -> "modal"
        suggestionPopupVisible -> "suggestion"
        addressInputHasFocus && imeVisible -> "ime"
        addressInputHasFocus -> "address"
        dockPageVisible && dockPageFocusedDescendantHasFocus -> "dock-page-content"
        else -> "webview"
    }

    fun validate(
        effectiveWindowHasFocus: Boolean,
        activityWindowHasFocus: Boolean,
        modalWindowHasFocus: Boolean,
        ownerKind: String,
        ownerInstanceId: Long,
        ownerHasFocus: Boolean,
        ownerHasWindowFocus: Boolean,
        ownerModalKind: String,
        modalKinds: List<String>,
        modalInstanceIds: List<Long>,
        webViewHasFocus: Boolean,
        webViewHasWindowFocus: Boolean,
        addressInputHasFocus: Boolean,
        imeVisible: Boolean,
        suggestionPopupVisible: Boolean,
        dockPageVisible: Boolean,
        dockPageHostInstanceId: Long = 0L,
        dockPageFocusedDescendantInstanceId: Long = 0L,
        dockPageFocusedDescendantHasFocus: Boolean = false
    ): List<String> {
        val failures = ArrayList<String>()
        if (!effectiveWindowHasFocus) failures += "window-not-focused"
        if (ownerKind.isBlank() || ownerKind == "unknown") failures += "focus-owner-missing"
        if (ownerInstanceId <= 0L) failures += "focus-owner-instance-missing"
        if (!ownerHasFocus) failures += "focus-owner-not-focused"
        if (!ownerHasWindowFocus) failures += "focus-owner-window-not-focused"
        if (ownerKind == "dock-page") failures += "passive-dock-page-cannot-own-focus"

        if (modalKinds.isNotEmpty()) {
            if (ownerKind != "modal") failures += "modal-focus-owner-mismatch"
            if (!modalWindowHasFocus) failures += "modal-window-not-focused"
            if (modalInstanceIds.size != modalKinds.size) failures += "modal-identity-state-invalid"
            if (ownerModalKind.isBlank() || ownerModalKind != modalKinds.lastOrNull()) {
                failures += "focus-owner-modal-kind-mismatch"
            }
            if (ownerInstanceId <= 0L || ownerInstanceId != modalInstanceIds.lastOrNull()) {
                failures += "focus-owner-modal-instance-mismatch"
            }
            return failures
        }

        if (ownerKind == "modal" || ownerModalKind.isNotBlank() || modalWindowHasFocus) {
            failures += "stale-modal-focus-owner"
        }
        when {
            suggestionPopupVisible -> if (ownerKind != "suggestion") failures += "suggestion-focus-owner-mismatch"
            imeVisible -> if (ownerKind != "ime") failures += "ime-focus-owner-mismatch"
            addressInputHasFocus -> if (ownerKind != "address") failures += "address-focus-owner-mismatch"
            ownerKind == "dock-page-content" -> {
                if (!dockPageVisible) failures += "dock-page-content-without-visible-host"
                if (!dockPageFocusedDescendantHasFocus) failures += "dock-page-content-descendant-not-focused"
                if (dockPageFocusedDescendantInstanceId <= 0L || ownerInstanceId != dockPageFocusedDescendantInstanceId) {
                    failures += "dock-page-content-identity-mismatch"
                }
                if (dockPageHostInstanceId > 0L && ownerInstanceId == dockPageHostInstanceId) {
                    failures += "passive-dock-page-host-selected-as-owner"
                }
            }
            dockPageVisible && dockPageFocusedDescendantHasFocus -> {
                failures += "dock-page-descendant-owner-mismatch"
            }
            else -> {
                if (ownerKind != "webview") failures += "webview-focus-owner-mismatch"
                if (!activityWindowHasFocus) failures += "activity-window-not-focused"
                if (!webViewHasFocus) failures += "webview-not-focused"
                if (!webViewHasWindowFocus) failures += "webview-window-not-focused"
            }
        }
        return failures
    }
}
