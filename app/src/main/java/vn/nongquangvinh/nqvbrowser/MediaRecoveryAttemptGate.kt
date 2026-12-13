package vn.nongquangvinh.nqvbrowser

/**
 * Bounds automatic foreground-media-service recovery to two attempts per
 * continuous playback-owner session. A new owner or explicit session end
 * starts a fresh budget; a successful restart does not silently reset it.
 */
internal class MediaRecoveryAttemptGate(
    private val maxAttempts: Int = 2
) {
    data class Decision(
        val allowed: Boolean,
        val attemptNumber: Int,
        val attemptsUsed: Int,
        val maxAttempts: Int,
        val firstLimitRejection: Boolean
    )

    private var ownerSession: String? = null
    private var attemptsUsed = 0
    private var limitRejectionLogged = false

    init {
        require(maxAttempts > 0) { "maxAttempts must be positive" }
    }

    @Synchronized
    fun beginSession(ownerId: String) {
        require(ownerId.isNotBlank()) { "ownerId must not be blank" }
        if (ownerSession != ownerId) {
            ownerSession = ownerId
            attemptsUsed = 0
            limitRejectionLogged = false
        }
    }

    @Synchronized
    fun acquire(ownerId: String): Decision {
        beginSession(ownerId)
        if (attemptsUsed >= maxAttempts) {
            val first = !limitRejectionLogged
            limitRejectionLogged = true
            return Decision(
                allowed = false,
                attemptNumber = attemptsUsed,
                attemptsUsed = attemptsUsed,
                maxAttempts = maxAttempts,
                firstLimitRejection = first
            )
        }
        attemptsUsed += 1
        return Decision(
            allowed = true,
            attemptNumber = attemptsUsed,
            attemptsUsed = attemptsUsed,
            maxAttempts = maxAttempts,
            firstLimitRejection = false
        )
    }

    @Synchronized
    fun endSession(ownerId: String? = null) {
        if (ownerId == null || ownerSession == ownerId) {
            ownerSession = null
            attemptsUsed = 0
            limitRejectionLogged = false
        }
    }

    @Synchronized
    fun attemptsFor(ownerId: String): Int =
        if (ownerSession == ownerId) attemptsUsed else 0
}
