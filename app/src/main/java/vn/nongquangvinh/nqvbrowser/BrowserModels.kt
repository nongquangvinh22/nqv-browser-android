package vn.nongquangvinh.nqvbrowser

import android.webkit.WebView

internal data class BrowserTab(
    val id: String,
    val webView: WebView,
    val privateMode: Boolean,
    var url: String = "https://start.nqv.local/",
    var title: String = "Tab mới",
    var blockedCount: Int = 0
)

internal data class SavedPage(val title: String, val url: String)
