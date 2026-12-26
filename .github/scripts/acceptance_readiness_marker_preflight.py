#!/usr/bin/env python3
"""Execute the exact embedded readiness reader in verify-emulator-ui.sh before device boot."""
import ast
import builtins
import copy
import dis
import json
import math
import re
import subprocess
import tempfile
import time
import types
from pathlib import Path

HARNESS = Path(".github/scripts/verify-emulator-ui.sh")
PACKAGE = "vn.nongquangvinh.nqvbrowser"
READY_PATH = "cache/nqv-acceptance-snapshot-ready-main.json"


class BoundedAdbCommandTimeout(RuntimeError):
    pass


def _runtime_global_loads(code):
    """Collect true global/name loads from a function and all nested code objects."""
    pending = [code]
    seen = set()
    names = set()
    while pending:
        current = pending.pop()
        if current in seen:
            continue
        seen.add(current)
        for instruction in dis.get_instructions(current):
            if instruction.opname in ("LOAD_GLOBAL", "LOAD_NAME"):
                names.add(instruction.argval)
        pending.extend(
            value for value in current.co_consts
            if isinstance(value, types.CodeType)
        )
    return names


def require_runtime_dependency_closure(selected, namespace):
    """Fail before fixtures run when extracted functions lack a runtime global."""
    required = set()
    for node in selected:
        required.update(_runtime_global_loads(namespace[node.name].__code__))
    missing = sorted(
        name for name in required
        if name not in namespace and not hasattr(builtins, name)
    )
    if missing:
        raise AssertionError(
            "Embedded readiness runtime namespace has unresolved global dependencies: " +
            repr(missing)
        )


def assert_runtime_dependency_binding_is_required(selected, namespace):
    """Prove that the closure check catches the exact missing-math regression."""
    broken = dict(namespace)
    broken.pop("math", None)
    try:
        require_runtime_dependency_closure(selected, broken)
    except AssertionError as error:
        if "math" not in str(error):
            raise AssertionError(
                "Runtime dependency mutation was rejected for the wrong name: " + str(error)
            ) from error
    else:
        raise AssertionError("Runtime dependency closure did not reject a missing math binding")


def extract_runtime_functions():
    source = HARNESS.read_text(encoding="utf-8")
    match = re.search(
        r"(?ms)^PYTHONUNBUFFERED=1 python3 -u - <<'PY'\r?\n(.*?)^[ \t]*PY[ \t]*$",
        source,
    )
    if not match:
        raise AssertionError("Could not find the embedded emulator Python runtime")
    embedded = match.group(1)
    tree = ast.parse(embedded, filename=str(HARNESS) + "::embedded-runtime")
    math_imports = [
        node for node in tree.body
        if isinstance(node, ast.Import)
        and any(alias.name == "math" and alias.asname is None for alias in node.names)
    ]
    if len(math_imports) != 1:
        raise AssertionError(
            "Embedded readiness runtime must have exactly one live top-level 'import math'; " +
            "found=" + str(len(math_imports))
        )
    names = {
        "_validate_acceptance_snapshot_focus_owner",
        "_validate_acceptance_snapshot_readiness",
        "_acceptance_readiness_read_budget_available",
        "_classify_acceptance_readiness_marker_result",
        "_acceptance_readiness_identity_problems",
        "_acceptance_snapshot_write_sequence_regressed",
        "wait_for_acceptance_snapshot_ready",
    }
    selected = [
        node for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in names
    ]
    counts = {name: sum(node.name == name for node in selected) for name in names}
    duplicate_names = sorted(name for name, count in counts.items() if count != 1)
    found = set(name for name, count in counts.items() if count == 1)
    if duplicate_names or found != names:
        raise AssertionError(
            "Embedded readiness runtime definitions must be unique: missing=" +
            repr(sorted(names - found)) + "; nonUnique=" + repr(duplicate_names)
        )
    namespace = {
        "json": json,
        "math": math,
        "subprocess": subprocess,
        "time": time,
        "Path": Path,
        "BoundedAdbCommandTimeout": BoundedAdbCommandTimeout,
        # These are supplied by the preflight fixture immediately before reader calls.
        "bounded_adb_command": None,
        "out": None,
    }
    exec(compile(ast.Module(body=selected, type_ignores=[]), str(HARNESS), "exec"), namespace)
    require_runtime_dependency_closure(selected, namespace)
    assert_runtime_dependency_binding_is_required(selected, namespace)
    return namespace, {node.name: node for node in selected}


def _nodes(root, predicate):
    return [node for node in ast.walk(root) if predicate(node)]


def _one(root, predicate, marker):
    matches = _nodes(root, predicate)
    if len(matches) != 1:
        raise AssertionError(
            "Embedded readiness reader contract marker '" + marker +
            "' expected exactly one live-source match; found=" + str(len(matches))
        )
    return matches[0]


def _name(node, value):
    return isinstance(node, ast.Name) and node.id == value


def _string(node, value):
    return isinstance(node, ast.Constant) and node.value == value


def _state_equals(node, value):
    return (
        isinstance(node, ast.Compare)
        and _name(node.left, "last_read_state")
        and len(node.ops) == 1 and isinstance(node.ops[0], ast.Eq)
        and len(node.comparators) == 1 and _string(node.comparators[0], value)
    )


def _is_elif_descendant(root, target):
    for parent in _nodes(root, lambda item: isinstance(item, ast.If)):
        branch = parent
        while len(branch.orelse) == 1 and isinstance(branch.orelse[0], ast.If):
            branch = branch.orelse[0]
            if branch is target:
                return True
    return False


def _containing_statement_suite(root, target):
    for parent in ast.walk(root):
        for field in ("body", "orelse", "finalbody"):
            suite = getattr(parent, field, None)
            if isinstance(suite, list) and any(statement is target for statement in suite):
                return suite
    return None


def _sequence_terminal_branch(node, expected_state="sequence-regressed-state"):
    return (
        isinstance(node, ast.If)
        and _state_equals(node.test, expected_state)
    )


def require_reader_contract(wait_node, sequence_node):
    if not isinstance(wait_node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        raise AssertionError("Embedded readiness reader contract marker 'wait-function' missing")
    if not isinstance(sequence_node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        raise AssertionError("Embedded readiness reader contract marker 'sequence-helper' missing")

    replace_branch = _one(
        wait_node,
        lambda node: isinstance(node, ast.If) and _state_equals(node.test, "replace-in-progress"),
        "replacement-retry-branch",
    )
    if not _is_elif_descendant(wait_node, replace_branch):
        raise AssertionError("Embedded readiness reader contract marker 'replacement-retry-branch' is not an elif branch")
    _one(
        replace_branch,
        lambda node: isinstance(node, ast.AugAssign)
        and _name(node.target, "replace_retries")
        and isinstance(node.op, ast.Add)
        and isinstance(node.value, ast.Constant) and node.value.value == 1,
        "replace-retry-counter-increment",
    )
    retry_limit = _one(
        replace_branch,
        lambda node: isinstance(node, ast.If)
        and isinstance(node.test, ast.Compare)
        and _name(node.test.left, "replace_retries")
        and len(node.test.ops) == 1 and isinstance(node.test.ops[0], ast.Gt)
        and len(node.test.comparators) == 1
        and isinstance(node.test.comparators[0], ast.Constant)
        and node.test.comparators[0].value == 2,
        "replace-retry-limit",
    )
    _one(
        retry_limit,
        lambda node: isinstance(node, ast.Assign)
        and any(_name(target, "last_read_state") for target in node.targets)
        and _string(node.value, "replace-in-progress-exhausted"),
        "replace-retry-exhausted-state",
    )
    _one(
        retry_limit,
        lambda node: isinstance(node, ast.Break) and node in retry_limit.body,
        "replace-retry-limit-break",
    )

    sequence_guard = _one(
        wait_node,
        lambda node: isinstance(node, ast.If)
        and isinstance(node.test, ast.Call)
        and _name(node.test.func, "_acceptance_snapshot_write_sequence_regressed")
        and len(node.test.args) == 2
        and _name(node.test.args[0], "sequence")
        and _name(node.test.args[1], "last_seen_sequence"),
        "sequence-regression-branch",
    )
    _one(
        sequence_node,
        lambda node: isinstance(node, ast.Return)
        and isinstance(node.value, ast.Compare)
        and _name(node.value.left, "sequence")
        and len(node.value.ops) == 1 and isinstance(node.value.ops[0], ast.Lt)
        and len(node.value.comparators) == 1
        and _name(node.value.comparators[0], "last_seen_sequence"),
        "sequence-monotonicity-guard",
    )
    regression_state = _one(
        sequence_guard,
        lambda node: isinstance(node, ast.Assign)
        and any(_name(target, "last_read_state") for target in node.targets)
        and _string(node.value, "sequence-regressed-state"),
        "sequence-regressed-state",
    )
    regression_diagnostic = _one(
        sequence_guard,
        lambda node: isinstance(node, ast.Assign)
        and any(_name(target, "last_error") for target in node.targets)
        and _string(node.value, "readiness-write-sequence-regressed"),
        "sequence-regressed-diagnostic",
    )
    sequence_tracking = _one(
        wait_node,
        lambda node: isinstance(node, ast.Assign)
        and any(_name(target, "last_seen_sequence") for target in node.targets)
        and isinstance(node.value, ast.Call)
        and _name(node.value.func, "max")
        and len(node.value.args) == 2
        and _name(node.value.args[0], "last_seen_sequence")
        and _name(node.value.args[1], "sequence")
        and _containing_statement_suite(wait_node, node) is sequence_guard.orelse,
        "sequence-tracking-update",
    )
    structural_validation = _one(
        wait_node,
        lambda node: isinstance(node, ast.Assign)
        and any(_name(target, "structural_validation") for target in node.targets)
        and isinstance(node.value, ast.Call)
        and _name(node.value.func, "_validate_acceptance_snapshot_readiness"),
        "sequence-structural-validation",
    )
    terminal_branch = _one(
        sequence_guard,
        lambda node: isinstance(node, ast.If) and _state_equals(node.test, "sequence-regressed-state"),
        "sequence-terminal-branch",
    )
    terminal_break = _one(
        terminal_branch,
        lambda node: isinstance(node, ast.Break) and node in terminal_branch.body,
        "sequence-terminal-break",
    )
    sequence_suite = sequence_guard.body
    if (
        regression_state not in sequence_suite
        or regression_diagnostic not in sequence_suite
        or terminal_branch not in sequence_suite
        or sequence_suite.index(regression_state) >= sequence_suite.index(regression_diagnostic)
        or sequence_suite.index(regression_diagnostic) >= sequence_suite.index(terminal_branch)
    ):
        raise AssertionError(
            "Embedded readiness reader contract marker 'sequence-terminal-order' "
            "must test sequence, assign sequence-regressed-state and its diagnostic, then check that state in the same suite"
        )
    if terminal_break not in terminal_branch.body:
        raise AssertionError("Embedded readiness reader contract marker 'sequence-terminal-break' must directly break the poll loop")
    sequence_suite = sequence_guard.orelse
    if (
        _containing_statement_suite(wait_node, structural_validation) is not sequence_suite
        or sequence_suite.index(sequence_tracking) >= sequence_suite.index(structural_validation)
    ):
        raise AssertionError(
            "Embedded readiness reader contract marker 'sequence-tracking-before-validation' "
            "must advance last_seen_sequence before structural validation, uptime, or ready return"
        )

    _one(
        wait_node,
        lambda node: isinstance(node, ast.If)
        and isinstance(node.test, ast.Compare)
        and isinstance(node.test.left, ast.Call)
        and _name(node.test.left.func, "len")
        and len(node.test.left.args) == 1
        and _name(node.test.left.args[0], "uptime_fields")
        and len(node.test.ops) == 1
        and isinstance(node.test.ops[0], ast.Lt)
        and len(node.test.comparators) == 1
        and isinstance(node.test.comparators[0], ast.Constant)
        and node.test.comparators[0].value == 2
        and any(
            isinstance(statement, ast.Raise)
            and isinstance(statement.exc, ast.Call)
            and _name(statement.exc.func, "ValueError")
            and len(statement.exc.args) == 1
            and _string(statement.exc.args[0], "device-uptime-output-missing-fields")
            for statement in node.body
        ),
        "uptime-fields-guard",
    )
    _one(
        wait_node,
        lambda node: isinstance(node, ast.Call)
        and _name(node.func, "_acceptance_readiness_read_budget_available")
        and len(node.args) == 1 and _name(node.args[0], "remaining"),
        "read-budget-gate",
    )
    _one(
        wait_node,
        lambda node: isinstance(node, ast.Assign)
        and any(_name(target, "classified") for target in node.targets)
        and isinstance(node.value, ast.Call)
        and _name(node.value.func, "_classify_acceptance_readiness_marker_result")
        and len(node.value.args) == 2
        and _name(node.value.args[0], "ready_path")
        and _name(node.value.args[1], "read_result")
        and not node.value.keywords
        and _containing_statement_suite(wait_node, node) is not None
        and any(
            isinstance(parent, ast.Try)
            and any(statement is node for statement in parent.body)
            for parent in ast.walk(wait_node)
        ),
        "marker-result-classifier",
    )


def assert_contract_mutations_are_rejected(runtime):
    def mutate_retry_branch(wait, helper):
        branch = _one(wait, lambda n: isinstance(n, ast.If) and _state_equals(n.test, "replace-in-progress"),
                      "mutation-target-replacement-branch")
        branch.test = ast.Constant(value=False)

    def mutate_retry_increment(wait, helper):
        branch = _one(wait, lambda n: isinstance(n, ast.If) and _state_equals(n.test, "replace-in-progress"),
                      "mutation-target-replacement-branch")
        increment = _one(branch, lambda n: isinstance(n, ast.AugAssign) and _name(n.target, "replace_retries")
                         and isinstance(n.op, ast.Add) and isinstance(n.value, ast.Constant) and n.value.value == 1,
                         "mutation-target-retry-increment")
        branch.body.remove(increment)

    def mutate_retry_limit(wait, helper):
        branch = _one(wait, lambda n: isinstance(n, ast.If) and _state_equals(n.test, "replace-in-progress"),
                      "mutation-target-replacement-branch")
        limit = _one(branch, lambda n: isinstance(n, ast.If) and isinstance(n.test, ast.Compare)
                     and _name(n.test.left, "replace_retries") and len(n.test.ops) == 1
                     and isinstance(n.test.ops[0], ast.Gt) and len(n.test.comparators) == 1
                     and isinstance(n.test.comparators[0], ast.Constant) and n.test.comparators[0].value == 2,
                     "mutation-target-retry-limit")
        limit.test.ops[0] = ast.GtE()

    def mutate_sequence_guard(wait, helper):
        result = _one(helper, lambda n: isinstance(n, ast.Return) and isinstance(n.value, ast.Compare)
                      and _name(n.value.left, "sequence") and len(n.value.ops) == 1
                      and isinstance(n.value.ops[0], ast.Lt) and len(n.value.comparators) == 1
                      and _name(n.value.comparators[0], "last_seen_sequence"),
                      "mutation-target-sequence-comparison")
        result.value.ops[0] = ast.GtE()

    def mutate_sequence_state(wait, helper):
        guard = _one(wait, lambda n: isinstance(n, ast.If) and isinstance(n.test, ast.Call)
                     and _name(n.test.func, "_acceptance_snapshot_write_sequence_regressed"),
                     "mutation-target-sequence-branch")
        assignment = _one(guard, lambda n: isinstance(n, ast.Assign)
                          and any(_name(t, "last_read_state") for t in n.targets)
                          and _string(n.value, "sequence-regressed-state"),
                          "mutation-target-sequence-state")
        assignment.value = ast.Constant(value="sequence-accepted")

    def mutate_sequence_tracking_order(wait, helper):
        guard = _one(
            wait,
            lambda n: isinstance(n, ast.If)
            and isinstance(n.test, ast.Call)
            and _name(n.test.func, "_acceptance_snapshot_write_sequence_regressed"),
            "mutation-target-sequence-branch",
        )
        suite = guard.orelse
        tracking = _one(
            wait,
            lambda n: isinstance(n, ast.Assign)
            and any(_name(target, "last_seen_sequence") for target in n.targets)
            and isinstance(n.value, ast.Call)
            and _name(n.value.func, "max")
            and len(n.value.args) == 2
            and _name(n.value.args[0], "last_seen_sequence")
            and _name(n.value.args[1], "sequence"),
            "mutation-target-sequence-tracking",
        )
        validation = _one(
            wait,
            lambda n: isinstance(n, ast.Assign)
            and any(_name(target, "structural_validation") for target in n.targets)
            and isinstance(n.value, ast.Call)
            and _name(n.value.func, "_validate_acceptance_snapshot_readiness"),
            "mutation-target-structural-validation",
        )
        if (
            _containing_statement_suite(wait, tracking) is not suite
            or _containing_statement_suite(wait, validation) is not suite
        ):
            raise AssertionError("Sequence tracking mutation targets left the same live-source suite")
        suite.remove(tracking)
        suite.insert(suite.index(validation) + 1, tracking)


    def mutate_sequence_diagnostic(wait, helper):
        guard = _one(
            wait,
            lambda n: isinstance(n, ast.If)
            and isinstance(n.test, ast.Call)
            and _name(n.test.func, "_acceptance_snapshot_write_sequence_regressed"),
            "mutation-target-sequence-branch",
        )
        diagnostic = _one(
            guard,
            lambda n: isinstance(n, ast.Assign)
            and any(_name(target, "last_error") for target in n.targets)
            and _string(n.value, "readiness-write-sequence-regressed"),
            "mutation-target-sequence-diagnostic",
        )
        diagnostic.value = ast.Constant(value="wrong-sequence-diagnostic")


    def mutate_uptime_fields_guard(wait, helper):
        guard = _one(
            wait,
            lambda n: isinstance(n, ast.If)
            and isinstance(n.test, ast.Compare)
            and isinstance(n.test.left, ast.Call)
            and _name(n.test.left.func, "len")
            and len(n.test.left.args) == 1
            and _name(n.test.left.args[0], "uptime_fields")
            and len(n.test.ops) == 1
            and isinstance(n.test.ops[0], ast.Lt)
            and len(n.test.comparators) == 1
            and isinstance(n.test.comparators[0], ast.Constant)
            and n.test.comparators[0].value == 2,
            "mutation-target-uptime-fields-guard",
        )
        guard.test.comparators[0] = ast.Constant(value=1)


    def mutate_terminal_state(wait, helper):
        guard = _one(wait, lambda n: isinstance(n, ast.If)
                     and isinstance(n.test, ast.Call)
                     and _name(n.test.func, "_acceptance_snapshot_write_sequence_regressed"),
                     "mutation-target-sequence-guard")
        branch = _one(guard, lambda n: _sequence_terminal_branch(n),
                      "mutation-target-sequence-terminal-branch")
        branch.test.comparators[0] = ast.Constant(value="sequence-regressed")


    def mutate_terminal_break(wait, helper):
        guard = _one(wait, lambda n: isinstance(n, ast.If)
                     and isinstance(n.test, ast.Call)
                     and _name(n.test.func, "_acceptance_snapshot_write_sequence_regressed"),
                     "mutation-target-sequence-guard")
        branch = _one(guard, lambda n: _sequence_terminal_branch(n),
                      "mutation-target-sequence-terminal-branch")
        terminal_break = _one(
            branch,
            lambda n: isinstance(n, ast.Break) and n in branch.body,
            "mutation-target-sequence-terminal-break",
        )
        branch.body.remove(terminal_break)


    def mutate_terminal_order(wait, helper):
        guard = _one(wait, lambda n: isinstance(n, ast.If)
                     and isinstance(n.test, ast.Call)
                     and _name(n.test.func, "_acceptance_snapshot_write_sequence_regressed"),
                     "mutation-target-sequence-guard")
        state_assignment = _one(
            guard,
            lambda n: isinstance(n, ast.Assign)
            and any(_name(t, "last_read_state") for t in n.targets)
            and _string(n.value, "sequence-regressed-state"),
            "mutation-target-sequence-state",
        )
        terminal = _one(guard, lambda n: _sequence_terminal_branch(n),
                        "mutation-target-sequence-terminal-branch")
        guard.body.remove(terminal)
        guard.body.insert(guard.body.index(state_assignment), terminal)


    def mutate_budget(wait, helper):
        call = _one(wait, lambda n: isinstance(n, ast.Call)
                    and _name(n.func, "_acceptance_readiness_read_budget_available")
                    and len(n.args) == 1 and _name(n.args[0], "remaining"),
                    "mutation-target-read-budget")
        call.args[0] = ast.Name(id="remaining_seconds", ctx=ast.Load())

    def mutate_classifier(wait, helper):
        assignment = _one(
            wait,
            lambda n: isinstance(n, ast.Assign)
            and any(_name(target, "classified") for target in n.targets)
            and isinstance(n.value, ast.Call)
            and _name(n.value.func, "_classify_acceptance_readiness_marker_result")
            and len(n.value.args) == 2
            and _name(n.value.args[0], "ready_path")
            and _name(n.value.args[1], "read_result")
            and not n.value.keywords
            and any(
                isinstance(parent, ast.Try)
                and any(statement is n for statement in parent.body)
                for parent in ast.walk(wait)
            ),
            "mutation-target-marker-classifier",
        )
        assignment.value.func = ast.Name(id="_classify_wrong_marker_result", ctx=ast.Load())

    mutation_cases = (
        ("replacement-retry-branch", mutate_retry_branch),
        ("replace-retry-counter-increment", mutate_retry_increment),
        ("replace-retry-limit", mutate_retry_limit),
        ("sequence-monotonicity-guard", mutate_sequence_guard),
        ("sequence-regressed-state", mutate_sequence_state),
        ("sequence-tracking-before-validation", mutate_sequence_tracking_order),
        ("sequence-regressed-diagnostic", mutate_sequence_diagnostic),
        ("uptime-fields-guard", mutate_uptime_fields_guard),
        ("sequence-terminal-branch", mutate_terminal_state),
        ("sequence-terminal-break", mutate_terminal_break),
        ("sequence-terminal-order", mutate_terminal_order),
        ("read-budget-gate", mutate_budget),
        ("marker-result-classifier", mutate_classifier),
    )
    for expected_marker, mutation in mutation_cases:
        wait_copy = copy.deepcopy(runtime["wait_for_acceptance_snapshot_ready"])
        sequence_copy = copy.deepcopy(runtime["_acceptance_snapshot_write_sequence_regressed"])
        original_ast = (
            ast.dump(wait_copy, include_attributes=False),
            ast.dump(sequence_copy, include_attributes=False),
        )
        mutation(wait_copy, sequence_copy)
        mutated_ast = (
            ast.dump(wait_copy, include_attributes=False),
            ast.dump(sequence_copy, include_attributes=False),
        )
        if mutated_ast == original_ast:
            raise AssertionError("AST mutation did not alter its unique live-source target: " + expected_marker)
        try:
            require_reader_contract(wait_copy, sequence_copy)
        except AssertionError as error:
            expected_reason = "contract marker '" + expected_marker + "'"
            if expected_reason not in str(error):
                raise AssertionError(
                    "AST mutation was rejected for the wrong exact contract marker; expected=" +
                    expected_reason + "; actual=" + str(error)
                ) from error
        else:
            raise AssertionError("AST mutation escaped readiness reader contract: " + expected_marker)


def completed(args, return_code, stdout):
    return subprocess.CompletedProcess(args, return_code, stdout=stdout)


def marker_fixture(sequence=342, dock_page_visible=False, **overrides):
    marker = {
        "state": "ready",
        "writeSequence": sequence,
        "activity": "MainActivity",
        "processName": PACKAGE,
        "processInstanceId": "fixture-process-generation",
        "pid": 25020,
        "activityInstanceId": 181474258,
        "activityResumed": True,
        "activityForeground": True,
        "windowHasFocus": True,
        "activityWindowHasFocus": True,
        "modalWindowHasFocus": False,
        "focusOwnerKind": "webview",
        "focusOwnerInstanceId": 54112300,
        "focusOwnerHasFocus": True,
        "focusOwnerHasWindowFocus": True,
        "focusOwnerModalKind": "",
        "modalInstanceIds": [],
        "addressInputHasFocus": False,
        "imeVisible": False,
        "suggestionPopupVisible": False,
        "dockPageVisible": dock_page_visible,
        "webViewHasFocus": True,
        "webViewHasWindowFocus": True,
        "cacheRequestId": "nqv-live-navigation-cache",
        "cacheCapturedAtElapsedRealtimeMs": 2713700,
        "cacheRevision": 273 if sequence == 342 else 272,
        "payloadRevision": 273 if sequence == 342 else 272,
        "uiStateRevision": 173,
        "tabId": "fixture-active-tab",
        "expectedTabId": "fixture-active-tab",
        "pageKind": "home",
        "expectedPageKind": "home",
        "webViewUrl": "about:blank",
        "webViewTitle": "NQV Browser",
        "modalCount": 0,
        "modalKinds": [],
    }
    marker.update(overrides)
    return marker


def readiness_fixture():
    return {
        "pid": 25020,
        "processInstanceId": "fixture-process-generation",
        "activityInstanceId": 181474258,
        "activityLifecycleElapsedRealtimeMs": 2713000,
    }


def run_atomic_replacement(namespace, marker342):
    marker_reads = 0
    sidecars_seen = []
    fake_time = [0.0]
    sleeps = []

    def fake_clock():
        return fake_time[0]

    def fake_sleep(seconds):
        sleeps.append(seconds)
        fake_time[0] += seconds

    def fake_adb(args, timeout=4.0, check=True, return_result=False):
        nonlocal marker_reads
        args = list(args)
        if len(args) >= 2 and args[-2] == "cat" and args[-1] == READY_PATH:
            marker_reads += 1
            if marker_reads == 1:
                result = completed(
                    args, 1, "cat: " + READY_PATH + ": No such file or directory"
                )
            else:
                result = completed(
                    args, 0, json.dumps(marker342, separators=(",", ":"))
                )
            return result if return_result else result.stdout
        if len(args) >= 2 and args[-2] == "ls" and args[-1].endswith(".bak"):
            sidecars_seen.append(".bak")
            result = completed(args, 0, args[-1])
            return result if return_result else result.stdout
        if len(args) >= 2 and args[-2] == "ls" and args[-1].endswith(".new"):
            sidecars_seen.append(".new")
            result = completed(
                args, 1, "ls: " + args[-1] + ": No such file or directory"
            )
            return result if return_result else result.stdout
        if args[-1:] == ["/proc/uptime"]:
            return "2713.8 0.0"
        return ""

    namespace["bounded_adb_command"] = fake_adb
    result = namespace["wait_for_acceptance_snapshot_ready"](
        "normal",
        readiness_fixture(),
        "MainActivity",
        PACKAGE,
        timeout=10.0,
        label="fixture-atomic-replacement",
        clock=fake_clock,
        sleeper=fake_sleep,
    )
    if (
        result.get("accepted") is not True
        or result.get("cacheRevision") != 273
        or result.get("activityInstanceId") != 181474258
        or result.get("readinessAttempts") != 2
        or marker_reads != 2
        or sidecars_seen != [".bak", ".new"]
        or sleeps != [0.16]
    ):
        raise AssertionError(
            "Embedded reader did not reread and accept seq342 after the .bak window: " +
            repr((result, marker_reads, sidecars_seen, sleeps))
        )
    return result


def run_expected_failure(
    namespace, fake_adb, expected_reason,
    expected_read_state=None, expected_last_error=None,
    expected_validation_problem=None,
):
    previous_out = namespace.get("out")
    with tempfile.TemporaryDirectory(prefix="nqv-readiness-preflight-") as temp_dir:
        namespace["out"] = Path(temp_dir)
        namespace["bounded_adb_command"] = fake_adb
        fake_time = [0.0]

        def fake_clock():
            return fake_time[0]

        def fake_sleep(seconds):
            fake_time[0] += seconds

        try:
            namespace["wait_for_acceptance_snapshot_ready"](
                "normal",
                readiness_fixture(),
                "MainActivity",
                PACKAGE,
                timeout=2.0,
                label="fixture-fail-closed",
                clock=fake_clock,
                sleeper=fake_sleep,
            )
        except RuntimeError as error:
            error_text = str(error)
            if expected_reason not in error_text:
                raise AssertionError(
                    "Readiness failure was not classified as " + expected_reason + ": " + error_text
                ) from error
            if expected_read_state is not None and ("readState=" + repr(expected_read_state)) not in error_text:
                raise AssertionError(
                    "Readiness failure ended in the wrong readState; expected=" +
                    repr(expected_read_state) + ": " + error_text
                ) from error
            if expected_last_error is not None and expected_last_error not in error_text:
                raise AssertionError(
                    "Readiness failure lacks the expected lastError diagnostic " +
                    repr(expected_last_error) + ": " + error_text
                ) from error
            if expected_validation_problem is not None and expected_validation_problem not in error_text:
                raise AssertionError(
                    "Readiness failure lacks the expected validation problem " +
                    repr(expected_validation_problem) + ": " + error_text
                ) from error
        else:
            raise AssertionError("Readiness reader returned success for " + expected_reason)
        finally:
            if previous_out is None:
                namespace.pop("out", None)
            else:
                namespace["out"] = previous_out


def run_replacement_retry_limit(namespace):
    previous_out = namespace.get("out")
    marker_reads = 0
    sidecar_reads = []
    fake_time = [0.0]

    def fake_clock():
        return fake_time[0]

    def fake_sleep(seconds):
        fake_time[0] += seconds

    def fake_adb(args, timeout=4.0, check=True, return_result=False):
        nonlocal marker_reads
        args = list(args)
        if len(args) >= 2 and args[-2] == "cat" and args[-1] == READY_PATH:
            marker_reads += 1
            result = completed(args, 1, "cat: " + READY_PATH + ": No such file or directory")
            return result if return_result else result.stdout
        if len(args) >= 2 and args[-2] == "ls" and args[-1].endswith((".bak", ".new")):
            suffix = ".bak" if args[-1].endswith(".bak") else ".new"
            sidecar_reads.append(suffix)
            result = (
                completed(args, 0, args[-1])
                if suffix == ".bak"
                else completed(args, 1, "ls: " + args[-1] + ": No such file or directory")
            )
            return result if return_result else result.stdout
        return ""

    with tempfile.TemporaryDirectory(prefix="nqv-readiness-retry-limit-") as temp_dir:
        namespace["out"] = Path(temp_dir)
        namespace["bounded_adb_command"] = fake_adb
        try:
            namespace["wait_for_acceptance_snapshot_ready"](
                "normal", readiness_fixture(), "MainActivity", PACKAGE,
                timeout=2.0, label="fixture-replacement-retry-limit",
                clock=fake_clock, sleeper=fake_sleep,
            )
        except RuntimeError as error:
            if "replace-in-progress-exhausted" not in str(error):
                raise AssertionError("AtomicFile replacement retry stopped for the wrong reason: " + str(error)) from error
        else:
            raise AssertionError("AtomicFile replacement did not fail closed after the bounded retry allowance")
        finally:
            if previous_out is None:
                namespace.pop("out", None)
            else:
                namespace["out"] = previous_out
    if marker_reads != 3 or sidecar_reads != [".bak", ".new"] * 3:
        raise AssertionError(
            "AtomicFile replacement retry count changed: " +
            repr((marker_reads, sidecar_reads))
        )


def main():
    namespace, runtime = extract_runtime_functions()
    require_reader_contract(
        runtime["wait_for_acceptance_snapshot_ready"],
        runtime["_acceptance_snapshot_write_sequence_regressed"],
    )
    assert_contract_mutations_are_rejected(runtime)

    marker341_passive_host = marker_fixture(
        341,
        dock_page_visible=True,
        focusOwnerKind="dock-page",
        focusOwnerInstanceId=54112301,
        focusOwnerHasFocus=False,
        focusOwnerHasWindowFocus=False,
        dockPageHostInstanceId=54112301,
        dockPageFocusedDescendantInstanceId=0,
        dockPageFocusedDescendantHasFocus=False,
        webViewHasFocus=False,
        webViewHasWindowFocus=False,
    )
    for poll in (48, 49, 50):
        observed = namespace["_classify_acceptance_readiness_marker_result"](
            READY_PATH,
            completed(["adb", "cat", READY_PATH], 0, json.dumps(marker341_passive_host)),
        )
        validation = namespace["_validate_acceptance_snapshot_readiness"](
            observed["marker"], readiness_fixture(), "MainActivity", PACKAGE, 2713800
        )
        if (
            observed.get("sequence") != 341
            or validation["accepted"]
            or "passive-dock-page-cannot-own-focus" not in validation["problems"]
            or "focus-owner-not-focused" not in validation["problems"]
            or "focus-owner-window-not-focused" not in validation["problems"]
        ):
            raise AssertionError(
                "seq341 poll " + str(poll) +
                " must reject the passive, unfocused dock-page host: " + repr(validation)
            )

    dock_descendant = marker_fixture(
        341,
        dock_page_visible=True,
        focusOwnerKind="dock-page-content",
        focusOwnerInstanceId=54112302,
        focusOwnerHasFocus=True,
        focusOwnerHasWindowFocus=True,
        dockPageHostInstanceId=54112301,
        dockPageFocusedDescendantInstanceId=54112302,
        dockPageFocusedDescendantHasFocus=True,
        webViewHasFocus=False,
        webViewHasWindowFocus=False,
    )
    descendant_validation = namespace["_validate_acceptance_snapshot_readiness"](
        dock_descendant, readiness_fixture(), "MainActivity", PACKAGE, 2713800
    )
    if not descendant_validation["accepted"]:
        raise AssertionError(
            "A genuinely focused dock-page descendant must be accepted: " +
            repr(descendant_validation)
        )

    webview_with_visible_dock = marker_fixture(341, dock_page_visible=True)
    webview_validation = namespace["_validate_acceptance_snapshot_readiness"](
        webview_with_visible_dock, readiness_fixture(), "MainActivity", PACKAGE, 2713800
    )
    if not webview_validation["accepted"]:
        raise AssertionError(
            "A focused WebView must remain valid while the dock page is visible: " +
            repr(webview_validation)
        )

    if namespace["_acceptance_readiness_read_budget_available"](0.047):
        raise AssertionError("47ms remaining must remain deadline-no-read")

    missing_text = "cat: " + READY_PATH + ": No such file or directory"
    missing = namespace["_classify_acceptance_readiness_marker_result"](
        READY_PATH, completed(["adb", "cat", READY_PATH], 1, missing_text)
    )
    replacing = namespace["_classify_acceptance_readiness_marker_result"](
        READY_PATH,
        completed(["adb", "cat", READY_PATH], 1, missing_text),
        atomic_sidecars=(".bak",),
    )
    if missing["state"] != "missing-persistent" or replacing["state"] != "replace-in-progress":
        raise AssertionError("Persistent missing and AtomicFile replacement must be distinct")

    permission = namespace["_classify_acceptance_readiness_marker_result"](
        READY_PATH,
        completed(["adb", "cat", READY_PATH], 1, "cat: " + READY_PATH + ": Permission denied"),
    )
    transport = namespace["_classify_acceptance_readiness_marker_result"](
        READY_PATH, completed(["adb", "cat", READY_PATH], 1, "adb: device offline")
    )
    invalid_json = namespace["_classify_acceptance_readiness_marker_result"](
        READY_PATH, completed(["adb", "cat", READY_PATH], 0, "{broken")
    )
    if (
        permission["state"] != "permission-error"
        or transport["state"] != "transport-error"
        or invalid_json["state"] != "invalid-json"
    ):
        raise AssertionError("Permission, transport and malformed JSON must stay distinct")

    base = marker_fixture(342)
    receiver = readiness_fixture()
    owner_cases = (
        ({**base, "processInstanceId": "old-process"}, "process-instance-mismatch"),
        ({**base, "activity": "PrivateActivity"}, "activity-owner-mismatch"),
        ({**base, "processName": PACKAGE + ":private"}, "process-name-mismatch"),
        ({**base, "pid": 25021}, "pid-mismatch"),
        ({**base, "activityInstanceId": 181474259}, "activity-instance-mismatch"),
        ({**base, "expectedTabId": "other-tab"}, "active-tab-mismatch"),
        ({**base, "modalCount": 1}, "modal-state-invalid"),
    )
    for candidate, problem in owner_cases:
        validation = namespace["_validate_acceptance_snapshot_readiness"](
            candidate, receiver, "MainActivity", PACKAGE, 2713800
        )
        if validation["accepted"] or problem not in validation["problems"]:
            raise AssertionError("Wrong owner/state must fail as " + problem + ": " + repr(validation))

    accepted = run_atomic_replacement(namespace, base)
    if accepted["accepted"] is not True or accepted["cacheRevision"] != 273:
        raise AssertionError("Same-owner seq342 focused replacement did not pass")

    # Poll 1 observes sequence 342 but must not return ready yet. Its title
    # validation failure is deliberately non-identity so the loop remains live,
    # while last_seen_sequence must still advance to 342. Poll 2 then replays 341.
    seq = [
        marker_fixture(342, dock_page_visible=True, webViewTitle=""),
        marker_fixture(341),
    ]
    seq_reads = [0]
    sequence_uptime_reads = [0]

    def sequence_adb(args, timeout=4.0, check=True, return_result=False):
        args = list(args)
        if len(args) >= 2 and args[-2] == "cat" and args[-1] == READY_PATH:
            index = min(seq_reads[0], len(seq) - 1)
            seq_reads[0] += 1
            result = completed(args, 0, json.dumps(seq[index], separators=(",", ":")))
            return result if return_result else result.stdout
        if args[-2:] == ["cat", "/proc/uptime"]:
            sequence_uptime_reads[0] += 1
            return "2713.8 0.0"
        return ""

    run_expected_failure(
        namespace, sequence_adb, "sequence-regressed-state",
        expected_read_state="sequence-regressed-state",
        expected_last_error="readiness-write-sequence-regressed",
        expected_validation_problem="readiness-write-sequence-regressed",
    )
    if seq_reads[0] != 2:
        raise AssertionError(
            "Sequence regression fixture must read seq342 then seq341 exactly once: " +
            repr(seq_reads)
        )
    if sequence_uptime_reads[0] != 0:
        raise AssertionError(
            "Sequence regression must be terminal before uptime validation: " +
            repr(sequence_uptime_reads)
        )

    for malformed_uptime in ("", "2713.8"):
        malformed_marker_reads = [0]

        def malformed_uptime_adb(
            args, timeout=4.0, check=True, return_result=False,
            uptime_payload=malformed_uptime,
        ):
            args = list(args)
            if len(args) >= 2 and args[-2] == "cat" and args[-1] == READY_PATH:
                malformed_marker_reads[0] += 1
                result = completed(
                    args, 0, json.dumps(base, separators=(",", ":"))
                )
                return result if return_result else result.stdout
            if args[-2:] == ["cat", "/proc/uptime"]:
                return uptime_payload
            return ""

        run_expected_failure(
            namespace, malformed_uptime_adb, "clock-read-error",
            expected_read_state="clock-read-error",
            expected_last_error="device-uptime-output-missing-fields",
        )
        if malformed_marker_reads[0] != 1:
            raise AssertionError(
                "Malformed uptime must fail closed after its single marker read: " +
                repr((malformed_uptime, malformed_marker_reads[0]))
            )

    run_replacement_retry_limit(namespace)

    def missing_adb(args, timeout=4.0, check=True, return_result=False):
        args = list(args)
        if len(args) >= 2 and args[-2] == "cat" and args[-1] == READY_PATH:
            result = completed(args, 1, missing_text)
            return result if return_result else result.stdout
        if len(args) >= 2 and args[-2] == "ls":
            result = completed(
                args, 1, "ls: " + args[-1] + ": No such file or directory"
            )
            return result if return_result else result.stdout
        return ""

    run_expected_failure(namespace, missing_adb, "missing-persistent")

    print(
        "[preflight][acceptance-readiness-marker] PASS "
        "embedded-reader-executed; atomic-replacement=seq342-read-and-focused-accepted; "
        "seq341-polls48-50=passive-host-rejected; focused-dock-descendant=accepted; webview-visible-dock=accepted; "
        "seq342-validation-pending-then341=terminal-regression-before-uptime; "
        "sequence-tracking-before-validation=AST-and-mutation-guarded; "
        "empty/short-uptime=controlled-clock-read-error; "
        "AST-markers=15/15-unique; AST-mutations=13/13-changed-and-rejected-exactly; "
        "runtime-global-dependencies=closed; missing-math-binding=detected; "
        "old-sequence=FAIL_CLOSED; replacement-retry-limit=3-reads-then-FAIL_CLOSED; "
        "wrong-owner-tab-modal=FAIL_CLOSED; persistent-missing=FAIL_CLOSED; "
        "permission-transport-invalid-json=distinct; deadline-47ms=no-read",
        flush=True,
    )


if __name__ == "__main__":
    main()
