#!/usr/bin/env python3
"""Tri-state acceptance policy for observing the NQV browser menu.

A missing menu marker is not proof that the menu is closed: an incomplete
UiAutomator hierarchy must remain unknown until an app-owned snapshot or a
visible, actionable menu button proves the closed state.
"""
from __future__ import annotations

from collections.abc import Callable


def classify_menu_state_observation(
    menu_open: bool,
    menu_button_visible: bool,
    app_owned_verified: bool = False,
) -> str:
    """Return open/closed only when the hierarchy actually proves that state."""
    if type(menu_open) is not bool:
        raise TypeError("menu_open must be bool")
    if type(menu_button_visible) is not bool:
        raise TypeError("menu_button_visible must be bool")
    if type(app_owned_verified) is not bool:
        raise TypeError("app_owned_verified must be bool")
    if menu_open:
        return "open"
    if menu_button_visible or app_owned_verified:
        return "closed"
    return "unknown"


def _violations(classifier: Callable[[bool, bool, bool], str]) -> tuple[str, ...]:
    cases = (
        ("open-marker", True, False, False, "open"),
        ("open-marker-precedence", True, True, False, "open"),
        ("visible-menu-button", False, True, False, "closed"),
        ("verified-app-owned-dialog-tree", False, False, True, "closed"),
        ("unowned-sparse-hierarchy", False, False, False, "unknown"),
    )
    problems = []
    for label, menu_open, button_visible, app_owned, expected in cases:
        try:
            actual = classifier(menu_open, button_visible, app_owned)
        except Exception as error:
            problems.append(label + ":raised:" + type(error).__name__)
            continue
        if actual != expected:
            problems.append(label + ":expected=" + expected + ":actual=" + repr(actual))
    return tuple(problems)


def run_fixtures() -> None:
    """Exercise positive, negative and mutation cases for the tri-state contract."""
    problems = _violations(classify_menu_state_observation)
    if problems:
        raise AssertionError("menu-state observation policy fixtures failed: " + repr(problems))

    def collapsed_unknown_mutation(
        menu_open: bool, menu_button_visible: bool, app_owned_verified: bool = False
    ) -> str:
        if menu_open:
            return "open"
        return "closed"

    collapsed = _violations(collapsed_unknown_mutation)
    if not any(item.startswith("unowned-sparse-hierarchy:") for item in collapsed):
        raise AssertionError(
            "Treating an incomplete hierarchy as a closed menu escaped its mutation"
        )

    def ignored_closed_marker_mutation(
        menu_open: bool, menu_button_visible: bool, app_owned_verified: bool = False
    ) -> str:
        if menu_open:
            return "open"
        if app_owned_verified:
            return "closed"
        return "unknown"

    ignored = _violations(ignored_closed_marker_mutation)
    if not any(item.startswith("visible-menu-button:") for item in ignored):
        raise AssertionError(
            "Dropping the visible toolbar button as closed-state evidence escaped its mutation"
        )
