package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class NavigationSnapshotHomeDomRefinementContractTest {
    private fun mayPublish(
        cacheOnly: Boolean = true,
        expectedCacheRevision: Long = 17L,
        currentCacheRevision: Long = 17L,
        expectedUiStateRevision: Long = 42L,
        currentUiStateRevision: Long = 42L,
        ownerMatches: Boolean = true,
        activeTabMatches: Boolean = true,
        webViewMatches: Boolean = true,
        pageUrlMatches: Boolean = true,
        activityForeground: Boolean = true
    ) = NavigationSnapshotHomeDomRefinementContract.mayPublishSharedCacheRefinement(
        cacheOnly = cacheOnly,
        expectedCacheRevision = expectedCacheRevision,
        currentCacheRevision = currentCacheRevision,
        expectedUiStateRevision = expectedUiStateRevision,
        currentUiStateRevision = currentUiStateRevision,
        ownerMatches = ownerMatches,
        activeTabMatches = activeTabMatches,
        webViewMatches = webViewMatches,
        pageUrlMatches = pageUrlMatches,
        activityForeground = activityForeground
    )

    @Test
    fun requestScopedSnapshotCannotRefineSharedReadinessCache() {
        assertFalse(mayPublish(cacheOnly = false))
    }

    @Test
    fun exactLiveCacheOwnerAndUiRevisionCanPublishRefinement() {
        assertTrue(mayPublish())
        assertEquals(
            18L,
            NavigationSnapshotHomeDomRefinementContract.nextCacheRevision(17L)
        )
    }

    @Test
    fun staleCacheRevisionCannotOverwriteNewerPublication() {
        assertFalse(mayPublish(expectedCacheRevision = 17L, currentCacheRevision = 18L))
    }

    @Test
    fun changedUiRevisionCannotRepublishReadyForOldCapture() {
        assertFalse(mayPublish(expectedUiStateRevision = 42L, currentUiStateRevision = 43L))
    }

    @Test
    fun replacementActivityCannotPublishIntoCurrentOwnerCache() {
        assertFalse(mayPublish(ownerMatches = false))
    }

    @Test
    fun tabSwitchCannotPublishPreviousHomeDom() {
        assertFalse(mayPublish(activeTabMatches = false))
    }

    @Test
    fun webViewReplacementCannotPublishPreviousHomeDom() {
        assertFalse(mayPublish(webViewMatches = false))
    }

    @Test
    fun urlNavigationCannotPublishOldHomeDom() {
        assertFalse(mayPublish(pageUrlMatches = false))
    }

    @Test
    fun backgroundActivityCannotPublishReadinessRefinement() {
        assertFalse(mayPublish(activityForeground = false))
    }

    @Test
    fun invalidCacheRevisionCannotBeAdvanced() {
        assertEquals(0L, NavigationSnapshotHomeDomRefinementContract.nextCacheRevision(0L))
    }
}
