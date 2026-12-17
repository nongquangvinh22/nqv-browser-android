package vn.nongquangvinh.nqvbrowser

import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean

/**
 * One-shot startup barrier for the isolated private WebView profile.
 * A PrivateActivity may construct a WebView only after the CookieManager callback
 * explicitly completes; failures and timeouts are terminal and fail closed.
 */
internal class PrivateProfileStartupGate {
    private val completion = CountDownLatch(1)
    private val terminal = AtomicBoolean(false)

    @Volatile
    private var failure: Throwable? = null

    fun markReady() {
        if (terminal.compareAndSet(false, true)) {
            completion.countDown()
        }
    }

    fun markFailed(cause: Throwable) {
        if (terminal.compareAndSet(false, true)) {
            failure = cause
            completion.countDown()
        }
    }

    fun awaitReady(timeoutMs: Long) {
        require(timeoutMs > 0L) { "Private profile startup timeout must be positive" }
        if (!completion.await(timeoutMs, TimeUnit.MILLISECONDS)) {
            throw IllegalStateException(
                "Private profile CookieManager reset callback timed out after " + timeoutMs + "ms"
            )
        }
        failure?.let { cause ->
            throw IllegalStateException(
                "Private profile CookieManager reset failed; refusing to create WebView or navigate",
                cause
            )
        }
    }

    fun isReady(): Boolean = terminal.get() && failure == null
}
