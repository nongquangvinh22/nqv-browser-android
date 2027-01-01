package vn.nongquangvinh.nqvbrowser

/**
 * Readiness is deliberately stronger than receiver registration or Activity RESUMED.
 * A host may dispatch only after an immutable snapshot of the current UI/focus owner
 * has been published for this exact process/Activity/cache/UI-state generation.
 */
internal object AcceptanceSnapshotReadinessContract {
    const val MAX_CACHE_AGE_MS = 15_000L
    const val CACHE_REQUEST_ID = "nqv-live-navigation-cache"

    private data class Identity(
        val processId: Int,
        val processName: String,
        val activityName: String
    )

    /**
     * Keep the three identity inputs explicit. Static acceptance checks parse this
     * helper call and its implementation instead of requiring these comparisons to
     * be duplicated inline in validate().
     */
    private fun identityMatches(
        state: Identity,
        expectedProcessId: Int,
        expectedProcessName: String,
        expectedActivityName: String
    ): Boolean =
        state.processId == expectedProcessId &&
            state.processName == expectedProcessName &&
            state.activityName == expectedActivityName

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
        expectedTabId: String = tabId,
        expectedPageKind: String = pageKind,
        modalCount: Int,
        modalKinds: List<String>,
        uiStateRevision: Long = 0L,
        expectedUiStateRevision: Long = uiStateRevision
    ): List<String> {
        val failures = ArrayList<String>()
        if (state != "ready") failures += "snapshot-not-ready"
        val identityIsValid = identityMatches(
            state = Identity(
                processId = pid,
                processName = processName,
                activityName = activityName
            ),
            expectedProcessId = expectedPid,
            expectedProcessName = expectedProcessName,
            expectedActivityName = expectedActivityName
        )
        if (!identityIsValid) {
            if (processName != expectedProcessName) failures += "process-name-mismatch"
            if (pid <= 0 || pid != expectedPid) failures += "pid-mismatch"
            if (activityName != expectedActivityName) failures += "activity-name-mismatch"
        }
        if (processInstanceId.isBlank() || processInstanceId != expectedProcessInstanceId) failures += "process-instance-mismatch"
        if (activityInstanceId <= 0 || activityInstanceId != expectedActivityInstanceId) failures += "activity-instance-mismatch"
        if (!activityResumed) failures += "activity-not-resumed"
        if (!activityForeground) failures += "activity-not-foreground"
        // windowHasFocus represents the effective window of the current focus owner.
        // WebView focus is validated by AcceptanceSnapshotFocusOwnerContract only when
        // the WebView itself owns interaction; modal/address/IME/dock surfaces differ.
        if (!windowHasFocus) failures += "window-not-focused"
        if (cacheRequestId != expectedCacheRequestId) failures += "cache-request-id-mismatch"
        if (cacheRevision <= 0L) failures += "cache-revision-missing"
        if (payloadRevision != cacheRevision) failures += "cache-revision-mismatch"
        if (capturedAtElapsedRealtimeMs <= 0L || nowElapsedRealtimeMs < capturedAtElapsedRealtimeMs) {
            failures += "cache-capture-time-invalid"
        } else if (nowElapsedRealtimeMs - capturedAtElapsedRealtimeMs > MAX_CACHE_AGE_MS) {
            failures += "cache-stale"
        }
        if (tabId.isBlank()) failures += "active-tab-missing"
        if (expectedTabId.isBlank() || tabId != expectedTabId) failures += "active-tab-mismatch"
        if (pageKind !in setOf("home", "website", "other")) failures += "page-kind-invalid"
        if (expectedPageKind !in setOf("home", "website", "other")) failures += "expected-page-kind-invalid"
        else if (pageKind != expectedPageKind) failures += "page-kind-mismatch"
        if (modalCount < 0 || modalCount != modalKinds.size) failures += "modal-state-invalid"
        if (uiStateRevision <= 0L) failures += "ui-state-revision-missing"
        if (uiStateRevision != expectedUiStateRevision) failures += "ui-state-revision-mismatch"
        return failures
    }
}
