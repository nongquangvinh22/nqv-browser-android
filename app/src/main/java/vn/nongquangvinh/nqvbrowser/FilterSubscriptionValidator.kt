package vn.nongquangvinh.nqvbrowser

/**
 * Fails closed for subscription identity/format errors before any downloaded list
 * can replace a known-good on-device cache.
 */
internal object FilterSubscriptionValidator {
    private const val EXPECTED_TITLE = "! Title: 1Hosts (Lite)"

    fun validate1HostsLite(text: String, source: String = "1Hosts Lite") {
        require(text.length > 100) {
            "Filter list unexpectedly short: $source"
        }
        val firstLine = text.lineSequence().firstOrNull()?.trim().orEmpty()
        require(firstLine.equals(EXPECTED_TITLE, ignoreCase = true)) {
            "Unexpected subscription header; expected 1Hosts Lite from $source"
        }
        require(text.lineSequence().any { line ->
            val rule = line.trim()
            rule.startsWith("||") || rule.startsWith("@@||")
        }) {
            "Subscription contains no supported network rules: $source"
        }
    }
}
