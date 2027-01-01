package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class AcceptanceActivityLifecycleWriteContractTest {
    private fun mayPublish(
        candidateSequence: Long,
        existingSequence: Long = 0L,
        currentActivityInstanceId: Int? = 1001
    ) = AcceptanceActivityLifecycleWriteContract.mayPublish(
        candidateSequence = candidateSequence,
        existingSequence = existingSequence,
        candidateProcessInstanceId = "process-2",
        existingProcessInstanceId = "process-2",
        candidatePid = 2645,
        existingPid = 2645,
        candidateActivityInstanceId = 1001,
        currentActivityInstanceId = currentActivityInstanceId
    )

    @Test
    fun olderQueuedLifecycleWriteCannotReplaceNewerSequence() {
        assertFalse(mayPublish(candidateSequence = 50L, existingSequence = 51L))
    }

    @Test
    fun delayedOldActivityCannotReplaceCurrentActivityRecord() {
        assertFalse(mayPublish(candidateSequence = 900L, currentActivityInstanceId = 2002))
    }

    @Test
    fun currentActivityMayPublishMonotonicLifecycleRecord() {
        assertTrue(mayPublish(candidateSequence = 52L, existingSequence = 51L))
    }

    @Test
    fun finalDestroyRecordMayPublishAfterCurrentOwnerReferenceClears() {
        assertTrue(mayPublish(candidateSequence = 53L, currentActivityInstanceId = null))
    }
}
