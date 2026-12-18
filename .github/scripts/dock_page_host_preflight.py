#!/usr/bin/env python3
"""Static preflight for passive DockPageHost and live descendant touch/focus routing."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAIN = ROOT / "app/src/main/java/vn/nongquangvinh/nqvbrowser/MainActivity.kt"
POLICY = ROOT / "app/src/main/java/vn/nongquangvinh/nqvbrowser/DockPageHostInteractionPolicy.kt"
TEST = ROOT / "app/src/test/java/vn/nongquangvinh/nqvbrowser/DockPageHostInteractionPolicyTest.kt"

HOST_BINDINGS = (
    "isClickable = DockPageHostInteractionPolicy.HOST_CLICKABLE",
    "isFocusable = DockPageHostInteractionPolicy.HOST_FOCUSABLE",
    "isFocusableInTouchMode = DockPageHostInteractionPolicy.HOST_FOCUSABLE_IN_TOUCH_MODE",
    "descendantFocusability = ViewGroup.FOCUS_AFTER_DESCENDANTS",
)


def fail(message: str) -> None:
    raise SystemExit("DOCK PAGE HOST PREFLIGHT FAILED: " + message)


def is_passive(host: dict[str, bool]) -> bool:
    return (
        host["parent_is_root"]
        and not host["clickable"]
        and not host["focusable"]
        and not host["focusable_in_touch_mode"]
        and not host["host_itself_focused"]
    )


def child_can_receive_touch(host: dict[str, bool], child: dict[str, bool]) -> bool:
    return host["parent_is_root"] and not host["clickable"] and child["attached"] and child["visible"] and child["clickable"]


def child_can_receive_focus(host: dict[str, bool], child: dict[str, bool]) -> bool:
    return (
        is_passive(host)
        and host["descendants_after"]
        and child["attached"]
        and child["visible"]
        and child["focusable_in_touch_mode"]
    )


def main() -> None:
    for path in (MAIN, POLICY, TEST):
        if not path.is_file():
            fail("required contract source is missing: " + str(path))
    source = MAIN.read_text(encoding="utf-8")
    policy = POLICY.read_text(encoding="utf-8")
    tests = TEST.read_text(encoding="utf-8")

    required_policy = (
        "const val HOST_CLICKABLE = false",
        "const val HOST_FOCUSABLE = false",
        "const val HOST_FOCUSABLE_IN_TOUCH_MODE = false",
        "fun isPassiveActivityRootChild(",
        "fun childCanReceiveTouch(",
        "fun childCanReceiveFocus(",
    )
    missing_policy = [item for item in required_policy if item not in policy]
    if missing_policy:
        fail("interaction policy is incomplete: " + repr(missing_policy))

    init_start = source.find("dockPageHost = FrameLayout(this).apply {")
    init_end = source.find("\n        root.addView(dockPageHost", init_start)
    show_start = source.find("    private fun showDockPage(")
    show_end = source.find("\n    private fun closeDockPage()", show_start)
    if min(init_start, init_end, show_start, show_end) < 0:
        fail("could not isolate DockPageHost creation and showDockPage() production paths")
    init_block = source[init_start:init_end]
    show_method = source[show_start:show_end]

    for label, block in (("initialization", init_block), ("showDockPage", show_method)):
        missing = [item for item in HOST_BINDINGS if item not in block]
        if missing:
            fail(label + " does not reassert the passive root-host contract: " + repr(missing))

    required_show = (
        "surface.descendantFocusability = ViewGroup.FOCUS_AFTER_DESCENDANTS",
        "content.isFocusable = true",
        "content.isFocusableInTouchMode = true",
        "(content as? ViewGroup)?.descendantFocusability = ViewGroup.FOCUS_AFTER_DESCENDANTS",
        "content.requestFocus(View.FOCUS_DOWN)",
        "NqvLiquidTouchStyler.install(surface, nativeSurfaceLimit = 8)",
        "toolbarRoot.bringToFront()",
    )
    missing_show = [item for item in required_show if item not in show_method]
    if missing_show:
        fail("dynamic page descendants/fixed dock routing is incomplete: " + repr(missing_show))

    required_snapshot = (
        '"dockPageHostHasFocus"',
        '"dockPageHostOwnsFocus"',
        '"dockPageHostFocusedDescendantClass"',
        '"dockPageHostDescendantFocusabilityAfterDescendants"',
    )
    missing_snapshot = [item for item in required_snapshot if item not in source]
    if missing_snapshot:
        fail("live snapshot cannot distinguish host focus from descendant focus: " + repr(missing_snapshot))

    forbidden = (
        "dockPageHost.isClickable = true",
        "dockPageHost.isFocusable = true",
        "dockPageHost.isFocusableInTouchMode = true",
        "dockPageHost.requestFocus(",
    )
    present = [item for item in forbidden if item in source]
    if present:
        fail("DockPageHost still takes click/focus ownership: " + repr(present))

    required_tests = (
        "focusableNonClickableHostFailsPassiveContractButDoesNotClaimToBlockTouch",
        "passiveRootHostRoutesTouchAndFocusToItsDynamicChildren",
        "clickableHostOrHostFirstFocusCannotMasqueradeAsPassiveDescendantRouting",
        "assertFalse(DockPageHostInteractionPolicy.isPassiveActivityRootChild(focusHijackingHost))",
        "assertTrue(DockPageHostInteractionPolicy.childCanReceiveTouch(focusHijackingHost, child))",
        "assertFalse(DockPageHostInteractionPolicy.childCanReceiveFocus(focusHijackingHost, child))",
        "assertTrue(DockPageHostInteractionPolicy.childCanReceiveTouch(passiveHost, child))",
        "assertTrue(DockPageHostInteractionPolicy.childCanReceiveFocus(passiveHost, child))",
    )
    missing_tests = [item for item in required_tests if item not in tests]
    if missing_tests:
        fail("positive/negative Kotlin fixtures are missing: " + repr(missing_tests))

    focusable_host = {
        "parent_is_root": True, "clickable": False, "focusable": True,
        "focusable_in_touch_mode": True, "descendants_after": True,
        "host_itself_focused": True,
    }
    passive_host = {
        "parent_is_root": True, "clickable": False, "focusable": False,
        "focusable_in_touch_mode": False, "descendants_after": True,
        "host_itself_focused": False,
    }
    control = {
        "attached": True, "visible": True, "clickable": True,
        "focusable_in_touch_mode": True,
    }
    if is_passive(focusable_host):
        fail("negative fixture accepted a focusable/full-screen host")
    if not child_can_receive_touch(focusable_host, control):
        fail("focusability was incorrectly conflated with touch interception")
    if child_can_receive_focus(focusable_host, control):
        fail("negative fixture allowed the host to retain focus over its child")
    if not is_passive(passive_host):
        fail("passive Activity-root host fixture was rejected")
    if not child_can_receive_touch(passive_host, control):
        fail("passive host fixture did not route child touch")
    if not child_can_receive_focus(passive_host, control):
        fail("passive host fixture did not route child focus")

    print(
        "[preflight][dock-page-host] PASS focusable-host=FAIL; passive-host=PASS; "
        "child-touch=PASS; descendant-focus=PASS; fixed-dock-front=PASS",
        flush=True,
    )


if __name__ == "__main__":
    main()
