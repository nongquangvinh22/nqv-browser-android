package vn.nongquangvinh.nqvbrowser

/** Single-drain, one-slot latest-wins queue for readiness marker writes. */
internal class AcceptanceSnapshotReadinessWriteQueue<T : Any> {
    private val lock = Any()
    private var pending: T? = null
    private var drainScheduled = false

    fun offer(value: T): Boolean = synchronized(lock) {
        pending = value
        if (drainScheduled) false else {
            drainScheduled = true
            true
        }
    }

    fun poll(): T? = synchronized(lock) {
        val next = pending
        pending = null
        if (next == null) drainScheduled = false
        next
    }

    fun onDrainSchedulingFailed() {
        synchronized(lock) { drainScheduled = false }
    }
}
