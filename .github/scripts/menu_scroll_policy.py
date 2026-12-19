#!/usr/bin/env python3
"""Bounded gesture geometry and recovery policy for the native menu ScrollView."""
from __future__ import annotations


def menu_scroll_center_x(bounds: tuple[int, int, int, int]) -> int:
    """Choose the center of the measured ScrollView, never its edge/scrollbar strip."""
    if not isinstance(bounds, (tuple, list)) or len(bounds) != 4:
        raise ValueError("menu scroll bounds must contain left, top, right, bottom")
    if any(type(value) is not int for value in bounds):
        raise TypeError("menu scroll bounds must be integer coordinates")
    left, top, right, bottom = bounds
    if right - left < 100 or bottom <= top:
        raise ValueError("menu scroll bounds are too small or inverted")
    x = left + (right - left) // 2
    safe_margin = max(24, (right - left) // 4)
    if not left + safe_margin <= x <= right - safe_margin:
        raise ValueError("menu scroll center escaped the safe interior corridor")
    return x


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
    """Exact geometry and bounded-recovery fixtures for the #1107 menu failure."""
    bounds = [38, 466, 1042, 2129]
    x = menu_scroll_center_x(bounds)
    assert x == 540
    assert bounds[0] + 24 < x < bounds[2] - 24
    assert menu_scroll_center_x([0, 0, 100, 600]) == 50

    initial_signature = (("Trang chủ", 500, 620), bounds)
    moved_signature = (("Chia sẻ liên kết", 400, 520), bounds)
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
    try:
        menu_scroll_center_x([38, 466, 1050])
    except ValueError:
        pass
    else:
        raise AssertionError("malformed menu bounds must be rejected")
