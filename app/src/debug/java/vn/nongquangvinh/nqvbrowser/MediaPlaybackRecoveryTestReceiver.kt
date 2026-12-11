package vn.nongquangvinh.nqvbrowser

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.util.Log

/**
 * Explicit, Debug-build-only control used by the emulator acceptance runner.
 *
 * It is deliberately separate from MainActivity so a singleTop Activity that is
 * already running cannot swallow the test command as an onNewIntent delivery.
 * The receiver exists only in app/src/debug/AndroidManifest.xml and never ships
 * in Release. It asks the real MediaPlaybackService to stop its own component;
 * the browser Activity/WebView and currently-playing HTML media remain alive.
 */
class MediaPlaybackRecoveryTestReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != ACTION_RECOVERY_TEST_STOP) return
        if ((context.applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE) == 0) {
            Log.w(TAG, "RECOVERY_TEST_BROADCAST_REJECTED releaseBuild=true")
            return
        }

        Log.i(TAG, "RECOVERY_TEST_BROADCAST_RECEIVED")
        val accepted = MediaPlaybackService.requestRecoveryTestStop(context.applicationContext)
        Log.i(TAG, "RECOVERY_TEST_BROADCAST accepted=$accepted")
    }

    companion object {
        const val ACTION_RECOVERY_TEST_STOP =
            "vn.nongquangvinh.nqvbrowser.action.DEBUG_MEDIA_RECOVERY_TEST_STOP"
        private const val TAG = "NQV-MediaPlayback"
    }
}
