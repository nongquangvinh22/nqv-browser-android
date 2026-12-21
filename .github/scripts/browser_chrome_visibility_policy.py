#!/usr/bin/env python3
"""Live browser-chrome state policy and regression fixtures for reverse-scroll/page-tap handoff."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

CHROME_REVERSE_SCROLL_RESTORE_TIMEOUT_SECONDS = 3.0
CHROME_HIDE_CONFIRM_TIMEOUT_SECONDS = 3.0
CHROME_POLL_INITIAL_SECONDS = 0.10
CHROME_POLL_MAX_SECONDS = 0.40
CHROME_STABLE_OBSERVATIONS = 2
_IDENTITY_FIELDS = ("activity", "activityInstanceId", "tabId", "privateMode")


def browser_chrome_snapshot_identity(snapshot: Mapping[str, Any]) -> dict[str, Any]:
    """Capture the Activity/tab owner that a chrome transition belongs to."""
    if not isinstance(snapshot, Mapping):
        raise TypeError("browser chrome identity requires a live snapshot mapping")
    identity = {field: snapshot.get(field) for field in _IDENTITY_FIELDS}
    if (
        not isinstance(identity["activity"], str) or not identity["activity"]
        or not isinstance(identity["activityInstanceId"], int) or identity["activityInstanceId"] <= 0
        or not isinstance(identity["tabId"], str) or not identity["tabId"]
        or type(identity["privateMode"]) is not bool
    ):
        raise ValueError("browser chrome snapshot is missing a complete Activity/tab identity: " + repr(identity))
    return identity


def classify_browser_chrome_snapshot(snapshot: Mapping[str, Any], expected_identity: Mapping[str, Any]) -> str:
    """Classify only a live, foreground, same-tab, modal-free website snapshot."""
    if not isinstance(snapshot, Mapping) or not isinstance(expected_identity, Mapping):
        return "invalid-snapshot"
    if any(snapshot.get(field) != expected_identity.get(field) for field in _IDENTITY_FIELDS):
        return "identity-changed"
    if snapshot.get("activityForeground") is not True:
        return "activity-not-foreground"
    if snapshot.get("pageKind") != "website":
        return "page-kind-changed"
    if snapshot.get("modalKinds"):
        return "modal-open"
    chrome_visible = snapshot.get("chromeVisible")
    address_visible = snapshot.get("addressVisible")
    if type(chrome_visible) is not bool or type(address_visible) is not bool:
        return "visibility-unavailable"
    if chrome_visible and address_visible:
        return "shown"
    if not chrome_visible and not address_visible:
        return "hidden"
    return "transitioning"


def classify_reverse_scroll_observation(state: str, deadline_expired: bool) -> str:
    """Never treat one pre-deadline hidden sample as proof that reverse-scroll failed."""
    if state == "shown":
        return "reverse-restored"
    if state == "hidden":
        return "page-tap-from-hidden" if deadline_expired else "wait-for-chrome-restore"
    if state == "transitioning":
        return "deadline-unstable" if deadline_expired else "wait-for-chrome-restore"
    return "invalid-live-snapshot"


def classify_chrome_hide_observations(observations: Sequence[str], deadline_expired: bool) -> str:
    """Require two consecutive live hidden snapshots before page-tap dispatch."""
    if not isinstance(observations, Sequence) or isinstance(observations, (str, bytes)):
        raise TypeError("chrome visibility observations must be a sequence")
    if any(item not in ("shown", "hidden", "transitioning") for item in observations):
        raise ValueError("chrome visibility observations contain an unknown state: " + repr(observations))
    if len(observations) >= CHROME_STABLE_OBSERVATIONS and all(
        state == "hidden" for state in observations[-CHROME_STABLE_OBSERVATIONS:]
    ):
        return "hidden-confirmed"
    return "deadline-unstable" if deadline_expired else "wait-for-hidden"


def run_fixtures() -> None:
    identity = {
        "activity": "MainActivity", "activityInstanceId": 187468813,
        "tabId": "tab-live-239", "privateMode": False,
    }
    hidden = {
        **identity, "activityForeground": True, "pageKind": "website",
        "modalKinds": [], "chromeVisible": False, "addressVisible": False,
    }
    shown = {
        **identity, "activityForeground": True, "pageKind": "website",
        "modalKinds": [], "chromeVisible": True, "addressVisible": True,
    }
    if browser_chrome_snapshot_identity(hidden) != identity:
        raise AssertionError("browser chrome identity fixture did not preserve Activity/tab ownership")
    if classify_browser_chrome_snapshot(hidden, identity) != "hidden":
        raise AssertionError("live hidden snapshot was not classified as hidden")
    if classify_browser_chrome_snapshot(shown, identity) != "shown":
        raise AssertionError("live shown snapshot was not classified as shown")
    if classify_browser_chrome_snapshot({**shown, "tabId": "other-tab"}, identity) != "identity-changed":
        raise AssertionError("chrome observation from a different tab was accepted")
    if classify_browser_chrome_snapshot({**shown, "activityForeground": False}, identity) != "activity-not-foreground":
        raise AssertionError("background Activity chrome state was accepted")
    if classify_browser_chrome_snapshot({**shown, "modalKinds": ["tabs"]}, identity) != "modal-open":
        raise AssertionError("chrome state behind an open native modal was accepted")

    # Reproduce #1215: revision 239 is hidden, revision 240 shortly later is shown.
    if classify_reverse_scroll_observation("hidden", False) != "wait-for-chrome-restore":
        raise AssertionError("single hidden snapshot incorrectly ended the reverse-scroll wait")
    if classify_reverse_scroll_observation("shown", False) != "reverse-restored":
        raise AssertionError("live shown snapshot did not prove reverse-scroll restoration")
    if classify_reverse_scroll_observation("hidden", True) != "page-tap-from-hidden":
        raise AssertionError("deadline-expired live hidden state was not eligible for page-tap")
    if classify_reverse_scroll_observation("transitioning", True) != "deadline-unstable":
        raise AssertionError("unsettled chrome animation was accepted as a hidden page-tap precondition")

    if classify_chrome_hide_observations(["shown", "hidden"], False) != "wait-for-hidden":
        raise AssertionError("one hidden sample after re-hide was treated as confirmed")
    if classify_chrome_hide_observations(["shown", "hidden", "hidden"], False) != "hidden-confirmed":
        raise AssertionError("two consecutive live hidden samples did not confirm page-tap precondition")
    if classify_chrome_hide_observations(["hidden"], True) != "deadline-unstable":
        raise AssertionError("one isolated hidden sample passed the re-hide deadline")

    # Negative mutation: old one-shot branch accepts the first hidden sample.
    mutation_result = "page-tap-from-hidden"
    expected_result = classify_reverse_scroll_observation("hidden", False)
    if mutation_result == expected_result:
        raise AssertionError(
            "single-snapshot reverse-scroll mutation was not rejected; expected wait-for-chrome-restore"
        )
    print(
        "[browser-chrome-state] PASS #1215 delayed reverse-scroll restore; Activity/tab owner; "
        "hidden re-establishment; single-snapshot mutation rejected",
        flush=True,
    )


if __name__ == "__main__":
    run_fixtures()
