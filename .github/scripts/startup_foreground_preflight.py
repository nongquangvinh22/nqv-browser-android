"""Pre-build contract and mutation fixtures for cold-start foreground readiness."""
from __future__ import annotations

import ast
import re
from pathlib import Path

from startup_foreground_policy import run_startup_foreground_fixtures

HARNESS = Path(".github/scripts/verify-emulator-ui.sh")
EMBEDDED_RE = re.compile(
    r"(?ms)^PYTHONUNBUFFERED=1 python3 -u - <<'PY'\r?\n(.*?)^[ \t]*PY[ \t]*$"
)


def _functions(source):
    tree = ast.parse(source, filename="verify-emulator-ui.sh::startup-runtime")
    return {
        node.name: node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def contract_violations(source):
    try:
        functions = _functions(source)
    except SyntaxError as error:
        return ("startup-runtime-syntax:" + str(error),)
    wait_node = functions.get("wait_for_start_page_until_ready")
    if wait_node is None:
        return ("startup-readiness-wait-function-missing",)
    calls = [node for node in ast.walk(wait_node) if isinstance(node, ast.Call)]
    app_view_calls = [
        node for node in calls
        if isinstance(node.func, ast.Name) and node.func.id == "application_ui_tree_snapshot"
    ]
    if len(app_view_calls) != 1:
        return ("startup-requires-app-owned-snapshot",)
    require_web_dom = [
        keyword for keyword in app_view_calls[0].keywords
        if keyword.arg == "require_web_dom"
        and isinstance(keyword.value, ast.Constant)
        and keyword.value.value is True
    ]
    if len(require_web_dom) != 1:
        return ("startup-requires-complete-web-dom",)
    if len([
        node for node in calls
        if isinstance(node.func, ast.Name) and node.func.id == "read_startup_foreground_window_state"
    ]) != 1:
        return ("startup-live-activity-focus-probe-missing",)
    if len([
        node for node in calls
        if isinstance(node.func, ast.Name) and node.func.id == "classify_startup_foreground_sample"
    ]) != 1:
        return ("startup-owner-focus-classifier-missing",)
    if len([
        node for node in calls
        if isinstance(node.func, ast.Name) and node.func.id == "StartupForegroundTracker"
    ]) != 1:
        return ("startup-stable-owner-tracker-missing",)
    if len([
        node for node in calls
        if isinstance(node.func, ast.Attribute) and node.func.attr == "observe"
        and isinstance(node.func.value, ast.Name) and node.func.value.id == "tracker"
    ]) != 1:
        return ("startup-stable-owner-signature-missing",)
    if len([
        node for node in calls
        if isinstance(node.func, ast.Name) and node.func.id == "startup_foreground_deadline_outcome"
    ]) != 1:
        return ("startup-deadline-fail-closed-outcome-missing",)
    if len([
        node for node in calls
        if isinstance(node.func, ast.Name) and node.func.id == "startup_page_marker_details"
    ]) != 1:
        return ("startup-home-page-marker-contract-missing",)
    loops = [
        node for node in ast.walk(wait_node)
        if isinstance(node, ast.While)
        and isinstance(node.test, ast.Compare)
        and isinstance(node.test.left, ast.Call)
        and isinstance(node.test.left.func, ast.Attribute)
        and node.test.left.func.attr == "monotonic"
        and isinstance(node.test.left.func.value, ast.Name)
        and node.test.left.func.value.id == "time"
        and len(node.test.ops) == 1 and isinstance(node.test.ops[0], ast.Lt)
        and len(node.test.comparators) == 1
        and isinstance(node.test.comparators[0], ast.Name)
        and node.test.comparators[0].id == "deadline"
    ]
    if len(loops) != 1:
        return ("startup-original-absolute-deadline-not-preserved",)
    if any(
        isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        and node.func.attr == "sleep" and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "time"
        for node in calls
    ):
        return ("startup-fixed-sleep-is-not-state-wait",)
    return ()


def _mutate_call(source, function_name, predicate, mutate):
    tree = ast.parse(source)
    functions = [
        node for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == function_name
    ]
    if len(functions) != 1:
        raise AssertionError("startup mutation expected one function " + function_name)
    matches = [
        node for node in ast.walk(functions[0])
        if isinstance(node, ast.Call) and predicate(node)
    ]
    if len(matches) != 1:
        raise AssertionError("startup mutation expected one live call in " + function_name)
    mutate(matches[0])
    ast.fix_missing_locations(tree)
    return ast.unparse(tree)


def run_mutation_fixtures(source):
    cases = (
        (
            "replace-app-owned-source-with-uia",
            lambda node: isinstance(node.func, ast.Name) and node.func.id == "application_ui_tree_snapshot",
            lambda node: setattr(node.func, "id", "uiautomator_snapshot"),
            "startup-requires-app-owned-snapshot",
        ),
        (
            "bypass-owner-focus-classifier",
            lambda node: isinstance(node.func, ast.Name) and node.func.id == "classify_startup_foreground_sample",
            lambda node: setattr(node.func, "id", "classify_startup_foreground_sample_removed"),
            "startup-owner-focus-classifier-missing",
        ),
        (
            "remove-stable-owner-sample-tracker",
            lambda node: isinstance(node.func, ast.Attribute) and node.func.attr == "observe",
            lambda node: setattr(node.func, "attr", "observe_without_stability"),
            "startup-stable-owner-signature-missing",
        ),
        (
            "bypass-deadline-fail-closed",
            lambda node: isinstance(node.func, ast.Name) and node.func.id == "startup_foreground_deadline_outcome",
            lambda node: setattr(node.func, "id", "startup_foreground_deadline_outcome_removed"),
            "startup-deadline-fail-closed-outcome-missing",
        ),
    )
    for label, predicate, mutate, expected in cases:
        mutant = _mutate_call(source, "wait_for_start_page_until_ready", predicate, mutate)
        observed = contract_violations(mutant)
        if not any(item.startswith(expected) for item in observed):
            raise AssertionError(
                label + " escaped startup contract; expected=" + expected
                + "; observed=" + repr(observed)
            )


def main():
    if not HARNESS.is_file():
        raise SystemExit("startup foreground harness source is missing")
    match = EMBEDDED_RE.search(HARNESS.read_text(encoding="utf-8"))
    if not match:
        raise SystemExit("could not extract the live embedded acceptance runtime")
    embedded = match.group(1)
    violations = contract_violations(embedded)
    if violations:
        raise SystemExit("startup foreground contract is incomplete: " + repr(violations))
    run_startup_foreground_fixtures()
    run_mutation_fixtures(embedded)
    print(
        "[preflight][startup-foreground-contract] PASS app-owned nonce-bound DOM; "
        "PID/resumed-Activity/window-focus owner; stable two-sample start-page; "
        "absolute-deadline fail-closed; mutations=4/4",
        flush=True,
    )


if __name__ == "__main__":
    main()
