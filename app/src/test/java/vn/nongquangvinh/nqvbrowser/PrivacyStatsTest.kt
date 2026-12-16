package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertEquals
import org.junit.Test

class PrivacyStatsTest {
    @Test
    fun countsOnlyRequestsMatchingKnownTrackerHostOrEndpointPatterns() {
        val blocked = listOf(
            BlockedRequest(
                url = "https://www.google-analytics.com/g/collect?v=2",
                host = "www.google-analytics.com",
                resourceType = "XHR"
            ),
            BlockedRequest(
                url = "https://cdn.example.net/assets/ad.js",
                host = "cdn.example.net",
                resourceType = "SCRIPT"
            ),
            BlockedRequest(
                url = "https://metrics.example.net/telemetry/pixel",
                host = "metrics.example.net",
                resourceType = "IMAGE"
            )
        )

        assertEquals(2, PrivacyStats.trackerCount(blocked))
    }

    @Test
    fun returnsZeroForEmptyOrNonTrackerRequests() {
        assertEquals(0, PrivacyStats.trackerCount(emptyList()))
        assertEquals(
            0,
            PrivacyStats.trackerCount(
                listOf(
                    BlockedRequest(
                        url = "https://static.example.net/app.css",
                        host = "static.example.net",
                        resourceType = "STYLESHEET"
                    )
                )
            )
        )
    }
}
