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
