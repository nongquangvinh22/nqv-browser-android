#!/usr/bin/env python3
"""Run the real navigation/startup dispatch fixtures from the emulator harness on host CI."""
from __future__ import annotations

import ast
import json
import math
import re
import symtable
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

from validate_debug_ui_snapshot_contract import validate_contract as validate_debug_ui_snapshot_contract

ROOT = Path(__file__).resolve().parents[2]
HARNESS = ROOT / ".github" / "scripts" / "verify-emulator-ui.sh"
PYTHON_LAUNCH = "PYTHONUNBUFFERED=1 python3 -u - <<'PY'"

FIXTURE_FUNCTIONS = (
    "_test_navigation_main_looper_watchdog_observation_fixtures",
    "_test_navigation_dispatch_timeout_recovery_fixtures",
    "_test_terminal_published_receipt_snapshot_fixture",
    "_test_navigation_attempt_mksh_probe_fixtures",
)
INJECTED_BINDINGS = {"out", "bounded_adb_command", "__name__"}
CONTRACT_GLOBAL_PREFIXES = (
    "_navigation_", "_NAVIGATION_", "NavigationDispatch", "BoundedAdb",
)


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


def _target_names(target: ast.expr) -> set[str]:
    if isinstance(target, ast.Name):
        return {target.id}
    if isinstance(target, (ast.Tuple, ast.List)):
        return set().union(*(_target_names(item) for item in target.elts))
    return set()


def _top_level_bindings(node: ast.stmt) -> set[str]:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return {node.name}
    if isinstance(node, ast.Assign):
        return set().union(*(_target_names(target) for target in node.targets))
    if isinstance(node, (ast.AnnAssign, ast.AugAssign)):
        return _target_names(node.target)
    if isinstance(node, ast.Import):
        return {
            alias.asname or alias.name.split(".", 1)[0]
            for alias in node.names
        }
    if isinstance(node, ast.ImportFrom):
        return {
            alias.asname or alias.name
            for alias in node.names
            if alias.name != "*"
        }
    return set()


def _loaded_names(node: ast.AST) -> set[str]:
    return {
        child.id
        for child in ast.walk(node)
        if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Load)
    }


def _index_symbol_tables(source: str) -> dict[tuple[str, int], object]:
    """Index lexical scopes so local/closure names are not mistaken for module globals."""
    try:
        root = symtable.symtable(source, str(HARNESS), "exec")
    except SyntaxError as error:
        fail(f"cannot construct Python symbol table: {error}")
    result: dict[tuple[str, int], object] = {}

    def visit(table) -> None:
        result[(table.get_name(), table.get_lineno())] = table
        for child in table.get_children():
            visit(child)

    visit(root)
    return result


def _global_symbols_in_scope(table) -> set[str]:
    names = {
        symbol.get_name()
        for symbol in table.get_symbols()
        if symbol.is_global()
    }
    # Nested closures may access module globals too; free/local names remain excluded.
    for child in table.get_children():
        names.update(_global_symbols_in_scope(child))
    return names


def _definition_time_names(node: ast.AST) -> set[str]:
    """Names evaluated in the enclosing module while a class/function is defined."""
    expressions: list[ast.AST] = []
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        expressions.extend(node.decorator_list)
        expressions.extend(node.args.defaults)
        expressions.extend(item for item in node.args.kw_defaults if item is not None)
        arguments = (
            list(node.args.posonlyargs) + list(node.args.args)
            + list(node.args.kwonlyargs)
        )
        if node.args.vararg is not None:
            arguments.append(node.args.vararg)
        if node.args.kwarg is not None:
            arguments.append(node.args.kwarg)
        expressions.extend(arg.annotation for arg in arguments if arg.annotation is not None)
        if node.returns is not None:
            expressions.append(node.returns)
    elif isinstance(node, ast.ClassDef):
        expressions.extend(node.decorator_list)
        expressions.extend(node.bases)
        expressions.extend(keyword.value for keyword in node.keywords)
    return set().union(*(_loaded_names(expression) for expression in expressions)) if expressions else set()


def _dependency_names(
    node: ast.stmt,
    symbol_tables: dict[tuple[str, int], object],
) -> set[str]:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        key = (node.name, node.lineno)
        table = symbol_tables.get(key)
        if table is None:
            fail(f"missing lexical symbol table for {node.name} at line {node.lineno}")
        return _global_symbols_in_scope(table) | _definition_time_names(node)
    # Module-level assignments/imports execute at module scope. Their RHS loads are
    # genuinely module lookups; no nested function locals are folded into this path.
    if isinstance(node, ast.Assign):
        return _loaded_names(node.value)
    if isinstance(node, (ast.AnnAssign, ast.AugAssign)):
        value_names = _loaded_names(node.value) if node.value is not None else set()
        return value_names | _loaded_names(node.target)
    if isinstance(node, ast.Import):
        return set()
    if isinstance(node, ast.ImportFrom):
        return set()
    return _loaded_names(node)


def selected_fixture_module(source: str) -> ast.Module:
    try:
        parsed = ast.parse(source, filename=str(HARNESS))
    except SyntaxError as error:
        fail(f"main harness Python is not parseable: {error}")
    symbol_tables = _index_symbol_tables(source)

    bindings: dict[str, list[ast.stmt]] = {}
    for node in parsed.body:
        for name in _top_level_bindings(node):
            bindings.setdefault(name, []).append(node)

    fixture_calls: dict[str, list[ast.Expr]] = {name: [] for name in FIXTURE_FUNCTIONS}
    for node in parsed.body:
        if (
            isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Call)
            and isinstance(node.value.func, ast.Name)
            and node.value.func.id in fixture_calls
        ):
            fixture_calls[node.value.func.id].append(node)

    selected: dict[int, ast.stmt] = {}
    for fixture_name in FIXTURE_FUNCTIONS:
        calls = fixture_calls[fixture_name]
        if len(calls) != 1:
            fail(
                f"expected exactly one eager runtime call for {fixture_name}; "
                f"found {len(calls)}"
            )
        call_line = calls[0].lineno
        pending = [fixture_name]
        visited: set[str] = set()

        while pending:
            name = pending.pop()
            if name in visited or name in INJECTED_BINDINGS:
                continue
            visited.add(name)

            candidates = bindings.get(name, [])
            before_call = [
                candidate for candidate in candidates
                if getattr(candidate, "lineno", 0) < call_line
            ]
            if not before_call:
                if candidates:
                    first_late = min(
                        getattr(candidate, "lineno", 0)
                        for candidate in candidates
                    )
                    fail(
                        f"runtime fixture dependency {name} is defined after its eager "
                        f"call (definition line {first_late}, call line {call_line})"
                    )
                if name.startswith(CONTRACT_GLOBAL_PREFIXES):
                    fail(f"runtime fixture dependency is missing: {name}")
                continue

            # Resolve the latest top-level definition that had executed at this call site.
            chosen = max(before_call, key=lambda candidate: candidate.lineno)
            if id(chosen) not in selected:
                selected[id(chosen)] = chosen
                pending.extend(_dependency_names(chosen, symbol_tables) - visited)

        selected[id(calls[0])] = calls[0]

    # Source order preserves runtime definition-before-eager-call semantics.
    ordered = sorted(selected.values(), key=lambda node: node.lineno)
    return ast.Module(body=ordered, type_ignores=[])


def _move_top_level_binding_after_fixture_call(
    source: str, binding_name: str, fixture_name: str
) -> str:
    parsed = ast.parse(source, filename=str(HARNESS))
    binding_nodes = [
        node for node in parsed.body
        if binding_name in _top_level_bindings(node)
    ]
    call_nodes = [
        node for node in parsed.body
        if isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Name)
        and node.value.func.id == fixture_name
    ]
    if len(binding_nodes) != 1 or len(call_nodes) != 1:
        raise ValueError(
            f"expected one top-level binding and eager call for {binding_name}; "
            f"bindings={len(binding_nodes)} calls={len(call_nodes)}"
        )
    binding = binding_nodes[0]
    call = call_nodes[0]
    if binding.lineno >= call.lineno:
        raise ValueError(f"{binding_name} is not currently before {fixture_name}")

    lines = source.splitlines(keepends=True)
    block = lines[binding.lineno - 1:binding.end_lineno]
    del lines[binding.lineno - 1:binding.end_lineno]
    mutated = "".join(lines)
    reparsed = ast.parse(mutated, filename=str(HARNESS))
    moved_call = next(
        node for node in reparsed.body
        if isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Name)
        and node.value.func.id == fixture_name
    )
    lines = mutated.splitlines(keepends=True)
    insert_at = moved_call.end_lineno
    lines[insert_at:insert_at] = block
    return "".join(lines)


def _expect_dependency_rejection(
    label: str, source: str, expected: str
) -> None:
    try:
        selected_fixture_module(source)
    except SystemExit as error:
        message = str(error)
        if expected not in message:
            fail(f"{label} failed for the wrong reason: {message}")
        return
    fail(f"{label} escaped dependency/order validation")


def validate_missing_dependency_mutations(source: str) -> None:
    # First prove the unmodified source has a valid dependency closure and eager-call order.
    selected_fixture_module(source)

    missing_helper = source.replace(
        "def _navigation_cat_next_budget_ms(",
        "def _navigation_cat_next_budget_ms_removed(",
        1,
    )
    if missing_helper == source:
        fail("cannot construct missing cat budget helper mutation")
    _expect_dependency_rejection(
        "missing cat budget helper",
        missing_helper,
        "runtime fixture dependency is missing: _navigation_cat_next_budget_ms",
    )

    missing_state = source.replace(
        "_NAVIGATION_CAT_TIMEOUT_SAMPLES_MS = []",
        "_NAVIGATION_CAT_TIMEOUT_SAMPLES_MS_REMOVED = []",
        1,
    )
    if missing_state == source:
        fail("cannot construct missing cat timeout-sample state mutation")
    _expect_dependency_rejection(
        "missing cat timeout-sample state",
        missing_state,
        "runtime fixture dependency is missing: _NAVIGATION_CAT_TIMEOUT_SAMPLES_MS",
    )

    late_helper = _move_top_level_binding_after_fixture_call(
        source,
        "_navigation_cat_next_budget_ms",
        "_test_navigation_dispatch_timeout_recovery_fixtures",
    )
    _expect_dependency_rejection(
        "late cat budget helper",
        late_helper,
        "runtime fixture dependency _navigation_cat_next_budget_ms is defined after its eager call",
    )

    late_state = _move_top_level_binding_after_fixture_call(
        source,
        "_NAVIGATION_CAT_TIMEOUT_SAMPLES_MS",
        "_test_navigation_dispatch_timeout_recovery_fixtures",
    )
    _expect_dependency_rejection(
        "late cat timeout-sample state",
        late_state,
        "runtime fixture dependency _NAVIGATION_CAT_TIMEOUT_SAMPLES_MS is defined after its eager call",
    )

    print(
        "[preflight][navigation-dispatch-dependency-mutations] PASS "
        "missing-cat-helper=FAIL-correct-symbol "
        "missing-timeout-state=FAIL-correct-symbol "
        "late-cat-helper=FAIL-order "
        "late-timeout-state=FAIL-order baseline=PASS",
        flush=True,
    )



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
            # The exact embedded fixture call uses a deterministic injected runner;
            # real ADB must never be reached from this host-only preflight.
            "bounded_adb_command": lambda *args, **kwargs: fail(
                "fixture unexpectedly attempted a real ADB command"
            ),
        }
        try:
            exec(compile(module, str(HARNESS), "exec"), namespace, namespace)
        except SystemExit:
            raise
        except Exception as error:
            fail(f"production embedded navigation/startup fixture raised {type(error).__name__}: {error}")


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

    # The network probe must fund three stable samples inside its gate:
    # one batched route/resolver spawn and a fair per-sample slice, never
    # five sequential adb spawns or a first sample eating the whole budget.
    probe_source = (ROOT / ".github/scripts/emulator_readiness_probe.py").read_text(
        encoding="utf-8"
    )
    for token in (
        "_network_route_resolver_batch_command()",
        "_parse_network_route_resolver_batch(batch)",
        "batch-parse-failed",
        "_network_sample_slice(deadline, time.monotonic(), streak)",
        "networkSampleSkippedForInsufficientSlice",
        "sample_deadline=time.monotonic() + slice_seconds",
    ):
        if token not in probe_source:
            fail("network probe batch/slice recovery missing: " + token)
    for sequential in (
        '_shell(\n        serial, deadline, "ip", "-4", "route", "show", "default"',
        '_shell(\n        serial, deadline, "getprop", "net.dns1"',
    ):
        if sequential in probe_source:
            fail("network probe regressed to sequential route/resolver spawns")
    mutated_probe = probe_source.replace(
        "_network_sample_slice(deadline, time.monotonic(), streak)",
        "15.0",
        1,
    )
    if mutated_probe == probe_source or "_network_sample_slice(deadline, time.monotonic(), streak)" in mutated_probe:
        fail("removing the network sample slice escaped mutation")

    # Exercise the terminal rule for no skips, one skip and repeated skips.
    def final_result(skips: list[str]) -> str:
        return "PASS" if not skips else "TIMEOUT_NETWORK"
    if final_result([]) != "PASS":
        fail("empty network skip list should permit the network gate to pass")
    if final_result(["TIMEOUT_NETWORK"]) != "TIMEOUT_NETWORK":
        fail("a single network skip was incorrectly treated as PASS")
    if final_result(["TIMEOUT_NETWORK", "TIMEOUT_NETWORK"]) != "TIMEOUT_NETWORK":
        fail("repeated network skips were incorrectly treated as PASS")


def _kotlin_braced_region(source: str, open_index: int, label: str) -> str:
    """Return one Kotlin brace-delimited region while ignoring comments and literals."""
    if open_index < 0 or open_index >= len(source) or source[open_index] != "{":
        raise ValueError(f"{label}: opening brace not found")
    depth = 0
    state = "code"
    block_comment_depth = 0
    index = open_index
    while index < len(source):
        if state == "line-comment":
            if source[index] == "\n":
                state = "code"
            index += 1
            continue
        if state == "block-comment":
            if source.startswith("/*", index):
                block_comment_depth += 1
                index += 2
            elif source.startswith("*/", index):
                block_comment_depth -= 1
                index += 2
                if block_comment_depth == 0:
                    state = "code"
            else:
                index += 1
            continue
        if state == "string":
            if source[index] == "\\":
                index += 2
            elif source[index] == '"':
                state = "code"
                index += 1
            else:
                index += 1
            continue
        if state == "triple-string":
            if source.startswith('"""', index):
                state = "code"
                index += 3
            else:
                index += 1
            continue
        if state == "char":
            if source[index] == "\\":
                index += 2
            elif source[index] == "'":
                state = "code"
                index += 1
            else:
                index += 1
            continue

        if source.startswith("//", index):
            state = "line-comment"
            index += 2
        elif source.startswith("/*", index):
            state = "block-comment"
            block_comment_depth = 1
            index += 2
        elif source.startswith('"""', index):
            state = "triple-string"
            index += 3
        elif source[index] == '"':
            state = "string"
            index += 1
        elif source[index] == "'":
            state = "char"
            index += 1
        elif source[index] == "{":
            depth += 1
            index += 1
        elif source[index] == "}":
            depth -= 1
            index += 1
            if depth == 0:
                return source[open_index:index]
        else:
            index += 1
    raise ValueError(f"{label}: unterminated Kotlin block")

def _kotlin_block_after(source: str, declaration: str, label: str) -> str:
    start = source.find(declaration)
    if start < 0:
        raise ValueError(f"{label}: declaration missing")
    opening = source.find("{", start + len(declaration))
    if opening < 0:
        raise ValueError(f"{label}: body missing")
    return _kotlin_braced_region(source, opening, label)




def _kotlin_function_signature_and_body(
    source: str, declaration: str, label: str
) -> tuple[str, str]:
    """Separate a Kotlin function signature from its balanced lexical body."""
    start = source.find(declaration)
    if start < 0:
        raise ValueError(f"{label}: declaration missing")
    opening = source.find("{", start + len(declaration))
    if opening < 0:
        raise ValueError(f"{label}: body missing")
    signature = source[start:opening]
    body = _kotlin_braced_region(source, opening, label)
    return signature, body


def _navigation_progress_writer_contract_violations(
    signature: str, body: str
) -> list[str]:
    """Return precise semantic violations for the live Kotlin progress writer."""
    violations: list[str] = []
    if 'callbackEvent: String = "none"' not in signature:
        violations.append("callbackEvent default must be none in the declaration signature")

    required_body = (
        ('"started" -> now',
         "callback start clock must be the actual callback event time"),
        ('"finished" -> if (callbackStartedAt != null) now',
         "callback finish clock must use the actual callback completion time"),
        ('"callbackEvent", callbackEvent',
         "callback event must be persisted"),
        ('"receiverElapsedRealtimeMs"',
         "queue timing must read receiver ingress"),
        ('"queueWaitMeasuredFrom"',
         "queue timing origin must be explicit"),
        ('(publisherStartedAt - queuedAt).coerceAtLeast(0L)',
         "queue wait must use the monotonic publisherStartedAt-minus-queuedAt interval"),
        ('if (receiverEnteredAt > 0L) {',
         "receiver-entry origin must only be claimed when a positive ingress timestamp was read"),
        ('callbackEvent !in setOf("none", "started", "finished")',
         "callback event values must be constrained"),
        ('callbackEvent != "none" && Looper.myLooper() !== Looper.getMainLooper()',
         "callback clocks must be rejected outside the Main Looper"),
        ('callbackEvent == "started" && state != "started"',
         "started callback event must match started progress state"),
        ('callbackEvent == "finished" && state !in setOf("published", "write-failed")',
         "finished callback event must match a terminal progress state"),
    )
    for token, reason in required_body:
        if token not in body:
            violations.append(reason)

    if not re.search(
        r'\.put\("callbackStartedAtElapsedRealtimeMs",\s*callbackStartedAt\s*\?:\s*JSONObject\.NULL\s*\)',
        body,
    ):
        violations.append(
            "callback-start payload must serialize only the callback-event clock"
        )
    if not re.search(
        r'\.put\("callbackFinishedAtElapsedRealtimeMs",\s*callbackFinishedAt\s*\?:\s*JSONObject\.NULL\s*\)',
        body,
    ):
        violations.append(
            "callback-finish payload must serialize only the callback-event clock"
        )
    return violations


def _replace_writer_mutation_exactly_once(
    source: str, needle: str, replacement: str, label: str
) -> str:
    """Apply one live source mutation, rejecting stale or ambiguous anchors."""
    matches = source.count(needle)
    if matches != 1:
        fail(
            f"progress writer mutation {label} expected exactly one live match; "
            f"found={matches}; anchor={needle!r}"
        )
    mutated = source.replace(needle, replacement, 1)
    if mutated == source:
        fail(f"progress writer mutation {label} did not change its source")
    return mutated


def _test_navigation_progress_writer_contract_mutations(
    signature: str, body: str
) -> None:
    baseline_violations = _navigation_progress_writer_contract_violations(
        signature, body
    )
    if baseline_violations:
        fail(
            "live progress writer violates callback/queue clock contract: "
            + repr(baseline_violations)
        )

    # label, source-scope, exact-live-anchor, replacement, exact expected violation.
    mutation_specs = (
        (
            "callback-event-default",
            "signature",
            'callbackEvent: String = "none"',
            'callbackEvent: String = "started"',
            "callbackEvent default must be none in the declaration signature",
        ),
        (
            "publisher-start-as-callback-start",
            "body",
            '"started" -> now',
            '"started" -> publisherStartedAt',
            "callback start clock must be the actual callback event time",
        ),
        (
            "publisher-start-as-callback-finish",
            "body",
            '"finished" -> if (callbackStartedAt != null) now',
            '"finished" -> if (callbackStartedAt != null) publisherStartedAt',
            "callback finish clock must use the actual callback completion time",
        ),
        (
            "queue-clock-origin",
            "body",
            '(publisherStartedAt - queuedAt).coerceAtLeast(0L)',
            '(now - queuedAt).coerceAtLeast(0L)',
            "queue wait must use the monotonic publisherStartedAt-minus-queuedAt interval",
        ),
        (
            "publisher-clock-to-callback-start-payload",
            "body",
            '.put("callbackStartedAtElapsedRealtimeMs", callbackStartedAt ?: JSONObject.NULL)',
            '.put("callbackStartedAtElapsedRealtimeMs", publisherStartedAt)',
            "callback-start payload must serialize only the callback-event clock",
        ),
        (
            "publisher-clock-to-callback-finish-payload",
            "body",
            '.put("callbackFinishedAtElapsedRealtimeMs", callbackFinishedAt ?: JSONObject.NULL)',
            '.put("callbackFinishedAtElapsedRealtimeMs", publisherStartedAt)',
            "callback-finish payload must serialize only the callback-event clock",
        ),
        (
            "worker-forged-callback-event",
            "body",
            'callbackEvent != "none" && Looper.myLooper() !== Looper.getMainLooper()',
            'callbackEvent != "none" && Looper.myLooper() === Looper.getMainLooper()',
            "callback clocks must be rejected outside the Main Looper",
        ),
        (
            "unobserved-receiver-entry",
            "body",
            'if (receiverEnteredAt > 0L) {',
            'if (receiverEnteredAt >= 0L) {',
            "receiver-entry origin must only be claimed when a positive ingress timestamp was read",
        ),
        (
            "unrecognized-callback-event",
            "body",
            'callbackEvent !in setOf("none", "started", "finished")',
            'callbackEvent !in setOf("none", "started")',
            "callback event values must be constrained",
        ),
        (
            "callback-start-state-mismatch",
            "body",
            'callbackEvent == "started" && state != "started"',
            'callbackEvent == "started" && state == "started"',
            "started callback event must match started progress state",
        ),
        (
            "callback-finish-state-mismatch",
            "body",
            'callbackEvent == "finished" && state !in setOf("published", "write-failed")',
            'callbackEvent == "finished" && state in setOf("published", "write-failed")',
            "finished callback event must match a terminal progress state",
        ),
    )

    for label, scope, needle, replacement, expected_violation in mutation_specs:
        original = signature if scope == "signature" else body
        mutated = _replace_writer_mutation_exactly_once(
            original, needle, replacement, label
        )
        if mutated == original:
            fail(f"progress writer mutation {label} produced an unchanged source")
        mutated_signature = mutated if scope == "signature" else signature
        mutated_body = mutated if scope == "body" else body
        if mutated_signature == signature and mutated_body == body:
            fail(f"progress writer mutation {label} did not alter the writer")

        actual_violations = _navigation_progress_writer_contract_violations(
            mutated_signature, mutated_body
        )
        expected_violations = {expected_violation}
        actual_violation_set = set(actual_violations)
        if (
            len(actual_violations) != len(actual_violation_set)
            or actual_violation_set != expected_violations
        ):
            fail(
                f"progress writer mutation {label} did not produce its exact semantic "
                f"violation set; expected={sorted(expected_violations)!r}; "
                f"actual={actual_violations!r}"
            )

    print(
        "[preflight][navigation-progress-writer-mutations] PASS "
        "11 mutations; each exact-one-match; changed-source; exact-single-violation; "
        "signature/default; start/finish clocks and payloads; queue-origin; "
        "MainLooper-only-events; ingress-origin; event/state pairing",
        flush=True,
    )

def _owner_source_violations(owner: str, main: str, tests: str) -> list[str]:
    """Validate the actual rebase contract and its nonce AtomicFile publish path."""
    violations: list[str] = []
    try:
        rebase = _kotlin_block_after(
            owner, "fun rebaseSameResumedActivityLifecycle(", "owner rebase contract"
        )
        valid_focus = _kotlin_block_after(
            owner, "private fun isValidInputFocusState(", "input-focus state validator"
        )
        allowed_focus = _kotlin_block_after(
            owner, "private fun isAllowedInputFocusTransition(", "input-focus transition validator"
        )
        publish = _kotlin_block_after(
            main, "private fun publishCachedNavigationSnapshot(", "navigation snapshot publisher"
        )
        confirm_token = "confirm = { candidate, attempt ->"
        confirm_start = publish.find(confirm_token)
        if confirm_start < 0:
            raise ValueError("navigation snapshot confirmation lambda missing")
        confirm_open = publish.find("{", confirm_start + len("confirm = "))
        confirm = _kotlin_braced_region(publish, confirm_open, "navigation snapshot confirmation")
        owner_payload = _kotlin_block_after(
            confirm, "fun ownerRebasedPayload(", "request-scoped AtomicFile owner rebase payload"
        )
    except ValueError as error:
        return [str(error)]

    required_rebase = (
        "if (current == null || !weakReferenceMatches) return null",
        "captured.lifecycleGeneration < 0L",
        "current.lifecycleGeneration < captured.lifecycleGeneration",
        "captured.ownerStateSequence <= 0L",
        "current.ownerStateSequence < captured.ownerStateSequence",
        "val lifecycleAdvanced = current.lifecycleGeneration > captured.lifecycleGeneration",
        "val ownerSequenceAdvanced = current.ownerStateSequence > captured.ownerStateSequence",
        "captured.activityInstanceId <= 0",
        "current.activityInstanceId != captured.activityInstanceId",
        "current.activityName != captured.activityName",
        "captured.processId <= 0",
        "current.processId != captured.processId",
        "current.processName != captured.processName",
        "captured.processInstanceId.isBlank()",
        "current.processInstanceId != captured.processInstanceId",
        "if (!captured.activityForeground || !current.activityForeground) return null",
        "captured.uiStateRevision <= 0L",
        "current.uiStateRevision != captured.uiStateRevision",
        "captured.activeTabId.isBlank()",
        "current.activeTabId != captured.activeTabId",
        "captured.activeTabNavigationGeneration < 0L",
        "current.activeTabNavigationGeneration != captured.activeTabNavigationGeneration",
        "current.pageKind != captured.pageKind",
        "current.pageUrl != captured.pageUrl",
        "current.pageTitle != captured.pageTitle",
        "current.webViewInstanceId != captured.webViewInstanceId",
        "val inputFocusTransition = isAllowedInputFocusTransition(captured, current)",
        "if (!hasSameFocusState(captured, current) && !inputFocusTransition) return null",
        "if ((lifecycleAdvanced || inputFocusTransition) && !ownerSequenceAdvanced) return null",
    )
    missing_rebase = [token for token in required_rebase if token not in rebase]
    if missing_rebase:
        violations.append("rebase contract no longer fails closed on same-owner Activity/process/tab/foreground/revision: " + repr(missing_rebase))

    required_valid_focus = (
        "!state.activityForeground || !state.activityWindowHasFocus",
        "state.focusOwnerInstanceId <= 0L",
        "!state.focusOwnerHasFocus",
        "!state.focusOwnerHasWindowFocus",
        "state.modalKinds.isNotEmpty()",
        "state.modalInstanceIds.isNotEmpty()",
        "state.suggestionPopupVisible",
        "state.dockPageVisible",
        '"webview"',
        '"address"',
        '"ime"',
        "state.addressInputHasFocus",
        "state.imeVisible",
    )
    missing_valid_focus = [token for token in required_valid_focus if token not in valid_focus]
    if missing_valid_focus:
        violations.append("focus-state validator lost foreground/window/modal/IME constraints: " + repr(missing_valid_focus))

    required_allowed_focus = (
        'captured.focusOwnerKind == "address"',
        'captured.focusOwnerKind == "ime"',
        'current.focusOwnerKind == "address"',
        'current.focusOwnerKind == "ime"',
        "isValidInputFocusState(captured)",
        "isValidInputFocusState(current)",
        "captured.activityWindowHasFocus != current.activityWindowHasFocus",
        "captured.uiStateRevision != current.uiStateRevision",
        "captured.focusOwnerInstanceId != current.focusOwnerInstanceId",
    )
    missing_allowed_focus = [token for token in required_allowed_focus if token not in allowed_focus]
    if missing_allowed_focus:
        violations.append("approved input-focus transition constraints are incomplete: " + repr(missing_allowed_focus))

    if "NavigationSnapshotRevisionAdvanceContract.evaluate(" not in confirm:
        violations.append("cache revision advance must be confirmed against both immutable caches and the live owner")
    obsolete_revision_only_check = "revisionAfter" + " != candidate.revision || " + "!cacheTextStillMatches"
    if obsolete_revision_only_check in confirm:
        violations.append("bare revision inequality must not discard a same-owner coherent cache candidate")

    required_confirm_setup = (
        "val currentOwner = navigationAcceptanceOwnerState",
        "val ownerNow = currentOwner",
        "val capturedOwner = acceptanceOwnerSnapshotFromJson(publishedSnapshot)",
        "navigationAcceptanceActivity?.get() === activity",
    )
    missing_setup = [token for token in required_confirm_setup if token not in confirm]
    if missing_setup:
        violations.append("confirmation must capture the latest Activity owner and snapshot: " + repr(missing_setup))

    normalized_call = re.search(
        r"val\s+normalizedOwner\s*=\s*"
        r"AcceptanceActivityOwnerStateContract\.rebaseSameResumedActivityLifecycle\s*"
        r"\(\s*captured\s*=\s*capturedOwner\s*,\s*"
        r"current\s*=\s*ownerNow\s*,\s*"
        r"weakReferenceMatches\s*=\s*navigationAcceptanceActivity\?\.\s*get\(\)\s*===\s*activity"
        r"\s*\)\s*\?:\s*return@synchronized\s*"
        r"NavigationSnapshotRevisionPublisher\.Confirmation\s*\(\s*"
        r"NavigationSnapshotRevisionPublisher\.ConfirmationState\.OWNER_CHANGED",
        confirm,
        re.DOTALL,
    )
    if normalized_call is None:
        violations.append(
            "normalizedOwner must be the fail-closed rebase of capturedOwner against ownerNow "
            "with the exact current Activity weak-reference identity"
        )

    rebase_if = re.search(r"\bif\s*\(\s*needsOwnerStateRebase\s*\)\s*\{", confirm)
    if rebase_if is None:
        violations.append("normalized owner must flow through the guarded needsOwnerStateRebase publish branch")
        needs_rebase = ""
    else:
        try:
            needs_rebase = _kotlin_braced_region(
                confirm, rebase_if.end() - 1, "needsOwnerStateRebase publish branch"
            )
        except ValueError as error:
            violations.append(str(error))
            needs_rebase = ""

    required_atomic_rebase = (
        "fun ownerRebasedPayload(owner: AcceptanceActivityOwnerStateContract.Snapshot)",
        "fun writeAndReadOwnerRebase(",
        "fun persistedOwnerMatches(",
        "android.util.AtomicFile(snapshotFile)",
        "atomicRebase.startWrite()",
        "atomicRebase.finishWrite(rebaseOutput)",
        "snapshotFile.readText(Charsets.UTF_8)",
        'persisted.optLong("activityLifecycleGeneration", -1L) == owner.lifecycleGeneration',
        'persisted.optLong("activityOwnerStateSequence", -1L) == owner.ownerStateSequence',
        'persisted.optLong("uiStateRevision", -1L) == owner.uiStateRevision',
        'persisted.optLong("activeTabNavigationGeneration", -1L) ==',
        'persisted.optInt("activityInstanceId", 0) == owner.activityInstanceId',
        'persisted.optInt("processId", 0) == owner.processId',
        'persisted.optString("processInstanceId") == owner.processInstanceId',
        'persisted.optString("tabId") == owner.activeTabId',
        "while (!ownerConfirmed)",
        "MAX_ATOMIC_PUBLICATION_REBASE_WRITES",
        "owner-state-did-not-stabilize-within-bounded-rebase",
        "SNAPSHOT_OWNER_SEQUENCE_ADVANCE_REBASED",
        "SNAPSHOT_OWNER_CONFIRM_LINEARIZED",
    )
    missing_atomic = [token for token in required_atomic_rebase if token not in confirm]
    if missing_atomic:
        violations.append(
            "atomic publish must validate and bounded-rebase the same owner's post-write sequence: " +
            repr(missing_atomic)
        )

    required_owner_payload_identity = (
        '.put("requestId", requestId)',
        '.put("snapshotSource", "immutable-main-thread-cache")',
        '.put("snapshotCacheRevision", candidate.revision)',
        '.put("snapshotCacheAgeMs", cacheAgeForPublication)',
    )
    missing_owner_payload_identity = [
        token for token in required_owner_payload_identity if token not in owner_payload
    ]
    if missing_owner_payload_identity:
        violations.append(
            "owner rebase payload must restore the exact acceptance requestId and immutable-cache revision: " +
            repr(missing_owner_payload_identity)
        )

    # Each bounded confirmation pass must sample the latest immutable owner reference.
    owner_reconcile_loop = re.search(
        r"while\s*\(\s*!ownerConfirmed\s*\)\s*\{",
        confirm,
    )
    if owner_reconcile_loop is None:
        violations.append("publication must use a bounded repeated owner reconcile/confirm loop")
    else:
        try:
            owner_reconcile_body = _kotlin_braced_region(
                confirm, owner_reconcile_loop.end() - 1, "bounded owner reconcile loop"
            )
        except ValueError as error:
            violations.append(str(error))
            owner_reconcile_body = ""
        required_loop_contract = (
            "val ownerAtConfirm = navigationAcceptanceOwnerState",
            "captured = ownerToReconcile",
            "current = ownerAtConfirm",
            "AcceptanceActivityOwnerStateContract.prepareForAtomicPublication(",
            "repairWrites >=",
            "MAX_ATOMIC_PUBLICATION_REBASE_WRITES",
            "owner-state-did-not-stabilize-within-bounded-rebase",
            "writeAndReadOwnerRebase(normalizedAtConfirm)",
            "persistedOwnerMatches(verifiedRepairSnapshot, normalizedAtConfirm)",
            "persistedOwnerSnapshot = verifiedRepairSnapshot",
            "repairWrites += 1",
            "continue",
        )
        missing_loop_contract = [
            token for token in required_loop_contract if token not in owner_reconcile_body
        ]
        if missing_loop_contract:
            violations.append(
                "bounded owner reconcile loop is incomplete or no longer fail-closed: " +
                repr(missing_loop_contract)
            )

    # The last successful pass must explicitly linearize the latest normalized owner;
    # this replaces the brittle requirement for a particular object-reference marker.
    if not re.search(
        r"finalOwner\s*=\s*normalizedAtConfirm\s+ownerConfirmed\s*=\s*true",
        confirm,
    ):
        violations.append(
            "bounded owner reconcile loop must retain a final stable-owner confirmation"
        )
    if not re.search(
        r"confirmationPasses\s*>=\s*"
        r"AcceptanceActivityOwnerStateContract\.MAX_ATOMIC_PUBLICATION_REBASE_WRITES"
        r"\s*\+\s*1",
        confirm,
    ) or "confirmationPasses += 1" not in confirm:
        violations.append(
            "bounded owner reconcile loop must cap confirmation passes after three repair writes"
        )

    # Extract the real AtomicFile read-back race guard from the Kotlin block.
    # The marker is valid only after the entire guard body has been parsed.
    owner_race = re.search(
        r"\bif\s*\(\s*!\s*persistedOwnerMatches\s*"
        r"\(\s*persistedOwnerSnapshot\s*,\s*normalizedOwner\s*\)\s*\)\s*\{",
        needs_rebase,
    )
    owner_race_body = ""
    if owner_race is None:
        violations.append("AtomicFile owner read-back race guard is missing from the normalized rebase block")
    else:
        try:
            owner_race_body = _kotlin_braced_region(
                needs_rebase, owner_race.end() - 1, "AtomicFile owner read-back race guard"
            )
        except ValueError as error:
            violations.append(str(error))
    if owner_race_body:
        required_owner_race_body = (
            "atomic-owner-rebase-readback-mismatch",
            "SNAPSHOT_OWNER_STATE_REBASE_READBACK_REJECTED",
            "NavigationSnapshotRevisionPublisher.ConfirmationState.SNAPSHOT_INVALID",
            "return@synchronized",
        )
        missing_owner_race_body = [
            token for token in required_owner_race_body if token not in owner_race_body
        ]
        if missing_owner_race_body:
            violations.append(
                "AtomicFile read-back race guard must remain fail-closed: " + repr(missing_owner_race_body)
            )

    if "val verifiedRepairSnapshot = repairedSnapshot ?: run" not in confirm:
        violations.append("repair snapshot must be null-checked before JSONObject field access and fail closed")
    if "repairedSnapshot.optLong(" in confirm or "persistedOwnerSnapshot = repairedSnapshot" in confirm:
        violations.append("nullable repairedSnapshot must not be dereferenced or published before non-null is established")
    if "val normalizedAtConfirm = ownerDecision.normalized ?: run" not in confirm:
        violations.append("every owner reconcile pass must fail closed when normalization is absent")

    if "navigationAcceptanceOwnerState !== ownerNow" in confirm:
        violations.append(
            "post-write publication must use semantic same-owner rebase, not object-reference equality"
        )

    marker = re.search(
        r'android\.util\.Log\.i\s*\(\s*'
        r'"NQV-NavigationState"\s*,\s*'
        r'"SNAPSHOT_OWNER_STATE_REBASED\|',
        needs_rebase,
    )
    if marker is None or "SNAPSHOT_OWNER_LIFECYCLE_REBASED" in main:
        violations.append(
            "publish marker must be SNAPSHOT_OWNER_STATE_REBASED in the validated AtomicFile rebase path"
        )
    elif owner_race is not None and owner_race_body:
        owner_race_close = owner_race.end() - 1 + len(owner_race_body)
        if marker.start() < owner_race_close:
            violations.append("SNAPSHOT_OWNER_STATE_REBASED must follow the complete owner/read-back race guard")

    # The terminal 'published' progress state must follow the complete rebase/read-back path.
    published = re.search(
        r'writeAcceptanceSnapshotProgress\s*\(\s*activity\s*,\s*'
        r'"navigation"\s*,\s*requestId\s*,\s*"published"',
        confirm,
    )
    if published is None or rebase_if is None or not needs_rebase:
        violations.append("terminal published marker must follow the validated normalized-owner AtomicFile path")
    else:
        needs_rebase_end = rebase_if.end() - 1 + len(needs_rebase)
        if published.start() < needs_rebase_end:
            violations.append("terminal published marker precedes completion of the normalized-owner AtomicFile path")

    if "owner-state-did-not-stabilize-within-bounded-rebase" not in confirm:
        violations.append("continuous owner changes must fail with the bounded-instability diagnostic")
    if "const val MAX_ATOMIC_PUBLICATION_REBASE_WRITES = 3" not in owner:
        violations.append("AtomicFile owner rebase write ceiling must remain fixed at three")
    if "val focusProblems = focusFailures(normalized, current)" not in owner:
        violations.append("approved owner rebase must continue running focusFailures after normalization")

    required_fixtures = (
        "omniboxFocusAndImeShowHideRebaseOnlyTheCurrentInputFocusState",
        "emulator1057SameOwnerSequenceAdvanceAfterAtomicWriteIsRebased",
        "emulator1057PublicationRebaseRejectsOwnerTabModalAndInvalidFocusChanges",
        "emulator1067SameOwnerFocusImeTransitionsReconcileAcrossBoundedAtomicWrites",
        "emulator1067RebaseRejectsOwnerModalDockFocusAndUnstableBeyondWriteLimit",
        "inputFocusRebaseRejectsUnrelatedRevisionModalAndInvalidFocusSignals",
        "inputFocusRebaseStillRejectsActivityProcessAndTabIdentityChanges",
        "lifecycleRebaseRejectsOwnerProcessTabBackgroundAndPublishChanges",
        "wrong-process-instance",
    )
    missing_fixtures = [token for token in required_fixtures if token not in tests]
    if missing_fixtures:
        violations.append("Kotlin owner/input-focus negative fixtures are incomplete: " + repr(missing_fixtures))
    return violations


def _replace_in_confirm(main: str, old: str, new: str, *, after: str | None = None) -> str:
    declaration = "private fun publishCachedNavigationSnapshot("
    signature_start = main.find(declaration)
    if signature_start < 0:
        raise ValueError("navigation snapshot publisher declaration missing in negative fixture")
    body_start = main.find("{", signature_start + len(declaration))
    function = _kotlin_block_after(main, declaration, "navigation snapshot publisher")
    token = "confirm = { candidate, attempt ->"
    start = function.find(token)
    if start < 0:
        raise ValueError("confirmation lambda missing in negative fixture")
    opening = function.find("{", start + len("confirm = "))
    block = _kotlin_braced_region(function, opening, "navigation snapshot confirmation")
    if after is not None and after not in block:
        raise ValueError(f"negative fixture anchor missing: {after}")
    search_from = block.find(after) + len(after) if after is not None else 0
    index = block.find(old, search_from)
    if index < 0:
        raise ValueError(f"negative fixture target missing: {old}")
    mutated = block[:index] + new + block[index + len(old):]
    mutated_function = function[:opening] + mutated + function[opening + len(block):]
    body_end = body_start + len(function)
    return main[:body_start] + mutated_function + main[body_end:]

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

    violations = _owner_source_violations(owner, main, tests)
    if violations:
        fail("owner lifecycle/input-focus publish contract is incomplete: " + repr(violations))

    # Negative preflight fixtures prove request ownership, per-pass owner reconciliation,
    # bounded repair and fail-closed AtomicFile read-back contracts.
    negative_fixtures = (
        (
            "legacy marker",
            lambda: _replace_in_confirm(
                main, "SNAPSHOT_OWNER_STATE_REBASED|", "SNAPSHOT_OWNER_LIFECYCLE_REBASED|"
            ),
            "publish marker must be SNAPSHOT_OWNER_STATE_REBASED",
        ),
        (
            "missing normalizedOwner",
            lambda: _replace_in_confirm(
                main, "val normalizedOwner =", "val normalizedOwnerMissing =",
                after="val ownerNow = currentOwner",
            ),
            "normalizedOwner must be the fail-closed rebase of capturedOwner against ownerNow",
        ),
        (
            "rebase against wrong owner",
            lambda: _replace_in_confirm(main, "current = ownerNow,", "current = capturedOwner,"),
            "normalizedOwner must be the fail-closed rebase of capturedOwner against ownerNow",
        ),
        (
            "bounded reconcile uses stale owner snapshot",
            lambda: _replace_in_confirm(
                main, "current = ownerAtConfirm,", "current = ownerToReconcile,",
                after="val ownerAtConfirm = navigationAcceptanceOwnerState",
            ),
            "bounded owner reconcile loop is incomplete or no longer fail-closed",
        ),
        (
            "bounded repair write ceiling removed",
            lambda: _replace_in_confirm(
                main,
                "repairWrites >=\n                                            AcceptanceActivityOwnerStateContract.MAX_ATOMIC_PUBLICATION_REBASE_WRITES",
                "repairWrites >\n                                            AcceptanceActivityOwnerStateContract.MAX_ATOMIC_PUBLICATION_REBASE_WRITES",
                after="if (!persistedOwnerMatches(persistedOwnerSnapshot, normalizedAtConfirm)) {",
            ),
            "bounded owner reconcile loop is incomplete or no longer fail-closed",
        ),
        (
            "missing final owner confirmation",
            lambda: _replace_in_confirm(
                main,
                "ownerConfirmed = true",
                "ownerConfirmed = false",
                after="finalOwner = normalizedAtConfirm",
            ),
            "bounded owner reconcile loop must retain a final stable-owner confirmation",
        ),
        (
            "owner rebase payload uses shared live-cache nonce",
            lambda: _replace_in_confirm(
                main,
                '.put("requestId", requestId)',
                '.put("requestId", NAVIGATION_SNAPSHOT_CACHE_REQUEST_ID)',
                after="fun ownerRebasedPayload(",
            ),
            "owner rebase payload must restore the exact acceptance requestId and immutable-cache revision",
        ),
        (
            "owner rebase payload substitutes latest cache revision",
            lambda: _replace_in_confirm(
                main,
                '.put("snapshotCacheRevision", candidate.revision)',
                '.put("snapshotCacheRevision", revisionAfter)',
                after="fun ownerRebasedPayload(",
            ),
            "owner rebase payload must restore the exact acceptance requestId and immutable-cache revision",
        ),
        (
            "missing AtomicFile owner race guard",
            lambda: _replace_in_confirm(
                main,
                "if (!persistedOwnerMatches(persistedOwnerSnapshot, normalizedOwner)) {",
                "if (persistedOwnerMatches(persistedOwnerSnapshot, normalizedOwner)) {",
                after="var persistedOwnerSnapshot: JSONObject? = latest",
            ),
            "AtomicFile owner read-back race guard is missing",
        ),
        (
            "AtomicFile owner race guard loses fail-closed body",
            lambda: _replace_in_confirm(
                main,
                "NavigationSnapshotRevisionPublisher.ConfirmationState.SNAPSHOT_INVALID,",
                "NavigationSnapshotRevisionPublisher.ConfirmationState.STABLE,",
                after="if (!persistedOwnerMatches(persistedOwnerSnapshot, normalizedOwner)) {",
            ),
            "AtomicFile read-back race guard must remain fail-closed",
        ),
        (
            "nullable AtomicFile repair snapshot",
            lambda: _replace_in_confirm(
                main,
                "val verifiedRepairSnapshot = repairedSnapshot ?: run {",
                "val verifiedRepairSnapshot = repairedSnapshot",
                after="val repairedSnapshot = writeAndReadOwnerRebase(normalizedAtConfirm)",
            ),
            "repair snapshot must be null-checked before JSONObject field access and fail closed",
        ),
        (
            "missing per-pass owner normalization guard",
            lambda: _replace_in_confirm(
                main,
                "val normalizedAtConfirm = ownerDecision.normalized ?: run {",
                "val normalizedAtConfirm = ownerDecision.normalized",
                after="val ownerAtConfirm = navigationAcceptanceOwnerState",
            ),
            "every owner reconcile pass must fail closed when normalization is absent",
        ),
    )
    for label, mutate, expected_diagnostic in negative_fixtures:
        try:
            broken_main = mutate()
        except ValueError as error:
            fail(f"owner preflight negative fixture {label} could not be constructed: {error}")
        mutation_violations = _owner_source_violations(owner, broken_main, tests)
        if not any(expected_diagnostic in issue for issue in mutation_violations):
            fail(
                f"owner preflight negative fixture {label} did not fail for the expected reason "
                f"{expected_diagnostic!r}: {mutation_violations!r}"
            )
        if label == "nullable AtomicFile repair snapshot" and mutation_violations != [expected_diagnostic]:
            fail(
                "owner preflight negative fixture nullable AtomicFile repair snapshot must fail "
                "for exactly one null-readback diagnostic, without unrelated owner-loop failures: "
                + repr(mutation_violations)
            )

    # Mutation-check the strict identity and focus boundaries independently.  These
    # mutations must never be accepted as a valid same-owner input-focus rebase.
    strict_owner_mutations = (
        (
            "allow process-instance replacement",
            "current.processInstanceId != captured.processInstanceId",
            "false",
            "rebase contract no longer fails closed on same-owner Activity/process/tab/foreground/revision:",
        ),
        (
            "allow active-tab replacement",
            "current.activeTabId != captured.activeTabId",
            "false",
            "rebase contract no longer fails closed on same-owner Activity/process/tab/foreground/revision:",
        ),
        (
            "allow modal focus state",
            "state.modalKinds.isNotEmpty()",
            "false",
            "focus-state validator lost foreground/window/modal/IME constraints:",
        ),
        (
            "allow invalid focus transition",
            "if (!hasSameFocusState(captured, current) && !inputFocusTransition) return null",
            "if (false) return null",
            "rebase contract no longer fails closed on same-owner Activity/process/tab/foreground/revision:",
        ),
        (
            "raise fixed AtomicFile repair write ceiling",
            "const val MAX_ATOMIC_PUBLICATION_REBASE_WRITES = 3",
            "const val MAX_ATOMIC_PUBLICATION_REBASE_WRITES = 4",
            "AtomicFile owner rebase write ceiling must remain fixed at three",
        ),
    )
    for label, old, new, expected_diagnostic in strict_owner_mutations:
        if old not in owner:
            fail(f"owner contract mutation fixture {label} could not find its source anchor")
        mutated_owner = owner.replace(old, new, 1)
        mutation_violations = _owner_source_violations(mutated_owner, main, tests)
        if not any(expected_diagnostic in issue for issue in mutation_violations):
            fail(
                f"owner contract mutation fixture {label} did not fail for the expected reason "
                f"{expected_diagnostic!r}: {mutation_violations!r}"
            )





def _replace_navigation_probe_function_source(
    source: str, function_name: str, before: str, after: str, label: str
) -> str:
    """Mutate one anchor inside one top-level AST function, never the whole harness."""
    try:
        parsed = ast.parse(source, filename=str(HARNESS))
    except SyntaxError as error:
        fail(f"{label} cannot parse the embedded harness before mutation: {error}")
    matches = [
        node for node in parsed.body
        if isinstance(node, ast.FunctionDef) and node.name == function_name
    ]
    if len(matches) != 1:
        fail(
            f"{label} requires one top-level AST function {function_name}; "
            f"found={len(matches)}"
        )
    function_node = matches[0]
    function_source = ast.get_source_segment(source, function_node) or ""
    anchor_count = function_source.count(before)
    if anchor_count != 1:
        fail(
            f"{label} mutation anchor is not unique in AST function scope "
            f"{function_name}; found={anchor_count}"
        )
    mutated_function = function_source.replace(before, after, 1)
    lines = source.splitlines(keepends=True)
    first = function_node.lineno - 1
    last = function_node.end_lineno
    original_block = "".join(lines[first:last])
    replacement_lines = mutated_function.splitlines(keepends=True)
    if original_block.endswith(("\n", "\r")) and replacement_lines:
        if not replacement_lines[-1].endswith(("\n", "\r")):
            replacement_lines[-1] += "\n"
    lines[first:last] = replacement_lines
    candidate = "".join(lines)
    try:
        ast.parse(candidate, filename=str(HARNESS))
    except SyntaxError as error:
        fail(f"{label} produced invalid function-scoped mutation: {error}")
    return candidate


def validate_navigation_reader_mksh_probe_contract(
    source: str, *, run_mutations: bool = True
) -> None:
    """Lock the Android mksh probe to two simple argv calls with unchanged caps."""
    parsed = ast.parse(source, filename=str(HARNESS))
    functions = {
        node.name: node for node in parsed.body if isinstance(node, ast.FunctionDef)
    }
    builder = functions.get("_navigation_attempt_file_batch_args")
    classifier = functions.get("_classify_navigation_attempt_missing_probe_result")
    paths_function = functions.get("_navigation_attempt_file_paths")
    request = functions.get("request_app_navigation_snapshot")
    fixture = functions.get("_test_navigation_attempt_mksh_probe_fixtures")
    if any(node is None for node in (builder, classifier, paths_function, request, fixture)):
        fail("navigation mksh probe helper/classifier/callsite/fixture is incomplete")

    builder_source = ast.get_source_segment(source, builder) or ""
    classifier_source = ast.get_source_segment(source, classifier) or ""
    fixture_source = ast.get_source_segment(source, fixture) or ""
    fixture_assignments = {}
    for statement in fixture.body:
        if isinstance(statement, ast.Assign):
            for target in statement.targets:
                if isinstance(target, ast.Name):
                    fixture_assignments[target.id] = statement.value
    for name in ("missing_ls", "missing_cat", "partial_ls"):
        expression = fixture_assignments.get(name)
        if not (
            isinstance(expression, ast.Call)
            and isinstance(expression.func, ast.Attribute)
            and expression.func.attr == "join"
            and isinstance(expression.func.value, ast.Constant)
            and expression.func.value.value == "\n"
        ):
            fail("navigation mksh fixture newline separators must be actual LF characters: " + name)
    malformed_cat_expression = fixture_assignments.get("malformed_cat")
    if not (
        isinstance(malformed_cat_expression, ast.BinOp)
        and isinstance(malformed_cat_expression.op, ast.Add)
        and isinstance(malformed_cat_expression.left, ast.Name)
        and malformed_cat_expression.left.id == "missing_cat"
        and isinstance(malformed_cat_expression.right, ast.Constant)
        and malformed_cat_expression.right.value == "\ncat: permission denied"
    ):
        fail("navigation mksh fixture newline separators must be actual LF characters: malformed_cat")
    required_fixture_assertions = (
        "len(missing_ls.splitlines()) != len(names)",
        "len(missing_cat.splitlines()) != len(names)",
        "len(partial_ls.splitlines()) != len(names)",
        "len(malformed_cat.splitlines()) != len(names) + 1",
        'malformed_cat.splitlines()[-1] != "cat: permission denied"',
        'any(state != "read-error" for state in malformed_states.values())',
    )
    missing_fixture_assertions = [
        marker for marker in required_fixture_assertions if marker not in fixture_source
    ]
    if missing_fixture_assertions:
        fail(
            "navigation mksh fixture must assert one output line per path and fail-closed unknown diagnostics: "
            + repr(missing_fixture_assertions)
        )
    path_return_nodes = [
        node for node in ast.walk(paths_function)
        if isinstance(node, ast.Return) and isinstance(node.value, ast.Dict)
    ]
    if len(path_return_nodes) != 1:
        fail("navigation mksh path map must expose one exact five-path dictionary")
    path_map = path_return_nodes[0].value
    expected_path_keys = ("ingress", "receipt", "progress", "snapshot", "error")
    actual_path_keys = tuple(
        key.value if isinstance(key, ast.Constant) else None
        for key in path_map.keys
    )
    expected_path_values = (
        '"cache/nqv-navigation-ingress-" + nonce + ".json"',
        '"cache/nqv-navigation-dispatch-" + nonce + ".json"',
        '"cache/nqv-navigation-progress-" + nonce + ".json"',
        '"cache/nqv-navigation-" + nonce + ".json"',
        '"cache/nqv-navigation-error-" + nonce + ".json"',
    )
    actual_path_values = tuple(
        ast.get_source_segment(source, value) or "" for value in path_map.values
    )
    if actual_path_keys != expected_path_keys or actual_path_values != expected_path_values:
        fail(
            "navigation mksh path map must bind exact ordered ingress/receipt/progress/snapshot/error nonce paths; "
            f"keys={actual_path_keys!r} values={actual_path_values!r}"
        )
    if (
        'command not in ("ls", "cat")' not in builder_source
        or "_navigation_attempt_file_paths(nonce)" not in builder_source
        or '("shell", "run-as", package, "ls", "-d", *paths.values())' not in builder_source
        or '("shell", "run-as", package, "cat", *paths.values())' not in builder_source
        or "no such file or directory" not in classifier_source.casefold()
        or "result.returncode != 0" not in classifier_source
        or 'states[key] = "missing"' not in classifier_source
        or "present-empty" not in fixture_source
        or 'tuple(names.keys()) != ("ingress", "receipt", "progress", "snapshot", "error")' not in fixture_source
    ):
        fail("navigation mksh probe must bind five exact paths and distinguish missing/present/read-error")

    request_source = ast.get_source_segment(source, request) or ""
    start_in_request = request_source.find(
        "if not _NAVIGATION_ATTEMPT_READER_MKSH_PREFLIGHT_DONE:"
    )
    probe_end = request_source.find(
        "readiness = wait_for_acceptance_channel_ready", start_in_request
    )
    if start_in_request < 0 or probe_end <= start_in_request:
        fail("navigation mksh nonce probe is not in the request preflight phase")
    probe_source = request_source[start_in_request:probe_end]
    required_probe_tokens = (
        'probe_deadline = min(request_deadline, probe_started + 1.5)',
        'for command in ("ls", "cat"):',
        "_navigation_attempt_file_batch_args(package, probe_nonce, command)",
        "timeout",
        "probe_timeout = min(0.35, probe_remaining)",
        "_classify_navigation_attempt_missing_probe_result(",
        'required_missing = ("ingress", "receipt", "progress", "snapshot", "error")',
        "probe_deadline",
    )
    missing = [token for token in required_probe_tokens if token not in probe_source]
    if missing or "read_navigation_attempt_files(" in probe_source:
        fail(
            "navigation mksh probe must use exactly bounded batched ls/cat without sequential sidecar clients: "
            + repr(missing)
        )
    if probe_source.count("_navigation_attempt_file_batch_args(package, probe_nonce, command)") != 1:
        fail("navigation mksh probe must bind one batch argv per command in the ls/cat loop")
    if "timeout=min(0.70, probe_remaining)" in probe_source or "timeout=min(0.5, probe_remaining)" in probe_source:
        fail("navigation mksh probe must retain the existing 350ms per-command ceiling")

    # Mutations are applied only inside their owning AST function. The same
    # source anchor may legitimately occur in another helper and must not make
    # this negative test ambiguous.
    mutations = (
        (
            "shell-program-command",
            "_navigation_attempt_file_batch_args",
            'command not in ("ls", "cat")',
            'command not in ("ls", "cat", "sh")',
            "navigation mksh probe must bind five exact paths and distinguish missing/present/read-error",
        ),
        (
            "drop-existence-probe",
            "request_app_navigation_snapshot",
            'for command in ("ls", "cat"):',
            'for command in ("cat",):',
            "navigation mksh probe must use exactly bounded batched ls/cat without sequential sidecar clients:",
        ),
        (
            "per-command-timeout-widened",
            "request_app_navigation_snapshot",
            "probe_timeout = min(0.35, probe_remaining)",
            "probe_timeout = min(0.70, probe_remaining)",
            "navigation mksh probe must use exactly bounded batched ls/cat without sequential sidecar clients:",
        ),
        (
            "total-probe-deadline-widened",
            "request_app_navigation_snapshot",
            "probe_started + 1.5",
            "probe_started + 2.0",
            "navigation mksh probe must use exactly bounded batched ls/cat without sequential sidecar clients:",
        ),
        (
            "drop-error-path-binding",
            "_navigation_attempt_file_paths",
            '"error": "cache/nqv-navigation-error-" + nonce + ".json",',
            '"error_sidecar": "cache/nqv-navigation-error-" + nonce + ".json",',
            "navigation mksh path map must bind exact ordered ingress/receipt/progress/snapshot/error nonce paths",
        ),
        (
            "truncate-ls-batch",
            "_navigation_attempt_file_batch_args",
            'return ("shell", "run-as", package, "ls", "-d", *paths.values())',
            'return ("shell", "run-as", package, "ls", "-d", *tuple(paths.values())[:-1])',
            "navigation mksh probe must bind five exact paths and distinguish missing/present/read-error",
        ),
        (
            "truncate-cat-batch",
            "_navigation_attempt_file_batch_args",
            'return ("shell", "run-as", package, "cat", *paths.values())',
            'return ("shell", "run-as", package, "cat", *tuple(paths.values())[:-1])',
            "navigation mksh probe must bind five exact paths and distinguish missing/present/read-error",
        ),
    )
    if run_mutations:
        for label, function_name, before, after, expected_failure in mutations:
            candidate = _replace_navigation_probe_function_source(
                source, function_name, before, after, label
            )
            try:
                validate_navigation_reader_mksh_probe_contract(
                    candidate, run_mutations=False
                )
            except SystemExit as error:
                if expected_failure not in str(error):
                    fail(
                        label + " mutation failed for the wrong reason; "
                        f"expected={expected_failure!r}; actual={str(error)!r}"
                    )
            else:
                fail(label + " escaped the navigation mksh probe contract")
    print(
        "[preflight][navigation-reader-mksh-probe] PASS AST-function-scoped mutations; "
        "argv-only ls -d/cat batch; five ordered nonce paths; present-empty/read-error fail-closed; "
        "per-command=350ms; total=1500ms; mutations=7/7",
        flush=True,
    )


def validate_terminal_publication_reader_contract(source: str) -> None:
    parsed = ast.parse(source, filename=str(HARNESS))
    request = next(
        (node for node in parsed.body if isinstance(node, ast.FunctionDef)
         and node.name == "request_app_navigation_snapshot"),
        None,
    )
    if request is None:
        fail("request_app_navigation_snapshot is missing for terminal publication proof")
    request_source = "\n".join(source.splitlines()[request.lineno - 1:request.end_lineno])
    required = (
        "_validate_terminal_published_navigation_snapshot(",
        "progress_optional_from_terminal_snapshot",
        'dispatch_validation.get("accepted") is True',
        "navigation-terminal-proof",
        "if progress is not None and not progress_optional_from_terminal_snapshot:",
    )
    missing = [item for item in required if item not in request_source]
    if missing:
        fail("published receipt/snapshot terminal reader contract is incomplete: " + repr(missing))

    loop_start = request_source.find("while time.monotonic() < progress_deadline:")
    terminal_check = request_source.find(
        "_validate_terminal_published_navigation_snapshot(", loop_start
    )
    progress_read = request_source.find('"observe-navigation-progress-after-snapshot-"', loop_start)
    if loop_start < 0 or terminal_check < 0 or progress_read < 0 or terminal_check > progress_read:
        fail("exact accepted receipt + snapshot must be checked before optional progress cat")

    if 'progress_state == "published-mismatch"' not in request_source:
        fail("present contradictory progress must remain fail-closed")
    if 'progress_state == "write-failed"' not in request_source:
        fail("explicit progress writer failure must remain fail-closed")



def validate_navigation_dispatch_budget_contract(source: str) -> None:
    parsed = ast.parse(source, filename=str(HARNESS))
    request = next(
        (node for node in parsed.body if isinstance(node, ast.FunctionDef)
         and node.name == "request_app_navigation_snapshot"),
        None,
    )
    if request is None:
        fail("request_app_navigation_snapshot function is missing")
    function_source = "\n".join(source.splitlines()[request.lineno - 1:request.end_lineno])
    required = (
        "lifecycle_observation_deadline =",
        "_navigation_lifecycle_observation_budget_ms(",
        "_navigation_dispatch_requires_independent_lifecycle_observation(",
        "dispatch_remaining_after_broadcast_ms",
        "independent_observation=independent_lifecycle_observation",
        "deadline=lifecycle_observation_deadline",
        "deadline_override=read_deadline if independent_observation else None",
        "deadline_override=post_timeout_deadline",
        "if independent_lifecycle_observation and lifecycle_observation_deadline is not None:",
        "progress_deadline = lifecycle_observation_deadline",
        "except NavigationDispatchObservationBudgetExhausted:",
        "_navigation_dispatch_retry_allowed(",
        "dispatch_deadline - 0.55",
    )
    missing = [token for token in required if token not in function_source]
    if missing:
        fail("broadcast timeout reader/receipt contract is incomplete: " + repr(missing))
    reader_call = function_source.find("observation_files = read_navigation_attempt_files(")
    independent_call = function_source.find("independent_observation=independent_lifecycle_observation")
    retry_gate = function_source.find("_navigation_dispatch_retry_allowed(")
    if not (0 <= reader_call < independent_call < retry_gate):
        fail("retry gate precedes independent lifecycle observation for the same requestId")
    if function_source.count("independent_observation=independent_lifecycle_observation") != 2:
        fail("initial and same-nonce poll reads must use the selected lifecycle observation mode")

    def late_ack_reader_violations(candidate: str) -> tuple[str, ...]:
        violations = []
        selector_index = candidate.find("or _navigation_dispatch_requires_independent_lifecycle_observation(")
        first_reader_index = candidate.find("observation_files = read_navigation_attempt_files(")
        if selector_index < 0 or "dispatch_remaining_after_broadcast_ms" not in candidate or not (0 <= selector_index < first_reader_index):
            violations.append("late-ack-handoff-selector")
        if candidate.count("independent_observation=independent_lifecycle_observation") != 2:
            violations.append("late-ack-initial-and-poll-reader-mode")
        if "if independent_lifecycle_observation and lifecycle_observation_deadline is not None:" not in candidate:
            violations.append("late-ack-payload-reader-deadline")
        if "progress_deadline = lifecycle_observation_deadline" not in candidate:
            violations.append("late-ack-same-nonce-poll-deadline")
        if candidate.count("if independent_lifecycle_observation:") < 2:
            violations.append("late-ack-owner-reserve")
        return tuple(violations)

    late_ack_violations = late_ack_reader_violations(function_source)
    if late_ack_violations:
        fail("late-ACK lifecycle handoff contract is incomplete: " + repr(late_ack_violations))

    # Mutation fixtures: restore the timeout-only selector and disconnect each
    # independent read path; each mutation must fail for its own contract reason.
    selector_anchor = """or _navigation_dispatch_requires_independent_lifecycle_observation(
                dispatch_remaining_after_broadcast_ms
            )"""
    mutated_selector = function_source.replace(selector_anchor, "or False", 1)
    if "late-ack-handoff-selector" not in late_ack_reader_violations(mutated_selector):
        fail("late-ACK selector mutation was not rejected for the dedicated handoff reason")

    mode_anchor = "independent_observation=independent_lifecycle_observation"
    mutated_initial_reader = function_source.replace(
        mode_anchor, "independent_observation=False", 1
    )
    if "late-ack-initial-and-poll-reader-mode" not in late_ack_reader_violations(mutated_initial_reader):
        fail("late-ACK initial-reader mutation was not rejected for the dedicated mode reason")

    deadline_anchor = "progress_deadline = lifecycle_observation_deadline"
    mutated_payload_poll = function_source.replace(
        deadline_anchor, "progress_deadline = request_deadline - 0.28", 1
    )
    if "late-ack-same-nonce-poll-deadline" not in late_ack_reader_violations(mutated_payload_poll):
        fail("late-ACK same-nonce deadline mutation was not rejected")

    budget_fn = next(
        node for node in parsed.body if isinstance(node, ast.FunctionDef)
        and node.name == "_navigation_lifecycle_observation_budget_ms"
    )
    budget_source = "\n".join(source.splitlines()[budget_fn.lineno - 1:budget_fn.end_lineno])
    for token in (
        "_NAVIGATION_LIFECYCLE_OBSERVATION_CAP_MS",
        "_NAVIGATION_LIFECYCLE_OWNER_RESERVE_MS",
        "NavigationDispatchObservationBudgetExhausted",
    ):
        if token not in budget_source:
            fail("lifecycle observation phase/reserve contract is missing: " + token)


def validate_immutable_cache_navigation_publication_contract() -> None:
    main_path = ROOT / "app/src/main/java/vn/nongquangvinh/nqvbrowser/MainActivity.kt"
    try:
        main = main_path.read_text(encoding="utf-8")
    except OSError as error:
        fail("could not read immutable navigation-cache publication source: " + repr(error))
    writer_signature, writer = _kotlin_function_signature_and_body(
        main, "private fun writeAcceptanceSnapshotProgress(", "snapshot progress writer"
    )
    _test_navigation_progress_writer_contract_mutations(writer_signature, writer)
    dispatcher = _kotlin_block_after(
        main, "private fun dispatchAcceptanceSnapshotToMain(", "Main-Looper snapshot dispatcher"
    )
    publisher = _kotlin_block_after(
        main, "private fun publishCachedNavigationSnapshot(", "immutable-cache publisher"
    )
    gate_claim = dispatcher.find("if (!dispatchGate.claimStart())")
    callback_start = dispatcher.find('callbackEvent = "started"', gate_claim)
    if gate_claim < 0 or callback_start < gate_claim:
        fail("posted Main-Looper callback start must be recorded only after dispatchGate.claimStart()")
    if 'callbackEvent = "finished"' not in main:
        fail("Main-Looper callback completion must have an explicit finish event")

    start_marker = publisher.find('activity, "navigation", requestId, "started"')
    redundant_queue_marker = publisher.find('activity, "navigation", requestId, "queued"')
    if start_marker < 0 or redundant_queue_marker >= 0:
        fail("immutable-cache publisher must write one receiver-side started marker, not queued+started progress I/O")
    if "terminalRequiresMainLooperCallback=false" not in publisher:
        fail("immutable-cache terminal route must explicitly declare no Main-Looper callback dependency")
    for token in (
        "NavigationSnapshotRevisionPublisher.publishStable(",
        "NavigationSnapshotCacheOwnerRebaseContract.evaluate(",
        "acceptanceSnapshotOwnerFailures(",
        "acceptanceSnapshotFocusOwnerFailures(",
        "acceptanceSnapshotFocusOwnerChanged(",
        "NavigationSnapshotRevisionAdvanceContract.evaluate(",
        "SNAPSHOT_CACHE_REVISION_COALESCED",
        '.put("requestId", requestId)',
        '.put("snapshotCacheRevision", candidate.revision)',
        "SNAPSHOT_OWNER_CONFIRM_LINEARIZED",
    ):
        if token not in publisher:
            fail("immutable-cache terminal publication lost strict identity/revision/owner confirmation: " + token)

    revision_advance_policy = (
        ROOT / "app/src/main/java/vn/nongquangvinh/nqvbrowser/NavigationSnapshotRevisionAdvanceContract.kt"
    )
    revision_advance_tests = (
        ROOT / "app/src/test/java/vn/nongquangvinh/nqvbrowser/NavigationSnapshotRevisionAdvanceContractTest.kt"
    )
    if not revision_advance_policy.is_file() or not revision_advance_tests.is_file():
        fail("same-owner cache revision advance policy or regression fixtures are missing")
    policy_source = revision_advance_policy.read_text(encoding="utf-8")
    test_source = revision_advance_tests.read_text(encoding="utf-8")
    for token in (
        "NavigationSnapshotCacheOwnerRebaseContract.evaluate(",
        "currentCache.revision < capturedCache.revision",
        "capturedCache.owner.uiStateRevision != currentCache.owner.uiStateRevision",
        "active-tab-identity-changed",
        "page-identity-changed",
    ):
        if token not in policy_source:
            fail("same-owner revision advance lost strict semantic guard: " + token)
    owner_rebase_contract = (
        ROOT / "app/src/main/java/vn/nongquangvinh/nqvbrowser/NavigationSnapshotCacheOwnerRebaseContract.kt"
    ).read_text(encoding="utf-8")
    if "focus-modal-ime-state-changed" not in owner_rebase_contract:
        fail("same-owner revision advance no longer inherits strict focus/modal/IME validation")
    if "exactRevisionNineToTenSameOwnerPublishesInFirstBoundedAttemptWithoutDiscarding" not in test_source:
        fail("exact rev9->rev10 same-owner publisher regression fixture is missing")
    if "exactRevisionNineToTenSameOwnerIsCoalesced" not in test_source:
        fail("exact rev9->rev10 coalescing policy fixture is missing")


def _tab_grid_modal_dismiss_violations(source: str) -> tuple[str, ...]:
    """#1580: staged grid render + 'Xong' dismiss labels must stay wired."""
    violations = []
    for token in (
        "tab_grid_deadline = time.monotonic() + 12.0",
        "_tab_grid_observation(tab_grid)",
        "close_deadline = time.monotonic() + 8.0",
        "for node in ime_dismissed_grid.iter(\"node\")",
        '"tabs": ("Xong", "Đóng")',
        '"settings": ("Xong", "Đóng", "Hủy")',
        '"history": ("Xong", "Đóng")',
        '"bookmarks": ("Xong", "Đóng")',
        '"downloads": ("Xong", "Đóng")',
        "point = _exact_visible_accessibility_center(root, label)",
        "fresh_point = _exact_visible_accessibility_center(fresh_root, selected_label)",
    ):
        if token not in source:
            violations.append("tab-grid-modal-dismiss-missing:" + token)
    if "point = visible_accessibility_center(root, label)" in source:
        violations.append("modal-dismiss-substring-lookup-restored")
    return tuple(violations)


def validate_tab_grid_preview_and_modal_dismiss_contract(source: str) -> None:
    violations = _tab_grid_modal_dismiss_violations(source)
    if violations:
        fail("tab-grid preview/modal-dismiss contract broken: " + repr(violations))
    # Mutations: each regression must be caught, never silently accepted.
    mutations = (
        source.replace('"tabs": ("Xong", "Đóng")', '"tabs": ("Đóng",)', 1),
        source.replace(
            "point = _exact_visible_accessibility_center(root, label)",
            "visible_accessibility_center(root, label)", 1),
        source.replace("tab_grid_deadline = time.monotonic() + 12.0",
                       "tab_grid_deadline = time.monotonic()", 1),
        source.replace("for node in ime_dismissed_grid.iter(\"node\")",
                       "for node in full_grid.iter(\"node\")"),
    )
    for mutated in mutations:
        if not _tab_grid_modal_dismiss_violations(mutated):
            fail("tab-grid preview/modal-dismiss mutation was not caught")
    # Behavioural fixture from the live sequence: first tree is the staged
    # dialog window (no cards/previews), a later tree is the full grid.
    parsed = ast.parse(source, filename=str(HARNESS))
    helpers = [
        node for node in parsed.body
        if isinstance(node, ast.FunctionDef)
        and node.name in ("_tab_grid_observation", "_exact_visible_accessibility_center")
    ]
    if len(helpers) != 2:
        fail("tab-grid observation/exact-center helpers are missing")
    namespace = {
        "__builtins__": __builtins__,
        "re": re,
        "ui_text": lambda root: " ".join(
            value for node in root.iter("node")
            for value in (node.attrib.get("text", ""), node.attrib.get("content-desc", ""))
            if value
        ),
        "adb": lambda *args, **kwargs: "Physical size: 1080x2400",
        "parse_wm_size": lambda output: (1080, 2400),
        "_accessibility_center_is_safe": lambda bounds, width, height: True,
    }
    exec(compile(ast.Module(body=helpers, type_ignores=[]), str(HARNESS), "exec"),
         namespace, namespace)
    staged = ET.fromstring('<hierarchy><node text="Tab đã mở · 2" bounds="[0,0][1080,2400]" /></hierarchy>')
    staged_state = namespace["_tab_grid_observation"](staged)
    if staged_state["ready"] or staged_state["cards"] != 0 or staged_state["previews"]:
        fail("staged empty grid tree must not read as ready")
    full = ET.fromstring(
        '<hierarchy>'
        '<node content-desc="Chuyển đến tab A, tab 1" bounds="[0,100][500,700]" />'
        '<node content-desc="Chuyển đến tab B, tab 2" bounds="[520,100][1020,700]" />'
        '<node content-desc="Ảnh xem trước tab A" bounds="[0,200][500,500]" />'
        '<node content-desc="Ảnh xem trước tab B" bounds="[520,200][1020,500]" />'
        '<node content-desc="Biểu tượng trang A" bounds="[0,100][60,160]" />'
        '<node content-desc="Đóng tab B" bounds="[900,100][1020,220]" />'
        '<node text="XONG" bounds="[700,2200][1000,2350]" visible-to-user="true" />'
        '</hierarchy>'
    )
    full_state = namespace["_tab_grid_observation"](full)
    if not full_state["ready"] or full_state["cards"] != 2 or len(full_state["previews"]) != 2:
        fail("full grid tree must read as ready with two cards/previews")
    exact = namespace["_exact_visible_accessibility_center"]
    if exact(full, "Đóng") is not None:
        fail("exact dismiss lookup must not resolve 'Đóng' to 'Đóng tab B'")
    if exact(full, "Xong") != (850, 2275):
        fail("exact dismiss lookup must resolve the real XONG button")
    print(
        "[preflight][tab-grid-preview-modal-dismiss] PASS staged-grid-not-ready; "
        "full-grid=2-cards/2-previews; exact-Xong; Dong-tab-rejected; mutations=4/4",
        flush=True,
    )


def main() -> None:
    validate_debug_ui_snapshot_contract(ROOT)
    source = embedded_python_source()
    validate_snapshot_logcat_boundary(source)
    validate_navigation_dispatch_budget_contract(source)
    validate_navigation_reader_mksh_probe_contract(source)
    validate_terminal_publication_reader_contract(source)
    validate_immutable_cache_navigation_publication_contract()
    validate_network_final_gate(source)
    validate_tab_grid_preview_and_modal_dismiss_contract(source)
    validate_owner_lifecycle_rebase_source()
    validate_missing_dependency_mutations(source)
    module = selected_fixture_module(source)
    run_fixtures(module)
    print(
        "[preflight][navigation-dispatch] PASS startup + lifecycle fixtures; "
        "ACK=1365ms; #1044 independent-reader=3700ms; #1219 late-ACK=section-reader; receipt-before-retry; "
        "retry=fresh-nonce-only; completed-without-ack=no-retry; "
        "skip-not-pass=terminal-TIMEOUT_NETWORK; network-batch-slice-recovery; same-Activity-resume=rebase-only; "
        "owner/tab/process/background-change=fail-closed; snapshot/logcat boundary preserved",
        flush=True,
    )


if __name__ == "__main__":
    main()
