package vn.nongquangvinh.nqvbrowser

/**
 * Shared visible disclosure requirements for Settings and the in-app licence page.
 * An off-screen child is never accepted as evidence that a disclosure is visible.
 */
internal object SettingsAdblockDisclosureContract {
    const val ENGINE_LABEL = "adblock-rust 0.13.2"
    const val ENGINE_LICENSE_LABEL = "MPL-2.0"
    const val FILTER_LABEL = "1Hosts Lite"
    const val FILTER_LICENSE_LABEL = "1Hosts Lite · MPL-2.0"
    const val RESOURCE_DISCLOSURE =
        "Resource catalog dự án rỗng; không đóng gói tài nguyên scriptlet/redirect GPL"
    const val SETTINGS_SCROLL_CONTAINER_DESCRIPTION = "Danh sách cài đặt NQV Browser"

    data class Decision(
        val allowed: Boolean,
        val reason: String,
        val missingLabels: List<String> = emptyList()
    )

    fun evaluateVisibleDisclosure(
        visibleText: String,
        targetVisible: Boolean,
        viewportMoved: Boolean
    ): Decision {
        if (Regex("\\bBrave\\b", RegexOption.IGNORE_CASE).containsMatchIn(visibleText)) {
            return Decision(false, "competitor-brand-visible")
        }
        if (!targetVisible) {
            return Decision(
                false,
                if (viewportMoved) "adblock-disclosure-not-visible"
                else "settings-viewport-did-not-move"
            )
        }
        val normalized = visibleText.replace(Regex("\\s+"), " ").trim()
        val required = listOf(
            ENGINE_LABEL,
            ENGINE_LICENSE_LABEL,
            FILTER_LABEL,
            RESOURCE_DISCLOSURE
        )
        val missing = required.filterNot { normalized.contains(it, ignoreCase = true) }
        return if (missing.isEmpty()) {
            Decision(true, "visible-and-complete")
        } else {
            Decision(false, "adblock-disclosure-missing", missing)
        }
    }
}
