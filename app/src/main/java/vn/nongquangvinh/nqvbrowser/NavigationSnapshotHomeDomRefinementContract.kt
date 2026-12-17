package vn.nongquangvinh.nqvbrowser

/**
 * Guards asynchronous home-DOM enrichment of the shared readiness cache.
 *
 * Request-scoped snapshots have their own nonce AtomicFile and must never update
 * the live cache. A cache-only callback may refine only the exact captured cache
 * and UI revision while the same foreground Activity/tab/WebView/URL still owns it.
 */
internal object NavigationSnapshotHomeDomRefinementContract {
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
        activityForeground: Boolean
    ): Boolean =
        cacheOnly &&
            expectedCacheRevision > 0L &&
            expectedCacheRevision == currentCacheRevision &&
            expectedUiStateRevision > 0L &&
            expectedUiStateRevision == currentUiStateRevision &&
            ownerMatches &&
            activeTabMatches &&
            webViewMatches &&
            pageUrlMatches &&
            activityForeground

    fun nextCacheRevision(currentCacheRevision: Long): Long =
        if (currentCacheRevision > 0L) currentCacheRevision + 1L else 0L
}
