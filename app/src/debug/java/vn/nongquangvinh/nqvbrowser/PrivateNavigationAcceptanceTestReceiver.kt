package vn.nongquangvinh.nqvbrowser

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.util.Log

/**
 * Debug-only navigation/input bridge hosted inside the isolated :private process.
 *
 * PrivateActivity has its own process and therefore its own MainActivity companion
 * state. The regular-process receiver cannot see its live Activity reference. This
 * receiver mirrors the acceptance-only contract without moving private tab data
 * into the regular process or shipping any receiver in Release.
 */
class PrivateNavigationAcceptanceTestReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if ((context.applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE) == 0) {
            Log.w(TAG, "SNAPSHOT_REJECTED releaseBuild=true")
            return
        }
        val requestId = intent.getStringExtra(EXTRA_REQUEST_ID).orEmpty()
        if (requestId.isBlank() || requestId.length > 80 ||
            requestId.any { !it.isLetterOrDigit() && it != '-' && it != '_' }
        ) {
            Log.w(TAG, "DEBUG_COMMAND_REJECTED invalidRequestId action=" + intent.action)
            setResultCode(400)
            setResultData("invalid-request-id")
            return
        }
        when (intent.action) {
            ACTION_NAVIGATION_SNAPSHOT -> {
                if (!beginDispatch(context, requestId, "navigation", intent.action.orEmpty())) return
                val outcome = MainActivity.requestNavigationAcceptanceSnapshot(context, requestId)
                publishDispatchReceipt(context, requestId, "navigation", outcome)
            }
            ACTION_UI_TREE_SNAPSHOT -> {
                if (!beginDispatch(context, requestId, "ui-tree", intent.action.orEmpty())) return
                val outcome = MainActivity.requestAcceptanceUiTreeSnapshot(context, requestId)
                publishDispatchReceipt(context, requestId, "ui-tree", outcome)
            }
            ACTION_SET_ACCEPTANCE_INPUT -> {
                val target = intent.getStringExtra(EXTRA_INPUT_TARGET).orEmpty()
                val expectedTabId = intent.getStringExtra(EXTRA_INPUT_TAB_ID).orEmpty()
                val encoded = intent.getStringExtra(EXTRA_INPUT_VALUE_B64).orEmpty()
                if (expectedTabId.isBlank() || expectedTabId.length > 80 ||
                    encoded.isBlank() || encoded.length > 8192
                ) {
                    Log.w(TAG, "INPUT_REQUEST_REJECTED|id=$requestId|reason=invalid-payload")
                    return
                }
                val value = runCatching {
                    String(android.util.Base64.decode(encoded, android.util.Base64.DEFAULT), Charsets.UTF_8)
                }.getOrElse {
                    Log.w(TAG, "INPUT_REQUEST_REJECTED|id=$requestId|reason=invalid-base64")
                    return
                }
                val accepted = MainActivity.requestAcceptanceInput(
                    context, requestId, target, expectedTabId, value
                )
                Log.i(
                    TAG,
                    "INPUT_REQUEST|id=$requestId|target=$target|expectedTabId=$expectedTabId|" +
                        "length=${value.length}|accepted=$accepted"
                )
            }
        }
    }


    /**
     * Persist receiver-entry evidence before touching the Activity/WebView main Looper.
     * A host-side adb timeout can happen while this receiver is still queued or running.
     * Each nonce owns its own ingress/dispatch/snapshot files; duplicate nonces must never
     * execute a second snapshot writer against the same AtomicFile paths.
     */
    private fun beginDispatch(context: Context, requestId: String, kind: String, action: String): Boolean {
        val ingressFile = java.io.File(
            context.cacheDir,
            "nqv-$kind-ingress-$requestId.json"
        )
        val dispatchFile = java.io.File(
            context.cacheDir,
            "nqv-$kind-dispatch-$requestId.json"
        )
        val processName = if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.P) {
            android.app.Application.getProcessName()
        } else context.packageName
        val pid = android.os.Process.myPid()

        if (ingressFile.isFile || dispatchFile.isFile) {
            val cachedReceipt = runCatching {
                if (dispatchFile.isFile) {
                    org.json.JSONObject(dispatchFile.readText(Charsets.UTF_8))
                } else null
            }.getOrNull()
            val cachedMatches = cachedReceipt != null &&
                cachedReceipt.optString("requestId") == requestId &&
                cachedReceipt.optString("kind") == kind
            if (cachedMatches) {
                val accepted = cachedReceipt?.optBoolean("accepted", false) == true
                val outcome = cachedReceipt?.optString("detail")
                    .orEmpty()
                    .ifBlank { cachedReceipt?.optString("outcome").orEmpty() }
                setResultCode(if (accepted) 100 else 400)
                setResultData("$outcome|requestId=$requestId|kind=$kind")
            } else {
                setResultCode(202)
                setResultData(
                    "duplicate-request-incomplete|requestId=$requestId|kind=$kind|" +
                        "process=$processName|pid=$pid"
                )
            }
            Log.w(
                TAG,
                "DISPATCH_DUPLICATE_NONCE|id=$requestId|kind=$kind|cachedReceipt=$cachedMatches|" +
                    "process=$processName|pid=$pid"
            )
            return false
        }

        val marker = org.json.JSONObject()
            .put("requestId", requestId)
            .put("kind", kind)
            .put("state", "receiver-entered")
            .put("action", action)
            .put("receiverProcess", processName)
            .put("receiverPid", pid)
            .put("processInstanceId", NQVBApplication.processInstanceId)
            .put("receiverThread", Thread.currentThread().name)
            .put("receiverInstanceId", System.identityHashCode(this))
            .put("receiverElapsedRealtimeMs", android.os.SystemClock.elapsedRealtime())
            .put("cacheFile", ingressFile.name)
        runCatching {
            val atomicFile = android.util.AtomicFile(ingressFile)
            val output = atomicFile.startWrite()
            try {
                output.write(marker.toString().toByteArray(Charsets.UTF_8))
                atomicFile.finishWrite(output)
            } catch (error: Throwable) {
                atomicFile.failWrite(output)
                throw error
            }
        }.onFailure { error ->
            Log.e(TAG, "DISPATCH_INGRESS_WRITE_FAILED|id=$requestId|kind=$kind", error)
        }
        Log.i(
            TAG,
            "DISPATCH_INGRESS|id=$requestId|kind=$kind|state=receiver-entered|" +
                "process=$processName|pid=$pid|path=${ingressFile.name}|bytes=${ingressFile.length()}"
        )
        return true
    }

    private fun publishDispatchReceipt(

        context: Context,
        requestId: String,
        kind: String,
        outcome: String
    ) {
        // Keep the status token independent from the identity key/value payload.
        // Older test builds emitted ';' while current builds emit '|'.
        val outcomeStatus = outcome.substringBefore('|').substringBefore(';')
        val queued = outcomeStatus == "queued"
        val processName = if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.P) {
            android.app.Application.getProcessName()
        } else context.packageName
        val receiverPid = android.os.Process.myPid()
        val receiverProcessInstanceId = NQVBApplication.processInstanceId
        val receiverThread = Thread.currentThread().name
        val terminalProofRequired = kind == "navigation" && outcomeStatus == "published"
        val terminalProof = if (terminalProofRequired) {
            NavigationSnapshotTerminalPublicationContract.read(
                context, requestId, outcome, processName, receiverPid,
                receiverProcessInstanceId, receiverThread
            )
        } else null
        val proofValid = terminalProof?.valid == true
        val published = outcomeStatus == "published" && (!terminalProofRequired || proofValid)
        val accepted = queued || published
        val persistedOutcomeStatus = if (terminalProofRequired && !proofValid) "publish-invalid" else outcomeStatus
        val persistedDetail = if (terminalProofRequired && !proofValid) {
            "publish-invalid|requestId=$requestId|kind=$kind|terminalProofFailure=" +
                (terminalProof?.reason ?: "proof-unavailable")
        } else outcome
        val receipt = org.json.JSONObject()
            .put("requestId", requestId)
            .put("kind", kind)
            .put("outcome", persistedOutcomeStatus)
            .put("detail", persistedDetail)
            .put("terminalProofStatus", when {
                !terminalProofRequired -> "not-required"
                proofValid -> "valid"
                else -> "invalid"
            })
            .put("terminalProofFailure", terminalProof?.reason.orEmpty())
            .put("accepted", accepted)
            .put("queued", queued)
            .put("published", published)
            .put("receiverProcess", processName)
            .put("receiverPid", receiverPid)
            .put("processInstanceId", receiverProcessInstanceId)
            .put("receiverThread", receiverThread)
            .put("receiverInstanceId", System.identityHashCode(this))
            .put("elapsedRealtimeMs", android.os.SystemClock.elapsedRealtime())
        terminalProof?.takeIf { it.valid }?.receiptFields()?.forEach { (key, value) ->
            receipt.put(key, value)
        }
        val file = java.io.File(context.cacheDir, "nqv-$kind-dispatch-$requestId.json")
        var receiptError = ""
        runCatching {
            val atomicFile = android.util.AtomicFile(file)
            val output = atomicFile.startWrite()
            try {
                output.write(receipt.toString().toByteArray(Charsets.UTF_8))
                atomicFile.finishWrite(output)
            } catch (error: Throwable) {
                atomicFile.failWrite(output)
                throw error
            }
        }.onFailure {
            receiptError = it.javaClass.simpleName + ":" + (it.message ?: "")
            Log.e(TAG, "DISPATCH_RECEIPT_WRITE_FAILED|id=$requestId|kind=$kind", it)
        }
        setResultCode(if (accepted && receiptError.isBlank()) 100 else 400)
        // The ordered response is nonce-bound too, for the case where a later
        // run-as read cannot see the AtomicFile sidecar.
        val resultDetail = persistedDetail + "|requestId=" + requestId + "|kind=" + kind +
            "|receiverProcess=" + processName +
            "|receiverPid=" + android.os.Process.myPid() +
            "|processInstanceId=" + NQVBApplication.processInstanceId +
            "|receiverThread=" + Thread.currentThread().name +
            "|receiverInstanceId=" + System.identityHashCode(this)
        setResultData(
            if (receiptError.isBlank()) resultDetail
            else resultDetail + "|receipt-write-failed=" + receiptError
        )
        Log.i(
            TAG,
            "DISPATCH_RECEIPT|id=$requestId|kind=$kind|accepted=$accepted|queued=$queued|published=$published|" +
                "terminalProofStatus=${receipt.optString("terminalProofStatus")}|terminalProofFailure=${receipt.optString("terminalProofFailure")}|" +
                "process=$processName|pid=$receiverPid|path=${file.name}|" +
                "bytes=${file.length()}|outcome=$persistedDetail|receiptError=$receiptError"
        )
    }

    companion object {
        const val ACTION_NAVIGATION_SNAPSHOT =
            "vn.nongquangvinh.nqvbrowser.action.DEBUG_PRIVATE_NAVIGATION_SNAPSHOT"
        const val ACTION_UI_TREE_SNAPSHOT =
            "vn.nongquangvinh.nqvbrowser.action.DEBUG_PRIVATE_UI_TREE_SNAPSHOT"
        const val EXTRA_REQUEST_ID = "requestId"
        const val ACTION_SET_ACCEPTANCE_INPUT =
            "vn.nongquangvinh.nqvbrowser.action.DEBUG_PRIVATE_SET_ACCEPTANCE_INPUT"
        const val EXTRA_INPUT_TARGET = "target"
        const val EXTRA_INPUT_TAB_ID = "expectedTabId"
        const val EXTRA_INPUT_VALUE_B64 = "valueB64"
        private const val TAG = "NQV-NavigationState"
    }
}
