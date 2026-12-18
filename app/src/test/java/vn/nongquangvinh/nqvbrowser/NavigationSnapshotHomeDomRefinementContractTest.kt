package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class NavigationSnapshotHomeDomRefinementContractTest {
    private fun publish(
        cacheOnly: Boolean = true, expected: Long = 17L, current: Long = 17L,
        uiExpected: Long = 42L, uiCurrent: Long = 42L,
        owner: Boolean = true, tab: Boolean = true, web: Boolean = true,
        url: Boolean = true, foreground: Boolean = true,
        previous: String? = null, next: String? = null
    ) = NavigationSnapshotHomeDomRefinementContract.mayPublishSharedCacheRefinement(
        cacheOnly, expected, current, uiExpected, uiCurrent, owner, tab, web, url,
        foreground, previous, next
    )

    @Test fun requestScopedSnapshotCannotRefineSharedCache() {
        assertFalse(publish(cacheOnly = false))
    }

    @Test fun exactLiveOwnerCanPublishFirstDomRefinement() {
        assertTrue(publish())
        assertEquals(18L, NavigationSnapshotHomeDomRefinementContract.nextCacheRevision(17L))
    }

    @Test fun identicalDomRepeatedlyDoesNotAdvanceRevisionOrRepublish() {
        val fp = "ready=true|url=nqv://home|input=q|visible=true"
        repeat(8) {
            assertFalse(publish(previous = fp, next = fp))
            assertEquals(17L, NavigationSnapshotHomeDomRefinementContract.nextCacheRevision(17L, fp, fp))
        }
    }

    @Test fun oneMeaningfulDomChangeAdvancesExactlyOnce() {
        val before = "ready=true|url=nqv://home|input=q|visible=true"
        val after = "ready=true|url=nqv://home|input=q|visible=false"
        assertTrue(publish(previous = before, next = after))
        assertEquals(18L, NavigationSnapshotHomeDomRefinementContract.nextCacheRevision(17L, before, after))
        assertFalse(publish(previous = after, next = after))
        assertEquals(18L, NavigationSnapshotHomeDomRefinementContract.nextCacheRevision(18L, after, after))
    }

    @Test fun staleCacheAndUiRevisionsAreRejected() {
        assertFalse(publish(expected = 17L, current = 18L))
        assertFalse(publish(uiExpected = 42L, uiCurrent = 43L))
    }

    @Test fun staleActivityTabWebViewUrlAndForegroundAreRejected() {
        assertFalse(publish(owner = false))
        assertFalse(publish(tab = false))
        assertFalse(publish(web = false))
        assertFalse(publish(url = false))
        assertFalse(publish(foreground = false))
    }

    @Test fun invalidCacheRevisionCannotBeAdvanced() {
        assertEquals(0L, NavigationSnapshotHomeDomRefinementContract.nextCacheRevision(0L))
    }
}
