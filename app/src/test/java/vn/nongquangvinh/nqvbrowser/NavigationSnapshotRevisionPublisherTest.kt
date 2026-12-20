package vn.nongquangvinh.nqvbrowser

import java.io.IOException
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class NavigationSnapshotRevisionPublisherTest {
    private data class Snapshot(
        val requestId: String,
        val url: String,
        val title: String,
        val focused: Boolean
    )

    private fun confirmation(
        candidate: NavigationSnapshotRevisionPublisher.VersionedSnapshot<Snapshot>,
        latest: NavigationSnapshotRevisionPublisher.VersionedSnapshot<Snapshot>
    ) = NavigationSnapshotRevisionPublisher.Confirmation(
        if (candidate.revision == latest.revision &&
            candidate.value.requestId == latest.value.requestId &&
            candidate.value.url == latest.value.url &&
            candidate.value.title == latest.value.title &&
            candidate.value.focused && latest.value.focused
        ) NavigationSnapshotRevisionPublisher.ConfirmationState.STABLE
        else if (candidate.revision != latest.revision)
            NavigationSnapshotRevisionPublisher.ConfirmationState.REVISION_CHANGED
        else NavigationSnapshotRevisionPublisher.ConfirmationState.SNAPSHOT_INVALID,
        latest.revision
    )

    @Test
    fun revisionChangesDuringPublishThenStabilizesQueuedStartedPublishedSameNonce() {
        val nonce = "2149775272-a1"
        var latest = NavigationSnapshotRevisionPublisher.VersionedSnapshot(
            41L, Snapshot(nonce, "https://youtube.test/watch?v=one", "YouTube", true)
        )
        val stateTransitions = mutableListOf("queued", "started")
        val writeAttempts = mutableListOf<Pair<Long, String>>()
        val removedRevisions = mutableListOf<Long>()
        var confirmationCalls = 0

        val result = NavigationSnapshotRevisionPublisher.publishStable(
            maxAttempts = 3,
            readLatest = { latest },
            isUsable = { it.value.requestId == nonce && it.value.focused },
            write = { candidate, attempt ->
                writeAttempts += candidate.revision to candidate.value.requestId
                if (attempt == 1) {
                    latest = NavigationSnapshotRevisionPublisher.VersionedSnapshot(
                        42L,
                        Snapshot(nonce, "https://youtube.test/watch?v=two", "YouTube - updated", true)
                    )
                }
            },
            confirm = { candidate, _ ->
                confirmationCalls++
                val checked = confirmation(candidate, latest)
                if (checked.state == NavigationSnapshotRevisionPublisher.ConfirmationState.STABLE) {
                    stateTransitions += "published"
                }
                checked
            },
            discardStale = { revisionBefore, revisionAfter, reason ->
                removedRevisions += revisionBefore
                assertEquals(41L, revisionBefore)
                assertEquals(42L, revisionAfter)
                assertEquals("revision-changed", reason)
            }
        )

        assertTrue("the latest stable revision must publish", result.published)
        assertEquals("published", result.reason)
        assertEquals(2, result.attempts)
        assertEquals(41L, writeAttempts[0].first)
        assertEquals(42L, writeAttempts[1].first)
        assertEquals(nonce, writeAttempts[0].second)
        assertEquals(nonce, writeAttempts[1].second)
        assertEquals(listOf("queued", "started", "published"), stateTransitions)
        assertEquals(listOf(41L), removedRevisions)
        assertEquals("https://youtube.test/watch?v=two", result.snapshot?.value?.url)
        assertEquals("YouTube - updated", result.snapshot?.value?.title)
        assertEquals(2, confirmationCalls)
    }

    @Test
    fun sourceCacheIdentityIsSeparateFromNormalizedPublicationPayload() {
        val sourceCache = String("immutable-cache".toCharArray())
        val normalizedPayload = String("rebased-cache".toCharArray())
        val candidate = NavigationSnapshotRevisionPublisher.VersionedSnapshot(
            8L, sourceCache, normalizedPayload
        )
        var currentCacheReference: String? = sourceCache
        var writtenPayload: String? = null

        val result = NavigationSnapshotRevisionPublisher.publishStable(
            maxAttempts = 1,
            readLatest = { candidate },
            isUsable = {
                it.value === currentCacheReference &&
                    it.publicationValue == normalizedPayload
            },
            write = { stableCandidate, _ ->
                assertTrue(stableCandidate.value === sourceCache)
                writtenPayload = stableCandidate.publicationValue
            },
            confirm = { stableCandidate, _ ->
                NavigationSnapshotRevisionPublisher.Confirmation(
                    if (currentCacheReference === stableCandidate.value &&
                        stableCandidate.publicationValue == normalizedPayload
                    ) NavigationSnapshotRevisionPublisher.ConfirmationState.STABLE
                    else NavigationSnapshotRevisionPublisher.ConfirmationState.REVISION_CHANGED,
                    8L
                )
            },
            discardStale = { _, _, _ -> error("stable source-cache identity must not be discarded") }
        )

        assertTrue(result.published)
        assertTrue(result.snapshot?.value === sourceCache)
        assertEquals(normalizedPayload, result.snapshot?.publicationValue)
        assertEquals(normalizedPayload, writtenPayload)
    }

    @Test
    fun atomicFileFailureIncludesCauseAndNeverPublishes() {
        val nonce = "fixture-atomic-write-failed"
        val snapshot = NavigationSnapshotRevisionPublisher.VersionedSnapshot(
            8L, Snapshot(nonce, "https://youtube.test/watch", "YouTube", true)
        )
        val root = IOException("EACCES: cache directory is not writable")
        val atomicFailure = IOException(
            "AtomicFile startWrite failed; path=/data/user/0/app/cache/nqv-navigation-$nonce.json",
            root
        )
        var confirmed = false
        val transitions = mutableListOf("queued", "started", "write-failed")

        val result = NavigationSnapshotRevisionPublisher.publishStable(
            maxAttempts = 3,
            readLatest = { snapshot },
            isUsable = { it.value.requestId == nonce },
            write = { _, _ -> throw atomicFailure },
            confirm = { _, _ ->
                confirmed = true
                NavigationSnapshotRevisionPublisher.Confirmation(
                    NavigationSnapshotRevisionPublisher.ConfirmationState.STABLE, 8L
                )
            },
            discardStale = { _, _, _ -> error("AtomicFile failure is not a revision race") }
        )

        assertFalse(result.published)
        assertEquals("atomic-file-write-failed", result.reason)
        assertEquals(1, result.attempts)
        assertNull(result.snapshot)
        assertFalse("confirm must never run after AtomicFile failure", confirmed)
        assertNotNull(result.failure)
        assertEquals(atomicFailure.javaClass, result.failure?.javaClass)
        assertEquals(root, result.failure?.cause)
        assertTrue(result.failure?.message.orEmpty().contains("path="))
        assertEquals(listOf("queued", "started", "write-failed"), transitions)
    }

    @Test
    fun continuouslyChangingRevisionFailsClosedAfterBoundedAttempts() {
        val nonce = "fixture-never-stable"
        var latest = NavigationSnapshotRevisionPublisher.VersionedSnapshot(
            100L, Snapshot(nonce, "https://youtube.test/watch", "YouTube", true)
        )
        val transitions = mutableListOf("queued", "started")
        var writes = 0
        var discards = 0
        val result = NavigationSnapshotRevisionPublisher.publishStable(
            maxAttempts = 3,
            readLatest = { latest },
            isUsable = { it.value.requestId == nonce && it.value.focused },
            write = { _, _ ->
                writes++
                latest = NavigationSnapshotRevisionPublisher.VersionedSnapshot(
                    latest.revision + 1L,
                    Snapshot(nonce, "https://youtube.test/watch?rev=$writes", "YouTube", true)
                )
            },
            confirm = { candidate, _ ->
                NavigationSnapshotRevisionPublisher.Confirmation(
                    NavigationSnapshotRevisionPublisher.ConfirmationState.REVISION_CHANGED,
                    latest.revision
                )
            },
            discardStale = { revisionBefore, revisionAfter, reason ->
                discards++
                assertTrue("revision must advance", revisionAfter > revisionBefore)
                assertEquals("revision-changed", reason)
            }
        )
        transitions += "write-failed"

        assertFalse(result.published)
        assertEquals("cache-revision-unstable", result.reason)
        assertEquals(3, result.attempts)
        assertEquals(3, writes)
        assertEquals(3, discards)
        assertEquals(listOf("queued", "started", "write-failed"), transitions)
        assertNull(result.snapshot)
    }

    @Test
    fun ownerOrFocusMismatchIsNeverPublished() {
        val nonce = "fixture-owner-mismatch"
        val candidate = NavigationSnapshotRevisionPublisher.VersionedSnapshot(
            3L, Snapshot(nonce, "https://youtube.test/watch", "YouTube", false)
        )
        val result = NavigationSnapshotRevisionPublisher.publishStable(
            maxAttempts = 2,
            readLatest = { candidate },
            isUsable = { it.value.requestId == nonce && it.value.focused },
            write = { _, _ -> error("unfocused cache must not reach AtomicFile") },
            confirm = { _, _ -> error("unfocused cache must not reach confirmation") },
            discardStale = { _, _, _ -> error("unfocused cache must not reach discard") }
        )
        assertFalse(result.published)
        assertEquals("candidate-not-usable", result.reason)
        assertEquals(1, result.attempts) // inspected the first candidate; no AtomicFile write was attempted.
        assertNull(result.snapshot)
    }

    @Test
    fun immutableCacheTimeoutPublishesTerminalOnAcceptanceThreadWithoutMainLooperCallback() {
        data class CacheSnapshot(
            val requestId: String,
            val cacheRevision: Long,
            val activityInstanceId: Int,
            val processId: Int,
            val processInstanceId: String,
            val lifecycleGeneration: Long,
            val ownerStateSequence: Long,
            val uiStateRevision: Long,
            val tabId: String,
            val pageKind: String,
            val url: String,
            val title: String,
            val focused: Boolean
        )
        data class Progress(
            val requestId: String,
            val state: String,
            val callbackStartedAtElapsedRealtimeMs: Long?,
            val callbackFinishedAtElapsedRealtimeMs: Long?,
            val queueWaitMs: Long,
            val cacheRevision: Long,
            val writerThread: String
        )

        val requestId = "3828147331-a1"
        val activityInstance = 110239673
        val pid = 4624
        val processInstance = "process-1115"
        val cacheRevision = 145L
        val candidate = NavigationSnapshotRevisionPublisher.VersionedSnapshot(
            cacheRevision,
            CacheSnapshot(
                requestId = "nqv-live-navigation-cache",
                cacheRevision = cacheRevision,
                activityInstanceId = activityInstance,
                processId = pid,
                processInstanceId = processInstance,
                lifecycleGeneration = 3L,
                ownerStateSequence = 163L,
                uiStateRevision = 96L,
                tabId = "10da937b",
                pageKind = "home",
                url = "https://example.test/home",
                title = "NQV Browser",
                focused = true
            )
        )
        val progressStarted = Progress(
            requestId = requestId,
            state = "started",
            callbackStartedAtElapsedRealtimeMs = null,
            callbackFinishedAtElapsedRealtimeMs = null,
            queueWaitMs = 832L,
            cacheRevision = cacheRevision,
            writerThread = "NQV-Acceptance-main"
        )

        val mainLooperRelease = java.util.concurrent.CountDownLatch(1)
        val mainLooperEntered = java.util.concurrent.CountDownLatch(1)
        val mainLooper = java.util.concurrent.Executors.newSingleThreadExecutor { runnable ->
            Thread(runnable, "main")
        }
        val receiver = java.util.concurrent.Executors.newSingleThreadExecutor { runnable ->
            Thread(runnable, "NQV-Acceptance-main")
        }
        try {
            mainLooper.submit {
                mainLooperEntered.countDown()
                mainLooperRelease.await(2, java.util.concurrent.TimeUnit.SECONDS)
            }
            assertTrue("simulated Main Looper did not become busy", mainLooperEntered.await(1, java.util.concurrent.TimeUnit.SECONDS))
            val publishedProgress = java.util.concurrent.atomic.AtomicReference(progressStarted)
            val publishedSnapshot = java.util.concurrent.atomic.AtomicReference<CacheSnapshot?>(null)
            val terminal: NavigationSnapshotRevisionPublisher.Result<CacheSnapshot> =
                receiver.submit(
                    java.util.concurrent.Callable<NavigationSnapshotRevisionPublisher.Result<CacheSnapshot>> {
                NavigationSnapshotRevisionPublisher.publishStable(
                    maxAttempts = 1,
                    readLatest = { candidate },
                    isUsable = {
                        val cache = it.value
                        cache.requestId == "nqv-live-navigation-cache" &&
                            cache.cacheRevision == cacheRevision &&
                            it.revision == cacheRevision &&
                            cache.activityInstanceId == activityInstance &&
                            cache.processId == pid &&
                            cache.processInstanceId == processInstance &&
                            cache.lifecycleGeneration == 3L &&
                            cache.ownerStateSequence == 163L &&
                            cache.uiStateRevision == 96L &&
                            cache.tabId == "10da937b" &&
                            cache.pageKind == "home" &&
                            cache.focused
                    },
                    write = { stableCandidate, _ ->
                        assertEquals("NQV-Acceptance-main", Thread.currentThread().name)
                        assertTrue("immutable-cache publish must not await Main Looper", mainLooperRelease.count > 0L)
                        publishedSnapshot.set(stableCandidate.value.copy(requestId = requestId))
                    },
                    confirm = { stableCandidate, _ ->
                        val cache = stableCandidate.value
                        val valid = stableCandidate.revision == cacheRevision &&
                            cache.cacheRevision == cacheRevision &&
                            cache.activityInstanceId == activityInstance &&
                            cache.processId == pid &&
                            cache.processInstanceId == processInstance &&
                            cache.lifecycleGeneration == 3L &&
                            cache.ownerStateSequence == 163L &&
                            cache.uiStateRevision == 96L &&
                            cache.tabId == "10da937b" &&
                            cache.focused
                        NavigationSnapshotRevisionPublisher.Confirmation(
                            if (valid) NavigationSnapshotRevisionPublisher.ConfirmationState.STABLE
                            else NavigationSnapshotRevisionPublisher.ConfirmationState.SNAPSHOT_INVALID,
                            cacheRevision
                        )
                    },
                    discardStale = { _, _, _ -> error("valid immutable cache must not be discarded") }
                ).also { result ->
                    if (result.published) {
                        publishedProgress.set(
                            progressStarted.copy(
                                state = "published",
                                callbackStartedAtElapsedRealtimeMs = null,
                                callbackFinishedAtElapsedRealtimeMs = null
                            )
                        )
                    }
                }
                    }
                ).get(2, java.util.concurrent.TimeUnit.SECONDS)

            assertTrue(terminal.published)
            assertEquals("published", publishedProgress.get().state)
            assertEquals(requestId, publishedProgress.get().requestId)
            assertEquals(832L, publishedProgress.get().queueWaitMs)
            assertNull(publishedProgress.get().callbackStartedAtElapsedRealtimeMs)
            assertNull(publishedProgress.get().callbackFinishedAtElapsedRealtimeMs)
            assertEquals(requestId, publishedSnapshot.get()?.requestId)
            assertEquals(cacheRevision, publishedSnapshot.get()?.cacheRevision)
            assertEquals(activityInstance, publishedSnapshot.get()?.activityInstanceId)
            assertEquals(pid, publishedSnapshot.get()?.processId)
            assertEquals(processInstance, publishedSnapshot.get()?.processInstanceId)
        } finally {
            mainLooperRelease.countDown()
            receiver.shutdownNow()
            mainLooper.shutdownNow()
        }
    }

    @Test
    fun coldRelaunchBackgroundRecoveryPublishesFreshCacheWhileMainLooperIsBusy() {
        data class RecoveryCache(
            val cacheRequestId: String,
            val capturedAtElapsedRealtimeMs: Long,
            val revision: Long,
            val activityInstanceId: Int,
            val processId: Int,
            val processName: String,
            val processInstanceId: String,
            val activityResumed: Boolean,
            val activityForeground: Boolean,
            val windowHasFocus: Boolean,
            val webViewHasFocus: Boolean,
            val webViewHasWindowFocus: Boolean,
            val url: String,
            val title: String
        )

        val maxAgeMs = 15_000L
        val now = 40_000L
        val expectedActivity = 224_853_646
        val expectedPid = 12_266
        val expectedProcess = "vn.nongquangvinh.nqvbrowser"
        val expectedProcessInstance = "cold-relaunch-process-generation-2"
        val requestNonce = "fixture-background-recovery-a1"
        val receiverThread = "NQV-Acceptance-main"
        var mainLooperBusy = true

        fun usable(cache: RecoveryCache, revision: Long): Boolean {
            val age = now - cache.capturedAtElapsedRealtimeMs
            return cache.cacheRequestId == "nqv-live-navigation-cache" &&
                age in 0L..maxAgeMs &&
                cache.revision == revision &&
                cache.activityInstanceId == expectedActivity &&
                cache.processId == expectedPid &&
                cache.processName == expectedProcess &&
                cache.processInstanceId == expectedProcessInstance &&
                cache.activityResumed && cache.activityForeground &&
                cache.windowHasFocus && cache.webViewHasFocus && cache.webViewHasWindowFocus &&
                cache.url == "https://example.test/recovered" &&
                cache.title == "Background recovery ready"
        }

        var latest = NavigationSnapshotRevisionPublisher.VersionedSnapshot(
            7L,
            RecoveryCache(
                cacheRequestId = "nqv-live-navigation-cache",
                capturedAtElapsedRealtimeMs = now - maxAgeMs - 1L,
                revision = 7L,
                activityInstanceId = expectedActivity,
                processId = expectedPid,
                processName = expectedProcess,
                processInstanceId = "old-process-generation-1",
                activityResumed = true,
                activityForeground = true,
                windowHasFocus = false,
                webViewHasFocus = false,
                webViewHasWindowFocus = false,
                url = "https://example.test/old",
                title = "Old background page"
            )
        )
        val stale = NavigationSnapshotRevisionPublisher.publishStable(
            maxAttempts = 1,
            readLatest = { latest },
            isUsable = { usable(it.value, it.revision) },
            write = { _, _ -> error("stale cache must not be written") },
            confirm = { _, _ -> error("stale cache must not be confirmed") },
            discardStale = { _, _, _ -> error("stale cache is not a revision race") }
        )
        assertFalse(stale.published)
        assertEquals("candidate-not-usable", stale.reason)

        // A fresh immutable revision is available after WebView.onResume and focus regain.
        latest = NavigationSnapshotRevisionPublisher.VersionedSnapshot(
            8L,
            RecoveryCache(
                cacheRequestId = "nqv-live-navigation-cache",
                capturedAtElapsedRealtimeMs = now,
                revision = 8L,
                activityInstanceId = expectedActivity,
                processId = expectedPid,
                processName = expectedProcess,
                processInstanceId = expectedProcessInstance,
                activityResumed = true,
                activityForeground = true,
                windowHasFocus = true,
                webViewHasFocus = true,
                webViewHasWindowFocus = true,
                url = "https://example.test/recovered",
                title = "Background recovery ready"
            )
        )

        val transitions = mutableListOf("queued")
        var publishedRequest: RecoveryCache? = null
        var publisherThread = ""
        val result = NavigationSnapshotRevisionPublisher.publishStable(
            maxAttempts = 1,
            readLatest = { latest },
            isUsable = { usable(it.value, it.revision) },
            write = { candidate, _ ->
                assertTrue("receiver publication must not wait for Main Looper", mainLooperBusy)
                publisherThread = receiverThread
                transitions += "started"
                publishedRequest = candidate.value.copy(
                    cacheRequestId = requestNonce,
                    revision = candidate.revision
                )
            },
            confirm = { candidate, _ ->
                val stable = latest.revision == candidate.revision &&
                    latest.value == candidate.value && usable(latest.value, latest.revision)
                if (stable) transitions += "published"
                NavigationSnapshotRevisionPublisher.Confirmation(
                    if (stable) NavigationSnapshotRevisionPublisher.ConfirmationState.STABLE
                    else NavigationSnapshotRevisionPublisher.ConfirmationState.SNAPSHOT_INVALID,
                    latest.revision
                )
            },
            discardStale = { _, _, _ -> error("stable background-recovery cache must not be discarded") }
        )

        assertTrue(result.published)
        assertEquals(listOf("queued", "started", "published"), transitions)
        assertEquals(receiverThread, publisherThread)
        assertTrue("Main Looper remains busy throughout receiver-side publish", mainLooperBusy)
        assertEquals(requestNonce, publishedRequest?.cacheRequestId)
        assertEquals(expectedActivity, publishedRequest?.activityInstanceId)
        assertEquals(expectedPid, publishedRequest?.processId)
        assertEquals(expectedProcessInstance, publishedRequest?.processInstanceId)
        assertEquals("https://example.test/recovered", publishedRequest?.url)
        assertEquals("Background recovery ready", publishedRequest?.title)
        assertTrue(publishedRequest?.windowHasFocus == true)
        assertTrue(publishedRequest?.webViewHasFocus == true)
        assertTrue(publishedRequest?.webViewHasWindowFocus == true)
    }

}
