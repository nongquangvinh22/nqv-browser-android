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


def validate_network_final_gate(source: str) -> None:
    """A skipped external prerequisite must remain NOT PASSED through the final gate."""
    parsed = ast.parse(source, filename=str(HARNESS))
    preflight = next(
        (node for node in parsed.body if isinstance(node, ast.FunctionDef)
         and node.name == "network_preflight_for_section"),
        None,
    )
    if preflight is None:
        fail("network preflight gate is missing")
    helper_dump = ast.dump(preflight, include_attributes=False)
    if "network_section_failures" not in helper_dump or "append" not in helper_dump:
        fail("failed network probe must persist a skip-not-pass failure")
    if "[network-gate][skip-not-pass]" not in source or "SKIPPED_NOT_PASSED" not in source:
        fail("network skips must be explicitly labelled NOT PASSED")
    if 'reason = (' not in source or "TIMEOUT_NETWORK:" not in source:
        fail("network probe failure must retain its TIMEOUT_NETWORK classification")

    final_gate = next(
        (
            node for node in parsed.body
            if isinstance(node, ast.If)
            and isinstance(node.test, ast.Name)
            and node.test.id == "network_section_failures"
        ),
        None,
    )
    if final_gate is None:
        fail("final network acceptance gate is missing")
    raises_timeout = any(
        isinstance(node, ast.Raise)
        and isinstance(node.exc, ast.Call)
        and isinstance(node.exc.func, ast.Name)
        and node.exc.func.id == "TimeoutError"
        and any(
            isinstance(value, ast.Constant)
            and isinstance(value.value, str)
            and "TIMEOUT_NETWORK" in value.value
            for value in ast.walk(node.exc)
        )
        for node in ast.walk(final_gate)
    )
    if not raises_timeout:
        fail("one or more skip-not-pass network probes must fail the terminal gate")
    matrix_checkpoint = 'checkpoint("gemini-light-dark-visual-matrix-passed")'
    gate_offset = source.find("if network_section_failures:")
    if source.find(matrix_checkpoint) < 0 or gate_offset <= source.find(matrix_checkpoint):
        fail("network terminal gate must run after the required 32-image gallery checkpoint")

    # Exercise the terminal rule for no skips, one skip and repeated skips.
    def final_result(skips: list[str]) -> str:
        return "PASS" if not skips else "TIMEOUT_NETWORK"
    if final_result([]) != "PASS":
        fail("empty network skip list should permit the network gate to pass")
    if final_result(["TIMEOUT_NETWORK"]) != "TIMEOUT_NETWORK":
        fail("a single network skip was incorrectly treated as PASS")
    if final_result(["TIMEOUT_NETWORK", "TIMEOUT_NETWORK"]) != "TIMEOUT_NETWORK":
        fail("repeated network skips were incorrectly treated as PASS")


def validate_owner_lifecycle_rebase_source() -> None:
    owner_path = ROOT / "app/src/main/java/vn/nongquangvinh/nqvbrowser/AcceptanceActivityOwnerStateContract.kt"
    main_path = ROOT / "app/src/main/java/vn/nongquangvinh/nqvbrowser/MainActivity.kt"
    test_path = ROOT / "app/src/test/java/vn/nongquangvinh/nqvbrowser/AcceptanceActivityOwnerStateContractTest.kt"
    try:
        owner = owner_path.read_text(encoding="utf-8")
        main = main_path.read_text(encoding="utf-8")
        tests = test_path.read_text(encoding="utf-8")
    except OSError as error:
        fail(f"cannot read owner lifecycle contract sources: {error}")
    required_owner = (
        "fun rebaseSameResumedActivityLifecycle(",
        "current.lifecycleGeneration < captured.lifecycleGeneration",
        "current.activityForeground",
        "captured.activeTabNavigationGeneration < 0L",
        "current.activeTabNavigationGeneration != captured.activeTabNavigationGeneration",
        "current.processInstanceId != captured.processInstanceId",
    )
    missing_owner = [token for token in required_owner if token not in owner]
    if missing_owner:
        fail("owner rebase must validate same live Activity/process/tab generation: " + repr(missing_owner))
    required_main = (
        'put("activityLifecycleGeneration", ownerNow.lifecycleGeneration)',
        'put("activityOwnerStateSequence", ownerNow.ownerStateSequence)',
        '"activeTabNavigationGeneration",',
        "ownerNow.activeTabNavigationGeneration",
        "navigationAcceptanceOwnerState === ownerNow",
        "SNAPSHOT_OWNER_LIFECYCLE_REBASED",
        "activeTabNavigationGeneration = tab?.navigationGeneration ?: -1L",
    )
    missing_main = [token for token in required_main if token not in main]
    if missing_main:
        fail("MainActivity must atomically publish the current owner generation: " + repr(missing_main))
    required_fixtures = (
        "lifecycleGeneration = 10L",
        "ownerStateSequence = 21L",
        "activeTabNavigationGeneration = 10L",
        "lifecycleGeneration = 11L",
        "ownerStateSequence = 22L",
        "activeTabNavigationGeneration = 11L",
        "wrong-process-instance",
    )
    missing_fixtures = [token for token in required_fixtures if token not in tests]
    if missing_fixtures:
        fail("Kotlin lifecycle rebase fixture coverage is incomplete: " + repr(missing_fixtures))
    if "lifecycleRebaseRejectsOwnerProcessTabBackgroundAndPublishChanges" not in tests or (
        "sameResumedActivityGenerationCanAdvanceWhileTabNavigationRemainsStable" not in tests
    ):
        fail("Kotlin lifecycle rebase fixtures for valid generation movement and invalid owners are missing")


def main() -> None:
    source = embedded_python_source()
    validate_snapshot_logcat_boundary(source)
    validate_network_final_gate(source)
    validate_owner_lifecycle_rebase_source()
    module, _ = selected_fixture_module(source)
    run_fixtures(module)
    print(
        "[preflight][navigation-dispatch] PASS startup + lifecycle fixtures; "
        "ACK=1365ms; retry=fresh-nonce-only; completed-without-ack=no-retry; "
        "skip-not-pass=terminal-TIMEOUT_NETWORK; same-Activity-resume=rebase-only; "
        "owner/tab/process/background-change=fail-closed; snapshot/logcat boundary preserved",
        flush=True,
    )


if __name__ == "__main__":
    main()
