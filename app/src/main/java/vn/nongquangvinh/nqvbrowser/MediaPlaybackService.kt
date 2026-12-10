package vn.nongquangvinh.nqvbrowser

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.media.MediaMetadata
import android.media.session.MediaSession
import android.media.session.PlaybackState
import android.net.Uri
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import android.util.Log
import android.webkit.WebView

/**
 * Foreground media-playback service for HTML audio/video hosted in the browser WebView.
 * WebView remains the decoder; this service keeps the browser process at media priority,
 * exposes transport actions in the notification/MediaSession, and holds a partial wake lock
 * only while background playback is active.
 */
class MediaPlaybackService : Service() {
    companion object {
        const val ACTION_ARM = "vn.nongquangvinh.nqvbrowser.action.MEDIA_ARM"
        const val ACTION_START = "vn.nongquangvinh.nqvbrowser.action.MEDIA_START"
        const val ACTION_PLAY = "vn.nongquangvinh.nqvbrowser.action.MEDIA_PLAY"
        const val ACTION_PAUSE = "vn.nongquangvinh.nqvbrowser.action.MEDIA_PAUSE"
        const val ACTION_STOP = "vn.nongquangvinh.nqvbrowser.action.MEDIA_STOP"

        private const val CHANNEL_ID = "nqv_media_playback"
        private const val NOTIFICATION_ID = 4107
        private const val REQUEST_PLAY_PAUSE = 4108
        private const val REQUEST_STOP = 4109

        @Volatile
        private var activeWebView: WebView? = null
        @Volatile
        private var publishedPlayingState = false

        fun setActiveWebView(webView: WebView?) {
            activeWebView = webView
        }

        fun hasActiveWebView(): Boolean = activeWebView != null

        fun isPlaying(): Boolean = publishedPlayingState

        fun arm(context: Context, title: String, pageUrl: String): Boolean {
            val intent = Intent(context, MediaPlaybackService::class.java).apply {
                action = ACTION_ARM
                putExtra("title", title.take(90))
                putExtra("url", pageUrl.take(180))
            }
            return startForegroundRequest(context, intent)
        }

        fun start(context: Context, title: String, pageUrl: String): Boolean {
            val intent = Intent(context, MediaPlaybackService::class.java).apply {
                action = ACTION_START
                putExtra("title", title.take(90))
                putExtra("url", pageUrl.take(180))
            }
            return startForegroundRequest(context, intent)
        }

        private fun startForegroundRequest(context: Context, intent: Intent): Boolean {
            return try {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) context.startForegroundService(intent)
                else context.startService(intent)
                Log.i("NQV-MediaPlayback", "Foreground media service request action=${intent.action}")
                true
            } catch (error: IllegalStateException) {
                Log.e("NQV-MediaPlayback", "Foreground media service start rejected by platform", error)
                false
            } catch (error: SecurityException) {
                Log.e("NQV-MediaPlayback", "Foreground media service start denied by permission/policy", error)
                false
            } catch (error: RuntimeException) {
                Log.e("NQV-MediaPlayback", "Unexpected foreground media service start failure", error)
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
    private var mediaSession: MediaSession? = null
    private var wakeLock: PowerManager.WakeLock? = null
    private var isArmed = false
    private var resumeAfterFocusGain = false
    private var audioFocusRequest: AudioFocusRequest? = null
    private val audioManager by lazy { getSystemService(Context.AUDIO_SERVICE) as AudioManager }
    private val audioFocusListener = AudioManager.OnAudioFocusChangeListener { change ->
        when (change) {
            AudioManager.AUDIOFOCUS_GAIN -> {
                if (resumeAfterFocusGain) {
                    resumeAfterFocusGain = false
                    playWebMedia()
                    isPlaying = true
                    isArmed = false
                    acquireWakeLock()
                    publishPlaybackState()
                    updateNotification()
                }
            }
            AudioManager.AUDIOFOCUS_LOSS,
            AudioManager.AUDIOFOCUS_LOSS_TRANSIENT,
            AudioManager.AUDIOFOCUS_LOSS_TRANSIENT_CAN_DUCK -> {
                resumeAfterFocusGain = change != AudioManager.AUDIOFOCUS_LOSS && isPlaying
                if (isPlaying) pauseWebMedia(resetPosition = false)
                isPlaying = false
                releaseWakeLock()
                publishPlaybackState()
                updateNotification()
                if (change == AudioManager.AUDIOFOCUS_LOSS) abandonAudioFocus()
            }
        }
    }

    override fun onCreate() {
        super.onCreate()
        Log.i("NQV-MediaPlayback", "MediaPlaybackService onCreate")
        createNotificationChannel()
        createMediaSession()
        val manager = getSystemService(Context.POWER_SERVICE) as PowerManager
        wakeLock = manager.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "NQVBrowser:MediaPlayback").apply {
            setReferenceCounted(false)
        }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        Log.i("NQV-MediaPlayback", "onStartCommand action=${intent?.action} sdk=${Build.VERSION.SDK_INT}")
        when (intent?.action) {
            ACTION_STOP -> {
                pauseWebMedia(resetPosition = true)
                isPlaying = false
                isArmed = false
                publishedPlayingState = false
                releaseWakeLock()
                abandonAudioFocus()
                mediaSession?.isActive = false
                stopForeground(STOP_FOREGROUND_REMOVE)
                isForeground = false
                stopSelf()
                return START_NOT_STICKY
            }
            ACTION_ARM -> {
                mediaTitle = intent.getStringExtra("title")?.takeIf { it.isNotBlank() } ?: "NQV Browser"
                pageUrl = intent.getStringExtra("url").orEmpty()
                isPlaying = false
                isArmed = true
                releaseWakeLock()
                abandonAudioFocus()
                mediaSession?.isActive = true
                updateMediaMetadata()
                publishPlaybackState()
                startAsForeground(buildNotification())
                Log.i("NQV-MediaPlayback", "MEDIA_SERVICE_ARMED before background transition")
            }
            ACTION_PAUSE -> {
                pauseWebMedia(resetPosition = false)
                isPlaying = false
                isArmed = true
                resumeAfterFocusGain = false
                releaseWakeLock()
                abandonAudioFocus()
                publishPlaybackState()
                updateNotification()
            }
            ACTION_PLAY -> {
                if (requestAudioFocus()) {
                    playWebMedia()
                    isPlaying = true
                    isArmed = false
                    acquireWakeLock()
                } else {
                    isPlaying = false
                    Log.w("NQV-MediaPlayback", "PLAY_REJECTED audio focus unavailable")
                }
                publishPlaybackState()
                updateNotification()
            }
            ACTION_START, null -> {
                mediaTitle = intent?.getStringExtra("title")?.takeIf { it.isNotBlank() } ?: mediaTitle
                pageUrl = intent?.getStringExtra("url").orEmpty().ifBlank { pageUrl }
                mediaSession?.isActive = true
                if (requestAudioFocus()) {
                    isPlaying = true
                    isArmed = false
                    acquireWakeLock()
                } else {
                    isPlaying = false
                    isArmed = true
                    releaseWakeLock()
                    Log.w("NQV-MediaPlayback", "MEDIA_START_WITHOUT_AUDIO_FOCUS")
                }
                updateMediaMetadata()
                publishPlaybackState()
                startAsForeground(buildNotification())
            }
        }
        schedulePlaybackMonitor()
        return START_STICKY
    }

    private fun createMediaSession() {
        mediaSession = MediaSession(this, "NQV Browser media").apply {
            setFlags(
                MediaSession.FLAG_HANDLES_MEDIA_BUTTONS or
                    MediaSession.FLAG_HANDLES_TRANSPORT_CONTROLS
            )
            setCallback(object : MediaSession.Callback() {
                override fun onPlay() {
                    if (requestAudioFocus()) {
                        playWebMedia()
                        isPlaying = true
                        isArmed = false
                        acquireWakeLock()
                    } else {
                        isPlaying = false
                        Log.w("NQV-MediaPlayback", "MEDIA_SESSION_PLAY_REJECTED no audio focus")
                    }
                    publishPlaybackState()
                    updateNotification()
                }

                override fun onPause() {
                    pauseWebMedia(resetPosition = false)
                    isPlaying = false
                    isArmed = true
                    resumeAfterFocusGain = false
                    releaseWakeLock()
                    abandonAudioFocus()
                    publishPlaybackState()
                    updateNotification()
                }

                override fun onStop() {
                    pauseWebMedia(resetPosition = true)
                    isPlaying = false
                    isArmed = false
                    publishedPlayingState = false
                    releaseWakeLock()
                    abandonAudioFocus()
                    publishPlaybackState()
                    stopForeground(STOP_FOREGROUND_REMOVE)
                    isForeground = false
                    stopSelf()
                }
            })
            isActive = true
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
        Log.i("NQV-MediaPlayback", "Foreground notification published id=$NOTIFICATION_ID")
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
            .setContentText(
                if (isPlaying) "Đang phát nền · NQV Browser"
                else if (isArmed) "Sẵn sàng phát nền · NQV Browser"
                else "Đã tạm dừng · NQV Browser"
            )
            .setSubText(Uri.parse(pageUrl).host.orEmpty())
            .setCategory(Notification.CATEGORY_TRANSPORT)
            .setVisibility(Notification.VISIBILITY_PUBLIC)
            .setOngoing(isPlaying)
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
    private val playbackMonitorHandler = android.os.Handler(android.os.Looper.getMainLooper())
    private var noPlaybackProbeCount = 0
    private val playbackMonitor = object : Runnable {
        override fun run() {
            if (!isPlaying) return
            val web = activeWebView
            if (web == null) {
                Log.w("NQV-MediaPlayback", "BACKGROUND_PROBE_NO_WEBVIEW")
                schedulePlaybackMonitor()
                return
            }
            runCatching {
                web.evaluateJavascript(
                    "(function(){return Array.from(document.querySelectorAll('audio,video')).some(function(m){return !m.paused&&!m.ended&&m.readyState>0;});})()"
                ) { result ->
                    if (!isPlaying) return@evaluateJavascript
                    if (result == "true") {
                        noPlaybackProbeCount = 0
                    } else {
                        noPlaybackProbeCount += 1
                        Log.d("NQV-MediaPlayback", "BACKGROUND_NO_MEDIA_PROBE count=$noPlaybackProbeCount")
                        if (noPlaybackProbeCount >= 8) {
                            Log.i("NQV-MediaPlayback", "BACKGROUND_MEDIA_ENDED_STOPPING_SERVICE")
                            isPlaying = false
                            isArmed = false
                            publishedPlayingState = false
                            releaseWakeLock()
                            abandonAudioFocus()
                            publishPlaybackState()
                            stopForeground(STOP_FOREGROUND_REMOVE)
                            isForeground = false
                            stopSelf()
                        }
                    }
                }
            }.onFailure {
                Log.w("NQV-MediaPlayback", "BACKGROUND_MEDIA_PROBE_FAILED", it)
            }
            schedulePlaybackMonitor()
        }
    }

    private fun schedulePlaybackMonitor() {
        playbackMonitorHandler.removeCallbacks(playbackMonitor)
        if (isPlaying) playbackMonitorHandler.postDelayed(playbackMonitor, 1800L)
    }

    private fun publishPlaybackState() {
        val state = if (isPlaying) PlaybackState.STATE_PLAYING else PlaybackState.STATE_PAUSED
        publishedPlayingState = isPlaying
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

    private fun evaluateMedia(script: String) {
        val webView = activeWebView ?: return
        runCatching {
            webView.post {
                if (!webView.isAttachedToWindow && !webView.isShown) {
                    // Hidden WebViews remain valid while an app is in the background.
                }
                webView.evaluateJavascript(script, null)
            }
        }
    }

    private fun playWebMedia() {
        evaluateMedia(
            "(function(){document.querySelectorAll('audio,video').forEach(function(m){try{var p=m.play();if(p&&p.catch)p.catch(function(){});}catch(e){}});})()"
        )
    }

    private fun pauseWebMedia(resetPosition: Boolean) {
        val reset = if (resetPosition) "try{m.currentTime=0;}catch(e){}" else ""
        evaluateMedia(
            "(function(){document.querySelectorAll('audio,video').forEach(function(m){try{m.pause();$reset}catch(e){}});})()"
        )
    }

    private fun requestAudioFocus(): Boolean {
        return try {
            val result = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                val request = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN)
                    .setAudioAttributes(
                        AudioAttributes.Builder()
                            .setUsage(AudioAttributes.USAGE_MEDIA)
                            .setContentType(AudioAttributes.CONTENT_TYPE_MUSIC)
                            .build()
                    )
                    .setWillPauseWhenDucked(true)
                    .setOnAudioFocusChangeListener(audioFocusListener)
                    .build()
                audioFocusRequest = request
                audioManager.requestAudioFocus(request)
            } else {
                @Suppress("DEPRECATION")
                audioManager.requestAudioFocus(
                    audioFocusListener,
                    AudioManager.STREAM_MUSIC,
                    AudioManager.AUDIOFOCUS_GAIN
                )
            }
            val granted = result == AudioManager.AUDIOFOCUS_REQUEST_GRANTED
            Log.i("NQV-MediaPlayback", "AUDIO_FOCUS_REQUEST granted=$granted result=$result")
            granted
        } catch (error: RuntimeException) {
            Log.e("NQV-MediaPlayback", "AUDIO_FOCUS_REQUEST_FAILED", error)
            false
        }
    }

    private fun abandonAudioFocus() {
        runCatching {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                audioFocusRequest?.let { audioManager.abandonAudioFocusRequest(it) }
            } else {
                @Suppress("DEPRECATION")
                audioManager.abandonAudioFocus(audioFocusListener)
            }
        }
        audioFocusRequest = null
    }

    private fun acquireWakeLock() {
        runCatching {
            wakeLock?.let { if (!it.isHeld) it.acquire() }
        }
    }

    private fun releaseWakeLock() {
        runCatching {
            wakeLock?.let { if (it.isHeld) it.release() }
        }
    }

    override fun onTaskRemoved(rootIntent: Intent?) {
        // A swipe from Recents removes the UI task, not the user's explicit media session.
        // Keep the foreground media service and its retained WebView alive until Stop or playback end.
        Log.i("NQV-MediaPlayback", "TASK_REMOVED_KEEP_MEDIA_FGS playing=$isPlaying")
        super.onTaskRemoved(rootIntent)
    }

    override fun onDestroy() {
        playbackMonitorHandler.removeCallbacks(playbackMonitor)
        releaseWakeLock()
        abandonAudioFocus()
        publishedPlayingState = false
        mediaSession?.run {
            isActive = false
            release()
        }
        mediaSession = null
        isForeground = false
        activeWebView = null
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null
}
