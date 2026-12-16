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
        if (requestId.isBlank() || requestId.length > 80) {
            Log.w(TAG, "DEBUG_COMMAND_REJECTED invalidRequestId action=" + intent.action)
            return
        }
        when (intent.action) {
            ACTION_NAVIGATION_SNAPSHOT -> {
                val accepted = MainActivity.requestNavigationAcceptanceSnapshot(context, requestId)
                Log.i(TAG, "SNAPSHOT_REQUEST|requestId=" + requestId + "|accepted=" + accepted)
            }
            ACTION_UI_TREE_SNAPSHOT -> {
                val accepted = MainActivity.requestAcceptanceUiTreeSnapshot(context, requestId)
                Log.i(TAG, "UI_TREE_REQUEST|id=$requestId|accepted=$accepted")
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
