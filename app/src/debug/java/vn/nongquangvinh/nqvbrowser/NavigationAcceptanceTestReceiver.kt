package vn.nongquangvinh.nqvbrowser

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.util.Log

/**
 * Debug-only acceptance bridge. It reports live browser state and, only when
 * explicitly requested by the emulator runner, writes an exact URL into the
 * currently focused real home input or native omnibox before the submit test.
 */
class NavigationAcceptanceTestReceiver : BroadcastReceiver() {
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
        const val EXTRA_REQUEST_ID = "requestId"
        const val ACTION_SET_ACCEPTANCE_INPUT =
            "vn.nongquangvinh.nqvbrowser.action.DEBUG_SET_ACCEPTANCE_INPUT"
        const val ACTION_UI_TREE_SNAPSHOT =
            "vn.nongquangvinh.nqvbrowser.action.DEBUG_UI_TREE_SNAPSHOT"
        const val EXTRA_INPUT_TARGET = "target"
        const val EXTRA_INPUT_VALUE_B64 = "valueB64"
        private const val TAG = "NQV-NavigationState"
    }
}
