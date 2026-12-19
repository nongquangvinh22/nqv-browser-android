package vn.nongquangvinh.nqvbrowser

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
}
