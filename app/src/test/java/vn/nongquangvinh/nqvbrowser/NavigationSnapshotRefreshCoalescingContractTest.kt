package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class NavigationSnapshotRefreshCoalescingContractTest {
    private fun identity(tab: String = "tab-1", url: String = "nqv://home",
        owner: String = "webview", ownerId: Long = 21L, height: Int = 900) =
        NavigationSnapshotRefreshCoalescingContract.Identity(
            processInstanceId = "process-1", processId = 1234, activityInstanceId = 5678,
            resumeGeneration = 4L, tabId = tab, webViewInstanceId = 9012, pageUrl = url,
            pageTitle = "Home", webViewProgress = 100, uiStateRevision = 19L,
            focusOwnerKind = owner, focusOwnerInstanceId = ownerId,
            focusOwnerHasFocus = true, focusOwnerHasWindowFocus = true, activityWindowHasFocus = true,
            modalKinds = emptyList(), modalInstanceIds = emptyList(), addressInputHasFocus = false,
            imeVisible = false, suggestionPopupVisible = false, dockPageVisible = false,
            rootWidth = 420, rootHeight = height, webViewWidth = 420, webViewHeight = height,
            toolbarVisible = true
        )

    @Test fun sameIdentityCoalescesOnlyWhileRefreshIsInFlight() {
        val current = identity()
        assertTrue(NavigationSnapshotRefreshCoalescingContract.shouldCoalesce(current, identity(), true))
        assertFalse(NavigationSnapshotRefreshCoalescingContract.shouldCoalesce(current, identity(), false))
        assertFalse(NavigationSnapshotRefreshCoalescingContract.shouldCoalesce(null, identity(), true))
    }

    @Test fun tabUrlFocusAndLayoutChangesAreNotCoalesced() {
        val current = identity()
        assertFalse(NavigationSnapshotRefreshCoalescingContract.shouldCoalesce(current, identity(tab = "tab-2"), true))
        assertFalse(NavigationSnapshotRefreshCoalescingContract.shouldCoalesce(current, identity(url = "https://example.test/"), true))
        assertFalse(NavigationSnapshotRefreshCoalescingContract.shouldCoalesce(current, identity(owner = "modal", ownerId = 22L), true))
        assertFalse(NavigationSnapshotRefreshCoalescingContract.shouldCoalesce(current, identity(height = 820), true))
    }
}
