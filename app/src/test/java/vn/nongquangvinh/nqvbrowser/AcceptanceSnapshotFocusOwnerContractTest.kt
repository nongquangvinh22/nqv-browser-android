package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class AcceptanceSnapshotFocusOwnerContractTest {
    private fun validate(
        ownerKind: String = "webview", ownerId: Long = 101L,
        modalKinds: List<String> = emptyList(), modalIds: List<Long> = emptyList(),
        ownerModalKind: String = "", effectiveWindow: Boolean = true,
        activityWindow: Boolean = true, modalWindow: Boolean = false,
        ownerFocus: Boolean = true, ownerWindow: Boolean = true,
        webFocus: Boolean = true, webWindow: Boolean = true,
        address: Boolean = false, ime: Boolean = false,
        suggestion: Boolean = false, dock: Boolean = false,
        dockHostId: Long = 0L, dockContentId: Long = 0L, dockContentFocus: Boolean = false
    ) = AcceptanceSnapshotFocusOwnerContract.validate(
        effectiveWindowHasFocus = effectiveWindow, activityWindowHasFocus = activityWindow,
        modalWindowHasFocus = modalWindow, ownerKind = ownerKind,
        ownerInstanceId = ownerId, ownerHasFocus = ownerFocus,
        ownerHasWindowFocus = ownerWindow, ownerModalKind = ownerModalKind,
        modalKinds = modalKinds, modalInstanceIds = modalIds,
        webViewHasFocus = webFocus, webViewHasWindowFocus = webWindow,
        addressInputHasFocus = address, imeVisible = ime,
        suggestionPopupVisible = suggestion, dockPageVisible = dock,
        dockPageHostInstanceId = dockHostId,
        dockPageFocusedDescendantInstanceId = dockContentId,
        dockPageFocusedDescendantHasFocus = dockContentFocus
    )

    @Test fun ownerResolutionRejectsStaleImeInsetsAfterAddressLosesFocus() {
        fun owner(modal: Boolean = false, suggestion: Boolean = false, addressFocused: Boolean = false,
                  imeVisible: Boolean = false, dock: Boolean = false,
                  dockContentFocused: Boolean = false) = AcceptanceSnapshotFocusOwnerContract.resolveOwnerKind(
            modalVisible = modal, suggestionPopupVisible = suggestion, addressInputHasFocus = addressFocused,
            imeVisible = imeVisible, dockPageVisible = dock,
            dockPageFocusedDescendantHasFocus = dockContentFocused
        )
        // Private close -> normal restore -> bookmarks dialog shown and dismissed.
        assertEquals("webview", owner())
        assertEquals("modal", owner(modal = true))
        assertEquals("webview", owner())
        assertEquals("ime", owner(addressFocused = true, imeVisible = true))
        // A stale WindowInsets bit after dismiss/submit cannot relabel the focused WebView.
        assertEquals("webview", owner(imeVisible = true))
        assertEquals("webview", owner(addressFocused = false, imeVisible = true))
    }

    @Test fun blankFocusOwnerIsRejectedInsteadOfImplicitlyAcceptingWebView() {
        assertTrue(validate(ownerKind = "").contains("focus-owner-missing"))
        assertTrue(validate(ownerKind = "unknown").contains("focus-owner-missing"))
    }

    @Test fun webViewOwnerRequiresRealWebViewAndActivityWindowFocus() {
        assertTrue(validate().isEmpty())
        assertTrue(validate(webFocus = false).contains("webview-not-focused"))
        assertTrue(validate(webWindow = false).contains("webview-window-not-focused"))
        assertTrue(validate(activityWindow = false).contains("activity-window-not-focused"))
    }

    @Test fun modalOwnerCanRemainReadyWhileCoveredWebViewAndActivityWindowAreNot() {
        assertTrue(validate(
            ownerKind = "modal", ownerId = 902L, modalKinds = listOf("history", "tabs"),
            modalIds = listOf(901L, 902L), ownerModalKind = "tabs",
            activityWindow = false, modalWindow = true, webFocus = false, webWindow = false
        ).isEmpty())
    }

    @Test fun modalKindAndDialogInstanceAreBothRequired() {
        assertTrue(validate(
            ownerKind = "modal", ownerId = 901L, modalKinds = listOf("history", "tabs"),
            modalIds = listOf(901L, 902L), ownerModalKind = "tabs",
            activityWindow = false, modalWindow = true, webFocus = false, webWindow = false
        ).contains("focus-owner-modal-instance-mismatch"))
        assertTrue(validate(
            ownerKind = "modal", ownerId = 901L, modalKinds = listOf("tabs"),
            modalIds = listOf(901L), ownerModalKind = "downloads",
            activityWindow = false, modalWindow = true, webFocus = false, webWindow = false
        ).contains("focus-owner-modal-kind-mismatch"))
        assertTrue(validate(
            ownerKind = "modal", ownerId = 901L, modalKinds = listOf("history", "tabs"),
            modalIds = listOf(901L), ownerModalKind = "tabs",
            activityWindow = false, modalWindow = true, webFocus = false, webWindow = false
        ).contains("modal-identity-state-invalid"))
        assertTrue(validate(
            ownerKind = "webview", modalKinds = listOf("tabs"),
            modalIds = listOf(901L), activityWindow = true, webFocus = true, webWindow = true
        ).contains("modal-focus-owner-mismatch"))
    }

    @Test fun addressImeSuggestionAndDockOwnFocusWithoutWebViewFocus() {
        assertTrue(validate(ownerKind = "address", address = true, webFocus = false, webWindow = false).isEmpty())
        assertTrue(validate(ownerKind = "ime", address = true, ime = true, webFocus = false, webWindow = false).isEmpty())
        assertTrue(validate(ownerKind = "suggestion", suggestion = true, webFocus = false, webWindow = false).isEmpty())
        assertTrue(validate(
            ownerKind = "dock-page-content", ownerId = 702L, dock = true,
            webFocus = false, webWindow = true,
            dockHostId = 701L, dockContentId = 702L, dockContentFocus = true
        ).isEmpty())
    }

    @Test fun focusableOmniboxSuggestionOwnsFocusWhileImeIsVisible() {
        assertTrue(validate(
            ownerKind = "suggestion", suggestion = true, ime = true,
            address = true, webFocus = false, webWindow = false
        ).isEmpty())
    }

    @Test fun modalDismissalCannotReuseStaleModalOwner() {
        assertTrue(validate(
            ownerKind = "modal", ownerId = 901L, ownerModalKind = "tabs",
            activityWindow = false, modalWindow = true
        ).contains("stale-modal-focus-owner"))
    }

    @Test fun ownerIdentityAndWindowFocusSignalsRemainMandatory() {
        assertTrue(validate(ownerId = 0L).contains("focus-owner-instance-missing"))
        assertTrue(validate(ownerFocus = false).contains("focus-owner-not-focused"))
        assertTrue(validate(ownerWindow = false).contains("focus-owner-window-not-focused"))
        assertTrue(validate(effectiveWindow = false).contains("window-not-focused"))
    }

    @Test
    fun dialogShownSnapshotUsesExactModalWindowAfterActivityWindowLosesFocus() {
        val failures = validate(
            ownerKind = "modal",
            ownerId = 9042L,
            modalKinds = listOf("tabs"),
            modalIds = listOf(9042L),
            ownerModalKind = "tabs",
            effectiveWindow = true,
            activityWindow = false,
            modalWindow = true,
            ownerFocus = true,
            ownerWindow = true,
            webFocus = true,
            webWindow = false
        )
        assertTrue("the dialog Window, not the covered Activity/WebView, owns focus", failures.isEmpty())
    }

    @Test
    fun dialogDismissedSnapshotRequiresRestoredActivityAndWebViewWindowFocus() {
        assertTrue(validate(
            ownerKind = "webview",
            ownerId = 26738895L,
            modalKinds = emptyList(),
            modalIds = emptyList(),
            ownerModalKind = "",
            effectiveWindow = true,
            activityWindow = true,
            modalWindow = false,
            ownerFocus = true,
            ownerWindow = true,
            webFocus = true,
            webWindow = true
        ).isEmpty())
        assertTrue(validate(
            ownerKind = "webview",
            ownerId = 26738895L,
            modalKinds = emptyList(),
            modalIds = emptyList(),
            ownerModalKind = "",
            effectiveWindow = false,
            activityWindow = false,
            modalWindow = false,
            ownerFocus = true,
            ownerWindow = false,
            webFocus = true,
            webWindow = false
        ).contains("window-not-focused"))
    }

    @Test
    fun windowFocusLossAndGainCannotReuseThePreviousModalOwner() {
        val modalReady = validate(
            ownerKind = "modal",
            ownerId = 9042L,
            modalKinds = listOf("tabs"),
            modalIds = listOf(9042L),
            ownerModalKind = "tabs",
            effectiveWindow = true,
            activityWindow = false,
            modalWindow = true,
            webFocus = true,
            webWindow = false
        )
        assertTrue(modalReady.isEmpty())

        val restoredWebView = validate(
            ownerKind = "webview",
            ownerId = 26738895L,
            modalKinds = emptyList(),
            modalIds = emptyList(),
            ownerModalKind = "",
            effectiveWindow = true,
            activityWindow = true,
            modalWindow = false,
            webFocus = true,
            webWindow = true
        )
        assertTrue(restoredWebView.isEmpty())

        val staleModalAfterDismiss = validate(
            ownerKind = "modal",
            ownerId = 9042L,
            modalKinds = emptyList(),
            modalIds = emptyList(),
            ownerModalKind = "tabs",
            effectiveWindow = true,
            activityWindow = true,
            modalWindow = false,
            webFocus = true,
            webWindow = true
        )
        assertTrue(staleModalAfterDismiss.contains("stale-modal-focus-owner"))
    }

    @Test
    fun passiveDockPageHostIsNeverResolvedAsFocusOwner() {
        assertEquals("webview", AcceptanceSnapshotFocusOwnerContract.resolveOwnerKind(false, false, false, false, true))
        assertEquals("address", AcceptanceSnapshotFocusOwnerContract.resolveOwnerKind(false, false, true, false, true))
        assertEquals("ime", AcceptanceSnapshotFocusOwnerContract.resolveOwnerKind(false, false, true, true, true))
    }

    @Test
    fun focusedDockPageDescendantUsesItsOwnIdentityInsteadOfPassiveHost() {
        assertEquals("dock-page-content", AcceptanceSnapshotFocusOwnerContract.resolveOwnerKind(
            false, false, false, false, true, dockPageFocusedDescendantHasFocus = true
        ))
        assertTrue(validate(
            ownerKind = "dock-page-content", ownerId = 702L, dock = true,
            webFocus = false, webWindow = true, ownerFocus = true, ownerWindow = true,
            dockHostId = 701L, dockContentId = 702L, dockContentFocus = true
        ).isEmpty())
    }

    @Test
    fun legacyPassiveDockPageOwnerAndUnfocusedDockChildFailClosed() {
        val hostFailures = validate(
            ownerKind = "dock-page", ownerId = 701L, dock = true,
            ownerFocus = false, ownerWindow = true, webFocus = true, webWindow = true, dockHostId = 701L
        )
        assertTrue(hostFailures.contains("passive-dock-page-cannot-own-focus"))
        assertTrue(hostFailures.contains("focus-owner-not-focused"))
        val childFailures = validate(
            ownerKind = "dock-page-content", ownerId = 702L, dock = true,
            ownerFocus = false, ownerWindow = true, webFocus = false, webWindow = true,
            dockHostId = 701L, dockContentId = 702L, dockContentFocus = false
        )
        assertTrue(childFailures.contains("focus-owner-not-focused"))
        assertTrue(childFailures.contains("dock-page-content-descendant-not-focused"))
    }

    @Test
    fun dockPageDescendantCannotBorrowHostIdentityOrPassWhenHidden() {
        assertTrue(validate(
            ownerKind = "dock-page-content", ownerId = 701L, dock = true,
            dockHostId = 701L, dockContentId = 702L, dockContentFocus = true
        ).contains("dock-page-content-identity-mismatch"))
        assertTrue(validate(
            ownerKind = "dock-page-content", ownerId = 702L, dock = false,
            dockHostId = 701L, dockContentId = 702L, dockContentFocus = true
        ).contains("dock-page-content-without-visible-host"))
    }

    @Test
    fun closingDockPageRestoresWebViewOrAddressAsRealOwner() {
        assertEquals("webview", AcceptanceSnapshotFocusOwnerContract.resolveOwnerKind(false, false, false, false, false))
        assertEquals("address", AcceptanceSnapshotFocusOwnerContract.resolveOwnerKind(false, false, true, false, false))
        assertTrue(validate(ownerKind = "webview", webFocus = true, webWindow = true).isEmpty())
        assertTrue(validate(ownerKind = "address", ownerId = 203L, address = true, webFocus = false, webWindow = false).isEmpty())
    }

    @Test
    fun emulator1093VisibleDockHostAndWebViewFocusAreNotConflated() {
        val passiveHost = validate(
            ownerKind = "webview", ownerId = 54112300L, activityWindow = true,
            dock = true, dockHostId = 133869752L, dockContentId = 0L,
            dockContentFocus = false, webFocus = true, webWindow = true
        )
        assertTrue(passiveHost.isEmpty())
        val exactDockChild = validate(
            ownerKind = "dock-page-content", ownerId = 133869753L, activityWindow = true,
            dock = true, dockHostId = 133869752L, dockContentId = 133869753L,
            dockContentFocus = true, webFocus = false, webWindow = true
        )
        assertTrue(exactDockChild.isEmpty())
        val staleChild = validate(
            ownerKind = "dock-page-content", ownerId = 133869753L, activityWindow = true,
            dock = true, dockHostId = 133869752L, dockContentId = 133869753L,
            dockContentFocus = false, webFocus = false, webWindow = true
        )
        assertTrue(staleChild.contains("dock-page-content-descendant-not-focused"))
        val wrongChild = validate(
            ownerKind = "dock-page-content", ownerId = 133869753L, activityWindow = true,
            dock = true, dockHostId = 133869752L, dockContentId = 133869754L,
            dockContentFocus = true, webFocus = false, webWindow = true
        )
        assertTrue(wrongChild.contains("dock-page-content-identity-mismatch"))
    }

    @Test
    fun focusedModalChildRemainsOwnerAboveVisibleDockPage() {
        assertEquals("modal", AcceptanceSnapshotFocusOwnerContract.resolveOwnerKind(
            true, false, false, false, true, dockPageFocusedDescendantHasFocus = true
        ))
        assertTrue(validate(
            ownerKind = "modal", ownerId = 902L,
            modalKinds = listOf("history", "tabs"), modalIds = listOf(901L, 902L),
            ownerModalKind = "tabs", activityWindow = false, modalWindow = true,
            webFocus = false, webWindow = false, dock = true, dockHostId = 701L, dockContentId = 702L
        ).isEmpty())
    }

    @Test
    fun addressAndImeTransitionsRemainValidWhenDockPageIsVisible() {
        assertEquals("address", AcceptanceSnapshotFocusOwnerContract.resolveOwnerKind(false, false, true, false, true))
        assertEquals("ime", AcceptanceSnapshotFocusOwnerContract.resolveOwnerKind(false, false, true, true, true))
        assertEquals("webview", AcceptanceSnapshotFocusOwnerContract.resolveOwnerKind(false, false, false, true, true))
        assertTrue(validate(ownerKind = "address", ownerId = 203L, address = true, dock = true, webFocus = false, webWindow = false).isEmpty())
        assertTrue(validate(ownerKind = "ime", ownerId = 203L, address = true, ime = true, dock = true, webFocus = false, webWindow = false).isEmpty())
    }

}