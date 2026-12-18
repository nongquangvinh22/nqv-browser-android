#!/usr/bin/env python3
"""Run the real navigation/startup dispatch fixtures from the emulator harness on host CI."""
from __future__ import annotations

import ast
import json
import math
import re
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HARNESS = ROOT / ".github" / "scripts" / "verify-emulator-ui.sh"
PYTHON_LAUNCH = "PYTHONUNBUFFERED=1 python3 -u - <<'PY'"

ASSIGNMENTS = {
    "_NAVIGATION_BROADCAST_NONCES_SENT",
    "_NAVIGATION_RECEIVER_ENTRY_DEADLINE_SECONDS",
    "_NAVIGATION_BROADCAST_COMMAND_TIMEOUT_SECONDS",
    "_NAVIGATION_DISPATCH_OWNER_RESERVE_SECONDS",
    "_NAVIGATION_RETRY_MIN_COMMAND_SECONDS",
    "_NAVIGATION_MAIN_LOOPER_START_WATCHDOG_SECONDS",
    "_NAVIGATION_QUEUED_PROGRESS_TAIL_SECONDS",
}
CLASSES = {"BoundedAdbCommandTimeout", "DuplicateNavigationBroadcastNonce"}
FUNCTIONS = {
    "_navigation_request_id_from_args",
    "_parse_broadcast_result",
    "_run_navigation_broadcast_once",
    "_classify_navigation_dispatch_observation",
    "_navigation_broadcast_command_timeout_seconds",
    "_navigation_dispatch_observation_flags",
    "_navigation_dispatch_retry_allowed",
    "_navigation_dispatch_failure_class",
    "_queued_main_looper_start_deadline_seconds",
    "_test_navigation_main_looper_watchdog_observation_fixtures",
    "_test_navigation_dispatch_timeout_recovery_fixtures",
}


def fail(message: str) -> None:
    raise SystemExit("NAVIGATION DISPATCH PREFLIGHT FAILED: " + message)


def embedded_python_source() -> str:
    try:
        text = HARNESS.read_text(encoding="utf-8")
    except OSError as error:
        fail(f"cannot read emulator harness: {error}")
    marker = PYTHON_LAUNCH + "\n"
    if text.count(marker) != 1:
        fail("expected exactly one main Python harness heredoc")
    payload_start = text.index(marker) + len(marker)
    remainder = text[payload_start:]
    payload_lines = remainder.splitlines(keepends=True)
    end_index = next(
        (index for index, line in enumerate(payload_lines) if line.rstrip("\r\n") == "PY"),
        None,
    )
    if end_index is None:
        fail("main Python harness heredoc terminator is missing")
    return "".join(payload_lines[:end_index])


def selected_fixture_module(source: str) -> tuple[ast.Module, int]:
    try:
        parsed = ast.parse(source, filename=str(HARNESS))
    except SyntaxError as error:
        fail(f"main harness Python is not parseable: {error}")

    top_level_functions = {
        node.name: node
        for node in parsed.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    top_level_classes = {
        node.name: node
        for node in parsed.body
        if isinstance(node, ast.ClassDef)
    }
    missing = sorted(
        (FUNCTIONS - set(top_level_functions))
        | (CLASSES - set(top_level_classes))
    )
    if missing:
        fail("required top-level dispatch/startup definitions missing: " + repr(missing))

    parser_line = top_level_functions["_parse_broadcast_result"].lineno
    runner_line = top_level_functions["_run_navigation_broadcast_once"].lineno
    retry_fixture_line = top_level_functions["_test_navigation_dispatch_timeout_recovery_fixtures"].lineno
    retry_call_lines = [
        node.lineno
        for node in parsed.body
        if isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Name)
        and node.value.func.id == "_test_navigation_dispatch_timeout_recovery_fixtures"
    ]
    if len(retry_call_lines) != 1:
        fail("expected exactly one eager navigation dispatch retry fixture call")
    if not (parser_line < runner_line < retry_fixture_line < retry_call_lines[0]):
        fail(
            "broadcast result parser must be defined before the runner and eager retry fixture; "
            f"parser={parser_line}, runner={runner_line}, fixture={retry_fixture_line}, "
            f"call={retry_call_lines[0]}"
        )

    selected = []
    for node in parsed.body:
        if isinstance(node, ast.ClassDef) and node.name in CLASSES:
            selected.append(node)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in FUNCTIONS:
            selected.append(node)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            assigned = {
                target.id
                for target in targets
                if isinstance(target, ast.Name)
            }
            if assigned & ASSIGNMENTS:
                selected.append(node)

    selected_names = {
        node.name if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
        else target.id
        for node in selected
        for target in (
            node.targets if isinstance(node, ast.Assign)
            else [node.target] if isinstance(node, ast.AnnAssign)
            else [ast.Name(id=node.name)]
        )
        if isinstance(target, ast.Name)
    }
    required_bindings = FUNCTIONS | CLASSES | ASSIGNMENTS
    missing_bindings = sorted(required_bindings - selected_names)
    if missing_bindings:
        fail("fixture extraction omitted required definitions: " + repr(missing_bindings))

    # Preserve exact source order so the test exercises the same forward-reference
    # constraints as the production harness, rather than a hand-reordered mock.
    selected.sort(key=lambda node: node.lineno)
    return ast.Module(body=selected, type_ignores=[]), retry_call_lines[0]


def run_fixtures(module: ast.Module) -> None:
    with tempfile.TemporaryDirectory(prefix="nqv-navigation-dispatch-") as temporary:
        namespace = {
            "__builtins__": __builtins__,
            "__name__": "__nqv_navigation_dispatch_preflight__",
            "json": json,
            "math": math,
            "re": re,
            "time": time,
            "out": Path(temporary),
            # The ACK/retry fixture injects a deterministic runner; real ADB must
            # never be reached from this host-only preflight.
            "bounded_adb_command": lambda *args, **kwargs: fail(
                "fixture unexpectedly attempted a real ADB command"
            ),
        }
        try:
            exec(compile(module, str(HARNESS), "exec"), namespace, namespace)
            namespace["_test_navigation_main_looper_watchdog_observation_fixtures"]()
            namespace["_test_navigation_dispatch_timeout_recovery_fixtures"]()
        except SystemExit:
            raise
        except Exception as error:
            fail(f"production navigation dispatch fixture raised {type(error).__name__}: {error}")


def validate_snapshot_logcat_boundary(source: str) -> None:
    parsed = ast.parse(source, filename=str(HARNESS))
    top_level = {
        node.name: node
        for node in parsed.body
        if isinstance(node, ast.FunctionDef)
    }
    if "capture_navigation_dispatch_postmortem" not in top_level:
        fail("postmortem/logcat collector is not a top-level helper")
    for name in ("request_app_navigation_snapshot", "visual_application_ui_tree_snapshot"):
        function = top_level.get(name)
        if function is None:
            fail(f"missing {name} definition")
        if any(
            isinstance(node, ast.Constant) and node.value == "logcat"
            for node in ast.walk(function)
        ):
            fail(f"{name} must not execute logcat; it must read the nonce-bound cache only")


def main() -> None:
    source = embedded_python_source()
    validate_snapshot_logcat_boundary(source)
    module, _ = selected_fixture_module(source)
    run_fixtures(module)
    print(
        "[preflight][navigation-dispatch] PASS startup + retry fixtures; "
        "ACK=1365ms; retry=fresh-nonce-only; sidecar-missing=confirmed-only; "
        "unknown-observation=no-retry; publish-failure=FAIL_APP_NAVIGATION_PUBLISH; "
        "snapshot/logcat boundary preserved",
        flush=True,
    )


if __name__ == "__main__":
    main()
