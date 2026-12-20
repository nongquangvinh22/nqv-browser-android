package vn.nongquangvinh.nqvbrowser

/**
 * Interaction contract for DockPageHost, a full-screen Activity-root container
 * whose real ScrollView/control descendants must retain touch and focus ownership.
 *
 * A focusable host can steal focus without being clickable or consuming touch.
 * Touch dispatch is therefore validated separately from descendant focus routing.
 */
internal object DockPageHostInteractionPolicy {
    const val HOST_CLICKABLE = false
    const val HOST_FOCUSABLE = false
    const val HOST_FOCUSABLE_IN_TOUCH_MODE = false

    data class HostState(
        val parentIsActivityRoot: Boolean,
        val clickable: Boolean,
        val focusable: Boolean,
        val focusableInTouchMode: Boolean,
        val descendantFocusabilityAfterDescendants: Boolean,
        val hostItselfFocused: Boolean
    )

    data class ChildState(
        val attachedToHost: Boolean,
        val visible: Boolean,
        val clickable: Boolean,
        val focusableInTouchMode: Boolean
    )

    data class FocusRestoreCandidate(
        val identity: Long,
        val isHost: Boolean,
        val descendantOfHost: Boolean,
        val attachedToHost: Boolean,
        val visible: Boolean,
        val enabled: Boolean,
        val focusable: Boolean,
        val focusableInTouchMode: Boolean
    )

    /**
     * Choose the first live focus target in priority order, but only below a passive
     * Activity-root host. A stale/detached saved View and the host itself are never valid.
     */
    fun resolveFocusRestoreCandidate(
        host: HostState,
        candidates: List<FocusRestoreCandidate>
    ): Long? {
        if (!isPassiveActivityRootChild(host) || !host.descendantFocusabilityAfterDescendants) {
            return null
        }
        return candidates.firstOrNull { candidate ->
            candidate.identity > 0L &&
                !candidate.isHost &&
                candidate.descendantOfHost &&
                candidate.attachedToHost &&
                candidate.visible &&
                candidate.enabled &&
                candidate.focusable &&
                candidate.focusableInTouchMode
        }?.identity
    }

    fun isPassiveActivityRootChild(host: HostState): Boolean =
        host.parentIsActivityRoot &&
            !host.clickable &&
            !host.focusable &&
            !host.focusableInTouchMode &&
            !host.hostItselfFocused

    /** Focusability alone does not consume touch; a clickable parent would. */
    fun childCanReceiveTouch(host: HostState, child: ChildState): Boolean =
        host.parentIsActivityRoot &&
            !host.clickable &&
            child.attachedToHost &&
            child.visible &&
            child.clickable

    fun childCanReceiveFocus(host: HostState, child: ChildState): Boolean =
        isPassiveActivityRootChild(host) &&
            host.descendantFocusabilityAfterDescendants &&
            child.attachedToHost &&
            child.visible &&
            child.focusableInTouchMode
}
