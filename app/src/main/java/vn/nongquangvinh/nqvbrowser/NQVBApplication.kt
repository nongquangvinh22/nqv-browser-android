package vn.nongquangvinh.nqvbrowser

import android.app.Application
import android.os.Build
import android.webkit.CookieManager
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
            // A private process has its own WebView directory and cookie jar.
            // Set the suffix before touching CookieManager or creating any WebView.
            WebView.setDataDirectorySuffix("nqv_private")
            val privateWebViewDirectory = File(applicationInfo.dataDir, "app_webview_nqv_private")
            val directoryExisted = privateWebViewDirectory.exists()
            val directoryRemoved = if (directoryExisted) privateWebViewDirectory.deleteRecursively() else true
            android.util.Log.i(
                "NQV-PrivateProfile",
                "INIT process=$processName suffix=nqv_private directoryExisted=$directoryExisted directoryRemoved=$directoryRemoved"
            )
            // Explicitly clear cookies in this isolated private store at process start.
            // Normal-profile CookieManager lives in the other process/data directory.
            runCatching {
                val privateCookies = CookieManager.getInstance()
                privateCookies.setAcceptCookie(true)
                privateCookies.removeAllCookies { removed ->
                    runCatching { privateCookies.flush() }
                    android.util.Log.i(
                        "NQV-PrivateProfile",
                        "STARTUP_COOKIES_CLEARED=$removed process=$processName"
                    )
                }
            }.onFailure {
                android.util.Log.e("NQV-PrivateProfile", "Could not clear startup private cookies", it)
            }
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
