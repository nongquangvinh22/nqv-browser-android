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
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.util.Log
import android.webkit.WebView
import java.lang.ref.WeakReference

/**
 * Foreground media-playback service for HTML audio/video hosted in the browser WebView.
 * WebView remains the decoder; this service keeps the browser process at media priority,
 * exposes transport actions in the notification/MediaSession, and holds a partial wake lock
 * only while background playback is active.
 */
class MediaPlaybackService : Service() {
    companion object {
        const val ACTION_START = "vn.nongquangvinh.nqvbrowser.action.MEDIA_START"
        const val ACTION_PLAY = "vn.nongquangvinh.nqvbrowser.action.MEDIA_PLAY"
        const val ACTION_PAUSE = "vn.nongquangvinh.nqvbrowser.action.MEDIA_PAUSE"
        const val ACTION_STOP = "vn.nongquangvinh.nqvbrowser.action.MEDIA_STOP"
        const val ACTION_WEB_PLAYING = "vn.nongquangvinh.nqvbrowser.action.MEDIA_WEB_PLAYING"

        private const val CHANNEL_ID = "nqv_media_playback"
        private const val NOTIFICATION_ID = 4107
        private const val REQUEST_PLAY_PAUSE = 4108
        private const val REQUEST_STOP = 4109

        // Retain the renderer while this foreground service owns active background playback.
        // Activity destruction must not drop the WebView/audio pipeline mid-song.
        @Volatile private var retainedWebView: WebView? = null
        @Volatile var isPausedByUser: Boolean = false
            private set

        fun setActiveWebView(webView: WebView?) {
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

        fun resumeFromPage(context: Context) {
            runCatching {
                context.startService(Intent(context, MediaPlaybackService::class.java).setAction(ACTION_WEB_PLAYING))
            }.onFailure { Log.e("NQV-MediaPlayback", "Unable to request media resume from page", it) }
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
    private var isPlaying = true
    private var mediaSession: MediaSession? = null
    private var wakeLock: PowerManager.WakeLock? = null
    private var audioManager: AudioManager? = null
    private var audioFocusRequest: AudioFocusRequest? = null
    private var hasAudioFocus = false
    private var resumeAfterFocusGain = false
    private val mainHandler = Handler(Looper.getMainLooper())
    private val audioFocusListener = AudioManager.OnAudioFocusChangeListener { change ->
        Log.i("NQV-MediaPlayback", "AUDIO_FOCUS_CHANGE value=$change")
        when (change) {
            AudioManager.AUDIOFOCUS_GAIN -> {
                hasAudioFocus = true
                if (resumeAfterFocusGain) {
                    resumeAfterFocusGain = false
                    playWebMedia()
                    isPlaying = true
                    isPausedByUser = false
                    acquireWakeLock()
                    publishPlaybackState()
                    updateNotification()
                } else setWebMediaVolume(1.0)
            }
            AudioManager.AUDIOFOCUS_LOSS_TRANSIENT -> {
                resumeAfterFocusGain = isPlaying
                pauseWebMedia(resetPosition = false)
                isPlaying = false
                isPausedByUser = true
                releaseWakeLock()
                publishPlaybackState()
                updateNotification()
            }
            AudioManager.AUDIOFOCUS_LOSS_TRANSIENT_CAN_DUCK -> setWebMediaVolume(0.25)
            AudioManager.AUDIOFOCUS_LOSS -> {
                resumeAfterFocusGain = false
                pauseWebMedia(resetPosition = false)
                isPlaying = false
                isPausedByUser = false
                releaseWakeLock()
                abandonMediaAudioFocus()
                publishPlaybackState()
                updateNotification()
            }
        }
    }

    override fun onCreate() {
        super.onCreate()
        Log.i("NQV-MediaPlayback", "MediaPlaybackService onCreate")
        createNotificationChannel()
        createMediaSession()
        audioManager = getSystemService(Context.AUDIO_SERVICE) as AudioManager
        val manager = getSystemService(Context.POWER_SERVICE) as PowerManager
        wakeLock = manager.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "NQVBrowser:MediaPlayback").apply {
            setReferenceCounted(false)
        }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        Log.i("NQV-MediaPlayback", "onStartCommand action=${intent?.action} sdk=${Build.VERSION.SDK_INT}")
        if (intent == null && retainedWebView == null) {
            Log.w("NQV-MediaPlayback", "STICKY_RESTART_WITHOUT_WEBVIEW; cannot restore a destroyed WebView session")
            stopSelf(startId)
            return START_NOT_STICKY
        }
        when (intent?.action) {
            ACTION_STOP -> {
                pauseWebMedia(resetPosition = true)
                isPausedByUser = false
                releaseWakeLock()
                mediaSession?.isActive = false
                abandonMediaAudioFocus()
                setActiveWebView(null)
                stopForeground(STOP_FOREGROUND_REMOVE)
                isForeground = false
                stopSelf()
                return START_NOT_STICKY
            }
            ACTION_PAUSE -> {
                pauseWebMedia(resetPosition = false)
                isPlaying = false
                isPausedByUser = true
                releaseWakeLock()
                abandonMediaAudioFocus()
                publishPlaybackState()
                updateNotification()
            }
            ACTION_PLAY, ACTION_WEB_PLAYING -> {
                if (requestMediaAudioFocus()) {
                    playWebMedia()
                    isPlaying = true
                    isPausedByUser = false
                    acquireWakeLock()
                } else {
                    pauseWebMedia(resetPosition = false)
                    isPlaying = false
                    isPausedByUser = true
                    releaseWakeLock()
                }
                publishPlaybackState()
                updateNotification()
            }
            ACTION_START, null -> {
                mediaTitle = intent?.getStringExtra("title")?.takeIf { it.isNotBlank() } ?: mediaTitle
                pageUrl = intent?.getStringExtra("url").orEmpty()
                // Android 15 (target SDK 35+) may reject audio-focus requests unless
                // the app is foregrounded or already running an eligible FGS. Promote
                // to mediaPlayback foreground before requesting focus.
                isPlaying = true
                mediaSession?.isActive = true
                updateMediaMetadata()
                startAsForeground(buildNotification())
                if (requestMediaAudioFocus()) {
                    isPausedByUser = false
                    acquireWakeLock()
                } else {
                    pauseWebMedia(resetPosition = false)
                    isPlaying = false
                    isPausedByUser = true
                    releaseWakeLock()
                }
                publishPlaybackState()
                updateNotification()
            }
        }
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
                    if (requestMediaAudioFocus()) {
                        playWebMedia()
                        isPlaying = true
                        isPausedByUser = false
                        acquireWakeLock()
                    } else {
                        pauseWebMedia(resetPosition = false)
                        isPlaying = false
                        isPausedByUser = true
                        releaseWakeLock()
                    }
                    publishPlaybackState()
                    updateNotification()
                }

                override fun onPause() {
                    pauseWebMedia(resetPosition = false)
                    isPlaying = false
                    isPausedByUser = true
                    releaseWakeLock()
                    abandonMediaAudioFocus()
                    publishPlaybackState()
                    updateNotification()
                }

                override fun onStop() {
                    pauseWebMedia(resetPosition = true)
                    isPlaying = false
                    isPausedByUser = false
                    releaseWakeLock()
                    abandonMediaAudioFocus()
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
            .setContentText(if (isPlaying) "Đang phát nền · NQV Browser" else "Đã tạm dừng · NQV Browser")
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

    private fun evaluateMedia(script: String) {
        val webView = retainedWebView ?: return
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

    private fun requestMediaAudioFocus(): Boolean {
        val manager = audioManager ?: (getSystemService(Context.AUDIO_SERVICE) as AudioManager).also { audioManager = it }
        val attributes = AudioAttributes.Builder()
            .setUsage(AudioAttributes.USAGE_MEDIA)
            .setContentType(AudioAttributes.CONTENT_TYPE_MUSIC)
            .build()
        val result = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val request = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN)
                .setAudioAttributes(attributes)
                .setAcceptsDelayedFocusGain(false)
                .setWillPauseWhenDucked(false)
                .setOnAudioFocusChangeListener(audioFocusListener, mainHandler)
                .build()
            audioFocusRequest = request
            manager.requestAudioFocus(request)
        } else {
            @Suppress("DEPRECATION")
            manager.requestAudioFocus(audioFocusListener, AudioManager.STREAM_MUSIC, AudioManager.AUDIOFOCUS_GAIN)
        }
        hasAudioFocus = result == AudioManager.AUDIOFOCUS_REQUEST_GRANTED
        Log.i("NQV-MediaPlayback", "AUDIO_FOCUS_REQUEST result=$result granted=$hasAudioFocus")
        return hasAudioFocus
    }

    private fun abandonMediaAudioFocus() {
        val manager = audioManager ?: return
        runCatching {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                audioFocusRequest?.let { manager.abandonAudioFocusRequest(it) }
            } else {
                @Suppress("DEPRECATION")
                manager.abandonAudioFocus(audioFocusListener)
            }
        }
        hasAudioFocus = false
        audioFocusRequest = null
    }

    private fun setWebMediaVolume(volume: Double) {
        evaluateMedia("(function(){document.querySelectorAll('audio,video').forEach(function(m){try{m.volume=$volume;}catch(e){}});})()")
    }

    override fun onTaskRemoved(rootIntent: Intent?) {
        // Keep the media foreground service alive when the task card is dismissed.
        // Explicit Stop or actual playback completion releases the service and WebView.
        Log.i("NQV-MediaPlayback", "TASK_REMOVED foreground=$isForeground playing=$isPlaying retained=${retainedWebView != null}")
        super.onTaskRemoved(rootIntent)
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

    override fun onDestroy() {
        releaseWakeLock()
        abandonMediaAudioFocus()
        mediaSession?.run {
            isActive = false
            release()
        }
        mediaSession = null
        isForeground = false
        isPausedByUser = false
        setActiveWebView(null)
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null
}
