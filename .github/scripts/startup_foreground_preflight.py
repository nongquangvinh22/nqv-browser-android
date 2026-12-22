"""Static contract and mutation fixtures for cold-start foreground readiness."""
from __future__ import annotations

import ast
import re
from pathlib import Path

from startup_foreground_policy import run_startup_foreground_fixtures

HARNESS = Path(".github/scripts/verify-emulator-ui.sh")
POLICY = Path(".github/scripts/startup_foreground_policy.py")
EMBEDDED_RE = re.compile(
    r"(?ms)^PYTHONUNBUFFERED=1 python3 -u - <<'PY'\r?\n(.*?)^[ \t]*PY[ \t]*$"
)


def _functions(source):
    tree = ast.parse(source, filename="startup-foreground-contract")
    return {
        node.name: node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def _calls(node, name):
    return [
        item for item in ast.walk(node)
        if isinstance(item, ast.Call)
        and isinstance(item.func, ast.Name)
        and item.func.id == name
    ]


def policy_contract_violations(source):
    """Validate the shared policy definitions and their live call sites."""
    try:
        tree = ast.parse(source, filename="startup_foreground_policy.py")
    except SyntaxError as error:
        return ("startup-policy-syntax:" + str(error),)
    functions = {
        node.name: node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    for name in (
        "startup_foreground_stable_signature",
        "startup_foreground_owner_identity_matches",
        "startup_foreground_two_sample_guard",
        "classify_startup_foreground_sample",
    ):
        if name not in functions:
            return ("startup-policy-definition-missing:" + name,)
    if len(_calls(functions["classify_startup_foreground_sample"],
                   "startup_foreground_stable_signature")) != 1:
        return ("startup-stable-owner-signature-call-missing",)

    tracker = next((
        node for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "StartupForegroundTracker"
    ), None)
    observe = next((
        node for node in tracker.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "observe"
    ), None) if tracker is not None else None
    if observe is None:
        return ("startup-stable-owner-tracker-observe-missing",)
    if len(_calls(observe, "startup_foreground_owner_identity_matches")) != 1:
        return ("startup-stable-owner-identity-guard-missing",)
    if len(_calls(observe, "startup_foreground_two_sample_guard")) != 1:
        return ("startup-stable-owner-two-sample-call-missing",)

    identity_guard = ast.unparse(functions["startup_foreground_owner_identity_matches"])
    if (
        "previous_signature[1] == current_signature[1]" not in identity_guard
        or "NQV_STARTUP_FOREGROUND_V1" not in identity_guard
    ):
        return ("startup-stable-owner-identity-guard-semantics-missing",)

    two_sample_guard = ast.unparse(functions["startup_foreground_two_sample_guard"])
    if (
        "stable_samples < required_samples" not in two_sample_guard
        or "previous_signature == current_signature" not in two_sample_guard
        or "startup_foreground_owner_identity_matches" not in two_sample_guard
    ):
        return ("startup-stable-owner-two-sample-guard-semantics-missing",)
    return ()


def contract_violations(source):
    """Validate the embedded runtime, including both valid-sample and observation-reset paths."""
    try:
        tree = ast.parse(source, filename="verify-emulator-ui.sh::startup-runtime")
    except SyntaxError as error:
        return ("startup-runtime-syntax:" + str(error),)
    imports = {
        alias.name
        for node in tree.body
        if isinstance(node, ast.ImportFrom) and node.module == "startup_foreground_policy"
        for alias in node.names
    }
    required_imports = {
        "STARTUP_FOREGROUND_STABLE_SAMPLES",
        "StartupForegroundTracker",
        "classify_startup_foreground_sample",
        "startup_foreground_stable_signature",
        "startup_foreground_owner_identity_matches",
        "startup_foreground_two_sample_guard",
        "startup_foreground_deadline_outcome",
        "run_startup_foreground_fixtures",
    }
    missing_imports = sorted(required_imports - imports)
    if missing_imports:
        return ("startup-runtime-policy-import-missing:" + ",".join(missing_imports),)

    functions = {
        node.name: node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    wait = functions.get("wait_for_start_page_until_ready")
    if wait is None:
        return ("startup-readiness-wait-function-missing",)
    calls = [node for node in ast.walk(wait) if isinstance(node, ast.Call)]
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
    if len(_calls(wait, "read_startup_foreground_window_state")) != 1:
        return ("startup-live-activity-focus-probe-missing",)
    if len(_calls(wait, "classify_startup_foreground_sample")) != 1:
        return ("startup-owner-focus-classifier-missing",)
    if len(_calls(wait, "StartupForegroundTracker")) != 1:
        return ("startup-stable-owner-tracker-missing",)
    if len(_calls(wait, "startup_foreground_deadline_outcome")) != 1:
        return ("startup-deadline-fail-closed-outcome-missing",)
    if len(_calls(wait, "startup_page_marker_details")) != 1:
        return ("startup-home-page-marker-contract-missing",)

    observe_calls = [
        node for node in ast.walk(wait)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "observe"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "tracker"
    ]
    valid_sample_calls = [
        node for node in observe_calls
        if node.args and isinstance(node.args[0], ast.Name)
        and node.args[0].id == "last_sample"
    ]
    unavailable_reset_calls = []
    for node in observe_calls:
        if not node.args or not isinstance(node.args[0], ast.Dict):
            continue
        for key, value in zip(node.args[0].keys, node.args[0].values):
            if (
                isinstance(key, ast.Constant) and key.value == "state"
                and isinstance(value, ast.Constant) and value.value == "snapshot-unavailable"
            ):
                unavailable_reset_calls.append(node)
    if len(observe_calls) != 2 or len(valid_sample_calls) != 1:
        return ("startup-stable-owner-two-sample-call-missing",)
    if len(unavailable_reset_calls) != 1:
        return ("startup-stable-owner-snapshot-reset-call-missing",)

    loops = [
        node for node in ast.walk(wait)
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


def _mutate_call(source, function_name, predicate, mutate, class_name=None):
    tree = ast.parse(source)
    scope = None
    if class_name is None:
        matches = [
            node for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == function_name
        ]
        if len(matches) == 1:
            scope = matches[0]
    else:
        classes = [
            node for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == class_name
        ]
        if len(classes) == 1:
            methods = [
                node for node in classes[0].body
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == function_name
            ]
            if len(methods) == 1:
                scope = methods[0]
    if scope is None:
        raise AssertionError("startup mutation expected one scope " + function_name)
    matches = [
        node for node in ast.walk(scope)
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
            "remove-stable-owner-sample-observation",
            lambda node: (
                isinstance(node.func, ast.Attribute) and node.func.attr == "observe"
                and node.args and isinstance(node.args[0], ast.Name)
                and node.args[0].id == "last_sample"
            ),
            lambda node: setattr(node.func, "attr", "observe_without_stability"),
            "startup-stable-owner-two-sample-call-missing",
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
                label + " escaped startup runtime contract; expected=" + expected
                + "; observed=" + repr(observed)
            )


def run_policy_mutation_fixtures(source):
    """Mutate the shared policy's real guard calls and require exact contract failures."""
    cases = (
        (
            "remove-stable-owner-signature-call",
            None,
            "classify_startup_foreground_sample",
            "startup_foreground_stable_signature",
            "startup_foreground_stable_signature_removed",
            "startup-stable-owner-signature-call-missing",
        ),
        (
            "remove-stable-owner-identity-guard",
            "StartupForegroundTracker",
            "observe",
            "startup_foreground_owner_identity_matches",
            "startup_foreground_owner_identity_matches_removed",
            "startup-stable-owner-identity-guard-missing",
        ),
        (
            "remove-two-sample-guard-call",
            "StartupForegroundTracker",
            "observe",
            "startup_foreground_two_sample_guard",
            "startup_foreground_two_sample_guard_removed",
            "startup-stable-owner-two-sample-call-missing",
        ),
    )
    for label, class_name, scope_name, target_name, replacement, expected in cases:
        mutant = _mutate_call(
            source,
            scope_name,
            lambda node: isinstance(node.func, ast.Name) and node.func.id == target_name,
            lambda node: setattr(node.func, "id", replacement),
            class_name=class_name,
        )
        observed = policy_contract_violations(mutant)
        if not any(item.startswith(expected) for item in observed):
            raise AssertionError(
                label + " escaped shared policy contract; expected=" + expected
                + "; observed=" + repr(observed)
            )


def main():
    if not HARNESS.is_file() or not POLICY.is_file():
        raise SystemExit("startup foreground harness or shared policy source is missing")
    policy_source = POLICY.read_text(encoding="utf-8")
    policy_issues = policy_contract_violations(policy_source)
    if policy_issues:
        raise SystemExit("startup foreground stable-owner contract is incomplete: " + repr(policy_issues))

    match = EMBEDDED_RE.search(HARNESS.read_text(encoding="utf-8"))
    if not match:
        raise SystemExit("could not extract the live embedded acceptance runtime")
    embedded = match.group(1)
    runtime_issues = contract_violations(embedded)
    if runtime_issues:
        raise SystemExit("startup foreground runtime contract is incomplete: " + repr(runtime_issues))

    run_startup_foreground_fixtures()
    run_policy_mutation_fixtures(policy_source)
    run_mutation_fixtures(embedded)
    print(
        "[preflight][startup-foreground-contract] PASS shared stable signature; "
        "owner-identity guard; exact two-sample guard; app-owned PID/Activity/focus; "
        "missing/changed-owner/one-sample failures; absolute deadline; "
        "policy mutations=3/3 runtime mutations=4/4",
        flush=True,
    )


if __name__ == "__main__":
    main()
