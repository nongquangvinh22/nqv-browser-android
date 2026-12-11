package vn.nongquangvinh.nqvbrowser

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.util.Log

/**
 * Debug-only state probe for the emulator acceptance runner. It never mutates
 * browser state; it asks the currently resumed MainActivity/PrivateActivity to
 * report its active tab, live WebView URL, native chrome, modal and home DOMRect.
 */
class NavigationAcceptanceTestReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if ((context.applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE) == 0) {
            Log.w(TAG, "SNAPSHOT_REJECTED releaseBuild=true")
            return
        }
        if (intent.action != ACTION_NAVIGATION_SNAPSHOT) return
        val requestId = intent.getStringExtra(EXTRA_REQUEST_ID).orEmpty()
        if (requestId.isBlank() || requestId.length > 80) {
            Log.w(TAG, "SNAPSHOT_REJECTED invalidRequestId")
            return
        }
        val accepted = MainActivity.requestNavigationAcceptanceSnapshot(context, requestId)
        Log.i(TAG, "SNAPSHOT_REQUEST|requestId=" + requestId + "|accepted=" + accepted)
    }

    companion object {
        const val ACTION_NAVIGATION_SNAPSHOT =
            "vn.nongquangvinh.nqvbrowser.action.DEBUG_NAVIGATION_SNAPSHOT"
        const val EXTRA_REQUEST_ID = "requestId"
        private const val TAG = "NQV-NavigationState"
    }
}
