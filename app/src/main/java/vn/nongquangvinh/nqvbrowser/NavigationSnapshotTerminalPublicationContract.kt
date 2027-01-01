package vn.nongquangvinh.nqvbrowser

import android.content.Context
import org.json.JSONObject
import java.io.File
import java.security.MessageDigest

/** Verifies exact receiver-side AtomicFile evidence before a navigation receipt can say published. */
internal object NavigationSnapshotTerminalPublicationContract {
    data class Request(val requestId: String, val outcome: String, val processName: String,
        val processId: Int, val processInstanceId: String, val receiverThread: String)
    data class Snapshot(
        val requestId: String, val source: String, val ready: Boolean, val readyFailuresEmpty: Boolean,
        val activity: String, val activityInstanceId: Int, val processId: Int, val processName: String,
        val processInstanceId: String, val lifecycleGeneration: Long, val ownerStateSequence: Long,
        val uiStateRevision: Long, val activityResumed: Boolean, val activityForeground: Boolean,
        val activityInBackground: Boolean, val activityFinishing: Boolean, val activityDestroyed: Boolean,
        val privateMode: Boolean, val tabId: String, val pageKind: String,
        val activeTabNavigationGeneration: Long, val cacheRevision: Long, val capturedAtElapsedRealtimeMs: Long,
        val cacheAgeMs: Long, val webViewUrl: String, val webViewTitle: String
    )
    data class Progress(
        val requestId: String, val kind: String, val state: String, val activity: String,
        val activityInstanceId: Int, val processId: Int, val processName: String, val processInstanceId: String,
        val lifecycleGeneration: Long, val ownerStateSequence: Long, val uiStateRevision: Long,
        val activityResumed: Boolean, val activityForeground: Boolean, val activityInBackground: Boolean,
        val activityFinishing: Boolean, val activityDestroyed: Boolean, val activeTabId: String, val pageKind: String,
        val writerThread: String, val startedThread: String, val queuedThread: String,
        val queuedAtElapsedRealtimeMs: Long, val startedAtElapsedRealtimeMs: Long, val finishedAtElapsedRealtimeMs: Long,
        val callbackStartedAtElapsedRealtimeMs: Long?, val callbackFinishedAtElapsedRealtimeMs: Long?,
        val callbackEvent: String, val queueWaitMeasuredFrom: String, val queueWaitMs: Long, val detail: String
    )
    data class Proof(
        val valid: Boolean, val reason: String, val snapshotBytes: Int = 0, val snapshotSha256: String = "",
        val snapshotFileName: String = "", val snapshotRevision: Long = 0L, val revisionBefore: Long = 0L,
        val revisionAfter: Long = 0L,
        val tabId: String = "", val pageKind: String = "", val privateMode: Boolean = false,
        val activity: String = "", val activityInstanceId: Int = 0, val processId: Int = 0,
        val processName: String = "", val processInstanceId: String = "", val lifecycleGeneration: Long = 0L,
        val ownerStateSequence: Long = 0L, val uiStateRevision: Long = 0L,
        val activeTabNavigationGeneration: Long = 0L
    ) {
        fun receiptFields(): Map<String, Any> = linkedMapOf(
            "terminalProofStatus" to if (valid) "valid" else "invalid",
            "terminalProofFailure" to reason,
            "publishedSnapshotBytes" to snapshotBytes,
            "publishedSnapshotSha256" to snapshotSha256,
            "snapshotFileName" to snapshotFileName,
            "snapshotSource" to "immutable-main-thread-cache",
            "publishedRevision" to snapshotRevision,
            "snapshotCacheRevision" to snapshotRevision,
            "revisionBefore" to revisionBefore,
            "revisionAfter" to revisionAfter,
            "latestCacheRevision" to revisionAfter,
            "tabId" to tabId,
            "pageKind" to pageKind,
            "privateMode" to privateMode,
            "activity" to activity,
            "activityInstanceId" to activityInstanceId,
            "processId" to processId,
            "processName" to processName,
            "processInstanceId" to processInstanceId,
            "activityLifecycleGeneration" to lifecycleGeneration,
            "activityOwnerStateSequence" to ownerStateSequence,
            "uiStateRevision" to uiStateRevision,
            "activeTabNavigationGeneration" to activeTabNavigationGeneration,
            "callbackStarted" to false,
            "callbackEvent" to "none"
        )
    }

    fun verify(request: Request, snapshot: Snapshot?, progress: Progress?, snapshotBytes: ByteArray?,
               snapshotFileName: String): Proof {
        fun reject(reason: String) = Proof(false, reason, snapshotFileName = snapshotFileName)
        val privateExpected = request.processName.endsWith(":private")
        val expectedActivity = if (privateExpected) "PrivateActivity" else "MainActivity"
        val expectedThread = if (privateExpected) "NQV-Acceptance-private" else "NQV-Acceptance-main"
        if (request.requestId.isBlank() || request.requestId.length > 80 ||
            request.requestId.any { !it.isLetterOrDigit() && it != '-' && it != '_' }
        ) return reject("request-id-invalid")
        if (request.outcome.substringBefore('|').substringBefore(';') != "published") return reject("outcome-not-published")
        if (request.processName.isBlank() || request.processId <= 0 || request.processInstanceId.isBlank()) {
            return reject("receiver-process-identity-invalid")
        }
        if (request.receiverThread != expectedThread) return reject("receiver-thread-owner-mismatch")
        if (snapshotBytes == null || snapshotBytes.isEmpty()) return reject("snapshot-bytes-missing")
        val s = snapshot ?: return reject("snapshot-json-missing")
        val p = progress ?: return reject("progress-atomicfile-missing")
        val expectedFile = "nqv-navigation-${request.requestId}.json"
        if (snapshotFileName != expectedFile) return reject("snapshot-file-name-mismatch")
        if (s.requestId != request.requestId) return reject("snapshot-request-id-mismatch")
        if (s.source != "immutable-main-thread-cache") return reject("snapshot-source-mismatch")
        if (!s.ready || !s.readyFailuresEmpty) return reject("snapshot-not-ready")
        if (s.activity != expectedActivity) return reject("snapshot-activity-mismatch")
        if (s.processName != request.processName) return reject("snapshot-process-name-mismatch")
        if (s.processId != request.processId) return reject("snapshot-process-id-mismatch")
        if (s.processInstanceId != request.processInstanceId) return reject("snapshot-process-instance-mismatch")
        if (s.activityInstanceId <= 0) return reject("snapshot-activity-instance-invalid")
        if (!s.activityResumed || !s.activityForeground || s.activityInBackground || s.activityFinishing || s.activityDestroyed) {
            return reject("snapshot-activity-owner-not-live")
        }
        if (s.privateMode != privateExpected) return reject("snapshot-private-owner-mismatch")
        if (s.tabId.isBlank() || s.pageKind !in setOf("home", "website", "other")) return reject("snapshot-tab-page-identity-invalid")
        if (s.lifecycleGeneration <= 0L || s.ownerStateSequence <= 0L || s.uiStateRevision <= 0L ||
            s.activeTabNavigationGeneration < 0L) return reject("snapshot-owner-revision-invalid")
        if (s.cacheRevision <= 0L || s.capturedAtElapsedRealtimeMs <= 0L ||
            s.cacheAgeMs !in 0L..15_000L) return reject("snapshot-cache-revision-or-age-invalid")
        if (s.webViewUrl.isBlank() || s.webViewTitle.isBlank()) return reject("snapshot-page-payload-missing")
        if (p.requestId != request.requestId) return reject("progress-request-id-mismatch")
        if (p.kind != "navigation" || p.state != "published") return reject("progress-not-terminal-published")
        if (p.activity != expectedActivity || p.activityInstanceId != s.activityInstanceId) return reject("progress-activity-owner-mismatch")
        if (p.processName != request.processName || p.processId != request.processId ||
            p.processInstanceId != request.processInstanceId) return reject("progress-process-owner-mismatch")
        if (p.lifecycleGeneration != s.lifecycleGeneration || p.ownerStateSequence != s.ownerStateSequence ||
            p.uiStateRevision != s.uiStateRevision) return reject("progress-owner-revision-mismatch")
        if (p.activeTabId != s.tabId || p.pageKind != s.pageKind) return reject("progress-tab-page-mismatch")
        if (!p.activityResumed || !p.activityForeground || p.activityInBackground ||
            p.activityFinishing || p.activityDestroyed) return reject("progress-activity-owner-not-live")
        if (p.writerThread != request.receiverThread || p.startedThread != request.receiverThread ||
            p.queuedThread != request.receiverThread) return reject("progress-receiver-thread-mismatch")
        if (p.queueWaitMeasuredFrom != "receiver-entry" || p.queuedAtElapsedRealtimeMs <= 0L ||
            p.startedAtElapsedRealtimeMs < p.queuedAtElapsedRealtimeMs ||
            p.finishedAtElapsedRealtimeMs < p.startedAtElapsedRealtimeMs ||
            p.queueWaitMs != p.startedAtElapsedRealtimeMs - p.queuedAtElapsedRealtimeMs) {
            return reject("progress-lifecycle-clock-invalid")
        }
        if (p.callbackEvent != "none" || p.callbackStartedAtElapsedRealtimeMs != null ||
            p.callbackFinishedAtElapsedRealtimeMs != null) return reject("immutable-cache-callback-must-not-be-claimed")
        val detail = parseDetail(p.detail)
        if (detail["source"] != "immutable-main-thread-cache") return reject("progress-source-mismatch")
        if (detail["path"] != "cache/$expectedFile") return reject("progress-snapshot-path-mismatch")
        val actualBytes = snapshotBytes.size
        val detailBytes = detail["bytes"]?.toIntOrNull() ?: return reject("progress-snapshot-bytes-missing")
        if (detailBytes <= 0 || detailBytes != actualBytes) return reject("progress-snapshot-bytes-mismatch")
        val revisionBefore = detail["revisionBefore"]?.toLongOrNull() ?: return reject("progress-revision-before-missing")
        val revisionAfter = detail["revisionAfter"]?.toLongOrNull() ?: return reject("progress-revision-after-missing")
        if (revisionBefore <= 0L || revisionAfter < revisionBefore) return reject("progress-revision-transition-invalid")
        if (s.cacheRevision != revisionBefore) return reject("snapshot-candidate-revision-mismatch")
        if (detail["activityLifecycleGeneration"]?.toLongOrNull() != s.lifecycleGeneration ||
            detail["ownerStateSequence"]?.toLongOrNull() != s.ownerStateSequence ||
            detail["activeTabNavigationGeneration"]?.toLongOrNull() != s.activeTabNavigationGeneration) {
            return reject("progress-terminal-owner-detail-mismatch")
        }
        if (detail["owner"] != expectedActivity || detail["instance"]?.toIntOrNull() != s.activityInstanceId ||
            detail["pid"]?.toIntOrNull() != request.processId) return reject("progress-terminal-receiver-detail-mismatch")
        val sha = MessageDigest.getInstance("SHA-256").digest(snapshotBytes)
            .joinToString("") { "%02x".format(it) }
        return Proof(true, "", actualBytes, sha, expectedFile, revisionBefore, revisionBefore, revisionAfter,
            s.tabId, s.pageKind, s.privateMode, expectedActivity, s.activityInstanceId,
            request.processId, request.processName, request.processInstanceId,
            s.lifecycleGeneration, s.ownerStateSequence, s.uiStateRevision, s.activeTabNavigationGeneration)
    }

    fun read(context: Context, requestId: String, outcome: String, processName: String, processId: Int,
             processInstanceId: String, receiverThread: String): Proof {
        val fileName = "nqv-navigation-$requestId.json"
        val snapshotFile = File(context.cacheDir, fileName)
        val progressFile = File(context.cacheDir, "nqv-navigation-progress-$requestId.json")
        val bytes = runCatching { if (snapshotFile.isFile) snapshotFile.readBytes() else null }.getOrNull()
        if (bytes == null || bytes.isEmpty()) return Proof(false, "snapshot-file-missing-or-empty", snapshotFileName = fileName)
        val sj = runCatching { JSONObject(String(bytes, Charsets.UTF_8)) }.getOrNull()
            ?: return Proof(false, "snapshot-json-invalid", snapshotFileName = fileName)
        val pj = runCatching { if (progressFile.isFile) JSONObject(progressFile.readText(Charsets.UTF_8)) else null }.getOrNull()
            ?: return Proof(false, "progress-file-missing-or-invalid", snapshotFileName = fileName)
        val s = Snapshot(
            sj.optString("requestId"), sj.optString("snapshotSource"), sj.optBoolean("ready", false),
            sj.optJSONArray("readyFailures")?.length() == 0, sj.optString("activity"),
            sj.optInt("activityInstanceId", 0), sj.optInt("processId", 0), sj.optString("processName"),
            sj.optString("processInstanceId"), sj.optLong("activityLifecycleGeneration", 0L),
            sj.optLong("activityOwnerStateSequence", 0L), sj.optLong("uiStateRevision", 0L),
            sj.optBoolean("activityResumed", false), sj.optBoolean("activityForeground", false),
            sj.optBoolean("activityInBackground", true), sj.optBoolean("activityFinishing", true),
            sj.optBoolean("activityDestroyed", true), sj.optBoolean("privateMode", false),
            sj.optString("tabId"), sj.optString("pageKind"), sj.optLong("activeTabNavigationGeneration", -1L),
            sj.optLong("snapshotCacheRevision", 0L), sj.optLong("snapshotCapturedAtElapsedRealtimeMs", 0L),
            sj.optLong("snapshotCacheAgeMs", -1L), sj.optString("webViewUrl"), sj.optString("webViewTitle")
        )
        val p = Progress(
            pj.optString("requestId"), pj.optString("kind"), pj.optString("state"), pj.optString("activity"),
            pj.optInt("activityInstanceId", 0), pj.optInt("processId", 0), pj.optString("processName"),
            pj.optString("processInstanceId"), pj.optLong("activityLifecycleGeneration", 0L),
            pj.optLong("activityOwnerStateSequence", 0L), pj.optLong("uiStateRevision", 0L),
            pj.optBoolean("activityResumed", false), pj.optBoolean("activityForeground", false),
            pj.optBoolean("activityInBackground", true), pj.optBoolean("activityFinishing", true),
            pj.optBoolean("activityDestroyed", true), pj.optString("activeTabId"), pj.optString("pageKind"),
            pj.optString("writerThread"), pj.optString("startedThread"), pj.optString("queuedThread"),
            pj.optLong("queuedAtElapsedRealtimeMs", 0L), pj.optLong("startedAtElapsedRealtimeMs", 0L),
            pj.optLong("finishedAtElapsedRealtimeMs", 0L),
            if (pj.isNull("callbackStartedAtElapsedRealtimeMs")) null else pj.optLong("callbackStartedAtElapsedRealtimeMs", 0L),
            if (pj.isNull("callbackFinishedAtElapsedRealtimeMs")) null else pj.optLong("callbackFinishedAtElapsedRealtimeMs", 0L),
            pj.optString("callbackEvent"), pj.optString("queueWaitMeasuredFrom"),
            pj.optLong("queueWaitMs", -1L), pj.optString("detail")
        )
        return verify(Request(requestId, outcome, processName, processId, processInstanceId, receiverThread),
            s, p, bytes, fileName)
    }

    private fun parseDetail(detail: String): Map<String, String> = detail.split(';').mapNotNull { part ->
        val index = part.indexOf('=')
        if (index <= 0) null else part.substring(0, index).trim() to part.substring(index + 1).trim()
    }.toMap()
}
