package vn.nongquangvinh.nqvbrowser

import android.graphics.Bitmap
import android.webkit.WebView

internal data class BrowserTab(
    val id: String,
    val webView: WebView,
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
    val blockedRequests: MutableList<BlockedRequest> = mutableListOf()
)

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
