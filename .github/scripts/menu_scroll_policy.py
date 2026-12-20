#!/usr/bin/env python3
"""Measured viewport, safe gesture, and bounded recovery policy for the native menu."""
from __future__ import annotations


def _bounds(values, label):
    if not isinstance(values, (tuple, list)) or len(values) != 4:
        raise ValueError(label + " bounds must contain left, top, right, bottom")
    if any(type(value) is not int for value in values):
        raise TypeError(label + " bounds must be integer coordinates")
    left, top, right, bottom = values
    if right <= left or bottom <= top:
        raise ValueError(label + " bounds are inverted or empty")
    return left, top, right, bottom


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

    # A viewport that overlaps the fixed dock or a system edge is not a gesture target.
    for invalid_bounds in (
        [38, 466, 1042, 2420],
        [38, 0, 1042, 600],
        [38, 466, 1042, 700],
        [10, 466, 110, 2129],
    ):
        try:
            menu_scroll_vertical_gesture(invalid_bounds, 1, screen, safe)
        except ValueError:
            pass
        else:
            raise AssertionError("unsafe, clipped, or too-short menu viewport must be rejected")

    # An unchanged measured viewport earns no progress; both edges terminate recovery.
    initial_signature = (("Trang chủ", 500, 620), tuple(bounds))
    moved_signature = (("Chia sẻ liên kết", 400, 520), tuple(bounds))
    assert menu_scroll_signature_changed(None, initial_signature) is False
    assert menu_scroll_signature_changed(initial_signature, initial_signature) is False
    assert menu_scroll_signature_changed(initial_signature, moved_signature) is True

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
