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
        if ((context.applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE) == 0) {
            Log.w(TAG, "RECOVERY_TEST_BROADCAST_REJECTED releaseBuild=true")
            return
        }

        when (intent.action) {
            ACTION_RECOVERY_TEST_STOP -> {
                Log.i(TAG, "RECOVERY_TEST_BROADCAST_RECEIVED")
                val gateEnabled = MainActivity.setRecoveryProbeMediaBridgeSuppressed(context, true)
                if (!gateEnabled) {
                    Log.e(TAG, "RECOVERY_TEST_MEDIA_BRIDGE_SUPPRESSION_FAILED")
                    return
                }
                val accepted = MediaPlaybackService.requestRecoveryTestStop(context.applicationContext)
                Log.i(TAG, "RECOVERY_TEST_BROADCAST accepted=$accepted")
            }
            ACTION_RECOVERY_TEST_RELEASE_BRIDGE -> {
                Log.i(TAG, "RECOVERY_TEST_BRIDGE_RELEASE_RECEIVED")
                val released = MainActivity.setRecoveryProbeMediaBridgeSuppressed(context, false)
                Log.i(TAG, "RECOVERY_TEST_BRIDGE_RELEASED accepted=$released")
            }
            ACTION_RECOVERY_TEST_PAUSE -> {
                Log.i(TAG, "RECOVERY_TEST_PAUSE_BROADCAST_RECEIVED")
                val result = runCatching {
                    context.startService(
                        Intent(context, MediaPlaybackService::class.java)
                            .setAction(MediaPlaybackService.ACTION_PAUSE)
                    )
                }
                val accepted = result.getOrNull() != null
                if (result.isFailure) {
                    Log.e(TAG, "RECOVERY_TEST_PAUSE_ACTION_FAILED", result.exceptionOrNull())
                }
                Log.i(TAG, "RECOVERY_TEST_PAUSE_ACTION_QUEUED accepted=$accepted")
            }
        }
    }

    companion object {
        const val ACTION_RECOVERY_TEST_STOP =
            "vn.nongquangvinh.nqvbrowser.action.DEBUG_MEDIA_RECOVERY_TEST_STOP"
        const val ACTION_RECOVERY_TEST_RELEASE_BRIDGE =
            "vn.nongquangvinh.nqvbrowser.action.DEBUG_MEDIA_RECOVERY_TEST_RELEASE_BRIDGE"
        const val ACTION_RECOVERY_TEST_PAUSE =
            "vn.nongquangvinh.nqvbrowser.action.DEBUG_MEDIA_RECOVERY_TEST_PAUSE"
        private const val TAG = "NQV-MediaPlayback"
    }
}
