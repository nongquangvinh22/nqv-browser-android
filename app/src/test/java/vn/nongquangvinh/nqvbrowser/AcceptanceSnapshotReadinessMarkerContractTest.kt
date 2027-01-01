package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotSame
import org.junit.Assert.assertSame
import org.junit.Test

class AcceptanceSnapshotReadinessMarkerContractTest {
    private fun modalIdentity() = AcceptanceSnapshotReadinessMarkerContract.Identity(
        tabId = "tab-live-42",
        pageKind = "website",
        webViewUrl = "https://fixture.test/tabs",
        webViewTitle = "Current tab title",
        effectiveWindowHasFocus = true,
        activityWindowHasFocus = false,
        modalWindowHasFocus = true,
        focusOwnerKind = "modal",
        focusOwnerInstanceId = 9042L,
        focusOwnerHasFocus = true,
        focusOwnerHasWindowFocus = true,
        focusOwnerModalKind = "tabs",
        modalKinds = listOf("tabs"),
        modalInstanceIds = listOf(9042L),
        addressInputHasFocus = false,
        imeVisible = false,
        suggestionPopupVisible = false,
        dockPageVisible = false,
        webViewHasFocus = true,
        webViewHasWindowFocus = false
    )

    private fun webViewIdentity() = modalIdentity().copy(
        effectiveWindowHasFocus = true,
        activityWindowHasFocus = true,
        modalWindowHasFocus = false,
        focusOwnerKind = "webview",
        focusOwnerInstanceId = 26738895L,
        focusOwnerHasFocus = true,
        focusOwnerHasWindowFocus = true,
        focusOwnerModalKind = "",
        modalKinds = emptyList(),
        modalInstanceIds = emptyList(),
        webViewHasWindowFocus = true
    )

    @Test
    fun cacheMissingPendingMarkerRetainsFullLiveTabAndModalIdentity() {
        val live = modalIdentity()
        val resolved = AcceptanceSnapshotReadinessMarkerContract.resolve(
            snapshot = null,
            live = live
        )
        assertEquals(live, resolved)
        assertEquals("tab-live-42", resolved.tabId)
        assertEquals("website", resolved.pageKind)
        assertEquals("modal", resolved.focusOwnerKind)
        assertEquals("tabs", resolved.focusOwnerModalKind)
        assertEquals(listOf(9042L), resolved.modalInstanceIds)
        assertEquals(false, resolved.activityWindowHasFocus)
        assertEquals(true, resolved.modalWindowHasFocus)
    }

    @Test
    fun modalDismissedPendingMarkerUsesRestoredWebViewIdentity() {
        val live = webViewIdentity()
        val resolved = AcceptanceSnapshotReadinessMarkerContract.resolve(null, live)
        assertEquals("tab-live-42", resolved.tabId)
        assertEquals("webview", resolved.focusOwnerKind)
        assertEquals("", resolved.focusOwnerModalKind)
        assertEquals(emptyList<Long>(), resolved.modalInstanceIds)
        assertEquals(true, resolved.activityWindowHasFocus)
        assertEquals(true, resolved.webViewHasWindowFocus)
    }

    @Test
    fun notReadyMarkerUsesLiveOwnerInsteadOfStaleCapturedModalIdentity() {
        val staleCaptured = modalIdentity()
        val liveRestored = webViewIdentity().copy(focusOwnerInstanceId = 712345L)
        val resolved = AcceptanceSnapshotReadinessMarkerContract.resolve(
            snapshot = staleCaptured, live = liveRestored, snapshotValidatedReady = false
        )
        assertEquals(liveRestored, resolved)
        assertEquals("webview", resolved.focusOwnerKind)
        assertEquals(712345L, resolved.focusOwnerInstanceId)
        assertEquals(emptyList<String>(), resolved.modalKinds)
    }

    @Test
    fun readyMarkerPreservesDockHostAndFocusedDescendantIdentity() {
        val captured = webViewIdentity().copy(
            dockPageVisible = true,
            focusOwnerKind = "dock-page-content",
            focusOwnerInstanceId = 133869753L,
            focusOwnerHasFocus = true,
            focusOwnerHasWindowFocus = true,
            webViewHasFocus = false,
            webViewHasWindowFocus = true,
            dockPageHostInstanceId = 133869752L,
            dockPageFocusedDescendantInstanceId = 133869753L,
            dockPageFocusedDescendantHasFocus = true
        )
        val resolved = AcceptanceSnapshotReadinessMarkerContract.resolve(captured, webViewIdentity())
        assertSame(captured, resolved)
        assertEquals(133869752L, resolved.dockPageHostInstanceId)
        assertEquals(133869753L, resolved.dockPageFocusedDescendantInstanceId)
        assertEquals(true, resolved.dockPageFocusedDescendantHasFocus)
    }

    @Test
    fun capturedSnapshotIdentityIsNeverReplacedByLaterLiveState() {
        val captured = webViewIdentity()
        val live = modalIdentity()
        val resolved = AcceptanceSnapshotReadinessMarkerContract.resolve(captured, live)
        assertSame(captured, resolved)
        assertNotSame(live, resolved)
        assertEquals("webview", resolved.focusOwnerKind)
    }
}
