package vn.nongquangvinh.nqvbrowser

/**
 * Readiness is deliberately stronger than receiver registration or Activity RESUMED.
 * A host may dispatch a navigation snapshot only after the focused, immutable UI state
 * has been published for this exact process/Activity generation and cache revision.
 */
internal object AcceptanceSnapshotReadinessContract {
    const val MAX_CACHE_AGE_MS = 15_000L
    const val CACHE_REQUEST_ID = "nqv-live-navigation-cache"

    fun validate(
        state: String,
        processName: String,
        expectedProcessName: String,
        processInstanceId: String,
        expectedProcessInstanceId: String,
        pid: Int,
        expectedPid: Int,
        activityName: String,
        expectedActivityName: String,
        activityInstanceId: Int,
        expectedActivityInstanceId: Int,
        activityResumed: Boolean,
        activityForeground: Boolean,
        windowHasFocus: Boolean,
        webViewHasFocus: Boolean,
        webViewHasWindowFocus: Boolean,
        cacheRequestId: String,
        expectedCacheRequestId: String = CACHE_REQUEST_ID,
        cacheRevision: Long,
        payloadRevision: Long,
        capturedAtElapsedRealtimeMs: Long,
        nowElapsedRealtimeMs: Long,
        tabId: String,
        pageKind: String,
        modalCount: Int,
        modalKinds: List<String>
    ): List<String> {
        val failures = ArrayList<String>()
        if (state != "ready") failures += "snapshot-not-ready"
        if (processName != expectedProcessName) failures += "process-name-mismatch"
        if (processInstanceId.isBlank() || processInstanceId != expectedProcessInstanceId) failures += "process-instance-mismatch"
        if (pid <= 0 || pid != expectedPid) failures += "pid-mismatch"
        if (activityName != expectedActivityName) failures += "activity-name-mismatch"
        if (activityInstanceId <= 0 || activityInstanceId != expectedActivityInstanceId) failures += "activity-instance-mismatch"
        if (!activityResumed) failures += "activity-not-resumed"
        if (!activityForeground) failures += "activity-not-foreground"
        if (!windowHasFocus) failures += "window-not-focused"
        if (!webViewHasFocus) failures += "webview-not-focused"
        if (!webViewHasWindowFocus) failures += "webview-window-not-focused"
        if (cacheRequestId != expectedCacheRequestId) failures += "cache-request-id-mismatch"
        if (cacheRevision <= 0L) failures += "cache-revision-missing"
        if (payloadRevision != cacheRevision) failures += "cache-revision-mismatch"
        if (capturedAtElapsedRealtimeMs <= 0L || nowElapsedRealtimeMs < capturedAtElapsedRealtimeMs) {
            failures += "cache-capture-time-invalid"
        } else if (nowElapsedRealtimeMs - capturedAtElapsedRealtimeMs > MAX_CACHE_AGE_MS) {
            failures += "cache-stale"
        }
        if (tabId.isBlank()) failures += "active-tab-missing"
        if (pageKind !in setOf("home", "website", "other")) failures += "page-kind-invalid"
        if (modalCount < 0 || modalCount != modalKinds.size) failures += "modal-state-invalid"
        return failures
    }
}
