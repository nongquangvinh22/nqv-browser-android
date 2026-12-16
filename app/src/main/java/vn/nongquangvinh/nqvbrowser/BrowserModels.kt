package vn.nongquangvinh.nqvbrowser

import android.graphics.Bitmap
import android.webkit.WebView

internal class BrowserTab(
    val id: String,
    var webView: WebView,
    val privateMode: Boolean,
    var url: String = "https://start.nqv.local/",
    var title: String = "Tab mới",
    @Volatile var startPageHtml: String? = null,
    // A user-requested destination supersedes any asynchronous internal start-page load.
    @Volatile var lastExplicitNavigationUrl: String? = null,
    @Volatile var navigationGeneration: Long = 0L,
    @Volatile var startPageNavigationGeneration: Long = 0L,
    @Volatile var recoveredStartNavigationGeneration: Long = -1L,
    var thumbnail: Bitmap? = null,
    // Thumbnails are captured lazily only when a tab is left or the tab grid opens.
    // This prevents repeated full-WebView draws during page load/scroll.
    var thumbnailDirty: Boolean = true,
    var blockedCount: Int = 0,
    val blockedRequests: MutableList<BlockedRequest> = mutableListOf(),
    var totalRendererCrashes: Int = 0,
    var rendererCrashesInWindow: Int = 0,
    var rendererCrashWindowStartedAtElapsedMs: Long = 0L,
    var lastRendererExitSummary: String = "Chưa ghi nhận"
)

internal data class RendererCrashWindow(
    val count: Int,
    val startedAtElapsedMs: Long
)

internal object RendererRecoveryPolicy {
    const val MAX_RECOVERIES_PER_WINDOW = 2
    const val CRASH_WINDOW_MS = 60_000L
    const val RETRY_DELAY_MS = 1_500L

    fun recordCrash(previousCount: Int, windowStartedAt: Long, nowElapsedMs: Long): RendererCrashWindow {
        val windowExpired = windowStartedAt <= 0L ||
            nowElapsedMs < windowStartedAt ||
            nowElapsedMs - windowStartedAt > CRASH_WINDOW_MS
        return if (windowExpired) {
            RendererCrashWindow(1, nowElapsedMs)
        } else {
            RendererCrashWindow(previousCount + 1, windowStartedAt)
        }
    }

    fun shouldAutoRecover(crashCountInWindow: Int): Boolean =
        crashCountInWindow in 1..MAX_RECOVERIES_PER_WINDOW
}

internal data class BlockedRequest(
    val url: String,
    val host: String,
    val resourceType: String,
    val blockedAt: Long = System.currentTimeMillis(),
    val rule: String? = null
)

internal data class SavedPage(
    val title: String,
    val url: String,
    val visitedAt: Long = 0L
)
