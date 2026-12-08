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
            // Set a unique WebView data directory before any WebView is created.
            WebView.setDataDirectorySuffix("nqv_private")
            File(applicationInfo.dataDir, "app_webview_nqv_private").deleteRecursively()
            NativeAdBlockManager.initialize(this)
        } else {
            NativeAdBlockManager.initialize(this)
            runCatching { NativeAdBlockRefreshWorker.schedule(this) }
                .onFailure {
                    android.util.Log.e("NQV-Browser", "Could not schedule filter refresh", it)
                }
        }
    }
}
