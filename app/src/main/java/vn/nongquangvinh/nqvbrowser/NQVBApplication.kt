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
            // Android WebView requires a distinct data directory before the first WebView is created.
            WebView.setDataDirectorySuffix("nqv_private")
            // A private process starts with a clean, isolated WebView profile every time.
            File(applicationInfo.dataDir, "app_webview_nqv_private").deleteRecursively()
        } else {
            // Initialize one native filter engine in the normal browser process.
            runCatching { NativeAdBlockManager.initialize(this) }
                .onFailure { android.util.Log.e("NQV-Browser", "Native adblock initialization failed", it) }
            runCatching { NativeAdBlockRefreshWorker.schedule(this) }
                .onFailure { android.util.Log.e("NQV-Browser", "Could not schedule daily filter refresh", it) }
        }
    }
}
