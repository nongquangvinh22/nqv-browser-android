package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicReference

class AcceptanceSnapshotDispatchGateTest {
    @Test
    fun watchdogRunsWhileReceiverCallbackIsStillBlocked() {
        val scheduler = Executors.newSingleThreadScheduledExecutor()
        val receiverReleased = CountDownLatch(1)
        val watchdogFired = CountDownLatch(1)
        val detail = AtomicReference("")
        try {
            val gate = AcceptanceSnapshotDispatchGate(
                scheduler = scheduler,
                timeoutMillis = 60L,
                onStartDeadline = {
                    detail.set(
                        "main-looper-start-deadline-exceeded|" +
                            "mainThreadStack=fixture.MainActivity.enterUrl|" +
                            "cacheAgeMs=18001|revision=44"
                    )
                    watchdogFired.countDown()
                }
            )
            val receiver = Thread {
                // Models a synchronous BroadcastReceiver still inside onReceive while
                // a cache/receipt operation is slow. Its Looper cannot run delayed tasks.
                receiverReleased.await(2, TimeUnit.SECONDS)
            }.apply { start() }

            assertTrue(
                "independent watchdog did not run while the receiver callback was blocked",
                watchdogFired.await(1, TimeUnit.SECONDS)
            )
            assertTrue(detail.get().contains("main-looper-start-deadline-exceeded"))
            assertTrue(detail.get().contains("mainThreadStack=fixture.MainActivity.enterUrl"))
            assertTrue(detail.get().contains("cacheAgeMs=18001"))
            assertTrue(detail.get().contains("revision=44"))
            assertFalse("late Main-Looper task must not claim an expired nonce", gate.claimStart())

            receiverReleased.countDown()
            receiver.join(1_000)
        } finally {
            receiverReleased.countDown()
            scheduler.shutdownNow()
        }
    }

    @Test
    fun mainLooperStartWinsAndCancelsWatchdog() {
        val scheduler = Executors.newSingleThreadScheduledExecutor()
        val watchdogFired = CountDownLatch(1)
        try {
            // Start the scheduler worker before measuring the dispatch race.
            scheduler.submit { }.get(1, TimeUnit.SECONDS)
            val gate = AcceptanceSnapshotDispatchGate(
                scheduler = scheduler,
                timeoutMillis = 300L,
                onStartDeadline = { watchdogFired.countDown() }
            )
            assertTrue(gate.claimStart())
            assertFalse("a nonce can start only once", gate.claimStart())
            assertFalse(
                "watchdog must be cancelled after Main-Looper start",
                watchdogFired.await(400, TimeUnit.MILLISECONDS)
            )
        } finally {
            scheduler.shutdownNow()
        }
    }

    @Test
    fun settingsDismissalOnLongResumedActivitySkipsColdStartWarmup() {
        // The Activity remains resumed while a Settings dialog is opened and closed.
        // A stale cache therefore goes directly to the front-of-queue live snapshot;
        // it must not consume another 900ms in the receiver's synchronous onReceive.
        assertTrue(NavigationSnapshotRecoveryPolicy.shouldWaitForResumeCache(0L))
        assertTrue(NavigationSnapshotRecoveryPolicy.shouldWaitForResumeCache(900L))
        assertFalse(NavigationSnapshotRecoveryPolicy.shouldWaitForResumeCache(1_501L))
        assertFalse(NavigationSnapshotRecoveryPolicy.shouldWaitForResumeCache(120_000L))
    }

    @Test
    fun settingsCloseSnapshotPublishesTheSameNonceAndOwnerWhenMainLooperIsAvailable() {
        val scheduler = Executors.newSingleThreadScheduledExecutor()
        val mainLooper = Executors.newSingleThreadExecutor()
        val terminal = CountDownLatch(1)
        val states = mutableListOf<String>()
        val nonce = "settings-close-enter-url-203"
        val identity = "MainActivity#164361440/pid2149/process-instance-203"
        try {
            val gate = AcceptanceSnapshotDispatchGate(
                scheduler = scheduler,
                timeoutMillis = 500L,
                onStartDeadline = {
                    synchronized(states) {
                        states += "write-failed:mainThreadStack=fixture.SettingsDismiss"
                    }
                    terminal.countDown()
                }
            )
            synchronized(states) { states += "queued:$nonce:$identity" }
            mainLooper.submit {
                if (gate.claimStart()) {
                    synchronized(states) { states += "started:$nonce:$identity" }
                    // Immutable snapshot publication is bound to this exact request
                    // and the same resumed Activity/process generation.
                    synchronized(states) {
                        states += "published:$nonce:$identity:https://example.test/after-settings:After Settings"
                    }
                    terminal.countDown()
                }
            }
            assertTrue("snapshot did not reach a terminal state", terminal.await(1, TimeUnit.SECONDS))
            assertEquals(
                listOf(
                    "queued:$nonce:$identity",
                    "started:$nonce:$identity",
                    "published:$nonce:$identity:https://example.test/after-settings:After Settings"
                ),
                synchronized(states) { states.toList() }
            )
        } finally {
            mainLooper.shutdownNow()
            scheduler.shutdownNow()
        }
    }

    @Test
    fun settingsCloseWithStaleCacheAndBlockedMainLooperFailsWithStackInsteadOfHanging() {
        val scheduler = Executors.newSingleThreadScheduledExecutor()
        val mainLooper = Executors.newSingleThreadExecutor()
        val mainLooperBlock = CountDownLatch(1)
        val terminal = CountDownLatch(1)
        val states = mutableListOf<String>()
        val nonce = "settings-close-stale-cache-busy-main-203"
        val identity = "MainActivity#164361440/pid2149/process-instance-203"
        try {
            // Occupy the simulated Main Looper before posting the exact navigation nonce.
            mainLooper.submit { mainLooperBlock.await(2, TimeUnit.SECONDS) }
            val gate = AcceptanceSnapshotDispatchGate(
                scheduler = scheduler,
                timeoutMillis = 70L,
                onStartDeadline = {
                    synchronized(states) {
                        states += "write-failed:$nonce:$identity:cacheAgeMs=18001:revision=44:" +
                            "mainThreadStack=fixture.SettingsDismiss.enterUrl"
                    }
                    terminal.countDown()
                }
            )
            synchronized(states) { states += "queued:$nonce:$identity:cache=stale" }
            mainLooper.submit {
                if (gate.claimStart()) {
                    synchronized(states) { states += "started:$nonce:$identity" }
                    synchronized(states) {
                        states += "published:$nonce:$identity:https://example.test/after-settings:After Settings"
                    }
                    terminal.countDown()
                }
            }

            assertTrue("busy Main Looper must produce terminal failure evidence", terminal.await(1, TimeUnit.SECONDS))
            val terminalState = synchronized(states) { states.last() }
            assertTrue(terminalState.startsWith("write-failed:$nonce:$identity"))
            assertTrue(terminalState.contains("cacheAgeMs=18001"))
            assertTrue(terminalState.contains("revision=44"))
            assertTrue(terminalState.contains("mainThreadStack=fixture.SettingsDismiss.enterUrl"))
            assertFalse("expired nonce must not publish after the Main Looper unblocks", gate.claimStart())

            mainLooperBlock.countDown()
        } finally {
            mainLooperBlock.countDown()
            mainLooper.shutdownNow()
            scheduler.shutdownNow()
        }
    }
}
