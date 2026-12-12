package vn.nongquangvinh.nqvbrowser

/**
 * A missing preference means the user has never chosen a value. New installs
 * and implicit 2.0.1 defaults migrate to ON; a stored OFF remains an explicit choice.
 */
internal object BackgroundPlaybackPreference {
    fun initialEnabled(hasSavedChoice: Boolean, savedChoice: Boolean): Boolean =
        if (hasSavedChoice) savedChoice else true
}
