#!/usr/bin/env python3
"""Measured viewport, diagnostic classification, and bounded native-menu recovery policy."""
from __future__ import annotations

import math
import re

# Stable diagnostics shared by the live-harness AST mutations and policy fixtures.
MENU_SCROLL_CONTRACT_REASONS = {
    "progress_call_count": "menu scroll must record target visibility and measured viewport changes exactly once each",
    "progress_signature_source": "menu scroll must require an earlier signature and a true signature change before crediting viewport progress",
    "progress_visible_target": "menu scroll must credit only a visible target",
    "progress_changed_viewport": "menu scroll must credit viewport progress only when the measured signature changed",
    "center_corridor": "menu swipe must use one measured center-corridor coordinate, not a scrollbar-edge fallback",
    "bounded_direction_recovery": "menu scroll must use bounded two-direction no-progress recovery and stop when both directions stall",
    "vertical_gesture_count": "menu scroll must derive exactly one vertical gesture from the measured safe ScrollView viewport",
    "vertical_live_geometry": "menu vertical gesture must use live bounds, direction, and screen size",
    "safe_viewport_inset": "menu safe-viewport gesture must pass the live positive safe inset and keep both endpoints within the display-safe area",
    "directional_edge_proof": "menu scroll must clear only the direction that moved and retain the opposite-edge no-progress proof",
    "directional_reset_arguments": "menu scroll reset must use the live per-direction counters, last swipe direction, and measured signature-change result",
    "tap_measured_viewport_route": "menu action taps must use one measured ScrollView lookup and must not fall back to screen-relative/global locators",
    "tap_exact_fresh_observation": "menu tap must consume the exact target and hierarchy from one fresh viewport observation",
    "tap_single_point_and_dismiss": "menu action must tap once at the exact point from the measured viewport and verify menu dismissal",
    "tap_destination_snapshot_return": "menu action must return the freshly verified destination snapshot after its single dispatch",
    "tap_dispatch_order": "menu action dispatch must follow fresh viewport resolution and precede verified menu dismissal",
    "gesture_gutter": "menu swipe must use the measured non-clickable left gutter outside action rows and the scrollbar",
    "offset_source": "menu scroll progress must read scrollY and maxScrollY from the current measured ScrollView, not its row signature",
    "offset_progress": "menu scroll progress must require an in-range changed scrollY with an unchanged positive maxScrollY",
    "dock_clearance": "menu ScrollView bounds must retain measured clearance above the fixed bottom dock before any gesture",
    "content_left_boundary": "menu gesture gutter must end before the first fresh clickable action row inside the measured ScrollView",
    "diagnostic_marker_classification": "menu diagnostics must classify each known state/offset/geometry marker exactly once against the exact Dialog instance and fail closed on missing, duplicate or unknown events",
    "diagnostic_marker_publication": "menu layout markers must use a tag-filtered bounded matcher; pending publication is never accepted and explicit app layout failure is terminal",
    "scroll_inset_layout_sync": "menu ScrollView inset correction must be followed by a fresh decor-tree global-layout observation; post-only remeasurement or stale screen bounds must be rejected",
    "scroll_inset_layout_bounded_retry": "menu ScrollView inset correction must stop at its fixed attempt/deadline bounds and remove its layout listener and deadline callback on dismissal",
}

MENU_SCROLL_DIAGNOSTIC_PREFIXES = (
    "MENU_SCROLL_OPENING|",
    "MENU_SCROLL_STATE|",
    "MENU_SCROLL_OFFSET|",
    "MENU_SCROLL_GEOMETRY|",
    "MENU_SCROLL_GEOMETRY_INVALID|",
    "MENU_WINDOW_PLACEMENT_REQUESTED|",
    "MENU_WINDOW_PLACEMENT_VERIFIED|",
    "MENU_WINDOW_DISMISSED_BEFORE_ACTION|",
)
MENU_SCROLL_STATE_EVENTS = frozenset({"layout", "dismissed"})
MENU_SCROLL_REQUIRED_BOTTOM_CLEARANCE_DP = 32
MENU_SCROLL_REQUIRED_DOCK_CLEARANCE_DP = 16
MENU_SCROLL_INSET_MAX_ATTEMPTS = 4
MENU_WINDOW_LAYOUT_DEADLINE_MS = 1500


def monotonic_deadline_from_remaining_budget(
    requested_deadline: float,
    remaining_seconds: float,
    now: float,
) -> float:
    """Clamp an absolute monotonic deadline by a duration without mixing units."""
    requested = float(requested_deadline)
    remaining = float(remaining_seconds)
    monotonic_now = float(now)
    values = (requested, remaining, monotonic_now)
    if not all(math.isfinite(value) for value in values):
        raise ValueError("monotonic deadline inputs must be finite")
    if requested < 0.0 or remaining < 0.0 or monotonic_now < 0.0:
        raise ValueError("monotonic deadline inputs must be non-negative")
    return min(requested, monotonic_now + remaining)


def menu_initial_geometry_settle_should_restart(
    animation_finished: bool,
    settle_runnable_pending: bool,
) -> bool:
    """Mirror the app's terminal-animation settle-priority decision."""
    if type(animation_finished) is not bool or type(settle_runnable_pending) is not bool:
        raise TypeError("initial geometry settle state must use booleans")
    return animation_finished and settle_runnable_pending


def menu_scroll_contract_reason(key: str) -> str:
    """Return one dedicated reason; unknown keys never fall back to a generic message."""
    if not isinstance(key, str) or key not in MENU_SCROLL_CONTRACT_REASONS:
        raise KeyError("unknown menu-scroll contract reason: " + repr(key))
    return MENU_SCROLL_CONTRACT_REASONS[key]


def validate_menu_scroll_contract_reasons() -> frozenset[str]:
    """Reject missing, duplicate, empty, or generic menu-scroll reason mappings."""
    required = {
        "progress_call_count", "progress_signature_source", "progress_visible_target",
        "progress_changed_viewport", "center_corridor", "bounded_direction_recovery",
        "vertical_gesture_count", "vertical_live_geometry", "safe_viewport_inset",
        "directional_edge_proof", "directional_reset_arguments",
        "tap_measured_viewport_route", "tap_exact_fresh_observation",
        "tap_single_point_and_dismiss", "tap_destination_snapshot_return", "tap_dispatch_order",
        "gesture_gutter", "offset_source", "offset_progress", "dock_clearance",
        "content_left_boundary", "diagnostic_marker_classification",
        "diagnostic_marker_publication", "scroll_inset_layout_sync", "scroll_inset_layout_bounded_retry",
    }
    actual = set(MENU_SCROLL_CONTRACT_REASONS)
    if actual != required:
        raise AssertionError("menu-scroll contract reason coverage mismatch: " + repr(sorted(actual ^ required)))
    values = list(MENU_SCROLL_CONTRACT_REASONS.values())
    if any(not isinstance(value, str) or not value.strip() for value in values):
        raise AssertionError("menu-scroll contract reasons must be non-empty strings")
    if len(set(values)) != len(values):
        raise AssertionError("menu-scroll contract reasons must be unique per violated invariant")
    generic = ("contract mismatch", "live contract mismatch", "menu scroll live contract")
    if any(any(fragment in value.casefold() for fragment in generic) for value in values):
        raise AssertionError("menu-scroll contract reasons must never use a generic mismatch reason")
    required_fragments = {
        "safe_viewport_inset": ("positive safe inset", "display-safe area"),
        "directional_edge_proof": ("only the direction", "opposite-edge"),
        "tap_measured_viewport_route": ("measured ScrollView lookup", "screen-relative/global locators"),
        "gesture_gutter": ("non-clickable left gutter", "scrollbar"),
        "offset_source": ("scrollY", "maxScrollY", "row signature"),
        "offset_progress": ("in-range changed scrollY", "positive maxScrollY"),
        "dock_clearance": ("measured clearance", "fixed bottom dock"),
        "content_left_boundary": ("first fresh clickable action row", "measured ScrollView"),
        "tap_destination_snapshot_return": ("return the freshly verified destination snapshot", "single dispatch"),
        "diagnostic_marker_classification": ("each known state/offset/geometry marker exactly once", "exact Dialog instance", "missing, duplicate or unknown events"),
        "diagnostic_marker_publication": ("tag-filtered bounded matcher", "pending publication is never accepted", "explicit app layout failure is terminal"),
        "scroll_inset_layout_sync": ("fresh decor-tree global-layout observation", "post-only remeasurement", "stale screen bounds"),
        "scroll_inset_layout_bounded_retry": ("fixed attempt/deadline bounds", "remove its layout listener", "dismissal"),
    }
    for key, fragments in required_fragments.items():
        value = menu_scroll_contract_reason(key)
        if any(fragment not in value for fragment in fragments):
            raise AssertionError("menu-scroll reason is not specific enough for " + key + ": " + value)
    return frozenset(actual)


def _bounds(values, label):
    if not isinstance(values, (tuple, list)) or len(values) != 4:
        raise ValueError(label + " bounds must contain left, top, right, bottom")
    if any(type(value) is not int for value in values):
        raise TypeError(label + " bounds must be integer coordinates")
    left, top, right, bottom = values
    if right <= left or bottom <= top:
        raise ValueError(label + " bounds are inverted or empty")
    return left, top, right, bottom


def menu_scroll_offset_state(scroll_y: int, max_scroll_y: int) -> tuple[int, int]:
    """Validate a live ScrollView offset/range pair from one current observation."""
    if type(scroll_y) is not int or type(max_scroll_y) is not int:
        raise TypeError("menu ScrollView scrollY/maxScrollY must be integers")
    if max_scroll_y < 0 or scroll_y < 0 or scroll_y > max_scroll_y:
        raise ValueError("menu ScrollView scrollY is outside its measured maxScrollY range")
    return scroll_y, max_scroll_y


def menu_scroll_offset_changed(
    previous_offset: tuple[int, int] | None,
    current_offset: tuple[int, int],
) -> bool:
    """Only a real, in-range offset change with the same positive range is progress."""
    current_y, current_max = menu_scroll_offset_state(*current_offset)
    if previous_offset is None:
        return False
    previous_y, previous_max = menu_scroll_offset_state(*previous_offset)
    if previous_max != current_max:
        raise ValueError("menu ScrollView maxScrollY changed between progress observations")
    return current_max > 0 and current_y != previous_y



def validate_marker_classification(
    log_text: str,
    expected_instance_id: int | str | None = None,
) -> dict:
    """Classify every emitted menu marker once and bind events to a Dialog instance."""
    if not isinstance(log_text, str):
        raise TypeError("menu diagnostic log must be text")
    prefixes = tuple(MENU_SCROLL_DIAGNOSTIC_PREFIXES)
    if not prefixes or len(set(prefixes)) != len(prefixes):
        raise ValueError("menu diagnostic prefix registry is empty or duplicated")
    known_markers = {prefix[:-1] for prefix in prefixes}
    marker_pattern = re.compile(r"(?:MENU_SCROLL_[A-Z_]+|MENU_WINDOW_[A-Z_]+)\|")

    expected_instance = None
    if expected_instance_id is not None:
        try:
            expected_instance = int(expected_instance_id)
        except (TypeError, ValueError) as error:
            raise ValueError("expected Dialog instance is not an integer") from error
        if expected_instance == 0:
            raise ValueError("expected Dialog instance cannot be zero")

    sessions: dict[int, dict] = {}
    window_placements: dict[int, dict] = {}
    opening_instances: set[int] = set()
    dismissed_before_layout: set[int] = set()
    classified: list[str] = []

    def parse_fields(parts, expected_fields, line_number, marker):
        fields = {}
        for part in parts:
            if "=" not in part:
                raise ValueError(f"menu diagnostic line {line_number} has malformed {marker} field {part!r}")
            key, value = part.split("=", 1)
            if not key or key in fields:
                raise ValueError(f"menu diagnostic line {line_number} duplicates/empties {marker} field {key!r}")
            fields[key] = value
        missing = set(expected_fields) - set(fields)
        unexpected = set(fields) - set(expected_fields)
        if missing or unexpected:
            raise ValueError(
                f"menu diagnostic line {line_number} {marker} fields mismatch "
                f"missing={sorted(missing)} unexpected={sorted(unexpected)}"
            )
        return fields

    def as_int(fields, key, line_number, marker):
        try:
            return int(fields[key])
        except (TypeError, ValueError) as error:
            raise ValueError(f"menu diagnostic line {line_number} has invalid {marker}.{key}") from error

    def as_bool(fields, key, line_number, marker):
        value = fields[key]
        if value not in ("true", "false"):
            raise ValueError(f"menu diagnostic line {line_number} has invalid {marker}.{key}")
        return value == "true"

    def require_session(instance, line_number, marker):
        session = sessions.get(instance)
        if session is None or session["layout"] is None:
            raise ValueError(
                f"menu diagnostic line {line_number} {marker} references unknown Dialog instance {instance}"
            )
        return session

    for line_number, line in enumerate(log_text.splitlines(), 1):
        matches = list(marker_pattern.finditer(line))
        if not matches:
            if "MENU_SCROLL_" in line or "MENU_WINDOW_" in line:
                raise ValueError(f"menu diagnostic line {line_number} contains an unclassified or malformed marker")
            continue
        if len(matches) != 1:
            raise ValueError(
                f"menu diagnostic line {line_number} must classify exactly one marker; found {len(matches)}"
            )
        marker = matches[0].group(0)[:-1]
        if marker not in known_markers:
            raise ValueError(f"menu diagnostic line {line_number} contains unknown marker {marker}")
        parts = line[matches[0].start():].strip().split("|")
        if not parts or parts[0] != marker:
            raise ValueError(f"menu diagnostic line {line_number} marker boundary is invalid")
        classified.append(marker)

        if marker == "MENU_SCROLL_OPENING":
            fields = parse_fields(parts[1:], {"instance"}, line_number, marker)
            instance = as_int(fields, "instance", line_number, marker)
            if instance <= 0 or instance in opening_instances:
                raise ValueError(
                    f"menu diagnostic line {line_number} has an invalid/duplicate opening for Dialog instance {instance}"
                )
            opening_instances.add(instance)
            continue

        if marker == "MENU_SCROLL_STATE":
            if len(parts) >= 2 and parts[1] == "event=dismissed":
                fields = parse_fields(parts[1:], {"event", "instance"}, line_number, marker)
            else:
                fields = parse_fields(
                    parts[1:],
                    {
                        "event", "instance", "scrollY", "maxScrollY", "viewportHeight",
                        "contentHeight", "paddingLeft", "dockTopPx", "scrollBottomPx",
                        "dockClearancePx", "dockClearanceRequiredPx", "navigationInsetBottomPx",
                    },
                    line_number, marker,
                )
            event = fields["event"]
            if event not in MENU_SCROLL_STATE_EVENTS:
                raise ValueError(f"menu diagnostic line {line_number} has unknown MENU_SCROLL_STATE event {event!r}")
            instance = as_int(fields, "instance", line_number, marker)
            if instance == 0:
                raise ValueError(f"menu diagnostic line {line_number} has zero Dialog instance")
            if event == "layout":
                placement = window_placements.get(instance)
                if placement is None or placement["state"] != "verified":
                    raise ValueError(
                        f"menu diagnostic line {line_number} layout precedes verified Dialog window placement for instance {instance}"
                    )
                if instance in dismissed_before_layout:
                    raise ValueError(f"menu diagnostic line {line_number} lays out dismissed Dialog instance {instance}")
                if instance in sessions:
                    raise ValueError(f"menu diagnostic line {line_number} duplicates layout for Dialog instance {instance}")
                scroll_y = as_int(fields, "scrollY", line_number, marker)
                max_scroll_y = as_int(fields, "maxScrollY", line_number, marker)
                viewport_height = as_int(fields, "viewportHeight", line_number, marker)
                content_height = as_int(fields, "contentHeight", line_number, marker)
                padding_left = as_int(fields, "paddingLeft", line_number, marker)
                dock_top = as_int(fields, "dockTopPx", line_number, marker)
                scroll_bottom = as_int(fields, "scrollBottomPx", line_number, marker)
                dock_clearance = as_int(fields, "dockClearancePx", line_number, marker)
                dock_clearance_required = as_int(fields, "dockClearanceRequiredPx", line_number, marker)
                navigation_inset = as_int(fields, "navigationInsetBottomPx", line_number, marker)
                if (
                    viewport_height <= 0 or content_height < 0 or padding_left < 0
                    or max_scroll_y != max(0, content_height - viewport_height)
                    or scroll_y < 0 or scroll_y > max_scroll_y
                    or dock_top <= 0 or scroll_bottom <= 0
                    or dock_clearance != dock_top - scroll_bottom
                    or dock_clearance_required <= 0 or navigation_inset < 0
                ):
                    raise ValueError(f"menu diagnostic line {line_number} has invalid layout geometry for Dialog instance {instance}")
                sessions[instance] = {
                    "instance": instance,
                    "layout": {
                        "scrollY": scroll_y, "maxScrollY": max_scroll_y,
                        "viewportHeight": viewport_height, "contentHeight": content_height,
                        "paddingLeft": padding_left, "dockTopPx": dock_top,
                        "scrollBottomPx": scroll_bottom, "dockClearancePx": dock_clearance,
                        "dockClearanceRequiredPx": dock_clearance_required,
                        "navigationInsetBottomPx": navigation_inset,
                    },
                    "scrollY": scroll_y, "rawScrollY": scroll_y, "geometry": None, "geometryInvalid": None,
                    "dismissed": False, "dispatchBeforeAction": False, "lastOffset": None,
                }
            else:
                session = sessions.get(instance)
                if session is None:
                    if instance not in opening_instances:
                        raise ValueError(
                            f"menu diagnostic line {line_number} dismisses unknown Dialog instance {instance}"
                        )
                    if instance in dismissed_before_layout:
                        raise ValueError(
                            f"menu diagnostic line {line_number} duplicates pre-layout dismissal for Dialog instance {instance}"
                        )
                    dismissed_before_layout.add(instance)
                    pending_placement = window_placements.get(instance)
                    if pending_placement is not None and pending_placement["state"] == "requested":
                        pending_placement["state"] = "aborted"
                    continue
                session = require_session(instance, line_number, marker)
                if session["dismissed"]:
                    raise ValueError(f"menu diagnostic line {line_number} duplicates dismissal for Dialog instance {instance}")
                if session["geometry"] is None:
                    raise ValueError(f"menu diagnostic line {line_number} dismisses Dialog instance {instance} before geometry classification")
                if session["rawScrollY"] != session["scrollY"]:
                    raise ValueError(f"menu diagnostic line {line_number} dismisses Dialog instance {instance} during overscroll excursion")
                session["dismissed"] = True
            continue

        if marker == "MENU_SCROLL_OFFSET":
            fields = parse_fields(parts[1:], {"instance", "from", "to", "maxScrollY"}, line_number, marker)
            instance = as_int(fields, "instance", line_number, marker)
            session = require_session(instance, line_number, marker)
            if session["dismissed"]:
                raise ValueError(f"menu diagnostic line {line_number} has offset outside active Dialog instance {instance}")
            old_y = as_int(fields, "from", line_number, marker)
            new_y = as_int(fields, "to", line_number, marker)
            max_y = as_int(fields, "maxScrollY", line_number, marker)
            # Live #1599: the exact offset 1232 -> 898 was published twice
            # consecutively.  An offset is a state sample, not a one-shot
            # transition proof like layout/geometry/dismissal, so an exact
            # replay of the last accepted offset is idempotent and must not
            # poison the chain.  A non-consecutive repeat, a repeat with a
            # different maxScrollY, or any broken link below stays terminal.
            if session["lastOffset"] == (old_y, new_y, max_y):
                continue
            # Android ScrollView overscroll/bounce transiently reports a raw
            # scrollY outside [0, maxScrollY] (live #1595: 277 -> -17 -> 0).
            # The raw chain must still link exactly and the excursion is
            # bounded by one viewport; the effective offset is clamped.
            # An offset may also precede the geometry marker while entrance
            # layout settles; readiness still requires geometry.
            viewport = session["layout"]["viewportHeight"]
            if (
                max_y != session["layout"]["maxScrollY"] or old_y != session["rawScrollY"]
                or new_y == old_y or new_y < -viewport or new_y > max_y + viewport
            ):
                raise ValueError(f"menu diagnostic line {line_number} offset sequence/range mismatch for Dialog instance {instance}")
            session["rawScrollY"] = new_y
            session["scrollY"] = min(max(new_y, 0), max_y)
            session["lastOffset"] = (old_y, new_y, max_y)
            continue

        if marker == "MENU_SCROLL_GEOMETRY":
            fields = parse_fields(
                parts[1:],
                {
                    "instance", "windowHeight", "sheetHeight", "scrollHeight", "viewportHeight",
                    "contentHeight", "scrollRange", "bottomClearanceDp", "shareExists", "shareBottom",
                    "shareReachable", "finalActionBottom", "finalActionReachable", "scrollBottomPx",
                    "dockTopPx", "dockClearancePx", "dockClearanceRequiredPx",
                    "navigationInsetBottomPx", "passed",
                },
                line_number, marker,
            )
            instance = as_int(fields, "instance", line_number, marker)
            session = require_session(instance, line_number, marker)
            if session["dismissed"] or session["geometry"] is not None:
                raise ValueError(f"menu diagnostic line {line_number} duplicates or follows dismissal for Dialog instance {instance}")
            geometry = {
                "windowHeight": as_int(fields, "windowHeight", line_number, marker),
                "sheetHeight": as_int(fields, "sheetHeight", line_number, marker),
                "scrollHeight": as_int(fields, "scrollHeight", line_number, marker),
                "viewportHeight": as_int(fields, "viewportHeight", line_number, marker),
                "contentHeight": as_int(fields, "contentHeight", line_number, marker),
                "scrollRange": as_int(fields, "scrollRange", line_number, marker),
                "bottomClearanceDp": as_int(fields, "bottomClearanceDp", line_number, marker),
                "shareExists": as_bool(fields, "shareExists", line_number, marker),
                "shareBottom": as_int(fields, "shareBottom", line_number, marker),
                "shareReachable": as_bool(fields, "shareReachable", line_number, marker),
                "finalActionBottom": as_int(fields, "finalActionBottom", line_number, marker),
                "finalActionReachable": as_bool(fields, "finalActionReachable", line_number, marker),
                "scrollBottomPx": as_int(fields, "scrollBottomPx", line_number, marker),
                "dockTopPx": as_int(fields, "dockTopPx", line_number, marker),
                "dockClearancePx": as_int(fields, "dockClearancePx", line_number, marker),
                "dockClearanceRequiredPx": as_int(fields, "dockClearanceRequiredPx", line_number, marker),
                "navigationInsetBottomPx": as_int(fields, "navigationInsetBottomPx", line_number, marker),
                "passed": as_bool(fields, "passed", line_number, marker),
            }
            layout = session["layout"]
            viewport_height = geometry["viewportHeight"]
            content_bottom = viewport_height + geometry["scrollRange"]
            share_bottom_in_content = 0 < geometry["shareBottom"] <= content_bottom
            final_action_bottom_in_content = 0 < geometry["finalActionBottom"] <= content_bottom
            expected_share_reachable = geometry["shareExists"] and share_bottom_in_content
            expected_final_action_reachable = final_action_bottom_in_content
            dock_coordinates_match = (
                geometry["scrollBottomPx"] == layout["scrollBottomPx"]
                and geometry["dockTopPx"] == layout["dockTopPx"]
                and geometry["dockClearancePx"] == layout["dockClearancePx"]
                and geometry["dockClearanceRequiredPx"] == layout["dockClearanceRequiredPx"]
                and geometry["navigationInsetBottomPx"] == layout["navigationInsetBottomPx"]
                and geometry["dockClearancePx"] == geometry["dockTopPx"] - geometry["scrollBottomPx"]
            )
            geometry_valid = (
                layout["maxScrollY"] > 0
                and dock_coordinates_match
                and geometry["dockClearanceRequiredPx"] > 0
                and geometry["navigationInsetBottomPx"] >= 0
                and geometry["dockClearancePx"] >= geometry["dockClearanceRequiredPx"]
                and geometry["windowHeight"] > 0
                and geometry["sheetHeight"] > 0
                and geometry["windowHeight"] >= geometry["sheetHeight"]
                and geometry["scrollHeight"] >= viewport_height
                and geometry["scrollHeight"] <= geometry["sheetHeight"]
                and geometry["bottomClearanceDp"] == MENU_SCROLL_REQUIRED_BOTTOM_CLEARANCE_DP
                and geometry["viewportHeight"] == layout["viewportHeight"]
                and geometry["contentHeight"] == layout["contentHeight"]
                and geometry["scrollRange"] == layout["maxScrollY"]
                and geometry["shareExists"] == (geometry["shareBottom"] > 0)
                and geometry["shareReachable"] == expected_share_reachable
                and geometry["finalActionReachable"] == expected_final_action_reachable
                and expected_share_reachable
                and expected_final_action_reachable
            )
            if geometry["passed"] != geometry_valid:
                raise ValueError(f"menu diagnostic line {line_number} geometry does not match Dialog instance {instance} layout")
            session["geometry"] = geometry
            continue

        if marker == "MENU_SCROLL_GEOMETRY_INVALID":
            fields = parse_fields(
                parts[1:], {
                    "instance", "windowHeight", "sheetHeight", "scrollHeight", "viewportHeight",
                    "contentHeight", "scrollRange", "bottomClearanceDp", "shareExists",
                    "shareBottom", "shareReachable", "finalActionBottom", "finalActionReachable",
                    "scrollBottomPx", "dockTopPx", "dockClearancePx",
                    "dockClearanceRequiredPx", "navigationInsetBottomPx",
                },
                line_number, marker,
            )
            instance = as_int(fields, "instance", line_number, marker)
            session = require_session(instance, line_number, marker)
            geometry = session["geometry"]
            if geometry is None or geometry["passed"] or session["geometryInvalid"] is not None:
                raise ValueError(f"menu diagnostic line {line_number} has an unexpected, duplicate, or contradictory geometry-invalid marker for Dialog instance {instance}")
            invalid = {
                "windowHeight": as_int(fields, "windowHeight", line_number, marker),
                "sheetHeight": as_int(fields, "sheetHeight", line_number, marker),
                "scrollHeight": as_int(fields, "scrollHeight", line_number, marker),
                "viewportHeight": as_int(fields, "viewportHeight", line_number, marker),
                "contentHeight": as_int(fields, "contentHeight", line_number, marker),
                "scrollRange": as_int(fields, "scrollRange", line_number, marker),
                "bottomClearanceDp": as_int(fields, "bottomClearanceDp", line_number, marker),
                "shareExists": as_bool(fields, "shareExists", line_number, marker),
                "shareBottom": as_int(fields, "shareBottom", line_number, marker),
                "shareReachable": as_bool(fields, "shareReachable", line_number, marker),
                "finalActionBottom": as_int(fields, "finalActionBottom", line_number, marker),
                "finalActionReachable": as_bool(fields, "finalActionReachable", line_number, marker),
                "scrollBottomPx": as_int(fields, "scrollBottomPx", line_number, marker),
                "dockTopPx": as_int(fields, "dockTopPx", line_number, marker),
                "dockClearancePx": as_int(fields, "dockClearancePx", line_number, marker),
                "dockClearanceRequiredPx": as_int(fields, "dockClearanceRequiredPx", line_number, marker),
                "navigationInsetBottomPx": as_int(fields, "navigationInsetBottomPx", line_number, marker),
            }
            if any(invalid[key] != geometry[key] for key in invalid):
                raise ValueError(f"menu diagnostic line {line_number} geometry-invalid marker disagrees with Dialog instance {instance}")
            session["geometryInvalid"] = invalid
            continue


        if marker == "MENU_WINDOW_PLACEMENT_REQUESTED":
            fields = parse_fields(
                parts[1:],
                {
                    "instance", "shiftUpPx", "beforeScrollBottomPx", "dockTopPx",
                    "beforeWindowTopPx", "beforeWindowBottomPx", "nextHeightPx", "nextYOffsetPx",
                },
                line_number, marker,
            )
            request = {
                key: as_int(fields, key, line_number, marker)
                for key in (
                    "instance", "shiftUpPx", "beforeScrollBottomPx", "dockTopPx",
                    "beforeWindowTopPx", "beforeWindowBottomPx", "nextHeightPx", "nextYOffsetPx",
                )
            }
            instance = request["instance"]
            shift = request["shiftUpPx"]
            required_clearance = shift - request["beforeScrollBottomPx"] + request["dockTopPx"]
            current_height = request["beforeWindowBottomPx"] - request["beforeWindowTopPx"]
            if (
                instance <= 0 or instance in dismissed_before_layout or instance in sessions
                or instance in window_placements
                or shift <= 0
                or request["beforeScrollBottomPx"] <= 0 or request["dockTopPx"] <= 0
                or request["beforeWindowTopPx"] < 0
                or request["beforeWindowBottomPx"] <= request["beforeWindowTopPx"]
                or required_clearance <= 0
                or request["nextHeightPx"] <= 0
                or request["nextHeightPx"] != current_height - shift
                or request["nextYOffsetPx"] < shift
            ):
                raise ValueError(
                    f"menu diagnostic line {line_number} has invalid or duplicate Dialog window placement request for instance {instance}"
                )
            window_placements[instance] = {"state": "requested", "request": request}
            continue

        if marker == "MENU_WINDOW_PLACEMENT_VERIFIED":
            fields = parse_fields(
                parts[1:],
                {"instance", "shiftUpPx", "scrollBottomPx", "dockTopPx", "windowTopPx", "windowBottomPx"},
                line_number, marker,
            )
            verified = {
                key: as_int(fields, key, line_number, marker)
                for key in ("instance", "shiftUpPx", "scrollBottomPx", "dockTopPx", "windowTopPx", "windowBottomPx")
            }
            instance = verified["instance"]
            shift = verified["shiftUpPx"]
            previous = window_placements.get(instance)
            if (
                instance <= 0 or instance in dismissed_before_layout or instance in sessions
                or verified["scrollBottomPx"] <= 0 or verified["dockTopPx"] <= 0
                or verified["windowTopPx"] < 0
                or verified["windowBottomPx"] <= verified["windowTopPx"]
                or verified["scrollBottomPx"] > verified["dockTopPx"]
            ):
                raise ValueError(
                    f"menu diagnostic line {line_number} has invalid or out-of-order Dialog window placement verification for instance {instance}"
                )
            if shift == 0:
                if previous is not None:
                    raise ValueError(
                        f"menu diagnostic line {line_number} zero-shift window placement duplicates or follows a request for instance {instance}"
                    )
            elif shift > 0:
                if previous is None or previous["state"] != "requested":
                    raise ValueError(
                        f"menu diagnostic line {line_number} verified window placement has no preceding request for instance {instance}"
                    )
                request = previous["request"]
                required_clearance = (
                    shift - request["beforeScrollBottomPx"] + request["dockTopPx"]
                )
                if (
                    request["shiftUpPx"] != shift
                    or verified["windowTopPx"] != request["beforeWindowTopPx"]
                    or verified["windowBottomPx"] != request["beforeWindowBottomPx"] - shift
                    or verified["scrollBottomPx"] != request["beforeScrollBottomPx"] - shift
                    or verified["dockTopPx"] != request["dockTopPx"]
                    or request["nextHeightPx"] != verified["windowBottomPx"] - verified["windowTopPx"]
                    or request["nextYOffsetPx"] < shift
                    or required_clearance <= 0
                    or verified["scrollBottomPx"] > verified["dockTopPx"] - required_clearance
                ):
                    raise ValueError(
                        f"menu diagnostic line {line_number} verified window placement does not match the requested Dialog geometry for instance {instance}"
                    )
            else:
                raise ValueError(f"menu diagnostic line {line_number} has negative window placement shift")
            window_placements[instance] = {"state": "verified", "verified": verified}
            continue

        if marker == "MENU_WINDOW_DISMISSED_BEFORE_ACTION":
            fields = parse_fields(parts[1:], {"instance"}, line_number, marker)
            instance = as_int(fields, "instance", line_number, marker)
            session = require_session(instance, line_number, marker)
            if not session["dismissed"] or session["dispatchBeforeAction"]:
                raise ValueError(f"menu diagnostic line {line_number} has unexpected/duplicate dispatch marker for Dialog instance {instance}")
            session["dispatchBeforeAction"] = True
            continue

        raise ValueError(f"menu diagnostic line {line_number} has unhandled marker {marker}")

    if not sessions and not opening_instances:
        raise ValueError("menu diagnostic layout marker is missing")
    for instance, session in sessions.items():
        geometry = session["geometry"]
        if geometry is None:
            raise ValueError(f"menu diagnostic geometry marker is missing for Dialog instance {instance}")
        if not geometry["passed"] and session["geometryInvalid"] is None:
            raise ValueError(f"menu diagnostic geometry-invalid marker is missing for Dialog instance {instance}")
        if geometry["passed"] and session["geometryInvalid"] is not None:
            raise ValueError(f"menu diagnostic geometry-invalid marker contradicts Dialog instance {instance}")

    active_sessions = [session for session in sessions.values() if not session["dismissed"]]
    if len(active_sessions) > 1:
        raise ValueError("menu diagnostic log has multiple active Dialog instances")
    active = active_sessions[0] if active_sessions else None
    expected_opening_unpublished = (
        expected_instance is not None
        and expected_instance in opening_instances
        and expected_instance not in sessions
    )
    if expected_instance is not None and (
        (active is None and not expected_opening_unpublished)
        or (active is not None and active["instance"] != expected_instance)
    ):
        actual = None if active is None else active["instance"]
        raise ValueError(f"menu diagnostic active Dialog instance mismatch expected={expected_instance} actual={actual}")
    active_result = None if active is None else {
        "instance": active["instance"],
        "scrollY": active["scrollY"],
        "maxScrollY": active["layout"]["maxScrollY"],
        "dockTopPx": active["layout"]["dockTopPx"],
        "scrollBottomPx": active["layout"]["scrollBottomPx"],
        "dockClearancePx": active["layout"]["dockClearancePx"],
        "dockClearanceRequiredPx": active["layout"]["dockClearanceRequiredPx"],
        "navigationInsetBottomPx": active["layout"]["navigationInsetBottomPx"],
        "geometryPassed": active["geometry"]["passed"],
    }
    return {
        "active": active_result, "classifiedCount": len(classified),
        "classifiedMarkers": tuple(classified), "sessions": sessions,
        "windowPlacements": window_placements,
    }



def _menu_scroll_marker_instance(line: str) -> tuple[str, int] | None:
    """Return the marker name and exact Dialog instance carried by one log line."""
    marker_match = re.search(r"(MENU_(?:SCROLL|WINDOW|LAYOUT)_[A-Z_]+)\|", line)
    if marker_match is None:
        return None
    instance_match = re.search(r"(?:\||^)instance=(-?\d+)(?:\||$)", line[marker_match.start():])
    if instance_match is None:
        return None
    return marker_match.group(1), int(instance_match.group(1))


def _menu_scroll_publication_window(
    log_text: str,
    expected_instance_id: int | str | None = None,
) -> str:
    """Scope a bounded marker buffer to the Dialog session being awaited.

    The live buffer is capped, so its head can be a truncated older session.
    Validating that history can reject a complete current publication (or a
    still-pending opening) for markers the harness itself evicted.  The exact
    expected session, from its latest opening marker onward, remains fully
    validated; markers after it (including a newer Dialog) stay in scope.
    """
    lines = log_text.splitlines()
    markers = [_menu_scroll_marker_instance(line) for line in lines]
    opening_indices = [
        index for index, marker in enumerate(markers)
        if marker is not None and marker[0] == "MENU_SCROLL_OPENING"
    ]
    if expected_instance_id is not None:
        expected_instance = int(expected_instance_id)
        expected_openings = [
            index for index in opening_indices
            if markers[index] is not None and markers[index][1] == expected_instance
        ]
        if expected_openings:
            return "\n".join(lines[expected_openings[-1]:])
        expected_markers = [
            index for index, marker in enumerate(markers)
            if marker is not None and marker[1] == expected_instance
        ]
        if expected_markers:
            return "\n".join(lines[expected_markers[0]:])
    if opening_indices:
        return "\n".join(lines[opening_indices[-1]:])
    return log_text


def observe_menu_scroll_marker_publication(
    log_text: str,
    expected_instance_id: int | str | None = None,
) -> dict:
    """Distinguish pending layout publication, an app failure, and a valid active Dialog."""
    if not isinstance(log_text, str):
        raise TypeError("menu diagnostic log must be text")
    expected_instance = (
        int(expected_instance_id) if expected_instance_id is not None else None
    )
    window_text = _menu_scroll_publication_window(log_text, expected_instance)
    expected_published = expected_instance is not None and any(
        marker is not None and marker[1] == expected_instance
        for marker in (_menu_scroll_marker_instance(line) for line in log_text.splitlines())
    )

    app_failures = []
    for line in window_text.splitlines():
        if "MENU_LAYOUT_OBSERVATION_FAILED|" not in line:
            continue
        instance_match = re.search(
            r"MENU_LAYOUT_OBSERVATION_FAILED\|reason=.*\|instance=(-?\d+)(?:\||$)", line
        )
        # Unscoped errors cannot safely be attributed to a different Dialog.
        if instance_match is None:
            return {"state": "app-failed", "failure": line.strip()}
        failure_instance = int(instance_match.group(1))
        if expected_instance_id is None or failure_instance == int(expected_instance_id):
            app_failures.append(line.strip())
    if app_failures:
        return {"state": "app-failed", "failure": app_failures[-1]}

    try:
        diagnostics = validate_marker_classification(window_text)
    except (TypeError, ValueError) as error:
        reason = str(error)
        if reason == "menu diagnostic layout marker is missing":
            return {"state": "pending", "reason": reason}
        missing_geometry = re.fullmatch(
            r"menu diagnostic geometry marker is missing for Dialog instance (-?\d+)",
            reason,
        )
        if missing_geometry is not None:
            partial_instance = int(missing_geometry.group(1))
            if expected_instance is None or expected_instance == partial_instance:
                return {"state": "pending", "reason": reason}
        if expected_instance is not None and not expected_published:
            # The snapshot already proves this Dialog exists; its markers
            # simply have not reached the stream yet.  That is pending
            # publication, never ready, and the caller's unchanged deadline
            # still fails closed if the exact instance never arrives.  An
            # older session's truncated/mismatched history must not turn
            # stream lag into a terminal classification error.
            return {
                "state": "pending",
                "reason": "expected Dialog instance not yet published",
            }
        offset_before_layout = re.fullmatch(
            r"menu diagnostic line \d+ MENU_SCROLL_OFFSET references unknown Dialog instance (-?\d+)",
            reason,
        )
        if (
            offset_before_layout is not None
            and expected_instance is not None
            and int(offset_before_layout.group(1)) == expected_instance
            and "MENU_SCROLL_OPENING|instance=" + str(expected_instance) in window_text
        ):
            # ScrollView can report an offset while entrance layout is
            # still settling, before the layout/geometry pair is logged.
            return {"state": "pending", "reason": "offset published before layout"}
        raise

    active = diagnostics["active"]
    if active is None:
        return {"state": "pending", "reason": "no active Dialog layout publication"}
    if expected_instance is not None and active["instance"] != expected_instance:
        if not expected_published:
            return {
                "state": "pending",
                "reason": "expected Dialog instance not yet published",
            }
        raise ValueError(
            "active Dialog instance mismatch "
            + f"expected={expected_instance} actual={active['instance']}"
        )
    return {"state": "ready", "diagnostics": diagnostics}



def pending_menu_layout_opening_instance(log_text: str) -> int | None:
    """Find one newly opened Dialog whose full layout+geometry publication is pending."""
    if not isinstance(log_text, str):
        raise TypeError("menu opening diagnostic log must be text")
    marker_pattern = re.compile(r"(?:MENU_SCROLL_[A-Z_]+|MENU_WINDOW_[A-Z_]+)\|")
    opening_instances: set[int] = set()
    layout_instances: set[int] = set()
    geometry_instances: set[int] = set()
    dismissed_instances: set[int] = set()

    for line_number, line in enumerate(log_text.splitlines(), 1):
        matches = list(marker_pattern.finditer(line))
        if not matches:
            continue
        if len(matches) != 1:
            if "MENU_SCROLL_OPENING|" in line:
                raise ValueError(
                    f"menu diagnostic line {line_number} has multiple markers during menu opening"
                )
            continue
        marker = matches[0].group(0)[:-1]
        parts = line[matches[0].start():].strip().split("|")
        fields = {}
        for part in parts[1:]:
            if "=" not in part:
                continue
            key, value = part.split("=", 1)
            if not key or key in fields:
                continue
            fields[key] = value

        if marker == "MENU_SCROLL_OPENING":
            if set(fields) != {"instance"}:
                raise ValueError(
                    f"menu diagnostic line {line_number} has malformed opening marker fields"
                )
            try:
                instance = int(fields["instance"])
            except (TypeError, ValueError) as error:
                raise ValueError(
                    f"menu diagnostic line {line_number} has invalid opening instance"
                ) from error
            if instance <= 0 or instance in opening_instances:
                raise ValueError(
                    f"menu diagnostic line {line_number} has an invalid/duplicate opening instance"
                )
            opening_instances.add(instance)
        elif marker == "MENU_SCROLL_STATE":
            event = fields.get("event")
            if event in ("layout", "dismissed"):
                try:
                    instance = int(fields["instance"])
                except (KeyError, TypeError, ValueError):
                    continue
                if instance > 0:
                    if event == "layout":
                        layout_instances.add(instance)
                    else:
                        dismissed_instances.add(instance)
        elif marker in ("MENU_SCROLL_GEOMETRY", "MENU_SCROLL_GEOMETRY_INVALID"):
            try:
                instance = int(fields["instance"])
            except (KeyError, TypeError, ValueError):
                continue
            if instance > 0:
                geometry_instances.add(instance)

    complete_instances = layout_instances & geometry_instances
    pending_instances = opening_instances - complete_instances - dismissed_instances
    if len(pending_instances) > 1:
        raise ValueError(
            "multiple active menu openings are awaiting layout publication: "
            + repr(sorted(pending_instances))
        )
    if not pending_instances:
        return None

    expected_instance = next(iter(pending_instances))
    publication = observe_menu_scroll_marker_publication(
        log_text, expected_instance_id=expected_instance
    )
    if publication["state"] == "app-failed":
        raise RuntimeError(
            "menu-scroll-app-layout-observation-failed: " + publication["failure"]
        )
    if publication["state"] not in ("pending", "ready"):
        raise RuntimeError(
            "menu opening publication state is invalid: " + repr(publication)
        )
    return expected_instance


def _run_menu_scroll_diagnostic_fixtures() -> None:
    """Positive and negative fixtures for all app-emitted menu marker events/instances."""
    layout = (
        "I/NQV-Menu: MENU_WINDOW_PLACEMENT_VERIFIED|instance=41|shiftUpPx=0|scrollBottomPx=2050|dockTopPx=2200|windowTopPx=100|windowBottomPx=1200\n"
        "I/NQV-Menu: MENU_SCROLL_STATE|event=layout|instance=41|scrollY=0|maxScrollY=500"
        "|viewportHeight=400|contentHeight=900|paddingLeft=40|dockTopPx=2200"
        "|scrollBottomPx=2050|dockClearancePx=150|dockClearanceRequiredPx=44|navigationInsetBottomPx=66"
    )
    geometry = (
        "I/NQV-Menu: MENU_SCROLL_GEOMETRY|windowHeight=1100|instance=41|sheetHeight=1000"
        "|scrollHeight=400|viewportHeight=400|contentHeight=900|scrollRange=500"
        "|bottomClearanceDp=32|shareExists=true|shareBottom=700|shareReachable=true"
        "|finalActionBottom=880|finalActionReachable=true|scrollBottomPx=2050"
        "|dockTopPx=2200|dockClearancePx=150|dockClearanceRequiredPx=44"
        "|navigationInsetBottomPx=66|passed=true"
    )
    offset = "I/NQV-Menu: MENU_SCROLL_OFFSET|instance=41|from=0|to=120|maxScrollY=500"
    active = validate_marker_classification("\n".join((layout, geometry, offset)), expected_instance_id=41)
    assert active["classifiedCount"] == 4
    assert active["classifiedMarkers"] == ("MENU_WINDOW_PLACEMENT_VERIFIED", "MENU_SCROLL_STATE", "MENU_SCROLL_GEOMETRY", "MENU_SCROLL_OFFSET")
    assert active["active"] == {
        "instance": 41, "scrollY": 120, "maxScrollY": 500, "dockTopPx": 2200,
        "scrollBottomPx": 2050, "dockClearancePx": 150,
        "dockClearanceRequiredPx": 44, "navigationInsetBottomPx": 66,
        "geometryPassed": True,
    }

    dismissed = "I/NQV-Menu: MENU_SCROLL_STATE|event=dismissed|instance=41"
    dispatch = "I/NQV-Menu: MENU_WINDOW_DISMISSED_BEFORE_ACTION|instance=41"
    closed = validate_marker_classification("\n".join((layout, geometry, offset, dismissed, dispatch)))
    assert closed["active"] is None and closed["classifiedCount"] == 6

    failed_geometry = (
        geometry.replace("|finalActionBottom=880", "|finalActionBottom=901")
        .replace("|finalActionReachable=true", "|finalActionReachable=false")
        .replace("|passed=true", "|passed=false")
    )
    invalid_geometry = (
        "E/NQV-Menu: MENU_SCROLL_GEOMETRY_INVALID|shareExists=true|instance=41"
        "|windowHeight=1100|sheetHeight=1000|scrollHeight=400|viewportHeight=400"
        "|contentHeight=900|scrollRange=500|bottomClearanceDp=32"
        "|shareBottom=700|shareReachable=true|finalActionBottom=901|finalActionReachable=false"
        "|scrollBottomPx=2050|dockTopPx=2200|dockClearancePx=150|dockClearanceRequiredPx=44|navigationInsetBottomPx=66"
    )
    failed = validate_marker_classification("\n".join((layout, failed_geometry, invalid_geometry)), 41)
    assert failed["active"]["geometryPassed"] is False

    missing_share_geometry = (
        geometry.replace("|shareExists=true", "|shareExists=false")
        .replace("|shareBottom=700", "|shareBottom=-1")
        .replace("|shareReachable=true", "|shareReachable=false")
        .replace("|passed=true", "|passed=false")
    )
    missing_share_marker = (
        "E/NQV-Menu: MENU_SCROLL_GEOMETRY_INVALID|shareExists=false|instance=41"
        "|windowHeight=1100|sheetHeight=1000|scrollHeight=400|viewportHeight=400"
        "|contentHeight=900|scrollRange=500|bottomClearanceDp=32"
        "|shareBottom=-1|shareReachable=false|finalActionBottom=880|finalActionReachable=true"
        "|scrollBottomPx=2050|dockTopPx=2200|dockClearancePx=150|dockClearanceRequiredPx=44|navigationInsetBottomPx=66"
    )
    missing_share = validate_marker_classification(
        "\n".join((layout, missing_share_geometry, missing_share_marker)), 41
    )
    assert missing_share["active"]["geometryPassed"] is False

    invalid_window_geometry = (
        geometry.replace("|windowHeight=1100", "|windowHeight=0")
        .replace("|passed=true", "|passed=false")
    )
    invalid_window_marker = (
        "E/NQV-Menu: MENU_SCROLL_GEOMETRY_INVALID|shareExists=true|instance=41"
        "|windowHeight=0|sheetHeight=1000|scrollHeight=400|viewportHeight=400"
        "|contentHeight=900|scrollRange=500|bottomClearanceDp=32"
        "|shareBottom=700|shareReachable=true|finalActionBottom=880|finalActionReachable=true"
        "|scrollBottomPx=2050|dockTopPx=2200|dockClearancePx=150|dockClearanceRequiredPx=44|navigationInsetBottomPx=66"
    )
    invalid_window = validate_marker_classification(
        "\n".join((layout, invalid_window_geometry, invalid_window_marker)), 41
    )
    assert invalid_window["active"]["geometryPassed"] is False

    # Overlap is an invalid geometry state, not permission to dispatch a swipe.
    for overlap_px in (1, 15):
        scroll_bottom = 2200 + overlap_px
        overlap_layout = (
            layout.replace("|scrollBottomPx=2050|dockClearancePx=150", "|scrollBottomPx=" + str(scroll_bottom) + "|dockClearancePx=" + str(-overlap_px))
            .replace("dockClearancePx=150", "dockClearancePx=" + str(-overlap_px))
        )
        overlap_geometry = (
            geometry.replace("scrollBottomPx=2050", "scrollBottomPx=" + str(scroll_bottom))
            .replace("dockClearancePx=150", "dockClearancePx=" + str(-overlap_px))
            .replace("|passed=true", "|passed=false")
        )
        if overlap_layout.count("MENU_WINDOW_PLACEMENT_VERIFIED|instance=41|shiftUpPx=0|scrollBottomPx=2050") != 1:
            raise AssertionError("overlap fixture must preserve its valid pre-layout Dialog placement proof")
        overlap_invalid = (
            "E/NQV-Menu: MENU_SCROLL_GEOMETRY_INVALID|shareExists=true|instance=41"
            "|windowHeight=1100|sheetHeight=1000|scrollHeight=400|viewportHeight=400"
            "|contentHeight=900|scrollRange=500|bottomClearanceDp=32"
            "|shareBottom=700|shareReachable=true|finalActionBottom=880|finalActionReachable=true"
            "|scrollBottomPx=" + str(scroll_bottom) + "|dockTopPx=2200"
            "|dockClearancePx=" + str(-overlap_px) + "|dockClearanceRequiredPx=44"
            "|navigationInsetBottomPx=66"
        )
        overlap_result = validate_marker_classification(
            "\n".join((overlap_layout, overlap_geometry, overlap_invalid)), 41
        )
        assert overlap_result["active"]["geometryPassed"] is False

    def reject(log, expected_reason, label, expected_instance_id=None):
        try:
            validate_marker_classification(log, expected_instance_id=expected_instance_id)
        except (TypeError, ValueError) as error:
            if expected_reason not in str(error):
                raise AssertionError(
                    f"{label} rejected for the wrong reason: expected={expected_reason!r} actual={str(error)!r}"
                ) from error
        else:
            raise AssertionError(label + " was accepted")

    reject(
        "\n".join((layout, geometry.replace("navigationInsetBottomPx=66", "navigationInsetBottomPx=96"))),
        "geometry does not match Dialog instance 41 layout",
        "navigation inset changed without matching dock screen coordinates",
    )

    opening_42 = "I/NQV-Menu: MENU_SCROLL_OPENING|instance=42"
    requested_42 = (
        "I/NQV-Menu: MENU_WINDOW_PLACEMENT_REQUESTED|instance=42|shiftUpPx=59"
        "|beforeScrollBottomPx=2129|dockTopPx=2114|beforeWindowTopPx=100"
        "|beforeWindowBottomPx=1200|nextHeightPx=1041|nextYOffsetPx=59"
    )
    verified_42 = (
        "I/NQV-Menu: MENU_WINDOW_PLACEMENT_VERIFIED|instance=42|shiftUpPx=59"
        "|scrollBottomPx=2070|dockTopPx=2114|windowTopPx=100|windowBottomPx=1141"
    )
    applied_placement = validate_marker_classification(
        "\n".join((opening_42, requested_42, verified_42))
    )
    assert applied_placement["windowPlacements"][42]["state"] == "verified"
    assert applied_placement["windowPlacements"][42]["verified"]["scrollBottomPx"] == 2070
    pending_placement = validate_marker_classification(
        "\n".join((opening_42, requested_42))
    )
    assert pending_placement["windowPlacements"][42]["state"] == "requested"
    aborted_placement = validate_marker_classification(
        "\n".join((
            opening_42, requested_42,
            "I/NQV-Menu: MENU_SCROLL_STATE|event=dismissed|instance=42",
        ))
    )
    assert aborted_placement["windowPlacements"][42]["state"] == "aborted"

    reject(
        "\n".join((opening_42, verified_42)),
        "has no preceding request",
        "positive-shift placement without request",
    )
    reject(
        "\n".join((opening_42, requested_42, verified_42.replace("windowBottomPx=1141", "windowBottomPx=1142"))),
        "does not match the requested Dialog geometry",
        "verified placement does not match requested window bounds",
    )
    reject(
        "\n".join((opening_42, requested_42, requested_42)),
        "invalid or duplicate Dialog window placement request",
        "duplicate window placement request",
    )
    reject(
        "\n".join((opening_42, requested_42, verified_42.replace("shiftUpPx=59", "shiftUpPx=0"))),
        "zero-shift window placement duplicates or follows a request",
        "zero-shift verification after requested shift",
    )

    reject("", "layout marker is missing", "missing layout marker")
    reject(layout, "geometry marker is missing", "missing geometry marker")
    layout_marker_lines = [
        line for line in layout.splitlines()
        if "MENU_SCROLL_STATE|event=layout|" in line
    ]
    if len(layout_marker_lines) != 1:
        raise AssertionError("duplicate-layout fixture requires one valid base layout marker")
    reject(
        "\n".join((layout, layout_marker_lines[0])) ,
        "duplicates layout",
        "duplicate layout marker",
    )
    reject(
        "\n".join((layout, geometry, offset.replace("instance=41", "instance=42"))),
        "unknown Dialog instance 42", "wrong offset instance",
    )
    reject(layout.replace("event=layout", "event=attached"), "unknown MENU_SCROLL_STATE event", "wrong event")
    reject(layout.replace("scrollY=0", "scrollY=501"), "invalid layout geometry", "scrollY beyond maxScrollY")
    reject(
        "\n".join((layout, geometry.replace("|windowHeight=1100", ""))),
        "fields mismatch missing=['windowHeight']",
        "missing windowHeight field",
    )
    reject(
        "\n".join((layout, geometry.replace("|windowHeight=1100", "|windowHeight=0"))),
        "geometry does not match Dialog instance 41 layout",
        "zero windowHeight",
    )
    reject(
        "\n".join((layout, geometry, geometry.replace("|instance=41", "|instance=41"))),
        "duplicates or follows dismissal",
        "duplicate geometry marker",
    )
    reject(
        "\n".join((layout, geometry.replace("|instance=41", "|instance=42"))),
        "unknown Dialog instance 42",
        "wrong geometry Dialog instance",
    )
    reject(
        "\n".join((layout, missing_share_geometry, missing_share_marker.replace("|shareExists=false", "|shareExists=true"))),
        "geometry-invalid marker disagrees with Dialog instance 41",
        "shareExists invalid marker mismatch",
    )
    reject(layout.replace("|instance=41", ""), "fields mismatch", "missing instance")
    reject(layout + " " + offset, "exactly one marker", "multiple markers on one line")
    reject(layout + "\nI/NQV-Menu: MENU_SCROLL_FUTURE|instance=41", "unknown marker", "unknown marker")
    reject("\n".join((layout, geometry, offset)), "expected=42 actual=41", "wrong expected instance", 42)
    reject(
        "\n".join((layout, geometry, dismissed, dispatch, offset)),
        "offset outside active Dialog instance", "offset after dismissal",
    )
    # Live #1595: overscroll bounce 277 -> -17 -> 0 is a bounded raw
    # excursion; the effective offset clamps and the chain must return.
    def offset_line(frm, to):
        return f"I/NQV-Menu: MENU_SCROLL_OFFSET|instance=41|from={frm}|to={to}|maxScrollY=500"
    bounce = validate_marker_classification(
        "\n".join((layout, geometry, offset_line(0, 277), offset_line(277, -17), offset_line(-17, 0))),
        expected_instance_id=41,
    )
    assert bounce["active"]["scrollY"] == 0
    bottom_bounce = validate_marker_classification(
        "\n".join((layout, geometry, offset_line(0, 500), offset_line(500, 540), offset_line(540, 500))),
        expected_instance_id=41,
    )
    assert bottom_bounce["active"]["scrollY"] == 500
    # Live #1599: offset 1232 -> 898 published twice consecutively, then
    # the chain continues from 898.  Exact consecutive replays (including
    # a triplicate and a duplicated overscroll leg) are idempotent.
    live_layout = (
        layout.replace("scrollY=0", "scrollY=1232")
        .replace("maxScrollY=500", "maxScrollY=1925")
        .replace("contentHeight=900", "contentHeight=2325")
    )
    live_geometry = (
        geometry.replace("contentHeight=900", "contentHeight=2325")
        .replace("scrollRange=500", "scrollRange=1925")
    )
    def live_offset_line(frm, to):
        return f"I/NQV-Menu: MENU_SCROLL_OFFSET|instance=41|from={frm}|to={to}|maxScrollY=1925"
    duplicate_live = validate_marker_classification(
        "\n".join((
            live_layout, live_geometry,
            live_offset_line(1232, 898), live_offset_line(1232, 898),
            live_offset_line(1232, 898), live_offset_line(898, 1000),
        )),
        expected_instance_id=41,
    )
    assert duplicate_live["active"]["scrollY"] == 1000
    duplicate_excursion = validate_marker_classification(
        "\n".join((
            layout, geometry, offset_line(0, 277), offset_line(277, -17),
            offset_line(277, -17), offset_line(-17, 0),
        )),
        expected_instance_id=41,
    )
    assert duplicate_excursion["active"]["scrollY"] == 0
    # Negative: only an exact consecutive replay is idempotent.  A repeat
    # after another offset, a repeat with a different maxScrollY, a no-op
    # offset, and a duplicate after dismissal all stay terminal.
    reject(
        "\n".join((
            layout, geometry, offset_line(0, 277), offset_line(277, 100),
            offset_line(0, 277),
        )),
        "offset sequence/range mismatch", "non-consecutive duplicate offset",
    )
    reject(
        "\n".join((
            layout, geometry, offset_line(0, 277),
            offset_line(0, 277).replace("maxScrollY=500", "maxScrollY=501"),
        )),
        "offset sequence/range mismatch", "duplicate offset with different maxScrollY",
    )
    reject(
        "\n".join((layout, geometry, offset_line(0, 0))),
        "offset sequence/range mismatch", "no-op offset",
    )
    reject(
        "\n".join((
            layout, geometry, offset_line(0, 277), dismissed, dispatch,
            offset_line(0, 277),
        )),
        "offset outside active Dialog instance", "duplicate offset after dismissal",
    )
    # Offset before geometry (entrance settling) chains; readiness still
    # requires the geometry marker.
    pre_geometry = observe_menu_scroll_marker_publication(
        "\n".join((layout, offset)), expected_instance_id=41
    )
    assert pre_geometry["state"] == "pending"
    reject(
        "\n".join((layout, geometry, offset_line(0, 277), offset_line(277, -401))),
        "offset sequence/range mismatch", "unbounded overscroll excursion",
    )
    reject(
        "\n".join((layout, geometry, offset_line(0, 277), offset_line(277, -17), offset_line(0, 10))),
        "offset sequence/range mismatch", "broken raw offset chain after overscroll",
    )
    reject(
        "\n".join((layout, geometry, offset_line(0, 277), offset_line(277, -17), dismissed, dispatch)),
        "during overscroll excursion", "dismissal during overscroll",
    )
    reject("\n".join((layout, geometry, dismissed, dismissed)), "duplicates dismissal", "duplicate dismissal")
    reject(
        "\n".join((layout, geometry, invalid_geometry)),
        "geometry-invalid marker", "contradictory geometry-invalid marker",
    )
    reject(
        "\n".join((layout, failed_geometry, invalid_geometry, invalid_geometry)),
        "unexpected, duplicate, or contradictory geometry-invalid marker",
        "duplicate geometry-invalid marker",
    )
    # Pending publication never passes; app failure applies only to its own Dialog.
    pending_publication = observe_menu_scroll_marker_publication("", expected_instance_id=41)
    assert pending_publication["state"] == "pending"

    app_layout_failure = (
        "E/NQV-Menu: MENU_LAYOUT_OBSERVATION_FAILED|reason=window-layout-deadline-exceeded"
        "|details=phase=initial-layout-or-correction;corrections=4;deadlineMs=1500|instance=41"
    )
    failed_publication = observe_menu_scroll_marker_publication(
        app_layout_failure, expected_instance_id=41
    )
    assert failed_publication == {"state": "app-failed", "failure": app_layout_failure}

    opening = "I/NQV-Menu: MENU_SCROLL_OPENING|instance=41"
    assert pending_menu_layout_opening_instance(opening) == 41
    assert pending_menu_layout_opening_instance(opening + "\n" + layout) == 41
    assert pending_menu_layout_opening_instance(
        "\n".join((opening, layout, geometry))
    ) is None
    early_dismissal = "I/NQV-Menu: MENU_SCROLL_STATE|event=dismissed|instance=41"
    early_closed = validate_marker_classification(
        "\n".join((opening, early_dismissal))
    )
    assert early_closed["active"] is None
    assert pending_menu_layout_opening_instance(
        "\n".join((opening, early_dismissal))
    ) is None
    try:
        pending_menu_layout_opening_instance("\n".join((opening, opening)))
    except ValueError as error:
        assert "duplicate opening" in str(error)
    else:
        raise AssertionError("duplicate menu opening markers were accepted")

    partial_publication = observe_menu_scroll_marker_publication(layout, expected_instance_id=41)
    assert partial_publication["state"] == "pending"
    noisy_history = "\n".join(
        f"I/OtherTag: unrelated WebView log row {index}" for index in range(1800)
    )
    noisy_ready = observe_menu_scroll_marker_publication(
        noisy_history + "\n" + "\n".join((layout, geometry, offset)),
        expected_instance_id=41,
    )
    assert noisy_ready["state"] == "ready"
    assert noisy_ready["diagnostics"]["active"]["instance"] == 41

    stale_failure = (
        "E/NQV-Menu: MENU_LAYOUT_OBSERVATION_FAILED|reason=old-dialog-failure|instance=42"
    )
    current_after_stale_failure = observe_menu_scroll_marker_publication(
        "\n".join((stale_failure, layout, geometry, offset)), expected_instance_id=41
    )
    assert current_after_stale_failure["state"] == "ready"

    # Stream lag: the snapshot proves instance 42 exists, but no marker for
    # it has reached the bounded stream yet.  That is pending (the caller's
    # unchanged deadline still fails closed), never ready from instance 41.
    lagging_publication = observe_menu_scroll_marker_publication(
        "\n".join((layout, geometry, offset)), expected_instance_id=42
    )
    assert lagging_publication == {
        "state": "pending",
        "reason": "expected Dialog instance not yet published",
    }

    # Transition: the new opening is published while the old Dialog's
    # dismissal is still in flight.  Scope to the new session: pending,
    # not an active-instance mismatch against the old Dialog.
    opening_42_line = "I/NQV-Menu: MENU_SCROLL_OPENING|instance=42"
    transition_publication = observe_menu_scroll_marker_publication(
        "\n".join((layout, geometry, offset, opening_42_line)),
        expected_instance_id=42,
    )
    assert transition_publication["state"] == "pending"

    # Bounded-buffer truncation: an older session fragment at the buffer
    # head must not reject the complete current session behind it.
    layout_42 = layout.replace("instance=41", "instance=42")
    geometry_42 = geometry.replace("instance=41", "instance=42")
    truncated_history_ready = observe_menu_scroll_marker_publication(
        "\n".join((geometry, offset, opening_42_line, layout_42, geometry_42)),
        expected_instance_id=42,
    )
    assert truncated_history_ready["state"] == "ready"
    assert truncated_history_ready["diagnostics"]["active"]["instance"] == 42

    # An offset can be reported while entrance layout is still settling,
    # before the layout/geometry pair: pending, never ready.
    offset_before_layout = observe_menu_scroll_marker_publication(
        "\n".join((
            opening_42_line,
            "I/NQV-Menu: MENU_SCROLL_OFFSET|instance=42|from=0|to=10|maxScrollY=500",
        )),
        expected_instance_id=42,
    )
    assert offset_before_layout == {
        "state": "pending", "reason": "offset published before layout",
    }

    # Negative: layout without verified placement for the exact expected
    # session remains a terminal classification error, not pending.
    layout_without_placement = "\n".join((
        opening_42_line,
        layout_42.splitlines()[-1],
    ))
    try:
        observe_menu_scroll_marker_publication(
            layout_without_placement, expected_instance_id=42
        )
    except ValueError as error:
        assert "layout precedes verified Dialog window placement" in str(error)
    else:
        raise AssertionError("layout without verified placement was accepted")

    if len(MENU_SCROLL_DIAGNOSTIC_PREFIXES) != 8:
        raise AssertionError("menu diagnostics must register exactly eight app-emitted prefixes")


def menu_scroll_gutter_x(
    bounds: tuple[int, int, int, int],
    content_left_px: int,
    screen_width_px: int,
    safe_inset_px: int,
) -> int:
    """Pick the center of the measured left gutter before the first clickable row."""
    left, top, right, bottom = _bounds(bounds, "menu ScrollView")
    if type(screen_width_px) is not int or screen_width_px <= 0:
        raise ValueError("menu display width must be a positive integer")
    if type(safe_inset_px) is not int or safe_inset_px < 1:
        raise ValueError("menu gutter safe inset must be a positive integer")
    if left < 0 or right > screen_width_px or right <= left:
        raise ValueError("menu gutter viewport is outside the measured display")
    if type(content_left_px) is not int or content_left_px <= left or content_left_px > right:
        raise ValueError("menu gutter has no measured action-row content boundary")
    safe_left = max(left, safe_inset_px)
    available = content_left_px - safe_left
    if available < max(48, safe_inset_px // 2):
        raise ValueError("menu left gutter is too narrow after display-safe and action-row bounds")
    x = safe_left + available // 2
    if not (safe_left <= x < content_left_px and x < right - 24):
        raise ValueError("menu gutter coordinate overlaps action content or scrollbar corridor")
    return x


def menu_scroll_viewport_clears_dock(
    bounds: tuple[int, int, int, int],
    dock_top_px: int,
    minimum_clearance_px: int,
) -> bool:
    """Require the measured menu viewport to end above the fixed dock's live top edge."""
    left, top, right, bottom = _bounds(bounds, "menu ScrollView")
    if type(dock_top_px) is not int or dock_top_px <= 0:
        raise ValueError("fixed dock top must be a positive measured screen coordinate")
    if type(minimum_clearance_px) is not int or minimum_clearance_px < 1:
        raise ValueError("menu/dock clearance must be a positive integer")
    return bottom <= dock_top_px - minimum_clearance_px


def menu_scroll_bottom_inset_padding_px(current_padding_px: int, additional_inset_px: int) -> int:
    """Mirror the app's overflow-safe addition to the sheet bottom padding."""
    if type(current_padding_px) is not int or current_padding_px < 0:
        raise ValueError("sheet bottom padding must be a non-negative integer")
    if type(additional_inset_px) is not int or additional_inset_px < 0:
        raise ValueError("additional ScrollView inset must be a non-negative integer")
    corrected = current_padding_px + additional_inset_px
    if corrected > 2_147_483_647:
        raise ValueError("corrected sheet bottom padding exceeds Int range")
    return corrected


def menu_scroll_bottom_inset_px(
    scroll_bottom_px: int,
    dock_top_px: int,
    minimum_clearance_px: int,
) -> int:
    """Compute the exact additional ScrollView inset from live screen coordinates."""
    for value, label in (
        (scroll_bottom_px, "ScrollView bottom"),
        (dock_top_px, "fixed dock top"),
        (minimum_clearance_px, "required dock clearance"),
    ):
        if type(value) is not int or value <= 0:
            raise ValueError("menu ScrollView inset " + label + " must be a positive integer")
    return max(0, scroll_bottom_px - dock_top_px + minimum_clearance_px)


def menu_scroll_inset_retry_allowed(correction_count: int, elapsed_ms: int) -> bool:
    """Bound layout corrections by the same fixed attempt/deadline limits as the app."""
    if type(correction_count) is not int or type(elapsed_ms) is not int:
        raise TypeError("menu layout correction count and elapsed time must be integers")
    return 0 <= correction_count < MENU_SCROLL_INSET_MAX_ATTEMPTS and 0 <= elapsed_ms < MENU_WINDOW_LAYOUT_DEADLINE_MS


def menu_scroll_inset_was_applied(
    before_scroll_bottom_px: int,
    after_scroll_bottom_px: int,
    before_dock_top_px: int,
    after_dock_top_px: int,
) -> bool:
    """Reject a post-only stale frame; accept only a moved ScrollView with a fixed dock."""
    values = (before_scroll_bottom_px, after_scroll_bottom_px, before_dock_top_px, after_dock_top_px)
    if any(type(value) is not int or value <= 0 for value in values):
        raise ValueError("menu layout screen coordinates must be positive integers")
    return after_scroll_bottom_px < before_scroll_bottom_px and after_dock_top_px == before_dock_top_px


def menu_scroll_inset_observation_pending(
    before_scroll_bottom_px: int,
    after_scroll_bottom_px: int,
    before_dock_top_px: int,
    after_dock_top_px: int,
    now_uptime_ms: int,
    deadline_uptime_ms: int,
) -> bool:
    """Only a fixed-dock, unchanged ScrollView frame may be re-observed before the original deadline."""
    coordinates = (
        before_scroll_bottom_px,
        after_scroll_bottom_px,
        before_dock_top_px,
        after_dock_top_px,
    )
    return (
        all(type(value) is int and value > 0 for value in coordinates)
        and type(now_uptime_ms) is int
        and now_uptime_ms >= 0
        and type(deadline_uptime_ms) is int
        and deadline_uptime_ms > now_uptime_ms
        and after_scroll_bottom_px == before_scroll_bottom_px
        and after_dock_top_px == before_dock_top_px
    )


def menu_scroll_center_x(bounds: tuple[int, int, int, int]) -> int:
    """Choose the center of the measured ScrollView, never its edge/scrollbar strip."""
    left, top, right, bottom = _bounds(bounds, "menu ScrollView")
    if right - left < 100 or bottom - top < 300:
        raise ValueError("menu ScrollView bounds are too small to scroll")
    x = left + (right - left) // 2
    safe_margin = max(24, (right - left) // 4)
    if not left + safe_margin <= x <= right - safe_margin:
        raise ValueError("menu scroll center escaped the safe interior corridor")
    return x


def menu_scroll_vertical_gesture(
    bounds: tuple[int, int, int, int],
    direction: int,
    screen_size: tuple[int, int],
    safe_inset_px: int,
) -> tuple[int, int]:
    """Return a vertical drag wholly inside the measured viewport and safe display area."""
    left, top, right, bottom = _bounds(bounds, "menu ScrollView")
    if not isinstance(screen_size, (tuple, list)) or len(screen_size) != 2:
        raise ValueError("screen size must contain width and height")
    screen_width, screen_height = screen_size
    if any(type(value) is not int or value <= 0 for value in screen_size):
        raise ValueError("screen dimensions must be positive integers")
    if type(direction) is not int or direction not in (-1, 1):
        raise ValueError("menu scroll direction must be -1 or 1")
    if type(safe_inset_px) is not int or safe_inset_px < 1:
        raise ValueError("safe display inset must be a positive integer")
    if (
        left < 0 or top < safe_inset_px
        or right > screen_width or bottom > screen_height - safe_inset_px
    ):
        raise ValueError("menu ScrollView escapes the safe display bounds")
    viewport_height = bottom - top
    if right - left < 100 or viewport_height < 300:
        raise ValueError("menu ScrollView has no usable gesture viewport")
    x = menu_scroll_center_x((left, top, right, bottom))
    if x < safe_inset_px or x > screen_width - safe_inset_px:
        raise ValueError("menu scroll center escapes the safe display corridor")
    inset = max(safe_inset_px, min(120, viewport_height // 6))
    if direction > 0:
        start_y, end_y = bottom - inset, top + inset
    else:
        start_y, end_y = top + inset, bottom - inset
    if (
        start_y < safe_inset_px or start_y > screen_height - safe_inset_px
        or end_y < safe_inset_px or end_y > screen_height - safe_inset_px
        or abs(start_y - end_y) < 300
    ):
        raise ValueError("menu gesture has no safe, useful vertical travel span")
    return start_y, end_y


def menu_action_target_center(
    candidates: list[dict],
    target: str,
    viewport_bounds: tuple[int, int, int, int],
    screen_size: tuple[int, int],
    safe_inset_px: int,
) -> tuple[int, int] | None:
    """Resolve one exact clickable target only when its fresh bounds fit the live viewport."""
    left, top, right, bottom = _bounds(viewport_bounds, "menu viewport")
    if not isinstance(screen_size, (tuple, list)) or len(screen_size) != 2:
        raise ValueError("screen size must contain width and height")
    screen_width, screen_height = screen_size
    if any(type(value) is not int or value <= 0 for value in screen_size):
        raise ValueError("screen dimensions must be positive integers")
    if type(safe_inset_px) is not int or safe_inset_px < 1:
        raise ValueError("safe display inset must be a positive integer")
    if (
        left < 0 or top < safe_inset_px
        or right > screen_width or bottom > screen_height - safe_inset_px
    ):
        raise ValueError("menu viewport escapes the safe display bounds")
    if not isinstance(target, str) or not target.strip():
        raise ValueError("menu target label must be non-empty")
    if not isinstance(candidates, list):
        raise TypeError("menu target candidates must be a list")

    accepted = []
    for candidate in candidates:
        if not isinstance(candidate, dict):
            raise TypeError("menu target candidate must be a mapping")
        if candidate.get("label", "").casefold() != target.casefold():
            continue
        if candidate.get("clickable") is not True or candidate.get("visible") is not True:
            continue
        try:
            x1, y1, x2, y2 = _bounds(candidate.get("bounds"), "menu target")
        except (TypeError, ValueError):
            continue
        if not (left <= x1 < x2 <= right and top <= y1 < y2 <= bottom):
            continue
        if not (
            0 <= x1 < x2 <= screen_width
            and 0 <= y1 < y2 <= screen_height
        ):
            continue
        center_x, center_y = (x1 + x2) // 2, (y1 + y2) // 2
        if not (
            safe_inset_px <= center_x <= screen_width - safe_inset_px
            and safe_inset_px <= center_y <= screen_height - safe_inset_px
        ):
            continue
        accepted.append((x1, y1, x2, y2))

    if not accepted:
        return None
    if len(accepted) != 1:
        raise ValueError(
            "ambiguous exact clickable menu target " + repr(target)
            + ": " + str(len(accepted)) + " fresh visible rows"
        )
    x1, y1, x2, y2 = accepted[0]
    return (x1 + x2) // 2, (y1 + y2) // 2


def menu_scroll_reset_progress_for_direction(
    no_progress_by_direction: dict[int, int],
    direction: int | None,
    signature_changed: bool,
) -> dict[int, int]:
    """Clear only the direction that moved; retain proof that the opposite edge was reached."""
    if not isinstance(no_progress_by_direction, dict) or set(no_progress_by_direction) != {-1, 1}:
        raise ValueError("no-progress state must track both scroll directions")
    if any(type(value) is not int or value < 0 for value in no_progress_by_direction.values()):
        raise ValueError("no-progress counters must be non-negative integers")
    if direction not in (None, -1, 1):
        raise ValueError("last swipe direction must be -1, 1, or None")
    if type(signature_changed) is not bool:
        raise TypeError("signature_changed must be a boolean")
    updated = dict(no_progress_by_direction)
    if signature_changed and direction is not None:
        updated[direction] = 0
    return updated


def menu_scroll_signature_changed(previous_signature: object, current_signature: object) -> bool:
    """Credit only a measured change after a prior viewport signature exists."""
    return previous_signature is not None and current_signature != previous_signature


def menu_scroll_next_direction(
    direction: int,
    no_progress_by_direction: dict[int, int],
    max_no_progress: int = 2,
) -> tuple[int | None, str]:
    """Retry one direction once, then inspect the opposite direction; stop only if both stall."""
    if direction not in (-1, 1):
        raise ValueError("menu scroll direction must be -1 or 1")
    if type(max_no_progress) is not int or max_no_progress < 1:
        raise ValueError("max_no_progress must be a positive integer")
    if not isinstance(no_progress_by_direction, dict):
        raise TypeError("no-progress state must be a direction-to-count mapping")
    if set(no_progress_by_direction) != {-1, 1}:
        raise ValueError("no-progress state must track both directions")
    counts = (no_progress_by_direction[-1], no_progress_by_direction[1])
    if any(type(value) is not int or value < 0 for value in counts):
        raise ValueError("no-progress counters must be non-negative integers")
    if counts[0] < max_no_progress or counts[1] < max_no_progress:
        if no_progress_by_direction[direction] < max_no_progress:
            return direction, "retry-current-direction"
        return -direction, "try-opposite-direction"
    return None, "no-progress-both-directions"


def run_fixtures() -> None:
    """Positive and fail-closed geometry fixtures shared by Android CI and Emulator UI."""
    validate_menu_scroll_contract_reasons()

    # Both inputs are intentionally different scales: absolute monotonic epoch
    # versus remaining seconds. The result must remain an absolute timestamp.
    monotonic_now = 1_000_000.0
    assert monotonic_deadline_from_remaining_budget(
        monotonic_now + 18.0, 240.0, monotonic_now
    ) == monotonic_now + 18.0
    assert monotonic_deadline_from_remaining_budget(
        monotonic_now + 300.0, 240.0, monotonic_now
    ) == monotonic_now + 240.0
    assert monotonic_deadline_from_remaining_budget(
        monotonic_now + 300.0, 0.0, monotonic_now
    ) == monotonic_now
    try:
        monotonic_deadline_from_remaining_budget(
            monotonic_now + 30.0, -0.01, monotonic_now
        )
    except ValueError:
        pass
    else:
        raise AssertionError("negative remaining time must be rejected")
    bounds = [38, 466, 1042, 2129]
    screen = (1080, 2400)
    safe = 72  # 24dp at the 480dpi emulator fixture scale
    x = menu_scroll_center_x(bounds)
    assert x == 540
    assert bounds[0] + 24 < x < bounds[2] - 24

    toward_bottom = menu_scroll_vertical_gesture(bounds, 1, screen, safe)
    toward_top = menu_scroll_vertical_gesture(bounds, -1, screen, safe)
    assert toward_bottom == (2009, 586)
    assert toward_top == (586, 2009)
    assert all(bounds[1] < y < bounds[3] for y in toward_bottom + toward_top)
    assert all(safe <= y <= screen[1] - safe for y in toward_bottom + toward_top)

    # First and last rows are reachable when their full, fresh bounds fit the viewport.
    assert menu_action_target_center(
        [{"label": "Tab mới", "bounds": (400, 470, 700, 530), "clickable": True, "visible": True}],
        "Tab mới", bounds, screen, safe,
    ) == (550, 500)
    # A row may span the sheet's padded width; its tap center, not every edge pixel,
    # must remain inside the system-safe corridor.
    assert menu_action_target_center(
        [{"label": "Cài đặt", "bounds": (42, 500, 1038, 560), "clickable": True, "visible": True}],
        "Cài đặt", bounds, screen, safe,
    ) == (540, 530)
    assert menu_action_target_center(
        [{"label": "Cập nhật danh sách chặn", "bounds": (300, 2050, 780, 2110), "clickable": True, "visible": True}],
        "Cập nhật danh sách chặn", bounds, screen, safe,
    ) == (540, 2080)

    # Stale/off-viewport bounds, hidden nodes, non-clickable text leaves, and dock-clipped
    # last rows must not turn into taps.
    assert menu_action_target_center(
        [{"label": "Cài đặt", "bounds": (400, 400, 700, 450), "clickable": True, "visible": True}],
        "Cài đặt", bounds, screen, safe,
    ) is None
    assert menu_action_target_center(
        [{"label": "Cài đặt", "bounds": (400, 2100, 700, 2160), "clickable": True, "visible": True}],
        "Cài đặt", bounds, screen, safe,
    ) is None
    assert menu_action_target_center(
        [{"label": "Cài đặt", "bounds": (400, 500, 700, 560), "clickable": False, "visible": True}],
        "Cài đặt", bounds, screen, safe,
    ) is None
    assert menu_action_target_center(
        [{"label": "Cài đặt", "bounds": (400, 500, 700, 560), "clickable": True, "visible": False}],
        "Cài đặt", bounds, screen, safe,
    ) is None
    try:
        menu_action_target_center(
            [
                {"label": "Dấu trang", "bounds": (300, 500, 500, 560), "clickable": True, "visible": True},
                {"label": "Dấu trang", "bounds": (520, 500, 720, 560), "clickable": True, "visible": True},
            ],
            "Dấu trang", bounds, screen, safe,
        )
    except ValueError as error:
        assert "ambiguous exact clickable menu target" in str(error)
    else:
        raise AssertionError("duplicate exact clickable menu rows must be rejected")

    # Safe-inset and viewport failures retain their own specific reasons.
    try:
        menu_scroll_vertical_gesture(bounds, 1, screen, 0)
    except ValueError as error:
        if str(error) != "safe display inset must be a positive integer":
            raise AssertionError("zero safe inset was rejected for the wrong reason: " + str(error)) from error
    else:
        raise AssertionError("zero safe inset must be rejected")

    def expect_geometry_rejection(invalid_bounds, expected_reason):
        try:
            menu_scroll_vertical_gesture(invalid_bounds, 1, screen, safe)
        except ValueError as error:
            if str(error) != expected_reason:
                raise AssertionError("menu viewport was rejected for the wrong reason: " + str(error)) from error
        else:
            raise AssertionError("unsafe menu viewport escaped its geometry contract")

    expect_geometry_rejection(
        [38, 466, 1042, 2420], "menu ScrollView escapes the safe display bounds"
    )
    expect_geometry_rejection(
        [38, 0, 1042, 600], "menu ScrollView escapes the safe display bounds"
    )
    expect_geometry_rejection(
        [38, 466, 1042, 700], "menu ScrollView has no usable gesture viewport"
    )
    expect_geometry_rejection(
        [10, 466, 110, 2129], "menu scroll center escapes the safe display corridor"
    )

    # Row/XML signatures alone never establish scroll progress.
    initial_signature = (("Trang chủ", 500, 620), tuple(bounds))
    moved_signature = (("Chia sẻ liên kết", 400, 520), tuple(bounds))
    assert menu_scroll_signature_changed(None, initial_signature) is False
    assert menu_scroll_signature_changed(initial_signature, initial_signature) is False
    assert menu_scroll_signature_changed(initial_signature, moved_signature) is True
    assert menu_scroll_offset_state(0, 1200) == (0, 1200)
    assert menu_scroll_offset_changed(None, (0, 1200)) is False
    assert menu_scroll_offset_changed((0, 1200), (0, 1200)) is False
    assert menu_scroll_offset_changed((0, 1200), (640, 1200)) is True
    assert menu_scroll_offset_changed((640, 1200), (0, 1200)) is True
    # A changed row signature with a stale scrollY is still no progress.
    assert menu_scroll_signature_changed(initial_signature, moved_signature) is True
    assert menu_scroll_offset_changed((640, 1200), (640, 1200)) is False
    assert menu_scroll_offset_changed((0, 0), (0, 0)) is False
    try:
        menu_scroll_offset_state(121, 120)
    except ValueError as error:
        assert "outside its measured maxScrollY range" in str(error)
    else:
        raise AssertionError("scrollY beyond maxScrollY must fail closed")
    try:
        menu_scroll_offset_changed((0, 1200), (10, 1300))
    except ValueError as error:
        assert "maxScrollY changed" in str(error)
    else:
        raise AssertionError("a changed maxScrollY cannot be counted as scroll progress")

    # Native 40dp left padding creates a real non-clickable gutter.
    gutter_x = menu_scroll_gutter_x(bounds, content_left_px=158, screen_width_px=1080, safe_inset_px=72)
    assert gutter_x == 115 and gutter_x < 158 and gutter_x > bounds[0]
    assert gutter_x < bounds[2] - 24  # not in the vertical scrollbar corridor
    try:
        menu_scroll_gutter_x(bounds, content_left_px=92, screen_width_px=1080, safe_inset_px=72)
    except ValueError as error:
        assert "too narrow" in str(error)
    else:
        raise AssertionError("gutter overlapping action rows must be rejected")

    # Python retry limits intentionally mirror MenuScrollLayoutPolicy.kt.
    assert MENU_SCROLL_INSET_MAX_ATTEMPTS == 4
    assert MENU_WINDOW_LAYOUT_DEADLINE_MS == 1_500
    # Exact runtime geometry: navigationInsetBottomPx=0, 15px overlap, and 44px required gap.
    assert menu_scroll_bottom_inset_px(2129, 2114, 44) == 59
    assert menu_scroll_bottom_inset_padding_px(28, 59) == 87
    assert menu_scroll_bottom_inset_padding_px(28, 0) == 28
    for invalid_padding in ((-1, 0), (28, -1), (2_147_483_647, 1)):
        try:
            menu_scroll_bottom_inset_padding_px(*invalid_padding)
        except ValueError:
            pass
        else:
            raise AssertionError("invalid measured sheet-padding correction must fail closed")
    assert not menu_scroll_viewport_clears_dock((38, 466, 1042, 2129), 2114, 44)
    assert menu_scroll_inset_retry_allowed(0, 0)
    assert menu_scroll_inset_retry_allowed(3, 1499)
    assert not menu_scroll_inset_retry_allowed(4, 0)
    assert not menu_scroll_inset_retry_allowed(1, 1500)
    assert menu_scroll_inset_was_applied(2129, 2070, 2114, 2114)
    assert not menu_scroll_inset_was_applied(2129, 2129, 2114, 2114)
    assert not menu_scroll_inset_was_applied(2129, 2070, 2114, 2113)
    # A first global-layout callback may precede the sheet padding change reaching the measured ScrollView.
    # Re-observe only identical ScrollView/dock coordinates, within the original deadline.
    assert menu_scroll_inset_observation_pending(2129, 2129, 2114, 2114, 1000, 1500)
    assert menu_scroll_inset_observation_pending(2129, 2129, 2114, 2114, 1499, 1500)
    assert not menu_scroll_inset_observation_pending(2129, 2129, 2114, 2114, 1500, 1500)
    assert not menu_scroll_inset_observation_pending(2129, 2070, 2114, 2114, 1000, 1500)
    assert not menu_scroll_inset_observation_pending(2129, 2130, 2114, 2114, 1000, 1500)
    assert not menu_scroll_inset_observation_pending(2129, 2129, 2114, 2113, 1000, 1500)
    assert not menu_scroll_inset_observation_pending(0, 0, 2114, 2114, 1000, 1500)
    assert not menu_scroll_inset_observation_pending(2129, 2129, 2114, 2114, -1, 1500)
    assert menu_scroll_bottom_inset_px(2129, 2180, 44) == 0
    assert menu_scroll_viewport_clears_dock((38, 466, 1042, 2129), 2180, 44)

    # The viewport must clear the dock; even a 1px or 15px overlap is invalid.
    assert menu_scroll_viewport_clears_dock(bounds, dock_top_px=2200, minimum_clearance_px=36)
    assert not menu_scroll_viewport_clears_dock(bounds, dock_top_px=2128, minimum_clearance_px=36)
    assert not menu_scroll_viewport_clears_dock(bounds, dock_top_px=2114, minimum_clearance_px=36)
    assert menu_scroll_bottom_inset_px(2115, 2114, 44) == 45
    assert menu_scroll_bottom_inset_px(2129, 2114, 44) == 59
    assert menu_scroll_bottom_inset_px(2129, 2144, 44) == 29
    assert menu_scroll_bottom_inset_px(2050, 2114, 44) == 0
    # A content-shorter-than-viewport menu is not allowed to claim scroll progress.
    short_range = menu_scroll_offset_state(0, 0)
    assert menu_scroll_offset_changed(short_range, short_range) is False
    # The same positive offset contract holds after mini-player and fullscreen transitions.
    for transition in ("miniplayer-returned-inline", "fullscreen-restored"):
        assert menu_scroll_offset_changed((0, 1200), (520, 1200)), transition
        assert menu_scroll_offset_changed((520, 1200), (0, 1200)), transition

    assert menu_scroll_next_direction(1, {-1: 0, 1: 0}) == (
        1, "retry-current-direction"
    )
    assert menu_scroll_next_direction(1, {-1: 0, 1: 1}) == (
        1, "retry-current-direction"
    )
    assert menu_scroll_next_direction(1, {-1: 0, 1: 2}) == (
        -1, "try-opposite-direction"
    )
    assert menu_scroll_next_direction(-1, {-1: 2, 1: 0}) == (
        1, "try-opposite-direction"
    )
    assert menu_scroll_next_direction(-1, {-1: 2, 1: 2}) == (
        None, "no-progress-both-directions"
    )
    # A successful reverse swipe clears only its own stagnation count. The
    # already-proven opposite edge remains latched until both ends are reached.
    after_reverse_movement = menu_scroll_reset_progress_for_direction(
        {-1: 0, 1: 2}, -1, True
    )
    assert after_reverse_movement == {-1: 0, 1: 2}
    after_reverse_edge = dict(after_reverse_movement)
    after_reverse_edge[-1] = 2
    assert menu_scroll_next_direction(-1, after_reverse_edge) == (
        None, "no-progress-both-directions"
    )
    assert menu_scroll_reset_progress_for_direction(
        {-1: 2, 1: 0}, -1, True
    ) == {-1: 0, 1: 0}
    assert menu_scroll_reset_progress_for_direction(
        {-1: 2, 1: 0}, None, True
    ) == {-1: 2, 1: 0}
    try:
        menu_scroll_center_x([38, 466, 1050])
    except ValueError:
        pass
    else:
        raise AssertionError("malformed menu bounds must be rejected")

    _run_menu_scroll_diagnostic_fixtures()
