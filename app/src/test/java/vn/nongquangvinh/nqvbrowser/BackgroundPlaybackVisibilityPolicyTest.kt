package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class BackgroundPlaybackVisibilityPolicyTest {
    @Test
    fun retentionRequiresRealBackgroundPlaybackAndForegroundService() {
        assertTrue(
            BackgroundPlaybackVisibilityPolicy.shouldRetain(
                featureEnabled = true,
                privateMode = false,
                activityInBackground = true,
                serviceForeground = true,
                mediaPlaying = true,
                playbackPaused = false
            )
        )
    }

    @Test
    fun retentionIsDisabledWhenAnySafetyGateOrPagePauseIsTrue() {
        val baseline = arrayOf(true, false, true, true, true, false)
        fun policy(values: Array<Boolean>) = BackgroundPlaybackVisibilityPolicy.shouldRetain(
            featureEnabled = values[0],
            privateMode = values[1],
            activityInBackground = values[2],
            serviceForeground = values[3],
            mediaPlaying = values[4],
            playbackPaused = values[5]
        )
        assertFalse(policy(arrayOf(false, false, true, true, true, false)))
        assertFalse(policy(arrayOf(true, true, true, true, true, false)))
        assertFalse(policy(arrayOf(true, false, false, true, true, false)))
        assertFalse(policy(arrayOf(true, false, true, false, true, false)))
        assertFalse(policy(arrayOf(true, false, true, true, false, false)))
        assertFalse(policy(arrayOf(true, false, true, true, true, true)))
        assertTrue(policy(baseline))
    }
}
