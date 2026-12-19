package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class VideoToolbarPreferencePolicyTest {
    @Test
    fun freshInstallDefaultsToOff() {
        assertFalse(VideoToolbarPreferencePolicy.resolveEnabled(null))
        assertFalse(VideoToolbarPreferencePolicy.DEFAULT_ENABLED)
    }

    @Test
    fun explicitSavedChoiceIsPreservedAcrossUpgrade() {
        assertTrue(VideoToolbarPreferencePolicy.resolveEnabled(true))
        assertFalse(VideoToolbarPreferencePolicy.resolveEnabled(false))
    }
}
