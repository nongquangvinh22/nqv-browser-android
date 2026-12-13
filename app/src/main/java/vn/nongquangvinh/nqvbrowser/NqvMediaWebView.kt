package vn.nongquangvinh.nqvbrowser

import android.content.Context
import android.os.Looper
import android.util.Log
import android.view.View
import android.webkit.WebView

/**
 * WebView variant that suppresses only the Activity-window GONE notification while
 * a real media element is playing under the foreground media service.
 *
 * It never changes this View's own VISIBLE/GONE state. The last platform visibility
 * is restored immediately when playback/FGS ownership is released.
 */
internal class NqvMediaWebView(context: Context) : WebView(context) {
    @Volatile
    private var retainWindowVisibilityForMedia = false

    private var lastPlatformWindowVisibility = View.VISIBLE

    fun setBackgroundPlaybackVisibilityRetention(enabled: Boolean, reason: String) {
        val apply = Runnable { applyBackgroundPlaybackVisibilityRetention(enabled, reason) }
        if (Looper.myLooper() == Looper.getMainLooper()) {
            apply.run()
        } else {
            post(apply)
        }
    }

    private fun applyBackgroundPlaybackVisibilityRetention(enabled: Boolean, reason: String) {
        if (retainWindowVisibilityForMedia == enabled) return
        val wasRetained = retainWindowVisibilityForMedia
        retainWindowVisibilityForMedia = enabled
        Log.i(
            "NQV-MediaPlayback",
            "WEBVIEW_WINDOW_VISIBILITY_RETENTION|enabled=$enabled|reason=$reason"
        )
        if (!wasRetained && enabled && lastPlatformWindowVisibility != View.VISIBLE) {
            // Playback may be promoted after the Activity already went GONE. Re-open
            // WebView's window-visibility state now so Chromium can keep its decoder alive.
            super.onWindowVisibilityChanged(View.VISIBLE)
        } else if (wasRetained && !enabled) {
            // The Activity may still be in background; restore the real window visibility
            // now instead of waiting for another system callback that may never arrive.
            super.onWindowVisibilityChanged(lastPlatformWindowVisibility)
        }
    }

    protected override fun onWindowVisibilityChanged(visibility: Int) {
        lastPlatformWindowVisibility = visibility
        val retained = retainWindowVisibilityForMedia && visibility != View.VISIBLE
        val forwardedVisibility = if (retained) View.VISIBLE else visibility
        if (retained) {
            Log.d(
                "NQV-MediaPlayback",
                "WEBVIEW_WINDOW_VISIBILITY_SUPPRESSED|requested=$visibility|forwarded=$forwardedVisibility"
            )
        }
        super.onWindowVisibilityChanged(forwardedVisibility)
    }
}

/**
 * Keeps the visibility override narrowly bound to enabled background HTML media
 * and a foreground media-playback service.
 */
internal object BackgroundPlaybackVisibilityPolicy {
    fun shouldRetain(
        featureEnabled: Boolean,
        privateMode: Boolean,
        activityInBackground: Boolean,
        serviceForeground: Boolean,
        mediaPlaying: Boolean,
        playbackPaused: Boolean
    ): Boolean =
        featureEnabled &&
            !privateMode &&
            activityInBackground &&
            serviceForeground &&
            mediaPlaying &&
            !playbackPaused
}
