package vn.nongquangvinh.nqvbrowser

/** Guards async home-DOM enrichment of the shared readiness cache. */
internal object NavigationSnapshotHomeDomRefinementContract {
    fun homeDomFingerprintChanged(previous: String?, next: String): Boolean =
        previous == null || previous != next

    fun mayPublishSharedCacheRefinement(
        cacheOnly: Boolean,
        expectedCacheRevision: Long,
        currentCacheRevision: Long,
        expectedUiStateRevision: Long,
        currentUiStateRevision: Long,
        ownerMatches: Boolean,
        activeTabMatches: Boolean,
        webViewMatches: Boolean,
        pageUrlMatches: Boolean,
        activityForeground: Boolean,
        previousHomeDomFingerprint: String? = null,
        nextHomeDomFingerprint: String? = null
    ): Boolean =
        cacheOnly &&
            expectedCacheRevision > 0L &&
            expectedCacheRevision == currentCacheRevision &&
            expectedUiStateRevision > 0L &&
            expectedUiStateRevision == currentUiStateRevision &&
            ownerMatches && activeTabMatches && webViewMatches && pageUrlMatches &&
            activityForeground &&
            (nextHomeDomFingerprint == null ||
                homeDomFingerprintChanged(previousHomeDomFingerprint, nextHomeDomFingerprint))

    fun nextCacheRevision(
        currentCacheRevision: Long,
        previousHomeDomFingerprint: String? = null,
        nextHomeDomFingerprint: String? = null
    ): Long {
        if (currentCacheRevision <= 0L) return 0L
        if (nextHomeDomFingerprint != null &&
            !homeDomFingerprintChanged(previousHomeDomFingerprint, nextHomeDomFingerprint)
        ) return currentCacheRevision
        return currentCacheRevision + 1L
    }
}
