package vn.nongquangvinh.nqvbrowser

/**
 * Guards asynchronous WebView media scans against lifecycle/navigation replacement.
 * MainActivity owns this gate on the main thread.
 */
internal class MediaMonitorGenerationGate {
    private var generation: Long = 0L

    fun begin(): Long {
        generation += 1L
        return generation
    }

    fun invalidate(): Long {
        generation += 1L
        return generation
    }

    fun isCurrent(token: Long): Boolean = token == generation
}
