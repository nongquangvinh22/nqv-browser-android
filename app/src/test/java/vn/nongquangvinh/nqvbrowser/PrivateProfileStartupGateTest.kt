package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

class PrivateProfileStartupGateTest {
    @Test
    fun awaitsTheCookieResetCallbackBeforeAllowingPrivateStartup() {
        val gate = PrivateProfileStartupGate()
        val callbackEntered = CountDownLatch(1)
        val releaseCallback = CountDownLatch(1)
        val callback = Thread {
            callbackEntered.countDown()
            releaseCallback.await()
            gate.markReady()
        }
        callback.start()

        assertTrue("Cookie reset callback did not start", callbackEntered.await(1, TimeUnit.SECONDS))
        assertFalse("Gate opened before the CookieManager callback completed", gate.isReady())
        releaseCallback.countDown()
        gate.awaitReady(2_000)
        callback.join(1_000)

        assertTrue(gate.isReady())
    }

    @Test
    fun propagatesCookieResetFailureInsteadOfTreatingItAsReady() {
        val gate = PrivateProfileStartupGate()
        val original = IllegalStateException("removeAllCookies callback failed")
        gate.markFailed(original)

        try {
            gate.awaitReady(1_000)
        } catch (failure: IllegalStateException) {
            assertEquals(
                "Private profile CookieManager reset failed; refusing to create WebView or navigate",
                failure.message
            )
            assertNotNull(failure.cause)
            assertTrue(failure.cause === original)
            assertFalse(gate.isReady())
            return
        }
        throw AssertionError("Cookie reset failure was swallowed by the private startup gate")
    }

    @Test
    fun timeoutFailsClosedWhenCookieCallbackNeverArrives() {
        val gate = PrivateProfileStartupGate()
        try {
            gate.awaitReady(20)
        } catch (failure: IllegalStateException) {
            assertTrue(failure.message.orEmpty().contains("timed out"))
            assertFalse(gate.isReady())
            return
        }
        throw AssertionError("Private startup continued without a CookieManager callback")
    }

    @Test
    fun firstTerminalCallbackWinsAndCannotBeOverwritten() {
        val gate = PrivateProfileStartupGate()
        val original = IllegalStateException("reset failed")
        gate.markFailed(original)
        gate.markReady()

        try {
            gate.awaitReady(1_000)
        } catch (failure: IllegalStateException) {
            assertTrue(failure.cause === original)
            return
        }
        throw AssertionError("A later success overwrote the first terminal reset failure")
    }
}
