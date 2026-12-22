#!/usr/bin/env python3
"""Device-free menu classifier, state-transition and AST mutation preflight."""
from __future__ import annotations

import ast
import re
from pathlib import Path

from menu_state_observation_policy import (
    MenuStateObservationTracker,
    _violations,
    classify_menu_state_observation,
    menu_transition_deadline_outcome,
    run_fixtures,
)

HARNESS = Path(".github/scripts/verify-emulator-ui.sh")
POLICY = Path(".github/scripts/menu_state_observation_policy.py")
EMBEDDED_RE = re.compile(
    r"(?ms)^PYTHONUNBUFFERED=1 python3 -u - <<'PY'\r?\n(.*?)^[ \t]*PY[ \t]*$"
)


def definitions(source: str) -> dict[str, ast.FunctionDef | ast.AsyncFunctionDef]:
    tree = ast.parse(source)
    return {
        node.name: node for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def named(node: ast.AST, name: str) -> bool:
    return isinstance(node, ast.Name) and node.id == name


def _function(tree: ast.Module, name: str) -> ast.FunctionDef | ast.AsyncFunctionDef:
    matches = [
        node for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name
    ]
    if len(matches) != 1:
        raise AssertionError(
            "menu AST mutation expected one live function " + name
            + ", found " + str(len(matches))
        )
    return matches[0]


def source_owner_check(node: ast.AST, root_name: str) -> bool:
    return any(
        isinstance(item, ast.Compare)
        and len(item.ops) == 1 and isinstance(item.ops[0], ast.Eq)
        and len(item.comparators) == 1
        and isinstance(item.comparators[0], ast.Constant)
        and item.comparators[0].value == "app-native-view-plus-webview-dom"
        and isinstance(item.left, ast.Call)
        and isinstance(item.left.func, ast.Attribute) and item.left.func.attr == "get"
        and isinstance(item.left.func.value, ast.Attribute) and item.left.func.value.attr == "attrib"
        and named(item.left.func.value.value, root_name)
        and len(item.left.args) == 1
        and isinstance(item.left.args[0], ast.Constant) and item.left.args[0].value == "source"
        for item in ast.walk(node)
    )


def contract(source: str) -> tuple[str, ...]:
    """Validate the live embedded menu implementation; shared by CI and runtime fixtures."""
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        return ("embedded-runtime-syntax:" + str(error),)
    defs = definitions(source)
    required = (
        "ui_tree", "menu_title_only_transition", "menu_state_observation",
        "menu_closed_evidence_signature", "wait_for_menu_observation_until_decisive",
        "wait_for_menu_state", "ensure_menu_open", "scroll_menu_until_visible",
    )
    missing = [name for name in required if name not in defs]
    if missing:
        return ("menu-transition-functions-missing:" + repr(missing),)
    ui_tree, wait, observer, scroll, classifier = (
        defs["ui_tree"], defs["wait_for_menu_state"],
        defs["wait_for_menu_observation_until_decisive"],
        defs["scroll_menu_until_visible"], defs["menu_state_observation"],
    )
    helper_imports = [
        alias.name for node in tree.body
        if isinstance(node, ast.ImportFrom) and node.module == "menu_state_observation_policy"
        for alias in node.names
    ]
    if "menu_transition_deadline_outcome" not in helper_imports:
        return ("menu-deadline-outcome-helper-not-imported",)
    wait_source = ast.get_source_segment(source, wait) or ""
    observer_source = ast.get_source_segment(source, observer) or ""
    scroll_source = ast.get_source_segment(source, scroll) or ""
    ui_calls = [
        node for node in ast.walk(wait)
        if isinstance(node, ast.Call) and named(node.func, "ui_tree")
    ]
    forwarded = [
        keyword for call in ui_calls for keyword in call.keywords
        if keyword.arg == "observation_deadline" and named(keyword.value, "deadline")
    ]
    if len(ui_calls) != 1 or len(forwarded) != 1:
        return ("menu-deadline-not-forwarded-to-ui-tree",)
    owner_assignments = [
        node for node in wait.body
        if isinstance(node, ast.Assign)
        and any(named(target, "app_owned_verified") for target in node.targets)
    ]
    owner_valid = False
    if len(owner_assignments) == 1:
        value = owner_assignments[0].value
        has_non_null = any(
            isinstance(node, ast.Compare) and named(node.left, "last_root")
            and len(node.ops) == 1 and isinstance(node.ops[0], ast.IsNot)
            and len(node.comparators) == 1
            and isinstance(node.comparators[0], ast.Constant)
            and node.comparators[0].value is None
            for node in ast.walk(value)
        )
        owner_valid = (
            isinstance(value, ast.BoolOp) and isinstance(value.op, ast.And)
            and has_non_null and source_owner_check(value, "last_root")
        )
    forwarded_owner = [
        node for node in ast.walk(wait)
        if isinstance(node, ast.Call) and named(node.func, "menu_state_observation")
        and any(keyword.arg == "app_owned_verified" and named(keyword.value, "app_owned_verified")
                for keyword in node.keywords)
    ]
    if not owner_valid or len(forwarded_owner) != 1:
        return ("verified-app-owned-menu-state-source-not-preserved",)
    planner_calls = [
        node for node in ast.walk(ui_tree)
        if isinstance(node, ast.Call) and named(node.func, "menu_transition_observation_plan")
    ]
    if (
        len(planner_calls) != 1 or len(planner_calls[0].args) != 1
        or not named(planner_calls[0].args[0], "transition_remaining")
        or planner_calls[0].keywords
        or any(isinstance(node, ast.Call) and named(node.func, "ui_observation_plan")
               for node in ast.walk(ui_tree))
    ):
        return ("menu-transition-ui-automator-not-allowed",)
    route_assignments = [
        node for node in ui_tree.body if isinstance(node, ast.Assign)
        and any(named(target, "observation_route") for target in node.targets)
    ]
    expected_route_test = ast.parse("observation_deadline is None", mode="eval").body
    if (
        len(route_assignments) != 1
        or not isinstance(route_assignments[0].value, ast.IfExp)
        or ast.dump(route_assignments[0].value.test, include_attributes=False)
            != ast.dump(expected_route_test, include_attributes=False)
        or not isinstance(route_assignments[0].value.body, ast.Call)
        or not named(route_assignments[0].value.body.func, "reserve_ui_observation_budget")
        or not isinstance(route_assignments[0].value.orelse, ast.Constant)
        or route_assignments[0].value.orelse.value != "app-view"
    ):
        return ("menu-transition-bypasses-section-grace-allocator",)
    expected_fallback = ast.parse(
        "min(fallback_remaining, max(0.0, float(observation_deadline) - time.monotonic()))",
        mode="eval",
    ).body
    fallback_clamps = [
        node for node in ast.walk(ui_tree)
        if isinstance(node, ast.Assign)
        and any(named(target, "fallback_remaining") for target in node.targets)
        and ast.dump(node.value, include_attributes=False)
            == ast.dump(expected_fallback, include_attributes=False)
    ]
    if len(fallback_clamps) != 1:
        return ("menu-transition-budget-reserve-missing:fallback-deadline-clamp",)
    snapshot_calls = [
        node for node in ast.walk(ui_tree)
        if isinstance(node, ast.Call) and named(node.func, "uiautomator_snapshot")
    ]
    reserve_values = [
        keyword.value for call in snapshot_calls for keyword in call.keywords
        if keyword.arg == "reserved_after_seconds"
    ]
    expected_reserve = ast.parse(
        "APP_VIEW_FALLBACK_MINIMUM_SECONDS + UI_OBSERVATION_GRACE_CUSHION_SECONDS",
        mode="eval",
    ).body
    if (
        len(reserve_values) != 1
        or ast.dump(reserve_values[0], include_attributes=False)
            != ast.dump(expected_reserve, include_attributes=False)
    ):
        return ("menu-transition-budget-reserve-missing:owner-marker-reserve",)
    classifier_calls = [
        node for node in ast.walk(classifier)
        if isinstance(node, ast.Call) and named(node.func, "classify_menu_state_observation")
    ]
    title_gate = [
        keyword for call in classifier_calls for keyword in call.keywords
        if keyword.arg == "title_only"
        and isinstance(keyword.value, ast.Call)
        and named(keyword.value.func, "menu_title_only_transition")
        and len(keyword.value.args) == 1 and named(keyword.value.args[0], "root")
    ]
    if len(classifier_calls) != 1 or len(title_gate) != 1:
        return ("menu-title-only-marker-not-forwarded",)
    poll_calls = [
        node for node in ast.walk(scroll)
        if isinstance(node, ast.Call) and named(node.func, "wait_for_menu_observation_until_decisive")
    ]
    if (
        len(poll_calls) != 2
        or "if not menu_is_open(root)" in scroll_source
        or 'menu_state != "open"' not in scroll_source
    ):
        return ("menu-transition-partial-snapshot-not-polled",)
    observer_calls = [
        node for node in ast.walk(observer)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        and node.func.attr == "observe" and named(node.func.value, "tracker")
    ]
    if (
        len(observer_calls) != 1
        or "MenuStateObservationTracker()" not in wait_source
        or "wait_for_menu_observation_until_decisive(" not in wait_source
        or "expected_state=expected_state" not in wait_source
        or "menu_closed_evidence_signature(" not in observer_source
        or "tracker.observe(last_state, signature)" not in observer_source
        or "menu_transition_deadline_outcome(last_state, stable_state)" not in observer_source
        or "while time.monotonic() < deadline" not in observer_source
    ):
        return ("menu-closed-evidence-not-stabilized-or-partial-deadline-not-honored",)
    return ()


def mutate_embedded(source: str, function_name: str, kind: str) -> str:
    tree = ast.parse(source)
    function = _function(tree, function_name)

    if kind == "title-only":
        calls = [node for node in ast.walk(function) if isinstance(node, ast.Call) and named(node.func, "classify_menu_state_observation")]
        keywords = [keyword for call in calls for keyword in call.keywords if keyword.arg == "title_only"]
        if len(calls) != 1 or len(keywords) != 1:
            raise AssertionError("title-only AST mutation expected one live classifier keyword")
        keywords[0].value = ast.Constant(False)

    elif kind == "owner-source":
        assignments = [node for node in function.body if isinstance(node, ast.Assign)
                       and any(named(target, "app_owned_verified") for target in node.targets)]
        if len(assignments) != 1:
            raise AssertionError("owner-source AST mutation expected one live owner assignment")
        assignments[0].value = ast.Constant(False)

    elif kind == "poller":
        calls = [node for node in ast.walk(function) if isinstance(node, ast.Call) and named(node.func, "wait_for_menu_observation_until_decisive")]
        if len(calls) != 2:
            raise AssertionError("poller AST mutation expected two live calls; found " + str(len(calls)))
        for call in calls:
            call.func = ast.Name(id="menu_transition_observation_plan", ctx=ast.Load())

    elif kind == "deadline-forwarding":
        calls = [node for node in ast.walk(function) if isinstance(node, ast.Call) and named(node.func, "ui_tree")]
        keywords = [keyword for call in calls for keyword in call.keywords
                    if keyword.arg == "observation_deadline" and named(keyword.value, "deadline")]
        if len(calls) != 1 or len(keywords) != 1:
            raise AssertionError("deadline-forwarding AST mutation expected one live keyword")
        keywords[0].arg = "removed_observation_deadline"

    elif kind in ("planner-grace", "planner-reserve", "planner-route"):
        calls = [node for node in ast.walk(function) if isinstance(node, ast.Call) and named(node.func, "menu_transition_observation_plan")]
        if len(calls) != 1 or len(calls[0].args) != 1:
            raise AssertionError("planner AST mutation expected one live one-argument call")
        call = calls[0]
        if kind == "planner-grace":
            call.args.append(ast.Constant(True))
        elif kind == "planner-reserve":
            call.args[0] = ast.parse(
                "max(0.0, transition_remaining - APP_VIEW_DIRECT_FALLBACK_REQUIRED_SECONDS)",
                mode="eval",
            ).body
        else:
            call.func = ast.Name(id="ui_observation_plan", ctx=ast.Load())
            call.keywords.append(ast.keyword(arg="grace_available", value=ast.Constant(False)))

    elif kind == "fallback-deadline":
        assignments = [
            node for node in ast.walk(function)
            if isinstance(node, ast.Assign)
            and any(named(target, "fallback_remaining") for target in node.targets)
            and isinstance(node.value, ast.Call)
            and named(node.value.func, "min")
            and any(named(child, "observation_deadline") for child in ast.walk(node.value))
        ]
        if len(assignments) != 1:
            raise AssertionError("fallback-deadline AST mutation expected one live nested clamp assignment")
        assignments[0].value = ast.Name(id="fallback_remaining", ctx=ast.Load())

    elif kind == "section-grace":
        assignments = [node for node in function.body if isinstance(node, ast.Assign)
                       and any(named(target, "observation_route") for target in node.targets)]
        if len(assignments) != 1 or not isinstance(assignments[0].value, ast.IfExp):
            raise AssertionError("section-grace AST mutation expected one lazy route")
        assignments[0].value = ast.Call(
            func=ast.Name(id="reserve_ui_observation_budget", ctx=ast.Load()),
            args=[ast.Name(id="observation_operation", ctx=ast.Load())],
            keywords=[],
        )

    else:
        raise AssertionError("unknown menu AST mutation kind: " + kind)

    ast.fix_missing_locations(tree)
    changed = ast.unparse(tree)
    ast.parse(changed, filename="<menu-state-mutation>")
    compile(changed, "<menu-state-mutation>", "exec")
    if changed == source:
        raise AssertionError(kind + " AST mutation did not change source")
    return changed


def expect_rejected(source: str, function_name: str, kind: str, expected: str) -> None:
    observed = contract(mutate_embedded(source, function_name, kind))
    if not any(reason.startswith(expected) for reason in observed):
        raise AssertionError(
            kind + " AST mutation escaped live menu contract; expected=" + expected
            + "; observed=" + repr(observed)
        )


def run_embedded_mutation_fixtures(source: str) -> None:
    """Run identical live-AST mutations in preflight and emulator acceptance."""
    mutations = (
        ("menu_state_observation", "title-only", "menu-title-only-marker-not-forwarded"),
        ("wait_for_menu_state", "owner-source", "verified-app-owned-menu-state-source-not-preserved"),
        ("scroll_menu_until_visible", "poller", "menu-transition-partial-snapshot-not-polled"),
        ("wait_for_menu_state", "deadline-forwarding", "menu-deadline-not-forwarded-to-ui-tree"),
        ("ui_tree", "planner-grace", "menu-transition-ui-automator-not-allowed"),
        ("ui_tree", "planner-reserve", "menu-transition-ui-automator-not-allowed"),
        ("ui_tree", "planner-route", "menu-transition-ui-automator-not-allowed"),
        ("ui_tree", "fallback-deadline", "menu-transition-budget-reserve-missing:fallback-deadline-clamp"),
        ("ui_tree", "section-grace", "menu-transition-bypasses-section-grace-allocator"),
    )
    for function_name, kind, expected_reason in mutations:
        expect_rejected(source, function_name, kind, expected_reason)


def mutate_production_classifier() -> None:
    tree = ast.parse(POLICY.read_text(encoding="utf-8"))
    matches = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "classify_menu_state_observation"
    ]
    if len(matches) != 1:
        raise AssertionError("live policy classifier scope is not unique")
    branches = [
        node for node in ast.walk(matches[0])
        if isinstance(node, ast.If) and named(node.test, "title_only")
        and len(node.body) == 1 and isinstance(node.body[0], ast.Return)
        and isinstance(node.body[0].value, ast.Constant)
        and node.body[0].value.value == "unknown"
    ]
    if len(branches) != 1:
        raise AssertionError("live title_only classifier AST branch is not unique")
    branches[0].body[0].value = ast.Constant("closed")
    ast.fix_missing_locations(tree)
    namespace = {"__name__": "menu_classifier_mutation_fixture"}
    exec(compile(tree, "<mutated-menu-policy>", "exec"), namespace, namespace)
    problems = namespace["_violations"](namespace["classify_menu_state_observation"])
    if not any(item.startswith("title-only-menu-is-unknown:") for item in problems):
        raise AssertionError("mutating the production title_only branch escaped its regression fixture")


def main() -> None:
    if not HARNESS.is_file() or not POLICY.is_file():
        raise SystemExit("menu-state preflight sources are missing")
    match = EMBEDDED_RE.search(HARNESS.read_text(encoding="utf-8"))
    if not match:
        raise SystemExit("could not locate live embedded acceptance Python")
    embedded = match.group(1)

    run_fixtures()
    mutate_production_classifier()
    if classify_menu_state_observation(False, True, title_only=True) != "unknown":
        raise AssertionError("production classifier promotes title-only to closed")
    if menu_transition_deadline_outcome("unknown", "unknown") != (
        "TIMEOUT_UI_OBSERVATION", "menu-partial-snapshot-deadline-exhausted"
    ):
        raise AssertionError("persistent partial menu state is not fail-closed TIMEOUT_UI_OBSERVATION")

    reasons = contract(embedded)
    if reasons:
        raise AssertionError("live menu state contract is incomplete: " + repr(reasons))
    run_embedded_mutation_fixtures(embedded)

    tracker = MenuStateObservationTracker()
    assert tracker.observe("closed", ("visible-menu-button", "bounds-1")) == "unknown"
    assert tracker.observe("closed", ("visible-menu-button", "bounds-1")) == "closed"
    print(
        "[preflight][menu-state-contract] PASS live-classifier-title-only-mutation; "
        "title-only-to-full-menu-transition; stable-closed=2; "
        "partial-deadline=TIMEOUT_UI_OBSERVATION; AST-mutations=9/9",
        flush=True,
    )


if __name__ == "__main__":
    main()
