package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class NavigationSnapshotTerminalPublicationContractTest {
    private val requestId = "terminal-proof-private-a1"
    private val packageName = "vn.nongquangvinh.nqvbrowser"
    private val processInstanceId = "private-process-instance-10"
    private val receiverThread = "NQV-Acceptance-private"
    private val snapshotName = "nqv-navigation-$requestId.json"
    private fun snapshot(revision: Long = 9L, request: String = requestId, activityInstance: Int = 74221,
        processInstance: String = processInstanceId, privateMode: Boolean = true, tab: String = "private-tab-10",
        lifecycle: Long = 5L, sequence: Long = 31L, uiRevision: Long = 10L, age: Long = 320L) =
        NavigationSnapshotTerminalPublicationContract.Snapshot(
            request, "immutable-main-thread-cache", true, true, "PrivateActivity", activityInstance, 2214,
            "$packageName:private", processInstance, lifecycle, sequence, uiRevision, true, true,
            false, false, false, privateMode, tab, "website", 7L, revision, 5000L, age,
            "https://private.example.test/", "Private page"
        )
    private fun progress(state: String = "published", request: String = requestId, activityInstance: Int = 74221,
        processInstance: String = processInstanceId, tab: String = "private-tab-10", lifecycle: Long = 5L,
        sequence: Long = 31L, uiRevision: Long = 10L, writer: String = receiverThread,
        started: String = receiverThread, queued: String = receiverThread, callbackStart: Long? = null,
        callbackEvent: String = "none", revisionBefore: Long = 9L, revisionAfter: Long = 10L, bytes: Int = 512) =
        NavigationSnapshotTerminalPublicationContract.Progress(
            request, "navigation", state, "PrivateActivity", activityInstance, 2214,
            "$packageName:private", processInstance, lifecycle, sequence, uiRevision, true, true,
            false, false, false, tab, "website", writer, started, queued, 100L, 120L, 150L,
            callbackStart, null, callbackEvent, "receiver-entry", 20L,
            "source=immutable-main-thread-cache; path=cache/$snapshotName; bytes=$bytes; " +
                "revisionBefore=$revisionBefore; revisionAfter=$revisionAfter; " +
                "activityLifecycleGeneration=$lifecycle; ownerStateSequence=$sequence; " +
                "activeTabNavigationGeneration=7; owner=PrivateActivity; instance=$activityInstance; pid=2214"
        )
    private fun verify(snapshot: NavigationSnapshotTerminalPublicationContract.Snapshot? = snapshot(),
        progress: NavigationSnapshotTerminalPublicationContract.Progress? = progress(),
        bytes: ByteArray? = ByteArray(512) { (it % 127).toByte() }, request: String = requestId,
        outcome: String = "published|activity=PrivateActivity", process: String = "$packageName:private",
        processInstance: String = processInstanceId, thread: String = receiverThread) =
        NavigationSnapshotTerminalPublicationContract.verify(
            NavigationSnapshotTerminalPublicationContract.Request(request, outcome, process, 2214, processInstance, thread),
            snapshot, progress, bytes, snapshotName
        )

    @Test fun privateRevisionNineToTenPublishesWithoutMainLooperCallback() {
        val proof = verify()
        assertTrue(proof.reason, proof.valid)
        assertEquals(512, proof.snapshotBytes)
        assertEquals(9L, proof.snapshotRevision)
        assertEquals(9L, proof.revisionBefore)
        assertEquals(10L, proof.revisionAfter)
        assertEquals(10L, proof.receiptFields()["latestCacheRevision"])
        assertTrue(proof.snapshotSha256.matches(Regex("[0-9a-f]{64}")))
        assertFalse(proof.receiptFields()["callbackStarted"] as Boolean)
    }

    @Test fun publishedWithoutReceiptOrBytesIsNotTerminal() {
        assertEquals("snapshot-bytes-missing", verify(bytes = null).reason)
        assertEquals("snapshot-json-missing", verify(snapshot = null).reason)
        assertEquals("progress-atomicfile-missing", verify(progress = null).reason)
    }

    @Test fun wrongNonceKindOwnerAndRevisionRemainFailClosed() {
        assertEquals("snapshot-request-id-mismatch", verify(snapshot = snapshot(request = "other-request")).reason)
        assertEquals("progress-request-id-mismatch", verify(progress = progress(request = "other-request")).reason)
        assertEquals("progress-not-terminal-published", verify(progress = progress(state = "started")).reason)
        assertEquals("progress-activity-owner-mismatch", verify(progress = progress(activityInstance = 74222)).reason)
        assertEquals("snapshot-candidate-revision-mismatch", verify(snapshot = snapshot(revision = 10L)).reason)
        assertEquals("progress-process-owner-mismatch", verify(progress = progress(processInstance = "old-process")).reason)
    }

    @Test fun stalePrivateOwnerAndReaderThreadMismatchesFailClosed() {
        assertEquals("snapshot-private-owner-mismatch", verify(snapshot = snapshot(privateMode = false)).reason)
        assertEquals("progress-receiver-thread-mismatch", verify(progress = progress(writer = "NQV-Acceptance-main")).reason)
        assertEquals("progress-tab-page-mismatch", verify(progress = progress(tab = "old-private-tab")).reason)
        assertEquals("progress-owner-revision-mismatch", verify(progress = progress(sequence = 30L)).reason)
        assertEquals("snapshot-cache-revision-or-age-invalid", verify(snapshot = snapshot(age = 16000L)).reason)
    }

    @Test fun bytesAndCallbackClaimMustMatchImmutableWriter() {
        assertEquals("progress-snapshot-bytes-mismatch", verify(progress = progress(bytes = 511)).reason)
        assertEquals("immutable-cache-callback-must-not-be-claimed",
            verify(progress = progress(callbackStart = 121L, callbackEvent = "started")).reason)
        assertEquals("progress-receiver-thread-mismatch", verify(progress = progress(queued = "NQV-Acceptance-main")).reason)
    }
}
