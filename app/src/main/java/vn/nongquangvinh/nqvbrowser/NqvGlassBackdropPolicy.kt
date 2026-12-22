package vn.nongquangvinh.nqvbrowser

/**
 * Keeps WebView glass CSS in step with the Activity's native backdrop capability.
 * Unsupported/software renderers keep translucent material, borders and mesh
 * highlights without forcing expensive CSS backdrop-filter passes.
 */
internal object NqvGlassBackdropPolicy {
    const val NATIVE_BACKDROP_FILTER = "blur(40px) saturate(1.8)"
    const val FALLBACK_BACKDROP_FILTER = "none"

    fun cssFilter(nativeBackdropSupported: Boolean): String =
        if (nativeBackdropSupported) NATIVE_BACKDROP_FILTER else FALLBACK_BACKDROP_FILTER
}
