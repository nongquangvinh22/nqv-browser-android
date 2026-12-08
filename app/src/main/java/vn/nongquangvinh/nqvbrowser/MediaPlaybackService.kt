package vn.nongquangvinh.nqvbrowser

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder

/**
 * Keeps the browser process at media-playback priority while a page is actively
 * playing audio/video. The WebView remains responsible for decoding and playback.
 */
class MediaPlaybackService : Service() {
    companion object {
        const val ACTION_START = "vn.nongquangvinh.nqvbrowser.action.MEDIA_START"
        const val ACTION_STOP = "vn.nongquangvinh.nqvbrowser.action.MEDIA_STOP"
        private const val CHANNEL_ID = "nqv_media_playback"
        private const val NOTIFICATION_ID = 4107

        fun start(context: Context, title: String, pageUrl: String) {
            val intent = Intent(context, MediaPlaybackService::class.java).apply {
                action = ACTION_START
                putExtra("title", title.take(90))
                putExtra("url", pageUrl.take(180))
            }
            try {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) context.startForegroundService(intent)
                else context.startService(intent)
            } catch (_: IllegalStateException) {
                // Android can reject a late background start. A foreground poll retries.
            } catch (_: SecurityException) {
                // Respect platform foreground-service policy.
            }
        }

        fun stop(context: Context) {
            context.stopService(Intent(context, MediaPlaybackService::class.java))
        }
    }

    private var mediaTitle = "Đang phát media"
    private var pageUrl = ""

    override fun onCreate() {
        super.onCreate()
        createNotificationChannel()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_STOP -> {
                stopForeground(STOP_FOREGROUND_REMOVE)
                stopSelf()
                return START_NOT_STICKY
            }
            ACTION_START, null -> {
                mediaTitle = intent?.getStringExtra("title")?.takeIf { it.isNotBlank() } ?: mediaTitle
                pageUrl = intent?.getStringExtra("url").orEmpty()
                val notification = buildNotification()
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                    startForeground(
                        NOTIFICATION_ID,
                        notification,
                        ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK
                    )
                } else {
                    startForeground(NOTIFICATION_ID, notification)
                }
            }
        }
        return START_STICKY
    }

    private fun createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel(
                CHANNEL_ID,
                "Phát nhạc và video nền",
                NotificationManager.IMPORTANCE_LOW
            ).apply {
                description = "Thông báo khi trang trong NQV Browser đang phát media nền."
                setShowBadge(false)
            }
            getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
        }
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
        val stop = PendingIntent.getService(
            this,
            1,
            Intent(this, MediaPlaybackService::class.java).setAction(ACTION_STOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val builder = Notification.Builder(this, CHANNEL_ID)
        return builder
            .setSmallIcon(R.drawable.ic_nqv_notification)
            .setContentTitle(mediaTitle.ifBlank { "NQV Browser" })
            .setContentText("Đang phát trong nền · NQV Browser")
            .setSubText(pageUrl)
            .setCategory(Notification.CATEGORY_TRANSPORT)
            .setVisibility(Notification.VISIBILITY_PUBLIC)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setContentIntent(openApp)
            .addAction(android.R.drawable.ic_media_pause, "Dừng dịch vụ", stop)
            .build()
    }

    override fun onBind(intent: Intent?): IBinder? = null
}
