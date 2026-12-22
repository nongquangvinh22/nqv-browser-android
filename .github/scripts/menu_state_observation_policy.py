#!/usr/bin/env python3
"""Tri-state acceptance policy for observing the NQV browser menu.

A missing menu marker is not proof that the menu is closed. A title-only
Dialog snapshot remains transitional, and closure needs stable independent
positive evidence.
"""
from __future__ import annotations

from collections.abc import Callable

MENU_CLOSED_STABLE_SAMPLES = 2
MENU_UNKNOWN_STAGNANT_SAMPLES = 3


def classify_menu_state_observation(
    menu_open: bool,
    menu_button_visible: bool,
    app_owned_verified: bool = False,
    title_only: bool = False,
) -> str:
    """Return open/closed only when the snapshot proves that state."""
    if type(menu_open) is not bool:
        raise TypeError("menu_open must be bool")
    if type(menu_button_visible) is not bool:
        raise TypeError("menu_button_visible must be bool")
    if type(app_owned_verified) is not bool:
        raise TypeError("app_owned_verified must be bool")
    if type(title_only) is not bool:
        raise TypeError("title_only must be bool")
    if menu_open:
        return "open"
    if title_only:
        return "unknown"
    if menu_button_visible or app_owned_verified:
        return "closed"
    return "unknown"


class MenuStateObservationTracker:
    """Require two consecutive identical positive observations before closed."""

    def __init__(self) -> None:
        self._closed_signature = None
        self._closed_count = 0
        self._unknown_signature = None
        self.unknown_stagnant_samples = 0

    def observe(self, state: str, evidence_signature=None) -> str:
        if state not in ("open", "closed", "unknown"):
            raise ValueError("menu state must be open, closed, or unknown")
        if state == "open":
            self._closed_signature = None
            self._closed_count = 0
            self._unknown_signature = None
            self.unknown_stagnant_samples = 0
            return "open"
        if state == "unknown":
            self._closed_signature = None
            self._closed_count = 0
            if evidence_signature is None:
                self._unknown_signature = None
                self.unknown_stagnant_samples = 0
            elif evidence_signature == self._unknown_signature:
                self.unknown_stagnant_samples += 1
            else:
                self._unknown_signature = evidence_signature
                self.unknown_stagnant_samples = 1
            return "unknown"
        self._unknown_signature = None
        self.unknown_stagnant_samples = 0
        if evidence_signature is None:
            self._closed_signature = None
            self._closed_count = 0
            return "unknown"
        if evidence_signature == self._closed_signature:
            self._closed_count += 1
        else:
            self._closed_signature = evidence_signature
            self._closed_count = 1
        return (
            "closed"
            if self._closed_count >= MENU_CLOSED_STABLE_SAMPLES
            else "unknown"
        )



MENU_DESTINATION_MARKER_GROUPS = {
    "cài đặt": (("cài đặt nqv browser",), ("công cụ tìm kiếm mặc định",)),
    "cài đặt nqv": (("cài đặt nqv browser",), ("công cụ tìm kiếm mặc định",)),
    "giới thiệu": (("phiên bản 2.0.3",), ("logo nqv browser trong giới thiệu",)),
    "lịch sử duyệt web": (
        ("lịch sử duyệt web",),
        ("nqv browser acceptance fixture", "chưa có lịch sử"),
    ),
    "dấu trang": (
        ("dấu trang",),
        ("nqv browser acceptance fixture", "chưa có dấu trang"),
    ),
    "tải xuống": (("mở danh sách tải xuống", "nqv-browser-download-test"),),
    "cửa hàng tiện ích": (("cửa hàng tiện ích nqv",),),
}


def menu_destination_activity_process_owner_valid(activity: str, process_name: str) -> bool:
    """Bind each browser Activity to its exact Android process name."""
    if not isinstance(activity, str) or not isinstance(process_name, str):
        return False
    return (
        activity == "MainActivity" and process_name == "vn.nongquangvinh.nqvbrowser"
    ) or (
        activity == "PrivateActivity" and process_name == "vn.nongquangvinh.nqvbrowser:private"
    )


def menu_destination_observation(
    label: str,
    visible_text: str,
    menu_state: str,
    app_owned_verified: bool,
) -> tuple[str, str, tuple[str | None, ...]]:
    """A destination is complete only when every independent marker group is present."""
    if not isinstance(label, str) or not label.strip():
        raise ValueError("menu destination label must be non-empty text")
    if not isinstance(visible_text, str):
        raise TypeError("menu destination visible text must be text")
    if menu_state not in ("open", "closed", "unknown"):
        raise ValueError("menu destination menu_state must be open, closed, or unknown")
    if type(app_owned_verified) is not bool:
        raise TypeError("menu destination app_owned_verified must be bool")
    groups = MENU_DESTINATION_MARKER_GROUPS.get(label.casefold().strip())
    if groups is None:
        return ("untracked", "destination-label-not-registered", ())
    if not app_owned_verified:
        return ("unverified", "destination-snapshot-not-app-owned", ())
    if menu_state != "closed":
        return ("pending", "menu-not-positively-closed", ())
    folded = visible_text.casefold()
    matched = tuple(
        next((marker for marker in group if marker in folded), None)
        for group in groups
    )
    if all(marker is not None for marker in matched):
        return ("ready", "destination-markers-complete", matched)
    if any(marker is not None for marker in matched):
        return ("partial", "destination-marker-groups-incomplete", matched)
    return ("pending", "destination-markers-not-visible", matched)


class MenuDestinationObservationTracker:
    """Require two consecutive identical complete destination samples."""

    def __init__(self) -> None:
        self._signature = None
        self._stable_samples = 0

    def observe(self, state: str, signature=None) -> bool:
        if state != "ready" or signature is None:
            self._signature = None
            self._stable_samples = 0
            return False
        if signature == self._signature:
            self._stable_samples += 1
        else:
            self._signature = signature
            self._stable_samples = 1
        return self._stable_samples >= 2


def menu_destination_focus_ready(
    snapshot,
    activity: str,
    activity_instance_id: str,
    process_id: str,
    process_instance_id: str,
    dock_page_title: str | None = None,
) -> bool:
    """Require the same ready Activity/process and an actual focused interaction owner."""
    if not isinstance(snapshot, dict):
        return False
    if (
        snapshot.get("ready") is not True
        or snapshot.get("activity") != activity
        or str(snapshot.get("activityInstanceId") or "") != activity_instance_id
        or str(snapshot.get("processId") or "") != process_id
        or str(snapshot.get("processInstanceId") or "") != process_instance_id
        or snapshot.get("activityResumed") is not True
        or snapshot.get("activityForeground") is not True
        or not isinstance(snapshot.get("focusOwnerKind"), str)
        or not snapshot.get("focusOwnerKind")
        or snapshot.get("focusOwnerHasFocus") is not True
        or snapshot.get("focusOwnerHasWindowFocus") is not True
    ):
        return False
    if dock_page_title is not None:
        return (
            snapshot.get("dockPageVisible") is True
            and snapshot.get("dockPageTitle") == dock_page_title
            and snapshot.get("focusOwnerKind") == "dock-page-content"
            and snapshot.get("dockPageFocusedDescendantHasFocus") is True
            and snapshot.get("dockPageHostParentIsRoot") is True
            and snapshot.get("dockPageHostClickable") is False
            and snapshot.get("dockPageHostFocusable") is False
        )
    return True


def menu_transition_deadline_outcome(last_state: str, stable_state: str) -> tuple[str, str]:
    """Classify deadline exhaustion; partial or unstable samples never become assertions."""
    if last_state not in ("open", "closed", "unknown"):
        raise ValueError("last menu state must be open, closed, or unknown")
    if stable_state not in ("open", "closed", "unknown"):
        raise ValueError("stable menu state must be open, closed, or unknown")
    if last_state == "unknown":
        return ("TIMEOUT_UI_OBSERVATION", "menu-partial-snapshot-deadline-exhausted")
    if stable_state == "unknown":
        return ("TIMEOUT_UI_OBSERVATION", "menu-closed-evidence-not-stable-deadline-exhausted")
    return ("FAIL_ASSERT", "menu-transition-opposite-state-at-deadline")


def menu_unknown_stagnation_outcome(stagnant_samples: int):
    """Return a timeout after repeated identical UNKNOWN menu snapshots."""
    if type(stagnant_samples) is not int or stagnant_samples < 0:
        raise ValueError("menu unknown stagnation sample count must be a non-negative integer")
    if stagnant_samples >= MENU_UNKNOWN_STAGNANT_SAMPLES:
        return ("TIMEOUT_UI_OBSERVATION", "menu-unknown-snapshot-stalled-without-structural-progress")
    return None


def _violations(
    classifier: Callable[[bool, bool, bool, bool], str]
) -> tuple[str, ...]:
    cases = (
        ("open-marker", True, False, False, False, "open"),
        ("open-marker-precedence", True, True, False, True, "open"),
        ("visible-menu-button", False, True, False, False, "closed"),
        ("verified-app-owned-dialog-tree", False, False, True, False, "closed"),
        ("unowned-sparse-hierarchy", False, False, False, False, "unknown"),
        ("title-only-menu-is-unknown", False, True, False, True, "unknown"),
    )
    problems = []
    for label, menu_open, button_visible, app_owned, title_only, expected in cases:
        try:
            actual = classifier(menu_open, button_visible, app_owned, title_only)
        except Exception as error:
            problems.append(label + ":raised:" + type(error).__name__)
            continue
        if actual != expected:
            problems.append(label + ":expected=" + expected + ":actual=" + repr(actual))
    return tuple(problems)


def run_fixtures() -> None:
    """Exercise transition recovery, stable closure, timeout, and bypass mutations."""
    problems = _violations(classify_menu_state_observation)
    if problems:
        raise AssertionError("menu-state observation policy fixtures failed: " + repr(problems))

    # A title-only snapshot must not block the next complete menu snapshot.
    tracker = MenuStateObservationTracker()
    assert tracker.observe("unknown") == "unknown"
    assert tracker.observe("open") == "open"
    stagnant = MenuStateObservationTracker()
    same_partial_tree = ("title-only-menu", "Menu NQV Browser", "clickable=false")
    assert stagnant.observe("unknown", same_partial_tree) == "unknown"
    assert menu_unknown_stagnation_outcome(stagnant.unknown_stagnant_samples) is None
    assert stagnant.observe("unknown", same_partial_tree) == "unknown"
    assert menu_unknown_stagnation_outcome(stagnant.unknown_stagnant_samples) is None
    assert stagnant.observe("unknown", same_partial_tree) == "unknown"
    assert menu_unknown_stagnation_outcome(stagnant.unknown_stagnant_samples) == (
        "TIMEOUT_UI_OBSERVATION", "menu-unknown-snapshot-stalled-without-structural-progress"
    )
    assert stagnant.observe("unknown", ("title-only-menu", "changed-tree")) == "unknown"
    assert stagnant.unknown_stagnant_samples == 1
    assert stagnant.observe("open") == "open"
    assert stagnant.unknown_stagnant_samples == 0

    # One apparently closed sample is pending; identical positive evidence twice closes.
    tracker = MenuStateObservationTracker()
    close_signature = ("visible-menu-button", "bounds=900,2100,1010,2250")
    assert tracker.observe("closed", close_signature) == "unknown"
    assert tracker.observe("closed", close_signature) == "closed"

    # Partial snapshots that persist through the existing deadline remain unknown.
    tracker = MenuStateObservationTracker()
    fake_deadline = 4
    fake_now = 0
    last_state = "unknown"
    while fake_now < fake_deadline:
        last_state = tracker.observe("unknown")
        if last_state != "unknown":
            raise AssertionError("partial menu snapshot was promoted to a decisive state")
        fake_now += 1
    assert fake_now == fake_deadline and last_state == "unknown"
    assert menu_transition_deadline_outcome("unknown", "unknown") == (
        "TIMEOUT_UI_OBSERVATION", "menu-partial-snapshot-deadline-exhausted"
    )
    assert menu_transition_deadline_outcome("closed", "unknown") == (
        "TIMEOUT_UI_OBSERVATION", "menu-closed-evidence-not-stable-deadline-exhausted"
    )
    assert menu_transition_deadline_outcome("closed", "closed") == (
        "FAIL_ASSERT", "menu-transition-opposite-state-at-deadline"
    )

    # Mutation: title-only plus a background button is incorrectly called closed.
    def title_as_closed_mutation(
        menu_open: bool,
        button_visible: bool,
        app_owned: bool = False,
        title_only: bool = False,
    ) -> str:
        if menu_open:
            return "open"
        if title_only or button_visible or app_owned:
            return "closed"
        return "unknown"

    title_mutation = _violations(title_as_closed_mutation)
    if not any(item.startswith("title-only-menu-is-unknown:") for item in title_mutation):
        raise AssertionError("Treating a title-only menu snapshot as closed escaped mutation")

    # Mutation: a single closed sample is accepted without stability.
    class ImmediateClosedMutation:
        def observe(self, state, evidence_signature=None):
            if state == "open":
                return "open"
            if state == "closed":
                return "closed"
            return "unknown"

    mutated_tracker = ImmediateClosedMutation()
    mutated_closed_state = mutated_tracker.observe("closed", close_signature)
    expected_single_closed_state = MenuStateObservationTracker().observe("closed", close_signature)
    if mutated_closed_state == expected_single_closed_state:
        raise AssertionError("Treating one closed sample as stable escaped mutation")

    # Mutation: discard the title-only transition and trust a single later close sample.
    def skip_transition_mutation(observations):
        return "closed" if any(state == "closed" for state, _ in observations) else "unknown"

    transition_sequence = (("unknown", None), ("closed", close_signature))
    mutated_result = skip_transition_mutation(transition_sequence)
    if mutated_result == "unknown":
        raise AssertionError("Transition-skip mutation did not produce its forbidden closed state")
    expected_transition_result = MenuStateObservationTracker()
    expected_transition_result.observe(*transition_sequence[0])
    expected_transition_result_state = expected_transition_result.observe(*transition_sequence[1])
    if mutated_result == expected_transition_result_state:
        raise AssertionError("Skipping the title-only transition escaped mutation")

    never_stagnant_mutation = lambda stagnant_samples: None
    if never_stagnant_mutation(MENU_UNKNOWN_STAGNANT_SAMPLES) == menu_unknown_stagnation_outcome(MENU_UNKNOWN_STAGNANT_SAMPLES):
        raise AssertionError("An infinite UNKNOWN retry escaped the stagnation mutation")



    assert menu_destination_activity_process_owner_valid(
        "MainActivity", "vn.nongquangvinh.nqvbrowser"
    )
    assert menu_destination_activity_process_owner_valid(
        "PrivateActivity", "vn.nongquangvinh.nqvbrowser:private"
    )
    assert not menu_destination_activity_process_owner_valid(
        "MainActivity", "vn.nongquangvinh.nqvbrowser:private"
    )
    assert not menu_destination_activity_process_owner_valid(
        "PrivateActivity", "vn.nongquangvinh.nqvbrowser"
    )
    assert not menu_destination_activity_process_owner_valid("OtherActivity", "vn.nongquangvinh.nqvbrowser")

    # Settings title-only is a partial observation, never a ready destination.
    title_only_state, title_only_reason, title_only_markers = menu_destination_observation(
        "Cài đặt", "Cài đặt NQV Browser", "closed", True
    )
    assert title_only_state == "partial"
    assert title_only_reason == "destination-marker-groups-incomplete"
    destination_tracker = MenuDestinationObservationTracker()
    assert destination_tracker.observe(title_only_state, title_only_markers) is False

    # Slow appearance: the complete marker set must be observed twice identically.
    settings_text = "Cài đặt NQV Browser CÔNG CỤ TÌM KIẾM MẶC ĐỊNH"
    ready_state, ready_reason, ready_markers = menu_destination_observation(
        "Cài đặt", settings_text, "closed", True
    )
    assert ready_state == "ready" and ready_reason == "destination-markers-complete"
    assert destination_tracker.observe(ready_state, ready_markers) is False
    assert destination_tracker.observe(ready_state, ready_markers) is True

    # A still-open menu or an unowned UIAutomator tree cannot prove a destination.
    assert menu_destination_observation("Cài đặt", settings_text, "open", True)[0] == "pending"
    assert menu_destination_observation("Cài đặt", settings_text, "closed", False)[0] == "unverified"

    # Persistent partial and never-visible states remain rejected for repeated samples.
    partial_tracker = MenuDestinationObservationTracker()
    absent_tracker = MenuDestinationObservationTracker()
    for _ in range(6):
        partial = menu_destination_observation("Cài đặt", "Cài đặt NQV Browser", "closed", True)
        absent = menu_destination_observation("Cài đặt", "Trang chủ NQV Browser", "closed", True)
        assert partial[0] == "partial" and not partial_tracker.observe(partial[0], partial[2])
        assert absent[0] == "pending" and not absent_tracker.observe(absent[0], absent[2])

    # Every registered destination has a concrete positive marker fixture.
    for label, groups in MENU_DESTINATION_MARKER_GROUPS.items():
        example_text = " ".join(group[0] for group in groups)
        assert menu_destination_observation(label, example_text, "closed", True)[0] == "ready"

    valid_focus = {
        "ready": True, "activity": "MainActivity", "activityInstanceId": 123,
        "processId": 456, "processInstanceId": "process-generation",
        "activityResumed": True, "activityForeground": True,
        "focusOwnerKind": "dock-page-content", "focusOwnerHasFocus": True,
        "focusOwnerHasWindowFocus": True, "dockPageVisible": True,
        "dockPageTitle": "Cài đặt NQV Browser",
        "dockPageFocusedDescendantHasFocus": True, "dockPageHostParentIsRoot": True,
        "dockPageHostClickable": False, "dockPageHostFocusable": False,
    }
    assert menu_destination_focus_ready(
        valid_focus, "MainActivity", "123", "456", "process-generation",
        dock_page_title="Cài đặt NQV Browser",
    )
    for mutated_focus in (
        {**valid_focus, "focusOwnerHasFocus": False},
        {**valid_focus, "focusOwnerHasWindowFocus": False},
        {**valid_focus, "activityInstanceId": 999},
        {**valid_focus, "processInstanceId": "previous-process"},
        {**valid_focus, "dockPageTitle": "Giới thiệu NQV Browser"},
        {**valid_focus, "dockPageHostParentIsRoot": False},
    ):
        assert not menu_destination_focus_ready(
            mutated_focus, "MainActivity", "123", "456", "process-generation",
            dock_page_title="Cài đặt NQV Browser",
        )

    print(
        "[menu-state-policy] PASS title-only-menu-transition-poll; "
        "stable-closed-observations=2; partial-menu-deadline-fail-closed; "
        "identical-unknown-stagnation=3; menu-state-mutations=4/4; "
        "destination-title-only/slow/partial/never/focus-mutations=PASS",
        flush=True,
    )
