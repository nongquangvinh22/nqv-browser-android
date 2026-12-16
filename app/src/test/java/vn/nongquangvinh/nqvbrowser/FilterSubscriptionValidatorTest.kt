package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class FilterSubscriptionValidatorTest {
    @Test
    fun acceptsMplOneHostsLiteNetworkRules() {
        val text = """
            ! Title: 1Hosts (Lite)
            ! Last modified: 2026-12-13T00:00:00Z
            ! Licence: MPLv2
            ||ads.example^
            ||tracker.example^
            @@||allowed.example^
        """.trimIndent()

        FilterSubscriptionValidator.validate1HostsLite(text)
    }

    @Test
    fun rejectsUnexpectedSubscriptionHeaderBeforeCacheWrite() {
        val text = """
            ! Title: EasyList
            ! License: GPL
            ||ads.example^
            ||tracker.example^
            ||metrics.example^
        """.trimIndent()

        assertThrows(IllegalArgumentException::class.java) {
            FilterSubscriptionValidator.validate1HostsLite(text, "unexpected publisher")
        }
    }

    @Test
    fun rejectsListsWithoutSupportedNetworkRules() {
        val text = """
            ! Title: 1Hosts (Lite)
            ! Licence: MPLv2
            ! only comments and metadata
            ! there are deliberately no network rules in this test
            ! another comment for minimum length
        """.trimIndent()

        assertThrows(IllegalArgumentException::class.java) {
            FilterSubscriptionValidator.validate1HostsLite(text)
        }
    }
}
