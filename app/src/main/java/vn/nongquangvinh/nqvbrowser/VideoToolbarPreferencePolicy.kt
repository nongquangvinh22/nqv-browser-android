package vn.nongquangvinh.nqvbrowser

/**
 * Persisted master preference for the optional floating video toolbar.
 * Missing preference means OFF; an explicitly saved true/false value is preserved.
 */
internal object VideoToolbarPreferencePolicy {
    const val PREFERENCE_KEY = "video_toolbar_enabled"
    const val DEFAULT_ENABLED = false

    fun resolveEnabled(storedValue: Boolean?): Boolean =
        storedValue ?: DEFAULT_ENABLED
}
