package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class SettingsAdblockDisclosureContractTest {
    private val neutralVisibleText = listOf(
        "Engine: adblock-rust 0.13.2 · MPL-2.0",
        "Bộ lọc: 1Hosts Lite · MPL-2.0",
        SettingsAdblockDisclosureContract.RESOURCE_DISCLOSURE
    ).joinToString(" ")

    @Test
    fun competitorBrandInVisibleSettingsDisclosureFails() {
        val result = SettingsAdblockDisclosureContract.evaluateVisibleDisclosure(
            "Engine: Brave adblock-rust 0.13.2 · MPL-2.0 1Hosts Lite " +
                SettingsAdblockDisclosureContract.RESOURCE_DISCLOSURE,
            targetVisible = true,
            viewportMoved = true
        )
        assertFalse(result.allowed)
        assertEquals("competitor-brand-visible", result.reason)
    }

    @Test
    fun neutralEngineAndLicenceDisclosurePassesWhenVisible() {
        val result = SettingsAdblockDisclosureContract.evaluateVisibleDisclosure(
            neutralVisibleText,
            targetVisible = true,
            viewportMoved = true
        )
        assertTrue(result.allowed)
        assertEquals("visible-and-complete", result.reason)
        assertTrue(result.missingLabels.isEmpty())
    }

    @Test
    fun missingLicenceLabelFails() {
        val result = SettingsAdblockDisclosureContract.evaluateVisibleDisclosure(
            neutralVisibleText.replace("MPL-2.0", ""),
            targetVisible = true,
            viewportMoved = true
        )
        assertFalse(result.allowed)
        assertEquals("adblock-disclosure-missing", result.reason)
        assertTrue(result.missingLabels.contains("MPL-2.0"))
    }

    @Test
    fun missingTargetAndStagnantViewportFailsForNoProgress() {
        val result = SettingsAdblockDisclosureContract.evaluateVisibleDisclosure(
            "Phát nền · GIAO DIỆN · TÌM KIẾM",
            targetVisible = false,
            viewportMoved = false
        )
        assertFalse(result.allowed)
        assertEquals("settings-viewport-did-not-move", result.reason)
    }

    @Test
    fun missingTargetAfterViewportMovementStillFails() {
        val result = SettingsAdblockDisclosureContract.evaluateVisibleDisclosure(
            "Phát nền · GIAO DIỆN · TÌM KIẾM",
            targetVisible = false,
            viewportMoved = true
        )
        assertFalse(result.allowed)
        assertEquals("adblock-disclosure-not-visible", result.reason)
    }
}
