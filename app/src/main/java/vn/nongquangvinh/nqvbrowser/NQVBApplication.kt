package vn.nongquangvinh.nqvbrowser

import android.app.Application
import android.content.BroadcastReceiver
import android.content.Context
import android.content.IntentFilter
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import android.os.Looper
import android.os.SystemClock
import android.webkit.CookieManager
import android.webkit.WebView
import androidx.core.content.ContextCompat
import java.io.File
import java.util.UUID

class NQVBApplication : Application() {
    private var acceptanceReceiverThread: HandlerThread? = null
    private var acceptanceReceiver: BroadcastReceiver? = null
    private val privateProfileCookieResetGate = PrivateProfileStartupGate()

    @Volatile
    private var privateProfileProcess = false

    /**
     * Called by PrivateActivity on the main thread before creating any WebView.
     * The CookieManager callback is serviced by its dedicated Looper thread.
     */
    fun awaitPrivateProfileCookieReset(timeoutMs: Long = 15_000L) {
        if (!privateProfileProcess) {
            throw IllegalStateException("Private profile gate requested outside the :private process")
        }
        check(Looper.myLooper() === Looper.getMainLooper()) {
            "Private profile WebView gate must be awaited on the Android main thread"
        }
        val startedAt = SystemClock.elapsedRealtime()
        privateProfileCookieResetGate.awaitReady(timeoutMs)
        android.util.Log.i(
            "NQV-PrivateProfile",
            "PRIVATE_ACTIVITY_GATE|state=ready|cookieReset=callback-complete|" +
                "waitMs=" + (SystemClock.elapsedRealtime() - startedAt).coerceAtLeast(0L) +
                "|thread=" + Thread.currentThread().name + "|process=" + Application.getProcessName()
        )
    }

    private fun startPrivateCookieReset(processName: String) {
        val cookieThread = HandlerThread("NQV-Private-Cookie-Init").apply {
            isDaemon = true
            start()
        }
        val handler = Handler(cookieThread.looper)
        val posted = handler.post {
            val startedAt = SystemClock.elapsedRealtime()
            try {
                check(Looper.myLooper() === cookieThread.looper) {
                    "Private CookieManager initialization left its dedicated Looper"
                }
                android.util.Log.i(
                    "NQV-PrivateProfile",
                    "STARTUP_COOKIE_RESET_STARTED|thread=" + Thread.currentThread().name +
                        "|hasLooper=" + (Looper.myLooper() != null)
                )
                val privateCookies = CookieManager.getInstance()
                privateCookies.setAcceptCookie(true)
                privateCookies.removeAllCookies { removed ->
                    try {
                        check(Looper.myLooper() === cookieThread.looper) {
                            "CookieManager.removeAllCookies callback left its originating Looper"
                        }
                        privateCookies.flush()
                        android.util.Log.i(
                            "NQV-PrivateProfile",
                            "STARTUP_COOKIES_CLEARED=$removed process=$processName" +
                                "|thread=" + Thread.currentThread().name +
                                "|hasLooper=" + (Looper.myLooper() != null) +
                                "|elapsedMs=" + (SystemClock.elapsedRealtime() - startedAt).coerceAtLeast(0L)
                        )
                        // Publish readiness only after the success evidence is durable in logcat.
                        privateProfileCookieResetGate.markReady()
                    } catch (failure: Throwable) {
                        privateProfileCookieResetGate.markFailed(failure)
                        android.util.Log.e(
                            "NQV-PrivateProfile",
                            "STARTUP_COOKIE_RESET_FAILED|stage=callback-flush|process=$processName",
                            failure
                        )
                    } finally {
                        cookieThread.quitSafely()
                    }
                }
            } catch (failure: Throwable) {
                privateProfileCookieResetGate.markFailed(failure)
                android.util.Log.e(
                    "NQV-PrivateProfile",
                    "STARTUP_COOKIE_RESET_FAILED|stage=remove-all-cookies|process=$processName",
                    failure
                )
                cookieThread.quitSafely()
            }
        }
        if (!posted) {
            val failure = IllegalStateException("Could not post private CookieManager reset to its Looper")
            privateProfileCookieResetGate.markFailed(failure)
            cookieThread.quitSafely()
            android.util.Log.e(
                "NQV-PrivateProfile",
                "STARTUP_COOKIE_RESET_FAILED|stage=handler-post|process=$processName",
                failure
            )
        }
    }

    override fun onCreate() {
        super.onCreate()
        val applicationStartedAt = SystemClock.elapsedRealtime()
        applicationOnCreateElapsedRealtimeMs = applicationStartedAt
        processInstanceId = UUID.randomUUID().toString()

        val processName = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            Application.getProcessName()
        } else {
            packageName
        }
        val isPrivateProcess = processName.endsWith(":private")
        privateProfileProcess = isPrivateProcess

        if (isPrivateProcess) {
            // The isolated private WebView profile must be selected before any
            // CookieManager/WebView access in this process.
            WebView.setDataDirectorySuffix("nqv_private")
        }

        // Register the Debug-only acceptance channel before ad-block, WorkManager,
        // cookie and Activity initialization. Its HandlerThread is independent from
        // the UI/WebView looper, so cold-start UI work cannot starve receiver ingress.
        val receiverRegistrationStartedAt = SystemClock.elapsedRealtime()
        registerAcceptanceReceiver(processName, isPrivateProcess)
        if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
            android.util.Log.i(
                "NQV-StartupTiming",
                "APPLICATION_PHASE|phase=acceptance-receiver-registration|elapsedMs=" +
                    (SystemClock.elapsedRealtime() - receiverRegistrationStartedAt).coerceAtLeast(0L) +
                    "|thread=" + Thread.currentThread().name + "|process=" + processName
            )
        }

        if (isPrivateProcess) {
            val privateWebViewDirectory = File(applicationInfo.dataDir, "app_webview_nqv_private")
            val cleanupStartedAt = SystemClock.elapsedRealtime()
            val directoryExisted = privateWebViewDirectory.exists()
            val directoryRemoved = if (directoryExisted) privateWebViewDirectory.deleteRecursively() else true
            android.util.Log.i(
                "NQV-StartupTiming",
                "APPLICATION_PHASE|phase=private-webview-directory-cleanup|elapsedMs=" +
                    (SystemClock.elapsedRealtime() - cleanupStartedAt).coerceAtLeast(0L) +
                    "|existed=$directoryExisted|removed=$directoryRemoved|thread=" + Thread.currentThread().name
            )
            android.util.Log.i(
                "NQV-PrivateProfile",
                "INIT process=$processName suffix=nqv_private directoryExisted=$directoryExisted directoryRemoved=$directoryRemoved"
            )
            check(directoryRemoved) {
                "Private WebView directory cleanup failed; refusing to create an isolated browsing session"
            }
            // CookieManager requires a Looper. Its callback completes on this dedicated
            // HandlerThread; PrivateActivity waits on the gate before creating a WebView.
            startPrivateCookieReset(processName)
            runCatching { NativeAdBlockManager.initializeAsync(this) }
                .onFailure { android.util.Log.e("NQV-Browser", "adblock-rust async init failed in private profile", it) }
        } else {
            runCatching { NativeAdBlockManager.initializeAsync(this) }
                .onFailure { android.util.Log.e("NQV-Browser", "adblock-rust async init failed", it) }
            // WorkManager's scheduler database and cache probes are startup I/O. Keep
            // them away from Application.onCreate's UI Looper.
            Thread({
                runCatching { NativeAdBlockRefreshWorker.schedule(this) }
                    .onFailure { android.util.Log.e("NQV-Browser", "Could not schedule daily filter refresh", it) }
                if (!NativeAdBlockManager.hasAllRequiredCached(this)) {
                    NativeAdBlockManager.refresh(this) { message ->
                        android.util.Log.i("NQV-Browser", "Initial filter sync: $message")
                    }
                }
            }, "NQV-Adblock-Scheduler").apply {
                isDaemon = true
                start()
            }
        }
        if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
            android.util.Log.i(
                "NQV-StartupTiming",
                "APPLICATION_PHASE|phase=onCreate-total|elapsedMs=" +
                    (SystemClock.elapsedRealtime() - applicationStartedAt).coerceAtLeast(0L) +
                    "|thread=" + Thread.currentThread().name + "|process=" + processName
            )
        }
    }

    private fun registerAcceptanceReceiver(processName: String, isPrivateProcess: Boolean) {
        if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) == 0) {
            return
        }

        val threadName = if (isPrivateProcess) "NQV-Acceptance-private" else "NQV-Acceptance-main"
        val thread = HandlerThread(threadName)
        thread.start()
        val handler = Handler(thread.looper)
        val receiverClassName = if (isPrivateProcess) {
            "vn.nongquangvinh.nqvbrowser.PrivateNavigationAcceptanceTestReceiver"
        } else {
            "vn.nongquangvinh.nqvbrowser.NavigationAcceptanceTestReceiver"
        }
        // The receiver implementations live only in src/debug. Reflection keeps
        // the Release source set free of acceptance-only class dependencies.
        val receiver = Class.forName(receiverClassName).getDeclaredConstructor().newInstance() as BroadcastReceiver
        val filter = IntentFilter().apply {
            if (isPrivateProcess) {
                addAction("vn.nongquangvinh.nqvbrowser.action.DEBUG_PRIVATE_NAVIGATION_SNAPSHOT")
                addAction("vn.nongquangvinh.nqvbrowser.action.DEBUG_PRIVATE_UI_TREE_SNAPSHOT")
                addAction("vn.nongquangvinh.nqvbrowser.action.DEBUG_PRIVATE_SET_ACCEPTANCE_INPUT")
            } else {
                addAction("vn.nongquangvinh.nqvbrowser.action.DEBUG_NAVIGATION_SNAPSHOT")
                addAction("vn.nongquangvinh.nqvbrowser.action.DEBUG_UI_TREE_SNAPSHOT")
                addAction("vn.nongquangvinh.nqvbrowser.action.DEBUG_SET_ACCEPTANCE_INPUT")
            }
        }

        try {
            // adb shell am broadcast runs as Android's shell UID, which is granted
            // android.permission.DUMP. Require that privileged development permission
            // from external senders; never expose an unprotected Debug receiver.
            ContextCompat.registerReceiver(
                this,
                receiver,
                filter,
                android.Manifest.permission.DUMP,
                handler,
                ContextCompat.RECEIVER_EXPORTED
            )
            acceptanceReceiverThread = thread
            acceptanceReceiver = receiver

            val readyAt = SystemClock.elapsedRealtime()
            val fileName = if (isPrivateProcess) {
                "nqv-acceptance-receiver-ready-private.json"
            } else {
                "nqv-acceptance-receiver-ready-main.json"
            }
            val payload = org.json.JSONObject()
                .put("state", "ready")
                .put("processName", processName)
                .put("pid", android.os.Process.myPid())
                .put("processInstanceId", processInstanceId)
                .put("expectedActivity", if (isPrivateProcess) "PrivateActivity" else "MainActivity")
                .put("receiverClass", receiver.javaClass.name)
                .put("receiverInstanceId", System.identityHashCode(receiver))
                .put("receiverThread", thread.name)
                .put("applicationOnCreateElapsedRealtimeMs", applicationOnCreateElapsedRealtimeMs)
                .put("receiverReadyElapsedRealtimeMs", readyAt)
                .put("applicationToReceiverReadyMs", (readyAt - applicationOnCreateElapsedRealtimeMs).coerceAtLeast(0L))
                .put("registeredActions", filter.countActions())
            val file = File(cacheDir, fileName)
            val atomic = android.util.AtomicFile(file)
            val output = atomic.startWrite()
            try {
                output.write(payload.toString().toByteArray(Charsets.UTF_8))
                atomic.finishWrite(output)
            } catch (error: Throwable) {
                atomic.failWrite(output)
                throw error
            }
            android.util.Log.i(
                "NQV-Acceptance",
                "ACCEPTANCE_RECEIVER_READY|process=$processName|pid=${android.os.Process.myPid()}|" +
                    "instance=$processInstanceId|receiver=${receiver.javaClass.simpleName}|" +
                    "receiverInstance=${System.identityHashCode(receiver)}|thread=$threadName|" +
                    "applicationToReadyMs=${(readyAt - applicationOnCreateElapsedRealtimeMs).coerceAtLeast(0L)}|" +
                    "path=$fileName"
            )
        } catch (error: Throwable) {
            thread.quitSafely()
            android.util.Log.e("NQV-Acceptance", "ACCEPTANCE_RECEIVER_REGISTER_FAILED|process=$processName", error)
            throw error
        }
    }

    companion object {
        @Volatile
        @JvmField
        var processInstanceId: String = ""

        @Volatile
        @JvmField
        var applicationOnCreateElapsedRealtimeMs: Long = 0L
    }
}
