package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class AcceptanceSnapshotReadinessWriteQueueTest {
    @Test fun saturatedQueueKeepsOnlyLatestPendingMarkerBehindInFlightWrite() {
        val q = AcceptanceSnapshotReadinessWriteQueue<String>()
        assertTrue(q.offer("marker-1"))
        assertEquals("marker-1", q.poll()) // first write is in flight
        assertFalse(q.offer("marker-2"))
        assertFalse(q.offer("marker-3"))
        assertFalse(q.offer("marker-4"))
        assertEquals("marker-4", q.poll())
        assertNull(q.poll())
        assertTrue(q.offer("marker-5"))
    }

    @Test fun schedulingFailureRetainsLatestMarkerForRetry() {
        val q = AcceptanceSnapshotReadinessWriteQueue<String>()
        assertTrue(q.offer("older"))
        q.onDrainSchedulingFailed()
        assertTrue(q.offer("newer"))
        assertEquals("newer", q.poll())
        assertNull(q.poll())
    }
}
