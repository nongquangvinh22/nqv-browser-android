package vn.nongquangvinh.nqvbrowser

/**
 * Atomic click wrappers intercept their own child tree. Inside a scrolling ancestor,
 * preserve the original clickable View so vertical drags stay in the native scroll chain.
 */
internal object NqvLiquidTouchStylingPolicy {
    fun shouldWrapAtomicClickTarget(insideScrollableAncestor: Boolean): Boolean =
        !insideScrollableAncestor
}
