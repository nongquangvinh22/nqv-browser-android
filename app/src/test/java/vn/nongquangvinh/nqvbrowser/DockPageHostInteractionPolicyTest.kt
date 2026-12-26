package vn.nongquangvinh.nqvbrowser

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class DockPageHostInteractionPolicyTest {
    private val child = DockPageHostInteractionPolicy.ChildState(
        attachedToHost = true,
        visible = true,
        clickable = true,
        focusableInTouchMode = true
    )

    @Test
    fun focusableNonClickableHostFailsPassiveContractButDoesNotClaimToBlockTouch() {
        val focusHijackingHost = DockPageHostInteractionPolicy.HostState(
            parentIsActivityRoot = true,
            clickable = false,
            focusable = true,
            focusableInTouchMode = true,
            descendantFocusabilityAfterDescendants = true,
            hostItselfFocused = true
        )
        assertFalse(DockPageHostInteractionPolicy.isPassiveActivityRootChild(focusHijackingHost))
        // A focusable flag alone does not intercept MotionEvents when the parent is not clickable.
        assertTrue(DockPageHostInteractionPolicy.childCanReceiveTouch(focusHijackingHost, child))
        assertFalse(DockPageHostInteractionPolicy.childCanReceiveFocus(focusHijackingHost, child))
    }

    @Test
    fun passiveRootHostRoutesTouchAndFocusToItsDynamicChildren() {
        val passiveHost = DockPageHostInteractionPolicy.HostState(
            parentIsActivityRoot = true,
            clickable = DockPageHostInteractionPolicy.HOST_CLICKABLE,
            focusable = DockPageHostInteractionPolicy.HOST_FOCUSABLE,
            focusableInTouchMode = DockPageHostInteractionPolicy.HOST_FOCUSABLE_IN_TOUCH_MODE,
            descendantFocusabilityAfterDescendants = true,
            hostItselfFocused = false
        )
        assertTrue(DockPageHostInteractionPolicy.isPassiveActivityRootChild(passiveHost))
        assertTrue(DockPageHostInteractionPolicy.childCanReceiveTouch(passiveHost, child))
        assertTrue(DockPageHostInteractionPolicy.childCanReceiveFocus(passiveHost, child))
    }

    @Test
    fun detachedOrHiddenChildCannotReceiveTouchOrFocus() {
        val passiveHost = DockPageHostInteractionPolicy.HostState(
            parentIsActivityRoot = true,
            clickable = false,
            focusable = false,
            focusableInTouchMode = false,
            descendantFocusabilityAfterDescendants = true,
            hostItselfFocused = false
        )
        val detached = child.copy(attachedToHost = false)
        val hidden = child.copy(visible = false)
        assertFalse(DockPageHostInteractionPolicy.childCanReceiveTouch(passiveHost, detached))
        assertFalse(DockPageHostInteractionPolicy.childCanReceiveTouch(passiveHost, hidden))
        assertFalse(DockPageHostInteractionPolicy.childCanReceiveFocus(passiveHost, detached))
        assertFalse(DockPageHostInteractionPolicy.childCanReceiveFocus(passiveHost, hidden))
    }

    @Test
    fun clickableHostOrHostFirstFocusCannotMasqueradeAsPassiveDescendantRouting() {
        val clickableHost = DockPageHostInteractionPolicy.HostState(
            parentIsActivityRoot = true,
            clickable = true,
            focusable = false,
            focusableInTouchMode = false,
            descendantFocusabilityAfterDescendants = true,
            hostItselfFocused = false
        )
        val focusFirstHost = clickableHost.copy(
            clickable = false,
            focusable = true,
            focusableInTouchMode = true,
            hostItselfFocused = true
        )
        assertFalse(DockPageHostInteractionPolicy.isPassiveActivityRootChild(clickableHost))
        assertFalse(DockPageHostInteractionPolicy.childCanReceiveTouch(clickableHost, child))
        assertFalse(DockPageHostInteractionPolicy.isPassiveActivityRootChild(focusFirstHost))
        assertFalse(DockPageHostInteractionPolicy.childCanReceiveFocus(focusFirstHost, child))
    }
    @Test
    fun restoredDockPagePrefersItsSavedLiveDescendantOverFallbackTargets() {
        val passiveHost = DockPageHostInteractionPolicy.HostState(
            parentIsActivityRoot = true,
            clickable = false,
            focusable = false,
            focusableInTouchMode = false,
            descendantFocusabilityAfterDescendants = true,
            hostItselfFocused = false
        )
        val savedChild = DockPageHostInteractionPolicy.FocusRestoreCandidate(
            identity = 702L,
            isHost = false,
            descendantOfHost = true,
            attachedToHost = true,
            visible = true,
            enabled = true,
            focusable = true,
            focusableInTouchMode = true
        )
        val fallbackChild = savedChild.copy(identity = 703L)
        assertEquals(
            702L,
            DockPageHostInteractionPolicy.resolveFocusRestoreCandidate(
                passiveHost,
                listOf(savedChild, fallbackChild)
            )
        )
    }

    @Test
    fun dockPageFocusRestoreSkipsStaleHostHiddenDisabledAndDetachedTargets() {
        val passiveHost = DockPageHostInteractionPolicy.HostState(
            parentIsActivityRoot = true,
            clickable = false,
            focusable = false,
            focusableInTouchMode = false,
            descendantFocusabilityAfterDescendants = true,
            hostItselfFocused = false
        )
        val valid = DockPageHostInteractionPolicy.FocusRestoreCandidate(
            identity = 707L,
            isHost = false,
            descendantOfHost = true,
            attachedToHost = true,
            visible = true,
            enabled = true,
            focusable = true,
            focusableInTouchMode = true
        )
        val hostCandidate = valid.copy(identity = 701L, isHost = true, descendantOfHost = false)
        val detached = valid.copy(identity = 702L, attachedToHost = false)
        val hidden = valid.copy(identity = 703L, visible = false)
        val disabled = valid.copy(identity = 704L, enabled = false)
        val notFocusable = valid.copy(identity = 705L, focusable = false)
        val notFocusableInTouchMode = valid.copy(identity = 706L, focusableInTouchMode = false)
        val staleIdentity = valid.copy(identity = 0L)
        val outsideHost = valid.copy(identity = 708L, descendantOfHost = false)
        assertEquals(
            707L,
            DockPageHostInteractionPolicy.resolveFocusRestoreCandidate(
                passiveHost,
                listOf(
                    hostCandidate,
                    staleIdentity,
                    outsideHost,
                    detached,
                    hidden,
                    disabled,
                    notFocusable,
                    notFocusableInTouchMode,
                    valid
                )
            )
        )
    }

    @Test
    fun dockPageFocusRestoreFailsClosedWhenHostIsNotPassiveOrChildIdentityIsMissing() {
        val host = DockPageHostInteractionPolicy.HostState(
            parentIsActivityRoot = true,
            clickable = false,
            focusable = false,
            focusableInTouchMode = false,
            descendantFocusabilityAfterDescendants = true,
            hostItselfFocused = false
        )
        val valid = DockPageHostInteractionPolicy.FocusRestoreCandidate(
            identity = 702L,
            isHost = false,
            descendantOfHost = true,
            attachedToHost = true,
            visible = true,
            enabled = true,
            focusable = true,
            focusableInTouchMode = true
        )
        assertEquals(
            null,
            DockPageHostInteractionPolicy.resolveFocusRestoreCandidate(
                host.copy(hostItselfFocused = true),
                listOf(valid)
            )
        )
        assertEquals(
            null,
            DockPageHostInteractionPolicy.resolveFocusRestoreCandidate(
                host,
                listOf(valid.copy(identity = 0L))
            )
        )
    }

}
