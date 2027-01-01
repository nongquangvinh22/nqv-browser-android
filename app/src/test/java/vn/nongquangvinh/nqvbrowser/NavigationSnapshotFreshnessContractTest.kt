package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertEquals
import org.junit.Test

class NavigationSnapshotFreshnessContractTest {
    private fun evaluate(
        capturedAt: Long = 10_000L,
        now: Long = 10_500L,
        cacheRevision: Long = 17L,
        payloadRevision: Long = cacheRevision,
        uiRevision: Long = 42L,
        expectedUiRevision: Long = uiRevision,
        ownerMatches: Boolean = true
    ) = NavigationSnapshotFreshnessContract.evaluate(
        capturedAtElapsedRealtimeMs = capturedAt,
        nowElapsedRealtimeMs = now,
        uiStateRevision = uiRevision,
        expectedUiStateRevision = expectedUiRevision,
        cacheRevision = cacheRevision,
        payloadRevision = payloadRevision,
        ownerMatches = ownerMatches
    )

    @Test
    fun idleHomeCacheExpiresEvenWhenUiRevisionAndOwnerIdentityDoNotChange() {
        assertEquals(
            NavigationSnapshotFreshnessContract.Status.CACHE_EXPIRED,
            evaluate(capturedAt = 10_000L, now = 37_195L, uiRevision = 42L, expectedUiRevision = 42L)
        )
    }

    @Test
    fun changedUiRevisionInvalidatesOtherwiseYoungCache() {
        assertEquals(
            NavigationSnapshotFreshnessContract.Status.UI_STATE_CHANGED,
            evaluate(now = 10_100L, uiRevision = 41L, expectedUiRevision = 42L)
        )
    }

    @Test
    fun onDemandRefreshPublishesFreshMatchingRevision() {
        assertEquals(
            NavigationSnapshotFreshnessContract.Status.FRESH,
            evaluate(capturedAt = 37_000L, now = 37_025L, cacheRevision = 18L, payloadRevision = 18L)
        )
    }

    @Test
    fun oldCacheRevisionCannotBeCertifiedAfterNewPublication() {
        assertEquals(
            NavigationSnapshotFreshnessContract.Status.CACHE_REVISION_MISMATCH,
            evaluate(cacheRevision = 17L, payloadRevision = 16L)
        )
    }

    @Test
    fun changedNormalOrPrivateOwnerIsRejected() {
        assertEquals(
            NavigationSnapshotFreshnessContract.Status.OWNER_CHANGED,
            evaluate(ownerMatches = false)
        )
    }

    @Test
    fun heartbeatRunsBeforeFreshnessWindowEnds() {
        assertEquals(5_000L, NavigationSnapshotFreshnessContract.HEARTBEAT_INTERVAL_MS)
        assertEquals(5_001L, NavigationSnapshotFreshnessContract.expiryDelayMs(10_000L))
    }
}
