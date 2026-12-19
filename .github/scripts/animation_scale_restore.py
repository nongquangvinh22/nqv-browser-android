#!/usr/bin/env python3
"""Strict single-value parser and no-device fixtures for Android animation settings."""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_VALID_VALUE = re.compile(r"(?:null|[0-9]+(?:\.[0-9]+)?)\Z")


def parse_setting_output(stdout: str, stderr: str = "") -> str:
    """Parse stdout only; ADB recovery diagnostics belong exclusively on stderr."""
    del stderr
    lines = stdout.splitlines()
    if len(lines) != 1:
        raise ValueError("expected exactly one settings value line")
    value = lines[0].strip()
    if not _VALID_VALUE.fullmatch(value):
        raise ValueError("settings output is not one numeric value or null")
    return value


def run_self_tests() -> None:
    probe = "[adb-recovery] probe=start-server rc=0 output="
    cases = (
        ("numeric with independent probe diagnostics", "1.0\n", probe, "1.0"),
        ("default/null with independent probe diagnostics", "null\n", probe, "null"),
        ("integer numeric value", "0\n", "", "0"),
    )
    for label, stdout, stderr, expected in cases:
        actual = parse_setting_output(stdout, stderr)
        if actual != expected:
            raise SystemExit(f"animation-scale fixture {label!r} expected {expected!r}, received {actual!r}")

    invalid = (
        "[adb-recovery] probe=start-server rc=0 output=\n1.0\n",
        "1.0\n[adb-recovery] probe=get-state-before rc=0 output=device\n",
        "1.0\nnull\n",
        "not-a-setting\n",
        "",
        "1.0 extra\n",
    )
    for output in invalid:
        try:
            parse_setting_output(output)
        except ValueError:
            continue
        raise SystemExit(f"animation-scale parser accepted invalid stdout: {output!r}")

    shell_path = ROOT / ".github/scripts/verify-emulator-ui.sh"
    shell = shell_path.read_text(encoding="utf-8")
    required_shell = (
        'read_animation_scale_setting() {',
        'raw="$(adb shell settings get global "$key")" || return $?',
        'python3 .github/scripts/animation_scale_restore.py --parse-stdin',
        'if actual="$(read_animation_scale_setting "$key")"; then',
        'ANIMATION_WINDOW_ORIGINAL="$(read_animation_scale_setting window_animation_scale)"',
        'ANIMATION_TRANSITION_ORIGINAL="$(read_animation_scale_setting transition_animation_scale)"',
        'ANIMATION_ANIMATOR_ORIGINAL="$(read_animation_scale_setting animator_duration_scale)"',
    )
    missing = [token for token in required_shell if token not in shell]
    if missing:
        raise SystemExit("animation-scale shell integration is incomplete: " + repr(missing))
    if 'actual="$(adb shell settings get global "$key" 2>&1)"' in shell:
        raise SystemExit("animation-scale restore still merges ADB diagnostic stderr into the value")
    print(
        "[animation-scale-parser] PASS isolated stdout: probe+1.0, probe+null and integer "
        "fixtures pass; merged diagnostics, multiple values, empty and malformed values fail"
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--parse-stdin", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        run_self_tests()
        return
    if args.parse_stdin:
        try:
            value = parse_setting_output(sys.stdin.read())
        except ValueError as error:
            print("[animation-scale] invalid settings output: " + str(error), file=sys.stderr)
            raise SystemExit(1) from error
        print(value)
        return
    parser.error("choose --self-test or --parse-stdin")


if __name__ == "__main__":
    main()
