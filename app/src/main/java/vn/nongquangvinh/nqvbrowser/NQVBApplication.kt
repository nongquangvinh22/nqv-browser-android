package vn.nongquangvinh.nqvbrowser

import android.app.Application
import android.os.Build
import android.webkit.WebView
import java.io.File

class NQVBApplication : Application() {
    override fun onCreate() {
        super.onCreate()
        val processName = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            Application.getProcessName()
        } else {
            ""
        }
        if (processName.endsWith(":private")) {
            WebView.setDataDirectorySuffix("nqv_private")
            File(applicationInfo.dataDir, "app_webview_nqv_private").deleteRecursively()
            runCatching { NativeAdBlockManager.initialize(this) }
                .onFailure { android.util.Log.e("NQV-Browser", "adblock-rust init failed in private profile", it) }
        } else {
            runCatching { NativeAdBlockManager.initialize(this) }
                .onFailure { android.util.Log.e("NQV-Browser", "adblock-rust init failed", it) }
            runCatching { NativeAdBlockRefreshWorker.schedule(this) }
                .onFailure { android.util.Log.e("NQV-Browser", "Could not schedule daily filter refresh", it) }
            // WorkManager is responsible for the daily refresh, but its initial
            // constrained request may wait behind scheduler quotas on a fresh
            // install. Start the first sync immediately on the dedicated worker
            // executor; this never blocks Application.onCreate or the UI thread.
            if (!NativeAdBlockManager.hasAllRequiredCached(this)) {
                NativeAdBlockManager.refresh(this) { message ->
                    android.util.Log.i("NQV-Browser", "Initial filter sync: $message")
                }
            }
        }
    }
}
