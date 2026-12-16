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
                val outcome = MainActivity.requestNavigationAcceptanceSnapshot(context, requestId)
                publishDispatchReceipt(context, requestId, "navigation", outcome)
            }
            ACTION_UI_TREE_SNAPSHOT -> {
                val outcome = MainActivity.requestAcceptanceUiTreeSnapshot(context, requestId)
                publishDispatchReceipt(context, requestId, "ui-tree", outcome)
            }
            ACTION_SET_ACCEPTANCE_INPUT -> {
                val target = intent.getStringExtra(EXTRA_INPUT_TARGET).orEmpty()
                val encoded = intent.getStringExtra(EXTRA_INPUT_VALUE_B64).orEmpty()
                if (encoded.isBlank() || encoded.length > 8192) {
                    Log.w(TAG, "INPUT_REQUEST_REJECTED|id=$requestId|reason=invalid-payload")
                    return
                }
                val value = runCatching {
                    String(android.util.Base64.decode(encoded, android.util.Base64.DEFAULT), Charsets.UTF_8)
                }.getOrElse {
                    Log.w(TAG, "INPUT_REQUEST_REJECTED|id=$requestId|reason=invalid-base64")
                    return
                }
                val accepted = MainActivity.requestAcceptanceInput(context, requestId, target, value)
                Log.i(
                    TAG,
                    "INPUT_REQUEST|id=$requestId|target=$target|length=${value.length}|accepted=$accepted"
                )
            }
        }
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
        val published = outcomeStatus == "published"
        val accepted = queued || published
        val processName = if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.P) {
            android.app.Application.getProcessName()
        } else context.packageName
        val receipt = org.json.JSONObject()
            .put("requestId", requestId)
            .put("kind", kind)
            .put("outcome", outcomeStatus)
            .put("detail", outcome)
            .put("accepted", accepted)
            .put("queued", queued)
            .put("published", published)
            .put("receiverProcess", processName)
            .put("receiverPid", android.os.Process.myPid())
            .put("elapsedRealtimeMs", android.os.SystemClock.elapsedRealtime())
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
        val resultDetail = outcome + "|requestId=" + requestId + "|kind=" + kind
        setResultData(
            if (receiptError.isBlank()) resultDetail
            else resultDetail + "|receipt-write-failed=" + receiptError
        )
        Log.i(
            TAG,
            "DISPATCH_RECEIPT|id=$requestId|kind=$kind|accepted=$accepted|queued=$queued|published=$published|" +
                "process=$processName|pid=${android.os.Process.myPid()}|path=${file.name}|" +
                "bytes=${file.length()}|outcome=$outcome|receiptError=$receiptError"
        )
    }

    companion object {
        const val ACTION_NAVIGATION_SNAPSHOT =
            "vn.nongquangvinh.nqvbrowser.action.DEBUG_NAVIGATION_SNAPSHOT"
        const val ACTION_UI_TREE_SNAPSHOT =
            "vn.nongquangvinh.nqvbrowser.action.DEBUG_UI_TREE_SNAPSHOT"
        const val EXTRA_REQUEST_ID = "requestId"
        const val ACTION_SET_ACCEPTANCE_INPUT =
            "vn.nongquangvinh.nqvbrowser.action.DEBUG_SET_ACCEPTANCE_INPUT"
        const val EXTRA_INPUT_TARGET = "target"
        const val EXTRA_INPUT_VALUE_B64 = "valueB64"
        private const val TAG = "NQV-NavigationState"
    }
}
