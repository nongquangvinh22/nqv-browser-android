package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class AcceptanceSnapshotReadinessContractTest {
    private fun readyEvidence(
        state: String = "ready",
        processName: String = "vn.nongquangvinh.nqvbrowser",
        expectedProcessName: String = processName,
        processInstanceId: String = "process-generation-2",
        pid: Int = 12339,
        expectedPid: Int = 12339,
        activityName: String = "MainActivity",
        expectedActivityName: String = activityName,
        activityInstanceId: Int = 59512194,
        cacheRevision: Long = 9L,
        payloadRevision: Long = cacheRevision,
        capturedAt: Long = 40_000L,
        now: Long = 40_120L,
        tabId: String = "tab-cold-restart",
        pageKind: String = "home",
        expectedTabId: String = tabId,
        expectedPageKind: String = pageKind,
        modalKinds: List<String> = emptyList(),
        activityResumed: Boolean = true,
        activityForeground: Boolean = true,
        windowHasFocus: Boolean = true,
        webViewHasFocus: Boolean = true,
        webViewHasWindowFocus: Boolean = true,
        uiStateRevision: Long = 12L,
        expectedUiStateRevision: Long = uiStateRevision
    ): List<String> = AcceptanceSnapshotReadinessContract.validate(
        state = state,
        processName = processName,
        expectedProcessName = expectedProcessName,
        processInstanceId = processInstanceId,
        expectedProcessInstanceId = "process-generation-2",
        pid = pid,
        expectedPid = expectedPid,
        activityName = activityName,
        expectedActivityName = expectedActivityName,
        activityInstanceId = activityInstanceId,
        expectedActivityInstanceId = 59512194,
        activityResumed = activityResumed,
        activityForeground = activityForeground,
        windowHasFocus = windowHasFocus,
        webViewHasFocus = webViewHasFocus,
        webViewHasWindowFocus = webViewHasWindowFocus,
        cacheRequestId = AcceptanceSnapshotReadinessContract.CACHE_REQUEST_ID,
        cacheRevision = cacheRevision,
        payloadRevision = payloadRevision,
        capturedAtElapsedRealtimeMs = capturedAt,
        nowElapsedRealtimeMs = now,
        tabId = tabId,
        pageKind = pageKind,
        expectedTabId = expectedTabId,
        expectedPageKind = expectedPageKind,
        modalCount = modalKinds.size,
        modalKinds = modalKinds,
        uiStateRevision = uiStateRevision,
        expectedUiStateRevision = expectedUiStateRevision
    )

    @Test
    fun receiverReadyButColdStartCacheMissingCannotBecomeSnapshotReady() {
        val failures = readyEvidence(
            state = "not-ready",
            cacheRevision = 0L,
            payloadRevision = -1L,
            capturedAt = 0L,
            tabId = "",
            pageKind = ""
        )
        assertTrue(failures.contains("snapshot-not-ready"))
        assertTrue(failures.contains("cache-revision-missing"))
        assertTrue(failures.contains("active-tab-missing"))
        assertTrue(failures.contains("page-kind-invalid"))
    }

    @Test
    fun oldForceStoppedProcessAndActivityInstancesAreRejected() {
        val failures = AcceptanceSnapshotReadinessContract.validate(
            state = "ready",
            processName = "vn.nongquangvinh.nqvbrowser",
            expectedProcessName = "vn.nongquangvinh.nqvbrowser",
            processInstanceId = "process-generation-1",
            expectedProcessInstanceId = "process-generation-2",
            pid = 2301,
            expectedPid = 12339,
            activityName = "MainActivity",
            expectedActivityName = "MainActivity",
            activityInstanceId = 59512193,
            expectedActivityInstanceId = 59512194,
            activityResumed = true,
            activityForeground = true,
            windowHasFocus = true,
            webViewHasFocus = true,
            webViewHasWindowFocus = true,
            cacheRequestId = AcceptanceSnapshotReadinessContract.CACHE_REQUEST_ID,
            cacheRevision = 8L,
            payloadRevision = 8L,
            capturedAtElapsedRealtimeMs = 40_000L,
            nowElapsedRealtimeMs = 40_100L,
            tabId = "tab-old",
            pageKind = "website",
            modalCount = 0,
            modalKinds = emptyList(),
            uiStateRevision = 1L,
            expectedUiStateRevision = 1L
        )
        assertTrue(failures.contains("process-instance-mismatch"))
        assertTrue(failures.contains("pid-mismatch"))
        assertTrue(failures.contains("activity-instance-mismatch"))
    }

    @Test
    fun delegatedIdentityGuardRejectsWrongProcessIdProcessNameAndActivityName() {
        assertTrue(
            readyEvidence(pid = 2301).contains("pid-mismatch")
        )
        assertTrue(
            readyEvidence(
                processName = "vn.old.process",
                expectedProcessName = "vn.nongquangvinh.nqvbrowser"
            ).contains("process-name-mismatch")
        )
        assertTrue(
            readyEvidence(
                activityName = "PrivateActivity",
                expectedActivityName = "MainActivity"
            ).contains("activity-name-mismatch")
        )
        assertTrue(
            readyEvidence().isEmpty()
        )
    }

    @Test
    fun busyUnfocusedMainLooperCannotPublishAReadyMarker() {
        val failures = readyEvidence(
            windowHasFocus = false,
            webViewHasFocus = false,
            webViewHasWindowFocus = false
        )
        assertTrue(failures.contains("window-not-focused"))
        assertTrue("WebView focus is not a universal readiness gate",
            !failures.contains("webview-not-focused") && !failures.contains("webview-window-not-focused"))
    }

    @Test
    fun tabSwitchAndPageTransitionRejectPreviousSnapshotIdentity() {
        assertTrue(readyEvidence(tabId = "tab-before", expectedTabId = "tab-after")
            .contains("active-tab-mismatch"))
        assertTrue(readyEvidence(pageKind = "home", expectedPageKind = "website")
            .contains("page-kind-mismatch"))
    }

    @Test
    fun staleUiStateRevisionFailsClosedEvenWhenCacheIsFresh() {
        assertTrue(readyEvidence(uiStateRevision = 11L, expectedUiStateRevision = 12L)
            .contains("ui-state-revision-mismatch"))
        assertTrue(readyEvidence(uiStateRevision = 0L, expectedUiStateRevision = 12L)
            .contains("ui-state-revision-missing"))
    }

    @Test
    fun expiredCacheRevisionAndModalMismatchFailClosed() {
        assertTrue(readyEvidence(capturedAt = 1_000L, now = 20_001L).contains("cache-stale"))
        assertTrue(readyEvidence(cacheRevision = 0L, payloadRevision = 0L).contains("cache-revision-missing"))
        assertTrue(readyEvidence(cacheRevision = 5L, payloadRevision = 4L).contains("cache-revision-mismatch"))
        val modalFailures = AcceptanceSnapshotReadinessContract.validate(
            state = "ready",
            processName = "vn.nongquangvinh.nqvbrowser",
            expectedProcessName = "vn.nongquangvinh.nqvbrowser",
            processInstanceId = "process-generation-2",
            expectedProcessInstanceId = "process-generation-2",
            pid = 12339,
            expectedPid = 12339,
            activityName = "MainActivity",
            expectedActivityName = "MainActivity",
            activityInstanceId = 59512194,
            expectedActivityInstanceId = 59512194,
            activityResumed = true,
            activityForeground = true,
            windowHasFocus = true,
            webViewHasFocus = true,
            webViewHasWindowFocus = true,
            cacheRequestId = AcceptanceSnapshotReadinessContract.CACHE_REQUEST_ID,
            cacheRevision = 9L,
            payloadRevision = 9L,
            capturedAtElapsedRealtimeMs = 40_000L,
            nowElapsedRealtimeMs = 40_100L,
            tabId = "tab-1",
            pageKind = "website",
            modalCount = 1,
            modalKinds = emptyList(),
            uiStateRevision = 1L,
            expectedUiStateRevision = 1L
        )
        assertEquals(listOf("modal-state-invalid"), modalFailures)
    }

    @Test
    fun validForegroundSnapshotCarriesExactTabPageAndModalState() {
        assertTrue(readyEvidence(modalKinds = listOf("downloads")).isEmpty())
    }
}
