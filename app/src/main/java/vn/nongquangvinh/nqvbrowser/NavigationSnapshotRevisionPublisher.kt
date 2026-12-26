package vn.nongquangvinh.nqvbrowser

/**
 * Bounded publication policy for immutable navigation-cache snapshots.
 * This class deliberately has no Android dependency so retry/fail-closed rules
 * can be exercised by JVM unit tests.
 */
internal object NavigationSnapshotRevisionPublisher {
    /** value retains the exact source-cache identity; publicationValue may be a normalized copy. */
    data class VersionedSnapshot<T>(
        val revision: Long,
        val value: T,
        val publicationValue: T = value
    )

    enum class ConfirmationState {
        STABLE,
        REVISION_CHANGED,
        OWNER_CHANGED,
        SNAPSHOT_INVALID
    }

    data class Confirmation(val state: ConfirmationState, val observedRevision: Long)

    data class Result<T>(
        val published: Boolean,
        val snapshot: VersionedSnapshot<T>?,
        val attempts: Int,
        val reason: String,
        val revisionBefore: Long?,
        val revisionAfter: Long?,
        val failure: Throwable? = null
    )

    fun <T> publishStable(
        maxAttempts: Int,
        readLatest: () -> VersionedSnapshot<T>?,
        isUsable: (VersionedSnapshot<T>) -> Boolean,
        write: (VersionedSnapshot<T>, attempt: Int) -> Unit,
        confirm: (VersionedSnapshot<T>, attempt: Int) -> Confirmation,
        discardStale: (revisionBefore: Long, revisionAfter: Long, reason: String) -> Unit
    ): Result<T> {
        require(maxAttempts in 1..4) { "maxAttempts must be between 1 and 4" }
        var lastBefore: Long? = null
        var lastAfter: Long? = null

        for (attempt in 1..maxAttempts) {
            val candidate = try {
                readLatest()
            } catch (failure: Throwable) {
                return Result(false, null, attempt, "cache-read-failed", lastBefore, lastAfter, failure)
            } ?: return Result(false, null, attempt, "candidate-not-usable", lastBefore, lastAfter)

            lastBefore = candidate.revision
            val usable = try {
                isUsable(candidate)
            } catch (failure: Throwable) {
                return Result(false, null, attempt, "cache-validation-failed", lastBefore, lastAfter, failure)
            }
            if (!usable) {
                return Result(false, null, attempt, "candidate-not-usable", lastBefore, lastAfter)
            }

            try {
                write(candidate, attempt)
            } catch (failure: Throwable) {
                return Result(false, null, attempt, "atomic-file-write-failed", lastBefore, lastAfter, failure)
            }

            val confirmation = try {
                confirm(candidate, attempt)
            } catch (failure: Throwable) {
                return Result(false, null, attempt, "publication-confirmation-failed", lastBefore, lastAfter, failure)
            }
            lastAfter = confirmation.observedRevision

            when (confirmation.state) {
                ConfirmationState.STABLE ->
                    return Result(true, candidate, attempt, "published", lastBefore, lastAfter)
                ConfirmationState.OWNER_CHANGED -> {
                    return try {
                        discardStale(candidate.revision, confirmation.observedRevision, "owner-changed")
                        Result(false, null, attempt, "owner-changed-during-publish", lastBefore, lastAfter)
                    } catch (failure: Throwable) {
                        Result(false, null, attempt, "stale-snapshot-discard-failed", lastBefore, lastAfter, failure)
                    }
                }
                ConfirmationState.SNAPSHOT_INVALID -> {
                    return try {
                        discardStale(candidate.revision, confirmation.observedRevision, "snapshot-invalid")
                        Result(false, null, attempt, "snapshot-invalid-at-publication", lastBefore, lastAfter)
                    } catch (failure: Throwable) {
                        Result(false, null, attempt, "stale-snapshot-discard-failed", lastBefore, lastAfter, failure)
                    }
                }
                ConfirmationState.REVISION_CHANGED -> {
                    try {
                        discardStale(candidate.revision, confirmation.observedRevision, "revision-changed")
                    } catch (failure: Throwable) {
                        return Result(false, null, attempt, "stale-snapshot-discard-failed", lastBefore, lastAfter, failure)
                    }
                }
            }
        }

        return Result(false, null, maxAttempts, "cache-revision-unstable", lastBefore, lastAfter)
    }
}
