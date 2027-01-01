package vn.nongquangvinh.nqvbrowser

import java.util.concurrent.ScheduledExecutorService
import java.util.concurrent.ScheduledFuture
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Races a real Main-Looper callback against a watchdog that must not depend on
 * the BroadcastReceiver HandlerThread returning from onReceive().
 *
 * The caller owns a process-local scheduler. A timed-out callback is permanently
 * disqualified, so a late Main-Looper task cannot publish under an expired nonce.
 */
internal class AcceptanceSnapshotDispatchGate(
    scheduler: ScheduledExecutorService,
    timeoutMillis: Long,
    onStartDeadline: () -> Unit
) {
    private val startClaimedOrExpired = AtomicBoolean(false)
    private val watchdog: ScheduledFuture<*> = scheduler.schedule(
        {
            if (startClaimedOrExpired.compareAndSet(false, true)) {
                onStartDeadline()
            }
        },
        timeoutMillis.coerceAtLeast(1L),
        TimeUnit.MILLISECONDS
    )

    /** True only for the first Main-Looper callback that starts before the deadline. */
    fun claimStart(): Boolean {
        if (!startClaimedOrExpired.compareAndSet(false, true)) return false
        watchdog.cancel(false)
        return true
    }

    /** Cancel when Handler.postAtFrontOfQueue rejects the callback. */
    fun cancel() {
        watchdog.cancel(false)
    }
}

/**
 * Cold-start cache warmup is useful immediately after Activity.onResume only.
 * A Settings sheet does not create a new Activity resume generation; after it
 * closes, an old foreground Activity should dispatch immediately instead of
 * blocking its receiver thread for another 900ms.
 */
internal object NavigationSnapshotRecoveryPolicy {
    const val CACHE_WARMUP_RESUME_WINDOW_MS = 1_500L

    fun shouldWaitForResumeCache(resumedForMillis: Long): Boolean =
        resumedForMillis in 0L..CACHE_WARMUP_RESUME_WINDOW_MS
}
