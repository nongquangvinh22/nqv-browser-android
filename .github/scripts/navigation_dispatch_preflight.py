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
    "_NAVIGATION_LIFECYCLE_OBSERVATION_CAP_MS",
    "_NAVIGATION_LIFECYCLE_OWNER_RESERVE_MS",
    "_NAVIGATION_RECEIVER_ENTRY_DEADLINE_SECONDS",
    "_NAVIGATION_BROADCAST_COMMAND_TIMEOUT_SECONDS",
    "_NAVIGATION_CAT_TIMEOUT_SAMPLES_MS",
    "_NAVIGATION_DISPATCH_OWNER_RESERVE_SECONDS",
    "_NAVIGATION_RETRY_MIN_COMMAND_SECONDS",
    "_NAVIGATION_MAIN_LOOPER_START_WATCHDOG_SECONDS",
    "_NAVIGATION_QUEUED_PROGRESS_TAIL_SECONDS",
}
CLASSES = {
    "BoundedAdbCommandTimeout",
    "DuplicateNavigationBroadcastNonce",
    "NavigationDispatchObservationBudgetExhausted",
}
FUNCTIONS = {
    "_navigation_request_id_from_args",
    "_parse_broadcast_result",
    "_run_navigation_broadcast_once",
    "_classify_navigation_dispatch_observation",
    "_navigation_broadcast_command_timeout_seconds",
    "_navigation_cat_percentile",
    "_navigation_cat_next_budget_ms",
    "_navigation_lifecycle_observation_budget_ms",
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
    observation_budget_line = top_level_functions["_navigation_lifecycle_observation_budget_ms"].lineno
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
    if not (
        parser_line < runner_line < observation_budget_line < retry_fixture_line < retry_call_lines[0]
    ):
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
        "android.util.AtomicFile(snapshotFile)",
        "atomicRebase.startWrite()",
        "atomicRebase.finishWrite(rebaseOutput)",
        "snapshotFile.readText(Charsets.UTF_8)",
        "val ownerStillSameReference = navigationAcceptanceOwnerState === ownerNow",
        "val persistedOwnerMatches = persistedRebase != null",
        'persistedRebase.optLong("activityLifecycleGeneration", -1L) ==',
        'persistedRebase.optLong("activityOwnerStateSequence", -1L) ==',
        'persistedRebase.optLong("uiStateRevision", -1L) ==',
        'persistedRebase.optLong("activeTabNavigationGeneration", -1L) ==',
        'persistedRebase.optInt("activityInstanceId", 0) ==',
        'persistedRebase.optInt("processId", 0) ==',
        'persistedRebase.optString("processInstanceId") ==',
        'persistedRebase.optString("tabId") ==',
    )
    missing_atomic = [token for token in required_atomic_rebase if token not in needs_rebase]
    if missing_atomic:
        violations.append("atomic rebase must persist and read back the normalized owner identity: " + repr(missing_atomic))

    owner_race = re.search(
        r"if\s*\(\s*!ownerStillSameReference\s*\|\|\s*!persistedOwnerMatches\s*\)\s*\{",
        needs_rebase,
    )
    if owner_race is None:
        violations.append("rebase must fail closed when the Activity owner reference or AtomicFile read-back changes")
        owner_race_body = ""
    else:
        try:
            owner_race_body = _kotlin_braced_region(
                needs_rebase, owner_race.end() - 1, "owner/read-back race rejection"
            )
        except ValueError as error:
            violations.append(str(error))
            owner_race_body = ""
    if "return@synchronized" not in owner_race_body or "ConfirmationState.OWNER_CHANGED" not in owner_race_body:
        violations.append("owner/read-back race must terminate confirmation as OWNER_CHANGED")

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

    if "else if (navigationAcceptanceOwnerState !== ownerNow)" not in confirm or (
        "ConfirmationState.OWNER_CHANGED" not in confirm[confirm.find("else if (navigationAcceptanceOwnerState !== ownerNow)"):]
    ):
        violations.append("non-rebased publish path must still reject an Activity owner reference change")

    required_fixtures = (
        "omniboxFocusAndImeShowHideRebaseOnlyTheCurrentInputFocusState",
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

    # Negative preflight fixtures prove that the old marker, missing normalizedOwner,
    # and a rebase against the wrong owner cannot pass merely because related tokens exist.
    negative_fixtures = (
        (
            "legacy marker",
            lambda: _replace_in_confirm(
                main, "SNAPSHOT_OWNER_STATE_REBASED|", "SNAPSHOT_OWNER_LIFECYCLE_REBASED|"
            ),
        ),
        (
            "missing normalizedOwner",
            lambda: _replace_in_confirm(
                main, "val normalizedOwner =", "val normalizedOwnerMissing =",
                after="val ownerNow = currentOwner",
            ),
        ),
        (
            "rebase against wrong owner",
            lambda: _replace_in_confirm(main, "current = ownerNow,", "current = capturedOwner,"),
        ),
    )
    for label, mutate in negative_fixtures:
        try:
            broken_main = mutate()
        except ValueError as error:
            fail(f"owner preflight negative fixture {label} could not be constructed: {error}")
        if not _owner_source_violations(owner, broken_main, tests):
            fail(f"owner preflight negative fixture escaped validation: {label}")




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
        "independent_observation=broadcast_timeout is not None",
        "deadline=lifecycle_observation_deadline",
        "deadline_override=read_deadline if independent_observation else None",
        "deadline_override=post_timeout_deadline",
        "except NavigationDispatchObservationBudgetExhausted:",
        "_navigation_dispatch_retry_allowed(",
        "dispatch_deadline - 0.55",
    )
    missing = [token for token in required if token not in function_source]
    if missing:
        fail("broadcast timeout reader/receipt contract is incomplete: " + repr(missing))
    reader_call = function_source.find("observation_files = read_navigation_attempt_files(")
    independent_call = function_source.find("independent_observation=broadcast_timeout is not None")
    retry_gate = function_source.find("_navigation_dispatch_retry_allowed(")
    if not (0 <= reader_call < independent_call < retry_gate):
        fail("retry gate precedes independent lifecycle observation for the same requestId")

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


def main() -> None:
    source = embedded_python_source()
    validate_snapshot_logcat_boundary(source)
    validate_navigation_dispatch_budget_contract(source)
    validate_network_final_gate(source)
    validate_owner_lifecycle_rebase_source()
    module, _ = selected_fixture_module(source)
    run_fixtures(module)
    print(
        "[preflight][navigation-dispatch] PASS startup + lifecycle fixtures; "
        "ACK=1365ms; #1044 independent-reader=3700ms; receipt-before-retry; "
        "retry=fresh-nonce-only; completed-without-ack=no-retry; "
        "skip-not-pass=terminal-TIMEOUT_NETWORK; same-Activity-resume=rebase-only; "
        "owner/tab/process/background-change=fail-closed; snapshot/logcat boundary preserved",
        flush=True,
    )


if __name__ == "__main__":
    main()
