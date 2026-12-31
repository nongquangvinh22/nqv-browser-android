package vn.nongquangvinh.nqvbrowser

import android.app.AlertDialog
import android.app.PictureInPictureParams
import android.app.DownloadManager
import android.content.ContentValues
import android.content.Context
import android.content.res.Configuration
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.text.TextUtils
import android.text.TextWatcher
import android.text.Editable
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.os.Handler
import android.os.Looper
import android.provider.MediaStore
import android.view.Gravity
import android.view.ViewOutlineProvider
import android.util.Rational
import android.view.KeyEvent
import android.view.MotionEvent
import android.view.ViewGroup
import android.widget.Button
import android.view.View
import android.view.WindowInsets
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputMethodManager
import android.webkit.CookieManager
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebStorage
import android.webkit.WebView
import android.webkit.WebViewClient
import android.webkit.URLUtil
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.GridLayout
import android.widget.ImageView
import android.widget.ScrollView
import android.widget.LinearLayout
import android.widget.PopupMenu
import android.widget.PopupWindow
import android.widget.ProgressBar
import android.widget.Switch
import android.widget.TextView
import android.widget.Toast
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayInputStream
import java.io.IOException
import java.io.InputStream
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.lang.ref.WeakReference
import java.util.UUID
import java.util.concurrent.atomic.AtomicBoolean

open class MainActivity : android.app.Activity() {
    companion object {
        @Volatile private var recoveryProbeSuppressMediaBridge = false
        @Volatile private var navigationAcceptanceActivity: WeakReference<MainActivity>? = null
        @Volatile private var navigationAcceptanceActivityResumed = false
        @Volatile private var navigationAcceptanceOwnerState: AcceptanceActivityOwnerStateContract.Snapshot? = null
        @Volatile private var navigationAcceptanceOwnerStateSequence = 0L
        @Volatile private var navigationAcceptanceActivityResumedAtElapsedRealtimeMs = 0L
        @Volatile private var navigationAcceptanceWindowHasFocus = false
        @Volatile private var navigationAcceptanceSnapshotCache: String? = null
        @Volatile private var navigationAcceptanceSnapshotCacheCapturedAtElapsedRealtimeMs = 0L
        @Volatile private var navigationAcceptanceSnapshotCacheRevision = 0L
        @Volatile private var navigationAcceptanceUiStateRevision = 0L
        // Cache text, revision and capture time are one logical publication.
        private val navigationAcceptanceSnapshotCacheLock = Any()
        @Volatile private var mainLooperDiagnosticsInstalled = false
        private const val NAVIGATION_SNAPSHOT_CACHE_MAX_AGE_MS = 15_000L
        private const val NAVIGATION_SNAPSHOT_CACHE_REQUEST_ID = "nqv-live-navigation-cache"
        private const val MAIN_LOOPER_SLOW_DISPATCH_THRESHOLD_MS = 180L

        private fun acceptanceSnapshotFocusOwnerFailures(snapshot: JSONObject): List<String> {
            val modalJson = snapshot.optJSONArray("modalKinds") ?: JSONArray()
            val modalKinds = (0 until modalJson.length()).map { modalJson.optString(it) }
            val instanceJson = snapshot.optJSONArray("modalInstanceIds") ?: JSONArray()
            val modalInstanceIds = (0 until instanceJson.length()).map { instanceJson.optLong(it) }
            return AcceptanceSnapshotFocusOwnerContract.validate(
                effectiveWindowHasFocus = snapshot.optBoolean("windowHasFocus", false),
                activityWindowHasFocus = snapshot.optBoolean("activityWindowHasFocus", false),
                modalWindowHasFocus = snapshot.optBoolean("modalWindowHasFocus", false),
                ownerKind = snapshot.optString("focusOwnerKind"),
                ownerInstanceId = snapshot.optLong("focusOwnerInstanceId", 0L),
                ownerHasFocus = snapshot.optBoolean("focusOwnerHasFocus", false),
                ownerHasWindowFocus = snapshot.optBoolean("focusOwnerHasWindowFocus", false),
                ownerModalKind = snapshot.optString("focusOwnerModalKind"),
                modalKinds = modalKinds,
                modalInstanceIds = modalInstanceIds,
                webViewHasFocus = snapshot.optBoolean("webViewHasFocus", false),
                webViewHasWindowFocus = snapshot.optBoolean("webViewHasWindowFocus", false),
                addressInputHasFocus = snapshot.optBoolean("addressInputHasFocus", false),
                imeVisible = snapshot.optBoolean("imeVisible", false),
                suggestionPopupVisible = snapshot.optBoolean("suggestionPopupVisible", false),
                dockPageVisible = snapshot.optBoolean("dockPageVisible", false),
                dockPageHostInstanceId = snapshot.optLong("dockPageHostInstanceId", 0L),
                dockPageFocusedDescendantInstanceId = snapshot.optLong("dockPageFocusedDescendantInstanceId", 0L),
                dockPageFocusedDescendantHasFocus = snapshot.optBoolean("dockPageFocusedDescendantHasFocus", false)
            )
        }

        private fun acceptanceOwnerSnapshotFromJson(snapshot: JSONObject): AcceptanceActivityOwnerStateContract.Snapshot {
            val modalJson = snapshot.optJSONArray("modalKinds") ?: JSONArray()
            val modalIdsJson = snapshot.optJSONArray("modalInstanceIds") ?: JSONArray()
            return AcceptanceActivityOwnerStateContract.Snapshot(
                activityInstanceId = snapshot.optInt("activityInstanceId", 0),
                activityName = snapshot.optString("activity"),
                processId = snapshot.optInt("processId", 0),
                processName = snapshot.optString("processName"),
                processInstanceId = snapshot.optString("processInstanceId"),
                lifecycleGeneration = snapshot.optLong("activityLifecycleGeneration", -1L),
                ownerStateSequence = snapshot.optLong("activityOwnerStateSequence", 0L),
                uiStateRevision = snapshot.optLong("uiStateRevision", -1L),
                activityResumed = snapshot.optBoolean("activityResumed", false),
                activityInBackground = snapshot.optBoolean("activityInBackground", true),
                activityFinishing = snapshot.optBoolean("activityFinishing", false),
                activityDestroyed = snapshot.optBoolean("activityDestroyed", false),
                activityWindowHasFocus = snapshot.optBoolean("activityWindowHasFocus", false),
                activeTabId = snapshot.optString("tabId"),
                pageKind = snapshot.optString("pageKind"),
                pageUrl = snapshot.optString("webViewUrl"),
                pageTitle = snapshot.optString("webViewTitle"),
                webViewInstanceId = snapshot.optInt("webViewInstanceId", 0),
                focusOwnerKind = snapshot.optString("focusOwnerKind"),
                focusOwnerInstanceId = snapshot.optLong("focusOwnerInstanceId", 0L),
                focusOwnerHasFocus = snapshot.optBoolean("focusOwnerHasFocus", false),
                focusOwnerHasWindowFocus = snapshot.optBoolean("focusOwnerHasWindowFocus", false),
                modalKinds = (0 until modalJson.length()).map { modalJson.optString(it) },
                modalInstanceIds = (0 until modalIdsJson.length()).map { modalIdsJson.optLong(it) },
                imeVisible = snapshot.optBoolean("imeVisible", false),
                addressInputHasFocus = snapshot.optBoolean("addressInputHasFocus", false),
                suggestionPopupVisible = snapshot.optBoolean("suggestionPopupVisible", false),
                dockPageVisible = snapshot.optBoolean("dockPageVisible", false),
                observedAtElapsedRealtimeMs = snapshot.optLong("snapshotCapturedAtElapsedRealtimeMs", 0L),
                activeTabNavigationGeneration = snapshot.optLong("activeTabNavigationGeneration", -1L)
            )
        }

        private fun acceptanceSnapshotOwnerFailures(
            snapshot: JSONObject,
            activity: MainActivity,
            currentOwner: AcceptanceActivityOwnerStateContract.Snapshot?
        ): List<String> = AcceptanceActivityOwnerStateContract.confirmationFailures(
            captured = acceptanceOwnerSnapshotFromJson(snapshot),
            current = currentOwner,
            weakReferenceMatches = navigationAcceptanceActivity?.get() === activity,
            currentUiStateRevision = currentOwner?.uiStateRevision ?: -1L
        )

        private fun acceptanceSnapshotFocusOwnerChanged(
            snapshot: JSONObject,
            currentOwner: AcceptanceActivityOwnerStateContract.Snapshot?
        ): List<String> {
            val captured = acceptanceOwnerSnapshotFromJson(snapshot)
            val referencedActivity = navigationAcceptanceActivity?.get()
            val weakReferenceMatches = referencedActivity != null &&
                System.identityHashCode(referencedActivity) == captured.activityInstanceId &&
                referencedActivity.javaClass.simpleName == captured.activityName
            val rebased = AcceptanceActivityOwnerStateContract.rebaseSameResumedActivityLifecycle(
                captured = captured,
                current = currentOwner,
                weakReferenceMatches = weakReferenceMatches
            ) ?: return listOf("activity-lifecycle-rebase-rejected")
            return AcceptanceActivityOwnerStateContract.focusFailures(
                captured = rebased,
                current = currentOwner
            )
        }

        private fun acceptanceCurrentOwnerFailures(
            activity: MainActivity,
            processName: String,
            pid: Int
        ): List<String> {
            val state = navigationAcceptanceOwnerState
            return AcceptanceActivityOwnerStateContract.currentOwnerFailures(
                state = state,
                expectedActivityInstanceId = System.identityHashCode(activity),
                expectedActivityName = activity.javaClass.simpleName,
                expectedProcessId = pid,
                expectedProcessName = processName,
                expectedProcessInstanceId = NQVBApplication.processInstanceId,
                expectedLifecycleGeneration = state?.lifecycleGeneration ?: -1L,
                expectedUiStateRevision = state?.uiStateRevision ?: -1L,
                expectedActiveTabId = state?.activeTabId.orEmpty(),
                weakReferenceMatches = navigationAcceptanceActivity?.get() === activity
            )
        }
        private val navigationAcceptanceEvidenceExecutor by lazy(LazyThreadSafetyMode.SYNCHRONIZED) {
            java.util.concurrent.Executors.newSingleThreadExecutor { runnable ->
                Thread(runnable, "NQV-Acceptance-Evidence-IO").apply { isDaemon = true }
            }
        }
        private val navigationAcceptanceReadinessWriteQueue =
            AcceptanceSnapshotReadinessWriteQueue<() -> Unit>()
        private val navigationAcceptanceDiagnosticsExecutor by lazy(LazyThreadSafetyMode.SYNCHRONIZED) {
            java.util.concurrent.ThreadPoolExecutor(
                1, 1, 0L, java.util.concurrent.TimeUnit.MILLISECONDS,
                java.util.concurrent.ArrayBlockingQueue<Runnable>(128),
                java.util.concurrent.ThreadFactory { runnable ->
                    Thread(runnable, "NQV-Acceptance-Diagnostics").apply { isDaemon = true }
                },
                java.util.concurrent.ThreadPoolExecutor.DiscardOldestPolicy()
            )
        }
        private val navigationAcceptanceEvidenceSequence = java.util.concurrent.atomic.AtomicLong(0L)
        private val navigationAcceptanceFreshnessScheduler by lazy(LazyThreadSafetyMode.SYNCHRONIZED) {
            java.util.concurrent.Executors.newSingleThreadScheduledExecutor { runnable ->
                Thread(runnable, "NQV-Acceptance-Freshness").apply { isDaemon = true }
            }
        }

        /**
         * A ready sidecar has the same lifetime as the immutable cache it certifies.
         * Expiry is evaluated off-main and rechecked against the current cache + owner
         * immediately before the AtomicFile replacement, so an old timer cannot revoke
         * a newer Activity, UI revision, tab, or cache publication.
         */
        private fun acceptanceReadinessMarkerFromJson(
            value: JSONObject?
        ): AcceptanceSnapshotReadinessWriteContract.Marker? {
            val marker = value ?: return null
            return AcceptanceSnapshotReadinessWriteContract.Marker(
                state = marker.optString("state"),
                processName = marker.optString("processName"),
                processInstanceId = marker.optString("processInstanceId"),
                pid = marker.optInt("pid", 0),
                activityName = marker.optString("activity"),
                activityInstanceId = marker.optInt("activityInstanceId", 0),
                tabId = marker.optString("tabId"),
                expectedTabId = marker.optString("expectedTabId"),
                pageKind = marker.optString("pageKind"),
                expectedPageKind = marker.optString("expectedPageKind"),
                uiStateRevision = marker.optLong("uiStateRevision", -1L),
                cacheRequestId = marker.optString("cacheRequestId"),
                lifecycleGeneration = marker.optLong("activityLifecycleGeneration", 0L),
                ownerStateSequence = marker.optLong("activityOwnerStateSequence", 0L),
                cacheCapturedAtElapsedRealtimeMs = marker.optLong("cacheCapturedAtElapsedRealtimeMs", 0L),
                cacheRevision = marker.optLong("cacheRevision", 0L),
                payloadRevision = marker.optLong("payloadRevision", -1L),
                writeSequence = marker.optLong("writeSequence", 0L),
                writeEnqueuedAtElapsedRealtimeMs = marker.optLong("writeEnqueuedAtElapsedRealtimeMs", 0L),
                focusOwnerKind = marker.optString("focusOwnerKind"),
                focusOwnerInstanceId = marker.optLong("focusOwnerInstanceId", 0L),
                focusOwnerHasFocus = marker.optBoolean("focusOwnerHasFocus", false),
                focusOwnerHasWindowFocus = marker.optBoolean("focusOwnerHasWindowFocus", false),
            )
        }

        private fun scheduleAcceptanceSnapshotReadinessExpiry(
            activity: MainActivity,
            snapshot: JSONObject,
            markerFile: java.io.File,
            readyWriteSequence: Long
        ) {
            val capturedAt = snapshot.optLong("snapshotCapturedAtElapsedRealtimeMs", 0L)
            val cacheRevision = snapshot.optLong("snapshotCacheRevision", 0L)
            val uiRevision = snapshot.optLong("uiStateRevision", -1L)
            if (capturedAt <= 0L || cacheRevision <= 0L || readyWriteSequence <= 0L) return
            val ageAtSchedule = (android.os.SystemClock.elapsedRealtime() - capturedAt).coerceAtLeast(0L)
            val delayMs = NavigationSnapshotFreshnessContract.expiryDelayMs(
                ageAtSchedule, NAVIGATION_SNAPSHOT_CACHE_MAX_AGE_MS
            )
            fun ownerMatchesCache(
                cache: JSONObject,
                owner: AcceptanceActivityOwnerStateContract.Snapshot?,
                weakReferenceMatches: Boolean
            ): Boolean {
                if (owner == null || !weakReferenceMatches) return false
                val capturedOwner = acceptanceOwnerSnapshotFromJson(cache)
                val normalizedOwner = AcceptanceActivityOwnerStateContract.rebaseSameResumedActivityLifecycle(
                    captured = capturedOwner,
                    current = owner,
                    weakReferenceMatches = weakReferenceMatches
                ) ?: return false
                return owner.activityInstanceId == cache.optInt("activityInstanceId", 0) &&
                    owner.activityInstanceId == System.identityHashCode(activity) &&
                    owner.activityName == cache.optString("activity") &&
                    owner.processName == cache.optString("processName") &&
                    owner.processInstanceId == cache.optString("processInstanceId") &&
                    owner.processInstanceId == NQVBApplication.processInstanceId &&
                    owner.processId == cache.optInt("processId", 0) &&
                    owner.processId == android.os.Process.myPid() &&
                    owner.lifecycleGeneration == normalizedOwner.lifecycleGeneration &&
                    owner.ownerStateSequence == normalizedOwner.ownerStateSequence &&
                    owner.uiStateRevision == cache.optLong("uiStateRevision", -1L) &&
                    owner.activeTabId == cache.optString("tabId") &&
                    owner.activeTabNavigationGeneration ==
                        cache.optLong("activeTabNavigationGeneration", -1L) &&
                    owner.pageKind == cache.optString("pageKind") &&
                    owner.activityResumed == cache.optBoolean("activityResumed", false) &&
                    owner.activityForeground == cache.optBoolean("activityForeground", false) &&
                    owner.activityResumed && owner.activityForeground &&
                    cache.optBoolean("ready", false)
            }
            navigationAcceptanceFreshnessScheduler.schedule({
                runCatching {
                    navigationAcceptanceEvidenceExecutor.execute {
                        val cacheState = synchronized(navigationAcceptanceSnapshotCacheLock) {
                            navigationAcceptanceSnapshotCache?.let {
                                navigationAcceptanceSnapshotCacheRevision to it
                            }
                        } ?: return@execute
                        if (cacheState.first != cacheRevision) return@execute
                        val currentCache = runCatching { JSONObject(cacheState.second) }.getOrNull()
                            ?: return@execute
                        if (currentCache.optLong("snapshotCacheRevision", -1L) != cacheRevision ||
                            currentCache.optLong("snapshotCapturedAtElapsedRealtimeMs", 0L) != capturedAt
                        ) return@execute

                        val currentOwnerState = navigationAcceptanceOwnerState
                        val currentWeakReferenceMatches = navigationAcceptanceActivity?.get() === activity
                        val ownerMatches = ownerMatchesCache(
                            currentCache, currentOwnerState, currentWeakReferenceMatches
                        )
                        val now = android.os.SystemClock.elapsedRealtime()
                        val freshness = NavigationSnapshotFreshnessContract.evaluate(
                            capturedAtElapsedRealtimeMs = capturedAt,
                            nowElapsedRealtimeMs = now,
                            uiStateRevision = currentCache.optLong("uiStateRevision", -1L),
                            expectedUiStateRevision = navigationAcceptanceUiStateRevision,
                            cacheRevision = cacheRevision,
                            payloadRevision = currentCache.optLong("snapshotCacheRevision", -1L),
                            ownerMatches = ownerMatches
                        )
                        if (freshness == NavigationSnapshotFreshnessContract.Status.FRESH) {
                            scheduleAcceptanceSnapshotReadinessExpiry(
                                activity, currentCache, markerFile, readyWriteSequence
                            )
                            return@execute
                        }

                        // Readiness publication and expiry share the same marker lock. A
                        // timer that checked an older marker must never overwrite a newer
                        // ready marker between mayExpire() and AtomicFile.finishWrite().
                        val lockFile = java.io.File(markerFile.parentFile, markerFile.name + ".lock")
                        var refreshAfterLock: JSONObject? = null
                        java.io.RandomAccessFile(lockFile, "rw").use { lockHandle ->
                            lockHandle.channel.lock().use {
                                val lockedCacheState = synchronized(navigationAcceptanceSnapshotCacheLock) {
                                    navigationAcceptanceSnapshotCache?.let {
                                        navigationAcceptanceSnapshotCacheRevision to it
                                    }
                                }
                                if (lockedCacheState != null && lockedCacheState.first == cacheRevision) {
                                    val lockedCache = runCatching {
                                        JSONObject(lockedCacheState.second)
                                    }.getOrNull()
                                    if (lockedCache != null &&
                                        lockedCache.optLong("snapshotCacheRevision", -1L) == cacheRevision &&
                                        lockedCache.optLong("snapshotCapturedAtElapsedRealtimeMs", 0L) == capturedAt
                                    ) {
                                        val lockedOwnerState = navigationAcceptanceOwnerState
                                        val lockedWeakReferenceMatches =
                                            navigationAcceptanceActivity?.get() === activity
                                        val lockedOwnerMatches = ownerMatchesCache(
                                            lockedCache, lockedOwnerState, lockedWeakReferenceMatches
                                        )
                                        val lockedNow = android.os.SystemClock.elapsedRealtime()
                                        val lockedFreshness = NavigationSnapshotFreshnessContract.evaluate(
                                            capturedAtElapsedRealtimeMs = capturedAt,
                                            nowElapsedRealtimeMs = lockedNow,
                                            uiStateRevision = lockedCache.optLong("uiStateRevision", -1L),
                                            expectedUiStateRevision = navigationAcceptanceUiStateRevision,
                                            cacheRevision = cacheRevision,
                                            payloadRevision = lockedCache.optLong("snapshotCacheRevision", -1L),
                                            ownerMatches = lockedOwnerMatches
                                        )
                                        if (lockedOwnerMatches && lockedFreshness ==
                                            NavigationSnapshotFreshnessContract.Status.FRESH
                                        ) {
                                            refreshAfterLock = lockedCache
                                        } else if (lockedOwnerMatches && lockedOwnerState != null &&
                                            lockedFreshness != NavigationSnapshotFreshnessContract.Status.FRESH
                                        ) {
                                            // Marker re-read and every identity comparison happen
                                            // after acquiring the same lock as the readiness writer.
                                            val existing = if (markerFile.isFile) {
                                                runCatching {
                                                    JSONObject(markerFile.readText(Charsets.UTF_8))
                                                }.getOrNull()
                                            } else null
                                            val existingMarker = acceptanceReadinessMarkerFromJson(existing)
                                            val mayExpire = AcceptanceSnapshotReadinessWriteContract.mayExpire(
                                                existing = existingMarker,
                                                expectedProcessName = lockedOwnerState.processName,
                                                expectedProcessInstanceId = lockedOwnerState.processInstanceId,
                                                expectedPid = lockedOwnerState.processId,
                                                expectedActivityName = lockedOwnerState.activityName,
                                                expectedActivityInstanceId = lockedOwnerState.activityInstanceId,
                                                expectedWriteSequence = readyWriteSequence,
                                                expectedCacheRevision = cacheRevision,
                                                expectedCapturedAtElapsedRealtimeMs = capturedAt,
                                                expectedUiStateRevision = uiRevision,
                                                expectedLifecycleGeneration = lockedOwnerState.lifecycleGeneration,
                                                expectedOwnerStateSequence = lockedOwnerState.ownerStateSequence
                                            )
                                            if (mayExpire && existing != null && existingMarker != null) {
                                                // Advance beyond the exact persisted marker while the lock is held.
                                                val invalidationSequence =
                                                    navigationAcceptanceEvidenceSequence.updateAndGet { currentSequence ->
                                                        val floor = maxOf(
                                                            currentSequence,
                                                            existingMarker.writeSequence.coerceAtLeast(0L)
                                                        )
                                                        check(floor < Long.MAX_VALUE) {
                                                            "readiness invalidation sequence exhausted"
                                                        }
                                                        floor + 1L
                                                    }
                                                val failures = ArrayList<String>()
                                                val oldFailures = existing.optJSONArray("validationFailures") ?: JSONArray()
                                                for (index in 0 until oldFailures.length()) failures += oldFailures.optString(index)
                                                val (reason, validationFailure) = when (lockedFreshness) {
                                                    NavigationSnapshotFreshnessContract.Status.CACHE_EXPIRED -> "cache-expired" to "cache-stale"
                                                    NavigationSnapshotFreshnessContract.Status.UI_STATE_CHANGED -> "cache-ui-state-changed" to "ui-state-revision-mismatch"
                                                    NavigationSnapshotFreshnessContract.Status.CACHE_REVISION_MISMATCH -> "cache-revision-invalid" to "cache-revision-mismatch"
                                                    NavigationSnapshotFreshnessContract.Status.CAPTURE_TIME_INVALID -> "cache-capture-time-invalid" to "cache-capture-time-invalid"
                                                    NavigationSnapshotFreshnessContract.Status.OWNER_CHANGED -> "cache-owner-changed" to "activity-not-foreground"
                                                    NavigationSnapshotFreshnessContract.Status.FRESH -> "cache-still-fresh" to "cache-still-fresh"
                                                }
                                                if (validationFailure !in failures) failures += validationFailure
                                                val invalidated = JSONObject(existing.toString())
                                                    .put("state", "not-ready")
                                                    .put("reason", reason)
                                                    .put("validationFailures", JSONArray(failures))
                                                    .put("observedAtElapsedRealtimeMs", lockedNow)
                                                    .put("writeSequence", invalidationSequence)
                                                    .put("writeEnqueuedAtElapsedRealtimeMs", lockedNow)
                                                val atomic = android.util.AtomicFile(markerFile)
                                                val output = atomic.startWrite()
                                                try {
                                                    output.write(invalidated.toString().toByteArray(Charsets.UTF_8))
                                                    val commitOwnerFailures =
                                                        AcceptanceActivityOwnerStateContract.commitFailures(
                                                            captured = lockedOwnerState,
                                                            current = navigationAcceptanceOwnerState,
                                                            weakReferenceMatches = navigationAcceptanceActivity?.get() === activity
                                                        )
                                                    val cacheAtCommit = synchronized(navigationAcceptanceSnapshotCacheLock) {
                                                        navigationAcceptanceSnapshotCacheRevision to navigationAcceptanceSnapshotCache
                                                    }
                                                    val cacheStillCurrent =
                                                        cacheAtCommit.first == lockedCacheState.first &&
                                                            cacheAtCommit.second === lockedCacheState.second
                                                    if (commitOwnerFailures.isNotEmpty() || !cacheStillCurrent) {
                                                        atomic.failWrite(output)
                                                        android.util.Log.w(
                                                            "NQV-NavigationState",
                                                            "SNAPSHOT_READINESS_EXPIRY_COMMIT_REJECTED|reason=" +
                                                                (if (commitOwnerFailures.isNotEmpty()) {
                                                                    commitOwnerFailures.joinToString(",")
                                                                } else "cache-revision-changed-before-commit") +
                                                                "|sequence=" + invalidationSequence +
                                                                "|path=" + markerFile.name
                                                        )
                                                    } else {
                                                        atomic.finishWrite(output)
                                                        android.util.Log.i(
                                                            "NQV-NavigationState",
                                                            "SNAPSHOT_READINESS_EXPIRED|reason=" + reason +
                                                                "|cacheRevision=" + cacheRevision +
                                                                "|uiStateRevision=" + uiRevision +
                                                                "|sequence=" + invalidationSequence +
                                                                "|previousReadySequence=" + readyWriteSequence +
                                                                "|ageMs=" + (lockedNow - capturedAt).coerceAtLeast(0L) +
                                                                "|path=" + markerFile.name
                                                        )
                                                    }
                                                } catch (error: Throwable) {
                                                    atomic.failWrite(output)
                                                    throw error
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                        refreshAfterLock?.let { latestCache ->
                            scheduleAcceptanceSnapshotReadinessExpiry(
                                activity, latestCache, markerFile, readyWriteSequence
                            )
                        }
                    }
                }.onFailure { error ->
                    android.util.Log.e(
                        "NQV-NavigationState",
                        "SNAPSHOT_READINESS_EXPIRY_ENQUEUE_FAILED|path=" + markerFile.name,
                        error
                    )
                }
            }, delayMs, java.util.concurrent.TimeUnit.MILLISECONDS)
        }
        private fun persistNavigationSnapshotReadiness(
            activity: MainActivity,
            snapshot: JSONObject?,
            reason: String,
            readinessRequested: Boolean
        ): Boolean {
            if ((activity.applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) == 0) return false
            activity.publishNavigationAcceptanceOwnerState("readiness-enqueued:$reason")
            val now = android.os.SystemClock.elapsedRealtime()
            val processName = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                android.app.Application.getProcessName()
            } else activity.packageName
            val expectedActivity = if (activity.privateMode) "PrivateActivity" else "MainActivity"
            val currentTab = activity.activeTab
            val expectedTabId = currentTab?.id.orEmpty()
            val currentPageUrl = currentTab?.webView?.url?.takeIf { it.isNotBlank() }
                ?: currentTab?.url.orEmpty()
            val expectedPageKind = when {
                currentTab != null && (
                    activity.isInternalStart(currentPageUrl) ||
                        (activity.isInternalStart(currentTab.url) && !currentTab.startPageHtml.isNullOrBlank())
                ) -> "home"
                currentPageUrl.startsWith("https://", ignoreCase = true) ||
                    currentPageUrl.startsWith("http://", ignoreCase = true) -> "website"
                else -> "other"
            }
            val cacheState = synchronized(navigationAcceptanceSnapshotCacheLock) {
                navigationAcceptanceSnapshotCacheRevision to navigationAcceptanceSnapshotCache
            }
            val priorCache = if (snapshot == null) runCatching {
                cacheState.second?.let { JSONObject(it) }
            }.getOrNull() else null
            val cacheForMarker = snapshot ?: priorCache
            val capturedAt = cacheForMarker?.optLong("snapshotCapturedAtElapsedRealtimeMs", 0L) ?: 0L
            val cacheRevision = snapshot?.optLong("snapshotCacheRevision", 0L) ?: cacheState.first
            val payloadRevision = cacheForMarker?.optLong("snapshotCacheRevision", -1L) ?: -1L
            val cacheRequestId = cacheForMarker?.optString("requestId").orEmpty()
            val cacheAgeMs = if (capturedAt > 0L) (now - capturedAt).coerceAtLeast(0L) else -1L
            val cacheStateLabel = when {
                snapshot != null -> "captured-candidate"
                priorCache != null -> "refresh-pending-prior-cache"
                else -> "refresh-pending-no-cache"
            }

            val liveModalEntries = activity.acceptanceModalDialogs.entries.filter { it.key.isShowing }
            val liveModalKinds = liveModalEntries.map { it.value }
            val liveModalInstanceIds = liveModalEntries.map {
                (System.identityHashCode(it.key).toLong() and 0xffffffffL).coerceAtLeast(1L)
            }
            val liveActiveModal = liveModalEntries.lastOrNull()
            val liveModalWindowHasFocus = liveActiveModal?.key?.window?.decorView?.hasWindowFocus() == true
            val liveActivityWindowHasFocus = activity.window.decorView.hasWindowFocus()
            val liveWebView = currentTab?.webView
            val liveAddressInput = if (activity::addressInput.isInitialized) activity.addressInput else null
            val liveAddressInputHasFocus = liveAddressInput?.hasFocus() == true
            val liveImeVisible = liveAddressInput != null && activity.isAddressEditorImeVisible()
            val liveSuggestionPopup = activity.omniboxSuggestionsPopup?.takeIf { it.isShowing && it.isFocusable }
                ?: activity.homeSuggestionsPopup?.takeIf { it.isShowing && it.isFocusable }
            val livePopupContent = liveSuggestionPopup?.contentView
            val liveSuggestionPopupVisible = liveSuggestionPopup != null
            val liveDockPageVisible = activity::dockPageHost.isInitialized &&
                activity.dockPageHost.visibility == View.VISIBLE && activity.dockPageHost.isShown
            val liveDockPageFocusedDescendant = if (liveDockPageVisible) {
                activity.dockPageFocusedDescendant()
            } else null
            val liveDockPageFocusedDescendantHasFocus = liveDockPageFocusedDescendant?.isFocused == true
            val liveFocusedView = livePopupContent?.findFocus()
                ?: activity.window.decorView.findFocus()
                ?: if (activity::root.isInitialized) activity.root.findFocus() else null
            val liveFocusOwnerKind = AcceptanceSnapshotFocusOwnerContract.resolveOwnerKind(
                modalVisible = liveActiveModal != null,
                suggestionPopupVisible = liveSuggestionPopupVisible,
                addressInputHasFocus = liveAddressInputHasFocus,
                imeVisible = liveImeVisible,
                dockPageVisible = liveDockPageVisible,
                dockPageFocusedDescendantHasFocus = liveDockPageFocusedDescendantHasFocus
            )
            fun identityOf(value: Any?): Long =
                value?.let { (System.identityHashCode(it).toLong() and 0xffffffffL).coerceAtLeast(1L) } ?: 0L
            val liveFocusOwnerInstanceId = when (liveFocusOwnerKind) {
                "modal" -> identityOf(liveActiveModal?.key)
                "ime" -> identityOf(liveAddressInput)
                "dock-page-content" -> identityOf(liveDockPageFocusedDescendant)
                "suggestion" -> identityOf(liveSuggestionPopup)
                "address" -> identityOf(liveAddressInput)
                else -> identityOf(liveWebView)
            }
            val liveFocusOwnerHasWindowFocus = when (liveFocusOwnerKind) {
                "modal" -> liveModalWindowHasFocus
                "ime" -> liveAddressInput?.hasWindowFocus() == true && liveActivityWindowHasFocus
                "dock-page-content" -> liveDockPageFocusedDescendant?.hasWindowFocus() == true
                "suggestion" -> livePopupContent?.hasWindowFocus() == true
                "address" -> liveAddressInput?.hasWindowFocus() == true
                else -> liveWebView?.hasWindowFocus() == true
            }
            val liveFocusOwnerHasFocus = when (liveFocusOwnerKind) {
                // The Dialog Window itself owns interaction; exact kind/instance and its
                // window focus are verified independently in AcceptanceSnapshotFocusOwnerContract.
                "modal" -> liveModalWindowHasFocus
                "ime" -> liveAddressInputHasFocus && liveImeVisible
                "dock-page-content" -> liveDockPageFocusedDescendantHasFocus
                "suggestion" -> livePopupContent?.hasWindowFocus() == true
                "address" -> liveAddressInputHasFocus
                else -> liveWebView?.hasFocus() == true
            }
            val liveEffectiveWindowHasFocus = when (liveFocusOwnerKind) {
                "modal" -> liveModalWindowHasFocus
                "suggestion" -> liveFocusOwnerHasWindowFocus
                else -> liveActivityWindowHasFocus && liveFocusOwnerHasWindowFocus
            }
            val liveIdentity = AcceptanceSnapshotReadinessMarkerContract.Identity(
                tabId = expectedTabId,
                pageKind = expectedPageKind,
                webViewUrl = currentPageUrl,
                webViewTitle = currentTab?.title.orEmpty(),
                effectiveWindowHasFocus = liveEffectiveWindowHasFocus,
                activityWindowHasFocus = liveActivityWindowHasFocus,
                modalWindowHasFocus = liveModalWindowHasFocus,
                focusOwnerKind = liveFocusOwnerKind,
                focusOwnerInstanceId = liveFocusOwnerInstanceId,
                focusOwnerHasFocus = liveFocusOwnerHasFocus,
                focusOwnerHasWindowFocus = liveFocusOwnerHasWindowFocus,
                focusOwnerModalKind = liveActiveModal?.value.orEmpty(),
                modalKinds = liveModalKinds,
                modalInstanceIds = liveModalInstanceIds,
                addressInputHasFocus = liveAddressInputHasFocus,
                imeVisible = liveImeVisible,
                suggestionPopupVisible = liveSuggestionPopupVisible,
                dockPageVisible = liveDockPageVisible,
                webViewHasFocus = liveWebView?.hasFocus() == true,
                webViewHasWindowFocus = liveWebView?.hasWindowFocus() == true,
                dockPageHostInstanceId = if (activity::dockPageHost.isInitialized) {
                    identityOf(activity.dockPageHost)
                } else 0L,
                dockPageFocusedDescendantInstanceId = identityOf(liveDockPageFocusedDescendant),
                dockPageFocusedDescendantHasFocus = liveDockPageFocusedDescendantHasFocus
            )
            val snapshotIdentity = snapshot?.let { captured ->
                val kinds = captured.optJSONArray("modalKinds") ?: JSONArray()
                val ids = captured.optJSONArray("modalInstanceIds") ?: JSONArray()
                AcceptanceSnapshotReadinessMarkerContract.Identity(
                    tabId = captured.optString("tabId"),
                    pageKind = captured.optString("pageKind"),
                    webViewUrl = captured.optString("webViewUrl"),
                    webViewTitle = captured.optString("webViewTitle"),
                    effectiveWindowHasFocus = captured.optBoolean("windowHasFocus", false),
                    activityWindowHasFocus = captured.optBoolean("activityWindowHasFocus", false),
                    modalWindowHasFocus = captured.optBoolean("modalWindowHasFocus", false),
                    focusOwnerKind = captured.optString("focusOwnerKind"),
                    focusOwnerInstanceId = captured.optLong("focusOwnerInstanceId", 0L),
                    focusOwnerHasFocus = captured.optBoolean("focusOwnerHasFocus", false),
                    focusOwnerHasWindowFocus = captured.optBoolean("focusOwnerHasWindowFocus", false),
                    focusOwnerModalKind = captured.optString("focusOwnerModalKind"),
                    modalKinds = (0 until kinds.length()).map { kinds.optString(it) },
                    modalInstanceIds = (0 until ids.length()).map { ids.optLong(it) },
                    addressInputHasFocus = captured.optBoolean("addressInputHasFocus", false),
                    imeVisible = captured.optBoolean("imeVisible", false),
                    suggestionPopupVisible = captured.optBoolean("suggestionPopupVisible", false),
                    dockPageVisible = captured.optBoolean("dockPageVisible", false),
                    webViewHasFocus = captured.optBoolean("webViewHasFocus", false),
                    webViewHasWindowFocus = captured.optBoolean("webViewHasWindowFocus", false),
                    dockPageHostInstanceId = captured.optLong("dockPageHostInstanceId", 0L),
                    dockPageFocusedDescendantInstanceId = captured.optLong("dockPageFocusedDescendantInstanceId", 0L),
                    dockPageFocusedDescendantHasFocus = captured.optBoolean("dockPageFocusedDescendantHasFocus", false)
                )
            }
            val contractFailures = if (snapshot == null) {
                listOf(if (priorCache == null) "snapshot-refresh-pending-no-cache" else "snapshot-refresh-pending")
            } else {
                AcceptanceSnapshotReadinessContract.validate(
                    state = "ready",
                    processName = processName,
                    expectedProcessName = if (activity.privateMode) activity.packageName + ":private" else activity.packageName,
                    processInstanceId = snapshot.optString("processInstanceId"),
                    expectedProcessInstanceId = NQVBApplication.processInstanceId,
                    pid = snapshot.optInt("processId", 0),
                    expectedPid = android.os.Process.myPid(),
                    activityName = snapshot.optString("activity"),
                    expectedActivityName = expectedActivity,
                    activityInstanceId = snapshot.optInt("activityInstanceId", 0),
                    expectedActivityInstanceId = System.identityHashCode(activity),
                    activityResumed = snapshot.optBoolean("activityResumed", false),
                    activityForeground = snapshot.optBoolean("activityForeground", false),
                    windowHasFocus = snapshot.optBoolean("windowHasFocus", false),
                    webViewHasFocus = snapshot.optBoolean("webViewHasFocus", false),
                    webViewHasWindowFocus = snapshot.optBoolean("webViewHasWindowFocus", false),
                    cacheRequestId = snapshot.optString("requestId"),
                    expectedCacheRequestId = NAVIGATION_SNAPSHOT_CACHE_REQUEST_ID,
                    cacheRevision = cacheRevision,
                    payloadRevision = payloadRevision,
                    capturedAtElapsedRealtimeMs = capturedAt,
                    nowElapsedRealtimeMs = now,
                    tabId = snapshot.optString("tabId"),
                    pageKind = snapshot.optString("pageKind"),
                    expectedTabId = expectedTabId,
                    expectedPageKind = expectedPageKind,
                    modalCount = snapshot.optInt("modalCount", -1),
                    modalKinds = (snapshot.optJSONArray("modalKinds")?.let { kinds ->
                        (0 until kinds.length()).map { kinds.optString(it) }
                    } ?: emptyList()),
                    uiStateRevision = snapshot.optLong("uiStateRevision", -1L),
                    expectedUiStateRevision = navigationAcceptanceUiStateRevision
                ) + acceptanceSnapshotFocusOwnerFailures(snapshot)
            }
            val ready = readinessRequested && contractFailures.isEmpty()
            val markerIdentity = AcceptanceSnapshotReadinessMarkerContract.resolve(
                snapshot = snapshotIdentity, live = liveIdentity, snapshotValidatedReady = ready
            )
            val modalKinds = JSONArray().apply { markerIdentity.modalKinds.forEach { put(it) } }
            val modalInstanceIds = JSONArray().apply { markerIdentity.modalInstanceIds.forEach { put(it) } }
            val fileName = PrivateNavigationSnapshotFocusRecoveryContract.readinessMarkerFileName(
                activity.privateMode
            )
            val file = java.io.File(activity.cacheDir, fileName)
            val payload = JSONObject()
                .put("state", if (ready) "ready" else "not-ready")
                .put("reason", reason.replace('|', '/').replace('\n', ' ').take(240))
                .put("processName", processName)
                .put("pid", android.os.Process.myPid())
                .put("processInstanceId", NQVBApplication.processInstanceId)
                .put("activity", expectedActivity)
                .put("activityInstanceId", System.identityHashCode(activity))
                .put("activityResumed", navigationAcceptanceOwnerState?.activityResumed == true)
                .put("activityForeground", navigationAcceptanceOwnerState?.activityForeground == true)
                .put("activityInBackground", navigationAcceptanceOwnerState?.activityInBackground ?: true)
                .put("activityFinishing", navigationAcceptanceOwnerState?.activityFinishing == true)
                .put("activityDestroyed", navigationAcceptanceOwnerState?.activityDestroyed == true)
                .put("activityLifecycleGeneration", navigationAcceptanceOwnerState?.lifecycleGeneration ?: 0L)
                .put("activityOwnerStateSequence", navigationAcceptanceOwnerState?.ownerStateSequence ?: 0L)
                .put("activityWindowHasFocus", navigationAcceptanceOwnerState?.activityWindowHasFocus == true)
                .put("windowHasFocus", markerIdentity.effectiveWindowHasFocus)
                .put("activityWindowHasFocus", markerIdentity.activityWindowHasFocus)
                .put("modalWindowHasFocus", markerIdentity.modalWindowHasFocus)
                .put("focusOwnerKind", markerIdentity.focusOwnerKind)
                .put("focusOwnerInstanceId", markerIdentity.focusOwnerInstanceId)
                .put("focusOwnerHasFocus", markerIdentity.focusOwnerHasFocus)
                .put("focusOwnerHasWindowFocus", markerIdentity.focusOwnerHasWindowFocus)
                .put("focusOwnerModalKind", markerIdentity.focusOwnerModalKind)
                .put("modalInstanceIds", modalInstanceIds)
                .put("addressInputHasFocus", markerIdentity.addressInputHasFocus)
                .put("imeVisible", markerIdentity.imeVisible)
                .put("suggestionPopupVisible", markerIdentity.suggestionPopupVisible)
                .put("dockPageVisible", markerIdentity.dockPageVisible)
                .put("dockPageHostInstanceId", markerIdentity.dockPageHostInstanceId)
                .put("dockPageFocusedDescendantInstanceId", markerIdentity.dockPageFocusedDescendantInstanceId)
                .put("dockPageFocusedDescendantHasFocus", markerIdentity.dockPageFocusedDescendantHasFocus)
                .put("uiStateRevision", if (ready) {
                    snapshot?.optLong("uiStateRevision", navigationAcceptanceUiStateRevision)
                        ?: navigationAcceptanceUiStateRevision
                } else navigationAcceptanceUiStateRevision)
                .put("observedAtElapsedRealtimeMs", now)
                .put("cacheRequestId", cacheRequestId)
                .put("cacheState", cacheStateLabel)
                .put("cacheCapturedAtElapsedRealtimeMs", capturedAt)
                .put("cacheRevision", cacheRevision)
                .put("payloadRevision", payloadRevision)
                .put("cacheAgeMs", if (cacheAgeMs >= 0L) cacheAgeMs else JSONObject.NULL)
                .put("tabId", markerIdentity.tabId)
                .put("expectedTabId", expectedTabId)
                .put("pageKind", markerIdentity.pageKind)
                .put("expectedPageKind", expectedPageKind)
                .put("webViewUrl", markerIdentity.webViewUrl)
                .put("webViewTitle", markerIdentity.webViewTitle)
                .put("modalCount", modalKinds.length())
                .put("modalKinds", modalKinds)
                .put("webViewHasFocus", markerIdentity.webViewHasFocus)
                .put("webViewHasWindowFocus", markerIdentity.webViewHasWindowFocus)
                .put("validationFailures", JSONArray(contractFailures))
            payload.put("writeEnqueuedAtElapsedRealtimeMs", now)
            fun scheduleRefreshAfterSkippedWrite(skipReason: String) {
                if (!AcceptanceSnapshotReadinessWriteContract.shouldRefreshAfterSkippedLiveState(skipReason)) return
                val activityInstanceId = System.identityHashCode(activity)
                activity.uiHandler.post {
                    if (navigationAcceptanceActivity?.get() !== activity ||
                        System.identityHashCode(activity) != activityInstanceId ||
                        !navigationAcceptanceActivityResumed || activity.activityInBackground ||
                        activity.isFinishing || activity.isDestroyed || !activity::root.isInitialized
                    ) return@post
                    android.util.Log.w(
                        "NQV-NavigationState",
                        "SNAPSHOT_READINESS_LIVE_REBASE_REQUESTED|reason=" + skipReason +
                            "|activity=" + expectedActivity +
                            "|instance=" + activityInstanceId +
                            "|tabId=" + activity.activeTab?.id.orEmpty() +
                            "|uiStateRevision=" + navigationAcceptanceUiStateRevision
                    )
                    if (activity.privateMode) {
                        activity.schedulePrivateNavigationSnapshotFocusRecovery(
                            "readiness-marker-rebase:" + skipReason,
                            activity.activityResumeGeneration
                        )
                    } else {
                        activity.scheduleNavigationAcceptanceSnapshotCacheRefreshAfterFocus(
                            "readiness-marker-rebase:" + skipReason,
                            activity.activityResumeGeneration,
                            advanceUiStateRevision = false,
                            publishPendingReadiness = false
                        )
                    }
                }
            }
            fun scheduleReadinessWriteDrain() {
                try {
                    navigationAcceptanceEvidenceExecutor.execute {
                        while (true) {
                            val latestWrite = navigationAcceptanceReadinessWriteQueue.poll() ?: break
                            runCatching { latestWrite.invoke() }.onFailure { failure ->
                                android.util.Log.e(
                                    "NQV-NavigationState",
                                    "SNAPSHOT_READINESS_DRAIN_TASK_FAILED",
                                    failure
                                )
                            }
                        }
                    }
                } catch (error: Throwable) {
                    navigationAcceptanceReadinessWriteQueue.onDrainSchedulingFailed()
                    throw error
                }
            }

            val readinessWriteTask: () -> Unit = {
                    val writeStartedAt = android.os.SystemClock.elapsedRealtime()
                    var writeSequence = 0L
                    var scheduleExpiryAfterWrite = false
                    var skippedReason = ""
                    val written = runCatching {
                        // Serialize sidecar read/decision/write and compare the queued marker
                        // against the live process, Activity, tab, UI revision and cache while
                        // holding the file lock. Historical process markers may be replaced;
                        // stale owners and out-of-order same-process writes may not.
                        val lockFile = java.io.File(file.parentFile, file.name + ".lock")
                        var didWrite = false
                        java.io.RandomAccessFile(lockFile, "rw").use { lockHandle ->
                            lockHandle.channel.lock().use {
                                // The marker is re-read only after the inter-process lock is held.
                                val existing = if (file.isFile) {
                                    runCatching { JSONObject(file.readText(Charsets.UTF_8)) }.getOrNull()
                                } else null
                                val existingMarker = acceptanceReadinessMarkerFromJson(existing)
                                val cacheState = synchronized(navigationAcceptanceSnapshotCacheLock) {
                                    navigationAcceptanceSnapshotCacheRevision to navigationAcceptanceSnapshotCache
                                }
                                val currentCache = runCatching {
                                    cacheState.second?.let { JSONObject(it) }
                                }.getOrNull()
                                val currentOwnerState = navigationAcceptanceOwnerState
                                val currentWeakReferenceMatches = navigationAcceptanceActivity?.get() === activity
                                val liveOwner = AcceptanceSnapshotReadinessWriteContract.LiveOwner(
                                    processName = currentOwnerState?.processName.orEmpty(),
                                    processInstanceId = currentOwnerState?.processInstanceId.orEmpty(),
                                    pid = currentOwnerState?.processId ?: 0,
                                    activityName = currentOwnerState?.activityName.orEmpty(),
                                    activityInstanceId = currentOwnerState?.activityInstanceId
                                        ?.takeIf { currentWeakReferenceMatches },
                                    activityResumed = currentOwnerState?.activityResumed == true &&
                                        currentWeakReferenceMatches,
                                    activityForeground = currentOwnerState?.activityForeground == true &&
                                        currentWeakReferenceMatches,
                                    uiStateRevision = currentOwnerState?.uiStateRevision ?: -1L,
                                    activeTabId = currentOwnerState?.activeTabId.orEmpty(),
                                    cacheRequestId = currentCache?.optString("requestId").orEmpty(),
                                    cacheCapturedAtElapsedRealtimeMs =
                                        currentCache?.optLong("snapshotCapturedAtElapsedRealtimeMs", 0L) ?: 0L,
                                    cacheRevision = cacheState.first,
                                    cachePayloadRevision = currentCache?.optLong("snapshotCacheRevision", -1L) ?: -1L,
                                    cacheProcessName = currentCache?.optString("processName").orEmpty(),
                                    cacheProcessInstanceId = currentCache?.optString("processInstanceId").orEmpty(),
                                    cachePid = currentCache?.optInt("processId", 0) ?: 0,
                                    cacheActivityName = currentCache?.optString("activity").orEmpty(),
                                    cacheActivityInstanceId = currentCache?.optInt("activityInstanceId", 0) ?: 0,
                                    cacheUiStateRevision = currentCache?.optLong("uiStateRevision", -1L) ?: -1L,
                                    cacheTabId = currentCache?.optString("tabId").orEmpty(),
                                    cachePageKind = currentCache?.optString("pageKind").orEmpty(),
                                    cacheReady = currentCache?.optBoolean("ready", false) == true,
                                    cacheFocusOwnerKind = currentCache?.optString("focusOwnerKind").orEmpty(),
                                    cacheFocusOwnerInstanceId = currentCache?.optLong("focusOwnerInstanceId", 0L) ?: 0L,
                                    cacheFocusOwnerHasFocus = currentCache?.optBoolean("focusOwnerHasFocus", false) == true,
                                    cacheFocusOwnerHasWindowFocus = currentCache?.optBoolean("focusOwnerHasWindowFocus", false) == true,
                                    lifecycleGeneration = currentOwnerState?.lifecycleGeneration ?: 0L,
                                    cacheLifecycleGeneration = currentCache?.optLong("activityLifecycleGeneration", 0L) ?: 0L,
                                    ownerStateSequence = currentOwnerState?.ownerStateSequence ?: 0L,
                                    cacheOwnerStateSequence = currentCache?.optLong("activityOwnerStateSequence", 0L) ?: 0L
                                )
                                val candidateMarker = acceptanceReadinessMarkerFromJson(payload)
                                val ownerDecision = if (candidateMarker != null) {
                                    AcceptanceSnapshotReadinessWriteContract.evaluateLiveOwner(
                                        candidate = candidateMarker,
                                        liveOwner = liveOwner
                                    )
                                } else {
                                    AcceptanceSnapshotReadinessWriteContract.Decision(
                                        false, "candidate-marker-invalid"
                                    )
                                }
                                if (!ownerDecision.allowed || candidateMarker == null) {
                                    skippedReason = ownerDecision.reason
                                    if (candidateMarker != null) scheduleRefreshAfterSkippedWrite(ownerDecision.reason)
                                    android.util.Log.w(
                                        "NQV-NavigationState",
                                        "SNAPSHOT_READINESS_OLDER_WRITE_SKIPPED|reason=" + ownerDecision.reason +
                                            "|sequence=not-assigned" +
                                            "|existingSequence=" + (existingMarker?.writeSequence ?: 0L) +
                                            "|candidateActivity=" + (candidateMarker?.activityInstanceId ?: 0) +
                                            "|currentActivity=" + (liveOwner.activityInstanceId ?: 0) +
                                            "|candidateTab=" + (candidateMarker?.expectedTabId.orEmpty()) +
                                            "|currentTab=" + liveOwner.activeTabId +
                                            "|candidateUiRevision=" + (candidateMarker?.uiStateRevision ?: -1L) +
                                            "|currentUiRevision=" + liveOwner.uiStateRevision +
                                            "|pid=" + liveOwner.pid
                                    )
                                } else {
                                    // Assign at the publication boundary, after live identity is proven.
                                    // updateAndGet also respects a persisted same-generation sequence.
                                    val assignedWriteSequence = navigationAcceptanceEvidenceSequence.updateAndGet {
                                        currentSequence ->
                                        AcceptanceSnapshotReadinessWriteContract.nextWriteSequence(
                                            currentSequence, existingMarker, candidateMarker
                                        )
                                    }
                                    writeSequence = assignedWriteSequence
                                    payload.put("writeSequence", assignedWriteSequence)
                                    val sequencedCandidateMarker = acceptanceReadinessMarkerFromJson(payload)
                                    val writeDecision = if (sequencedCandidateMarker != null) {
                                        AcceptanceSnapshotReadinessWriteContract.evaluate(
                                            candidate = sequencedCandidateMarker,
                                            existing = existingMarker,
                                            liveOwner = liveOwner
                                        )
                                    } else {
                                        AcceptanceSnapshotReadinessWriteContract.Decision(
                                            false, "candidate-marker-invalid-after-sequence"
                                        )
                                    }
                                    if (!writeDecision.allowed) {
                                        skippedReason = writeDecision.reason
                                        scheduleRefreshAfterSkippedWrite(writeDecision.reason)
                                        android.util.Log.w(
                                            "NQV-NavigationState",
                                            "SNAPSHOT_READINESS_OLDER_WRITE_SKIPPED|reason=" + writeDecision.reason +
                                                "|sequence=" + writeSequence +
                                                "|existingSequence=" + (existingMarker?.writeSequence ?: 0L) +
                                                "|candidateActivity=" + (sequencedCandidateMarker?.activityInstanceId ?: 0) +
                                                "|currentActivity=" + (liveOwner.activityInstanceId ?: 0) +
                                                "|candidateTab=" + (sequencedCandidateMarker?.expectedTabId.orEmpty()) +
                                                "|currentTab=" + liveOwner.activeTabId +
                                                "|candidateUiRevision=" + (sequencedCandidateMarker?.uiStateRevision ?: -1L) +
                                                "|currentUiRevision=" + liveOwner.uiStateRevision +
                                                "|pid=" + liveOwner.pid
                                        )
                                    } else {
                                        val payloadBytes = payload.toString().toByteArray(Charsets.UTF_8)
                                        val atomic = android.util.AtomicFile(file)
                                        val output = atomic.startWrite()
                                        try {
                                            output.write(payloadBytes)
                                            val commitOwnerFailures =
                                                AcceptanceActivityOwnerStateContract.commitFailures(
                                                    captured = currentOwnerState,
                                                    current = navigationAcceptanceOwnerState,
                                                    weakReferenceMatches = navigationAcceptanceActivity?.get() === activity
                                                )
                                            if (commitOwnerFailures.isNotEmpty()) {
                                                atomic.failWrite(output)
                                                skippedReason = "owner-state-changed-during-readiness-write:" +
                                                    commitOwnerFailures.joinToString(",")
                                                android.util.Log.w(
                                                    "NQV-NavigationState",
                                                    "SNAPSHOT_READINESS_COMMIT_REJECTED|reason=" + skippedReason +
                                                        "|capturedLifecycleGeneration=" + (currentOwnerState?.lifecycleGeneration ?: -1L) +
                                                        "|observedLifecycleGeneration=" + (navigationAcceptanceOwnerState?.lifecycleGeneration ?: -1L) +
                                                        "|capturedOwnerStateSequence=" + (currentOwnerState?.ownerStateSequence ?: -1L) +
                                                        "|observedOwnerStateSequence=" + (navigationAcceptanceOwnerState?.ownerStateSequence ?: -1L) +
                                                        "|weakReferenceMatches=" + (navigationAcceptanceActivity?.get() === activity)
                                                )
                                            } else {
                                                atomic.finishWrite(output)
                                                didWrite = file.isFile && file.length() > 0L
                                                scheduleExpiryAfterWrite = didWrite && ready && snapshot != null
                                            }
                                        } catch (error: Throwable) {
                                            atomic.failWrite(output)
                                            throw error
                                        }
                                    }
                                }
                            }
                        }
                        didWrite
                    }.getOrElse { error ->
                        android.util.Log.e(
                            "NQV-NavigationState",
                            "SNAPSHOT_READINESS_WRITE_FAILED|path=" + file.name +
                                "|sequence=" + writeSequence,
                            error
                        )
                        false
                    }
                    android.util.Log.i(
                        "NQV-NavigationState",
                        "SNAPSHOT_READINESS_WRITE_COMPLETE|state=" + (if (ready && written) "ready" else "not-ready") +
                            "|sequence=" + writeSequence +
                            "|path=" + file.name +
                            "|written=" + written +
                            "|skipReason=" + skippedReason +
                            "|queueDelayMs=" + (writeStartedAt - now).coerceAtLeast(0L) +
                            "|writeElapsedMs=" + (android.os.SystemClock.elapsedRealtime() - writeStartedAt).coerceAtLeast(0L) +
                            "|pid=" + android.os.Process.myPid() +
                            "|activity=" + expectedActivity +
                            "|instance=" + System.identityHashCode(activity)
                    )
                    if (scheduleExpiryAfterWrite && snapshot != null && writeSequence > 0L) {
                        scheduleAcceptanceSnapshotReadinessExpiry(
                            activity, snapshot, file, writeSequence
                        )
                    }
            }
            val enqueued = runCatching {
                val scheduleDrain = navigationAcceptanceReadinessWriteQueue.offer(readinessWriteTask)
                if (scheduleDrain) scheduleReadinessWriteDrain()
                true
            }.getOrElse { error ->
                android.util.Log.e(
                    "NQV-NavigationState",
                    "SNAPSHOT_READINESS_ENQUEUE_FAILED|path=" + file.name +
                        "|sequence=not-assigned",
                    error
                )
                false
            }
            android.util.Log.i(
                "NQV-NavigationState",
                "SNAPSHOT_READINESS_ENQUEUED|state=" + (if (ready && enqueued) "ready" else "not-ready") +
                    "|reason=" + reason +
                    "|path=" + file.name +
                    "|sequence=assigned-after-live-owner-validation-under-file-lock" +
                    "|revision=" + cacheRevision +
                    "|payloadRevision=" + payloadRevision +
                    "|cacheAgeMs=" + (if (cacheAgeMs >= 0L) cacheAgeMs.toString() else "unknown") +
                    "|cacheState=" + cacheStateLabel +
                    "|tabId=" + markerIdentity.tabId +
                    "|pageKind=" + markerIdentity.pageKind +
                    "|focusOwner=" + markerIdentity.focusOwnerKind +
                    "|focusOwnerInstanceId=" + markerIdentity.focusOwnerInstanceId +
                    "|modalCount=" + modalKinds.length() +
                    "|modalKinds=" + markerIdentity.modalKinds.joinToString(",") +
                    "|activity=" + expectedActivity +
                    "|instance=" + System.identityHashCode(activity) +
                    "|pid=" + android.os.Process.myPid() +
                    "|processInstance=" + NQVBApplication.processInstanceId +
                    "|failures=" + contractFailures.joinToString(",")
            )
            return ready && enqueued
        }

        private fun installMainLooperDiagnostics() {
            if (mainLooperDiagnosticsInstalled) return
            synchronized(MainActivity::class.java) {
                if (mainLooperDiagnosticsInstalled) return
                var dispatchStartedAt = 0L
                var dispatchLabel = ""
                Looper.getMainLooper().setMessageLogging(android.util.Printer { message ->
                    when {
                        message.startsWith(">>>>> Dispatching to") -> {
                            dispatchStartedAt = android.os.SystemClock.elapsedRealtime()
                            dispatchLabel = message.take(280)
                        }
                        message.startsWith("<<<<< Finished to") -> {
                            val elapsed = (android.os.SystemClock.elapsedRealtime() - dispatchStartedAt).coerceAtLeast(0L)
                            if (dispatchStartedAt > 0L && elapsed >= MAIN_LOOPER_SLOW_DISPATCH_THRESHOLD_MS) {
                                android.util.Log.w("NQV-StartupTiming", "MAIN_LOOPER_SLOW_DISPATCH|durationMs=" + elapsed + "|message=" + dispatchLabel)
                            }
                            dispatchStartedAt = 0L
                            dispatchLabel = ""
                        }
                    }
                })
                mainLooperDiagnosticsInstalled = true
                android.util.Log.i("NQV-StartupTiming", "MAIN_LOOPER_DIAGNOSTICS_INSTALLED thresholdMs=" + MAIN_LOOPER_SLOW_DISPATCH_THRESHOLD_MS)
            }
        }

        /**
         * Debug-only acceptance control. It suppresses only the JS-to-native
         * "playing" bridge callback while the monitor-recovery probe is active.
         * It never pauses HTMLMediaElement or changes Chromium AudioFocus.
         */
        @JvmStatic
        fun setRecoveryProbeMediaBridgeSuppressed(context: Context, suppressed: Boolean): Boolean {
            if ((context.applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) == 0) {
                return false
            }
            recoveryProbeSuppressMediaBridge = suppressed
            android.util.Log.i(
                "NQV-MediaPlayback",
                "RECOVERY_TEST_MEDIA_BRIDGE_SUPPRESSION=" + suppressed
            )
            return true
        }

        /**
         * Persist per-request lifecycle evidence independently from the payload
         * AtomicFile. This differentiates a queued callback that never starts from
         * a writer that started, failed, or finished.
         */
        private fun writeAcceptanceSnapshotProgress(
            activity: MainActivity,
            kind: String,
            requestId: String,
            state: String,
            detail: String = "",
            callbackEvent: String = "none"
        ): Boolean {
            val progressTag = if (kind == "navigation") "NQV-NavigationState" else "NQV-ViewSnapshot"
            if (
                callbackEvent !in setOf("none", "started", "finished") ||
                (callbackEvent == "started" && state != "started") ||
                (callbackEvent == "finished" && state !in setOf("published", "write-failed"))
            ) {
                android.util.Log.e(
                    progressTag,
                    "SNAPSHOT_PROGRESS_INVALID_CALLBACK_EVENT|kind=$kind|requestId=$requestId|" +
                        "state=$state|event=$callbackEvent"
                )
                return false
            }
            if (callbackEvent != "none" && Looper.myLooper() !== Looper.getMainLooper()) {
                android.util.Log.e(
                    progressTag,
                    "SNAPSHOT_PROGRESS_CALLBACK_OUTSIDE_MAIN_LOOPER|kind=$kind|requestId=$requestId|" +
                        "event=$callbackEvent|thread=" + Thread.currentThread().name
                )
                return false
            }
            val progressFile = java.io.File(
                activity.cacheDir,
                "nqv-$kind-progress-$requestId.json"
            )
            val now = android.os.SystemClock.elapsedRealtime()
            val previous = runCatching {
                if (progressFile.isFile) JSONObject(progressFile.readText(Charsets.UTF_8)) else JSONObject()
            }.getOrDefault(JSONObject())
            val previousQueuedAt = previous.optLong("queuedAtElapsedRealtimeMs", 0L)
            // Receiver ingress is persisted before the Activity/Main Looper is touched.
            // Use that monotonic origin for cache publishers too; never infer a UI queue
            // duration from the time spent writing two separate progress marker files.
            val ingressFile = java.io.File(
                activity.cacheDir,
                "nqv-$kind-ingress-$requestId.json"
            )
            val receiverEnteredAt = if (previousQueuedAt > 0L) 0L else runCatching {
                if (ingressFile.isFile) {
                    JSONObject(ingressFile.readText(Charsets.UTF_8))
                        .optLong("receiverElapsedRealtimeMs", 0L)
                } else 0L
            }.getOrDefault(0L)
            val queuedAt = when {
                previousQueuedAt > 0L -> previousQueuedAt
                receiverEnteredAt > 0L -> receiverEnteredAt
                state == "queued" -> now
                else -> 0L
            }
            val publisherStartedAt = if (state == "started") {
                previous.optLong("startedAtElapsedRealtimeMs").takeIf { it > 0L } ?: now
            } else previous.optLong("startedAtElapsedRealtimeMs")
            val queuedThread = previous.optString("queuedThread").ifBlank {
                if (state == "queued") Thread.currentThread().name
                else runCatching {
                    if (ingressFile.isFile) {
                        JSONObject(ingressFile.readText(Charsets.UTF_8)).optString("receiverThread")
                    } else ""
                }.getOrDefault("")
            }
            val startedThread = if (state == "started") {
                Thread.currentThread().name
            } else previous.optString("startedThread")
            val queueWaitMs = if (
                state in setOf("started", "published", "write-failed", "activity-instance-changed") &&
                queuedAt > 0L && publisherStartedAt > 0L
            ) {
                (publisherStartedAt - queuedAt).coerceAtLeast(0L)
            } else previous.optLong("queueWaitMs")
            val finishedAt = if (state in setOf("published", "write-failed", "activity-instance-changed")) {
                now
            } else previous.optLong("finishedAtElapsedRealtimeMs")
            val priorCallbackStartedAt = previous.optLong("callbackStartedAtElapsedRealtimeMs", 0L)
                .takeIf { it > 0L }
            val callbackStartedAt = when (callbackEvent) {
                "started" -> now
                else -> priorCallbackStartedAt
            }
            val priorCallbackFinishedAt = previous.optLong("callbackFinishedAtElapsedRealtimeMs", 0L)
                .takeIf { it > 0L }
            val callbackFinishedAt = when (callbackEvent) {
                "finished" -> if (callbackStartedAt != null) now else priorCallbackFinishedAt
                else -> priorCallbackFinishedAt
            }
            val processName = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                android.app.Application.getProcessName()
            } else activity.packageName
            val ownerState = navigationAcceptanceOwnerState
            val payload = JSONObject()
                .put("requestId", requestId)
                .put("kind", kind)
                .put("state", state)
                .put("detail", detail)
                .put("activity", ownerState?.activityName ?: activity.javaClass.simpleName)
                .put("activityInstanceId", ownerState?.activityInstanceId ?: System.identityHashCode(activity))
                .put("activityResumed", ownerState?.activityResumed == true)
                .put("activityForeground", ownerState?.activityForeground == true)
                .put("activityInBackground", ownerState?.activityInBackground ?: true)
                .put("activityFinishing", ownerState?.activityFinishing == true)
                .put("activityDestroyed", ownerState?.activityDestroyed == true)
                .put("activityLifecycleGeneration", ownerState?.lifecycleGeneration ?: 0L)
                .put("activityOwnerStateSequence", ownerState?.ownerStateSequence ?: 0L)
                .put("uiStateRevision", ownerState?.uiStateRevision ?: -1L)
                .put("activeTabId", ownerState?.activeTabId.orEmpty())
                .put("pageKind", ownerState?.pageKind.orEmpty())
                .put("processId", ownerState?.processId ?: android.os.Process.myPid())
                .put("processName", ownerState?.processName ?: processName)
                .put("processInstanceId", ownerState?.processInstanceId ?: NQVBApplication.processInstanceId)
                .put("cachePath", progressFile.name)
                .put("queuedAtElapsedRealtimeMs", if (queuedAt > 0L) queuedAt else JSONObject.NULL)
                .put("startedAtElapsedRealtimeMs", if (publisherStartedAt > 0L) publisherStartedAt else JSONObject.NULL)
                .put("finishedAtElapsedRealtimeMs", finishedAt)
                // Only an explicit event from the actual Main-Looper Runnable can
                // populate callback timestamps. Receiver-side cache publication leaves
                // both values null even though its progress state is "started".
                .put("callbackStartedAtElapsedRealtimeMs", callbackStartedAt ?: JSONObject.NULL)
                .put("callbackFinishedAtElapsedRealtimeMs", callbackFinishedAt ?: JSONObject.NULL)
                .put("callbackEvent", callbackEvent)
                .put(
                    "queueWaitMeasuredFrom",
                    previous.optString("queueWaitMeasuredFrom").ifBlank {
                        if (receiverEnteredAt > 0L) {
                            "receiver-entry"
                        } else if (queuedAt > 0L) {
                            "queued-marker"
                        } else {
                            "unavailable"
                        }
                    }
                )
                .put("updatedAtElapsedRealtimeMs", now)
                .put("queuedThread", queuedThread)
                .put("startedThread", startedThread)
                .put("queueWaitMs", queueWaitMs)
                .put("writerThread", Thread.currentThread().name)
            return runCatching {
                val atomicFile = android.util.AtomicFile(progressFile)
                val output = atomicFile.startWrite()
                try {
                    output.write(payload.toString().toByteArray(Charsets.UTF_8))
                    atomicFile.finishWrite(output)
                } catch (error: Throwable) {
                    atomicFile.failWrite(output)
                    throw error
                }
                android.util.Log.i(
                    if (kind == "navigation") "NQV-NavigationState" else "NQV-ViewSnapshot",
                    "SNAPSHOT_PROGRESS|kind=$kind|requestId=$requestId|state=$state|" +
                        "path=" + progressFile.name + "|bytes=" + progressFile.length() +
                        "|pid=" + android.os.Process.myPid() +
                        "|activity=" + activity.javaClass.simpleName +
                        "|instance=" + System.identityHashCode(activity) +
                        "|thread=" + Thread.currentThread().name +
                        "|queueWaitMs=$queueWaitMs|callbackEvent=$callbackEvent|detail=$detail"
                )
                progressFile.isFile && progressFile.length() > 0L
            }.getOrElse { error ->
                android.util.Log.e(
                    if (kind == "navigation") "NQV-NavigationState" else "NQV-ViewSnapshot",
                    "SNAPSHOT_PROGRESS_WRITE_FAILED|kind=$kind|requestId=$requestId|state=$state",
                    error
                )
                false
            }
        }

        private const val ACCEPTANCE_MAIN_LOOPER_START_TIMEOUT_MS = 2_200L
        // Only a newly resumed Activity needs a short first-focused-frame cache warmup.
        private const val ACCEPTANCE_CACHE_WARMUP_WAIT_MS = 900L
        private val acceptanceSnapshotWatchdogExecutor by lazy(LazyThreadSafetyMode.SYNCHRONIZED) {
            java.util.concurrent.Executors.newSingleThreadScheduledExecutor { runnable ->
                Thread(runnable, "NQV-Acceptance-Watchdog").apply { isDaemon = true }
            }
        }

        private fun scheduleSnapshotReadinessWatchdog(activity: MainActivity, reason: String) {
            if ((activity.applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) == 0) return
            val identity = System.identityHashCode(activity)
            val pid = android.os.Process.myPid()
            val processInstance = NQVBApplication.processInstanceId
            acceptanceSnapshotWatchdogExecutor.schedule({
                val fileName = if (activity.privateMode) {
                    "nqv-acceptance-snapshot-ready-private.json"
                } else {
                    "nqv-acceptance-snapshot-ready-main.json"
                }
                val markerFile = java.io.File(activity.cacheDir, fileName)
                val marker = runCatching {
                    if (markerFile.isFile) JSONObject(markerFile.readText(Charsets.UTF_8)) else null
                }.getOrNull()
                val readyForThisOwner = marker?.optString("state") == "ready" &&
                    marker.optInt("activityInstanceId", 0) == identity &&
                    marker.optInt("pid", 0) == pid &&
                    marker.optString("processInstanceId") == processInstance &&
                    marker.optLong("cacheRevision", 0L) > 0L
                if (readyForThisOwner) return@schedule

                val mainThread = Looper.getMainLooper().thread
                val mainThreadStack = mainThread.stackTrace.take(40).joinToString(" <- ") {
                    it.className + "." + it.methodName + ":" + it.lineNumber
                }.replace('|', '/')
                val evidenceName = if (activity.privateMode) {
                    "nqv-acceptance-snapshot-readiness-watchdog-private.json"
                } else {
                    "nqv-acceptance-snapshot-readiness-watchdog-main.json"
                }
                runCatching {
                    val evidence = java.io.File(activity.cacheDir, evidenceName)
                    val atomic = android.util.AtomicFile(evidence)
                    val output = atomic.startWrite()
                    try {
                        output.write(
                            JSONObject()
                                .put("state", "snapshot-not-ready")
                                .put("reason", reason)
                                .put("elapsedRealtimeMs", android.os.SystemClock.elapsedRealtime())
                                .put("mainThreadState", mainThread.state.name)
                                .put("mainThreadStack", mainThreadStack)
                                .put("marker", marker ?: JSONObject.NULL)
                                .put("activity", activity.javaClass.simpleName)
                                .put("activityInstanceId", identity)
                                .put("pid", pid)
                                .put("processInstanceId", processInstance)
                                .toString().toByteArray(Charsets.UTF_8)
                        )
                        atomic.finishWrite(output)
                    } catch (error: Throwable) {
                        atomic.failWrite(output)
                        throw error
                    }
                }.onFailure {
                    android.util.Log.e("NQV-NavigationState", "SNAPSHOT_READINESS_WATCHDOG_EVIDENCE_FAILED", it)
                }
                android.util.Log.w(
                    "NQV-NavigationState",
                    "SNAPSHOT_READINESS_WATCHDOG|reason=$reason|timeoutMs=$ACCEPTANCE_MAIN_LOOPER_START_TIMEOUT_MS" +
                        "|mainThreadState=" + mainThread.state.name +
                        "|mainThreadStack=" + mainThreadStack +
                        "|markerState=" + (marker?.optString("state") ?: "missing") +
                        "|cacheRevision=" + (marker?.optLong("cacheRevision", 0L) ?: 0L) +
                        "|activity=" + activity.javaClass.simpleName +
                        "|instance=$identity|pid=$pid|processInstance=$processInstance"
                )
            }, ACCEPTANCE_MAIN_LOOPER_START_TIMEOUT_MS, java.util.concurrent.TimeUnit.MILLISECONDS)
        }

        /**
         * Dispatch a Debug-only View/WebView snapshot to the UI thread with priority.
         *
         * The receiver intentionally remains on its process-local HandlerThread so
         * receipt/ingress stays responsive during cold start. A normal Handler.post()
         * puts the actual View read behind all already queued UI work; after force-stop
         * this was observed to stay queued for the full 3s navigation budget. Put the
         * one-shot capture at the front of the UI queue, and use the independent
         * receiver Looper for a bounded terminal watchdog. The AtomicBoolean arbitrates
         * the watchdog vs a late UI callback so a timed-out request can never publish
         * afterwards under the same nonce.
         */
        private fun dispatchAcceptanceSnapshotToMain(
            activity: MainActivity,
            kind: String,
            requestId: String,
            identity: Int,
            pid: Int,
            processName: String,
            ownerDetail: (String) -> String,
            diagnosticDetail: String = "",
            executeSnapshot: () -> String
        ): String {
            if (Looper.myLooper() === Looper.getMainLooper()) {
                writeAcceptanceSnapshotProgress(
                    activity, kind, requestId, "started",
                    "source=main-looper-capture; dispatch=inline",
                    callbackEvent = "started"
                )
                return executeSnapshot()
            }

            val tag = if (kind == "navigation") "NQV-NavigationState" else "NQV-ViewSnapshot"
            val queuedAt = android.os.SystemClock.elapsedRealtime()
            val safeDiagnostic = diagnosticDetail
                .replace('|', '/')
                .replace('\n', ' ')
                .replace('\r', ' ')
                .take(1_200)
            val queueDetail = "queued-for-main-looper; dispatch=postAtFrontOfQueue; " +
                "receiverThread=" + Thread.currentThread().name +
                "; startDeadlineMs=$ACCEPTANCE_MAIN_LOOPER_START_TIMEOUT_MS" +
                if (safeDiagnostic.isNotBlank()) "; cacheDiagnostic=$safeDiagnostic" else ""
            writeAcceptanceSnapshotProgress(
                activity, kind, requestId, "queued", queueDetail
            )

            // Do not schedule this deadline on Looper.myLooper(): that is the same
            // HandlerThread executing BroadcastReceiver.onReceive. If onReceive is
            // delayed by cache/receipt I/O, a receiver-Looper watchdog cannot run.
            val dispatchGate = AcceptanceSnapshotDispatchGate(
                scheduler = acceptanceSnapshotWatchdogExecutor,
                timeoutMillis = ACCEPTANCE_MAIN_LOOPER_START_TIMEOUT_MS,
                onStartDeadline = {
                    val currentActivity = navigationAcceptanceActivity?.get()
                    val instanceChanged = currentActivity !== activity
                    val terminalState = if (instanceChanged) "activity-instance-changed" else "write-failed"
                    val elapsed = (android.os.SystemClock.elapsedRealtime() - queuedAt).coerceAtLeast(0L)
                    val mainThread = Looper.getMainLooper().thread
                    val mainThreadState = mainThread.state.name
                    val mainThreadStack = mainThread.stackTrace.take(32).joinToString(" <- ") {
                        it.className + "." + it.methodName + ":" + it.lineNumber
                    }.replace('|', '/')
                    val detail = if (instanceChanged) {
                        "Activity instance changed before priority-posted main-Looper callback started; " +
                            "oldInstance=" + identity + "; currentInstance=" +
                            (currentActivity?.let { System.identityHashCode(it) } ?: 0)
                    } else {
                        "main-looper-start-deadline-exceeded; timeoutMs=" +
                            ACCEPTANCE_MAIN_LOOPER_START_TIMEOUT_MS + "; queuedForMs=" + elapsed +
                            "; activityResumed=" + navigationAcceptanceActivityResumed +
                            "; mainThreadState=" + mainThreadState +
                            "; mainThreadStack=" + mainThreadStack +
                            if (safeDiagnostic.isNotBlank()) "; cacheDiagnostic=$safeDiagnostic" else ""
                    }
                    writeAcceptanceSnapshotProgress(
                        activity, kind, requestId, terminalState, detail
                    )
                    android.util.Log.e(
                        tag,
                        "SNAPSHOT_MAIN_LOOPER_START_TIMEOUT|kind=" + kind + "|requestId=" + requestId +
                            "|state=" + terminalState + "|queuedForMs=" + elapsed +
                            "|timeoutMs=" + ACCEPTANCE_MAIN_LOOPER_START_TIMEOUT_MS +
                            "|pid=" + pid + "|activity=" + activity.javaClass.simpleName +
                            "|instance=" + identity + "|process=" + processName +
                            "|watchdogThread=" + Thread.currentThread().name +
                            "|mainThreadState=" + mainThread.state.name +
                            "|detail=" + detail
                    )
                }
            )

            val mainTask = Runnable {
                if (!dispatchGate.claimStart()) {
                    android.util.Log.w(
                        tag,
                        "SNAPSHOT_MAIN_LOOPER_LATE_CALLBACK_IGNORED|kind=" + kind +
                            "|requestId=" + requestId + "|pid=" + pid +
                            "|activity=" + activity.javaClass.simpleName + "|instance=" + identity
                    )
                    return@Runnable
                }
                writeAcceptanceSnapshotProgress(
                    activity, kind, requestId, "started",
                    "source=main-looper-capture; dispatch=postAtFrontOfQueue",
                    callbackEvent = "started"
                )
                val result = executeSnapshot()
                android.util.Log.i(
                    tag,
                    "SNAPSHOT_ASYNC_COMPLETED|kind=" + kind + "|requestId=" + requestId +
                        "|result=" + result + "|uiThread=" + Thread.currentThread().name
                )
            }
            val posted = activity.uiHandler.postAtFrontOfQueue(mainTask)
            if (posted) {
                android.util.Log.i(
                    tag,
                    "SNAPSHOT_MAIN_LOOPER_PRIORITY_POST|kind=" + kind + "|requestId=" + requestId +
                        "|pid=" + pid + "|activity=" + activity.javaClass.simpleName +
                        "|instance=" + identity + "|receiverThread=" + Thread.currentThread().name +
                        "|watchdogThread=NQV-Acceptance-Watchdog" +
                        "|timeoutMs=" + ACCEPTANCE_MAIN_LOOPER_START_TIMEOUT_MS
                )
                return ownerDetail("queued")
            }

            dispatchGate.cancel()
            writeAcceptanceSnapshotProgress(
                activity, kind, requestId, "write-failed",
                "Activity main Handler rejected priority-posted snapshot Runnable; " +
                    "cacheDiagnostic=" + safeDiagnostic
            )
            return ownerDetail("handler-rejected")
        }

        /**
         * Publish an immutable snapshot captured on the main thread. No View or
         * WebView object is read from the receiver HandlerThread.
         */
        private fun publishCachedNavigationSnapshot(
            activity: MainActivity,
            requestId: String,
            identity: Int,
            pid: Int,
            processName: String,
            ownerDetail: (String) -> String
        ): String? {
            val snapshotFile = java.io.File(activity.cacheDir, "nqv-navigation-$requestId.json")
            val maxAttempts = 3
            var lifecycleStarted = false
            var cacheAgeForPublication = -1L
            var publishedUrl = ""
            var publishedTitle = ""
            var ownerChangeDiagnostic = ""
            var cacheOwnerRebased = false
            var cacheUiRevisionBefore = -1L
            var cacheOwnerSequenceBefore = -1L

            val result = NavigationSnapshotRevisionPublisher.publishStable(
                maxAttempts = maxAttempts,
                readLatest = {
                    synchronized(navigationAcceptanceSnapshotCacheLock) {
                        val cachedText = navigationAcceptanceSnapshotCache
                            ?: return@synchronized null
                        val currentOwner = navigationAcceptanceOwnerState
                            ?: return@synchronized null
                        val revision = navigationAcceptanceSnapshotCacheRevision
                        val cachedJson = runCatching { JSONObject(cachedText) }.getOrNull()
                            ?: return@synchronized null
                        val now = android.os.SystemClock.elapsedRealtime()
                        val cacheOwner = acceptanceOwnerSnapshotFromJson(cachedJson)
                        val ownerDecision = NavigationSnapshotCacheOwnerRebaseContract.evaluate(
                            cachedRequestId = cachedJson.optString("requestId"),
                            expectedCacheRequestId = NAVIGATION_SNAPSHOT_CACHE_REQUEST_ID,
                            cacheReady = cachedJson.optBoolean("ready", false),
                            cacheRevision = revision,
                            payloadRevision = cachedJson.optLong("snapshotCacheRevision", -1L),
                            capturedAtElapsedRealtimeMs =
                                cachedJson.optLong("snapshotCapturedAtElapsedRealtimeMs", 0L),
                            cachedOwner = cacheOwner,
                            currentOwner = currentOwner,
                            nowElapsedRealtimeMs = now,
                            maxCacheAgeMs = NAVIGATION_SNAPSHOT_CACHE_MAX_AGE_MS
                        )
                        if (!ownerDecision.allowed) {
                            android.util.Log.w(
                                "NQV-NavigationState",
                                "SNAPSHOT_CACHE_OWNER_REBASE_REJECTED|requestId=" + requestId +
                                    "|reason=" + ownerDecision.reason +
                                    "|cacheRevision=" + revision +
                                    "|cacheAgeMs=" +
                                        (now - cachedJson.optLong("snapshotCapturedAtElapsedRealtimeMs", 0L)) +
                                    "|cacheUiRevision=" + cacheOwner.uiStateRevision +
                                    "|currentUiRevision=" + currentOwner.uiStateRevision +
                                    "|cacheOwnerSequence=" + cacheOwner.ownerStateSequence +
                                    "|currentOwnerSequence=" + currentOwner.ownerStateSequence +
                                    "|tabId=" + currentOwner.activeTabId +
                                    "|pageUrl=" + currentOwner.pageUrl
                            )
                            return@synchronized null
                        }
                        cacheOwnerRebased =
                            ownerDecision.reason == "same-page-owner-metadata-rebased"
                        cacheUiRevisionBefore = cacheOwner.uiStateRevision
                        cacheOwnerSequenceBefore = cacheOwner.ownerStateSequence
                        val normalizedOwner = ownerDecision.normalizedOwner
                            ?: return@synchronized null
                        val candidateText = if (cacheOwnerRebased) {
                            JSONObject(cachedJson.toString())
                                .put("uiStateRevision", normalizedOwner.uiStateRevision)
                                .put("activityOwnerStateSequence", normalizedOwner.ownerStateSequence)
                                .put("activityOwnerStateObservedAtElapsedRealtimeMs",
                                    normalizedOwner.observedAtElapsedRealtimeMs)
                                .put("snapshotOwnerStateRebased", true)
                                .put("snapshotOwnerStateSourceUiRevision", cacheOwner.uiStateRevision)
                                .put("snapshotOwnerStateSourceSequence", cacheOwner.ownerStateSequence)
                                .toString()
                        } else cachedText
                        NavigationSnapshotRevisionPublisher.VersionedSnapshot(
                            revision, cachedText, candidateText
                        )
                    }
                },
                isUsable = { candidate ->
                    val now = android.os.SystemClock.elapsedRealtime()
                    val parsed = runCatching { JSONObject(candidate.publicationValue) }.getOrNull()
                    val capturedAt = parsed?.optLong("snapshotCapturedAtElapsedRealtimeMs", 0L) ?: 0L
                    val cacheAgeMs = now - capturedAt
                    val currentOwnerState = navigationAcceptanceOwnerState
                    val valid = parsed != null &&
                        capturedAt > 0L &&
                        cacheAgeMs in 0L..NAVIGATION_SNAPSHOT_CACHE_MAX_AGE_MS &&
                        parsed.optLong("snapshotCacheRevision", -1L) == candidate.revision &&
                        parsed.optString("requestId") == NAVIGATION_SNAPSHOT_CACHE_REQUEST_ID &&
                        parsed.optBoolean("ready", false) &&
                        parsed.optInt("activityInstanceId", 0) == identity &&
                        parsed.optInt("processId", 0) == pid &&
                        parsed.optString("processName") == processName &&
                        parsed.optString("processInstanceId") == NQVBApplication.processInstanceId &&
                        parsed.optBoolean("activityResumed", false) &&
                        parsed.optBoolean("activityForeground", false) &&
                        parsed.optLong("uiStateRevision", -1L) > 0L &&
                        parsed.optLong("uiStateRevision", -1L) == navigationAcceptanceUiStateRevision &&
                        acceptanceSnapshotOwnerFailures(parsed, activity, currentOwnerState).isEmpty() &&
                        acceptanceSnapshotFocusOwnerFailures(parsed).isEmpty() &&
                        acceptanceSnapshotFocusOwnerChanged(parsed, currentOwnerState).isEmpty() &&
                        parsed.has("webViewUrl") &&
                        parsed.has("webViewTitle")
                    if (valid && parsed != null) {
                        cacheAgeForPublication = cacheAgeMs
                        publishedUrl = parsed.optString("webViewUrl")
                        publishedTitle = parsed.optString("webViewTitle")
                        if (!lifecycleStarted) {
                            // Receiver-side publication is already executing on the
                            // acceptance HandlerThread; no Main-Looper callback is used
                            // or awaited for this validated immutable-cache route.
                            writeAcceptanceSnapshotProgress(
                                activity, "navigation", requestId, "started",
                                "source=immutable-main-thread-cache; publishThread=" +
                                    Thread.currentThread().name +
                                    "; attempt=1; cacheRevision=" + candidate.revision +
                                    "; terminalRequiresMainLooperCallback=false"
                            )
                            lifecycleStarted = true
                        }
                    } else {
                        android.util.Log.w(
                            "NQV-NavigationState",
                            "SNAPSHOT_CACHE_REJECTED|requestId=" + requestId +
                                "|reason=candidate-not-usable|revision=" + candidate.revision +
                                "|capturedAt=" + capturedAt + "|ageMs=" + cacheAgeMs +
                                "|owner=" + activity.javaClass.simpleName +
                                "|instance=" + identity + "|pid=" + pid +
                                "|process=" + processName +
                                "|ready=" + (parsed?.optBoolean("ready", false) ?: false) +
                                "|windowFocus=" + (parsed?.optBoolean("windowHasFocus", false) ?: false) +
                                "|webFocus=" + (parsed?.optBoolean("webViewHasFocus", false) ?: false) +
                                "|webWindowFocus=" + (parsed?.optBoolean("webViewHasWindowFocus", false) ?: false)
                        )
                    }
                    valid
                },
                write = { candidate, attempt ->
                    val snapshot = JSONObject(candidate.publicationValue)
                        .put("requestId", requestId)
                        .put("snapshotSource", "immutable-main-thread-cache")
                        .put("snapshotCacheRevision", candidate.revision)
                        .put("snapshotCacheAgeMs", cacheAgeForPublication)
                    val payload = snapshot.toString().toByteArray(Charsets.UTF_8)
                    val atomicFile = android.util.AtomicFile(snapshotFile)
                    var output: java.io.FileOutputStream? = null
                    try {
                        output = atomicFile.startWrite()
                        output.write(payload)
                        atomicFile.finishWrite(output)
                    } catch (error: Throwable) {
                        if (output != null) {
                            try {
                                atomicFile.failWrite(output)
                            } catch (cleanupError: Throwable) {
                                error.addSuppressed(cleanupError)
                            }
                        }
                        throw java.io.IOException(
                            "AtomicFile publish failed; path=" + snapshotFile.absolutePath +
                                "; attempt=" + attempt +
                                "; parentExists=" + (snapshotFile.parentFile?.isDirectory == true) +
                                "; parentWritable=" + (snapshotFile.parentFile?.canWrite() == true) +
                                "; targetExists=" + snapshotFile.exists() +
                                "; bakExists=" + java.io.File(snapshotFile.path + ".bak").exists() +
                                "; freeBytes=" + (snapshotFile.parentFile?.usableSpace ?: -1L),
                            error
                        )
                    }
                    if (!snapshotFile.isFile || snapshotFile.length() <= 0L) {
                        throw java.io.IOException(
                            "AtomicFile finishWrite returned without a readable payload; path=" +
                                snapshotFile.absolutePath + "; attempt=" + attempt +
                                "; exists=" + snapshotFile.exists() +
                                "; bakExists=" + java.io.File(snapshotFile.path + ".bak").exists()
                        )
                    }
                    android.util.Log.i(
                        "NQV-NavigationState",
                        "SNAPSHOT_CACHE_WRITE_ATTEMPT|requestId=" + requestId +
                            "|attempt=" + attempt + "|revision=" + candidate.revision +
                            "|path=" + snapshotFile.absolutePath +
                            "|bytes=" + snapshotFile.length() +
                            "|activity=" + activity.javaClass.simpleName +
                            "|instance=" + identity + "|pid=" + pid
                    )
                },
                confirm = { candidate, attempt ->
                    synchronized(navigationAcceptanceSnapshotCacheLock) {
                        val revisionAfter = navigationAcceptanceSnapshotCacheRevision
                        val candidateSnapshot = runCatching {
                            JSONObject(candidate.publicationValue)
                        }.getOrNull()
                        val liveCacheText = navigationAcceptanceSnapshotCache
                        val liveCacheSnapshot = runCatching {
                            liveCacheText?.let { JSONObject(it) }
                        }.getOrNull()
                        val ownerAtRevisionCheck = navigationAcceptanceOwnerState

                        fun cacheVersion(
                            snapshot: JSONObject,
                            revision: Long
                        ) = NavigationSnapshotRevisionAdvanceContract.CacheVersion(
                            requestId = snapshot.optString("requestId"),
                            ready = snapshot.optBoolean("ready", false),
                            privateMode = snapshot.optBoolean("privateMode", false),
                            revision = revision,
                            payloadRevision = snapshot.optLong("snapshotCacheRevision", -1L),
                            capturedAtElapsedRealtimeMs =
                                snapshot.optLong("snapshotCapturedAtElapsedRealtimeMs", 0L),
                            owner = acceptanceOwnerSnapshotFromJson(snapshot)
                        )

                        val revisionDecision = NavigationSnapshotRevisionAdvanceContract.evaluate(
                            captured = candidateSnapshot?.let { cacheVersion(it, candidate.revision) },
                            current = liveCacheSnapshot?.let { cacheVersion(it, revisionAfter) },
                            expectedCacheRequestId = NAVIGATION_SNAPSHOT_CACHE_REQUEST_ID,
                            currentOwner = ownerAtRevisionCheck,
                            nowElapsedRealtimeMs = android.os.SystemClock.elapsedRealtime(),
                            maxCacheAgeMs = NAVIGATION_SNAPSHOT_CACHE_MAX_AGE_MS,
                            cacheTextMatchesCandidate = liveCacheText == candidate.value
                        )
                        if (!revisionDecision.allowed) {
                            android.util.Log.w(
                                "NQV-NavigationState",
                                "SNAPSHOT_CACHE_CONFIRM_REJECTED|requestId=" + requestId +
                                    "|revisionBefore=" + candidate.revision +
                                    "|revisionAfter=" + revisionAfter +
                                    "|reason=" + revisionDecision.reason +
                                    "|ownerChanged=" + revisionDecision.ownerChanged
                            )
                            NavigationSnapshotRevisionPublisher.Confirmation(
                                if (revisionDecision.ownerChanged) {
                                    NavigationSnapshotRevisionPublisher.ConfirmationState.OWNER_CHANGED
                                } else {
                                    NavigationSnapshotRevisionPublisher.ConfirmationState.SNAPSHOT_INVALID
                                },
                                revisionAfter
                            )
                        } else {
                            if (revisionDecision.revisionAdvanced) {
                                android.util.Log.i(
                                    "NQV-NavigationState",
                                    "SNAPSHOT_CACHE_REVISION_COALESCED|requestId=" + requestId +
                                        "|revisionBefore=" + candidate.revision +
                                        "|revisionAfter=" + revisionAfter +
                                        "|sameOwner=true|uiStateRevision=" +
                                        (ownerAtRevisionCheck?.uiStateRevision ?: -1L) +
                                        "|ownerStateSequence=" +
                                        (ownerAtRevisionCheck?.ownerStateSequence ?: -1L) +
                                        "|tabId=" + (ownerAtRevisionCheck?.activeTabId ?: "")
                                )
                            }
                            val latest = candidateSnapshot
                                ?: return@synchronized NavigationSnapshotRevisionPublisher.Confirmation(
                                    NavigationSnapshotRevisionPublisher.ConfirmationState.SNAPSHOT_INVALID,
                                    revisionAfter
                                )
                            val currentOwner = navigationAcceptanceOwnerState
                            val ownerFailures = latest?.let {
                                acceptanceSnapshotOwnerFailures(it, activity, currentOwner)
                            } ?: listOf("snapshot-json-missing")
                            val focusFailuresAtConfirm = latest?.let {
                                acceptanceSnapshotFocusOwnerFailures(it) +
                                    acceptanceSnapshotFocusOwnerChanged(it, currentOwner)
                            } ?: listOf("snapshot-json-missing")
                            fun observed(value: Any?): String = value?.toString() ?: "missing"
                            val ownerFailureDiagnostic =
                                "weakReferenceMatches=" + (navigationAcceptanceActivity?.get() === activity) +
                                    "|ownerFailures=" + ownerFailures.joinToString(",") +
                                    "|focusFailures=" + focusFailuresAtConfirm.joinToString(",") +
                                    "|expectedActivity=" + latest?.optString("activity") +
                                    "|observedActivity=" + observed(currentOwner?.activityName) +
                                    "|expectedActivityInstanceId=" + latest?.optInt("activityInstanceId", 0) +
                                    "|observedActivityInstanceId=" + observed(currentOwner?.activityInstanceId) +
                                    "|expectedPid=" + latest?.optInt("processId", 0) +
                                    "|observedPid=" + observed(currentOwner?.processId) +
                                    "|expectedProcessName=" + latest?.optString("processName") +
                                    "|observedProcessName=" + observed(currentOwner?.processName) +
                                    "|expectedProcessInstanceId=" + latest?.optString("processInstanceId") +
                                    "|observedProcessInstanceId=" + observed(currentOwner?.processInstanceId) +
                                    "|expectedResumed=" + latest?.optBoolean("activityResumed", false) +
                                    "|observedResumed=" + observed(currentOwner?.activityResumed) +
                                    "|expectedBackground=" + latest?.optBoolean("activityInBackground", true) +
                                    "|observedBackground=" + observed(currentOwner?.activityInBackground) +
                                    "|expectedFinishing=" + latest?.optBoolean("activityFinishing", false) +
                                    "|observedFinishing=" + observed(currentOwner?.activityFinishing) +
                                    "|expectedDestroyed=" + latest?.optBoolean("activityDestroyed", false) +
                                    "|observedDestroyed=" + observed(currentOwner?.activityDestroyed) +
                                    "|expectedLifecycleGeneration=" + latest?.optLong("activityLifecycleGeneration", -1L) +
                                    "|observedLifecycleGeneration=" + observed(currentOwner?.lifecycleGeneration) +
                                    "|expectedOwnerStateSequence=" + latest?.optLong("activityOwnerStateSequence", -1L) +
                                    "|observedOwnerStateSequence=" + observed(currentOwner?.ownerStateSequence) +
                                    "|expectedUiStateRevision=" + latest?.optLong("uiStateRevision", -1L) +
                                    "|observedUiStateRevision=" + observed(currentOwner?.uiStateRevision) +
                                    "|expectedTabId=" + latest?.optString("tabId") +
                                    "|observedTabId=" + observed(currentOwner?.activeTabId) +
                                    "|expectedActiveTabNavigationGeneration=" +
                                        latest?.optLong("activeTabNavigationGeneration", -1L) +
                                    "|observedActiveTabNavigationGeneration=" +
                                        observed(currentOwner?.activeTabNavigationGeneration) +
                                    "|expectedPageKind=" + latest?.optString("pageKind") +
                                    "|observedPageKind=" + observed(currentOwner?.pageKind) +
                                    "|expectedPageUrl=" + latest?.optString("webViewUrl") +
                                    "|observedPageUrl=" + observed(currentOwner?.pageUrl) +
                                    "|expectedPageTitle=" + latest?.optString("webViewTitle") +
                                    "|observedPageTitle=" + observed(currentOwner?.pageTitle) +
                                    "|expectedWebViewInstance=" + latest?.optInt("webViewInstanceId", 0) +
                                    "|observedWebViewInstance=" + observed(currentOwner?.webViewInstanceId) +
                                    "|expectedActivityWindowFocus=" + latest?.optBoolean("activityWindowHasFocus", false) +
                                    "|observedActivityWindowFocus=" + observed(currentOwner?.activityWindowHasFocus) +
                                    "|expectedFocusOwner=" + latest?.optString("focusOwnerKind") +
                                    "|observedFocusOwner=" + observed(currentOwner?.focusOwnerKind) +
                                    "|expectedFocusOwnerInstance=" + latest?.optLong("focusOwnerInstanceId", 0L) +
                                    "|observedFocusOwnerInstance=" + observed(currentOwner?.focusOwnerInstanceId) +
                                    "|expectedModalKinds=" + latest?.optJSONArray("modalKinds") +
                                    "|observedModalKinds=" + observed(currentOwner?.modalKinds) +
                                    "|expectedModalInstances=" + latest?.optJSONArray("modalInstanceIds") +
                                    "|observedModalInstances=" + observed(currentOwner?.modalInstanceIds) +
                                    "|expectedIme=" + latest?.optBoolean("imeVisible", false) +
                                    "|observedIme=" + observed(currentOwner?.imeVisible)
                            val ownerStillMatches = ownerFailures.isEmpty()
                            val payloadStillValid = latest != null &&
                                latest.optLong("snapshotCacheRevision", -1L) == candidate.revision &&
                                latest.optInt("activityInstanceId", 0) == identity &&
                                latest.optInt("processId", 0) == pid &&
                                latest.optString("processName") == processName &&
                                latest.optString("processInstanceId") == NQVBApplication.processInstanceId &&
                                latest.optBoolean("activityResumed", false) &&
                                latest.optBoolean("activityForeground", false) &&
                                latest.optBoolean("windowHasFocus", false) &&
                                acceptanceSnapshotFocusOwnerFailures(latest).isEmpty() &&
                                acceptanceSnapshotFocusOwnerChanged(latest, currentOwner).isEmpty() &&
                                latest.has("webViewUrl") && latest.has("webViewTitle") &&
                                latest.optString("webViewUrl") == publishedUrl &&
                                latest.optString("webViewTitle") == publishedTitle
                            if (!ownerStillMatches) {
                                ownerChangeDiagnostic = ownerFailureDiagnostic
                                android.util.Log.w(
                                    "NQV-NavigationState",
                                    "SNAPSHOT_OWNER_CONFIRM_REJECTED|requestId=" + requestId +
                                        "|attempt=" + attempt + "|" + ownerFailureDiagnostic
                                )
                                NavigationSnapshotRevisionPublisher.Confirmation(
                                    NavigationSnapshotRevisionPublisher.ConfirmationState.OWNER_CHANGED,
                                    revisionAfter
                                )
                            } else if (!payloadStillValid) {
                                android.util.Log.w(
                                    "NQV-NavigationState",
                                    "SNAPSHOT_PAYLOAD_CONFIRM_REJECTED|requestId=" + requestId +
                                        "|attempt=" + attempt + "|" + ownerFailureDiagnostic
                                )
                                NavigationSnapshotRevisionPublisher.Confirmation(
                                    NavigationSnapshotRevisionPublisher.ConfirmationState.SNAPSHOT_INVALID,
                                    revisionAfter
                                )
                            } else {
                                val ownerNow = currentOwner
                                    ?: return@synchronized NavigationSnapshotRevisionPublisher.Confirmation(
                                        NavigationSnapshotRevisionPublisher.ConfirmationState.OWNER_CHANGED,
                                        revisionAfter
                                    )
                                val publishedSnapshot = latest
                                    ?: return@synchronized NavigationSnapshotRevisionPublisher.Confirmation(
                                        NavigationSnapshotRevisionPublisher.ConfirmationState.SNAPSHOT_INVALID,
                                        revisionAfter
                                    )
                                val snapshotLifecycleGeneration =
                                    publishedSnapshot.optLong("activityLifecycleGeneration", -1L)
                                val snapshotOwnerSequence =
                                    publishedSnapshot.optLong("activityOwnerStateSequence", -1L)
                                val capturedOwner = acceptanceOwnerSnapshotFromJson(publishedSnapshot)
                                val normalizedOwner =
                                    AcceptanceActivityOwnerStateContract.rebaseSameResumedActivityLifecycle(
                                        captured = capturedOwner,
                                        current = ownerNow,
                                        weakReferenceMatches = navigationAcceptanceActivity?.get() === activity
                                    ) ?: return@synchronized NavigationSnapshotRevisionPublisher.Confirmation(
                                        NavigationSnapshotRevisionPublisher.ConfirmationState.OWNER_CHANGED,
                                        revisionAfter
                                    )
                                val needsOwnerStateRebase =
                                    snapshotLifecycleGeneration != normalizedOwner.lifecycleGeneration ||
                                        snapshotOwnerSequence != normalizedOwner.ownerStateSequence ||
                                        publishedSnapshot.optLong("uiStateRevision", -1L) != normalizedOwner.uiStateRevision ||
                                        publishedSnapshot.optString("focusOwnerKind") != normalizedOwner.focusOwnerKind ||
                                        publishedSnapshot.optLong("focusOwnerInstanceId", 0L) != normalizedOwner.focusOwnerInstanceId ||
                                        publishedSnapshot.optBoolean("focusOwnerHasFocus", false) != normalizedOwner.focusOwnerHasFocus ||
                                        publishedSnapshot.optBoolean("focusOwnerHasWindowFocus", false) != normalizedOwner.focusOwnerHasWindowFocus ||
                                        publishedSnapshot.optBoolean("activityWindowHasFocus", false) != normalizedOwner.activityWindowHasFocus ||
                                        publishedSnapshot.optBoolean("imeVisible", false) != normalizedOwner.imeVisible ||
                                        publishedSnapshot.optBoolean("addressInputHasFocus", false) != normalizedOwner.addressInputHasFocus ||
                                        publishedSnapshot.optLong("snapshotCacheRevision", -1L) != candidate.revision

                                fun ownerRebasedPayload(owner: AcceptanceActivityOwnerStateContract.Snapshot): JSONObject {
                                    val effectiveFocus = when (owner.focusOwnerKind) {
                                        "modal", "suggestion" -> owner.focusOwnerHasWindowFocus
                                        else -> owner.activityWindowHasFocus && owner.focusOwnerHasWindowFocus
                                    }
                                    return JSONObject(publishedSnapshot.toString())
                                        .put("requestId", requestId)
                                        .put("snapshotSource", "immutable-main-thread-cache")
                                        .put("snapshotCacheRevision", candidate.revision)
                                        .put("snapshotCacheAgeMs", cacheAgeForPublication)
                                        .put("activity", owner.activityName)
                                        .put("activityInstanceId", owner.activityInstanceId)
                                        .put("processId", owner.processId)
                                        .put("processName", owner.processName)
                                        .put("processInstanceId", owner.processInstanceId)
                                        .put("activityLifecycleGeneration", owner.lifecycleGeneration)
                                        .put("activityOwnerStateSequence", owner.ownerStateSequence)
                                        .put("activityOwnerStateObservedAtElapsedRealtimeMs", owner.observedAtElapsedRealtimeMs)
                                        .put("uiStateRevision", owner.uiStateRevision)
                                        .put("activityResumed", owner.activityResumed)
                                        .put("activityInBackground", owner.activityInBackground)
                                        .put("activityFinishing", owner.activityFinishing)
                                        .put("activityDestroyed", owner.activityDestroyed)
                                        .put("activityForeground", owner.activityForeground)
                                        .put("activityWindowHasFocus", owner.activityWindowHasFocus)
                                        .put("windowHasFocus", effectiveFocus)
                                        .put("focusOwnerKind", owner.focusOwnerKind)
                                        .put("focusOwnerInstanceId", owner.focusOwnerInstanceId)
                                        .put("focusOwnerHasFocus", owner.focusOwnerHasFocus)
                                        .put("focusOwnerHasWindowFocus", owner.focusOwnerHasWindowFocus)
                                        .put("focusOwnerModalKind", owner.modalKinds.lastOrNull().orEmpty())
                                        .put(
                                            "modalWindowHasFocus",
                                            owner.focusOwnerKind == "modal" && owner.focusOwnerHasWindowFocus
                                        )
                                        .put("modalKinds", JSONArray(owner.modalKinds))
                                        .put("modalInstanceIds", JSONArray(owner.modalInstanceIds))
                                        .put("imeVisible", owner.imeVisible)
                                        .put("addressInputHasFocus", owner.addressInputHasFocus)
                                        .put("suggestionPopupVisible", owner.suggestionPopupVisible)
                                        .put("dockPageVisible", owner.dockPageVisible)
                                        .put("homeSuggestionsPopupShowing", owner.suggestionPopupVisible)
                                        .put("homeSuggestionsPopupFocusable", owner.suggestionPopupVisible)
                                        .put(
                                            "webViewHasFocus",
                                            owner.focusOwnerKind == "webview" && owner.focusOwnerHasFocus
                                        )
                                        .put(
                                            "webViewHasWindowFocus",
                                            owner.focusOwnerKind == "webview" && owner.focusOwnerHasWindowFocus
                                        )
                                        .put("tabId", owner.activeTabId)
                                        .put("pageKind", owner.pageKind)
                                        .put("webViewUrl", owner.pageUrl)
                                        .put("webViewTitle", owner.pageTitle)
                                        .put("webViewInstanceId", owner.webViewInstanceId)
                                        .put("activeTabNavigationGeneration", owner.activeTabNavigationGeneration)
                                }

                                fun writeAndReadOwnerRebase(
                                    owner: AcceptanceActivityOwnerStateContract.Snapshot
                                ): JSONObject? {
                                    val atomicRebase = android.util.AtomicFile(snapshotFile)
                                    var rebaseOutput: java.io.FileOutputStream? = null
                                    try {
                                        rebaseOutput = atomicRebase.startWrite()
                                        rebaseOutput.write(
                                            ownerRebasedPayload(owner).toString().toByteArray(Charsets.UTF_8)
                                        )
                                        atomicRebase.finishWrite(rebaseOutput)
                                    } catch (error: Throwable) {
                                        if (rebaseOutput != null) {
                                            runCatching { atomicRebase.failWrite(rebaseOutput) }
                                                .exceptionOrNull()?.let(error::addSuppressed)
                                        }
                                        android.util.Log.e(
                                            "NQV-NavigationState",
                                            "SNAPSHOT_OWNER_STATE_REBASE_WRITE_FAILED|requestId=" +
                                                requestId + "|path=" + snapshotFile.absolutePath,
                                            error
                                        )
                                        return null
                                    }
                                    return if (snapshotFile.isFile && snapshotFile.length() > 0L) {
                                        runCatching {
                                            JSONObject(snapshotFile.readText(Charsets.UTF_8))
                                        }.getOrNull()
                                    } else null
                                }

                                fun persistedOwnerMatches(
                                    persisted: JSONObject?,
                                    owner: AcceptanceActivityOwnerStateContract.Snapshot
                                ): Boolean {
                                    if (persisted == null) return false
                                    val effectiveFocus = when (owner.focusOwnerKind) {
                                        "modal", "suggestion" -> owner.focusOwnerHasWindowFocus
                                        else -> owner.activityWindowHasFocus && owner.focusOwnerHasWindowFocus
                                    }
                                    return persisted.optString("requestId") == requestId &&
                                        persisted.optLong("snapshotCacheRevision", -1L) == candidate.revision &&
                                        persisted.optString("activity") == owner.activityName &&
                                        persisted.optInt("activityInstanceId", 0) == owner.activityInstanceId &&
                                        persisted.optInt("processId", 0) == owner.processId &&
                                        persisted.optString("processName") == owner.processName &&
                                        persisted.optString("processInstanceId") == owner.processInstanceId &&
                                        persisted.optLong("activityLifecycleGeneration", -1L) == owner.lifecycleGeneration &&
                                        persisted.optLong("activityOwnerStateSequence", -1L) == owner.ownerStateSequence &&
                                        persisted.optLong("uiStateRevision", -1L) == owner.uiStateRevision &&
                                        persisted.optBoolean("activityResumed", false) == owner.activityResumed &&
                                        persisted.optBoolean("activityInBackground", true) == owner.activityInBackground &&
                                        persisted.optBoolean("activityFinishing", false) == owner.activityFinishing &&
                                        persisted.optBoolean("activityDestroyed", false) == owner.activityDestroyed &&
                                        persisted.optBoolean("activityForeground", false) == owner.activityForeground &&
                                        persisted.optBoolean("activityWindowHasFocus", false) == owner.activityWindowHasFocus &&
                                        persisted.optBoolean("windowHasFocus", false) == effectiveFocus &&
                                        persisted.optLong("activeTabNavigationGeneration", -1L) ==
                                            owner.activeTabNavigationGeneration &&
                                        persisted.optString("tabId") == owner.activeTabId &&
                                        persisted.optString("pageKind") == owner.pageKind &&
                                        persisted.optString("webViewUrl") == owner.pageUrl &&
                                        persisted.optString("webViewTitle") == owner.pageTitle &&
                                        persisted.optInt("webViewInstanceId", 0) == owner.webViewInstanceId &&
                                        persisted.optString("focusOwnerKind") == owner.focusOwnerKind &&
                                        persisted.optLong("focusOwnerInstanceId", 0L) == owner.focusOwnerInstanceId &&
                                        persisted.optBoolean("focusOwnerHasFocus", false) == owner.focusOwnerHasFocus &&
                                        persisted.optBoolean("focusOwnerHasWindowFocus", false) ==
                                            owner.focusOwnerHasWindowFocus &&
                                        persisted.optString("focusOwnerModalKind") == owner.modalKinds.lastOrNull().orEmpty() &&
                                        persisted.optBoolean("modalWindowHasFocus", false) ==
                                            (owner.focusOwnerKind == "modal" && owner.focusOwnerHasWindowFocus) &&
                                        persisted.optJSONArray("modalKinds")?.toString() ==
                                            JSONArray(owner.modalKinds).toString() &&
                                        persisted.optJSONArray("modalInstanceIds")?.toString() ==
                                            JSONArray(owner.modalInstanceIds).toString() &&
                                        persisted.optBoolean("imeVisible", false) == owner.imeVisible &&
                                        persisted.optBoolean("addressInputHasFocus", false) == owner.addressInputHasFocus &&
                                        persisted.optBoolean("suggestionPopupVisible", false) == owner.suggestionPopupVisible &&
                                        persisted.optBoolean("dockPageVisible", false) == owner.dockPageVisible &&
                                        persisted.optBoolean("webViewHasFocus", false) ==
                                            (owner.focusOwnerKind == "webview" && owner.focusOwnerHasFocus) &&
                                        persisted.optBoolean("webViewHasWindowFocus", false) ==
                                            (owner.focusOwnerKind == "webview" && owner.focusOwnerHasWindowFocus)
                                }

                                var persistedOwnerSnapshot: JSONObject? = latest
                                if (needsOwnerStateRebase) {
                                    persistedOwnerSnapshot = writeAndReadOwnerRebase(normalizedOwner)
                                    if (!persistedOwnerMatches(persistedOwnerSnapshot, normalizedOwner)) {
                                        ownerChangeDiagnostic =
                                            "atomic-owner-rebase-readback-mismatch" +
                                                "|activityInstanceId=" + normalizedOwner.activityInstanceId +
                                                "|pid=" + normalizedOwner.processId +
                                                "|lifecycleGeneration=" + normalizedOwner.lifecycleGeneration +
                                                "|ownerStateSequence=" + normalizedOwner.ownerStateSequence
                                        android.util.Log.w(
                                            "NQV-NavigationState",
                                            "SNAPSHOT_OWNER_STATE_REBASE_READBACK_REJECTED|requestId=" +
                                                requestId + "|" + ownerChangeDiagnostic
                                        )
                                        return@synchronized NavigationSnapshotRevisionPublisher.Confirmation(
                                            NavigationSnapshotRevisionPublisher.ConfirmationState.SNAPSHOT_INVALID,
                                            revisionAfter
                                        )
                                    }
                                    android.util.Log.i(
                                        "NQV-NavigationState",
                                        "SNAPSHOT_OWNER_STATE_REBASED|requestId=" + requestId +
                                            "|fromGeneration=" + snapshotLifecycleGeneration +
                                            "|toGeneration=" + normalizedOwner.lifecycleGeneration +
                                            "|fromSequence=" + snapshotOwnerSequence +
                                            "|toSequence=" + normalizedOwner.ownerStateSequence +
                                            "|activeTabNavigationGeneration=" +
                                                normalizedOwner.activeTabNavigationGeneration +
                                            "|revision=" + revisionAfter
                                    )
                                }

                                // Reconcile a bounded sequence of same-owner input-focus transitions.
                                // Each pass captures one immutable current owner, validates the strict
                                // Activity/process/tab/page/revision/modal contract, and preserves
                                // focusFailures through prepareForAtomicPublication. No dispatch is replayed.
                                var ownerToReconcile = normalizedOwner
                                var finalOwner = normalizedOwner
                                var finalChangedFields: List<String> = emptyList()
                                var repairWrites = 0
                                var confirmationPasses = 0
                                var ownerConfirmed = false
                                while (!ownerConfirmed) {
                                    if (
                                        confirmationPasses >=
                                        AcceptanceActivityOwnerStateContract.MAX_ATOMIC_PUBLICATION_REBASE_WRITES + 1
                                    ) {
                                        ownerChangeDiagnostic =
                                            "owner-state-did-not-stabilize-within-bounded-rebase" +
                                                "|confirmationPasses=" + confirmationPasses +
                                                "|repairWrites=" + repairWrites +
                                                "|maximumRepairWrites=" +
                                                    AcceptanceActivityOwnerStateContract.MAX_ATOMIC_PUBLICATION_REBASE_WRITES +
                                                "|ownerStateSequence=" + finalOwner.ownerStateSequence
                                        android.util.Log.w(
                                            "NQV-NavigationState",
                                            "SNAPSHOT_OWNER_CONFIRM_REJECTED|requestId=" + requestId +
                                                "|" + ownerChangeDiagnostic
                                        )
                                        return@synchronized NavigationSnapshotRevisionPublisher.Confirmation(
                                            NavigationSnapshotRevisionPublisher.ConfirmationState.OWNER_CHANGED,
                                            revisionAfter
                                        )
                                    }
                                    confirmationPasses += 1

                                    val ownerAtConfirm = navigationAcceptanceOwnerState
                                    val ownerDecision =
                                        AcceptanceActivityOwnerStateContract.prepareForAtomicPublication(
                                            captured = ownerToReconcile,
                                            current = ownerAtConfirm,
                                            weakReferenceMatches = navigationAcceptanceActivity?.get() === activity
                                        )
                                    if (!ownerDecision.allowed) {
                                        val focusFailure = ownerDecision.failures.any { failure ->
                                            failure.startsWith("focus-") ||
                                                failure.contains("modal") ||
                                                failure.contains("ime") ||
                                                failure.contains("suggestion") ||
                                                failure.contains("dock-page") ||
                                                failure.contains("activity-window")
                                        }
                                        ownerChangeDiagnostic =
                                            "owner-rebase-rejected-before-stable-return" +
                                                "|changedFields=" + ownerDecision.changedFields.joinToString(",") +
                                                "|failures=" + ownerDecision.failures.joinToString(",") +
                                                "|expectedOwnerStateSequence=" + ownerToReconcile.ownerStateSequence +
                                                "|observedOwnerStateSequence=" +
                                                    (ownerAtConfirm?.ownerStateSequence ?: -1L)
                                        android.util.Log.w(
                                            "NQV-NavigationState",
                                            "SNAPSHOT_OWNER_CONFIRM_REJECTED|requestId=" + requestId +
                                                "|" + ownerChangeDiagnostic
                                        )
                                        return@synchronized NavigationSnapshotRevisionPublisher.Confirmation(
                                            if (focusFailure) {
                                                NavigationSnapshotRevisionPublisher.ConfirmationState.SNAPSHOT_INVALID
                                            } else {
                                                NavigationSnapshotRevisionPublisher.ConfirmationState.OWNER_CHANGED
                                            },
                                            revisionAfter
                                        )
                                    }

                                    val normalizedAtConfirm = ownerDecision.normalized ?: run {
                                        ownerChangeDiagnostic =
                                            "owner-normalization-missing-during-bounded-rebase" +
                                                "|failures=" + ownerDecision.failures.joinToString(",")
                                        return@synchronized NavigationSnapshotRevisionPublisher.Confirmation(
                                            NavigationSnapshotRevisionPublisher.ConfirmationState.OWNER_CHANGED,
                                            revisionAfter
                                        )
                                    }
                                    finalChangedFields = ownerDecision.changedFields

                                    if (!persistedOwnerMatches(persistedOwnerSnapshot, normalizedAtConfirm)) {
                                        if (
                                            repairWrites >=
                                            AcceptanceActivityOwnerStateContract.MAX_ATOMIC_PUBLICATION_REBASE_WRITES
                                        ) {
                                            ownerChangeDiagnostic =
                                                "owner-state-did-not-stabilize-within-bounded-rebase" +
                                                    "|changedFields=" + ownerDecision.changedFields.joinToString(",") +
                                                    "|expectedOwnerStateSequence=" + normalizedAtConfirm.ownerStateSequence +
                                                    "|persistedOwnerStateSequence=" +
                                                        (persistedOwnerSnapshot?.optLong("activityOwnerStateSequence", -1L) ?: -1L) +
                                                    "|repairWrites=" + repairWrites +
                                                    "|maximumRepairWrites=" +
                                                        AcceptanceActivityOwnerStateContract.MAX_ATOMIC_PUBLICATION_REBASE_WRITES
                                            android.util.Log.w(
                                                "NQV-NavigationState",
                                                "SNAPSHOT_OWNER_CONFIRM_REJECTED|requestId=" + requestId +
                                                    "|" + ownerChangeDiagnostic
                                            )
                                            return@synchronized NavigationSnapshotRevisionPublisher.Confirmation(
                                                NavigationSnapshotRevisionPublisher.ConfirmationState.OWNER_CHANGED,
                                                revisionAfter
                                            )
                                        }

                                        val sequenceBeforeRepair = ownerToReconcile.ownerStateSequence
                                        val repairedSnapshot = writeAndReadOwnerRebase(normalizedAtConfirm)
                                        val verifiedRepairSnapshot = repairedSnapshot ?: run {
                                            ownerChangeDiagnostic =
                                                "atomic-owner-sequence-rebase-readback-missing" +
                                                    "|changedFields=" + ownerDecision.changedFields.joinToString(",") +
                                                    "|ownerStateSequence=" + normalizedAtConfirm.ownerStateSequence
                                            android.util.Log.w(
                                                "NQV-NavigationState",
                                                "SNAPSHOT_OWNER_STATE_REBASE_READBACK_REJECTED|requestId=" +
                                                    requestId + "|" + ownerChangeDiagnostic
                                            )
                                            return@synchronized NavigationSnapshotRevisionPublisher.Confirmation(
                                                NavigationSnapshotRevisionPublisher.ConfirmationState.SNAPSHOT_INVALID,
                                                revisionAfter
                                            )
                                        }
                                        if (!persistedOwnerMatches(verifiedRepairSnapshot, normalizedAtConfirm)) {
                                            ownerChangeDiagnostic =
                                                "atomic-owner-sequence-rebase-readback-failed" +
                                                    "|changedFields=" + ownerDecision.changedFields.joinToString(",") +
                                                    "|ownerStateSequence=" + normalizedAtConfirm.ownerStateSequence
                                            android.util.Log.w(
                                                "NQV-NavigationState",
                                                "SNAPSHOT_OWNER_STATE_REBASE_READBACK_REJECTED|requestId=" +
                                                    requestId + "|" + ownerChangeDiagnostic
                                            )
                                            return@synchronized NavigationSnapshotRevisionPublisher.Confirmation(
                                                NavigationSnapshotRevisionPublisher.ConfirmationState.SNAPSHOT_INVALID,
                                                revisionAfter
                                            )
                                        }

                                        persistedOwnerSnapshot = verifiedRepairSnapshot
                                        finalOwner = normalizedAtConfirm
                                        ownerToReconcile = normalizedAtConfirm
                                        repairWrites += 1
                                        android.util.Log.i(
                                            "NQV-NavigationState",
                                            "SNAPSHOT_OWNER_SEQUENCE_ADVANCE_REBASED|requestId=" + requestId +
                                                "|fromSequence=" + sequenceBeforeRepair +
                                                "|toSequence=" + finalOwner.ownerStateSequence +
                                                "|repairWrite=" + repairWrites +
                                                "|changedFields=" + ownerDecision.changedFields.joinToString(",") +
                                                "|revision=" + revisionAfter
                                        )
                                        // Re-read the current owner after every bounded AtomicFile repair.
                                        continue
                                    }

                                    // Close the owner-reference race even when read-back already matches.
                                    if (navigationAcceptanceOwnerState !== ownerAtConfirm) {
                                        finalOwner = normalizedAtConfirm
                                        ownerToReconcile = normalizedAtConfirm
                                        continue
                                    }

                                    finalOwner = normalizedAtConfirm
                                    ownerConfirmed = true
                                }

                                if (!persistedOwnerMatches(persistedOwnerSnapshot, finalOwner) ||
                                    persistedOwnerSnapshot?.optString("requestId") != requestId ||
                                    persistedOwnerSnapshot?.optLong("snapshotCacheRevision", -1L) != candidate.revision
                                ) {
                                    return@synchronized NavigationSnapshotRevisionPublisher.Confirmation(
                                        NavigationSnapshotRevisionPublisher.ConfirmationState.SNAPSHOT_INVALID,
                                        revisionAfter
                                    )
                                }

                                // This is the publication linearization point. A later owner
                                // event is a subsequent UI state, not a retroactive write race.
                                android.util.Log.i(
                                    "NQV-NavigationState",
                                    "SNAPSHOT_OWNER_CONFIRM_LINEARIZED|requestId=" + requestId +
                                        "|activityInstanceId=" + finalOwner.activityInstanceId +
                                        "|pid=" + finalOwner.processId +
                                        "|lifecycleGeneration=" + finalOwner.lifecycleGeneration +
                                        "|ownerStateSequence=" + finalOwner.ownerStateSequence +
                                        "|tabId=" + finalOwner.activeTabId +
                                        "|changedFields=" + finalChangedFields.joinToString(",") +
                                        "|revision=" + revisionAfter
                                )

                                val terminalProgressWritten = writeAcceptanceSnapshotProgress(
                                    activity, "navigation", requestId, "published",
                                    "source=immutable-main-thread-cache; path=cache/" +
                                        snapshotFile.name +
                                        "; bytes=" + snapshotFile.length() +
                                        "; revisionBefore=" + candidate.revision +
                                        "; revisionAfter=" + revisionAfter +
                                        "; activityLifecycleGeneration=" + finalOwner.lifecycleGeneration +
                                        "; ownerStateSequence=" + finalOwner.ownerStateSequence +
                                        "; activeTabNavigationGeneration=" +
                                            finalOwner.activeTabNavigationGeneration +
                                        "; attempts=" + attempt +
                                        "; url=" + publishedUrl +
                                        "; title=" + publishedTitle +
                                        "; owner=" + activity.javaClass.simpleName +
                                        "; instance=" + identity + "; pid=" + pid
                                )
                                if (!terminalProgressWritten) {
                                    android.util.Log.e(
                                        "NQV-NavigationState",
                                        "SNAPSHOT_TERMINAL_PROGRESS_NOT_DURABLE|requestId=" + requestId +
                                            "|revisionBefore=" + candidate.revision +
                                            "|revisionAfter=" + revisionAfter
                                    )
                                    return@synchronized NavigationSnapshotRevisionPublisher.Confirmation(
                                        NavigationSnapshotRevisionPublisher.ConfirmationState.SNAPSHOT_INVALID,
                                        revisionAfter
                                    )
                                }
                                NavigationSnapshotRevisionPublisher.Confirmation(
                                    NavigationSnapshotRevisionPublisher.ConfirmationState.STABLE,
                                    revisionAfter
                                )
                            }
                        }
                    }
                },
                discardStale = { revisionBefore, revisionAfter, reason ->
                    // AtomicFile.delete() removes the base file and its .bak sidecar.
                    android.util.AtomicFile(snapshotFile).delete()
                    android.util.Log.w(
                        "NQV-NavigationState",
                        "SNAPSHOT_CACHE_STALE_REVISION_REMOVED|requestId=" + requestId +
                            "|path=" + snapshotFile.absolutePath +
                            "|revisionBefore=" + revisionBefore +
                            "|revisionAfter=" + revisionAfter +
                            "|reason=" + reason +
                            "|owner=" + activity.javaClass.simpleName +
                            "|instance=" + identity + "|pid=" + pid
                    )
                }
            )

            if (result.reason == "candidate-not-usable") return null
            if (!result.published) {
                val failure = result.failure
                fun safe(value: String): String = value
                    .replace('|', '/')
                    .replace('\n', ' ')
                    .replace('\r', ' ')
                val causeChain = generateSequence(failure) { it.cause }
                    .joinToString(" > ") {
                        it.javaClass.name + ":" + safe(it.message.orEmpty())
                    }
                val detail = when (result.reason) {
                    "atomic-file-write-failed" ->
                        "atomic-file-write-failed|path=" + snapshotFile.absolutePath +
                            "|exception=" + (failure?.javaClass?.name ?: "unknown") +
                            "|message=" + safe(failure?.message.orEmpty()) +
                            "|causeChain=" + safe(causeChain) +
                            "|revisionBefore=" + (result.revisionBefore?.toString() ?: "unknown") +
                            "|revisionAfter=" + (result.revisionAfter?.toString() ?: "unknown")
                    "cache-revision-unstable" ->
                        "cache-revision-unstable|path=" + snapshotFile.absolutePath +
                            "|attempts=" + result.attempts +
                            "|revisionBefore=" + (result.revisionBefore?.toString() ?: "unknown") +
                            "|revisionAfter=" + (result.revisionAfter?.toString() ?: "unknown") +
                            "|reason=cache-mutated-during-every-bounded-publish-attempt"
                    "owner-changed-during-publish" ->
                        "owner-changed-during-publish|revisionBefore=" +
                            (result.revisionBefore?.toString() ?: "unknown") +
                            "|revisionAfter=" + (result.revisionAfter?.toString() ?: "unknown") +
                            "|ownerConfirmation=see-SNAPSHOT_OWNER_CONFIRM_REJECTED" +
                            (ownerChangeDiagnostic.takeIf { it.isNotBlank() }?.let { "|" + it } ?: "")
                    else ->
                        result.reason + "|revisionBefore=" +
                            (result.revisionBefore?.toString() ?: "unknown") +
                            "|revisionAfter=" + (result.revisionAfter?.toString() ?: "unknown") +
                            "|path=" + snapshotFile.absolutePath
                }
                writeAcceptanceSnapshotProgress(
                    activity, "navigation", requestId, "write-failed",
                    detail + "|attempts=" + result.attempts +
                        "|owner=" + activity.javaClass.simpleName +
                        "|instance=" + identity + "|pid=" + pid +
                        "|process=" + processName
                )
                if (failure != null) {
                    android.util.Log.e(
                        "NQV-NavigationState",
                        "SNAPSHOT_CACHE_PUBLICATION_FAILED|requestId=" + requestId +
                            "|reason=" + result.reason + "|path=" + snapshotFile.absolutePath +
                            "|attempts=" + result.attempts +
                            "|revisionBefore=" + (result.revisionBefore?.toString() ?: "unknown") +
                            "|revisionAfter=" + (result.revisionAfter?.toString() ?: "unknown"),
                        failure
                    )
                } else {
                    android.util.Log.w(
                        "NQV-NavigationState",
                        "SNAPSHOT_CACHE_PUBLICATION_FAILED|requestId=" + requestId +
                            "|reason=" + result.reason + "|path=" + snapshotFile.absolutePath +
                            "|attempts=" + result.attempts +
                            "|revisionBefore=" + (result.revisionBefore?.toString() ?: "unknown") +
                            "|revisionAfter=" + (result.revisionAfter?.toString() ?: "unknown") +
                            "|owner=" + activity.javaClass.simpleName +
                            "|instance=" + identity + "|pid=" + pid
                    )
                }
                return ownerDetail(result.reason) +
                    "|path=cache/" + snapshotFile.name + "|" + detail +
                    "|owner=" + activity.javaClass.simpleName +
                    "|instance=" + identity + "|pid=" + pid + "|process=" + processName
            }

            android.util.Log.i(
                "NQV-NavigationState",
                "SNAPSHOT_CACHE_PUBLISHED|requestId=" + requestId +
                    "|path=" + snapshotFile.absolutePath +
                    "|bytes=" + snapshotFile.length() +
                    "|cacheAgeMs=" + cacheAgeForPublication +
                    "|revision=" + (result.revisionAfter ?: result.snapshot?.revision ?: -1L) +
                    "|attempts=" + result.attempts +
                    "|ownerStateRebased=" + cacheOwnerRebased +
                    "|sourceUiRevision=" + cacheUiRevisionBefore +
                    "|sourceOwnerSequence=" + cacheOwnerSequenceBefore +
                    "|url=" + publishedUrl + "|title=" + publishedTitle +
                    "|pid=" + pid + "|activity=" + activity.javaClass.simpleName +
                    "|instance=" + identity + "|thread=" + Thread.currentThread().name
            )
            return ownerDetail("published") + "|path=cache/" + snapshotFile.name +
                "|cacheAgeMs=" + cacheAgeForPublication +
                "|revision=" + (result.revisionAfter ?: result.snapshot?.revision ?: -1L) +
                "|attempts=" + result.attempts
        }
        /**
         * Ask the currently resumed browser Activity to report its live navigation
         * state. This is a Debug-only command channel: the acceptance runner never
         * reconstructs active-tab identity from old PAGE_STARTED/logcat entries.
         */
        @JvmStatic
        fun requestNavigationAcceptanceSnapshot(context: Context, requestId: String): String {
            val processName = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                android.app.Application.getProcessName()
            } else context.packageName
            val pid = android.os.Process.myPid()
            if ((context.applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) == 0) {
                return "release-build|process=$processName|pid=$pid"
            }
            if (requestId.isBlank() || requestId.length > 80 ||
                requestId.any { !it.isLetterOrDigit() && it != '-' && it != '_' }
            ) {
                return "invalid-request-id|process=$processName|pid=$pid"
            }
            val activity = navigationAcceptanceActivity?.get()
                ?: return "activity-reference-missing|process=$processName|pid=$pid"
            val identity = System.identityHashCode(activity)
            // Receiver reads one immutable owner record, not independent Activity flags.
            val ownerFailures = acceptanceCurrentOwnerFailures(activity, processName, pid)
            if (ownerFailures.isNotEmpty()) {
                android.util.Log.w(
                    "NQV-NavigationState",
                    "SNAPSHOT_REQUEST_OWNER_REJECTED|requestId=$requestId|failures=" +
                        ownerFailures.joinToString(",") +
                        "|ownerState=" + navigationAcceptanceOwnerState
                )
                return "activity-not-resumed|activity=${activity.javaClass.simpleName}|instance=$identity|pid=$pid|failures=" +
                    ownerFailures.joinToString(",")
            }

            fun ownerDetail(status: String) =
                "$status|activity=${activity.javaClass.simpleName}|instance=$identity|pid=$pid|process=$processName"

            fun navigationCacheDiagnostic(): String =
                synchronized(navigationAcceptanceSnapshotCacheLock) {
                    val cachedText = navigationAcceptanceSnapshotCache
                        ?: return@synchronized "cache=missing|revision=$navigationAcceptanceSnapshotCacheRevision"
                    val snapshot = runCatching { JSONObject(cachedText) }.getOrNull()
                        ?: return@synchronized "cache=invalid-json|revision=$navigationAcceptanceSnapshotCacheRevision"
                    fun clean(value: String): String =
                        value.replace('|', '/').replace('\n', ' ').replace('\r', ' ').take(180)
                    val capturedAt = snapshot.optLong("snapshotCapturedAtElapsedRealtimeMs", 0L)
                    val age = android.os.SystemClock.elapsedRealtime() - capturedAt
                    "cacheAgeMs=" + age +
                        "|revision=" + navigationAcceptanceSnapshotCacheRevision +
                        "|payloadRevision=" + snapshot.optLong("snapshotCacheRevision", -1L) +
                        "|capturedAt=" + capturedAt +
                        "|ready=" + snapshot.optBoolean("ready", false) +
                        "|activityInstanceId=" + snapshot.optInt("activityInstanceId", 0) +
                        "|processId=" + snapshot.optInt("processId", 0) +
                        "|processName=" + clean(snapshot.optString("processName")) +
                        "|processInstanceId=" + clean(snapshot.optString("processInstanceId")) +
                        "|activityResumed=" + snapshot.optBoolean("activityResumed", false) +
                        "|activityForeground=" + snapshot.optBoolean("activityForeground", false) +
                        "|windowFocus=" + snapshot.optBoolean("windowHasFocus", false) +
                        "|webViewFocus=" + snapshot.optBoolean("webViewHasFocus", false) +
                        "|webViewWindowFocus=" + snapshot.optBoolean("webViewHasWindowFocus", false) +
                        "|url=" + clean(snapshot.optString("webViewUrl")) +
                        "|title=" + clean(snapshot.optString("webViewTitle"))
                }

            android.util.Log.i(
                "NQV-NavigationState",
                "SNAPSHOT_CACHE_REQUEST_DIAGNOSTIC|requestId=" + requestId +
                    "|" + navigationCacheDiagnostic()
            )

            fun cachedNavigationCandidateHasCurrentFocus(): Boolean =
                synchronized(navigationAcceptanceSnapshotCacheLock) {
                    val cachedText = navigationAcceptanceSnapshotCache ?: return@synchronized false
                    val snapshot = runCatching { JSONObject(cachedText) }.getOrNull()
                        ?: return@synchronized false
                    val capturedAt = snapshot.optLong("snapshotCapturedAtElapsedRealtimeMs", 0L)
                    val age = android.os.SystemClock.elapsedRealtime() - capturedAt
                    val currentOwnerState = navigationAcceptanceOwnerState
                    capturedAt > 0L &&
                        age in 0L..NAVIGATION_SNAPSHOT_CACHE_MAX_AGE_MS &&
                        snapshot.optLong("snapshotCacheRevision", -1L) == navigationAcceptanceSnapshotCacheRevision &&
                        snapshot.optInt("activityInstanceId", 0) == identity &&
                        snapshot.optInt("processId", 0) == pid &&
                        snapshot.optString("processName") == processName &&
                        snapshot.optString("processInstanceId") == NQVBApplication.processInstanceId &&
                        snapshot.optBoolean("ready", false) &&
                        snapshot.optBoolean("activityResumed", false) &&
                        snapshot.optBoolean("activityForeground", false) &&
                        snapshot.optBoolean("windowHasFocus", false) &&
                        acceptanceSnapshotFocusOwnerFailures(snapshot).isEmpty() &&
                        acceptanceSnapshotOwnerFailures(snapshot, activity, currentOwnerState).isEmpty() &&
                        acceptanceSnapshotFocusOwnerChanged(snapshot, currentOwnerState).isEmpty() &&
                        snapshot.has("webViewUrl") && snapshot.has("webViewTitle")
                }

            val cachedResult = publishCachedNavigationSnapshot(
                activity, requestId, identity, pid, processName, ::ownerDetail
            )
            if (cachedResult != null) return cachedResult

            // Activity RESUMED may precede the first focused WebView frame. Retry only
            // the immutable cache on this process-local receiver thread before falling
            // back to a live View read queued on the Main Looper.
            val resumedForMillis = (
                android.os.SystemClock.elapsedRealtime() -
                    navigationAcceptanceActivityResumedAtElapsedRealtimeMs
                ).coerceAtLeast(0L)
            val shouldWarmAfterResume = NavigationSnapshotRecoveryPolicy.shouldWaitForResumeCache(
                resumedForMillis
            )
            if (Looper.myLooper() !== Looper.getMainLooper() && shouldWarmAfterResume) {
                val warmupStartedAt = android.os.SystemClock.elapsedRealtime()
                val warmupDeadline = warmupStartedAt + ACCEPTANCE_CACHE_WARMUP_WAIT_MS
                var warmupAttempts = 0
                while (android.os.SystemClock.elapsedRealtime() < warmupDeadline) {
                    // Off-main receiver threads may consult only the published volatile lifecycle flags.
                    // Finishing/destroyed state is checked by executeSnapshot on the UI looper.
                    if (acceptanceCurrentOwnerFailures(activity, processName, pid).isNotEmpty()) break
                    if (cachedNavigationCandidateHasCurrentFocus()) {
                        val warmed = publishCachedNavigationSnapshot(
                            activity, requestId, identity, pid, processName, ::ownerDetail
                        )
                        if (warmed != null) {
                            android.util.Log.i(
                                "NQV-NavigationState",
                                "SNAPSHOT_CACHE_COLD_START_WARMUP_PUBLISHED|requestId=" + requestId +
                                    "|attempts=" + warmupAttempts +
                                    "|waitMs=" + (android.os.SystemClock.elapsedRealtime() - warmupStartedAt) +
                                    "|pid=" + pid + "|instance=" + identity
                            )
                            return warmed
                        }
                    }
                    warmupAttempts += 1
                    try {
                        Thread.sleep(35L)
                    } catch (interrupted: InterruptedException) {
                        Thread.currentThread().interrupt()
                        break
                    }
                }
                android.util.Log.w(
                    "NQV-NavigationState",
                    "SNAPSHOT_CACHE_COLD_START_WARMUP_EXHAUSTED|requestId=" + requestId +
                        "|attempts=" + warmupAttempts +
                        "|waitMs=" + (android.os.SystemClock.elapsedRealtime() - warmupStartedAt) +
                        "|cacheReady=" + cachedNavigationCandidateHasCurrentFocus() +
                        "|cacheDiagnostic=" + navigationCacheDiagnostic() +
                        "|fallback=priority-post-main-looper"
                )
            }
            if (Looper.myLooper() !== Looper.getMainLooper() && !shouldWarmAfterResume) {
                android.util.Log.i(
                    "NQV-NavigationState",
                    "SNAPSHOT_CACHE_WARMUP_SKIPPED|requestId=" + requestId +
                        "|reason=activity-already-resumed|resumedForMs=" + resumedForMillis +
                        "|cacheDiagnostic=" + navigationCacheDiagnostic()
                )
            }

            fun executeSnapshot(): String {
                if (activity.isFinishing || activity.isDestroyed ||
                    navigationAcceptanceActivity?.get() !== activity
                ) {
                    writeAcceptanceSnapshotProgress(
                        activity, "navigation", requestId, "activity-instance-changed",
                        "Activity reference changed before snapshot generation"
                    )
                    return ownerDetail("activity-instance-changed")
                }
                val startedAt = android.os.SystemClock.elapsedRealtime()
                val written = runCatching {
                    activity.scheduleNavigationAcceptanceSnapshotCacheRefreshAfterFocus(
                        "on-demand-navigation-snapshot",
                        activity.activityResumeGeneration,
                        advanceUiStateRevision = false,
                        publishPendingReadiness = false
                    )
                    activity.emitNavigationAcceptanceSnapshot(requestId)
                }.getOrElse { error ->
                    android.util.Log.e(
                        "NQV-NavigationState",
                        "SNAPSHOT_GENERATION_FAILED|requestId=$requestId|instance=$identity|pid=$pid",
                        error
                    )
                    false
                }
                val elapsed = android.os.SystemClock.elapsedRealtime() - startedAt
                val state = if (written) "published" else "write-failed"
                writeAcceptanceSnapshotProgress(
                    activity, "navigation", requestId, state,
                    "snapshot=nqv-navigation-$requestId.json; elapsedMs=$elapsed",
                    callbackEvent = "finished"
                )
                android.util.Log.i(
                    "NQV-NavigationState",
                    "SNAPSHOT_DISPATCH_EXECUTED|requestId=$requestId|state=$state|written=$written|" +
                        "elapsedMs=$elapsed|activity=${activity.javaClass.simpleName}|" +
                        "instance=$identity|pid=$pid|process=$processName"
                )
                return ownerDetail(state) + "|path=cache/nqv-navigation-$requestId.json|elapsedMs=$elapsed"
            }

            return dispatchAcceptanceSnapshotToMain(
                activity, "navigation", requestId, identity, pid, processName, ::ownerDetail,
                diagnosticDetail = navigationCacheDiagnostic()
            ) {
                executeSnapshot()
            }
        }

        /**
         * Deterministic Debug-only input transport for the emulator acceptance suite.
         * The runner first taps/focuses the genuine visible input. This bridge then
         * writes and reads back the exact UTF-8 value without shell keyboard loss.
         */
        @JvmStatic
        fun requestAcceptanceInput(
            context: Context,
            requestId: String,
            target: String,
            expectedTabId: String,
            value: String
        ): Boolean {
            if ((context.applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) == 0 ||
                requestId.isBlank() || requestId.length > 80 ||
                target !in setOf("home", "omnibox") ||
                expectedTabId.isBlank() || expectedTabId.length > 80 ||
                value.isBlank() || value.length > 2048 ||
                value.contains('\n') || value.contains('\r')
            ) return false
            val activity = navigationAcceptanceActivity?.get() ?: return false
            activity.uiHandler.post {
                if (!activity.isFinishing && !activity.isDestroyed) {
                    activity.applyAcceptanceInput(requestId, target, expectedTabId, value)
                } else {
                    android.util.Log.w(
                        "NQV-AcceptanceInput",
                        "INPUT_REJECTED|id=$requestId|reason=activity-not-resumed"
                    )
                }
            }
            return true
        }
        @JvmStatic
        fun requestAcceptanceUiTreeSnapshot(context: Context, requestId: String): String {
            val processName = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                android.app.Application.getProcessName()
            } else context.packageName
            val pid = android.os.Process.myPid()
            if ((context.applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) == 0) {
                return "release-build|process=$processName|pid=$pid"
            }
            if (requestId.isBlank() || requestId.length > 80 ||
                requestId.any { !it.isLetterOrDigit() && it != '-' && it != '_' }
            ) return "invalid-request-id|process=$processName|pid=$pid"
            val activity = navigationAcceptanceActivity?.get()
                ?: return "activity-reference-missing|process=$processName|pid=$pid"
            val identity = System.identityHashCode(activity)
            val ownerFailures = acceptanceCurrentOwnerFailures(activity, processName, pid)
            if (ownerFailures.isNotEmpty()) {
                android.util.Log.w(
                    "NQV-ViewSnapshot",
                    "UI_TREE_REQUEST_OWNER_REJECTED|requestId=$requestId|failures=" +
                        ownerFailures.joinToString(",") +
                        "|ownerState=" + navigationAcceptanceOwnerState
                )
                return "activity-not-resumed|activity=${activity.javaClass.simpleName}|instance=$identity|pid=$pid|failures=" +
                    ownerFailures.joinToString(",")
            }

            fun ownerDetail(status: String) =
                "$status|activity=${activity.javaClass.simpleName}|instance=$identity|pid=$pid|process=$processName"

            fun executeSnapshot(): String {
                if (activity.isFinishing || activity.isDestroyed ||
                    navigationAcceptanceActivity?.get() !== activity
                ) {
                    writeAcceptanceSnapshotProgress(
                        activity, "ui-tree", requestId, "activity-instance-changed",
                        "Activity reference changed before UI-tree generation"
                    )
                    return ownerDetail("activity-instance-changed")
                }
                val startedAt = android.os.SystemClock.elapsedRealtime()
                val written = runCatching {
                    activity.emitAcceptanceUiTreeSnapshot(requestId)
                    val treeFile = java.io.File(activity.cacheDir, "nqv-ui-tree-$requestId.json")
                    val metadataFile = java.io.File(activity.cacheDir, "nqv-ui-tree-meta-$requestId.json")
                    val metadata = runCatching {
                        if (metadataFile.isFile) JSONObject(metadataFile.readText(Charsets.UTF_8)) else null
                    }.getOrNull()
                    treeFile.isFile && treeFile.length() > 0L &&
                        metadata?.optString("requestId") == requestId &&
                        metadata.optString("kind") == "ui-tree" &&
                        metadata.optString("treeFileName") == treeFile.name &&
                        metadata.optString("activity") == activity.javaClass.simpleName &&
                        metadata.optInt("activityInstanceId") == identity &&
                        metadata.optInt("processId") == pid &&
                        metadata.optString("processInstanceId") == NQVBApplication.processInstanceId
                }.getOrElse { error ->
                    android.util.Log.e(
                        "NQV-ViewSnapshot",
                        "UI_TREE_GENERATION_FAILED|id=$requestId|instance=$identity|pid=$pid",
                        error
                    )
                    false
                }
                val elapsed = android.os.SystemClock.elapsedRealtime() - startedAt
                val state = if (written) "published" else "write-failed"
                writeAcceptanceSnapshotProgress(
                    activity, "ui-tree", requestId, state,
                    "tree=nqv-ui-tree-$requestId.json; metadata=nqv-ui-tree-meta-$requestId.json; elapsedMs=$elapsed",
                    callbackEvent = "finished"
                )
                android.util.Log.i(
                    "NQV-ViewSnapshot",
                    "UI_TREE_DISPATCH_EXECUTED|id=$requestId|state=$state|written=$written|" +
                        "elapsedMs=$elapsed|activity=${activity.javaClass.simpleName}|" +
                        "instance=$identity|pid=$pid|process=$processName"
                )
                return ownerDetail(state) + "|path=cache/nqv-ui-tree-$requestId.json|" +
                    "metadata=cache/nqv-ui-tree-meta-$requestId.json|elapsedMs=$elapsed"
            }

            return dispatchAcceptanceSnapshotToMain(
                activity, "ui-tree", requestId, identity, pid, processName, ::ownerDetail
            ) {
                executeSnapshot()
            }
        }


        @JvmStatic
        fun persistAcceptanceActivityLifecycle(activity: MainActivity, state: String) {
            if ((activity.applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) == 0) return
            val processName = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                android.app.Application.getProcessName()
            } else activity.packageName
            val now = android.os.SystemClock.elapsedRealtime()
            val applicationStartedAt = NQVBApplication.applicationOnCreateElapsedRealtimeMs
            val privateProcess = processName.endsWith(":private")
            val fileName = if (privateProcess) {
                "nqv-acceptance-activity-private.json"
            } else {
                "nqv-acceptance-activity-main.json"
            }
            val payload = JSONObject()
                .put("state", state)
                .put("activity", activity.javaClass.simpleName)
                .put("activityInstanceId", System.identityHashCode(activity))
                .put("activityResumed", navigationAcceptanceActivityResumed)
                .put("activityForeground", !activity.activityInBackground && !activity.isFinishing && !activity.isDestroyed)
                .put("processName", processName)
                .put("pid", android.os.Process.myPid())
                .put("processInstanceId", NQVBApplication.processInstanceId)
                .put("applicationOnCreateElapsedRealtimeMs", applicationStartedAt)
                .put("activityLifecycleElapsedRealtimeMs", now)
                .put("applicationToActivityStateMs", (now - applicationStartedAt).coerceAtLeast(0L))
            val file = java.io.File(activity.cacheDir, fileName)
            val writeSequence = navigationAcceptanceEvidenceSequence.incrementAndGet()
            payload.put("writeSequence", writeSequence)
                .put("writeEnqueuedAtElapsedRealtimeMs", now)
            val payloadBytes = payload.toString().toByteArray(Charsets.UTF_8)
            val enqueued = runCatching {
                navigationAcceptanceDiagnosticsExecutor.execute {
                    val writeStartedAt = android.os.SystemClock.elapsedRealtime()
                    val written = runCatching {
                        val existing = if (file.isFile) {
                            runCatching { JSONObject(file.readText(Charsets.UTF_8)) }.getOrNull()
                        } else null
                        val currentOwnerInstanceId = navigationAcceptanceActivity?.get()
                            ?.let { System.identityHashCode(it) }
                        val mayWrite = AcceptanceActivityLifecycleWriteContract.mayPublish(
                            candidateSequence = writeSequence,
                            existingSequence = existing?.optLong("writeSequence", 0L) ?: 0L,
                            candidateProcessInstanceId = NQVBApplication.processInstanceId,
                            existingProcessInstanceId = existing?.optString("processInstanceId").orEmpty(),
                            candidatePid = android.os.Process.myPid(),
                            existingPid = existing?.optInt("pid", 0) ?: 0,
                            candidateActivityInstanceId = System.identityHashCode(activity),
                            currentActivityInstanceId = currentOwnerInstanceId
                        )
                        if (!mayWrite) {
                            android.util.Log.w(
                                "NQV-Acceptance",
                                "ACCEPTANCE_ACTIVITY_LIFECYCLE_OLDER_WRITE_SKIPPED|state=" + state +
                                    "|sequence=" + writeSequence +
                                    "|existingSequence=" + (existing?.optLong("writeSequence", 0L) ?: 0L) +
                                    "|currentActivityInstance=" + (currentOwnerInstanceId ?: 0)
                            )
                            return@runCatching false
                        }
                        val atomic = android.util.AtomicFile(file)
                        val output = atomic.startWrite()
                        try {
                            output.write(payloadBytes)
                            atomic.finishWrite(output)
                        } catch (error: Throwable) {
                            atomic.failWrite(output)
                            throw error
                        }
                        file.isFile && file.length() > 0L
                    }.getOrElse { error ->
                        android.util.Log.e(
                            "NQV-Acceptance",
                            "ACCEPTANCE_ACTIVITY_LIFECYCLE_WRITE_FAILED|state=" + state +
                                "|sequence=" + writeSequence,
                            error
                        )
                        false
                    }
                    android.util.Log.i(
                        "NQV-Acceptance",
                        "ACCEPTANCE_ACTIVITY_LIFECYCLE_WRITE_COMPLETE|state=" + state +
                            "|sequence=" + writeSequence +
                            "|written=" + written +
                            "|queueDelayMs=" + (writeStartedAt - now).coerceAtLeast(0L) +
                            "|writeElapsedMs=" + (android.os.SystemClock.elapsedRealtime() - writeStartedAt).coerceAtLeast(0L) +
                            "|path=" + file.name
                    )
                }
                true
            }.getOrElse { error ->
                android.util.Log.e(
                    "NQV-Acceptance",
                    "ACCEPTANCE_ACTIVITY_LIFECYCLE_ENQUEUE_FAILED|state=" + state +
                        "|sequence=" + writeSequence,
                    error
                )
                false
            }
            android.util.Log.i(
                "NQV-Acceptance",
                "ACCEPTANCE_ACTIVITY_LIFECYCLE_WRITE_ENQUEUED|state=" + state +
                    "|sequence=" + writeSequence +
                    "|enqueued=" + enqueued +
                    "|activity=" + activity.javaClass.simpleName +
                    "|instance=" + System.identityHashCode(activity) +
                    "|pid=" + android.os.Process.myPid() +
                    "|processInstance=" + NQVBApplication.processInstanceId
            )
            android.util.Log.i(
                "NQV-Acceptance",
                "ACCEPTANCE_ACTIVITY_STATE|state=$state|activity=${activity.javaClass.simpleName}|" +
                    "instance=${System.identityHashCode(activity)}|pid=${android.os.Process.myPid()}|" +
                    "processInstance=${NQVBApplication.processInstanceId}|applicationToStateMs=${(now - applicationStartedAt).coerceAtLeast(0L)}"
            )
        }

    }
    private val privateMode: Boolean get() = this is PrivateActivity
    private val prefs by lazy { getSharedPreferences("nqv_browser", Context.MODE_PRIVATE) }
    private data class VideoSurfaceBounds(
        val left: Float,
        val top: Float,
        val right: Float,
        val bottom: Float
    )

    private val tabs = mutableListOf<BrowserTab>()
    private var activeTab: BrowserTab? = null
    private val videoSurfaceBoundsByTab = java.util.WeakHashMap<BrowserTab, VideoSurfaceBounds>()
    private val videoToolbarBoundsByTab = java.util.WeakHashMap<BrowserTab, VideoSurfaceBounds>()
    private var videoSurfaceTapDownTab: BrowserTab? = null
    private var videoSurfaceTapDownInside = false
    private var videoToolbarTapDownInside = false
    private val acceptanceModalDialogs = LinkedHashMap<android.app.Dialog, String>()
    private data class DialogAccessibilitySnapshot(
        val webView: WebView,
        val previousImportance: Int
    )
    private val dialogAccessibilitySnapshots =
        java.util.WeakHashMap<android.app.Dialog, DialogAccessibilitySnapshot>()
    private val counterUpdatePending = AtomicBoolean(false)
    private val uiHandler = Handler(Looper.getMainLooper())
    private var navigationAcceptanceCacheRefreshRunnable: Runnable? = null
    private var navigationAcceptanceFocusRefreshRunnable: Runnable? = null
    private var navigationAcceptanceFocusRefreshIdentity: NavigationSnapshotRefreshCoalescingContract.Identity? = null
    private var navigationAcceptanceFreshnessHeartbeatRunnable: Runnable? = null
    private var privateNavigationSnapshotFocusRecoveryRunnable: Runnable? = null
    private var privateNavigationSnapshotFocusRecoverySequence = 0L
    private var normalNavigationSnapshotFocusRecoverySequence = 0L
    private var navigationAcceptanceCacheRefreshAttempts = 0
    private var activityResumeGeneration = 0L
    private val mediaHandler = Handler(Looper.getMainLooper())
    private var mediaMonitor: Runnable? = null
    @Volatile private var mediaServiceActive = false
    private var mediaNoPlaybackChecks = 0
    private val mediaRecoveryGate = MediaRecoveryAttemptGate(maxAttempts = 2)
    @Volatile private var mediaPlaybackTab: BrowserTab? = null
    @Volatile private var activityInBackground = false
    private var isWebFullscreen = false
    private var fullscreenCustomView: View? = null
    private var fullscreenCustomViewCallback: WebChromeClient.CustomViewCallback? = null
    private var fullscreenHost: FrameLayout? = null
    private var fullscreenContainer: FrameLayout? = null
    private var miniPlayer: FrameLayout? = null
    private var miniPlayerIsPlaying = true
    private var miniPlayerTab: BrowserTab? = null
    private var miniPlayerReservedHeight = 0
    private var pipPendingTabId: String? = null
    private var pageTranslationEngine: PageTranslationEngine? = null
    private var omniboxSuggestionsPopup: PopupWindow? = null
    private var homeSuggestionsPopup: PopupWindow? = null
    private var homeSuggestionGeneration = 0
    private var suggestionRunnable: Runnable? = null
    private var suggestionGeneration = 0
    private var videoToolbarGuideDialogShowing = false
    // Keep the floating dock above gesture/navigation controls while the WebView stays edge-to-edge.
    private var systemBottomInsetPx: Int = 0

    private lateinit var root: FrameLayout
    private lateinit var toolbarRoot: LinearLayout
    private lateinit var addressCard: LinearLayout
    private lateinit var webContainer: FrameLayout
    private lateinit var dockPageHost: FrameLayout
    private var dockPageTitle: String? = null
    private data class DockPageEntry(
        val surface: View,
        val title: String,
        val label: CharSequence?,
        val focusedDescendant: View?
    )
    private val dockPageStack = mutableListOf<DockPageEntry>()
    private lateinit var addressInput: EditText
    private lateinit var blockStatus: TextView
    private lateinit var tabsStatus: TextView
    private lateinit var tabsButton: View
    private lateinit var progressBar: ProgressBar
    private lateinit var protectionPill: LinearLayout
    private lateinit var protectionText: TextView
    private lateinit var protectionCount: TextView
    private lateinit var themeToggle: TextView
    private lateinit var themeToggleHitTarget: FrameLayout
    private lateinit var backButton: View
    private lateinit var forwardButton: View
    private lateinit var addressShield: View
    private lateinit var reloadButton: View
    private lateinit var menuButton: View
    private var dockGlassLens: com.example.liquidglass.LiquidGlassView? = null

    private val accent = Color.rgb(8, 135, 81)
    private var textPrimary = Color.rgb(32, 33, 36)
    private var textSecondary = Color.rgb(95, 99, 104)
    private val baseDark = Color.rgb(248, 249, 250)
    private var dividerColor = Color.rgb(218, 220, 224)
    private val browserVersion = "2.0.3"
    private val debugAcceptanceDownloadUrl =
        "https://raw.githubusercontent.com/nongquangvinh22/nqv-browser-android/d113ef27993a0a8828c2da968495279c6d665c54/test-fixtures/download-test.txt"
    private var browserChromeVisible = true
    private var suppressChromeScrollCallbacks = false
    private val compactToolbarBottomReservation get() = dp(64)
    private val dynamicIslandWidthDp: Int
        get() = DynamicIslandLayoutPolicy.normalizeWidth(
            prefs.getInt("dynamic_island_width_dp", DynamicIslandLayoutPolicy.DEFAULT_WIDTH_DP)
        )
    private val dynamicIslandHeightDp: Int
        get() = DynamicIslandLayoutPolicy.normalizeHeight(
            prefs.getInt("dynamic_island_height_dp", DynamicIslandLayoutPolicy.DEFAULT_HEIGHT_DP)
        )
    private val protectionPillTopReservation: Int
        get() {
            val cutout = currentCenteredCameraCutout() ?: return dp(38)
            val safeTop = maxOf(currentDisplayCutoutSafeTopPx(), cutout.bottom)
            val islandHeight = dp(dynamicIslandHeightDp)
            val islandTop = maxOf(0, (safeTop - islandHeight) / 2)
            return maxOf(safeTop, islandTop + islandHeight) + dp(6)
        }
    private var darkGlassEnabled = false
    private var readerModeEnabled = false
    private var pageTapDownX = Float.NaN
    private var pageTapDownY = Float.NaN
    private var pageTapDownInsideWeb = false
    private var lastOmniboxSubmitText = ""
    private var lastOmniboxSubmitAtMs = 0L

    private fun emptyBlockedResponse() = WebResourceResponse(
        "text/plain", "UTF-8", 204, "No Content",
        emptyMap(), ByteArrayInputStream(ByteArray(0))
    )

    private fun isPointInsideVideoSurface(tab: BrowserTab, rawX: Float, rawY: Float): Boolean {
        val bounds = videoSurfaceBoundsByTab[tab] ?: return false
        val web = tab.webView
        if (web.visibility != View.VISIBLE || !web.isShown || web.width <= 0 || web.height <= 0) {
            return false
        }
        val location = IntArray(2)
        web.getLocationOnScreen(location)
        val x = (rawX - location[0]) / web.width.toFloat()
        val y = (rawY - location[1]) / web.height.toFloat()
        return x >= bounds.left && x <= bounds.right &&
            y >= bounds.top && y <= bounds.bottom
    }

    private fun isPointInsideVideoToolbar(tab: BrowserTab, rawX: Float, rawY: Float): Boolean {
        val bounds = videoToolbarBoundsByTab[tab] ?: return false
        val web = tab.webView
        if (web.visibility != View.VISIBLE || !web.isShown || web.width <= 0 || web.height <= 0) {
            return false
        }
        val location = IntArray(2)
        web.getLocationOnScreen(location)
        val x = (rawX - location[0]) / web.width.toFloat()
        val y = (rawY - location[1]) / web.height.toFloat()
        return x >= bounds.left && x <= bounds.right &&
            y >= bounds.top && y <= bounds.bottom
    }

    override fun dispatchTouchEvent(event: MotionEvent): Boolean {
        var nativeVideoRevealTab: BrowserTab? = null
        if (::webContainer.isInitialized) {
            when (event.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    pageTapDownX = event.rawX
                    pageTapDownY = event.rawY
                    pageTapDownInsideWeb = if (::webContainer.isInitialized) {
                        val location = IntArray(2)
                        webContainer.getLocationOnScreen(location)
                        event.rawX >= location[0] &&
                            event.rawX < location[0] + webContainer.width &&
                            event.rawY >= location[1] &&
                            event.rawY < location[1] + webContainer.height
                    } else false
                    videoSurfaceTapDownTab = activeTab
                    videoSurfaceTapDownInside = activeTab?.let {
                        isPointInsideVideoSurface(it, event.rawX, event.rawY)
                    } == true
                    videoToolbarTapDownInside = activeTab?.let {
                        isPointInsideVideoToolbar(it, event.rawX, event.rawY)
                    } == true
                }
                MotionEvent.ACTION_UP -> {
                    val dx = if (pageTapDownX.isNaN()) Float.MAX_VALUE
                        else kotlin.math.abs(event.rawX - pageTapDownX)
                    val dy = if (pageTapDownY.isNaN()) Float.MAX_VALUE
                        else kotlin.math.abs(event.rawY - pageTapDownY)
                    val candidate = videoSurfaceTapDownTab
                    val toolbarHitRegion = candidate != null && candidate === activeTab &&
                        videoToolbarTapDownInside && dx <= dp(12) && dy <= dp(12) &&
                        isPointInsideVideoToolbar(candidate, event.rawX, event.rawY)
                    if (toolbarHitRegion) {
                        android.util.Log.i(
                            "NQV-WebConsole",
                            "NQV_VIDEO_NATIVE_REVEAL_SUPPRESSED|reason=toolbar-hit-region|tabId=${candidate!!.id.take(8)}"
                        )
                    }
                    if (pageTapDownInsideWeb && !toolbarHitRegion &&
                        videoSurfaceTapDownInside && candidate != null &&
                        candidate === activeTab && dx <= dp(12) && dy <= dp(12) &&
                        isPointInsideVideoSurface(candidate, event.rawX, event.rawY)
                    ) {
                        nativeVideoRevealTab = candidate
                    }
                    if (!browserChromeVisible &&
                        fullscreenCustomView == null &&
                        miniPlayer == null &&
                        dx <= dp(12) && dy <= dp(12)
                    ) {
                        val location = IntArray(2)
                        webContainer.getLocationOnScreen(location)
                        val x = event.rawX.toInt()
                        val y = event.rawY.toInt()
                        val insideWebPage = pageTapDownInsideWeb &&
                            x >= location[0] &&
                            x < location[0] + webContainer.width &&
                            y >= location[1] &&
                            y < location[1] + webContainer.height
                        android.util.Log.d(
                            "NQV-BrowserChrome",
                            "TOUCH_UP_OBSERVED source=activity-window x=$x y=$y " +
                                "insideWeb=$insideWebPage web=${location[0]},${location[1]}," +
                                "${location[0] + webContainer.width},${location[1] + webContainer.height}"
                        )
                        val topEdgeReveal = insideWebPage && y <= location[1] + dp(64)
                        if (topEdgeReveal) {
                            android.util.Log.d(
                                "NQV-BrowserChrome",
                                "TOUCH_REVEAL source=top-edge x=$x y=$y"
                            )
                            setBrowserFullscreen(false)
                        }
                    }
                    pageTapDownX = Float.NaN
                    pageTapDownY = Float.NaN
                    pageTapDownInsideWeb = false
                    videoSurfaceTapDownTab = null
                    videoSurfaceTapDownInside = false
                    videoToolbarTapDownInside = false
                }
                MotionEvent.ACTION_CANCEL -> {
                    pageTapDownX = Float.NaN
                    pageTapDownY = Float.NaN
                    pageTapDownInsideWeb = false
                    videoSurfaceTapDownTab = null
                    videoSurfaceTapDownInside = false
                    videoToolbarTapDownInside = false
                }
            }
        }
        // Let Chromium receive the original tap. The native fallback is posted only
        // after dispatch so HTML controls and page scripts retain normal interaction.
        val handled = super.dispatchTouchEvent(event)
        nativeVideoRevealTab?.let { owner ->
            owner.webView.post {
                if (owner === activeTab && owner in tabs && !isFinishing && !isDestroyed) {
                    android.util.Log.i(
                        "NQV-VideoTools",
                        "NATIVE_SURFACE_TAP_DISPATCHED|tabId=${owner.id.take(8)}"
                    )
                    owner.webView.evaluateJavascript(
                        "(function(){var c=window.__nqvVideoToolsController;" +
                            "if(c&&typeof c.show==='function'){c.show('native-video-surface-touch',true);return 'shown';}" +
                            "return 'controller-missing';})()"
                    ) { result ->
                        android.util.Log.i(
                            "NQV-VideoTools",
                            "NATIVE_SURFACE_TAP_RESULT result=$result"
                        )
                    }
                }
            }
        }
        return handled
    }

    private fun requireMainLooper(operation: String) {
        check(Looper.myLooper() === Looper.getMainLooper()) {
            "$operation must access Android UI/WebView/CookieManager APIs on the main Looper"
        }
    }

    private fun <T> measureMainThreadPhase(phase: String, block: () -> T): T {
        val startedAt = android.os.SystemClock.elapsedRealtime()
        return try {
            block()
        } finally {
            if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
                val elapsed = (android.os.SystemClock.elapsedRealtime() - startedAt).coerceAtLeast(0L)
                android.util.Log.i("NQV-StartupTiming", "MAIN_PHASE|phase=" + phase + "|elapsedMs=" + elapsed +
                    "|thread=" + Thread.currentThread().name + "|pid=" + android.os.Process.myPid() +
                    "|activity=" + javaClass.simpleName)
            }
        }
    }

    /**
     * Main-thread-only immutable owner publication. Lifecycle, active-tab/page identity
     * and native focus/modal signals are sampled here, never by receiver/evidence-IO threads.
     */
    private fun publishNavigationAcceptanceOwnerState(
        event: String,
        activityWindowHasFocusOverride: Boolean? = null,
        finishingOverride: Boolean = isFinishing,
        destroyedOverride: Boolean = isDestroyed
    ) {
        if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) == 0) return
        check(Looper.myLooper() === Looper.getMainLooper()) {
            "Acceptance owner snapshot must be published on the Main Looper"
        }
        val weakReferenceMatches = navigationAcceptanceActivity?.get() === this
        if (!weakReferenceMatches) {
            android.util.Log.w(
                "NQV-NavigationState",
                "ACCEPTANCE_OWNER_STALE_ACTIVITY_PUBLISH_REJECTED|event=" + event +
                    "|activityInstanceId=" + System.identityHashCode(this) +
                    "|currentOwnerInstanceId=" + (navigationAcceptanceActivity?.get()?.let { System.identityHashCode(it) } ?: 0)
            )
            return
        }
        val tab = activeTab
        val web = tab?.webView
        val webUrl = web?.url?.takeIf { it.isNotBlank() } ?: tab?.url.orEmpty()
        val pageKind = when {
            tab != null && (isInternalStart(webUrl) ||
                (isInternalStart(tab.url) && !tab.startPageHtml.isNullOrBlank())) -> "home"
            webUrl.startsWith("https://", true) || webUrl.startsWith("http://", true) -> "website"
            else -> "other"
        }
        val modalEntries = acceptanceModalDialogs.entries.filter { it.key.isShowing }
        val activeModal = modalEntries.lastOrNull()
        val modalKinds = modalEntries.map { it.value }
        val modalIds = modalEntries.map {
            (System.identityHashCode(it.key).toLong() and 0xffffffffL).coerceAtLeast(1L)
        }
        val addressFocused = ::addressInput.isInitialized && addressInput.hasFocus()
        val imeVisible = ::addressInput.isInitialized && isAddressEditorImeVisible()
        val suggestion = omniboxSuggestionsPopup?.takeIf { it.isShowing && it.isFocusable }
            ?: homeSuggestionsPopup?.takeIf { it.isShowing && it.isFocusable }
        val popupContent = suggestion?.contentView
        val dockVisible = ::dockPageHost.isInitialized &&
            dockPageHost.visibility == View.VISIBLE && dockPageHost.isShown
        val dockPageFocusedDescendant = if (dockVisible) dockPageFocusedDescendant() else null
        val dockPageFocusedDescendantHasFocus = dockPageFocusedDescendant?.isFocused == true
        val activityWindowFocus = activityWindowHasFocusOverride
            ?: if (!navigationAcceptanceActivityResumed || activityInBackground || finishingOverride || destroyedOverride) {
                false
            } else {
                runCatching { window.decorView.hasWindowFocus() }.getOrDefault(false)
            }
        val modalWindowFocus = activeModal?.key?.window?.decorView?.hasWindowFocus() == true
        val focusOwnerKind = AcceptanceSnapshotFocusOwnerContract.resolveOwnerKind(
            modalVisible = activeModal != null,
            suggestionPopupVisible = suggestion != null,
            addressInputHasFocus = addressFocused,
            imeVisible = imeVisible,
            dockPageVisible = dockVisible,
            dockPageFocusedDescendantHasFocus = dockPageFocusedDescendantHasFocus
        )
        val focusOwnerInstanceId = when (focusOwnerKind) {
            "modal" -> activeModal?.key?.let {
                (System.identityHashCode(it).toLong() and 0xffffffffL).coerceAtLeast(1L)
            } ?: 0L
            "ime", "address" -> if (::addressInput.isInitialized) {
                (System.identityHashCode(addressInput).toLong() and 0xffffffffL).coerceAtLeast(1L)
            } else 0L
            "dock-page-content" -> dockPageFocusedDescendant?.let {
                (System.identityHashCode(it).toLong() and 0xffffffffL).coerceAtLeast(1L)
            } ?: 0L
            "suggestion" -> suggestion?.let {
                (System.identityHashCode(it).toLong() and 0xffffffffL).coerceAtLeast(1L)
            } ?: 0L
            else -> web?.let {
                (System.identityHashCode(it).toLong() and 0xffffffffL).coerceAtLeast(1L)
            } ?: 0L
        }
        val focusOwnerHasWindowFocus = when (focusOwnerKind) {
            "modal" -> modalWindowFocus
            "ime" -> ::addressInput.isInitialized && addressInput.hasWindowFocus() && activityWindowFocus
            "dock-page-content" -> dockPageFocusedDescendant?.hasWindowFocus() == true
            "suggestion" -> popupContent?.hasWindowFocus() == true
            "address" -> ::addressInput.isInitialized && addressInput.hasWindowFocus()
            else -> web?.hasWindowFocus() == true
        }
        val focusOwnerHasFocus = when (focusOwnerKind) {
            "modal" -> modalWindowFocus
            "ime" -> addressFocused && imeVisible
            "dock-page-content" -> dockPageFocusedDescendantHasFocus
            "suggestion" -> popupContent?.hasWindowFocus() == true
            "address" -> addressFocused
            else -> web?.hasFocus() == true
        }
        val currentOwnerState = navigationAcceptanceOwnerState
        val processName = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            android.app.Application.getProcessName()
        } else packageName
        val state = AcceptanceActivityOwnerStateContract.Snapshot(
            activityInstanceId = System.identityHashCode(this),
            activityName = javaClass.simpleName,
            processId = android.os.Process.myPid(),
            processName = processName,
            processInstanceId = NQVBApplication.processInstanceId,
            lifecycleGeneration = activityResumeGeneration,
            ownerStateSequence = currentOwnerState?.ownerStateSequence ?: 1L,
            uiStateRevision = navigationAcceptanceUiStateRevision,
            activityResumed = navigationAcceptanceActivityResumed && weakReferenceMatches,
            activityInBackground = activityInBackground,
            activityFinishing = finishingOverride,
            activityDestroyed = destroyedOverride,
            activityWindowHasFocus = activityWindowFocus,
            activeTabId = tab?.id.orEmpty(),
            activeTabNavigationGeneration = tab?.navigationGeneration ?: -1L,
            pageKind = pageKind,
            pageUrl = webUrl,
            pageTitle = tab?.title.orEmpty(),
            webViewInstanceId = web?.let { System.identityHashCode(it) } ?: 0,
            focusOwnerKind = focusOwnerKind,
            focusOwnerInstanceId = focusOwnerInstanceId,
            focusOwnerHasFocus = focusOwnerHasFocus,
            focusOwnerHasWindowFocus = focusOwnerHasWindowFocus,
            modalKinds = modalKinds,
            modalInstanceIds = modalIds,
            imeVisible = imeVisible,
            addressInputHasFocus = addressFocused,
            suggestionPopupVisible = suggestion != null,
            dockPageVisible = dockVisible,
            observedAtElapsedRealtimeMs = android.os.SystemClock.elapsedRealtime()
        )
        if (currentOwnerState != null &&
            currentOwnerState.copy(observedAtElapsedRealtimeMs = state.observedAtElapsedRealtimeMs) == state
        ) return
        val nextSequence = navigationAcceptanceOwnerStateSequence + 1L
        val publishedState = state.copy(ownerStateSequence = nextSequence)
        navigationAcceptanceOwnerStateSequence = nextSequence
        navigationAcceptanceOwnerState = publishedState
        android.util.Log.i(
            "NQV-NavigationState",
            "ACCEPTANCE_OWNER_STATE|event=" + event +
                "|activity=" + publishedState.activityName +
                "|instance=" + publishedState.activityInstanceId +
                "|pid=" + publishedState.processId +
                "|process=" + publishedState.processName +
                "|processInstanceId=" + publishedState.processInstanceId +
                "|lifecycleGeneration=" + publishedState.lifecycleGeneration +
                "|ownerStateSequence=" + publishedState.ownerStateSequence +
                "|weakReferenceMatches=" + weakReferenceMatches +
                "|resumed=" + publishedState.activityResumed +
                "|background=" + publishedState.activityInBackground +
                "|finishing=" + publishedState.activityFinishing +
                "|destroyed=" + publishedState.activityDestroyed +
                "|windowFocus=" + publishedState.activityWindowHasFocus +
                "|uiStateRevision=" + publishedState.uiStateRevision +
                "|tabId=" + publishedState.activeTabId +
                "|activeTabNavigationGeneration=" + publishedState.activeTabNavigationGeneration +
                "|pageKind=" + publishedState.pageKind +
                "|focusOwner=" + publishedState.focusOwnerKind +
                "|focusOwnerInstanceId=" + publishedState.focusOwnerInstanceId +
                "|modalKinds=" + publishedState.modalKinds.joinToString(",") +
                "|modalInstanceIds=" + publishedState.modalInstanceIds.joinToString(",") +
                "|imeVisible=" + publishedState.imeVisible +
                "|observedAtElapsedRealtimeMs=" + publishedState.observedAtElapsedRealtimeMs
        )
    }

    /**
     * Atomically publishes a native focus transition without reading Views from
     * receiver threads. A focus-only transition remains SNAPSHOT_INVALID, not OWNER_CHANGED.
     */
    private fun publishNavigationAcceptanceWindowFocusBarrier(hasFocus: Boolean) {
        if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) == 0) return
        check(Looper.myLooper() === Looper.getMainLooper()) {
            "Acceptance focus barrier must be published on the Main Looper"
        }
        val prior = navigationAcceptanceOwnerState ?: return
        if (prior.activityInstanceId != System.identityHashCode(this) ||
            prior.activityWindowHasFocus == hasFocus
        ) return
        val nextSequence = maxOf(navigationAcceptanceOwnerStateSequence, prior.ownerStateSequence) + 1L
        val updated = prior.copy(
            ownerStateSequence = nextSequence,
            activityWindowHasFocus = hasFocus,
            observedAtElapsedRealtimeMs = android.os.SystemClock.elapsedRealtime()
        )
        navigationAcceptanceOwnerStateSequence = nextSequence
        navigationAcceptanceOwnerState = updated
        android.util.Log.i(
            "NQV-NavigationState",
            "ACCEPTANCE_FOCUS_TRANSITION|activityInstanceId=" + updated.activityInstanceId +
                "|lifecycleGeneration=" + updated.lifecycleGeneration +
                "|ownerStateSequence=" + updated.ownerStateSequence +
                "|activityWindowHasFocus=" + updated.activityWindowHasFocus +
                "|focusOwnerKind=" + updated.focusOwnerKind +
                "|focusOwnerInstanceId=" + updated.focusOwnerInstanceId
        )
    }

    /**
     * Publish a UI revision barrier before scheduling cache refresh or disk work.
     * The revision and immutable owner sequence move together in one reference swap.
     */
    private fun advanceNavigationAcceptanceUiStateRevision(event: String): Long {
        if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
            check(Looper.myLooper() === Looper.getMainLooper()) {
                "Acceptance UI revision must advance on the Main Looper"
            }
        }
        if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0 &&
            navigationAcceptanceActivity?.get() !== this
        ) {
            android.util.Log.w(
                "NQV-NavigationState",
                "ACCEPTANCE_UI_REVISION_STALE_ACTIVITY_IGNORED|activityInstanceId=" +
                    System.identityHashCode(this)
            )
            return navigationAcceptanceUiStateRevision
        }
        val nextRevision = navigationAcceptanceUiStateRevision + 1L
        val prior = navigationAcceptanceOwnerState
        if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0 &&
            prior != null
        ) {
            val nextSequence = maxOf(navigationAcceptanceOwnerStateSequence, prior.ownerStateSequence) + 1L
            val updated = prior.copy(
                ownerStateSequence = nextSequence,
                uiStateRevision = nextRevision,
                observedAtElapsedRealtimeMs = android.os.SystemClock.elapsedRealtime()
            )
            navigationAcceptanceOwnerStateSequence = nextSequence
            navigationAcceptanceOwnerState = updated
            android.util.Log.i(
                "NQV-NavigationState",
                "ACCEPTANCE_UI_REVISION_TRANSITION|event=" + event +
                    "|activityInstanceId=" + updated.activityInstanceId +
                    "|lifecycleGeneration=" + updated.lifecycleGeneration +
                    "|ownerStateSequence=" + updated.ownerStateSequence +
                    "|uiStateRevision=" + updated.uiStateRevision +
                    "|tabId=" + updated.activeTabId
            )
        }
        navigationAcceptanceUiStateRevision = nextRevision
        return nextRevision
    }

    /**
     * Publish a lifecycle barrier as one immutable owner-reference swap before
     * onPause/onDestroy tear down work or finish() returns. Receiver threads can
     * therefore reject the old generation without sampling Activity flags.
     */
    private fun publishNavigationAcceptanceLifecycleBarrier(
        event: String,
        resumed: Boolean,
        background: Boolean,
        finishing: Boolean = isFinishing,
        destroyed: Boolean = isDestroyed
    ) {
        val debugBuild = (applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0
        if (debugBuild) {
            check(Looper.myLooper() === Looper.getMainLooper()) {
                "Acceptance lifecycle barrier must be published on the Main Looper"
            }
        }
        val nextGeneration = activityResumeGeneration + 1L
        val isCurrentOwner = debugBuild && navigationAcceptanceActivity?.get() === this
        val prior = if (isCurrentOwner) navigationAcceptanceOwnerState else null

        // Update the mutable lifecycle inputs before publishing the immutable owner
        // reference. Receiver threads use that single reference as the linearization
        // point and must never observe a new owner generation with old RESUMED flags.
        activityResumeGeneration = nextGeneration
        activityInBackground = background
        if (isCurrentOwner) {
            navigationAcceptanceActivityResumed = resumed
            navigationAcceptanceWindowHasFocus = false
        }

        if (prior != null && prior.activityInstanceId == System.identityHashCode(this)) {
            val nextSequence = maxOf(navigationAcceptanceOwnerStateSequence, prior.ownerStateSequence) + 1L
            val transitioned = prior.copy(
                lifecycleGeneration = nextGeneration,
                ownerStateSequence = nextSequence,
                activityResumed = resumed,
                activityInBackground = background,
                activityFinishing = finishing,
                activityDestroyed = destroyed,
                activityWindowHasFocus = false,
                observedAtElapsedRealtimeMs = android.os.SystemClock.elapsedRealtime()
            )
            // Single volatile reference swap: generation, foreground flags and the
            // corresponding immutable owner state become visible as one transition.
            navigationAcceptanceOwnerStateSequence = nextSequence
            navigationAcceptanceOwnerState = transitioned
            android.util.Log.i(
                "NQV-NavigationState",
                "ACCEPTANCE_OWNER_TRANSITION|event=" + event +
                    "|activityInstanceId=" + transitioned.activityInstanceId +
                    "|pid=" + transitioned.processId +
                    "|processInstanceId=" + transitioned.processInstanceId +
                    "|lifecycleGenerationBefore=" + prior.lifecycleGeneration +
                    "|lifecycleGenerationAfter=" + transitioned.lifecycleGeneration +
                    "|ownerStateSequenceBefore=" + prior.ownerStateSequence +
                    "|ownerStateSequenceAfter=" + transitioned.ownerStateSequence +
                    "|activeTabNavigationGeneration=" + transitioned.activeTabNavigationGeneration +
                    "|resumedBefore=" + prior.activityResumed +
                    "|resumedAfter=" + transitioned.activityResumed +
                    "|backgroundBefore=" + prior.activityInBackground +
                    "|backgroundAfter=" + transitioned.activityInBackground +
                    "|finishing=" + transitioned.activityFinishing +
                    "|destroyed=" + transitioned.activityDestroyed
            )
        }
        if (isCurrentOwner &&
            (prior == null || prior.activityInstanceId != System.identityHashCode(this))
        ) {
            publishNavigationAcceptanceOwnerState(
                event,
                activityWindowHasFocusOverride = false,
                finishingOverride = finishing,
                destroyedOverride = destroyed
            )
        }
    }

    override fun finish() {
        if (!isFinishing &&
            (applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0 &&
            navigationAcceptanceActivity?.get() === this
        ) {
            publishNavigationAcceptanceLifecycleBarrier(
                event = "finish-requested",
                resumed = navigationAcceptanceActivityResumed,
                background = activityInBackground,
                finishing = true
            )
        }
        super.finish()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        val createStartedAt = android.os.SystemClock.elapsedRealtime()
        super.onCreate(savedInstanceState)
        requireMainLooper("MainActivity.onCreate")
        if (privateMode) {
            measureMainThreadPhase("private-cookie-reset-gate") {
                val privateApplication = application as? NQVBApplication
                    ?: throw IllegalStateException("Private profile Application gate is unavailable")
                privateApplication.awaitPrivateProfileCookieReset()
            }
        }
        if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
            navigationAcceptanceActivity = WeakReference(this)
            navigationAcceptanceActivityResumed = false
            navigationAcceptanceWindowHasFocus = false
            publishNavigationAcceptanceOwnerState("created")
            installMainLooperDiagnostics()
            android.util.Log.i(
                "NQV-NavigationState",
                "ACCEPTANCE_ACTIVITY_LIFECYCLE|event=create|activity=${javaClass.simpleName}|" +
                    "instance=${System.identityHashCode(this)}|pid=${android.os.Process.myPid()}"
            )
            persistAcceptanceActivityLifecycle(this, "created")
        }
        window.statusBarColor = Color.TRANSPARENT
        window.navigationBarColor = Color.TRANSPARENT
        window.decorView.systemUiVisibility =
            View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN or View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION or
                View.SYSTEM_UI_FLAG_LAYOUT_STABLE or View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR or
                View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            window.attributes = window.attributes.apply {
                layoutInDisplayCutoutMode =
                    android.view.WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES
            }
        }
        window.setSoftInputMode(android.view.WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            window.isNavigationBarContrastEnforced = false
            window.isStatusBarContrastEnforced = false
        }
        measureMainThreadPhase("adblock-init-async-schedule") {
            NativeAdBlockManager.initializeAsync(applicationContext) {
                if (!isFinishing && !isDestroyed) {
                    activeTab?.takeIf { !isInternalStart(it.url) }?.let {
                        injectNativeCosmeticRules(it.webView, it.url)
                    }
                    updateHeader()
                }
            }
        }
        measureMainThreadPhase("preferences-migration") { migratePreferenceDefaults() }
        measureMainThreadPhase("build-interface") { buildInterface() }
        if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
            root.addOnAttachStateChangeListener(object : View.OnAttachStateChangeListener {
                override fun onViewAttachedToWindow(view: View) {
                    if (privateMode) {
                        schedulePrivateNavigationSnapshotFocusRecovery(
                            "root-attached", activityResumeGeneration
                        )
                    }
                }
                override fun onViewDetachedFromWindow(view: View) {
                    if (privateMode) {
                        recordPrivateSnapshotFocusEvidence(
                            "root-detached", "root-attach-state", "root detached from window"
                        )
                    }
                }
            })
            root.addOnLayoutChangeListener { _, _, _, _, _, _, _, _, _ ->
                val inputOwnsFocus = ::addressInput.isInitialized &&
                    (addressInput.hasFocus() || isAddressEditorImeVisible())
                if (inputOwnsFocus) {
                    scheduleNavigationAcceptanceSnapshotCacheRefreshAfterFocus(
                        "root-layout-input-focus", activityResumeGeneration,
                        advanceUiStateRevision = false,
                        publishPendingReadiness = false
                    )
                } else {
                    scheduleNavigationAcceptanceSnapshotCacheRefresh("root-layout")
                }
                if (privateMode) {
                    schedulePrivateNavigationSnapshotFocusRecovery(
                        "root-layout", activityResumeGeneration
                    )
                }
            }
            root.viewTreeObserver.addOnGlobalFocusChangeListener { _, _ ->
                if (!isFinishing && !isDestroyed) {
                    // Input focus belongs to the focus-owner clock, not browser content.
                    scheduleNavigationAcceptanceSnapshotCacheRefreshAfterFocus(
                        "focus-owner-changed", activityResumeGeneration,
                        advanceUiStateRevision = false,
                        publishPendingReadiness = false
                    )
                }
            }
        }
        measureMainThreadPhase("create-initial-tab-and-webview") {
            createTab(initialUrl = intent?.data?.toString())
        }
        measureMainThreadPhase("initial-header") { updateHeader() }
        scheduleNavigationAcceptanceSnapshotCacheRefresh("activity-created")
        if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
            android.util.Log.i("NQV-StartupTiming", "MAIN_PHASE|phase=onCreate-total|elapsedMs=" +
                (android.os.SystemClock.elapsedRealtime() - createStartedAt).coerceAtLeast(0L) +
                "|thread=" + Thread.currentThread().name + "|pid=" + android.os.Process.myPid() +
                "|activity=" + javaClass.simpleName)
        }
    }

    override fun onNewIntent(intent: Intent) {
        requireMainLooper("onNewIntent/WebView navigation")
        super.onNewIntent(intent)
        setIntent(intent)
        intent.data?.toString()?.let { navigate(it) }
    }

    private fun classifyAcceptanceDialog(dialog: android.app.Dialog): String {
        // alertTitle is a platform-internal view ID that is intentionally not
        // exposed as android.R.id.alertTitle in all compile SDK stubs.
        val alertTitleId = resources.getIdentifier("alertTitle", "id", "android")
        val title = if (alertTitleId != 0) {
            dialog.window?.decorView
                ?.findViewById<TextView>(alertTitleId)
                ?.text?.toString().orEmpty()
        } else {
            ""
        }
        return when {
            title.contains("Thanh công cụ video", ignoreCase = true) -> "video-guide"
            title.contains("Tải xuống", ignoreCase = true) -> "downloads"
            title.contains("Cài đặt", ignoreCase = true) -> "settings"
            title.startsWith("Tab đã mở", ignoreCase = true) -> "tabs"
            title.contains("lịch sử", ignoreCase = true) -> "history"
            title.contains("dấu trang", ignoreCase = true) -> "bookmarks"
            else -> "dialog"
        }
    }

    /**
     * A modal dialog owns interaction while it is visible. Keep the covered WebView
     * out of the active accessibility traversal so UiAutomation does not attempt to
     * serialize a live, media-heavy page behind the dialog. Restore its exact prior
     * accessibility mode when the dialog closes.
     */
    private fun suspendUnderlyingWebViewAccessibility(dialog: android.app.Dialog) {
        val web = activeTab?.webView ?: return
        if (!web.isAttachedToWindow) return
        val previous = web.importantForAccessibility
        if (previous == View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS) return
        dialogAccessibilitySnapshots[dialog] = DialogAccessibilitySnapshot(web, previous)
        web.importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS
        android.util.Log.i(
            "NQV-Dialog",
            "UNDERLYING_WEBVIEW_ACCESSIBILITY_SUSPENDED|kind=${dialog.javaClass.simpleName}|tab=${activeTab?.id?.take(8)}"
        )
    }

    private fun restoreUnderlyingWebViewAccessibility(dialog: android.app.Dialog) {
        val snapshot = dialogAccessibilitySnapshots.remove(dialog) ?: return
        val web = snapshot.webView
        if (web.isAttachedToWindow &&
            web.importantForAccessibility == View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS
        ) {
            web.importantForAccessibility = snapshot.previousImportance
            android.util.Log.i(
                "NQV-Dialog",
                "UNDERLYING_WEBVIEW_ACCESSIBILITY_RESTORED|tab=${activeTab?.id?.take(8)}"
            )
        }
    }

    private fun trackAcceptanceDialog(
        dialog: android.app.Dialog,
        kind: String,
        onDismiss: (() -> Unit)? = null
    ) {
        val shouldTrack = (applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0
        val dockPageFocusBeforeDialog = dockPageFocusedDescendant()
        if (shouldTrack) acceptanceModalDialogs[dialog] = kind
        suspendUnderlyingWebViewAccessibility(dialog)

        val dialogDecor = dialog.window?.decorView
        var focusObserver: android.view.ViewTreeObserver? = null
        val dialogFocusListener = android.view.ViewTreeObserver.OnWindowFocusChangeListener { hasFocus ->
            val activeKind = if (shouldTrack) acceptanceModalDialogs[dialog] else kind
            if (shouldTrack && dialog.isShowing && activeKind != null) {
                android.util.Log.i(
                    "NQV-NavigationState",
                    "SNAPSHOT_MODAL_WINDOW_FOCUS|kind=" + activeKind +
                        "|hasFocus=" + hasFocus +
                        "|instance=" + System.identityHashCode(dialog) +
                        "|activityWindowFocus=" + window.decorView.hasWindowFocus()
                )
                if (hasFocus && navigationAcceptanceActivity?.get() === this &&
                    navigationAcceptanceActivityResumed && !activityInBackground &&
                    !isFinishing && !isDestroyed && ::root.isInitialized
                ) {
                    scheduleNavigationAcceptanceSnapshotCacheRefreshAfterFocus(
                        "dialog-window-focus-" + activeKind,
                        activityResumeGeneration,
                        advanceUiStateRevision = false,
                        publishPendingReadiness = false
                    )
                }
            }
        }
        fun installDialogFocusListener() {
            val observer = dialogDecor?.viewTreeObserver ?: return
            if (!observer.isAlive || observer === focusObserver) return
            focusObserver?.takeIf { it.isAlive }?.removeOnWindowFocusChangeListener(dialogFocusListener)
            observer.addOnWindowFocusChangeListener(dialogFocusListener)
            focusObserver = observer
        }
        installDialogFocusListener()

        dialog.setOnShowListener {
            installDialogFocusListener()
            android.util.Log.i(
                "NQV-NavigationState",
                "SNAPSHOT_MODAL_SHOWN|kind=" + (if (shouldTrack) acceptanceModalDialogs[dialog] else kind) +
                    "|instance=" + System.identityHashCode(dialog) +
                    "|activityWindowFocus=" + window.decorView.hasWindowFocus() +
                    "|modalWindowFocus=" + (dialog.window?.decorView?.hasWindowFocus() == true)
            )
        }
        dialogDecor?.post {
            installDialogFocusListener()
            NqvLiquidTouchStyler.install(dialogDecor, nativeSurfaceLimit = 8)
            val activeKind = if (shouldTrack) acceptanceModalDialogs[dialog] ?: kind else kind
            if (dialog.isShowing) scheduleNavigationAcceptanceSnapshotCacheRefresh("dialog-shown-" + activeKind)
        }

        dialog.setOnDismissListener {
            val dismissedKind = if (shouldTrack) acceptanceModalDialogs[dialog] ?: kind else kind
            focusObserver?.takeIf { it.isAlive }?.removeOnWindowFocusChangeListener(dialogFocusListener)
            focusObserver = null
            restoreUnderlyingWebViewAccessibility(dialog)
            if (shouldTrack) acceptanceModalDialogs.remove(dialog)
            // Publish the live modal-identity removal immediately, like the
            // cancel path. Waiting for the post-animation focus refresh left
            // the readiness marker naming a dismissed dialog (e.g. the tab
            // grid) when focus never returned to the WebView.
            scheduleNavigationAcceptanceSnapshotCacheRefresh("dialog-dismissed-" + dismissedKind)
            runCatching { onDismiss?.invoke() }.onFailure { error ->
                android.util.Log.e("NQV-Dialog", "ON_DISMISS_CALLBACK_FAILED kind=$dismissedKind", error)
            }
            val dismissedResumeGeneration = activityResumeGeneration
            uiHandler.post {
                if (dismissedResumeGeneration == activityResumeGeneration &&
                    navigationAcceptanceActivity?.get() === this &&
                    navigationAcceptanceActivityResumed && !activityInBackground &&
                    !isFinishing && !isDestroyed && ::root.isInitialized
                ) {
                    root.postOnAnimation {
                        if (dismissedResumeGeneration == activityResumeGeneration &&
                            navigationAcceptanceActivity?.get() === this &&
                            navigationAcceptanceActivityResumed && !activityInBackground &&
                            !isFinishing && !isDestroyed
                        ) {
                            val dockPageCanResumeFocus = dockPageIsVisible() &&
                                !addressInput.hasFocus() &&
                                omniboxSuggestionsPopup?.isShowing != true &&
                                homeSuggestionsPopup?.isShowing != true &&
                                !acceptanceModalDialogs.keys.any { it.isShowing }
                            if (dockPageCanResumeFocus) {
                                restoreDockPageDescendantFocusAfterLayout(
                                    "dialog-dismissed-" + kind,
                                    dockPageFocusBeforeDialog,
                                    dismissedResumeGeneration
                                )
                            } else {
                                scheduleNavigationAcceptanceSnapshotCacheRefreshAfterFocus(
                                    "dialog-dismissed-focus-restore-" + kind,
                                    dismissedResumeGeneration,
                                    advanceUiStateRevision = false,
                                    publishPendingReadiness = false
                                )
                            }
                        }
                    }
                }
            }
        }
        if (shouldTrack) {
            dialog.setOnCancelListener {
                val cancelledKind = acceptanceModalDialogs[dialog] ?: kind
                restoreUnderlyingWebViewAccessibility(dialog)
                acceptanceModalDialogs.remove(dialog)
                scheduleNavigationAcceptanceSnapshotCacheRefresh("dialog-cancelled-" + cancelledKind)
            }
        }
    }

    private fun rectSnapshot(view: View?): JSONObject {
        if (view == null) return JSONObject().put("visible", false)
        val rect = android.graphics.Rect()
        val visible = view.isShown && view.getGlobalVisibleRect(rect)
        return JSONObject()
            .put("visible", visible)
            .put("left", if (visible) rect.left else 0)
            .put("top", if (visible) rect.top else 0)
            .put("right", if (visible) rect.right else 0)
            .put("bottom", if (visible) rect.bottom else 0)
            .put("width", if (visible) rect.width() else 0)
            .put("height", if (visible) rect.height() else 0)
    }

    /**
     * Set the selected real browser input and prove its exact value in the same
     * focused native EditText or WebView DOM input before Enter submits it.
     */
    private fun applyAcceptanceInput(
        requestId: String,
        target: String,
        expectedTabId: String,
        expectedValue: String
    ) {
        if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) == 0) return
        val tab = activeTab
        if (tab == null) {
            android.util.Log.w(
                "NQV-AcceptanceInput",
                "INPUT_SET|id=$requestId|target=$target|success=false|focused=false|reason=no-active-tab"
            )
            return
        }

        fun report(
            bridgeSuccess: Boolean,
            inputFocused: Boolean,
            documentHasFocus: Boolean,
            actualValue: String,
            visibilityState: String,
            addressInputShown: Boolean = false,
            addressInputEnabled: Boolean = false,
            reason: String
        ) {
            val currentTabMatches = activeTab === tab && tab.id == expectedTabId
            val activityForeground = navigationAcceptanceActivity?.get() === this &&
                navigationAcceptanceActivityResumed && !activityInBackground && !isFinishing && !isDestroyed
            val windowHasFocus = window.decorView.hasWindowFocus()
            val webViewHasFocus = tab.webView.hasFocus()
            val webViewHasWindowFocus = tab.webView.hasWindowFocus()
            val homeTarget = target == "home"
            val targetFocused = if (homeTarget) {
                inputFocused && documentHasFocus && webViewHasFocus && webViewHasWindowFocus
            } else {
                inputFocused && addressInput.hasFocus() && addressInput.isShown && addressInput.isEnabled
            }
            val inputValueExact = actualValue == expectedValue
            val valueLength = actualValue.length
            val imeVisible = Build.VERSION.SDK_INT >= Build.VERSION_CODES.R &&
                window.decorView.rootWindowInsets?.isVisible(WindowInsets.Type.ime()) == true
            val imeAcceptingText = (getSystemService(Context.INPUT_METHOD_SERVICE) as? InputMethodManager)
                ?.isAcceptingText == true
            val suggestionsPopupShowing = homeSuggestionsPopup?.isShowing == true
            val suggestionsPopupFocusable = homeSuggestionsPopup?.isFocusable == true
            acceptanceModalDialogs.entries.removeAll { !it.key.isShowing }
            val modalCount = acceptanceModalDialogs.size
            val privateMode = this.privateMode
            val success = bridgeSuccess && currentTabMatches && activityForeground &&
                windowHasFocus && targetFocused && inputValueExact &&
                valueLength == expectedValue.length && visibilityState == "visible" &&
                modalCount == 0 &&
                (!homeTarget || !suggestionsPopupShowing || !suggestionsPopupFocusable)
            val encoded = android.util.Base64.encodeToString(
                actualValue.toByteArray(Charsets.UTF_8), android.util.Base64.NO_WRAP
            )
            android.util.Log.i(
                "NQV-AcceptanceInput",
                "INPUT_SET|id=$requestId|target=$target|success=$success|focused=$targetFocused|" +
                    "length=$valueLength|valueB64=$encoded|reason=$reason|" +
                    "activity=${javaClass.simpleName}|privateMode=$privateMode|tabId=${tab.id}|" +
                    "currentTabMatches=$currentTabMatches|activityForeground=$activityForeground|" +
                    "windowHasFocus=$windowHasFocus|webViewHasFocus=$webViewHasFocus|" +
                    "webViewHasWindowFocus=$webViewHasWindowFocus|documentHasFocus=$documentHasFocus|" +
                    "inputFocused=$inputFocused|inputValueExact=$inputValueExact|" +
                    "visibilityState=$visibilityState|addressInputShown=$addressInputShown|" +
                    "addressInputEnabled=$addressInputEnabled|modalCount=$modalCount|" +
                    "homeSuggestionsPopupShowing=$suggestionsPopupShowing|" +
                    "homeSuggestionsPopupFocusable=$suggestionsPopupFocusable|" +
                    "imeVisible=$imeVisible|imeAcceptingText=$imeAcceptingText|" +
                    "windowCurrentFocusClass=${window.currentFocus?.javaClass?.name.orEmpty()}"
            )
        }

        if (tab.id != expectedTabId || activeTab !== tab) {
            report(
                false, false, false, "", "hidden",
                reason="active-tab-id-mismatch expected=$expectedTabId actual=${tab.id}"
            )
            return
        }

        when (target) {
            "omnibox" -> {
                val focused = addressInput.hasFocus() && addressInput.isShown && addressInput.isEnabled
                if (!focused) {
                    report(
                        false, false, false, addressInput.text?.toString().orEmpty(), "visible",
                        addressInputShown=addressInput.isShown,
                        addressInputEnabled=addressInput.isEnabled,
                        reason="omnibox-not-focused"
                    )
                    return
                }
                addressInput.setText(expectedValue)
                addressInput.setSelection(addressInput.text?.length ?: 0)
                val actual = addressInput.text?.toString().orEmpty()
                report(
                    actual == expectedValue,
                    addressInput.hasFocus(),
                    false,
                    actual,
                    if (addressInput.isShown) "visible" else "hidden",
                    addressInputShown=addressInput.isShown,
                    addressInputEnabled=addressInput.isEnabled,
                    reason=if (actual == expectedValue) "exact-native-edittext-readback" else "native-edittext-mismatch"
                )
            }
            "home" -> {
                if (!isHomeSearchTab(tab)) {
                    report(false, false, false, "", "hidden", reason="active-tab-is-not-home")
                    return
                }
                val expectedJson = JSONObject.quote(expectedValue)
                val script = """
                    (function(){
                      try {
                        var input=document.getElementById('q');
                        if(!input) return JSON.stringify({ok:false,focused:false,documentHasFocus:false,value:'',length:0,visibilityState:'hidden',reason:'home-input-not-found'});
                        var focusedBefore=document.activeElement===input;
                        var alreadyExact=input.value===$expectedJson;
                        if(!alreadyExact){
                          var descriptor=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value');
                          if(descriptor && descriptor.set) descriptor.set.call(input,$expectedJson);
                          else input.value=$expectedJson;
                          // The home page consumes the input event for Google Suggest.
                          // A synthetic change event is unnecessary and could notify
                          // unrelated native/DOM observers before the immediate Enter.
                          input.dispatchEvent(new Event('input',{bubbles:true}));
                        }
                        var style=window.getComputedStyle(input);
                        return JSON.stringify({
                          ok:input.value===$expectedJson,
                          focused:focusedBefore && document.activeElement===input,
                          documentHasFocus:document.hasFocus(),
                          inputFocused:document.activeElement===input,
                          alreadyExact:alreadyExact,
                          value:input.value,
                          length:input.value.length,
                          visibilityState:(input.getBoundingClientRect().width>0 && input.getBoundingClientRect().height>0 &&
                            style.display!=='none' && style.visibility!=='hidden')?'visible':'hidden',
                          reason:focusedBefore?(alreadyExact?'exact-dom-readback-unchanged':'exact-dom-value-readback'):'home-input-not-focused'
                        });
                      } catch(e) {
                        return JSON.stringify({ok:false,focused:false,documentHasFocus:false,value:'',length:0,visibilityState:'hidden',reason:String(e)});
                      }
                    })()
                """.trimIndent()
                tab.webView.evaluateJavascript(script) { rawResult ->
                    if (activeTab !== tab || tab.id != expectedTabId || isFinishing || isDestroyed) {
                        report(false, false, false, "", "hidden", reason="active-tab-changed-before-readback")
                        return@evaluateJavascript
                    }
                    val result = runCatching {
                        val parsed = org.json.JSONTokener(rawResult ?: "null").nextValue()
                        when (parsed) {
                            is String -> JSONObject(parsed)
                            is JSONObject -> parsed
                            else -> JSONObject()
                        }
                    }.getOrDefault(JSONObject())
                    val actual = result.optString("value", "")
                    val focused = result.optBoolean("focused", false)
                    val documentHasFocus = result.optBoolean("documentHasFocus", false)
                    val domInputFocused = result.optBoolean("inputFocused", false)
                    val exactLength = result.optInt("length", -1) == expectedValue.length &&
                        actual.length == expectedValue.length
                    val bridgeSuccess = result.optBoolean("ok", false) &&
                        focused && documentHasFocus && domInputFocused &&
                        actual == expectedValue && exactLength
                    report(
                        bridgeSuccess,
                        domInputFocused,
                        documentHasFocus,
                        actual,
                        result.optString("visibilityState", "hidden"),
                        reason=result.optString("reason", if (bridgeSuccess) "exact-dom-value-and-focus-readback" else "dom-value-focus-or-length-mismatch")
                    )
                }
            }
        }
    }

    /**
     * Emit a fresh state snapshot from the live Activity/WebView objects. The
     * receiver triggers this on demand after any logcat clear, tab switch,
     * modal dismissal, browser relaunch, or native-download panel transition.
     */
    private fun homeDomFingerprint(snapshot: JSONObject): String {
        val fields = listOf(
            "ready", "reason", "documentUrl", "inputValue", "inputFocused",
            "documentHasFocus", "visibilityState", "left", "top", "width", "height",
            "viewportWidth", "viewportHeight", "visualViewportHeight", "dpr",
            "scrollX", "scrollY", "visible", "labelOk", "placeholder", "ariaLabel", "role"
        )
        return fields.joinToString(separator = "\u001f") { key ->
            val raw = snapshot.opt(key)
            val value = if (raw == null || raw === JSONObject.NULL) "" else raw.toString()
            key.length.toString() + ":" + key + ":" + value.length + ":" + value
        }
    }

    private fun emitNavigationAcceptanceSnapshot(requestId: String, cacheOnly: Boolean = false): Boolean {
        if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) == 0) return false

        // Navigation state is structured acceptance evidence. Publish it to a
        // request-scoped AtomicFile; the receiver separately reports whether an
        // active Activity accepted the dispatch before this file is read.
        val snapshotFile = java.io.File(cacheDir, "nqv-navigation-$requestId.json")
        val errorFile = java.io.File(cacheDir, "nqv-navigation-error-$requestId.json")
        fun persistSnapshot(value: JSONObject, stage: String): Boolean {
            return runCatching {
                val payload = value.toString().toByteArray(Charsets.UTF_8)
                val atomicFile = android.util.AtomicFile(snapshotFile)
                val output = atomicFile.startWrite()
                try {
                    output.write(payload)
                    atomicFile.finishWrite(output)
                } catch (error: Throwable) {
                    atomicFile.failWrite(output)
                    throw error
                }
                android.util.Log.i(
                    "NQV-NavigationState",
                    "SNAPSHOT_FILE_WRITTEN|requestId=$requestId|stage=$stage|bytes=${snapshotFile.length()}|" +
                        "pid=${android.os.Process.myPid()}|activity=${javaClass.simpleName}|" +
                        "instance=${System.identityHashCode(this)}"
                )
                snapshotFile.isFile && snapshotFile.length() > 0L
            }.getOrElse { error ->
                val diagnostic = JSONObject()
                    .put("requestId", requestId)
                    .put("kind", "write-failed")
                    .put("stage", stage)
                    .put("errorClass", error.javaClass.name)
                    .put("error", error.message ?: "")
                    .put("pid", android.os.Process.myPid())
                    .put("activity", javaClass.simpleName)
                    .put("activityInstanceId", System.identityHashCode(this))
                runCatching {
                    val diagnosticAtomic = android.util.AtomicFile(errorFile)
                    val diagnosticOutput = diagnosticAtomic.startWrite()
                    try {
                        diagnosticOutput.write(diagnostic.toString().toByteArray(Charsets.UTF_8))
                        diagnosticAtomic.finishWrite(diagnosticOutput)
                    } catch (writeError: Throwable) {
                        diagnosticAtomic.failWrite(diagnosticOutput)
                        throw writeError
                    }
                }
                android.util.Log.e(
                    "NQV-NavigationState",
                    "SNAPSHOT_FILE_WRITE_FAILED|requestId=$requestId|stage=$stage",
                    error
                )
                false
            }
        }

        val tab = activeTab
        if (tab == null || !::toolbarRoot.isInitialized || !::webContainer.isInitialized) {
            val unavailable = JSONObject()
                .put("requestId", requestId)
                .put("ready", false)
                .put("reason", "activity-not-initialized")
            unavailable.put("activity", javaClass.simpleName)
                .put("activityInstanceId", System.identityHashCode(this))
                .put("processId", android.os.Process.myPid())
            val written = if (cacheOnly) {
                val capturedAt = android.os.SystemClock.elapsedRealtime()
                synchronized(navigationAcceptanceSnapshotCacheLock) {
                    val revision = navigationAcceptanceSnapshotCacheRevision + 1L
                    navigationAcceptanceSnapshotCacheRevision = revision
                    unavailable.put("snapshotCapturedAtElapsedRealtimeMs", capturedAt)
                        .put("snapshotCacheRevision", revision)
                    navigationAcceptanceSnapshotCache = unavailable.toString()
                    navigationAcceptanceSnapshotCacheCapturedAtElapsedRealtimeMs = capturedAt
                }
                true
            } else {
                persistSnapshot(unavailable, "activity-not-ready")
            }
            android.util.Log.w(
                "NQV-NavigationState",
                "SNAPSHOT|requestId=" + requestId + "|" + unavailable
            )
            return written
        }

        acceptanceModalDialogs.entries.removeAll { !it.key.isShowing }
        val activeModalKinds = acceptanceModalDialogs.values.toList()
        val web = tab.webView
        val webUrl = web.url?.takeIf { it.isNotBlank() } ?: tab.url
        val homePage = isInternalStart(webUrl) ||
            (isInternalStart(tab.url) && !tab.startPageHtml.isNullOrBlank())
        val pageKind = when {
            homePage -> "home"
            webUrl.startsWith("https://", ignoreCase = true) ||
                webUrl.startsWith("http://", ignoreCase = true) -> "website"
            else -> "other"
        }
        val chromeVisible = browserChromeVisible &&
            toolbarRoot.visibility == View.VISIBLE &&
            toolbarRoot.isShown &&
            toolbarRoot.alpha >= 0.78f &&
            toolbarRoot.translationY >= -dp(4).toFloat()
        val addressRect = rectSnapshot(addressInput)
        val addressVisible = chromeVisible &&
            addressCard.visibility == View.VISIBLE &&
            addressInput.visibility == View.VISIBLE &&
            addressRect.optBoolean("visible", false) &&
            addressRect.optInt("width", 0) >= dp(BottomDockLayoutPolicy.MIN_ADDRESS_WIDTH_DP) &&
            addressRect.optInt("height", 0) >= dp(36)

        val webContainerRect = rectSnapshot(webContainer)
        val toolbarHeightPx = toolbarRoot.height
        val webViewportHeightPx = webContainer.height
        val appContentHeightPx = root.height
        val viewportParams = webContainer.layoutParams as? FrameLayout.LayoutParams
        val density = resources.displayMetrics.density.coerceAtLeast(0.1f)
        val decorView = window.decorView
        val inputMethodManager = getSystemService(Context.INPUT_METHOD_SERVICE)
            as? InputMethodManager
        val imeVisible = isAddressEditorImeVisible()
        val imeAcceptingText = inputMethodManager?.isAcceptingText == true
        val suggestionsPopupShowing = homeSuggestionsPopup?.isShowing == true
        val suggestionsPopupFocusable = homeSuggestionsPopup?.isFocusable == true
        val suggestionPopup = omniboxSuggestionsPopup?.takeIf { it.isShowing && it.isFocusable }
            ?: homeSuggestionsPopup?.takeIf { it.isShowing && it.isFocusable }
        val suggestionPopupVisible = suggestionPopup != null
        val activityWindowHasFocus = decorView.hasWindowFocus()
        val activeModalEntry = acceptanceModalDialogs.entries.lastOrNull { it.key.isShowing }
        val activeModalDecor = activeModalEntry?.key?.window?.decorView
        val modalWindowHasFocus = activeModalDecor?.hasWindowFocus() == true
        val popupContent = suggestionPopup?.contentView
        val focusedView = popupContent?.findFocus() ?: decorView.findFocus() ?: root.findFocus()
        val focusedViewName = focusedView?.javaClass?.name.orEmpty()
        val addressInputHasFocus = addressInput.hasFocus()
        val dockPageVisible = ::dockPageHost.isInitialized &&
            dockPageHost.visibility == View.VISIBLE && dockPageHost.isShown
        val dockPageFocusedDescendant = if (dockPageVisible) dockPageFocusedDescendant() else null
        val dockPageFocusedDescendantHasFocus = dockPageFocusedDescendant?.isFocused == true
        val focusOwnerKind = AcceptanceSnapshotFocusOwnerContract.resolveOwnerKind(
            modalVisible = activeModalEntry != null,
            suggestionPopupVisible = suggestionPopupVisible,
            addressInputHasFocus = addressInputHasFocus,
            imeVisible = imeVisible,
            dockPageVisible = dockPageVisible,
            dockPageFocusedDescendantHasFocus = dockPageFocusedDescendantHasFocus
        )
        val focusOwnerInstanceId = when (focusOwnerKind) {
            "modal" -> (System.identityHashCode(activeModalEntry!!.key).toLong() and 0xffffffffL).coerceAtLeast(1L)
            "ime" -> (System.identityHashCode(addressInput).toLong() and 0xffffffffL).coerceAtLeast(1L)
            "dock-page-content" -> dockPageFocusedDescendant?.let {
                (System.identityHashCode(it).toLong() and 0xffffffffL).coerceAtLeast(1L)
            } ?: 0L
            "suggestion" -> (System.identityHashCode(suggestionPopup!!).toLong() and 0xffffffffL).coerceAtLeast(1L)
            "address" -> (System.identityHashCode(addressInput).toLong() and 0xffffffffL).coerceAtLeast(1L)
            else -> (System.identityHashCode(web).toLong() and 0xffffffffL).coerceAtLeast(1L)
        }
        val focusOwnerHasFocus = when (focusOwnerKind) {
            "modal" -> modalWindowHasFocus
            "ime" -> addressInputHasFocus && imeVisible
            "dock-page-content" -> dockPageFocusedDescendantHasFocus
            "suggestion" -> popupContent?.hasWindowFocus() == true
            "address" -> addressInputHasFocus
            else -> web.hasFocus()
        }
        val focusOwnerHasWindowFocus = when (focusOwnerKind) {
            "modal" -> modalWindowHasFocus
            "ime" -> addressInput.hasWindowFocus() && activityWindowHasFocus
            "dock-page-content" -> dockPageFocusedDescendant?.hasWindowFocus() == true
            "suggestion" -> popupContent?.hasWindowFocus() == true
            "address" -> addressInput.hasWindowFocus()
            else -> web.hasWindowFocus()
        }
        val effectiveWindowHasFocus = when (focusOwnerKind) {
            "modal" -> modalWindowHasFocus
            "suggestion" -> focusOwnerHasWindowFocus
            else -> activityWindowHasFocus && focusOwnerHasWindowFocus
        }
        val focusOwnerModalKind = activeModalEntry?.value.orEmpty()
        val modalInstanceIds = acceptanceModalDialogs.entries.filter { it.key.isShowing }
            .map { (System.identityHashCode(it.key).toLong() and 0xffffffffL).coerceAtLeast(1L) }
        val uiStateRevision = navigationAcceptanceUiStateRevision
        publishNavigationAcceptanceOwnerState(
            "snapshot-capture",
            activityWindowHasFocusOverride = activityWindowHasFocus
        )
        val ownerStateAtCapture = navigationAcceptanceOwnerState
        val ownerStateCaptureFailures = AcceptanceActivityOwnerStateContract.currentOwnerFailures(
            state = ownerStateAtCapture,
            expectedActivityInstanceId = System.identityHashCode(this),
            expectedActivityName = javaClass.simpleName,
            expectedProcessId = android.os.Process.myPid(),
            expectedProcessName = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                android.app.Application.getProcessName()
            } else packageName,
            expectedProcessInstanceId = NQVBApplication.processInstanceId,
            expectedLifecycleGeneration = activityResumeGeneration,
            expectedUiStateRevision = uiStateRevision,
            expectedActiveTabId = tab.id,
            weakReferenceMatches = navigationAcceptanceActivity?.get() === this
        ).toMutableList()
        if (ownerStateAtCapture?.activeTabNavigationGeneration != tab.navigationGeneration) {
            ownerStateCaptureFailures += "active-tab-navigation-generation-capture-mismatch"
        }
        if (ownerStateAtCapture?.pageKind != pageKind) ownerStateCaptureFailures += "page-kind-capture-mismatch"
        if (ownerStateAtCapture?.pageUrl != webUrl) ownerStateCaptureFailures += "page-url-capture-mismatch"
        if (ownerStateAtCapture?.pageTitle != tab.title) ownerStateCaptureFailures += "page-title-capture-mismatch"
        if (ownerStateAtCapture?.webViewInstanceId != System.identityHashCode(web)) {
            ownerStateCaptureFailures += "webview-instance-capture-mismatch"
        }
        val ownerFocusCaptureFailures = ArrayList<String>()
        if (ownerStateAtCapture?.activityWindowHasFocus != activityWindowHasFocus) {
            ownerFocusCaptureFailures += "activity-window-focus-capture-mismatch"
        }
        if (ownerStateAtCapture?.focusOwnerKind != focusOwnerKind) ownerFocusCaptureFailures += "focus-owner-kind-capture-mismatch"
        if (ownerStateAtCapture?.focusOwnerInstanceId != focusOwnerInstanceId) ownerFocusCaptureFailures += "focus-owner-instance-capture-mismatch"
        if (ownerStateAtCapture?.focusOwnerHasFocus != focusOwnerHasFocus) ownerFocusCaptureFailures += "focus-owner-focus-capture-mismatch"
        if (ownerStateAtCapture?.focusOwnerHasWindowFocus != focusOwnerHasWindowFocus) {
            ownerFocusCaptureFailures += "focus-owner-window-capture-mismatch"
        }
        if (ownerStateAtCapture?.modalKinds != activeModalKinds) ownerFocusCaptureFailures += "modal-kinds-capture-mismatch"
        if (ownerStateAtCapture?.modalInstanceIds != modalInstanceIds) ownerFocusCaptureFailures += "modal-instances-capture-mismatch"
        if (ownerStateAtCapture?.imeVisible != imeVisible) ownerFocusCaptureFailures += "ime-capture-mismatch"
        if (ownerStateAtCapture?.addressInputHasFocus != addressInputHasFocus) ownerFocusCaptureFailures += "address-focus-capture-mismatch"
        if (ownerStateAtCapture?.suggestionPopupVisible != suggestionPopupVisible) {
            ownerFocusCaptureFailures += "suggestion-popup-capture-mismatch"
        }
        if (ownerStateAtCapture?.dockPageVisible != dockPageVisible) ownerFocusCaptureFailures += "dock-page-capture-mismatch"
        val focusOwnerCaptureFailures = AcceptanceSnapshotFocusOwnerContract.validate(
            effectiveWindowHasFocus = effectiveWindowHasFocus,
            activityWindowHasFocus = activityWindowHasFocus,
            modalWindowHasFocus = modalWindowHasFocus,
            ownerKind = focusOwnerKind,
            ownerInstanceId = focusOwnerInstanceId,
            ownerHasFocus = focusOwnerHasFocus,
            ownerHasWindowFocus = focusOwnerHasWindowFocus,
            ownerModalKind = focusOwnerModalKind,
            modalKinds = activeModalKinds,
            modalInstanceIds = modalInstanceIds,
            webViewHasFocus = web.hasFocus(),
            webViewHasWindowFocus = web.hasWindowFocus(),
            addressInputHasFocus = addressInputHasFocus,
            imeVisible = imeVisible,
            suggestionPopupVisible = suggestionPopupVisible,
            dockPageVisible = dockPageVisible,
            dockPageHostInstanceId = if (::dockPageHost.isInitialized) {
                (System.identityHashCode(dockPageHost).toLong() and 0xffffffffL).coerceAtLeast(1L)
            } else 0L,
            dockPageFocusedDescendantInstanceId = dockPageFocusedDescendant?.let {
                (System.identityHashCode(it).toLong() and 0xffffffffL).coerceAtLeast(1L)
            } ?: 0L,
            dockPageFocusedDescendantHasFocus = dockPageFocusedDescendantHasFocus
        )
        val snapshotCapturedAt = android.os.SystemClock.elapsedRealtime()
        // Only the live readiness cache owns a cache revision. Request-scoped
        // snapshots are written to their nonce AtomicFile and must never advance or
        // replace the shared immutable cache generation.
        val snapshotCacheRevision = if (cacheOnly) {
            synchronized(navigationAcceptanceSnapshotCacheLock) {
                navigationAcceptanceSnapshotCacheRevision + 1L
            }
        } else {
            0L
        }
        val snapshot = JSONObject()
            .put("requestId", requestId)
            .put("snapshotCapturedAtElapsedRealtimeMs", snapshotCapturedAt)
            .put("snapshotCacheRevision", snapshotCacheRevision)
            .put("snapshotCacheOnly", cacheOnly)
            .put("snapshotSource", if (cacheOnly) "live-cache" else "request-scoped")
            .put("ready", false)
            .put("activity", ownerStateAtCapture?.activityName.orEmpty())
            .put("activityInstanceId", ownerStateAtCapture?.activityInstanceId ?: 0)
            .put("activityResumed", ownerStateAtCapture?.activityResumed == true)
            .put("activityInBackground", ownerStateAtCapture?.activityInBackground ?: true)
            .put("activityFinishing", ownerStateAtCapture?.activityFinishing == true)
            .put("activityDestroyed", ownerStateAtCapture?.activityDestroyed == true)
            .put("activityLifecycleGeneration", ownerStateAtCapture?.lifecycleGeneration ?: 0L)
            .put("activityOwnerStateSequence", ownerStateAtCapture?.ownerStateSequence ?: 0L)
            .put("activityOwnerStateObservedAtElapsedRealtimeMs", ownerStateAtCapture?.observedAtElapsedRealtimeMs ?: 0L)
            .put("processId", ownerStateAtCapture?.processId ?: 0)
            .put("processName", ownerStateAtCapture?.processName.orEmpty())
            .put("processInstanceId", ownerStateAtCapture?.processInstanceId.orEmpty())
            .put("activityForeground", ownerStateAtCapture?.activityForeground == true)
            .put("windowHasFocus", effectiveWindowHasFocus)
            .put("activityWindowHasFocus", ownerStateAtCapture?.activityWindowHasFocus == true)
            .put("modalWindowHasFocus", modalWindowHasFocus)
            .put("focusOwnerKind", focusOwnerKind)
            .put("focusOwnerInstanceId", focusOwnerInstanceId)
            .put("focusOwnerHasFocus", focusOwnerHasFocus)
            .put("focusOwnerHasWindowFocus", focusOwnerHasWindowFocus)
            .put("focusOwnerModalKind", focusOwnerModalKind)
            .put("modalInstanceIds", JSONArray(modalInstanceIds))
            .put("uiStateRevision", uiStateRevision)
            .put("addressInputHasFocus", addressInputHasFocus)
            .put("suggestionPopupVisible", suggestionPopupVisible)
            .put("dockPageVisible", dockPageVisible)
            .put("dockPageHostInstanceId", if (::dockPageHost.isInitialized) {
                (System.identityHashCode(dockPageHost).toLong() and 0xffffffffL).coerceAtLeast(1L)
            } else 0L)
            .put("dockPageFocusedDescendantInstanceId", dockPageFocusedDescendant?.let {
                (System.identityHashCode(it).toLong() and 0xffffffffL).coerceAtLeast(1L)
            } ?: 0L)
            .put("dockPageFocusedDescendantHasFocus", dockPageFocusedDescendantHasFocus)
            .put("webViewHasFocus", web.hasFocus())
            .put("webViewHasWindowFocus", web.hasWindowFocus())
            .put("windowCurrentFocusClass", focusedViewName)
            .put("imeVisible", imeVisible)
            .put("imeAcceptingText", imeAcceptingText)
            .put("homeSuggestionsPopupShowing", suggestionsPopupShowing)
            .put("homeSuggestionsPopupFocusable", suggestionsPopupFocusable)
            .put("privateMode", privateMode)
            .put("tabId", tab.id)
            .put("activeTabNavigationGeneration", tab.navigationGeneration)
            .put("tabCount", tabs.size)
            .put("pageKind", pageKind)
            .put("tabUrl", tab.url)
            .put("webViewUrl", webUrl)
            .put("webViewInstanceId", System.identityHashCode(web))
            .put("webViewTitle", tab.title)
            .put("webViewProgress", web.progress)
            .put("webViewVisible", web.isShown && web.visibility == View.VISIBLE)
            .put("blockedRequestCount", tab.blockedCount)
            .put("trackerBlockedCount", trackerBlockedCount(tab))
            .put("adblockEnabled", prefs.getBoolean("adblock_enabled", true))
            .put("webViewBounds", rectSnapshot(web))
            .put("webViewportBounds", webContainerRect)
            .put("toolbarHeightPx", toolbarHeightPx)
            .put("toolbarHeightDp", (toolbarHeightPx / density).toInt())
            .put("webViewportHeightPx", webViewportHeightPx)
            .put("webViewportHeightDp", (webViewportHeightPx / density).toInt())
            .put("appContentHeightPx", appContentHeightPx)
            .put("appContentHeightDp", (appContentHeightPx / density).toInt())
            .put("webViewportPercent", if (appContentHeightPx > 0) {
                (webViewportHeightPx * 100.0 / appContentHeightPx)
            } else 0.0)
            .put("webViewportTopMarginPx", viewportParams?.topMargin ?: 0)
            .put("webViewportTopMarginDp", ((viewportParams?.topMargin ?: 0) / density).toInt())
            .put("webViewportBottomMarginPx", viewportParams?.bottomMargin ?: 0)
            .put("webViewportBottomMarginDp", ((viewportParams?.bottomMargin ?: 0) / density).toInt())
            .put("toolbarBounds", rectSnapshot(toolbarRoot))
            .put("systemBottomInsetPx", systemBottomInsetPx)
            .put("systemBottomInsetDp", (systemBottomInsetPx / density).toInt())
            // Expose the 16dp clearance above the navigation area separately from
            // the physical root-edge gap (clearance + the single system inset).
            .put("toolbarBottomMarginDp", (
                BottomDockLayoutPolicy.measuredBottomClearancePx(
                    root.height, toolbarRoot.bottom, systemBottomInsetPx
                ) / density
            ).toInt())
            .put("toolbarBottomPhysicalMarginDp", ((root.height - toolbarRoot.bottom) / density).toInt())
            .put("toolbarLeftMarginDp", (toolbarRoot.left / density).toInt())
            .put("toolbarRightMarginDp", ((root.width - toolbarRoot.right) / density).toInt())
            .put("dockBackButtonBounds", rectSnapshot(backButton))
            .put("dockForwardButtonBounds", rectSnapshot(forwardButton))
            .put("dockShieldBounds", rectSnapshot(addressShield))
            .put("dockAddressBounds", rectSnapshot(addressCard))
            .put("dockReloadBounds", rectSnapshot(reloadButton))
            .put("dockTabsBounds", rectSnapshot(tabsButton))
            .put("dockMenuBounds", rectSnapshot(menuButton))
            .put("protectionPillBounds", rectSnapshot(protectionPill))
            .put("dynamicIslandWidthDp", dynamicIslandWidthDp)
            .put("dynamicIslandHeightDp", dynamicIslandHeightDp)
            .put("dynamicIslandHasCameraCutout", currentCenteredCameraCutout() != null)
            .put("chromeVisible", chromeVisible)
            .put("toolbarAlpha", toolbarRoot.alpha.toDouble())
            .put("toolbarTranslationY", toolbarRoot.translationY.toDouble())
            .put("addressVisible", addressVisible)
            .put("addressBounds", addressRect)
            .put("dockPageVisible", ::dockPageHost.isInitialized && dockPageHost.visibility == View.VISIBLE && dockPageHost.isShown)
            .put("dockPageTitle", dockPageTitle ?: "")
            .put("dockPageBounds", if (::dockPageHost.isInitialized) rectSnapshot(dockPageHost) else JSONObject())
            .put("dockPageHostClickable", ::dockPageHost.isInitialized && dockPageHost.isClickable)
            .put("dockPageHostFocusable", ::dockPageHost.isInitialized && dockPageHost.isFocusable)
            .put("dockPageHostHasFocus", ::dockPageHost.isInitialized && dockPageHost.hasFocus())
            .put("dockPageHostOwnsFocus", ::dockPageHost.isInitialized && dockPageHost.isFocused)
            .put(
                "dockPageHostFocusedDescendantClass",
                if (::dockPageHost.isInitialized) {
                    dockPageHost.findFocus()?.takeIf { it !== dockPageHost }?.javaClass?.name.orEmpty()
                } else ""
            )
            .put(
                "dockPageHostDescendantFocusabilityAfterDescendants",
                ::dockPageHost.isInitialized &&
                    dockPageHost.descendantFocusability == ViewGroup.FOCUS_AFTER_DESCENDANTS
            )
            .put("dockPageHostParentIsRoot", ::dockPageHost.isInitialized && dockPageHost.parent === root)
            .put("dockPageHostParentClass", if (::dockPageHost.isInitialized) dockPageHost.parent?.javaClass?.simpleName.orEmpty() else "")
            .put("modalKinds", JSONArray(activeModalKinds))
            .put("modalCount", activeModalKinds.size)
            .put("readyFailures", JSONArray(ownerStateCaptureFailures + ownerFocusCaptureFailures + focusOwnerCaptureFailures))
        val ownerStateStableAtCaptureEnd =
            navigationAcceptanceOwnerState === ownerStateAtCapture &&
                navigationAcceptanceUiStateRevision == uiStateRevision &&
                navigationAcceptanceActivity?.get() === this
        val finalReadinessFailures = ownerStateCaptureFailures + ownerFocusCaptureFailures +
            focusOwnerCaptureFailures +
            if (!ownerStateStableAtCaptureEnd) listOf("owner-state-changed-during-capture") else emptyList()
        snapshot.put("ready", finalReadinessFailures.isEmpty())
            .put("readyFailures", JSONArray(finalReadinessFailures))
        if (cacheOnly) {
            synchronized(navigationAcceptanceSnapshotCacheLock) {
                val previousCache = runCatching {
                    navigationAcceptanceSnapshotCache?.let { JSONObject(it) }
                }.getOrNull()
                val previousHomeDom = previousCache?.takeIf { previous ->
                    pageKind == "home" &&
                        previous.optString("pageKind") == "home" &&
                        previous.optString("processInstanceId") == NQVBApplication.processInstanceId &&
                        previous.optInt("activityInstanceId", 0) == System.identityHashCode(this) &&
                        previous.optString("tabId") == tab.id &&
                        previous.optInt("webViewInstanceId", 0) == System.identityHashCode(web) &&
                        previous.optString("webViewUrl") == webUrl
                }?.optJSONObject("homeDom")
                if (previousHomeDom != null) snapshot.put("homeDom", JSONObject(previousHomeDom.toString()))
                if (snapshot.optBoolean("ready", false) &&
                    navigationAcceptanceOwnerState === ownerStateAtCapture &&
                    navigationAcceptanceActivity?.get() === this &&
                    navigationAcceptanceUiStateRevision == uiStateRevision
                ) {
                    navigationAcceptanceSnapshotCacheRevision = snapshotCacheRevision
                    navigationAcceptanceSnapshotCache = snapshot.toString()
                    navigationAcceptanceSnapshotCacheCapturedAtElapsedRealtimeMs = snapshotCapturedAt
                } else {
                    android.util.Log.w(
                        "NQV-NavigationState",
                        "SNAPSHOT_CACHE_CAPTURE_NOT_PUBLISHED|reason=owner-or-ui-revision-changed" +
                            "|requestId=" + requestId +
                            "|revision=" + snapshotCacheRevision +
                            "|uiStateRevision=" + uiStateRevision +
                            "|currentUiStateRevision=" + navigationAcceptanceUiStateRevision +
                            "|activityInstance=" + System.identityHashCode(this)
                    )
                }
            }
        }
        val snapshotWritten = if (cacheOnly) true else persistSnapshot(snapshot, "activity")
        // Keep the readable log breadcrumb for manual diagnostics; acceptance
        // consumes the complete AtomicFile payload above, never this log line.
        if (!cacheOnly) {
            android.util.Log.i("NQV-NavigationState", "SNAPSHOT|" + requestId + "|" + snapshot)
        }

        if (pageKind == "home") {
            val homeDomScript = """
                (function(){
                  try {
                    var q=document.getElementById('q');
                    var label=document.getElementById('search-field');
                    if(!q) return JSON.stringify({
                      ready:false,reason:'home-search-input-not-found',
                      documentUrl:location.href
                    });
                    var r=q.getBoundingClientRect();
                    var style=window.getComputedStyle(q);
                    return JSON.stringify({
                      ready:true,documentUrl:location.href,
                       inputValue:q.value||'',
                       inputFocused:document.activeElement===q,
                       documentHasFocus:document.hasFocus(),
                       visibilityState:document.visibilityState||'',
                      left:r.left,top:r.top,width:r.width,height:r.height,
                      viewportWidth:window.innerWidth,viewportHeight:window.innerHeight,
                       visualViewportHeight:window.visualViewport?window.visualViewport.height:window.innerHeight,
                      dpr:window.devicePixelRatio,scrollX:window.scrollX,scrollY:window.scrollY,
                      visible:!!(r.width>0 && r.height>0 && style.display!=='none' &&
                        style.visibility!=='hidden' && Number(style.opacity)>0),
                      labelOk:!!(label && label.tagName==='LABEL' && label.htmlFor==='q' &&
                        label.getAttribute('aria-label')==='NQV Browser home search field'),
                      placeholder:q.getAttribute('placeholder')||'',
                      ariaLabel:q.getAttribute('aria-label')||'',
                      role:q.getAttribute('role')||''
                    });
                  } catch(e) {
                    return JSON.stringify({ready:false,reason:String(e)});
                  }
                })()
            """.trimIndent()
            web.evaluateJavascript(homeDomScript) { rawResult ->
                if (activeTab !== tab || tab.webView !== web || web.url != webUrl || isFinishing || isDestroyed) {
                    android.util.Log.w(
                        "NQV-NavigationState",
                        "HOME_DOM_STALE|requestId=" + requestId
                    )
                } else {
                    val jsonText = runCatching {
                        val value = org.json.JSONTokener(rawResult ?: "null").nextValue()
                        if (value is String) value else value.toString()
                    }.getOrDefault(rawResult ?: "null")
                    val homeDomSnapshot = runCatching { JSONObject(jsonText) }
                        .getOrElse {
                            JSONObject().put("ready", false).put("reason", "invalid-home-dom-json")
                        }
                    val previousHomeDomFingerprint = snapshot.optJSONObject("homeDom")?.let(::homeDomFingerprint)
                    val nextHomeDomFingerprint = homeDomFingerprint(homeDomSnapshot)
                    snapshot.put("homeDom", homeDomSnapshot)
                    var cacheRefinementUnchanged = false
                    val cacheRefinementPublished = if (cacheOnly) {
                        synchronized(navigationAcceptanceSnapshotCacheLock) {
                            val liveOwnerMatches = navigationAcceptanceActivity?.get() === this &&
                                navigationAcceptanceActivityResumed &&
                                !activityInBackground && !isFinishing && !isDestroyed
                            val liveTabMatches = activeTab === tab && tab in tabs
                            val liveWebViewMatches = tab.webView === web
                            val liveUrlMatches = web.url == webUrl
                            val sameCaptureStillOwnsCache =
                                snapshotCacheRevision > 0L &&
                                    navigationAcceptanceSnapshotCacheRevision == snapshotCacheRevision &&
                                    uiStateRevision > 0L &&
                                    navigationAcceptanceUiStateRevision == uiStateRevision &&
                                    liveOwnerMatches && liveTabMatches && liveWebViewMatches && liveUrlMatches &&
                                    !activityInBackground && !isFinishing && !isDestroyed
                            cacheRefinementUnchanged = sameCaptureStillOwnsCache &&
                                previousHomeDomFingerprint != null &&
                                previousHomeDomFingerprint == nextHomeDomFingerprint
                            val publishRefinement =
                                NavigationSnapshotHomeDomRefinementContract.mayPublishSharedCacheRefinement(
                                    cacheOnly = true,
                                    expectedCacheRevision = snapshotCacheRevision,
                                    currentCacheRevision = navigationAcceptanceSnapshotCacheRevision,
                                    expectedUiStateRevision = uiStateRevision,
                                    currentUiStateRevision = navigationAcceptanceUiStateRevision,
                                    ownerMatches = liveOwnerMatches,
                                    activeTabMatches = liveTabMatches,
                                    webViewMatches = liveWebViewMatches,
                                    pageUrlMatches = liveUrlMatches,
                                    activityForeground = !activityInBackground && !isFinishing && !isDestroyed,
                                    previousHomeDomFingerprint = previousHomeDomFingerprint,
                                    nextHomeDomFingerprint = nextHomeDomFingerprint
                                )
                            if (publishRefinement) {
                                val refinedRevision =
                                    NavigationSnapshotHomeDomRefinementContract.nextCacheRevision(
                                        navigationAcceptanceSnapshotCacheRevision,
                                        previousHomeDomFingerprint,
                                        nextHomeDomFingerprint
                                    )
                                snapshot.put("snapshotCacheRevision", refinedRevision)
                                navigationAcceptanceSnapshotCacheRevision = refinedRevision
                                navigationAcceptanceSnapshotCache = snapshot.toString()
                                navigationAcceptanceSnapshotCacheCapturedAtElapsedRealtimeMs = snapshotCapturedAt
                            }
                            publishRefinement
                        }
                    } else {
                        false
                    }
                    if (cacheOnly && cacheRefinementPublished) {
                        val readinessRepublished = persistNavigationSnapshotReadiness(
                            this,
                            snapshot,
                            "focused-cache:home-dom-refined",
                            true
                        )
                        android.util.Log.i(
                            "NQV-NavigationState",
                            "HOME_DOM_CACHE_REFINEMENT_READINESS|published=" + readinessRepublished +
                                "|revision=" + snapshot.optLong("snapshotCacheRevision", -1L) +
                                "|uiStateRevision=" + uiStateRevision +
                                "|tabId=" + tab.id +
                                "|activityInstance=" + System.identityHashCode(this)
                        )
                    } else if (cacheOnly && cacheRefinementUnchanged) {
                        android.util.Log.i(
                            "NQV-NavigationState",
                            "HOME_DOM_CACHE_REFINEMENT_UNCHANGED|revision=" + snapshotCacheRevision +
                                "|uiStateRevision=" + uiStateRevision +
                                "|tabId=" + tab.id +
                                "|fingerprint=" + nextHomeDomFingerprint.hashCode()
                        )
                    } else if (cacheOnly) {
                        android.util.Log.w(
                            "NQV-NavigationState",
                            "HOME_DOM_CACHE_REFINEMENT_SKIPPED|reason=cache-owner-tab-url-or-ui-revision-changed" +
                                "|revision=" + snapshotCacheRevision +
                                "|uiStateRevision=" + uiStateRevision +
                                "|currentUiStateRevision=" + navigationAcceptanceUiStateRevision +
                                "|tabId=" + tab.id
                        )
                    } else {
                        // Request-scoped DOM enrichment updates only that request's
                        // AtomicFile. It never mutates the shared readiness cache.
                        persistSnapshot(snapshot, "home-dom")
                    }
                    // Keep a concise breadcrumb for manual diagnostics only.
                    android.util.Log.i(
                        "NQV-NavigationState",
                        "HOME_DOM|" + requestId + "|" + jsonText
                    )
                }
            }
        }
        return snapshotWritten
    }

    /**
     * Debug-only fallback for API 35 emulator images where UiTestAutomationBridge
     * temporarily reports a null root. Native nodes come from the live View tree;
     * WebView nodes come from the currently rendered DOM, not a guessed fixture.
     * The runner still enforces the same labels, visibility, enabled/clickable
     * state, measured bounds and actual tap/navigation outcomes.
     */
    private fun emitAcceptanceUiTreeSnapshot(requestId: String) {
        if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) == 0 ||
            !::root.isInitialized || isFinishing || isDestroyed
        ) return

        val nodes = JSONArray()
        fun addNativeNode(view: View) {
            if (view.visibility != View.VISIBLE || !view.isShown) return
            val visibleRect = android.graphics.Rect()
            if (!view.getGlobalVisibleRect(visibleRect) ||
                visibleRect.width() <= 0 || visibleRect.height() <= 0
            ) return
            // getGlobalVisibleRect() is relative to this View's own window root.
            // PopupWindow content has a different root from the Activity, so its
            // coordinates must be shifted by that root's real on-screen origin
            // before the acceptance harness uses them for physical tap coordinates.
            val windowRootOnScreen = IntArray(2)
            view.rootView.getLocationOnScreen(windowRootOnScreen)
            visibleRect.offset(windowRootOnScreen[0], windowRootOnScreen[1])

            val text = (view as? TextView)?.text?.toString()?.trim().orEmpty().take(220)
            val description = view.contentDescription?.toString()?.trim().orEmpty().take(220)
            if (text.isNotBlank() || description.isNotBlank() ||
                view.isClickable || view.isFocusable || view is EditText
            ) {
                val resourceName = if (view.id != View.NO_ID) {
                    runCatching { resources.getResourceEntryName(view.id) }.getOrDefault("")
                } else ""
                val checkable = view as? android.widget.Checkable
                val scrollView = view as? ScrollView
                val scrollViewportHeight = scrollView?.let {
                    (it.height - it.paddingTop - it.paddingBottom).coerceAtLeast(0)
                } ?: 0
                val scrollMaxY = scrollView?.let {
                    ((it.getChildAt(0)?.height ?: 0) - scrollViewportHeight).coerceAtLeast(0)
                } ?: -1
                val dockLocation = IntArray(2)
                val dockTopPx = if (scrollView != null && ::toolbarRoot.isInitialized && toolbarRoot.isShown) {
                    toolbarRoot.getLocationOnScreen(dockLocation)
                    dockLocation[1]
                } else -1
                val scrollLocation = IntArray(2)
                scrollView?.getLocationOnScreen(scrollLocation)
                val scrollBottomPx = scrollView?.let { scrollLocation[1] + it.height } ?: -1
                val dockClearancePx = if (dockTopPx > 0 && scrollBottomPx > 0) {
                    dockTopPx - scrollBottomPx
                } else -1
                val navigationInsetBottomPx = scrollView?.let { measuredScroll ->
                    val insets = measuredScroll.rootView.rootWindowInsets
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                        insets?.getInsets(WindowInsets.Type.navigationBars())?.bottom ?: 0
                    } else {
                        @Suppress("DEPRECATION")
                        insets?.systemWindowInsetBottom ?: 0
                    }
                } ?: -1
                nodes.put(JSONObject()
                    .put("source", "native")
                    .put("class", view.javaClass.name)
                    .put("text", text)
                    .put("contentDescription", description)
                    .put("clickable", view.isClickable)
                    .put("enabled", view.isEnabled)
                    .put("focusable", view.isFocusable)
                    .put("checkable", checkable != null)
                    .put("checked", checkable?.isChecked ?: false)
                    .put("selected", view.isSelected)
                    .put("scrollable", view is android.widget.ScrollView ||
                        view is android.widget.HorizontalScrollView)
                    .put("viewInstanceId", System.identityHashCode(view))
                    .put("windowRootInstanceId", System.identityHashCode(view.rootView))
                    .put("scrollY", scrollView?.scrollY ?: -1)
                    .put("maxScrollY", scrollMaxY)
                    .put("scrollPaddingLeft", scrollView?.paddingLeft ?: -1)
                    .put("dockTopPx", dockTopPx)
                    .put("scrollBottomPx", scrollBottomPx)
                    .put("dockClearancePx", dockClearancePx)
                    .put("dockClearanceRequiredPx", if (scrollView != null) dp(MenuScrollLayoutPolicy.DOCK_CLEARANCE_DP) else -1)
                    .put("navigationInsetBottomPx", navigationInsetBottomPx)
                    .put("importantForAccessibility", view.importantForAccessibility)
                    .put("resourceId", resourceName)
                    .put("bounds", "[${visibleRect.left},${visibleRect.top}][${visibleRect.right},${visibleRect.bottom}]")
                )
            }
            if (view is ViewGroup && view !is WebView) {
                for (index in 0 until view.childCount) addNativeNode(view.getChildAt(index))
            }
        }
        addNativeNode(root)
        // HTML5 fullscreen and the native mini-player are attached to window.decorView,
        // outside the Activity content root above. Include only the two live, Activity-owned
        // overlay references so their real accessibility nodes and measured bounds are visible.
        fullscreenContainer?.let(::addNativeNode)
        miniPlayer?.let(::addNativeNode)
        // PopupWindow content lives in a separate Android window, not necessarily
        // under the Activity root. Include its live views explicitly so the Debug
        // fallback preserves measured, clickable suggestion rows when UIAutomator
        // cannot obtain an active root window.
        homeSuggestionsPopup?.takeIf { it.isShowing }?.contentView?.let(::addNativeNode)
        omniboxSuggestionsPopup?.takeIf { it.isShowing }?.contentView?.let(::addNativeNode)
        // Dialog windows are independent Android roots, not descendants of the Activity root.
        // Include the currently tracked, visible dialog decor views so app-owned snapshots
        // can verify the real menu/settings/history surface after UIAutomator null-root events.
        acceptanceModalDialogs.keys
            .filter { it.isShowing }
            .mapNotNull { it.window?.decorView }
            .forEach(::addNativeNode)

        // Capture the tab identity once so a delayed WebView DOM callback
        // cannot append nodes from a later tab into this request's native snapshot.
        val tab = activeTab
        val web = tab?.webView
        val file = java.io.File(cacheDir, "nqv-ui-tree-$requestId.json")
        val nativeNodeCount = nodes.length()

        fun persistSnapshot(source: String, webDomNodeCount: Int) {
            runCatching {
                // Publish a complete native View tree immediately. A slow WebView
                // evaluateJavascript callback must never suppress the real dock,
                // dialogs, menu rows or other native controls already collected.
                val atomicFile = android.util.AtomicFile(file)
                val output = atomicFile.startWrite()
                try {
                    output.write(nodes.toString().toByteArray(Charsets.UTF_8))
                    atomicFile.finishWrite(output)

                    // The UI-tree data remains a JSON array for existing visual
                    // consumers. A nonce-bound metadata sidecar binds that array to
                    // the exact resumed Activity/process that generated it.
                    val processName = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                        android.app.Application.getProcessName()
                    } else packageName
                    val metadata = JSONObject()
                        .put("requestId", requestId)
                        .put("kind", "ui-tree")
                        .put("treeFileName", file.name)
                        .put("activity", javaClass.simpleName)
                        .put("activityInstanceId", System.identityHashCode(this))
                        .put("activityResumed", navigationAcceptanceActivityResumed)
                        .put("activityForeground", !activityInBackground && !isFinishing && !isDestroyed)
                        .put("processId", android.os.Process.myPid())
                        .put("processName", processName)
                        .put("processInstanceId", NQVBApplication.processInstanceId)
                        .put("nativeNodes", nativeNodeCount)
                        .put("webDomNodes", webDomNodeCount)
                        .put("nodeCount", nodes.length())
                        .put("source", source)
                    val metadataFile = java.io.File(cacheDir, "nqv-ui-tree-meta-$requestId.json")
                    val metadataAtomic = android.util.AtomicFile(metadataFile)
                    val metadataOutput = metadataAtomic.startWrite()
                    try {
                        metadataOutput.write(metadata.toString().toByteArray(Charsets.UTF_8))
                        metadataAtomic.finishWrite(metadataOutput)
                    } catch (metadataError: Throwable) {
                        metadataAtomic.failWrite(metadataOutput)
                        throw metadataError
                    }
                    android.util.Log.i(
                        "NQV-ViewSnapshot",
                        "UI_TREE_FILE_WRITTEN|id=$requestId|path=${file.name}|bytes=${file.length()}|" +
                            "metadata=${metadataFile.name}|metadataBytes=${metadataFile.length()}|" +
                            "nativeNodes=$nativeNodeCount|webDomNodes=$webDomNodeCount|" +
                            "pid=${android.os.Process.myPid()}|activity=${javaClass.simpleName}|" +
                            "instance=${System.identityHashCode(this)}|stage=$source"
                    )
                } catch (error: Throwable) {
                    atomicFile.failWrite(output)
                    throw error
                }
                if (source == "native+webdom") {
                    android.util.Log.i(
                        "NQV-ViewSnapshot",
                        "UI_TREE_READY|id=$requestId|file=${file.name}|nodes=${nodes.length()}|source=native+webdom|nativeNodes=$nativeNodeCount|webDomNodes=$webDomNodeCount"
                    )
                } else {
                    android.util.Log.i(
                        "NQV-ViewSnapshot",
                        "UI_TREE_NATIVE_READY|id=$requestId|file=${file.name}|nodes=$nativeNodeCount|source=native"
                    )
                }
            }.onFailure { error ->
                val diagnostic = JSONObject()
                    .put("requestId", requestId)
                    .put("kind", "write-failed")
                    .put("stage", source)
                    .put("errorClass", error.javaClass.name)
                    .put("error", error.message ?: "")
                    .put("nativeNodes", nativeNodeCount)
                    .put("pid", android.os.Process.myPid())
                    .put("activity", javaClass.simpleName)
                    .put("activityInstanceId", System.identityHashCode(this))
                runCatching {
                    val errorFile = java.io.File(cacheDir, "nqv-ui-tree-error-$requestId.json")
                    val errorAtomic = android.util.AtomicFile(errorFile)
                    val errorOutput = errorAtomic.startWrite()
                    try {
                        errorOutput.write(diagnostic.toString().toByteArray(Charsets.UTF_8))
                        errorAtomic.finishWrite(errorOutput)
                    } catch (writeError: Throwable) {
                        errorAtomic.failWrite(errorOutput)
                        throw writeError
                    }
                }
                android.util.Log.e("NQV-ViewSnapshot", "UI_TREE_WRITE_FAILED|id=$requestId|source=$source", error)
            }
        }

        // The native tree is authoritative and available synchronously on this
        // Activity's UI thread. The WebView DOM is an enrichment, never a gate.
        persistSnapshot(source = "native", webDomNodeCount = 0)

        if (web == null) {
            return
        }
        val script = """
            (function(){
              try{
                var output=[];
                var selector='button,a,input,label,textarea,select,img[alt],[role],[aria-label],[contenteditable="true"],h1,h2,h3,h4,p';
                Array.prototype.forEach.call(document.querySelectorAll(selector),function(el){
                  if(output.length>=500)return;
                  var r=el.getBoundingClientRect(),s=window.getComputedStyle(el);
                  var left=Math.max(0,r.left),top=Math.max(0,r.top);
                  var right=Math.min(window.innerWidth,r.right),bottom=Math.min(window.innerHeight,r.bottom);
                  var visible=right>left&&bottom>top&&s.display!=='none'&&s.visibility!=='hidden'&&Number(s.opacity)>0;
                  if(!visible)return;
                  var tag=(el.tagName||'').toLowerCase();
                  var text=(tag==='input'||tag==='textarea')?(el.value||''):(el.innerText||el.textContent||'');
                  text=String(text).replace(/\s+/g,' ').trim().slice(0,220);
                  var description=String(el.getAttribute('aria-label')||(tag==='img'?el.getAttribute('alt'):'')||el.title||'').trim().slice(0,220);
                  var role=String(el.getAttribute('role')||tag);
                  var labelTarget=tag==='label'&&!!(el.htmlFor&&document.getElementById(el.htmlFor));
                  var clickable=/^(button|a|input|textarea|select)$/.test(tag)||role==='button'||labelTarget;
                  if(!text&&!description&&!clickable)return;
                  output.push({
                    tag:tag,text:text,description:description,role:role,
                    clickable:clickable,enabled:!(!!el.disabled||el.getAttribute('aria-disabled')==='true'),
                    focusable:el.tabIndex>=0,checkable:/^(checkbox|radio)$/.test(el.type||''),
                    checked:!!el.checked,selected:!!el.selected,
                    scrollable:(s.overflowY==='auto'||s.overflowY==='scroll'),
                    resourceId:String(el.id||'').slice(0,120),
                    bounds:{left:left,top:top,right:right,bottom:bottom}
                  });
                });
                return JSON.stringify(output);
              }catch(error){return JSON.stringify({error:String(error)});}
            })()
        """.trimIndent()
        web.evaluateJavascript(script) { raw ->
            val decoded = runCatching {
                val value = org.json.JSONTokener(raw ?: "null").nextValue()
                if (value is String) value else null
            }.getOrNull()
            val parsed = runCatching { JSONArray(decoded ?: "[]") }.getOrNull()
            if (parsed == null) {
                android.util.Log.w(
                    "NQV-ViewSnapshot",
                    "WEB_DOM_SNAPSHOT_INVALID|id=$requestId|nativeNodes=$nativeNodeCount|raw=${raw.orEmpty().take(400)}"
                )
            } else if (activeTab !== tab || activeTab?.webView !== web || isFinishing || isDestroyed) {
                android.util.Log.w(
                    "NQV-ViewSnapshot",
                    "WEB_DOM_SNAPSHOT_STALE|id=$requestId|nativeNodes=$nativeNodeCount|domNodes=${parsed.length()}"
                )
            } else {
                val location = IntArray(2)
                web.getLocationOnScreen(location)
                val scale = web.scale.coerceAtLeast(0.1f)
                var appendedDomNodes = 0
                for (index in 0 until parsed.length()) {
                    val item = parsed.optJSONObject(index) ?: continue
                    val rect = item.optJSONObject("bounds") ?: continue
                    val left = location[0] + (rect.optDouble("left") * scale).toInt()
                    val top = location[1] + (rect.optDouble("top") * scale).toInt()
                    val right = location[0] + (rect.optDouble("right") * scale).toInt()
                    val bottom = location[1] + (rect.optDouble("bottom") * scale).toInt()
                    if (right <= left || bottom <= top) continue
                    nodes.put(JSONObject()
                        .put("source", "web-dom")
                        .put("class", "android.webkit.WebView." + item.optString("tag", "node"))
                        .put("text", item.optString("text"))
                        .put("contentDescription", item.optString("description"))
                        .put("clickable", item.optBoolean("clickable"))
                        .put("enabled", item.optBoolean("enabled", true))
                        .put("focusable", item.optBoolean("focusable"))
                        .put("checkable", item.optBoolean("checkable"))
                        .put("checked", item.optBoolean("checked"))
                        .put("selected", item.optBoolean("selected"))
                        .put("scrollable", item.optBoolean("scrollable"))
                        .put("importantForAccessibility", View.IMPORTANT_FOR_ACCESSIBILITY_YES)
                        .put("resourceId", item.optString("resourceId"))
                        .put("role", item.optString("role"))
                        .put("bounds", "[$left,$top][$right,$bottom]")
                    )
                    appendedDomNodes++
                }
                if (appendedDomNodes > 0) {
                    persistSnapshot(source = "native+webdom", webDomNodeCount = appendedDomNodes)
                } else {
                    android.util.Log.w(
                        "NQV-ViewSnapshot",
                        "WEB_DOM_SNAPSHOT_EMPTY|id=$requestId|nativeNodes=$nativeNodeCount"
                    )
                }
            }
        }
    }

    private fun buildInterface() {
        darkGlassEnabled = prefs.getBoolean("dark_glass_enabled", false)
        root = FrameLayout(this).apply {
            background = NqvMeshBackdropDrawable(darkGlassEnabled)
            clipChildren = false
            clipToPadding = false
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            root.setOnApplyWindowInsetsListener { view, insets ->
                val topInset: Int
                val bottomInset: Int
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                    val bars = insets.getInsets(WindowInsets.Type.systemBars())
                    topInset = bars.top
                    bottomInset = bars.bottom
                } else {
                    @Suppress("DEPRECATION")
                    run {
                        topInset = insets.systemWindowInsetTop
                        bottomInset = insets.systemWindowInsetBottom
                    }
                }
                systemBottomInsetPx = bottomInset
                val centeredCutout = centeredCutoutRect(insets.displayCutout)
                // The browser page is edge-to-edge. System insets are applied
                // to floating chrome, never as padding on the WebView's parent.
                view.setPadding(0, 0, 0, 0)
                view.post {
                    applyDynamicIslandLayout(centeredCutout, insets.displayCutout?.safeInsetTop ?: 0)
                    scheduleNavigationAcceptanceSnapshotCacheRefreshAfterFocus(
                        "window-insets-focus-owner", activityResumeGeneration,
                        advanceUiStateRevision = false,
                        publishPendingReadiness = false
                    )
                }
                insets
            }
        } else {
            root.setPadding(0, 0, 0, 0)
        }
        setContentView(root)
        root.requestApplyInsets()

        webContainer = FrameLayout(this).apply {
            background = roundedBackground(
                if (darkGlassEnabled) Color.rgb(12, 19, 35) else Color.WHITE,
                if (darkGlassEnabled) Color.rgb(54, 65, 89) else Color.rgb(231, 236, 232),
                12
            )
            outlineProvider = object : ViewOutlineProvider() {
                override fun getOutline(view: View, outline: android.graphics.Outline) {
                    outline.setRoundRect(0, 0, view.width, view.height, dp(12).toFloat())
                }
            }
            clipToOutline = true
            clipChildren = true
            clipToPadding = true
            overScrollMode = View.OVER_SCROLL_NEVER
            elevation = dp(1).toFloat()
        }
        root.addView(webContainer, FrameLayout.LayoutParams(-1, -1).apply {
            // The always-visible protection island reserves only a small top lane.
            // The floating bottom dock reserves space only while it is visible.
            setMargins(0, 0, 0, 0)
        })

        // Real browser pages sit between WebView content and the always-visible dock.
        dockPageHost = FrameLayout(this).apply {
            visibility = View.GONE
            // Dynamic page host is a passive Activity-root container, never a
            // clickable/focusable target. Real content descendants own touch and focus.
            // LiquidTouchStyler is installed while this frame is empty; keeping the
            // container passive also prevents it becoming an atomic glass click target.
            isClickable = DockPageHostInteractionPolicy.HOST_CLICKABLE
            isFocusable = DockPageHostInteractionPolicy.HOST_FOCUSABLE
            isFocusableInTouchMode = DockPageHostInteractionPolicy.HOST_FOCUSABLE_IN_TOUCH_MODE
            descendantFocusability = ViewGroup.FOCUS_AFTER_DESCENDANTS
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_YES
            clipChildren = false
            clipToPadding = false
            elevation = dp(6).toFloat()
            contentDescription = "NQV Browser · Màn hình phụ"
            background = NqvMeshBackdropDrawable(darkGlassEnabled)
        }
        root.addView(dockPageHost, FrameLayout.LayoutParams(-1, -1).apply {
            bottomMargin = BottomDockLayoutPolicy.pageHostBottomMarginPx(
                resources.displayMetrics.density, systemBottomInsetPx
            )
        })
        progressBar = ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal).apply {
            max = 100
            progress = 0
            progressTintList = android.content.res.ColorStateList.valueOf(accent)
            progressBackgroundTintList = android.content.res.ColorStateList.valueOf(Color.TRANSPARENT)
            visibility = View.GONE
        }

        toolbarRoot = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            background = NqvDockGlassDrawable(resources.displayMetrics.density, darkGlassEnabled)
            elevation = dp(20).toFloat()
            translationZ = dp(3).toFloat()
            outlineProvider = object : ViewOutlineProvider() {
                override fun getOutline(view: View, outline: android.graphics.Outline) {
                    outline.setRoundRect(0, 0, view.width, view.height, dp(BottomDockLayoutPolicy.RADIUS_DP).toFloat())
                }
            }
            clipToOutline = false
            setPadding(0, 0, 0, 0)
            clipChildren = false
            clipToPadding = false
        }

        fun makeDockButton(icon: Int, label: String, onClick: () -> Unit): FrameLayout =
            FrameLayout(this).apply {
                isClickable = true
                isFocusable = true
                importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_YES
                minimumWidth = dp(BottomDockLayoutPolicy.BUTTON_DP)
                minimumHeight = dp(BottomDockLayoutPolicy.BUTTON_DP)
                contentDescription = label
                background = glassBackground(22f, false)
                addView(ImageView(this@MainActivity).apply {
                    setImageResource(icon)
                    imageTintList = android.content.res.ColorStateList.valueOf(
                        if (darkGlassEnabled) Color.WHITE else Color.rgb(45, 65, 53)
                    )
                    scaleType = ImageView.ScaleType.FIT_CENTER
                }, FrameLayout.LayoutParams(dp(BottomDockLayoutPolicy.ICON_DP), dp(BottomDockLayoutPolicy.ICON_DP), Gravity.CENTER))
                setOnClickListener { onClick() }
            }

        backButton = makeDockButton(R.drawable.ic_menu_back, "Quay lại") {
            if (!closeDockPage()) {
                activeTab?.let { tab ->
                    if (tab.webView.canGoBack()) {
                        prepareForHistoryNavigation(tab)
                        tab.webView.goBack()
                    }
                }
            }
        }
        forwardButton = makeDockButton(R.drawable.ic_menu_forward, "Tiến tới") {
            activeTab?.let { tab ->
                if (tab.webView.canGoForward()) {
                    prepareForHistoryNavigation(tab)
                    tab.webView.goForward()
                }
            }
        }
        addressShield = FrameLayout(this).apply {
            isClickable = true
            isFocusable = true
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_YES
            minimumWidth = dp(BottomDockLayoutPolicy.BUTTON_DP)
            minimumHeight = dp(BottomDockLayoutPolicy.BUTTON_DP)
            contentDescription = "Khiên bảo vệ NQV"
            background = glassBackground(22f, false)
            addView(ImageView(this@MainActivity).apply {
                setImageResource(R.drawable.nqv_adblock_shield)
                scaleType = ImageView.ScaleType.FIT_CENTER
                imageTintList = android.content.res.ColorStateList.valueOf(Color.rgb(52, 199, 89))
            }, FrameLayout.LayoutParams(dp(24), dp(24), Gravity.CENTER))
            addView(View(this@MainActivity).apply {
                background = android.graphics.drawable.GradientDrawable().apply {
                    shape = android.graphics.drawable.GradientDrawable.OVAL
                    setColor(Color.rgb(52, 199, 89))
                    setStroke(dp(1), Color.WHITE)
                }
            }, FrameLayout.LayoutParams(dp(8), dp(8), Gravity.TOP or Gravity.END).apply {
                topMargin = dp(7); marginEnd = dp(7)
            })
            setOnClickListener { showProtectionPanel() }
        }

        fun dockButtonLayoutParams() = LinearLayout.LayoutParams(dp(48), dp(48))
        backButton.tag = BottomDockLayoutPolicy.SLOT_BACK
        forwardButton.tag = BottomDockLayoutPolicy.SLOT_FORWARD
        addressShield.tag = BottomDockLayoutPolicy.SLOT_SHIELD
        toolbarRoot.addView(backButton, dockButtonLayoutParams())
        toolbarRoot.addView(forwardButton, dockButtonLayoutParams())
        toolbarRoot.addView(addressShield, dockButtonLayoutParams())

        addressCard = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            background = roundedBackground(
                if (darkGlassEnabled) Color.argb(130, 28, 34, 52) else Color.argb(225, 255, 255, 255),
                Color.argb(215, 255, 255, 255),
                24
            )
            setPadding(dp(3), 0, dp(3), 0)
            minimumHeight = dp(40)
            minimumWidth = dp(BottomDockLayoutPolicy.MIN_ADDRESS_WIDTH_DP)
        }

        blockStatus = TextView(this).apply {
            text = "0"
            textSize = 9f
            typeface = Typeface.create("sans-serif-medium", Typeface.BOLD)
            setTextColor(Color.rgb(7, 126, 69))
            gravity = Gravity.CENTER
            includeFontPadding = false
            background = roundedBackground(Color.rgb(235, 247, 239), Color.rgb(210, 233, 217), 14)
            setPadding(dp(2), 0, dp(2), 0)
            minimumHeight = dp(30)
            isClickable = true
            isFocusable = true
            contentDescription = "Số yêu cầu bị chặn trên trang. Chạm để xem khiên NQV."
            setOnClickListener { showBlockedRequests() }
        }
        // The address capsule contains only a single-line URL/search field.
        addressInput = EditText(this).apply {
            hint = "Tìm kiếm / địa chỉ"
            setHintTextColor(if (darkGlassEnabled) Color.rgb(184, 194, 214) else textSecondary)
            setTextColor(if (darkGlassEnabled) Color.WHITE else Color.rgb(32, 33, 36))
            textSize = 14f
            setSingleLine(true)
            ellipsize = TextUtils.TruncateAt.END
            imeOptions = EditorInfo.IME_ACTION_GO
            inputType = android.text.InputType.TYPE_CLASS_TEXT or android.text.InputType.TYPE_TEXT_VARIATION_URI
            background = null
            setPadding(dp(8), 0, dp(8), 0)
            includeFontPadding = false
            setSelectAllOnFocus(true)
            contentDescription = "Thanh địa chỉ và tìm kiếm"
            minimumWidth = dp(36)
            setOnEditorActionListener { _, actionId, event ->
                val enter = event?.keyCode == KeyEvent.KEYCODE_ENTER
                if (actionId == EditorInfo.IME_ACTION_GO || actionId == EditorInfo.IME_ACTION_DONE || enter) {
                    submitAddressFromOmnibox(text?.toString().orEmpty())
                    true
                } else false
            }
            setOnKeyListener { _, keyCode, event ->
                if (keyCode == KeyEvent.KEYCODE_ENTER && event?.action == KeyEvent.ACTION_UP) {
                    hideOmniboxSuggestions()
                    submitAddressFromOmnibox(text?.toString().orEmpty())
                    true
                } else false
            }
            addTextChangedListener(object : TextWatcher {
                override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) = Unit
                override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) {
                    if (hasFocus()) scheduleGoogleSuggestions(s?.toString().orEmpty())
                }
                override fun afterTextChanged(s: Editable?) = Unit
            })
        }
        val addressOverlay = FrameLayout(this).apply {
            addView(addressInput, FrameLayout.LayoutParams(-1, dp(BottomDockLayoutPolicy.ADDRESS_HEIGHT_DP), Gravity.CENTER))
        }
        addressCard.background = glassBackground(21f, true)
        addressCard.addView(addressOverlay, LinearLayout.LayoutParams(-1, dp(44)))
        addressCard.tag = BottomDockLayoutPolicy.SLOT_ADDRESS
        toolbarRoot.addView(addressCard, LinearLayout.LayoutParams(0, dp(44), 1f))
        reloadButton = makeDockButton(R.drawable.ic_menu_refresh, "Tải lại trang") {
            activeTab?.webView?.reload()
        }
        reloadButton.tag = BottomDockLayoutPolicy.SLOT_RELOAD
        toolbarRoot.addView(reloadButton, dockButtonLayoutParams())

        tabsButton = FrameLayout(this).apply {
            isClickable = true
            isFocusable = true
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_YES
            minimumHeight = dp(44)
            background = glassBackground(18f, false)
            contentDescription = "Mở trình quản lý tab. Hiện có 1 tab."
            addView(ImageView(this@MainActivity).apply {
                setImageResource(R.drawable.nqv_nav_tabs)
                imageTintList = android.content.res.ColorStateList.valueOf(
                    if (darkGlassEnabled) Color.WHITE else Color.rgb(48, 67, 55)
                )
                scaleType = ImageView.ScaleType.FIT_CENTER
            }, FrameLayout.LayoutParams(dp(28), dp(28), Gravity.CENTER))
            tabsStatus = TextView(this@MainActivity).apply {
                text = "1"
                textSize = 8f
                gravity = Gravity.CENTER
                typeface = Typeface.create("sans-serif-medium", Typeface.BOLD)
                setTextColor(if (darkGlassEnabled) Color.WHITE else Color.rgb(41, 60, 48))
                includeFontPadding = false
                background = roundedBackground(
                    if (darkGlassEnabled) Color.rgb(54, 64, 86) else Color.WHITE,
                    Color.argb(210, 255, 255, 255),
                    8
                )
            }
            addView(tabsStatus, FrameLayout.LayoutParams(dp(18), dp(15), Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL).apply {
                bottomMargin = dp(1)
            })
            setOnClickListener { showTabsDialog() }
        }
        tabsButton.tag = BottomDockLayoutPolicy.SLOT_TABS
        toolbarRoot.addView(tabsButton, dockButtonLayoutParams())
        menuButton = makeDockButton(R.drawable.nqv_nav_menu, "Menu NQV Browser") {
            showMoreMenu(toolbarRoot)
        }
        menuButton.tag = BottomDockLayoutPolicy.SLOT_MENU
        toolbarRoot.addView(menuButton, dockButtonLayoutParams())
        val actualDockOrder = (0 until toolbarRoot.childCount).mapNotNull { index ->
            toolbarRoot.getChildAt(index).tag as? String
        }
        check(BottomDockLayoutPolicy.hasApprovedSlotOrder(actualDockOrder)) {
            "Bottom dock slot order changed: " + actualDockOrder
        }
        android.util.Log.i("NQV-Dock", "DOCK_SLOT_ORDER|slots=" + actualDockOrder.joinToString(","))

        // The WebView remains edge-to-edge behind the fixed 64dp capsule.
        // Page content receives an end-of-document inset; the app viewport stays full bleed.
        root.addView(toolbarRoot, FrameLayout.LayoutParams(-1, dp(BottomDockLayoutPolicy.HEIGHT_DP), Gravity.BOTTOM).apply {
            leftMargin = dp(BottomDockLayoutPolicy.EDGE_DP)
            rightMargin = dp(BottomDockLayoutPolicy.EDGE_DP)
            bottomMargin = BottomDockLayoutPolicy.bottomMarginPx(
                resources.displayMetrics.density, systemBottomInsetPx
            )
        })

        protectionPill = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            background = GradientDrawable().apply {
                setColor(Color.argb(238, 15, 18, 28))
                cornerRadius = dp(20).toFloat()
                setStroke(dp(1), Color.argb(100, 255, 255, 255))
            }
            elevation = dp(8).toFloat()
            setPadding(dp(10), 0, dp(10), 0)
            isClickable = true
            isFocusable = true
            contentDescription = "Khiên NQV Đang Hoạt Động"
            setOnClickListener { showBlockedRequests() }
        }
        protectionText = TextView(this).apply {
            text = "●  Khiên Bật"
            textSize = 10.5f
            typeface = Typeface.create("sans-serif-medium", Typeface.BOLD)
            setTextColor(Color.WHITE)
            includeFontPadding = false
        }
        protectionCount = TextView(this).apply {
            text = "0"
            textSize = 10.5f
            typeface = Typeface.create("sans-serif-medium", Typeface.BOLD)
            setTextColor(Color.rgb(134, 239, 172))
            includeFontPadding = false
            setPadding(dp(5), 0, 0, 0)
        }
        protectionPill.addView(ImageView(this).apply {
            setImageResource(R.drawable.nqv_logo)
            scaleType = ImageView.ScaleType.FIT_CENTER
            contentDescription = "Logo NQV Browser"
            isClickable = true
            isFocusable = true
            setOnClickListener { createTab() }
        }, LinearLayout.LayoutParams(dp(18), dp(18)).apply { marginEnd = dp(5) })
        protectionPill.addView(protectionText)
        protectionPill.addView(protectionCount)
        protectionPill.visibility = View.GONE // top Dynamic Island removed

        themeToggle = TextView(this).apply {
            text = if (darkGlassEnabled) "☀" else "☾"
            textSize = 19f
            gravity = Gravity.CENTER
            setTextColor(if (darkGlassEnabled) Color.WHITE else Color.rgb(65, 77, 111))
            background = glassBackground(20f, true)
            isClickable = false
            isFocusable = false
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
        }
        // Give accessibility and touch automation one full-size native target.
        // The glyph's text bounds were smaller than the actual 38dp control and
        // could resolve to a narrow hit region on edge-to-edge emulator layouts.
        themeToggleHitTarget = FrameLayout(this).apply {
            contentDescription = if (darkGlassEnabled) "Chuyển sang Kính Sáng" else "Chuyển sang Kính Tối"
            isClickable = true
            isFocusable = true
            setOnClickListener {
                android.util.Log.i("NQV-Theme", "TOGGLE_TAPPED darkBefore=$darkGlassEnabled")
                toggleDarkGlassTheme()
            }
            addView(themeToggle, FrameLayout.LayoutParams(dp(48), dp(48), Gravity.CENTER))
            elevation = dp(16).toFloat()
        }
        themeToggleHitTarget.visibility = View.GONE // theme control moved to Settings
        applyDynamicIslandLayout()
        // Apply the persisted palette before the first menu/sheet is created so
        // Kính Tối never opens with the stale light-mode text palette.
        applyNativeGlassTheme()
        // Wait for attachment so isHardwareAccelerated reflects the real window renderer.
        root.post {
            if (!isFinishing && !isDestroyed && root.isAttachedToWindow) {
                installDockGlassLens()
                NqvLiquidTouchStyler.install(root, nativeSurfaceLimit = 10)
            }
        }
    }


    private fun migratePreferenceDefaults() {
        // Missing means the user has never chosen a value. Migrate that implicit
        // 2.0.1 OFF default to ON, but preserve an explicitly saved false.
        val hasSavedChoice = prefs.contains("background_playback_enabled")
        val savedChoice = prefs.getBoolean("background_playback_enabled", false)
        val enabled = BackgroundPlaybackPreference.initialEnabled(hasSavedChoice, savedChoice)
        if (!hasSavedChoice) {
            prefs.edit().putBoolean("background_playback_enabled", enabled).apply()
            android.util.Log.i("NQV-MediaPlayback", "BACKGROUND_PLAYBACK_DEFAULT_ENABLED_MIGRATED enabled=true")
        } else {
            android.util.Log.i("NQV-MediaPlayback", "BACKGROUND_PLAYBACK_SAVED_CHOICE_RESTORED enabled=${enabled}")
        }
    }

    private fun backgroundPlaybackEnabled(): Boolean =
        BackgroundPlaybackPreference.initialEnabled(
            prefs.contains("background_playback_enabled"),
            prefs.getBoolean("background_playback_enabled", false)
        )

    /**
     * Public WebView bridge: WebView's reflection-based JS bridge must expose
     * methods on a public class. Keep this class public (not an anonymous object).
     */
    inner class VideoToolbarPreferenceBridge(private val tabId: String) {
        @android.webkit.JavascriptInterface
        fun persistHidden(hidden: Boolean, pageOrigin: String): Boolean {
            val uri = Uri.parse(pageOrigin)
            val normalizedOrigin = buildString {
                append(uri.scheme.orEmpty().lowercase(Locale.ROOT))
                append("://")
                append(uri.host.orEmpty().lowercase(Locale.ROOT))
                if (uri.port != -1) append(":").append(uri.port)
            }
            if (normalizedOrigin == "://" || uri.path.orEmpty().isNotEmpty()) return false
            val digest = java.security.MessageDigest.getInstance("SHA-256")
                .digest(normalizedOrigin.toByteArray(Charsets.UTF_8))
                .joinToString("") { "%02x".format(it) }
            val key = "video_toolbar_hidden_${tabId}_$digest"
            val committed = prefs.edit().putBoolean(key, hidden).commit()
            val readBack = prefs.getBoolean(key, !hidden)
            android.util.Log.i(
                "NQV-VideoTools",
                "NATIVE_PREF_WRITE|tab=${tabId.take(8)}|origin=$normalizedOrigin|hidden=$hidden|commit=$committed|readback=$readBack"
            )
            return committed && readBack == hidden
        }
    }

    private fun videoToolbarPreferenceIdentity(tab: BrowserTab, pageUrl: String): Pair<String, String> {
        val uri = Uri.parse(pageUrl)
        val origin = buildString {
            append(uri.scheme.orEmpty().lowercase(Locale.ROOT))
            append("://")
            append(uri.host.orEmpty().lowercase(Locale.ROOT))
            if (uri.port != -1) append(":").append(uri.port)
        }
        val digest = java.security.MessageDigest.getInstance("SHA-256")
            .digest(origin.toByteArray(Charsets.UTF_8))
            .joinToString("") { "%02x".format(it) }
        return origin to "video_toolbar_hidden_${tab.id}_$digest"
    }

    private fun createTab(initialUrl: String? = null) {
        requireMainLooper("createTab/WebView constructor")
        val continueTab = activeTab?.takeIf { !privateMode && !it.privateMode && it.url.startsWith("http", true) && !isInternalStart(it.url) }
        val webView = NqvMediaWebView(this).apply {
            // A reordered PrivateActivity may resume without Android restoring
            // descendant focus. Keep the active browser surface focusable.
            isFocusable = true
            isFocusableInTouchMode = true
        }
        if (privateMode && (applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
            webView.addOnAttachStateChangeListener(object : View.OnAttachStateChangeListener {
                override fun onViewAttachedToWindow(view: View) {
                    schedulePrivateNavigationSnapshotFocusRecovery(
                        "active-webview-attached", activityResumeGeneration
                    )
                }
                override fun onViewDetachedFromWindow(view: View) {
                    recordPrivateSnapshotFocusEvidence(
                        "active-webview-detached", "webview-attach-state",
                        "tabViewIdentity=" + System.identityHashCode(view)
                    )
                }
            })
            webView.setOnFocusChangeListener { view, hasFocus ->
                recordPrivateSnapshotFocusEvidence(
                    if (hasFocus) "webview-focus-gained" else "webview-focus-lost",
                    "webview-focus-change",
                    "hasFocus=" + hasFocus + ";hasWindowFocus=" + view.hasWindowFocus()
                )
                if (hasFocus && navigationAcceptanceWindowHasFocus) {
                    scheduleNavigationAcceptanceSnapshotCacheRefreshAfterFocus(
                        "private-webview-focus-change", activityResumeGeneration
                    )
                }
            }
        }
        if (dockGlassLens != null) webView.setLayerType(View.LAYER_TYPE_HARDWARE, null)
        val tab = BrowserTab(UUID.randomUUID().toString(), webView, privateMode)
        // Register before the first navigation: Android injects JavaScript interfaces
        // into a document at page creation, not retroactively into an already-loaded page.
        webView.addJavascriptInterface(VideoToolbarPreferenceBridge(tab.id), "__nqvVideoToolbarNative")
        tabs.add(tab)
        webContainer.addView(webView, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ))
        if (progressBar.parent == null) {
            webContainer.addView(progressBar, FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, dp(3), Gravity.TOP
            ))
        }
        progressBar.bringToFront()
        configureWebView(tab)
        if (!privateMode && mediaPlaybackTab == null) MediaPlaybackService.setActiveWebView(webView)
        switchTo(tab)
        if (!initialUrl.isNullOrBlank()) navigate(initialUrl) else showStartPage(tab, continueTab)
    }


    /**
     * Deterministic, offline-only QA fixture. This route exists only in debuggable builds;
     * release builds never intercept this reserved hostname and keep normal HTTPS handling.
     */
    private fun isDebugAcceptanceDownload(uri: Uri): Boolean =
        (applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0 &&
            uri.scheme?.equals("https", ignoreCase = true) == true &&
            uri.host.equals("nqv-fixture.test", ignoreCase = true) &&
            uri.path == "/download-test.txt"

    private fun debugAcceptanceFixture(request: WebResourceRequest): WebResourceResponse? {
        if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) == 0) {
            return null
        }
        val uri = request.url
        if (!uri.scheme.equals("https", ignoreCase = true) ||
            !uri.host.equals("nqv-fixture.test", ignoreCase = true)
        ) return null

        val debuggable = (applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0
        android.util.Log.i("NQV-AcceptanceFixture", "INTERCEPT url=$uri debug=$debuggable")
        val asset = when (uri.path) {
            "/", "/browser-fixture.html" -> "nqv-browser-fixture.html" to "text/html"
            "/youtube-embed-test.html" -> "nqv-youtube-embed-test.html" to "text/html"
            "/youtube-ad-watchdog-test.html" -> "nqv-youtube-ad-watchdog-test.html" to "text/html"
            "/translation-test.html" -> "nqv-translation-test.html" to "text/html"
            "/mini-player-test.mp4" -> "nqv-mini-player-test.mp4" to "video/mp4"
            else -> return WebResourceResponse(
                "text/plain",
                "UTF-8",
                404,
                "Not Found",
                mapOf("Cache-Control" to "no-store"),
                ByteArrayInputStream("Not found".toByteArray(Charsets.UTF_8))
            )
        }
        android.util.Log.i("NQV-AcceptanceFixture", "SERVE asset=${asset.first} mime=${asset.second}")
        return runCatching {
            WebResourceResponse(
                asset.second,
                if (asset.second == "text/html") "UTF-8" else null,
                200,
                "OK",
                mapOf("Cache-Control" to "no-store", "X-Content-Type-Options" to "nosniff"),
                assets.open(asset.first)
            )
        }.onFailure {
            android.util.Log.e("NQV-AcceptanceFixture", "Unable to open debug fixture asset", it)
        }.getOrNull()
    }

    private fun isStaleInternalStartNavigation(tab: BrowserTab, url: String): Boolean {
        val requestedUrl = tab.lastExplicitNavigationUrl ?: return false
        return isInternalStart(url) &&
            !isInternalStart(requestedUrl) &&
            tab.navigationGeneration > tab.startPageNavigationGeneration
    }

    /**
     * A start-page document can still report a main-frame callback after an explicit
     * address/search navigation was requested. The explicit destination owns that tab:
     * discard the stale internal callback and reissue the real destination once.
     */
    private fun recoverStaleInternalStartNavigation(
        tab: BrowserTab,
        view: WebView,
        url: String,
        source: String
    ): Boolean {
        if (!isStaleInternalStartNavigation(tab, url)) return false
        val target = tab.lastExplicitNavigationUrl ?: return false
        val generation = tab.navigationGeneration
        android.util.Log.w(
            "NQV-Navigation",
            "STALE_HOME_NAVIGATION_RECOVERED|source=$source|tabId=${tab.id}|" +
                "generation=$generation|staleUrl=${Uri.encode(url)}|target=${Uri.encode(target)}"
        )
        view.stopLoading()
        if (tab.recoveredStartNavigationGeneration != generation) {
            tab.recoveredStartNavigationGeneration = generation
            uiHandler.post {
                if (!isFinishing && !isDestroyed && tab in tabs &&
                    tab.navigationGeneration == generation &&
                    tab.lastExplicitNavigationUrl == target
                ) {
                    android.util.Log.i(
                        "NQV-Navigation",
                        "STALE_HOME_NAVIGATION_REISSUE|tabId=${tab.id}|generation=$generation|" +
                            "target=${Uri.encode(target)}"
                    )
                    applyDesktopSiteForUrl(view, target)
                    view.loadUrl(target)
                }
            }
        }
        return true
    }

    private fun prepareForHistoryNavigation(tab: BrowserTab) {
        // Back/Forward is an explicit user action and may legitimately return to a
        // prior history entry. Release the start-page guard for that history traversal.
        tab.navigationGeneration += 1L
        tab.startPageNavigationGeneration = tab.navigationGeneration
        tab.lastExplicitNavigationUrl = null
        tab.recoveredStartNavigationGeneration = -1L
    }

    @Suppress("SetJavaScriptEnabled")
    private fun configureWebView(tab: BrowserTab) {
        requireMainLooper("configureWebView/CookieManager")
        val web = tab.webView
        web.setBackgroundColor(Color.WHITE)
        web.isVerticalScrollBarEnabled = false
        web.isHorizontalScrollBarEnabled = false
        web.overScrollMode = View.OVER_SCROLL_NEVER
        web.isNestedScrollingEnabled = false
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            // Background tabs should retain a bound renderer but must not all pin
            // themselves at maximum priority. Active media is promoted below and
            // remains important even when its WebView is no longer visible.
            web.setRendererPriorityPolicy(WebView.RENDERER_PRIORITY_BOUND, true)
        }

        // The WebView keeps its measured scroll range during each gesture. The top
        // reservation changes only when chrome state changes; scrollY compensation
        // preserves the same document line, avoiding a per-frame layout animation.
        web.setOnScrollChangeListener { _, _, scrollY, _, oldScrollY ->
            if (fullscreenCustomView != null || miniPlayer != null ||
                suppressChromeScrollCallbacks
            ) return@setOnScrollChangeListener
            val delta = scrollY - oldScrollY
            when {
                scrollY <= dp(18) -> {
                    if (delta < -dp(7)) android.util.Log.d("NQV-BrowserChrome", "SCROLL_UP scrollY=$scrollY")
                    setBrowserFullscreen(false)
                }
                delta > dp(7) && scrollY > dp(18) -> {
                    android.util.Log.d("NQV-BrowserChrome", "SCROLL_DOWN scrollY=$scrollY delta=$delta")
                    setBrowserFullscreen(true)
                }
                delta < -dp(7) -> {
                    android.util.Log.d("NQV-BrowserChrome", "SCROLL_UP scrollY=$scrollY delta=$delta")
                    setBrowserFullscreen(false)
                }
            }
        }

        val cookieManager = CookieManager.getInstance()
        cookieManager.setAcceptCookie(true)
        cookieManager.setAcceptThirdPartyCookies(web, true)
        web.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            databaseEnabled = true
            loadWithOverviewMode = true
            useWideViewPort = true
            builtInZoomControls = true
            displayZoomControls = false
            setSupportZoom(true)
            javaScriptCanOpenWindowsAutomatically = false
            setSupportMultipleWindows(false)
            // Notification controls may resume media after the user initially started it.
            mediaPlaybackRequiresUserGesture = !backgroundPlaybackEnabled()
            allowFileAccess = false
            allowContentAccess = false
            loadsImagesAutomatically = true
            blockNetworkImage = false
            cacheMode = WebSettings.LOAD_DEFAULT
            mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
            userAgentString = userAgentString.replace("; wv", "")
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) safeBrowsingEnabled = true
        }
        web.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                val uri = request.url
                val requestUrl = uri.toString()
                if (request.isForMainFrame && isStaleInternalStartNavigation(tab, requestUrl)) {
                    android.util.Log.w(
                        "NQV-Navigation",
                        "STALE_HOME_NAVIGATION_BLOCKED|source=shouldOverrideUrlLoading|tabId=${tab.id}|" +
                            "generation=${tab.navigationGeneration}|url=${Uri.encode(requestUrl)}|" +
                            "target=${Uri.encode(tab.lastExplicitNavigationUrl.orEmpty())}"
                    )
                    return true
                }
                if (request.isForMainFrame &&
                    !isInternalStart(requestUrl) &&
                    (uri.scheme.equals("http", true) || uri.scheme.equals("https", true)) &&
                    tab.lastExplicitNavigationUrl != requestUrl
                ) {
                    tab.navigationGeneration += 1L
                    tab.lastExplicitNavigationUrl = requestUrl
                    android.util.Log.i(
                        "NQV-Navigation",
                        "MAIN_FRAME_NAVIGATION_RECORDED|tabId=${tab.id}|" +
                            "generation=${tab.navigationGeneration}|url=${Uri.encode(requestUrl)}"
                    )
                }
                if (request.isForMainFrame) {
                    // Cover in-page main-frame links that bypass navigate().
                    synchronized(tab) {
                        tab.blockedCount = 0
                        tab.blockedRequests.clear()
                    }
                    if (activeTab === tab) uiHandler.post { updateHeader() }
                }
                if (isDebugAcceptanceDownload(uri)) {
                    // The Android WebView does not invoke DownloadListener for every intercepted
                    // response. Route this debug-only QA link to the same DownloadManager handler
                    // directly; ordinary downloads continue through setDownloadListener below.
                    downloadFile(
                        uri.toString(),
                        view.settings.userAgentString,
                        "attachment; filename=\"nqv-browser-download-test.txt\"",
                        "text/plain"
                    )
                    return true
                }
                val scheme = uri.scheme?.lowercase(Locale.ROOT).orEmpty()
                if ((scheme == "http" || scheme == "https") && request.isForMainFrame) {
                    // Set the correct desktop/mobile UA before WebView issues the navigation request.
                    applyDesktopSiteForUrl(view, uri.toString())
                }
                if (scheme == "http" || scheme == "https" || scheme == "about") return false
                if (scheme == "intent") {
                    runCatching { startActivity(Intent.parseUri(uri.toString(), Intent.URI_INTENT_SCHEME)) }
                    return true
                }
                runCatching { startActivity(Intent(Intent.ACTION_VIEW, uri)) }
                return true
            }

            override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? {
                // Serve the start-page logo from the app resource table. This keeps
                // WebView file access disabled while allowing the local HTTPS page
                // to render the user-provided brand asset.
                val resourceUri = request.url
                if (request.isForMainFrame &&
                    resourceUri.scheme.equals("https", ignoreCase = true) &&
                    resourceUri.host.equals("start.nqv.local", ignoreCase = true) &&
                    (resourceUri.path.isNullOrBlank() || resourceUri.path == "/")
                ) {
                    // loadDataWithBaseURL generates the home page per tab. If WebView
                    // reloads that HTTPS base URL, replay the stored document locally
                    // instead of resolving the reserved internal hostname over DNS.
                    val retainedHomeHtml = tab.startPageHtml
                    if (!retainedHomeHtml.isNullOrBlank()) {
                        android.util.Log.i(
                            "NQV-StartPage",
                            "RELOAD_INTERCEPTED tab=${tab.id.take(8)} chars=${retainedHomeHtml.length}"
                        )
                        return WebResourceResponse(
                            "text/html",
                            "UTF-8",
                            200,
                            "OK",
                            mapOf("Cache-Control" to "no-store"),
                            ByteArrayInputStream(retainedHomeHtml.toByteArray(Charsets.UTF_8))
                        )
                    }
                }
                if (resourceUri.scheme.equals("https", ignoreCase = true) &&
                    resourceUri.host.equals("start.nqv.local", ignoreCase = true) &&
                    resourceUri.path == "/nqv_logo.png"
                ) {
                    return WebResourceResponse(
                        "image/png",
                        null,
                        resources.openRawResource(R.raw.nqv_logo)
                    )
                }
                debugAcceptanceFixture(request)?.let { return it }
                if (!prefs.getBoolean("adblock_enabled", true)) return null
                val resourceType = guessResourceType(request)
                val debugBuild =
                    (applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0
                val resourceHost = request.url.host.orEmpty().lowercase(Locale.ROOT)
                val requestReferer = request.requestHeaders.entries
                    .firstOrNull { it.key.equals("referer", ignoreCase = true) }?.value.orEmpty()
                val requestRefererHost = Uri.parse(requestReferer).host.orEmpty().lowercase(Locale.ROOT)
                val youtubeRelatedRequest =
                    resourceHost == "youtube.com" || resourceHost.endsWith(".youtube.com") ||
                    resourceHost == "youtube-nocookie.com" || resourceHost.endsWith(".youtube-nocookie.com") ||
                    resourceHost == "googlevideo.com" || resourceHost.endsWith(".googlevideo.com") ||
                    resourceHost == "youtubei.googleapis.com" ||
                    resourceHost == "ytimg.com" || resourceHost.endsWith(".ytimg.com") ||
                    requestRefererHost == "youtube.com" || requestRefererHost.endsWith(".youtube.com") ||
                    requestRefererHost == "youtube-nocookie.com" || requestRefererHost.endsWith(".youtube-nocookie.com")
                if (isYoutubeCoreResource(request, resourceType, tab.url)) {
                    if (debugBuild && youtubeRelatedRequest) {
                        android.util.Log.d(
                            "NQV-YouTube-WebView",
                            "CORE_ALLOW url=${request.url} type=$resourceType page=${Uri.encode(tab.url)} referer=${Uri.encode(requestReferer)}"
                        )
                    }
                    return null
                }
                val decision = NativeAdBlockManager.checkRequest(this@MainActivity, request, tab.url)
                if (debugBuild && youtubeRelatedRequest && decision.matched) {
                    android.util.Log.w(
                        "NQV-YouTube-WebView",
                        "CORE_FILTERED url=${request.url} type=$resourceType page=${Uri.encode(tab.url)} rule=${if (decision.important) "important" else "filter"}"
                    )
                }
                if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0 &&
                    request.url.host?.contains("doubleclick.net", ignoreCase = true) == true
                ) {
                    android.util.Log.i(
                        "NQV-AdblockRust",
                        "WEBVIEW_REQUEST_CALLBACK url=${request.url} type=$resourceType matched=${decision.matched}"
                    )
                }
                if (!decision.matched) return null

                synchronized(tab) {
                    tab.blockedCount += 1
                    val blockedUrl = request.url.toString()
                    tab.blockedRequests += BlockedRequest(
                        url = blockedUrl,
                        host = request.url.host.orEmpty(),
                        resourceType = resourceType.name,
                        blockedAt = System.currentTimeMillis(),
                        rule = if (decision.important) "adblock-rust · important" else "adblock-rust · filter match"
                    )
                    if (tab.blockedRequests.size > 500) tab.blockedRequests.removeAt(0)
                }
                if (activeTab === tab && counterUpdatePending.compareAndSet(false, true)) {
                    uiHandler.postDelayed({
                        counterUpdatePending.set(false)
                        if (activeTab === tab) updateHeader()
                    }, 180)
                }
                return NativeAdBlockManager.createBlockedResponse(decision)
            }

            override fun onPageStarted(view: WebView, url: String, favicon: android.graphics.Bitmap?) {
                if (recoverStaleInternalStartNavigation(tab, view, url, "onPageStarted")) return
                if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0 &&
                    activeTab === tab
                ) {
                    android.util.Log.i(
                        "NQV-Navigation",
                        "ACTIVE_PAGE_STARTED|internalStart=" + isInternalStart(url) + "|url=" + Uri.encode(url)
                    )
                }
                if (Uri.parse(url).host.equals("nqv-fixture.test", ignoreCase = true)) {
                    android.util.Log.i("NQV-AcceptanceFixture", "PAGE_STARTED url=$url")
                }
                // Keep the count: subresource callbacks can race onPageStarted.
                // Per-navigation state is cleared before the main-frame request.
                videoSurfaceBoundsByTab.remove(tab)
                tab.url = url
                tab.thumbnailDirty = true
                if (activeTab === tab) scheduleNavigationAcceptanceSnapshotCacheRefresh("page-started")
                if (prefs.getBoolean("adblock_enabled", true) && !isInternalStart(url)) {
                    injectNativeCosmeticRules(view, url)
                }
                if (activeTab === tab) {
                    addressInput.setText(if (isInternalStart(url)) "" else readableAddress(url))
                    updateHeader()
                }
            }

            override fun onPageFinished(view: WebView, url: String) {
                if (isStaleInternalStartNavigation(tab, url)) {
                    android.util.Log.w(
                        "NQV-Navigation",
                        "STALE_HOME_PAGE_FINISH_IGNORED|tabId=${tab.id}|" +
                            "generation=${tab.navigationGeneration}|url=${Uri.encode(url)}|" +
                            "target=${Uri.encode(tab.lastExplicitNavigationUrl.orEmpty())}"
                    )
                    return
                }
                if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0 &&
                    activeTab === tab
                ) {
                    android.util.Log.i(
                        "NQV-Navigation",
                        "ACTIVE_PAGE_FINISHED|internalStart=" + isInternalStart(url) + "|url=" + Uri.encode(url)
                    )
                }
                if (isInternalStart(url)) {
                    android.util.Log.i(
                        "NQV-StartPage",
                        "PAGE_FINISHED url=$url retainedHtml=${tab.startPageHtml?.length ?: 0}"
                    )
                }
                if (Uri.parse(url).host.equals("nqv-fixture.test", ignoreCase = true)) {
                    android.util.Log.i("NQV-AcceptanceFixture", "PAGE_FINISHED url=$url title=${view.title}")
                }
                tab.url = url
                tab.title = view.title?.takeIf { it.isNotBlank() } ?: safeHost(url)
                if (activeTab === tab) scheduleNavigationAcceptanceSnapshotCacheRefresh("page-finished")
                normalizeYoutubeDesktopViewport(view, url)
                if (!isInternalStart(url)) installBottomDockSafePadding(view)
                installMediaPlaybackHooks(view)
                installYoutubeLayoutFixes(view, url)
                injectVideoToolbar(view)
                UserScriptStore.inject(this@MainActivity, view, url)
                if (prefs.getBoolean("translate_to_vietnamese", false)) {
                    uiHandler.postDelayed({ if (!isFinishing && !isDestroyed) applyPageTranslation(tab) }, 300L)
                }
                // Snapshotting is deferred until this tab is left or the tab grid opens.
                // Capturing every page-finished event caused unnecessary WebView rendering work.
                if (prefs.getBoolean("adblock_enabled", true) && !isInternalStart(url)) {
                    injectNativeCosmeticRules(view, url)
                    injectCosmeticRules(view)
                }
                // YouTube's in-page helper is independent from general network blocking.
                // The debug-only acceptance route installs the exact same helper script
                // on a local HTML5 player fixture when YouTube itself redirects the
                // emulator to Google's anti-bot interstitial before page JavaScript runs.
                // This branch is never present in release builds or normal browsing.
                if (!isInternalStart(url)) {
                    val finishedUri = Uri.parse(url)
                    val debugBuild =
                        (applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0
                    val fixtureHost = finishedUri.host.equals("nqv-fixture.test", ignoreCase = true)
                    val youtubeHelperFixture = debugBuild && fixtureHost &&
                        finishedUri.getQueryParameter("nqv_youtube_helper_test") == "1"
                    val youtubeAdWatchdogFixture = debugBuild && fixtureHost &&
                        finishedUri.getQueryParameter("nqv_adblock_test") == "1"
                    if (youtubeHelperFixture || youtubeAdWatchdogFixture) {
                        android.util.Log.i(
                            "NQV-AcceptanceFixture",
                            "YOUTUBE_HELPER_FIXTURE_ROUTE enabled=true watchdog=$youtubeAdWatchdogFixture"
                        )
                        val simulatedYoutubeUrl = if (youtubeAdWatchdogFixture) {
                            "https://www.youtube.com/embed/aqz-KE-bpKQ?nqv_adblock_test=1"
                        } else {
                            "https://www.youtube.com/watch?v=nqv-acceptance-helper-fixture"
                        }
                        injectYouTubeAdAssistant(view, simulatedYoutubeUrl)
                    } else {
                        injectYouTubeAdAssistant(view, url)
                    }
                }
                if (!privateMode && !isInternalStart(url) && url.startsWith("http")) saveHistory(tab.title, url)
                flushCookiesAsync()
                if (activeTab === tab) {
                    setBrowserFullscreen(false)
                    startMediaMonitor(tab)
                    addressInput.setText(if (isInternalStart(url)) "" else readableAddress(url))
                    addressInput.setSelection(addressInput.text.length)
                    updateHeader()
                }
            }

            override fun onReceivedError(view: WebView, request: WebResourceRequest, error: android.webkit.WebResourceError) {
                if (request.isForMainFrame && request.url.host.equals("nqv-fixture.test", ignoreCase = true)) {
                    android.util.Log.e(
                        "NQV-AcceptanceFixture",
                        "MAIN_FRAME_ERROR url=${request.url} code=${error.errorCode} description=${error.description}"
                    )
                }
                if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
                    val failedHost = request.url.host.orEmpty().lowercase(Locale.ROOT)
                    if (failedHost == "youtube.com" || failedHost.endsWith(".youtube.com") ||
                        failedHost == "youtube-nocookie.com" || failedHost.endsWith(".youtube-nocookie.com") ||
                        failedHost == "googlevideo.com" || failedHost.endsWith(".googlevideo.com")
                    ) {
                        android.util.Log.w(
                            "NQV-YouTube-WebView",
                            "RESOURCE_ERROR url=${request.url} mainFrame=${request.isForMainFrame} " +
                                "code=${error.errorCode} description=${error.description}"
                        )
                    }
                }
                if (request.isForMainFrame && activeTab === tab) {
                    showToast("Không thể tải trang: ${error.description}")
                }
            }

            override fun onReceivedHttpError(
                view: WebView,
                request: WebResourceRequest,
                errorResponse: android.webkit.WebResourceResponse
            ) {
                if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
                    val failedHost = request.url.host.orEmpty().lowercase(Locale.ROOT)
                    if (failedHost == "youtube.com" || failedHost.endsWith(".youtube.com") ||
                        failedHost == "youtube-nocookie.com" || failedHost.endsWith(".youtube-nocookie.com") ||
                        failedHost == "googlevideo.com" || failedHost.endsWith(".googlevideo.com")
                    ) {
                        val requestReferer = request.requestHeaders.entries
                            .firstOrNull { it.key.equals("referer", ignoreCase = true) }?.value.orEmpty()
                        val requestResourceType = guessResourceType(request)
                        val coreResourceAllowed = isYoutubeCoreResource(request, requestResourceType, tab.url)
                        android.util.Log.w(
                            "NQV-YouTube-WebView",
                            "RESOURCE_HTTP_ERROR url=${request.url} mainFrame=${request.isForMainFrame} " +
                                "status=${errorResponse.statusCode} reason=${errorResponse.reasonPhrase} " +
                                "type=$requestResourceType coreAllowed=$coreResourceAllowed " +
                                "page=${Uri.encode(tab.url)} referer=${Uri.encode(requestReferer)}"
                        )
                    }
                }
            }
            override fun onRenderProcessGone(
                view: WebView,
                detail: android.webkit.RenderProcessGoneDetail
            ): Boolean {
                val now = android.os.SystemClock.elapsedRealtime()
                val window = RendererRecoveryPolicy.recordCrash(
                    tab.rendererCrashesInWindow,
                    tab.rendererCrashWindowStartedAtElapsedMs,
                    now
                )
                tab.rendererCrashesInWindow = window.count
                tab.rendererCrashWindowStartedAtElapsedMs = window.startedAtElapsedMs
                tab.totalRendererCrashes += 1
                val crashedUrl = tab.url
                val didCrash = detail.didCrash()
                val rendererPriority = detail.rendererPriorityAtExit()
                tab.lastRendererExitSummary =
                    "didCrash=$didCrash rendererPriority=$rendererPriority url=$crashedUrl"
                val wasMediaOwner = mediaPlaybackTab === tab
                android.util.Log.e(
                    "NQV-WebViewRenderer",
                    "RENDERER_GONE|tabId=${tab.id}|total=${tab.totalRendererCrashes}|" +
                        "crashesIn60s=${tab.rendererCrashesInWindow}|didCrash=$didCrash|" +
                        "priority=$rendererPriority|mediaOwner=$wasMediaOwner|url=${Uri.encode(crashedUrl)}"
                )

                if (view !== tab.webView) {
                    android.util.Log.w("NQV-WebViewRenderer", "STALE_RENDERER_CALLBACK_IGNORED")
                    (view.parent as? ViewGroup)?.removeView(view)
                    runCatching { view.destroy() }
                    return true
                }

                if (wasMediaOwner) {
                    // A killed Chromium renderer also kills its decoder and HTMLMediaElement.
                    // Do not fake a Playing state or loop play() without a new user gesture.
                    mediaPlaybackTab = null
                    mediaRecoveryGate.endSession(tab.id)
                    mediaServiceActive = false
                    MediaPlaybackService.stop(this@MainActivity)
                    android.util.Log.w(
                        "NQV-MediaPlayback",
                        "RENDERER_LOST_MEDIA_DECODER_UNAVAILABLE|recovery=reload_page_user_gesture_required"
                    )
                }

                val oldParams = view.layoutParams
                val oldIndex = webContainer.indexOfChild(view)
                (view.parent as? ViewGroup)?.removeView(view)
                runCatching {
                    view.stopLoading()
                    view.destroy()
                }.onFailure {
                    android.util.Log.w("NQV-WebViewRenderer", "OLD_RENDERER_WEBVIEW_DESTROY_FAILED", it)
                }

                if (isFinishing || isDestroyed || tab !in tabs) return true

                requireMainLooper("renderer-recovery/WebView constructor")
                val replacement = NqvMediaWebView(this@MainActivity)
                tab.webView = replacement
                val safeParams = oldParams ?: FrameLayout.LayoutParams(
                    FrameLayout.LayoutParams.MATCH_PARENT,
                    FrameLayout.LayoutParams.MATCH_PARENT
                )
                val insertionIndex = if (oldIndex >= 0) {
                    oldIndex.coerceIn(0, webContainer.childCount)
                } else {
                    webContainer.childCount
                }
                webContainer.addView(replacement, insertionIndex, safeParams)
                replacement.visibility = if (activeTab === tab) View.VISIBLE else View.GONE
                tab.thumbnailDirty = true
                tab.thumbnail?.let { bitmap -> runCatching { bitmap.recycle() } }
                tab.thumbnail = null
                configureWebView(tab)

                if (RendererRecoveryPolicy.shouldAutoRecover(tab.rendererCrashesInWindow)) {
                    val attempt = tab.rendererCrashesInWindow
                    android.util.Log.w(
                        "NQV-WebViewRenderer",
                        "RENDERER_RECOVERY_SCHEDULED|attempt=$attempt|" +
                            "delayMs=${RendererRecoveryPolicy.RETRY_DELAY_MS}|url=${Uri.encode(crashedUrl)}"
                    )
                    uiHandler.postDelayed({
                        if (isFinishing || isDestroyed || tab !in tabs || tab.webView !== replacement) {
                            android.util.Log.w(
                                "NQV-WebViewRenderer",
                                "RENDERER_RECOVERY_CANCELLED|attempt=$attempt|tabStillOwned=${tab in tabs}"
                            )
                            return@postDelayed
                        }
                        if (isInternalStart(crashedUrl)) {
                            showStartPage(tab)
                        } else {
                            applyDesktopSiteForUrl(replacement, crashedUrl)
                            replacement.loadUrl(crashedUrl)
                        }
                        android.util.Log.i(
                            "NQV-WebViewRenderer",
                            "RENDERER_RECOVERY_NAVIGATION_ISSUED|attempt=$attempt|url=${Uri.encode(crashedUrl)}"
                        )
                        if (wasMediaOwner && activeTab === tab) {
                            showToast("Trình kết xuất video đã khởi động lại. Hãy chạm Phát để tiếp tục.")
                        }
                    }, RendererRecoveryPolicy.RETRY_DELAY_MS)
                } else {
                    android.util.Log.e(
                        "NQV-WebViewRenderer",
                        "RENDERER_RECOVERY_LIMIT_REACHED|max=${RendererRecoveryPolicy.MAX_RECOVERIES_PER_WINDOW}|fallback=home"
                    )
                    showStartPage(tab)
                    if (activeTab === tab) {
                        showToast("Trang gặp lỗi kết xuất liên tiếp. Đã dừng tự tải lại và chuyển về trang chủ.")
                    }
                }
                if (activeTab === tab) updateHeader()
                return true
            }
        }
        web.webChromeClient = object : WebChromeClient() {
            override fun onConsoleMessage(message: android.webkit.ConsoleMessage): Boolean {
                val consoleText = message.message()
                handleWebConsoleMessage(tab, consoleText)
                if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
                    if (message.messageLevel() == android.webkit.ConsoleMessage.MessageLevel.ERROR) {
                        android.util.Log.e(
                            "NQV-WebConsole",
                            "JAVASCRIPT_ERROR source=" + message.sourceId() +
                                ":" + message.lineNumber() +
                                " message=" + consoleText.take(800)
                        )
                    } else {
                        android.util.Log.i("NQV-WebConsole", consoleText.take(500))
                    }
                }
                return true
            }
            override fun onShowCustomView(view: View, callback: WebChromeClient.CustomViewCallback) {
                showVideoFullscreen(tab, view, callback)
                // YouTube's inline mini gesture requests fullscreen on the existing
                // video element. Reuse WebChromeClient's real video surface and
                // immediately move that same surface into our native mini window.
                tab.webView.evaluateJavascript(
                    "(window.__nqvYoutubeMiniPendingFullscreen === true) ? '1' : '0'"
                ) { pending ->
                    if (pending?.trim()?.trim('"') == "1") {
                        tab.webView.evaluateJavascript(
                            "window.__nqvYoutubeMiniPendingFullscreen=false;" +
                                "window.__nqvYoutubeMiniPlayerActive=true;" +
                                "window.__nqvYoutubeMiniFullscreenMode='native';" +
                                "document.getElementById('__nqv_youtube_native_mini_retry')?.remove();",
                            null
                        )
                        window.decorView.post {
                            if (fullscreenCustomView === view && miniPlayer == null) {
                                minimizeVideoFullscreen()
                                android.util.Log.i(
                                    "NQV-MiniPlayer",
                                    "YOUTUBE_MINI_FULLSCREEN_AUTO_MINIMIZED"
                                )
                            }
                        }
                    }
                }
            }

            override fun onHideCustomView() {
                closeVideoFullscreen()
            }

            override fun onProgressChanged(view: WebView, newProgress: Int) {
                if (activeTab === tab) {
                    progressBar.progress = newProgress
                    progressBar.visibility = if (newProgress in 1..99) View.VISIBLE else View.GONE
                }
            }

            override fun onReceivedTitle(view: WebView, title: String?) {
                if (!title.isNullOrBlank()) {
                    if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0 &&
                        Uri.parse(view.url.orEmpty()).host.equals("nqv-fixture.test", ignoreCase = true)
                    ) {
                        android.util.Log.i(
                            "NQV-AcceptanceFixture",
                            "TITLE_RECEIVED title=${title.take(240)} url=${view.url}"
                        )
                    }
                    tab.title = title
                    if (activeTab === tab) {
                        updateHeader()
                        scheduleNavigationAcceptanceSnapshotCacheRefresh("page-title-received")
                    }
                }
            }
        }

        web.setDownloadListener { url, userAgent, contentDisposition, mimeType, _ ->
            downloadFile(url, userAgent, contentDisposition, mimeType)
        }
    }

    /**
     * Hosts WebChromeClient's actual HTML5 fullscreen surface. A downward swipe
     * detaches it from the fullscreen host and reattaches the same live surface
     * inside a draggable in-app mini-player; the WebView decoder is never recreated.
     */
    private fun showVideoFullscreen(owner: BrowserTab, view: View, callback: WebChromeClient.CustomViewCallback) {
        miniPlayerTab = owner
        MediaPlaybackService.setActiveWebView(owner.webView)
        if (fullscreenCustomView != null) {
            callback.onCustomViewHidden()
            return
        }
        val host = window.decorView as? FrameLayout ?: run {
            callback.onCustomViewHidden()
            return
        }
        fullscreenCustomView = view
        fullscreenCustomViewCallback = callback
        fullscreenHost = host
        setBrowserFullscreen(true)

        val fullscreen = object : FrameLayout(this) {
            private var downX = Float.NaN
            private var downY = Float.NaN
            override fun dispatchTouchEvent(event: MotionEvent): Boolean {
                if (event.actionMasked == MotionEvent.ACTION_DOWN) {
                    downX = event.rawX
                    downY = event.rawY
                } else if (event.actionMasked == MotionEvent.ACTION_UP && !downY.isNaN()) {
                    val dy = event.rawY - downY
                    val dx = kotlin.math.abs(event.rawX - downX)
                    if (dy > dp(76) && dy > dx * 1.25f) {
                        minimizeVideoFullscreen()
                        return true
                    }
                }
                return super.dispatchTouchEvent(event)
            }
        }.apply {
            setBackgroundColor(Color.BLACK)
            addView(view, FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.MATCH_PARENT
            ))
        }
        fullscreen.tag = "nqv_video_fullscreen_host"
        fullscreenContainer = fullscreen
        host.addView(fullscreen, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT,
            FrameLayout.LayoutParams.MATCH_PARENT
        ))
        android.util.Log.i("NQV-MiniPlayer", "HTML5_FULLSCREEN_SHOWN containerAttached=true")
    }

    private fun minimizeVideoFullscreen() {
        val view = fullscreenCustomView ?: return
        val host = fullscreenHost ?: return
        val fullscreen = view.parent as? ViewGroup ?: return
        android.util.Log.i("NQV-MiniPlayer", "MINI_PLAYER_MINIMIZE_BEGIN")
        fullscreen.removeView(view)
        host.removeView(fullscreen)
        if (fullscreenContainer === fullscreen) fullscreenContainer = null
        val screenWidth = resources.displayMetrics.widthPixels
        // Keep the in-app surface compact on both small emulator displays and
        // high-density phones. The native mini-player must never exceed 35% width.
        val width = (screenWidth * 0.34f).toInt()
            .coerceAtLeast(dp(112))
            .coerceAtMost((screenWidth * 0.35f).toInt().coerceAtLeast(dp(112)))
        val videoHeight = (width * 9f / 16f).toInt()
        val controlsHeight = dp(40)
        val height = videoHeight + controlsHeight
        val mini = buildMiniPlayer(view, videoHeight, controlsHeight)
        miniPlayer = mini
        val params = FrameLayout.LayoutParams(width, height, Gravity.TOP or Gravity.END).apply {
            topMargin = dp(96)
            marginEnd = dp(12)
        }
        host.addView(mini, params)
        mini.bringToFront()
        setBrowserFullscreen(false)
        android.util.Log.i("NQV-MiniPlayer", "MINI_PLAYER_MINIMIZE_COMPLETE")
        mini.contentDescription = "NQV Browser native video mini player"
        android.util.Log.i(
            "NQV-MiniPlayer",
            "MINI_PLAYER_SHOWN width=$width height=$height videoHeight=$videoHeight screenWidth=$screenWidth"
        )
    }

    private fun buildMiniPlayer(
        videoSurface: View,
        videoHeight: Int,
        controlsHeight: Int
    ): FrameLayout {
        val mini = FrameLayout(this).apply {
            setBackgroundColor(Color.BLACK)
            elevation = dp(12).toFloat()
            clipToOutline = true
            background = roundedBackground(Color.BLACK, Color.rgb(40, 50, 44), 14)
            contentDescription = "NQV Browser native video mini player"
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_YES
        }
        val surface = object : FrameLayout(this) {
            private var downX = 0f
            private var downY = 0f
            private var originX = 0
            private var originY = 0
            private var dragged = false
            override fun dispatchTouchEvent(event: MotionEvent): Boolean {
                val params = mini.layoutParams as? FrameLayout.LayoutParams
                when (event.actionMasked) {
                    MotionEvent.ACTION_DOWN -> {
                        downX = event.rawX
                        downY = event.rawY
                        originX = mini.left
                        originY = mini.top
                        dragged = false
                    }
                    MotionEvent.ACTION_MOVE -> {
                        val dx = (event.rawX - downX).toInt()
                        val dy = (event.rawY - downY).toInt()
                        if (kotlin.math.abs(dx) + kotlin.math.abs(dy) > dp(8)) dragged = true
                        if (dragged && params != null) {
                            val parent = mini.parent as? View
                            params.gravity = Gravity.TOP or Gravity.START
                            params.leftMargin = (originX + dx).coerceIn(0, ((parent?.width ?: 0) - mini.width).coerceAtLeast(0))
                            params.topMargin = (originY + dy).coerceIn(0, ((parent?.height ?: 0) - mini.height).coerceAtLeast(0))
                            mini.layoutParams = params
                            return true
                        }
                    }
                    MotionEvent.ACTION_UP -> {
                        // The swipe starts inside the 16:9 video surface; 32dp
                        // is enough to restore on compact player sizes.
                        val upwardSwipe = downY - event.rawY > dp(32)
                        if (upwardSwipe || !dragged) expandMiniPlayer()
                        return true
                    }
                    MotionEvent.ACTION_CANCEL -> if (dragged) return true
                }
                return super.dispatchTouchEvent(event)
            }
        }.apply {
            tag = "nqv_mini_video_surface"
            contentDescription = "NQV Browser native mini player video surface"
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_YES
        }
        surface.addView(videoSurface, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT,
            FrameLayout.LayoutParams.MATCH_PARENT
        ))
        mini.addView(surface, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT,
            videoHeight,
            Gravity.TOP
        ))
        val controls = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(4), 0, dp(4), 0)
            setBackgroundColor(0xCC111111.toInt())
        }
        val playPause = Button(this).apply {
            text = "Ⅱ"
            textSize = 14f
            minWidth = dp(32)
            minimumHeight = dp(32)
            setOnClickListener { toggleMiniPlayerPlayback(this) }
            contentDescription = "Tạm dừng hoặc tiếp tục video"
        }
        val expand = Button(this).apply {
            text = "Mở lại"
            textSize = 11f
            setOnClickListener { expandMiniPlayer() }
        }
        val close = Button(this).apply {
            text = "×"
            textSize = 18f
            minWidth = dp(32)
            setOnClickListener { closeVideoFullscreen() }
            contentDescription = "Đóng trình phát thu nhỏ"
        }
        controls.addView(playPause)
        controls.addView(expand, LinearLayout.LayoutParams(0, dp(40), 1f))
        controls.addView(close)
        mini.addView(controls, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, controlsHeight, Gravity.BOTTOM
        ))
        return mini
    }

    private fun toggleMiniPlayerPlayback(button: Button) {
        val web = (miniPlayerTab ?: mediaPlaybackTab ?: activeTab)?.webView ?: return
        val script = "(function(){var v=document.querySelector('video');if(!v)return 'NO_VIDEO';" +
            "if(v.paused){v.play();return 'PLAY';}v.pause();return 'PAUSE';})()"
        web.evaluateJavascript(script) { result ->
            miniPlayerIsPlaying = result?.contains("PAUSE") != true
            button.text = if (miniPlayerIsPlaying) "Ⅱ" else "▶"
            MediaPlaybackService.setActiveWebView(web)
            if (mediaServiceActive) {
                val action = if (miniPlayerIsPlaying) MediaPlaybackService.ACTION_PLAY else MediaPlaybackService.ACTION_PAUSE
                runCatching { startService(Intent(this, MediaPlaybackService::class.java).setAction(action)) }
            }
        }
    }

    private fun expandMiniPlayer() {
        val view = fullscreenCustomView ?: return
        val host = fullscreenHost ?: return
        val mini = miniPlayer ?: return
        (view.parent as? ViewGroup)?.removeView(view)
        host.removeView(mini)
        miniPlayer = null
        var fullscreenLayoutLogged = false
        val fullscreen = FrameLayout(this).apply {
            tag = "nqv_video_fullscreen_host"
            contentDescription = "NQV Browser expanded video fullscreen"
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_YES
            setBackgroundColor(Color.BLACK)
            addView(view, FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.MATCH_PARENT
            ))
            addOnLayoutChangeListener { expanded, left, top, right, bottom, _, _, _, _ ->
                val width = right - left
                val height = bottom - top
                if (!fullscreenLayoutLogged && width > 0 && height > 0) {
                    fullscreenLayoutLogged = true
                    android.util.Log.i(
                        "NQV-MiniPlayer",
                        "MINI_PLAYER_EXPANDED_LAYOUT bounds=" +
                            left + "," + top + "," + right + "," + bottom +
                            " host=" + host.width + "," + host.height
                    )
                }
            }
        }
        fullscreenContainer = fullscreen
        host.addView(fullscreen, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT,
            FrameLayout.LayoutParams.MATCH_PARENT
        ))
        fullscreen.requestLayout()
        host.requestLayout()
        setBrowserFullscreen(true)
        android.util.Log.i("NQV-MiniPlayer", "MINI_PLAYER_EXPANDED")
        miniPlayerTab?.webView?.evaluateJavascript(
            "window.__nqvYoutubeMiniPlayerActive=false;window.__nqvYoutubeMiniPendingFullscreen=false;",
            null
        )
    }

    private fun closeVideoFullscreen() {
        val view = fullscreenCustomView ?: return
        val host = fullscreenHost
        val mini = miniPlayer
        val fullscreen = fullscreenContainer
        val callback = fullscreenCustomViewCallback
        android.util.Log.i(
            "NQV-MiniPlayer",
            "VIDEO_FULLSCREEN_CLOSE_BEGIN mini=${mini != null} expanded=${fullscreen != null} " +
                "viewParent=${view.parent?.javaClass?.simpleName ?: "none"}"
        )

        // Detach each owned surface directly. A recursive findViewWithTag() on the
        // decor tree traversed the WebView/custom SurfaceView hierarchy on Back and
        // could leave accessibility snapshots waiting on that traversal.
        runCatching {
            (view.parent as? ViewGroup)?.removeView(view)
        }.onFailure {
            android.util.Log.e("NQV-MiniPlayer", "VIDEO_FULLSCREEN_VIEW_DETACH_FAILED", it)
        }
        runCatching {
            (mini?.parent as? ViewGroup)?.removeView(mini)
        }.onFailure {
            android.util.Log.e("NQV-MiniPlayer", "VIDEO_MINI_CONTAINER_REMOVE_FAILED", it)
        }
        runCatching {
            (fullscreen?.parent as? ViewGroup)?.removeView(fullscreen)
        }.onFailure {
            android.util.Log.e("NQV-MiniPlayer", "VIDEO_FULLSCREEN_CONTAINER_REMOVE_FAILED", it)
        }

        miniPlayer = null
        miniPlayerTab = null
        fullscreenContainer = null
        fullscreenCustomView = null
        fullscreenHost = null
        fullscreenCustomViewCallback = null

        // Restore the native browser chrome and WebView focus before notifying
        // Chromium that its custom view has closed. The callback is delivered on
        // the next main-loop turn to avoid re-entrant WebView/window traversal
        // while Android is dispatching Back from a fullscreen SurfaceView.
        setBrowserFullscreen(false)
        activeTab?.webView?.requestFocus()
        android.util.Log.i("NQV-MiniPlayer", "VIDEO_FULLSCREEN_UI_RESTORED")

        uiHandler.post {
            try {
                callback?.onCustomViewHidden()
                android.util.Log.i("NQV-MiniPlayer", "VIDEO_FULLSCREEN_CALLBACK_COMPLETE")
            } catch (error: Throwable) {
                android.util.Log.e("NQV-MiniPlayer", "VIDEO_FULLSCREEN_CALLBACK_FAILED", error)
            } finally {
                activeTab?.let { startMediaMonitor(it) }
                android.util.Log.i("NQV-MiniPlayer", "HTML5_FULLSCREEN_HIDDEN")
            }
        }
    }

    private fun isYoutubeCoreResource(
        request: WebResourceRequest,
        resourceType: AdBlockEngine.ResourceType,
        pageUrl: String
    ): Boolean {
        val uri = request.url
        val host = uri.host.orEmpty().lowercase(Locale.ROOT)
        val path = uri.path.orEmpty().lowercase(Locale.ROOT)
        val requestHostIsYoutube = host == "youtube.com" || host.endsWith(".youtube.com") ||
            host == "youtube-nocookie.com" || host.endsWith(".youtube-nocookie.com")
        val pageHost = Uri.parse(pageUrl).host.orEmpty().lowercase(Locale.ROOT)
        val pageIsYoutube = pageHost == "youtube.com" || pageHost.endsWith(".youtube.com") ||
            pageHost == "youtube-nocookie.com" || pageHost.endsWith(".youtube-nocookie.com")
        val requestReferer = request.requestHeaders.entries
            .firstOrNull { it.key.equals("referer", ignoreCase = true) }?.value.orEmpty()
        val refererHost = Uri.parse(requestReferer).host.orEmpty().lowercase(Locale.ROOT)
        val refererIsYoutube = refererHost == "youtube.com" || refererHost.endsWith(".youtube.com") ||
            refererHost == "youtube-nocookie.com" || refererHost.endsWith(".youtube-nocookie.com")
        // An embedded player lives in a child frame while tab.url remains the
        // third-party parent URL. Allow only the player document/API bootstrap
        // from that parent; subsequent player assets are tied to a YouTube Referer.
        val requestIsYoutubePlayerBootstrap = requestHostIsYoutube &&
            (path.startsWith("/embed/") || path == "/iframe_api" || refererIsYoutube)
        // The first main-frame request can arrive before onPageStarted updates tab.url.
        if (!(pageIsYoutube || (request.isForMainFrame && requestHostIsYoutube) ||
                requestIsYoutubePlayerBootstrap || refererIsYoutube)
        ) return false
        val trustedCoreHost = host == "youtube.com" || host.endsWith(".youtube.com") || host in setOf(
            "youtubei.googleapis.com", "ytimg.com", "i.ytimg.com", "s.ytimg.com",
            "yt3.ggpht.com", "youtube-nocookie.com", "www.youtube-nocookie.com",
            "fonts.googleapis.com", "fonts.gstatic.com", "www.gstatic.com"
        )
        val googleVideoMedia = (host == "googlevideo.com" || host.endsWith(".googlevideo.com")) &&
            resourceType == AdBlockEngine.ResourceType.MEDIA
        if (!trustedCoreHost && !googleVideoMedia) return false
        // Keep player/API/thumbnail/font and actual media segments alive, but keep ad endpoints filtered.
        val adPath = listOf("/pagead/", "/ptracking", "/api/stats/ads", "ad_break", "get_midroll", "/pagead/lvz")
            .any { marker -> path.contains(marker) }
        if (adPath) return false
        if (googleVideoMedia) return true
        if (host == "fonts.googleapis.com") return resourceType == AdBlockEngine.ResourceType.STYLESHEET
        if (host == "fonts.gstatic.com") return resourceType == AdBlockEngine.ResourceType.FONT
        if (host == "yt3.ggpht.com" || host == "i.ytimg.com" || host == "s.ytimg.com" || host == "ytimg.com") {
            return resourceType == AdBlockEngine.ResourceType.IMAGE
        }
        return request.isForMainFrame || resourceType in setOf(
            AdBlockEngine.ResourceType.SUBDOCUMENT,
            AdBlockEngine.ResourceType.SCRIPT,
            AdBlockEngine.ResourceType.STYLESHEET,
            AdBlockEngine.ResourceType.IMAGE,
            AdBlockEngine.ResourceType.FONT,
            AdBlockEngine.ResourceType.XHR
        )
    }

    private fun guessResourceType(request: WebResourceRequest): AdBlockEngine.ResourceType {
        val url = request.url.toString().lowercase(Locale.ROOT)
        val accept = request.requestHeaders.entries.firstOrNull { it.key.equals("accept", true) }?.value.orEmpty()
        return when {
            accept.contains("image/", true) -> AdBlockEngine.ResourceType.IMAGE
            accept.contains("text/css", true) || url.substringBefore('?').endsWith(".css") -> AdBlockEngine.ResourceType.STYLESHEET
            accept.contains("font/", true) || url.substringBefore('?').let { it.endsWith(".woff") || it.endsWith(".woff2") || it.endsWith(".ttf") } -> AdBlockEngine.ResourceType.FONT
            url.substringBefore('?').let { it.endsWith(".js") || it.endsWith(".mjs") } -> AdBlockEngine.ResourceType.SCRIPT
            accept.contains("video/", true) || accept.contains("audio/", true) || url.substringBefore('?').let {
                it.endsWith(".mp4") || it.endsWith(".m3u8") || it.endsWith(".mp3") || it.endsWith(".webm")
            } -> AdBlockEngine.ResourceType.MEDIA
            accept.contains("text/html", true) -> AdBlockEngine.ResourceType.SUBDOCUMENT
            accept.contains("application/json", true) || accept.contains("text/plain", true) ||
                accept.contains("*/*", true) -> AdBlockEngine.ResourceType.XHR
            else -> AdBlockEngine.ResourceType.OTHER
        }
    }

    /**
     * Applies a small cosmetic fallback after the native filter's page scripts run.
     * The native engine remains responsible for network decisions; these selectors only
     * hide common third-party ad containers and never target the media delivery host.
     */
    private fun injectCosmeticRules(web: WebView) {
        val script = """
            (function(){
              try {
                var id = '__nqv_browser_cosmetic_filter';
                var style = document.getElementById(id);
                if (!style) {
                  style = document.createElement('style');
                  style.id = id;
                  style.textContent = [
                    '.adsbygoogle',
                    '[data-ad-client]',
                    '[data-ad-slot]',
                    '[id^="ad-container-"]',
                    '[id^="ad-slot-"]',
                    '[class*="advertisement-banner"]',
                    '[class*="sponsored-content"]',
                    'iframe[src*="doubleclick.net"]',
                    'iframe[src*="googlesyndication.com"]',
                    'iframe[src*="adservice.google.com"]'
                  ].join(',') + '{display:none!important;visibility:hidden!important;}';
                  (document.head || document.documentElement).appendChild(style);
                }
              } catch(e) {}
            })();
        """.trimIndent()
        web.evaluateJavascript(script, null)
    }

    private fun injectNativeCosmeticRules(web: WebView, pageUrl: String) {
        val tab = tabs.firstOrNull { it.webView === web } ?: return
        NativeAdBlockManager.cosmeticResourcesAsync(this, pageUrl) { resources ->
            if (resources == null || isFinishing || isDestroyed || tab !in tabs ||
                tab.webView !== web || tab.url != pageUrl || (web.url != null && web.url != pageUrl)
            ) {
                android.util.Log.d("NQV-AdblockRust", "COSMETIC_RESULT_STALE|tab=" + tab.id + "|url=" + pageUrl)
                return@cosmeticResourcesAsync
            }
            val css = resources.css()
            if (css.isNotBlank()) {
                val quotedCss = JSONObject.quote(css)
                web.evaluateJavascript(
                    "(function(){try{var id='__nqv_adblock_rust_css';var s=document.getElementById(id);" +
                        "if(!s){s=document.createElement('style');s.id=id;(document.head||document.documentElement).appendChild(s);}" +
                        "s.textContent=$quotedCss;}catch(e){}})()",
                    null
                )
            }
            if (resources.js.isNotBlank()) web.evaluateJavascript(resources.js, null)
        }
    }

    private fun applyDesktopSiteForUrl(web: WebView, pageUrl: String) {
        val uri = Uri.parse(pageUrl)
        val host = uri.host.orEmpty().lowercase(Locale.ROOT)
        val youtubeDesktopQuery = (host == "youtube.com" || host.endsWith(".youtube.com")) &&
            uri.getQueryParameter("app").equals("desktop", ignoreCase = true)
        val desktopRequested = prefs.getBoolean("desktop_site", false) || youtubeDesktopQuery
        val mobileUserAgent = WebSettings.getDefaultUserAgent(this).replace("; wv", "")
        val chromeVersion = Regex("Chrome/([0-9.]+)").find(mobileUserAgent)
            ?.groupValues?.getOrNull(1) ?: "131.0.0.0"
        val desktopUserAgent = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 " +
            "(KHTML, like Gecko) Chrome/$chromeVersion Safari/537.36"
        web.settings.userAgentString = if (desktopRequested) desktopUserAgent else mobileUserAgent
        // Chrome's Android "desktop site" mode uses a wide layout viewport (~980 CSS px).
        // Set UA + wide viewport before the main-frame request, not after content renders.
        web.settings.useWideViewPort = true
        web.settings.loadWithOverviewMode = true
        android.util.Log.i(
            "NQV-YouTube-WebView",
            "DESKTOP_UA_APPLIED enabled=$desktopRequested chrome=$chromeVersion host=$host url=$pageUrl"
        )
    }

    private fun installMediaPlaybackHooks(web: WebView) {
        // Every async event carries the generation at which its play() request started.
        // Trusted media-surface gestures are explicit Play; passive callbacks are not.
        val initialGeneration = MediaPlaybackService.currentPlaybackIntentGeneration()
        val script = """
            (function(initialGeneration){
              var existing=Number(window.__nqvMediaIntentGeneration);
              if(!Number.isSafeInteger(existing)||existing<0)existing=initialGeneration;
              window.__nqvMediaIntentGeneration=Math.max(existing,initialGeneration);
              if(window.__nqvMediaBridgeInstalled)return true;
              window.__nqvMediaBridgeInstalled=true;
              var prototype=HTMLMediaElement.prototype;
              var originalPlay=prototype.play;
              var records=new WeakMap();
              var gestureGeneration=-1;
              var gestureAt=0;
              var currentGeneration=function(){
                var value=Number(window.__nqvMediaIntentGeneration);
                return Number.isSafeInteger(value)&&value>=0?value:initialGeneration;
              };
              var isMediaTarget=function(event){
                var path=event&&typeof event.composedPath==='function'?event.composedPath():[event&&event.target];
                return path.some(function(node){return node&&(node.tagName==='AUDIO'||node.tagName==='VIDEO');});
              };
              var rememberGesture=function(event){
                if(!event||!event.isTrusted||!isMediaTarget(event))return;
                gestureGeneration=currentGeneration();
                gestureAt=Date.now();
              };
              ['pointerdown','touchstart','keydown','click'].forEach(function(name){
                document.addEventListener(name,rememberGesture,true);
              });
              var freshGesture=function(){
                var activated=false;
                try{activated=!!(navigator.userActivation&&navigator.userActivation.isActive);}catch(ignore){}
                return activated||(gestureGeneration===currentGeneration()&&Date.now()-gestureAt<=2500);
              };
              var emitPlaying=function(media,record){
                if(!media.paused&&!media.ended){
                  try{
                    console.log('NQV_MEDIA_PLAYING|'+record.generation+'|'+
                      (record.userInitiated?'1':'0')+'|'+encodeURIComponent(document.title)+'|'+
                      encodeURIComponent(location.href));
                  }catch(ignore){}
                }
              };
              if(originalPlay&&!originalPlay.__nqvWrapped){
                var wrappedPlay=function(){
                  var media=this;
                  var record={generation:currentGeneration(),userInitiated:freshGesture()};
                  records.set(media,record);
                  var result=originalPlay.apply(media,arguments);
                  var notify=function(){emitPlaying(media,record);};
                  if(result&&typeof result.then==='function')result.then(notify).catch(function(){});
                  else setTimeout(notify,0);
                  return result;
                };
                wrappedPlay.__nqvWrapped=true;
                prototype.play=wrappedPlay;
              }
              document.addEventListener('playing',function(event){
                var media=event.target;
                if(!media||(media.tagName!=='AUDIO'&&media.tagName!=='VIDEO'))return;
                var record=records.get(media);
                if(freshGesture()){
                  record={generation:currentGeneration(),userInitiated:true};
                  records.set(media,record);
                }
                if(!record)record={generation:currentGeneration(),userInitiated:false};
                emitPlaying(media,record);
              },true);
              var reportIdle=function(kind,delay,generation){
                setTimeout(function(){
                  var items=Array.from(document.querySelectorAll('audio,video'));
                  var active=items.some(function(media){return !media.paused&&!media.ended&&media.readyState>0;});
                  if(!active){
                    try{
                      console.log('NQV_MEDIA_'+kind+'|'+generation+'|'+
                        encodeURIComponent(document.title)+'|'+encodeURIComponent(location.href));
                    }catch(ignore){}
                  }
                },delay);
              };
              document.addEventListener('pause',function(event){
                var media=event.target;
                if(media&&(media.tagName==='AUDIO'||media.tagName==='VIDEO')){
                  var record=records.get(media);
                  reportIdle('PAUSED',650,record?record.generation:currentGeneration());
                }
              },true);
              document.addEventListener('ended',function(event){
                var media=event.target;
                if(media&&(media.tagName==='AUDIO'||media.tagName==='VIDEO')){
                  var record=records.get(media);
                  reportIdle('ENDED',250,record?record.generation:currentGeneration());
                }
              },true);
              return true;
            })(__NQV_INITIAL_GENERATION__)
        """.trimIndent().replace("__NQV_INITIAL_GENERATION__", initialGeneration.toString())
        web.evaluateJavascript(script) { result ->
            android.util.Log.i(
                "NQV-MediaPlayback",
                "MEDIA_BRIDGE_HOOK_INSTALLED generation=$initialGeneration result=$result"
            )
        }
    }


    private fun handleWebConsoleMessage(tab: BrowserTab, message: String) {
        when {
            message.startsWith("NQV_HOME_LIQUID_TOUCH_DOWN|") ||
                message.startsWith("NQV_VIDEO_TOUCH_DOWN|") -> {
                if (::root.isInitialized && root.isAttachedToWindow) {
                    root.performHapticFeedback(android.view.HapticFeedbackConstants.CONTEXT_CLICK)
                }
            }
            message == "NQV_HOME_INCOGNITO" -> openPrivateMode()
            message == "NQV_HOME_SUGGEST_HIDE" -> dismissHomeSuggestionsPopup()
            message.startsWith("NQV_HOME_SUGGEST|") -> {
                val query = Uri.decode(message.substringAfter('|')).trim()
                val generation = ++homeSuggestionGeneration
                dismissHomeSuggestionsPopup(invalidateGeneration = false)
                if (query.length >= 2 && query.length <= 120) {
                    fetchGoogleSuggestions(query) { suggestions ->
                        if (generation == homeSuggestionGeneration &&
                            tab in tabs && activeTab === tab && isHomeSearchTab(tab)
                        ) {
                            android.util.Log.i(
                                "NQV-SearchSuggest",
                                "HOME_SUGGESTIONS_FETCHED queryLength=${query.length} count=${suggestions.size}"
                            )
                            showHomeSuggestionPopup(tab, query, suggestions, generation)
                        }
                    }
                }
            }
            message == "NQV_HOME_BOOKMARKS" -> showBookmarks()
            message == "NQV_HOME_EDIT_FAVORITES" -> showFavoriteEditor()
            message.startsWith("NQV_HOME_SEARCH_FOCUS|") -> {
                if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
                    android.util.Log.i("NQV-Navigation", "HOME_SEARCH_FOCUS|tabId=${tab.id}|" + message.substringAfter('|'))
                }
            }
            message.startsWith("NQV_HOME_SEARCH_BLUR|") -> {
                if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
                    android.util.Log.i("NQV-Navigation", "HOME_SEARCH_BLUR|tabId=${tab.id}|" + message.substringAfter('|'))
                }
            }
            message.startsWith("NQV_HOME_SEARCH_ENTER_KEYDOWN|") -> {
                if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
                    android.util.Log.i(
                        "NQV-Navigation",
                        "HOME_SEARCH_ENTER_KEYDOWN|tabId=${tab.id}|" + message.substringAfter('|')
                    )
                }
            }
            message.startsWith("NQV_HOME_SEARCH_SUBMIT|") -> {
                if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
                    android.util.Log.i(
                        "NQV-Navigation",
                        "HOME_SEARCH_FORM_SUBMIT_SEEN|tabId=${tab.id}|" + message.substringAfter('|')
                    )
                }
            }
            message.startsWith("NQV_HOME_SEARCH|") -> {
                if (tab in tabs && activeTab === tab && isHomeSearchTab(tab)) {
                    val query = Uri.decode(message.substringAfter('|'))
                    val sourceTabId = tab.id
                    // console.log is delivered while Chromium is still dispatching the
                    // form-submit event. Do not call WebView.loadUrl re-entrantly from
                    // WebChromeClient.onConsoleMessage: enqueue the app navigation after
                    // preventDefault and the renderer's current event have unwound.
                    uiHandler.post {
                        if (tab in tabs && activeTab === tab && isHomeSearchTab(tab)) {
                            android.util.Log.i("NQV-Home", "SEARCH_SUBMITTED length=${query.length}")
                            if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
                                android.util.Log.i(
                                    "NQV-Navigation",
                                    "ADDRESS_SUBMIT_RECEIVED|source=home-search|tabId=$sourceTabId|url=" + Uri.encode(query)
                                )
                            }
                            navigate(query)
                        } else {
                            android.util.Log.w(
                                "NQV-Navigation",
                                "HOME_SEARCH_DISPATCH_DROPPED|tabId=$sourceTabId|reason=tab-no-longer-active-home"
                            )
                        }
                    }
                } else {
                    android.util.Log.w(
                        "NQV-Navigation",
                        "HOME_SEARCH_SUBMISSION_IGNORED|inTabs=${tab in tabs}|" +
                            "active=${activeTab === tab}|home=${isHomeSearchTab(tab)}|" +
                            "tabUrl=${Uri.encode(tab.url)}|webViewUrl=${Uri.encode(tab.webView.url.orEmpty())}"
                    )
                    android.util.Log.w("NQV-Home", "SEARCH_SUBMISSION_IGNORED inactive-or-non-home-tab")
                }
            }
            message.startsWith("NQV_MEDIA_PAUSED|") -> {
                val fields = message.split('|', limit = 4)
                val intentGeneration = fields.getOrNull(1)?.toLongOrNull() ?: -1L
                if (tab === mediaPlaybackTab && tab in tabs &&
                    MediaPlaybackService.isCurrentPlaybackIntentGeneration(intentGeneration)
                ) {
                    android.util.Log.i(
                        "NQV-MediaPlayback",
                        "PAGE_MEDIA_PAUSED tabId=${tab.id} generation=$intentGeneration active=${activeTab === tab}"
                    )
                    updateBackgroundPlaybackVisibilityRetention(tab, mediaPlaying = false)
                    mediaServiceActive = MediaPlaybackService.noteWebMediaPaused(
                        this, tab.title, tab.url, intentGeneration
                    ) || mediaServiceActive
                } else {
                    android.util.Log.d(
                        "NQV-MediaPlayback",
                        "PAGE_MEDIA_PAUSED_IGNORED_STALE tabId=${tab.id} eventGeneration=$intentGeneration " +
                            "currentGeneration=${MediaPlaybackService.currentPlaybackIntentGeneration()}"
                    )
                }
            }
            message.startsWith("NQV_MEDIA_ENDED|") -> {
                val fields = message.split('|', limit = 4)
                val intentGeneration = fields.getOrNull(1)?.toLongOrNull() ?: -1L
                if (tab === mediaPlaybackTab && tab in tabs &&
                    MediaPlaybackService.isCurrentPlaybackIntentGeneration(intentGeneration)
                ) {
                    android.util.Log.i(
                        "NQV-MediaPlayback",
                        "PAGE_MEDIA_ENDED tabId=${tab.id} generation=$intentGeneration url=${Uri.encode(tab.url)}"
                    )
                    updateBackgroundPlaybackVisibilityRetention(tab, mediaPlaying = false)
                    mediaServiceActive = MediaPlaybackService.noteWebMediaEnded(this, intentGeneration)
                } else {
                    android.util.Log.d(
                        "NQV-MediaPlayback",
                        "PAGE_MEDIA_ENDED_IGNORED_STALE tabId=${tab.id} eventGeneration=$intentGeneration " +
                            "currentGeneration=${MediaPlaybackService.currentPlaybackIntentGeneration()}"
                    )
                }
            }
            message.startsWith("NQV_MEDIA_PLAYING|") -> {
                if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0 &&
                    recoveryProbeSuppressMediaBridge
                ) {
                    android.util.Log.i(
                        "NQV-MediaPlayback",
                        "RECOVERY_TEST_MEDIA_BRIDGE_SUPPRESSED tabActive=" + (activeTab === tab)
                    )
                } else {
                    val fields = message.split('|', limit = 5)
                    val intentGeneration = fields.getOrNull(1)?.toLongOrNull()
                    val userInitiated = fields.getOrNull(2) == "1"
                    if (intentGeneration == null) {
                        android.util.Log.w(
                            "NQV-MediaPlayback",
                            "MEDIA_PLAYING_EVENT_IGNORED reason=missing-intent-generation"
                        )
                    } else {
                        promoteWebMediaToForeground(
                            tab,
                            Uri.decode(fields.getOrElse(3) { "" }),
                            Uri.decode(fields.getOrElse(4) { "" }),
                            intentGeneration,
                            userInitiated
                        )
                    }
                }
            }
            message.startsWith("NQV_VIDEO_TOOLS_BOUNDS|") -> {
                val payload = message.substringAfter('|').trim()
                if (payload == "clear") {
                    videoSurfaceBoundsByTab.remove(tab)
                    videoToolbarBoundsByTab.remove(tab)
                    if (videoSurfaceTapDownTab === tab) {
                        videoSurfaceTapDownTab = null
                        videoSurfaceTapDownInside = false
                        videoToolbarTapDownInside = false
                    }
                } else if (tab in tabs) {
                    val values = payload.split(',').map { it.trim().toFloatOrNull() }
                    val bounds = values.mapNotNull { it }
                    if (bounds.size == 4 && bounds.all { it.isFinite() && it in -4f..4f } &&
                        bounds[2] > bounds[0] && bounds[3] > bounds[1]
                    ) {
                        videoSurfaceBoundsByTab[tab] = VideoSurfaceBounds(
                            bounds[0], bounds[1], bounds[2], bounds[3]
                        )
                    } else {
                        videoSurfaceBoundsByTab.remove(tab)
                    }
                }
            }
            message.startsWith("NQV_VIDEO_TOOLS_TOOLBAR_BOUNDS|") -> {
                val payload = message.substringAfter('|').trim()
                if (payload == "clear") {
                    videoToolbarBoundsByTab.remove(tab)
                    if (videoSurfaceTapDownTab === tab) videoToolbarTapDownInside = false
                } else if (tab in tabs) {
                    val values = payload.split(',').map { it.trim().toFloatOrNull() }
                    val bounds = values.mapNotNull { it }
                    if (bounds.size == 4 && bounds.all { it.isFinite() && it in -4f..4f } &&
                        bounds[2] > bounds[0] && bounds[3] > bounds[1]
                    ) {
                        videoToolbarBoundsByTab[tab] = VideoSurfaceBounds(
                            bounds[0], bounds[1], bounds[2], bounds[3]
                        )
                    } else {
                        videoToolbarBoundsByTab.remove(tab)
                    }
                }
            }
            message == "NQV_VIDEO_TOOLS_READY" || message.startsWith("NQV_VIDEO_TOOLS_READY|nonce=") -> {
                val nonce = message.substringAfter("|nonce=", "")
                android.util.Log.i(
                    "NQV-VideoTools",
                    "GUIDE_READY_EVENT nonce=$nonce tabActive=${activeTab === tab} privateMode=$privateMode"
                )
                if (activeTab === tab) showVideoToolbarGuideOnce(nonce)
            }
            message.startsWith("NQV_VIDEO_DOWNLOAD|") -> {
                val fields = message.split('|')
                downloadVideoFromPage(
                    tab,
                    Uri.decode(fields.getOrElse(1) { "" }),
                    Uri.decode(fields.getOrElse(2) { "video/mp4" })
                )
            }
            message == "NQV_VIDEO_BACKGROUND_AUDIO" -> enableBackgroundAudioForTab(tab)
            message == "NQV_VIDEO_PIP" -> enterVideoPictureInPicture(tab)
            message == "NQV_VIDEO_CINEMA_ON" -> showToast("Đã bật chế độ phim ảnh.")
            message == "NQV_VIDEO_CINEMA_OFF" -> showToast("Đã tắt chế độ phim ảnh.")
        }
    }

    private fun promoteWebMediaToForeground(
        tab: BrowserTab,
        title: String,
        url: String,
        intentGeneration: Long,
        userInitiated: Boolean
    ) {
        if (privateMode || !backgroundPlaybackEnabled() || tab !in tabs) {
            android.util.Log.i("NQV-MediaPlayback", "MEDIA_PLAYING_EVENT_IGNORED reason=feature-or-tab")
            return
        }
        val currentGeneration = MediaPlaybackService.currentPlaybackIntentGeneration()
        if (intentGeneration != currentGeneration) {
            android.util.Log.i(
                "NQV-MediaPlayback",
                "MEDIA_PLAYING_EVENT_IGNORED reason=stale-generation eventGeneration=$intentGeneration " +
                    "currentGeneration=$currentGeneration userInitiated=$userInitiated"
            )
            return
        }
        if (MediaPlaybackService.isPlaybackBlockedByUserIntent && !userInitiated) {
            android.util.Log.i(
                "NQV-MediaPlayback",
                "MEDIA_PLAYING_EVENT_IGNORED reason=explicit-user-intent-latch generation=$intentGeneration " +
                    "userInitiated=$userInitiated"
            )
            return
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            tab.webView.setRendererPriorityPolicy(WebView.RENDERER_PRIORITY_IMPORTANT, false)
        }
        MediaPlaybackService.setActiveWebView(tab.webView)
        mediaRecoveryGate.beginSession(tab.id)
        mediaPlaybackTab = tab
        val safeTitle = title.takeIf { it.isNotBlank() } ?: tab.title
        val safeUrl = url.takeIf { it.startsWith("http", true) } ?: tab.url
        mediaServiceActive = MediaPlaybackService.resumeFromPage(
            this, safeTitle, safeUrl, intentGeneration, userInitiated
        )
        requestMediaNotificationPermissionIfNeeded()
        android.util.Log.i(
            "NQV-MediaPlayback",
            "MEDIA_PLAYING_EVENT generation=$intentGeneration userInitiated=$userInitiated " +
                "serviceCommandAccepted=$mediaServiceActive foreground=${MediaPlaybackService.isForegroundActive()}"
        )
    }

    private fun enableBackgroundAudioForTab(tab: BrowserTab) {
        if (privateMode || tab !in tabs) {
            showToast("Phát nền không khả dụng trong cửa sổ ẩn danh.")
            return
        }
        prefs.edit().putBoolean("background_playback_enabled", true).apply()
        tabs.forEach { it.webView.settings.mediaPlaybackRequiresUserGesture = false }
        MediaPlaybackService.setActiveWebView(tab.webView)
        mediaRecoveryGate.beginSession(tab.id)
        mediaPlaybackTab = tab
        mediaServiceActive = MediaPlaybackService.requestExplicitPlay(this)
        requestMediaNotificationPermissionIfNeeded()
        showToast(if (mediaServiceActive) "Đã kích hoạt audio nền. Dùng thông báo để điều khiển." else "Không khởi động được dịch vụ phát nền.")
    }

    private fun requestMediaNotificationPermissionIfNeeded() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS) !=
            android.content.pm.PackageManager.PERMISSION_GRANTED
        ) {
            requestPermissions(arrayOf(android.Manifest.permission.POST_NOTIFICATIONS), 4108)
        }
    }

    private fun downloadVideoFromPage(tab: BrowserTab, sourceUrl: String, mimeType: String) {
        if (tab !in tabs || activeTab !== tab) {
            showToast("Hãy mở tab đang phát video để tải xuống.")
            return
        }
        val uri = runCatching { Uri.parse(sourceUrl) }.getOrNull()
        val scheme = uri?.scheme.orEmpty().lowercase(Locale.ROOT)
        val mediaPath = uri?.path.orEmpty().lowercase(Locale.ROOT)
        if (scheme == "blob" || scheme == "data" || mediaPath.endsWith(".m3u8") ||
            mediaPath.endsWith(".mpd") || mediaPath.endsWith(".m4s")
        ) {
            showToast("Nguồn video này là stream/blob hoặc có phân đoạn; không thể tải thành một tệp video ngoại tuyến.")
            return
        }
        if ((scheme != "https" && scheme != "http") || uri?.host.isNullOrBlank()) {
            showToast("Trang không cung cấp liên kết video trực tiếp có thể tải.")
            return
        }
        downloadFile(sourceUrl, tab.webView.settings.userAgentString, "", mimeType.ifBlank { "video/mp4" })
    }

    private fun showVideoToolbarGuideOnce(acceptanceNonce: String = "") {
        if (prefs.getBoolean("video_toolbar_guide_shown", false)) {
            android.util.Log.i("NQV-VideoTools", "GUIDE_SKIP reason=already-acknowledged nonce=$acceptanceNonce")
            return
        }
        if (videoToolbarGuideDialogShowing || isFinishing || isDestroyed) {
            android.util.Log.i(
                "NQV-VideoTools",
                "GUIDE_SKIP reason=dialog-already-open-or-activity-unavailable nonce=$acceptanceNonce"
            )
            return
        }

        // Do not persist the one-time flag before a real dialog has been shown.
        // Persist on dismissal so a failed window presentation cannot silently
        // consume the first-run tutorial.
        videoToolbarGuideDialogShowing = true
        android.util.Log.i("NQV-VideoTools", "GUIDE_SHOW_REQUEST nonce=$acceptanceNonce")
        try {
            showGlassDialog(
                AlertDialog.Builder(this)
                    .setTitle("Thanh công cụ video NQV")
                    .setMessage(
                        "Tải video: lưu video có liên kết tệp trực tiếp, nếu máy chủ cho phép.\n\n" +
                        "Nghe nền audio: bật phát nền và tiếp tục âm thanh khi chuyển ứng dụng hoặc tắt màn hình.\n\n" +
                        "Ghim video: chuyển NQV Browser sang cửa sổ Picture-in-Picture khi Android hỗ trợ.\n\n" +
                        "Chế độ phim ảnh: làm tối nền và căn video để xem tập trung.\n\n" +
                        "Video dùng blob, stream phân đoạn hoặc DRM có thể không tải trực tiếp được."
                    )
                    .setPositiveButton("Tôi đã hiểu", null),
                onDismiss = {
                    // commit() performs a synchronous disk write. Read back the same
                    // SharedPreferences instance so both in-memory and persisted
                    // state are checked before reporting a successful acknowledgement.
                    val committed = prefs.edit()
                        .putBoolean("video_toolbar_guide_shown", true)
                        .commit()
                    val persisted = prefs.getBoolean("video_toolbar_guide_shown", false)
                    videoToolbarGuideDialogShowing = false
                    android.util.Log.i(
                        "NQV-VideoTools",
                        "GUIDE_DISMISSED nonce=$acceptanceNonce commit=$committed persisted=$persisted preference=nqv_browser/video_toolbar_guide_shown"
                    )
                    if (!committed || !persisted) {
                        android.util.Log.e(
                            "NQV-VideoTools",
                            "GUIDE_PREFERENCE_PERSIST_FAILED nonce=$acceptanceNonce commit=$committed persisted=$persisted"
                        )
                    }
                }
            )
        } catch (error: Exception) {
            videoToolbarGuideDialogShowing = false
            android.util.Log.e("NQV-VideoTools", "GUIDE_SHOW_FAILED nonce=$acceptanceNonce", error)
        }
    }

    private fun enterVideoPictureInPicture(tab: BrowserTab) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) {
            showToast("Thiết bị chưa hỗ trợ Picture-in-Picture.")
            return
        }
        if (tab !in tabs || activeTab !== tab) {
            showToast("Hãy giữ tab video đang mở trước khi ghim.")
            return
        }
        val params = PictureInPictureParams.Builder().setAspectRatio(Rational(16, 9)).build()
        runCatching {
            pipPendingTabId = tab.id
            setBrowserFullscreen(true)
            val entered = enterPictureInPictureMode(params)
            android.util.Log.i("NQV-VideoTools", "PIP_ENTER_REQUESTED accepted=" + entered)
            if (!entered) {
                pipPendingTabId = null
                setBrowserFullscreen(false)
                showToast("Android chưa cho phép ghim video ở trạng thái hiện tại.")
            }
        }.onFailure {
            pipPendingTabId = null
            setBrowserFullscreen(false)
            android.util.Log.w("NQV-VideoTools", "PIP_ENTER_FAILED", it)
            showToast("Không thể ghim video: " + (it.message ?: "lỗi hệ thống"))
        }
    }

    private fun applyPageTranslation(tab: BrowserTab) {
        val requestId = System.nanoTime().toString()
        val tabIsRegistered = tabs.any { it === tab }
        if (!tabIsRegistered) {
            android.util.Log.w("NQV-Translate", "TRANSLATION_REQUEST_REJECTED request=" + requestId + " reason=tab_not_registered")
            return
        }
        if (isInternalStart(tab.url)) {
            android.util.Log.w("NQV-Translate", "TRANSLATION_REQUEST_REJECTED request=" + requestId + " reason=internal_start")
            return
        }
        android.util.Log.i(
            "NQV-Translate",
            "TRANSLATION_EXTRACT_START request=" + requestId + " tab=" + tab.id.take(8) +
                " host=" + Uri.parse(tab.url).host.orEmpty()
        )
        val extractScript = runCatching {
            assets.open("nqv-translation-extract.js")
                .bufferedReader(Charsets.UTF_8)
                .use { it.readText() }
        }.getOrElse { error ->
            android.util.Log.e(
                "NQV-Translate",
                "TRANSLATION_EXTRACT_ASSET_FAILED request=" + requestId +
                    " asset=nqv-translation-extract.js",
                error
            )
            showToast("Không tải được bộ trích xuất văn bản để dịch trang.")
            return
        }
        if (extractScript.isBlank()) {
            android.util.Log.e("NQV-Translate", "TRANSLATION_EXTRACT_ASSET_EMPTY request=" + requestId)
            showToast("Bộ trích xuất văn bản dịch trang đang trống.")
            return
        }
        android.util.Log.i(
            "NQV-Translate",
            "TRANSLATION_EXTRACT_SCRIPT_READY request=" + requestId + " chars=" + extractScript.length
        )
        tab.webView.evaluateJavascript(extractScript) { result ->
            android.util.Log.i(
                "NQV-Translate",
                "TRANSLATION_EXTRACT_CALLBACK request=" + requestId +
                    " resultNull=" + (result == null) +
                    " resultLength=" + (result?.length ?: -1)
            )
            if (result.isNullOrBlank() || result.trim() == "null") {
                android.util.Log.e(
                    "NQV-Translate",
                    "TRANSLATION_EXTRACT_CALLBACK_NULL request=" + requestId +
                        " url=" + Uri.encode(tab.url) +
                        " raw=" + (result ?: "<null>")
                )
                // Keep this probe intentionally tiny and independent of the main
                // extractor so a JS parse/runtime failure is not reported as an
                // ordinary page with no translatable text.
                val probeScript =
                    "(function(){try{return {readyState:document.readyState||'unknown'," +
                        "bodyPresent:!!document.body," +
                        "bodyTextLength:document.body?String(document.body.innerText||'').length:0," +
                        "title:String(document.title||''),url:String(location&&location.href||'')}}catch(e){" +
                        "return {probeError:String(e&&e.message||e)}}})()"
                tab.webView.evaluateJavascript(probeScript) { probe ->
                    android.util.Log.e(
                        "NQV-Translate",
                        "TRANSLATION_EXTRACT_NULL_DIAGNOSTIC request=" + requestId +
                            " probe=" + (probe ?: "<null>")
                    )
                }
                showToast("JavaScript trích xuất văn bản không trả kết quả. Hãy tải lại trang rồi thử dịch.")
                return@evaluateJavascript
            }

            val extraction = runCatching { JSONObject(result) }.getOrElse { error ->
                android.util.Log.e(
                    "NQV-Translate",
                    "TRANSLATION_EXTRACT_RESULT_PARSE_FAILED request=" + requestId +
                        " raw=" + result.take(1200),
                    error
                )
                showToast("Không đọc được kết quả trích xuất văn bản của trang.")
                return@evaluateJavascript
            }
            val diagnostics = extraction.optJSONObject("diagnostics")
            if (!extraction.optBoolean("ok", false)) {
                val reason = extraction.optString("error", "unknown_extraction_error")
                android.util.Log.e(
                    "NQV-Translate",
                    "TRANSLATION_EXTRACT_SCRIPT_FAILED request=" + requestId +
                        " reason=" + reason +
                        " nodeCount=" + extraction.optInt("nodeCount", 0) +
                        " skipped=" + extraction.optInt("skippedCount", 0) +
                        " diagnostics=" + (diagnostics?.toString() ?: "{}") +
                        " stack=" + extraction.optString("stack", "")
                )
                showToast(
                    if (reason == "no_visible_text_nodes") {
                        "Trang không có đoạn văn bản hiển thị phù hợp để dịch."
                    } else {
                        "Lỗi JavaScript khi trích xuất văn bản: " + reason
                    }
                )
                return@evaluateJavascript
            }

            val nodes = extraction.optJSONArray("nodes")
            if (nodes == null || nodes.length() == 0) {
                android.util.Log.e(
                    "NQV-Translate",
                    "TRANSLATION_EXTRACT_RESULT_INVALID request=" + requestId +
                        " reason=nodes_missing nodeCount=" + extraction.optInt("nodeCount", 0) +
                        " diagnostics=" + (diagnostics?.toString() ?: "{}")
                )
                showToast("Trang không trả về danh sách văn bản có thể dịch.")
                return@evaluateJavascript
            }
            val originals = (0 until nodes.length()).map { nodes.optString(it) }
            android.util.Log.i(
                "NQV-Translate",
                "TRANSLATION_EXTRACTED request=" + requestId +
                    " nodes=" + originals.size +
                    " chars=" + originals.sumOf { it.length }
            )
            showToast("Đang nhận diện ngôn ngữ và tải mô hình dịch nếu cần…")
            if (pageTranslationEngine == null) pageTranslationEngine = PageTranslationEngine(this)
            val engine = pageTranslationEngine
            if (engine == null) {
                android.util.Log.e("NQV-Translate", "TRANSLATION_ENGINE_UNAVAILABLE request=" + requestId)
                showToast("Không khởi tạo được bộ dịch trên thiết bị.")
                return@evaluateJavascript
            }
            engine.translateToVietnamese(originals) { translated, sourceLanguage, error ->
                if (isFinishing || isDestroyed || !tabs.any { it === tab }) {
                    android.util.Log.w("NQV-Translate", "TRANSLATION_RESULT_DISCARDED request=" + requestId + " reason=activity_or_tab_gone")
                    return@translateToVietnamese
                }
                if (translated == null) {
                    showToast(error ?: "Không thể dịch trang.")
                    android.util.Log.w(
                        "NQV-Translate",
                        "TRANSLATION_FAILED request=" + requestId +
                            " source=" + sourceLanguage + " error=" + error
                    )
                    return@translateToVietnamese
                }
                if (translated.size != originals.size || translated.any { it.isBlank() }) {
                    android.util.Log.e(
                        "NQV-Translate",
                        "TRANSLATION_RESULT_INVALID request=" + requestId +
                            " source=" + sourceLanguage +
                            " sourceNodes=" + originals.size +
                            " translatedNodes=" + translated.size +
                            " blankTranslations=" + translated.count { it.isBlank() }
                    )
                    showToast("Bộ dịch trả về kết quả không đầy đủ; nội dung trang được giữ nguyên.")
                    return@translateToVietnamese
                }

                val payload = JSONArray()
                translated.forEach { payload.put(it) }
                val showGoogleAttribution = !sourceLanguage.equals("vi", ignoreCase = true)
                val applyScript = """
                    (function(values, showGoogleAttribution){
                      var nodes = window.__nqvTranslationNodes || [];
                      var applied = 0;
                      var failures = [];
                      for (var i = 0; i < values.length; i++) {
                        var node = nodes[i];
                        if (!node || !node.isConnected) {
                          failures.push('node_disconnected_' + i);
                          continue;
                        }
                        try {
                          node.nodeValue = values[i];
                          applied++;
                        } catch (e) {
                          failures.push('node_' + i + ':' + String(e && e.message || e));
                        }
                      }
                      var ok = applied === values.length && failures.length === 0;
                      window.__nqvPageTranslated = ok;
                      var badgeId = '__nqv_google_translate_attribution';
                      var badge = document.getElementById(badgeId);
                      if (ok && showGoogleAttribution) {
                        if (!badge) {
                          badge = document.createElement('a');
                          badge.id = badgeId;
                          badge.href = 'https://translate.google.com/';
                          badge.target = '_blank';
                          badge.rel = 'noopener noreferrer';
                          badge.setAttribute('role', 'note');
                          badge.setAttribute('aria-label', 'Powered by Google Translate');
                          badge.setAttribute('data-nqv-ignore-translation', 'true');
                          badge.style.cssText = 'position:fixed;left:12px;bottom:12px;z-index:2147483647;display:inline-flex;align-items:center;padding:7px 10px;border:1px solid rgba(95,99,104,.28);border-radius:8px;background:rgba(255,255,255,.97);color:#5f6368;font:500 12px/1.25 Roboto,Arial,sans-serif;letter-spacing:.1px;text-decoration:none;box-shadow:0 2px 8px rgba(60,64,67,.18);max-width:calc(100vw - 24px);';
                          (document.body || document.documentElement).appendChild(badge);
                        }
                        badge.textContent = 'Powered by Google Translate';
                      } else if (badge) {
                        badge.remove();
                        badge = null;
                      }
                      var attributionText = badge ? String(badge.textContent || '').trim() : '';
                      var attributionHref = badge ? String(badge.href || '') : '';
                      var attributionPresent = !!badge && attributionText === 'Powered by Google Translate' &&
                        attributionHref.indexOf('https://translate.google.com/') === 0;
                      return {
                        ok: ok,
                        applied: applied,
                        expected: values.length,
                        currentNodeCount: nodes.length,
                        failures: failures,
                        attributionPresent: attributionPresent,
                        attributionText: attributionText,
                        attributionHref: attributionHref
                      };
                    })($payload, $showGoogleAttribution)
                """.trimIndent()

                tab.webView.evaluateJavascript(applyScript) { applied ->
                    val applyResult = runCatching {
                        if (applied.isNullOrBlank() || applied.trim() == "null") null
                        else JSONObject(applied)
                    }.getOrNull()
                    val appliedCount = applyResult?.optInt("applied", -1) ?: -1
                    val expectedCount = applyResult?.optInt("expected", translated.size) ?: translated.size
                    val attributionPresent = applyResult?.optBoolean("attributionPresent", false) == true
                    val attributionOk = !showGoogleAttribution || (
                        attributionPresent &&
                        applyResult?.optString("attributionText") == "Powered by Google Translate" &&
                        applyResult.optString("attributionHref").startsWith("https://translate.google.com/")
                    )
                    val applyOk = applyResult?.optBoolean("ok", false) == true &&
                        appliedCount == translated.size &&
                        expectedCount == translated.size &&
                        attributionOk

                    android.util.Log.i(
                        "NQV-Translate",
                        "TRANSLATION_DOM_APPLY request=" + requestId +
                            " source=" + sourceLanguage +
                            " translated=" + translated.size +
                            " applied=" + appliedCount +
                            " attributionRequired=" + showGoogleAttribution +
                            " attributionPresent=" + attributionPresent +
                            " result=" + (applyResult?.toString() ?: (applied ?: "<null>"))
                    )
                    if (!applyOk) {
                        android.util.Log.e(
                            "NQV-Translate",
                            "TRANSLATION_DOM_APPLY_FAILED request=" + requestId +
                                " expected=" + translated.size +
                                " applied=" + appliedCount +
                                " result=" + (applyResult?.toString() ?: (applied ?: "<null>"))
                        )
                        showToast("Đã dịch nhưng không thể cập nhật đầy đủ nội dung trang.")
                        return@evaluateJavascript
                    }

                    android.util.Log.i(
                        "NQV-Translate",
                        "TRANSLATION_APPLIED source=" + sourceLanguage + " nodes=" + appliedCount +
                            " attributionRequired=" + showGoogleAttribution +
                            " attributionPresent=" + attributionPresent
                    )
                    showToast("Đã dịch nội dung trang bằng Google Translate.")
                }
            }
        }
    }

    private fun restorePageTranslation(tab: BrowserTab) {
        if (tab !in tabs) return
        val restoreScript = """
            (function(){
              try {
                var nodes=window.__nqvTranslationNodes||[];
                var originals=window.__nqvTranslationOriginals||[];
                var expected=Math.min(nodes.length,originals.length);
                var restored=0;
                var failures=[];
                var attribution=document.getElementById('__nqv_google_translate_attribution');
                if(attribution) attribution.remove();
                var attributionRemoved=!document.getElementById('__nqv_google_translate_attribution');
                for(var i=0;i<expected;i++){
                  var node=nodes[i];
                  if(!node||!node.isConnected){
                    failures.push('node_disconnected_'+i);
                    continue;
                  }
                  try {
                    node.nodeValue=originals[i];
                    if(node.nodeValue===originals[i]) restored++;
                    else failures.push('node_mismatch_'+i);
                  } catch(e) {
                    failures.push('node_'+i+':'+String(e&&e.message||e));
                  }
                }
                window.__nqvPageTranslated=false;
                return JSON.stringify({
                  expected:expected,
                  totalNodes:nodes.length,
                  totalOriginals:originals.length,
                  restored:restored,
                  failureCount:failures.length,
                  failures:failures,
                  translatedFlag:window.__nqvPageTranslated===true,
                  attributionRemoved:attributionRemoved,
                  allOriginalsRestored:nodes.length===originals.length &&
                    restored===nodes.length && failures.length===0 && attributionRemoved
                });
              } catch(e) {
                return JSON.stringify({error:String(e),allOriginalsRestored:false});
              }
            })()
        """.trimIndent()
        tab.webView.evaluateJavascript(restoreScript) { rawResult ->
            if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) == 0) {
                return@evaluateJavascript
            }
            val result = runCatching {
                val parsed = org.json.JSONTokener(rawResult ?: "null").nextValue()
                when (parsed) {
                    is String -> JSONObject(parsed)
                    is JSONObject -> parsed
                    else -> JSONObject()
                }
            }.getOrDefault(JSONObject())
            android.util.Log.i(
                "NQV-Translate",
                "TRANSLATION_RESTORED expected=" + result.optInt("expected", -1) +
                    " restored=" + result.optInt("restored", -1) +
                    " allOriginalsRestored=" + result.optBoolean("allOriginalsRestored", false) +
                    " translatedFlag=" + result.optBoolean("translatedFlag", true) +
                    " failureCount=" + result.optInt("failureCount", -1) +
                    " attributionRemoved=" + result.optBoolean("attributionRemoved", false) +
                    " totalNodes=" + result.optInt("totalNodes", -1) +
                    " totalOriginals=" + result.optInt("totalOriginals", -1) +
                    " error=" + result.optString("error", "none")
            )
        }
    }

    private fun togglePageTranslation() {
        val enabled = !prefs.getBoolean("translate_to_vietnamese", false)
        prefs.edit().putBoolean("translate_to_vietnamese", enabled).apply()
        val tab = activeTab
        android.util.Log.i(
            "NQV-Translate",
            "TRANSLATION_TOGGLE enabled=" + enabled +
                " tabPresent=" + (tab != null) +
                " registered=" + (tab != null && tabs.any { it === tab }) +
                " internalStart=" + (tab?.let { isInternalStart(it.url) } ?: true) +
                " host=" + (tab?.let { Uri.parse(it.url).host.orEmpty() } ?: "none")
        )
        if (enabled) {
            if (tab != null) applyPageTranslation(tab)
        } else {
            tab?.let(::restorePageTranslation)
            showToast("Đã khôi phục ngôn ngữ gốc của trang.")
        }
    }

    private fun installYoutubeLayoutFixes(web: WebView, pageUrl: String) {
        val host = Uri.parse(pageUrl).host.orEmpty().lowercase(Locale.ROOT)
        if (host != "youtube.com" && !host.endsWith(".youtube.com") && host != "youtube-nocookie.com") return
        val script = """
            (function(){
              try{
                if(!document.getElementById('__nqv_youtube_layout_guard')){
                  var style=document.createElement('style');style.id='__nqv_youtube_layout_guard';
                  style.textContent=
                    'ytd-rich-item-renderer,ytd-video-renderer,ytd-compact-video-renderer{' +
                    'height:auto!important;min-height:0!important;overflow:visible!important;}' +
                    'ytd-rich-item-renderer #details,ytd-video-renderer #details,' +
                    'ytd-rich-item-renderer #meta,ytd-video-renderer #meta,' +
                    'ytd-rich-item-renderer #video-title,ytd-video-renderer #video-title{' +
                    'height:auto!important;min-height:2.6em!important;max-height:none!important;' +
                    'overflow:visible!important;line-height:1.3!important;}';
                  (document.head||document.documentElement).appendChild(style);
                }
                function reserve(){
                  var items=Array.from(document.querySelectorAll('ytd-miniplayer,#miniplayer,.ytp-miniplayer,[class*="upnext"],[aria-label*="Tiếp theo"]'));
                  var height=0;
                  items.forEach(function(el){
                    var r=el.getBoundingClientRect(),c=getComputedStyle(el);
                    if(r.width>120&&r.height>35&&r.bottom>innerHeight-160&&
                      (c.position==='fixed'||c.position==='sticky'||el.tagName==='YTD-MINIPLAYER')){
                      height=Math.max(height,Math.min(r.height+24,260));
                    }
                  });
                  height=Math.max(height,window.__nqvNativeMiniReservedHeight||0);
                  var padding='max(24px, calc('+height+'px + env(safe-area-inset-bottom)))';
                  if(document.body.style.paddingBottom!==padding){
                    document.body.style.paddingBottom=padding;
                  }
                  if(window.__nqvYoutubeBottomReserve!==height){
                    window.__nqvYoutubeBottomReserve=height;
                  }
                }
                reserve();
                if(!window.__nqvYoutubeLayoutObserver){
                  window.__nqvYoutubeLayoutObserver=new MutationObserver(reserve);
                  window.__nqvYoutubeLayoutObserver.observe(document.documentElement,{childList:true,subtree:true,attributes:true,attributeFilter:['class','style','aria-label']});
                  window.addEventListener('scroll',reserve,{passive:true});
                  window.addEventListener('resize',reserve,{passive:true});
                  setInterval(reserve,1500);
                }
                console.log('NQV_YOUTUBE_LAYOUT_GUARD_INSTALLED');
              }catch(e){console.warn('NQV_YOUTUBE_LAYOUT_GUARD_ERROR '+String(e));}
            })();
        """.trimIndent()
        web.evaluateJavascript(script, null)
    }



    private fun installBottomDockSafePadding(web: WebView) {
        val spacerHeight = BottomDockLayoutPolicy.PAGE_END_PADDING_DP
        val script = """
            (function(){
              try{
                if(!document.body)return 'body-not-ready';
                var id='__nqv_browser_bottom_dock_spacer';
                var existing=document.getElementById(id);
                if(existing)existing.remove();
                var spacer=document.createElement('div');
                spacer.id=id;
                spacer.setAttribute('aria-hidden','true');
                spacer.style.cssText='display:block!important;flex:none!important;position:relative!important;' +
                  'visibility:hidden!important;width:100%!important;height:${spacerHeight}px!important;' +
                  'min-height:${spacerHeight}px!important;max-height:${spacerHeight}px!important;' +
                  'margin:0!important;padding:0!important;border:0!important;pointer-events:none!important;';
                document.body.appendChild(spacer);
                document.documentElement.style.scrollPaddingBottom='${spacerHeight}px';
                return 'installed';
              }catch(error){return 'failed:'+String(error);}
            })();
        """.trimIndent()
        web.evaluateJavascript(script) { result ->
            android.util.Log.d("NQV-BrowserChrome", "PAGE_END_SPACER|heightDp=$spacerHeight|result=$result")
        }
    }

    private fun disableVideoToolbar(web: WebView) {
        web.evaluateJavascript(
            """
            (function(){
              window.__nqvVideoToolsSettingEnabled=false;
              var controller=window.__nqvVideoToolsController;
              if(controller&&typeof controller.disable==='function'){
                controller.disable();
                return 'disabled-controller';
              }
              if(window.__nqvVideoToolsObserver){
                try{window.__nqvVideoToolsObserver.disconnect();}catch(ignore){}
                window.__nqvVideoToolsObserver=null;
              }
              if(window.__nqvVideoToolsInterval){
                clearInterval(window.__nqvVideoToolsInterval);
                window.__nqvVideoToolsInterval=null;
              }
              if(window.__nqvVideoToolsPosition){
                window.removeEventListener('scroll',window.__nqvVideoToolsPosition);
                window.removeEventListener('resize',window.__nqvVideoToolsPosition);
              }
              var bar=document.getElementById('__nqv_video_tools');
              if(bar&&bar.parentNode)bar.parentNode.removeChild(bar);
              var style=document.getElementById('__nqv_video_tools_css');
              if(style&&style.parentNode)style.parentNode.removeChild(style);
              console.log('NQV_VIDEO_TOOLS_MASTER_DISABLED|controllerMissing=true');
              return 'disabled-without-controller';
            })()
            """.trimIndent(),
            null
        )
    }

    private fun injectVideoToolbar(web: WebView) {
        val currentUri = Uri.parse(web.url.orEmpty())
        val ownerTab = tabs.firstOrNull { it.webView === web }
        val (origin, nativePreferenceKey) = ownerTab?.let {
            videoToolbarPreferenceIdentity(it, web.url.orEmpty())
        } ?: ("" to null)
        val videoToolsAcceptanceMode =
            (applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0 &&
                currentUri.host.equals("nqv-fixture.test", ignoreCase = true)
        val freshVideoToolsAcceptanceReset =
            videoToolsAcceptanceMode && currentUri.getQueryParameter("nqv_video_tools_fresh") == "1"
        val videoToolsAcceptanceNonce =
            if (videoToolsAcceptanceMode) currentUri.getQueryParameter("nqv_video_tools_probe")
                .orEmpty().filter { it.isLetterOrDigit() || it == '-' || it == '_' }.take(48)
            else ""
        val videoToolsAutoHideTestMode =
            videoToolsAcceptanceMode && currentUri.getQueryParameter("nqv_video_tools_autohide") == "1"
        val videoToolsAutoHideDelayMs =
            if (videoToolsAcceptanceMode && !videoToolsAutoHideTestMode) 30_000 else 4_200
        // Keep the toolbar's CSS blur aligned with native renderer capability.
        // Software emulators retain translucent fills, borders and touch highlights.
        val videoToolsBackdropFilterCss =
            NqvGlassBackdropPolicy.cssFilter(supportsNativeBackdropBlur())
        // Native state is authoritative across WebView reloads. Scope it to both
        // the browser tab and the web origin so one site cannot affect another.
        if (ownerTab != null && nativePreferenceKey != null) {
            val freshResetRequested = freshVideoToolsAcceptanceReset
            if (freshResetRequested) {
                prefs.edit().putBoolean(nativePreferenceKey, false).commit()
            }
            val nativeHidden = prefs.getBoolean(nativePreferenceKey, false)
            android.util.Log.i(
                "NQV-VideoTools",
                "NATIVE_PREF_READ|tab=${ownerTab.id.take(8)}|origin=${origin}|hidden=$nativeHidden|freshReset=$freshResetRequested|key=$nativePreferenceKey"
            )
        }
        val nativeHiddenAtInjection = if (ownerTab != null && nativePreferenceKey != null)
            prefs.getBoolean(nativePreferenceKey, false) else false
        if (!prefs.getBoolean(
                VideoToolbarPreferencePolicy.PREFERENCE_KEY,
                VideoToolbarPreferencePolicy.DEFAULT_ENABLED
            )
        ) {
            android.util.Log.i("NQV-VideoTools", "TOOLBAR_DISABLED_BY_SETTINGS")
            disableVideoToolbar(web)
            return
        }
        val script = """
            (function(){
              try{
                if(!document.body)return;
                window.__nqvVideoToolsSettingEnabled=true;
                // One controller owns the toolbar state, timer and observers for
                // this document. Repeated native injections only refresh it.
                if(window.__nqvVideoToolsController){
                  window.__nqvVideoToolsController.refresh({
                    acceptanceMode:${videoToolsAcceptanceMode},
                    nonce:'${videoToolsAcceptanceNonce}',
                    delayMs:${videoToolsAutoHideDelayMs},
                    deferInitialAutoHide:${videoToolsAutoHideTestMode},
                    freshReset:${freshVideoToolsAcceptanceReset}
                  });
                  return;
                }
                var styleId='__nqv_video_tools_css';
                if(!document.getElementById(styleId)){
                  var style=document.createElement('style');style.id=styleId;
                  style.textContent=
                    '#__nqv_video_tools{position:fixed;z-index:2147483646;display:flex;gap:3px;' +
                    'box-sizing:border-box;align-items:center;padding:3px;border-radius:26px;height:52px;gap:4px;' +
                    'background:rgba(25,34,52,.48);border:1px solid rgba(255,255,255,.34);' +
                    'border-top-color:rgba(255,255,255,.80);' +
                    'box-shadow:0 20px 40px -10px rgba(0,0,0,.35),inset 0 1px 0 rgba(255,255,255,.30);' +
                    'backdrop-filter:$videoToolsBackdropFilterCss;-webkit-backdrop-filter:$videoToolsBackdropFilterCss;' +
                    'max-width:calc(100vw - 12px);pointer-events:auto;}' +
                    '#__nqv_video_tools button{position:relative;overflow:hidden;isolation:isolate;' +
                    'border:1px solid rgba(255,255,255,.18);border-radius:18px;background:rgba(255,255,255,.16);' +
                    'color:#fff;font:650 10px Roboto,Arial,sans-serif;min-height:44px;min-width:44px;padding:0 7px;' +
                    'white-space:nowrap;touch-action:manipulation;transform:translateZ(0);' +
                    'transition:transform .4s cubic-bezier(.34,1.56,.64,1),background .18s ease,box-shadow .22s ease;}' +
                    '#__nqv_video_tools button:before{content:"";position:absolute;z-index:0;inset:-12%;' +
                    'pointer-events:none;opacity:0;border-radius:inherit;' +
                    'background:radial-gradient(circle at var(--nqv-touch-x,50%) var(--nqv-touch-y,50%),' +
                    'rgba(255,255,255,.64),rgba(166,235,199,.26) 28%,transparent 66%);transition:opacity .16s ease;}' +
                    '#__nqv_video_tools button.nqv-touching{transform:scale(1.055);background:rgba(255,255,255,.25);' +
                    'box-shadow:0 4px 12px rgba(0,0,0,.22),inset 0 1px 0 rgba(255,255,255,.55);}' +
                    '#__nqv_video_tools button.nqv-touching:before{opacity:1;}' +
                    '#__nqv_video_tools .nqv-icon{position:relative;z-index:1;font-size:13px;margin-right:2px;}' +
                    '@media(prefers-reduced-motion:reduce){#__nqv_video_tools button{transition:none;}}';
                  (document.head||document.documentElement).appendChild(style);
                }
                var bar=document.getElementById('__nqv_video_tools');
                var userHidden=false,autoHidden=false,hideTimer=null;
                var nativeHiddenAtInjection=${nativeHiddenAtInjection};
                var videoToolsAcceptanceMode=${videoToolsAcceptanceMode};
                var acceptanceNonce='${videoToolsAcceptanceNonce}';
                var deferInitialAutoHide=${videoToolsAutoHideTestMode};
                var videoToolsAutoHideDelayMs=${videoToolsAutoHideDelayMs};
                // Acceptance reset is one-shot per probe nonce for this WebView session.
                // The URL survives reloads, so checking the query parameter alone would
                // erase a just-saved hidden preference on every subsequent load.
                var freshVideoToolsTest=${freshVideoToolsAcceptanceReset} && (function(){
                  try{
                    var resetKey='__nqv_video_tools_fresh_reset_${videoToolsAcceptanceNonce}';
                    if(sessionStorage.getItem(resetKey)==='1')return false;
                    sessionStorage.setItem(resetKey,'1');
                    return true;
                  }catch(e){return false;}
                })();
                var positionRunning=false;
                var nativeBoundsKey='';
                var nativeToolbarBoundsKey='';
                // Keep every video/surface/document reveal listener reversible while
                // the single Settings master switch is OFF. Re-enable rebinds them.
                var videoToolsTouchBindings=[];
                var videoToolsTouchBoundNodes=[];
                function trackVideoToolsTouchListener(target,type,handler,options){
                  if(!target)return;
                  var listenerOptions=options===undefined?false:options;
                  var capture=typeof listenerOptions==='boolean'
                    ?listenerOptions:!!(listenerOptions&&listenerOptions.capture);
                  target.addEventListener(type,handler,listenerOptions);
                  videoToolsTouchBindings.push({target:target,type:type,handler:handler,capture:capture});
                  if(videoToolsTouchBoundNodes.indexOf(target)<0)videoToolsTouchBoundNodes.push(target);
                }
                function removeVideoToolsTouchListeners(){
                  var removed=videoToolsTouchBindings.length;
                  videoToolsTouchBindings.forEach(function(binding){
                    try{binding.target.removeEventListener(binding.type,binding.handler,binding.capture);}catch(ignore){}
                  });
                  videoToolsTouchBoundNodes.forEach(function(node){
                    try{
                      node.__nqvToolsTapBound=false;
                      node.__nqvToolsVideoTapBound=false;
                    }catch(ignore){}
                  });
                  videoToolsTouchBindings=[];
                  videoToolsTouchBoundNodes=[];
                  window.__nqvVideoToolsDocumentRevealBound=false;
                  return removed;
                }
                function clearNativeVideoToolbarBounds(){
                  if(nativeToolbarBoundsKey!=='clear'){
                    nativeToolbarBoundsKey='clear';
                    console.log('NQV_VIDEO_TOOLS_TOOLBAR_BOUNDS|clear');
                  }
                }
                function reportNativeVideoToolbarBounds(){
                  var visible=bar&&bar.parentNode&&!bar.hidden&&bar.style.display!=='none';
                  if(!visible){clearNativeVideoToolbarBounds();return;}
                  var rect=bar.getBoundingClientRect();
                  var width=Math.max(1,window.innerWidth||1),height=Math.max(1,window.innerHeight||1);
                  if(rect.width<1||rect.height<1||rect.right<=0||rect.bottom<=0||rect.left>=width||rect.top>=height){
                    clearNativeVideoToolbarBounds();return;
                  }
                  var key=[rect.left/width,rect.top/height,rect.right/width,rect.bottom/height]
                    .map(function(value){return Number(value).toFixed(5);}).join(',');
                  if(key!==nativeToolbarBoundsKey){
                    nativeToolbarBoundsKey=key;
                    console.log('NQV_VIDEO_TOOLS_TOOLBAR_BOUNDS|'+key);
                  }
                }
                function reportNativeVideoBounds(rect){
                  var width=Math.max(1,window.innerWidth||1);
                  var height=Math.max(1,window.innerHeight||1);
                  var key=[rect.left/width,rect.top/height,rect.right/width,rect.bottom/height]
                    .map(function(value){return Number(value).toFixed(5);}).join(',');
                  if(key!==nativeBoundsKey){
                    nativeBoundsKey=key;
                    console.log('NQV_VIDEO_TOOLS_BOUNDS|'+key);
                  }
                }
                function clearNativeVideoBounds(){
                  clearNativeVideoToolbarBounds();
                  if(nativeBoundsKey!=='clear'){
                    nativeBoundsKey='clear';
                    console.log('NQV_VIDEO_TOOLS_BOUNDS|clear');
                  }
                }
                // The debug acceptance URL resets the preference BEFORE this
                // native-injected script reads it. Resetting it later from page
                // JavaScript is too late: this closure would keep stale userHidden.
                function readVideoToolsHiddenPreference(){
                  var stored=false,cookieStored=false,sessionStored=false;
                  try{stored=localStorage.getItem('nqv_video_tools_hidden')==='1';}catch(e){}
                  try{sessionStored=sessionStorage.getItem('nqv_video_tools_hidden')==='1';}catch(e){}
                  try{
                    cookieStored=document.cookie.split(';').some(function(part){
                      return part.trim()==='nqv_video_tools_hidden=1';
                    });
                  }catch(e){}
                  // Native SharedPreferences is authoritative; reconcile all
                  // Web storage copies (both hidden and visible) before toolbar attach.
                  var nativeValue=nativeHiddenAtInjection?'1':'0';
                  try{localStorage.setItem('nqv_video_tools_hidden',nativeValue);}catch(e){}
                  try{sessionStorage.setItem('nqv_video_tools_hidden',nativeValue);}catch(e){}
                  try{document.cookie='nqv_video_tools_hidden='+nativeValue+'; path=/; max-age=31536000; SameSite=Lax';}catch(e){}
                  return nativeHiddenAtInjection;
                }
                function persistVideoToolsHiddenPreference(hidden){
                  var value=hidden?'1':'0',localOk=false,sessionOk=false,cookieOk=false;
                  try{
                    localStorage.setItem('nqv_video_tools_hidden',value);
                    localOk=localStorage.getItem('nqv_video_tools_hidden')===value;
                  }catch(e){}
                  // sessionStorage is a same-tab reload fallback. The acceptance
                  // reset already proves this storage area is available in WebView;
                  // unlike cookies it is not subject to cookie-policy rejection.
                  try{
                    sessionStorage.setItem('nqv_video_tools_hidden',value);
                    sessionOk=sessionStorage.getItem('nqv_video_tools_hidden')===value;
                  }catch(e){}
                  try{
                    document.cookie='nqv_video_tools_hidden='+value+'; path=/; max-age=31536000; SameSite=Lax';
                    cookieOk=document.cookie.split(';').some(function(part){
                      return part.trim()==='nqv_video_tools_hidden='+value;
                    });
                  }catch(e){}
                  var nativeOk=false;
                  try{
                    if(window.__nqvVideoToolbarNative&&typeof window.__nqvVideoToolbarNative.persistHidden==='function'){
                      nativeOk=window.__nqvVideoToolbarNative.persistHidden(!!hidden,location.protocol+'//'+location.host)===true;
                      nativeHiddenAtInjection=!!hidden;
                    }
                  }catch(e){console.warn('NQV_VIDEO_TOOLS_NATIVE_PREFERENCE_ERROR '+String(e));}
                  console.log('NQV_VIDEO_TOOLS_PREFERENCE_WRITE|hidden='+value+
                    '|localStorage='+localOk+'|sessionStorage='+sessionOk+'|cookie='+cookieOk+'|native='+nativeOk);
                  return localOk||sessionOk||cookieOk||nativeOk;
                }
                if(freshVideoToolsTest){
                  persistVideoToolsHiddenPreference(false);
                  console.log('NQV_VIDEO_TOOLS_FRESH_STATE');
                }else{
                  userHidden=readVideoToolsHiddenPreference();
                }
                function detachTools(reason){
                  if(!bar)return;
                  var wasVisible=!!bar.parentNode && bar.style.display!=='none';
                  // WebView/UiAutomator may retain virtual accessibility descendants
                  // for a removed DOM subtree. Clear every exposed label and text BEFORE
                  // detaching, so even a stale virtual node cannot announce old actions.
                  bar.setAttribute('aria-hidden','true');
                  bar.setAttribute('inert','');
                  bar.style.display='none';
                  bar.removeAttribute('aria-label');
                  bar.removeAttribute('role');
                  Array.from(bar.querySelectorAll('button')).forEach(function(b){
                    b.disabled=true;
                    b.removeAttribute('aria-label');
                    b.textContent='';
                  });
                  if(bar.parentNode)bar.parentNode.removeChild(bar);
                  clearNativeVideoToolbarBounds();
                  if(wasVisible){
                    console.log('NQV_VIDEO_TOOLS_COLLAPSED|nonce='+acceptanceNonce+'|reason='+String(reason||'unknown')+'|connected=false|actions=cleared');
                  }
                }
                function attachTools(){
                  if(!window.__nqvVideoToolsSettingEnabled||!bar)return;
                  bar.setAttribute('role','toolbar');
                  bar.setAttribute('aria-label','Công cụ video NQV Browser');
                  Array.from(bar.querySelectorAll('button')).forEach(function(b){
                    b.disabled=false;
                    var label=b.getAttribute('data-nqv-label')||'';
                    var icon=b.getAttribute('data-nqv-icon')||'';
                    b.setAttribute('aria-label',label);
                    if(!b.childNodes.length){
                      var mark=document.createElement('span');mark.className='nqv-icon';mark.textContent=icon;
                      b.appendChild(mark);b.appendChild(document.createTextNode(label));
                    }
                  });
                  if(!bar.parentNode)document.body.appendChild(bar);
                  bar.removeAttribute('aria-hidden');
                  bar.removeAttribute('inert');
                  bar.hidden=false;
                  bar.style.display='flex';
                }
                function positionToolsOnVideo(){
                  if(!window.__nqvVideoToolsSettingEnabled||!bar)return;
                  var video=findVideo();
                  if(!video)return;
                  var rect=video.getBoundingClientRect();
                  if(rect.bottom<0||rect.top>innerHeight||rect.right<0||rect.left>innerWidth)return;
                  var width=bar.getBoundingClientRect().width||300;
                  var height=bar.getBoundingClientRect().height||52;
                  var left=Math.max(6,Math.min(innerWidth-width-6,(innerWidth-width)/2));
                  var dockGap=${BottomDockLayoutPolicy.EDGE_DP + BottomDockLayoutPolicy.HEIGHT_DP + BottomDockLayoutPolicy.VIDEO_TOOLBAR_GAP_DP};
                  var top=Math.max(6,Math.min(innerHeight-height-6,innerHeight-dockGap-height));
                  bar.style.left=left+'px';
                  bar.style.top=top+'px';
                  reportNativeVideoToolbarBounds();
                }
                function scheduleAutoHide(){
                  if(!window.__nqvVideoToolsSettingEnabled)return;
                  if(hideTimer)clearTimeout(hideTimer);
                  hideTimer=setTimeout(function(){
                    hideTimer=null;
                    autoHidden=true;
                    detachTools('auto-timeout');
                  },videoToolsAutoHideDelayMs);
                }
                function showTools(source,explicit){
                  if(!window.__nqvVideoToolsSettingEnabled)return;
                  if(userHidden && explicit!==true)return;
                  userHidden=false;autoHidden=false;deferInitialAutoHide=false;
                  persistVideoToolsHiddenPreference(false);
                  attachTools();
                  positionToolsOnVideo();
                  if(hideTimer)clearTimeout(hideTimer);
                  scheduleAutoHide();
                  if(videoToolsAcceptanceMode){
                    var expectedActionIds=[
                      '__nqv_video_download',
                      '__nqv_video_audio',
                      '__nqv_video_pip',
                      '__nqv_video_collapse',
                      '__nqv_video_cinema'
                    ];
                    var visibleActionIds=[];
                    if(bar&&bar.parentNode&&!bar.hidden){
                      expectedActionIds.forEach(function(id){
                        var control=bar.querySelector('#'+id);
                        if(!control)return;
                        var rect=control.getBoundingClientRect();
                        var style=window.getComputedStyle(control);
                        var opacity=parseFloat(style.opacity||'1');
                        var inViewport=rect.width>0&&rect.height>0&&
                          rect.right>0&&rect.bottom>0&&
                          rect.left<window.innerWidth&&rect.top<window.innerHeight;
                        if(inViewport&&style.display!=='none'&&style.visibility!=='hidden'&&
                           opacity>0&&!control.hidden){
                          visibleActionIds.push(id);
                        }
                      });
                    }
                    console.log(
                      'NQV_VIDEO_TOOLS_SHOW|nonce='+acceptanceNonce+
                      '|source='+String(source||'interaction')+
                      '|userHidden='+userHidden+
                      '|connected='+!!(bar&&bar.parentNode)+
                      '|buttons='+expectedActionIds.length+
                      '|visible='+visibleActionIds.length+
                      '|ids='+visibleActionIds.join(',')
                    );
                  }
                }
                function hideTools(){
                  if(!window.__nqvVideoToolsSettingEnabled)return;
                  userHidden=true;autoHidden=false;
                  persistVideoToolsHiddenPreference(true);
                  if(hideTimer)clearTimeout(hideTimer);
                  detachTools('user-collapse');
                }
                if(!bar){
                  bar=document.createElement('div');bar.id='__nqv_video_tools';
                  bar.setAttribute('role','toolbar');bar.setAttribute('aria-label','Công cụ video NQV Browser');
                  function button(id,icon,label,handler){
                    var b=document.createElement('button');b.id=id;b.type='button';
                    b.setAttribute('aria-label',label);
                    b.setAttribute('data-nqv-label',label);
                    b.setAttribute('data-nqv-icon',icon);
                    var mark=document.createElement('span');mark.className='nqv-icon';mark.textContent=icon;
                    b.appendChild(mark);b.appendChild(document.createTextNode(label));
                    var pressed=false;
                    function updateTouchPoint(e){
                      var r=b.getBoundingClientRect();
                      b.style.setProperty('--nqv-touch-x',(e.clientX-r.left)+'px');
                      b.style.setProperty('--nqv-touch-y',(e.clientY-r.top)+'px');
                    }
                    b.addEventListener('pointerdown',function(e){
                      pressed=true;updateTouchPoint(e);b.classList.add('nqv-touching');
                      console.log('NQV_VIDEO_TOUCH_DOWN|'+id);
                    },{passive:true});
                    b.addEventListener('pointermove',function(e){if(pressed)updateTouchPoint(e);},{passive:true});
                    function releaseTouch(){
                      if(!pressed)return;pressed=false;b.classList.remove('nqv-touching');
                      console.log('NQV_VIDEO_TOUCH_RELEASE|'+id);
                    }
                    b.addEventListener('pointerup',releaseTouch,{passive:true});
                    b.addEventListener('pointercancel',releaseTouch,{passive:true});
                    b.addEventListener('lostpointercapture',releaseTouch,{passive:true});
                    b.addEventListener('click',function(e){
                      e.preventDefault();e.stopPropagation();
                      if(videoToolsAcceptanceMode)console.log('NQV_VIDEO_TOUCH_CLICK|'+id);
                      handler();
                    },true);
                    bar.appendChild(b);
                  }
                  button('__nqv_video_download','↓','Tải video',function(){
                    var v=window.__nqvActiveVideo;
                    var src=v&&(v.currentSrc||v.src||(v.querySelector('source')||{}).src)||'';
                    var type=v?(v.getAttribute('type')||v.getAttribute('data-mime-type')||'video/mp4'):'video/mp4';
                    console.log('NQV_VIDEO_DOWNLOAD|'+encodeURIComponent(src)+'|'+encodeURIComponent(type));
                  });
                  button('__nqv_video_audio','♫','Nghe nền',function(){
                    var v=window.__nqvActiveVideo;
                    if(v){v.muted=false;v.volume=1;try{var p=v.play();if(p&&p.catch)p.catch(function(){});}catch(e){}}
                    console.log('NQV_VIDEO_BACKGROUND_AUDIO');
                  });
                  button('__nqv_video_pip','▣','Ghim video',function(){console.log('NQV_VIDEO_PIP');});
                  button('__nqv_video_collapse','×','Thu gọn',function(){hideTools();});
                  button('__nqv_video_cinema','⛶','Phim ảnh',function(){
                    var v=window.__nqvActiveVideo,root=document.documentElement;
                    var on=!root.classList.contains('nqv-cinema-mode');
                    root.classList.toggle('nqv-cinema-mode',on);
                    if(v){
                      if(on){
                        v.dataset.nqvCinemaStyle=v.getAttribute('style')||'';
                        v.style.setProperty('max-width','96vw','important');
                        v.style.setProperty('max-height','82vh','important');
                        v.style.setProperty('object-fit','contain','important');
                        v.style.setProperty('background','#000','important');
                      }else{
                        v.setAttribute('style',v.dataset.nqvCinemaStyle||'');
                        delete v.dataset.nqvCinemaStyle;
                      }
                    }
                    document.body.style.background=on?'#090a0b':'';
                    console.log(on?'NQV_VIDEO_CINEMA_ON':'NQV_VIDEO_CINEMA_OFF');
                  });
                  if(!userHidden)document.body.appendChild(bar);
                  bar.addEventListener('pointerdown',function(){if(!userHidden)showTools('toolbar-pointerdown',false);},{passive:true});
                }
                var readySent=false,initSent=false;
                function findVideo(){
                  var all=Array.from(document.querySelectorAll('video'));
                  all.sort(function(a,b){
                    var ar=a.getBoundingClientRect(),br=b.getBoundingClientRect();
                    return (br.width*br.height)-(ar.width*ar.height);
                  });
                  return all.find(function(v){
                    var r=v.getBoundingClientRect(),c=getComputedStyle(v);
                    return r.width>120&&r.height>70&&c.display!=='none'&&c.visibility!=='hidden';
                  })||null;
                }
                function position(){
                  if(!window.__nqvVideoToolsSettingEnabled){
                    clearNativeVideoBounds();
                    clearNativeVideoToolbarBounds();
                    return;
                  }
                  if(positionRunning)return;
                  positionRunning=true;
                  try{
                  var v=findVideo();
                  if(!v){clearNativeVideoBounds();window.__nqvActiveVideo=null;detachTools('no-video');return;}
                  window.__nqvActiveVideo=v;
                  var r=v.getBoundingClientRect();
                  if(r.bottom<0||r.top>innerHeight||r.right<0||r.left>innerWidth){clearNativeVideoBounds();detachTools('offscreen-video');return;}
                  reportNativeVideoBounds(r);
                  // Always bind the video-surface reveal gesture, even while the
                  // toolbar is hidden. Previously the early return below skipped
                  // these listeners for userHidden/autoHidden states, making the
                  // toolbar impossible to restore with a tap.
                  var tapTarget=v&&(v.parentElement||v);
                  if(tapTarget && !tapTarget.__nqvToolsTapBound){
                    tapTarget.__nqvToolsTapBound=true;
                    ['pointerdown','pointerup','click','touchstart','touchend'].forEach(function(type){
                      trackVideoToolsTouchListener(tapTarget,type,function(){showTools('surface-'+type,true);},{capture:true,passive:true});
                    });
                  }
                  // Native media controls can consume/retarget pointer events, so
                  // observe real pointer/touch/click input on the video element.
                  // Playback state changes are not user gestures and must never
                  // restart the 4.2s inactivity timer or resurrect auto-hidden tools.
                  if(v && !v.__nqvToolsVideoTapBound){
                    v.__nqvToolsVideoTapBound=true;
                    ['pointerdown','pointerup','touchstart','touchend','click'].forEach(function(type){
                      trackVideoToolsTouchListener(v,type,function(){showTools('video-'+type,true);},{capture:true,passive:true});
                    });
                  }
                  // WebView media controls may retarget events through the
                  // document rather than the media element. Inspect composedPath
                  // and reveal only for interactions belonging to this player.
                  if(!window.__nqvVideoToolsDocumentRevealBound){
                    window.__nqvVideoToolsDocumentRevealBound=true;
                    function revealFromDocumentEvent(e){
                      var active=findVideo(),host=active&&active.parentElement;
                      var path=typeof e.composedPath==='function'?e.composedPath():[];
                      var target=e.target,hit=!!active&&(path.indexOf(active)>=0||path.indexOf(host)>=0||target===active||target===host);
                      if(!hit&&host&&target&&target.closest){
                        try{hit=target.closest('video')===active||host.contains(target);}catch(ignore){}
                      }
                      if(hit)showTools('document-'+e.type,true);
                    }
                    ['pointerdown','touchstart','click'].forEach(function(type){
                      trackVideoToolsTouchListener(document,type,revealFromDocumentEvent,true);
                    });
                    console.log('NQV_VIDEO_TOOLS_REVEAL_LISTENERS_ATTACHED|count='+videoToolsTouchBindings.length);
                  }
                  if(!initSent){
                    initSent=true;
                    if(videoToolsAcceptanceMode)console.log('NQV_VIDEO_TOOLS_INIT|nonce='+acceptanceNonce+'|persisted_hidden='+userHidden+'|video_found=true');
                  }
                  if(userHidden||autoHidden){
                    detachTools('persisted-hidden');
                    if(videoToolsAcceptanceMode&&userHidden){
                      var hiddenNode=document.getElementById('__nqv_video_tools');
                      var hiddenButtons=hiddenNode?hiddenNode.querySelectorAll('button').length:0;
                      console.log('NQV_VIDEO_TOOLS_PERSISTED_HIDDEN_DOM|nonce='+acceptanceNonce+
                        '|userHidden=true|connected='+(!!hiddenNode&&!!hiddenNode.isConnected)+
                        '|buttons='+hiddenButtons);
                    }
                    return;
                  }
                  attachTools();
                  if(!hideTimer&&!deferInitialAutoHide)scheduleAutoHide();
                  positionToolsOnVideo();
                  if(!readySent){readySent=true;console.log('NQV_VIDEO_TOOLS_READY|nonce='+acceptanceNonce);}
                  }finally{positionRunning=false;}
                }
                function installPositionObservers(){
                  if(!window.__nqvVideoToolsSettingEnabled)return;
                  if(!window.__nqvVideoToolsObserver){
                    window.__nqvVideoToolsObserver=new MutationObserver(position);
                    window.__nqvVideoToolsObserver.observe(document.documentElement,{childList:true,subtree:true});
                  }
                  if(!window.__nqvVideoToolsInterval){
                    window.__nqvVideoToolsInterval=setInterval(position,1000);
                  }
                  window.__nqvVideoToolsPosition=position;
                  window.addEventListener('scroll',position,{passive:true});
                  window.addEventListener('resize',position,{passive:true});
                }
                function disableBySettings(){
                  window.__nqvVideoToolsSettingEnabled=false;
                  if(hideTimer){clearTimeout(hideTimer);hideTimer=null;}
                  if(window.__nqvVideoToolsObserver){
                    window.__nqvVideoToolsObserver.disconnect();
                    window.__nqvVideoToolsObserver=null;
                  }
                  if(window.__nqvVideoToolsInterval){
                    clearInterval(window.__nqvVideoToolsInterval);
                    window.__nqvVideoToolsInterval=null;
                  }
                  window.removeEventListener('scroll',position);
                  window.removeEventListener('resize',position);
                  var removedTouchListeners=removeVideoToolsTouchListeners();
                  if(bar){
                    bar.setAttribute('aria-hidden','true');
                    bar.setAttribute('inert','');
                    bar.style.display='none';
                    bar.removeAttribute('aria-label');
                    bar.removeAttribute('role');
                    Array.from(bar.querySelectorAll('button')).forEach(function(button){
                      button.disabled=true;
                      button.removeAttribute('aria-label');
                      button.textContent='';
                    });
                    if(bar.parentNode)bar.parentNode.removeChild(bar);
                  }
                  clearNativeVideoBounds();
                  clearNativeVideoToolbarBounds();
                  console.log('NQV_VIDEO_TOOLS_MASTER_DISABLED|userHiddenPreserved='+userHidden+
                    '|removedTouchListeners='+removedTouchListeners+
                    '|documentRevealBound='+!!window.__nqvVideoToolsDocumentRevealBound+
                    '|trackedRemaining='+videoToolsTouchBindings.length);
                }
                window.__nqvVideoToolsController={
                  refresh:function(config){
                    window.__nqvVideoToolsSettingEnabled=true;
                    installPositionObservers();
                    config=config||{};
                    if(Object.prototype.hasOwnProperty.call(config,'acceptanceMode'))videoToolsAcceptanceMode=!!config.acceptanceMode;
                    if(Object.prototype.hasOwnProperty.call(config,'nonce'))acceptanceNonce=String(config.nonce||'');
                    if(Object.prototype.hasOwnProperty.call(config,'delayMs'))videoToolsAutoHideDelayMs=Math.max(4200,Number(config.delayMs)||4200);
                    if(Object.prototype.hasOwnProperty.call(config,'deferInitialAutoHide'))deferInitialAutoHide=!!config.deferInitialAutoHide;
                    if(config.freshReset===true){
                      userHidden=false;autoHidden=false;
                      persistVideoToolsHiddenPreference(false);
                    }
                    position();
                  },
                  show:showTools,
                  hide:hideTools,
                  disable:disableBySettings
                };
                installPositionObservers();
                position();
              }catch(e){console.warn('NQV_VIDEO_TOOLS_ERROR '+String(e));}
            })();
        """.trimIndent()
        web.evaluateJavascript(script, null)
    }

    private fun normalizeYoutubeDesktopViewport(web: WebView, pageUrl: String) {
        val uri = Uri.parse(pageUrl)
        val host = uri.host.orEmpty().lowercase(Locale.ROOT)
        if (!(host == "youtube.com" || host.endsWith(".youtube.com"))) return
        val desktopRequested = prefs.getBoolean("desktop_site", false) ||
            uri.getQueryParameter("app").equals("desktop", ignoreCase = true)
        if (!desktopRequested) return
        // Match Chrome Android's desktop layout viewport without the old 100vw/max-width
        // clamp that collapsed the desktop masthead and caused header controls to overlap.
        val script = "(function(){" +
            "var m=document.querySelector('meta[name=\\\"viewport\\\"]');" +
            "if(!m){m=document.createElement('meta');m.name='viewport';(document.head||document.documentElement).appendChild(m);}" +
            "m.setAttribute('content','width=980, initial-scale=1.0, maximum-scale=5.0, viewport-fit=cover');" +
            "var d=document.documentElement,b=document.body;" +
            "d.style.minWidth='980px';d.style.maxWidth='none';d.style.overflowX='auto';" +
            "if(b){b.style.minWidth='980px';b.style.maxWidth='none';}" +
            "var box=function(s){var e=document.querySelector(s);if(!e)return null;var r=e.getBoundingClientRect();" +
            "return {x:Math.round(r.x),y:Math.round(r.y),right:Math.round(r.right),bottom:Math.round(r.bottom),width:Math.round(r.width),height:Math.round(r.height)};};" +
            "return JSON.stringify({innerWidth:innerWidth,clientWidth:d.clientWidth,scrollWidth:d.scrollWidth," +
            "viewport:m.content,rootMinWidth:d.style.minWidth,rootMaxWidth:d.style.maxWidth,rootOverflowX:d.style.overflowX," +
            "bodyMinWidth:b?b.style.minWidth:'',bodyMaxWidth:b?b.style.maxWidth:''," +
            "masthead:box('ytd-masthead'),logo:box('ytd-topbar-logo-renderer'),search:box('#search-icon-legacy'),country:box('#country-code')});" +
            "})()"
        web.evaluateJavascript(script) { result ->
            android.util.Log.i("NQV-YouTube-WebView", "DESKTOP_VIEWPORT_DIAGNOSTIC $result url=$pageUrl")
        }
    }

    private fun injectYouTubeAdAssistant(web: WebView, pageUrl: String) {
        val pageUri = Uri.parse(pageUrl)
        val host = pageUri.host.orEmpty().lowercase(Locale.ROOT)
        if (!host.endsWith("youtube.com")) return

        val debugBuild =
            (applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0
        val syntheticAdTest = debugBuild && pageUri.getQueryParameter("nqv_adblock_test") == "1"
        val youtubeSkipEnabled = prefs.getBoolean("youtube_ad_skip_enabled", true)
        android.util.Log.i(
            "NQV-YOUTUBE-AD-TEST",
            "ASSISTANT_ENTERED host=$host debug=$debugBuild enabled=$youtubeSkipEnabled test=$syntheticAdTest url=$pageUrl"
        )

        // YouTube inline-to-mini behavior is implemented in the page itself.
        // Its player does not consistently enter Android WebChromeClient's
        // custom fullscreen mode when a user swipes down from the inline player.
        // Keep the same live HTMLVideoElement and move its player container to a
        // fixed, draggable in-page overlay instead of recreating the stream.
        val miniPlayerScript = """
            (function(){
              try {
                if (window.__nqvYoutubeMiniPlayerInstalled) return;
                window.__nqvYoutubeMiniPlayerInstalled = true;
                window.__nqvYoutubeMiniPlayerActive = false;
                var player = null, video = null, nativeRetryButton = null;
                var startX = 0, startY = 0, lastX = 0, lastY = 0;
                var baseTitle = document.title;
                var retryStyle = document.getElementById('__nqv_youtube_native_retry_style');
                if (!retryStyle) {
                  retryStyle = document.createElement('style');
                  retryStyle.id = '__nqv_youtube_native_retry_style';
                  retryStyle.textContent =
                    '.nqv-youtube-native-mini-retry{' +
                    'position:fixed!important;right:14px!important;bottom:112px!important;' +
                    'z-index:2147483647!important;display:flex!important;align-items:center!important;' +
                    'justify-content:center!important;min-height:48px!important;padding:0 18px!important;' +
                    'border:0!important;border-radius:14px!important;background:#087848!important;' +
                    'color:#fff!important;font:600 14px Roboto,Arial,sans-serif!important;' +
                    'box-shadow:0 6px 22px rgba(0,0,0,.34)!important;touch-action:manipulation!important;' +
                    '}' +
                    '.nqv-youtube-native-mini-retry:focus{' +
                    'outline:3px solid #a8e6c4!important;outline-offset:3px!important;' +
                    '}';
                  (document.head || document.documentElement).appendChild(retryStyle);
                }
                function findPlayer(){
                  return document.querySelector('.html5-video-player');
                }
                function scheduleNativeCallbackWatchdog(reason){
                  window.setTimeout(function(){
                    if (window.__nqvYoutubeMiniPendingFullscreen &&
                        !window.__nqvYoutubeMiniPlayerActive) {
                      window.__nqvYoutubeMiniPendingFullscreen = false;
                      console.warn('NQV_YT_NATIVE_FULLSCREEN_CALLBACK_TIMEOUT reason=' + reason);
                      offerNativeFullscreenRetry('callback-timeout');
                    }
                  },1200);
                }
                function offerNativeFullscreenRetry(reason){
                  player = findPlayer();
                  video = player && player.querySelector('video');
                  if (!player || !video || video.paused || video.ended) {
                    console.warn('NQV_YT_NATIVE_RETRY_SKIPPED reason=' + reason);
                    return false;
                  }
                  if (!nativeRetryButton || !nativeRetryButton.isConnected) {
                    nativeRetryButton = document.createElement('button');
                    nativeRetryButton.id = '__nqv_youtube_native_mini_retry';
                    nativeRetryButton.className = 'nqv-youtube-native-mini-retry';
                    nativeRetryButton.type = 'button';
                    nativeRetryButton.textContent = 'Thu nhỏ video';
                    nativeRetryButton.setAttribute('aria-label','Thu nhỏ video bằng cửa sổ nổi NQV Browser');
                    nativeRetryButton.addEventListener('click',function(e){
                      e.preventDefault();
                      e.stopPropagation();
                      player = findPlayer();
                      video = player && player.querySelector('video');
                      if (!video || video.paused || video.ended) {
                        console.warn('NQV_YT_NATIVE_FULLSCREEN_RETRY_NOT_PLAYING');
                        return;
                      }
                      // A user tap is a trusted activation. Invoke requestFullscreen
                      // synchronously here; only WebChromeClient's real callback counts.
                      window.__nqvYoutubeMiniPendingFullscreen = true;
                      console.log('NQV_YT_NATIVE_FULLSCREEN_RETRY_FROM_TAP');
                      try {
                        if (typeof video.requestFullscreen !== 'function') {
                          window.__nqvYoutubeMiniPendingFullscreen = false;
                          console.error('NQV_YT_NATIVE_FULLSCREEN_RETRY_UNAVAILABLE');
                          offerNativeFullscreenRetry('retry-unavailable');
                          return;
                        }
                        var retryRequest = video.requestFullscreen();
                        if (retryRequest && typeof retryRequest.then === 'function') {
                          retryRequest.then(function(){
                            console.log('NQV_YT_NATIVE_FULLSCREEN_RETRY_PROMISE_RESOLVED');
                            scheduleNativeCallbackWatchdog('retry-tap');
                          }).catch(function(error){
                            window.__nqvYoutubeMiniPendingFullscreen = false;
                            console.error('NQV_YT_NATIVE_FULLSCREEN_RETRY_REJECTED ' +
                              String(error && error.message || error));
                            offerNativeFullscreenRetry('retry-tap-rejected');
                          });
                        } else {
                          scheduleNativeCallbackWatchdog('retry-tap');
                        }
                      } catch(error) {
                        window.__nqvYoutubeMiniPendingFullscreen = false;
                        console.error('NQV_YT_NATIVE_FULLSCREEN_RETRY_ERROR ' +
                          String(error && error.message || error));
                        offerNativeFullscreenRetry('retry-tap-error');
                      }
                    },true);
                    document.body.appendChild(nativeRetryButton);
                  }
                  console.warn('NQV_YT_MINI_NATIVE_RETRY_OFFERED reason=' + reason);
                  return true;
                }
                function requestNativeFullscreen(reason){
                  player = findPlayer();
                  video = player && player.querySelector('video');
                  if (!player || !video || video.paused || video.ended) {
                    console.log('NQV_YT_MINI_NOT_PLAYING');
                    return false;
                  }
                  window.__nqvYoutubeMiniPendingFullscreen = true;
                  console.log('NQV_YT_NATIVE_FULLSCREEN_REQUEST reason=' + reason);
                  try {
                    if (typeof video.requestFullscreen === 'function') {
                      var fullscreenRequest = video.requestFullscreen();
                      if (fullscreenRequest && typeof fullscreenRequest.then === 'function') {
                        fullscreenRequest.then(function(){
                          console.log('NQV_YT_NATIVE_FULLSCREEN_PROMISE_RESOLVED reason=' + reason);
                          scheduleNativeCallbackWatchdog(reason);
                        }).catch(function(error){
                          window.__nqvYoutubeMiniPendingFullscreen = false;
                          console.error('NQV_YT_NATIVE_FULLSCREEN_REJECTED ' +
                            String(error && error.message || error));
                          offerNativeFullscreenRetry('fullscreen-rejected');
                        });
                      } else {
                        scheduleNativeCallbackWatchdog(reason);
                      }
                      return true;
                    }
                    if (typeof video.webkitEnterFullscreen === 'function') {
                      video.webkitEnterFullscreen();
                      scheduleNativeCallbackWatchdog('webkit-' + reason);
                      return true;
                    }
                  } catch(error) {
                    window.__nqvYoutubeMiniPendingFullscreen = false;
                    console.error('NQV_YT_NATIVE_FULLSCREEN_ERROR ' +
                      String(error && error.message || error));
                    offerNativeFullscreenRetry('fullscreen-error');
                    return false;
                  }
                  window.__nqvYoutubeMiniPendingFullscreen = false;
                  console.error('NQV_YT_NATIVE_FULLSCREEN_UNAVAILABLE');
                  offerNativeFullscreenRetry('fullscreen-unavailable');
                  return false;
                }
                function minimize(){
                  return requestNativeFullscreen('down-swipe');
                }
                function bind(){
                  var candidate = findPlayer();
                  if (!candidate) return;
                  player = candidate;
                  video = candidate.querySelector('video');
                  if (video && !video.__nqvMiniEventsBound) {
                    video.__nqvMiniEventsBound = true;
                    video.addEventListener('playing',function(){console.log('NQV_YT_VIDEO_PLAYING');});
                    video.addEventListener('pause',function(){console.log('NQV_YT_VIDEO_PAUSED');});
                  }
                  if (candidate.__nqvMiniBound) return;
                  candidate.__nqvMiniBound = true;
                  candidate.addEventListener('touchstart',function(e){
                    if (!e.touches || !e.touches.length) return;
                    startX = lastX = e.touches[0].clientX;
                    startY = lastY = e.touches[0].clientY;
                    dragging = false;
                    console.log('NQV_YT_MINI_GESTURE_START active=' +
                      window.__nqvYoutubeMiniPlayerActive + ' x=' + Math.round(startX) +
                      ' y=' + Math.round(startY));
                  },{capture:true,passive:true});
                  candidate.addEventListener('touchmove',function(e){
                    if (!window.__nqvYoutubeMiniPlayerActive || !e.touches || !e.touches.length) return;
                    lastX = e.touches[0].clientX;
                    lastY = e.touches[0].clientY;
                    if (Math.abs(lastX-startX)+Math.abs(lastY-startY)>8) dragging=true;
                    if (dragging) {
                      var dx=lastX-startX, dy=lastY-startY;
                      candidate.style.setProperty('translate', dx+'px '+dy+'px', 'important');
                    }
                  },{capture:true,passive:true});
                  function finishMiniGesture(e){
                    var endX = e.changedTouches && e.changedTouches.length ? e.changedTouches[0].clientX : lastX;
                    var endY = e.changedTouches && e.changedTouches.length ? e.changedTouches[0].clientY : lastY;
                    var dx = endX-startX, dy = endY-startY;
                    var active = window.__nqvYoutubeMiniPlayerActive;
                    console.log('NQV_YT_MINI_GESTURE_END active=' + active +
                      ' dx=' + Math.round(dx) + ' dy=' + Math.round(dy));
                    if (!active && dy>58 && Math.abs(dy)>Math.abs(dx)*1.2) {
                      minimize();
                    } else if (active) {
                      // Native mini-player drag/restore is handled by Android's
                      // WebChromeClient custom-view container, not DOM CSS.
                    }
                  }
                  candidate.addEventListener('touchend',finishMiniGesture,{capture:true,passive:true});
                  candidate.addEventListener('touchcancel',finishMiniGesture,{capture:true,passive:true});
                  console.log('NQV_YT_MINI_BOUND');
                }
                bind();
                new MutationObserver(bind).observe(document.documentElement,{childList:true,subtree:true});
                setInterval(bind,1200);
                console.log('NQV_YT_MINI_INSTALLED');
              } catch(e) {
                console.error('NQV_YT_MINI_INSTALL_ERROR '+String(e && e.message || e));
              }
            })();
        """.trimIndent()
        web.evaluateJavascript(miniPlayerScript, null)

        if (!youtubeSkipEnabled) {
            web.evaluateJavascript(
                "(function(){window.__nqvYoutubeAdAssistantEnabled=false;})()",
                null
            )
            if (syntheticAdTest) {
                android.util.Log.w(
                    "NQV-YOUTUBE-AD-TEST",
                    "SYNTHETIC_AD_WATCHDOG=SKIPPED reason=youtube_ad_skip_enabled_false"
                )
            }
            return
        }

        val script = """
            (function(){
              try {
                window.__nqvYoutubeAdAssistantEnabled = true;
                if (window.__nqvYoutubeAdAssistantStarted) return;
                window.__nqvYoutubeAdAssistantStarted = true;
                var previousAd = false;
                var originalMuted = null;
                var originalRate = 1;
                var lastSeekAt = 0;

                var css = document.getElementById('__nqv_youtube_ad_overlays');
                if (!css) {
                  css = document.createElement('style');
                  css.id = '__nqv_youtube_ad_overlays';
                  css.textContent = [
                    '.video-ads',
                    '.ytp-ad-overlay-container',
                    '.ytp-ad-message-container',
                    '.ytp-ad-player-overlay',
                    '.ytp-ad-overlay-slot',
                    'ytm-promoted-sparkles-web-renderer',
                    'ytd-promoted-video-renderer',
                    'ytd-banner-promo-renderer-background',
                    'ytd-action-companion-ad-renderer',
                    'ytd-in-feed-ad-layout-renderer',
                    'ytm-promoted-video-renderer'
                  ].join(',') + '{display:none!important;visibility:hidden!important;}';
                  (document.head || document.documentElement).appendChild(css);
                }

                setInterval(function(){
                  try {
                    var player = document.querySelector('.html5-video-player');
                    var video = document.querySelector('video');
                    if (!window.__nqvYoutubeAdAssistantEnabled) {
                      if (previousAd && video) {
                        try { video.playbackRate = originalRate; } catch(e) {}
                        if (originalMuted !== null) video.muted = originalMuted;
                      }
                      previousAd = false;
                      originalMuted = null;
                      return;
                    }
                    var adShowing = !!(player &&
                      (player.classList.contains('ad-showing') ||
                       player.classList.contains('ad-interrupting')));

                    if (adShowing && video) {
                      if (!previousAd) {
                        originalMuted = video.muted;
                        originalRate = video.playbackRate || 1;
                      }
                      video.muted = true;
                      try { video.playbackRate = 16; } catch(e) {}
                      var now = Date.now();
                      if (isFinite(video.duration) && video.duration > 0 &&
                          now - lastSeekAt > 900) {
                        try {
                          video.currentTime = Math.max(video.currentTime, video.duration - 0.2);
                          lastSeekAt = now;
                        } catch(e) {}
                      }
                    } else if (previousAd && video) {
                      try { video.playbackRate = originalRate; } catch(e) {}
                      if (originalMuted !== null) video.muted = originalMuted;
                      originalMuted = null;
                    }

                    previousAd = adShowing;
                    var buttons = document.querySelectorAll(
                      '.ytp-ad-skip-button,.ytp-ad-skip-button-modern,' +
                      '.ytp-skip-ad-button,.ytp-ad-skip-button-slot,' +
                      'ytm-skip-ad-button-renderer button,.ytm-ad-skip-button'
                    );
                    for (var i = 0; i < buttons.length; i++) {
                      var button = buttons[i];
                      if (button && !button.disabled && button.getClientRects().length) {
                        button.click();
                      }
                    }
                  } catch(e) {}
                }, 350);
              } catch(e) {}
            })();
        """.trimIndent()
        web.evaluateJavascript(script, null)

        // A deterministic test-only hook is activated solely by this explicit URL query.
        // It simulates YouTube's ad DOM so CI can verify the real watchdog without relying
        // on Google serving an actual ad to an unauthenticated emulator.
        if (syntheticAdTest) {
            android.util.Log.i(
                "NQV-YOUTUBE-AD-TEST",
                "SYNTHETIC_AD_WATCHDOG_SCHEDULED url=$pageUrl"
            )
            val syntheticAd = """
                (function(){
                  try {
                    window.__nqvYoutubeAdTestClicked = false;
                    window.__nqvYoutubeAdTestResult = false;
                    var player = document.querySelector('.html5-video-player');
                    var createdPlayer = !player;
                    if (!player) {
                      player = document.createElement('div');
                      player.className = 'html5-video-player';
                      document.body.appendChild(player);
                    }
                    var video = player.querySelector('video') || document.querySelector('video');
                    var createdVideo = !video;
                    if (!video) {
                      video = document.createElement('video');
                      player.appendChild(video);
                    }
                    var originalMuted = video.muted;
                    var originalRate = video.playbackRate || 1;
                    player.classList.add('ad-showing');
                    var skip = document.createElement('button');
                    skip.className = 'ytp-ad-skip-button';
                    skip.textContent = 'Skip';
                    skip.style.cssText = 'position:fixed!important;left:12px!important;top:12px!important;width:110px!important;height:42px!important;display:block!important;visibility:visible!important;z-index:2147483647!important;';
                    skip.addEventListener('click', function(){
                      window.__nqvYoutubeAdTestClicked = true;
                    });
                    document.body.appendChild(skip);
                    setTimeout(function(){
                      var clickedOk = window.__nqvYoutubeAdTestClicked === true;
                      var mutedOk = video.muted === true;
                      var playbackRate = video.playbackRate || 1;
                      var speedOk = Math.abs(playbackRate - 16) < 0.1;
                      window.__nqvYoutubeAdTestDiagnostics = {
                        clicked: clickedOk,
                        muted: mutedOk,
                        playbackRate: playbackRate,
                        speedOk: speedOk,
                        playerFound: !!player,
                        videoFound: !!video,
                        skipAttached: !!skip.parentNode,
                        skipRectCount: skip.getClientRects().length
                      };
                      window.__nqvYoutubeAdTestResult = clickedOk && mutedOk && speedOk;
                      player.classList.remove('ad-showing');
                      video.muted = originalMuted;
                      try { video.playbackRate = originalRate; } catch(e) {}
                      skip.remove();
                      if (createdVideo) video.remove();
                      if (createdPlayer) player.remove();
                    }, 1000);
                  } catch(e) {
                    window.__nqvYoutubeAdTestResult = false;
                    window.__nqvYoutubeAdTestDiagnostics = {error:String(e && e.message || e)};
                  }
                })();
            """.trimIndent()
            web.evaluateJavascript(syntheticAd, null)
            Handler(Looper.getMainLooper()).postDelayed({
                if (!isFinishing && !isDestroyed) {
                    web.evaluateJavascript(
                        "window.__nqvYoutubeAdTestResult === true ? 'PASS' : 'FAIL'"
                    ) { result ->
                        android.util.Log.i(
                            "NQV-YOUTUBE-AD-TEST",
                            "SYNTHETIC_AD_WATCHDOG=$result url=$pageUrl"
                        )
                        web.evaluateJavascript(
                            "JSON.stringify(window.__nqvYoutubeAdTestDiagnostics || {})"
                        ) { diagnostics ->
                            android.util.Log.i(
                                "NQV-YOUTUBE-AD-TEST",
                                "SYNTHETIC_AD_WATCHDOG_DIAGNOSTICS=$diagnostics"
                            )
                        }
                    }
                }
            }, 1500L)
        }
    }

    private fun switchTo(tab: BrowserTab) {
        // Capture the outgoing visible tab once at low resolution, before it becomes GONE.
        activeTab?.takeIf { it !== tab }?.let(::captureTabThumbnail)
        activeTab = tab
        if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
            android.util.Log.i(
                "NQV-Navigation",
                "ACTIVE_TAB_SELECTED|internalStart=" + isInternalStart(tab.url) +
                    "|url=" + Uri.encode(tab.url)
            )
        }
        if (!privateMode && mediaPlaybackTab == null) MediaPlaybackService.setActiveWebView(tab.webView)
        tabs.forEach { it.webView.visibility = if (it === tab) View.VISIBLE else View.GONE }
        addressInput.setText(if (isInternalStart(tab.url)) "" else readableAddress(tab.url))
        progressBar.visibility = View.GONE
        setBrowserFullscreen(false)
        startMediaMonitor(tab)
        updateHeader()
        if (privateMode) {
            schedulePrivateNavigationSnapshotFocusRecovery(
                "active-tab-selected", activityResumeGeneration
            )
        }
        scheduleNavigationAcceptanceSnapshotCacheRefresh("active-tab-selected")
    }


    private fun showStartPage(tab: BrowserTab, continueTab: BrowserTab? = null) {
        tab.lastExplicitNavigationUrl = null
        tab.startPageNavigationGeneration = tab.navigationGeneration
        tab.recoveredStartNavigationGeneration = -1L
        tab.url = "https://start.nqv.local/"
        tab.title = "NQV Browser"
        tab.thumbnailDirty = true
        tab.blockedCount = 0
        synchronized(tab) { tab.blockedRequests.clear() }
        setBrowserFullscreen(false)

        val recent = continueTab?.takeIf {
            !privateMode && it !== tab && it.url.startsWith("http", true) && !isInternalStart(it.url)
        }
        val previewBase64 = recent?.thumbnail?.let { bitmap ->
            runCatching {
                val out = java.io.ByteArrayOutputStream()
                bitmap.compress(Bitmap.CompressFormat.JPEG, 70, out)
                android.util.Base64.encodeToString(out.toByteArray(), android.util.Base64.NO_WRAP)
            }.getOrDefault("")
        }.orEmpty()
        val recentUrl = JSONObject.quote(recent?.url.orEmpty())
        val recentTitle = JSONObject.quote(recent?.title.orEmpty())
        val recentPreview = JSONObject.quote(if (previewBase64.isNotEmpty()) "data:image/jpeg;base64,$previewBase64" else "")
        val acceptanceDebug =
            (applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0
        val defaultFavorites = JSONArray().apply {
            put("https://www.google.com")
            put("https://www.youtube.com")
            put("https://www.wikipedia.org")
            put("https://vnexpress.net")
        }
        val favoriteUrls = runCatching {
            val saved = JSONArray(prefs.getString("home_favorites", "[]"))
            if (saved.length() == 4) saved else defaultFavorites
        }.getOrDefault(defaultFavorites)
        val favoritesJsonForScript = JSONObject.quote(favoriteUrls.toString())
        val initialBlockedCount = tab.blockedCount
        val initialTrackerCount = trackerBlockedCount(tab)
        val initialShieldState = if (prefs.getBoolean("adblock_enabled", true)) "Khiên đang bật" else "Khiên đang tắt"
        val themeName = if (darkGlassEnabled) "dark" else "light"
        // Keep full liquid-glass blur on capable physical devices. The emulator
        // retains translucent surfaces, mesh, rims and shadows without CSS blur passes.
        val pageBackdropFilterCss =
            NqvGlassBackdropPolicy.cssFilter(supportsNativeBackdropBlur())

        val htmlTemplate = """
            <!doctype html><html lang="vi" data-theme="__DARK_THEME__"><head><meta charset="utf-8">
            <meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1">
            <meta name="color-scheme" content="light dark"><title>NQV Browser</title>
            <style>
            :root{--ink:#20334a;--muted:#6d7c91;--glass:rgba(255,255,255,.65);--line:rgba(255,255,255,.80);
              --shadow:0 20px 40px -10px rgba(0,0,0,.12),0 5px 16px rgba(40,63,111,.08),inset 0 1px 0 rgba(255,255,255,.80),inset 0 -1px 3px rgba(78,100,145,.12);
              --accent:#16875d;--accent-soft:#dff5e9}
            *{box-sizing:border-box}
            html,body{margin:0;min-height:100%;font-family:Roboto,Arial,sans-serif;color:var(--ink);background:#e8f2ff}
            body{padding:12px 12px 108px;background:
              radial-gradient(ellipse at 12% 7%,rgba(112,196,255,.50),transparent 42%),
              radial-gradient(ellipse at 88% 22%,rgba(195,158,255,.43),transparent 38%),
              radial-gradient(ellipse at 20% 76%,rgba(140,235,216,.42),transparent 43%),
              radial-gradient(ellipse at 85% 85%,rgba(255,180,211,.35),transparent 38%),#eaf2ff}
            .page{width:min(680px,100%);margin:0 auto;display:flex;flex-direction:column;gap:16px}
            .glass{position:relative;isolation:isolate;overflow:hidden;background:var(--glass);
              border:1px solid rgba(255,255,255,.30);border-top-color:rgba(255,255,255,.80);
              border-radius:30px;box-shadow:var(--shadow);
              backdrop-filter:$pageBackdropFilterCss;-webkit-backdrop-filter:$pageBackdropFilterCss}
            .hero{padding:17px 18px 20px;min-height:202px}
            .hero:before,.glass:after{content:"";position:absolute;pointer-events:none;inset:0;border-radius:inherit}
            .glass:after{border:1px solid rgba(255,255,255,.30);border-top-color:rgba(255,255,255,.80);
              box-shadow:inset 0 1px 0 rgba(255,255,255,.42),inset 0 -1px 3px rgba(65,92,138,.10)}
            .hero:before{background:linear-gradient(135deg,rgba(255,255,255,.54),transparent 54%,rgba(255,255,255,.15));z-index:-1}
            .hero-top{display:flex;align-items:center;justify-content:space-between;gap:8px}
            .hero-brand{display:flex;align-items:center;gap:9px;min-width:0;font-size:11px;font-weight:750;letter-spacing:.5px;color:#405d79}
            .hero-brand span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
            .logo{width:38px;height:38px;object-fit:contain;filter:drop-shadow(0 4px 10px rgba(16,48,88,.20))}
            .date{font-size:10.5px;color:var(--muted);white-space:nowrap;background:rgba(255,255,255,.38);
              border:1px solid rgba(255,255,255,.65);border-radius:18px;padding:7px 10px}
            .hero-copy{padding:19px 2px 0}
            .hero-copy .kicker{font-size:10px;letter-spacing:1.3px;text-transform:uppercase;color:#537997;font-weight:800}
            .hero-copy h1{font-size:28px;line-height:1.08;margin:7px 0 3px;font-weight:700;letter-spacing:-.6px;color:#253c5c}
            .hero-copy h2{font-size:15px;line-height:1.3;margin:0;font-weight:700;color:#39658a}
            .hero-copy p{font-size:12px;line-height:1.55;color:#627890;margin:8px 0 0;max-width:460px}
            .hero-copy .hero-copyright{font-size:10px;line-height:1.35;font-weight:700;letter-spacing:.15px;color:#58738f;margin:8px 0 0}
            .search{display:flex;align-items:center;gap:7px;padding:6px 7px 6px 12px;min-height:54px}
            .search-field{display:flex;align-items:center;gap:8px;flex:1;min-width:0;min-height:40px;text-decoration:none;cursor:text}
            .search-icon{display:flex;align-items:center;justify-content:center;width:28px;height:28px;flex:0 0 auto;
              border-radius:50%;background:rgba(30,156,107,.13);color:#16875d;font-size:19px}
            input{flex:1;min-width:0;border:0;outline:0;background:transparent;color:#263e58;font-size:14px;padding:8px 2px}
            input::placeholder{color:#8a9aae}
            .search button{border:1px solid rgba(255,255,255,.74);border-radius:22px;min-height:40px;padding:0 16px;
              background:linear-gradient(135deg,#159a69,#08744e);color:#fff;font-size:12px;font-weight:750;
              box-shadow:0 5px 14px rgba(8,116,78,.20)}
            .quick{display:flex;gap:9px;justify-content:center}
            .quick button{border:1px solid rgba(255,255,255,.78);border-radius:19px;min-height:40px;padding:0 14px;
              background:rgba(255,255,255,.36);color:#47627e;font-size:11.5px;font-weight:700}
            .section{padding:15px 14px 14px}
            .section-head{display:flex;justify-content:space-between;align-items:center;gap:8px;margin:0 2px 12px}
            .section-head strong{font-size:11px;letter-spacing:.9px;color:#5e7892;font-weight:800}
            .section-head span{font-size:10.5px;color:#8595a9}
            .edit{border:1px solid rgba(255,255,255,.75);border-radius:18px;background:rgba(255,255,255,.40);
              color:#477399;font-size:10.5px;font-weight:750;padding:7px 12px;min-height:32px}
            .shortcuts{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:11px}
            .shortcut{display:flex;flex-direction:column;align-items:center;gap:6px;min-width:0;text-decoration:none;
              color:#425d78;font-size:10.5px;font-weight:700}
            .bubble{width:52px;height:52px;display:flex;align-items:center;justify-content:center;border-radius:19px;
              border:1px solid rgba(255,255,255,.82);background:rgba(255,255,255,.48);
              box-shadow:0 7px 18px rgba(55,83,130,.09);font-size:21px;font-weight:850}
            .bubble.blue{color:#2478bc;background:rgba(183,224,255,.45)}
            .bubble.red{color:#e45f75;background:rgba(255,207,218,.48)}
            .bubble.green{color:#13895b;background:rgba(183,241,216,.55)}
            .bubble.purple{color:#8361c4;background:rgba(221,203,255,.54)}
            .shortcut span:last-child{max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
            .privacy{padding:16px 15px}
            .privacy-top{display:flex;align-items:center;justify-content:space-between;gap:8px}
            .shield-state{font-size:10px;color:#12845a;font-weight:750;background:rgba(194,245,216,.48);
              border:1px solid rgba(255,255,255,.78);border-radius:18px;padding:6px 10px}
            .privacy-stats{display:grid;grid-template-columns:1fr 1fr;gap:10px}
            .privacy-stat{border:1px solid rgba(255,255,255,.76);border-radius:22px;background:rgba(255,255,255,.31);padding:12px}
            .privacy-stat strong{display:block;font-size:26px;line-height:1;color:#16875d;font-weight:800}
            .privacy-stat span{display:block;margin-top:6px;font-size:10.5px;line-height:1.35;color:#647d96}
            .privacy-foot{font-size:10px;line-height:1.45;color:#8192a6;margin:10px 2px 0}
            .suggestions{padding:15px}
            .news-list{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:9px}
            .news-item{display:flex;flex-direction:column;justify-content:space-between;gap:8px;min-height:104px;
              text-decoration:none;border:1px solid rgba(255,255,255,.80);border-radius:21px;
              background:rgba(255,255,255,.37);padding:12px;color:#365776}
            .news-item b{font-size:11.5px;line-height:1.3}
            .news-item span{font-size:10px;color:#7589a0;line-height:1.4}
            .news-icon{width:27px;height:27px;border-radius:10px;display:flex;align-items:center;justify-content:center;
              background:rgba(255,255,255,.55);font-size:14px;color:#3288b6}
            .continue{padding:15px}
            .recent{display:flex;gap:12px;align-items:center;border-radius:22px;background:rgba(255,255,255,.38);
              border:1px solid rgba(255,255,255,.72);padding:10px;min-height:92px}
            .recent img{width:84px;height:72px;border-radius:15px;object-fit:cover;background:#dfe8f1;flex:0 0 auto}
            .recent .details{display:flex;flex-direction:column;min-width:0;gap:6px;flex:1}
            .recent .title{font-size:13px;font-weight:750;color:#314b67;line-height:1.3;display:-webkit-box;
              -webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
            .recent .url{font-size:10px;color:#7d90a5;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
            .recent button{align-self:flex-start;border:1px solid rgba(255,255,255,.75);border-radius:18px;
              background:rgba(255,255,255,.48);color:#257c64;font-size:10.5px;font-weight:750;padding:8px 12px}
            .empty-recent{display:none;color:#7e8b83;font-size:11px;padding:12px 7px}
            .note{text-align:center;color:#8194aa;font-size:10px;padding:2px 0 8px}
            .nqv-touchable{position:relative;isolation:isolate;overflow:hidden;touch-action:manipulation;
              transform:translateZ(0);transition:transform .4s cubic-bezier(.34,1.56,.64,1),box-shadow .22s ease,border-color .20s ease;
              will-change:transform}
            .nqv-touchable:before{content:"";position:absolute;z-index:0;inset:-14%;pointer-events:none;opacity:0;border-radius:inherit;
              background:radial-gradient(circle at var(--nqv-touch-x,50%) var(--nqv-touch-y,50%),
              rgba(255,255,255,.78),rgba(158,223,255,.30) 25%,transparent 65%);transition:opacity .16s ease}
            .nqv-touchable.nqv-touching{transform:scale(.96);border-color:rgba(255,255,255,.97);
              box-shadow:0 7px 18px rgba(38,78,132,.17),inset 0 1px 0 rgba(255,255,255,.85)}
            .nqv-touchable.nqv-touching:before{opacity:1}
            .nqv-touchable>*{position:relative;z-index:1}
            html[data-theme="dark"] body{background:
              radial-gradient(ellipse at 10% 5%,rgba(43,77,135,.52),transparent 44%),
              radial-gradient(ellipse at 90% 23%,rgba(77,55,127,.44),transparent 40%),
              radial-gradient(ellipse at 20% 82%,rgba(57,86,154,.20),transparent 44%),#0A0A0C;color:#f3f6ff}
            html[data-theme="dark"] .glass{background:rgba(28,28,35,.60);border-color:rgba(255,255,255,.30);
              border-top-color:rgba(255,255,255,.80);
              box-shadow:0 20px 40px -10px rgba(0,0,0,.42),inset 0 1px 0 rgba(255,255,255,.22),inset 0 -1px 3px rgba(0,0,0,.22);
              backdrop-filter:$pageBackdropFilterCss;-webkit-backdrop-filter:$pageBackdropFilterCss}
            html[data-theme="dark"] .hero-copy h1,html[data-theme="dark"] .hero-copy h2,
            html[data-theme="dark"] .hero-brand,html[data-theme="dark"] .section-head strong,
            html[data-theme="dark"] .shortcut,html[data-theme="dark"] .recent .title,
            html[data-theme="dark"] .news-item,html[data-theme="dark"] .privacy-stat span{color:#eef3ff}
            html[data-theme="dark"] .hero-copy p,html[data-theme="dark"] .date,
            html[data-theme="dark"] .hero-copy .hero-copyright{color:#c6d4ec}
            html[data-theme="dark"] .section-head span,html[data-theme="dark"] .recent .url,
            html[data-theme="dark"] .news-item span,html[data-theme="dark"] .privacy-foot{color:#aebbd3}
            html[data-theme="dark"] input{color:#f7f9ff}
            html[data-theme="dark"] input::placeholder{color:#a5b2ca}
            html[data-theme="dark"] .search{background:rgba(39,50,72,.72);border-color:rgba(255,255,255,.24)}
            html[data-theme="dark"] .bubble,html[data-theme="dark"] .privacy-stat,
            html[data-theme="dark"] .news-item,html[data-theme="dark"] .recent{background:rgba(24,34,55,.48);border-color:rgba(255,255,255,.18)}
            html[data-theme="dark"] .shield-state{background:rgba(24,110,78,.35);border-color:rgba(255,255,255,.18);color:#9eebc4}
            @media(max-width:380px){
              body{padding:9px 9px 18px}.page{gap:12px}.hero{padding:14px;min-height:184px}
              .hero-copy h1{font-size:27px}.bubble{width:47px;height:47px;border-radius:17px}
              .shortcuts{gap:9px 5px}.news-list{gap:6px}.news-item{padding:9px;min-height:96px}
            }
            @media(prefers-reduced-motion:reduce){.nqv-touchable{transition:none}}
            </style></head><body><main class="page">
            <section class="hero glass">
              <div class="hero-top">
                <div class="hero-brand">
                  <img class="logo" src="/nqv_logo.png" alt="Logo NQV Browser trang chủ">
                  <span>KHÔNG GIAN KÍNH LỎNG</span>
                </div>
                <time class="date" id="today-date">Hôm nay</time>
              </div>
              <div class="hero-copy">
                <div class="kicker">NQV BROWSER · RIÊNG TƯ LÀ ƯU TIÊN</div>
                <h1>Xin chào, Nông Quang Vinh</h1>
                <h2>Khám phá ngay</h2>
                <p>Một không gian duyệt web trong trẻo, gọn gàng và được bảo vệ bởi Khiên NQV.</p>
                <p id="hero-copyright" class="hero-copyright" aria-label="© Nông Quang Vinh">© Nông Quang Vinh</p>
              </div>
            </section>

            <form class="search glass" id="search" role="search" aria-label="NQV Browser home search" style="position:relative">
              <label class="search-field" id="search-field" for="q" aria-label="NQV Browser home search field">
                <span class="search-icon" aria-hidden="true">⌕</span>
                <input id="q" type="search" role="searchbox" aria-label="Tìm kiếm hoặc nhập địa chỉ web" title="Tìm kiếm hoặc nhập địa chỉ web" autocomplete="off" placeholder="Tìm kiếm hoặc nhập địa chỉ web">
              </label>
              <button type="submit" aria-label="NQV Browser home search submit">Tìm</button>
              <div id="nqv-home-suggestions" role="group" aria-label="Gợi ý Google" style="display:none;position:absolute;z-index:99;left:0;right:0;top:calc(100% + 6px);background:rgba(255,255,255,.96);border:1px solid rgba(255,255,255,.8);border-radius:18px;box-shadow:0 8px 24px rgba(0,0,0,.16);overflow:hidden;text-align:left"></div>
            </form>
            <div class="quick">
              <button id="incognito" type="button">◉  Tab ẩn danh</button>
              <button id="bookmarks" type="button">☆  Dấu trang</button>
            </div>

            <section class="section glass">
              <div class="section-head">
                <strong>YÊU THÍCH</strong>
                <button class="edit" id="edit-favorites" type="button">Sửa</button>
              </div>
              <nav class="shortcuts">
                <a class="shortcut" data-favorite-index="0" href="https://www.google.com"><span class="bubble blue">G</span><span>Google</span></a>
                <a class="shortcut" data-favorite-index="1" href="https://www.youtube.com"><span class="bubble red">▶</span><span>YouTube</span></a>
                <a class="shortcut" data-favorite-index="2" href="https://www.wikipedia.org"><span class="bubble purple">W</span><span>Wikipedia</span></a>
                <a class="shortcut" data-favorite-index="3" href="https://vnexpress.net"><span class="bubble green">N</span><span>Tin tức</span></a>
              </nav>
            </section>

            <section class="privacy glass" id="privacy-report">
              <div class="section-head">
                <strong>BÁO CÁO QUYỀN RIÊNG TƯ</strong>
                <span class="shield-state" id="privacy-status">__ADBLOCK_ACTIVE__</span>
              </div>
              <div class="privacy-stats">
                <div class="privacy-stat">
                  <strong id="nqv-ads-blocked">__BLOCKED_COUNT__</strong>
                  <span>Yêu cầu bị chặn trên trang</span>
                </div>
                <div class="privacy-stat">
                  <strong id="nqv-trackers-blocked">__TRACKER_COUNT__</strong>
                  <span>Tracker nhận diện trong nhật ký</span>
                </div>
              </div>
              <div class="privacy-foot">Số liệu cập nhật từ bộ lọc NQV. Dung lượng và tốc độ chỉ hiển thị khi có số đo thực.</div>
            </section>

            <section class="suggestions glass">
              <div class="section-head">
                <strong>ĐỀ XUẤT HÔM NAY</strong>
                <span>Khám phá điều mới</span>
              </div>
              <div class="news-list">
                <a class="news-item" href="https://vnexpress.net">
                  <span class="news-icon">✦</span><b>Tin tức Việt Nam</b><span>Thời sự · Công nghệ · Đời sống</span>
                </a>
                <a class="news-item" href="https://www.wikipedia.org">
                  <span class="news-icon">⌘</span><b>Tri thức mở</b><span>Khám phá kiến thức và chủ đề mới</span>
                </a>
                <a class="news-item" href="https://developer.android.com">
                  <span class="news-icon">◇</span><b>Thế giới Android</b><span>Ứng dụng · Thiết kế · Phát triển</span>
                </a>
              </div>
            </section>

            <section class="continue glass" id="continue-card">
              <div class="section-head">
                <strong>TIẾP TỤC DUYỆT</strong><span>Trang vừa mở</span>
              </div>
              <div class="recent">
                <img id="recent-thumb" alt="Ảnh xem trước trang gần đây">
                <div class="details">
                  <div class="title" id="recent-title">Chưa có trang đang mở dở</div>
                  <div class="url" id="recent-url">Mở một trang web để tiếp tục ở đây</div>
                  <button id="recent-open" type="button">Tiếp tục duyệt</button>
                </div>
              </div>
              <div class="empty-recent" id="empty-recent">Khi tạo tab mới, trang vừa duyệt sẽ xuất hiện ở đây.</div>
            </section>
            <footer class="note">© Nông Quang Vinh · NQV Browser</footer>
            </main>
            <script>
            (function(){
              var today=document.getElementById('today-date');
              if(today){
                today.textContent=new Date().toLocaleDateString('vi-VN',{
                  weekday:'long',day:'2-digit',month:'long',year:'numeric'
                });
              }
              var initialFavorites=JSON.parse(__FAVORITES_JSON__);
              document.querySelectorAll('[data-favorite-index]').forEach(function(item){
                var index=Number(item.getAttribute('data-favorite-index'));
                var candidate=initialFavorites[index];
                if(typeof candidate==='string' && /^https:\/\//i.test(candidate)) item.href=candidate;
              });
              window.__nqvUpdatePrivacyStats=function(blocked,trackers,enabled){
                var ads=document.getElementById('nqv-ads-blocked');
                var tracker=document.getElementById('nqv-trackers-blocked');
                var status=document.getElementById('privacy-status');
                if(ads)ads.textContent=String(Math.max(0,Number(blocked)||0));
                if(tracker)tracker.textContent=String(Math.max(0,Number(trackers)||0));
                if(status)status.textContent=enabled?'Khiên đang bật':'Khiên đang tắt';
              };
              document.getElementById('edit-favorites').addEventListener('click',function(){
                console.log('NQV_HOME_EDIT_FAVORITES');
              });
              var searchInput=document.getElementById('q');
              var searchField=document.getElementById('search-field');
              var suggestionBox=document.getElementById('nqv-home-suggestions');
              var suggestionTimer=null,lastSuggestion='';
              window.__nqvRenderSuggestions=function(items){
                if(!suggestionBox||!Array.isArray(items))return;
                suggestionBox.textContent='';
                items.slice(0,7).forEach(function(item,index){
                  var row=document.createElement('button');
                  // Preserve the native button role so Android WebView exposes a
                  // genuinely clickable accessibility node for each search result.
                  row.type='button';
                  row.setAttribute('aria-label','Gợi ý tìm kiếm: '+item);
                  row.setAttribute('aria-posinset',String(index+1));
                  row.setAttribute('aria-setsize',String(Math.min(items.length,7)));
                  row.setAttribute('data-nqv-suggestion','true');
                  row.textContent='⌕  '+item;
                  row.style.cssText='box-sizing:border-box;width:100%;min-height:48px;display:flex;align-items:center;padding:0 14px;color:#202124;background:transparent;font:14px Roboto,Arial,sans-serif;border:0;border-bottom:1px solid #edf0ed;cursor:pointer;text-align:left';
                  row.addEventListener('click',function(){
                    searchInput.value=item;suggestionBox.style.display='none';
                    console.log('NQV_HOME_SUGGESTION_SELECTED|'+encodeURIComponent(item));
                    document.getElementById('search').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));
                  });
                  suggestionBox.appendChild(row);
                });
                suggestionBox.style.display=items.length?'block':'none';
                console.log('NQV_HOME_SUGGESTIONS_RENDERED|count='+suggestionBox.querySelectorAll('[data-nqv-suggestion=true]').length+'|visible='+(suggestionBox.getBoundingClientRect().height>0));
              };
              if(searchInput){
                if($acceptanceDebug){
                  searchInput.addEventListener('focus',function(){
                    console.log('NQV_HOME_SEARCH_FOCUS|active='+(document.activeElement===searchInput));
                  },true);
                  searchInput.addEventListener('blur',function(){
                    console.log('NQV_HOME_SEARCH_BLUR|active='+(document.activeElement===searchInput));
                  },true);
                  searchInput.addEventListener('keydown',function(event){
                    if(event.key==='Enter'||event.keyCode===13){
                      console.log('NQV_HOME_SEARCH_ENTER_KEYDOWN|trusted='+event.isTrusted+
                        '|active='+(document.activeElement===searchInput));
                    }
                  },true);
                }
                searchInput.addEventListener('input',function(){
                  var q=searchInput.value.trim();
                  if(suggestionTimer)clearTimeout(suggestionTimer);
                  if(q.length<2){
                    if(suggestionBox)suggestionBox.style.display='none';
                    console.log('NQV_HOME_SUGGEST_HIDE');
                    return;
                  }
                  suggestionTimer=setTimeout(function(){
                    if(q!==lastSuggestion){lastSuggestion=q;console.log('NQV_HOME_SUGGEST|'+encodeURIComponent(q));}
                  },260);
                });
                searchInput.addEventListener('blur',function(){setTimeout(function(){if(suggestionBox)suggestionBox.style.display='none';},180);});
              }
              var expectedSearchHint='Tìm kiếm hoặc nhập địa chỉ web';
              if(searchInput &&
                 searchInput.getAttribute('placeholder')===expectedSearchHint &&
                 searchInput.getAttribute('aria-label')===expectedSearchHint &&
                 searchInput.getAttribute('role')==='searchbox'){
                console.log('NQV_HOME_SEARCH_READY|placeholder='+searchInput.getAttribute('placeholder')+
                  '|ariaLabel='+searchInput.getAttribute('aria-label')+'|role='+searchInput.getAttribute('role'));
              }else{
                console.error('NQV_HOME_SEARCH_MISSING|placeholder='+(searchInput&&searchInput.getAttribute('placeholder'))+
                  '|ariaLabel='+(searchInput&&searchInput.getAttribute('aria-label'))+
                  '|role='+(searchInput&&searchInput.getAttribute('role')));
              }
              if(searchField &&
                 searchField.tagName==='LABEL' &&
                 searchField.htmlFor==='q' &&
                 searchField.getAttribute('aria-label')==='NQV Browser home search field'){
                console.log('NQV_HOME_SEARCH_A11Y_READY|label=NQV Browser home search field|for=q');
              }else{
                console.error('NQV_HOME_SEARCH_A11Y_MISSING|label='+
                  (searchField&&searchField.getAttribute('aria-label'))+
                  '|for='+(searchField&&searchField.htmlFor));
              }
              if($acceptanceDebug && searchInput){
                var reportHomeSearchGeometry=function(){
                  var r=searchInput.getBoundingClientRect();
                  console.log('NQV_HOME_SEARCH_GEOMETRY|left='+r.left.toFixed(2)+
                    '|top='+r.top.toFixed(2)+'|width='+r.width.toFixed(2)+
                    '|height='+r.height.toFixed(2)+'|viewportWidth='+window.innerWidth+
                    '|viewportHeight='+window.innerHeight+'|dpr='+window.devicePixelRatio);
                };
                reportHomeSearchGeometry();
                requestAnimationFrame(reportHomeSearchGeometry);
                window.addEventListener('load',reportHomeSearchGeometry,{once:true});
                window.addEventListener('resize',reportHomeSearchGeometry);
                searchInput.addEventListener('input',function(){
                  console.log('NQV_HOME_SEARCH_INPUT|'+encodeURIComponent(searchInput.value));
                });
              }
              document.getElementById('search').addEventListener('submit',function(e){
                e.preventDefault();
                e.stopImmediatePropagation();
                var q=searchInput.value.trim();
                console.log('NQV_HOME_SEARCH_SUBMIT|defaultPrevented='+e.defaultPrevented);
                if(q){console.log('NQV_HOME_SEARCH|'+encodeURIComponent(q));}
                return false;
              },true);
              var recentUrl=__CONTINUE_URL__;
              var recentTitle=__CONTINUE_TITLE__;
              var recentPreview=__CONTINUE_PREVIEW__;
              var card=document.getElementById('continue-card');
              if(recentUrl){
                document.getElementById('recent-title').textContent=recentTitle||'Trang vừa mở';
                document.getElementById('recent-url').textContent=recentUrl.replace(/^https?:\/\//,'');
                if(recentPreview)document.getElementById('recent-thumb').src=recentPreview;
                else document.getElementById('recent-thumb').style.display='none';
                document.getElementById('recent-open').addEventListener('click',function(){location.href=recentUrl;});
              }else{
                document.querySelector('.recent').style.display='none';
                document.getElementById('empty-recent').style.display='block';
              }
              document.getElementById('incognito').addEventListener('click',function(){console.log('NQV_HOME_INCOGNITO');});
              document.getElementById('bookmarks').addEventListener('click',function(){console.log('NQV_HOME_BOOKMARKS');});
              // Delegate pointer optics to the home document. The glow follows the
              // actual finger position; no frame loop, layout reads or WebView capture.
              var touchSelector='.search button,.quick button,.shortcut,.recent button,.news-item';
              var activeTouch=null;
              function moveLiquidTouch(event,target){
                var rect=target.getBoundingClientRect();
                target.style.setProperty('--nqv-touch-x',(event.clientX-rect.left)+'px');
                target.style.setProperty('--nqv-touch-y',(event.clientY-rect.top)+'px');
              }
              document.addEventListener('pointerdown',function(event){
                var target=event.target&&event.target.closest?event.target.closest(touchSelector):null;
                if(!target)return;
                activeTouch=target;moveLiquidTouch(event,target);target.classList.add('nqv-touchable','nqv-touching');
                console.log('NQV_HOME_LIQUID_TOUCH_DOWN|'+(target.id||target.className||target.tagName));
              },{passive:true});
              document.addEventListener('pointermove',function(event){
                if(activeTouch)moveLiquidTouch(event,activeTouch);
              },{passive:true});
              function releaseHomeTouch(){
                if(activeTouch)activeTouch.classList.remove('nqv-touching');
                activeTouch=null;
              }
              document.addEventListener('pointerup',releaseHomeTouch,{passive:true});
              document.addEventListener('pointercancel',releaseHomeTouch,{passive:true});
              document.addEventListener('lostpointercapture',releaseHomeTouch,{passive:true});
              document.querySelectorAll(touchSelector).forEach(function(el){el.classList.add('nqv-touchable');});
              console.log('NQV_HOME_LIQUID_TOUCH_READY');
            })();
            </script></body></html>
        """.trimIndent()
        val html = htmlTemplate
            .replace("__CONTINUE_URL__", recentUrl)
            .replace("__CONTINUE_TITLE__", recentTitle)
            .replace("__CONTINUE_PREVIEW__", recentPreview)
            .replace("__DARK_THEME__", themeName)
            .replace("__FAVORITES_JSON__", favoritesJsonForScript)
            .replace("__BLOCKED_COUNT__", initialBlockedCount.toString())
            .replace("__TRACKER_COUNT__", initialTrackerCount.toString())
            .replace("__ADBLOCK_ACTIVE__", initialShieldState)
        tab.startPageHtml = html
        android.util.Log.i(
            "NQV-StartPage",
            "DOCUMENT_STORED tab=${tab.id.take(8)} chars=${html.length}"
        )
        tab.webView.loadDataWithBaseURL("https://start.nqv.local/", html, "text/html", "UTF-8", null)
        if (activeTab === tab) {
            addressInput.setText("")
            updateHeader()
        }
    }

    private fun hideOmniboxSuggestions() {
        suggestionGeneration++
        suggestionRunnable?.let { uiHandler.removeCallbacks(it) }
        suggestionRunnable = null
        omniboxSuggestionsPopup?.dismiss()
        omniboxSuggestionsPopup = null
        scheduleNavigationAcceptanceSnapshotCacheRefresh("omnibox-suggestions-dismissed")
    }

    private fun scheduleGoogleSuggestions(rawQuery: String) {
        suggestionRunnable?.let { uiHandler.removeCallbacks(it) }
        val query = rawQuery.trim()
        if (query.length < 2 || query.contains('\n') || query.contains('\r')) {
            hideOmniboxSuggestions()
            return
        }
        val generation = ++suggestionGeneration
        val task = Runnable {
            fetchGoogleSuggestions(query) { suggestions ->
                if (generation == suggestionGeneration && addressInput.hasFocus()) {
                    renderOmniboxSuggestions(query, suggestions)
                }
            }
        }
        suggestionRunnable = task
        uiHandler.postDelayed(task, 260L)
    }

    private fun fetchGoogleSuggestions(query: String, callback: (List<String>) -> Unit) {
        Thread {
            val values = runCatching {
                val endpoint = URL("https://suggestqueries.google.com/complete/search?client=firefox&q=" +
                    URLEncoder.encode(query, "UTF-8"))
                val connection = endpoint.openConnection() as HttpURLConnection
                connection.connectTimeout = 3000
                connection.readTimeout = 3000
                connection.requestMethod = "GET"
                connection.setRequestProperty("User-Agent", WebSettings.getDefaultUserAgent(this))
                connection.setRequestProperty("Accept", "application/json")
                try {
                    val payload = connection.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
                    val json = JSONArray(payload)
                    val items = json.optJSONArray(1) ?: JSONArray()
                    (0 until items.length()).map { items.optString(it) }
                        .filter { it.isNotBlank() }.distinct().take(7)
                } finally { connection.disconnect() }
            }.getOrDefault(emptyList())
            uiHandler.post { callback(values) }
        }.start()
    }

    private fun renderOmniboxSuggestions(query: String, suggestions: List<String>) {
        if (suggestions.isEmpty() || !addressInput.hasFocus() || isFinishing || isDestroyed) {
            hideOmniboxSuggestions()
            return
        }
        val list = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = glassBackground(18f, true)
            setPadding(dp(4), dp(4), dp(4), dp(4))
        }
        suggestions.forEach { suggestion ->
            list.addView(TextView(this).apply {
                text = "⌕   $suggestion"
                textSize = 14f
                setTextColor(textPrimary)
                gravity = Gravity.CENTER_VERTICAL
                minHeight = dp(44)
                setPadding(dp(12), 0, dp(12), 0)
                isSingleLine = true
                ellipsize = TextUtils.TruncateAt.END
                setOnClickListener {
                    hideOmniboxSuggestions()
                    addressInput.setText(suggestion)
                    submitAddressFromOmnibox(suggestion)
                }
            }, LinearLayout.LayoutParams(-1, dp(44)))
        }
        omniboxSuggestionsPopup?.dismiss()
        omniboxSuggestionsPopup = PopupWindow(list, addressCard.width.coerceAtLeast(dp(220)),
            LinearLayout.LayoutParams.WRAP_CONTENT, true).apply {
            elevation = dp(12).toFloat()
            isOutsideTouchable = true
            setBackgroundDrawable(android.graphics.drawable.ColorDrawable(Color.TRANSPARENT))
            setOnDismissListener {
                if (omniboxSuggestionsPopup === this) omniboxSuggestionsPopup = null
                scheduleNavigationAcceptanceSnapshotCacheRefresh("omnibox-suggestions-window-dismissed")
            }
            showAsDropDown(addressCard, 0, dp(4))
        }
        scheduleNavigationAcceptanceSnapshotCacheRefresh("omnibox-suggestions-shown")
        android.util.Log.i("NQV-SearchSuggest", "GOOGLE_SUGGESTIONS_SHOWN queryLength=${query.length} count=${suggestions.size}")
    }

    /**
     * The home page is rendered inside WebView, but its suggestion rows must be
     * exposed as real Android accessibility/click targets. Some Android System
     * WebView versions flatten dynamically inserted DOM buttons into non-clickable
     * accessibility text nodes. Render the fetched rows in a native PopupWindow,
     * positioned from the live search-form DOM bounds, so touch, TalkBack and
     * UiAutomator all operate on the same actual Android TextViews.
     */
    private fun dismissHomeSuggestionsPopup(invalidateGeneration: Boolean = true) {
        if (invalidateGeneration) homeSuggestionGeneration++
        val popup = homeSuggestionsPopup
        homeSuggestionsPopup = null
        popup?.setOnDismissListener(null)
        popup?.dismiss()
        scheduleNavigationAcceptanceSnapshotCacheRefresh("home-suggestions-dismissed")
    }

    private fun showHomeSuggestionPopup(
        tab: BrowserTab,
        query: String,
        suggestions: List<String>,
        generation: Int
    ) {
        if (suggestions.isEmpty() || generation != homeSuggestionGeneration ||
            tab !in tabs || activeTab !== tab || !isHomeSearchTab(tab) ||
            isFinishing || isDestroyed
        ) {
            dismissHomeSuggestionsPopup(invalidateGeneration = false)
            android.util.Log.i(
                "NQV-SearchSuggest",
                "HOME_SUGGESTIONS_RENDER_DISPATCHED result=render-dispatched-empty-or-stale"
            )
            return
        }

        val expectedQuery = JSONObject.quote(query)
        val anchorScript = """
            (function(){
              var input=document.getElementById('q');
              var form=document.getElementById('search');
              if(!input||!form||input.value.trim()!==$expectedQuery)return null;
              var rect=form.getBoundingClientRect();
              var style=window.getComputedStyle(form);
              var visible=rect.width>0&&rect.height>0&&style.display!=='none'&&
                style.visibility!=='hidden'&&Number(style.opacity)>0;
              if(!visible)return null;
              return JSON.stringify({
                query:input.value.trim(),
                left:rect.left,top:rect.top,right:rect.right,bottom:rect.bottom,
                visible:visible
              });
            })()
        """.trimIndent()

        tab.webView.evaluateJavascript(anchorScript) { raw ->
            if (generation != homeSuggestionGeneration || tab !in tabs ||
                activeTab !== tab || !isHomeSearchTab(tab) || isFinishing || isDestroyed
            ) return@evaluateJavascript

            val decoded = runCatching {
                val parsed = org.json.JSONTokener(raw ?: "null").nextValue()
                parsed as? String
            }.getOrNull()
            val geometry = decoded?.let { runCatching { JSONObject(it) }.getOrNull() }
            val actualQuery = geometry?.optString("query").orEmpty()
            val visible = geometry?.optBoolean("visible", false) == true
            val leftCss = geometry?.optDouble("left", Double.NaN) ?: Double.NaN
            val topCss = geometry?.optDouble("top", Double.NaN) ?: Double.NaN
            val rightCss = geometry?.optDouble("right", Double.NaN) ?: Double.NaN
            val bottomCss = geometry?.optDouble("bottom", Double.NaN) ?: Double.NaN
            if (
                actualQuery != query || !visible ||
                !leftCss.isFinite() || !topCss.isFinite() ||
                !rightCss.isFinite() || !bottomCss.isFinite() ||
                rightCss <= leftCss || bottomCss <= topCss ||
                root.width <= 0 || root.height <= 0
            ) {
                android.util.Log.w(
                    "NQV-SearchSuggest",
                    "HOME_SUGGESTIONS_ANCHOR_FAILED queryLength=${query.length} " +
                        "actualQuery=${Uri.encode(actualQuery)} visible=$visible " +
                        "rect=${leftCss},${topCss},${rightCss},${bottomCss}"
                )
                android.util.Log.i(
                    "NQV-SearchSuggest",
                    "HOME_SUGGESTIONS_RENDER_DISPATCHED result=anchor-failed"
                )
                return@evaluateJavascript
            }

            val webLocation = IntArray(2)
            val rootLocation = IntArray(2)
            tab.webView.getLocationInWindow(webLocation)
            root.getLocationInWindow(rootLocation)
            val scale = tab.webView.scale.coerceAtLeast(0.1f)
            val searchLeft = webLocation[0] - rootLocation[0] + (leftCss * scale).toInt()
            val searchTop = webLocation[1] - rootLocation[1] + (topCss * scale).toInt()
            val searchRight = webLocation[0] - rootLocation[0] + (rightCss * scale).toInt()
            val searchBottom = webLocation[1] - rootLocation[1] + (bottomCss * scale).toInt()
            val horizontalMargin = dp(12)
            val maxWidth = (root.width - horizontalMargin * 2).coerceAtLeast(dp(220))
            val popupWidth = (searchRight - searchLeft).coerceIn(dp(220), maxWidth)
            val popupLeft = searchLeft.coerceIn(
                horizontalMargin,
                (root.width - horizontalMargin - popupWidth).coerceAtLeast(horizontalMargin)
            )
            val popupTop = searchBottom + dp(6)
            // Reserve the fixed seven-control dock and gesture area; rows remain
            // scrollable rather than being placed underneath the browser controls.
            val availableHeight = root.height - popupTop - dp(96)
            if (availableHeight < dp(56)) {
                android.util.Log.w(
                    "NQV-SearchSuggest",
                    "HOME_SUGGESTIONS_ANCHOR_FAILED reason=insufficient-viewport " +
                        "root=${root.width}x${root.height} top=$popupTop available=$availableHeight"
                )
                android.util.Log.i(
                    "NQV-SearchSuggest",
                    "HOME_SUGGESTIONS_RENDER_DISPATCHED result=viewport-too-small"
                )
                return@evaluateJavascript
            }

            val rows = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(dp(4), dp(4), dp(4), dp(4))
                background = glassBackground(18f, true)
            }
            suggestions.take(7).forEachIndexed { index, suggestion ->
                val row = TextView(this).apply {
                    text = "⌕   $suggestion"
                    contentDescription = "Gợi ý tìm kiếm: $suggestion"
                    textSize = 14f
                    setTextColor(if (darkGlassEnabled) Color.WHITE else Color.rgb(32, 33, 36))
                    gravity = Gravity.CENTER_VERTICAL
                    minHeight = dp(48)
                    setPadding(dp(14), 0, dp(14), 0)
                    isSingleLine = true
                    ellipsize = TextUtils.TruncateAt.END
                    isClickable = true
                    isFocusable = true
                    importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_YES
                    background = android.graphics.drawable.RippleDrawable(
                        android.content.res.ColorStateList.valueOf(
                        Color.argb(34, Color.red(accent), Color.green(accent), Color.blue(accent))
                    ),
                        android.graphics.drawable.ColorDrawable(Color.TRANSPARENT),
                        null
                    )
                    setOnClickListener {
                        if (generation != homeSuggestionGeneration ||
                            tab !in tabs || activeTab !== tab || !isInternalStart(tab.url)
                        ) {
                            dismissHomeSuggestionsPopup()
                            return@setOnClickListener
                        }
                        dismissHomeSuggestionsPopup()
                        android.util.Log.i(
                            "NQV-SearchSuggest",
                            "HOME_SUGGESTION_SELECTED index=$index query=${Uri.encode(suggestion)}"
                        )
                        navigate(suggestion)
                    }
                }
                rows.addView(row, LinearLayout.LayoutParams(-1, dp(48)))
                if (index < suggestions.take(7).lastIndex) {
                    rows.addView(View(this).apply {
                        setBackgroundColor(if (darkGlassEnabled) Color.argb(34, 255, 255, 255)
                            else Color.rgb(237, 240, 237))
                    }, LinearLayout.LayoutParams(-1, dp(1)))
                }
            }

            val scroll = android.widget.ScrollView(this).apply {
                isFillViewport = false
                isVerticalScrollBarEnabled = false
                clipToPadding = false
                addView(rows, android.view.ViewGroup.LayoutParams(-1, -2))
            }
            val desiredHeight = dp(8) + dp(49) * suggestions.take(7).size
            val popupHeight = desiredHeight.coerceAtMost(availableHeight)
            // Keep touchable suggestion rows from taking Android window/input focus away
            // from the WebView form. The focused search input must continue receiving Enter.
            val popup = PopupWindow(scroll, popupWidth, popupHeight, false).apply {
                elevation = dp(14).toFloat()
                isTouchable = true
                isOutsideTouchable = true
                setBackgroundDrawable(android.graphics.drawable.ColorDrawable(Color.TRANSPARENT))
                inputMethodMode = PopupWindow.INPUT_METHOD_NOT_NEEDED
                setOnDismissListener {
                    if (homeSuggestionsPopup === this) homeSuggestionsPopup = null
                    scheduleNavigationAcceptanceSnapshotCacheRefresh("home-suggestions-window-dismissed")
                }
            }
            dismissHomeSuggestionsPopup(invalidateGeneration = false)
            homeSuggestionsPopup = popup
            runCatching {
                popup.showAtLocation(root, Gravity.TOP or Gravity.START, popupLeft, popupTop)
            }.onFailure { error ->
                if (homeSuggestionsPopup === popup) homeSuggestionsPopup = null
                android.util.Log.e(
                    "NQV-SearchSuggest",
                    "HOME_SUGGESTIONS_POPUP_SHOW_FAILED queryLength=${query.length}",
                    error
                )
                android.util.Log.i(
                    "NQV-SearchSuggest",
                    "HOME_SUGGESTIONS_RENDER_DISPATCHED result=popup-show-failed"
                )
                return@evaluateJavascript
            }

            scheduleNavigationAcceptanceSnapshotCacheRefresh("home-suggestions-shown")
            android.util.Log.i(
                "NQV-SearchSuggest",
                "HOME_SUGGESTIONS_NATIVE_SHOWN queryLength=${query.length} count=${suggestions.take(7).size} " +
                    "bounds=$popupLeft,$popupTop,${popupLeft + popupWidth},${popupTop + popupHeight}"
            )
            if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
                android.util.Log.i(
                    "NQV-Navigation",
                    "HOME_SUGGESTION_POPUP_SHOWN|tabId=${tab.id}|focusable=${popup.isFocusable}"
                )
            }
            android.util.Log.i(
                "NQV-SearchSuggest",
                "HOME_SUGGESTIONS_RENDER_DISPATCHED result=render-dispatched-native-accessibility"
            )
        }
    }

    private fun submitAddressFromOmnibox(rawInput: String) {
        val value = rawInput.trim()
        hideOmniboxSuggestions()
        if (value.isNotEmpty()) {
            val now = android.os.SystemClock.uptimeMillis()
            if (value == lastOmniboxSubmitText && now - lastOmniboxSubmitAtMs < 750L) {
                if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
                    android.util.Log.d(
                        "NQV-Navigation",
                        "ADDRESS_SUBMIT_DUPLICATE_SUPPRESSED|url=" + Uri.encode(value)
                    )
                }
                return
            }
            lastOmniboxSubmitText = value
            lastOmniboxSubmitAtMs = now
        }
        if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
            android.util.Log.i("NQV-Navigation", "ADDRESS_SUBMIT_RECEIVED|url=" + Uri.encode(value))
        }
        navigate(value)
    }

    private fun readableAddress(rawUrl: String): String {
        val uri = runCatching { Uri.parse(rawUrl) }.getOrNull() ?: return rawUrl
        if (!uri.isHierarchical || uri.scheme.isNullOrBlank()) return Uri.decode(rawUrl)
        val result = StringBuilder().append(uri.scheme).append("://").append(uri.encodedAuthority.orEmpty())
            .append(Uri.decode(uri.encodedPath.orEmpty()))
        uri.encodedQuery?.let { encoded ->
            val decoded = encoded.split("&").joinToString("&") { part ->
                val pair = part.split("=", limit = 2)
                Uri.decode(pair[0].replace("+", " ")) +
                    if (pair.size > 1) "=" + Uri.decode(pair[1].replace("+", " ")) else ""
            }
            result.append('?').append(decoded)
        }
        uri.encodedFragment?.let { result.append('#').append(Uri.decode(it)) }
        return result.toString()
    }

    private fun searchBaseUrl(): String = when (prefs.getString("search_engine", "Google")) {
        "Bing" -> "https://www.bing.com/search?q="
        "DuckDuckGo" -> "https://duckduckgo.com/?q="
        else -> "https://www.google.com/search?q="
    }

    private fun navigate(input: String) {
        dismissHomeSuggestionsPopup()
        while (dockPageIsVisible()) closeDockPage()
        val value = input.trim()
        if (value.isEmpty()) {
            addressInput.clearFocus()
            return
        }
        val target = resolveAddress(value)
        val tab = activeTab ?: return
        addressInput.setText(target)
        addressInput.clearFocus()
        (getSystemService(INPUT_METHOD_SERVICE) as? InputMethodManager)
            ?.hideSoftInputFromWindow(addressInput.windowToken, 0)
        if (isDebugAcceptanceDownload(Uri.parse(target))) {
            android.util.Log.i(
                "NQV-Navigation",
                "NATIVE_DOWNLOAD_DISPATCHED|url=" + Uri.encode(target)
            )
            downloadFile(target, tab.webView.settings.userAgentString,
                "attachment; filename=\"nqv-browser-download-test.txt\"", "text/plain")
            return
        }
        // Reset page counters before WebView begins navigation. Subresource interception
        // may race onPageStarted, so clearing state in that callback loses real blocks.
        synchronized(tab) {
            tab.blockedCount = 0
            tab.blockedRequests.clear()
        }
        tab.url = target
        updateHeader()
        tab.navigationGeneration += 1L
        tab.lastExplicitNavigationUrl = target
        tab.webView.stopLoading()
        android.util.Log.i(
            "NQV-Navigation",
            "NAVIGATION_REQUESTED|tabId=${tab.id}|generation=${tab.navigationGeneration}|" +
                "url=${Uri.encode(target)}"
        )
        applyDesktopSiteForUrl(tab.webView, target)
        tab.webView.loadUrl(target)
    }

    private fun resolveAddress(value: String): String {
        if (value.startsWith("http://", true) || value.startsWith("https://", true)) return value
        if (value.startsWith("about:", true)) return value
        if (!value.contains(' ') && value.contains('.') && !value.startsWith(".")) return "https://$value"
        return searchBaseUrl() + URLEncoder.encode(value, "UTF-8")
    }


    private fun scheduleNavigationAcceptanceSnapshotCacheRefresh(reason: String) {
        if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) == 0 ||
            !::root.isInitialized || isFinishing || isDestroyed
        ) return
        advanceNavigationAcceptanceUiStateRevision("cache-refresh-pending:$reason")
        navigationAcceptanceFreshnessHeartbeatRunnable?.let(uiHandler::removeCallbacks)
        navigationAcceptanceFreshnessHeartbeatRunnable = null
        persistNavigationSnapshotReadiness(this, null, "cache-refresh-pending:$reason", false)
        navigationAcceptanceCacheRefreshRunnable?.let(uiHandler::removeCallbacks)
        val refresh = Runnable {
            navigationAcceptanceCacheRefreshRunnable = null
            if (!isFinishing && !isDestroyed && ::root.isInitialized) {
                val capture = Runnable {
                    if (!isFinishing && !isDestroyed && ::root.isInitialized) {
                        if (root.width <= 0 || root.height <= 0) {
                            navigationAcceptanceCacheRefreshAttempts += 1
                            if (navigationAcceptanceCacheRefreshAttempts <= 5) {
                                scheduleNavigationAcceptanceSnapshotCacheRefresh(reason + "-layout-retry")
                            } else {
                                android.util.Log.w(
                                    "NQV-NavigationState",
                                    "SNAPSHOT_CACHE_NOT_READY|reason=" + reason +
                                        "|width=" + root.width + "|height=" + root.height +
                                        "|attempts=" + navigationAcceptanceCacheRefreshAttempts
                                )
                            }
                        } else {
                            navigationAcceptanceCacheRefreshAttempts = 0
                            // Never replace a valid foreground cache with an unfocused
                            // WebView sample. Wait for the exact Activity and WebView focus.
                            scheduleNavigationAcceptanceSnapshotCacheRefreshAfterFocus(
                                reason, activityResumeGeneration,
                                advanceUiStateRevision = false,
                                publishPendingReadiness = false
                            )
                        }
                    }
                }
                root.postOnAnimation(capture)
            }
        }
        navigationAcceptanceCacheRefreshRunnable = refresh
        uiHandler.postDelayed(refresh, 140L)
    }

    /**
     * Maintain a receiver-publishable immutable snapshot before later UI work can occupy
     * the Main Looper. Focus/geometry settling is asynchronous; no cache write occurs
     * until the Activity window and the active WebView all report real focus.
     */
    /**
     * Record normal-profile focus state and focus-request outcomes without performing
     * AtomicFile I/O on the Main Looper. This is diagnostic evidence only; the existing
     * focused cache validator remains the sole authority for navigation readiness.
     */
    private fun recordNormalNavigationSnapshotFocusEvidence(
        stage: String,
        reason: String,
        detail: String,
        tab: BrowserTab?,
        web: WebView?,
        extra: JSONObject = JSONObject()
    ) {
        if (privateMode ||
            (applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) == 0
        ) return
        val now = android.os.SystemClock.elapsedRealtime()
        val processName = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            android.app.Application.getProcessName()
        } else packageName
        val focusedView = if (::root.isInitialized) root.findFocus() else null
        val decorFocusedView = window.decorView.findFocus()
        val cacheText = synchronized(navigationAcceptanceSnapshotCacheLock) {
            navigationAcceptanceSnapshotCache
        }
        val cache = runCatching { cacheText?.let { JSONObject(it) } }.getOrNull()
        val modalKinds = JSONArray().apply {
            acceptanceModalDialogs.entries.filter { it.key.isShowing }.forEach { put(it.value) }
        }
        val payload = JSONObject()
            .put("sequence", ++normalNavigationSnapshotFocusRecoverySequence)
            .put("stage", stage)
            .put("reason", reason.take(180))
            .put("detail", detail.take(900))
            .put("elapsedRealtimeMs", now)
            .put("processName", processName)
            .put("pid", android.os.Process.myPid())
            .put("processInstanceId", NQVBApplication.processInstanceId)
            .put("activity", this@MainActivity.javaClass.simpleName)
            .put("activityInstanceId", System.identityHashCode(this))
            .put("resumeGeneration", activityResumeGeneration)
            .put("navigationOwnerIsThis", navigationAcceptanceActivity?.get() === this)
            .put("activityResumed", navigationAcceptanceActivityResumed)
            .put("activityForeground", !activityInBackground && !isFinishing && !isDestroyed)
            .put("navigationWindowHasFocus", navigationAcceptanceWindowHasFocus)
            .put("decorWindowHasFocus", window.decorView.hasWindowFocus())
            .put("rootAttached", ::root.isInitialized && root.isAttachedToWindow)
            .put("rootLaidOut", ::root.isInitialized && root.isLaidOut)
            .put("rootWidth", if (::root.isInitialized) root.width else 0)
            .put("rootHeight", if (::root.isInitialized) root.height else 0)
            .put("rootHasFocus", ::root.isInitialized && root.hasFocus())
            .put("rootFocusable", ::root.isInitialized && root.isFocusable)
            .put("rootFocusableInTouchMode", ::root.isInitialized && root.isFocusableInTouchMode)
            .put("rootFocusOwnerClass", focusedView?.javaClass?.name.orEmpty())
            .put("rootFocusOwnerDescription", focusedView?.contentDescription?.toString().orEmpty())
            .put("decorFocusOwnerClass", decorFocusedView?.javaClass?.name.orEmpty())
            .put("webContainerAttached", ::webContainer.isInitialized && webContainer.isAttachedToWindow)
            .put("webContainerWidth", if (::webContainer.isInitialized) webContainer.width else 0)
            .put("webContainerHeight", if (::webContainer.isInitialized) webContainer.height else 0)
            .put("activeTabId", tab?.id.orEmpty())
            .put("activeTabMatches", tab != null && activeTab === tab && tab in tabs)
            .put("tabCount", tabs.size)
            .put("webViewClass", web?.javaClass?.name.orEmpty())
            .put("webViewIdentity", web?.let { System.identityHashCode(it) } ?: 0)
            .put("webViewParentClass", web?.parent?.javaClass?.name.orEmpty())
            .put("webViewParentIsWebContainer", web?.parent === webContainer)
            .put("webViewAttached", web?.isAttachedToWindow == true)
            .put("webViewVisibility", web?.visibility ?: View.GONE)
            .put("webViewShown", web?.isShown == true)
            .put("webViewWidth", web?.width ?: 0)
            .put("webViewHeight", web?.height ?: 0)
            .put("webViewFocusable", web?.isFocusable == true)
            .put("webViewFocusableInTouchMode", web?.isFocusableInTouchMode == true)
            .put("webViewInTouchMode", web?.isInTouchMode == true)
            .put("webViewHasFocus", web?.hasFocus() == true)
            .put("webViewHasWindowFocus", web?.hasWindowFocus() == true)
            .put("addressInputHasFocus", ::addressInput.isInitialized && addressInput.hasFocus())
            .put("addressInputShown", ::addressInput.isInitialized && addressInput.isShown)
            .put("imeVisible", isAddressEditorImeVisible())
            .put("modalCount", modalKinds.length())
            .put("modalKinds", modalKinds)
            .put("homeSuggestionsPopupShowing", homeSuggestionsPopup?.isShowing == true)
            .put("omniboxSuggestionsPopupShowing", omniboxSuggestionsPopup?.isShowing == true)
            .put("dockPageVisible", dockPageIsVisible())
            .put("fullscreenCustomViewShowing", fullscreenCustomView != null)
            .put("miniPlayerShowing", miniPlayer != null)
            .put("cacheRevision", navigationAcceptanceSnapshotCacheRevision)
            .put("cacheCapturedAtElapsedRealtimeMs", cache?.optLong("snapshotCapturedAtElapsedRealtimeMs", 0L) ?: 0L)
            .put("cachePayloadRevision", cache?.optLong("snapshotCacheRevision", -1L) ?: -1L)
            .put("cacheTabId", cache?.optString("tabId").orEmpty())
            .put("cachePageKind", cache?.optString("pageKind").orEmpty())
            .put("cacheWebViewUrl", cache?.optString("webViewUrl").orEmpty())
            .put("cacheWebViewTitle", cache?.optString("webViewTitle").orEmpty())
        extra.keys().forEach { key ->
            runCatching { payload.put(key, extra.get(key)) }
        }
        android.util.Log.i("NQV-NavigationState", "NORMAL_FOCUS_EVIDENCE|" + payload)

        val evidenceFile = java.io.File(cacheDir, "nqv-acceptance-normal-focus-recovery.jsonl")
        val evidenceLine = payload.toString()
        val sequence = payload.optLong("sequence")
        val enqueuedAt = android.os.SystemClock.elapsedRealtime()
        android.util.Log.i(
            "NQV-NavigationState",
            "NORMAL_FOCUS_EVIDENCE_ENQUEUED|sequence=" + sequence + "|path=" + evidenceFile.name
        )
        runCatching {
            navigationAcceptanceDiagnosticsExecutor.execute {
                val writeStarted = android.os.SystemClock.elapsedRealtime()
                val queueDelayMs = (writeStarted - enqueuedAt).coerceAtLeast(0L)
                runCatching {
                    val priorLines = if (evidenceFile.isFile) {
                        evidenceFile.readLines(Charsets.UTF_8).takeLast(79)
                    } else emptyList()
                    val atomic = android.util.AtomicFile(evidenceFile)
                    val output = atomic.startWrite()
                    try {
                        output.write(
                            (priorLines + evidenceLine).joinToString("\n", postfix = "\n")
                                .toByteArray(Charsets.UTF_8)
                        )
                        atomic.finishWrite(output)
                    } catch (error: Throwable) {
                        atomic.failWrite(output)
                        throw error
                    }
                }.onSuccess {
                    val writeElapsedMs = (android.os.SystemClock.elapsedRealtime() - writeStarted).coerceAtLeast(0L)
                    android.util.Log.i(
                        "NQV-NavigationState",
                        "NORMAL_FOCUS_EVIDENCE_WRITE_COMPLETE|sequence=" + sequence +
                            "|queueDelayMs=" + queueDelayMs +
                            "|writeElapsedMs=" + writeElapsedMs +
                            "|bytes=" + evidenceFile.length() +
                            "|written=true"
                    )
                }.onFailure { error ->
                    android.util.Log.e(
                        "NQV-NavigationState",
                        "NORMAL_FOCUS_EVIDENCE_WRITE_FAILED|sequence=" + sequence +
                            "|queueDelayMs=" + queueDelayMs,
                        error
                    )
                }
            }
        }.onFailure { error ->
            android.util.Log.e(
                "NQV-NavigationState",
                "NORMAL_FOCUS_EVIDENCE_ENQUEUE_FAILED|sequence=" + sequence,
                error
            )
        }
    }

    /**
     * Recover only a lost descendant focus on the exact visible normal-profile WebView.
     * The request is rejected for stale owners, native dock pages, dialogs, suggestion
     * popups, address IME, fullscreen video, or any inactive/detached WebView.
     */
    private fun attemptNormalNavigationSnapshotFocusRecovery(
        reason: String,
        attempt: Int,
        tab: BrowserTab?,
        web: WebView?,
        activityWindowFocus: Boolean,
        geometryReady: Boolean
    ) {
        if (privateMode ||
            (applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) == 0 ||
            !::root.isInitialized || !::webContainer.isInitialized || tab == null || web == null
        ) return
        if (attempt != 0 && attempt % 12 != 0) return

        val processName = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            android.app.Application.getProcessName()
        } else packageName
        val activityInstanceId = System.identityHashCode(this@MainActivity)
        val processId = android.os.Process.myPid()
        val owner = NavigationSnapshotFocusRecoveryContract.Owner(
            isNormalActivity = !this@MainActivity.privateMode &&
                this@MainActivity.javaClass.simpleName == "MainActivity" &&
                this@MainActivity !is PrivateActivity,
            isCurrentActivity = navigationAcceptanceActivity?.get() === this@MainActivity,
            processName = processName,
            expectedProcessName = packageName,
            processInstanceId = NQVBApplication.processInstanceId,
            expectedProcessInstanceId = NQVBApplication.processInstanceId,
            pid = processId,
            expectedPid = processId,
            activityName = this@MainActivity.javaClass.simpleName,
            expectedActivityName = "MainActivity",
            activityInstanceId = activityInstanceId,
            expectedActivityInstanceId = activityInstanceId
        )
        val modalCount = acceptanceModalDialogs.entries.count { it.key.isShowing }
        val imeVisible = isAddressEditorImeVisible()
        val state = NavigationSnapshotFocusRecoveryContract.ViewState(
            activityResumed = navigationAcceptanceActivityResumed,
            activityForeground = !activityInBackground && !isFinishing && !isDestroyed,
            windowHasFocus = navigationAcceptanceWindowHasFocus && activityWindowFocus,
            rootAttached = root.isAttachedToWindow,
            rootLaidOut = geometryReady && root.isLaidOut,
            dockPageVisible = dockPageIsVisible(),
            modalCount = modalCount,
            suggestionPopupVisible =
                homeSuggestionsPopup?.let { it.isShowing && it.isFocusable } == true ||
                omniboxSuggestionsPopup?.let { it.isShowing && it.isFocusable } == true,
            activeTabMatches = activeTab === tab && tab in tabs && tab.webView === web &&
                web.parent === webContainer,
            webViewAttached = web.isAttachedToWindow && webContainer.isAttachedToWindow,
            webViewVisible = web.visibility == View.VISIBLE && web.isShown &&
                web.width > 0 && web.height > 0,
            webViewFocusable = web.isFocusable,
            webViewFocusableInTouchMode = web.isFocusableInTouchMode,
            webViewHasFocus = web.hasFocus(),
            webViewHasWindowFocus = web.hasWindowFocus(),
            addressInputHasFocus = ::addressInput.isInitialized && addressInput.hasFocus(),
            imeVisible = imeVisible,
            fullscreenActive = fullscreenCustomView != null || miniPlayer != null
        )
        val rejectionReasons = NavigationSnapshotFocusRecoveryContract.requestRejectionReasons(owner, state)
        if (rejectionReasons.isNotEmpty()) {
            val detail = rejectionReasons.joinToString(",")
            val extra = JSONObject()
                .put("rejectionReasons", JSONArray(rejectionReasons))
                .put("requestAttempt", attempt)
                .put("geometryReady", geometryReady)
                .put("activityWindowFocus", activityWindowFocus)
            android.util.Log.i(
                "NQV-NavigationState",
                "NORMAL_SNAPSHOT_FOCUS_RECOVERY|stage=gated|reason=" + reason +
                    "|attempt=" + attempt + "|rejections=" + detail
            )
            recordNormalNavigationSnapshotFocusEvidence(
                "gated", reason, detail, tab, web, extra
            )
            return
        }

        val clearedAddressFocus = NavigationSnapshotFocusRecoveryContract.shouldClearAddressInputFocus(
            state.addressInputHasFocus,
            state.imeVisible
        )
        if (clearedAddressFocus) addressInput.clearFocus()

        val requestFocusReturned = web.requestFocus(View.FOCUS_DOWN)
        val immediateHasFocus = web.hasFocus()
        val immediateHasWindowFocus = web.hasWindowFocus()
        val requestTouchFallback = NavigationSnapshotFocusRecoveryContract.needsTouchFocusFallback(
            immediateHasFocus, immediateHasWindowFocus
        )
        val requestFocusFromTouchReturned = if (requestTouchFallback && web.isAttachedToWindow) {
            web.requestFocusFromTouch()
        } else null
        val finalHasFocus = web.hasFocus()
        val finalHasWindowFocus = web.hasWindowFocus()
        val fullyFocused = finalHasFocus && finalHasWindowFocus
        val detail = "requestFocusReturned=" + requestFocusReturned +
            ";immediateHasFocus=" + immediateHasFocus +
            ";immediateHasWindowFocus=" + immediateHasWindowFocus +
            ";requestFocusFromTouchCalled=" + (requestTouchFallback && web.isAttachedToWindow) +
            ";requestFocusFromTouchReturned=" + (requestFocusFromTouchReturned?.toString() ?: "not-called") +
            ";finalHasFocus=" + finalHasFocus +
            ";finalHasWindowFocus=" + finalHasWindowFocus
        val extra = JSONObject()
            .put("requestAttempt", attempt)
            .put("clearedAddressInputFocus", clearedAddressFocus)
            .put("requestFocusReturned", requestFocusReturned)
            .put("immediateHasFocus", immediateHasFocus)
            .put("immediateHasWindowFocus", immediateHasWindowFocus)
            .put("requestFocusFromTouchCalled", requestTouchFallback && web.isAttachedToWindow)
            .put("requestFocusFromTouchReturned", requestFocusFromTouchReturned ?: JSONObject.NULL)
            .put("finalHasFocus", finalHasFocus)
            .put("finalHasWindowFocus", finalHasWindowFocus)
            .put("rootFocusOwnerClass", root.findFocus()?.javaClass?.name.orEmpty())
            .put("decorFocusOwnerClass", window.decorView.findFocus()?.javaClass?.name.orEmpty())
            .put("webViewAttached", web.isAttachedToWindow)
            .put("webViewShown", web.isShown)
            .put("webViewFocusable", web.isFocusable)
            .put("webViewFocusableInTouchMode", web.isFocusableInTouchMode)
            .put("activeTabMatches", state.activeTabMatches)
            .put("dockPageVisible", state.dockPageVisible)
            .put("modalCount", state.modalCount)
            .put("modalKinds", JSONArray().apply {
                acceptanceModalDialogs.entries.filter { it.key.isShowing }.forEach { put(it.value) }
            })
            .put("imeVisible", state.imeVisible)
            .put("geometryReady", geometryReady)
            .put("activityWindowFocus", activityWindowFocus)
        android.util.Log.i(
            "NQV-NavigationState",
            "NORMAL_SNAPSHOT_FOCUS_RECOVERY|stage=request-result|reason=" + reason +
                "|attempt=" + attempt + "|" + detail
        )
        recordNormalNavigationSnapshotFocusEvidence(
            if (fullyFocused) "focus-restored" else "focus-request-result",
            reason,
            detail,
            tab,
            web,
            extra
        )
    }

    private fun scheduleNavigationAcceptanceFreshnessHeartbeat(
        resumeGeneration: Long = activityResumeGeneration
    ) {
        if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) == 0 ||
            !::root.isInitialized || isFinishing || isDestroyed || activityInBackground ||
            navigationAcceptanceActivity?.get() !== this || !navigationAcceptanceActivityResumed
        ) return

        navigationAcceptanceFreshnessHeartbeatRunnable?.let(uiHandler::removeCallbacks)
        val heartbeat = object : Runnable {
            override fun run() {
                if (this@MainActivity.navigationAcceptanceFreshnessHeartbeatRunnable !== this) return
                this@MainActivity.navigationAcceptanceFreshnessHeartbeatRunnable = null
                if (resumeGeneration != activityResumeGeneration || activityInBackground ||
                    isFinishing || isDestroyed ||
                    navigationAcceptanceActivity?.get() !== this@MainActivity ||
                    !navigationAcceptanceActivityResumed
                ) return

                // Re-sample live Activity/View state on Main. This keeps an unchanged
                // idle home page inside the freshness window and rechecks the exact
                // process/Activity/tab/page/modal/focus-owner contract every 5 seconds.
                scheduleNavigationAcceptanceSnapshotCacheRefreshAfterFocus(
                    "foreground-freshness-heartbeat",
                    resumeGeneration,
                    advanceUiStateRevision = false,
                    publishPendingReadiness = false
                )
            }
        }
        navigationAcceptanceFreshnessHeartbeatRunnable = heartbeat
        uiHandler.postDelayed(heartbeat, NavigationSnapshotFreshnessContract.HEARTBEAT_INTERVAL_MS)
    }

    private fun scheduleNavigationAcceptanceSnapshotCacheRefreshAfterFocus(
        reason: String,
        resumeGeneration: Long = activityResumeGeneration,
        advanceUiStateRevision: Boolean = true,
        publishPendingReadiness: Boolean = true
    ) {
        if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) == 0 ||
            !::root.isInitialized || isFinishing || isDestroyed
        ) return

        val identityTab = activeTab
        val identityWeb = identityTab?.webView
        val identityModals = acceptanceModalDialogs.entries.filter { it.key.isShowing }
        val identityModal = identityModals.lastOrNull()
        val identityWindowFocus = window.decorView.hasWindowFocus()
        val identityAddressFocus = ::addressInput.isInitialized && addressInput.hasFocus()
        val identityIme = isAddressEditorImeVisible()
        val identitySuggestion = omniboxSuggestionsPopup?.takeIf { it.isShowing && it.isFocusable }
            ?: homeSuggestionsPopup?.takeIf { it.isShowing && it.isFocusable }
        val identityDock = dockPageIsVisible()
        val identityDockFocusedDescendant = if (identityDock) dockPageFocusedDescendant() else null
        val identityDockFocusedDescendantHasFocus = identityDockFocusedDescendant?.isFocused == true
        val identityOwnerKind = AcceptanceSnapshotFocusOwnerContract.resolveOwnerKind(
            modalVisible = identityModal != null,
            suggestionPopupVisible = identitySuggestion != null,
            addressInputHasFocus = identityAddressFocus,
            imeVisible = identityIme,
            dockPageVisible = identityDock,
            dockPageFocusedDescendantHasFocus = identityDockFocusedDescendantHasFocus
        )
        fun identityOf(value: Any?): Long =
            value?.let { (System.identityHashCode(it).toLong() and 0xffffffffL).coerceAtLeast(1L) } ?: 0L
        val identityFocused = identitySuggestion?.contentView?.findFocus()
            ?: window.decorView.findFocus()
            ?: root.findFocus()
        val identityOwnerId = when (identityOwnerKind) {
            "modal" -> identityOf(identityModal?.key)
            "suggestion" -> identityOf(identitySuggestion)
            "ime" -> identityOf(addressInput)
            "dock-page-content" -> identityOf(identityDockFocusedDescendant)
            "address" -> if (::addressInput.isInitialized) identityOf(addressInput) else 0L
            else -> identityOf(identityWeb)
        }
        val requestedRefreshIdentity = NavigationSnapshotRefreshCoalescingContract.Identity(
            processInstanceId = NQVBApplication.processInstanceId,
            processId = android.os.Process.myPid(),
            activityInstanceId = System.identityHashCode(this),
            resumeGeneration = resumeGeneration,
            tabId = identityTab?.id.orEmpty(),
            webViewInstanceId = identityWeb?.let { System.identityHashCode(it) } ?: 0,
            pageUrl = identityWeb?.url?.takeIf { it.isNotBlank() } ?: identityTab?.url.orEmpty(),
            pageTitle = identityTab?.title.orEmpty(),
            webViewProgress = identityWeb?.progress ?: -1,
            uiStateRevision = navigationAcceptanceUiStateRevision,
            focusOwnerKind = identityOwnerKind,
            focusOwnerInstanceId = identityOwnerId,
            focusOwnerHasFocus = when (identityOwnerKind) {
                "modal" -> identityModal?.key?.window?.decorView?.hasWindowFocus() == true
                "suggestion" -> identitySuggestion?.contentView?.hasWindowFocus() == true
                "ime" -> identityAddressFocus && identityIme
                "dock-page-content" -> identityDockFocusedDescendantHasFocus
                "address" -> identityAddressFocus
                else -> identityWeb?.hasFocus() == true
            },
            focusOwnerHasWindowFocus = when (identityOwnerKind) {
                "modal" -> identityModal?.key?.window?.decorView?.hasWindowFocus() == true
                "suggestion" -> identitySuggestion?.contentView?.hasWindowFocus() == true
                "ime" -> ::addressInput.isInitialized && addressInput.hasWindowFocus() && identityWindowFocus
                "dock-page-content" -> identityDockFocusedDescendant?.hasWindowFocus() == true
                "address" -> ::addressInput.isInitialized && addressInput.hasWindowFocus()
                else -> identityWeb?.hasWindowFocus() == true
            },
            activityWindowHasFocus = identityWindowFocus,
            modalKinds = identityModals.map { it.value },
            modalInstanceIds = identityModals.map { identityOf(it.key) },
            addressInputHasFocus = identityAddressFocus,
            imeVisible = identityIme,
            suggestionPopupVisible = identitySuggestion != null,
            dockPageVisible = identityDock,
            rootWidth = root.width,
            rootHeight = root.height,
            webViewWidth = identityWeb?.width ?: 0,
            webViewHeight = identityWeb?.height ?: 0,
            toolbarVisible = ::toolbarRoot.isInitialized && toolbarRoot.visibility == View.VISIBLE &&
                toolbarRoot.isShown && toolbarRoot.alpha >= 0.78f
        )
        if (NavigationSnapshotRefreshCoalescingContract.shouldCoalesce(
                navigationAcceptanceFocusRefreshIdentity,
                requestedRefreshIdentity,
                navigationAcceptanceFocusRefreshRunnable != null
            )
        ) {
            android.util.Log.i(
                "NQV-NavigationState",
                "SNAPSHOT_CACHE_REFRESH_COALESCED|activity=" + System.identityHashCode(this) +
                    "|tabId=" + identityTab?.id.orEmpty() +
                    "|webView=" + (identityWeb?.let { System.identityHashCode(it) } ?: 0) +
                    "|focusOwner=" + identityOwnerKind
            )
            return
        }

        if (advanceUiStateRevision) {
            advanceNavigationAcceptanceUiStateRevision("focus-refresh:$reason")
            navigationAcceptanceFreshnessHeartbeatRunnable?.let(uiHandler::removeCallbacks)
            navigationAcceptanceFreshnessHeartbeatRunnable = null
        }
        if (publishPendingReadiness) {
            persistNavigationSnapshotReadiness(this, null, "focus-refresh-pending:$reason", false)
        }
        navigationAcceptanceFocusRefreshRunnable?.let(uiHandler::removeCallbacks)
        navigationAcceptanceFocusRefreshRunnable = null
        navigationAcceptanceFocusRefreshIdentity = null
        val refreshStartedAt = android.os.SystemClock.elapsedRealtime()
        val refresh = object : Runnable {
            private var attempts = 0

            override fun run() {
                if (resumeGeneration != activityResumeGeneration || activityInBackground ||
                    isFinishing || isDestroyed ||
                    navigationAcceptanceActivity?.get() !== this@MainActivity ||
                    !navigationAcceptanceActivityResumed
                ) {
                    if (this@MainActivity.navigationAcceptanceFocusRefreshRunnable === this) {
                        this@MainActivity.navigationAcceptanceFocusRefreshRunnable = null
                        this@MainActivity.navigationAcceptanceFocusRefreshIdentity = null
                    }
                    return
                }

                val tab = activeTab
                val web = tab?.webView
                val decorView = window.decorView
                val activityWindowFocus = decorView.hasWindowFocus()
                val modalEntry = acceptanceModalDialogs.entries.lastOrNull { it.key.isShowing }
                val modalWindowFocus = modalEntry?.key?.window?.decorView?.hasWindowFocus() == true
                val addressFocused = ::addressInput.isInitialized && addressInput.hasFocus()
                val imeVisible = isAddressEditorImeVisible()
                val suggestionPopup = omniboxSuggestionsPopup?.takeIf { it.isShowing && it.isFocusable }
                    ?: homeSuggestionsPopup?.takeIf { it.isShowing && it.isFocusable }
                val suggestionsVisible = suggestionPopup != null
                val dockPageVisible = dockPageIsVisible()
                var webViewFocus = web?.hasFocus() == true
                var webViewWindowFocus = web?.hasWindowFocus() == true
                val geometryReady = root.width > 0 && root.height > 0
                val userOwnedOverlay = modalEntry != null || suggestionsVisible ||
                    addressFocused || imeVisible || dockPageVisible
                if (!privateMode && geometryReady && !userOwnedOverlay &&
                    (attempts == 0 || attempts % 12 == 0)
                ) {
                    attemptNormalNavigationSnapshotFocusRecovery(
                        reason, attempts, tab, web, activityWindowFocus, geometryReady
                    )
                    webViewFocus = web?.hasFocus() == true
                    webViewWindowFocus = web?.hasWindowFocus() == true
                }
                val popupContent = suggestionPopup?.contentView
                val focusedView = popupContent?.findFocus() ?: decorView.findFocus() ?: root.findFocus()
                val dockPageFocusedDescendant = if (dockPageVisible) dockPageFocusedDescendant() else null
                val dockPageFocusedDescendantHasFocus = dockPageFocusedDescendant?.isFocused == true
                val popupWindowFocus = popupContent?.hasWindowFocus() == true
                val focusOwnerKind = AcceptanceSnapshotFocusOwnerContract.resolveOwnerKind(
                    modalVisible = modalEntry != null,
                    suggestionPopupVisible = suggestionsVisible,
                    addressInputHasFocus = addressFocused,
                    imeVisible = imeVisible,
                    dockPageVisible = dockPageVisible,
                    dockPageFocusedDescendantHasFocus = dockPageFocusedDescendantHasFocus
                )
                val focusOwnerInstanceId = when (focusOwnerKind) {
                    "modal" -> (System.identityHashCode(modalEntry!!.key).toLong() and 0xffffffffL).coerceAtLeast(1L)
                    "ime" -> (System.identityHashCode(addressInput).toLong() and 0xffffffffL).coerceAtLeast(1L)
                    "dock-page-content" -> dockPageFocusedDescendant?.let {
                (System.identityHashCode(it).toLong() and 0xffffffffL).coerceAtLeast(1L)
            } ?: 0L
                    "suggestion" -> (System.identityHashCode(suggestionPopup!!).toLong() and 0xffffffffL).coerceAtLeast(1L)
                    "address" -> (System.identityHashCode(addressInput).toLong() and 0xffffffffL).coerceAtLeast(1L)
                    else -> (System.identityHashCode(web!!).toLong() and 0xffffffffL).coerceAtLeast(1L)
                }
                val focusOwnerHasFocus = when (focusOwnerKind) {
                    "modal" -> modalWindowFocus
                    "ime" -> addressFocused && imeVisible
                    "dock-page-content" -> dockPageFocusedDescendantHasFocus
                    // PopupWindow's own focused window proves it owns interaction even
                    // when Android has not assigned descendant focus to a suggestion row.
                    "suggestion" -> popupWindowFocus
                    "address" -> addressFocused
                    else -> webViewFocus
                }
                val focusOwnerHasWindowFocus = when (focusOwnerKind) {
                    "modal" -> modalWindowFocus
                    "ime" -> addressInput.hasWindowFocus() && activityWindowFocus
                    "dock-page-content" -> dockPageFocusedDescendant?.hasWindowFocus() == true
                    "suggestion" -> popupWindowFocus
                    "address" -> addressInput.hasWindowFocus()
                    else -> webViewWindowFocus
                }
                val effectiveWindowFocus = when (focusOwnerKind) {
                    "modal" -> modalWindowFocus
                    "suggestion" -> focusOwnerHasWindowFocus
                    else -> activityWindowFocus && focusOwnerHasWindowFocus
                }
                val showingModalEntries = acceptanceModalDialogs.entries.filter { it.key.isShowing }
                val currentModalKinds = showingModalEntries.map { it.value }
                val currentModalIds = showingModalEntries
                    .map { (System.identityHashCode(it.key).toLong() and 0xffffffffL).coerceAtLeast(1L) }
                val currentFocusFailures = if (tab != null && web != null) {
                    AcceptanceSnapshotFocusOwnerContract.validate(
                        effectiveWindowHasFocus = effectiveWindowFocus,
                        activityWindowHasFocus = activityWindowFocus,
                        modalWindowHasFocus = modalWindowFocus,
                        ownerKind = focusOwnerKind,
                        ownerInstanceId = focusOwnerInstanceId,
                        ownerHasFocus = focusOwnerHasFocus,
                        ownerHasWindowFocus = focusOwnerHasWindowFocus,
                        ownerModalKind = modalEntry?.value.orEmpty(),
                        modalKinds = currentModalKinds,
                        modalInstanceIds = currentModalIds,
                        webViewHasFocus = webViewFocus,
                        webViewHasWindowFocus = webViewWindowFocus,
                        addressInputHasFocus = addressFocused,
                        imeVisible = imeVisible,
                        suggestionPopupVisible = suggestionsVisible,
                        dockPageVisible = dockPageVisible,
                        dockPageHostInstanceId = if (::dockPageHost.isInitialized) {
                            (System.identityHashCode(dockPageHost).toLong() and 0xffffffffL).coerceAtLeast(1L)
                        } else 0L,
                        dockPageFocusedDescendantInstanceId = dockPageFocusedDescendant?.let {
                            (System.identityHashCode(it).toLong() and 0xffffffffL).coerceAtLeast(1L)
                        } ?: 0L,
                        dockPageFocusedDescendantHasFocus = dockPageFocusedDescendantHasFocus
                    )
                } else listOf("active-tab-missing")
                val focusReady = tab != null && web != null && currentFocusFailures.isEmpty()
                if (modalEntry != null && (attempts == 0 || attempts % 12 == 0)) {
                    android.util.Log.i(
                        "NQV-NavigationState",
                        "SNAPSHOT_MODAL_FOCUS_STATE|reason=" + reason +
                            "|attempt=" + attempts +
                            "|kind=" + modalEntry.value +
                            "|instance=" + System.identityHashCode(modalEntry.key) +
                            "|showing=" + modalEntry.key.isShowing +
                            "|modalWindowFocus=" + modalWindowFocus +
                            "|ownerFocus=" + focusOwnerHasFocus +
                            "|ownerWindowFocus=" + focusOwnerHasWindowFocus +
                            "|effectiveWindowFocus=" + effectiveWindowFocus +
                            "|activityWindowFocus=" + activityWindowFocus +
                            "|tabId=" + tab?.id.orEmpty() +
                            "|focusFailures=" + currentFocusFailures.joinToString(",")
                    )
                }

                if (geometryReady && focusReady) {
                    val captured = runCatching {
                        emitNavigationAcceptanceSnapshot(
                            NAVIGATION_SNAPSHOT_CACHE_REQUEST_ID, cacheOnly = true
                        )
                    }.getOrElse { failure ->
                        android.util.Log.e(
                            "NQV-NavigationState",
                            "SNAPSHOT_CACHE_FOCUS_CAPTURE_FAILED|reason=" + reason,
                            failure
                        )
                        false
                    }

                    val cachedText = synchronized(navigationAcceptanceSnapshotCacheLock) {
                        navigationAcceptanceSnapshotCache
                    }
                    val cached = runCatching {
                        cachedText?.let { org.json.JSONObject(it) }
                    }.getOrNull()
                    val capturedAt = cached?.optLong("snapshotCapturedAtElapsedRealtimeMs", 0L) ?: 0L
                    val cacheAgeMs = android.os.SystemClock.elapsedRealtime() - capturedAt
                    val revision = navigationAcceptanceSnapshotCacheRevision
                    val payloadRevision = cached?.optLong("snapshotCacheRevision", -1L) ?: -1L
                    val processName = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                        android.app.Application.getProcessName()
                    } else packageName
                    val expectedUrl = web?.url?.takeIf { it.isNotBlank() } ?: tab?.url.orEmpty()
                    val expectedTitle = tab?.title.orEmpty()
                    val expectedPageKind = when {
                        tab != null && (
                            isInternalStart(expectedUrl) ||
                                (isInternalStart(tab.url) && !tab.startPageHtml.isNullOrBlank())
                        ) -> "home"
                        expectedUrl.startsWith("https://", ignoreCase = true) ||
                            expectedUrl.startsWith("http://", ignoreCase = true) -> "website"
                        else -> "other"
                    }
                    val cacheReady = captured && cached != null &&
                        capturedAt > 0L && cacheAgeMs in 0L..NAVIGATION_SNAPSHOT_CACHE_MAX_AGE_MS &&
                        payloadRevision == revision &&
                        cached.optBoolean("ready", false) &&
                        cached.optInt("activityInstanceId", 0) == System.identityHashCode(this@MainActivity) &&
                        cached.optInt("processId", 0) == android.os.Process.myPid() &&
                        cached.optString("processName") == processName &&
                        cached.optString("processInstanceId") == NQVBApplication.processInstanceId &&
                        cached.optBoolean("activityResumed", false) &&
                        cached.optBoolean("activityForeground", false) &&
                        cached.optBoolean("windowHasFocus", false) &&
                        cached.optLong("uiStateRevision", -1L) == navigationAcceptanceUiStateRevision &&
                        acceptanceSnapshotFocusOwnerFailures(cached).isEmpty() &&
                        cached.optString("tabId") == tab?.id &&
                        cached.optString("pageKind") == expectedPageKind &&
                        cached.optString("webViewUrl") == expectedUrl &&
                        expectedTitle.isNotBlank() &&
                        cached.optString("webViewTitle") == expectedTitle
                    val readinessPublished = persistNavigationSnapshotReadiness(
                        this@MainActivity,
                        cached,
                        "focused-cache:$reason",
                        cacheReady
                    )

                    fun clean(value: String): String =
                        value.replace('|', '/').replace('\n', ' ').replace('\r', ' ').take(180)

                    val detail =
                        "reason=" + reason +
                        "|focusOwner=" + focusOwnerKind +
                        "|focusOwnerInstanceId=" + focusOwnerInstanceId +
                        "|uiStateRevision=" + navigationAcceptanceUiStateRevision +
                        "|attempts=" + attempts +
                        "|elapsedMs=" + (android.os.SystemClock.elapsedRealtime() - refreshStartedAt).coerceAtLeast(0L) +
                        "|cacheAgeMs=" + cacheAgeMs +
                        "|revision=" + revision +
                        "|payloadRevision=" + payloadRevision +
                        "|windowFocus=" + effectiveWindowFocus +
                        "|focusOwner=" + focusOwnerKind +
                        "|focusOwnerWindow=" + focusOwnerHasWindowFocus +
                        "|uiStateRevision=" + navigationAcceptanceUiStateRevision +
                        "|webViewFocus=" + webViewFocus +
                        "|webViewWindowFocus=" + webViewWindowFocus +
                        "|urlMatches=" + (cached?.optString("webViewUrl") == expectedUrl) +
                        "|titleMatches=" + (cached?.optString("webViewTitle") == expectedTitle) +
                        "|url=" + clean(expectedUrl) +
                        "|title=" + clean(expectedTitle) +
                        "|instance=" + System.identityHashCode(this@MainActivity) +
                        "|pid=" + android.os.Process.myPid()

                    if (reason.startsWith("activity-resumed")) {
                        android.util.Log.i(
                            "NQV-NavigationState",
                            "SNAPSHOT_CACHE_RESUME_ENTRY|captured=" + cacheReady + "|" + detail
                        )
                    }
                    if (reason == "window-focus") {
                        android.util.Log.i(
                            "NQV-NavigationState",
                            "SNAPSHOT_CACHE_WINDOW_FOCUS|captured=" + cacheReady + "|" + detail
                        )
                    }
                    android.util.Log.i(
                        "NQV-NavigationState",
                        "SNAPSHOT_CACHE_REFRESH|reason=" + reason +
                            "|captured=" + cacheReady + "|" + detail
                    )
                    if (cacheReady && readinessPublished) {
                        if (this@MainActivity.navigationAcceptanceFocusRefreshRunnable === this) {
                            this@MainActivity.navigationAcceptanceFocusRefreshRunnable = null
                            this@MainActivity.navigationAcceptanceFocusRefreshIdentity = null
                        }
                        scheduleNavigationAcceptanceFreshnessHeartbeat(resumeGeneration)
                        return
                    }
                }

                attempts += 1
                if (attempts < 60) {
                    uiHandler.postDelayed(this, 50L)
                } else {
                    android.util.Log.w(
                        "NQV-NavigationState",
                        "SNAPSHOT_CACHE_FOCUS_WAIT_EXHAUSTED|reason=" + reason +
                            "|attempts=" + attempts +
                            "|elapsedMs=" + (android.os.SystemClock.elapsedRealtime() - refreshStartedAt).coerceAtLeast(0L) +
                            "|geometryReady=" + geometryReady +
                            "|windowFocus=" + activityWindowFocus +
                            "|webViewFocus=" + webViewFocus +
                            "|webViewWindowFocus=" + webViewWindowFocus +
                            "|focusOwnerKind=" + focusOwnerKind +
                            "|focusOwnerInstanceId=" + focusOwnerInstanceId +
                            "|focusOwnerHasFocus=" + focusOwnerHasFocus +
                            "|focusOwnerHasWindowFocus=" + focusOwnerHasWindowFocus +
                            "|modalCount=" + currentModalKinds.size +
                            "|modalKinds=" + currentModalKinds.joinToString(",") +
                            "|modalWindowFocus=" + modalWindowFocus +
                            "|focusFailures=" + currentFocusFailures.joinToString(",") +
                            "|revision=" + navigationAcceptanceSnapshotCacheRevision +
                            "|instance=" + System.identityHashCode(this@MainActivity)
                    )
                    if (this@MainActivity.navigationAcceptanceFocusRefreshRunnable === this) {
                        this@MainActivity.navigationAcceptanceFocusRefreshRunnable = null
                        this@MainActivity.navigationAcceptanceFocusRefreshIdentity = null
                    }
                    scheduleNavigationAcceptanceFreshnessHeartbeat(resumeGeneration)
                }
            }
        }
        navigationAcceptanceFocusRefreshIdentity = requestedRefreshIdentity.copy(
            uiStateRevision = navigationAcceptanceUiStateRevision
        )
        navigationAcceptanceFocusRefreshRunnable = refresh
        // Attempt immediately, before the rest of the resumed Activity work.
        refresh.run()
    }

    /**
     * PrivateActivity is reused with FLAG_ACTIVITY_REORDER_TO_FRONT. WebView.onResume()
     * resumes Chromium but does not guarantee Android restores descendant focus.
     * Re-establish focus only for this exact foreground private owner, then delegate
     * immutable cache publication to the unchanged focused-cache validator.
     */
    private fun isAddressEditorImeVisible(): Boolean {
        // WindowInsets may retain the IME-visible bit after the editor loses focus.
        // Only classify the IME as this browser's address-editor owner while the
        // actual EditText still owns focus.
        if (!::root.isInitialized || !::addressInput.isInitialized || !addressInput.hasFocus()) return false
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            root.rootWindowInsets?.let { return it.isVisible(WindowInsets.Type.ime()) }
        }
        val visibleFrame = android.graphics.Rect()
        root.getWindowVisibleDisplayFrame(visibleFrame)
        return root.rootView.height - visibleFrame.bottom > dp(160)
    }

    private fun isFocusWithin(container: View?, focused: View?): Boolean {
        if (container == null) return false
        var current = focused
        while (current != null) {
            if (current === container) return true
            current = current.parent as? View
        }
        return container.hasFocus()
    }

    /**
     * Capture the private Activity's real focus owner and lifecycle before changing focus.
     * The file is appended by the evidence IO executor so diagnostics never fsync on Main.
     */
    private fun recordPrivateSnapshotFocusEvidence(
        stage: String,
        reason: String,
        detail: String = "",
        tab: BrowserTab? = activeTab,
        web: WebView? = tab?.webView,
        extra: JSONObject = JSONObject()
    ) {
        if (!privateMode ||
            (applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) == 0
        ) return
        val now = android.os.SystemClock.elapsedRealtime()
        val processName = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            android.app.Application.getProcessName()
        } else packageName
        val focusedView = if (::root.isInitialized) root.findFocus() else null
        val decorFocusedView = window.decorView.findFocus()
        val cacheText = synchronized(navigationAcceptanceSnapshotCacheLock) {
            navigationAcceptanceSnapshotCache
        }
        val cache = runCatching { cacheText?.let { JSONObject(it) } }.getOrNull()
        val currentModalKinds = JSONArray().apply {
            acceptanceModalDialogs.entries
                .filter { it.key.isShowing }
                .forEach { put(it.value) }
        }
        val parent = web?.parent
        val payload = JSONObject()
            .put("sequence", ++privateNavigationSnapshotFocusRecoverySequence)
            .put("stage", stage)
            .put("reason", reason.take(180))
            .put("detail", detail.take(600))
            .put("elapsedRealtimeMs", now)
            .put("processName", processName)
            .put("pid", android.os.Process.myPid())
            .put("processInstanceId", NQVBApplication.processInstanceId)
            .put("activity", javaClass.simpleName)
            .put("activityInstanceId", System.identityHashCode(this))
            .put("resumeGeneration", activityResumeGeneration)
            .put("navigationOwnerIsThis", navigationAcceptanceActivity?.get() === this)
            .put("activityResumed", navigationAcceptanceActivityResumed)
            .put("activityForeground", !activityInBackground && !isFinishing && !isDestroyed)
            .put("navigationWindowHasFocus", navigationAcceptanceWindowHasFocus)
            .put("decorWindowHasFocus", window.decorView.hasWindowFocus())
            .put("rootInitialized", ::root.isInitialized)
            .put("rootAttached", ::root.isInitialized && root.isAttachedToWindow)
            .put("rootWidth", if (::root.isInitialized) root.width else 0)
            .put("rootHeight", if (::root.isInitialized) root.height else 0)
            .put("rootHasFocus", ::root.isInitialized && root.hasFocus())
            .put("rootFocusable", ::root.isInitialized && root.isFocusable)
            .put("rootFocusableInTouchMode", ::root.isInitialized && root.isFocusableInTouchMode)
            .put("rootFocusOwnerClass", focusedView?.javaClass?.name.orEmpty())
            .put("rootFocusOwnerDescription", focusedView?.contentDescription?.toString().orEmpty())
            .put("decorFocusOwnerClass", decorFocusedView?.javaClass?.name.orEmpty())
            .put("webContainerAttached", ::webContainer.isInitialized && webContainer.isAttachedToWindow)
            .put("webContainerWidth", if (::webContainer.isInitialized) webContainer.width else 0)
            .put("webContainerHeight", if (::webContainer.isInitialized) webContainer.height else 0)
            .put("activeTabId", tab?.id.orEmpty())
            .put("activeTabMatches", tab != null && activeTab === tab && tab in tabs)
            .put("tabCount", tabs.size)
            .put("webViewClass", web?.javaClass?.name.orEmpty())
            .put("webViewIdentity", web?.let { System.identityHashCode(it) } ?: 0)
            .put("webViewParentClass", parent?.javaClass?.name.orEmpty())
            .put("webViewParentIsWebContainer", parent === webContainer)
            .put("webViewAttached", web?.isAttachedToWindow == true)
            .put("webViewVisibility", web?.visibility ?: View.GONE)
            .put("webViewShown", web?.isShown == true)
            .put("webViewWidth", web?.width ?: 0)
            .put("webViewHeight", web?.height ?: 0)
            .put("webViewFocusable", web?.isFocusable == true)
            .put("webViewFocusableInTouchMode", web?.isFocusableInTouchMode == true)
            .put("webViewInTouchMode", web?.isInTouchMode == true)
            .put("webViewHasFocus", web?.hasFocus() == true)
            .put("webViewHasWindowFocus", web?.hasWindowFocus() == true)
            .put("addressInputHasFocus", ::addressInput.isInitialized && addressInput.hasFocus())
            .put("addressInputShown", ::addressInput.isInitialized && addressInput.isShown)
            .put("imeVisible", isAddressEditorImeVisible())
            .put("modalCount", currentModalKinds.length())
            .put("modalKinds", currentModalKinds)
            .put("homeSuggestionsPopupShowing", homeSuggestionsPopup?.isShowing == true)
            .put("omniboxSuggestionsPopupShowing", omniboxSuggestionsPopup?.isShowing == true)
            .put("dockPageVisible", ::dockPageHost.isInitialized && dockPageHost.visibility == View.VISIBLE)
            .put("fullscreenCustomViewShowing", fullscreenCustomView != null)
            .put("cacheRevision", navigationAcceptanceSnapshotCacheRevision)
            .put("cacheCapturedAtElapsedRealtimeMs", cache?.optLong("snapshotCapturedAtElapsedRealtimeMs", 0L) ?: 0L)
            .put("cachePayloadRevision", cache?.optLong("snapshotCacheRevision", -1L) ?: -1L)
            .put("cacheTabId", cache?.optString("tabId").orEmpty())
            .put("cachePageKind", cache?.optString("pageKind").orEmpty())
            .put("cacheWebViewUrl", cache?.optString("webViewUrl").orEmpty())
            .put("cacheWebViewTitle", cache?.optString("webViewTitle").orEmpty())
        extra.keys().forEach { key ->
            runCatching { payload.put(key, extra.get(key)) }
        }
        android.util.Log.i("NQV-NavigationState", "PRIVATE_FOCUS_EVIDENCE|" + payload)
        val evidenceFile = java.io.File(cacheDir, "nqv-acceptance-private-focus-recovery.jsonl")
        val evidenceLine = payload.toString()
        runCatching {
            navigationAcceptanceDiagnosticsExecutor.execute {
                runCatching {
                    val priorLines = if (evidenceFile.isFile) {
                        evidenceFile.readLines(Charsets.UTF_8).takeLast(79)
                    } else emptyList()
                    val atomic = android.util.AtomicFile(evidenceFile)
                    val output = atomic.startWrite()
                    try {
                        val joined = (priorLines + evidenceLine).joinToString("\n", postfix = "\n")
                        output.write(joined.toByteArray(Charsets.UTF_8))
                        atomic.finishWrite(output)
                    } catch (error: Throwable) {
                        atomic.failWrite(output)
                        throw error
                    }
                }.onFailure { error ->
                    android.util.Log.e("NQV-NavigationState", "PRIVATE_FOCUS_EVIDENCE_WRITE_FAILED", error)
                }
            }
        }.onFailure { error ->
            android.util.Log.e("NQV-NavigationState", "PRIVATE_FOCUS_EVIDENCE_ENQUEUE_FAILED", error)
        }
    }

    private fun schedulePrivateNavigationSnapshotFocusRecovery(
        reason: String,
        resumeGeneration: Long = activityResumeGeneration
    ) {
        if (!privateMode ||
            (applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) == 0 ||
            !::root.isInitialized || isFinishing || isDestroyed
        ) return

        privateNavigationSnapshotFocusRecoveryRunnable?.let(uiHandler::removeCallbacks)
        val recovery = object : Runnable {
            private var attempts = 0

            private fun finishRecovery(stage: String, detail: String) {
                recordPrivateSnapshotFocusEvidence(stage, reason, detail)
                if (this@MainActivity.privateNavigationSnapshotFocusRecoveryRunnable === this) {
                    this@MainActivity.privateNavigationSnapshotFocusRecoveryRunnable = null
                }
            }

            private fun retryOrFinish(stage: String, detail: String, retryable: Boolean) {
                recordPrivateSnapshotFocusEvidence(
                    stage, reason, detail,
                    extra = JSONObject().put("attempt", attempts).put("retryable", retryable)
                )
                attempts += 1
                if (retryable && attempts < 20) {
                    uiHandler.postDelayed(this, 50L)
                } else {
                    android.util.Log.w(
                        "NQV-NavigationState",
                        "PRIVATE_SNAPSHOT_FOCUS_RECOVERY_STOP|reason=" + reason +
                            "|stage=" + stage + "|detail=" + detail.take(600) +
                            "|attempts=" + attempts +
                            "|pid=" + android.os.Process.myPid() +
                            "|activityInstance=" + System.identityHashCode(this@MainActivity)
                    )
                    finishRecovery("recovery-stopped", stage + ":" + detail)
                }
            }

            override fun run() {
                recordPrivateSnapshotFocusEvidence(
                    "run-entered", reason,
                    "attempt=" + attempts + "|scheduledResumeGeneration=" + resumeGeneration
                )
                if (resumeGeneration != activityResumeGeneration) {
                    finishRecovery(
                        "recovery-aborted-stale-generation",
                        "scheduled=" + resumeGeneration + ";current=" + activityResumeGeneration
                    )
                    return
                }
                if (activityInBackground || isFinishing || isDestroyed) {
                    finishRecovery(
                        "recovery-aborted-not-foreground",
                        "background=" + activityInBackground + ";finishing=" + isFinishing +
                            ";destroyed=" + isDestroyed
                    )
                    return
                }
                if (navigationAcceptanceActivity?.get() !== this@MainActivity) {
                    finishRecovery("recovery-aborted-owner-changed", "navigation-owner-is-not-this-Activity")
                    return
                }
                if (!navigationAcceptanceActivityResumed) {
                    retryOrFinish(
                        "waiting-for-activity-resumed",
                        "navigationAcceptanceActivityResumed=false",
                        true
                    )
                    return
                }

                val tab = activeTab
                val web = tab?.webView
                val processName = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                    android.app.Application.getProcessName()
                } else packageName
                val processId = android.os.Process.myPid()
                val activityInstanceId = System.identityHashCode(this@MainActivity)
                val owner = PrivateNavigationSnapshotFocusRecoveryContract.Owner(
                    isPrivateActivity = this@MainActivity is PrivateActivity,
                    isCurrentActivity = navigationAcceptanceActivity?.get() === this@MainActivity,
                    processName = processName,
                    expectedProcessName = packageName + ":private",
                    processInstanceId = NQVBApplication.processInstanceId,
                    expectedProcessInstanceId = NQVBApplication.processInstanceId,
                    pid = processId,
                    expectedPid = processId,
                    activityName = this@MainActivity.javaClass.simpleName,
                    expectedActivityName = "PrivateActivity",
                    activityInstanceId = activityInstanceId,
                    expectedActivityInstanceId = activityInstanceId
                )
                val imeVisible = isAddressEditorImeVisible()
                val modalCount = acceptanceModalDialogs.keys.count { it.isShowing }
                val state = PrivateNavigationSnapshotFocusRecoveryContract.ViewState(
                    activityResumed = navigationAcceptanceActivityResumed,
                    activityForeground = !activityInBackground && !isFinishing && !isDestroyed,
                    windowHasFocus = navigationAcceptanceWindowHasFocus && window.decorView.hasWindowFocus(),
                    rootAttached = root.isAttachedToWindow,
                    rootLaidOut = root.width > 0 && root.height > 0,
                    webViewAttached = web?.isAttachedToWindow == true,
                    webViewVisible = web != null && web.visibility == View.VISIBLE &&
                        web.isShown && web.width > 0 && web.height > 0,
                    activeTabMatches = tab != null && tab in tabs && activeTab === tab &&
                        web?.parent === webContainer,
                    webViewHasFocus = web?.hasFocus() == true,
                    webViewHasWindowFocus = web?.hasWindowFocus() == true,
                    addressInputHasFocus = ::addressInput.isInitialized && addressInput.hasFocus(),
                    imeVisible = imeVisible,
                    modalCount = modalCount,
                    suggestionPopupVisible =
                        homeSuggestionsPopup?.let { it.isShowing && it.isFocusable } == true ||
                        omniboxSuggestionsPopup?.let { it.isShowing && it.isFocusable } == true
                )
                recordPrivateSnapshotFocusEvidence(
                    "state-observed", reason, "attempt=" + attempts, tab, web,
                    JSONObject()
                        .put("ownerExact", PrivateNavigationSnapshotFocusRecoveryContract.isExactPrivateOwner(owner))
                        .put("rootReady", state.rootAttached && state.rootLaidOut)
                        .put("activeWebViewReady", state.webViewAttached && state.webViewVisible && state.activeTabMatches)
                        .put("windowFocusReady", state.windowHasFocus)
                        .put("modalBlocksFocus", state.modalCount > 0)
                        .put("addressImeBlocksFocus", state.addressInputHasFocus && state.imeVisible)
                )

                if (!PrivateNavigationSnapshotFocusRecoveryContract.isExactPrivateOwner(owner)) {
                    retryOrFinish(
                        "private-owner-identity-mismatch",
                        "process=" + processName + ";pid=" + processId + ";activity=" + this@MainActivity.javaClass.simpleName +
                            ";instance=" + activityInstanceId,
                        false
                    )
                    return
                }
                if (state.webViewHasFocus && state.webViewHasWindowFocus) {
                    recordPrivateSnapshotFocusEvidence(
                        "webview-already-fully-focused", reason, "schedule-focused-cache", tab, web
                    )
                    scheduleNavigationAcceptanceSnapshotCacheRefreshAfterFocus(
                        "private-focus-already-restored:" + reason, resumeGeneration
                    )
                    finishRecovery("focus-ready-cache-refresh-requested", "WebView was already fully focused")
                    return
                }
                if (modalCount > 0 || state.addressInputHasFocus || imeVisible || state.suggestionPopupVisible) {
                    retryOrFinish(
                        "preserve-user-focus",
                        "modalCount=" + modalCount + ";addressInputHasFocus=" +
                            state.addressInputHasFocus + ";imeVisible=" + imeVisible +
                            ";suggestionPopupVisible=" + state.suggestionPopupVisible,
                        false
                    )
                    return
                }
                if (!state.activityResumed || !state.activityForeground) {
                    retryOrFinish(
                        "activity-not-foreground",
                        "resumed=" + state.activityResumed + ";foreground=" + state.activityForeground,
                        false
                    )
                    return
                }
                if (!state.windowHasFocus || !state.rootAttached || !state.rootLaidOut ||
                    !state.webViewAttached || !state.webViewVisible || !state.activeTabMatches
                ) {
                    retryOrFinish(
                        "waiting-for-view-readiness",
                        "window=" + state.windowHasFocus +
                            ";rootAttached=" + state.rootAttached + ";rootLaidOut=" + state.rootLaidOut +
                            ";webAttached=" + state.webViewAttached + ";webVisible=" + state.webViewVisible +
                            ";activeTabMatches=" + state.activeTabMatches,
                        true
                    )
                    return
                }

                if (PrivateNavigationSnapshotFocusRecoveryContract.shouldRequestWebViewFocus(owner, state)) {
                    if (state.addressInputHasFocus && !imeVisible) addressInput.clearFocus()
                    val requestReturned = web?.requestFocus(View.FOCUS_DOWN) == true
                    val immediatelyHasFocus = web?.hasFocus() == true
                    val immediatelyHasWindowFocus = web?.hasWindowFocus() == true
                    val needsTouchFallback =
                        PrivateNavigationSnapshotFocusRecoveryContract.needsTouchFocusFallback(
                            immediatelyHasFocus, immediatelyHasWindowFocus
                        )
                    val touchReturned = if (needsTouchFallback && web != null && web.isAttachedToWindow) {
                        web.requestFocusFromTouch()
                    } else false
                    val finalHasFocus = web?.hasFocus() == true
                    val finalHasWindowFocus = web?.hasWindowFocus() == true
                    val fullyFocused = finalHasFocus && finalHasWindowFocus
                    val requestDetail =
                        "requestFocusReturned=" + requestReturned +
                            ";immediateHasFocus=" + immediatelyHasFocus +
                            ";immediateHasWindowFocus=" + immediatelyHasWindowFocus +
                            ";touchFallbackNeeded=" + needsTouchFallback +
                            ";requestFocusFromTouchReturned=" + touchReturned +
                            ";finalHasFocus=" + finalHasFocus +
                            ";finalHasWindowFocus=" + finalHasWindowFocus +
                            ";focusedView=" + (root.findFocus()?.javaClass?.name ?: "none") +
                            ";tabId=" + (tab?.id ?: "")
                    recordPrivateSnapshotFocusEvidence(
                        if (fullyFocused) "focus-restored" else "focus-request-result",
                        reason, requestDetail, tab, web,
                        JSONObject()
                            .put("requestFocusReturned", requestReturned)
                            .put("requestFocusFromTouchCalled", needsTouchFallback && web?.isAttachedToWindow == true)
                            .put("requestFocusFromTouchReturned", touchReturned)
                            .put("immediateHasFocus", immediatelyHasFocus)
                            .put("immediateHasWindowFocus", immediatelyHasWindowFocus)
                            .put("finalHasFocus", finalHasFocus)
                            .put("finalHasWindowFocus", finalHasWindowFocus)
                    )
                    android.util.Log.i(
                        "NQV-NavigationState",
                        "PRIVATE_SNAPSHOT_FOCUS_RECOVERY|reason=" + reason +
                            "|attempt=" + attempts + "|" + requestDetail +
                            "|windowFocused=" + state.windowHasFocus +
                            "|addressInputFocused=" + state.addressInputHasFocus +
                            "|imeVisible=" + imeVisible + "|modalCount=" + modalCount +
                            "|pid=" + processId + "|activityInstance=" + activityInstanceId
                    )
                    if (fullyFocused) {
                        scheduleNavigationAcceptanceSnapshotCacheRefreshAfterFocus(
                            "private-focus-restored:" + reason, resumeGeneration
                        )
                        finishRecovery("focus-ready-cache-refresh-requested", requestDetail)
                    } else {
                        retryOrFinish("webview-focus-not-stable", requestDetail, true)
                    }
                    return
                }

                retryOrFinish(
                    "focus-recovery-policy-rejected",
                    "webFocused=" + state.webViewHasFocus +
                        ";webWindowFocused=" + state.webViewHasWindowFocus,
                    false
                )
            }
        }
        privateNavigationSnapshotFocusRecoveryRunnable = recovery
        recordPrivateSnapshotFocusEvidence(
            "scheduled", reason,
            "resumeGeneration=" + resumeGeneration + ";rootAttached=" + root.isAttachedToWindow
        )
        // Use the Activity's main Handler, not View.postOnAnimation. A detached or
        // non-invalidated root must not strand a focus-recovery callback in Choreographer.
        uiHandler.post(recovery)
    }

    private fun updateHeader() {
        if (!::blockStatus.isInitialized) return
        val enabled = prefs.getBoolean("adblock_enabled", true)
        val count = activeTab?.blockedCount ?: 0
        blockStatus.text = count.toString()
        blockStatus.setTextColor(if (enabled) Color.rgb(7, 139, 76) else Color.rgb(115, 122, 117))
        blockStatus.contentDescription = if (enabled) {
            "Đã chặn $count quảng cáo. Chạm để xem nhật ký chặn."
        } else {
            "Chặn quảng cáo đang tắt. Chạm để xem nhật ký chặn."
        }
        tabsStatus.text = tabs.size.toString()
        tabsStatus.contentDescription = "Hiện có ${tabs.size} tab."
        tabsButton.contentDescription = "Mở trình quản lý tab. Hiện có ${tabs.size} tab."
        val onStartPage = activeTab?.let { isInternalStart(it.url) } == true
        addressInput.hint = if (onStartPage) "Tìm kiếm hoặc nhập" else "Tìm kiếm hoặc nhập địa chỉ web"
        val canBack = activeTab?.webView?.canGoBack() == true
        val canForward = activeTab?.webView?.canGoForward() == true
        backButton.isEnabled = canBack
        backButton.alpha = if (canBack) 1f else 0.38f
        forwardButton.isEnabled = canForward
        forwardButton.alpha = if (canForward) 1f else 0.38f
        val trackerCount = trackerBlockedCount(activeTab)
        val enabledText = if (enabled) "Khiên Bật" else "Khiên Tắt"
        protectionText.text = "●  $enabledText"
        protectionText.setTextColor(if (enabled) Color.WHITE else Color.rgb(255, 205, 170))
        protectionCount.text = count.toString()
        protectionPill.contentDescription =
            "Khiên NQV $enabledText. Đã chặn $count yêu cầu; nhận diện $trackerCount yêu cầu theo dõi. Chạm để xem nhật ký chặn."
        // The relocated bottom-dock shield is the single native ad-block entry point.
        // Publish the live per-tab count in its accessibility node so UI automation and
        // assistive technology read the same source of truth as the protection panel.
        addressShield.contentDescription =
            "Khiên bảo vệ NQV. $enabledText. Đã chặn $count yêu cầu; " +
                "nhận diện $trackerCount yêu cầu theo dõi. Chạm để xem nhật ký chặn."
        (addressShield as? ViewGroup)?.getChildAt(1)?.background =
            android.graphics.drawable.GradientDrawable().apply {
                shape = android.graphics.drawable.GradientDrawable.OVAL
                setColor(if (enabled) Color.rgb(52, 199, 89) else Color.rgb(142, 147, 156))
                setStroke(dp(1), Color.WHITE)
            }
        blockStatus.contentDescription =
            "Đã chặn $count yêu cầu trên trang này. Nhận diện $trackerCount yêu cầu theo dõi."
        activeTab?.takeIf { isInternalStart(it.url) }?.webView?.evaluateJavascript(
            "window.__nqvUpdatePrivacyStats && window.__nqvUpdatePrivacyStats($count,$trackerCount," +
                (if (enabled) "true" else "false") + ")",
            null
        )
        scheduleNavigationAcceptanceSnapshotCacheRefresh("header-state")
    }

    private fun trackerBlockedCount(tab: BrowserTab?): Int {
        if (tab == null) return 0
        val blockedSnapshot = synchronized(tab) { tab.blockedRequests.toList() }
        return PrivacyStats.trackerCount(blockedSnapshot)
    }

    private fun toggleDarkGlassTheme() {
        val previous = darkGlassEnabled
        darkGlassEnabled = !previous
        prefs.edit().putBoolean("dark_glass_enabled", darkGlassEnabled).apply()
        android.util.Log.i(
            "NQV-Theme",
            "TOGGLE_STATE_CHANGED previous=$previous current=$darkGlassEnabled"
        )
        applyNativeGlassTheme()
        if (::themeToggleHitTarget.isInitialized) {
            themeToggleHitTarget.contentDescription =
                if (darkGlassEnabled) "Chuyển sang Kính Sáng" else "Chuyển sang Kính Tối"
            themeToggleHitTarget.isClickable = true
            themeToggleHitTarget.isFocusable = true
            themeToggleHitTarget.importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_YES
            themeToggleHitTarget.invalidate()
            themeToggleHitTarget.refreshDrawableState()
            themeToggleHitTarget.announceForAccessibility(themeToggleHitTarget.contentDescription)
        }
        activeTab?.takeIf { isInternalStart(it.url) }?.let { showStartPage(it) }
        android.util.Log.i(
            "NQV-Theme",
            "TOGGLE_APPLIED dark=$darkGlassEnabled label=${themeToggleHitTarget.contentDescription}"
        )
        showToast(if (darkGlassEnabled) "Đã bật Kính Tối." else "Đã bật Kính Sáng.")
    }

    private fun applyNativeGlassTheme() {
        if (!::root.isInitialized) return
        val navy = Color.rgb(10, 16, 31)
        val light = Color.rgb(228, 238, 247)
        textPrimary = if (darkGlassEnabled) Color.rgb(245, 247, 255) else Color.rgb(32, 33, 36)
        textSecondary = if (darkGlassEnabled) Color.rgb(190, 199, 217) else Color.rgb(95, 99, 104)
        dividerColor = if (darkGlassEnabled) Color.argb(90, 220, 230, 255) else Color.rgb(218, 220, 224)
        root.background = NqvMeshBackdropDrawable(darkGlassEnabled)
        if (::dockPageHost.isInitialized) dockPageHost.background = NqvMeshBackdropDrawable(darkGlassEnabled)
        webContainer.setBackgroundColor(if (darkGlassEnabled) navy else Color.WHITE)
        toolbarRoot.background = if (dockGlassLens != null) {
            android.graphics.drawable.ColorDrawable(Color.TRANSPARENT)
        } else {
            NqvDockGlassDrawable(resources.displayMetrics.density, darkGlassEnabled)
        }
        dockGlassLens?.let { lens ->
            lens.glassTint = if (darkGlassEnabled) {
                Color.argb(34, 37, 48, 70)
            } else {
                Color.argb(34, 255, 255, 255)
            }
            lens.invalidate()
        }
        // Update already-mounted SDF/GPU controls and dock-page lens materials
        // without changing the dock lens' dedicated CLEAR tint.
        NqvLiquidTouchStyler.updateGlassTheme(root, darkGlassEnabled, dockGlassLens)
        toolbarRoot.elevation = dp(20).toFloat()
        toolbarRoot.translationZ = dp(3).toFloat()
        addressCard.background = glassBackground(21f, true)
        refreshDockIconTints()
        addressInput.setTextColor(if (darkGlassEnabled) Color.WHITE else Color.rgb(32, 33, 36))
        addressInput.setHintTextColor(if (darkGlassEnabled) Color.rgb(190, 199, 217) else textSecondary)
        tabsStatus.setTextColor(if (darkGlassEnabled) Color.WHITE else Color.rgb(41, 60, 48))
        tabsStatus.background = roundedBackground(
            if (darkGlassEnabled) Color.rgb(50, 59, 79) else Color.WHITE,
            Color.argb(215, 255, 255, 255), 8
        )
        blockStatus.setTextColor(if (darkGlassEnabled) Color.rgb(167, 243, 190) else Color.rgb(7, 139, 76))
        (addressShield as? ViewGroup)?.let { group ->
            (group.getChildAt(0) as? ImageView)?.imageTintList =
                android.content.res.ColorStateList.valueOf(Color.rgb(40, 190, 115))
        }
        themeToggle.text = if (darkGlassEnabled) "☀" else "☾"
        themeToggle.setTextColor(if (darkGlassEnabled) Color.WHITE else Color.rgb(65, 77, 111))
        themeToggleHitTarget.contentDescription =
            if (darkGlassEnabled) "Chuyển sang Kính Sáng" else "Chuyển sang Kính Tối"
        window.statusBarColor = Color.TRANSPARENT
        window.navigationBarColor = Color.TRANSPARENT
        val layoutFlags = View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN or
            View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION or View.SYSTEM_UI_FLAG_LAYOUT_STABLE
        val appearanceFlags = if (darkGlassEnabled) 0 else
            (View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR or View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR)
        window.decorView.systemUiVisibility = layoutFlags or appearanceFlags
        applyDynamicIslandLayout()
        updateHeader()
    }


    private fun refreshDockIconTints() {
        if (!::toolbarRoot.isInitialized) return
        val tint = android.content.res.ColorStateList.valueOf(
            if (darkGlassEnabled) Color.WHITE else Color.rgb(45, 55, 74)
        )
        fun visit(view: View) {
            if (view is ImageView) view.imageTintList = tint
            if (view is ViewGroup) {
                for (index in 0 until view.childCount) visit(view.getChildAt(index))
            }
        }
        visit(toolbarRoot)
        (addressShield as? ViewGroup)?.getChildAt(0)?.let { icon ->
            (icon as? ImageView)?.imageTintList =
                android.content.res.ColorStateList.valueOf(Color.rgb(52, 199, 89))
        }
    }

    private fun showProtectionPanel() {
        val tab = activeTab
        val totalBlocked = tab?.blockedCount ?: 0
        val trackers = trackerBlockedCount(tab)
        val enabled = prefs.getBoolean("adblock_enabled", true)
        val recent = tab?.let {
            synchronized(it) { it.blockedRequests.toList().asReversed().take(8) }
        }.orEmpty()
        val panel = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = glassBackground(28f, true)
            setPadding(dp(16), dp(14), dp(16), dp(14))
        }
        panel.addView(TextView(this).apply {
            text = if (enabled) "●  Khiên NQV Đang Hoạt Động" else "○  Khiên NQV Đang Tắt"
            textSize = 17f
            typeface = Typeface.create("sans-serif-medium", Typeface.BOLD)
            setTextColor(textPrimary)
            includeFontPadding = false
        })
        panel.addView(TextView(this).apply {
            text = tab?.url?.takeIf { it.startsWith("http") }?.let { safeHost(it) }
                ?: "Trang chủ NQV Browser"
            textSize = 11.5f
            setTextColor(textSecondary)
            setPadding(0, dp(4), 0, dp(12))
        })
        val stats = GridLayout(this).apply {
            columnCount = 2
            useDefaultMargins = false
        }
        fun statCard(title: String, value: String, detail: String) {
            val card = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                background = glassBackground(20f, true)
                setPadding(dp(12), dp(12), dp(12), dp(12))
            }
            card.addView(TextView(this).apply {
                text = value
                textSize = 26f
                typeface = Typeface.create("sans-serif-medium", Typeface.BOLD)
                setTextColor(accent)
                includeFontPadding = false
            })
            card.addView(TextView(this).apply {
                text = title
                textSize = 12.5f
                typeface = Typeface.create("sans-serif-medium", Typeface.BOLD)
                setTextColor(textPrimary)
                setPadding(0, dp(4), 0, 0)
            })
            card.addView(TextView(this).apply {
                text = detail
                textSize = 10.5f
                setTextColor(textSecondary)
                setPadding(0, dp(3), 0, 0)
            })
            stats.addView(card, GridLayout.LayoutParams().apply {
                width = 0
                height = GridLayout.LayoutParams.WRAP_CONTENT
                columnSpec = GridLayout.spec(GridLayout.UNDEFINED, 1f)
                setMargins(dp(4), dp(4), dp(4), dp(4))
            })
        }
        statCard("Yêu cầu bị chặn", totalBlocked.toString(), "Bộ đếm thật từ WebView / AdBlock engine")
        statCard("Tracker nhận diện", trackers.toString(), "Trong nhật ký yêu cầu bị chặn còn lưu")
        panel.addView(stats, LinearLayout.LayoutParams(-1, -2))
        panel.addView(TextView(this).apply {
            text = "Tiết kiệm dữ liệu"
            textSize = 13.5f
            typeface = Typeface.create("sans-serif-medium", Typeface.BOLD)
            setTextColor(textPrimary)
            setPadding(dp(2), dp(10), dp(2), dp(3))
        })
        panel.addView(TextView(this).apply {
            text = "NQV đã ngăn $totalBlocked yêu cầu tải trên trang này. WebView hiện không cung cấp đủ Content-Length của các phản hồi bị hủy để tính byte tiết kiệm chính xác, nên ứng dụng không tự ước lượng MB."
            textSize = 11.5f
            setTextColor(textSecondary)
            setLineSpacing(dp(2).toFloat(), 1f)
        })
        panel.addView(TextView(this).apply {
            text = "Tốc độ tải"
            textSize = 13.5f
            typeface = Typeface.create("sans-serif-medium", Typeface.BOLD)
            setTextColor(textPrimary)
            setPadding(dp(2), dp(10), dp(2), dp(3))
        })
        panel.addView(TextView(this).apply {
            text = "Đã loại bỏ $totalBlocked yêu cầu khớp bộ lọc. Thời gian tải thực tế phụ thuộc trang web và kết nối; chưa có phép đo đối chứng để công bố phần trăm tăng tốc."
            textSize = 11.5f
            setTextColor(textSecondary)
            setLineSpacing(dp(2).toFloat(), 1f)
        })
        if (recent.isNotEmpty()) {
            panel.addView(TextView(this).apply {
                text = "Yêu cầu gần đây bị chặn"
                textSize = 13.5f
                typeface = Typeface.create("sans-serif-medium", Typeface.BOLD)
                setTextColor(textPrimary)
                setPadding(dp(2), dp(12), dp(2), dp(6))
            })
            recent.forEach { item ->
                val recentCard = LinearLayout(this).apply {
                    orientation = LinearLayout.VERTICAL
                    background = glassBackground(14f, false)
                    setPadding(dp(10), dp(7), dp(10), dp(7))
                    contentDescription = "Yêu cầu bị chặn: ${item.host.ifBlank { item.url }}, loại ${item.resourceType}"
                }
                recentCard.addView(TextView(this).apply {
                    text = item.host.ifBlank { item.url } + "  ·  " + item.resourceType
                    textSize = 11f
                    maxLines = 1
                    ellipsize = TextUtils.TruncateAt.END
                    setTextColor(textSecondary)
                })
                recentCard.addView(TextView(this).apply {
                    val stamp = SimpleDateFormat("HH:mm:ss · dd/MM", Locale.getDefault())
                        .format(Date(item.blockedAt))
                    text = "Thời điểm: $stamp"
                    textSize = 10f
                    setTextColor(textSecondary)
                    setPadding(0, dp(3), 0, 0)
                })
                panel.addView(recentCard, LinearLayout.LayoutParams(-1, -2).apply {
                    bottomMargin = dp(4)
                })
            }
        }
        val adBlockSwitch = Switch(this).apply {
            text = "Chặn quảng cáo và theo dõi"
            contentDescription = "Bật hoặc tắt chặn quảng cáo và theo dõi"
            setTextColor(textPrimary)
            textSize = 14f
            isChecked = enabled
            setOnCheckedChangeListener { _, checked ->
                prefs.edit().putBoolean("adblock_enabled", checked).apply()
                NativeAdBlockManager.setEnabled(this@MainActivity, checked)
                updateHeader()
                activeTab?.webView?.reload()
                showToast(if (checked) "Đã bật Khiên NQV." else "Đã tắt Khiên NQV.")
            }
        }
        panel.addView(adBlockSwitch, LinearLayout.LayoutParams(-1, dp(52)).apply { topMargin = dp(10) })
        panel.addView(actionText("Mở nhật ký yêu cầu bị chặn", false).apply {
            setOnClickListener { showBlockedRequests() }
        }, LinearLayout.LayoutParams(-1, dp(48)).apply { topMargin = dp(7) })
        val scroll = ScrollView(this).apply { isFillViewport = true; clipToPadding = false }
        scroll.addView(panel)
        showDockPage("Khiên bảo vệ NQV", scroll, "NQV Browser · Bảng điều khiển bảo vệ")
    }

    private fun showFavoriteEditor() {
        val defaults = listOf(
            "https://www.google.com",
            "https://www.youtube.com",
            "https://www.wikipedia.org",
            "https://vnexpress.net"
        )
        val stored = runCatching { JSONArray(prefs.getString("home_favorites", "[]")) }.getOrNull()
        val panel = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = glassBackground(22f, true)
            setPadding(dp(12), dp(10), dp(12), dp(10))
        }
        val fields = defaults.indices.map { index ->
            val value = stored?.optString(index)?.takeIf { it.startsWith("http") } ?: defaults[index]
            val field = EditText(this).apply {
                setSingleLine(true)
                textSize = 13f
                setText(value)
                contentDescription = "Địa chỉ yêu thích " + (index + 1)
                hint = "https://"
                setPadding(dp(10), 0, dp(10), 0)
                background = roundedBackground(
                    if (darkGlassEnabled) Color.rgb(37, 45, 64) else Color.WHITE,
                    Color.argb(180, 255, 255, 255), 14
                )
                setTextColor(if (darkGlassEnabled) Color.WHITE else textPrimary)
            }
            panel.addView(field, LinearLayout.LayoutParams(-1, dp(48)).apply {
                bottomMargin = dp(7)
            })
            field
        }
        showGlassDialog(AlertDialog.Builder(this)
            .setTitle("Sửa mục yêu thích")
            .setMessage("Nhập tối đa bốn địa chỉ HTTPS.")
            .setView(panel)
            .setNegativeButton("Hủy", null)
            .setPositiveButton("Lưu") { _, _ ->
                val values = JSONArray()
                fields.forEach { field ->
                    val value = field.text?.toString()?.trim().orEmpty()
                    values.put(value.takeIf { it.startsWith("https://", true) } ?: "")
                }
                prefs.edit().putString("home_favorites", values.toString()).apply()
                activeTab?.let { showStartPage(it) }
            })
    }

    private fun toggleReaderMode() {
        val tab = activeTab ?: return
        val script = """
            (function(){
              var id='nqv-reader-mode-style',old=document.getElementById(id);
              if(old){old.remove();return 'Tắt chế độ đọc';}
              var style=document.createElement('style');style.id=id;
              style.textContent='html{background:#f7f4ed!important}body{max-width:760px!important;margin:0 auto!important;padding:28px 20px 40px!important;background:#fffdf8!important;color:#24231f!important;font-family:Georgia,serif!important;font-size:18px!important;line-height:1.72!important}img,video,iframe{max-width:100%!important;height:auto!important}header,footer,nav,aside,[role=navigation],[role=banner]{opacity:.35}';
              document.head.appendChild(style);return 'Bật chế độ đọc';
            })()
        """.trimIndent()
        tab.webView.evaluateJavascript(script) { result ->
            val enabled = result?.contains("Bật chế độ đọc") == true
            showToast(if (enabled) "Đã bật chế độ đọc." else "Đã tắt chế độ đọc.")
        }
    }

    private fun toggleAdBlock() {
        val next = !prefs.getBoolean("adblock_enabled", true)
        prefs.edit().putBoolean("adblock_enabled", next).apply()
        NativeAdBlockManager.setEnabled(this, next)
        updateHeader()
        showToast(if (next) "Đã bật chặn quảng cáo và theo dõi." else "Đã tắt chặn quảng cáo.")
        activeTab?.webView?.reload()
    }

    private fun toggleBookmark() {
        val tab = activeTab ?: return
        if (isInternalStart(tab.url) || !tab.url.startsWith("http")) {
            showToast("Trang này chưa thể lưu dấu trang.")
            return
        }
        if (BookmarkStore.contains(this, tab.url)) {
            BookmarkStore.remove(this, tab.url)
            showToast("Đã bỏ dấu trang.")
        } else {
            // Saving a bookmark is an explicit action and works in private tabs too.
            BookmarkStore.save(this, tab.title, tab.url)
            showToast("Đã lưu dấu trang.")
        }
        updateHeader()
    }

    private fun saveHistory(title: String, url: String) {
        if (privateMode || url.isBlank() || isInternalStart(url) ||
            !(url.startsWith("https://", true) || url.startsWith("http://", true))) return
        val pages = readSavedPages("history")
        pages.removeAll { it.url == url }
        pages.add(0, SavedPage(title.ifBlank { safeHost(url) }, url, System.currentTimeMillis()))
        writeSavedPages("history", pages.distinctBy { it.url }.take(300))
        android.util.Log.i("NQV-History", "SAVED url=$url count=${pages.size}")
    }

    private fun readSavedPages(key: String): MutableList<SavedPage> {
        if (key == "bookmarks") return BookmarkStore.all(this)
        if (privateMode) return mutableListOf()
        val result = mutableListOf<SavedPage>()
        val json = runCatching { JSONArray(prefs.getString(key, "[]")) }.getOrNull() ?: return result
        for (index in 0 until json.length()) {
            val row = json.optJSONObject(index) ?: continue
            val url = row.optString("url")
            if (url.startsWith("http")) result.add(
                SavedPage(row.optString("title", url), url, row.optLong("visitedAt", 0L))
            )
        }
        return result
    }

    private fun writeSavedPages(key: String, pages: List<SavedPage>) {
        if (privateMode) return
        val json = JSONArray()
        pages.forEach { page ->
            json.put(
                JSONObject()
                    .put("title", page.title)
                    .put("url", page.url)
                    .put("visitedAt", page.visitedAt)
            )
        }
        val saved = prefs.edit().putString(key, json.toString()).commit()
        android.util.Log.d("NQV-History", "PERSIST key=$key success=$saved entries=${pages.size}")
    }

    @Suppress("UNUSED_PARAMETER")
    private fun showMoreMenu(anchor: View) {
        val dialog = android.app.Dialog(this)
        var menuGeometryComplete = false
        var menuGeometryStartedAtUptimeMs = 0L
        var menuGeometryDeadlineUptimeMs = 0L
        var menuGeometryCorrectionCount = 0
        var menuGeometryDeadlineRunnable: Runnable? = null
        var menuGeometryScrollInsetRunnable: Runnable? = null
        var menuGeometryScrollInsetRecheckScheduler: ((Int, Int, Int) -> Unit)? = null
        var menuGeometryLayoutObserver: android.view.ViewTreeObserver? = null
        var menuGeometryLayoutListener: android.view.ViewTreeObserver.OnGlobalLayoutListener? = null
        var menuGeometrySettleRunnable: Runnable? = null
        var menuGeometryScrollView: ScrollView? = null
        var menuGeometryAnimatorHandle: android.animation.ValueAnimator? = null
        var menuGeometryPreviousStableLayoutSignature: String? = null
        var menuGeometryStableLayoutSamples = 0
        var menuGeometryAnimationStarted = false
        var menuGeometryAnimationFinished = false
        var menuGeometryInstanceId = 0
        // Offset diagnostics publish only after the layout/geometry pair,
        // chained from the last published offset (see the scroll listener).
        var menuDiagnosticLayoutPublished = false
        var menuDiagnosticLastOffsetY = 0
        var menuDiagnosticMaxScrollY = 0
        var menuGeometryPlacementPrepared = false
        var menuGeometryPlacementPending = false
        var menuGeometryAnimationStartQueued = false
        var menuGeometryPlacementObserver: android.view.ViewTreeObserver? = null
        var menuGeometryPlacementListener: android.view.ViewTreeObserver.OnGlobalLayoutListener? = null
        var startMenuGeometryEntranceAnimation: (() -> Unit)? = null

        fun removeMenuGeometryPlacementListener() {
            val observer = menuGeometryPlacementObserver
            val listener = menuGeometryPlacementListener
            if (observer?.isAlive == true && listener != null) {
                observer.removeOnGlobalLayoutListener(listener)
            }
            menuGeometryPlacementObserver = null
            menuGeometryPlacementListener = null
        }

        fun removeMenuGeometryLayoutListener() {
            val observer = menuGeometryLayoutObserver
            val listener = menuGeometryLayoutListener
            if (observer?.isAlive == true && listener != null) observer.removeOnGlobalLayoutListener(listener)
            menuGeometryLayoutObserver = null
            menuGeometryLayoutListener = null
        }

        fun disposeMenuGeometryObservation() {
            removeMenuGeometryPlacementListener()
            removeMenuGeometryLayoutListener()
            menuGeometryDeadlineRunnable?.let { uiHandler.removeCallbacks(it) }
            menuGeometryDeadlineRunnable = null
            menuGeometryScrollInsetRunnable?.let { uiHandler.removeCallbacks(it) }
            menuGeometryScrollInsetRunnable = null
            menuGeometrySettleRunnable?.let { pending -> menuGeometryScrollView?.removeCallbacks(pending); uiHandler.removeCallbacks(pending) }
            menuGeometrySettleRunnable = null
            menuGeometryScrollView = null
            // Detach frame updates and terminal callbacks before cancelling a disposed Dialog's animator.
            menuGeometryAnimatorHandle?.removeAllUpdateListeners()
            menuGeometryAnimatorHandle?.removeAllListeners()
            menuGeometryAnimatorHandle?.cancel()
            menuGeometryAnimatorHandle = null
        }

        fun failMenuGeometryObservation(reason: String, details: String) {
            if (menuGeometryComplete) return
            menuGeometryComplete = true
            disposeMenuGeometryObservation()
            android.util.Log.e(
                "NQV-Menu",
                "MENU_LAYOUT_OBSERVATION_FAILED|reason=$reason|$details|instance=$menuGeometryInstanceId"
            )
        }
        dialog.requestWindowFeature(android.view.Window.FEATURE_NO_TITLE)
        val sheet = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = solidGlassSurface(28f)
            setPadding(dp(14), dp(8), dp(14), dp(10))
            clipToOutline = true
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_YES
            contentDescription = "Menu NQV Browser"
        }
        val header = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL }
        val titles = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; gravity = Gravity.CENTER_VERTICAL }
        titles.addView(TextView(this).apply {
            text = "NQV Browser"; textSize = 17f; typeface = Typeface.create("sans-serif-medium", Typeface.BOLD)
            setTextColor(textPrimary); includeFontPadding = false
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
        })
        titles.addView(TextView(this).apply {
            text = "Công cụ và cài đặt"; textSize = 11.5f; setTextColor(textSecondary); includeFontPadding = false
            setPadding(0, dp(3), 0, 0)
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
        })
        header.addView(titles, LinearLayout.LayoutParams(0, dp(48), 1f))
        header.addView(TextView(this).apply {
            text = "×"; textSize = 27f; gravity = Gravity.CENTER; setTextColor(textSecondary)
            contentDescription = "Đóng menu"; isClickable = true; isFocusable = true
            background = android.graphics.drawable.GradientDrawable().apply {
                setColor(Color.argb(142, 255, 255, 255)); setStroke(dp(1), Color.argb(230, 255, 255, 255)); cornerRadius = dp(24).toFloat()
            }
            setOnClickListener { dialog.dismiss() }
        }, LinearLayout.LayoutParams(dp(48), dp(48)))
        sheet.addView(header, LinearLayout.LayoutParams(-1, dp(50)))

        val quick = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER; setPadding(0, dp(5), 0, dp(7))
        }
        // Run the selected action only after Android confirms the menu window has
        // actually been dismissed. A fixed 180ms delay can race WindowManager on
        // slower devices: Settings then appears over the still-visible translucent
        // menu, causing text bleed and occasionally a null UiAutomation root.
        var actionAfterMenuDismiss: (() -> Unit)? = null
        var actionAfterMenuDismissLabel: String? = null
        var actionAfterMenuDismissDispatchId: Long? = null
        fun dismissThenRun(label: String, action: () -> Unit) {
            val dispatchId = android.os.SystemClock.elapsedRealtimeNanos()
            actionAfterMenuDismissLabel = label
            actionAfterMenuDismiss = action
            actionAfterMenuDismissDispatchId = dispatchId
            android.util.Log.i(
                "NQV-Menu",
                "MENU_ACTION_ENQUEUED|label=" + Uri.encode(label) + "|dispatchId=" + dispatchId
            )
            dialog.dismiss()
        }
        fun quickAction(icon: Int, label: String, action: () -> Unit) {
            val cell = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL; gravity = Gravity.CENTER; minimumHeight = dp(76)
                isClickable = true; isFocusable = true; contentDescription = "Menu nhanh: $label"
                background = glassBackground(20f, false)
                setOnClickListener { dismissThenRun(label, action) }
            }
            val circle = FrameLayout(this).apply {
                background = android.graphics.drawable.GradientDrawable().apply {
                    setColor(Color.argb(138, 255, 255, 255)); setStroke(dp(1), Color.argb(226, 255, 255, 255)); cornerRadius = dp(24).toFloat()
                }
                addView(ImageView(this@MainActivity).apply {
                    setImageResource(icon); imageTintList = android.content.res.ColorStateList.valueOf(textPrimary)
                    scaleType = ImageView.ScaleType.FIT_CENTER; contentDescription = "Biểu tượng menu: $label"
                    importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_YES
                }, FrameLayout.LayoutParams(dp(23), dp(23), Gravity.CENTER))
            }
            cell.addView(circle, LinearLayout.LayoutParams(dp(48), dp(48)))
            cell.addView(TextView(this@MainActivity).apply {
                text = label; textSize = 10.5f; gravity = Gravity.CENTER; maxLines = 1
                ellipsize = TextUtils.TruncateAt.END; setTextColor(textSecondary); includeFontPadding = false
                setPadding(0, dp(5), 0, 0)
            }, LinearLayout.LayoutParams(-1, dp(19)))
            quick.addView(cell, LinearLayout.LayoutParams(0, dp(76), 1f))
        }
        quickAction(R.drawable.ic_menu_back, "Quay lại") {
            activeTab?.let { tab ->
                if (tab.webView.canGoBack()) {
                    prepareForHistoryNavigation(tab)
                    tab.webView.goBack()
                }
            }
        }
        quickAction(R.drawable.ic_menu_forward, "Tiến tới") {
            activeTab?.let { tab ->
                if (tab.webView.canGoForward()) {
                    prepareForHistoryNavigation(tab)
                    tab.webView.goForward()
                }
            }
        }
        quickAction(R.drawable.ic_menu_bookmark, "Dấu trang") { showBookmarks() }
        quickAction(R.drawable.ic_menu_download, "Tải xuống") { showDownloads() }
        quickAction(R.drawable.ic_menu_refresh, "Làm mới") { activeTab?.webView?.reload() }
        sheet.addView(quick)

        val scroll = ScrollView(this).apply {
            // This is a top-level Dialog scroller, not a nested page scroller.
            // Keep drag ownership here and allow it to intercept gestures from native rows.
            isFillViewport = true
            isNestedScrollingEnabled = false
            isSmoothScrollingEnabled = false
            clipToPadding = false
            // A real blank left gutter separates scroll drags from clickable action rows.
            // The right edge stays reserved for ScrollView's scrollbar.
            setPadding(dp(MenuScrollLayoutPolicy.GESTURE_GUTTER_DP), 0, dp(12), 0)
            overScrollMode = View.OVER_SCROLL_IF_CONTENT_SCROLLS
            contentDescription = "Danh sách thao tác trong menu"
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_YES
            isFocusable = true
            descendantFocusability = ViewGroup.FOCUS_AFTER_DESCENDANTS
            setOnScrollChangeListener { view, _, scrollY, _, _ ->
                // Publish only after the layout/geometry pair: an offset
                // before layout cannot chain to a session that does not
                // exist yet, and transient entrance maxScrollY values would
                // mismatch the measured layout.  Chain from the last
                // *published* offset, not the callback's oldScrollY: legs
                // suppressed by clamping (overscroll bounce, transient
                // content/viewport changes) otherwise break or duplicate
                // the chain (live: 1232 -> 898 published twice).
                if (menuDiagnosticLayoutPublished) {
                    val menuScroll = view as ScrollView
                    // The measured layout maxScrollY, not a transient
                    // content/viewport recomputation, so every offset
                    // marker matches the published layout session.
                    val maxScrollY = menuDiagnosticMaxScrollY
                    // Overscroll bounce reports raw scrollY outside the range;
                    // the diagnostic chain is the clamped content offset.
                    val toY = scrollY.coerceIn(0, maxScrollY)
                    if (toY != menuDiagnosticLastOffsetY) {
                        android.util.Log.i(
                            "NQV-Menu",
                            MenuScrollLayoutPolicy.DIAGNOSTIC_OFFSET_MARKER + "|instance=" + System.identityHashCode(menuScroll) +
                                "|from=" + menuDiagnosticLastOffsetY + "|to=" + toY + "|maxScrollY=" + maxScrollY
                        )
                        menuDiagnosticLastOffsetY = toY
                    }
                }
            }
        }
        menuGeometryScrollView = scroll
        menuGeometryInstanceId = System.identityHashCode(scroll)
        val content = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            // Keep the last real action above the bottom edge when scrolled to the end.
            setPadding(dp(1), dp(2), dp(1), dp(MenuScrollLayoutPolicy.CONTENT_BOTTOM_CLEARANCE_DP))
            descendantFocusability = ViewGroup.FOCUS_AFTER_DESCENDANTS
        }
        scroll.addView(content, FrameLayout.LayoutParams(-1, -2))
        fun divider(beforeSection: String) {
            content.addView(View(this).apply {
                setBackgroundColor(dividerColor)
                contentDescription = "Đường phân cách nhóm menu: $beforeSection"
                importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_YES
            }, LinearLayout.LayoutParams(-1, dp(1)).apply {
                topMargin = dp(6); bottomMargin = dp(6); marginStart = dp(8); marginEnd = dp(8)
            })
        }
        fun section(label: String) {
            content.addView(TextView(this).apply {
                text = label; textSize = 11f; letterSpacing = 0.045f
                typeface = Typeface.create("sans-serif-medium", Typeface.BOLD); setTextColor(textSecondary)
                includeFontPadding = false; setPadding(dp(14), dp(10), dp(10), dp(5))
                contentDescription = "Nhóm menu: $label"
            }, LinearLayout.LayoutParams(-1, dp(32)))
        }
        fun action(icon: Int, label: String, desc: String, run: () -> Unit) {
            val row = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL
                minimumHeight = dp(52); setPadding(dp(14), 0, dp(12), 0); isClickable = true; isFocusable = true
                contentDescription = desc; background = glassBackground(20f, false)
                elevation = dp(1).toFloat()
                setOnClickListener { dismissThenRun(desc, run) }
            }
            row.addView(ImageView(this).apply {
                setImageResource(icon); imageTintList = android.content.res.ColorStateList.valueOf(textSecondary)
                scaleType = ImageView.ScaleType.FIT_CENTER
                importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
            }, LinearLayout.LayoutParams(dp(23), dp(23)).apply { marginEnd = dp(17) })
            row.addView(TextView(this).apply {
                text = label
                textSize = 14.5f; setTextColor(textPrimary); gravity = Gravity.CENTER_VERTICAL
                includeFontPadding = false; maxLines = 2; ellipsize = TextUtils.TruncateAt.END
                importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
            }, LinearLayout.LayoutParams(0, -1, 1f))
            content.addView(row, LinearLayout.LayoutParams(-1, dp(52)))
        }

        val privateAction = if (privateMode) "Chuyển sang tab thường" else "Tab ẩn danh mới"
        section("TAB VÀ PHIÊN DUYỆT")
        action(R.drawable.ic_menu_new_tab, if (privateMode) "Tab ẩn danh mới" else "Tab mới",
            if (privateMode) "Mở tab ẩn danh mới" else "Tạo tab mới") { createTab() }
        action(R.drawable.ic_menu_incognito, privateAction,
            if (privateMode) "Chuyển sang tab thường" else "Mở cửa sổ ẩn danh") {
            if (privateMode) switchBrowsingMode() else openPrivateMode()
        }
        if (privateMode) action(R.drawable.ic_menu_close, "Đóng phiên ẩn danh", "Đóng phiên ẩn danh") { closePrivateSession() }

        divider("CÀI ĐẶT VÀ THÔNG TIN"); section("CÀI ĐẶT VÀ THÔNG TIN")
        action(R.drawable.ic_menu_settings, "Cài đặt NQV", "Cài đặt") { showSettings() }

        divider("LỊCH SỬ VÀ TỆP"); section("LỊCH SỬ VÀ TỆP")
        action(R.drawable.ic_menu_history, "Lịch sử duyệt web", "Lịch sử duyệt web") { showHistory() }
        action(R.drawable.ic_menu_bookmark, "Dấu trang", "Dấu trang") { showBookmarks() }
        action(R.drawable.ic_menu_download, "Tải xuống", "Tải xuống") { showDownloads() }
        action(R.drawable.ic_menu_bookmark_add, "Thêm dấu trang", "Thêm dấu trang. Thêm hoặc bỏ dấu trang cho trang hiện tại") { toggleBookmark() }

        divider("CÔNG CỤ TRANG"); section("CÔNG CỤ TRANG")
        action(R.drawable.nqv_nav_home, "Trang chủ", "Trang chủ") { createTab() }
        action(R.drawable.ic_menu_find, "Chế độ đọc", "Bật hoặc tắt chế độ đọc") { toggleReaderMode() }
        action(R.drawable.ic_menu_share, "Chia sẻ liên kết", "Chia sẻ liên kết trang hiện tại") { shareCurrentPage() }
        action(R.drawable.ic_menu_find, "Tìm trong trang", "Tìm trong trang") { findInPage() }
        action(R.drawable.ic_menu_refresh, "Tải lại trang", "Tải lại trang hiện tại") { activeTab?.webView?.reload() }
        val translationLabel = if (prefs.getBoolean("translate_to_vietnamese", false)) "Tắt dịch bằng Google Translate" else "Dịch bằng Google Translate"
        action(R.drawable.ic_menu_translate, translationLabel, translationLabel) { togglePageTranslation() }
        action(R.drawable.ic_menu_extension, "Cửa hàng tiện ích", "Cửa hàng tiện ích") { showExtensionStore() }
        val desktopLabel = if (prefs.getBoolean("desktop_site", false)) "Tắt trang web cho máy tính" else "Yêu cầu trang web cho máy tính"
        action(R.drawable.ic_menu_desktop, desktopLabel, "Yêu cầu trang web cho máy tính") { toggleDesktopSite() }
        action(R.drawable.ic_menu_home_add, "Thêm vào màn hình chính", "Thêm vào màn hình chính") { pinCurrentPage() }

        divider("NQV BROWSER"); section("NQV BROWSER")
        val protectionEnabled = prefs.getBoolean("adblock_enabled", true)
        val adLabel = if (protectionEnabled) "Chặn quảng cáo Đang bật" else "Chặn quảng cáo Đang tắt"
        val trackerLabel = if (protectionEnabled) "Chặn theo dõi Đang bật" else "Chặn theo dõi Đang tắt"
        action(R.drawable.ic_menu_shield, adLabel, adLabel) { toggleAdBlock() }
        action(R.drawable.ic_menu_shield, trackerLabel, trackerLabel) { toggleAdBlock() }
        action(R.drawable.ic_menu_info, "Giới thiệu", "Giới thiệu") { showAbout() }
        action(R.drawable.ic_menu_update, "Cập nhật danh sách chặn", "Cập nhật danh sách chặn") { refreshFilters() }

        sheet.addView(scroll, LinearLayout.LayoutParams(-1, 0, 1f))
        // The menu lives in its own Dialog window, so give the full sheet its own
        // QWEA material surface while preserving the real interactive row tree.
        val menuGlassSurface = createDockPageGlassHost(sheet)
        dialog.setContentView(menuGlassSurface); dialog.setCanceledOnTouchOutside(true)
        trackAcceptanceDialog(dialog, "menu") {
            menuGeometryComplete = true
            disposeMenuGeometryObservation()
            // Compose with the single listener owned by trackAcceptanceDialog.
            // A second setOnDismissListener is overwritten and silently drops actions.
            val pending = actionAfterMenuDismiss
            val pendingLabel = actionAfterMenuDismissLabel ?: "unlabelled"
            val pendingDispatchId = actionAfterMenuDismissDispatchId ?: -1L
            actionAfterMenuDismiss = null
            actionAfterMenuDismissLabel = null
            actionAfterMenuDismissDispatchId = null
            android.util.Log.i(
                "NQV-Menu",
                MenuScrollLayoutPolicy.DIAGNOSTIC_STATE_MARKER + "|event=" +
                    MenuScrollLayoutPolicy.DIAGNOSTIC_EVENT_DISMISSED + "|instance=" + System.identityHashCode(scroll)
            )
            if (pending != null) {
                val encodedActionLabel = Uri.encode(pendingLabel)
                val dispatchPending = {
                    val stillTracked = acceptanceModalDialogs.containsKey(dialog)
                    if (pendingDispatchId <= 0L) {
                        android.util.Log.e(
                            "NQV-Menu",
                            "MENU_ACTION_DISPATCH_REJECTED|label=" + encodedActionLabel +
                                "|dispatchId=" + pendingDispatchId + "|reason=dispatch-id-missing"
                        )
                    } else if (dialog.isShowing || stillTracked) {
                        android.util.Log.e(
                            "NQV-Menu",
                            "MENU_ACTION_DISPATCH_REJECTED|label=" + encodedActionLabel +
                                "|dispatchId=" + pendingDispatchId +
                                "|dialogShowing=" + dialog.isShowing +
                                "|stillTracked=" + stillTracked +
                                "|instance=" + System.identityHashCode(dialog)
                        )
                    } else if (isFinishing || isDestroyed) {
                        android.util.Log.e(
                            "NQV-Menu",
                            "MENU_ACTION_DISPATCH_REJECTED|label=" + encodedActionLabel +
                                "|dispatchId=" + pendingDispatchId +
                                "|activityFinishing=" + isFinishing +
                                "|activityDestroyed=" + isDestroyed
                        )
                    } else {
                        android.util.Log.i(
                            "NQV-Menu",
                            "MENU_ACTION_DISPATCH|label=" + encodedActionLabel +
                                "|dispatchId=" + pendingDispatchId +
                                "|dialogShowing=false|stillTracked=false|mainLooper=" +
                                (Looper.myLooper() === Looper.getMainLooper())
                        )
                        runCatching { pending() }.onSuccess {
                            android.util.Log.i(
                                "NQV-Menu",
                                "MENU_ACTION_DISPATCH_COMPLETE|label=" + encodedActionLabel +
                                    "|dispatchId=" + pendingDispatchId +
                                    "|dockPageVisible=" + dockPageIsVisible() +
                                    "|dockPageTitle=" + Uri.encode(dockPageTitle.orEmpty()) +
                                    "|modalCount=" + acceptanceModalDialogs.keys.count { it.isShowing }
                            )
                        }.onFailure { error ->
                            android.util.Log.e(
                                "NQV-Menu",
                                "MENU_ACTION_DISPATCH_FAILED|label=" + encodedActionLabel +
                                    "|dispatchId=" + pendingDispatchId,
                                error
                            )
                        }
                    }
                }
                android.util.Log.i(
                    "NQV-Menu",
                    MenuScrollLayoutPolicy.DIAGNOSTIC_DISPATCH_MARKER + "|instance=" + System.identityHashCode(scroll)
                )
                if (Looper.myLooper() === Looper.getMainLooper()) {
                    dispatchPending()
                } else {
                    android.util.Log.w(
                        "NQV-Menu",
                        "MENU_ACTION_DISPATCH_QUEUED|label=" + encodedActionLabel +
                            "|dispatchId=" + pendingDispatchId +
                            "|reason=on-dismiss-not-on-main-looper"
                    )
                    uiHandler.post { dispatchPending() }
                }
            }
        }
        dialog.show()
        applyGlassWindow(dialog, useWindowBackdropBlur = false)
        val maxHeight = minOf(dp(760), (resources.displayMetrics.heightPixels * 0.88f).toInt())
        dialog.window?.apply {
            setBackgroundDrawable(android.graphics.drawable.ColorDrawable(Color.TRANSPARENT))
            decorView.importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_YES
            decorView.contentDescription = "Menu NQV Browser"
            decorView.sendAccessibilityEvent(android.view.accessibility.AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED)
            setGravity(Gravity.BOTTOM); setLayout(ViewGroup.LayoutParams.MATCH_PARENT, maxHeight)
            addFlags(android.view.WindowManager.LayoutParams.FLAG_DIM_BEHIND)
            attributes = attributes.apply {
                // Stronger scrim on emulator where compositor blur is unavailable.
                dimAmount = if (supportsNativeBackdropBlur()) 0.30f else 0.46f
                y = dp(66)
            }
        }
        val menuDialogDecor = dialog.window?.decorView
        android.util.Log.i(
            "NQV-Menu",
            MenuScrollLayoutPolicy.DIAGNOSTIC_OPENING_MARKER + "|instance=" + menuGeometryInstanceId
        )
        fun menuGeometryObservationState(source: String): String {
            val decorLaidOut = menuDialogDecor?.isLaidOut == true
            val sheetLaidOut = sheet.isLaidOut
            val scrollLaidOut = scroll.isLaidOut
            val layoutRequested = menuDialogDecor?.isLayoutRequested == true ||
                sheet.isLayoutRequested || scroll.isLayoutRequested || content.isLayoutRequested
            val layoutReady = decorLaidOut && sheetLaidOut && scrollLaidOut && !layoutRequested &&
                scroll.width > 0 && scroll.height > 0 && content.width > 0 && content.height > 0
            return "phase=initial-layout-or-correction;source=$source;layoutReady=$layoutReady;" +
                "layoutRequested=$layoutRequested;decorLaidOut=$decorLaidOut;" +
                "sheetLaidOut=$sheetLaidOut;scrollLaidOut=$scrollLaidOut;" +
                "scrollWidth=${scroll.width};scrollHeight=${scroll.height};contentHeight=${content.height};" +
                "animationStarted=$menuGeometryAnimationStarted;animationFinished=$menuGeometryAnimationFinished;" +
                "stableSamples=$menuGeometryStableLayoutSamples;" +
                "sheetAlpha=${sheet.alpha};sheetTranslationY=${sheet.translationY}"
        }
        // One absolute 1,500ms bound covers the 400ms entrance animation, its layout traversal,
        // two identical post-animation frame samples, and bounded Window corrections.
        // It is never reset per retry; timeout remains an explicit diagnostic failure.
        fun beginMenuGeometryObservation() {
            if (menuGeometryStartedAtUptimeMs != 0L) return
            val now = android.os.SystemClock.uptimeMillis()
            menuGeometryStartedAtUptimeMs = now
            menuGeometryDeadlineUptimeMs = now + MenuScrollLayoutPolicy.WINDOW_LAYOUT_DEADLINE_MS
            val deadline = Runnable {
                if (!menuGeometryComplete) failMenuGeometryObservation(
                    "window-layout-deadline-exceeded",
                    menuGeometryObservationState("window-layout-deadline")
                )
            }
            menuGeometryDeadlineRunnable = deadline
            uiHandler.postAtTime(deadline, menuGeometryDeadlineUptimeMs)
        }

        fun measureMenuGeometry() {
            if (menuGeometryComplete || !dialog.isShowing || isFinishing || isDestroyed) return
            beginMenuGeometryObservation()
            val now = android.os.SystemClock.uptimeMillis()
            val elapsedMs = (now - menuGeometryStartedAtUptimeMs).coerceAtLeast(0L)
            if (now >= menuGeometryDeadlineUptimeMs) {
                failMenuGeometryObservation("window-layout-deadline-exceeded",
                    "corrections=$menuGeometryCorrectionCount;elapsedMs=$elapsedMs")
                return
            }

            val viewportHeight = (scroll.height - scroll.paddingTop - scroll.paddingBottom).coerceAtLeast(0)
            val contentHeight = content.height
            val metrics = MenuScrollLayoutPolicy.measure(viewportHeight, contentHeight)
            val dockLocation = IntArray(2)
            val dockTopPx = if (::toolbarRoot.isInitialized && toolbarRoot.isShown) {
                toolbarRoot.getLocationOnScreen(dockLocation)
                dockLocation[1]
            } else -1
            val scrollLocation = IntArray(2)
            scroll.getLocationOnScreen(scrollLocation)
            val scrollBottomPx = scrollLocation[1] + scroll.height
            val dockClearancePx = if (dockTopPx > 0 && scrollBottomPx > 0) dockTopPx - scrollBottomPx else -1
            val dockClearanceRequiredPx = dp(MenuScrollLayoutPolicy.DOCK_CLEARANCE_DP)
            val dialogDecor = menuDialogDecor
            if (dialogDecor == null || dockTopPx <= 0 || scrollBottomPx <= 0) {
                failMenuGeometryObservation("window-layout-owner-or-bounds-unavailable",
                    "dialogDecor=${dialogDecor != null};dockTopPx=$dockTopPx;scrollBottomPx=$scrollBottomPx")
                return
            }
            val windowInsets = dialogDecor.rootWindowInsets
            val navigationInsetBottomPx = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                windowInsets?.getInsets(WindowInsets.Type.navigationBars())?.bottom ?: 0
            } else {
                @Suppress("DEPRECATION")
                windowInsets?.systemWindowInsetBottom ?: 0
            }
            val additionalInsetPx = MenuScrollLayoutPolicy.requiredScrollBottomInsetPx(
                scrollBottomPx, dockTopPx, dockClearanceRequiredPx
            )

            if (additionalInsetPx > 0 &&
                MenuScrollLayoutPolicy.canAttemptScrollBottomInset(menuGeometryCorrectionCount, elapsedMs)
            ) {
                val adjustedSheetBottomPaddingPx = try {
                    MenuScrollLayoutPolicy.correctedSheetBottomPaddingPx(
                        sheet.paddingBottom, additionalInsetPx
                    )
                } catch (error: IllegalArgumentException) {
                    failMenuGeometryObservation(
                        "scroll-inset-overflow",
                        "currentPaddingPx=${sheet.paddingBottom};additionalInsetPx=$additionalInsetPx;error=$error"
                    )
                    return
                }
                // Register before changing the weighted ScrollView's available height.
                // The next completed decor traversal must prove the new screen-space bottom.
                val observer = dialogDecor.viewTreeObserver
                if (!observer.isAlive) {
                    failMenuGeometryObservation(
                        "scroll-inset-layout-observer-unavailable",
                        "corrections=$menuGeometryCorrectionCount"
                    )
                    return
                }
                val beforeScrollBottomPx = scrollBottomPx
                val beforeDockTopPx = dockTopPx
                val layoutListener = object : android.view.ViewTreeObserver.OnGlobalLayoutListener {
                    override fun onGlobalLayout() {
                        removeMenuGeometryLayoutListener()
                        if (menuGeometryComplete || !dialog.isShowing) return
                        val afterDockLocation = IntArray(2)
                        toolbarRoot.getLocationOnScreen(afterDockLocation)
                        val afterDockTopPx = afterDockLocation[1]
                        val afterScrollLocation = IntArray(2)
                        scroll.getLocationOnScreen(afterScrollLocation)
                        val afterScrollBottomPx = afterScrollLocation[1] + scroll.height
                        if (MenuScrollLayoutPolicy.acceptsAppliedScrollBottomInset(
                                beforeScrollBottomPx, afterScrollBottomPx,
                                beforeDockTopPx, afterDockTopPx
                            )
                        ) {
                            measureMenuGeometry()
                            return
                        }
                        val observedAtUptimeMs = android.os.SystemClock.uptimeMillis()
                        if (observedAtUptimeMs >= menuGeometryDeadlineUptimeMs) return
                        if (MenuScrollLayoutPolicy.shouldRetryAppliedScrollBottomInsetObservation(
                                beforeScrollBottomPx, afterScrollBottomPx,
                                beforeDockTopPx, afterDockTopPx,
                                observedAtUptimeMs, menuGeometryDeadlineUptimeMs
                            )
                        ) {
                            val retryScheduler = menuGeometryScrollInsetRecheckScheduler
                            if (retryScheduler == null) {
                                failMenuGeometryObservation(
                                    "scroll-inset-recheck-scheduler-unavailable",
                                    "same ScrollView bounds persisted before the original deadline"
                                )
                                return
                            }
                            retryScheduler.invoke(
                                beforeScrollBottomPx, beforeDockTopPx, additionalInsetPx
                            )
                            return
                        }
                        failMenuGeometryObservation(
                            "scroll-inset-layout-stale-or-dock-moved",
                            "beforeScrollBottomPx=$beforeScrollBottomPx;afterScrollBottomPx=$afterScrollBottomPx;" +
                                "beforeDockTopPx=$beforeDockTopPx;afterDockTopPx=$afterDockTopPx;" +
                                "requestedInsetPx=$additionalInsetPx;observedAtUptimeMs=$observedAtUptimeMs"
                        )
                    }
                }
                menuGeometryLayoutObserver = observer
                menuGeometryLayoutListener = layoutListener
                observer.addOnGlobalLayoutListener(layoutListener)
                menuGeometryCorrectionCount += 1
                sheet.setPadding(
                    sheet.paddingLeft,
                    sheet.paddingTop,
                    sheet.paddingRight,
                    adjustedSheetBottomPaddingPx
                )
                sheet.requestLayout()
                scroll.requestLayout()
                dialogDecor.requestLayout()
                android.util.Log.i(
                    "NQV-Menu",
                    "MENU_LAYOUT_SCROLL_INSET_REQUESTED|attempt=$menuGeometryCorrectionCount" +
                        "|beforeScrollBottomPx=$beforeScrollBottomPx|dockTopPx=$beforeDockTopPx" +
                        "|additionalInsetPx=$additionalInsetPx|navigationInsetBottomPx=$navigationInsetBottomPx"
                )
                return
            }

            fun findMenuText(view: View): TextView? {
                if (view is TextView && view.text?.toString() == "Chia sẻ liên kết") return view
                if (view is ViewGroup) {
                    for (index in 0 until view.childCount) findMenuText(view.getChildAt(index))?.let { return it }
                }
                return null
            }
            fun descendantBottom(view: View?): Int? {
                if (view == null || view === content) return null
                val bounds = android.graphics.Rect()
                content.offsetDescendantRectToMyCoords(view, bounds)
                return bounds.bottom
            }
            val shareView = findMenuText(content)
            val shareBottom = descendantBottom(shareView)
            val finalAction = content.getChildAt(content.childCount - 1)
            val finalActionBottom = descendantBottom(finalAction)
            val shareReachable = shareBottom?.let(metrics::canRevealChildBottom) == true
            val finalActionReachable = finalActionBottom?.let(metrics::canRevealChildBottom) == true
            val windowHeight = dialog.window?.decorView?.height ?: 0
            val sheetHeight = sheet.height
            val scrollHeight = scroll.height
            val bottomClearanceDp = (content.paddingBottom / resources.displayMetrics.density + 0.5f).toInt()
            val geometryPassed = MenuScrollLayoutPolicy.acceptsMeasuredGeometry(
                metrics, shareBottomPx = shareBottom, finalActionBottomPx = finalActionBottom,
                windowHeightPx = windowHeight, sheetHeightPx = sheetHeight, scrollHeightPx = scrollHeight,
                bottomClearanceDp = bottomClearanceDp, scrollBottomPx = scrollBottomPx,
                dockTopPx = dockTopPx, dockClearancePx = dockClearancePx,
                dockClearanceRequiredPx = dockClearanceRequiredPx,
                navigationInsetBottomPx = navigationInsetBottomPx
            )
            menuGeometryComplete = true
            disposeMenuGeometryObservation()
            // Sync the offset chain to the layout marker being published;
            // the listener starts publishing only after this pair is out.
            menuDiagnosticLastOffsetY = scroll.scrollY
            menuDiagnosticMaxScrollY = metrics.maxScrollY
            android.util.Log.i("NQV-Menu",
                MenuScrollLayoutPolicy.DIAGNOSTIC_STATE_MARKER + "|event=" +
                    MenuScrollLayoutPolicy.DIAGNOSTIC_EVENT_LAYOUT + "|instance=" + System.identityHashCode(scroll) +
                    "|scrollY=" + scroll.scrollY + "|maxScrollY=" + metrics.maxScrollY +
                    "|viewportHeight=" + metrics.viewportHeightPx + "|contentHeight=" + metrics.contentHeightPx +
                    "|paddingLeft=" + scroll.paddingLeft + "|dockTopPx=" + dockTopPx +
                    "|scrollBottomPx=" + scrollBottomPx + "|dockClearancePx=" + dockClearancePx +
                    "|dockClearanceRequiredPx=" + dockClearanceRequiredPx +
                    "|navigationInsetBottomPx=" + navigationInsetBottomPx
            )
            android.util.Log.i("NQV-Menu",
                MenuScrollLayoutPolicy.DIAGNOSTIC_GEOMETRY_MARKER + "|windowHeight=" + windowHeight +
                    "|instance=" + System.identityHashCode(scroll) + "|sheetHeight=" + sheetHeight +
                    "|scrollHeight=" + scrollHeight + "|viewportHeight=" + metrics.viewportHeightPx +
                    "|contentHeight=" + metrics.contentHeightPx + "|scrollRange=" + metrics.maxScrollY +
                    "|bottomClearanceDp=" + bottomClearanceDp + "|shareExists=" + (shareView != null) +
                    "|shareBottom=" + (shareBottom ?: -1) + "|shareReachable=" + shareReachable +
                    "|finalActionBottom=" + (finalActionBottom ?: -1) + "|finalActionReachable=" + finalActionReachable +
                    "|scrollBottomPx=" + scrollBottomPx + "|dockTopPx=" + dockTopPx +
                    "|dockClearancePx=" + dockClearancePx + "|dockClearanceRequiredPx=" + dockClearanceRequiredPx +
                    "|navigationInsetBottomPx=" + navigationInsetBottomPx + "|passed=" + geometryPassed
            )
            menuDiagnosticLayoutPublished = true
            if (!geometryPassed) {
                android.util.Log.e("NQV-Menu",
                    MenuScrollLayoutPolicy.DIAGNOSTIC_GEOMETRY_INVALID_MARKER + "|shareExists=" + (shareView != null) +
                        "|instance=" + System.identityHashCode(scroll) + "|windowHeight=" + windowHeight +
                        "|sheetHeight=" + sheetHeight + "|scrollHeight=" + scrollHeight +
                        "|viewportHeight=" + metrics.viewportHeightPx + "|contentHeight=" + metrics.contentHeightPx +
                        "|scrollRange=" + metrics.maxScrollY + "|bottomClearanceDp=" + bottomClearanceDp +
                        "|shareBottom=" + (shareBottom ?: -1) + "|shareReachable=" + shareReachable +
                        "|finalActionBottom=" + (finalActionBottom ?: -1) + "|finalActionReachable=" + finalActionReachable +
                        "|scrollBottomPx=" + scrollBottomPx + "|dockTopPx=" + dockTopPx +
                        "|dockClearancePx=" + dockClearancePx + "|dockClearanceRequiredPx=" + dockClearanceRequiredPx +
                        "|navigationInsetBottomPx=" + navigationInsetBottomPx
                )
            }
        }

        // The sheet padding mutation may reach measured ScrollView bounds on the next decor traversal.
        // Re-observe the same screen-space geometry on the next UI frame, without extending
        // the one absolute deadline or accepting any movement of the fixed dock.
        menuGeometryScrollInsetRecheckScheduler = fun(
            beforeScrollBottomPx: Int,
            beforeDockTopPx: Int,
            requestedInsetPx: Int
        ) {
            if (menuGeometryComplete || !dialog.isShowing || menuGeometryScrollInsetRunnable != null) return
            val nowUptimeMs = android.os.SystemClock.uptimeMillis()
            val nextCheckUptimeMs = minOf(nowUptimeMs + 16L, menuGeometryDeadlineUptimeMs - 1L)
            if (nextCheckUptimeMs <= nowUptimeMs) return

            val scrollInsetRecheck = object : Runnable {
                override fun run() {
                    if (menuGeometryScrollInsetRunnable !== this) return
                    menuGeometryScrollInsetRunnable = null
                    if (menuGeometryComplete || !dialog.isShowing || isFinishing || isDestroyed) return

                    val afterDockLocation = IntArray(2)
                    toolbarRoot.getLocationOnScreen(afterDockLocation)
                    val afterDockTopPx = afterDockLocation[1]
                    val afterScrollLocation = IntArray(2)
                    scroll.getLocationOnScreen(afterScrollLocation)
                    val afterScrollBottomPx = afterScrollLocation[1] + scroll.height

                    if (MenuScrollLayoutPolicy.acceptsAppliedScrollBottomInset(
                            beforeScrollBottomPx, afterScrollBottomPx,
                            beforeDockTopPx, afterDockTopPx
                        )
                    ) {
                        measureMenuGeometry()
                        return
                    }

                    val observedAtUptimeMs = android.os.SystemClock.uptimeMillis()
                    if (observedAtUptimeMs >= menuGeometryDeadlineUptimeMs) return
                    if (MenuScrollLayoutPolicy.shouldRetryAppliedScrollBottomInsetObservation(
                            beforeScrollBottomPx, afterScrollBottomPx,
                            beforeDockTopPx, afterDockTopPx,
                            observedAtUptimeMs, menuGeometryDeadlineUptimeMs
                        )
                    ) {
                        menuGeometryScrollInsetRecheckScheduler?.invoke(
                            beforeScrollBottomPx, beforeDockTopPx, requestedInsetPx
                        )
                        return
                    }

                    // The existing absolute deadline callback owns terminal timeout.
                    failMenuGeometryObservation(
                        "scroll-inset-layout-stale-or-dock-moved",
                        "beforeScrollBottomPx=$beforeScrollBottomPx;afterScrollBottomPx=$afterScrollBottomPx;" +
                            "beforeDockTopPx=$beforeDockTopPx;afterDockTopPx=$afterDockTopPx;" +
                            "requestedInsetPx=$requestedInsetPx;observedAtUptimeMs=$observedAtUptimeMs"
                    )
                }
            }
            menuGeometryScrollInsetRunnable = scrollInsetRecheck
            if (!uiHandler.postAtTime(scrollInsetRecheck, nextCheckUptimeMs)) {
                menuGeometryScrollInsetRunnable = null
            }
        }

        fun scheduleMenuGeometryMeasurement(source: String) {
            if (menuGeometryComplete || !dialog.isShowing || isFinishing || isDestroyed) return
            if (!MenuScrollLayoutPolicy.shouldBeginInitialGeometryObservation(menuGeometryAnimationStarted)) return
            beginMenuGeometryObservation()
            if (menuGeometrySettleRunnable != null) return
            val settle = object : Runnable {
                override fun run() {
                    if (menuGeometrySettleRunnable !== this) return
                    if (menuGeometryComplete || !dialog.isShowing || isFinishing || isDestroyed) {
                        menuGeometrySettleRunnable = null
                        return
                    }
                    val now = android.os.SystemClock.uptimeMillis()
                    val elapsedMs = (now - menuGeometryStartedAtUptimeMs).coerceAtLeast(0L)
                    val layoutRequested = menuDialogDecor?.isLayoutRequested == true ||
                        sheet.isLayoutRequested || scroll.isLayoutRequested || content.isLayoutRequested ||
                        (::toolbarRoot.isInitialized && toolbarRoot.isLayoutRequested)
                    val layoutReady = menuDialogDecor?.isLaidOut == true && !layoutRequested &&
                        sheet.isLaidOut && scroll.isLaidOut && toolbarRoot.isLaidOut &&
                        scroll.width > 0 && scroll.height > 0 && content.width > 0 && content.height > 0
                    val animationLayoutReady = MenuScrollLayoutPolicy.canMeasureInitialGeometry(
                        layoutReady = layoutReady,
                        animationStarted = menuGeometryAnimationStarted,
                        animationFinished = menuGeometryAnimationFinished
                    )
                    // Compare real screen-space bounds only after Animator completion and completed layout traversal.
                    val currentLayoutSignature = if (animationLayoutReady) {
                        val decorLocation = IntArray(2)
                        val sheetLocation = IntArray(2)
                        val scrollLocation = IntArray(2)
                        val dockLocation = IntArray(2)
                        menuDialogDecor?.getLocationOnScreen(decorLocation)
                        sheet.getLocationOnScreen(sheetLocation)
                        scroll.getLocationOnScreen(scrollLocation)
                        val dockTop = if (::toolbarRoot.isInitialized && toolbarRoot.isShown) {
                            toolbarRoot.getLocationOnScreen(dockLocation)
                            dockLocation[1]
                        } else -1
                        listOf(
                            decorLocation[0], decorLocation[1], menuDialogDecor?.width ?: 0,
                            menuDialogDecor?.height ?: 0, sheetLocation[0], sheetLocation[1],
                            sheet.width, sheet.height, scrollLocation[0], scrollLocation[1],
                            scroll.width, scroll.height, content.width, content.height, scroll.scrollY, dockTop
                        ).joinToString("|")
                    } else null
                    val layoutStable = MenuScrollLayoutPolicy.hasStableInitialGeometry(
                        previousSignature = menuGeometryPreviousStableLayoutSignature,
                        currentSignature = currentLayoutSignature,
                        stableSamples = menuGeometryStableLayoutSamples
                    )
                    if (currentLayoutSignature != null &&
                        currentLayoutSignature == menuGeometryPreviousStableLayoutSignature
                    ) {
                        menuGeometryStableLayoutSamples += 1
                    } else {
                        menuGeometryPreviousStableLayoutSignature = currentLayoutSignature
                        menuGeometryStableLayoutSamples = if (currentLayoutSignature == null) 0 else 1
                    }
                    if (currentLayoutSignature != null) {
                        android.util.Log.d(
                            "NQV-Menu",
                            "MENU_LAYOUT_SAMPLE|source=$source|elapsedMs=$elapsedMs|" +
                                "layoutReady=$layoutReady|animationFinished=$menuGeometryAnimationFinished|" +
                                "layoutStable=$layoutStable|stableSamples=$menuGeometryStableLayoutSamples|" +
                                "signatureHash=${currentLayoutSignature.hashCode()}"
                        )
                    }
                    val measurementReady = animationLayoutReady && layoutStable
                    if (now >= menuGeometryDeadlineUptimeMs) {
                        menuGeometrySettleRunnable = null
                        failMenuGeometryObservation(
                            "initial-layout-settle-deadline-exceeded",
                            menuGeometryObservationState(source) +
                                ";layoutStable=$layoutStable;stableSamples=$menuGeometryStableLayoutSamples;" +
                                "corrections=$menuGeometryCorrectionCount;elapsedMs=$elapsedMs;deadlineMs=" +
                                MenuScrollLayoutPolicy.WINDOW_LAYOUT_DEADLINE_MS
                        )
                        return
                    }
                    if (!measurementReady) {
                        if (!MenuScrollLayoutPolicy.shouldRetryInitialGeometrySettle(
                                nowUptimeMs = now,
                                deadlineUptimeMs = menuGeometryDeadlineUptimeMs,
                                measurementReady = measurementReady
                            )
                        ) {
                            menuGeometrySettleRunnable = null
                            failMenuGeometryObservation(
                                "initial-layout-settle-deadline-exceeded",
                                menuGeometryObservationState(source) +
                                    ";layoutStable=$layoutStable;stableSamples=$menuGeometryStableLayoutSamples;" +
                                    "corrections=$menuGeometryCorrectionCount;elapsedMs=$elapsedMs;deadlineMs=" +
                                    MenuScrollLayoutPolicy.WINDOW_LAYOUT_DEADLINE_MS
                            )
                            return
                        }
                        // Use the View frame queue so each stability sample follows actual frame cadence.
                    // The absolute 1,500ms uptime deadline remains unchanged and independently enforced.
                    scroll.postOnAnimation(this)
                        return
                    }
                    menuGeometrySettleRunnable = null
                    android.util.Log.d(
                        "NQV-Menu",
                        "MENU_LAYOUT_MEASUREMENT_TRIGGER|source=$source|instance=" +
                            System.identityHashCode(scroll) + "|layoutStable=$layoutStable|stableSamples=" +
                            menuGeometryStableLayoutSamples
                    )
                    // The animation completion helper requested layout. Keep this verified tree intact for measurement.
                    measureMenuGeometry()
                }
            }
            menuGeometrySettleRunnable = settle
            uiHandler.post(settle)
        }

        // Explicit Animator terminal callbacks handle both natural completion and cancellation.
        // Avoid View-owned completion actions that can be skipped during transient window reparenting.
        val completeMenuGeometryAnimation: (String) -> Unit = { source ->
            if (!menuGeometryComplete && dialog.isShowing && !menuGeometryAnimationFinished) {
                sheet.alpha = 1f
                sheet.translationY = 0f
                menuGeometryAnimationFinished = true
                scroll.requestLayout()
                val pendingSettle = menuGeometrySettleRunnable
                if (MenuScrollLayoutPolicy.shouldPrioritizeInitialGeometrySettle(
                        animationFinished = menuGeometryAnimationFinished,
                        settleRunnablePending = pendingSettle != null
                    )
                ) {
                    scroll.removeCallbacks(pendingSettle!!)
                    uiHandler.removeCallbacks(pendingSettle!!)
                    menuGeometrySettleRunnable = null
                }
                scheduleMenuGeometryMeasurement(source)
            }
        }

        if (menuDialogDecor == null) {
            failMenuGeometryObservation("initial-dialog-decor-unavailable", "dialog-showed-without-decor")
            return
        }
        fun prepareMenuWindowPlacement() {
            if (
                menuGeometryComplete || !dialog.isShowing || isFinishing || isDestroyed ||
                menuGeometryPlacementPrepared || menuGeometryPlacementPending
            ) return
            val decor = menuDialogDecor
            val menuWindow = dialog.window
            if (decor == null || menuWindow == null) {
                failMenuGeometryObservation("window-placement-owner-unavailable",
                    "dialogDecor=${decor != null};window=${menuWindow != null}")
                return
            }
            val layoutRequested = decor.isLayoutRequested || sheet.isLayoutRequested ||
                scroll.isLayoutRequested || content.isLayoutRequested || toolbarRoot.isLayoutRequested
            if (
                !decor.isLaidOut || !sheet.isLaidOut || !scroll.isLaidOut ||
                !toolbarRoot.isLaidOut || layoutRequested ||
                scroll.width <= 0 || scroll.height <= 0 || toolbarRoot.height <= 0
            ) return

            val scrollLocation = IntArray(2)
            val dockLocation = IntArray(2)
            val windowLocation = IntArray(2)
            scroll.getLocationOnScreen(scrollLocation)
            toolbarRoot.getLocationOnScreen(dockLocation)
            decor.getLocationOnScreen(windowLocation)
            val beforeScrollBottomPx = scrollLocation[1] + scroll.height
            val beforeDockTopPx = dockLocation[1]
            val beforeWindowTopPx = windowLocation[1]
            val beforeWindowBottomPx = beforeWindowTopPx + decor.height
            val windowAttributes = menuWindow.attributes
            val requiredClearancePx = dp(MenuScrollLayoutPolicy.DOCK_CLEARANCE_DP)
            val minimumWindowHeightPx = sheet.paddingTop + sheet.paddingBottom +
                dp(50 + 76 + 160)
            val placement = MenuScrollLayoutPolicy.planDialogPlacementAboveDock(
                scrollBottomPx = beforeScrollBottomPx,
                dockTopPx = beforeDockTopPx,
                windowTopPx = beforeWindowTopPx,
                windowBottomPx = beforeWindowBottomPx,
                windowYOffsetPx = windowAttributes.y,
                requiredClearancePx = requiredClearancePx,
                minimumWindowHeightPx = minimumWindowHeightPx
            )
            if (placement == null) {
                failMenuGeometryObservation(
                    "window-placement-insufficient-space",
                    "scrollBottomPx=$beforeScrollBottomPx;dockTopPx=$beforeDockTopPx;" +
                        "windowTopPx=$beforeWindowTopPx;windowBottomPx=$beforeWindowBottomPx;" +
                        "windowYOffsetPx=${windowAttributes.y};minimumWindowHeightPx=$minimumWindowHeightPx"
                )
                return
            }
            if (placement.shiftUpPx == 0) {
                menuGeometryPlacementPrepared = true
                android.util.Log.i(
                    "NQV-Menu",
                    MenuScrollLayoutPolicy.DIAGNOSTIC_WINDOW_PLACEMENT_VERIFIED_MARKER +
                        "|instance=$menuGeometryInstanceId|shiftUpPx=0|scrollBottomPx=$beforeScrollBottomPx|" +
                        "dockTopPx=$beforeDockTopPx|windowTopPx=$beforeWindowTopPx|windowBottomPx=$beforeWindowBottomPx"
                )
                startMenuGeometryEntranceAnimation?.invoke()
                return
            }

            val placementObserver = decor.viewTreeObserver
            if (!placementObserver.isAlive) {
                failMenuGeometryObservation(
                    "window-placement-layout-observer-unavailable",
                    "scrollBottomPx=$beforeScrollBottomPx;dockTopPx=$beforeDockTopPx"
                )
                return
            }
            menuGeometryPlacementPending = true
            val placementListener = object : android.view.ViewTreeObserver.OnGlobalLayoutListener {
                override fun onGlobalLayout() {
                    removeMenuGeometryPlacementListener()
                    menuGeometryPlacementPending = false
                    if (menuGeometryComplete || !dialog.isShowing || isFinishing || isDestroyed) return
                    val afterScrollLocation = IntArray(2)
                    val afterDockLocation = IntArray(2)
                    val afterWindowLocation = IntArray(2)
                    scroll.getLocationOnScreen(afterScrollLocation)
                    toolbarRoot.getLocationOnScreen(afterDockLocation)
                    decor.getLocationOnScreen(afterWindowLocation)
                    val afterScrollBottomPx = afterScrollLocation[1] + scroll.height
                    val afterDockTopPx = afterDockLocation[1]
                    val afterWindowTopPx = afterWindowLocation[1]
                    val afterWindowBottomPx = afterWindowTopPx + decor.height
                    val placementPassed = MenuScrollLayoutPolicy.acceptsAppliedDialogPlacement(
                        beforeWindowTopPx = beforeWindowTopPx,
                        afterWindowTopPx = afterWindowTopPx,
                        beforeWindowBottomPx = beforeWindowBottomPx,
                        afterWindowBottomPx = afterWindowBottomPx,
                        beforeScrollBottomPx = beforeScrollBottomPx,
                        afterScrollBottomPx = afterScrollBottomPx,
                        beforeDockTopPx = beforeDockTopPx,
                        afterDockTopPx = afterDockTopPx,
                        shiftUpPx = placement.shiftUpPx,
                        requiredClearancePx = requiredClearancePx
                    )
                    if (!placementPassed) {
                        failMenuGeometryObservation(
                            "window-placement-post-layout-mismatch",
                            "shiftUpPx=${placement.shiftUpPx};beforeWindowTopPx=$beforeWindowTopPx;" +
                                "afterWindowTopPx=$afterWindowTopPx;beforeWindowBottomPx=$beforeWindowBottomPx;" +
                                "afterWindowBottomPx=$afterWindowBottomPx;beforeScrollBottomPx=$beforeScrollBottomPx;" +
                                "afterScrollBottomPx=$afterScrollBottomPx;beforeDockTopPx=$beforeDockTopPx;" +
                                "afterDockTopPx=$afterDockTopPx;requiredClearancePx=$requiredClearancePx"
                        )
                        return
                    }
                    menuGeometryPlacementPrepared = true
                    android.util.Log.i(
                        "NQV-Menu",
                        MenuScrollLayoutPolicy.DIAGNOSTIC_WINDOW_PLACEMENT_VERIFIED_MARKER +
                            "|instance=$menuGeometryInstanceId|shiftUpPx=${placement.shiftUpPx}|" +
                            "scrollBottomPx=$afterScrollBottomPx|dockTopPx=$afterDockTopPx|" +
                            "windowTopPx=$afterWindowTopPx|windowBottomPx=$afterWindowBottomPx"
                    )
                    startMenuGeometryEntranceAnimation?.invoke()
                }
            }
            menuGeometryPlacementObserver = placementObserver
            menuGeometryPlacementListener = placementListener
            placementObserver.addOnGlobalLayoutListener(placementListener)
            windowAttributes.height = placement.heightPx
            windowAttributes.y = placement.yOffsetPx
            menuWindow.attributes = windowAttributes
            android.util.Log.i(
                "NQV-Menu",
                MenuScrollLayoutPolicy.DIAGNOSTIC_WINDOW_PLACEMENT_REQUESTED_MARKER +
                    "|instance=$menuGeometryInstanceId|shiftUpPx=${placement.shiftUpPx}|" +
                    "beforeScrollBottomPx=$beforeScrollBottomPx|dockTopPx=$beforeDockTopPx|" +
                    "beforeWindowTopPx=$beforeWindowTopPx|beforeWindowBottomPx=$beforeWindowBottomPx|" +
                    "nextHeightPx=${placement.heightPx}|nextYOffsetPx=${placement.yOffsetPx}"
            )
        }

        val initialObserver = menuDialogDecor.viewTreeObserver
        if (!initialObserver.isAlive) {
            failMenuGeometryObservation("initial-dialog-layout-observer-unavailable", "decorObserverAlive=false")
            return
        }
        val initialLayoutListener = object : android.view.ViewTreeObserver.OnGlobalLayoutListener {
            override fun onGlobalLayout() {
                val layoutRequested = menuDialogDecor.isLayoutRequested || sheet.isLayoutRequested ||
                    scroll.isLayoutRequested || content.isLayoutRequested || toolbarRoot.isLayoutRequested
                if (
                    !menuDialogDecor.isLaidOut || !sheet.isLaidOut || !scroll.isLaidOut ||
                    !toolbarRoot.isLaidOut || layoutRequested ||
                    scroll.width <= 0 || scroll.height <= 0 || toolbarRoot.height <= 0
                ) return
                removeMenuGeometryPlacementListener()
                prepareMenuWindowPlacement()
                scheduleMenuGeometryMeasurement("dialog-global-layout")
            }
        }
        menuGeometryPlacementObserver = initialObserver
        menuGeometryPlacementListener = initialLayoutListener
        initialObserver.addOnGlobalLayoutListener(initialLayoutListener)

        // Dialog-open remains a non-starting hint. Animation still starts only after
        // measured window placement, and the same 1,500ms deadline starts at animation-start.
        scheduleMenuGeometryMeasurement("dialog-open")
        startMenuGeometryEntranceAnimation = entranceStart@{
            if (
                menuGeometryComplete || !dialog.isShowing || isFinishing || isDestroyed ||
                !menuGeometryPlacementPrepared || menuGeometryAnimationStarted || menuGeometryAnimationStartQueued
            ) return@entranceStart
            menuGeometryAnimationStartQueued = true
            val animationStartPosted = uiHandler.post {
                menuGeometryAnimationStartQueued = false
                if (
                    menuGeometryComplete || !dialog.isShowing || isFinishing || isDestroyed ||
                    !menuGeometryPlacementPrepared || menuGeometryAnimationStarted
                ) return@post
                menuGeometryAnimationStarted = true
                scheduleMenuGeometryMeasurement("animation-start")
                if (!supportsNativeBackdropBlur()) {
                    android.util.Log.i(
                        "NQV-Menu",
                        "MENU_LAYOUT_ANIMATION_SKIPPED|reason=renderer-capability-unavailable|instance=$menuGeometryInstanceId"
                    )
                    completeMenuGeometryAnimation("renderer-capability-final-state")
                    return@post
                }
                android.util.Log.d(
                    "NQV-Menu",
                    "MENU_LAYOUT_ANIMATION_START|instance=$menuGeometryInstanceId|queue=main-handler|" +
                        "driver=value-animator|durationMs=400"
                )
                sheet.alpha = 0f
                val entranceOffsetPx = dp(12).toFloat()
                sheet.translationY = entranceOffsetPx
                // Keep animation timing independent of the transient Dialog View attach/reparent queue.
                val entranceAnimator = android.animation.ValueAnimator.ofFloat(0f, 1f).apply {
                    duration = 400L
                    interpolator = android.view.animation.PathInterpolator(0.34f, 1.56f, 0.64f, 1f)
                    addUpdateListener { frame ->
                        val progress = frame.animatedValue as Float
                        sheet.alpha = progress
                        sheet.translationY = entranceOffsetPx * (1f - progress)
                    }
                    addListener(object : android.animation.AnimatorListenerAdapter() {
                        override fun onAnimationCancel(animation: android.animation.Animator) {
                            completeMenuGeometryAnimation("animation-cancel")
                        }
                        override fun onAnimationEnd(animation: android.animation.Animator) {
                            completeMenuGeometryAnimation("animation-end")
                        }
                    })
                }
                menuGeometryAnimatorHandle = entranceAnimator
                entranceAnimator.start()
            }
            if (!animationStartPosted) {
                menuGeometryAnimationStartQueued = false
                failMenuGeometryObservation(
                    "animation-start-main-handler-rejected",
                    "mainLooperHandlerAccepted=false;instance=$menuGeometryInstanceId"
                )
            }
        }
    }

    private fun showTabsDialog() {
        // Only the currently visible page is rendered on demand. Other cards reuse
        // their cached image captured when they were last switched away from.
        activeTab?.let(::captureTabThumbnail)
        val panel = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(14), dp(8), dp(14), dp(8))
        }
        val search = EditText(this).apply {
            hint = "Tìm tab theo tên hoặc địa chỉ"
            setSingleLine(true)
            textSize = 14f
            setTextColor(textPrimary)
            setHintTextColor(textSecondary)
            background = roundedBackground(
                if (darkGlassEnabled) Color.rgb(36, 44, 64) else Color.WHITE,
                Color.argb(200, 255, 255, 255), 14
            )
            setPadding(dp(14), 0, dp(14), 0)
            contentDescription = "Tìm tab"
            minimumHeight = dp(50)
        }
        panel.addView(search, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, dp(50)
        ))
        val scroll = ScrollView(this).apply {
            clipToPadding = false
            isFillViewport = false
        }
        val grid = GridLayout(this).apply {
            columnCount = 2
            useDefaultMargins = false
            alignmentMode = GridLayout.ALIGN_MARGINS
            setPadding(0, dp(8), 0, dp(8))
        }
        scroll.addView(grid, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.WRAP_CONTENT
        ))
        panel.addView(scroll, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, dp(440)
        ).apply { topMargin = dp(6) })

        lateinit var dialog: AlertDialog
        fun render(query: String = "") {
            grid.removeAllViews()
            val needle = query.trim().lowercase(Locale.ROOT)
            val filtered = tabs.filter {
                needle.isEmpty() || it.title.lowercase(Locale.ROOT).contains(needle) ||
                    it.url.lowercase(Locale.ROOT).contains(needle)
            }
            filtered.forEachIndexed { index, tab ->
                val displayTitle = tab.title.ifBlank { "Tab mới" }
                val card = LinearLayout(this).apply {
                    orientation = LinearLayout.VERTICAL
                    background = roundedBackground(
                        if (darkGlassEnabled) {
                            if (tab === activeTab) Color.rgb(36, 76, 66) else Color.rgb(35, 44, 65)
                        } else {
                            if (tab === activeTab) Color.rgb(237, 248, 241) else Color.WHITE
                        },
                        if (darkGlassEnabled) Color.argb(170, 255, 255, 255) else {
                            if (tab === activeTab) Color.rgb(147, 206, 166) else Color.rgb(224, 231, 226)
                        },
                        18
                    )
                    elevation = dp(2).toFloat()
                    setPadding(dp(11), dp(11), dp(11), dp(10))
                    minimumHeight = dp(184)
                    isClickable = true
                    isFocusable = true
                    contentDescription = "Chuyển đến tab $displayTitle, tab ${index + 1}"
                    setOnClickListener {
                        dialog.dismiss()
                        switchTo(tab)
                    }
                }
                val titleRow = LinearLayout(this).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                }
                val favicon = ImageView(this).apply {
                    scaleType = ImageView.ScaleType.FIT_CENTER
                    setImageBitmap(tab.webView.favicon)
                    if (tab.webView.favicon == null) setImageResource(R.drawable.ic_tab_favicon)
                    contentDescription = "Biểu tượng trang $displayTitle"
                }
                titleRow.addView(favicon, LinearLayout.LayoutParams(dp(28), dp(28)).apply {
                    marginEnd = dp(8)
                })
                val title = TextView(this).apply {
                    text = displayTitle
                    textSize = 13.5f
                    maxLines = 2
                    ellipsize = TextUtils.TruncateAt.END
                    typeface = Typeface.create("sans-serif-medium", Typeface.BOLD)
                    setTextColor(if (darkGlassEnabled) Color.rgb(245, 248, 255) else Color.rgb(38, 54, 44))
                    includeFontPadding = false
                }
                titleRow.addView(title, LinearLayout.LayoutParams(0, dp(40), 1f))
                val badge = TextView(this).apply {
                    text = when {
                        tab === activeTab && tab.privateMode -> "ĐANG XEM · RIÊNG TƯ"
                        tab === activeTab -> "ĐANG XEM"
                        tab.privateMode -> "RIÊNG TƯ"
                        else -> "TAB ${index + 1}"
                    }
                    textSize = 10f
                    letterSpacing = 0.035f
                    setTextColor(if (tab.privateMode) Color.rgb(60, 205, 145) else textSecondary)
                    setPadding(0, dp(7), 0, dp(4))
                }
                val url = TextView(this).apply {
                    text = tab.url
                    textSize = 11.5f
                    maxLines = 2
                    minHeight = dp(38)
                    ellipsize = TextUtils.TruncateAt.MIDDLE
                    setTextColor(textSecondary)
                }
                val actions = LinearLayout(this).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER_VERTICAL
                }
                actions.addView(actionText("Mở", true).apply {
                    contentDescription = "Mở tab $displayTitle"
                    setOnClickListener {
                        dialog.dismiss()
                        switchTo(tab)
                    }
                }, LinearLayout.LayoutParams(0, dp(48), 1f))
                actions.addView(actionText("×", false).apply {
                    textSize = 22f
                    contentDescription = "Đóng tab $displayTitle"
                    setOnClickListener {
                        closeTab(tab)
                        render(search.text?.toString().orEmpty())
                    }
                }, LinearLayout.LayoutParams(dp(48), dp(48)).apply {
                    marginStart = dp(8)
                })
                card.addView(titleRow)
                val preview = ImageView(this).apply {
                    scaleType = ImageView.ScaleType.CENTER_CROP
                    background = roundedBackground(Color.rgb(242, 246, 243), Color.rgb(226, 233, 228), 12)
                    outlineProvider = object : ViewOutlineProvider() {
                        override fun getOutline(view: View, outline: android.graphics.Outline) {
                            outline.setRoundRect(0, 0, view.width, view.height, dp(12).toFloat())
                        }
                    }
                    clipToOutline = true
                    setImageBitmap(tab.thumbnail)
                    if (tab.thumbnail == null) {
                        setImageResource(R.drawable.ic_tab_favicon)
                        scaleType = ImageView.ScaleType.CENTER_INSIDE
                        setBackgroundColor(if (darkGlassEnabled) Color.rgb(25, 35, 54) else Color.rgb(241, 245, 242))
                    }
                    contentDescription = if (tab.thumbnail != null) "Ảnh xem trước tab $displayTitle" else "Chưa có ảnh xem trước tab $displayTitle"
                }
                card.addView(preview, LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT, dp(96)
                ).apply { topMargin = dp(7) })
                card.addView(badge)
                card.addView(url)
                card.addView(actions, LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT, dp(48)
                ).apply { topMargin = dp(7) })

                val params = GridLayout.LayoutParams().apply {
                    width = 0
                    height = GridLayout.LayoutParams.WRAP_CONTENT
                    columnSpec = GridLayout.spec(GridLayout.UNDEFINED, 1f)
                    setMargins(dp(5), dp(5), dp(5), dp(5))
                }
                grid.addView(card, params)
            }
            if (filtered.isEmpty()) {
                grid.addView(TextView(this).apply {
                    text = "Không tìm thấy tab phù hợp."
                    textSize = 13f
                    setTextColor(textSecondary)
                    setPadding(dp(12), dp(24), dp(12), dp(24))
                }, GridLayout.LayoutParams().apply { columnSpec = GridLayout.spec(0, 2) })
            }
            NqvLiquidTouchStyler.install(grid, nativeSurfaceLimit = 6)
        }
        search.addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) = Unit
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) =
                render(s?.toString().orEmpty())
            override fun afterTextChanged(s: Editable?) = Unit
        })
        render()
        panel.background = glassBackground(26f, true)
        dialog = AlertDialog.Builder(this)
            .setTitle("Tab đã mở · ${tabs.size}")
            .setView(panel)
            .setPositiveButton("＋ Thẻ mới") { _, _ -> createTab() }
            .setNegativeButton("Xong", null)
            .create()
        trackAcceptanceDialog(dialog, "tabs")
        dialog.show()
        applyGlassWindow(dialog)
        dialog.getButton(AlertDialog.BUTTON_POSITIVE)?.minHeight = dp(48)
        dialog.getButton(AlertDialog.BUTTON_NEGATIVE)?.minHeight = dp(48)
    }

    private fun closeTab(tab: BrowserTab) {
        val wasActive = activeTab === tab
        if (!tabs.remove(tab)) return
        if (mediaPlaybackTab === tab) {
            mediaPlaybackTab = null
            mediaRecoveryGate.endSession(tab.id)
            mediaServiceActive = false
            MediaPlaybackService.stop(this)
        }
        webContainer.removeView(tab.webView)
        runCatching {
            tab.webView.stopLoading()
            tab.webView.loadUrl("about:blank")
            tab.webView.clearHistory()
            tab.webView.removeAllViews()
            tab.webView.destroy()
        }
        if (tabs.isEmpty()) {
            createTab()
        } else if (wasActive) {
            switchTo(tabs.last())
        }
        updateHeader()
        // Publish the closed tab's live-identity removal (tab count/active
        // tab) even when closing a non-active tab from the grid, where no
        // switch/page event follows to refresh the snapshot cache.
        scheduleNavigationAcceptanceSnapshotCacheRefresh("tab-closed")
    }

    private fun closeActiveTab() {
        activeTab?.let { closeTab(it) }
    }

    private fun showHistory() {
        if (privateMode) {
            showGlassDialog(AlertDialog.Builder(this)
                .setTitle("Lịch sử duyệt web")
                .setMessage("Lịch sử không được lưu trong phiên riêng tư. Các trang bạn xem ở cửa sổ ẩn danh sẽ không xuất hiện trong lịch sử thường.")
                .setPositiveButton("Đã hiểu", null))
            return
        }
        val pages = readSavedPages("history")
        android.util.Log.i("NQV-History", "OPEN count=${pages.size}")
        showSavedPagesDialog("Lịch sử duyệt web", pages, allowRemove = false, clearHistory = true)
    }

    private fun showBookmarks() {
        showSavedPagesDialog("Dấu trang", BookmarkStore.all(this), allowRemove = true, clearHistory = false)
    }

    private fun showSavedPagesDialog(
        title: String,
        pages: List<SavedPage>,
        allowRemove: Boolean,
        clearHistory: Boolean
    ) {
        val content = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(12), dp(8), dp(12), dp(8))
        }
        val scroll = ScrollView(this)
        val list = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        scroll.addView(list, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.WRAP_CONTENT
        ))
        lateinit var dialog: AlertDialog
        if (pages.isEmpty()) {
            list.addView(TextView(this).apply {
                text = if (allowRemove) "Bạn chưa lưu dấu trang nào." else "Chưa có trang web nào trong lịch sử."
                textSize = 14f
                setTextColor(textSecondary)
                gravity = Gravity.CENTER
                setPadding(dp(20), dp(32), dp(20), dp(32))
            })
        } else {
            pages.forEach { page ->
                val card = LinearLayout(this).apply {
                    orientation = LinearLayout.VERTICAL
                    background = dialogGlassBackground(16f)
                    setPadding(dp(14), dp(12), dp(14), dp(12))
                    isClickable = true
                    isFocusable = true
                    setOnClickListener {
                        dialog.dismiss()
                        navigate(page.url)
                    }
                }
                val pageTitle = TextView(this).apply {
                    text = page.title.ifBlank { safeHost(page.url) }
                    textSize = 14f
                    maxLines = 2
                    ellipsize = TextUtils.TruncateAt.END
                    typeface = Typeface.create("sans-serif-medium", Typeface.BOLD)
                    setTextColor(textPrimary)
                }
                val pageUrl = TextView(this).apply {
                    text = page.url
                    textSize = 12f
                    maxLines = 1
                    ellipsize = TextUtils.TruncateAt.MIDDLE
                    setTextColor(textSecondary)
                    setPadding(0, dp(5), 0, dp(3))
                }
                val meta = TextView(this).apply {
                    val stamp = if (page.visitedAt > 0L) {
                        SimpleDateFormat("dd/MM/yyyy · HH:mm", Locale.getDefault()).format(Date(page.visitedAt))
                    } else safeHost(page.url)
                    text = stamp
                    textSize = 11f
                    setTextColor(textSecondary)
                }
                card.addView(pageTitle)
                card.addView(pageUrl)
                card.addView(meta)
                if (allowRemove) {
                    card.addView(actionText("Bỏ dấu trang", false).apply {
                        setOnClickListener {
                            BookmarkStore.remove(this@MainActivity, page.url)
                            dialog.dismiss()
                            showBookmarks()
                        }
                    }, LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, dp(48)).apply {
                        topMargin = dp(7)
                    })
                }
                list.addView(card, LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply { bottomMargin = dp(7) })
            }
        }
        content.background = dialogGlassBackground(24f)
        content.addView(scroll, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, dp(430)
        ))
        val builder = AlertDialog.Builder(this)
            .setTitle(title)
            .setView(content)
            .setNegativeButton("Đóng", null)
        if (clearHistory) {
            builder.setPositiveButton("Xóa lịch sử") { _, _ ->
                prefs.edit().remove("history").apply()
                showToast("Đã xóa lịch sử duyệt web.")
            }
        }
        dialog = builder.create()
        trackAcceptanceDialog(dialog, if (allowRemove) "bookmarks" else "history")
        dialog.show()
        applyGlassWindow(dialog, dimAmount = 0.46f)
    }

    private fun showDownloads() {
        val panel = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = dialogGlassBackground(24f)
            setPadding(dp(12), dp(10), dp(12), dp(10))
        }
        val scroll = ScrollView(this)
        val list = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        scroll.addView(list, FrameLayout.LayoutParams(-1, -2))
        val manager = getSystemService(Context.DOWNLOAD_SERVICE) as DownloadManager
        val statuses = DownloadManager.STATUS_PENDING or DownloadManager.STATUS_RUNNING or
            DownloadManager.STATUS_PAUSED or DownloadManager.STATUS_SUCCESSFUL or DownloadManager.STATUS_FAILED
        val cursor = runCatching { manager.query(DownloadManager.Query().setFilterByStatus(statuses)) }.getOrNull()
        var downloadCount = 0
        cursor?.use { rows ->
            val idCol = rows.getColumnIndex(DownloadManager.COLUMN_ID)
            val titleCol = rows.getColumnIndex(DownloadManager.COLUMN_TITLE)
            val statusCol = rows.getColumnIndex(DownloadManager.COLUMN_STATUS)
            val totalCol = rows.getColumnIndex(DownloadManager.COLUMN_TOTAL_SIZE_BYTES)
            val doneCol = rows.getColumnIndex(DownloadManager.COLUMN_BYTES_DOWNLOADED_SO_FAR)
            while (rows.moveToNext()) {
                downloadCount++
                val id = if (idCol >= 0) rows.getLong(idCol) else -1L
                val title = if (titleCol >= 0) rows.getString(titleCol).orEmpty() else "Tệp đã tải"
                val status = if (statusCol >= 0) rows.getInt(statusCol) else DownloadManager.STATUS_FAILED
                val total = if (totalCol >= 0) rows.getLong(totalCol) else -1L
                val done = if (doneCol >= 0) rows.getLong(doneCol) else 0L
                val state = when (status) {
                    DownloadManager.STATUS_SUCCESSFUL -> "Đã tải xong"
                    DownloadManager.STATUS_RUNNING -> "Đang tải"
                    DownloadManager.STATUS_PENDING -> "Đang chờ"
                    DownloadManager.STATUS_PAUSED -> "Đang tạm dừng"
                    else -> "Tải xuống thất bại"
                }
                val card = LinearLayout(this).apply {
                    orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL
                    background = dialogGlassBackground(18f)
                    setPadding(dp(12), dp(11), dp(12), dp(11))
                }
                card.addView(ImageView(this).apply {
                    setImageResource(R.drawable.ic_menu_download)
                    imageTintList = android.content.res.ColorStateList.valueOf(accent)
                    contentDescription = "Biểu tượng tệp tải xuống"
                }, LinearLayout.LayoutParams(dp(26), dp(26)).apply { marginEnd = dp(11) })
                val detail = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
                detail.addView(TextView(this).apply {
                    text = title.ifBlank { "Tệp tải xuống" }; textSize = 14f
                    typeface = Typeface.create("sans-serif-medium", Typeface.BOLD)
                    setTextColor(textPrimary); maxLines = 2; ellipsize = TextUtils.TruncateAt.END
                })
                detail.addView(TextView(this).apply {
                    text = if (total > 0L) "$state  ·  $done / $total byte" else state
                    textSize = 12f; setTextColor(textSecondary); setPadding(0, dp(4), 0, 0)
                })
                card.addView(detail, LinearLayout.LayoutParams(0, -2, 1f))
                card.contentDescription = "$title · $state"
                if (status == DownloadManager.STATUS_SUCCESSFUL) {
                    card.isClickable = true
                    card.setOnClickListener {
                        val uri = manager.getUriForDownloadedFile(id)
                        if (uri != null) runCatching {
                            startActivity(Intent(Intent.ACTION_VIEW).setDataAndType(uri, "*/*")
                                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION))
                        }.onFailure { showToast("Không tìm thấy ứng dụng mở tệp này.") }
                    }
                }
                list.addView(card, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(8) })
            }
        }
        if (downloadCount == 0) list.addView(TextView(this).apply {
            text = "Chưa có tệp tải xuống. Các tệp mới sẽ xuất hiện tại đây sau khi tải hoàn tất hoặc đang chờ."
            textSize = 14f; setTextColor(textSecondary); gravity = Gravity.CENTER
            setPadding(dp(18), dp(30), dp(18), dp(30))
        })
        panel.addView(scroll, LinearLayout.LayoutParams(-1, dp(340)))
        showGlassDialog(AlertDialog.Builder(this).setTitle("Tải xuống").setView(panel)
            .setPositiveButton("Mở danh sách tải xuống") { _, _ ->
                runCatching { startActivity(Intent(DownloadManager.ACTION_VIEW_DOWNLOADS)) }
            }
            .setNegativeButton("Đóng", null), dimAmount = 0.46f)
    }

    private fun dockPageIsVisible(): Boolean =
        ::dockPageHost.isInitialized && dockPageHost.visibility == View.VISIBLE

    /** Only a focused child can own dock-page focus; the host is passive. */
    private fun dockPageFocusedDescendant(): View? {
        if (!dockPageIsVisible() || !dockPageHost.isShown) return null
        val focused = dockPageHost.findFocus() ?: return null
        return focused.takeIf { it !== dockPageHost && it.isFocused }
    }


    private fun isDockPageDescendant(view: View): Boolean {
        var parent: android.view.ViewParent? = view.parent
        while (parent is View) {
            if (parent === dockPageHost) return true
            parent = parent.parent
        }
        return false
    }

    /**
     * Restore focus only to a live, focusable descendant of the passive dock-page host.
     * The saved child wins when a stacked page/modal is dismissed; a currently attached
     * focusable descendant is the fallback. DockPageHost itself is never a target.
     */
    private fun restoreDockPageDescendantFocusAfterLayout(
        reason: String,
        preferred: View? = null,
        resumeGeneration: Long = activityResumeGeneration
    ) {
        if (!dockPageIsVisible()) return
        val host = dockPageHost
        host.postOnAnimation {
            if (resumeGeneration != activityResumeGeneration ||
                !dockPageIsVisible() ||
                !host.isAttachedToWindow ||
                !host.isShown ||
                !window.decorView.hasWindowFocus() ||
                acceptanceModalDialogs.keys.any { it.isShowing } ||
                addressInput.hasFocus() ||
                omniboxSuggestionsPopup?.isShowing == true ||
                homeSuggestionsPopup?.isShowing == true
            ) {
                android.util.Log.i(
                    "NQV-NavigationState",
                    "DOCK_PAGE_FOCUS_RESTORE_DEFERRED|reason=" + reason +
                        "|resumeGeneration=" + resumeGeneration
                )
                return@postOnAnimation
            }

            val hostState = DockPageHostInteractionPolicy.HostState(
                parentIsActivityRoot = host.parent === root,
                clickable = host.isClickable,
                focusable = host.isFocusable,
                focusableInTouchMode = host.isFocusableInTouchMode,
                descendantFocusabilityAfterDescendants =
                    host.descendantFocusability == ViewGroup.FOCUS_AFTER_DESCENDANTS,
                hostItselfFocused = host.isFocused
            )
            val preferredTargets = ArrayList<View>()
            val interactiveTargets = ArrayList<View>()
            val containerTargets = ArrayList<View>()

            fun collectTargets(view: View) {
                if (view !== host &&
                    view.isAttachedToWindow &&
                    view.isShown &&
                    view.visibility == View.VISIBLE &&
                    view.isEnabled &&
                    view.isFocusable &&
                    view.isFocusableInTouchMode
                ) {
                    if (view.isClickable || view.isLongClickable) {
                        interactiveTargets += view
                    } else {
                        containerTargets += view
                    }
                }
                if (view is ViewGroup) {
                    for (index in 0 until view.childCount) {
                        collectTargets(view.getChildAt(index))
                    }
                }
            }

            if (preferred != null && isDockPageDescendant(preferred)) {
                preferredTargets += preferred
            }
            for (index in 0 until host.childCount) {
                collectTargets(host.getChildAt(index))
            }

            val orderedTargets = ArrayList<View>()
            orderedTargets.addAll(preferredTargets)
            orderedTargets.addAll(interactiveTargets)
            orderedTargets.addAll(containerTargets)
            val identityToView = LinkedHashMap<Long, View>()
            val candidateStates = ArrayList<DockPageHostInteractionPolicy.FocusRestoreCandidate>()
            orderedTargets.forEach { candidate ->
                val identity = (System.identityHashCode(candidate).toLong() and 0xffffffffL)
                    .coerceAtLeast(1L)
                if (!identityToView.containsKey(identity)) {
                    identityToView[identity] = candidate
                    candidateStates += DockPageHostInteractionPolicy.FocusRestoreCandidate(
                        identity = identity,
                        isHost = candidate === host,
                        descendantOfHost = isDockPageDescendant(candidate),
                        attachedToHost = candidate.isAttachedToWindow,
                        visible = candidate.isShown && candidate.visibility == View.VISIBLE,
                        enabled = candidate.isEnabled,
                        focusable = candidate.isFocusable,
                        focusableInTouchMode = candidate.isFocusableInTouchMode
                    )
                }
            }
            val selectedIdentity = DockPageHostInteractionPolicy.resolveFocusRestoreCandidate(
                hostState,
                candidateStates
            )
            val target = selectedIdentity?.let(identityToView::get)
            val requestAccepted = target?.let {
                it.requestFocus(View.FOCUS_DOWN) || it.requestFocusFromTouch()
            } == true
            val focused = dockPageFocusedDescendant()
            val focusRestored = focused != null &&
                focused !== host &&
                isDockPageDescendant(focused)
            val selectedIdentityForLog = selectedIdentity ?: 0L
            val focusedIdentityForLog = focused?.let {
                (System.identityHashCode(it).toLong() and 0xffffffffL).coerceAtLeast(1L)
            } ?: 0L

            android.util.Log.i(
                "NQV-NavigationState",
                "DOCK_PAGE_FOCUS_RESTORE|reason=" + reason +
                    "|target=" + (target?.javaClass?.simpleName.orEmpty()) +
                    "|targetInstance=" + selectedIdentityForLog +
                    "|requestAccepted=" + requestAccepted +
                    "|focusedDescendant=" + (focused?.javaClass?.simpleName.orEmpty()) +
                    "|focusedInstance=" + focusedIdentityForLog +
                    "|hostOwnsFocus=" + host.isFocused +
                    "|restored=" + focusRestored
            )
            if (focusRestored) {
                scheduleNavigationAcceptanceSnapshotCacheRefreshAfterFocus(
                    "dock-page-focus-restored-" + reason,
                    resumeGeneration,
                    advanceUiStateRevision = false,
                    publishPendingReadiness = false
                )
            } else {
                android.util.Log.e(
                    "NQV-NavigationState",
                    "DOCK_PAGE_FOCUS_RESTORE_FAILED|reason=" + reason +
                        "|hostOwnsFocus=" + host.isFocused
                )
                scheduleNavigationAcceptanceSnapshotCacheRefresh(
                    "dock-page-focus-restore-failed-" + reason
                )
            }
        }
    }

    /**
     * Native backdrop material for full-screen dock pages. A separate LiquidGlassView
     * owns only the surface pixels; all real text, scrolling and controls stay in the
     * original child tree above it. API 31/32 use RenderEffect GPU blur, API 33+ uses
     * the SDF/AGSL lens. Emulator/unsupported devices retain the translucent drawable.
     */
    private fun createDockPageGlassHost(surface: View): View {
        if (!supportsNativeBackdropBlur()) return surface

        val glass = runCatching {
            com.example.liquidglass.LiquidGlassView(this).apply {
                useShaderPipeline = Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU
                useHardwareBlurWhenPossible = true
                enableBackdropBlur = true
                material = com.example.liquidglass.GlassMaterial.REGULAR
                blurAmount = 0.42f
                saturation = 165f
                blurMethod = com.example.liquidglass.BlurMethod.SMART
                enableChromaticAberration = false
                enableChromaticDispersion = false
                enableEdgeHighlight = true
                edgeHighlightOpacity = 86f
                edgeHighlightBorderWidth = 1.2f
                enableSensorHighlight = false
                enableAdaptiveTint = Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU
                enableDynamicBackground = true
                cornerRadius = dp(28).toFloat()
                bevelWidth = dp(7).toFloat()
                refractionHeight = dp(14).toFloat()
                refractionFalloff = 1.8f
                glassTint = if (darkGlassEnabled) {
                    Color.argb(26, 47, 62, 91)
                } else {
                    Color.argb(22, 255, 255, 255)
                }
                globalDownsampleFactor = 0.68f
                backdropSource = webContainer
                isClickable = false
                isFocusable = false
                importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
                clipChildren = true
                clipToPadding = false
                clipToOutline = true
                outlineProvider = object : ViewOutlineProvider() {
                    override fun getOutline(view: View, outline: android.graphics.Outline) {
                        outline.setRoundRect(0, 0, view.width, view.height, dp(28).toFloat())
                    }
                }
                setBackgroundColor(Color.TRANSPARENT)
            }
        }.getOrElse { error ->
            android.util.Log.w("NQV-Glass", "DOCK_PAGE_LENS_FALLBACK|reason=construct-failed", error)
            return surface
        }

        surface.background = android.graphics.drawable.ColorDrawable(Color.TRANSPARENT)
        glass.addView(
            surface,
            FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT
            )
        )
        glass.elevation = dp(2).toFloat()
        android.util.Log.i(
            "NQV-Glass",
            "DOCK_PAGE_LENS_READY|renderer=" +
                (if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) "QWEA_SDF_AGSL" else "QWEA_GPU_RENDEREFFECT") +
                "|material=REGULAR|blurAmount=0.42|source=webContainer"
        )
        return glass
    }

    private fun showDockPage(title: String, content: View, accessibilityLabel: String) {
        if (!::dockPageHost.isInitialized || !::toolbarRoot.isInitialized) return
        if (!browserChromeVisible) setBrowserFullscreen(false)
        if (dockPageIsVisible() && dockPageTitle != title) {
            val existingSurface = dockPageHost.getChildAt(0)
            if (existingSurface != null) {
                dockPageStack.add(
                    DockPageEntry(
                        existingSurface,
                        dockPageTitle.orEmpty(),
                        dockPageHost.contentDescription,
                        dockPageFocusedDescendant()
                    )
                )
            }
        }
        dockPageTitle = title
        dockPageHost.removeAllViews()
        dockPageHost.background = NqvMeshBackdropDrawable(darkGlassEnabled)
        dockPageHost.contentDescription = accessibilityLabel
        dockPageHost.setPadding(dp(14), maxOf(statusBarHeightPx + dp(8), dp(24)), dp(14), dp(9))

        val surface = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = solidGlassSurface(28f)
            setPadding(dp(14), dp(10), dp(14), dp(8))
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_YES
            contentDescription = accessibilityLabel
        }
        val header = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            minimumHeight = dp(54)
        }
        header.addView(TextView(this).apply {
            text = title
            textSize = 20f
            typeface = Typeface.create("sans-serif-medium", Typeface.BOLD)
            setTextColor(textPrimary)
            includeFontPadding = false
            gravity = Gravity.CENTER_VERTICAL
            contentDescription = title
        }, LinearLayout.LayoutParams(0, dp(54), 1f))
        header.addView(TextView(this).apply {
            text = "×"
            textSize = 26f
            gravity = Gravity.CENTER
            setTextColor(textSecondary)
            background = glassBackground(22f, false)
            minimumWidth = dp(48)
            minimumHeight = dp(48)
            contentDescription = "Xong"
            isClickable = true
            isFocusable = true
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_YES
            setOnClickListener { closeDockPage() }
        }, LinearLayout.LayoutParams(dp(48), dp(48)).apply { marginStart = dp(8) })
        surface.addView(header, LinearLayout.LayoutParams(-1, dp(54)))
        surface.descendantFocusability = ViewGroup.FOCUS_AFTER_DESCENDANTS
        // Non-ScrollView pages (for example blocked-request history) need the same
        // descendant focus route as Settings and About.
        content.isFocusable = true
        content.isFocusableInTouchMode = true
        (content as? ViewGroup)?.descendantFocusability = ViewGroup.FOCUS_AFTER_DESCENDANTS
        (content as? ScrollView)?.apply {
            isFillViewport = true
            isNestedScrollingEnabled = false
            clipToPadding = false
            isSmoothScrollingEnabled = false
            overScrollMode = View.OVER_SCROLL_IF_CONTENT_SCROLLS
            isFocusable = true
            isFocusableInTouchMode = true
            descendantFocusability = ViewGroup.FOCUS_AFTER_DESCENDANTS
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_YES
        }
        surface.addView(content, LinearLayout.LayoutParams(-1, 0, 1f))
        val pageSurface = createDockPageGlassHost(surface)
        (pageSurface as? ViewGroup)?.descendantFocusability = ViewGroup.FOCUS_AFTER_DESCENDANTS
        dockPageHost.addView(pageSurface, FrameLayout.LayoutParams(-1, -1))
        // Dynamic Settings/About/licence surfaces are created after root setup.
        // Apply the same touch-lens styling to their live controls on insertion.
        NqvLiquidTouchStyler.install(surface, nativeSurfaceLimit = 8)
        // Reassert the passive root-host contract on every insertion. Focus is requested
        // from the real scroll/content subtree so controls remain eligible after a tap.
        dockPageHost.isClickable = DockPageHostInteractionPolicy.HOST_CLICKABLE
        dockPageHost.isFocusable = DockPageHostInteractionPolicy.HOST_FOCUSABLE
        dockPageHost.isFocusableInTouchMode = DockPageHostInteractionPolicy.HOST_FOCUSABLE_IN_TOUCH_MODE
        dockPageHost.descendantFocusability = ViewGroup.FOCUS_AFTER_DESCENDANTS
        dockPageHost.visibility = View.VISIBLE
        content.requestFocus(View.FOCUS_DOWN)
        restoreDockPageDescendantFocusAfterLayout("dock-page-shown", content)
        android.util.Log.i(
            "NQV-NavigationState",
            "DOCK_PAGE_FOCUS_TARGET|title=${Uri.encode(title)}" +
                "|hostFocusable=${dockPageHost.isFocusable}" +
                "|hostOwnsFocus=${dockPageHost.isFocused}" +
                "|focusedDescendant=${dockPageHost.findFocus()?.javaClass?.simpleName.orEmpty()}"
        )
        browserChromeVisible = true
        toolbarRoot.visibility = View.VISIBLE
        toolbarRoot.alpha = 1f
        toolbarRoot.translationY = 0f
        dockGlassLens?.let {
            it.visibility = View.VISIBLE
            it.alpha = 1f
            it.translationY = 0f
        }
        toolbarRoot.bringToFront()
        android.util.Log.i("NQV-NavigationState", "DOCK_PAGE_SHOWN|title=${Uri.encode(title)}")
        root.invalidate()
        scheduleNavigationAcceptanceSnapshotCacheRefresh("dock-page-shown")
    }

    private fun closeDockPage(): Boolean {
        if (!dockPageIsVisible()) return false
        dockPageHost.removeAllViews()
        if (dockPageStack.isNotEmpty()) {
            val previous = dockPageStack.removeAt(dockPageStack.lastIndex)
            dockPageTitle = previous.title
            dockPageHost.contentDescription = previous.label
            dockPageHost.addView(previous.surface, FrameLayout.LayoutParams(-1, -1))
            dockPageHost.visibility = View.VISIBLE
            restoreDockPageDescendantFocusAfterLayout(
                "dock-page-stack-pop-" + previous.title,
                previous.focusedDescendant
            )
            android.util.Log.i(
                "NQV-NavigationState",
                "DOCK_PAGE_RESTORED|title=" + Uri.encode(previous.title) + "|stackDepth=" + dockPageStack.size
            )
        } else {
            dockPageHost.visibility = View.GONE
            dockPageTitle = null
            android.util.Log.i("NQV-NavigationState", "DOCK_PAGE_CLOSED")
        }
        addressInput.clearFocus()
        root.invalidate()
        if (!dockPageIsVisible()) {
            val openModal = acceptanceModalDialogs.keys.any { it.isShowing }
            val openSuggestion = omniboxSuggestionsPopup?.isShowing == true ||
                homeSuggestionsPopup?.isShowing == true
            val imeVisible = isAddressEditorImeVisible()
            val restoredWebView = activeTab?.webView
            if (!openModal && !openSuggestion && !imeVisible &&
                fullscreenCustomView == null && miniPlayer == null &&
                restoredWebView != null && restoredWebView.isAttachedToWindow &&
                restoredWebView.isShown && restoredWebView.isFocusable &&
                restoredWebView.isFocusableInTouchMode
            ) {
                val focusRequested = restoredWebView.hasFocus() ||
                    restoredWebView.requestFocus() || restoredWebView.requestFocusFromTouch()
                android.util.Log.i(
                    "NQV-NavigationState",
                    "DOCK_PAGE_CLOSE_FOCUS_RESTORE|owner=webview" +
                        "|requestAccepted=" + focusRequested +
                        "|hasFocus=" + restoredWebView.hasFocus() +
                        "|hasWindowFocus=" + restoredWebView.hasWindowFocus() +
                        "|tabId=" + activeTab?.id.orEmpty()
                )
            }
            scheduleNavigationAcceptanceSnapshotCacheRefresh("dock-page-closed")
            if (privateMode) {
                schedulePrivateNavigationSnapshotFocusRecovery(
                    "dock-page-closed", activityResumeGeneration
                )
            }
        }
        return true
    }

    private fun showSettings() {
        val panel = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = android.graphics.drawable.ColorDrawable(Color.TRANSPARENT)
            setPadding(0, 0, 0, 0)
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_YES
            contentDescription = "NQV Browser · Nội dung cài đặt"
        }
        fun addSection(label: String) {
            panel.addView(TextView(this).apply {
                text = label
                textSize = 11f
                letterSpacing = 0.055f
                typeface = Typeface.create("sans-serif-medium", Typeface.BOLD)
                setTextColor(textSecondary)
                includeFontPadding = false
                setPadding(dp(3), dp(10), dp(3), dp(4))
            }, LinearLayout.LayoutParams(-1, dp(30)).apply { topMargin = dp(5) })
        }
        fun addSwitchCard(toggle: Switch, height: Int) {
            toggle.maxLines = 2
            toggle.includeFontPadding = false
            toggle.setLineSpacing(dp(1).toFloat(), 1.0f)
            val card = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL; gravity = Gravity.CENTER_VERTICAL
                background = glassBackground(18f, false)
                setPadding(dp(14), dp(5), dp(14), dp(5))
                addView(toggle, LinearLayout.LayoutParams(-1, LinearLayout.LayoutParams.WRAP_CONTENT))
            }
            panel.addView(card, LinearLayout.LayoutParams(-1, dp(height)).apply { topMargin = dp(7) })
        }
        addSection("PHÁT NỀN VÀ ĐA PHƯƠNG TIỆN")
        val backgroundSwitch = Switch(this).apply {
            text = "Phát nền (nhạc/video khi chuyển ứng dụng hoặc tắt màn hình)"
            contentDescription = "Phát nền (nhạc/video khi chuyển ứng dụng hoặc tắt màn hình)"
            setTextColor(textPrimary)
            textSize = 14f
            minHeight = dp(52)
            isChecked = backgroundPlaybackEnabled()
            setOnCheckedChangeListener { _, checked ->
                prefs.edit().putBoolean("background_playback_enabled", checked).apply()
                // Keep autoplay gesture-gated by default; relax it only while the user
                // explicitly enables background media so notification Play can resume.
                tabs.forEach { it.webView.settings.mediaPlaybackRequiresUserGesture = !checked }
                if (!checked) {
                    mediaServiceActive = false
                    MediaPlaybackService.stop(this@MainActivity)
                    showToast("Đã tắt phát nền.")
                } else {
                    showToast("Đã bật Phát nền. Dịch vụ nền được khởi động sẵn.")
                    activeTab?.let { MediaPlaybackService.setActiveWebView(it.webView) }
                    mediaServiceActive = MediaPlaybackService.arm(this@MainActivity)
                    activeTab?.let { startMediaMonitor(it) }
                    requestMediaNotificationPermissionIfNeeded()
                }
            }
        }
        addSwitchCard(backgroundSwitch, 76)
        panel.addView(actionText("Chẩn đoán phát nền · Service / MediaSession / OriginOS", false).apply {
            setOnClickListener { showMediaPlaybackDiagnostics() }
        }, LinearLayout.LayoutParams(-1, dp(50)).apply { topMargin = dp(7) })


        addSection("GIAO DIỆN")
        val themeSwitch = Switch(this).apply {
            text = if (darkGlassEnabled) "Kính Tối" else "Kính Sáng"
            contentDescription = "Chuyển đổi Kính Sáng và Kính Tối"
            setTextColor(textPrimary); textSize = 14f; minHeight = dp(48)
            isChecked = darkGlassEnabled
            setOnCheckedChangeListener { _, checked ->
                if (darkGlassEnabled != checked) {
                    darkGlassEnabled = checked
                    prefs.edit().putBoolean("dark_glass_enabled", checked).apply()
                    applyNativeGlassTheme()
                    activeTab?.takeIf { isInternalStart(it.url) }?.let { showStartPage(it) }
                    if (dockPageIsVisible()) uiHandler.post { showSettings() }
                    showToast(if (checked) "Đã bật Kính Tối." else "Đã bật Kính Sáng.")
                }
            }
        }
        addSwitchCard(themeSwitch, 60)
        val videoToolbarSwitch = Switch(this).apply {
            text = "Thanh công cụ video: Tải video / Nghe nền / Ghim video / Phim ảnh"
            contentDescription = "Bật hoặc tắt thanh công cụ video"
            setTextColor(textPrimary); textSize = 14f; minHeight = dp(52)
            isChecked = prefs.getBoolean(
                VideoToolbarPreferencePolicy.PREFERENCE_KEY,
                VideoToolbarPreferencePolicy.DEFAULT_ENABLED
            )
            setOnCheckedChangeListener { _, checked ->
                prefs.edit().putBoolean(VideoToolbarPreferencePolicy.PREFERENCE_KEY, checked).apply()
                tabs.forEach { tab ->
                    if (checked) injectVideoToolbar(tab.webView)
                    else disableVideoToolbar(tab.webView)
                }
                showToast(if (checked) "Đã bật thanh công cụ video." else "Đã tắt thanh công cụ video.")
            }
        }
        addSwitchCard(videoToolbarSwitch, 76)
        addSection("TÌM KIẾM")
        val engineLabel = TextView(this).apply {
            text = "CÔNG CỤ TÌM KIẾM MẶC ĐỊNH"
            textSize = 12f
            setTextColor(textSecondary)
            setTypeface(null, Typeface.BOLD)
        }
        panel.addView(engineLabel)
        val currentEngine = prefs.getString("search_engine", "Google") ?: "Google"
        val engineButton = actionText("$currentEngine  ·  Thay đổi", false).apply {
            gravity = Gravity.START or Gravity.CENTER_VERTICAL
            setPadding(dp(13), 0, dp(13), 0)
            setOnClickListener { chooseSearchEngine() }
        }
        panel.addView(engineButton, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, dp(48)
        ).apply { topMargin = dp(8); bottomMargin = dp(9) })

        addSection("BẢO VỆ VÀ QUẢN LÝ QUẢNG CÁO")
        val adSwitch = Switch(this).apply {
            text = "Chặn quảng cáo và theo dõi"
            setTextColor(textPrimary)
            textSize = 15f
            minHeight = dp(48)
            isChecked = prefs.getBoolean("adblock_enabled", true)
            setOnCheckedChangeListener { _, checked ->
                prefs.edit().putBoolean("adblock_enabled", checked).apply()
                NativeAdBlockManager.setEnabled(this@MainActivity, checked)
                updateHeader()
                activeTab?.webView?.reload()
            }
        }
        addSwitchCard(adSwitch, 60)


        // Top Dynamic Island controls removed; page remains unobstructed.

        addSection("TRẢI NGHIỆM TRANG")
        val desktopSwitch = Switch(this).apply {
            text = "Luôn yêu cầu trang web cho máy tính"
            setTextColor(textPrimary)
            textSize = 14f
            minHeight = dp(52)
            isChecked = prefs.getBoolean("desktop_site", false)
            setOnCheckedChangeListener { _, checked ->
                prefs.edit().putBoolean("desktop_site", checked).apply()
                activeTab?.let { tab ->
                    tab.navigationGeneration += 1L
                    tab.lastExplicitNavigationUrl = tab.url
                    tab.webView.stopLoading()
                    applyDesktopSiteForUrl(tab.webView, tab.url)
                    tab.webView.loadUrl(tab.url)
                }
                showToast(if (checked) "Đã bật chế độ xem trang máy tính." else "Đã chuyển về chế độ xem di động.")
            }
        }
        addSwitchCard(desktopSwitch, 64)

        val translationSwitch = Switch(this).apply {
            text = "Dịch bằng Google Translate"
            setTextColor(textPrimary)
            textSize = 14f
            minHeight = dp(52)
            isChecked = prefs.getBoolean("translate_to_vietnamese", false)
            setOnCheckedChangeListener { _, checked ->
                prefs.edit().putBoolean("translate_to_vietnamese", checked).apply()
                if (checked) activeTab?.let { applyPageTranslation(it) }
                else activeTab?.let { restorePageTranslation(it) }
                showToast(if (checked) "Đang dịch bằng Google Translate trên thiết bị." else "Đã khôi phục văn bản gốc.")
            }
        }
        addSwitchCard(translationSwitch, 60)

        addSection("CÔNG CỤ VÀ TIỆN ÍCH")
        panel.addView(actionText("Cửa hàng tiện ích · Userscript cho Android", false).apply {
            setOnClickListener { showExtensionStore() }
        }, LinearLayout.LayoutParams(-1, dp(50)).apply { topMargin = dp(7) })

        val youtubeSkipSwitch = Switch(this).apply {
            text = "Tự bỏ qua quảng cáo video YouTube"
            setTextColor(textPrimary)
            textSize = 14f
            minHeight = dp(52)
            isChecked = prefs.getBoolean("youtube_ad_skip_enabled", true)
            setOnCheckedChangeListener { _, checked ->
                prefs.edit().putBoolean("youtube_ad_skip_enabled", checked).apply()
                activeTab?.let { injectYouTubeAdAssistant(it.webView, it.url) }
                showToast(if (checked) "Đã bật hỗ trợ bỏ qua quảng cáo YouTube." else "Đã tắt hỗ trợ bỏ qua quảng cáo YouTube.")
            }
        }
        addSwitchCard(youtubeSkipSwitch, 60)

        addSection("TRẠNG THÁI BỘ LỌC")
        val adblockResourceDisclosure = SettingsAdblockDisclosureContract.RESOURCE_DISCLOSURE
        val filterInfo = TextView(this).apply {
            text = if (privateMode) {
                "Engine: " + SettingsAdblockDisclosureContract.ENGINE_LABEL + " · " + SettingsAdblockDisclosureContract.ENGINE_LICENSE_LABEL + "\\n" +
                    adblockResourceDisclosure + "\\n" +
                    "Bộ lọc: " + SettingsAdblockDisclosureContract.FILTER_LICENSE_LABEL + "\\n" +
                    "Danh sách đã nạp: ${NativeAdBlockManager.loadedListCount(this@MainActivity)}\\n" +
                    "Số quy tắc: ${NativeAdBlockManager.ruleCount(this@MainActivity)}"
            } else {
                "Engine: " + SettingsAdblockDisclosureContract.ENGINE_LABEL + " · " + SettingsAdblockDisclosureContract.ENGINE_LICENSE_LABEL + "\\n" +
                    adblockResourceDisclosure + "\\n" +
                    "Cosmetic selectors từ filter lists vẫn hoạt động.\\n" +
                    "Bộ lọc: " + SettingsAdblockDisclosureContract.FILTER_LICENSE_LABEL + "\\n" +
                    "Danh sách đã nạp: ${NativeAdBlockManager.loadedListCount(this@MainActivity)}\\n" +
                    "Số quy tắc: ${NativeAdBlockManager.ruleCount(this@MainActivity)}\\n" +
                    "Lần cập nhật: ${NativeAdBlockManager.lastUpdatedText(this@MainActivity)}\\n" +
                    "Tự cập nhật hằng ngày khi có mạng; cache dùng được ngoại tuyến."
            }
            textSize = 12.5f
            setTextColor(textSecondary)
            setLineSpacing(dp(2).toFloat(), 1.0f)
            background = glassBackground(18f, false)
            setPadding(dp(14), dp(12), dp(14), dp(12))
        }
        panel.addView(filterInfo)
        panel.addView(actionText("Cập nhật danh sách lọc ngay", false).apply {
            setOnClickListener { refreshFilters() }
        }, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, dp(48)
        ).apply { topMargin = dp(7) })
        addSection("GIẤY PHÉP VÀ THÔNG TIN")
        panel.addView(actionText("Nguồn & giấy phép bên thứ ba", false).apply {
            setOnClickListener { showThirdPartyLicenses() }
        }, LinearLayout.LayoutParams(-1, dp(48)).apply { topMargin = dp(7) })
        panel.addView(TextView(this).apply {
            text = "Phiên bản $browserVersion  ·  Android 10 trở lên\n© Nông Quang Vinh"
            textSize = 12f
            setTextColor(textSecondary)
            setPadding(dp(3), dp(14), dp(3), dp(2))
        })

        // Give the large Settings surface an explicit accessibility pane/root.
        // On Android 15's UiTestAutomationBridge, a long, scrollable translucent
        // AlertDialog could otherwise intermittently return a null active root
        // even while the Activity window remained focused and responsive.
        panel.importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_YES
        panel.contentDescription = "NQV Browser · Nội dung cài đặt"
        val scroll = ScrollView(this).apply {
            isFillViewport = false
            isSmoothScrollingEnabled = false
            contentDescription = "Danh sách cài đặt NQV Browser"
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_YES
            isFocusable = true
            descendantFocusability = ViewGroup.FOCUS_AFTER_DESCENDANTS
            addView(panel)
        }
        // Keep title, scrollable preferences, and the dismiss action inside one
        // opaque glass surface. AlertDialog's native title/footer are separate windows
        // regions and allowed the page title and toolbar to bleed through around them.
        scroll.isFillViewport = true
        showDockPage("Cài đặt NQV Browser", scroll, "NQV Browser · Nội dung cài đặt")
    }

    private fun showMediaPlaybackDiagnostics() {
        val power = getSystemService(Context.POWER_SERVICE) as android.os.PowerManager
        val notifications = getSystemService(Context.NOTIFICATION_SERVICE) as android.app.NotificationManager
        val savedDiagnostics = getSharedPreferences("nqv_media_diagnostics", Context.MODE_PRIVATE)
        val latestExitDescription = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            val exit = (getSystemService(Context.ACTIVITY_SERVICE) as android.app.ActivityManager)
                .getHistoricalProcessExitReasons(packageName, 0, 3).firstOrNull()
            exit?.let {
                "reason=${it.reason}, status=${it.status}, description=${it.description}, time=${it.timestamp}"
            } ?: "Chưa có dữ liệu"
        } else "API không có trên Android 10"
        val text = buildString {
            appendLine("Phiên bản: $browserVersion")
            appendLine("Cài đặt Phát nền: " + if (backgroundPlaybackEnabled()) "BẬT" else "TẮT")
            appendLine("Service foreground: " + if (MediaPlaybackService.isForegroundActive()) "ĐANG CHẠY" else "KHÔNG CHẠY")
            appendLine("MediaSession: " + MediaPlaybackService.sessionDiagnostic())
            appendLine("Trang tự tạm dừng/kết thúc: " + if (MediaPlaybackService.isPausedByPage) "Có" else "Không")
            appendLine("Thông báo media đang hiện: " + if (MediaPlaybackService.isNotificationVisible(this@MainActivity)) "Có" else "Không")
            appendLine("WebView renderer object: " + if (Build.VERSION.SDK_INT >= 29 && activeTab?.webView?.webViewRenderProcess != null) "Có" else "Không/không quan sát được")
            val rendererTab = mediaPlaybackTab ?: activeTab
            appendLine("Renderer đã kết thúc: tổng=" + (rendererTab?.totalRendererCrashes ?: 0) +
                ", trong 60 giây=" + (rendererTab?.rendererCrashesInWindow ?: 0))
            appendLine("Lần renderer gần nhất: " + (rendererTab?.lastRendererExitSummary ?: "Chưa ghi nhận"))
            appendLine("Wake lock: " + MediaPlaybackService.wakeLockDiagnostic())
            appendLine("Thông báo được phép: " + if (notifications.areNotificationsEnabled()) "Có" else "Không")
            appendLine("Tiết kiệm pin: " + if (power.isPowerSaveMode) "ĐANG BẬT" else "Tắt")
            appendLine("Không tối ưu pin: " + if (Build.VERSION.SDK_INT >= 23 && power.isIgnoringBatteryOptimizations(packageName)) "Được miễn" else "Chưa được miễn")
            appendLine("WebView owner: " + if (mediaPlaybackTab != null) "Đã gán" else "Chưa gán")
            appendLine("Audio focus: Chromium/WebView quản lý; API công khai không cho biết owner hiện tại. NQV không gửi yêu cầu focus thứ hai.")
            appendLine("AudioPlaybackCallback (thụ động): " + MediaPlaybackService.audioPlaybackDiagnostic())
            appendLine("Sự kiện gần nhất: " + (savedDiagnostics.getString("last_event", null) ?: MediaPlaybackService.lastDiagnosticEvent()))
            appendLine("Lý do dừng gần nhất: " + (savedDiagnostics.getString("last_stop_reason", null) ?: MediaPlaybackService.lastStopReason()))
            appendLine("Trạng thái lần ghi cuối: service=" + savedDiagnostics.getBoolean("service_foreground", false) +
                ", session=" + savedDiagnostics.getBoolean("media_session_active", false) +
                ", wakeLock=" + savedDiagnostics.getBoolean("wake_lock_held", false))
            appendLine("Thời điểm cập nhật: " + savedDiagnostics.getLong("updated_at", 0L))
            appendLine("Lý do thoát tiến trình gần nhất: " + latestExitDescription)
            appendLine()
            append("Trên Vivo/OriginOS: vào Thông tin ứng dụng → Pin, cho phép chạy nền/khởi động tự động nếu hệ thống cung cấp. Tên mục có thể khác theo phiên bản OriginOS. Chẩn đoán này không thể xác nhận firmware có giữ tiến trình sau khi khóa màn hình; cần thử trên Vivo thật.")
        }
        val diagnosticPanel = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = glassBackground(20f, true)
            setPadding(dp(14), dp(12), dp(14), dp(12))
        }
        diagnosticPanel.addView(TextView(this).apply {
            this.text = text
            textSize = 12.5f
            setTextColor(textPrimary)
            setLineSpacing(dp(2).toFloat(), 1f)
            contentDescription = "Nội dung chẩn đoán phát nền"
        }, LinearLayout.LayoutParams(-1, -2))
        diagnosticPanel.addView(actionText("Mở cài đặt ứng dụng", false).apply {
            setOnClickListener {
                runCatching {
                    startActivity(Intent(android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                        Uri.parse("package:$packageName")))
                }
            }
        }, LinearLayout.LayoutParams(-1, dp(48)).apply { topMargin = dp(8) })
        val diagnosticScroll = ScrollView(this).apply {
            isFillViewport = true
            addView(diagnosticPanel)
        }
        showDockPage("Chẩn đoán phát nền", diagnosticScroll, "NQV Browser · Chẩn đoán phát nền")
    }

    private fun showThirdPartyLicenses() {
        val message = """
            THƯ VIỆN / PHỤ THUỘC ĐANG DÙNG

            QWEA0 Liquid-Glass-Android v2.0.11
            MIT · View-native AGSL lens trên Android 13+; phản ứng điểm chạm và highlight theo cảm biến.
            https://github.com/QWEA0/Liquid-Glass-Android
            LICENSES/QWEA0-Liquid-Glass-Android-MIT.txt

            AndroidX DynamicAnimation 1.0.0
            Apache-2.0 · SpringAnimation cho fallback Android 10–12 và các nút không cần GPU lens.
            https://developer.android.com/jetpack/androidx/releases/dynamicanimation
            LICENSES/Apache-2.0.txt

            adblock-rust Kotlin/JNI wrapper
            Engine: adblock-rust 0.13.2 · MPL-2.0
            Wrapper: https://github.com/mlm-games/adblock-rs-kt-wrapper

            1Hosts Lite
            MPL-2.0 · danh sách mạng cân bằng cho ads/tracker, tải từ publisher.
            https://github.com/badmojr/1Hosts

            Resource catalog adblock/resources.json
            Dữ liệu [] do NQV tự tạo; thay thế resource asset của AAR và được CI kiểm tra trong APK.
            Bộ lọc mạng và cosmetic CSS tiếp tục dùng; resource-dependent +js(...) / redirect cần tài nguyên không được đóng gói.

            NGOẠI LỆ GIẤY PHÉP — THÀNH PHẦN ĐỘC QUYỀN (KHÔNG PHẢI FOSS)

            Google ML Kit Translate 17.0.3 + Language ID 17.0.6
            SDK độc quyền của Google, theo Google SDK License Agreement và ML Kit Terms of Service. Không được phân loại là MIT/BSD/Apache/MPL/ISC hay mã nguồn mở.
            NQV chủ động công bố đây là ngoại lệ runtime độc quyền. Khi hai dependency này còn trong APK, không được quảng bá bản APK là 100% phần mềm tự do/mã nguồn mở.
            MODEL, GIẤY PHÉP VÀ QUYỀN RIÊNG TƯ
            Model dịch được tải theo yêu cầu; lần đầu cần Internet và dung lượng lưu trữ. Văn bản trang và nội dung bản dịch được xử lý trên thiết bị, không gửi lên máy chủ Google để thực hiện việc dịch.
            Theo công bố dữ liệu Android của Google, ML Kit vẫn thu thập và gửi qua HTTPS dữ liệu chẩn đoán/analytics: thông tin thiết bị (nhà sản xuất, model, phiên bản/build Android và bộ tăng tốc ML sẵn có); thông tin ứng dụng (package name, phiên bản); device/per-installation identifiers; hiệu năng/độ trễ; cấu hình API; kích thước đầu vào/đầu ra; phiên bản tính năng; loại sự kiện và mã lỗi.
            Riêng Language ID thu thập ngôn ngữ được nhận diện. Translate thu thập ngôn ngữ nguồn/đích đã cấu hình và dùng Firebase Remote Config/Firebase Installations cho chẩn đoán cấu hình từ xa. Google nêu dữ liệu thu thập được mã hóa khi truyền và không chia sẻ với bên thứ ba. Đây là telemetry, không phải gửi toàn bộ nội dung trang lên Google để dịch.
            Google Translate attribution: nút được ghi “Dịch bằng Google Translate”; sau khi dịch thành công, trang hiển thị nhãn “Powered by Google Translate” có liên kết tới https://translate.google.com/ ngay trên WebView.
            Hướng dẫn attribution: https://developers.google.com/ml-kit/language/translation/translation-terms
            Thông tin dữ liệu: https://developers.google.com/ml-kit/android-data-disclosure
            Google Translate: https://translate.google.com/
            Điều khoản SDK: https://developer.android.com/studio/terms
            Điều khoản ML Kit: https://developers.google.com/ml-kit/terms

            TUYÊN BỐ DỊCH TỰ ĐỘNG
            Bản dịch máy có thể không chính xác. NQV không bảo đảm độ chính xác, độ tin cậy hoặc tính phù hợp của bản dịch. Khi có khác biệt, hãy đối chiếu nội dung gốc.
            THIS SERVICE MAY CONTAIN TRANSLATIONS POWERED BY GOOGLE. GOOGLE DISCLAIMS ALL WARRANTIES RELATED TO THE TRANSLATIONS, EXPRESS OR IMPLIED, INCLUDING ANY WARRANTIES OF ACCURACY, RELIABILITY, AND ANY IMPLIED WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT.

            NGUỒN THAM KHẢO ĐÃ ĐÁNH GIÁ — KHÔNG SAO CHÉP MÃ

            Prismal · MIT · tham khảo spring physics / radial glow, không đóng gói.
            https://github.com/styropyr0/Prismal

            BlurView của Dimezis · Apache-2.0 · đánh giá, không đóng gói.
            https://github.com/Dimezis/BlurView

            Material Components for Android · Apache-2.0 · tham khảo View component, không đóng gói.
            https://github.com/material-components/material-components-android

            Material Symbols · Apache-2.0 · tham khảo biểu tượng, không đóng gói.
            https://github.com/google/material-design-icons

            Lucide · ISC · tham khảo bộ biểu tượng, không đóng gói.
            https://github.com/lucide-icons/lucide

            Phosphor · MIT · tham khảo bộ biểu tượng, không đóng gói.
            https://github.com/phosphor-icons/core

            CSS Liquid Glass reference · MIT · chỉ tham khảo kỹ thuật; CSS trang chủ do NQV tự viết.
            https://github.com/nikdelvin/liquid-glass

            Google Suggest được gọi qua HTTPS khi người dùng nhập; không đóng gói mã nguồn Google.
            1Hosts Lite · MPL-2.0 · https://github.com/badmojr/1Hosts
            Chỉ dùng subscription có giấy phép phù hợp chính sách dự án. Không đưa mã nguồn hoặc tài nguyên GPL vào APK.

            © Nông Quang Vinh
        """.trimIndent()
        // One TextView per paragraph: a single giant TextView exposes only its
        // first 220 snapshot characters and bounds taller than the screen, so
        // below-fold headings (e.g. the licence-exception heading) can never
        // be proven visible. Paragraph nodes keep every heading measurable.
        val licensePanel = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = glassBackground(20f, true)
            setPadding(dp(14), dp(14), dp(14), dp(14))
            contentDescription = "Nguồn và giấy phép bên thứ ba, gồm ngoại lệ độc quyền"
        }
        message.split("\n\n").forEachIndexed { index, paragraph ->
            licensePanel.addView(TextView(this).apply {
                text = paragraph
                textSize = 12.5f
                setTextColor(textPrimary)
                setLineSpacing(dp(3).toFloat(), 1f)
            }, LinearLayout.LayoutParams(-1, -2).apply {
                if (index > 0) topMargin = dp(12)
            })
        }
        val licenseScroll = ScrollView(this).apply {
            isFillViewport = true
            contentDescription = "Danh sách nguồn và giấy phép"
            addView(licensePanel)
        }
        showDockPage("Nguồn & giấy phép", licenseScroll, "NQV Browser · Nguồn và giấy phép")
    }

    private fun showAbout() {
        val panel = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(dp(20), dp(18), dp(20), dp(18))
            contentDescription = "NQV Browser · Thông tin ứng dụng"
        }
        panel.addView(ImageView(this).apply {
            setImageResource(R.drawable.nqv_logo)
            scaleType = ImageView.ScaleType.FIT_CENTER
            contentDescription = "Logo NQV Browser trong Giới thiệu"
        }, LinearLayout.LayoutParams(dp(112), dp(112)).apply { bottomMargin = dp(12) })
        panel.addView(TextView(this).apply {
            text = "NQV Browser"
            textSize = 23f
            typeface = Typeface.create("sans-serif-medium", Typeface.BOLD)
            setTextColor(textPrimary)
            gravity = Gravity.CENTER
        }, LinearLayout.LayoutParams(-1, -2))
        panel.addView(TextView(this).apply {
            text = "Trình duyệt web tiếng Việt, ưu tiên quyền riêng tư. Tính năng dịch trang dùng Google ML Kit trên thiết bị và gắn nhãn Powered by Google Translate khi có bản dịch."
            textSize = 14f
            setTextColor(textSecondary)
            gravity = Gravity.CENTER
            setLineSpacing(dp(3).toFloat(), 1.0f)
            setPadding(0, dp(7), 0, dp(4))
        }, LinearLayout.LayoutParams(-1, -2))
        panel.addView(TextView(this).apply {
            text = "Phiên bản $browserVersion\nYêu cầu Android 10 trở lên"
            textSize = 13.5f
            setTextColor(textSecondary)
            gravity = Gravity.CENTER
            setLineSpacing(dp(3).toFloat(), 1.0f)
            setPadding(0, dp(12), 0, dp(4))
        }, LinearLayout.LayoutParams(-1, -2))
        panel.addView(TextView(this).apply {
            text = "© Nông Quang Vinh"
            textSize = 14f
            typeface = Typeface.create("sans-serif-medium", Typeface.BOLD)
            setTextColor(accent)
            gravity = Gravity.CENTER
            setPadding(0, dp(8), 0, dp(12))
            contentDescription = "© Nông Quang Vinh"
        }, LinearLayout.LayoutParams(-1, -2))
        panel.addView(actionText("Nguồn & giấy phép bên thứ ba", false).apply {
            contentDescription = "Nguồn & giấy phép bên thứ ba"
            setOnClickListener { showThirdPartyLicenses() }
        }, LinearLayout.LayoutParams(-1, dp(48)).apply { topMargin = dp(8) })
        panel.background = glassBackground(24f, true)
        val scroll = ScrollView(this).apply {
            isFillViewport = true
            contentDescription = "Thông tin Giới thiệu NQV Browser"
            addView(panel)
        }
        showDockPage("Giới thiệu NQV Browser", scroll, "NQV Browser · Giới thiệu")
    }

    private fun chooseSearchEngine() {
        val engines = arrayOf("Google", "Bing", "DuckDuckGo")
        val current = prefs.getString("search_engine", "Google") ?: "Google"
        val selected = engines.indexOf(current).coerceAtLeast(0)
        showGlassDialog(AlertDialog.Builder(this)
            .setTitle("Công cụ tìm kiếm")
            .setSingleChoiceItems(engines, selected) { dialog, which ->
                prefs.edit().putString("search_engine", engines[which]).apply()
                dialog.dismiss()
                showToast("Đã chọn ${engines[which]}.")
            }
            .setNegativeButton("Hủy", null))
    }

    private fun refreshFilters() {
        showToast("Đang cập nhật danh sách lọc adblock-rust…")
        NativeAdBlockManager.refresh(this) { message ->
            showToast(message)
            updateHeader()
            activeTab?.webView?.clearCache(false)
            activeTab?.webView?.reload()
        }
    }

    private fun openPrivateMode() {
        if (privateMode) {
            createTab()
        } else {
            startActivity(
                Intent(this, PrivateActivity::class.java)
                    .addFlags(Intent.FLAG_ACTIVITY_REORDER_TO_FRONT)
            )
        }
    }

    /**
     * Moves the normal and isolated private browser activities to the foreground
     * without merging their WebView profiles or ending the private session.
     */
    private fun switchBrowsingMode() {
        val target = if (privateMode) MainActivity::class.java else PrivateActivity::class.java
        startActivity(
            Intent(this, target).addFlags(Intent.FLAG_ACTIVITY_REORDER_TO_FRONT)
        )
    }

    private fun closePrivateSession() {
        if (privateMode) {
            showToast("Đang đóng phiên ẩn danh và xóa dữ liệu phiên…")
            finish()
        } else {
            showToast("Hãy chuyển sang cửa sổ ẩn danh để đóng phiên.")
        }
    }

    private fun downloadFile(url: String, userAgent: String, contentDisposition: String, mimeType: String) {
        requireMainLooper("downloadFile/CookieManager")
        if (!url.startsWith("http://") && !url.startsWith("https://")) {
            showToast("Liên kết tải này chưa được hỗ trợ.")
            return
        }
        val requestedUri = Uri.parse(url)
        val isDebugAcceptanceDownload = isDebugAcceptanceDownload(requestedUri)
        // DownloadManager cannot consume the in-memory WebView fixture. Route only
        // this Debug-only HTTPS fixture to a stable HTTPS payload; if the platform
        // provider stalls, the packaged copy is used by MediaStore so the acceptance
        // does not need a second network request.
        val downloadUri = if (isDebugAcceptanceDownload) {
            Uri.parse(debugAcceptanceDownloadUrl)
        } else {
            requestedUri
        }
        val downloadUrl = downloadUri.toString()
        val cookieManager = CookieManager.getInstance()
        if (!privateMode) cookieManager.flush()
        val cookieHeader = cookieManager.getCookie(downloadUrl)?.takeIf { it.isNotBlank() }
        val referer = if (!isDebugAcceptanceDownload) {
            activeTab?.url?.takeIf { it.startsWith("http") }
        } else {
            null
        }
        val fileName = URLUtil.guessFileName(url, contentDisposition, mimeType)
            .take(120).ifBlank { "nqv-download" }
        val destinationName = "NQV-" + System.currentTimeMillis() + "-" + fileName
        val request = runCatching {
            DownloadManager.Request(downloadUri).apply {
                setMimeType(mimeType.ifBlank { "application/octet-stream" })
                addRequestHeader("User-Agent", userAgent.ifBlank { "NQV Browser" })
                cookieHeader?.let { addRequestHeader("Cookie", it) }
                referer?.let { addRequestHeader("Referer", it) }
                setTitle(fileName)
                setDescription("Đang tải bằng NQV Browser")
                setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
                setAllowedOverMetered(true)
                setAllowedOverRoaming(false)
                setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, destinationName)
            }
        }.getOrElse {
            android.util.Log.w(
                "NQV-DownloadManager",
                "DownloadManager request unavailable; using public Downloads fallback file=" + destinationName,
                it
            )
            startDownloadFallback(
                downloadUri, destinationName, mimeType, userAgent,
                cookieHeader, referer, isDebugAcceptanceDownload
            )
            return
        }

        val manager = getSystemService(DOWNLOAD_SERVICE) as? DownloadManager
        if (manager == null) {
            android.util.Log.w(
                "NQV-DownloadManager",
                "Android DownloadManager service missing; using public Downloads fallback file=" + destinationName
            )
            startDownloadFallback(
                downloadUri, destinationName, mimeType, userAgent,
                cookieHeader, referer, isDebugAcceptanceDownload
            )
            return
        }
        runCatching {
            val downloadId = manager.enqueue(request)
            android.util.Log.i(
                "NQV-DownloadManager",
                "Enqueued id=" + downloadId + " fixture=" + isDebugAcceptanceDownload + " file=" + destinationName
            )
            monitorDownloadManagerRequest(
                manager = manager,
                downloadId = downloadId,
                downloadUri = downloadUri,
                displayName = destinationName,
                mimeType = mimeType,
                userAgent = userAgent,
                cookieHeader = cookieHeader,
                referer = referer,
                debugAcceptanceDownload = isDebugAcceptanceDownload
            )
            showToast("Đã thêm tệp vào thư mục Download.")
        }.onFailure {
            android.util.Log.w(
                "NQV-DownloadManager",
                "DownloadManager enqueue failed; using public Downloads fallback file=" + destinationName,
                it
            )
            startDownloadFallback(
                downloadUri, destinationName, mimeType, userAgent,
                cookieHeader, referer, isDebugAcceptanceDownload
            )
        }
    }

    /**
     * Some emulator/system images expose the DownloadManager client API but do not
     * have a working download provider service. enqueue() can still return an ID,
     * leaving a request permanently pending with no file in Downloads.
     *
     * Observe the actual request state. Successful/running downloads stay on the
     * platform DownloadManager path; failed, missing, or stalled requests are
     * cancelled and retried through the public MediaStore Downloads collection.
     * The shorter thresholds apply only to our deterministic debug acceptance
     * fixture; normal user downloads receive a longer grace period.
     */
    private fun monitorDownloadManagerRequest(
        manager: DownloadManager,
        downloadId: Long,
        downloadUri: Uri,
        displayName: String,
        mimeType: String,
        userAgent: String,
        cookieHeader: String?,
        referer: String?,
        debugAcceptanceDownload: Boolean
    ) {
        Thread({
            val startedAt = System.currentTimeMillis()
            var lastProgressAt = startedAt
            var lastBytesDownloaded = -1L
            var fallbackReason: String? = null
            val pendingTimeoutMs = if (debugAcceptanceDownload) 18_000L else 45_000L
            val stalledTimeoutMs = if (debugAcceptanceDownload) 25_000L else 60_000L
            val pausedTimeoutMs = if (debugAcceptanceDownload) 35_000L else 90_000L

            while (System.currentTimeMillis() - startedAt < 120_000L) {
                try {
                    val cursor = manager.query(
                        DownloadManager.Query().setFilterById(downloadId)
                    )
                    if (cursor == null) {
                        fallbackReason = "DownloadManager query returned null"
                    } else {
                        cursor.use { result ->
                            if (!result.moveToFirst()) {
                                fallbackReason = "DownloadManager request " + downloadId + " is missing from the queue"
                            } else {
                                val statusIndex = result.getColumnIndex(DownloadManager.COLUMN_STATUS)
                                if (statusIndex < 0) {
                                    fallbackReason = "DownloadManager query omitted COLUMN_STATUS"
                                } else {
                                    val status = result.getInt(statusIndex)
                                    val now = System.currentTimeMillis()
                                    when (status) {
                                        DownloadManager.STATUS_SUCCESSFUL -> {
                                            val bytesIndex = result.getColumnIndex(DownloadManager.COLUMN_BYTES_DOWNLOADED_SO_FAR)
                                            val bytes = if (bytesIndex >= 0) result.getLong(bytesIndex) else -1L
                                            android.util.Log.i(
                                                "NQV-DownloadManager",
                                                "Completed id=" + downloadId + " bytes=" + bytes + " file=" + displayName
                                            )
                                            return@Thread
                                        }

                                        DownloadManager.STATUS_FAILED -> {
                                            val reasonIndex = result.getColumnIndex(DownloadManager.COLUMN_REASON)
                                            val reason = if (reasonIndex >= 0) result.getInt(reasonIndex) else -1
                                            fallbackReason = "DownloadManager request failed reason=" + reason
                                        }

                                        DownloadManager.STATUS_PENDING -> {
                                            if (now - startedAt >= pendingTimeoutMs) {
                                                fallbackReason = "DownloadManager request remained PENDING for " +
                                                    (now - startedAt) + "ms"
                                            }
                                        }

                                        DownloadManager.STATUS_RUNNING -> {
                                            val bytesIndex = result.getColumnIndex(DownloadManager.COLUMN_BYTES_DOWNLOADED_SO_FAR)
                                            val bytes = if (bytesIndex >= 0) result.getLong(bytesIndex) else -1L
                                            if (bytes >= 0L && bytes != lastBytesDownloaded) {
                                                lastBytesDownloaded = bytes
                                                lastProgressAt = now
                                            } else if (now - lastProgressAt >= stalledTimeoutMs) {
                                                fallbackReason = "DownloadManager request made no byte progress for " +
                                                    (now - lastProgressAt) + "ms"
                                            }
                                        }

                                        DownloadManager.STATUS_PAUSED -> {
                                            val reasonIndex = result.getColumnIndex(DownloadManager.COLUMN_REASON)
                                            val reason = if (reasonIndex >= 0) result.getInt(reasonIndex) else -1
                                            if (now - startedAt >= pausedTimeoutMs) {
                                                fallbackReason = "DownloadManager request remained PAUSED reason=" +
                                                    reason + " for " + (now - startedAt) + "ms"
                                            }
                                        }

                                        else -> fallbackReason = "DownloadManager returned unknown status=" + status
                                    }
                                }
                            }
                        }
                    }
                } catch (error: Throwable) {
                    fallbackReason = "DownloadManager status query failed: " +
                        error.javaClass.simpleName + ": " + error.message
                }

                if (fallbackReason != null) break
                try {
                    Thread.sleep(1_500L)
                } catch (_: InterruptedException) {
                    Thread.currentThread().interrupt()
                    return@Thread
                }
            }

            if (fallbackReason == null) {
                fallbackReason = "DownloadManager status watchdog reached its 120s limit"
            }

            // Do not publish a second copy when the platform completed the file
            // just as the status query became unavailable.
            if (isDownloadPublishedInPublicDownloads(displayName)) {
                android.util.Log.i(
                    "NQV-DownloadManager",
                    "File already exists in public Downloads; skip fallback file=" +
                        displayName + " reason=" + fallbackReason
                )
                return@Thread
            }

            runCatching { manager.remove(downloadId) }
                .onFailure {
                    android.util.Log.w(
                        "NQV-DownloadManager",
                        "Unable to cancel stalled request id=" + downloadId + " before fallback",
                        it
                    )
                }
            android.util.Log.w(
                "NQV-DownloadManager",
                "Fallback to MediaStore id=" + downloadId + " file=" + displayName +
                    " reason=" + fallbackReason
            )
            startDownloadFallback(
                downloadUri, displayName, mimeType, userAgent,
                cookieHeader, referer, debugAcceptanceDownload
            )
        }, "NQV-Download-Watchdog").start()
    }

    private fun isDownloadPublishedInPublicDownloads(displayName: String): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) return false
        return runCatching {
            contentResolver.query(
                MediaStore.Downloads.EXTERNAL_CONTENT_URI,
                arrayOf(
                    MediaStore.Downloads._ID,
                    MediaStore.MediaColumns.SIZE,
                    MediaStore.MediaColumns.IS_PENDING
                ),
                MediaStore.Downloads.DISPLAY_NAME + "=?",
                arrayOf(displayName),
                null
            )?.use { cursor ->
                if (!cursor.moveToFirst()) {
                    false
                } else {
                    val sizeIndex = cursor.getColumnIndex(MediaStore.MediaColumns.SIZE)
                    val pendingIndex = cursor.getColumnIndex(MediaStore.MediaColumns.IS_PENDING)
                    sizeIndex >= 0 &&
                        pendingIndex >= 0 &&
                        cursor.getLong(sizeIndex) > 0L &&
                        cursor.getInt(pendingIndex) == 0
                }
            } ?: false
        }.getOrDefault(false)
    }

    /**
     * Compatibility fallback for Android builds where the DownloadManager system
     * service is absent or broken. Files are still fetched over HTTPS and published
     * to the user's public Downloads collection, not app-private storage.
     */
    private fun startDownloadFallback(
        uri: Uri,
        displayName: String,
        mimeType: String,
        userAgent: String,
        cookieHeader: String?,
        referer: String?,
        debugAcceptanceDownload: Boolean
    ) {
        if (debugAcceptanceDownload) {
            android.util.Log.w(
                "NQV-DownloadManager",
                "Debug HTTPS fixture fallback source=packaged-asset file=" + displayName
            )
            saveDebugAcceptanceDownloadWithMediaStore(displayName, mimeType)
        } else {
            saveDownloadWithMediaStore(
                uri, displayName, mimeType, userAgent, cookieHeader, referer
            )
        }
    }

    /**
     * The reserved Debug HTTPS route is backed by a packaged asset. If the
     * emulator's DownloadManager provider is missing or stalls, publish that exact
     * payload through the same public MediaStore writer used by real network fallback.
     * This keeps deterministic acceptance independent of a second outbound request.
     */
    private fun saveDebugAcceptanceDownloadWithMediaStore(displayName: String, mimeType: String) {
        Thread({
            try {
                val payload = assets.open("nqv-download-test.txt").use { it.readBytes() }
                val saved = writeDownloadStreamToPublicDownloads(
                    displayName = displayName,
                    mimeType = mimeType,
                    expectedBytes = payload.size.toLong(),
                    source = "debug-https-fixture"
                ) {
                    ByteArrayInputStream(payload)
                }
                android.util.Log.i(
                    "NQV-DownloadManager",
                    "Saved debug fixture via MediaStore id=" + saved.first +
                        " bytes=" + saved.second + " file=" + displayName
                )
                uiHandler.post { showToast("Đã tải tệp thử nghiệm vào thư mục Download.") }
            } catch (error: Throwable) {
                val stack = android.util.Log.getStackTraceString(error).replace('\n', '|')
                android.util.Log.e(
                    "NQV-DownloadManager",
                    "Debug fixture MediaStore write failed type=" + error.javaClass.name +
                        " message=" + error.message + " stack=" + stack
                )
                uiHandler.post {
                    showToast("Không thể lưu tệp thử nghiệm: " + (error.message ?: "lỗi không xác định"))
                }
            }
        }, "NQV-Debug-Download").start()
    }

    /**
     * Insert a pending row, stream the complete payload, publish it, and read the
     * public MediaStore metadata back before reporting success. Partial or still-
     * pending rows are deleted rather than being treated as completed downloads.
     */
    private fun writeDownloadStreamToPublicDownloads(
        displayName: String,
        mimeType: String,
        expectedBytes: Long? = null,
        source: String,
        openInput: () -> InputStream
    ): Pair<Uri, Long> {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) {
            throw IOException("Public Downloads fallback requires Android 10 or newer")
        }
        val resolver = applicationContext.contentResolver
        var inserted: Uri? = null
        var stage = "prepare-metadata"
        try {
            val values = ContentValues().apply {
                put(MediaStore.MediaColumns.DISPLAY_NAME, displayName)
                put(MediaStore.MediaColumns.MIME_TYPE, mimeType.ifBlank { "application/octet-stream" })
                put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS)
                put(MediaStore.MediaColumns.IS_PENDING, 1)
            }

            stage = "insert-public-download-row"
            inserted = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)
                ?: throw IOException("MediaStore insert returned null for " + displayName)
            val destination = inserted

            stage = "open-source-and-output"
            val writtenBytes = openInput().use { input ->
                val output = resolver.openOutputStream(destination, "w")
                    ?: throw IOException("MediaStore openOutputStream returned null for " + destination)
                output.use { target -> input.copyTo(target, 64 * 1024) }
            }

            stage = "validate-stream-size"
            if (writtenBytes <= 0L) {
                throw IOException("Download stream was empty for " + displayName)
            }
            if (expectedBytes != null && expectedBytes >= 0L && writtenBytes != expectedBytes) {
                throw IOException(
                    "Incomplete download for " + displayName +
                        ": expected=" + expectedBytes + " written=" + writtenBytes
                )
            }

            stage = "publish-row"
            val published = ContentValues().apply {
                put(MediaStore.MediaColumns.IS_PENDING, 0)
            }
            val updatedRows = resolver.update(destination, published, null, null)
            if (updatedRows < 1) {
                throw IOException("MediaStore publish update affected " + updatedRows + " rows for " + destination)
            }

            stage = "verify-published-row"
            val verified = resolver.query(
                destination,
                arrayOf(
                    MediaStore.MediaColumns.DISPLAY_NAME,
                    MediaStore.MediaColumns.SIZE,
                    MediaStore.MediaColumns.IS_PENDING,
                    MediaStore.MediaColumns.RELATIVE_PATH
                ),
                null,
                null,
                null
            )?.use { cursor ->
                if (!cursor.moveToFirst()) {
                    false
                } else {
                    val nameIndex = cursor.getColumnIndex(MediaStore.MediaColumns.DISPLAY_NAME)
                    val sizeIndex = cursor.getColumnIndex(MediaStore.MediaColumns.SIZE)
                    val pendingIndex = cursor.getColumnIndex(MediaStore.MediaColumns.IS_PENDING)
                    val pathIndex = cursor.getColumnIndex(MediaStore.MediaColumns.RELATIVE_PATH)
                    val actualName = if (nameIndex >= 0) cursor.getString(nameIndex) else null
                    val actualSize = if (sizeIndex >= 0) cursor.getLong(sizeIndex) else -1L
                    val pending = if (pendingIndex >= 0) cursor.getInt(pendingIndex) else 1
                    val path = if (pathIndex >= 0) cursor.getString(pathIndex).orEmpty() else ""
                    actualName == displayName &&
                        actualSize == writtenBytes &&
                        pending == 0 &&
                        path.trimEnd('/') == Environment.DIRECTORY_DOWNLOADS
                }
            } ?: false
            if (!verified) {
                throw IOException(
                    "MediaStore verification failed for " + destination +
                        " (name/size/IS_PENDING/RELATIVE_PATH mismatch)"
                )
            }

            android.util.Log.i(
                "NQV-DownloadManager",
                "MediaStore publication verified source=" + source +
                    " id=" + destination + " bytes=" + writtenBytes + " file=" + displayName
            )
            return destination to writtenBytes
        } catch (error: Throwable) {
            inserted?.let { uri ->
                runCatching { resolver.delete(uri, null, null) }
                    .onFailure { cleanup ->
                        android.util.Log.w(
                            "NQV-DownloadManager",
                            "Unable to remove incomplete MediaStore row id=" + uri,
                            cleanup
                        )
                    }
            }
            throw IOException(
                "MediaStore stage=" + stage + " failed: " +
                    error.javaClass.simpleName + ": " + error.message,
                error
            )
        }
    }

    /**
     * Compatibility fallback for Android builds where DownloadManager is missing,
     * permanently pending or stalled. Real user URLs remain actual HTTP(S) streams,
     * with the same User-Agent, cookie and Referer headers as the platform request.
     */
    private fun saveDownloadWithMediaStore(
        uri: Uri,
        displayName: String,
        mimeType: String,
        userAgent: String,
        cookieHeader: String?,
        referer: String?
    ) {
        Thread({
            var connection: HttpURLConnection? = null
            var stage = "open-http-connection"
            try {
                val activeConnection = (URL(uri.toString()).openConnection() as? HttpURLConnection)
                    ?: throw IOException("URL did not provide an HTTP connection: " + uri)
                connection = activeConnection
                activeConnection.apply {
                    instanceFollowRedirects = true
                    connectTimeout = 25_000
                    readTimeout = 60_000
                    requestMethod = "GET"
                    useCaches = false
                    setRequestProperty("User-Agent", userAgent.ifBlank { "NQV Browser" })
                    setRequestProperty("Accept", "*/*")
                    setRequestProperty("Accept-Encoding", "identity")
                    cookieHeader?.takeIf { it.isNotBlank() }?.let { setRequestProperty("Cookie", it) }
                    referer?.takeIf { it.startsWith("http") }?.let { setRequestProperty("Referer", it) }
                }

                stage = "read-http-response"
                val status = activeConnection.responseCode
                if (status !in 200..299) {
                    val errorBody = runCatching {
                        activeConnection.errorStream?.bufferedReader()?.use { it.readText().take(240) }.orEmpty()
                    }.getOrDefault("")
                    throw IOException(
                        "HTTP " + status + " " + activeConnection.responseMessage.orEmpty() +
                            " url=" + activeConnection.url + " body=" + errorBody
                    )
                }
                val expectedBytes = activeConnection.contentLengthLong.takeIf { it >= 0L }

                stage = "stream-to-public-mediastore"
                val saved = writeDownloadStreamToPublicDownloads(
                    displayName = displayName,
                    mimeType = mimeType,
                    expectedBytes = expectedBytes,
                    source = "https:" + activeConnection.url.host
                ) {
                    activeConnection.inputStream
                }
                android.util.Log.i(
                    "NQV-DownloadManager",
                    "Saved via MediaStore id=" + saved.first + " bytes=" + saved.second +
                        " file=" + displayName + " url=" + activeConnection.url
                )
                uiHandler.post { showToast("Đã tải tệp vào thư mục Download.") }
            } catch (error: Throwable) {
                val stack = android.util.Log.getStackTraceString(error).replace('\n', '|')
                android.util.Log.e(
                    "NQV-DownloadManager",
                    "MediaStore download fallback failed stage=" + stage +
                        " type=" + error.javaClass.name + " message=" + error.message +
                        " url=" + uri + " stack=" + stack
                )
                uiHandler.post {
                    showToast("Không thể tải tệp: " + (error.message ?: "lỗi không xác định"))
                }
            } finally {
                connection?.disconnect()
            }
        }, "NQV-Download-Fallback").start()
    }

    private fun navAction(iconRes: Int, label: String, action: () -> Unit): View {
        return LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            isClickable = true
            isFocusable = true
            minimumHeight = dp(56)
            contentDescription = label
            background = glassBackground(18f, false)
            elevation = dp(1).toFloat()
            addView(ImageView(this@MainActivity).apply {
                setImageResource(iconRes)
                imageTintList = android.content.res.ColorStateList.valueOf(Color.rgb(48, 66, 55))
                scaleType = ImageView.ScaleType.FIT_CENTER
            }, LinearLayout.LayoutParams(dp(23), dp(27)))
            addView(TextView(this@MainActivity).apply {
                text = label
                textSize = 9.5f
                gravity = Gravity.CENTER
                includeFontPadding = false
                setTextColor(Color.rgb(91, 108, 97))
                maxLines = 1
                ellipsize = TextUtils.TruncateAt.END
            }, LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, dp(20)
            ))
            setOnClickListener { action() }
        }.also {
            it.layoutParams = LinearLayout.LayoutParams(0, dp(56), 1f)
        }
    }

    private fun roundedBackground(fill: Int, stroke: Int, radiusDp: Int): GradientDrawable =
        GradientDrawable().apply {
            setColor(fill)
            cornerRadius = dp(radiusDp).toFloat()
            setStroke(dp(1), stroke)
        }

    private fun pillText(value: String, size: Float): TextView = TextView(this).apply {
        text = value
        textSize = size
        gravity = Gravity.CENTER
        typeface = Typeface.create("sans-serif-medium", Typeface.NORMAL)
        background = glassBackground(20f, false)
        setPadding(dp(5), 0, dp(5), 0)
        minimumHeight = dp(48)
        isClickable = true
        isFocusable = true
    }

    private fun actionText(value: String, emphasized: Boolean): TextView = TextView(this).apply {
        text = value
        textSize = 13f
        gravity = Gravity.CENTER
        typeface = Typeface.create("sans-serif-medium", Typeface.BOLD)
        setTextColor(if (emphasized) Color.WHITE else textPrimary)
        background = if (emphasized) GradientDrawable().apply {
            setColor(accent)
            cornerRadius = dp(18).toFloat()
        } else glassBackground(14f, false)
        minimumHeight = dp(48)
        isClickable = true
        isFocusable = true
    }

    private fun solidGlassSurface(radius: Float): GradientDrawable {
        val colors = if (darkGlassEnabled) {
            intArrayOf(
                Color.argb(198, 54, 68, 94),
                Color.argb(168, 27, 39, 61)
            )
        } else {
            intArrayOf(
                Color.argb(210, 255, 255, 255),
                Color.argb(178, 234, 243, 255)
            )
        }
        val stroke = if (darkGlassEnabled) {
            Color.argb(225, 190, 207, 236)
        } else {
            Color.argb(230, 255, 255, 255)
        }
        return GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM, colors).apply {
            cornerRadius = dp(radius.toInt()).toFloat()
            setStroke(dp(1), stroke)
        }
    }

    private fun glassBackground(radius: Float, brighter: Boolean): GradientDrawable {
        // Two-stop alpha gradient: normal pills 45% -> 18%, bright cards 65% -> 32%.
        val colors = when {
            darkGlassEnabled && brighter -> intArrayOf(
                Color.argb(148, 58, 72, 100),
                Color.argb(64, 31, 42, 66)
            )
            darkGlassEnabled -> intArrayOf(
                Color.argb(96, 36, 48, 73),
                Color.argb(34, 22, 32, 53)
            )
            brighter -> intArrayOf(
                Color.argb(148, 255, 255, 255),
                Color.argb(64, 236, 244, 255)
            )
            else -> intArrayOf(
                Color.argb(96, 248, 252, 255),
                Color.argb(34, 225, 237, 252)
            )
        }
        return GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM, colors).apply {
            cornerRadius = dp(radius.toInt()).toFloat()
            setStroke(dp(1), Color.argb(192, 255, 255, 255))
        }
    }

    /**
     * More opaque glass for modal lists. The standard glassBackground is intentionally
     * translucent for floating controls, but on API 35 emulator fallback it allowed
     * live video/DOM text behind history, bookmarks and downloads to collide with rows.
     * Keep a small 5–8% backdrop contribution while preserving legible foreground text.
     */
    private fun dialogGlassBackground(radius: Float): GradientDrawable {
        // Keep modal text crisp while allowing the blurred/dimmed backdrop to read through.
        val colors = if (darkGlassEnabled) {
            intArrayOf(Color.argb(218, 48, 62, 88), Color.argb(206, 25, 36, 57))
        } else {
            intArrayOf(Color.argb(218, 255, 255, 255), Color.argb(206, 237, 245, 255))
        }
        return GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM, colors).apply {
            cornerRadius = dp(radius.toInt()).toFloat()
            setStroke(dp(1), if (darkGlassEnabled) {
                Color.argb(225, 112, 132, 164)
            } else {
                Color.argb(225, 255, 255, 255)
            })
        }
    }

    private fun supportsNativeBackdropBlur(): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S) return false
        val fingerprint = Build.FINGERPRINT.lowercase(Locale.ROOT)
        val model = Build.MODEL.lowercase(Locale.ROOT)
        val product = Build.PRODUCT.lowercase(Locale.ROOT)
        val hardware = Build.HARDWARE.lowercase(Locale.ROOT)
        val emulator = fingerprint.startsWith("generic") ||
            fingerprint.contains("emulator") ||
            model.contains("emulator") ||
            model.contains("sdk_gphone") ||
            product.contains("sdk_gphone") ||
            hardware == "goldfish" || hardware == "ranchu"
        val activityManager = getSystemService(Context.ACTIVITY_SERVICE) as android.app.ActivityManager
        val powerManager = getSystemService(Context.POWER_SERVICE) as android.os.PowerManager
        return !emulator &&
            !activityManager.isLowRamDevice &&
            !powerManager.isPowerSaveMode &&
            window.decorView.isHardwareAccelerated
    }


    private fun supportsNativeDockLens(): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S) return false
        val fingerprint = Build.FINGERPRINT.lowercase(Locale.ROOT)
        val model = Build.MODEL.lowercase(Locale.ROOT)
        val product = Build.PRODUCT.lowercase(Locale.ROOT)
        val hardware = Build.HARDWARE.lowercase(Locale.ROOT)
        val emulator = fingerprint.startsWith("generic") ||
            fingerprint.contains("emulator") || model.contains("emulator") ||
            model.contains("sdk_gphone") || product.contains("sdk_gphone") ||
            hardware == "goldfish" || hardware == "ranchu"
        val hasNativeAbi = Build.SUPPORTED_ABIS.any { it == "arm64-v8a" || it == "armeabi-v7a" }
        val activityManager = getSystemService(Context.ACTIVITY_SERVICE) as android.app.ActivityManager
        val powerManager = getSystemService(Context.POWER_SERVICE) as android.os.PowerManager
        return !emulator && hasNativeAbi && !activityManager.isLowRamDevice &&
            !powerManager.isPowerSaveMode && window.decorView.isHardwareAccelerated
    }

    private fun installDockGlassLens() {
        if (dockGlassLens != null || !supportsNativeDockLens() ||
            !::toolbarRoot.isInitialized || !::webContainer.isInitialized
        ) return
        val glass = runCatching {
            com.example.liquidglass.LiquidGlassView(this).apply {
                // API 33+ uses QWEA's SDF/AGSL lens; API 31/32 stays on
                // the RenderEffect GPU path. Android 10/11 use the spring/rim fallback.
                useShaderPipeline = Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU
                useHardwareBlurWhenPossible = true
                enableBackdropBlur = true
                material = com.example.liquidglass.GlassMaterial.CLEAR
                blurAmount = 0.58f
                saturation = 180f
                blurMethod = com.example.liquidglass.BlurMethod.SMART
                enableChromaticAberration = false
                enableChromaticDispersion = Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU
                enableEdgeHighlight = true
                edgeHighlightOpacity = 92f
                edgeHighlightBorderWidth = 1.35f
                enableSensorHighlight = false
                enableAdaptiveTint = false
                cornerRadius = dp(BottomDockLayoutPolicy.RADIUS_DP).toFloat()
                enablePressEffect = false
                bevelWidth = dp(7).toFloat()
                refractionHeight = dp(20).toFloat()
                refractionFalloff = 1.75f
                dispersionStrength = 0.016f
                glassTint = if (darkGlassEnabled) {
                    Color.argb(34, 37, 48, 70)
                } else {
                    Color.argb(34, 255, 255, 255)
                }
                downsampleScale = 2
                globalDownsampleFactor = 0.68f
                enableDynamicBackground = true
                backdropSource = webContainer
                isClickable = false
                isFocusable = false
                importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
                setBackgroundColor(Color.TRANSPARENT)
            }
        }.getOrElse { error ->
            android.util.Log.w("NQV-Glass", "DOCK_LENS_FALLBACK|reason=construct-failed", error)
            return
        }
        // QWEA0 v2.0.11 requires the viewport WebView to own the hardware cache;
        // backdropSource is its bounded parent FrameLayout, not the WebView itself.
        tabs.forEach { it.webView.setLayerType(View.LAYER_TYPE_HARDWARE, null) }
        val dockParams = (toolbarRoot.layoutParams as? FrameLayout.LayoutParams)
            ?.let { FrameLayout.LayoutParams(it) }
            ?: FrameLayout.LayoutParams(-1, dp(BottomDockLayoutPolicy.HEIGHT_DP), Gravity.BOTTOM).apply {
                leftMargin = dp(BottomDockLayoutPolicy.EDGE_DP)
                rightMargin = dp(BottomDockLayoutPolicy.EDGE_DP)
                bottomMargin = dp(BottomDockLayoutPolicy.EDGE_DP)
            }
        glass.elevation = dp(19).toFloat()
        glass.alpha = toolbarRoot.alpha
        glass.translationY = toolbarRoot.translationY
        glass.visibility = toolbarRoot.visibility
        val index = root.indexOfChild(toolbarRoot).coerceAtLeast(0)
        root.addView(glass, index, dockParams)
        dockGlassLens = glass
        toolbarRoot.background = android.graphics.drawable.ColorDrawable(Color.TRANSPARENT)
        android.util.Log.i(
            "NQV-Glass",
            "DOCK_LENS_READY|renderer=" +
                (if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) "QWEA_SDF_AGSL" else "QWEA_GPU_RENDEREFFECT") +
                "|material=CLEAR|blurAmount=0.58|saturation=180|heightDp=${BottomDockLayoutPolicy.HEIGHT_DP}|source=webContainer"
        )
    }

    private fun applyGlassWindow(
        dialog: android.app.Dialog,
        dimAmount: Float = 0.30f,
        useWindowBackdropBlur: Boolean = true
    ) {
        dialog.window?.let { window ->
            window.setBackgroundDrawable(android.graphics.drawable.ColorDrawable(Color.TRANSPARENT))
            window.addFlags(android.view.WindowManager.LayoutParams.FLAG_DIM_BEHIND)
            window.setDimAmount(dimAmount.coerceIn(0.0f, 0.70f))
            val useNativeBlur = useWindowBackdropBlur && supportsNativeBackdropBlur()
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                runCatching {
                    if (useNativeBlur) {
                        window.addFlags(android.view.WindowManager.LayoutParams.FLAG_BLUR_BEHIND)
                        window.setBackgroundBlurRadius(dp(28))
                        val attributes = window.attributes
                        attributes.blurBehindRadius = dp(28)
                        window.attributes = attributes
                    } else {
                        // The emulator's software/virtual compositor can spend >1s per
                        // frame resolving a full-window blur. Preserve the glass tint and
                        // border there; capable physical devices retain the 28dp blur.
                        window.clearFlags(android.view.WindowManager.LayoutParams.FLAG_BLUR_BEHIND)
                        window.setBackgroundBlurRadius(0)
                        val attributes = window.attributes
                        attributes.blurBehindRadius = 0
                        window.attributes = attributes
                    }
                }.onFailure {
                    android.util.Log.w("NQV-Glass", "BACKDROP_BLUR_CONFIGURATION_FAILED", it)
                }
            }
            android.util.Log.i(
                "NQV-Glass",
                "BACKDROP_BLUR|enabled=$useNativeBlur|radiusDp=" + if (useNativeBlur) 28 else 0
            )
        }
    }

    private fun showGlassDialog(
        builder: AlertDialog.Builder,
        onDismiss: (() -> Unit)? = null,
        dimAmount: Float = 0.30f
    ): AlertDialog {
        val dialog = builder.create()
        trackAcceptanceDialog(dialog, "dialog", onDismiss)
        dialog.show()
        if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
            acceptanceModalDialogs[dialog] = classifyAcceptanceDialog(dialog)
        }
        applyGlassWindow(dialog, dimAmount = dimAmount)
        val maxWidth = minOf(dp(560), (resources.displayMetrics.widthPixels * 0.94f).toInt())
        dialog.window?.setLayout(maxWidth, ViewGroup.LayoutParams.WRAP_CONTENT)
        dialog.window?.decorView?.post {
            val content = dialog.window?.decorView?.findViewById<ViewGroup>(android.R.id.content)?.getChildAt(0)
            content?.let { surface ->
                surface.alpha = 0f
                surface.translationY = dp(12).toFloat()
                surface.animate().alpha(1f).translationY(0f).setDuration(400L)
                    .setInterpolator(android.view.animation.PathInterpolator(0.34f, 1.56f, 0.64f, 1f)).start()
            }
        }
        listOf(AlertDialog.BUTTON_POSITIVE, AlertDialog.BUTTON_NEGATIVE, AlertDialog.BUTTON_NEUTRAL).forEach { which ->
            dialog.getButton(which)?.let { button ->
                button.minHeight = dp(48)
                button.setTextColor(accent)
                // Preserve the original action label in accessibility even when the
                // platform renders it in all-caps (for example, XONG). Acceptance
                // automation and screen readers must be able to identify dialog actions.
                button.contentDescription = button.text?.toString()?.takeIf { it.isNotBlank() }
                button.importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_YES
                button.isFocusable = true
            }
        }
        return dialog
    }

    private fun showExtensionStore() {
        val panel = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = glassBackground(24f, true)
            setPadding(dp(12), dp(10), dp(12), dp(10))
        }
        panel.addView(TextView(this).apply {
            text = "WebView Android không chạy tiện ích Chrome Web Store hoặc API chrome.*. NQV hỗ trợ kho userscript riêng: JavaScript có metadata @match, có thể cài, bật/tắt và chạy trên website được khai báo. API GM_* và tiện ích Chrome đầy đủ không được hỗ trợ."
            textSize = 12.5f
            setTextColor(textSecondary)
            setLineSpacing(dp(2).toFloat(), 1f)
            background = glassBackground(18f, false)
            setPadding(dp(13), dp(12), dp(13), dp(12))
        })
        panel.addView(actionText("＋  Cài userscript từ URL HTTPS", true).apply {
            setOnClickListener { promptInstallUserScript() }
        }, LinearLayout.LayoutParams(-1, dp(50)).apply { topMargin = dp(8); bottomMargin = dp(6) })
        UserScriptStore.all(this).forEach { item ->
            val row = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                background = glassBackground(18f, false)
                setPadding(dp(12), dp(7), dp(10), dp(7))
            }
            val description = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
            description.addView(TextView(this).apply {
                text = item.name; textSize = 14f; setTextColor(textPrimary)
                typeface = Typeface.create("sans-serif-medium", Typeface.BOLD)
            })
            description.addView(TextView(this).apply {
                text = if (item.builtIn) "Công cụ NQV tích hợp" else "Phạm vi: ${item.match}"
                textSize = 10.5f; setTextColor(textSecondary); maxLines = 2
            })
            row.addView(description, LinearLayout.LayoutParams(0, -2, 1f))
            row.addView(Switch(this).apply {
                isChecked = item.enabled
                contentDescription = "Bật userscript ${item.name}"
                setOnCheckedChangeListener { _, checked ->
                    UserScriptStore.setEnabled(this@MainActivity, item.id, checked)
                    showToast(if (checked) "Đã bật ${item.name}. Tải lại trang để áp dụng." else "Đã tắt ${item.name}.")
                }
            })
            if (!item.builtIn) row.addView(actionText("×", false).apply {
                contentDescription = "Gỡ userscript ${item.name}"
                setOnClickListener {
                    UserScriptStore.remove(this@MainActivity, item.id)
                    showExtensionStore()
                }
            }, LinearLayout.LayoutParams(dp(48), dp(48)))
            panel.addView(row, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(6) })
        }
        showGlassDialog(AlertDialog.Builder(this)
            .setTitle("Cửa hàng tiện ích NQV")
            .setView(panel)
            .setPositiveButton("Đóng", null))
    }

    private fun promptInstallUserScript() {
        val input = EditText(this).apply {
            hint = "https://example.com/tool.user.js"
            setSingleLine(true)
            inputType = android.text.InputType.TYPE_CLASS_TEXT or android.text.InputType.TYPE_TEXT_VARIATION_URI
        }
        showGlassDialog(AlertDialog.Builder(this)
            .setTitle("Cài userscript")
            .setMessage("Chỉ cài mã từ nguồn anh tin cậy. Tệp phải có // ==UserScript==, @name và @match. Script chỉ chạy trên website khớp @match.")
            .setView(input)
            .setNegativeButton("Hủy", null)
            .setPositiveButton("Tải và cài", null)).also { dialog ->
                dialog.getButton(AlertDialog.BUTTON_POSITIVE)?.setOnClickListener {
                    val url = input.text?.toString().orEmpty().trim()
                    if (!url.startsWith("https://", true)) {
                        input.error = "Chỉ hỗ trợ URL HTTPS"
                        return@setOnClickListener
                    }
                    dialog.dismiss()
                    showToast("Đang tải userscript qua HTTPS…")
                    UserScriptStore.installFromUrl(this, url) { result ->
                        showToast(result)
                        showExtensionStore()
                    }
                }
            }
    }

    private fun isInternalStart(url: String): Boolean = url.startsWith("https://start.nqv.local")

    /**
     * Resolve the actual home page from both the tab model and its WebView.
     * PrivateActivity may retain about:blank in BrowserTab.url while the
     * generated home document is already loaded at start.nqv.local.
     */
    private fun isHomeSearchTab(tab: BrowserTab): Boolean {
        val webViewUrl = tab.webView.url.orEmpty()
        return isInternalStart(tab.url) || isInternalStart(webViewUrl) ||
            (!tab.startPageHtml.isNullOrBlank() && webViewUrl.contains("start.nqv.local"))
    }

    private fun safeHost(url: String): String = runCatching { Uri.parse(url).host ?: "NQV Browser" }.getOrDefault("NQV Browser")

    private fun showToast(message: String) {
        Toast.makeText(this, message, Toast.LENGTH_SHORT).show()
    }

    private val statusBarHeightPx: Int
        get() {
            val id = resources.getIdentifier("status_bar_height", "dimen", "android")
            return if (id > 0) resources.getDimensionPixelSize(id) else dp(24)
        }

    private fun currentCenteredCameraCutout(): android.graphics.Rect? {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.P) return null
        return centeredCutoutRect(window.decorView.rootWindowInsets?.displayCutout)
    }

    private fun currentDisplayCutoutSafeTopPx(): Int {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.P) return 0
        return window.decorView.rootWindowInsets?.displayCutout?.safeInsetTop ?: 0
    }

    private fun centeredCutoutRect(cutout: android.view.DisplayCutout?): android.graphics.Rect? {
        cutout ?: return null
        val centerX = resources.displayMetrics.widthPixels / 2
        val tolerance = dp(110)
        return cutout.boundingRects
            .filter { it.width() > 0 && it.height() > 0 }
            .minByOrNull { kotlin.math.abs(it.centerX() - centerX) }
            ?.takeIf { kotlin.math.abs(it.centerX() - centerX) <= tolerance }
    }

    private fun applyDynamicIslandLayout(
        cutout: android.graphics.Rect? = currentCenteredCameraCutout(),
        safeTopPx: Int = currentDisplayCutoutSafeTopPx()
    ) {
        // Compatibility hook only. No top overlay is attached.
        if (!::toolbarRoot.isInitialized) return
        (toolbarRoot.layoutParams as? FrameLayout.LayoutParams)?.let { params ->
            val margin = BottomDockLayoutPolicy.bottomMarginPx(
                resources.displayMetrics.density, systemBottomInsetPx
            )
            if (params.bottomMargin != margin) {
                params.bottomMargin = margin
                toolbarRoot.layoutParams = params
            }
        }
        if (::dockPageHost.isInitialized) {
            (dockPageHost.layoutParams as? FrameLayout.LayoutParams)?.let { params ->
                val margin = BottomDockLayoutPolicy.pageHostBottomMarginPx(
                    resources.displayMetrics.density, systemBottomInsetPx
                )
                if (params.bottomMargin != margin) {
                    params.bottomMargin = margin
                    dockPageHost.layoutParams = params
                }
            }
        }
        if (::protectionPill.isInitialized) protectionPill.visibility = View.GONE
        if (::themeToggleHitTarget.isInitialized) themeToggleHitTarget.visibility = View.GONE
        dockGlassLens?.let { lens ->
            (toolbarRoot.layoutParams as? FrameLayout.LayoutParams)?.let { params ->
                lens.layoutParams = FrameLayout.LayoutParams(params)
            }
            lens.visibility = toolbarRoot.visibility
        }
    }

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()

    private fun dp(value: Float): Int = (value * resources.displayMetrics.density).toInt()


    private fun captureTabThumbnail(tab: BrowserTab) {
        val web = tab.webView
        // A cached image is retained until the page navigates again.
        if (!tab.thumbnailDirty && tab.thumbnail != null) return
        // Never draw an off-screen/hidden WebView: its output can be blank and it
        // would needlessly wake another renderer.
        if (activeTab !== tab || web.visibility != View.VISIBLE ||
            !web.isAttachedToWindow || web.width <= 0 || web.height <= 0
        ) return

        runCatching {
            // 192x108 is sufficient for the 96dp tab-card preview and uses about
            // 6.25x fewer pixels than the former 480x270 snapshot.
            val bitmap = Bitmap.createBitmap(192, 108, Bitmap.Config.RGB_565)
            val canvas = Canvas(bitmap)
            canvas.drawColor(Color.WHITE)
            val scale = minOf(192f / web.width, 108f / web.height)
            canvas.save()
            canvas.scale(scale, scale)
            web.draw(canvas)
            canvas.restore()

            val previous = tab.thumbnail
            tab.thumbnail = bitmap
            tab.thumbnailDirty = false
            if (previous !== bitmap) previous?.recycle()
            android.util.Log.i(
                "NQV-Tabs",
                "THUMBNAIL_CAPTURED tab=${tab.id.take(8)} size=192x108"
            )
        }.onFailure {
            android.util.Log.w("NQV-Tabs", "Unable to capture tab preview", it)
        }
    }

    private fun shareCurrentPage() {
        val tab = activeTab ?: return
        val share = Intent(Intent.ACTION_SEND).apply {
            type = "text/plain"
            putExtra(Intent.EXTRA_SUBJECT, tab.title)
            putExtra(Intent.EXTRA_TEXT, tab.url)
        }
        startActivity(Intent.createChooser(share, "Chia sẻ trang"))
    }

    private fun findInPage() {
        val tab = activeTab ?: return
        val field = EditText(this).apply { hint = "Nhập nội dung cần tìm"; setSingleLine(true) }
        showGlassDialog(AlertDialog.Builder(this).setTitle("Tìm trong trang").setView(field)
            .setPositiveButton("Tìm tiếp") { _, _ -> tab.webView.findAllAsync(field.text.toString()) }
            .setNegativeButton("Đóng", null))
    }

    private fun toggleDesktopSite() {
        val tab = activeTab ?: return
        val enabled = !prefs.getBoolean("desktop_site", false)
        prefs.edit().putBoolean("desktop_site", enabled).apply()
        val current = Uri.parse(tab.url)
        val isYoutube = current.host.orEmpty().let { it == "youtube.com" || it.endsWith(".youtube.com") }
        val target = if (enabled && isYoutube) {
            current.buildUpon().appendQueryParameter("app", "desktop").build().toString()
        } else if (!enabled && current.getQueryParameter("app").equals("desktop", true)) {
            val builder = current.buildUpon().clearQuery()
            current.queryParameterNames.filterNot { it == "app" }.forEach { key ->
                current.getQueryParameters(key).forEach { value -> builder.appendQueryParameter(key, value) }
            }
            builder.build().toString()
        } else tab.url
        tab.navigationGeneration += 1L
        tab.lastExplicitNavigationUrl = target
        tab.webView.stopLoading()
        applyDesktopSiteForUrl(tab.webView, target)
        tab.webView.loadUrl(target)
        showToast(if (enabled) "Đang yêu cầu phiên bản máy tính." else "Đã chuyển về giao diện di động.")
    }

    private fun pinCurrentPage() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) {
            showToast("Thiết bị chưa hỗ trợ ghim lối tắt.")
            return
        }
        val tab = activeTab ?: return
        val manager = getSystemService(android.content.pm.ShortcutManager::class.java)
        if (manager == null) {
            showToast("Không thể truy cập trình quản lý lối tắt.")
            return
        }
        val shortcut = android.content.pm.ShortcutInfo.Builder(this, "nqv-" + UUID.randomUUID())
            .setShortLabel(tab.title.take(25).ifBlank { "Trang web" })
            .setLongLabel(tab.title.ifBlank { tab.url })
            .setIntent(Intent(Intent.ACTION_VIEW, Uri.parse(tab.url)).setClass(this, MainActivity::class.java))
            .setIcon(android.graphics.drawable.Icon.createWithResource(this, R.drawable.nqv_logo))
            .build()
        manager.requestPinShortcut(shortcut, null)
    }


    private fun updateWebViewportForChrome(shouldShowChrome: Boolean) {
        if (!::webContainer.isInitialized || fullscreenCustomView != null || miniPlayer != null) return
        val params = webContainer.layoutParams as? FrameLayout.LayoutParams ?: return
        // Dock and Dynamic Island animate as overlays; WebView bounds stay full-bleed.
        if (params.topMargin != 0 || params.bottomMargin != 0) {
            params.topMargin = 0
            params.bottomMargin = 0
            webContainer.layoutParams = params
        }
        android.util.Log.d(
            "NQV-BrowserChrome",
            "FULL_BLEED_OVERLAY chromeVisible=$shouldShowChrome topMarginPx=" + params.topMargin +
                " bottomMarginPx=" + params.bottomMargin + " webHeightPx=" + webContainer.height
        )
    }

    private fun setBrowserFullscreen(fullscreen: Boolean) {
        val shouldShowChrome = !fullscreen
        if (!::toolbarRoot.isInitialized) return

        val stateChanged = browserChromeVisible != shouldShowChrome
        val hideDistance = (toolbarRoot.height.coerceAtLeast(dp(56)) + dp(8)).toFloat()
        // An obsolete animation end-action must never strand an INVISIBLE dock
        // while the logical state already says CHROME_SHOWN.
        val viewNeedsRepair = if (shouldShowChrome) {
            toolbarRoot.visibility != View.VISIBLE ||
                kotlin.math.abs(toolbarRoot.translationY) > 1f ||
                toolbarRoot.alpha < 0.98f
        } else {
            toolbarRoot.visibility == View.VISIBLE &&
                kotlin.math.abs(toolbarRoot.translationY - hideDistance) > 1f
        }
        if (!stateChanged && !viewNeedsRepair) return

        browserChromeVisible = shouldShowChrome
        updateWebViewportForChrome(shouldShowChrome)
        if (stateChanged) {
            android.util.Log.d(
                "NQV-BrowserChrome",
                if (shouldShowChrome) "CHROME_SHOWN" else "CHROME_HIDDEN"
            )
        } else {
            android.util.Log.w(
                "NQV-BrowserChrome",
                "CHROME_VIEW_STATE_REPAIRED|shown=$shouldShowChrome|" +
                    "visibility=${toolbarRoot.visibility}|translationY=${toolbarRoot.translationY}|" +
                    "alpha=${toolbarRoot.alpha}"
            )
        }
        toolbarRoot.animate().cancel()
        toolbarRoot.isClickable = shouldShowChrome
        toolbarRoot.importantForAccessibility = if (shouldShowChrome) {
            View.IMPORTANT_FOR_ACCESSIBILITY_AUTO
        } else {
            View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS
        }
        if (shouldShowChrome) {
            toolbarRoot.visibility = View.VISIBLE
            toolbarRoot.animate()
                .translationY(0f)
                .alpha(1f)
                .setDuration(400L)
                .setInterpolator(android.view.animation.PathInterpolator(0.34f, 1.56f, 0.64f, 1f))
                .start()
            dockGlassLens?.let { lens ->
                lens.visibility = View.VISIBLE
                lens.animate().cancel()
                lens.animate().translationY(0f).alpha(1f).setDuration(400L)
                    .setInterpolator(android.view.animation.PathInterpolator(0.34f, 1.56f, 0.64f, 1f)).start()
            }
        } else {
            toolbarRoot.animate()
                .translationY(hideDistance)
                .alpha(0.06f)
                .setDuration(400L)
                .setInterpolator(android.view.animation.PathInterpolator(0.34f, 1.56f, 0.64f, 1f))
                .withEndAction {
                    if (!browserChromeVisible) toolbarRoot.visibility = View.INVISIBLE
                }
                .start()
            dockGlassLens?.let { lens ->
                lens.animate().cancel()
                lens.animate().translationY(hideDistance).alpha(0.06f).setDuration(400L)
                    .setInterpolator(android.view.animation.PathInterpolator(0.34f, 1.56f, 0.64f, 1f))
                    .withEndAction { if (!browserChromeVisible) lens.visibility = View.INVISIBLE }.start()
            }
        }
        scheduleNavigationAcceptanceSnapshotCacheRefresh("browser-fullscreen-state")
    }

    private fun showBlockedRequests() {
        val tab = activeTab ?: return
        val records = synchronized(tab) { tab.blockedRequests.toList().asReversed() }
        val panel = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = glassBackground(24f, true)
            setPadding(dp(12), dp(8), dp(12), dp(8))
        }
        val scroll = ScrollView(this)
        val list = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        val adToggle = Switch(this).apply {
            text = "Bật chặn quảng cáo và theo dõi"
            setTextColor(textPrimary); textSize = 14f
            isChecked = prefs.getBoolean("adblock_enabled", true)
            setOnCheckedChangeListener { _, checked ->
                prefs.edit().putBoolean("adblock_enabled", checked).apply()
                NativeAdBlockManager.setEnabled(this@MainActivity, checked)
                updateHeader(); activeTab?.webView?.reload()
            }
        }
        panel.addView(adToggle, LinearLayout.LayoutParams(-1, dp(52)))
        panel.addView(TextView(this).apply {
            text = "Đã chặn " + tab.blockedCount + " yêu cầu trên trang này · " + trackerBlockedCount(tab) + " yêu cầu theo dõi được nhận diện."
            textSize = 12f; setTextColor(textSecondary)
            setPadding(dp(2), dp(2), dp(2), dp(8))
        })
        scroll.addView(list)
        if (records.isEmpty()) {
            list.addView(TextView(this).apply {
                text = "Chưa ghi nhận yêu cầu nào bị chặn trong trang này.\n\nBộ đếm sẽ tăng khi một yêu cầu khớp danh sách lọc."
                textSize = 13f
                setTextColor(textSecondary)
                setPadding(dp(16), dp(24), dp(16), dp(24))
            })
        } else {
            records.forEach { item ->
                val card = LinearLayout(this).apply {
                    orientation = LinearLayout.VERTICAL
                    background = glassBackground(15f, true)
                    setPadding(dp(13), dp(11), dp(13), dp(11))
                }
                card.addView(TextView(this).apply {
                    text = item.host.ifBlank { item.url }
                    textSize = 13f
                    maxLines = 1
                    ellipsize = TextUtils.TruncateAt.END
                    typeface = Typeface.DEFAULT_BOLD
                    setTextColor(Color.rgb(8, 126, 70))
                })
                card.addView(TextView(this).apply {
                    text = item.url
                    textSize = 11.5f
                    maxLines = 2
                    ellipsize = TextUtils.TruncateAt.MIDDLE
                    setTextColor(textSecondary)
                    setPadding(0, dp(4), 0, dp(4))
                })
                item.rule?.takeIf { it.isNotBlank() }?.let { ruleText ->
                    card.addView(TextView(this).apply {
                        text = "Quy tắc: $ruleText"
                        textSize = 11f
                        maxLines = 2
                        ellipsize = TextUtils.TruncateAt.END
                        setTextColor(Color.rgb(8, 126, 70))
                        setPadding(0, dp(4), 0, 0)
                    })
                }
                card.addView(TextView(this).apply {
                    val stamp = SimpleDateFormat("HH:mm:ss · dd/MM", Locale.getDefault()).format(Date(item.blockedAt))
                    text = "${item.resourceType}  ·  ${stamp}"
                    textSize = 11f
                    setTextColor(textSecondary)
                })
                list.addView(card, LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply { bottomMargin = dp(7) })
            }
        }
        panel.addView(scroll, LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f
        ))
        panel.addView(actionText("Xóa nhật ký", false).apply {
            setOnClickListener {
                synchronized(tab) {
                    tab.blockedRequests.clear()
                    tab.blockedCount = 0
                }
                updateHeader()
                showBlockedRequests()
            }
        }, LinearLayout.LayoutParams(-1, dp(48)).apply { topMargin = dp(8) })
        showDockPage("Nhật ký chặn", panel, "NQV Browser · Nhật ký yêu cầu bị chặn")
    }

    private fun updateBackgroundPlaybackVisibilityRetention(
        tab: BrowserTab,
        mediaPlaying: Boolean,
        forceBackground: Boolean = activityInBackground
    ) {
        val retain = BackgroundPlaybackVisibilityPolicy.shouldRetain(
            featureEnabled = backgroundPlaybackEnabled(),
            privateMode = privateMode || tab.privateMode,
            activityInBackground = forceBackground,
            serviceForeground = MediaPlaybackService.isForegroundActive(),
            mediaPlaying = mediaPlaying,
            playbackPaused = MediaPlaybackService.isPlaybackBlockedByUserIntent || MediaPlaybackService.isPausedByPage
        )
        (tab.webView as? NqvMediaWebView)?.setBackgroundPlaybackVisibilityRetention(
            retain,
            "activity-background=$forceBackground media-playing=$mediaPlaying service=${MediaPlaybackService.isForegroundActive()}"
        )
    }

    private val mediaMonitorGate = MediaMonitorGenerationGate()

    /** At most two unexpected FGS restarts for one continuous media-owner session. */
    private fun attemptMediaServiceRecovery(tab: BrowserTab, reason: String): Boolean {
        if (MediaPlaybackService.isPlaybackBlockedByUserIntent) {
            android.util.Log.i(
                "NQV-MediaPlayback",
                "RECOVERY_SUPPRESSED_BY_USER_INTENT generation=${MediaPlaybackService.currentPlaybackIntentGeneration()} reason=$reason"
            )
            return false
        }
        val decision = mediaRecoveryGate.acquire(tab.id)
        if (!decision.allowed) {
            if (decision.firstLimitRejection) {
                android.util.Log.e(
                    "NQV-MediaPlayback",
                    "RECOVERY_LIMIT_REACHED|owner=${tab.id}|attempts=${decision.attemptsUsed}|" +
                        "max=${decision.maxAttempts}|reason=$reason"
                )
            }
            return false
        }
        android.util.Log.w(
            "NQV-MediaPlayback",
            "RECOVERY_ATTEMPT|owner=${tab.id}|attempt=${decision.attemptNumber}/${decision.maxAttempts}|" +
                "reason=$reason|foregroundBefore=${MediaPlaybackService.isForegroundActive()}|" +
                "localActive=$mediaServiceActive|activityInBackground=$activityInBackground"
        )
        MediaPlaybackService.setActiveWebView(tab.webView)
        val accepted = runCatching {
            MediaPlaybackService.start(this, tab.title, tab.url)
        }.onFailure {
            android.util.Log.e(
                "NQV-MediaPlayback",
                "RECOVERY_START_EXCEPTION|owner=${tab.id}|attempt=${decision.attemptNumber}|" +
                    "reason=$reason|exception=${it.javaClass.simpleName}|message=${it.message}",
                it
            )
        }.getOrDefault(false)
        val foreground = MediaPlaybackService.isForegroundActive()
        android.util.Log.i(
            "NQV-MediaPlayback",
            "RECOVERY_RESULT|owner=${tab.id}|attempt=${decision.attemptNumber}/${decision.maxAttempts}|" +
                "accepted=$accepted|foreground=$foreground|reason=$reason|" +
                "result=${if (accepted && foreground) "foreground-confirmed" else "not-foreground"}"
        )
        return accepted && foreground
    }

    private fun scheduleMediaMonitor(monitor: Runnable, generation: Long, delayMs: Long) {
        if (mediaMonitorGate.isCurrent(generation) && !isFinishing && !isDestroyed) {
            mediaHandler.postDelayed(monitor, delayMs)
        }
    }

    private fun stopMediaMonitor() {
        mediaMonitorGate.invalidate()
        mediaMonitor?.let { mediaHandler.removeCallbacks(it) }
        mediaMonitor = null
    }

    private fun startMediaMonitor(tab: BrowserTab) {
        // removeCallbacks() cannot cancel an evaluateJavascript callback already in flight.
        // A generation token must guard both the Runnable and every async WebView callback,
        // otherwise an old cycle can schedule itself again after this monitor is replaced.
        mediaMonitor?.let { mediaHandler.removeCallbacks(it) }
        val generation = mediaMonitorGate.begin()
        lateinit var monitor: Runnable
        monitor = object : Runnable {
            override fun run() {
                if (!mediaMonitorGate.isCurrent(generation) || isFinishing || isDestroyed) return
                if (activeTab == null) {
                    stopMediaMonitor()
                    return
                }

                if (privateMode || !backgroundPlaybackEnabled()) {
                    if (mediaPlaybackTab != null && Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                        mediaPlaybackTab?.webView?.setRendererPriorityPolicy(WebView.RENDERER_PRIORITY_BOUND, true)
                    }
                    if (mediaServiceActive) MediaPlaybackService.stop(this@MainActivity)
                    mediaServiceActive = false
                    mediaPlaybackTab?.let {
                        updateBackgroundPlaybackVisibilityRetention(it, false)
                        mediaRecoveryGate.endSession(it.id)
                    }
                    mediaPlaybackTab = null
                    // No background polling is needed while the feature is disabled.
                    mediaMonitor = null
                    mediaMonitorGate.invalidate()
                    return
                }

                val candidates = listOfNotNull(mediaPlaybackTab, activeTab)
                    .distinct()
                    .filter { it.url.startsWith("http") && it in tabs }
                    .take(2)

                fun inspect(index: Int) {
                    if (!mediaMonitorGate.isCurrent(generation) || isFinishing || isDestroyed) return
                    if (index >= candidates.size) {
                        if (mediaPlaybackTab == null && mediaServiceActive) {
                            MediaPlaybackService.stop(this@MainActivity)
                            mediaServiceActive = false
                        }
                        // Poll more frequently when an owner exists; otherwise the HTML
                        // "playing" bridge promotes the service immediately, with polling
                        // retained as a slower recovery fallback.
                        scheduleMediaMonitor(
                            monitor,
                            generation,
                            if (mediaPlaybackTab != null) 1_500L else 2_500L
                        )
                        return
                    }

                    val candidate = candidates[index]
                    candidate.webView.evaluateJavascript(
                        "(function(){return Array.from(document.querySelectorAll('audio,video')).some(function(m){return !m.paused&&!m.ended&&m.readyState>0;});})()"
                    ) { result ->
                        // A callback from a removed monitor must never continue the scan
                        // or enqueue another delayed cycle.
                        if (!mediaMonitorGate.isCurrent(generation) || this@MainActivity.isFinishing || this@MainActivity.isDestroyed()) {
                            return@evaluateJavascript
                        }
                        if (candidate !in tabs) {
                            inspect(index + 1)
                            return@evaluateJavascript
                        }

                        if (result == "true" || mediaPlaybackTab === candidate) {
                            android.util.Log.d(
                                "NQV-MediaPlayback",
                                "probe tabUrl=${candidate.url} title=${candidate.title} jsResult=$result enabled=${backgroundPlaybackEnabled()}"
                            )
                        }
                        if (result == "true" &&
                            (MediaPlaybackService.isPlaybackBlockedByUserIntent ||
                                MediaPlaybackService.isPausedByPage)
                        ) {
                            updateBackgroundPlaybackVisibilityRetention(candidate, mediaPlaying = false)
                            android.util.Log.i(
                                "NQV-MediaPlayback",
                                "MEDIA_MONITOR_PLAYING_IGNORED reason=user-intent-or-page-pause " +
                                    "generation=${MediaPlaybackService.currentPlaybackIntentGeneration()} " +
                                    "userBlocked=${MediaPlaybackService.isPlaybackBlockedByUserIntent} " +
                                    "pagePaused=${MediaPlaybackService.isPausedByPage}"
                            )
                        } else if (result == "true") {
                            val ownerChanged = mediaPlaybackTab !== candidate
                            if (ownerChanged) mediaRecoveryGate.beginSession(candidate.id)
                            val foregroundAlive = MediaPlaybackService.isForegroundActive()
                            mediaPlaybackTab = candidate
                            mediaNoPlaybackChecks = 0
                            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                                candidate.webView.setRendererPriorityPolicy(WebView.RENDERER_PRIORITY_IMPORTANT, false)
                            }
                            MediaPlaybackService.setActiveWebView(candidate.webView)
                            when {
                                !foregroundAlive && ownerChanged -> {
                                    android.util.Log.i(
                                        "NQV-MediaPlayback",
                                        "FGS_START_NEW_MEDIA_SESSION owner=${candidate.id} reason=owner-changed"
                                    )
                                    mediaServiceActive = MediaPlaybackService.start(
                                        this@MainActivity, candidate.title, candidate.url
                                    )
                                }
                                !foregroundAlive -> {
                                    mediaServiceActive = attemptMediaServiceRecovery(
                                        candidate,
                                        reason = "monitor-found-playing-media-but-service-not-foreground"
                                    )
                                }
                                ownerChanged || !mediaServiceActive -> {
                                    mediaServiceActive = MediaPlaybackService.resumeFromPage(
                                        this@MainActivity, candidate.title, candidate.url
                                    )
                                }
                                else -> mediaServiceActive = true
                            }
                            updateBackgroundPlaybackVisibilityRetention(candidate, mediaPlaying = true)
                            android.util.Log.i(
                                "NQV-MediaPlayback",
                                "MEDIA_OWNER_VERIFIED serviceCommandAccepted=$mediaServiceActive " +
                                    "foreground=${MediaPlaybackService.isForegroundActive()} ownerChanged=$ownerChanged"
                            )
                        } else if (mediaPlaybackTab === candidate) {
                            if (MediaPlaybackService.isPlaybackBlockedByUserIntent || MediaPlaybackService.isPausedByPage) {
                                updateBackgroundPlaybackVisibilityRetention(candidate, mediaPlaying = false)
                                android.util.Log.d(
                                    "NQV-MediaPlayback",
                                    "USER_INTENT_OWNER_RETAINED generation=" +
                                        MediaPlaybackService.currentPlaybackIntentGeneration()
                                )
                            } else if (activityInBackground) {
                                mediaNoPlaybackChecks = 0
                                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                                    candidate.webView.setRendererPriorityPolicy(WebView.RENDERER_PRIORITY_IMPORTANT, false)
                                }
                                MediaPlaybackService.setActiveWebView(candidate.webView)
                                if (!MediaPlaybackService.isForegroundActive()) {
                                    mediaServiceActive = attemptMediaServiceRecovery(
                                        candidate,
                                        reason = "background-owner-retained-but-service-not-foreground"
                                    )
                                } else {
                                    mediaServiceActive = true
                                }
                                updateBackgroundPlaybackVisibilityRetention(candidate, mediaPlaying = true)
                                android.util.Log.w(
                                    "NQV-MediaPlayback",
                                    "BACKGROUND_MEDIA_OWNER_RETAINED probe=$result serviceActive=$mediaServiceActive foreground=${MediaPlaybackService.isForegroundActive()}"
                                )
                            } else {
                                mediaNoPlaybackChecks += 1
                                android.util.Log.d("NQV-MediaPlayback", "NO_PLAYBACK_GRACE checks=$mediaNoPlaybackChecks")
                                if (mediaNoPlaybackChecks >= 5) {
                                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                                        candidate.webView.setRendererPriorityPolicy(WebView.RENDERER_PRIORITY_BOUND, true)
                                    }
                                    updateBackgroundPlaybackVisibilityRetention(candidate, mediaPlaying = false)
                                    mediaPlaybackTab = null
                                    mediaRecoveryGate.endSession(candidate.id)
                                    mediaNoPlaybackChecks = 0
                                }
                            }
                        }
                        inspect(index + 1)
                    }
                }
                inspect(0)
            }
        }
        mediaMonitor = monitor
        mediaHandler.post(monitor)
    }

    private fun flushCookiesAsync() {
        // Private profile data must never be flushed into a retained session store.
        if (privateMode) return
        val cookieThread = android.os.HandlerThread("NQV-Cookie-Flush").apply {
            isDaemon = true
            start()
        }
        val posted = Handler(cookieThread.looper).post {
            try {
                check(Looper.myLooper() === cookieThread.looper) {
                    "CookieManager.flush left its dedicated Looper"
                }
                CookieManager.getInstance().flush()
                android.util.Log.i(
                    "NQV-Cookies",
                    "COOKIE_FLUSH_COMPLETE|thread=" + Thread.currentThread().name
                )
            } catch (failure: Throwable) {
                android.util.Log.e("NQV-Cookies", "COOKIE_FLUSH_FAILED", failure)
            } finally {
                cookieThread.quitSafely()
            }
        }
        if (!posted) {
            cookieThread.quitSafely()
            android.util.Log.e("NQV-Cookies", "COOKIE_FLUSH_FAILED|stage=handler-post")
        }
    }

    override fun onResume() {
        val resumeStartedAt = android.os.SystemClock.elapsedRealtime()
        publishNavigationAcceptanceLifecycleBarrier(
            event = "resuming",
            resumed = false,
            background = true
        )
        val resumeGeneration = activityResumeGeneration
        activityInBackground = false
        if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
            navigationAcceptanceActivity = WeakReference(this)
            navigationAcceptanceActivityResumed = true
            navigationAcceptanceActivityResumedAtElapsedRealtimeMs = android.os.SystemClock.elapsedRealtime()
            publishNavigationAcceptanceOwnerState("resumed")
            persistNavigationSnapshotReadiness(this, null, "activity-resuming", false)
            scheduleSnapshotReadinessWatchdog(this, "activity-resume")
            android.util.Log.i(
                "NQV-NavigationState",
                "ACCEPTANCE_ACTIVITY_LIFECYCLE|event=resumed|activity=${javaClass.simpleName}|" +
                    "instance=${System.identityHashCode(this)}|pid=${android.os.Process.myPid()}"
            )
        }
        android.util.Log.i("NQV-MediaPlayback", "ACTIVITY_FOREGROUND_RESUMED mediaOwner=${mediaPlaybackTab != null}")
        measureMainThreadPhase("activity-super-onResume") { super.onResume() }
        if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
            val resumedWindowHasFocus = window.decorView.hasWindowFocus()
            publishNavigationAcceptanceWindowFocusBarrier(resumedWindowHasFocus)
            navigationAcceptanceWindowHasFocus = resumedWindowHasFocus
            publishNavigationAcceptanceOwnerState(
                "resume-window-focus",
                activityWindowHasFocusOverride = resumedWindowHasFocus
            )
            android.util.Log.i("NQV-NavigationState", "ACCEPTANCE_WINDOW_FOCUS|event=resume-state|hasFocus=" + navigationAcceptanceWindowHasFocus +
                "|instance=" + System.identityHashCode(this))
        }

        // Let the first resumed frame lay out native chrome, resume the WebViews,
        // then capture a focused immutable navigation cache before media-monitor work.
        val resumeAfterFirstFrame = object : Runnable {
            private var frameAttempts = 0
            override fun run() {
                if (resumeGeneration != activityResumeGeneration || activityInBackground ||
                    isFinishing || isDestroyed || !::root.isInitialized
                ) return
                val geometryReady = root.width > 0 && root.height > 0
                if (!geometryReady && frameAttempts < 3) {
                    frameAttempts += 1
                    root.postOnAnimation(this)
                    return
                }
                if (!geometryReady && (applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
                    android.util.Log.w(
                        "NQV-NavigationState",
                        "SNAPSHOT_CACHE_RESUME_GEOMETRY_UNAVAILABLE|attempts=" + frameAttempts +
                            "|width=" + root.width + "|height=" + root.height +
                            "|instance=" + System.identityHashCode(this@MainActivity)
                    )
                }

                if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
                    persistAcceptanceActivityLifecycle(this@MainActivity, "resumed")
                    android.util.Log.i("NQV-StartupTiming", "MAIN_PHASE|phase=onResume-foreground-ready|elapsedMs=" +
                        (android.os.SystemClock.elapsedRealtime() - resumeStartedAt).coerceAtLeast(0L) +
                        "|thread=" + Thread.currentThread().name + "|pid=" + android.os.Process.myPid() +
                        "|activity=" + javaClass.simpleName + "|frameAttempts=" + frameAttempts)
                }
                tabs.forEachIndexed { index, tab ->
                    measureMainThreadPhase("webview-onResume-" + index) {
                        (tab.webView as? NqvMediaWebView)?.setBackgroundPlaybackVisibilityRetention(false, "activity-resumed")
                        runCatching { tab.webView.onResume() }
                    }
                }
                if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
                    // Capture only after WebView.onResume has restored its focus state.
                    measureMainThreadPhase("navigation-cache-resume-entry") {
                        scheduleNavigationAcceptanceSnapshotCacheRefreshAfterFocus(
                            "activity-resumed-webview-ready", resumeGeneration
                        )
                        if (privateMode) {
                            schedulePrivateNavigationSnapshotFocusRecovery(
                                "activity-resumed", resumeGeneration
                            )
                        }
                    }
                }
                measureMainThreadPhase("media-monitor-resume") { activeTab?.let { startMediaMonitor(it) } }
                if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
                    android.util.Log.i("NQV-StartupTiming", "MAIN_PHASE|phase=onResume-total|elapsedMs=" +
                        (android.os.SystemClock.elapsedRealtime() - resumeStartedAt).coerceAtLeast(0L) +
                        "|thread=" + Thread.currentThread().name + "|pid=" + android.os.Process.myPid() +
                        "|activity=" + javaClass.simpleName + "|frameAttempts=" + frameAttempts)
                }
            }
        }
        root.postOnAnimation(resumeAfterFirstFrame)
        if (privateMode && (applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
            // This Handler backstop is independent of Choreographer's first-frame callback.
            uiHandler.postDelayed({
                if (resumeGeneration == activityResumeGeneration &&
                    navigationAcceptanceActivity?.get() === this@MainActivity &&
                    navigationAcceptanceActivityResumed && !activityInBackground &&
                    !isFinishing && !isDestroyed
                ) {
                    schedulePrivateNavigationSnapshotFocusRecovery(
                        "activity-resumed-handler-backstop", resumeGeneration
                    )
                }
            }, 48L)
        }
    }
    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) == 0) return
        if (navigationAcceptanceActivity?.get() !== this) {
            android.util.Log.i(
                "NQV-NavigationState",
                "ACCEPTANCE_WINDOW_FOCUS_STALE_ACTIVITY_IGNORED|activityInstanceId=" +
                    System.identityHashCode(this)
            )
            return
        }
        publishNavigationAcceptanceWindowFocusBarrier(hasFocus)
        navigationAcceptanceWindowHasFocus = hasFocus
        publishNavigationAcceptanceOwnerState(
            if (hasFocus) "window-focus-gained" else "window-focus-lost",
            activityWindowHasFocusOverride = hasFocus
        )
        if (!hasFocus) persistNavigationSnapshotReadiness(this, null, "window-focus-lost", false)
        android.util.Log.i(
            "NQV-NavigationState",
            "ACCEPTANCE_WINDOW_FOCUS|event=changed|hasFocus=$hasFocus|activity=${javaClass.simpleName}|" +
                "instance=${System.identityHashCode(this)}|resumed=$navigationAcceptanceActivityResumed"
        )
        if (!hasFocus || activityInBackground || isFinishing || isDestroyed || !::root.isInitialized) return

        if (dockPageIsVisible()) {
            restoreDockPageDescendantFocusAfterLayout(
                "window-focus",
                dockPageFocusedDescendant()
            )
        } else if (privateMode) {
            schedulePrivateNavigationSnapshotFocusRecovery(
                "window-focus", activityResumeGeneration
            )
        } else {
            scheduleNavigationAcceptanceSnapshotCacheRefreshAfterFocus(
                "window-focus", activityResumeGeneration
            )
        }
    }

    override fun onPause() {
        publishNavigationAcceptanceLifecycleBarrier(
            event = "paused",
            resumed = false,
            background = true
        )
        navigationAcceptanceFocusRefreshRunnable?.let(uiHandler::removeCallbacks)
        navigationAcceptanceFocusRefreshRunnable = null
        navigationAcceptanceFocusRefreshIdentity = null
        privateNavigationSnapshotFocusRecoveryRunnable?.let(uiHandler::removeCallbacks)
        privateNavigationSnapshotFocusRecoveryRunnable = null
        navigationAcceptanceCacheRefreshRunnable?.let(uiHandler::removeCallbacks)
        navigationAcceptanceCacheRefreshRunnable = null
        navigationAcceptanceFreshnessHeartbeatRunnable?.let(uiHandler::removeCallbacks)
        navigationAcceptanceFreshnessHeartbeatRunnable = null
        if (navigationAcceptanceActivity?.get() === this) {
            persistNavigationSnapshotReadiness(this, null, "activity-paused", false)
            android.util.Log.i(
                "NQV-NavigationState",
                "ACCEPTANCE_ACTIVITY_LIFECYCLE|event=paused|activity=${javaClass.simpleName}|" +
                    "instance=${System.identityHashCode(this)}|pid=${android.os.Process.myPid()}"
            )
        }
        if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
            persistAcceptanceActivityLifecycle(this, "paused")
        }
        android.util.Log.i("NQV-MediaPlayback", "ACTIVITY_BACKGROUND_ENTER mediaOwner=${mediaPlaybackTab != null} serviceActive=$mediaServiceActive")
        flushCookiesAsync()
        // Keep WebView media alive and immediately probe before the Activity loses foreground.
        // The monitor remains scheduled while this Activity is paused; the media FGS owns priority.
        // Promote an already-detected playback owner before the Activity leaves foreground.
        mediaPlaybackTab?.let { owner ->
            if (backgroundPlaybackEnabled() && !privateMode &&
                !MediaPlaybackService.isPlaybackBlockedByUserIntent &&
                !MediaPlaybackService.isPausedByPage
            ) {
                MediaPlaybackService.setActiveWebView(owner.webView)
                val serviceAlive = MediaPlaybackService.isForegroundActive()
                if (!mediaServiceActive || !serviceAlive) {
                    mediaServiceActive = if (serviceAlive) {
                        MediaPlaybackService.resumeFromPage(this, owner.title, owner.url)
                    } else {
                        android.util.Log.w(
                            "NQV-MediaPlayback",
                            "FGS_RECOVERY_ON_ACTIVITY_PAUSE localActive=$mediaServiceActive"
                        )
                        attemptMediaServiceRecovery(
                            owner,
                            reason = "activity-onPause-found-owner-but-service-not-foreground"
                        )
                    }
                }
                updateBackgroundPlaybackVisibilityRetention(owner, mediaPlaying = true)
                android.util.Log.i(
                    "NQV-MediaPlayback",
                    "BACKGROUND_FGS_HANDOFF accepted=$mediaServiceActive foreground=${MediaPlaybackService.isForegroundActive()}"
                )
            } else if (MediaPlaybackService.isPlaybackBlockedByUserIntent ||
                MediaPlaybackService.isPausedByPage
            ) {
                updateBackgroundPlaybackVisibilityRetention(owner, mediaPlaying = false)
                android.util.Log.i(
                    "NQV-MediaPlayback",
                    "BACKGROUND_FGS_HANDOFF_SUPPRESSED generation=${MediaPlaybackService.currentPlaybackIntentGeneration()} " +
                        "userIntentBlocked=${MediaPlaybackService.isPlaybackBlockedByUserIntent} pagePaused=${MediaPlaybackService.isPausedByPage}"
                )
            }
        }
        activeTab?.let { startMediaMonitor(it) }
        super.onPause()
    }

    @Suppress("DEPRECATION")
    override fun onBackPressed() {
        if (miniPlayer != null || fullscreenCustomView != null) {
            android.util.Log.i(
                "NQV-MiniPlayer",
                "VIDEO_BACK_DISPATCH mini=${miniPlayer != null} fullscreen=${fullscreenCustomView != null}"
            )
        }
        if (miniPlayer != null) {
            expandMiniPlayer()
            return
        }
        if (fullscreenCustomView != null) {
            closeVideoFullscreen()
            return
        }
        if (closeDockPage()) return
        val tab = activeTab
        val web = tab?.webView
        if (web?.canGoBack() == true) {
            tab?.let(::prepareForHistoryNavigation)
            web.goBack()
        } else if (privateMode) {
            showGlassDialog(AlertDialog.Builder(this)
                .setTitle("Đóng cửa sổ ẩn danh?")
                .setMessage("Tất cả tab ẩn danh sẽ đóng. Cookie, cache và dữ liệu phiên ẩn danh sẽ được xóa.")
                .setNegativeButton("Ở lại", null)
                .setPositiveButton("Đóng phiên") { _, _ -> finish() })
        } else if (!privateMode && mediaServiceActive && mediaPlaybackTab != null &&
            backgroundPlaybackEnabled()) {
            moveTaskToBack(true)
            showToast("NQV Browser tiếp tục phát nền. Dùng thông báo để điều khiển phát/tạm dừng.")
        } else {
            super.onBackPressed()
        }
    }

    override fun onPictureInPictureModeChanged(isInPictureInPictureMode: Boolean, newConfig: Configuration) {
        super.onPictureInPictureModeChanged(isInPictureInPictureMode, newConfig)
        android.util.Log.i("NQV-VideoTools", "PIP_MODE_CHANGED active=" + isInPictureInPictureMode)
        if (!isInPictureInPictureMode && pipPendingTabId != null) {
            pipPendingTabId = null
            setBrowserFullscreen(false)
        }
    }

    override fun onUserLeaveHint() {
        super.onUserLeaveHint()
    }

    override fun onDestroy() {
        requireMainLooper("onDestroy/WebView/CookieManager")
        if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0 &&
            navigationAcceptanceActivity?.get() === this
        ) {
            publishNavigationAcceptanceLifecycleBarrier(
                event = "destroyed",
                resumed = false,
                background = true,
                destroyed = true
            )
        }
        privateNavigationSnapshotFocusRecoveryRunnable?.let(uiHandler::removeCallbacks)
        privateNavigationSnapshotFocusRecoveryRunnable = null
        navigationAcceptanceFreshnessHeartbeatRunnable?.let(uiHandler::removeCallbacks)
        navigationAcceptanceFreshnessHeartbeatRunnable = null
        if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
            persistAcceptanceActivityLifecycle(this, "destroyed")
        }
        if (navigationAcceptanceActivity?.get() === this) {
            navigationAcceptanceActivity = null
        }
        android.util.Log.i(
            "NQV-NavigationState",
            "ACCEPTANCE_ACTIVITY_LIFECYCLE|event=destroyed|activity=${javaClass.simpleName}|" +
                "instance=${System.identityHashCode(this)}|pid=${android.os.Process.myPid()}"
        )
        acceptanceModalDialogs.clear()
        pageTranslationEngine?.close()
        pageTranslationEngine = null
        stopMediaMonitor()
        val retainedPlaybackWebView = if (!privateMode && mediaServiceActive &&
            backgroundPlaybackEnabled() && !MediaPlaybackService.isPlaybackBlockedByUserIntent &&
            !MediaPlaybackService.isPausedByPage) mediaPlaybackTab?.webView else null
        if (retainedPlaybackWebView == null) {
            if (mediaServiceActive) MediaPlaybackService.stop(this)
            else MediaPlaybackService.setActiveWebView(null)
        } else {
            mediaPlaybackTab?.let {
                updateBackgroundPlaybackVisibilityRetention(
                    it,
                    mediaPlaying = !MediaPlaybackService.isPlaybackBlockedByUserIntent &&
                        !MediaPlaybackService.isPausedByPage,
                    forceBackground = true
                )
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                retainedPlaybackWebView.setRendererPriorityPolicy(WebView.RENDERER_PRIORITY_IMPORTANT, false)
            }
            (retainedPlaybackWebView.parent as? ViewGroup)?.removeView(retainedPlaybackWebView)
            MediaPlaybackService.setActiveWebView(retainedPlaybackWebView)
            android.util.Log.i("NQV-MediaPlayback", "ACTIVITY_DESTROYED_WEBVIEW_RETAINED_FOR_FOREGROUND_SERVICE")
        }
        flushCookiesAsync()
        activeTab = null
        mediaPlaybackTab = null
        if (privateMode) {
            tabs.forEach { tab ->
                runCatching {
                    tab.webView.stopLoading()
                    tab.webView.loadUrl("about:blank")
                    tab.webView.clearHistory()
                    tab.webView.clearCache(true)
                    tab.webView.removeAllViews()
                    tab.webView.destroy()
                }
            }
            runCatching { WebStorage.getInstance().deleteAllData() }
            runCatching {
                val cookieManager = CookieManager.getInstance()
                cookieManager.removeAllCookies {
                    runCatching { cookieManager.flush() }
                    Handler(Looper.getMainLooper()).postDelayed({
                        android.os.Process.killProcess(android.os.Process.myPid())
                    }, 200)
                }
            }
            // Safety fallback in case the WebView cookie callback is not delivered.
            Handler(Looper.getMainLooper()).postDelayed({
                android.os.Process.killProcess(android.os.Process.myPid())
            }, 1200)
        } else {
            tabs.forEach { tab ->
                if (tab.webView === retainedPlaybackWebView) return@forEach
                runCatching {
                    tab.webView.stopLoading()
                    tab.webView.removeAllViews()
                    tab.webView.destroy()
                }
            }
        }
        tabs.clear()
        super.onDestroy()
    }
}

/** Mesh gradient behind the internal start page and translucent browser chrome. */
private class NqvMeshBackdropDrawable(private val dark: Boolean) : android.graphics.drawable.Drawable() {
    private val paint = android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG)
    private val boundsRect = android.graphics.RectF()

    override fun draw(canvas: android.graphics.Canvas) {
        boundsRect.set(bounds)
        if (boundsRect.isEmpty) return
        paint.style = android.graphics.Paint.Style.FILL
        paint.shader = android.graphics.LinearGradient(
            0f, boundsRect.top, boundsRect.width(), boundsRect.bottom,
            if (dark) intArrayOf(Color.rgb(10, 10, 12), Color.rgb(15, 15, 23))
            else intArrayOf(Color.rgb(242, 244, 248), Color.rgb(224, 231, 255)),
            null, android.graphics.Shader.TileMode.CLAMP
        )
        canvas.drawRect(boundsRect, paint)
        paint.shader = null
        val radius = maxOf(boundsRect.width(), boundsRect.height()) * 0.68f
        val blobs = if (dark) listOf(
            Triple(boundsRect.width() * 0.12f, boundsRect.height() * 0.13f, Color.rgb(40, 74, 148)),
            Triple(boundsRect.width() * 0.88f, boundsRect.height() * 0.28f, Color.rgb(85, 53, 145)),
            Triple(boundsRect.width() * 0.26f, boundsRect.height() * 0.84f, Color.rgb(35, 66, 112))
        ) else listOf(
            Triple(boundsRect.width() * 0.12f, boundsRect.height() * 0.10f, Color.rgb(147, 205, 255)),
            Triple(boundsRect.width() * 0.88f, boundsRect.height() * 0.22f, Color.rgb(205, 180, 255)),
            Triple(boundsRect.width() * 0.23f, boundsRect.height() * 0.84f, Color.rgb(173, 235, 220))
        )
        blobs.forEachIndexed { index, blob ->
            val alpha = if (dark) 78 - index * 10 else 92 - index * 12
            paint.shader = android.graphics.RadialGradient(
                blob.first, blob.second, radius,
                intArrayOf(Color.argb(alpha, Color.red(blob.third), Color.green(blob.third), Color.blue(blob.third)), Color.TRANSPARENT),
                floatArrayOf(0f, 1f), android.graphics.Shader.TileMode.CLAMP
            )
            canvas.drawRect(boundsRect, paint)
        }
        paint.shader = null
    }

    override fun setAlpha(alpha: Int) { paint.alpha = alpha; invalidateSelf() }
    override fun setColorFilter(colorFilter: android.graphics.ColorFilter?) { paint.colorFilter = colorFilter; invalidateSelf() }
    @Deprecated("Drawable opacity is intentionally opaque")
    override fun getOpacity(): Int = android.graphics.PixelFormat.OPAQUE
}

/** Layered translucent capsule with a bright upper specular rim and a softer inner bevel. */
private class NqvDockGlassDrawable(
    private val density: Float,
    private val dark: Boolean
) : android.graphics.drawable.Drawable() {
    private val paint = android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG)
    private val rect = android.graphics.RectF()
    private val edge = android.graphics.Path()

    override fun draw(canvas: android.graphics.Canvas) {
        rect.set(bounds)
        if (rect.isEmpty) return
        val radius = 32f * density
        paint.style = android.graphics.Paint.Style.FILL
        paint.shader = android.graphics.LinearGradient(
            rect.left, rect.top, rect.left, rect.bottom,
            if (dark) intArrayOf(Color.argb(132, 34, 45, 68), Color.argb(108, 20, 31, 51))
            else intArrayOf(Color.argb(142, 255, 255, 255), Color.argb(112, 232, 242, 255)),
            null, android.graphics.Shader.TileMode.CLAMP
        )
        canvas.drawRoundRect(rect, radius, radius, paint)
        paint.shader = null

        val inner = android.graphics.RectF(rect).apply { inset(0.75f * density, 0.75f * density) }
        paint.style = android.graphics.Paint.Style.STROKE
        paint.strokeWidth = maxOf(0.7f, density)
        paint.color = if (dark) Color.argb(38, 255, 255, 255) else Color.argb(77, 255, 255, 255)
        canvas.drawRoundRect(inner, radius - density, radius - density, paint)

        edge.reset()
        edge.moveTo(rect.left + radius, rect.top + 0.75f * density)
        edge.quadTo(rect.left + 0.25f * density, rect.top + 0.75f * density, rect.left + 0.75f * density, rect.top + radius)
        edge.moveTo(rect.right - radius, rect.top + 0.75f * density)
        edge.quadTo(rect.right - 0.25f * density, rect.top + 0.75f * density, rect.right - 0.75f * density, rect.top + radius)
        paint.strokeWidth = 1.1f * density
        paint.shader = android.graphics.LinearGradient(
            rect.left, rect.top, rect.right, rect.top,
            intArrayOf(Color.argb(204, 255, 255, 255), Color.argb(128, 255, 255, 255), Color.argb(204, 255, 255, 255)),
            null, android.graphics.Shader.TileMode.CLAMP
        )
        canvas.drawPath(edge, paint)
        paint.shader = null

        val bevel = android.graphics.RectF(rect).apply { inset(1.6f * density, 1.6f * density) }
        paint.strokeWidth = 0.55f * density
        paint.color = if (dark) Color.argb(24, 255, 255, 255) else Color.argb(45, 255, 255, 255)
        canvas.drawRoundRect(bevel, radius - 1.5f * density, radius - 1.5f * density, paint)
        paint.style = android.graphics.Paint.Style.FILL
    }

    override fun setAlpha(alpha: Int) { paint.alpha = alpha; invalidateSelf() }
    override fun setColorFilter(colorFilter: android.graphics.ColorFilter?) { paint.colorFilter = colorFilter; invalidateSelf() }
    @Deprecated("Drawable opacity is intentionally translucent")
    override fun getOpacity(): Int = android.graphics.PixelFormat.TRANSLUCENT
}
