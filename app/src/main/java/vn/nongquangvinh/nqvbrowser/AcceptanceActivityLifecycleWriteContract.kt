package vn.nongquangvinh.nqvbrowser

/**
 * Prevents delayed lifecycle-file work from replacing a newer process/Activity record.
 * A null current owner is allowed for the final onDestroy record; a different live owner
 * always wins, regardless of the queued write's sequence number.
 */
internal object AcceptanceActivityLifecycleWriteContract {
    fun mayPublish(
        candidateSequence: Long,
        existingSequence: Long,
        candidateProcessInstanceId: String,
        existingProcessInstanceId: String,
        candidatePid: Int,
        existingPid: Int,
        candidateActivityInstanceId: Int,
        currentActivityInstanceId: Int?
    ): Boolean {
        if (candidateSequence <= 0L || candidateProcessInstanceId.isBlank() ||
            candidatePid <= 0 || candidateActivityInstanceId <= 0
        ) return false
        if (currentActivityInstanceId != null &&
            currentActivityInstanceId != candidateActivityInstanceId
        ) return false
        val sameOwner = existingProcessInstanceId == candidateProcessInstanceId &&
            existingPid == candidatePid &&
            existingSequence > 0L
        if (sameOwner && existingSequence >= candidateSequence) return false
        return true
    }
}
