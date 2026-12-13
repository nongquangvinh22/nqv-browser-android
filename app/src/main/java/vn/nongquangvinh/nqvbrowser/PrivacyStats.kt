package vn.nongquangvinh.nqvbrowser

import java.util.Locale

/**
 * Counts tracker-shaped requests from the exact requests the network engine blocked.
 * This intentionally does not estimate trackers seen on the page or count all
 * analytics scripts that were allowed.
 */
internal object PrivacyStats {
    private val knownTrackerHosts = listOf(
        "scorecardresearch.com", "quantserve.com", "doubleclick.net",
        "googlesyndication.com", "google-analytics.com", "googletagmanager.com",
        "hotjar.com", "mixpanel.com", "segment.io", "segment.com",
        "clarity.ms", "amplitude.com", "appsflyer.com", "adjust.com"
    )

    private val trackerPathTokens = listOf(
        "/collect", "/analytics", "/pixel", "/beacon",
        "/telemetry", "/tracker", "/metrics"
    )

    fun trackerCount(blockedRequests: List<BlockedRequest>): Int =
        blockedRequests.count { request ->
            val host = request.host.lowercase(Locale.ROOT)
            val url = request.url.lowercase(Locale.ROOT)
            knownTrackerHosts.any { host == it || host.endsWith(".$it") } ||
                trackerPathTokens.any { token -> token in url }
        }
}
