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

    print(
        "[menu-state-policy] PASS title-only-menu-transition-poll; "
        "stable-closed-observations=2; partial-menu-deadline-fail-closed; "
        "identical-unknown-stagnation=3; menu-state-mutations=4/4",
        flush=True,
    )
