package vn.nongquangvinh.nqvbrowser

/**
 * Describes which visible UI surface owns interaction when an immutable navigation
 * snapshot is captured. WebView focus is required only when the WebView is the owner.
 * A modal owns a separate Window; address/IME, suggestion and dock surfaces own their
 * own focus without borrowing focus from the covered WebView.
 */
internal object AcceptanceSnapshotFocusOwnerContract {
    fun resolveOwnerKind(
        modalVisible: Boolean,
        suggestionPopupVisible: Boolean,
        addressInputHasFocus: Boolean,
        imeVisible: Boolean,
        dockPageVisible: Boolean
    ): String = when {
        modalVisible -> "modal"
        suggestionPopupVisible -> "suggestion"
        addressInputHasFocus && imeVisible -> "ime"
        dockPageVisible -> "dock-page"
        addressInputHasFocus -> "address"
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
        dockPageVisible: Boolean
    ): List<String> {
        val failures = ArrayList<String>()
        if (!effectiveWindowHasFocus) failures += "window-not-focused"
        if (ownerKind.isBlank() || ownerKind == "unknown") failures += "focus-owner-missing"
        if (ownerInstanceId <= 0L) failures += "focus-owner-instance-missing"
        if (!ownerHasFocus) failures += "focus-owner-not-focused"
        if (!ownerHasWindowFocus) failures += "focus-owner-window-not-focused"

        if (modalKinds.isNotEmpty()) {
            if (ownerKind != "modal") failures += "modal-focus-owner-mismatch"
            if (!modalWindowHasFocus) failures += "modal-window-not-focused"
            if (modalInstanceIds.size != modalKinds.size) {
                failures += "modal-identity-state-invalid"
            }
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
            dockPageVisible -> if (ownerKind != "dock-page") failures += "dock-page-focus-owner-mismatch"
            addressInputHasFocus -> if (ownerKind != "address") failures += "address-focus-owner-mismatch"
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
