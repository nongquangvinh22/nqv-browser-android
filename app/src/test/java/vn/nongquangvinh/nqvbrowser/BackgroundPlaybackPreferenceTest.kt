package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class BackgroundPlaybackPreferenceTest {
    @Test
    fun freshInstallDefaultsToEnabled() {
        assertTrue(BackgroundPlaybackPreference.initialEnabled(hasSavedChoice = false, savedChoice = false))
    }

    @Test
    fun explicitUserOffIsPreserved() {
        assertFalse(BackgroundPlaybackPreference.initialEnabled(hasSavedChoice = true, savedChoice = false))
    }

    @Test
    fun explicitUserOnIsPreserved() {
        assertTrue(BackgroundPlaybackPreference.initialEnabled(hasSavedChoice = true, savedChoice = true))
    }
}
