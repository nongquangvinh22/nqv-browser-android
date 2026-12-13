package vn.nongquangvinh.nqvbrowser

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.media.AudioManager
import android.media.AudioPlaybackConfiguration
import android.media.MediaMetadata
import android.media.session.MediaSession
import android.media.session.PlaybackState
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager
import android.util.Log
import android.webkit.WebView
import org.json.JSONObject
import org.json.JSONTokener

/**
 * Foreground media-playback service for HTML audio/video hosted in the browser WebView.
 * WebView remains the decoder; this service keeps the browser process at media priority,
 * exposes transport actions in the notification/MediaSession, and holds a partial wake lock
 * only while background playback is active. Chromium's WebView AudioFocusDelegate owns
 * HTML media focus; this service must not issue a competing AudioFocusRequest.
 */
class MediaPlaybackService : Service() {
    companion object {
        const val ACTION_START = "vn.nongquangvinh.nqvbrowser.action.MEDIA_START"
        const val ACTION_PLAY = "vn.nongquangvinh.nqvbrowser.action.MEDIA_PLAY"
        const val ACTION_PAUSE = "vn.nongquangvinh.nqvbrowser.action.MEDIA_PAUSE"
        const val ACTION_STOP = "vn.nongquangvinh.nqvbrowser.action.MEDIA_STOP"
        const val ACTION_WEB_PLAYING = "vn.nongquangvinh.nqvbrowser.action.MEDIA_WEB_PLAYING"
        const val ACTION_WEB_PAUSED = "vn.nongquangvinh.nqvbrowser.action.MEDIA_WEB_PAUSED"
        const val ACTION_WEB_ENDED = "vn.nongquangvinh.nqvbrowser.action.MEDIA_WEB_ENDED"
        const val ACTION_ARM = "vn.nongquangvinh.nqvbrowser.action.MEDIA_ARM"
        private const val ACTION_TEST_SELF_STOP = "vn.nongquangvinh.nqvbrowser.action.MEDIA_TEST_SELF_STOP"

        private const val CHANNEL_ID = "nqv_media_playback"
        private const val NOTIFICATION_ID = 4107
        private const val REQUEST_PLAY_PAUSE = 4108
        private const val REQUEST_STOP = 4109
        private const val WAKE_LOCK_LEASE_MS = 12L * 60L * 60L * 1000L
        private const val WAKE_LOCK_RENEW_INTERVAL_MS = 30L * 60L * 1000L

        // Retain the renderer while this foreground service owns active background playback.
        // Activity destruction must not drop the WebView/audio pipeline mid-song.
        @Volatile private var retainedWebView: WebView? = null
        @Volatile var isPausedByUser: Boolean = false
            private set
        @Volatile var isPausedByPage: Boolean = false
            private set
        @Volatile private var foregroundActive: Boolean = false
        @Volatile private var sessionActiveSnapshot: Boolean = false
        @Volatile private var wakeLockHeldSnapshot: Boolean = false
        @Volatile private var diagnosticEvent: String = "Chưa khởi động service"
        @Volatile private var diagnosticStopReason: String = "Chưa có dữ liệu dừng"
        @Volatile private var audioPlaybackConfigSnapshot: String = "Chưa nhận callback"

        fun sessionDiagnostic(): String = if (sessionActiveSnapshot) "ACTIVE" else "INACTIVE"
        fun isNotificationVisible(context: Context): Boolean = runCatching {
            val manager = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            manager.activeNotifications.any { it.id == NOTIFICATION_ID }
        }.getOrDefault(false)
        fun wakeLockDiagnostic(): String = if (wakeLockHeldSnapshot) "HELD" else "RELEASED"
        fun lastDiagnosticEvent(): String = diagnosticEvent
        fun lastStopReason(): String = diagnosticStopReason
        fun audioPlaybackDiagnostic(): String = audioPlaybackConfigSnapshot

        fun isForegroundActive(): Boolean = foregroundActive

        fun setActiveWebView(webView: WebView?) {
            val previous = retainedWebView
            if (previous !== webView) {
                (previous as? NqvMediaWebView)?.setBackgroundPlaybackVisibilityRetention(
                    false,
                    "webview-owner-replaced"
                )
            }
            retainedWebView = webView
            Log.i("NQV-MediaPlayback", "WEBVIEW_OWNER_SET present=${webView != null}")
        }

        fun start(context: Context, title: String, pageUrl: String): Boolean {
            val intent = Intent(context, MediaPlaybackService::class.java).apply {
                action = ACTION_START
                putExtra("title", title.take(90))
                putExtra("url", pageUrl.take(180))
            }
            try {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) context.startForegroundService(intent)
                else context.startService(intent)
                Log.i("NQV-MediaPlayback", "Foreground media service start requested for ${pageUrl.take(120)}")
                return true
            } catch (error: IllegalStateException) {
                Log.e("NQV-MediaPlayback", "Foreground media service start rejected by platform", error)
                return false
            } catch (error: SecurityException) {
                Log.e("NQV-MediaPlayback", "Foreground media service start denied by permission/policy", error)
                return false
            } catch (error: RuntimeException) {
                Log.e("NQV-MediaPlayback", "Unexpected foreground media service start failure", error)
                return false
            }
        }

        fun arm(context: Context): Boolean = sendStartIntent(context, ACTION_ARM, "Sẵn sàng phát nền", "")

        fun resumeFromPage(context: Context, title: String = "", pageUrl: String = ""): Boolean =
            sendStartIntent(context, ACTION_WEB_PLAYING, title, pageUrl)

        fun noteWebMediaPaused(context: Context, title: String = "", pageUrl: String = ""): Boolean {
            if (!foregroundActive) return false
            return sendStartIntent(context, ACTION_WEB_PAUSED, title, pageUrl)
        }

        fun noteWebMediaEnded(context: Context): Boolean {
            if (!foregroundActive) return false
            return sendStartIntent(context, ACTION_WEB_ENDED, "", "")
        }

        private fun sendStartIntent(context: Context, action: String, title: String, pageUrl: String): Boolean {
            val intent = Intent(context, MediaPlaybackService::class.java).apply {
                this.action = action
                putExtra("title", title.take(90))
                putExtra("url", pageUrl.take(180))
            }
            return try {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                    // Enter through the FGS API even if the in-process flag was true:
                    // Android may have reclaimed the service between playback probes.
                    context.startForegroundService(intent)
                } else {
                    context.startService(intent)
                }
                Log.i("NQV-MediaPlayback", "SERVICE_COMMAND_ACCEPTED action=$action foreground=$foregroundActive")
                true
            } catch (error: Exception) {
                Log.e("NQV-MediaPlayback", "Unable to start/update media foreground service action=$action", error)
                false
            }
        }

        /**
         * Debug-only lifecycle probe: the Activity asks this service to stop itself.
         * It removes only the FGS component and deliberately leaves HTML media playing,
         * allowing the Activity monitor to prove that it can rebuild the service.
         */
        fun requestRecoveryTestStop(context: Context): Boolean {
            if ((context.applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) == 0) return false
            return try {
                context.startService(
                    Intent(context, MediaPlaybackService::class.java).setAction(ACTION_TEST_SELF_STOP)
                )
                Log.i("NQV-MediaPlayback", "RECOVERY_TEST_STOP_REQUEST_ACCEPTED")
                true
            } catch (error: Exception) {
                Log.e("NQV-MediaPlayback", "RECOVERY_TEST_STOP_REQUEST_REJECTED", error)
                false
            }
        }

        fun stop(context: Context) {
            val intent = Intent(context, MediaPlaybackService::class.java).setAction(ACTION_STOP)
            try {
                // This is only sent while this service is already active. Avoid creating a
                // brand-new foreground service merely to stop an idle player.
                context.startService(intent)
            } catch (_: Exception) {
                context.stopService(Intent(context, MediaPlaybackService::class.java))
            }
        }
    }

    private var mediaTitle = "Đang phát media"
    private var pageUrl = ""
    private var isPlaying = false
    private var playProbeGeneration = 0L
    private val mainHandler = Handler(Looper.getMainLooper())
    private var mediaSession: MediaSession? = null
    private var wakeLock: PowerManager.WakeLock? = null
    private var observedAudioManager: AudioManager? = null
    private var audioPlaybackObserver: AudioManager.AudioPlaybackCallback? = null

    override fun onCreate() {
        super.onCreate()
        recordDiagnostic("onCreate: foreground service instance created")
        Log.i("NQV-MediaPlayback", "MediaPlaybackService onCreate")
        createNotificationChannel()
        createMediaSession()
        registerAudioPlaybackObserver()
        val manager = getSystemService(Context.POWER_SERVICE) as PowerManager
        wakeLock = manager.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "NQVBrowser:MediaPlayback").apply {
            setReferenceCounted(false)
        }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        recordDiagnostic("onStartCommand action=${intent?.action ?: "null"}")
        Log.i("NQV-MediaPlayback", "onStartCommand action=${intent?.action} sdk=${Build.VERSION.SDK_INT}")
        if (intent == null && retainedWebView == null) {
            recordDiagnostic(
                "Service restart without retained WebView renderer",
                "Tiến trình/renderer WebView đã bị hệ thống thu hồi; decoder media cũ không thể tiếp tục sau process death."
            )
            Log.w("NQV-MediaPlayback", "STICKY_RESTART_WITHOUT_WEBVIEW; renderer and decoder cannot be restored after process death")
            stopSelf(startId)
            return START_NOT_STICKY
        }
        when (intent?.action) {
            ACTION_STOP -> {
                playProbeGeneration++
                recordDiagnostic("ACTION_STOP received", "Người dùng nhấn Dừng")
                pauseWebMedia(resetPosition = true)
                isPlaying = false
                isPausedByUser = false
                isPausedByPage = false
                releaseWakeLock()
                mediaSession?.isActive = false
                sessionActiveSnapshot = false

                setActiveWebView(null)
                stopForeground(STOP_FOREGROUND_REMOVE)
                isForeground = false
                stopSelf()
                return START_NOT_STICKY
            }
            ACTION_TEST_SELF_STOP -> {
                if ((applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) == 0) {
                    Log.w("NQV-MediaPlayback", "RECOVERY_TEST_STOP_IGNORED_IN_RELEASE")
                    return START_NOT_STICKY
                }
                recordDiagnostic("Debug recovery test: service self-stop", "Debug recovery probe")
                Log.w(
                    "NQV-MediaPlayback",
                    "RECOVERY_TEST_SERVICE_SELF_STOP startId=" + startId +
                        " foregroundActiveBeforeStop=" + foregroundActive +
                        " localForegroundBeforeStop=" + isForeground +
                        " playing=" + isPlaying +
                        " retained=" + (retainedWebView != null)
                )
                // This Debug-only path simulates Android stopping the Service component,
                // not the app process. Keep Activity/WebView and HTMLMediaElement alive so
                // the Activity monitor can observe and rebuild the missing FGS.
                releaseWakeLock()
                mediaSession?.isActive = false
                sessionActiveSnapshot = false
                stopForeground(STOP_FOREGROUND_REMOVE)
                isForeground = false
                stopSelf()
                return START_NOT_STICKY
            }
            ACTION_PAUSE -> {
                playProbeGeneration++
                pauseWebMedia(resetPosition = false)
                isPlaying = false
                isPausedByUser = true
                isPausedByPage = false
                releaseBackgroundPlaybackVisibilityRetention("notification-pause")
                releaseWakeLock()
                publishPlaybackState()
                updateNotification()
            }
            ACTION_ARM -> {
                mediaTitle = intent?.getStringExtra("title")?.takeIf { it.isNotBlank() } ?: "Sẵn sàng phát nền"
                pageUrl = intent?.getStringExtra("url").orEmpty()
                isPlaying = false
                isPausedByUser = false
                isPausedByPage = false
                mediaSession?.isActive = true
                updateMediaMetadata()
                startAsForeground(buildNotification())
                publishPlaybackState()
                updateNotification()
                Log.i("NQV-MediaPlayback", "BACKGROUND_PLAYBACK_ARMED notificationVisible=true")
            }
            ACTION_WEB_PLAYING -> {
                playProbeGeneration++
                isPausedByPage = false
                mediaTitle = intent?.getStringExtra("title")?.takeIf { it.isNotBlank() } ?: mediaTitle
                pageUrl = intent?.getStringExtra("url")?.takeIf { it.isNotBlank() } ?: pageUrl
                // WebView/Chromium has already started this HTMLMediaElement and owns
                // its AudioFocusDelegate. Never call play() again or request a second focus.
                isPlaying = true
                isPausedByUser = false
                isPausedByPage = false
                mediaSession?.isActive = true
                updateMediaMetadata()
                if (!isForeground) startAsForeground(buildNotification())
                (retainedWebView as? NqvMediaWebView)?.setBackgroundPlaybackVisibilityRetention(
                    true,
                    "HTMLMediaElement-playing-event"
                )
                acquireWakeLock()
                publishPlaybackState()
                updateNotification()
                Log.i("NQV-MediaPlayback", "WEB_MEDIA_PROMOTED_TO_FOREGROUND url=$pageUrl")
            }
            ACTION_WEB_PAUSED -> {
                playProbeGeneration++
                isPlaying = false
                isPausedByPage = true
                releaseBackgroundPlaybackVisibilityRetention("page-media-paused")
                releaseWakeLock()
                recordDiagnostic("HTML media paused by page controls", null)
                publishPlaybackState()
                updateNotification()
                Log.i("NQV-MediaPlayback", "WEB_MEDIA_PAUSED foreground=$isForeground page=$pageUrl")
            }
            ACTION_WEB_ENDED -> {
                playProbeGeneration++
                isPlaying = false
                isPausedByPage = true
                releaseBackgroundPlaybackVisibilityRetention("page-media-ended")
                releaseWakeLock()
                recordDiagnostic("All HTML media elements ended", null)
                publishPlaybackState()
                updateNotification()
                Log.i("NQV-MediaPlayback", "WEB_MEDIA_ENDED_PAUSED|foreground=$isForeground|page=$pageUrl")
            }
            ACTION_PLAY -> {
                // Notification/MediaSession Play is only a request. Chromium may reject
                // HTMLMediaElement.play() without transient user activation; do not claim
                // Playing or hold the wake lock until WebView state confirms playback.
                isPausedByUser = false
                isPausedByPage = false
                isPlaying = false
                mediaSession?.isActive = true
                releaseWakeLock()
                publishPlaybackState()
                updateNotification()
                playWebMedia()
            }
            ACTION_START, null -> {
                mediaTitle = intent?.getStringExtra("title")?.takeIf { it.isNotBlank() } ?: mediaTitle
                pageUrl = intent?.getStringExtra("url").orEmpty()
                // The owner calls start() synchronously from the WebView "playing" event
                // while Activity is visible. Chromium owns audio focus for HTML media.
                isPlaying = true
                isPausedByUser = false
                isPausedByPage = false
                mediaSession?.isActive = true
                updateMediaMetadata()
                startAsForeground(buildNotification())
                acquireWakeLock()
                publishPlaybackState()
                updateNotification()
            }
        }
        return START_STICKY
    }

    private fun registerAudioPlaybackObserver() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O || audioPlaybackObserver != null) return
        val manager = getSystemService(Context.AUDIO_SERVICE) as? AudioManager ?: return
        val callback = object : AudioManager.AudioPlaybackCallback() {
            override fun onPlaybackConfigChanged(configs: MutableList<AudioPlaybackConfiguration>) {
                // The callback list is the system's active playback-configuration snapshot.
                // AudioPlaybackConfiguration intentionally does not expose an isActive getter.
                val summary = configs.take(8).joinToString(separator = ";") { config ->
                    "usage=${config.audioAttributes.usage},content=${config.audioAttributes.contentType}"
                }.ifBlank { "no-visible-playback-configurations" }
                val snapshot = "activeConfigurations=${configs.size} [$summary]"
                audioPlaybackConfigSnapshot = snapshot
                Log.i(
                    "NQV-AudioFocus",
                    "AUDIO_PLAYBACK_CONFIG_CHANGED|$snapshot|" +
                        "focusOwner=WebView/Chromium (exact owner not exposed by public API)"
                )
                recordDiagnostic("Audio playback configuration changed: $snapshot")
            }
        }
        runCatching {
            manager.registerAudioPlaybackCallback(callback, mainHandler)
            observedAudioManager = manager
            audioPlaybackObserver = callback
            Log.i(
                "NQV-AudioFocus",
                "PASSIVE_AUDIO_OBSERVER_REGISTERED|doesNotRequestFocus=true|" +
                    "focusOwner=WebView/Chromium"
            )
        }.onFailure { error ->
            audioPlaybackConfigSnapshot = "Observer không khả dụng: ${error.javaClass.simpleName}"
            Log.w("NQV-AudioFocus", "PASSIVE_AUDIO_OBSERVER_REGISTRATION_FAILED", error)
            recordDiagnostic("Audio playback observer registration failed", error.message)
        }
    }

    private fun unregisterAudioPlaybackObserver() {
        val manager = observedAudioManager
        val callback = audioPlaybackObserver
        if (manager != null && callback != null) {
            runCatching { manager.unregisterAudioPlaybackCallback(callback) }
                .onFailure { Log.w("NQV-AudioFocus", "AUDIO_OBSERVER_UNREGISTER_FAILED", it) }
        }
        observedAudioManager = null
        audioPlaybackObserver = null
    }

    private fun recordDiagnostic(event: String, stopReason: String? = null) {
        diagnosticEvent = event
        if (stopReason != null) diagnosticStopReason = stopReason
        runCatching {
            getSharedPreferences("nqv_media_diagnostics", Context.MODE_PRIVATE).edit()
                .putString("last_event", diagnosticEvent)
                .putString("last_stop_reason", diagnosticStopReason)
                .putBoolean("service_foreground", foregroundActive)
                .putBoolean("media_session_active", sessionActiveSnapshot)
                .putBoolean("wake_lock_held", wakeLockHeldSnapshot)
                .putLong("updated_at", System.currentTimeMillis())
                .apply()
        }
    }

    private fun createMediaSession() {
        mediaSession = MediaSession(this, "NQV Browser media").apply {
            setFlags(
                MediaSession.FLAG_HANDLES_MEDIA_BUTTONS or
                    MediaSession.FLAG_HANDLES_TRANSPORT_CONTROLS
            )
            setCallback(object : MediaSession.Callback() {
                override fun onPlay() {
                    playProbeGeneration++
                    isPlaying = false
                    isPausedByUser = false
                    releaseWakeLock()
                    publishPlaybackState()
                    updateNotification()
                    playWebMedia()
                }

                override fun onPause() {
                    playProbeGeneration++
                    pauseWebMedia(resetPosition = false)
                    isPlaying = false
                    isPausedByUser = true
                    isPausedByPage = false
                    releaseBackgroundPlaybackVisibilityRetention("media-session-pause")
                    releaseWakeLock()

                    publishPlaybackState()
                    updateNotification()
                }

                override fun onStop() {
                    playProbeGeneration++
                    pauseWebMedia(resetPosition = true)
                    isPlaying = false
                    isPausedByUser = false
                    isPausedByPage = false
                    releaseBackgroundPlaybackVisibilityRetention("media-session-stop")
                    releaseWakeLock()

                    publishPlaybackState()
                    stopForeground(STOP_FOREGROUND_REMOVE)
                    isForeground = false
                    stopSelf()
                }
            })
            isActive = true
            sessionActiveSnapshot = true
        }
    }

    private fun createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel(
                CHANNEL_ID,
                "Phát nhạc và video nền",
                NotificationManager.IMPORTANCE_LOW
            ).apply {
                description = "Điều khiển nhạc/video đang phát trong NQV Browser."
                setShowBadge(false)
            }
            getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
        }
    }

    private fun startAsForeground(notification: Notification) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(
                NOTIFICATION_ID,
                notification,
                ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK
            )
        } else {
            startForeground(NOTIFICATION_ID, notification)
        }
        isForeground = true
        foregroundActive = true
        recordDiagnostic("Foreground active; notification id=$NOTIFICATION_ID")
        Log.i("NQV-MediaPlayback", "FOREGROUND_ACTIVE type=mediaPlayback notification=$NOTIFICATION_ID")
    }

    private fun buildNotification(): Notification {
        val openApp = PendingIntent.getActivity(
            this,
            0,
            Intent(this, MainActivity::class.java).apply {
                flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
            },
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val playPauseIntent = PendingIntent.getService(
            this,
            REQUEST_PLAY_PAUSE,
            Intent(this, MediaPlaybackService::class.java).apply {
                action = if (isPlaying) ACTION_PAUSE else ACTION_PLAY
            },
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val stopIntent = PendingIntent.getService(
            this,
            REQUEST_STOP,
            Intent(this, MediaPlaybackService::class.java).setAction(ACTION_STOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val playPauseAction = Notification.Action.Builder(
            if (isPlaying) android.R.drawable.ic_media_pause else android.R.drawable.ic_media_play,
            if (isPlaying) "Tạm dừng" else "Tiếp tục",
            playPauseIntent
        ).build()
        val stopAction = Notification.Action.Builder(
            android.R.drawable.ic_menu_close_clear_cancel,
            "Dừng",
            stopIntent
        ).build()

        val builder = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            Notification.Builder(this, CHANNEL_ID)
        } else {
            @Suppress("DEPRECATION")
            Notification.Builder(this)
        }
        builder
            .setSmallIcon(R.drawable.ic_nqv_notification)
            .setContentTitle(mediaTitle.ifBlank { "NQV Browser" })
            .setContentText(when {
                isPlaying -> "Đang phát nền · NQV Browser"
                isPausedByUser -> "Đã tạm dừng · NQV Browser"
                else -> "Sẵn sàng phát nền · NQV Browser"
            })
            .setSubText(Uri.parse(pageUrl).host.orEmpty())
            .setCategory(Notification.CATEGORY_TRANSPORT)
            .setVisibility(Notification.VISIBILITY_PUBLIC)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setContentIntent(openApp)
            .addAction(playPauseAction)
            .addAction(stopAction)

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.LOLLIPOP) {
            builder.setStyle(
                Notification.MediaStyle()
                    .setMediaSession(mediaSession?.sessionToken)
                    .setShowActionsInCompactView(0, 1)
            )
        }
        return builder.build()
    }

    private fun updateNotification() {
        val notification = buildNotification()
        if (isForeground) {
            getSystemService(NotificationManager::class.java).notify(NOTIFICATION_ID, notification)
        } else {
            startAsForeground(notification)
        }
    }

    private var isForeground = false

    private fun publishPlaybackState() {
        val state = if (isPlaying) PlaybackState.STATE_PLAYING else PlaybackState.STATE_PAUSED
        val actions = PlaybackState.ACTION_PLAY or PlaybackState.ACTION_PAUSE or
            PlaybackState.ACTION_PLAY_PAUSE or PlaybackState.ACTION_STOP
        mediaSession?.setPlaybackState(
            PlaybackState.Builder()
                .setActions(actions)
                .setState(state, PlaybackState.PLAYBACK_POSITION_UNKNOWN, if (isPlaying) 1f else 0f)
                .build()
        )
        updateMediaMetadata()
        Log.i(
            "NQV-MediaPlayback",
            "MEDIA_SESSION_STATE_PUBLISHED state=$state playing=$isPlaying active=${mediaSession?.isActive} title=$mediaTitle"
        )
    }

    private fun updateMediaMetadata() {
        mediaSession?.setMetadata(
            MediaMetadata.Builder()
                .putString(MediaMetadata.METADATA_KEY_TITLE, mediaTitle)
                .putString(MediaMetadata.METADATA_KEY_DISPLAY_TITLE, mediaTitle)
                .putString(MediaMetadata.METADATA_KEY_ARTIST, "NQV Browser")
                .putString(MediaMetadata.METADATA_KEY_DISPLAY_SUBTITLE, Uri.parse(pageUrl).host.orEmpty())
                .build()
        )
    }

    private fun evaluateMedia(script: String, onResult: ((String?) -> Unit)? = null) {
        val webView = retainedWebView
        if (webView == null) {
            onResult?.invoke(null)
            return
        }
        mainHandler.post {
            runCatching {
                // Hidden WebViews remain valid while the application is in background;
                // JavaScript evaluation must still be marshalled onto the UI thread.
                webView.evaluateJavascript(script) { result -> onResult?.invoke(result) }
            }.onFailure { error ->
                Log.w("NQV-MediaPlayback", "WEBVIEW_MEDIA_EVALUATION_FAILED", error)
                onResult?.invoke(null)
            }
        }
    }

    private fun playWebMedia() {
        val generation = ++playProbeGeneration
        val webView = retainedWebView
        if (webView == null) {
            completePlayProbe(generation, foundMedia = 0, playingMedia = 0, probeAvailable = false)
            return
        }
        evaluateMedia(
            "(function(){var items=Array.from(document.querySelectorAll('audio,video'));" +
                "items.forEach(function(m){try{var p=m.play();if(p&&typeof p.catch==='function'){" +
                "p.catch(function(e){try{console.warn('NQV_MEDIA_PLAY_REJECTED|'+String(e&&e.name||'Error'));}catch(ignore){}});}" +
                "}catch(e){try{console.warn('NQV_MEDIA_PLAY_REJECTED|'+String(e&&e.name||'Error'));}catch(ignore){}}});" +
                "return items.length;})()"
        )
        // Let Chromium process the play promise / playing event, then inspect the
        // actual HTMLMediaElement state. A rejected autoplay request stays PAUSED.
        mainHandler.postDelayed({
            if (generation == playProbeGeneration) probeActualMediaState(generation)
        }, 650L)
    }

    private fun probeActualMediaState(generation: Long) {
        evaluateMedia(
            "(function(){var a=Array.from(document.querySelectorAll('audio,video'));" +
                "return JSON.stringify({found:a.length,playing:a.filter(function(m){" +
                "return !m.paused&&!m.ended&&m.readyState>=2;}).length});})()"
        ) { encoded ->
            if (generation != playProbeGeneration) return@evaluateMedia
            val payload = runCatching {
                val decoded = JSONTokener(encoded ?: "null").nextValue() as? String
                    ?: return@runCatching null
                JSONObject(decoded)
            }.getOrNull()
            if (payload == null) {
                completePlayProbe(generation, foundMedia = 0, playingMedia = 0, probeAvailable = false)
            } else {
                completePlayProbe(
                    generation,
                    foundMedia = payload.optInt("found", 0),
                    playingMedia = payload.optInt("playing", 0),
                    probeAvailable = true
                )
            }
        }
    }

    private fun completePlayProbe(
        generation: Long,
        foundMedia: Int,
        playingMedia: Int,
        probeAvailable: Boolean
    ) {
        if (generation != playProbeGeneration) return
        isPlaying = probeAvailable && foundMedia > 0 && playingMedia > 0
        isPausedByUser = false
        isPausedByPage = false
        if (isPlaying) {
            (retainedWebView as? NqvMediaWebView)?.setBackgroundPlaybackVisibilityRetention(
                true,
                "notification-play-confirmed"
            )
            acquireWakeLock()
            recordDiagnostic(
                "Notification Play confirmed by WebView HTML media state",
                null
            )
        } else {
            releaseBackgroundPlaybackVisibilityRetention("notification-play-not-confirmed")
            releaseWakeLock()
            val reason = when {
                !probeAvailable -> "Không đọc được trạng thái media từ WebView"
                foundMedia == 0 -> "Trang không còn phần tử audio/video"
                else -> "Chromium chưa xác nhận media đang phát; có thể bị từ chối autoplay hoặc đang chờ dữ liệu"
            }
            recordDiagnostic("Notification Play was not confirmed by WebView", reason)
        }
        publishPlaybackState()
        updateNotification()
        Log.i(
            "NQV-MediaPlayback",
            "PLAY_REQUEST_PROBED|available=$probeAvailable|found=$foundMedia|playing=$playingMedia|confirmed=$isPlaying"
        )
    }

    private fun releaseBackgroundPlaybackVisibilityRetention(reason: String) {
        (retainedWebView as? NqvMediaWebView)?.setBackgroundPlaybackVisibilityRetention(false, reason)
    }

    private fun pauseWebMedia(resetPosition: Boolean) {
        val reset = if (resetPosition) "try{m.currentTime=0;}catch(e){}" else ""
        evaluateMedia(
            "(function(){document.querySelectorAll('audio,video').forEach(function(m){try{m.pause();$reset}catch(e){}});})()"
        )
    }

    override fun onTaskRemoved(rootIntent: Intent?) {
        recordDiagnostic("Task card removed; foreground service retained", null)
        // Keep the media foreground service alive when the task card is dismissed.
        // Explicit Stop or actual playback completion releases the service and WebView.
        Log.i("NQV-MediaPlayback", "TASK_REMOVED foreground=$isForeground playing=$isPlaying retained=${retainedWebView != null}")
        super.onTaskRemoved(rootIntent)
    }

    private val wakeLockRenewal = object : Runnable {
        override fun run() {
            val lock = wakeLock
            if (!isPlaying || !isForeground || lock == null) {
                releaseWakeLock()
                return
            }
            runCatching {
                if (lock.isHeld) lock.release()
                lock.acquire(WAKE_LOCK_LEASE_MS)
                wakeLockHeldSnapshot = lock.isHeld
                recordDiagnostic("Wake lock lease renewed while media remained Playing")
                Log.i(
                    "NQV-MediaPlayback",
                    "WAKE_LOCK_LEASE_RENEWED|held=$wakeLockHeldSnapshot|nextMs=$WAKE_LOCK_RENEW_INTERVAL_MS"
                )
            }.onFailure {
                wakeLockHeldSnapshot = false
                recordDiagnostic("Wake lock renewal failed", it.message ?: "Wake lock renewal exception")
                Log.e("NQV-MediaPlayback", "WAKE_LOCK_RENEWAL_FAILED", it)
            }
            if (wakeLockHeldSnapshot && isPlaying && isForeground) {
                mainHandler.postDelayed(this, WAKE_LOCK_RENEW_INTERVAL_MS)
            }
        }
    }

    private fun acquireWakeLock() {
        runCatching {
            wakeLock?.let { if (!it.isHeld) it.acquire(WAKE_LOCK_LEASE_MS) }
            wakeLockHeldSnapshot = wakeLock?.isHeld == true
            recordDiagnostic("Wake lock acquired=$wakeLockHeldSnapshot")
            mainHandler.removeCallbacks(wakeLockRenewal)
            if (wakeLockHeldSnapshot && isPlaying && isForeground) {
                mainHandler.postDelayed(wakeLockRenewal, WAKE_LOCK_RENEW_INTERVAL_MS)
            }
        }.onFailure {
            wakeLockHeldSnapshot = false
            recordDiagnostic("Wake lock acquire failed", it.message ?: "Wake lock acquire exception")
            Log.e("NQV-MediaPlayback", "WAKE_LOCK_ACQUIRE_FAILED", it)
        }
    }

    private fun releaseWakeLock() {
        mainHandler.removeCallbacks(wakeLockRenewal)
        runCatching {
            wakeLock?.let { if (it.isHeld) it.release() }
            wakeLockHeldSnapshot = wakeLock?.isHeld == true
            Log.i("NQV-MediaPlayback", "WAKE_LOCK_RELEASED|held=$wakeLockHeldSnapshot")
        }.onFailure {
            Log.w("NQV-MediaPlayback", "WAKE_LOCK_RELEASE_FAILED", it)
        }
    }

    override fun onDestroy() {
        recordDiagnostic("onDestroy: service instance destroyed", null)
        // Capture the actual service state before cleanup. ACTION_TEST_SELF_STOP has
        // already called stopForeground(), so the old isForeground flag alone cannot
        // tell whether this instance really owned a foreground notification.
        val foregroundWasActive = foregroundActive
        val localForegroundWasActive = isForeground
        val hadRetainedWebView = retainedWebView != null
        releaseWakeLock()

        mediaSession?.run {
            isActive = false
            release()
        }
        mediaSession = null
        sessionActiveSnapshot = false
        isForeground = false
        foregroundActive = false
        isPausedByUser = false
        isPausedByPage = false
        wakeLockHeldSnapshot = false
        unregisterAudioPlaybackObserver()
        setActiveWebView(null)
        val foregroundReset = !isForeground && !foregroundActive
        val retainedCleared = retainedWebView == null
        recordDiagnostic("Service destroyed; foregroundReset=$foregroundReset retainedCleared=$retainedCleared", null)
        Log.i(
            "NQV-MediaPlayback",
            "SERVICE_DESTROYED foregroundActiveBeforeReset=" + foregroundWasActive +
                " localForegroundBeforeReset=" + localForegroundWasActive +
                " foregroundReset=" + foregroundReset +
                " retainedBeforeReset=" + hadRetainedWebView +
                " retainedCleared=" + retainedCleared
        )
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null
}
