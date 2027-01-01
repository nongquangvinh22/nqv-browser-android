#!/usr/bin/env python3
"""Device-free menu classifier, state-transition and AST mutation preflight."""
from __future__ import annotations

import ast
import json
import re
import time
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET
from pathlib import Path

from menu_state_observation_policy import (
    MENU_DESTINATION_ACTIONS,
    MENU_DESTINATION_DISPATCH_LABELS,
    MenuStateObservationTracker,
    _violations,
    classify_menu_state_observation,
    menu_transition_deadline_outcome,
    menu_unknown_stagnation_outcome,
    menu_destination_dispatch_label,
    run_fixtures,
)
from menu_scroll_policy import menu_action_target_center
from ui_observation_recovery import (
    APP_VIEW_WEB_DOM_RESULT_READ_RESERVE_SECONDS,
    app_view_bounded_progress_cap_eligible,
    app_view_final_sample_eligible,
    app_view_final_sample_progress_cap_seconds,
    app_view_snapshot_progress_timeout,
    menu_destination_attempt_budget,
    menu_destination_retry_floor_seconds,
    menu_closed_proof_reserve_seconds,
    menu_closed_recovery_floor_seconds,
)

HARNESS = Path(".github/scripts/verify-emulator-ui.sh")
POLICY = Path(".github/scripts/menu_state_observation_policy.py")
MENU_SCROLL_POLICY = Path(".github/scripts/menu_scroll_policy.py")
MAIN_ACTIVITY = Path("app/src/main/java/vn/nongquangvinh/nqvbrowser/MainActivity.kt")
EMBEDDED_RE = re.compile(
    r"(?ms)^PYTHONUNBUFFERED=1 python3 -u - <<'PY'\r?\n(.*?)^[ \t]*PY[ \t]*$"
)


def definitions(source: str) -> dict[str, ast.FunctionDef | ast.AsyncFunctionDef]:
    tree = ast.parse(source)
    return {
        node.name: node for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def embedded_fixture_import_bindings(
    tree: ast.Module,
    functions: list[ast.FunctionDef | ast.AsyncFunctionDef],
) -> dict[str, object]:
    """Import only globals referenced by extracted functions, from their source AST."""
    referenced = {
        node.id
        for function in functions
        for node in ast.walk(function)
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
    }
    import_nodes: list[ast.stmt] = []
    for statement in tree.body:
        if isinstance(statement, ast.Import):
            aliases = [
                alias for alias in statement.names
                if (alias.asname or alias.name.split(".", 1)[0]) in referenced
            ]
            if aliases:
                import_nodes.append(ast.Import(names=aliases))
        elif isinstance(statement, ast.ImportFrom):
            aliases = [
                alias for alias in statement.names
                if alias.name != "*"
                and (alias.asname or alias.name) in referenced
            ]
            if aliases:
                import_nodes.append(ast.ImportFrom(
                    module=statement.module,
                    names=aliases,
                    level=statement.level,
                ))
    namespace: dict[str, object] = {}
    if import_nodes:
        import_module = ast.Module(body=import_nodes, type_ignores=[])
        ast.fix_missing_locations(import_module)
        exec(
            compile(import_module, "<embedded-fixture-imports>", "exec"),
            namespace,
            namespace,
        )
    namespace.pop("__builtins__", None)
    return namespace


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


def assert_ui_tree_fixture_double_matches_live(source: str, stub, label: str) -> None:
    """Keep fixture doubles on the exact live ui_tree positional/default API."""
    live_ui_tree = _function(ast.parse(source), "ui_tree")
    live_parameters = [
        argument.arg
        for argument in live_ui_tree.args.posonlyargs + live_ui_tree.args.args
    ]
    stub_code = getattr(stub, "__code__", None)
    if stub_code is None:
        raise AssertionError(label + ": ui_tree fixture double is not a Python function")
    stub_parameters = list(stub_code.co_varnames[:stub_code.co_argcount])
    if stub_parameters != live_parameters:
        raise AssertionError(
            label + ": ui_tree fixture parameters differ from live API; "
            + "stub=" + repr(stub_parameters) + "; live=" + repr(live_parameters)
        )
    if stub_code.co_flags & 0x0C:
        raise AssertionError(label + ": ui_tree fixture may not hide signature drift with *args/**kwargs")
    live_defaults = tuple(ast.literal_eval(value) for value in live_ui_tree.args.defaults)
    if stub.__defaults__ != live_defaults:
        raise AssertionError(
            label + ": ui_tree fixture defaults differ from live API; "
            + "stub=" + repr(stub.__defaults__) + "; live=" + repr(live_defaults)
        )
    # defer_start_stall_retry is no longer the final parameter
    # (menu_retry_state follows it); locate it by name and verify the
    # default aligned to its position is explicit False.
    defer_index = (
        live_parameters.index("defer_start_stall_retry")
        if "defer_start_stall_retry" in live_parameters else -1
    )
    defer_default_index = defer_index - (len(live_parameters) - len(live_defaults))
    if (
        defer_index < 0
        or defer_default_index < 0
        or live_defaults[defer_default_index] is not False
    ):
        raise AssertionError(label + ": live defer_start_stall_retry default is not explicit False")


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
    # #1600 caller-poll budget/progress contract: nested ui_tree() calls in
    # require_text/assert_tab_title must be sliced by the caller window, and
    # heartbeat/watchdog evidence must name progress age separately.
    for required_text in (
        "caller_bounded_observation_seconds(",
        "phase_progress_outcome(0.0, now - last_progress_at)",
        "progressAgeSeconds=",
        "total_budget_seconds=slice_seconds",
        "total_timeout=caller_remaining(90.0)",
    ):
        if required_text not in source:
            return ("caller-poll-progress-contract-missing:" + required_text,)
    if 'full_log = adb("logcat", "-d", "-v", "time", check=False)' in source:
        return ("core-unbounded-logcat-dump-present",)
    # #769 transport total-budget contract: screencap/adb retries share
    # one total budget with recovery and sleep; wait_for_device is
    # caller-sliced with a healthy get-state fast path, and a proven
    # capture records real progress. Per-attempt budget minting (fresh
    # timeout=timeout retry, unbounded wait_for_device()) is rejected.
    for required_text in (
        "bounded_transport_attempt_seconds(",
        "transport_recovery_budget_seconds(slice_seconds)",
        "wait_for_device(budget_seconds=recovery_budget)",
        "def wait_for_device(budget_seconds=None):",
    ):
        if required_text not in source:
            return ("transport-total-budget-contract-missing:" + required_text,)
    if "wait_for_device()\n" in source:
        return ("transport-per-attempt-budget-present",)
    if not any(
        marker in source
        for marker in (
            'record_phase_progress("capture:" + name)',
            "record_phase_progress('capture:' + name)",
        )
    ):
        return ("transport-total-budget-contract-missing:capture-progress",)
    defs = definitions(source)
    accessibility_issues = menu_action_accessibility_target_violations(source)
    if accessibility_issues:
        return accessibility_issues
    menu_scroll_tree = ast.parse(MENU_SCROLL_POLICY.read_text(encoding="utf-8"))
    binding_violations = direct_call_binding_violations(tree, menu_scroll_tree)
    if binding_violations:
        return binding_violations
    required = (
        "menu_observation_nodes", "ui_tree", "menu_title_only_transition", "menu_state_observation",
        "menu_unknown_observation_signature", "menu_closed_evidence_signature", "wait_for_menu_observation_until_decisive",
        "wait_for_menu_state", "ensure_menu_open", "scroll_menu_until_visible",
        "wait_for_menu_destination", "latest_menu_action_dispatch_id",
        "wait_for_menu_action_dispatch",
        "_read_warm_snapshot_receipt_after_transport_timeout",
    )
    missing = [name for name in required if name not in defs]
    if missing:
        return ("menu-transition-functions-missing:" + repr(missing),)
    native_nodes = defs["menu_observation_nodes"]
    native_return_values = [
        node.value for node in native_nodes.body
        if isinstance(node, ast.Return)
    ]
    expected_native_filter = ast.parse(
        'tuple(node for node in root.iter("node") '
        'if node.attrib.get("source", "") != "web-dom")',
        mode="eval",
    ).body
    if (
        len(native_return_values) != 1
        or ast.dump(native_return_values[0], include_attributes=False)
            != ast.dump(expected_native_filter, include_attributes=False)
    ):
        return ("menu-native-node-filter-must-exclude-web-dom",)
    native_consumers = {
        "menu_is_open": 1,
        "menu_button_is_visible": 1,
        "menu_title_only_transition": 1,
        "menu_unknown_observation_signature": 1,
        "menu_closed_evidence_signature": 1,
    }
    for function_name, expected_calls in native_consumers.items():
        function = defs[function_name]
        calls = [
            node for node in ast.walk(function)
            if isinstance(node, ast.Call) and named(node.func, "menu_observation_nodes")
        ]
        if (
            len(calls) != expected_calls
            or any(
                len(call.args) != 1
                or not named(call.args[0], "root")
                or bool(call.keywords)
                for call in calls
            )
        ):
            return ("menu-native-node-filter-not-used:" + function_name,)
        direct_root_scans = [
            node for node in ast.walk(function)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "iter"
            and named(node.func.value, "root")
        ]
        if direct_root_scans:
            return ("menu-native-node-filter-bypassed:" + function_name,)
    ui_tree, wait, observer, scroll, classifier = (
        defs["ui_tree"], defs["wait_for_menu_state"],
        defs["wait_for_menu_observation_until_decisive"],
        defs["scroll_menu_until_visible"], defs["menu_state_observation"],
    )
    layout_publication_gates = [
        node for node in ast.walk(ui_tree)
        if isinstance(node, ast.Call)
        and named(node.func, "wait_for_menu_layout_before_snapshot")
        and len(node.args) == 1 and not node.keywords
        and "observation_deadline" in ast.dump(node.args[0])
        and "layout_slice" in ast.dump(node.args[0])
    ]
    layout_planner_calls = [
        node for node in ast.walk(ui_tree)
        if isinstance(node, ast.Call)
        and (named(node.func, "menu_transition_observation_plan")
             or named(node.func, "ui_observation_plan"))
    ]
    if (
        len(layout_publication_gates) != 1
        or len(layout_planner_calls) != 1
        or layout_publication_gates[0].lineno >= layout_planner_calls[0].lineno
    ):
        return ("menu-ui-tree-layout-publication-gate-missing",)
    # #1593: the non-sample layout gate must use the reserve-safe
    # layout slice (never the sample-attempt slice) and defer to the
    # snapshot dispatch when no slack above the proof reserve exists.
    layout_slice_assignments = [
        node for node in ast.walk(ui_tree)
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and named(node.targets[0], "layout_slice")
        and isinstance(node.value, ast.Call)
        and named(node.value.func, "menu_closed_layout_slice_seconds")
    ]
    layout_deferral_kinds = [
        node for node in ast.walk(ui_tree)
        if isinstance(node, ast.Constant) and node.value == "layout-reserve"
    ]
    if len(layout_slice_assignments) != 1 or len(layout_deferral_kinds) != 1:
        return ("menu-ui-tree-layout-reserve-slice-missing",)
    # #1603: section snapshot branches (visual gallery, YouTube/Suggest)
    # return section-scoped nonce trees the menu waiter rejects as
    # owner-unverified (live #1603: ensure-menu-open-initial samples=0).
    # They must never hijack a menu observation_deadline call; menu
    # transitions use the app-view route with its reserve arithmetic.
    section_branch_sections = (
        {"gemini-light-visual-evidence", "gemini-dark-visual-evidence"},
        {"youtube-embed-and-helper", "google-suggestions-home-and-omnibox"},
    )
    guarded_section_branches = 0
    for node in ast.walk(ui_tree):
        if not isinstance(node, ast.If):
            continue
        test_dump = ast.dump(node.test)
        if not any(
            all(repr(section) in test_dump or section in test_dump
                for section in sections)
            for sections in section_branch_sections
        ):
            continue
        if "observation_deadline" in test_dump and "Is" in test_dump:
            guarded_section_branches += 1
        else:
            return ("menu-observation-deadline-section-branch-hijack",)
    if guarded_section_branches != 2:
        return ("menu-observation-deadline-section-branch-hijack",)
    # #1604: after tapping "Thêm dấu trang" the menu-close attempt hit
    # its reserve boundary in the owner-metadata read; the plain
    # BoundedAdbCommandTimeout lost its code at the ui_tree wrapper
    # (app_view_snapshot_terminal, terminal) and killed the waiter with
    # the two-sample reserve intact. Every app-view exit must be a
    # verified tree, a typed recoverable non-observation, or a typed
    # hard terminal -- never a plain RuntimeError. The one allowed
    # plain raise is the progress cat, caught by the progress poll.
    app_view_snapshot = defs.get("application_ui_tree_snapshot")
    if app_view_snapshot is None:
        return ("app-view-snapshot-untyped-terminal-exit",)
    plain_runtime_raises = [
        node for node in ast.walk(app_view_snapshot)
        if isinstance(node, ast.Raise)
        and isinstance(node.exc, ast.Call)
        and named(node.exc.func, "RuntimeError")
    ]
    if len(plain_runtime_raises) != 1 or "ui-tree-progress-read-returncode" not in ast.dump(
        plain_runtime_raises[0]
    ):
        return ("app-view-snapshot-untyped-terminal-exit",)
    metadata_typed_handlers = 0
    for node in ast.walk(app_view_snapshot):
        if not isinstance(node, ast.Try):
            continue
        if not any(
            isinstance(item, ast.Call)
            and named(item.func, "_read_app_view_snapshot_metadata_with_retry")
            for statement in node.body for item in ast.walk(statement)
        ):
            continue
        for handler in node.handlers:
            handler_dump = ast.dump(handler)
            if (
                "BoundedAdbCommandTimeout" in handler_dump
                and "_nonobservation_error" in handler_dump
                and "snapshot_hierarchy_read_unavailable" in handler_dump
                and "hierarchy-read" in handler_dump
            ):
                metadata_typed_handlers += 1
    if metadata_typed_handlers != 1:
        return ("app-view-snapshot-untyped-terminal-exit",)
    app_view_dump = ast.dump(app_view_snapshot)
    for typed_code in (
        "snapshot_hierarchy_write_failed",
        "snapshot_metadata_owner_mismatch",
        "snapshot_request_id_invalid",
        "snapshot_previous_owner_evidence_invalid",
        "snapshot_retry_budget_unavailable",
        "snapshot_dispatch_rejected",
    ):
        if typed_code not in app_view_dump:
            return ("app-view-snapshot-untyped-terminal-exit",)
    wait_signature = [
        argument.arg for argument in list(observer.args.posonlyargs) + list(observer.args.args)
    ]
    if wait_signature[:3] != ["initial_root", "target", "absolute_deadline"]:
        return ("menu-wait-observation-signature-mismatch",)
    scroll_progress = defs.get("_scroll_progress_update")
    if scroll_progress is None or [
        argument.arg for argument in list(scroll_progress.args.posonlyargs) + list(scroll_progress.args.args)
    ] != ["previous_signature", "current_signature", "stagnant_count", "threshold"]:
        return ("menu-scroll-progress-signature-mismatch",)
    wait_calls = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Call) and named(node.func, "wait_for_menu_observation_until_decisive")
    ]
    required_wait_keywords = {"initial_root", "target", "absolute_deadline"}
    if not wait_calls or any(
        call.args or not required_wait_keywords.issubset(
            {keyword.arg for keyword in call.keywords if keyword.arg is not None}
        )
        for call in wait_calls
    ):
        return ("menu-wait-observation-callsite-keyword-only-missing",)
    helper_imports = [
        alias for node in tree.body
        if isinstance(node, ast.ImportFrom) and node.module == "menu_state_observation_policy"
        for alias in node.names
    ]
    if not any(alias.name == "menu_transition_deadline_outcome" and alias.asname is None
               for alias in helper_imports):
        return ("menu-deadline-outcome-helper-not-imported",)
    stagnation_imports = [
        alias for alias in helper_imports
        if alias.name == "menu_unknown_stagnation_outcome" and alias.asname is None
    ]
    if len(stagnation_imports) != 1:
        return ("menu-unknown-stagnation-helper-not-imported",)
    try:
        policy_tree = ast.parse(POLICY.read_text(encoding="utf-8"))
    except (OSError, SyntaxError) as error:
        return ("menu-unknown-stagnation-policy-source-invalid:" + str(error),)
    policy_exports = [
        node for node in policy_tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "menu_unknown_stagnation_outcome"
    ]
    if len(policy_exports) != 1:
        return ("menu-unknown-stagnation-policy-export-missing",)
    stagnation_calls = [
        node for node in ast.walk(observer)
        if isinstance(node, ast.Call) and named(node.func, "menu_unknown_stagnation_outcome")
    ]
    if len(stagnation_calls) != 1:
        return ("menu-unknown-stagnation-guard-missing",)
    wait_source = ast.get_source_segment(source, wait) or ""
    observer_source = ast.get_source_segment(source, observer) or ""
    # The waiter owns the first menu snapshot and every later observation.
    # The warm route must retain the same absolute deadline as the cold route.
    ui_calls = [
        node for node in ast.walk(observer)
        if isinstance(node, ast.Call) and named(node.func, "ui_tree")
    ]
    expected_observation_deadline = ast.parse(
        "min(deadline, float(observation_deadline))", mode="eval"
    ).body
    forwarded = [
        keyword for call in ui_calls for keyword in call.keywords
        if keyword.arg == "observation_deadline"
        and ast.dump(keyword.value, include_attributes=False)
            == ast.dump(expected_observation_deadline, include_attributes=False)
    ]
    if len(ui_calls) != 2 or len(forwarded) != 1:
        # The bounded warm route carries both the forwarded deadline and
        # the verified warm-owner handoff; losing it breaks both contracts,
        # so report both reasons instead of masking one behind the other.
        return (
            "menu-deadline-not-forwarded-to-ui_tree",
            "menu-warm-snapshot-owner-not-forwarded",
        )
    owner_assignments = [
        node for node in ast.walk(observer)
        if isinstance(node, ast.Assign)
        and any(named(target, "app_owned_verified") for target in node.targets)
    ]
    owner_valid = False
    if len(owner_assignments) == 1:
        expected_owner_source = ast.parse(
            'root.attrib.get("source") == "app-native-view-plus-webview-dom"',
            mode="eval",
        ).body
        owner_valid = (
            ast.dump(owner_assignments[0].value, include_attributes=False)
            == ast.dump(expected_owner_source, include_attributes=False)
        )
    forwarded_owner = [
        node for node in ast.walk(observer)
        if isinstance(node, ast.Call) and named(node.func, "menu_state_observation")
        and len(node.args) == 1 and named(node.args[0], "root")
        and any(keyword.arg == "app_owned_verified" and named(keyword.value, "app_owned_verified")
                for keyword in node.keywords)
    ]
    if not owner_valid or len(forwarded_owner) != 1:
        return ("verified-app-owned-menu-state-source-not-preserved",)
    observer_ui_calls = [
        node for node in ast.walk(observer)
        if isinstance(node, ast.Call) and named(node.func, "ui_tree")
    ]
    forwarded_warm_owner = [
        keyword for call in observer_ui_calls for keyword in call.keywords
        if keyword.arg == "previous_snapshot_root" and named(keyword.value, "last_verified_root")
        and any(
            item.arg == "observation_deadline"
            and isinstance(item.value, ast.Call)
            and named(item.value.func, "min")
            and len(item.value.args) == 2
            and named(item.value.args[0], "deadline")
            for item in call.keywords
        )
    ]
    initial_verified_root_assignments = [
        node for node in ast.walk(observer)
        if isinstance(node, ast.Assign)
        and any(named(target, "last_verified_root") for target in node.targets)
        and isinstance(node.value, ast.IfExp)
        and any(named(child, "initial_root") for child in ast.walk(node.value))
        and any(
            isinstance(child, ast.Call)
            and named(child.func, "_verified_app_owned_snapshot_identity")
            for child in ast.walk(node.value)
        )
    ]
    observer_route_test = ast.parse("observation_deadline is None", mode="eval").body
    observer_route_guards = [
        node for node in ast.walk(observer)
        if isinstance(node, ast.If)
        and ast.dump(node.test, include_attributes=False)
            == ast.dump(observer_route_test, include_attributes=False)
    ]
    cold_route_calls = [
        node for statement in observer_route_guards[0].body
        for node in ast.walk(statement)
        if isinstance(node, ast.Call) and named(node.func, "ui_tree")
    ] if len(observer_route_guards) == 1 else []
    warm_route_calls = [
        node for statement in observer_route_guards[0].orelse
        for node in ast.walk(statement)
        if isinstance(node, ast.Call) and named(node.func, "ui_tree")
    ] if len(observer_route_guards) == 1 else []
    expected_observer_cold_route_call = ast.parse(
        "ui_tree(observation_chain_item=target, "
        "seen_request_ids=seen_request_ids, "
        "menu_retry_state=menu_retry_state)",
        mode="eval",
    ).body
    expected_observer_warm_route_call = ast.parse(
        "ui_tree(observation_chain_item=target, "
        "observation_deadline=min(deadline, float(observation_deadline)), "
        "previous_snapshot_root=last_verified_root, "
        "seen_request_ids=seen_request_ids, "
        "defer_start_stall_retry=observation_deadline is not None, "
        "menu_retry_state=menu_retry_state, "
        "final_sample_dispatch=final_sample_dispatch, "
        "menu_closed_samples_needed=_proof_samples_still_needed())",
        mode="eval",
    ).body
    observer_route_shape_valid = (
        len(observer_route_guards) == 1
        and len(cold_route_calls) == 1
        and len(warm_route_calls) == 1
        and ast.dump(cold_route_calls[0], include_attributes=False)
            == ast.dump(expected_observer_cold_route_call, include_attributes=False)
        and ast.dump(warm_route_calls[0], include_attributes=False)
            == ast.dump(expected_observer_warm_route_call, include_attributes=False)
    )
    observer_loops = [node for node in observer.body if isinstance(node, ast.While)]
    if (
        len(observer_loops) != 1
        or not isinstance(observer_loops[0].test, ast.Constant)
        or observer_loops[0].test.value is not True
    ):
        return ("menu-snapshot-result-not-classified-before-deadline",)
    snapshot_attempt_tries = [
        node for node in ast.walk(observer_loops[0])
        if isinstance(node, ast.Try)
        and any(isinstance(call, ast.Call) and named(call.func, "ui_tree")
                for statement in node.body for call in ast.walk(statement))
    ]
    if len(snapshot_attempt_tries) != 1:
        return ("menu-snapshot-result-not-classified-before-deadline",)
    snapshot_attempt_try = snapshot_attempt_tries[0]
    success_continues = [node for node in snapshot_attempt_try.body if isinstance(node, ast.Continue)]
    success_sleeps = [
        node for statement in snapshot_attempt_try.body for node in ast.walk(statement)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        and named(node.func.value, "time") and node.func.attr == "sleep"
    ]
    exception_sleeps = [
        node for handler in snapshot_attempt_try.handlers for statement in handler.body
        for node in ast.walk(statement)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        and named(node.func.value, "time") and node.func.attr == "sleep"
    ]
    sample_branches = [
        node for node in observer_loops[0].body
        if isinstance(node, ast.If)
        and isinstance(node.test, ast.Compare)
        and named(node.test.left, "root")
        and len(node.test.ops) == 1 and isinstance(node.test.ops[0], ast.IsNot)
        and len(node.test.comparators) == 1
        and isinstance(node.test.comparators[0], ast.Constant)
        and node.test.comparators[0].value is None
    ]
    sample_sleeps = [
        node for branch in sample_branches for statement in branch.body
        for node in ast.walk(statement)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        and named(node.func.value, "time") and node.func.attr == "sleep"
    ]
    if (
        len(success_continues) != 1 or success_sleeps
        or len(exception_sleeps) != 3 or len(sample_sleeps) != 1
        or sorted(
            node.args[0].id if node.args and isinstance(node.args[0], ast.Name) else ""
            for node in exception_sleeps
        ) != ["cooldown", "hwui_quiescence_seconds", "transport_quiescence_seconds"]
    ):
        return ("menu-snapshot-result-not-classified-before-deadline",)
    if (
        "observationAttempts" not in observer_source
        or "snapshotRootMetadata" not in observer_source
        or "snapshot-receipt-json" not in observer_source
        or "[acceptance][menu-state-transition-evidence][json]" not in observer_source
        or "for evidence_line in evidence_json.splitlines()" not in observer_source
    ):
        return ("menu-deadline-evidence-json-not-logged",)
    observer_identity_checks = [
        node for node in ast.walk(observer)
        if isinstance(node, ast.Call)
        and named(node.func, "_verified_app_owned_snapshot_identity")
    ]
    if (
        len(observer_ui_calls) != 2
        or not observer_route_shape_valid
        or len(forwarded_warm_owner) != 1
        or len(initial_verified_root_assignments) != 1
        or len(observer_identity_checks) < 2
        or "last_verified_root = root" not in observer_source
        or "last_verified_root = None" not in observer_source
    ):
        return ("menu-warm-snapshot-owner-not-forwarded",)
    identity_helper = defs.get("_verified_app_owned_snapshot_identity")
    if identity_helper is None:
        return ("menu-warm-snapshot-owner-identity-missing",)
    identity_source = ast.get_source_segment(source, identity_helper) or ""
    required_identity_fields = (
        "app-native-view-plus-webview-dom",
        "snapshot-request-id",
        "snapshot-receipt-request-id",
        "activity-resumed",
        "activity-foreground",
        "process-id",
        "process-instance-id",
        "receiver-pid",
        "receiver-process-instance-id",
        "receiver-instance-id",
        "receiver-activity-instance-id",
        "receiver-application-start-elapsed-realtime-ms",
        "receiver-ready-elapsed-realtime-ms",
        "receiver-activity-lifecycle-elapsed-realtime-ms",
    )
    if any(field not in identity_source for field in required_identity_fields):
        return ("menu-warm-snapshot-owner-identity-incomplete",)
    ui_tree_parameters = [
        argument.arg for argument in (
            list(ui_tree.args.posonlyargs) + list(ui_tree.args.args) + list(ui_tree.args.kwonlyargs)
        )
    ]
    if "previous_snapshot_root" not in ui_tree_parameters:
        return ("menu-warm-snapshot-owner-not-forwarded",)
    # ui_tree's prior-owner identity is assigned inside the observation_deadline
    # guard. Keep this search recursive just like warm_snapshot_root below.
    previous_identity_assignments = [
        node for node in ast.walk(ui_tree)
        if isinstance(node, ast.Assign)
        and any(named(target, "previous_snapshot_identity") for target in node.targets)
    ]
    if (
        len(previous_identity_assignments) != 1
        or not isinstance(previous_identity_assignments[0].value, ast.IfExp)
        or not named(previous_identity_assignments[0].value.test, "previous_snapshot_root")
        and not (
            isinstance(previous_identity_assignments[0].value.test, ast.Compare)
            and named(previous_identity_assignments[0].value.test.left, "previous_snapshot_root")
            and len(previous_identity_assignments[0].value.test.ops) == 1
            and isinstance(previous_identity_assignments[0].value.test.ops[0], ast.IsNot)
            and isinstance(previous_identity_assignments[0].value.test.comparators[0], ast.Constant)
            and previous_identity_assignments[0].value.test.comparators[0].value is None
        )
    ):
        return ("menu-warm-snapshot-owner-not-forwarded",)
    previous_identity_calls = [
        node for node in ast.walk(ui_tree)
        if isinstance(node, ast.Call)
        and named(node.func, "_verified_app_owned_snapshot_identity")
        and len(node.args) == 1 and named(node.args[0], "previous_snapshot_root")
    ]
    if len(previous_identity_calls) != 1:
        return ("menu-warm-snapshot-owner-not-forwarded",)
    planner_calls = [
        node for node in ast.walk(ui_tree)
        if isinstance(node, ast.Call) and named(node.func, "menu_transition_observation_plan")
    ]
    warm_owner_keywords = [
        keyword for call in planner_calls for keyword in call.keywords
        if keyword.arg == "previous_snapshot_verified"
        and isinstance(keyword.value, ast.Compare)
        and named(keyword.value.left, "previous_snapshot_identity")
        and len(keyword.value.ops) == 1 and isinstance(keyword.value.ops[0], ast.IsNot)
        and len(keyword.value.comparators) == 1
        and isinstance(keyword.value.comparators[0], ast.Constant)
        and keyword.value.comparators[0].value is None
    ]
    # Keep transition-provider policy diagnostics separate from warm-owner
    # identity: planner mutations must not be misreported as owner handoff faults.
    if (
        len(planner_calls) != 1
        or len(planner_calls[0].args) != 1
        or not named(planner_calls[0].args[0], "transition_remaining")
        or any(
            isinstance(node, ast.Call) and named(node.func, "ui_observation_plan")
            for node in ast.walk(ui_tree)
        )
    ):
        return ("menu-transition-ui-automator-not-allowed",)
    if len(warm_owner_keywords) != 1:
        return ("menu-warm-snapshot-owner-not-forwarded",)
    # This assignment lives inside ui_tree's fallback try-suite. Walk the whole
    # function AST rather than only its top-level body, or a valid nested owner
    # handoff is falsely reported as missing.
    warm_root_assignments = [
        node for node in ast.walk(ui_tree)
        if isinstance(node, ast.Assign)
        and any(named(target, "warm_snapshot_root") for target in node.targets)
    ]
    expected_warm_root = ast.parse(
        'previous_snapshot_root if observation_route == "app-view-warm" else None',
        mode="eval",
    ).body
    if (
        len(warm_root_assignments) != 1
        or ast.dump(warm_root_assignments[0].value, include_attributes=False)
            != ast.dump(expected_warm_root, include_attributes=False)
    ):
        return ("menu-warm-snapshot-owner-not-forwarded",)
    warm_snapshot_calls = [
        node for node in ast.walk(ui_tree)
        if isinstance(node, ast.Call)
        and named(node.func, "application_ui_tree_snapshot")
        and any(keyword.arg == "previous_snapshot_root" and named(keyword.value, "warm_snapshot_root")
                for keyword in node.keywords)
    ]
    if len(warm_snapshot_calls) != 1:
        return ("menu-warm-snapshot-owner-not-forwarded",)
    snapshot_fn = defs.get("application_ui_tree_snapshot")
    snapshot_parameters = [
        argument.arg for argument in (
            list(snapshot_fn.args.posonlyargs) + list(snapshot_fn.args.args) + list(snapshot_fn.args.kwonlyargs)
        )
    ] if snapshot_fn is not None else []
    snapshot_readiness_checks = [
        node for node in ast.walk(snapshot_fn)
        if isinstance(node, ast.Call) and named(node.func, "_validate_dispatch_against_readiness")
    ] if snapshot_fn is not None else []
    expected_previous_identity = ast.parse(
        "_verified_app_owned_snapshot_identity(previous_snapshot_root) "
        "if previous_snapshot_root is not None else None",
        mode="eval",
    ).body
    previous_identity_assignments = [
        node for node in ast.walk(snapshot_fn)
        if isinstance(node, ast.Assign)
        and any(named(target, "previous_identity") for target in node.targets)
    ]
    previous_identity_valid = (
        len(previous_identity_assignments) == 1
        and ast.dump(previous_identity_assignments[0].value, include_attributes=False)
            == ast.dump(expected_previous_identity, include_attributes=False)
    )
    expected_owner_rejection = ast.parse(
        "previous_snapshot_root is not None and previous_identity is None",
        mode="eval",
    ).body
    owner_rejection_guards = [
        node for node in ast.walk(snapshot_fn)
        if isinstance(node, ast.If)
        and ast.dump(node.test, include_attributes=False)
            == ast.dump(expected_owner_rejection, include_attributes=False)
        and any(
            isinstance(statement, ast.Raise)
            and isinstance(statement.exc, ast.Call)
            and named(statement.exc.func, "UiObservationUnavailableError")
            and any(
                isinstance(argument, ast.Constant)
                and isinstance(argument.value, str)
                and argument.value.startswith("app-view warm snapshot rejected")
                for argument in statement.exc.args
            )
            for statement in node.body
        )
    ]
    expected_initial_warm_flag = ast.parse("False", mode="eval").body
    expected_verified_warm_flag = ast.parse(
        "_app_view_snapshot_identity_matches_readiness(previous_identity, owner_kind, readiness)",
        mode="eval",
    ).body
    warm_flag_assignments = [
        node for node in ast.walk(snapshot_fn)
        if isinstance(node, ast.Assign)
        and any(named(target, "warm_snapshot") for target in node.targets)
    ]
    warm_flag_valid = (
        len(warm_flag_assignments) == 2
        and sum(
            ast.dump(node.value, include_attributes=False)
            == ast.dump(expected_initial_warm_flag, include_attributes=False)
            for node in warm_flag_assignments
        ) == 1
        and sum(
            ast.dump(node.value, include_attributes=False)
            == ast.dump(expected_verified_warm_flag, include_attributes=False)
            for node in warm_flag_assignments
        ) == 1
    )
    warm_candidate_assignments = [
        node for node in ast.walk(snapshot_fn)
        if isinstance(node, ast.Assign)
        and any(named(target, "warm_candidate") for target in node.targets)
    ]
    expected_warm_candidate = ast.parse(
        "previous_identity is not None", mode="eval"
    ).body
    warm_candidate_valid = (
        len(warm_candidate_assignments) == 1
        and ast.dump(warm_candidate_assignments[0].value, include_attributes=False)
            == ast.dump(expected_warm_candidate, include_attributes=False)
    )
    expected_warm_owner_guard = ast.parse(
        'owner_kind == previous_identity["ownerKind"]', mode="eval"
    ).body
    warm_owner_guards = [
        node for node in ast.walk(snapshot_fn)
        if isinstance(node, ast.If)
        and ast.dump(node.test, include_attributes=False)
            == ast.dump(expected_warm_owner_guard, include_attributes=False)
    ]
    expected_live_warm_readiness = ast.parse(
        "_readiness_with_identity_deferral("
        "owner_kind, "
        "'PrivateActivity' if owner_kind == 'private' else 'MainActivity', "
        "package + (':private' if owner_kind == 'private' else ''), "
        "min(8.0, marker_remaining), "
        "'uiautomator-app-snapshot-owner-revalidation', "
        "readiness_deadline)",
        mode="eval",
    ).body
    warm_readiness_assignments = [
        node for node in ast.walk(warm_owner_guards[0]) 
        if isinstance(node, ast.Assign)
        and any(named(target, "readiness") for target in node.targets)
        and isinstance(node.value, ast.Call)
        and named(node.value.func, "_readiness_with_identity_deferral")
    ] if len(warm_owner_guards) == 1 and warm_owner_guards[0].body else []
    warm_readiness_valid = (
        len(warm_readiness_assignments) == 1
        and ast.dump(warm_readiness_assignments[0].value, include_attributes=False)
            == ast.dump(expected_live_warm_readiness, include_attributes=False)
    )
    warm_match_assignments = [
        node for node in ast.walk(warm_owner_guards[0])
        if isinstance(node, ast.Assign)
        and any(named(target, "warm_snapshot") for target in node.targets)
        and isinstance(node.value, ast.Call)
        and named(node.value.func, "_app_view_snapshot_identity_matches_readiness")
    ] if len(warm_owner_guards) == 1 and warm_owner_guards[0].body else []
    warm_match_valid = (
        len(warm_match_assignments) == 1
        and ast.dump(warm_match_assignments[0].value, include_attributes=False)
            == ast.dump(expected_verified_warm_flag, include_attributes=False)
    )
    readiness_assignments = [
        node for node in ast.walk(snapshot_fn)
        if isinstance(node, ast.Assign)
        and any(named(target, "readiness") for target in node.targets)
    ]
    live_readiness_assignments = [
        node for node in readiness_assignments
        if isinstance(node.value, ast.Call)
        and named(node.value.func, "_readiness_with_identity_deferral")
    ]
    owner_resolution_calls = [
        node for node in ast.walk(snapshot_fn)
        if isinstance(node, ast.Call)
        and named(node.func, "_app_view_foreground_owner")
    ]
    expected_owner_probe_argv = ast.parse(
        '["shell", "dumpsys", "activity", "activities"]', mode="eval"
    ).body
    owner_probe_calls = [
        node for node in ast.walk(snapshot_fn)
        if isinstance(node, ast.Call)
        and named(node.func, "bounded_adb_command")
        and node.args
        and ast.dump(node.args[0], include_attributes=False)
            == ast.dump(expected_owner_probe_argv, include_attributes=False)
        and any(keyword.arg == "return_result"
                and isinstance(keyword.value, ast.Constant)
                and keyword.value.value is True for keyword in node.keywords)
    ]
    readiness_bound_checks = [
        node for node in snapshot_readiness_checks
        if len(node.args) == 2 and named(node.args[1], "readiness")
    ]
    if (
        "previous_snapshot_root" not in snapshot_parameters
        or not previous_identity_valid
        or len(owner_rejection_guards) != 1
        or not warm_flag_valid
        or not warm_candidate_valid
        or len(warm_owner_guards) != 1
        or not warm_readiness_valid
        or not warm_match_valid
        or len(readiness_assignments) != 3
        or len(live_readiness_assignments) != 2
        or sum(isinstance(node.value, ast.Constant) and node.value.value is None
               for node in readiness_assignments) != 1
        or len(owner_resolution_calls) != 2
        or any(
            len(call.args) != 2
            or not named(call.args[0], "owner_dump")
            or not named(call.args[1], "package")
            for call in owner_resolution_calls
        )
        or len(owner_probe_calls) != 2
        or len(snapshot_readiness_checks) != 2
        or len(readiness_bound_checks) != 2
        or not any(
            isinstance(node, ast.Call) and named(node.func, "app_view_warm_snapshot_budget_ready")
            for node in ast.walk(snapshot_fn)
        )
    ):
        return ("menu-warm-snapshot-owner-not-forwarded",)

    readiness_identity_helper = defs.get("_app_view_snapshot_identity_matches_readiness")
    expected_identity_fields = ast.parse(
        'identity_fields = ('
        '("pid", "pid"), '
        '("processInstanceId", "processInstanceId"), '
        '("activityInstanceId", "activityInstanceId"), '
        '("receiverInstanceId", "receiverInstanceId"), '
        '("receiverThread", "receiverThread"), '
        '("applicationOnCreateElapsedRealtimeMs", "applicationOnCreateElapsedRealtimeMs"), '
        '("receiverReadyElapsedRealtimeMs", "receiverReadyElapsedRealtimeMs"), '
        '("activityLifecycleElapsedRealtimeMs", "activityLifecycleElapsedRealtimeMs"))'
    ).body[0].value
    readiness_identity_assignments = [
        node for node in ast.walk(readiness_identity_helper)
        if isinstance(node, ast.Assign)
        and any(named(target, "identity_fields") for target in node.targets)
    ] if readiness_identity_helper is not None else []
    expected_identity_return = ast.parse(
        "all(previous_identity.get(left) == readiness.get(right) "
        "for left, right in identity_fields)",
        mode="eval",
    ).body
    readiness_identity_returns = [
        node.value for node in ast.walk(readiness_identity_helper)
        if isinstance(node, ast.Return) and node.value is not None
        and ast.dump(node.value, include_attributes=False)
            == ast.dump(expected_identity_return, include_attributes=False)
    ] if readiness_identity_helper is not None else []
    accepted_readiness_guards = [
        node for node in ast.walk(readiness_identity_helper)
        if isinstance(node, ast.If)
        and ast.dump(node.test, include_attributes=False)
            == ast.dump(ast.parse(
                'readiness.get("accepted") is not True', mode="eval"
            ).body, include_attributes=False)
        and any(
            isinstance(statement, ast.Return)
            and isinstance(statement.value, ast.Constant)
            and statement.value.value is False
            for statement in node.body
        )
    ] if readiness_identity_helper is not None else []
    if (
        readiness_identity_helper is None
        or len(readiness_identity_assignments) != 1
        or ast.dump(readiness_identity_assignments[0].value, include_attributes=False)
            != ast.dump(expected_identity_fields, include_attributes=False)
        or len(readiness_identity_returns) != 1
        or ast.dump(readiness_identity_returns[0], include_attributes=False)
            != ast.dump(expected_identity_return, include_attributes=False)
        or len(accepted_readiness_guards) != 1
    ):
        return ("menu-warm-snapshot-owner-identity-incomplete",)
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
        or not any(
            keyword.arg == "caller_deadline"
            and named(keyword.value, "caller_deadline")
            for keyword in route_assignments[0].value.body.keywords
        )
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
    observer_calls = [
        node for node in ast.walk(observer)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        and node.func.attr == "observe" and named(node.func.value, "tracker")
    ]
    sample_observer_calls = [
        node for node in observer_calls
        if len(node.args) == 2
        and named(node.args[0], "last_state")
        and named(node.args[1], "signature")
    ]
    unknown_reset_calls = [
        node for node in observer_calls
        if len(node.args) == 1
        and isinstance(node.args[0], ast.Constant)
        and node.args[0].value == "unknown"
    ]
    terminate_sample_functions = [
        node for node in ast.walk(observer)
        if isinstance(node, ast.FunctionDef) and node.name == "terminate_sample"
    ]
    terminate_reset_calls = [
        node for function in terminate_sample_functions for node in ast.walk(function)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "observe"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "tracker"
        and len(node.args) == 1
        and isinstance(node.args[0], ast.Constant)
        and node.args[0].value == "unknown"
    ]
    snapshot_error_handlers = [
        handler for node in ast.walk(observer) if isinstance(node, ast.Try)
        for handler in node.handlers
        if isinstance(handler.type, ast.Name)
        and handler.type.id == "UiObservationUnavailableError"
    ]
    snapshot_error_reset_calls = [
        node for handler in snapshot_error_handlers for node in ast.walk(handler)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "observe"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "tracker"
        and len(node.args) == 1
        and isinstance(node.args[0], ast.Constant)
        and node.args[0].value == "unknown"
    ]
    if (
        len(observer_calls) != 4
        or len(sample_observer_calls) != 1
        or len(unknown_reset_calls) != 3
        or len(terminate_sample_functions) != 1
        or len(terminate_reset_calls) != 1
        or len(snapshot_error_handlers) != 1
        or len(snapshot_error_reset_calls) != 2
        or "MenuStateObservationTracker()" not in wait_source
        or "wait_for_menu_observation_until_decisive(" not in wait_source
        or "expected_state=expected_state" not in wait_source
        or "menu_closed_evidence_signature(" not in observer_source
        or "menu_unknown_observation_signature(root)" not in observer_source
        or "menu_unknown_stagnation_outcome(tracker.unknown_stagnant_samples)" not in observer_source
        or "raise UiObservationUnavailableError(" not in observer_source
        or "tracker.observe(last_state, signature)" not in observer_source
        or "menu_transition_deadline_outcome(last_state, stable_state)" not in observer_source
        or "while True:" not in observer_source
        or "while time.monotonic() < deadline" in observer_source
    ):
        return ("menu-closed-evidence-not-stabilized-or-partial-deadline-not-honored",)
    ensure = defs["ensure_menu_open"]
    bounded_menu_windows = [
        node for node in ast.walk(ensure)
        if isinstance(node, ast.Call) and named(node.func, "_menu_state_absolute_deadline")
        and len(node.args) == 1
        and ast.dump(node.args[0], include_attributes=False)
            == ast.dump(ast.parse("time.monotonic() + 8.0", mode="eval").body, include_attributes=False)
    ]
    if len(bounded_menu_windows) < 3:
        return ("menu-ensure-open-unbounded-section-deadline",)
    # ensure_menu_open delegates all three initial/post-layout observations
    # to the waiter; each route carries this menu cycle's absolute deadline.
    ensure_wait_calls = [
        node for node in ast.walk(ensure)
        if isinstance(node, ast.Call) and named(node.func, "wait_for_menu_observation_until_decisive")
    ]
    ensure_wait_deadline_calls = [
        call for call in ensure_wait_calls
        if any(keyword.arg == "observation_deadline" and named(keyword.value, "menu_deadline")
               for keyword in call.keywords)
    ]
    if len(ensure_wait_calls) != 3 or len(ensure_wait_deadline_calls) != 3:
        return ("menu-ensure-open-poll-deadline-not-forwarded",)

    # Validate partial-snapshot polling before the newer deadline-forwarding
    # checks. This preserves the mutation's most specific diagnostic: removing
    # the poller must report the missing poll path, not the downstream deadline.
    poll_calls = [
        node for node in ast.walk(scroll)
        if isinstance(node, ast.Call) and named(node.func, "wait_for_menu_observation_until_decisive")
    ]
    stable_closed_guards = [
        node for node in ast.walk(scroll)
        if isinstance(node, ast.If)
        and isinstance(node.test, ast.Compare)
        and named(node.test.left, "menu_state")
        and len(node.test.ops) == 1 and isinstance(node.test.ops[0], ast.NotEq)
        and len(node.test.comparators) == 1
        and isinstance(node.test.comparators[0], ast.Constant)
        and node.test.comparators[0].value == "open"
    ]
    naive_menu_checks = [
        node for node in ast.walk(scroll)
        if isinstance(node, ast.Call) and named(node.func, "menu_is_open")
        and len(node.args) == 1 and named(node.args[0], "root")
    ]
    if len(poll_calls) != 2 or not stable_closed_guards or naive_menu_checks:
        return ("menu-transition-partial-snapshot-not-polled",)

    initial_scroll_polls = [
        call for call in poll_calls
        if any(keyword.arg == "target" and named(keyword.value, "needle")
               for keyword in call.keywords)
    ]
    final_scroll_polls = [
        call for call in poll_calls
        if any(
            keyword.arg == "target"
            and ast.dump(keyword.value, include_attributes=False)
                == ast.dump(ast.parse('needle + ":final"', mode="eval").body, include_attributes=False)
            for keyword in call.keywords
        )
    ]
    if len(initial_scroll_polls) != 1 or not any(
        keyword.arg == "observation_deadline" and named(keyword.value, "menu_deadline")
        for keyword in initial_scroll_polls[0].keywords
    ):
        return ("menu-scroll-initial-snapshot-deadline-not-forwarded",)
    if len(final_scroll_polls) != 1 or not any(
        keyword.arg == "observation_deadline" and named(keyword.value, "menu_deadline")
        for keyword in final_scroll_polls[0].keywords
    ):
        return ("menu-scroll-poll-deadline-not-forwarded",)
    tap_action = defs["tap_menu_action"]
    ensure_open = defs["ensure_menu_open"]
    ensure_parameters = [
        argument.arg for argument in (
            list(ensure_open.args.posonlyargs) + list(ensure_open.args.args)
        )
    ]
    ensure_defaults = ensure_open.args.defaults
    ensure_signature_valid = (
        ensure_parameters[:4] == [
            "initial_root", "absolute_deadline", "menu_retry_state", "seen_request_ids"
        ]
        and len(ensure_defaults) == 4
        and all(isinstance(value, ast.Constant) and value.value is None for value in ensure_defaults)
    )
    action_deadline_assignments = [
        node for node in tap_action.body
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1 and named(node.targets[0], "menu_deadline")
    ]
    expected_action_deadline = ast.parse(
        "_menu_state_absolute_deadline(time.monotonic() + 8.0)", mode="eval"
    ).body
    action_deadline_valid = (
        len(action_deadline_assignments) == 1
        and ast.dump(action_deadline_assignments[0].value, include_attributes=False)
            == ast.dump(expected_action_deadline, include_attributes=False)
    )
    action_retry_state_assignments = [
        node for node in tap_action.body
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1 and named(node.targets[0], "menu_retry_state")
        and isinstance(node.value, ast.Call)
        and named(node.value.func, "_new_menu_fresh_nonce_retry_state")
        and len(node.value.args) == 1 and named(node.value.args[0], "menu_deadline")
    ]
    action_seen_ids_assignments = [
        node for node in tap_action.body
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1 and named(node.targets[0], "seen_request_ids")
        and isinstance(node.value, ast.Call) and named(node.value.func, "set")
        and not node.value.args and not node.value.keywords
    ]
    expected_initial_wait = ast.parse(
        'wait_for_menu_observation_until_decisive('
        'initial_root=None, target="tap-menu-action-initial:" + label, '
        'absolute_deadline=menu_deadline, tracker=MenuStateObservationTracker(), '
        'observation_deadline=menu_deadline, menu_retry_state=menu_retry_state, '
        'seen_request_ids=seen_request_ids)',
        mode="eval",
    ).body
    action_initial_wait_calls = [
        node for node in ast.walk(tap_action)
        if isinstance(node, ast.Call)
        and named(node.func, "wait_for_menu_observation_until_decisive")
        and ast.dump(node, include_attributes=False)
            == ast.dump(expected_initial_wait, include_attributes=False)
    ]
    handoff_calls = [
        node for node in ast.walk(tap_action)
        if isinstance(node, ast.Call) and named(node.func, "ensure_menu_open")
    ]
    expected_handoff = ast.parse(
        "ensure_menu_open(initial_root=root, absolute_deadline=menu_deadline, "
        "menu_retry_state=menu_retry_state, seen_request_ids=seen_request_ids)",
        mode="eval",
    ).body
    handoff_valid = (
        ensure_signature_valid
        and action_deadline_valid
        and len(action_retry_state_assignments) == 1
        and len(action_seen_ids_assignments) == 1
        and len(action_initial_wait_calls) == 1
        and len(handoff_calls) == 1
        and ast.dump(handoff_calls[0], include_attributes=False)
            == ast.dump(expected_handoff, include_attributes=False)
        and action_deadline_assignments[0].lineno < action_retry_state_assignments[0].lineno
        < action_seen_ids_assignments[0].lineno < action_initial_wait_calls[0].lineno
        < handoff_calls[0].lineno
    )
    if not handoff_valid:
        return ("menu-action-snapshot-deadline-owner-handoff-incomplete",)
    destination_calls = [
        node for node in ast.walk(tap_action)
        if isinstance(node, ast.Call) and named(node.func, "wait_for_menu_destination")
    ]
    destination_assignments = [
        statement for statement in tap_action.body
        if isinstance(statement, ast.Assign)
        and len(statement.targets) == 1
        and named(statement.targets[0], "destination_root")
        and isinstance(statement.value, ast.Call)
        and named(statement.value.func, "wait_for_menu_destination")
    ]
    if len(destination_calls) != 1 or len(destination_assignments) != 1:
        return ("menu-action-destination-wait-not-unconditional",)
    if (
        len(destination_assignments[0].value.args) != 3
        or not named(destination_assignments[0].value.args[0], "label")
        or not named(destination_assignments[0].value.args[1], "destination_deadline")
    ):
        return ("menu-action-destination-deadline-not-shared",)
    if not named(destination_assignments[0].value.args[2], "baseline_dispatch_id"):
        return ("menu-action-dispatch-baseline-not-forwarded-to-destination-wait",)
    if not any(
        keyword.arg == "previous_snapshot_root"
        and named(keyword.value, "destination_previous_root")
        for keyword in destination_assignments[0].value.keywords
    ):
        return ("menu-destination-verified-close-owner-not-forwarded",)
    destination_root_returns = [
        statement for statement in tap_action.body
        if isinstance(statement, ast.Return) and named(statement.value, "destination_root")
    ]
    if len(destination_root_returns) != 1 or destination_assignments[0].lineno >= destination_root_returns[0].lineno:
        return ("menu-action-verified-snapshot-not-returned",)
    already_active_guards = [
        statement for statement in tap_action.body
        if isinstance(statement, ast.If)
        and any(isinstance(node, ast.Call) and named(node.func, "destination_is_active")
                for node in ast.walk(statement.test))
    ]
    if (
        len(already_active_guards) != 1
        or not any(isinstance(node, ast.Return) and named(node.value, "root")
                   for statement in already_active_guards[0].body for node in ast.walk(statement))
    ):
        return ("menu-action-idempotent-skip-must-return-root",)
    tap_function = defs.get("tap")
    if tap_function is None:
        return ("menu-action-tap-function-missing",)
    tap_menu_calls = [
        node for node in ast.walk(tap_function)
        if isinstance(node, ast.Call) and named(node.func, "tap_menu_action")
    ]
    forwarded_tap_returns = [
        node for node in ast.walk(tap_function)
        if isinstance(node, ast.Return) and isinstance(node.value, ast.Call)
        and named(node.value.func, "tap_menu_action")
    ]
    if len(tap_menu_calls) != 1 or len(forwarded_tap_returns) != 1:
        return ("menu-action-tap-result-not-forwarded",)

    tap_close_calls = [
        node for node in ast.walk(tap_action)
        if isinstance(node, ast.Call) and named(node.func, "wait_for_menu_state")
        and node.args and isinstance(node.args[0], ast.Constant)
        and node.args[0].value is False
    ]
    bounded_close_calls = [
        node for node in tap_close_calls
        if any(keyword.arg == "absolute_deadline" and named(keyword.value, "menu_close_deadline")
               for keyword in node.keywords)
        and any(keyword.arg == "timeout" and isinstance(keyword.value, ast.Constant)
                and keyword.value.value == 10.0 for keyword in node.keywords)
        and any(keyword.arg == "previous_snapshot_root" and named(keyword.value, "previous_root")
                for keyword in node.keywords)
    ]
    destination_deadline_assignments = [
        node for node in tap_action.body
        if isinstance(node, ast.Assign)
        and any(named(target, "destination_deadline") for target in node.targets)
    ]
    expected_deadline = ast.parse(
        "_menu_state_absolute_deadline(time.monotonic() + 25.0)", mode="eval"
    ).body
    if (
        len(tap_close_calls) != 1 or len(bounded_close_calls) != 1
        or len(destination_deadline_assignments) != 1
        or ast.dump(destination_deadline_assignments[0].value, include_attributes=False)
            != ast.dump(expected_deadline, include_attributes=False)
        or bounded_close_calls[0].lineno >= destination_assignments[0].lineno
    ):
        return ("menu-action-single-absolute-deadline-not-preserved",)
    external_close_guards = [
        node for node in ast.walk(tap_action)
        if isinstance(node, ast.If)
        and isinstance(node.test, ast.Compare)
        and named(node.test.left, "action_kind")
        and len(node.test.ops) == 1 and isinstance(node.test.ops[0], ast.NotEq)
        and len(node.test.comparators) == 1
        and isinstance(node.test.comparators[0], ast.Constant)
        and node.test.comparators[0].value == "system-handoff"
        and any(
            isinstance(child, ast.Call) and named(child.func, "wait_for_menu_state")
            for statement in node.body for child in ast.walk(statement)
        )
    ]
    if len(external_close_guards) != 1:
        return ("menu-action-system-handoff-dismiss-proof-not-separated",)
    destination_predicate = defs["destination_is_active"]
    skip_policy_calls = [
        node for node in ast.walk(destination_predicate)
        if isinstance(node, ast.Call) and named(node.func, "menu_destination_action_should_skip_if_active")
    ]
    if len(skip_policy_calls) != 1:
        return ("menu-destination-idempotent-skip-policy-not-bound",)

    baseline_reader = defs["latest_menu_action_dispatch_id"]
    if (
        len([node for node in ast.walk(baseline_reader)
             if isinstance(node, ast.Call) and named(node.func, "menu_destination_dispatch_label")]) != 1
        or len([node for node in ast.walk(baseline_reader)
                if isinstance(node, ast.Call) and named(node.func, "bounded_adb_command")]) != 1
        or "logcat -d -s NQV-Menu:I | grep -F MENU_ACTION_" not in ast.unparse(baseline_reader)
    ):
        return ("menu-action-dispatch-baseline-reader-incomplete",)

    dispatch_waiter = defs["wait_for_menu_action_dispatch"]
    if (
        len([node for node in ast.walk(dispatch_waiter)
             if isinstance(node, ast.Call) and named(node.func, "menu_destination_dispatch_label")]) != 1
        or len([node for node in ast.walk(dispatch_waiter)
                if isinstance(node, ast.Call) and named(node.func, "menu_action_dispatch_id_is_new")]) != 1
        or len([node for node in ast.walk(dispatch_waiter)
                if isinstance(node, ast.Call) and named(node.func, "bounded_adb_command")]) != 1
        or "MENU_ACTION_DISPATCH_COMPLETE|label=" not in ast.unparse(dispatch_waiter)
        or "MENU_ACTION_ENQUEUED" not in ast.unparse(dispatch_waiter)
        or "MENU_ACTION_DISPATCH_FAILED|label=" not in ast.unparse(dispatch_waiter)
        or "MENU_ACTION_DISPATCH_REJECTED|label=" not in ast.unparse(dispatch_waiter)
        or len([
            node for node in ast.walk(dispatch_waiter)
            if isinstance(node, ast.Call) and named(node.func, "quote")
            and len(node.args) == 1 and named(node.args[0], "dispatch_label")
            and len(node.keywords) == 1 and node.keywords[0].arg == "safe"
            and isinstance(node.keywords[0].value, ast.Constant)
            and node.keywords[0].value.value == ""
        ]) != 1
        or "re.escape(encoded_label)" not in ast.unparse(dispatch_waiter)
        or "logcat -d -s NQV-Menu:I | grep -F MENU_ACTION_" not in ast.unparse(dispatch_waiter)
    ):
        return ("menu-post-dismiss-dispatch-wait-contract-incomplete",)

    tap_action = defs["tap_menu_action"]
    baseline_assignments = [
        node for node in ast.walk(tap_action)
        if isinstance(node, ast.Assign)
        and any(named(target, "baseline_dispatch_id") for target in node.targets)
        and isinstance(node.value, ast.Call)
        and named(node.value.func, "latest_menu_action_dispatch_id")
    ]
    forwarded_calls = [
        node for node in ast.walk(tap_action)
        if isinstance(node, ast.Call) and named(node.func, "wait_for_menu_destination")
        and len(node.args) == 3
        and named(node.args[0], "label")
        and named(node.args[1], "destination_deadline")
        and named(node.args[2], "baseline_dispatch_id")
        and any(
            keyword.arg == "previous_snapshot_root"
            and named(keyword.value, "destination_previous_root")
            for keyword in node.keywords
        )
    ]
    tap_calls = [
        node for node in ast.walk(tap_action)
        if isinstance(node, ast.Call) and named(node.func, "adb")
        and len(node.args) >= 4
        and isinstance(node.args[0], ast.Constant) and node.args[0].value == "shell"
        and isinstance(node.args[1], ast.Constant) and node.args[1].value == "input"
        and isinstance(node.args[2], ast.Constant) and node.args[2].value == "tap"
    ]
    if (
        len(baseline_assignments) != 1 or len(forwarded_calls) != 1
        or len(tap_calls) != 1
        or baseline_assignments[0].lineno >= tap_calls[0].lineno
    ):
        return ("menu-action-dispatch-baseline-not-forwarded-to-destination-wait",)
    # #1568/#1572/#1574: dispatch confirmation runs before menu-close
    # sampling but is capped so it cannot burn the recovery budget:
    # two warm samples + poll inside the same menu_close_deadline, so
    # one proven non-observation recovery still funds two closed
    # samples. The close window itself starts at the tap, after the
    # pre-tap baseline read, capped by the destination deadline.
    dispatch_confirm_calls = [
        node for node in ast.walk(tap_action)
        if isinstance(node, ast.Call) and named(node.func, "wait_for_menu_action_dispatch")
        and len(node.args) == 3
        and named(node.args[0], "label")
        and named(node.args[1], "baseline_dispatch_id")
        and named(node.args[2], "dispatch_confirm_deadline")
    ]
    dispatch_confirm_assignments = [
        node for node in ast.walk(tap_action)
        if isinstance(node, ast.Assign)
        and any(named(target, "dispatch_confirm_deadline") for target in node.targets)
        and "menu_close_deadline - (2 * APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS"
            in ast.unparse(node.value)
    ]
    menu_close_assignments = [
        node for node in ast.walk(tap_action)
        if isinstance(node, ast.Assign)
        and any(named(target, "menu_close_deadline") for target in node.targets)
        and "min(destination_deadline, time.monotonic() + 10.0)"
            in ast.unparse(node.value)
    ]
    menu_close_calls = [
        node for node in ast.walk(tap_action)
        if isinstance(node, ast.Call) and named(node.func, "wait_for_menu_state")
    ]
    if (
        len(dispatch_confirm_calls) != 1
        or len(dispatch_confirm_assignments) != 1
        or len(menu_close_assignments) != 1
        or len(menu_close_calls) != 1
        or dispatch_confirm_calls[0].lineno >= menu_close_calls[0].lineno
        or dispatch_confirm_calls[0].lineno <= tap_calls[0].lineno
        or menu_close_assignments[0].lineno <= tap_calls[0].lineno
    ):
        return ("menu-action-dispatch-confirm-not-before-menu-close",)
    # No-sample recovery: quiescence must preserve the two-sample
    # reserve, a spent claim with a verified owner may dispatch at
    # the final-sample floor, and every dismiss path reuses its
    # verified pre-dismiss owner instead of a cold first sample.
    if (
        "recovery_dispatch_no_sample =" not in source
        or "recovery_dispatch_partial_sample =" not in source
        or source.count("_proof_samples_still_needed() == 2") < 1
        or source.count("two_sample_reserve =") < 1
        or "transport_proof_reserve = menu_closed_proof_reserve_seconds(" not in source
        # #1601: recovery claim/cooldown dispatch floor is the shared
        # recovery floor, never the full proof reserve (+cooldown).
        or "transport_recovery_floor =" not in source
        or source.count("proof_reserve_seconds=transport_recovery_floor") < 3
        or "proof_reserve_seconds=transport_proof_reserve" in source
        or ">= transport_floor + transport_cooldown_margin" in source
        or source.count("previous_snapshot_root=previous_root") < 4
    ):
        return ("menu-close-no-sample-recovery-not-bound",)

    destination_wait = defs["wait_for_menu_destination"]
    dispatch_wait_calls = [
        node for node in ast.walk(destination_wait)
        if isinstance(node, ast.Call) and named(node.func, "wait_for_menu_action_dispatch")
    ]
    handoff_branches = [
        node for node in ast.walk(destination_wait)
        if isinstance(node, ast.If)
        and isinstance(node.test, ast.Compare)
        and named(node.test.left, "action_kind")
        and len(node.test.ops) == 1 and isinstance(node.test.ops[0], ast.Eq)
        and len(node.test.comparators) == 1
        and isinstance(node.test.comparators[0], ast.Constant)
        and node.test.comparators[0].value == "system-handoff"
    ]
    if len(dispatch_wait_calls) != 1 or len(handoff_branches) != 1:
        return ("menu-destination-dispatch-wait-or-handoff-branch-missing",)
    if dispatch_wait_calls[0].lineno <= handoff_branches[0].lineno:
        return ("menu-destination-dispatch-wait-must-follow-system-handoff-branch",)
    if not (
        len(dispatch_wait_calls[0].args) == 3
        and named(dispatch_wait_calls[0].args[2], "dispatch_deadline")
    ):
        return ("menu-destination-dispatch-reserve-not-capped",)
    if not any(
        isinstance(node, ast.Call) and named(node.func, "wait_for_menu_external_handoff")
        for node in ast.walk(destination_wait)
    ):
        return ("menu-destination-system-handoff-callback-verification-missing",)
    destination_ui_calls = [
        node for node in ast.walk(destination_wait)
        if isinstance(node, ast.Call) and named(node.func, "ui_tree")
    ]
    if (
        len(destination_ui_calls) != 1
        or not any(
            keyword.arg == "observation_deadline" and named(keyword.value, "attempt_deadline")
            for keyword in destination_ui_calls[0].keywords
        )
    ):
        return ("menu-destination-poll-deadline-not-forwarded",)
    if not (
        any(
            keyword.arg == "previous_snapshot_root"
            and named(keyword.value, "last_verified_root")
            for keyword in destination_ui_calls[0].keywords
        )
        and any(
            keyword.arg == "seen_request_ids"
            and named(keyword.value, "seen_request_ids")
            for keyword in destination_ui_calls[0].keywords
        )
        and sum(
            1 for node in ast.walk(destination_wait)
            if isinstance(node, ast.Call)
            and named(node.func, "menu_destination_attempt_budget")
            and len(node.args) == 5
            and named(node.args[4], "attempts")
        ) == 3
        and any(
            keyword.arg == "final_sample_dispatch"
            and named(keyword.value, "final_sample")
            for keyword in destination_ui_calls[0].keywords
        )
    ):
        return ("menu-destination-attempt-budget-not-bound",)
    # #1591: the funded destination final/recovery window must be
    # honoured by the snapshot dispatch gate; binding it only to the
    # menu-close defer/retry machinery refused 2.20-3.80s windows
    # pre-dispatch against the 4.20s gate (owner/nonce unverified).
    if "final_sample = app_view_final_sample_eligible(" not in source:
        return ("menu-destination-final-sample-floor-not-bound",)
    # #1592: the funded final window must also fund its progress
    # wait (retry result-read reserve, not the full 1.25s reserve
    # double-charged after owner/dispatch overhead), and a retry
    # broadcast/receipt rc failure without a hard rejection marker
    # must stay a typed transport non-observation for bounded
    # waiter recovery, never a plain terminal RuntimeError.
    # #1596: a bounded Web-DOM home destination ("Tab mới") funds a
    # 4.40s first window, shorter than watchdog+poll+3.50s DOM
    # reserve, so that sample must use the same in-window progress
    # cap or it can never publish and owner/nonce stays unverified.
    if (
        "progress_timeout = app_view_final_sample_progress_cap_seconds(" not in source
        or not re.search(
            r"app_view_bounded_progress_cap_eligible\(\s*require_web_dom,\s*final_sample\s*\)",
            source,
        )
        or not re.search(
            r"APP_VIEW_WEB_DOM_RESULT_READ_RESERVE_SECONDS\s+if require_web_dom",
            source,
        )
        or len(re.findall(r"warm-receipt-missing['\"], retry_request_id,", source)) != 2
    ):
        return ("menu-destination-final-sample-progress-not-bound",)
    # #1583: verified close owner seeds the destination baseline (its
    # nonce pre-seen), and only a hard owner change clears the warm
    # baseline after an unverified sample.
    destination_source = ast.unparse(destination_wait)
    if (
        "initial_verified_root = previous_snapshot_root if _verified_app_owned_snapshot_identity(previous_snapshot_root) is not None else None" not in destination_source
        or "last_verified_root = initial_verified_root" not in destination_source
        or "hard_owner_change =" not in destination_source
        or "if hard_owner_change:" not in destination_source
        or destination_source.count("retry_floor = menu_destination_retry_floor_seconds(") != 2
    ):
        return ("menu-destination-verified-owner-baseline-not-bound",)
    # #1570: dispatch registers the nonce in seen_request_ids before
    # broadcast; freshness must bind to the pre-attempt snapshot of the
    # set, never the live set (which rejects every sample).
    seen_snapshot_assignments = [
        node for node in ast.walk(destination_wait)
        if isinstance(node, ast.Assign)
        and any(named(target, "seen_before_attempt") for target in node.targets)
        and isinstance(node.value, ast.Call)
        and named(node.value.func, "set")
        and len(node.value.args) == 1
        and named(node.value.args[0], "seen_request_ids")
    ]
    nonce_freshness_checks = [
        node for node in ast.walk(destination_wait)
        if isinstance(node, ast.Compare)
        and named(node.left, "request_id")
        and len(node.ops) == 1 and isinstance(node.ops[0], ast.NotIn)
        and len(node.comparators) == 1
        and named(node.comparators[0], "seen_before_attempt")
    ]
    stale_nonce_checks = [
        node for node in ast.walk(destination_wait)
        if isinstance(node, ast.Compare)
        and named(node.left, "request_id")
        and len(node.ops) == 1 and isinstance(node.ops[0], ast.NotIn)
        and len(node.comparators) == 1
        and named(node.comparators[0], "seen_request_ids")
    ]
    if (
        len(seen_snapshot_assignments) != 1
        or seen_snapshot_assignments[0].lineno >= destination_ui_calls[0].lineno
        or len(nonce_freshness_checks) != 1
        or stale_nonce_checks
    ):
        return ("menu-destination-nonce-seen-check-not-bound",)
    destination_tracker_constructors = [
        node for node in ast.walk(destination_wait)
        if isinstance(node, ast.Call) and named(node.func, "MenuDestinationObservationTracker")
    ]
    destination_tracker_observations = [
        node for node in ast.walk(destination_wait)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        and node.func.attr == "observe" and named(node.func.value, "tracker")
    ]
    stable_destination_gate = [
        call for node in ast.walk(destination_wait)
        if isinstance(node, ast.If)
        for call in ast.walk(node.test)
        if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
        and call.func.attr == "observe" and named(call.func.value, "tracker")
    ]
    if (
        len(destination_tracker_constructors) != 1
        or not destination_tracker_observations
        or len(stable_destination_gate) != 1
    ):
        return ("menu-destination-two-positive-samples-not-required",)
    owner_pair_calls = [
        node for node in ast.walk(destination_wait)
        if isinstance(node, ast.Call) and named(node.func, "menu_destination_activity_process_owner_valid")
    ]
    if len(owner_pair_calls) != 1:
        return ("menu-destination-activity-process-owner-not-verified",)
    focus_ready_calls = [
        node for node in ast.walk(destination_wait)
        if isinstance(node, ast.Call) and named(node.func, "menu_destination_focus_ready")
    ]
    focus_ready_returns = [
        child for node in ast.walk(destination_wait)
        if isinstance(node, ast.If)
        and any(isinstance(test_node, ast.Call) and named(test_node.func, "menu_destination_focus_ready")
                for test_node in ast.walk(node.test))
        for statement in node.body for child in ast.walk(statement)
        if isinstance(child, ast.Return) and named(child.value, "root")
    ]
    if len(focus_ready_calls) != 1 or len(focus_ready_returns) != 1:
        return ("menu-destination-verified-snapshot-not-returned",)
    if not any(
        isinstance(node, ast.Call) and named(node.func, "menu_destination_focus_ready")
        for node in ast.walk(destination_wait)
    ):
        return ("menu-destination-focus-owner-not-verified",)
    if not any(
        isinstance(node, ast.Call) and named(node.func, "request_app_navigation_snapshot")
        for node in ast.walk(destination_wait)
    ):
        return ("menu-destination-navigation-owner-snapshot-missing",)
    focus_budget_assignments = [
        node for node in ast.walk(destination_wait)
        if isinstance(node, ast.Assign)
        and any(named(target, "nav_budget") for target in node.targets)
    ]
    expected_focus_budget = ast.parse(
        "min(_NAVIGATION_BROADCAST_COMMAND_TIMEOUT_SECONDS + _NAVIGATION_DISPATCH_OWNER_RESERVE_SECONDS, nav_remaining / 2.1)", mode="eval"
    ).body
    if (
        len(focus_budget_assignments) != 1
        or ast.dump(focus_budget_assignments[0].value, include_attributes=False)
            != ast.dump(expected_focus_budget, include_attributes=False)
    ):
        return ("menu-destination-focus-budget-below-measured-broadcast-plus-owner-reserve",)
    if not any(
        isinstance(node, ast.Call) and named(node.func, "menu_destination_action_policy")
        for node in ast.walk(destination_wait)
    ):
        return ("menu-destination-action-kind-not-verified",)
    if not any(
        isinstance(node, ast.Call) and named(node.func, "wait_for_menu_external_handoff")
        for node in ast.walk(destination_wait)
    ):
        return ("menu-destination-system-handoff-not-verified",)
    if any(
        isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        and named(node.func.value, "time") and node.func.attr == "sleep"
        and node.args and isinstance(node.args[0], ast.Constant)
        for node in ast.walk(destination_wait)
    ):
        return ("menu-destination-fixed-sleep-forbidden",)

    # Dynamic Debug receivers are action-scoped and require DUMP from the shell sender.
    # Intent.parseCommandArgs for am broadcast does not accept -p; --receiver-permission
    # filters recipients rather than granting the shell sender permission.
    broadcast_helper = defs.get("_debug_broadcast_args")
    if broadcast_helper is None:
        return ("menu-debug-broadcast-helper-missing",)
    helper_arguments = [
        argument.arg for argument in (
            list(broadcast_helper.args.posonlyargs)
            + list(broadcast_helper.args.args)
            + list(broadcast_helper.args.kwonlyargs)
        )
    ]
    helper_returns = [
        node.value for node in ast.walk(broadcast_helper)
        if isinstance(node, ast.Return) and node.value is not None
    ]
    expected_helper_return = ast.parse(
        '("shell", "am", "broadcast", "-a", action, "--es", "requestId", request_id)',
        mode="eval",
    ).body
    helper_constants = {
        node.value for node in ast.walk(broadcast_helper)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }
    action_set_assignments = [
        node for node in tree.body
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and named(node.targets[0], "_DEBUG_ACCEPTANCE_BROADCAST_ACTIONS")
    ]
    action_set_constants = {
        node.value for node in ast.walk(action_set_assignments[0].value)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    } if len(action_set_assignments) == 1 else set()
    required_debug_actions = {
        "vn.nongquangvinh.nqvbrowser.action.DEBUG_NAVIGATION_SNAPSHOT",
        "vn.nongquangvinh.nqvbrowser.action.DEBUG_PRIVATE_NAVIGATION_SNAPSHOT",
        "vn.nongquangvinh.nqvbrowser.action.DEBUG_UI_TREE_SNAPSHOT",
        "vn.nongquangvinh.nqvbrowser.action.DEBUG_PRIVATE_UI_TREE_SNAPSHOT",
        "vn.nongquangvinh.nqvbrowser.action.DEBUG_SET_ACCEPTANCE_INPUT",
        "vn.nongquangvinh.nqvbrowser.action.DEBUG_PRIVATE_SET_ACCEPTANCE_INPUT",
    }
    invalid_broadcast_options = {"-p", "--receiver-permission"}
    if (
        helper_arguments != ["action", "request_id"]
        or len(helper_returns) != 1
        or ast.dump(helper_returns[0], include_attributes=False)
            != ast.dump(expected_helper_return, include_attributes=False)
        or len(action_set_assignments) != 1
        or not required_debug_actions.issubset(action_set_constants)
        or invalid_broadcast_options.intersection(helper_constants)
    ):
        return ("menu-debug-broadcast-invalid-options",)
    broadcast_callers = {
        # Count effective production dispatch paths, not only syntactically direct
        # calls: the warm app-view path delegates through its one-shell builder,
        # while cold and HWUI-retry paths call the argv helper directly.
        "application_ui_tree_snapshot": 3,
        "visual_application_ui_tree_snapshot": 1,
        "request_app_navigation_snapshot": 1,
        "set_focused_browser_input_exact": 1,
    }
    for caller_name, expected_paths in broadcast_callers.items():
        caller = defs.get(caller_name)
        direct_helper_calls = [
            node for node in ast.walk(caller)
            if isinstance(node, ast.Call) and named(node.func, "_debug_broadcast_args")
        ] if caller is not None else []
        effective_paths = len(direct_helper_calls)
        if caller_name == "application_ui_tree_snapshot":
            warm_builder_calls = [
                node for node in ast.walk(caller)
                if isinstance(node, ast.Call)
                and named(node.func, "_warm_app_view_snapshot_command_args")
            ] if caller is not None else []
            warm_builder = defs.get("_warm_app_view_snapshot_command_args")
            warm_builder_broadcast_calls = [
                node for node in ast.walk(warm_builder)
                if isinstance(node, ast.Call) and named(node.func, "_debug_broadcast_args")
            ] if warm_builder is not None else []
            warm_builder_assignments = [
                node for node in ast.walk(caller)
                if isinstance(node, ast.Assign)
                and any(named(target, "warm_snapshot_command_args") for target in node.targets)
            ] if caller is not None else []
            warm_snapshot_guards = [
                node for node in ast.walk(caller)
                if isinstance(node, ast.If) and named(node.test, "warm_snapshot")
            ] if caller is not None else []
            expected_warm_builder_call = ast.parse(
                "_warm_app_view_snapshot_command_args(action, request_id, package, receipt_path)",
                mode="eval",
            ).body
            expected_warm_builder_broadcast = ast.parse(
                "_debug_broadcast_args(action, request_id)", mode="eval"
            ).body
            warm_builder_returns = [
                node.value for node in ast.walk(warm_builder)
                if isinstance(node, ast.Return) and node.value is not None
            ] if warm_builder is not None else []
            expected_warm_builder_return = ast.parse(
                '("shell", command)', mode="eval"
            ).body
            builder_assignment_valid = (
                len(warm_builder_assignments) == 1
                and len(warm_builder_calls) == 1
                and ast.dump(warm_builder_assignments[0].value, include_attributes=False)
                    == ast.dump(expected_warm_builder_call, include_attributes=False)
                and len(warm_snapshot_guards) == 1
                and any(
                    child is warm_builder_assignments[0]
                    for statement in warm_snapshot_guards[0].body
                    for child in ast.walk(statement)
                )
            )
            if (
                len(direct_helper_calls) != 2
                or not builder_assignment_valid
                or len(warm_builder_broadcast_calls) != 1
                or ast.dump(warm_builder_broadcast_calls[0], include_attributes=False)
                    != ast.dump(expected_warm_builder_broadcast, include_attributes=False)
                or len(warm_builder_returns) != 1
                or ast.dump(warm_builder_returns[0], include_attributes=False)
                    != ast.dump(expected_warm_builder_return, include_attributes=False)
            ):
                return ("menu-debug-broadcast-callsite-missing:" + caller_name,)
            effective_paths += len(warm_builder_calls)
        if effective_paths != expected_paths:
            return ("menu-debug-broadcast-callsite-missing:" + caller_name,)

    # A second menu snapshot must fit its full broadcast+receipt pair inside the
    # already budgeted 500ms window. Do not split it into two 250ms adb clients:
    # per-process startup overhead can consume one whole slice before broadcast.
    warm_dispatch_guards = [
        node for node in ast.walk(snapshot_fn)
        if isinstance(node, ast.If) and named(node.test, "warm_snapshot")
        and any(
            isinstance(child, ast.Assign)
            and any(named(target, "warm_dispatch_result") for target in child.targets)
            for statement in node.body for child in ast.walk(statement)
        )
    ]
    if len(warm_dispatch_guards) != 1:
        return ("menu-warm-snapshot-dispatch-receipt-reserve-not-preserved",)
    warm_body = warm_dispatch_guards[0].body
    warm_calls = [
        node for statement in warm_body for node in ast.walk(statement)
        if isinstance(node, ast.Call) and named(node.func, "bounded_adb_command")
    ]
    expected_warm_argv = ast.parse(
        "list(warm_snapshot_command_args)", mode="eval"
    ).body
    warm_call_valid = (
        len(warm_calls) == 1
        and len(warm_calls[0].args) == 1
        and ast.dump(warm_calls[0].args[0], include_attributes=False)
            == ast.dump(expected_warm_argv, include_attributes=False)
    )
    warm_timeouts = [
        keyword.value for call in warm_calls for keyword in call.keywords
        if keyword.arg == "timeout"
    ]
    expected_warm_timeout = ast.parse(
        "min(APP_VIEW_WARM_SNAPSHOT_DISPATCH_RECEIPT_RESERVE_SECONDS, dispatch_remaining)",
        mode="eval",
    ).body
    warm_timeout_valid = (
        len(warm_timeouts) == 1
        and ast.dump(warm_timeouts[0], include_attributes=False)
            == ast.dump(expected_warm_timeout, include_attributes=False)
    )
    warm_result_flags = {
        keyword.arg: keyword.value for call in warm_calls for keyword in call.keywords
    }
    warm_flags_valid = (
        len(warm_calls) == 1
        and len(warm_result_flags) == 3
        and isinstance(warm_result_flags.get("check"), ast.Constant)
        and warm_result_flags["check"].value is False
        and isinstance(warm_result_flags.get("return_result"), ast.Constant)
        and warm_result_flags["return_result"].value is True
    )

    # The warm builder is the single-shell dispatch adapter. Lock its command
    # construction and all process/receipt guards here, not the retired nested
    # adb shell sh -c implementation.
    warm_builder = defs.get("_warm_app_view_snapshot_command_args")
    warm_broadcast_assignments = [
        node for node in ast.walk(warm_builder)
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1 and named(node.targets[0], "broadcast_args")
    ] if warm_builder is not None else []
    expected_warm_broadcast = ast.parse(
        "broadcast_args = _debug_broadcast_args(action, request_id)", mode="exec"
    ).body[0]
    warm_command_assignments = [
        node for node in ast.walk(warm_builder)
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1 and named(node.targets[0], "command")
    ] if warm_builder is not None else []
    expected_warm_command = ast.parse(
        r'''command = (
            " ".join(broadcast_args[1:])
            + "; printf '\\n__NQV_WARM_UI_TREE_RECEIPT__\\n'; "
            + "run-as " + package + " cat " + receipt_path
        )''',
        mode="exec",
    ).body[0]
    warm_builder_returns = [
        node.value for node in ast.walk(warm_builder)
        if isinstance(node, ast.Return) and node.value is not None
    ] if warm_builder is not None else []
    expected_warm_builder_return = ast.parse(
        '("shell", command)', mode="eval"
    ).body

    expected_package_guard = ast.parse(
        r'''not re.fullmatch(
            r"vn\.nongquangvinh\.nqvbrowser(?::private)?", str(package)
        )''',
        mode="eval",
    ).body
    expected_receipt_guard = ast.parse(
        r'''not re.fullmatch(
            r"cache/nqv-ui-tree-dispatch-nqv-view-[0-9]+\.json", str(receipt_path)
        )''',
        mode="eval",
    ).body
    expected_shell_guard = ast.parse(
        'not broadcast_args or broadcast_args[0] != "shell"', mode="eval"
    ).body
    warm_builder_guards = [
        node.test for node in ast.walk(warm_builder)
        if isinstance(node, ast.If)
    ] if warm_builder is not None else []
    warm_builder_constants = {
        node.value for node in ast.walk(warm_builder)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    } if warm_builder is not None else set()
    warm_broadcast_valid = (
        len(warm_broadcast_assignments) == 1
        and ast.dump(warm_broadcast_assignments[0], include_attributes=False)
            == ast.dump(expected_warm_broadcast, include_attributes=False)
        and len(warm_builder_returns) == 1
        and ast.dump(warm_builder_returns[0], include_attributes=False)
            == ast.dump(expected_warm_builder_return, include_attributes=False)
    )
    warm_command_valid = (
        len(warm_command_assignments) == 1
        and ast.dump(warm_command_assignments[0], include_attributes=False)
            == ast.dump(expected_warm_command, include_attributes=False)
        and len(warm_builder_guards) == 3
        and all(
            any(
                ast.dump(guard, include_attributes=False) == ast.dump(expected, include_attributes=False)
                for guard in warm_builder_guards
            )
            for expected in (
                expected_package_guard, expected_receipt_guard, expected_shell_guard
            )
        )
        and "; printf '\\n__NQV_WARM_UI_TREE_RECEIPT__\\n'; " in warm_builder_constants
        and "run-as " in warm_builder_constants
        and " cat " in warm_builder_constants
        and not any(
            " -p " in value or "--receiver-permission" in value or "sh -c" in value
            for value in warm_builder_constants
        )
    )
    separator_assignments = [
        node for statement in warm_body for node in ast.walk(statement)
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1 and named(node.targets[0], "receipt_separator")
        and isinstance(node.value, ast.Constant)
        and node.value.value == "\n__NQV_WARM_UI_TREE_RECEIPT__\n"
    ]
    separator_find_calls = [
        node for statement in warm_body for node in ast.walk(statement)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        and named(node.func.value, "combined_output") and node.func.attr == "find"
        and len(node.args) == 1 and named(node.args[0], "receipt_separator")
    ]
    expected_broadcast_slice = ast.parse(
        "broadcast_output = combined_output[:separator_position]", mode="exec"
    ).body[0]
    expected_receipt_slice = ast.parse(
        "receipt_output = combined_output[separator_position + len(receipt_separator):]",
        mode="exec",
    ).body[0]
    # Recovery initializes both output variables before the compound stdout
    # split. Count both assignments, but validate only the two combined_output
    # slices; the empty recovery values are not slices and must not be mistaken
    # for missing/duplicate split operations.
    broadcast_output_assignments = [
        node for statement in warm_body for node in ast.walk(statement)
        if isinstance(node, ast.Assign)
        and any(named(target, "broadcast_output") for target in node.targets)
    ]
    broadcast_slices = [
        node for node in broadcast_output_assignments
        if isinstance(node.value, ast.Subscript)
        and named(node.value.value, "combined_output")
    ]
    receipt_output_assignments = [
        node for statement in warm_body for node in ast.walk(statement)
        if isinstance(node, ast.Assign)
        and any(named(target, "receipt_output") for target in node.targets)
    ]
    receipt_slices = [
        node for node in receipt_output_assignments
        if isinstance(node.value, ast.Subscript)
        and named(node.value.value, "combined_output")
    ]
    split_valid = (
        len(separator_assignments) == 1
        and len(separator_find_calls) == 1
        and len(broadcast_output_assignments) == 2
        and len(broadcast_slices) == 1
        and len(receipt_output_assignments) == 2
        and len(receipt_slices) == 1
        and ast.dump(broadcast_slices[0], include_attributes=False)
            == ast.dump(expected_broadcast_slice, include_attributes=False)
        and ast.dump(receipt_slices[0], include_attributes=False)
            == ast.dump(expected_receipt_slice, include_attributes=False)
    )
    warm_hidden_adb_calls = [
        node for statement in warm_body for node in ast.walk(statement)
        if isinstance(node, ast.Call) and named(node.func, "adb")
    ]
    if not (
        warm_call_valid and warm_timeout_valid and warm_flags_valid
        and warm_broadcast_valid and warm_command_valid
        and split_valid and not warm_hidden_adb_calls
    ):
        return ("menu-warm-snapshot-dispatch-receipt-reserve-not-preserved",)

    # A timed-out warm compound shell command may have delivered its nonce.
    # Reconcile only that receipt, under the attempt boundary (#1598:
    # never the original deadline, which would burn the closed-proof
    # reserve), before giving up.
    receipt_reconcile_fn = defs.get("_read_warm_snapshot_receipt_after_transport_timeout")
    receipt_reconcile_source = (
        ast.get_source_segment(source, receipt_reconcile_fn)
        if receipt_reconcile_fn is not None else ""
    ) or ""
    reconcile_parameters = [
        argument.arg for argument in (
            list(receipt_reconcile_fn.args.posonlyargs)
            + list(receipt_reconcile_fn.args.args)
        )
    ] if receipt_reconcile_fn is not None else []
    expected_reconcile_parameters = ["package", "receipt_path", "deadline", "adb_reader"]
    reconcile_timeout_calls = [
        node for node in ast.walk(receipt_reconcile_fn)
        if isinstance(node, ast.Call)
        and named(node.func, "app_view_warm_snapshot_receipt_reconcile_timeout")
    ] if receipt_reconcile_fn is not None else []
    expected_reconcile_timeout = ast.parse(
        "app_view_warm_snapshot_receipt_reconcile_timeout(deadline - time.monotonic())",
        mode="eval",
    ).body
    reconcile_reader_calls = [
        node for node in ast.walk(receipt_reconcile_fn)
        if isinstance(node, ast.Call) and named(node.func, "adb_reader")
    ] if receipt_reconcile_fn is not None else []
    expected_reconcile_reader = ast.parse(
        'adb_reader(["shell", "run-as", package, "cat", receipt_path], '
        "timeout=receipt_timeout, check=False, return_result=True)",
        mode="eval",
    ).body
    reconcile_forbidden_calls = [
        node for node in ast.walk(receipt_reconcile_fn)
        if isinstance(node, ast.Call) and (
            named(node.func, "_debug_broadcast_args")
            or named(node.func, "_warm_app_view_snapshot_command_args")
        )
    ] if receipt_reconcile_fn is not None else []
    reconcile_timeout_assignments = [
        node for node in ast.walk(receipt_reconcile_fn)
        if isinstance(node, ast.Assign)
        and any(named(target, "receipt_timeout") for target in node.targets)
    ] if receipt_reconcile_fn is not None else []
    reconcile_none_guards = [
        node for node in ast.walk(receipt_reconcile_fn)
        if isinstance(node, ast.If)
        and ast.dump(node.test, include_attributes=False)
            == ast.dump(ast.parse("receipt_timeout is None", mode="eval").body, include_attributes=False)
        and any(
            isinstance(statement, ast.Return)
            and isinstance(statement.value, ast.Constant)
            and statement.value.value is None
            for statement in node.body
        )
    ] if receipt_reconcile_fn is not None else []
    reconcile_timeout_handlers = [
        handler for node in ast.walk(receipt_reconcile_fn)
        if isinstance(node, ast.Try)
        for handler in node.handlers
        if handler.type is not None and named(handler.type, "BoundedAdbCommandTimeout")
        and any(
            isinstance(statement, ast.Return)
            and isinstance(statement.value, ast.Constant)
            and statement.value.value is None
            for statement in handler.body
        )
    ] if receipt_reconcile_fn is not None else []
    reconcile_caller_sites = [
        node for node in ast.walk(snapshot_fn)
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1 and named(node.targets[0], "receipt_output")
        and isinstance(node.value, ast.Call)
        and named(node.value.func, "_read_warm_snapshot_receipt_after_transport_timeout")
    ] if snapshot_fn is not None else []
    expected_reconcile_caller = ast.parse(
        "receipt_output = _read_warm_snapshot_receipt_after_transport_timeout("
        "package, receipt_path, nonobservation_deadline)",
        mode="exec",
    ).body[0]
    reconcile_timeout_guards = [
        node for node in ast.walk(snapshot_fn)
        if isinstance(node, ast.If)
        and named(node.test, "warm_dispatch_timed_out")
        and len(reconcile_caller_sites) == 1
        and any(
            child is reconcile_caller_sites[0]
            for statement in node.body for child in ast.walk(statement)
        )
    ] if snapshot_fn is not None else []
    reconcile_separator_guards = [
        node for node in ast.walk(snapshot_fn)
        if isinstance(node, ast.If)
        and ast.dump(node.test, include_attributes=False)
            == ast.dump(ast.parse("separator_position < 0", mode="eval").body, include_attributes=False)
        and len(reconcile_timeout_guards) == 1
        and any(
            child is reconcile_timeout_guards[0]
            for statement in node.body for child in ast.walk(statement)
        )
    ] if snapshot_fn is not None else []
    if (
        receipt_reconcile_fn is None
        or reconcile_parameters != expected_reconcile_parameters
        or len(reconcile_timeout_calls) != 1
        or ast.dump(reconcile_timeout_calls[0], include_attributes=False)
            != ast.dump(expected_reconcile_timeout, include_attributes=False)
        or len(reconcile_reader_calls) != 1
        or ast.dump(reconcile_reader_calls[0], include_attributes=False)
            != ast.dump(expected_reconcile_reader, include_attributes=False)
        or reconcile_forbidden_calls
        or len(reconcile_timeout_assignments) != 1
        or len(reconcile_none_guards) != 1
        or len(reconcile_timeout_handlers) != 1
        or len(reconcile_caller_sites) != 1
        or ast.dump(reconcile_caller_sites[0], include_attributes=False)
            != ast.dump(expected_reconcile_caller, include_attributes=False)
        or len(reconcile_timeout_guards) != 1
        or len(reconcile_separator_guards) != 1
        or "vn\\.nongquangvinh\\.nqvbrowser(?::private)?" not in receipt_reconcile_source
        or "cache/nqv-ui-tree-dispatch-nqv-view-[0-9]+\\.json" not in receipt_reconcile_source
        or "if result.returncode != 0:" not in receipt_reconcile_source
        or "return output if output.strip() else None" not in receipt_reconcile_source
        or "same-nonce-receipt-reconciled" not in (ast.get_source_segment(source, snapshot_fn) or "")
    ):
        return ("menu-warm-snapshot-receipt-reconciliation-missing",)

    ui_tree_source = ast.get_source_segment(source, defs["ui_tree"]) or ""
    app_snapshot_source = ast.get_source_segment(source, defs.get("application_ui_tree_snapshot")) or ""
    nonce_helper_node = defs.get("_new_app_view_request_id")
    nonce_helper_source = (
        ast.get_source_segment(source, nonce_helper_node) if nonce_helper_node is not None else ""
    ) or ""
    poller_source = ast.get_source_segment(
        source, defs["wait_for_menu_observation_until_decisive"]
    ) or ""
    if (
        "required_observation = APP_VIEW_WARM_SNAPSHOT_MIN_SINGLE_DISPATCH_SECONDS"
        not in ui_tree_source
    ):
        return ("menu-confirmation-single-dispatch-budget-gate-missing",)
    if (
        "absolute_deadline=observation_deadline" not in ui_tree_source
        or "deadline = float(absolute_deadline)" not in app_snapshot_source
    ):
        return ("menu-confirmation-absolute-deadline-not-inherited",)
    if (
        "APP_VIEW_WARM_SNAPSHOT_MIN_SINGLE_DISPATCH_SECONDS" not in app_snapshot_source
        or "def _deadline_step_timeout" not in app_snapshot_source
        or "_deadline_step_timeout(" not in app_snapshot_source
    ):
        return ("menu-confirmation-per-step-deadline-cap-missing",)
    if (
        "seen_request_ids" not in nonce_helper_source
        or "candidate not in seen_request_ids" not in nonce_helper_source
        or "_new_app_view_request_id(seen_request_ids)" not in app_snapshot_source
    ):
        return ("menu-confirmation-fresh-request-id-reservation-missing",)
    if (
        "app_view_snapshot_start_stall_retry_allowed(" not in app_snapshot_source
        or "retry_count=0" not in app_snapshot_source
        or "_new_app_view_request_id(seen_request_ids)" not in app_snapshot_source
    ):
        return ("menu-confirmation-hwui-retry-cause-or-cap-guard-missing",)
    if (
        "active_owner_identity" not in poller_source
        or "owner_identity != active_owner_identity" not in poller_source
        or "last_sample_request_id" not in poller_source
        or "snapshot_request_id == last_sample_request_id" not in poller_source
        or "last_sample_observed_at" not in poller_source
        or "observed_at <= last_sample_observed_at" not in poller_source
    ):
        return ("menu-confirmation-owner-nonce-monotonic-guard-missing",)
    expected_terminal_guard = ast.parse(
        'bool(getattr(error, "terminal", False)) or '
        "next_allowed_at is None or remaining <= 0.0",
        mode="eval",
    ).body
    terminal_break_guards = [
        node for node in ast.walk(observer)
        if isinstance(node, ast.If)
        and ast.dump(node.test, include_attributes=False)
            == ast.dump(expected_terminal_guard, include_attributes=False)
        and any(
            isinstance(statement, ast.Assign)
            and len(statement.targets) == 1
            and named(statement.targets[0], "terminal_error")
            and named(statement.value, "error")
            for statement in node.body
        )
        and any(isinstance(statement, ast.Break) for statement in node.body)
    ]
    retry_reserve_assignments = [
        node for node in ast.walk(observer)
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and named(node.targets[0], "retry_reserve")
        and isinstance(node.value, ast.IfExp)
        # #1593: cooldown reserves every closed sample still needed.
        and named(node.value.body, "proof_retry_reserve")
        and isinstance(node.value.orelse, ast.IfExp)
        and named(
            node.value.orelse.body,
            "APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS",
        )
        and named(
            node.value.orelse.orelse,
            "APP_VIEW_WARM_SNAPSHOT_MIN_SINGLE_DISPATCH_SECONDS",
        )
    ]
    required_reserve_guards = [
        node for node in ast.walk(observer)
        if isinstance(node, ast.If)
        and ast.dump(node.test, include_attributes=False)
            == ast.dump(ast.parse(
                "not math.isfinite(next_allowed_at) or (next_allowed_at > time.monotonic() and next_allowed_at + retry_reserve > deadline + 0.000001)",
                mode="eval",
            ).body, include_attributes=False)
        and any(isinstance(statement, ast.Break) for statement in node.body)
    ]
    if (
        len(terminal_break_guards) != 1
        or len(retry_reserve_assignments) != 1
        or len(required_reserve_guards) != 1
        or retry_reserve_assignments[0].lineno >= required_reserve_guards[0].lineno
    ):
        return ("menu-confirmation-terminal-error-must-break-poller",)
    # #1602 checks stay after the specialised AST validations above so
    # existing mutations keep their exact rejection codes.
    for required_text in (
        "menu_observation_proof_samples_needed(",
        "expected_state, last_state, min(streak, 2)",
        "recovery_dispatch_open_sample",
    ):
        if required_text not in source:
            return ("menu-open-proof-contract-missing:" + required_text,)
    if source.count(
        "except UiObservationUnavailableError as observation_error:"
    ) < 5:
        return ("caller-poll-unavailable-retry-contract-missing",)
    if source.count("recovery_dispatch_open_sample") < 2:
        return ("menu-open-recovery-dispatch-contract-missing",)
    return ()


def menu_shared_fresh_nonce_retry_contract_violations(source: str) -> tuple[str, ...]:
    """Require one original-deadline retry state across menu waiter, ui_tree and app-view."""
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        return ("menu-shared-fresh-nonce-retry-syntax:" + str(error),)
    defs = definitions(source)
    required = (
        "wait_for_menu_observation_until_decisive",
        "ui_tree",
        "application_ui_tree_snapshot",
        "_new_menu_fresh_nonce_retry_state",
        "_menu_fresh_nonce_retry_count",
        "_menu_consume_fresh_nonce_retry",
        "_menu_hwui_stall_context_valid",
        "_menu_deferred_hwui_retry_context_allowed",
        "_menu_dispatch_transport_context_valid",
        "_menu_deferred_dispatch_transport_retry_context_allowed",
    )
    missing = [name for name in required if name not in defs]
    if missing:
        return ("menu-shared-fresh-nonce-retry-functions-missing:" + repr(missing),)
    waiter = defs["wait_for_menu_observation_until_decisive"]
    ui_tree = defs["ui_tree"]
    snapshot = defs["application_ui_tree_snapshot"]

    state_initializers = [
        node for node in ast.walk(waiter)
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and named(node.targets[0], "menu_retry_state")
        and isinstance(node.value, ast.Call)
        and named(node.value.func, "_new_menu_fresh_nonce_retry_state")
        and len(node.value.args) == 1
        and named(node.value.args[0], "deadline")
    ]
    state_parameters = {
        "waiter": {arg.arg for arg in waiter.args.args + waiter.args.kwonlyargs},
        "ui_tree": {arg.arg for arg in ui_tree.args.args + ui_tree.args.kwonlyargs},
        "snapshot": {arg.arg for arg in snapshot.args.args + snapshot.args.kwonlyargs},
    }
    waiter_ui_calls = [
        node for node in ast.walk(waiter)
        if isinstance(node, ast.Call) and named(node.func, "ui_tree")
    ]
    if len(waiter_ui_calls) != 2:
        return ("menu-shared-fresh-nonce-retry-waiter-must-have-two-routes",)
    shared_route_calls = [
        call for call in waiter_ui_calls
        if any(keyword.arg == "menu_retry_state" and named(keyword.value, "menu_retry_state")
               for keyword in call.keywords)
        and any(keyword.arg == "seen_request_ids" and named(keyword.value, "seen_request_ids")
                for keyword in call.keywords)
    ]
    if (
        len(state_initializers) != 1
        or "menu_retry_state" not in state_parameters["waiter"]
        or "seen_request_ids" not in state_parameters["waiter"]
        or "menu_retry_state" not in state_parameters["ui_tree"]
        or "menu_retry_state" not in state_parameters["snapshot"]
        or len(shared_route_calls) != 2
    ):
        return ("menu-shared-fresh-nonce-retry-state-not-forwarded-through-both-routes",)

    ui_snapshot_calls = [
        node for node in ast.walk(ui_tree)
        if isinstance(node, ast.Call) and named(node.func, "application_ui_tree_snapshot")
    ]
    # ui_tree also contains independent YouTube/Google-Suggest snapshot callsites.
    # Only the menu app-view route owns this retry state; prove exactly one call
    # forwards it, together with its nonce ledger, original deadline and deferred
    # HWUI handoff flag, instead of requiring unrelated routes to receive it.
    snapshot_state_calls = [
        call for call in ui_snapshot_calls
        if any(
            keyword.arg == "menu_retry_state" and named(keyword.value, "menu_retry_state")
            for keyword in call.keywords
        )
    ]
    if len(snapshot_state_calls) != 1:
        return ("menu-shared-fresh-nonce-retry-ui-tree-snapshot-forwarding-missing",)
    menu_snapshot_forwarding = {
        keyword.arg: keyword.value for keyword in snapshot_state_calls[0].keywords
    }
    required_menu_snapshot_forwarding = {
        "menu_retry_state": "menu_retry_state",
        "seen_request_ids": "seen_request_ids",
        "absolute_deadline": "observation_deadline",
        "defer_start_stall_retry": "defer_start_stall_retry",
    }
    if any(
        not named(menu_snapshot_forwarding.get(argument), expected_name)
        for argument, expected_name in required_menu_snapshot_forwarding.items()
    ):
        return ("menu-shared-fresh-nonce-retry-ui-tree-snapshot-forwarding-missing",)

    def retry_claims(member):
        return [
            node for node in ast.walk(member)
            if isinstance(node, ast.Call) and named(node.func, "_menu_consume_fresh_nonce_retry")
        ]

    waiter_claims = retry_claims(waiter)
    waiter_claim_kinds = [
        node.args[1].value for node in waiter_claims
        if len(node.args) == 6 and isinstance(node.args[1], ast.Constant)
    ]
    waiter_claims_shared = all(
        len(node.args) == 6
        and named(node.args[0], "menu_retry_state")
        and named(node.args[3], "seen_request_ids")
        and named(node.args[5], "deadline")
        for node in waiter_claims
    )
    if len(waiter_claims) != 3 or sorted(waiter_claim_kinds) != [
        "dispatch-command", "dispatch-transport", "hwui-start-stall"
    ] or not waiter_claims_shared:
        return ("menu-command-and-deferred-hwui-do-not-claim-one-shared-state",)

    snapshot_claims = retry_claims(snapshot)
    if not (
        len(snapshot_claims) == 1
        and len(snapshot_claims[0].args) == 6
        and named(snapshot_claims[0].args[0], "menu_retry_state")
        and isinstance(snapshot_claims[0].args[1], ast.Constant)
        and snapshot_claims[0].args[1].value == "hwui-start-stall"
        and named(snapshot_claims[0].args[2], "request_id")
        and named(snapshot_claims[0].args[3], "seen_request_ids")
        and named(snapshot_claims[0].args[5], "deadline")
    ):
        return ("menu-app-view-internal-hwui-retry-does-not-claim-the-shared-state",)

    deferred_gates = [
        node for node in ast.walk(waiter)
        if isinstance(node, ast.Call) and named(node.func, "_menu_deferred_hwui_retry_context_allowed")
    ]
    transport_gates = [
        node for node in ast.walk(waiter)
        if isinstance(node, ast.Call) and named(node.func, "_menu_deferred_dispatch_transport_retry_context_allowed")
    ]
    if not (
        len(deferred_gates) == 1
        and len(deferred_gates[0].args) == 6
        and named(deferred_gates[0].args[4], "menu_retry_state")
        and named(deferred_gates[0].args[5], "deadline")
        and len(transport_gates) == 1
        and len(transport_gates[0].args) == 6
        and named(transport_gates[0].args[4], "menu_retry_state")
        and named(transport_gates[0].args[5], "deadline")
    ):
        return ("menu-deferred-hwui-gate-does-not-use-the-shared-state",)

    error_handlers = [
        handler for node in ast.walk(waiter) if isinstance(node, ast.Try)
        for handler in node.handlers
        if isinstance(handler.type, ast.Name)
        and handler.type.id == "UiObservationUnavailableError"
    ]
    error_reset_calls = [
        node for handler in error_handlers for node in ast.walk(handler)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "observe"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "tracker"
        and len(node.args) == 1
        and isinstance(node.args[0], ast.Constant)
        and node.args[0].value == "unknown"
    ]
    error_reset_assignments = {
        target.id: node.value.value
        for handler in error_handlers for node in ast.walk(handler)
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and isinstance(node.targets[0], ast.Name)
        and isinstance(node.value, ast.Constant)
        for target in node.targets
    }
    if (
        len(error_handlers) != 1
        or len(error_reset_calls) != 2
        or error_reset_assignments.get("last_state") != "unknown"
        or error_reset_assignments.get("stable_state") != "unknown"
    ):
        return ("menu-error-must-reset-consecutive-closed-samples",)

    terminate_functions = [
        node for node in ast.walk(waiter)
        if isinstance(node, ast.FunctionDef) and node.name == "terminate_sample"
    ]
    terminate_reset_calls = [
        node for function in terminate_functions for node in ast.walk(function)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "observe"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "tracker"
        and len(node.args) == 1
        and isinstance(node.args[0], ast.Constant)
        and node.args[0].value == "unknown"
    ]
    if len(terminate_functions) != 1 or len(terminate_reset_calls) != 1:
        return ("menu-error-must-reset-consecutive-closed-samples",)

    waiter_source = ast.get_source_segment(source, waiter) or ""
    if "menu_hwui_retry_count" in waiter_source or "dispatch_command_recovery_count" in waiter_source:
        return ("menu-shared-fresh-nonce-retry-retains-independent-counters",)
    # #1553: only a proven non-observation recovery may preserve the closed
    # streak; the preservation branch, bounded second-stall cooldown and
    # slack-only quiescence must all stay bound to their proofs.
    required_waiter_tokens = (
        "proven_nonobservation_recovery = False",
        "proven_nonobservation_recovery = True",
        "proven_nonobservation_recovery = deferred_hwui_granted",
        "if proven_nonobservation_recovery:",
        '"app_view_snapshot_start_stall_cooldown"',
        "_menu_hwui_stall_context_valid(",
        "hwui_quiescence_seconds = min(",
        "retry_remaining - APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS - 0.45",
        # #1555: cold-stall quiescence also preserves the 5.50s cold floor.
        "hwui_quiescence_seconds = min(\n                            hwui_quiescence_seconds,\n                            max(\n                                0.0,\n                                retry_remaining\n                                - APP_VIEW_DIRECT_FALLBACK_REQUIRED_SECONDS - 0.45,",
        "time.sleep(hwui_quiescence_seconds)",
        # #1556: receipt/owner transport non-observation preserves the
        # streak only through the shared claim or bounded cooldown.
        '"snapshot_dispatch_receipt_unavailable"',
        '"snapshot_owner_probe_unavailable"',
        '"snapshot_identity_not_consistent"',
        "deferred_transport_granted",
        "deferred_transport_cooldown",
        "_menu_dispatch_transport_context_valid(",
        "transport_quiescence_seconds = (",
        "time.sleep(transport_quiescence_seconds)",
        "transport_cooldown_margin = (",
        "final_sample_floor=final_sample_proven,",
        "menu_closed_samples_needed=_proof_samples_still_needed(),",
        '"snapshot_marker_window_unavailable"',
        '"snapshot_hierarchy_read_unavailable"',
        '"snapshot_progress_budget_unavailable"',
        '"warm_owner_identity_revalidation_failed"',
        "owner_transition_recovery = True",
    )
    if any(token not in waiter_source for token in required_waiter_tokens):
        return ("menu-proven-nonobservation-streak-preservation-missing",)
    snapshot_source = ast.get_source_segment(source, snapshot) or ""
    if (
        '"app_view_snapshot_start_stall_cooldown"' not in snapshot_source
        or "next_allowed_at=time.monotonic() + 0.45" not in snapshot_source
        or "APP_VIEW_FINAL_SAMPLE_MIN_SECONDS" not in snapshot_source
        or ") + 0.45" not in snapshot_source
    ):
        return ("menu-second-hwui-stall-cooldown-not-bounded-by-reserve",)
    # #1554: warm owner/marker revalidation lives inside the 4.40s reserve
    # (cushion above the 4.20s dispatch floor); charging the reserve plus
    # the cold 2.75s marker window again terminally failed attempt3.
    required_snapshot_tokens = (
        "result_read_reserve_seconds=dispatch_floor",
        "deadline - time.monotonic() - dispatch_floor",
        "readiness_deadline = deadline - dispatch_floor",
        "if marker_remaining <= 0.0:",
        # #1563: final-sample floor only with proven closed sample +
        # verified owner; progress wait capped at deadline-result.
        "APP_VIEW_FINAL_SAMPLE_MIN_SECONDS",
        "progress_timeout = app_view_final_sample_progress_cap_seconds(",
    )
    if any(token not in snapshot_source for token in required_snapshot_tokens):
        return ("menu-warm-revalidation-double-charges-reserve",)
    if any(
        token not in waiter_source
        for token in (
            "final_sample_dispatch=final_sample_dispatch",
            "len(samples) == 1",
            'last_state == "closed"',
        )
    ):
        return ("menu-warm-revalidation-double-charges-reserve",)
    # #1555: a cold first dispatch has no prior sample, so its exact HWUI
    # stall must defer to the waiter under the 5.50s cold-route floor
    # instead of falling through to a plain terminal error; a genuinely
    # terminal progress failure keeps its typed code.
    # #1556: warm receipt unavailable, missing receipt with no identity
    # evidence, cold receipt-read timeout and owner-probe unavailable all
    # defer through one helper; present rejected receipts stay terminal.
    required_transport_snapshot_tokens = (
        "def _dispatch_transport_error(",
        '"warm-receipt-unavailable", request_id,',
        '"warm-receipt-missing" if warm_snapshot else "cold-receipt-missing"',
        '"owner-probe-unavailable"',
        # #1557: paused/not-foreground identity defers through the same
        # helper; its poll is capped at slack above floor+cooldown.
        '"identity-not-consistent", ""',
        "def _readiness_with_identity_deferral(",
        "identity_deadline = min(",
        "menu_identity_poll_slice_seconds(",
        "deadline - time.monotonic(),",
        "dispatch_floor,",
        "identity_margin,",
        "nonobservation_deadline,",
        "set(problems).issubset(soft_identity_problems)",
        "set(problems).intersection(hard_identity_problems)",
        # #1560: claim-spent identity poll/cooldown charge only the
        # untouched floor, never floor+0.45 double-charged.
        "transport_kind == \"identity-not-consistent\"",
        # #1561: capped progress wait preserves the reserve and a
        # transient progress-not-published defers like transport.
        '"progress-not-published",',
        '"progress_fallback_preserved"',
        "progress_fallback_floor = APP_VIEW_FINAL_SAMPLE_MIN_SECONDS",
        "progress_timeout = progress_fallback_cap",
        "receipt_missing_transport = (",
        "result_code in (None, 100)",
        "outcome=receipt-read-timeout",
        # #1598: every attempt phase (warm/cold dispatch, receipt
        # reconcile/read, collapsed progress cap, cleanup) is capped
        # at the non-observation attempt boundary, never the
        # original deadline, after a title-only unknown sample.
        "warm_dispatch_timeout = menu_closed_attempt_phase_timeout(",
        "dispatch_remaining = nonobservation_deadline - time.monotonic()",
        "package, receipt_path, nonobservation_deadline",
        "\n        dispatch_timeout = menu_closed_attempt_phase_timeout(",
        "receipt_read_timeout = menu_closed_attempt_phase_timeout(",
        "timeout=receipt_read_timeout,",
        "max(0.0, nonobservation_deadline - progress_started),",
        "cleanup_timeout = menu_closed_attempt_phase_timeout(",
        "timeout=cleanup_timeout,",
    )
    if any(token not in snapshot_source for token in required_transport_snapshot_tokens):
        return ("menu-dispatch-transport-not-deferred-to-waiter",)
    # #1598: both the withheld-dispatch and missing-receipt warm paths
    # grant the same typed transport recovery; losing either is terminal.
    if snapshot_source.count('"warm-receipt-unavailable", request_id,') != 2:
        return ("menu-dispatch-transport-not-deferred-to-waiter",)
    required_cold_snapshot_tokens = (
        "and not warm_candidate",
        ">= APP_VIEW_DIRECT_FALLBACK_REQUIRED_SECONDS",
        '"previous_identity": None,',
        'code="app_view_snapshot_progress_not_published"',
    )
    if any(token not in snapshot_source for token in required_cold_snapshot_tokens):
        return ("menu-cold-hwui-stall-not-deferred-to-waiter",)
    helper_source = ast.get_source_segment(source, defs["_menu_consume_fresh_nonce_retry"]) or ""
    required_retry_guards = (
        "count != 0",
        "failed_request_id not in seen_request_ids",
        "APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS",
        "deadline - time.monotonic()",
        'retry_state["fresh_nonce_retry_count"] = 1',
    )
    if any(token not in helper_source for token in required_retry_guards):
        return ("menu-shared-fresh-nonce-retry-cap-ledger-deadline-or-reserve-guard-missing",)
    return ()


def run_menu_shared_fresh_nonce_retry_mutations(source: str) -> None:
    """Prove the preflight rejects split state at command, waiter-HWUI and app-view."""
    checks = (
        (
            "command-claim-state-split",
            '_menu_consume_fresh_nonce_retry(\n                        menu_retry_state, "dispatch-command"',
            '_menu_consume_fresh_nonce_retry(\n                        different_retry_state, "dispatch-command"',
            "menu-command-and-deferred-hwui-do-not-claim-one-shared-state",
        ),
        (
            "waiter-HWUI-claim-state-split",
            '_menu_consume_fresh_nonce_retry(\n                    menu_retry_state, "hwui-start-stall", error.request_id',
            '_menu_consume_fresh_nonce_retry(\n                    different_retry_state, "hwui-start-stall", error.request_id',
            "menu-command-and-deferred-hwui-do-not-claim-one-shared-state",
        ),
        (
            "internal-app-view-claim-state-split",
            '_menu_consume_fresh_nonce_retry(\n                    menu_retry_state, "hwui-start-stall", request_id',
            '_menu_consume_fresh_nonce_retry(\n                    different_retry_state, "hwui-start-stall", request_id',
            "menu-app-view-internal-hwui-retry-does-not-claim-the-shared-state",
        ),
        (
            "ui-tree-state-forwarding-removed",
            "menu_retry_state=menu_retry_state,\n            final_sample_dispatch=final_sample_dispatch,\n            menu_closed_samples_needed=menu_closed_samples_needed,\n        )",
            "menu_retry_state=None,\n            final_sample_dispatch=final_sample_dispatch,\n            menu_closed_samples_needed=menu_closed_samples_needed,\n        )",
            "menu-shared-fresh-nonce-retry-ui-tree-snapshot-forwarding-missing",
        ),
        (
            "snapshot-error-does-not-reset-closed-streak",
            '                tracker.observe("unknown")\n                last_state = "unknown"',
            '                pass\n                last_state = "unknown"',
            "menu-error-must-reset-consecutive-closed-samples",
        ),
        (
            "sample-error-termination-does-not-reset-closed-streak",
            '        last_error = repr(error)\n        tracker.observe("unknown")',
            '        last_error = repr(error)\n        pass',
            "menu-error-must-reset-consecutive-closed-samples",
        ),
        (
            "streak-preservation-unconditional",
            "            if proven_nonobservation_recovery:",
            "            if True:",
            "menu-proven-nonobservation-streak-preservation-missing",
        ),
        (
            "hwui-quiescence-removed",
            "                        time.sleep(hwui_quiescence_seconds)",
            "                        pass",
            "menu-proven-nonobservation-streak-preservation-missing",
        ),
        (
            "hwui-quiescence-revalidation-margin-removed",
            "retry_remaining - APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS - 0.45",
            "retry_remaining - APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS",
            "menu-proven-nonobservation-streak-preservation-missing",
        ),
        (
            "warm-revalidation-double-charge-restored",
            "readiness_deadline = deadline - dispatch_floor",
            "readiness_deadline = deadline - APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS",
            "menu-warm-revalidation-double-charges-reserve",
        ),
        (
            "warm-marker-gate-cold-window-restored",
            "        if marker_remaining <= 0.0:",
            "        if not app_view_marker_budget_ready(marker_remaining):",
            "menu-warm-revalidation-double-charges-reserve",
        ),
        (
            "cold-hwui-grant-removed",
            "                and not warm_candidate\n",
            "                and warm_candidate\n",
            "menu-cold-hwui-stall-not-deferred-to-waiter",
        ),
        (
            "cold-hwui-floor-lowered-to-warm-reserve",
            "                    >= APP_VIEW_DIRECT_FALLBACK_REQUIRED_SECONDS\n",
            "                    >= APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS\n",
            "menu-cold-hwui-stall-not-deferred-to-waiter",
        ),
        (
            "cold-quiescence-floor-removed",
            "hwui_quiescence_seconds = min(\n                            hwui_quiescence_seconds,\n                            max(\n                                0.0,\n                                retry_remaining\n                                - APP_VIEW_DIRECT_FALLBACK_REQUIRED_SECONDS - 0.45,\n",
            "hwui_quiescence_seconds = min(\n                            hwui_quiescence_seconds,\n                            max(\n                                0.0,\n                                retry_remaining\n                                - APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS - 0.45,\n",
            "menu-proven-nonobservation-streak-preservation-missing",
        ),
        (
            "second-stall-cooldown-unbounded",
            'code="app_view_snapshot_start_stall_cooldown",\n                    request_id=request_id,\n                    terminal=False,\n                    next_allowed_at=time.monotonic() + 0.45,',
            'code="app_view_snapshot_start_stall_cooldown",\n                    request_id=request_id,\n                    terminal=False,\n                    next_allowed_at=time.monotonic(),',
            "menu-second-hwui-stall-cooldown-not-bounded-by-reserve",
        ),
        (
            "transport-claim-state-split",
            '_menu_consume_fresh_nonce_retry(\n                        menu_retry_state, "dispatch-transport"',
            '_menu_consume_fresh_nonce_retry(\n                        different_retry_state, "dispatch-transport"',
            "menu-command-and-deferred-hwui-do-not-claim-one-shared-state",
        ),
        (
            "transport-quiescence-removed",
            "                        time.sleep(transport_quiescence_seconds)",
            "                        pass",
            "menu-proven-nonobservation-streak-preservation-missing",
        ),
        (
            "warm-receipt-transport-grant-removed",
            'dispatch_message,\n                    "warm-receipt-unavailable", request_id,',
            'dispatch_message,\n                    "warm-receipt-terminal", request_id,',
            "menu-dispatch-transport-not-deferred-to-waiter",
        ),
        (
            "identity-deferral-removed",
            '"identity-not-consistent", ""',
            '"identity-terminal", ""',
            "menu-dispatch-transport-not-deferred-to-waiter",
        ),
        (
            "identity-poll-cap-removed",
            "identity_deadline = min(\n                time.monotonic() + menu_identity_poll_slice_seconds(\n                    deadline - time.monotonic(),\n                    floor,\n                    dispatch_floor,\n                    identity_margin,\n                ),\n                nonobservation_deadline,\n            )",
            "identity_deadline = deadline",
            "menu-dispatch-transport-not-deferred-to-waiter",
        ),
        (
            "identity-soft-guard-removed",
            "set(problems).issubset(soft_identity_problems)",
            "True",
            "menu-dispatch-transport-not-deferred-to-waiter",
        ),
        (
            "identity-claim-spent-margin-restored",
            "                    identity_margin,\n                ),\n                nonobservation_deadline,",
            "                    0.45,\n                ),\n                nonobservation_deadline,",
            "menu-dispatch-transport-not-deferred-to-waiter",
        ),
        (
            "identity-hard-guard-removed",
            "set(problems).intersection(hard_identity_problems)",
            "set()",
            "menu-dispatch-transport-not-deferred-to-waiter",
        ),
        (
            "progress-fallback-cap-removed",
            "            progress_timeout = progress_fallback_cap",
            "            pass",
            "menu-dispatch-transport-not-deferred-to-waiter",
        ),
        (
            "progress-deferral-kind-removed",
            '"transport_kind": "progress-not-published",',
            '"transport_kind": "progress-terminal",',
            "menu-dispatch-transport-not-deferred-to-waiter",
        ),
        (
            "final-sample-forwarding-removed",
            "menu_retry_state=menu_retry_state,\n                    final_sample_dispatch=final_sample_dispatch,",
            "menu_retry_state=menu_retry_state,\n                    final_sample_dispatch=False,",
            "menu-warm-revalidation-double-charges-reserve",
        ),
        (
            "final-sample-progress-cap-removed",
            "progress_timeout = app_view_final_sample_progress_cap_seconds(",
            "final_progress_cap_removed = (",
            "menu-warm-revalidation-double-charges-reserve",
        ),
        (
            "progress-final-floor-cap-removed",
            "            progress_fallback_floor = APP_VIEW_FINAL_SAMPLE_MIN_SECONDS",
            "            progress_fallback_floor = APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS",
            "menu-dispatch-transport-not-deferred-to-waiter",
        ),
        (
            "final-cooldown-floor-removed",
            "final_sample_floor=final_sample_proven,",
            "final_sample_floor=False,",
            "menu-proven-nonobservation-streak-preservation-missing",
        ),
        (
            "samples-needed-forwarding-removed",
            "                    menu_closed_samples_needed=_proof_samples_still_needed(),",
            "                    menu_closed_samples_needed=0,",
            "menu-proven-nonobservation-streak-preservation-missing",
        ),
        (
            "receipt-missing-result-guard-removed",
            "result_code in (None, 100)",
            "result_code in (None, 0, 100)",
            "menu-dispatch-transport-not-deferred-to-waiter",
        ),
        (
            "warm-dispatch-attempt-boundary-removed",
            "warm_dispatch_timeout = menu_closed_attempt_phase_timeout(",
            "warm_dispatch_timeout = min(",
            "menu-dispatch-transport-not-deferred-to-waiter",
        ),
        (
            "warm-receipt-reconcile-boundary-removed",
            "package, receipt_path, nonobservation_deadline",
            "package, receipt_path, deadline",
            "menu-dispatch-transport-not-deferred-to-waiter",
        ),
        (
            "cold-dispatch-attempt-boundary-removed",
            "\n        dispatch_timeout = menu_closed_attempt_phase_timeout(",
            "\n        dispatch_timeout = _deadline_step_timeout(",
            "menu-dispatch-transport-not-deferred-to-waiter",
        ),
        (
            "cold-receipt-attempt-boundary-removed",
            "receipt_read_timeout = menu_closed_attempt_phase_timeout(",
            "receipt_read_timeout = min(",
            "menu-dispatch-transport-not-deferred-to-waiter",
        ),
        (
            "collapsed-progress-boundary-cap-removed",
            "max(0.0, nonobservation_deadline - progress_started),",
            "progress_timeout,",
            "menu-dispatch-transport-not-deferred-to-waiter",
        ),
        (
            "cleanup-attempt-boundary-removed",
            "cleanup_timeout = menu_closed_attempt_phase_timeout(",
            "cleanup_timeout = min(",
            "menu-dispatch-transport-not-deferred-to-waiter",
        ),
    )
    for label, before, after, expected_reason in checks:
        if source.count(before) != 1:
            raise AssertionError(label + " mutation anchor must match exactly once")
        mutated = source.replace(before, after, 1)
        violations = menu_shared_fresh_nonce_retry_contract_violations(mutated)
        if violations != (expected_reason,):
            raise AssertionError(
                label + " escaped or failed the shared retry-state contract for the wrong reason: "
                + repr(violations)
            )
    print(
        "[preflight][menu-shared-fresh-nonce-retry-mutations] PASS command/HWUI/internal-app-view/forwarding/error-reset/terminal-reset/streak-preservation/quiescence/cooldown/warm-revalidation/cold-grant/transport/identity/progress/final-sample/attempt-phase-boundary=37/37",
        flush=True,
    )


def direct_call_binding_violations(
    tree: ast.Module,
    external_tree: ast.Module | None = None,
) -> tuple[str, ...]:
    """Find duplicate positional/keyword binding across local and imported menu helper calls."""
    functions = {
        node.name: node for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    if external_tree is not None:
        for node in external_tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                functions.setdefault(node.name, node)
    violations = []
    for caller in functions.values():
        for call in ast.walk(caller):
            if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name):
                continue
            callee_name = call.func.id
            callee = functions.get(callee_name)
            if callee is None:
                continue
            positional_parameters = list(callee.args.posonlyargs) + list(callee.args.args)
            has_starred = any(isinstance(argument, ast.Starred) for argument in call.args)
            positionally_bound = set()
            for index, argument in enumerate(call.args):
                if isinstance(argument, ast.Starred):
                    break
                if index < len(positional_parameters):
                    positionally_bound.add(positional_parameters[index].arg)
            if callee.args.vararg is None and not has_starred and len(call.args) > len(positional_parameters):
                violations.append(
                    "menu-call-too-many-positional-arguments:"
                    + callee_name + ";caller=" + caller.name + ";line=" + str(call.lineno)
                )
            allowed_keywords = {
                argument.arg for argument in callee.args.args[len(callee.args.posonlyargs):]
            } | {argument.arg for argument in callee.args.kwonlyargs}
            seen_keywords = set()
            for keyword in call.keywords:
                if keyword.arg is None:
                    continue
                if keyword.arg in positionally_bound:
                    violations.append(
                        "menu-call-duplicate-parameter-binding:"
                        + callee_name + ":" + keyword.arg
                        + ";caller=" + caller.name + ";line=" + str(call.lineno)
                    )
                elif keyword.arg in seen_keywords:
                    violations.append(
                        "menu-call-duplicate-keyword-binding:"
                        + callee_name + ":" + keyword.arg
                        + ";caller=" + caller.name + ";line=" + str(call.lineno)
                    )
                elif keyword.arg not in allowed_keywords and callee.args.kwarg is None:
                    violations.append(
                        "menu-call-unexpected-keyword:"
                        + callee_name + ":" + keyword.arg
                        + ";caller=" + caller.name + ";line=" + str(call.lineno)
                    )
                seen_keywords.add(keyword.arg)
    return tuple(violations)


def mutate_embedded(source: str, function_name: str, kind: str) -> str:
    tree = ast.parse(source)
    function = _function(tree, function_name)

    if kind == "title-only":
        calls = [node for node in ast.walk(function) if isinstance(node, ast.Call) and named(node.func, "classify_menu_state_observation")]
        keywords = [keyword for call in calls for keyword in call.keywords if keyword.arg == "title_only"]
        if len(calls) != 1 or len(keywords) != 1:
            raise AssertionError("title-only AST mutation expected one live classifier keyword")
        keywords[0].value = ast.Constant(False)

    elif kind == "post-snapshot-sleep":
        attempts = [
            node for node in ast.walk(function)
            if isinstance(node, ast.Try)
            and any(isinstance(call, ast.Call) and named(call.func, "ui_tree")
                    for statement in node.body for call in ast.walk(statement))
        ]
        if len(attempts) != 1:
            raise AssertionError("post-snapshot-sleep mutation expected one live snapshot try")
        continues = [node for node in attempts[0].body if isinstance(node, ast.Continue)]
        if len(continues) != 1:
            raise AssertionError("post-snapshot-sleep mutation expected one immediate success continue")
        index = attempts[0].body.index(continues[0])
        attempts[0].body.insert(
            index,
            ast.Expr(value=ast.Call(
                func=ast.Attribute(value=ast.Name(id="time", ctx=ast.Load()), attr="sleep", ctx=ast.Load()),
                args=[ast.Constant(value=0.2)],
                keywords=[],
            )),
        )

    elif kind == "owner-source":
        assignments = [
            node for node in ast.walk(function)
            if isinstance(node, ast.Assign)
            and any(named(target, "app_owned_verified") for target in node.targets)
        ]
        if len(assignments) != 1:
            raise AssertionError("owner-source AST mutation expected one live waiter owner assignment")
        assignments[0].value = ast.Constant(False)

    elif kind == "poller":
        calls = [node for node in ast.walk(function) if isinstance(node, ast.Call) and named(node.func, "wait_for_menu_observation_until_decisive")]
        if len(calls) != 2:
            raise AssertionError("poller AST mutation expected two live calls; found " + str(len(calls)))
        for call in calls:
            call.func = ast.Name(id="menu_transition_observation_plan", ctx=ast.Load())

    elif kind == "scroll-initial-deadline-forwarding":
        calls = [
            node for node in ast.walk(function)
            if isinstance(node, ast.Call) and named(node.func, "wait_for_menu_observation_until_decisive")
        ]
        if len(calls) != 2:
            raise AssertionError("scroll initial-deadline mutation expected two waiter-owned snapshots")
        # ast.walk is breadth-first: the shallower final poll is visited
        # before the in-loop initial snapshot, so index-based selection
        # swaps the phases. Select the initial phase by its exact target.
        scroll_ui_deadline_calls = [
            call for call in calls
            if any(keyword.arg == "target" and named(keyword.value, "needle")
                   for keyword in call.keywords)
        ]
        if len(scroll_ui_deadline_calls) != 1:
            raise AssertionError("scroll initial-deadline mutation expected one initial target=needle snapshot")
        deadlines = [
            keyword for keyword in scroll_ui_deadline_calls[0].keywords
            if keyword.arg == "observation_deadline" and named(keyword.value, "menu_deadline")
        ]
        if len(deadlines) != 1:
            raise AssertionError("scroll initial-deadline mutation expected one first waiter menu_deadline")
        scroll_ui_deadline_calls[0].keywords.remove(deadlines[0])

    elif kind == "scroll-poll-deadline-forwarding":
        calls = [
            node for node in ast.walk(function)
            if isinstance(node, ast.Call) and named(node.func, "wait_for_menu_observation_until_decisive")
        ]
        if len(calls) != 2:
            raise AssertionError("scroll poll-deadline mutation expected two live transition polls")
        # Select the final poll phase by its exact target; never by
        # ast.walk index (breadth-first order swaps initial/final).
        scroll_poll_deadline_calls = [
            call for call in calls
            if any(
                keyword.arg == "target"
                and ast.dump(keyword.value, include_attributes=False)
                    == ast.dump(ast.parse('needle + ":final"', mode="eval").body, include_attributes=False)
                for keyword in call.keywords
            )
        ]
        if len(scroll_poll_deadline_calls) != 1:
            raise AssertionError("scroll poll-deadline mutation expected one final target=needle+\":final\" poll")
        deadlines = [
            keyword for keyword in scroll_poll_deadline_calls[0].keywords
            if keyword.arg == "observation_deadline" and named(keyword.value, "menu_deadline")
        ]
        if len(deadlines) != 1:
            raise AssertionError("scroll poll-deadline mutation expected one final-poll menu_deadline")
        scroll_poll_deadline_calls[0].keywords.remove(deadlines[0])

    elif kind == "duplicate-target":
        calls = [
            node for node in ast.walk(function)
            if isinstance(node, ast.Call) and named(node.func, "wait_for_menu_observation_until_decisive")
            and any(keyword.arg == "target" and named(keyword.value, "needle") for keyword in node.keywords)
        ]
        if len(calls) != 1:
            raise AssertionError("duplicate-target AST mutation expected one live menu scroll poll call")
        call = calls[0]
        call.args = [
            ast.Name(id="root", ctx=ast.Load()),
            ast.Name(id="needle", ctx=ast.Load()),
            ast.Name(id="menu_deadline", ctx=ast.Load()),
        ]
        call.keywords = [
            keyword for keyword in call.keywords
            if keyword.arg not in ("initial_root", "absolute_deadline")
        ]

    elif kind == "progress-signature-target":
        progress_function = _function(tree, "_scroll_progress_update")
        parameters = list(progress_function.args.args)
        if [item.arg for item in parameters] != [
            "previous_signature", "current_signature", "stagnant_count", "threshold"
        ]:
            raise AssertionError("progress-signature-target mutation expected the live progress signature")
        progress_function.args.args.insert(3, ast.arg(arg="target"))

    elif kind == "ensure-deadline-forwarding":
        calls = [
            node for node in ast.walk(function)
            if isinstance(node, ast.Call) and named(node.func, "wait_for_menu_observation_until_decisive")
            and any(keyword.arg == "target" and isinstance(keyword.value, ast.Constant)
                    and keyword.value.value == "ensure-menu-open-initial" for keyword in node.keywords)
        ]
        if len(calls) != 1:
            raise AssertionError("ensure-deadline AST mutation expected one initial menu poll")
        deadlines = [keyword for keyword in calls[0].keywords if keyword.arg == "observation_deadline"]
        if len(deadlines) != 1 or not named(deadlines[0].value, "menu_deadline"):
            raise AssertionError("ensure-deadline AST mutation expected one forwarded menu_deadline")
        calls[0].keywords.remove(deadlines[0])

    elif kind == "destination-wait":
        calls = [
            node for node in ast.walk(function)
            if isinstance(node, ast.Call) and named(node.func, "wait_for_menu_destination")
        ]
        if len(calls) != 1:
            raise AssertionError("destination-wait mutation expected one common waiter call")
        calls[0].func.id = "wait_for_menu_destination_removed"

    elif kind == "destination-deadline-forwarding":
        calls = [
            node for node in ast.walk(function)
            if isinstance(node, ast.Call) and named(node.func, "ui_tree")
        ]
        if len(calls) != 1:
            raise AssertionError("destination deadline mutation expected one live ui_tree call")
        deadlines = [keyword for keyword in calls[0].keywords
                     if keyword.arg == "observation_deadline" and named(keyword.value, "attempt_deadline")]
        if len(deadlines) != 1:
            raise AssertionError("destination deadline mutation expected one absolute deadline keyword")
        calls[0].keywords.remove(deadlines[0])


    elif kind == "destination-owner-pair":
        calls = [
            node for node in ast.walk(function)
            if isinstance(node, ast.Call) and named(node.func, "menu_destination_activity_process_owner_valid")
        ]
        if len(calls) != 1:
            raise AssertionError("destination owner-pair mutation expected one exact Activity/process check")
        calls[0].func.id = "menu_destination_activity_process_owner_valid_removed"

    elif kind == "destination-stability":
        calls = [
            call for node in ast.walk(function) if isinstance(node, ast.If)
            for call in ast.walk(node.test)
            if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
            and call.func.attr == "observe" and named(call.func.value, "tracker")
        ]
        if len(calls) != 1:
            raise AssertionError("destination stability mutation expected one tracker.observe gate")
        calls[0].func.attr = "observe_removed"

    elif kind == "stagnation":
        calls = [node for node in ast.walk(function)
                 if isinstance(node, ast.Call) and named(node.func, "menu_unknown_stagnation_outcome")]
        if len(calls) != 1:
            raise AssertionError("stagnation AST mutation expected one live no-progress guard")
        calls[0].func = ast.Name(id="menu_unknown_stagnation_outcome_removed", ctx=ast.Load())

    elif kind == "signature-target-order":
        wait_function = _function(tree, "wait_for_menu_observation_until_decisive")
        if (
            len(wait_function.args.args) < 3
            or [item.arg for item in wait_function.args.args[:3]]
                != ["initial_root", "target", "absolute_deadline"]
        ):
            raise AssertionError("signature-target-order mutation expected the canonical parameter prefix")
        wait_function.args.args[1].arg, wait_function.args.args[2].arg = (
            wait_function.args.args[2].arg, wait_function.args.args[1].arg
        )

    elif kind == "deadline-forwarding":
        route_test = ast.parse("observation_deadline is None", mode="eval").body
        route_guards = [
            node for node in ast.walk(function)
            if isinstance(node, ast.If)
            and ast.dump(node.test, include_attributes=False)
                == ast.dump(route_test, include_attributes=False)
        ]
        warm_calls = [
            node for statement in route_guards[0].orelse
            for node in ast.walk(statement)
            if isinstance(node, ast.Call) and named(node.func, "ui_tree")
        ] if len(route_guards) == 1 else []
        deadlines = [
            keyword for call in warm_calls for keyword in call.keywords
            if keyword.arg == "observation_deadline"
        ]
        if len(warm_calls) != 1 or len(deadlines) != 1:
            raise AssertionError("deadline-forwarding AST mutation expected one live warm-route deadline")
        warm_calls[0].keywords.remove(deadlines[0])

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

    elif kind == "warm-owner-forwarding":
        calls = [
            node for node in ast.walk(function)
            if isinstance(node, ast.Call) and named(node.func, "ui_tree")
        ]
        keywords = [
            keyword for call in calls for keyword in call.keywords
            if keyword.arg == "previous_snapshot_root" and named(keyword.value, "last_verified_root")
        ]
        if len(calls) != 2 or len(keywords) != 1:
            raise AssertionError(
                "warm-owner forwarding mutation expected two exclusive ui_tree branches "
                "and one exact prior-root argument"
            )
        owner_keyword = keywords[0]
        owner_calls = [call for call in calls if owner_keyword in call.keywords]
        if len(owner_calls) != 1:
            raise AssertionError("warm-owner forwarding mutation could not isolate the warm ui_tree branch")
        owner_calls[0].keywords.remove(owner_keyword)

    elif kind == "warm-seen-request-id-forwarding":
        route_test = ast.parse("observation_deadline is None", mode="eval").body
        route_guards = [
            node for node in ast.walk(function)
            if isinstance(node, ast.If)
            and ast.dump(node.test, include_attributes=False)
                == ast.dump(route_test, include_attributes=False)
        ]
        warm_calls = [
            node for statement in route_guards[0].orelse
            for node in ast.walk(statement)
            if isinstance(node, ast.Call) and named(node.func, "ui_tree")
        ] if len(route_guards) == 1 else []
        id_keywords = [
            keyword for call in warm_calls for keyword in call.keywords
            if keyword.arg == "seen_request_ids" and named(keyword.value, "seen_request_ids")
        ]
        if len(warm_calls) != 1 or len(id_keywords) != 1:
            raise AssertionError(
                "warm request-ID forwarding mutation expected one exact warm-only seen_request_ids binding"
            )
        warm_calls[0].keywords.remove(id_keywords[0])

    elif kind == "warm-owner-cold-route-forwarding":
        route_test = ast.parse("observation_deadline is None", mode="eval").body
        route_guards = [
            node for node in ast.walk(function)
            if isinstance(node, ast.If)
            and ast.dump(node.test, include_attributes=False)
                == ast.dump(route_test, include_attributes=False)
        ]
        cold_calls = [
            node for statement in route_guards[0].body
            for node in ast.walk(statement)
            if isinstance(node, ast.Call) and named(node.func, "ui_tree")
        ] if len(route_guards) == 1 else []
        if len(cold_calls) != 1 or any(
            keyword.arg == "previous_snapshot_root" for keyword in cold_calls[0].keywords
        ):
            raise AssertionError("cold-route mutation expected one clean cold ui_tree call")
        cold_calls[0].keywords.append(
            ast.keyword(
                arg="previous_snapshot_root",
                value=ast.Name(id="last_verified_root", ctx=ast.Load()),
            )
        )

    elif kind == "warm-owner-warm-deadline-forwarding":
        route_test = ast.parse("observation_deadline is None", mode="eval").body
        route_guards = [
            node for node in ast.walk(function)
            if isinstance(node, ast.If)
            and ast.dump(node.test, include_attributes=False)
                == ast.dump(route_test, include_attributes=False)
        ]
        warm_calls = [
            node for statement in route_guards[0].orelse
            for node in ast.walk(statement)
            if isinstance(node, ast.Call) and named(node.func, "ui_tree")
        ] if len(route_guards) == 1 else []
        deadlines = [
            keyword for call in warm_calls for keyword in call.keywords
            if keyword.arg == "observation_deadline"
        ]
        if len(warm_calls) != 1 or len(deadlines) != 1:
            raise AssertionError("warm-deadline mutation expected one bounded warm ui_tree call")
        warm_calls[0].keywords.remove(deadlines[0])

    elif kind == "warm-owner-route-branch-condition":
        route_test = ast.parse("observation_deadline is None", mode="eval").body
        route_guards = [
            node for node in ast.walk(function)
            if isinstance(node, ast.If)
            and ast.dump(node.test, include_attributes=False)
                == ast.dump(route_test, include_attributes=False)
        ]
        if len(route_guards) != 1:
            raise AssertionError("warm-route condition mutation expected one cold/warm branch")
        route_guards[0].test = ast.parse(
            "observation_deadline is not None", mode="eval"
        ).body

    elif kind == "warm-planner-owner-gate":
        calls = [
            node for node in ast.walk(function)
            if isinstance(node, ast.Call) and named(node.func, "menu_transition_observation_plan")
        ]
        keywords = [
            keyword for call in calls for keyword in call.keywords
            if keyword.arg == "previous_snapshot_verified"
        ]
        if len(calls) != 1 or len(keywords) != 1:
            raise AssertionError("warm planner gate mutation expected one exact verified-owner keyword")
        calls[0].keywords.remove(keywords[0])

    elif kind == "warm-prior-owner-identity-gate":
        assignments = [
            node for node in ast.walk(function)
            if isinstance(node, ast.Assign)
            and any(named(target, "previous_snapshot_identity") for target in node.targets)
        ]
        if (
            len(assignments) != 1
            or not isinstance(assignments[0].value, ast.IfExp)
            or not isinstance(assignments[0].value.test, ast.Compare)
        ):
            raise AssertionError("prior-owner identity mutation expected one nested non-null identity gate")
        assignments[0].value.test = ast.parse(
            "previous_snapshot_root is None", mode="eval"
        ).body

    elif kind == "warm-root-route-selection":
        assignments = [
            node for node in ast.walk(function)
            if isinstance(node, ast.Assign)
            and any(named(target, "warm_snapshot_root") for target in node.targets)
        ]
        if len(assignments) != 1 or not isinstance(assignments[0].value, ast.IfExp):
            raise AssertionError("warm-root route mutation expected one nested conditional owner handoff")
        assignments[0].value.test = ast.parse(
            'observation_route == "app-view"', mode="eval"
        ).body

    elif kind == "warm-snapshot-root-forwarding":
        # ui_tree also defines nested app-owned callbacks for YouTube and Google
        # Suggest. Select the one warm-owner handoff by its argument binding,
        # not by the total number of application_ui_tree_snapshot callsites.
        owner_handoffs = [
            (node, keyword)
            for node in ast.walk(function)
            if isinstance(node, ast.Call)
            and named(node.func, "application_ui_tree_snapshot")
            for keyword in node.keywords
            if keyword.arg == "previous_snapshot_root"
            and named(keyword.value, "warm_snapshot_root")
        ]
        if len(owner_handoffs) != 1:
            raise AssertionError(
                "warm snapshot forwarding mutation expected one exact warm-owner argument binding; "
                + "found " + str(len(owner_handoffs))
            )
        _, owner_keyword = owner_handoffs[0]
        owner_keyword.value = ast.Constant(value=None)

    elif kind == "warm-identity-validation":
        calls = [
            node for node in ast.walk(function)
            if isinstance(node, ast.Call)
            and named(node.func, "_verified_app_owned_snapshot_identity")
            and len(node.args) == 1 and named(node.args[0], "previous_snapshot_root")
        ]
        if len(calls) != 1:
            raise AssertionError("warm identity validation mutation expected one prior-root identity check")
        calls[0].func.id = "_verified_app_owned_snapshot_identity_removed"

    elif kind == "warm-readiness-forwarding":
        calls = [
            node for node in ast.walk(function)
            if isinstance(node, ast.Call)
            and named(node.func, "_readiness_with_identity_deferral")
        ]
        warm_calls = [
            call for call in calls
            if any(
                isinstance(node, ast.If)
                and isinstance(node.test, ast.Compare)
                and named(node.test.left, "owner_kind")
                and any(
                    isinstance(item, ast.Subscript)
                    and named(item.value, "previous_identity")
                    for item in ast.walk(node.test)
                )
                and call in ast.walk(node)
                for node in ast.walk(function)
            )
        ]
        if len(calls) != 2 or len(warm_calls) != 1:
            raise AssertionError(
                "warm readiness forwarding mutation expected one guarded live readiness read"
            )
        warm_calls[0].func.id = "_readiness_with_identity_deferral_removed"

    elif kind == "warm-snapshot-dispatch-budget":
        warm_guards = [
            node for node in ast.walk(function)
            if isinstance(node, ast.If) and named(node.test, "warm_snapshot")
            and any(
                isinstance(child, ast.Assign)
                and any(named(target, "warm_dispatch_result") for target in child.targets)
                for statement in node.body for child in ast.walk(statement)
            )
        ]
        calls = [
            node for statement in warm_guards[0].body for node in ast.walk(statement)
            if isinstance(node, ast.Call) and named(node.func, "bounded_adb_command")
        ] if len(warm_guards) == 1 else []
        timeouts = [
            keyword for call in calls for keyword in call.keywords
            if keyword.arg == "timeout"
        ]
        if len(calls) != 1 or len(timeouts) != 1:
            raise AssertionError("warm dispatch-budget mutation expected one combined bounded ADB call")
        timeouts[0].value = ast.Name(id="dispatch_remaining", ctx=ast.Load())

    elif kind == "warm-readiness-identity-fields":
        identity_helper = _function(tree, "_app_view_snapshot_identity_matches_readiness")
        assignments = [
            node for node in ast.walk(identity_helper)
            if isinstance(node, ast.Assign)
            and any(named(target, "identity_fields") for target in node.targets)
            and isinstance(node.value, ast.Tuple)
        ]
        if len(assignments) != 1:
            raise AssertionError("warm readiness identity mutation expected one live identity-field tuple")
        pid_entries = [
            entry for entry in assignments[0].value.elts
            if isinstance(entry, ast.Tuple)
            and len(entry.elts) == 2
            and isinstance(entry.elts[0], ast.Constant)
            and entry.elts[0].value == "pid"
        ]
        if (
            len(pid_entries) != 1
            or not isinstance(pid_entries[0].elts[1], ast.Constant)
            or pid_entries[0].elts[1].value != "pid"
        ):
            raise AssertionError("warm readiness identity mutation expected the exact PID-to-PID binding")
        pid_entries[0].elts[1].value = "receiverInstanceId"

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



def run_menu_confirmation_mutation_fixtures(source: str) -> None:
    """Reject removal of budget, HWUI-cause, nonce, owner, and terminal-break guards."""
    def mutate_function(
        function_name: str,
        mutation_name: str,
        select_target,
        replacement_expression: str,
    ) -> str:
        # Parse the entire embedded source. String boundary markers can occur
        # inside other functions and are not safe Python slicing delimiters.
        tree = ast.parse(source, filename="<menu-confirmation-source>")
        functions = [
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == function_name
        ]
        if len(functions) != 1:
            raise AssertionError(
                mutation_name + " AST mutation expected exactly one top-level FunctionDef "
                + function_name + ", found " + str(len(functions))
            )
        function = functions[0]
        targets = select_target(function)
        if len(targets) != 1:
            raise AssertionError(
                mutation_name + " AST mutation expected exactly one live target, found "
                + str(len(targets))
            )
        target = targets[0]
        replacement_node = ast.parse(replacement_expression, mode="eval").body
        replacement_text = ast.unparse(replacement_node).encode("utf-8")
        encoded_source = source.encode("utf-8")
        line_offsets = []
        offset = 0
        for line in source.splitlines(keepends=True):
            line_offsets.append(offset)
            offset += len(line.encode("utf-8"))
        if (
            not hasattr(target, "lineno")
            or not hasattr(target, "end_lineno")
            or not hasattr(target, "col_offset")
            or not hasattr(target, "end_col_offset")
        ):
            raise AssertionError(mutation_name + " AST target has no source span")
        if target.lineno < 1 or target.end_lineno > len(line_offsets):
            raise AssertionError(mutation_name + " AST target line span is outside embedded source")
        # CPython AST column offsets are UTF-8 byte offsets, so apply them to
        # encoded_source rather than Python character indices.
        target_start = line_offsets[target.lineno - 1] + target.col_offset
        target_end = line_offsets[target.end_lineno - 1] + target.end_col_offset
        if target_start < 0 or target_end <= target_start or target_end > len(encoded_source):
            raise AssertionError(mutation_name + " AST source span is invalid")
        changed_bytes = (
            encoded_source[:target_start] + replacement_text + encoded_source[target_end:]
        )
        changed = changed_bytes.decode("utf-8")
        ast.parse(changed, filename="<menu-confirmation-mutated-source>")
        compile(changed, "<menu-confirmation-mutated-source>", "exec")
        if changed == source:
            raise AssertionError(mutation_name + " mutation did not alter the live embedded source")
        return changed
    def budget_target(function: ast.FunctionDef) -> list[ast.AST]:
        return [
            node.value for node in ast.walk(function)
            if isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and named(node.targets[0], "required_observation")
            and named(node.value, "APP_VIEW_WARM_SNAPSHOT_MIN_SINGLE_DISPATCH_SECONDS")
        ]

    def hwui_target(function: ast.FunctionDef) -> list[ast.AST]:
        return [
            node.func for node in ast.walk(function)
            if isinstance(node, ast.Call)
            and named(node.func, "app_view_snapshot_start_stall_retry_allowed")
        ]

    def request_id_target(function: ast.FunctionDef) -> list[ast.AST]:
        return [
            node.comparators[0] for node in ast.walk(function)
            if isinstance(node, ast.Compare)
            and named(node.left, "candidate")
            and len(node.ops) == 1
            and isinstance(node.ops[0], ast.NotIn)
            and len(node.comparators) == 1
            and named(node.comparators[0], "seen_request_ids")
        ]

    def active_owner_target(function: ast.FunctionDef) -> list[ast.AST]:
        return [
            node.test for node in ast.walk(function)
            if isinstance(node, ast.If)
            and isinstance(node.test, ast.Compare)
            and named(node.test.left, "owner_identity")
            and len(node.test.ops) == 1
            and isinstance(node.test.ops[0], ast.NotEq)
            and len(node.test.comparators) == 1
            and named(node.test.comparators[0], "active_owner_identity")
        ]

    expected_terminal_guard = ast.parse(
        'bool(getattr(error, "terminal", False)) or '
        "next_allowed_at is None or remaining <= 0.0",
        mode="eval",
    ).body

    def terminal_break_target(function: ast.FunctionDef) -> list[ast.AST]:
        targets = []
        for node in ast.walk(function):
            if not (
                isinstance(node, ast.If)
                and ast.dump(node.test, include_attributes=False)
                    == ast.dump(expected_terminal_guard, include_attributes=False)
                and any(
                    isinstance(statement, ast.Assign)
                    and len(statement.targets) == 1
                    and named(statement.targets[0], "terminal_error")
                    and named(statement.value, "error")
                    for statement in node.body
                )
                and any(isinstance(statement, ast.Break) for statement in node.body)
                and isinstance(node.test, ast.BoolOp)
                and node.test.values
            ):
                continue
            targets.append(node.test.values[0])
        return targets

    cases = (
        (
            "budget-gate",
            mutate_function(
                "ui_tree", "budget-gate", budget_target, "APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS",
            ),
            "menu-confirmation-single-dispatch-budget-gate-missing",
        ),
        (
            "hwui-cause",
            mutate_function(
                "application_ui_tree_snapshot", "hwui-cause", hwui_target, "app_view_snapshot_start_stall_retry_allowed_removed",
            ),
            "menu-confirmation-hwui-retry-cause-or-cap-guard-missing",
        ),
        (
            "request-id",
            mutate_function(
                "_new_app_view_request_id", "request-id", request_id_target, "()",
            ),
            "menu-confirmation-fresh-request-id-reservation-missing",
        ),
        (
            "active-owner",
            mutate_function(
                "wait_for_menu_observation_until_decisive", "active-owner", active_owner_target, "False",
            ),
            "menu-confirmation-owner-nonce-monotonic-guard-missing",
        ),
        (
            "terminal-break",
            mutate_function(
                "wait_for_menu_observation_until_decisive", "terminal-break", terminal_break_target, "False",
            ),
            "menu-confirmation-terminal-error-must-break-poller",
        ),
    )
    if tuple(name for name, _, _ in cases) != (
        "budget-gate", "hwui-cause", "request-id", "active-owner", "terminal-break"
    ):
        raise AssertionError("confirmation mutation fixture lost one of its five independent guards")
    for name, changed, expected in cases:
        observed = contract(changed)
        if expected not in observed:
            raise AssertionError(
                name + " mutation escaped live confirmation contract: " + repr(observed)
            )
    print(
        "[preflight][menu-confirmation-mutations] PASS "
        "budget-gate/HWUI/requestId/active-owner/terminal-break=5/5; targets=AST-span",
        flush=True,
    )

def run_menu_snapshot_source_transition_fixture(source: str) -> None:
    """Reproduce #1333's logged app-view 52/33/19 -> marker-poor UIA transition."""
    tree = ast.parse(source)

    def source_member(text: str, start_anchor: str, end_anchor: str) -> str:
        start = text.find(start_anchor)
        end = text.find(end_anchor, start) if start >= 0 else -1
        if start < 0 or end <= start:
            raise AssertionError("app-owned snapshot adapter source boundary is incomplete: " + start_anchor)
        return text[start:end]

    def adapter_contract_violations(text: str) -> tuple[str, ...]:
        problems = []
        app_adapter = source_member(
            text,
            "def application_ui_tree_snapshot(",
            "\ndef _classify_debug_receiver_delivery(",
        )
        visual_adapter = source_member(
            text,
            "def visual_application_ui_tree_snapshot(",
            "\ndef _capture_ui_tree_recovery_diagnostics(",
        )
        if '"visible-to-user": "true"' not in app_adapter:
            problems.append("fallback-visible-node-proof")
        if '"visible-to-user": "true"' not in visual_adapter:
            problems.append("visual-visible-node-proof")
        root_start = visual_adapter.find('root = ET.Element("hierarchy", {')
        root_end = visual_adapter.find("\n        for item in records:", root_start)
        root_contract = visual_adapter[root_start:root_end] if root_start >= 0 and root_end > root_start else ""
        required_root_fields = (
            '"source": "app-native-view-plus-webview-dom"',
            '"snapshot-request-id": request_id',
            '"activity": str(metadata["activity"])',
            '"activity-instance-id": str(metadata["activityInstanceId"])',
            '"process-id": str(metadata["processId"])',
            '"process-name": str(metadata["processName"])',
            '"process-instance-id": str(metadata["processInstanceId"])',
            '"activity-resumed": str(metadata["activityResumed"]).lower()',
            '"activity-foreground": str(metadata["activityForeground"]).lower()',
            '"receiver-pid": str(readiness["pid"])',
            '"receiver-process-instance-id": str(readiness["processInstanceId"])',
            '"receiver-instance-id": str(readiness["receiverInstanceId"])',
            '"receiver-activity-instance-id": str(readiness["activityInstanceId"])',
            '"receiver-application-start-elapsed-realtime-ms": str(readiness["applicationOnCreateElapsedRealtimeMs"])',
            '"receiver-ready-elapsed-realtime-ms": str(readiness["receiverReadyElapsedRealtimeMs"])',
            '"receiver-activity-lifecycle-elapsed-realtime-ms": str(readiness["activityLifecycleElapsedRealtimeMs"])',
            '"snapshot-receipt-request-id": str(receipt_validation["requestId"])',
        )
        if not root_contract:
            problems.append("visual-owner-bound-root-missing")
        else:
            if required_root_fields[0] not in root_contract:
                problems.append("visual-root-source-not-canonical")
            for token in required_root_fields[1:]:
                if token not in root_contract:
                    problems.append("visual-root-owner-or-receipt-field-missing")
                    break
        return tuple(problems)

    adapter_problems = adapter_contract_violations(source)
    if adapter_problems:
        raise AssertionError("App-owned normal/visual snapshot adapters diverged: " + repr(adapter_problems))

    def replace_in_function(text: str, function_start: str, function_end: str, before: str, after: str) -> str:
        member_start = text.find(function_start)
        member_end = text.find(function_end, member_start) if member_start >= 0 else -1
        if member_start < 0 or member_end <= member_start:
            raise AssertionError("snapshot adapter mutation boundary missing: " + function_start)
        member = text[member_start:member_end]
        if member.count(before) != 1:
            raise AssertionError("snapshot adapter mutation anchor must be unique: " + before)
        mutated = member.replace(before, after, 1)
        return text[:member_start] + mutated + text[member_end:]

    visual_start_anchor = "def visual_application_ui_tree_snapshot("
    visual_end_anchor = "\ndef _capture_ui_tree_recovery_diagnostics("
    app_start_anchor = "def application_ui_tree_snapshot("
    app_end_anchor = "\ndef _classify_debug_receiver_delivery("
    visibility_token = '            "visible-to-user": "true",\n'
    mutations = (
        (
            "visual-visible-to-user",
            replace_in_function(
                source, visual_start_anchor, visual_end_anchor,
                visibility_token, '            "visible-node-unverified": "true",\n',
            ),
            "visual-visible-node-proof",
        ),
        (
            "fallback-visible-to-user",
            replace_in_function(
                source, app_start_anchor, app_end_anchor,
                visibility_token, '            "visible-node-unverified": "true",\n',
            ),
            "fallback-visible-node-proof",
        ),
        (
            "visual-root-source",
            replace_in_function(
                source, visual_start_anchor, visual_end_anchor,
                '"source": "app-native-view-plus-webview-dom",',
                '"source": source,',
            ),
            "visual-root-source-not-canonical",
        ),
        (
            "visual-root-receipt",
            replace_in_function(
                source, visual_start_anchor, visual_end_anchor,
                '            "snapshot-receipt-request-id": str(receipt_validation["requestId"]),\n',
                "",
            ),
            "visual-root-owner-or-receipt-field-missing",
        ),
    )
    for mutation_name, changed_source, expected_problem in mutations:
        observed = adapter_contract_violations(changed_source)
        if expected_problem not in observed:
            raise AssertionError(
                mutation_name + " mutation escaped the app-owned snapshot schema guard: "
                + repr(observed)
            )

    names = (
        "_verified_app_owned_snapshot_identity",
        "menu_observation_nodes", "menu_is_open", "menu_button_is_visible",
        "menu_title_only_transition", "menu_state_observation",
        "menu_unknown_observation_signature", "menu_closed_evidence_signature",
        "wait_for_menu_observation_until_decisive",
        "_new_menu_fresh_nonce_retry_state", "_menu_fresh_nonce_retry_count",
        "_menu_consume_fresh_nonce_retry",
        "_menu_hwui_stall_context_valid",
        "_menu_deferred_hwui_retry_context_allowed",
        "_menu_snapshot_dispatch_recovery_allowed",
    )
    selected = [node for node in tree.body
                if isinstance(node, ast.FunctionDef) and node.name in names]
    if {node.name for node in selected} != set(names):
        raise AssertionError("menu snapshot fixture could not bind every live observer function")

    def make_snapshot(provider, native_count, web_count, menu_button=False, dialog_open=False, dom_decoy=False):
        request_id = (
            "nqv-view-3515623312335"
            if provider == "app-native-view-plus-webview-dom"
            else "uiautomator-#1333"
        )
        process_instance_id = "0ee1df36-2bca-47a8-b4af-0a77c62f2834"
        root = ET.Element("hierarchy", {
            "source": provider,
            "snapshot-request-id": request_id,
            "snapshot-receipt-request-id": request_id,
            "activity": "MainActivity", "activity-instance-id": "174028790",
            "process-name": "vn.nongquangvinh.nqvbrowser",
            "activity-resumed": "true", "activity-foreground": "true",
            "process-id": "4326", "process-instance-id": process_instance_id,
            "receiver-pid": "4326", "receiver-process-instance-id": process_instance_id,
            "receiver-instance-id": "97379874",
            "receiver-activity-instance-id": "174028790",
            "receiver-application-start-elapsed-realtime-ms": "1000",
            "receiver-ready-elapsed-realtime-ms": "1034",
            "receiver-activity-lifecycle-elapsed-realtime-ms": "1040",
        })
        for index in range(native_count):
            if menu_button and index == 0:
                attrs = {
                    "source": "native", "class": "android.widget.FrameLayout",
                    "content-desc": "Menu NQV Browser", "text": "",
                    "visible-to-user": "true", "clickable": "true",
                    "bounds": "[900,2100][1020,2220]", "scrollable": "false",
                }
            else:
                attrs = {
                    "source": "native", "class": "android.widget.TextView",
                    "text": "native fixture node " + str(index), "content-desc": "",
                    "visible-to-user": "true", "clickable": "false",
                    "bounds": f"[{20 + (index % 4) * 40},{80 + index * 3}][{48 + (index % 4) * 40},{104 + index * 3}]",
                    "scrollable": "false",
                }
            ET.SubElement(root, "node", attrs)
        for index in range(web_count):
            attrs = {
                "source": "web-dom", "class": "android.webkit.WebView.div",
                "text": "web-dom fixture node " + str(index), "content-desc": "",
                "visible-to-user": "true", "clickable": "false",
                "bounds": f"[{20 + (index % 4) * 44},{400 + index * 4}][{54 + (index % 4) * 44},{430 + index * 4}]",
                "scrollable": "false",
            }
            if dom_decoy and index == 0:
                attrs.update({
                    "text": "Menu NQV Browser", "content-desc": "Menu NQV Browser",
                    "clickable": "true", "bounds": "[900,2100][1020,2220]",
                })
            elif dom_decoy and index == 1:
                attrs.update({"text": "Danh sách thao tác trong menu"})
            elif dom_decoy and 2 <= index <= 6:
                attrs.update({"content-desc": "Menu nhanh: DOM decoy " + str(index)})
            ET.SubElement(root, "node", attrs)
        if dialog_open:
            ET.SubElement(root, "node", {
                "source": "native", "class": "android.widget.ScrollView",
                "text": "", "content-desc": "Danh sách thao tác trong menu",
                "visible-to-user": "true", "clickable": "false",
                "scrollable": "true", "bounds": "[20,800][1060,2050]",
            })
            for index, label in enumerate(("Dấu trang", "Tải xuống", "Làm mới", "Cài đặt", "Giới thiệu")):
                ET.SubElement(root, "node", {
                    "source": "native", "class": "android.widget.LinearLayout",
                    "text": "", "content-desc": "Menu nhanh: " + label,
                    "visible-to-user": "true", "clickable": "true",
                    "bounds": f"[{40 + index * 180},850][{180 + index * 180},970]",
                    "scrollable": "false",
                })
        return root

    app_closed = make_snapshot("app-native-view-plus-webview-dom", 33, 19, menu_button=True)
    uia_unknown = make_snapshot("nqv-window", 52, 0)
    app_counts = (
        len(app_closed),
        sum(node.attrib.get("source") == "native" for node in app_closed),
        sum(node.attrib.get("source") == "web-dom" for node in app_closed),
    )
    if app_counts != (52, 33, 19):
        raise AssertionError("#1333 app-view fixture must preserve logged 52/33/19 node counts")

    # #1408: same 14 native Views, with optional 19 WebDOM records in one
    # snapshot and none in the next; WebDOM also contains deliberate menu decoys.
    app_closed_webdom_drift = make_snapshot(
        "app-native-view-plus-webview-dom", 14, 19, dom_decoy=True
    )
    app_closed_native_only = make_snapshot(
        "app-native-view-plus-webview-dom", 14, 0
    )
    fixture_imports = embedded_fixture_import_bindings(tree, selected)
    missing_imports = {"math", "time"} - fixture_imports.keys()
    if missing_imports:
        raise AssertionError(
            "menu snapshot fixture did not inherit production AST imports: "
            + repr(sorted(missing_imports))
        )
    native_fixture_ns = dict(fixture_imports)
    native_fixture_ns.update({
        "re": re, "ET": ET, "classify_menu_state_observation": classify_menu_state_observation,
        "menu_unknown_stagnation_outcome": menu_unknown_stagnation_outcome,
        "menu_transition_deadline_outcome": menu_transition_deadline_outcome,
        "MenuStateObservationTracker": MenuStateObservationTracker,
    })
    native_module = ast.Module(body=selected, type_ignores=[])
    ast.fix_missing_locations(native_module)
    exec(
        compile(native_module, "<menu-native-only-evidence-fixture>", "exec"),
        native_fixture_ns,
        native_fixture_ns,
    )
    verified_identity = native_fixture_ns["_verified_app_owned_snapshot_identity"](app_closed)
    if (
        verified_identity is None
        or verified_identity.get("pid") != 4326
        or verified_identity.get("activityInstanceId") != 174028790
        or verified_identity.get("receiverInstanceId") != 97379874
        or verified_identity.get("requestId") != app_closed.attrib.get("snapshot-request-id")
    ):
        raise AssertionError("fresh app-owned tree did not preserve its exact prior PID/process/Activity/receiver identity")

    for mutation, key, value in (
        ("receipt nonce", "snapshot-receipt-request-id", "nqv-view-stale"),
        ("foreground", "activity-foreground", "false"),
        ("process PID", "receiver-pid", "4327"),
        ("process generation", "receiver-process-instance-id", "stale-process-generation"),
        ("Activity instance", "receiver-activity-instance-id", "174028791"),
        ("receiver instance", "receiver-instance-id", "0"),
        ("receiver readiness order", "receiver-ready-elapsed-realtime-ms", "999"),
    ):
        changed = ET.fromstring(ET.tostring(app_closed, encoding="unicode"))
        changed.set(key, value)
        if native_fixture_ns["_verified_app_owned_snapshot_identity"](changed) is not None:
            raise AssertionError(
                "warm snapshot owner helper accepted a mutated " + mutation
            )

    for candidate in (app_closed_webdom_drift, app_closed_native_only):
        if native_fixture_ns["menu_is_open"](candidate):
            raise AssertionError("WebDOM-only menu labels must not prove the native menu is open")
        if native_fixture_ns["menu_button_is_visible"](candidate):
            raise AssertionError("WebDOM lookalike must not prove the native dock Menu button is visible")
        if native_fixture_ns["menu_state_observation"](
            candidate, app_owned_verified=True
        ) != "closed":
            raise AssertionError("Verified native snapshot without a Dialog must prove closed state")
    # #1568: retained dismissed-Dialog decor (visible-to-user=false) with
    # menu markers/quick actions must not prove the menu is still open;
    # the same markers visible must still prove open (fail closed).
    invisible_menu = ET.fromstring(
        '<hierarchy><node text="" content-desc="Danh sách thao tác trong menu" '
        'visible-to-user="false" />'
        + "".join(
            f'<node text="" content-desc="Menu nhanh: {index}" visible-to-user="false" />'
            for index in range(5)
        )
        + "</hierarchy>"
    )
    if native_fixture_ns["menu_is_open"](invisible_menu):
        raise AssertionError("Invisible retained menu decor proved the menu open (#1568)")
    visible_menu = ET.fromstring(
        ET.tostring(invisible_menu, encoding="unicode").replace(
            'visible-to-user="false"', 'visible-to-user="true"'
        )
    )
    if not native_fixture_ns["menu_is_open"](visible_menu):
        raise AssertionError("Visible menu markers no longer prove the menu open")
    drift_signature = native_fixture_ns["menu_closed_evidence_signature"](
        app_closed_webdom_drift, app_owned_verified=True
    )
    native_signature = native_fixture_ns["menu_closed_evidence_signature"](
        app_closed_native_only, app_owned_verified=True
    )
    if drift_signature is None or drift_signature != native_signature:
        raise AssertionError("Optional WebDOM churn changed the native closed-menu signature")
    native_tracker = MenuStateObservationTracker()
    if (
        native_tracker.observe("closed", drift_signature) != "unknown"
        or native_tracker.observe("closed", native_signature) != "closed"
    ):
        raise AssertionError("Identical native trees did not stabilize across WebDOM count/content changes")
    native_filtered = native_fixture_ns["menu_observation_nodes"](app_closed_webdom_drift)
    if len(native_filtered) != 14 or any(
        node.attrib.get("source") == "web-dom" for node in native_filtered
    ):
        raise AssertionError("Native menu evidence did not retain exactly 14 native nodes")

    def ui_text(root):
        return " ".join(part for node in root.iter("node")
                        for part in (node.attrib.get("text", ""), node.attrib.get("content-desc", ""))
                        if part)

    class FakeClock:
        def __init__(self):
            self.now = 0.0
            self.unix_epoch = 1_700_000_000.0
        def time(self):
            return self.unix_epoch + self.now
        def monotonic(self):
            return self.now
        def sleep(self, seconds):
            self.now += float(seconds)

    class UiObservationUnavailableError(RuntimeError):
        # Mirror the live harness error signature exactly; the waiter raises
        # it with code/request_id/terminal on the deadline-exhausted path.
        def __init__(
            self, message, code="ui_observation_unavailable", request_id="",
            terminal=False, next_allowed_at=None, remaining_ms=None,
            min_required_ms=None, recovery_context=None,
        ):
            super().__init__(message)
            self.code = str(code or "ui_observation_unavailable")
            self.request_id = str(request_id or "")
            self.terminal = bool(terminal)
            self.next_allowed_at = next_allowed_at
            self.remaining_ms = remaining_ms
            self.min_required_ms = min_required_ms
            self.recovery_context = recovery_context

    def make_runtime(output: Path):
        clock = FakeClock()
        routes = []
        snapshot_number = 0
        def ui_tree_stub(
            attempts=10,
            command_timeout=14.0,
            collect_failure=True,
            require_web_dom=False,
            app_owned_timeout=None,
            observation_chain_item=None,
            observation_deadline=None,
            previous_snapshot_root=None,
            seen_request_ids=None,
            defer_start_stall_retry=False,
            menu_retry_state=None,
            final_sample_dispatch=False,
            menu_closed_samples_needed=0,
            total_budget_seconds=None,
        ):
            nonlocal snapshot_number
            if defer_start_stall_retry and observation_deadline is None:
                raise AssertionError("menu fixture enabled deferred HWUI retry without an observation deadline")
            if type(defer_start_stall_retry) is not bool:
                raise AssertionError("menu fixture defer_start_stall_retry must be an explicit bool")
            provider = "app-view" if observation_deadline is not None else "uiautomator"
            routes.append({
                "provider": provider,
                "deadline": observation_deadline,
                "previousSnapshotRoot": previous_snapshot_root,
                "seenRequestIds": tuple(sorted(seen_request_ids)) if isinstance(seen_request_ids, set) else None,
                "deferStartStallRetry": defer_start_stall_retry,
            })
            if provider != "app-view":
                return uia_unknown
            snapshot_number += 1
            clock.now += 0.001
            fresh_root = ET.fromstring(ET.tostring(app_closed, encoding="unicode"))
            request_id = "nqv-view-3515623312335" + str(snapshot_number)
            fresh_root.attrib["snapshot-request-id"] = request_id
            fresh_root.attrib["snapshot-receipt-request-id"] = request_id
            fresh_root.attrib["snapshot-observed-at-monotonic"] = repr(clock.monotonic())
            if seen_request_ids is not None:
                if request_id in seen_request_ids:
                    raise AssertionError("fixture generated a duplicate app-view requestId")
                seen_request_ids.add(request_id)
            return fresh_root
        assert_ui_tree_fixture_double_matches_live(
            source, ui_tree_stub, "menu-snapshot-source-transition"
        )
        namespace = dict(fixture_imports)
        namespace.update({
            "re": re, "ET": ET, "json": json, "time": clock,
            "MenuStateObservationTracker": MenuStateObservationTracker,
            "classify_menu_state_observation": classify_menu_state_observation,
            "menu_unknown_stagnation_outcome": menu_unknown_stagnation_outcome,
            "menu_transition_deadline_outcome": menu_transition_deadline_outcome,
            "UiObservationUnavailableError": UiObservationUnavailableError,
            "_menu_state_absolute_deadline": lambda value: value,
            "_verified_app_owned_snapshot_identity": native_fixture_ns[
                "_verified_app_owned_snapshot_identity"
            ],
            "ui_tree": ui_tree_stub, "ui_text": ui_text, "out": output,
        })
        if namespace.get("time") is not clock:
            raise AssertionError("menu snapshot fixture must retain its deterministic FakeClock override")
        module = ast.Module(body=selected, type_ignores=[])
        ast.fix_missing_locations(module)
        exec(compile(module, "<menu-#1333-provider-fixture>", "exec"), namespace, namespace)
        return namespace, routes, output

    # Negative control mirrors #1333 using a genuine pathlib.Path, as in the live harness.
    with TemporaryDirectory(prefix="nqv-menu-1333-negative-") as output_dir:
        old_out = Path(output_dir)
        old_ns, old_routes, _ = make_runtime(old_out)
        try:
            old_ns["wait_for_menu_observation_until_decisive"](
                initial_root=app_closed, target="ensure-menu-open-initial",
                absolute_deadline=10.0, tracker=MenuStateObservationTracker(),
            )
        except RuntimeError as error:
            if "identicalUnknownSamples=3" not in str(error):
                raise AssertionError("old #1333 route failed for an unexpected reason: " + str(error))
        else:
            raise AssertionError("missing observation_deadline did not reproduce #1333 fail-fast")
        if len(old_routes) != 3 or any(
            item["provider"] != "uiautomator" or item["deferStartStallRetry"] is not False
            for item in old_routes
        ):
            raise AssertionError("#1333 negative control did not switch each poll to UIAutomator")
        evidence_path = old_out / "menu-state-transition-stalled.json"
        if evidence_path.name != "menu-state-transition-stalled.json" or not evidence_path.is_file():
            raise AssertionError("#1333 negative control did not write the expected Path evidence file")
        evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
        if evidence.get("sampleCount") != 4 or evidence.get("unknownStagnantSamples") != 3:
            raise AssertionError("#1333 negative control did not reproduce the 4/3 poll signature")

    # Negative API mutations guard both attributes consumed by the live evidence writer.
    class MissingNameOutput:
        def __truediv__(self, value):
            return self
        def write_text(self, value, **kwargs):
            self.payload = value

    class MissingWriteTextOutput:
        name = "menu-state-transition-stalled.json"
        def __truediv__(self, value):
            return self

    def expect_output_contract_rejection(output, missing_attribute):
        runtime, _, _ = make_runtime(output)
        try:
            runtime["wait_for_menu_observation_until_decisive"](
                initial_root=app_closed, target="ensure-menu-open-initial",
                absolute_deadline=10.0, tracker=MenuStateObservationTracker(),
            )
        except AttributeError as error:
            if error.name != missing_attribute:
                raise AssertionError(
                    "menu evidence output mutation failed on the wrong attribute: "
                    + repr(error) + "; expected=" + missing_attribute
                ) from error
        else:
            raise AssertionError(
                "menu evidence output mutation escaped live Path contract: missing "
                + missing_attribute
            )

    expect_output_contract_rejection(MissingNameOutput(), "name")
    expect_output_contract_rejection(MissingWriteTextOutput(), "write_text")

    # Fixed control: a forwarded deadline keeps every poll on the verified app-owned provider.
    with TemporaryDirectory(prefix="nqv-menu-1333-fixed-") as output_dir:
        fixed_ns, fixed_routes, _ = make_runtime(Path(output_dir))
        state, root, samples = fixed_ns["wait_for_menu_observation_until_decisive"](
            initial_root=app_closed, target="ensure-menu-open-initial",
            absolute_deadline=10.0, tracker=MenuStateObservationTracker(),
            observation_deadline=10.0,
        )
        if state != "closed" or root.attrib.get("source") != "app-native-view-plus-webview-dom":
            raise AssertionError("forwarded app-view deadline did not produce stable positive closure")
        if len(samples) != 2 or len(fixed_routes) != 1 or fixed_routes[0]["provider"] != "app-view":
            raise AssertionError("forwarded deadline did not retain the same-provider two-sample proof")
        if fixed_routes[0]["previousSnapshotRoot"] is not app_closed:
            raise AssertionError("second menu sample did not receive the exact verified prior app-owned root")
        if (
            fixed_routes[0]["deferStartStallRetry"] is not True
            or fixed_routes[0]["deadline"] != 10.0
            or not fixed_routes[0]["seenRequestIds"]
            or app_closed.attrib["snapshot-request-id"] not in fixed_routes[0]["seenRequestIds"]
        ):
            raise AssertionError(
                "bounded menu waiter did not forward defer=true with its deadline, prior owner and nonce ledger"
            )

    # Regression #1552: scroll/ensure/wait routes enter the waiter with
    # initial_root=None, so remaining must be initialized before the loop.
    # Expired deadline: fail-closed timeout with zero dispatches. Live
    # deadline: two fresh dispatches prove stable closure.
    with TemporaryDirectory(prefix="nqv-menu-none-entry-expired-") as output_dir:
        expired_ns, expired_routes, _ = make_runtime(Path(output_dir))
        try:
            expired_ns["wait_for_menu_observation_until_decisive"](
                initial_root=None, target="none-entry-expired-deadline",
                absolute_deadline=0.0, tracker=MenuStateObservationTracker(),
                expected_state="open",
                menu_retry_state={
                    "fresh_nonce_retry_count": 0,
                    "retry_kind": None,
                    "failed_request_id": None,
                    "absolute_deadline": 0.0,
                },
            )
        except UiObservationUnavailableError:
            pass
        else:
            raise AssertionError(
                "None-entry waiter with an expired deadline did not time out fail-closed"
            )
        if expired_routes:
            raise AssertionError(
                "None-entry waiter dispatched a snapshot after its deadline had expired"
            )
    with TemporaryDirectory(prefix="nqv-menu-none-entry-live-") as output_dir:
        live_ns, live_routes, _ = make_runtime(Path(output_dir))
        state, root, samples = live_ns["wait_for_menu_observation_until_decisive"](
            initial_root=None, target="none-entry-live-deadline",
            absolute_deadline=10.0, tracker=MenuStateObservationTracker(),
            observation_deadline=10.0, expected_state="open",
        )
        if (
            state != "closed"
            or len(samples) != 2
            or len(live_routes) != 2
            or live_routes[0]["previousSnapshotRoot"] is not None
            or live_routes[1]["previousSnapshotRoot"] is None
            or any(item["provider"] != "app-view" for item in live_routes)
        ):
            raise AssertionError(
                "None-entry waiter did not dispatch two fresh app-view samples "
                "to stable closure: "
                + repr((state, len(samples), len(live_routes)))
            )

    # Mutation: deleting the remaining initialization before the waiter loop
    # must be rejected by the AST guard below (and would reintroduce the
    # UnboundLocalError on every initial_root=None entry).
    def waiter_remaining_initialized(candidate_source):
        candidate_tree = ast.parse(candidate_source)
        waiter_node = next(
            (node for node in candidate_tree.body
             if isinstance(node, ast.FunctionDef)
             and node.name == "wait_for_menu_observation_until_decisive"),
            None,
        )
        if waiter_node is None:
            return False
        loop_index = next(
            (index for index, node in enumerate(waiter_node.body)
             if isinstance(node, ast.While)),
            None,
        )
        if loop_index is None:
            return False
        return any(
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id == "remaining"
            and isinstance(node.value, ast.BinOp)
            and isinstance(node.value.op, ast.Sub)
            and isinstance(node.value.left, ast.Name)
            and node.value.left.id == "deadline"
            for node in waiter_node.body[:loop_index]
        )

    if not waiter_remaining_initialized(source):
        raise AssertionError(
            "menu waiter does not initialize remaining before its poll loop"
        )
    remaining_init_mutation = source.replace(
        "    remaining = deadline - time.monotonic()\n\n"
        "    # Deliberately do not put the deadline in the while condition.",
        "    # Deliberately do not put the deadline in the while condition.",
        1,
    )
    if (
        remaining_init_mutation == source
        or waiter_remaining_initialized(remaining_init_mutation)
    ):
        raise AssertionError(
            "removing the waiter remaining initialization escaped its AST mutation"
        )

    # The live classifier still recognizes MainActivity's actual Dialog markers as open.
    dialog_open = make_snapshot("app-native-view-plus-webview-dom", 33, 19, dialog_open=True)
    with TemporaryDirectory(prefix="nqv-menu-1333-dialog-") as output_dir:
        dialog_ns, _, _ = make_runtime(Path(output_dir))
        if dialog_ns["menu_state_observation"](dialog_open, app_owned_verified=True) != "open":
            raise AssertionError("MainActivity Dialog markers were not decisive open evidence")

    print(
        "[preflight][menu-snapshot-source-transition] PASS #1333 app-view 52/33/19 -> "
        "UIA unknown 4/3 reproduced; native-only proof ignores 19-to-0 WebDOM drift and DOM decoys; forwarded deadline = same-provider stable closed; Dialog markers = open.",
        flush=True,
    )



def mutate_stagnation_import(source: str, mode: str) -> str:
    tree = ast.parse(source)
    matches = [
        (node, alias)
        for node in tree.body if isinstance(node, ast.ImportFrom)
        and node.module == "menu_state_observation_policy"
        for alias in node.names if alias.name == "menu_unknown_stagnation_outcome"
    ]
    if len(matches) != 1:
        raise AssertionError("stagnation import mutation expected one exact policy import")
    statement, alias = matches[0]
    if mode == "remove":
        statement.names.remove(alias)
        if not statement.names:
            tree.body.remove(statement)
    elif mode == "rename":
        alias.asname = "menu_unknown_stagnation_outcome_renamed"
    else:
        raise AssertionError("unknown stagnation import mutation: " + mode)
    ast.fix_missing_locations(tree)
    return ast.unparse(tree)


def expect_rejected(
    source: str, function_name: str, kind: str, expected: str, exact: bool = False
) -> None:
    observed = contract(mutate_embedded(source, function_name, kind))
    rejected = observed == (expected,) if exact else any(reason.startswith(expected) for reason in observed)
    if not rejected:
        expected_description = repr((expected,)) if exact else expected
        raise AssertionError(
            kind + " AST mutation escaped live menu contract; expected=" + expected_description
            + "; observed=" + repr(observed)
        )


def run_menu_snapshot_handoff_fixtures(source: str) -> None:
    """Keep one fresh menu snapshot and one absolute deadline across caller/callee."""
    cases = (
        "drop-initial-root",
        "reset-absolute-deadline",
        "drop-layout-publication-gate",
        "drop-snapshot-deadline",
    )
    for kind in cases:
        tree = ast.parse(source)
        tap_action = _function(tree, "tap_menu_action")
        if kind == "drop-layout-publication-gate":
            ui_tree = _function(tree, "ui_tree")
            calls = [
                node for node in ast.walk(ui_tree)
                if isinstance(node, ast.Call)
                and named(node.func, "wait_for_menu_layout_before_snapshot")
                and len(node.args) == 1
                and "observation_deadline" in ast.dump(node.args[0])
                and "layout_slice" in ast.dump(node.args[0])
            ]
            if len(calls) != 1:
                raise AssertionError("snapshot handoff mutation expected one UI-tree layout publication gate")
            calls[0].func = ast.Name(id="wait_for_menu_layout_before_snapshot_removed", ctx=ast.Load())
        elif kind == "drop-snapshot-deadline":
            calls = [
                node for node in ast.walk(tap_action)
                if isinstance(node, ast.Call)
                and named(node.func, "wait_for_menu_observation_until_decisive")
                and any(keyword.arg == "target"
                        and ast.dump(keyword.value, include_attributes=False)
                            == ast.dump(ast.parse('"tap-menu-action-initial:" + label', mode="eval").body,
                                        include_attributes=False)
                        for keyword in node.keywords)
            ]
            if len(calls) != 1:
                raise AssertionError("snapshot handoff mutation expected one initial waiter-owned snapshot")
            deadlines = [item for item in calls[0].keywords if item.arg == "observation_deadline"]
            if len(deadlines) != 1:
                raise AssertionError("snapshot handoff mutation expected one initial waiter deadline")
            calls[0].keywords.remove(deadlines[0])
        else:
            calls = [
                node.value for node in tap_action.body
                if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
                and named(node.value.func, "ensure_menu_open")
            ]
            if len(calls) != 1:
                raise AssertionError("snapshot handoff mutation expected one ensure_menu_open call")
            if kind == "drop-initial-root":
                calls[0].keywords = [item for item in calls[0].keywords if item.arg != "initial_root"]
            elif kind == "reset-absolute-deadline":
                keywords = [item for item in calls[0].keywords if item.arg == "absolute_deadline"]
                if len(keywords) != 1:
                    raise AssertionError("snapshot handoff mutation expected one absolute deadline")
                keywords[0].value = ast.parse(
                    "_menu_state_absolute_deadline(time.monotonic() + 8.0)", mode="eval"
                ).body
        mutated = ast.unparse(ast.fix_missing_locations(tree))
        observed = contract(mutated)
        expected = (
            "menu-ui-tree-layout-publication-gate-missing"
            if kind == "drop-layout-publication-gate"
            else "menu-action-snapshot-deadline-owner-handoff-incomplete"
        )
        if expected not in observed:
            raise AssertionError(
                kind + " escaped the single-owner menu snapshot/deadline contract; observed="
                + repr(observed)
            )
    print(
        "[preflight][menu-snapshot-owner-handoff] PASS same fresh root + shared absolute 8s deadline; mutations=4/4",
        flush=True,
    )


def run_embedded_mutation_fixtures(source: str) -> int:
    """Run identical live-AST mutations in preflight and emulator acceptance."""
    mutations = (
        ("menu_state_observation", "title-only", "menu-title-only-marker-not-forwarded"),
        ("wait_for_menu_observation_until_decisive", "owner-source", "verified-app-owned-menu-state-source-not-preserved"),
        ("scroll_menu_until_visible", "poller", "menu-transition-partial-snapshot-not-polled"),
        ("scroll_menu_until_visible", "scroll-initial-deadline-forwarding",
         "menu-scroll-initial-snapshot-deadline-not-forwarded"),
        ("scroll_menu_until_visible", "scroll-poll-deadline-forwarding",
         "menu-scroll-poll-deadline-not-forwarded"),
        ("wait_for_menu_observation_until_decisive", "deadline-forwarding",
         "menu-deadline-not-forwarded-to-ui_tree"),
        ("ui_tree", "planner-grace", "menu-transition-ui-automator-not-allowed"),
        ("ui_tree", "planner-reserve", "menu-transition-ui-automator-not-allowed"),
        ("ui_tree", "planner-route", "menu-transition-ui-automator-not-allowed"),
        ("ui_tree", "warm-planner-owner-gate", "menu-warm-snapshot-owner-not-forwarded"),
        ("wait_for_menu_observation_until_decisive", "warm-owner-forwarding",
         "menu-warm-snapshot-owner-not-forwarded"),
        ("wait_for_menu_observation_until_decisive", "warm-owner-cold-route-forwarding",
         "menu-warm-snapshot-owner-not-forwarded"),
        ("wait_for_menu_observation_until_decisive", "warm-owner-warm-deadline-forwarding",
         "menu-warm-snapshot-owner-not-forwarded"),
        ("wait_for_menu_observation_until_decisive", "warm-owner-route-branch-condition",
         "menu-warm-snapshot-owner-not-forwarded"),
        ("ui_tree", "warm-prior-owner-identity-gate",
         "menu-warm-snapshot-owner-not-forwarded"),
        ("ui_tree", "warm-root-route-selection", "menu-warm-snapshot-owner-not-forwarded"),
        ("ui_tree", "warm-snapshot-root-forwarding", "menu-warm-snapshot-owner-not-forwarded"),
        ("application_ui_tree_snapshot", "warm-identity-validation",
         "menu-warm-snapshot-owner-not-forwarded"),
        ("application_ui_tree_snapshot", "warm-readiness-forwarding",
         "menu-warm-snapshot-owner-not-forwarded"),
        ("application_ui_tree_snapshot", "warm-readiness-identity-fields",
         "menu-warm-snapshot-owner-identity-incomplete"),
        ("application_ui_tree_snapshot", "warm-snapshot-dispatch-budget",
         "menu-warm-snapshot-dispatch-receipt-reserve-not-preserved"),
        ("ui_tree", "fallback-deadline", "menu-transition-budget-reserve-missing:fallback-deadline-clamp"),
        ("ui_tree", "section-grace", "menu-transition-bypasses-section-grace-allocator"),
        ("scroll_menu_until_visible", "duplicate-target",
         "menu-call-duplicate-parameter-binding:wait_for_menu_observation_until_decisive:target"),
        ("ensure_menu_open", "ensure-deadline-forwarding",
         "menu-ensure-open-poll-deadline-not-forwarded"),
        ("wait_for_menu_observation_until_decisive", "post-snapshot-sleep",
         "menu-snapshot-result-not-classified-before-deadline"),
        ("wait_for_menu_observation_until_decisive", "stagnation",
         "menu-unknown-stagnation-guard-missing"),
        ("wait_for_menu_observation_until_decisive", "signature-target-order",
         "menu-wait-observation-signature-mismatch"),
        ("tap_menu_action", "destination-wait",
         "menu-action-destination-wait-not-unconditional"),
        ("wait_for_menu_destination", "destination-deadline-forwarding",
         "menu-destination-poll-deadline-not-forwarded"),
        ("wait_for_menu_destination", "destination-stability",
         "menu-destination-two-positive-samples-not-required"),
        ("wait_for_menu_destination", "destination-owner-pair",
         "menu-destination-activity-process-owner-not-verified"),
    )
    if len(mutations) != 32:
        raise AssertionError(
            "embedded menu AST mutation matrix must remain exactly 32: "
            + str(len(mutations))
        )
    for function_name, kind, expected_reason in mutations:
        expect_rejected(
            source, function_name, kind, expected_reason,
            exact=kind in {
                "poller", "scroll-initial-deadline-forwarding",
                "scroll-poll-deadline-forwarding", "ensure-deadline-forwarding",
                "destination-wait", "destination-deadline-forwarding",
                "destination-stability", "destination-owner-pair",
            },
        )

    expect_rejected(
        source, "wait_for_menu_observation_until_decisive",
        "warm-seen-request-id-forwarding",
        "menu-warm-snapshot-owner-not-forwarded", exact=True,
    )
    print(
        "[preflight][menu-warm-request-id] PASS warm-only seen_request_ids removal rejected=1/1",
        flush=True,
    )

    # Keep the progress-helper signature mutation independent of the exact 32-case menu matrix.
    # This preserves the 33rd negative assertion without changing the workflow AST matrix contract.
    expect_rejected(
        source, "_scroll_progress_update", "progress-signature-target",
        "menu-scroll-progress-signature-mismatch",
    )
    print("[preflight][menu-scroll-progress-signature] PASS standalone AST mutation=1/1", flush=True)

    # #1603 live timeline: gemini-light ensure-menu-open-initial died
    # samples=0 because the visual section branch hijacked the menu
    # observation and returned an nqv-visual-* nonce tree. Removing the
    # observation_deadline guard from either section branch must reject.
    for section_pair in (
        ("gemini-light-visual-evidence", "gemini-dark-visual-evidence"),
        ("youtube-embed-and-helper", "google-suggestions-home-and-omnibox"),
    ):
        mutation_tree = ast.parse(source)
        ui_tree_fn = _function(mutation_tree, "ui_tree")
        unguarded = 0
        for node in ast.walk(ui_tree_fn):
            if not isinstance(node, ast.If) or not isinstance(node.test, ast.BoolOp):
                continue
            test_dump = ast.dump(node.test)
            if not all(section in test_dump for section in section_pair):
                continue
            node.test = node.test.values[-1]
            unguarded += 1
        if unguarded != 1:
            raise AssertionError(
                "section-branch guard mutation expected one branch for "
                + repr(section_pair) + ", found " + str(unguarded)
            )
        ast.fix_missing_locations(mutation_tree)
        observed = contract(ast.unparse(mutation_tree))
        if "menu-observation-deadline-section-branch-hijack" not in observed:
            raise AssertionError(
                "Unguarded section branch escaped the menu contract: "
                + repr(section_pair) + "; observed=" + repr(observed)
            )
    print(
        "[preflight][menu-section-branch-guard] PASS visual+youtube "
        "observation_deadline guard mutations=2/2",
        flush=True,
    )

    # #1604 live timeline: tap "Thêm dấu trang", menu-close needed=2
    # verified owner; the attempt slice preserves the 4.60s proof
    # reserve, hierarchy publishes, owner-metadata cat times out at
    # that boundary. Recovery dispatch floor is 2.45s, so the typed
    # hierarchy-read non-observation must be recoverable inside the
    # original deadline; below the floor it stays fail-closed.
    if abs(menu_closed_proof_reserve_seconds(2, True) - 4.60) > 0.001:
        raise AssertionError("live1604 proof reserve drifted from 4.60s")
    if abs(menu_closed_recovery_floor_seconds(2, True) - 2.45) > 0.001:
        raise AssertionError("live1604 recovery floor drifted from 2.45s")
    if menu_closed_recovery_floor_seconds(2, True) > menu_closed_proof_reserve_seconds(2, True):
        raise AssertionError("live1604 recovery dispatch no longer fits the reserve")
    for mutation_label in ("metadata-timeout-untyped", "write-failed-untyped"):
        mutation_tree = ast.parse(source)
        snapshot_fn = _function(mutation_tree, "application_ui_tree_snapshot")
        mutated = 0
        for node in ast.walk(snapshot_fn):
            if not isinstance(node, ast.Raise) or not isinstance(node.exc, ast.Call):
                continue
            raise_dump = ast.dump(node)
            if mutation_label == "metadata-timeout-untyped" and (
                "metadata-read-timeout" in raise_dump
                and named(node.exc.func, "_nonobservation_error")
            ):
                node.exc = ast.Call(
                    func=ast.Name(id="RuntimeError", ctx=ast.Load()),
                    args=[ast.Constant(value="metadata timeout")], keywords=[],
                )
                mutated += 1
            elif mutation_label == "write-failed-untyped" and (
                "snapshot_hierarchy_write_failed" in raise_dump
            ):
                node.exc = ast.Call(
                    func=ast.Name(id="RuntimeError", ctx=ast.Load()),
                    args=[ast.Name(id="hierarchy_message", ctx=ast.Load())],
                    keywords=[],
                )
                mutated += 1
        if mutated != 1:
            raise AssertionError(
                "app-view typed-exit mutation expected one site for "
                + mutation_label + ", found " + str(mutated)
            )
        ast.fix_missing_locations(mutation_tree)
        observed = contract(ast.unparse(mutation_tree))
        if "app-view-snapshot-untyped-terminal-exit" not in observed:
            raise AssertionError(
                "Untyped app-view exit escaped the menu contract: "
                + mutation_label + "; observed=" + repr(observed)
            )
    print(
        "[preflight][app-view-typed-exit] PASS live1604 bookmark "
        "metadata-timeout hierarchy-read reserve4.60 floor2.45; "
        "untyped-exit mutations=2/2",
        flush=True,
    )

    def mutate_debug_broadcast_option(option):
        mutation_tree = ast.parse(source)
        helper = _function(mutation_tree, "_debug_broadcast_args")
        returns = [
            node for node in ast.walk(helper)
            if isinstance(node, ast.Return) and isinstance(node.value, ast.Tuple)
        ]
        if len(returns) != 1:
            raise AssertionError("broadcast option mutation expected one tuple return")
        returns[0].value.elts.insert(5, ast.Constant(value=option))
        ast.fix_missing_locations(mutation_tree)
        return ast.unparse(mutation_tree)

    for invalid_option in ("-p", "--receiver-permission"):
        observed = contract(mutate_debug_broadcast_option(invalid_option))
        if "menu-debug-broadcast-invalid-options" not in observed:
            raise AssertionError(
                "Invalid dynamic broadcast option escaped the receiver contract: "
                + invalid_option + "; observed=" + repr(observed)
            )

    def remove_broadcast_helper_from_caller(caller_name):
        mutation_tree = ast.parse(source)
        caller = _function(mutation_tree, caller_name)
        calls = [
            node for node in ast.walk(caller)
            if isinstance(node, ast.Call) and named(node.func, "_debug_broadcast_args")
        ]
        if not calls:
            raise AssertionError("broadcast callsite mutation found no helper in " + caller_name)
        for call in calls:
            call.func = ast.Name(id="_debug_broadcast_args_removed", ctx=ast.Load())
        ast.fix_missing_locations(mutation_tree)
        return ast.unparse(mutation_tree)

    for caller_name in (
        "application_ui_tree_snapshot",
        "visual_application_ui_tree_snapshot",
        "request_app_navigation_snapshot",
        "set_focused_browser_input_exact",
    ):
        observed = contract(remove_broadcast_helper_from_caller(caller_name))
        expected = "menu-debug-broadcast-callsite-missing:" + caller_name
        if expected not in observed:
            raise AssertionError(
                "Removing the action+nonce broadcast helper escaped its callsite mutation: "
                + caller_name + "; observed=" + repr(observed)
            )
    def remove_warm_snapshot_builder_from_application_snapshot():
        mutation_tree = ast.parse(source)
        caller = _function(mutation_tree, "application_ui_tree_snapshot")
        calls = [
            node for node in ast.walk(caller)
            if isinstance(node, ast.Call)
            and named(node.func, "_warm_app_view_snapshot_command_args")
        ]
        if len(calls) != 1:
            raise AssertionError("warm-builder callsite mutation expected one delegated app-view path")
        calls[0].func = ast.Name(
            id="_warm_app_view_snapshot_command_args_removed", ctx=ast.Load()
        )
        ast.fix_missing_locations(mutation_tree)
        return ast.unparse(mutation_tree)

    def remove_debug_broadcast_from_warm_builder():
        mutation_tree = ast.parse(source)
        builder = _function(mutation_tree, "_warm_app_view_snapshot_command_args")
        calls = [
            node for node in ast.walk(builder)
            if isinstance(node, ast.Call) and named(node.func, "_debug_broadcast_args")
        ]
        if len(calls) != 1:
            raise AssertionError("warm-builder nested broadcast mutation expected one action+nonce call")
        calls[0].func = ast.Name(id="_debug_broadcast_args_removed", ctx=ast.Load())
        ast.fix_missing_locations(mutation_tree)
        return ast.unparse(mutation_tree)

    delegated_mutations = (
        (
            "warm-builder-caller",
            remove_warm_snapshot_builder_from_application_snapshot(),
        ),
        (
            "warm-builder-broadcast",
            remove_debug_broadcast_from_warm_builder(),
        ),
    )
    for mutation_name, mutated_source in delegated_mutations:
        observed = contract(mutated_source)
        expected = "menu-debug-broadcast-callsite-missing:application_ui_tree_snapshot"
        if expected not in observed:
            raise AssertionError(
                "Removing the delegated warm app-view broadcast escaped its callsite mutation: "
                + mutation_name + "; observed=" + repr(observed)
            )
    def mutate_warm_builder_drop_receipt_separator():
        mutation_tree = ast.parse(source)
        builder = _function(mutation_tree, "_warm_app_view_snapshot_command_args")
        assignments = [
            node for node in ast.walk(builder)
            if isinstance(node, ast.Assign)
            and len(node.targets) == 1 and named(node.targets[0], "command")
        ]
        if len(assignments) != 1:
            raise AssertionError("warm receipt-separator mutation expected one command assignment")
        assignments[0].value = ast.parse(
            r'''command = (
                " ".join(broadcast_args[1:])
                + "run-as " + package + " cat " + receipt_path
            )''',
            mode="exec",
        ).body[0].value
        ast.fix_missing_locations(mutation_tree)
        return ast.unparse(mutation_tree)

    def mutate_warm_builder_to_nested_shell():
        mutation_tree = ast.parse(source)
        builder = _function(mutation_tree, "_warm_app_view_snapshot_command_args")
        assignments = [
            node for node in ast.walk(builder)
            if isinstance(node, ast.Assign)
            and len(node.targets) == 1 and named(node.targets[0], "command")
        ]
        if len(assignments) != 1:
            raise AssertionError("warm nested-shell mutation expected one command assignment")
        assignments[0].value = ast.BinOp(
            left=ast.Constant(value="sh -c "),
            op=ast.Add(),
            right=assignments[0].value,
        )
        ast.fix_missing_locations(mutation_tree)
        return ast.unparse(mutation_tree)

    for mutation_name, mutated_source in (
        ("receipt-separator", mutate_warm_builder_drop_receipt_separator()),
        ("nested-shell", mutate_warm_builder_to_nested_shell()),
    ):
        observed = contract(mutated_source)
        expected = "menu-warm-snapshot-dispatch-receipt-reserve-not-preserved"
        if expected not in observed:
            raise AssertionError(
                "Warm dispatch/receipt contract mutation escaped: "
                + mutation_name + "; observed=" + repr(observed)
            )
    def mutate_warm_split_offset(output_name):
        mutation_tree = ast.parse(source)
        snapshot = _function(mutation_tree, "application_ui_tree_snapshot")
        assignments = [
            node for node in ast.walk(snapshot)
            if isinstance(node, ast.Assign)
            and len(node.targets) == 1 and named(node.targets[0], output_name)
            and isinstance(node.value, ast.Subscript)
            and named(node.value.value, "combined_output")
        ]
        if len(assignments) != 1:
            raise AssertionError(
                "warm " + output_name + " split mutation expected one combined stdout slice"
            )
        assignments[0].value.slice = ast.Name(
            id="separator_position", ctx=ast.Load()
        )
        ast.fix_missing_locations(mutation_tree)
        return ast.unparse(mutation_tree)

    for output_name in ("broadcast_output", "receipt_output"):
        split_mutation_result = contract(mutate_warm_split_offset(output_name))
        split_mutation_expected = (
            "menu-warm-snapshot-dispatch-receipt-reserve-not-preserved",
        )
        if split_mutation_result != split_mutation_expected:
            raise AssertionError(
                "Corrupting the combined stdout " + output_name
                + " offset escaped the warm split contract: " + repr(split_mutation_result)
            )
    print(
        "[preflight][warm-dispatch-receipt-split-mutations] PASS "
        "empty recovery outputs separated; wrong broadcast/receipt stdout offsets rejected=2/2",
        flush=True,
    )
    print(
        "[preflight][warm-dispatch-receipt-reserve-mutations] PASS "
        "separator-loss and nested-shell mutations rejected=2/2",
        flush=True,
    )
    print(
        "[preflight][menu-debug-broadcast-options] PASS invalid -p/--receiver-permission=REJECTED; "
        "production dynamic receiver callsites=4/4; app-view paths=3/3 (2 direct + 1 warm adapter); "
        "delegated warm mutations=2/2",
        flush=True,
    )

    # The destination focus proof launches a new read-only broadcast after the
    # UI snapshot. Its dispatch window must contain the measured broadcast cap
    # plus the existing owner reserve; a 1.4s cap cannot satisfy that contract.
    mutated_budget_tree = ast.parse(source)
    destination_wait = _function(mutated_budget_tree, "wait_for_menu_destination")
    budget_assignments = [
        node for node in ast.walk(destination_wait)
        if isinstance(node, ast.Assign)
        and any(named(target, "nav_budget") for target in node.targets)
    ]
    if len(budget_assignments) != 1:
        raise AssertionError("destination focus-budget mutation expected one live nav_budget assignment")
    budget_assignments[0].value = ast.parse(
        "min(1.4, nav_remaining / 2.1)", mode="eval"
    ).body
    mutated_budget_source = ast.unparse(ast.fix_missing_locations(mutated_budget_tree))
    budget_problems = contract(mutated_budget_source)
    expected_budget_problem = (
        "menu-destination-focus-budget-below-measured-broadcast-plus-owner-reserve"
    )
    if expected_budget_problem not in budget_problems:
        raise AssertionError(
            "1.4s destination focus-budget regression escaped AST mutation: "
            + repr(budget_problems)
        )
    print(
        "[preflight][menu-destination-focus-budget] PASS measured broadcast=1,800ms "
        "+ owner reserve=550ms; nav_remaining/2.1 remains the outer cap; "
        "1.4s regression rejected",
        flush=True,
    )

    for label, mode in (("remove-helper-import", "remove"), ("rename-helper-import-alias", "rename")):
        observed = contract(mutate_stagnation_import(source, mode))
        expected = "menu-unknown-stagnation-helper-not-imported"
        if not any(reason.startswith(expected) for reason in observed):
            raise AssertionError(label + " escaped the menu helper binding contract; observed=" + repr(observed))

    run_menu_snapshot_handoff_fixtures(source)
    print(
        "[menu-embedded-mutations] PASS AST-mutations="
        + str(len(mutations)) + "/32 compound-dispatch=500ms; "
        "same-nonce-receipt-read<=200ms; progress+result-reserve=3.70s; split-offset-mutations=2/2",
        flush=True,
    )
    return len(mutations)


def run_live_scroll_menu_target_fixture(source: str) -> None:
    """Execute the real scroll_menu_until_visible function with a measured, visible target."""
    tree = ast.parse(source)
    stamp_function = _function(tree, "_stamp_menu_snapshot_timing")
    function = _function(tree, "scroll_menu_until_visible")
    root = ET.fromstring("<hierarchy><node text='Cài đặt' /></hierarchy>")
    root.attrib["snapshot-request-id"] = "nqv-view-scroll-fixture"

    class FakeScrollView:
        attrib = {"bounds": "[40,100][1040,2120]"}

    class FakeOutput:
        def __truediv__(self, name):
            self.name = name
            return self

        def write_text(self, *args, **kwargs):
            self.payload = args[0] if args else ""

    class FakeTracker:
        pass

    scroll_view = FakeScrollView()
    output = FakeOutput()
    wait_calls = []
    tree_calls = []
    progress_calls = []

    def wait_stub(
        initial_root,
        target,
        absolute_deadline,
        tracker=None,
        observation_deadline=None,
        expected_state=None,
        initial_error=None,
        menu_retry_state=None,
        seen_request_ids=None,
        previous_snapshot_root=None,
    ):
        wait_calls.append({
            "initial_root": initial_root,
            "target": target,
            "absolute_deadline": absolute_deadline,
            "observation_deadline": observation_deadline,
            "expected_state": expected_state,
            "menu_retry_state": menu_retry_state,
            "seen_request_ids": seen_request_ids,
            "previous_snapshot_root": previous_snapshot_root,
        })
        observed = ui_tree_stub(
            observation_chain_item=target,
            observation_deadline=observation_deadline,
            previous_snapshot_root=previous_snapshot_root,
            seen_request_ids=seen_request_ids,
            defer_start_stall_retry=observation_deadline is not None,
            menu_retry_state=menu_retry_state,
        )
        if seen_request_ids is not None:
            seen_request_ids.add(observed.attrib["snapshot-request-id"])
        namespace["_stamp_menu_snapshot_timing"](
            observed, time.monotonic(), int(time.time() * 1000), time.monotonic()
        )
        observed.attrib["snapshot-observed-at-monotonic"] = repr(time.monotonic())
        return "open", observed, []

    def ui_tree_stub(
        attempts=10,
        command_timeout=14.0,
        collect_failure=True,
        require_web_dom=False,
        app_owned_timeout=None,
        observation_chain_item=None,
        observation_deadline=None,
        previous_snapshot_root=None,
        seen_request_ids=None,
        defer_start_stall_retry=False,
        menu_retry_state=None,
        final_sample_dispatch=False,
        menu_closed_samples_needed=0,
        total_budget_seconds=None,
    ):
        if defer_start_stall_retry and observation_deadline is None:
            raise AssertionError("scroll fixture enabled deferred HWUI retry without an observation deadline")
        if type(defer_start_stall_retry) is not bool:
            raise AssertionError("scroll fixture defer_start_stall_retry must be an explicit bool")
        tree_calls.append({
            "observation_chain_item": observation_chain_item,
            "observation_deadline": observation_deadline,
            "previous_snapshot_root": previous_snapshot_root,
            "seen_request_ids": seen_request_ids,
            "defer_start_stall_retry": defer_start_stall_retry,
            "menu_retry_state": menu_retry_state,
        })
        return root

    assert_ui_tree_fixture_double_matches_live(
        source, ui_tree_stub, "live-scroll-menu-target"
    )
    namespace = embedded_fixture_import_bindings(tree, [stamp_function, function])
    namespace.update({
        "re": re,
        "time": time,
        "ET": ET,
        "MenuStateObservationTracker": FakeTracker,
        "_new_menu_fresh_nonce_retry_state": lambda deadline: {
            "fresh_nonce_retry_count": 0,
            "retry_kind": None,
            "failed_request_id": None,
            "absolute_deadline": deadline,
        },
        "_verified_app_owned_snapshot_identity": lambda observed_root: None,
        "_menu_state_absolute_deadline": lambda: 123.0,
        "ui_tree": ui_tree_stub,
        "wait_for_menu_observation_until_decisive": wait_stub,
        "_menu_scroll_view": lambda observed_root, target: scroll_view,
        "parse_wm_size": lambda value: (1080, 2400),
        "adb": lambda *args: "",
        "_accessibility_safe_edge_px": lambda: 24,
        "_menu_action_accessibility_labels": lambda label, exact_only=True: ("Cài đặt",),
        "_menu_action_center_in_viewport": lambda *args, **kwargs: (500, 900),
        "ui_text": lambda observed_root: "Cài đặt",
        "record_ui_observation_progress": progress_calls.append,
        "out": output,
    })
    # Compile the live scroller and stamp helper. The waiter stub deliberately
    # calls the live-signature ui_tree double with the exact same retry state.
    module = ast.Module(body=[stamp_function, function], type_ignores=[])
    ast.fix_missing_locations(module)
    exec(compile(module, "<live-scroll-menu-target-fixture>", "exec"), namespace, namespace)
    actual = namespace["scroll_menu_until_visible"](
        "Cài đặt", max_swipes=2, exact_only=True, return_observation=True
    )
    expected = ((500, 900), root)
    if actual != expected or len(wait_calls) != 1:
        raise AssertionError(
            "live scroll menu target fixture mismatch; actual=" + repr(actual)
            + "; expected=(fresh exact Cài đặt target, original root)"
            + "; waitCalls=" + repr(wait_calls)
        )
    required_timing_attributes = {
        "menu-snapshot-started-monotonic",
        "menu-snapshot-completed-monotonic",
        "menu-snapshot-duration-ms",
        "menu-snapshot-started-unix-ms",
        "menu-snapshot-completed-unix-ms",
        "snapshot-request-id",
        "snapshot-observed-at-monotonic",
    }
    if not required_timing_attributes.issubset(root.attrib):
        raise AssertionError(
            "live timing stamper did not annotate the exact snapshot root: "
            + repr(root.attrib)
        )
    if (
        wait_calls[0]["initial_root"] is not None
        or wait_calls[0]["target"] != "Cài đặt"
        or wait_calls[0]["absolute_deadline"] != 123.0
        or wait_calls[0]["observation_deadline"] != 123.0
        or wait_calls[0]["expected_state"] != "open"
        or wait_calls[0]["previous_snapshot_root"] is not None
        or wait_calls[0]["menu_retry_state"] is not tree_calls[0]["menu_retry_state"]
        or wait_calls[0]["seen_request_ids"] is not tree_calls[0]["seen_request_ids"]
        or tree_calls != [{
            "observation_chain_item": "Cài đặt",
            "observation_deadline": 123.0,
            "previous_snapshot_root": None,
            "seen_request_ids": wait_calls[0]["seen_request_ids"],
            "defer_start_stall_retry": True,
            "menu_retry_state": wait_calls[0]["menu_retry_state"],
        }]
        or wait_calls[0]["menu_retry_state"]["absolute_deadline"] != 123.0
        or wait_calls[0]["seen_request_ids"] != {"nqv-view-scroll-fixture"}
        or progress_calls != ["menu-target-visible:Cài đặt"]
    ):
        raise AssertionError(
            "live scroll menu target binding changed; actual=" + repr(wait_calls)
            + "; progress=" + repr(progress_calls)
        )
    print(
        "[preflight][menu-scroll-live-call-fixture] actual=waiter-owned first snapshot; "
        "ui_tree/waiter share one retry-state object+nonce ledger; original deadline=123.0 result=PASS",
        flush=True,
    )





def menu_action_accessibility_target_violations(source: str) -> tuple[str, ...]:
    """Validate accessibility aliases structurally, independent of Python formatting."""
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        return ("menu-action-accessibility-source-syntax:" + str(error),)

    def member(name: str):
        matches = [
            node for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name
        ]
        return matches[0] if len(matches) == 1 else None

    def call_name(node: ast.AST, name: str) -> bool:
        return isinstance(node, ast.Call) and named(node.func, name)

    def name_call(node: ast.AST, owner: str, method: str) -> bool:
        return (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == method
            and named(node.func.value, owner)
            and not node.args and not node.keywords
        )

    def has_length_guard(node: ast.AST, variable: str, expected: int) -> bool:
        return any(
            isinstance(item, ast.Compare)
            and call_name(item.left, "len")
            and len(item.left.args) == 1 and named(item.left.args[0], variable)
            and len(item.ops) == 1 and isinstance(item.ops[0], ast.NotEq)
            and len(item.comparators) == 1
            and isinstance(item.comparators[0], ast.Constant)
            and item.comparators[0].value == expected
            for item in ast.walk(node)
        )

    aliases = member("_menu_action_accessibility_labels")
    resolver = member("_menu_action_center_in_viewport")
    scroller = member("scroll_menu_until_visible")
    if aliases is None or resolver is None or scroller is None:
        return ("menu-action-accessibility-helper-missing-or-ambiguous",)

    alias_args = [arg.arg for arg in aliases.args.posonlyargs + aliases.args.args]
    if alias_args != ["label", "exact_only"]:
        return ("menu-action-accessibility-helper-signature",)

    canonical_assignments = [
        node for node in ast.walk(aliases)
        if isinstance(node, ast.Assign)
        and any(named(target, "dispatch_label") for target in node.targets)
        and call_name(node.value, "menu_destination_dispatch_label")
        and len(node.value.args) == 1
        and named(node.value.args[0], "label")
    ]
    canonical_returns = [
        node for node in ast.walk(aliases)
        if isinstance(node, ast.Return)
        and isinstance(node.value, ast.Tuple)
        and len(node.value.elts) == 1
        and named(node.value.elts[0], "dispatch_label")
    ]
    if len(canonical_assignments) != 1 or len(canonical_returns) != 1:
        return ("menu-action-accessibility-alias-not-normalized",)

    dynamic_maps = [
        node.value for node in ast.walk(aliases)
        if isinstance(node, ast.Assign)
        and any(named(target, "dynamic_status_labels") for target in node.targets)
        and isinstance(node.value, ast.Dict)
    ]
    expected_dynamic = {
        "chặn quảng cáo": ("chặn quảng cáo đang bật", "chặn quảng cáo đang tắt"),
        "chặn theo dõi": ("chặn theo dõi đang bật", "chặn theo dõi đang tắt"),
    }
    actual_dynamic = {}
    if len(dynamic_maps) == 1:
        for key, value in zip(dynamic_maps[0].keys, dynamic_maps[0].values):
            if (
                isinstance(key, ast.Constant) and isinstance(key.value, str)
                and isinstance(value, ast.Tuple)
                and all(isinstance(item, ast.Constant) and isinstance(item.value, str) for item in value.elts)
            ):
                actual_dynamic[key.value] = tuple(item.value for item in value.elts)
    dynamic_dispatch_calls = [
        node for node in ast.walk(aliases)
        if isinstance(node, ast.Call)
        and named(node.func, "menu_destination_dispatch_label")
        and len(node.args) == 1 and named(node.args[0], "action_label")
    ]
    if (
        len(dynamic_maps) != 1
        or actual_dynamic != expected_dynamic
        or len(dynamic_dispatch_calls) != 1
        or not has_length_guard(aliases, "accessibility_labels", 2)
    ):
        return ("menu-action-accessibility-dynamic-status-variants-missing",)

    resolver_alias_calls = [
        node for node in ast.walk(resolver)
        if isinstance(node, ast.Call) and named(node.func, "_menu_action_accessibility_labels")
    ]
    if (
        len(resolver_alias_calls) != 1
        or len(resolver_alias_calls[0].args) != 1
        or not named(resolver_alias_calls[0].args[0], "label")
        or not any(
            keyword.arg == "exact_only" and named(keyword.value, "exact_only")
            for keyword in resolver_alias_calls[0].keywords
        )
    ):
        return ("menu-action-accessibility-mode-not-forwarded",)

    exact_membership = [
        node for node in ast.walk(resolver)
        if isinstance(node, ast.Compare)
        and name_call(node.left, "accessibility_label", "casefold")
        and len(node.ops) == 1 and isinstance(node.ops[0], ast.In)
        and len(node.comparators) == 1 and named(node.comparators[0], "labels")
    ]
    target_calls = [
        node for node in ast.walk(resolver)
        if isinstance(node, ast.Call) and named(node.func, "menu_action_target_center")
    ]
    target_call_is_exact = (
        len(target_calls) == 1
        and [arg.id for arg in target_calls[0].args if isinstance(arg, ast.Name)]
            == ["candidates", "accessibility_label", "viewport_bounds", "screen_size", "safe_inset"]
        and len(target_calls[0].args) == 5
        and not target_calls[0].keywords
    )
    resolved_ambiguity_guard = any(
        isinstance(node, ast.Compare)
        and call_name(node.left, "len")
        and len(node.left.args) == 1 and named(node.left.args[0], "resolved")
        and len(node.ops) == 1 and isinstance(node.ops[0], ast.Gt)
        and len(node.comparators) == 1
        and isinstance(node.comparators[0], ast.Constant)
        and node.comparators[0].value == 1
        for node in ast.walk(resolver)
    )
    if len(exact_membership) != 1 or not target_call_is_exact or not resolved_ambiguity_guard:
        return ("menu-action-accessibility-exact-match-missing",)

    fuzzy_memberships = [
        node for node in ast.walk(resolver)
        if isinstance(node, ast.Compare)
        and any(isinstance(op, ast.In) for op in node.ops)
        and any(named(child, "wanted") for child in ast.walk(node))
    ]
    if fuzzy_memberships or any(
        isinstance(node, ast.Name) and node.id == "wanted" for node in ast.walk(resolver)
    ):
        return ("menu-action-accessibility-raw-visible-label-match",)

    scroll_calls = [
        node for node in ast.walk(scroller)
        if isinstance(node, ast.Call) and named(node.func, "_menu_action_center_in_viewport")
    ]
    forwarded_scroll_calls = [
        call for call in scroll_calls
        if any(keyword.arg == "exact_only" and named(keyword.value, "exact_only") for keyword in call.keywords)
    ]
    alias_lookup_calls = [
        node for node in ast.walk(scroller)
        if isinstance(node, ast.Call) and named(node.func, "_menu_action_accessibility_labels")
        and len(node.args) == 1 and named(node.args[0], "needle")
        and any(keyword.arg == "exact_only" and named(keyword.value, "exact_only") for keyword in node.keywords)
    ]
    blanket_rejections = [
        node for node in ast.walk(scroller)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not) and named(node.operand, "exact_only")
    ]
    if (
        len(scroll_calls) != 2 or len(forwarded_scroll_calls) != 2
        or len(alias_lookup_calls) != 1 or blanket_rejections
    ):
        return ("menu-action-accessibility-dynamic-mode-not-forwarded",)

    return ()


def run_menu_action_accessibility_target_mutations(source: str) -> None:
    """Reject raw visible labels, fuzzy matches, and loss of exact status-mode forwarding."""
    baseline = menu_action_accessibility_target_violations(source)
    if baseline:
        raise AssertionError("Live menu action accessibility resolver is incomplete: " + repr(baseline))

    def mutate_member(function_name: str, before: str, after: str, label: str) -> str:
        tree = ast.parse(source)
        function = _function(tree, function_name)
        lines = source.splitlines(keepends=True)
        offsets = [0]
        for line in lines:
            offsets.append(offsets[-1] + len(line))
        member_start = offsets[function.lineno - 1]
        member_end = offsets[function.end_lineno]
        member_source = source[member_start:member_end]
        count = member_source.count(before)
        if count != 1:
            raise AssertionError(
                label + " mutation expected one in-scope " + function_name
                + " anchor, found " + str(count)
            )
        changed_member = member_source.replace(before, after, 1)
        if changed_member == member_source:
            raise AssertionError(label + " mutation did not change its selected live helper")
        return source[:member_start] + changed_member + source[member_end:]

    cases = (
        (
            "_menu_action_accessibility_labels",
            "dispatch_label = menu_destination_dispatch_label(label)",
            "dispatch_label = label",
            "menu-action-accessibility-alias-not-normalized",
            "remove-canonical-dispatch-label",
        ),
        (
            "_menu_action_center_in_viewport",
            "if accessibility_label.casefold() in labels:",
            'if accessibility_label.casefold() in " ".join(labels):',
            "menu-action-accessibility-exact-match-missing",
            "replace-exact-set-membership-with-substring-match",
        ),
        (
            "_menu_action_center_in_viewport",
            "_menu_action_accessibility_labels(label, exact_only=exact_only)",
            "_menu_action_accessibility_labels(label, exact_only=True)",
            "menu-action-accessibility-mode-not-forwarded",
            "force-exact-mode-in-resolver",
        ),
        (
            "_menu_action_accessibility_labels",
            '"chặn theo dõi": ("chặn theo dõi đang bật", "chặn theo dõi đang tắt")',
            '"chặn theo dõi": ("chặn theo dõi đang bật",)',
            "menu-action-accessibility-dynamic-status-variants-missing",
            "drop-tracker-off-accessibility-name",
        ),
    )
    for function_name, before, after, expected, label in cases:
        mutated = mutate_member(function_name, before, after, label)
        observed = menu_action_accessibility_target_violations(mutated)
        if observed != (expected,):
            raise AssertionError(
                label + " escaped or returned wrong diagnostic; expected="
                + repr((expected,)) + "; observed=" + repr(observed)
            )
    print(
        "[preflight][menu-action-accessibility-mutations] PASS AST-scoped exact-alias, no-fuzzy-match, "
        "exactOnly-forwarding and both protection-state variants; mutations=4/4",
        flush=True,
    )


def run_menu_action_accessibility_target_fixtures(source: str) -> None:
    """Execute the exact label resolver against live-style clickable parent rows."""
    tree = ast.parse(source)
    helper = _function(tree, "_menu_action_accessibility_labels")
    resolver = _function(tree, "_menu_action_center_in_viewport")

    class FakeOutput:
        def __truediv__(self, name):
            self.name = name
            return self

        def write_text(self, *args, **kwargs):
            self.payload = args[0] if args else ""

    def scoped_nodes(root, scroll_view):
        window_root_id = scroll_view.attrib.get("window-root-instance-id", "")
        if window_root_id:
            return [
                node for node in root.iter("node")
                if node.attrib.get("window-root-instance-id", "") == window_root_id
            ]
        descendants = list(scroll_view.iter("node"))
        return descendants if len(descendants) > 1 else list(root.iter("node"))

    namespace = embedded_fixture_import_bindings(tree, [helper, resolver])
    namespace.update({
        "json": json,
        "menu_destination_dispatch_label": menu_destination_dispatch_label,
        "_menu_scroll_scoped_nodes": scoped_nodes,
        "menu_action_target_center": menu_action_target_center,
        "re": re,
        "out": FakeOutput(),
    })
    module = ast.Module(body=[helper, resolver], type_ignores=[])
    ast.fix_missing_locations(module)
    exec(compile(module, "<menu-action-accessibility-fixture>", "exec"), namespace, namespace)
    labels = namespace["_menu_action_accessibility_labels"]
    center = namespace["_menu_action_center_in_viewport"]

    expected_aliases = (
        ("Tab mới", ("Tạo tab mới",)),
        ("Thêm dấu trang", ("Thêm dấu trang. Thêm hoặc bỏ dấu trang cho trang hiện tại",)),
        ("Chế độ đọc", ("Bật hoặc tắt chế độ đọc",)),
        ("Chia sẻ liên kết", ("Chia sẻ liên kết trang hiện tại",)),
        ("Tải lại trang", ("Tải lại trang hiện tại",)),
        ("Cài đặt NQV", ("Cài đặt",)),
        ("Mở cửa sổ ẩn danh", ("Mở cửa sổ ẩn danh",)),
    )
    for visible_label, expected_accessibility_labels in expected_aliases:
        actual = labels(visible_label)
        if actual != expected_accessibility_labels:
            raise AssertionError(
                "visible/accessibility alias mismatch for " + repr(visible_label)
                + "; actual=" + repr(actual) + "; expected=" + repr(expected_accessibility_labels)
            )
    if labels("Chặn quảng cáo", exact_only=False) != (
        "Chặn quảng cáo Đang bật", "Chặn quảng cáo Đang tắt",
    ):
        raise AssertionError("AdBlock dynamic status did not resolve to its two exact accessible names")
    if labels("Chặn theo dõi", exact_only=False) != (
        "Chặn theo dõi Đang bật", "Chặn theo dõi Đang tắt",
    ):
        raise AssertionError("Tracker dynamic status did not resolve to its two exact accessible names")

    viewport = (38, 100, 1042, 1100)
    screen = (1080, 2400)
    safe_inset = 24

    def row_root(accessibility_label: str, visible_text: str):
        return ET.fromstring(
            '<hierarchy><node class="android.widget.ScrollView" '
            'content-desc="Danh sách thao tác trong menu" window-root-instance-id="77" '
            'bounds="[38,100][1042,1100]">'
            '<node class="android.widget.LinearLayout" clickable="true" visible-to-user="true" '
            'content-desc="' + accessibility_label + '" bounds="[150,420][1000,480]" '
            'window-root-instance-id="77">'
            '<node class="android.widget.TextView" text="' + visible_text + '" clickable="false" '
            'visible-to-user="true" bounds="[220,420][700,480]" window-root-instance-id="77" />'
            '</node></node></hierarchy>'
        )

    tab_root = row_root("Tạo tab mới", "Tab mới")
    tab_scroll = tab_root.find(".//node[@class='android.widget.ScrollView']")
    tab_point = center(tab_root, tab_scroll, "Tab mới", viewport, screen, safe_inset)
    if tab_point != (575, 450):
        raise AssertionError(
            "exact visual label Tab mới did not resolve its clickable contentDescription parent: "
            + repr(tab_point)
        )

    bookmark_desc = "Thêm dấu trang. Thêm hoặc bỏ dấu trang cho trang hiện tại"
    bookmark_root = row_root(bookmark_desc, "Thêm dấu trang")
    bookmark_scroll = bookmark_root.find(".//node[@class='android.widget.ScrollView']")
    bookmark_point = center(
        bookmark_root, bookmark_scroll, "Thêm dấu trang", viewport, screen, safe_inset
    )
    if bookmark_point != (575, 450):
        raise AssertionError("extended bookmark contentDescription did not resolve its exact parent row")

    ad_root = row_root("Chặn quảng cáo Đang bật", "Chặn quảng cáo")
    ad_scroll = ad_root.find(".//node[@class='android.widget.ScrollView']")
    ad_point = center(
        ad_root, ad_scroll, "Chặn quảng cáo", viewport, screen, safe_inset, exact_only=False
    )
    if ad_point != (575, 450):
        raise AssertionError("exact dynamic AdBlock status did not resolve its visible action")

    ambiguous_root = ET.fromstring(
        '<hierarchy><node class="android.widget.ScrollView" '
        'window-root-instance-id="77" bounds="[38,100][1042,1100]">'
        '<node class="android.widget.LinearLayout" clickable="true" visible-to-user="true" '
        'content-desc="Chặn quảng cáo Đang bật" bounds="[150,420][1000,480]" window-root-instance-id="77" />'
        '<node class="android.widget.LinearLayout" clickable="true" visible-to-user="true" '
        'content-desc="Chặn quảng cáo Đang tắt" bounds="[150,500][1000,560]" window-root-instance-id="77" />'
        '</node></hierarchy>'
    )
    ambiguous_scroll = ambiguous_root.find(".//node[@class='android.widget.ScrollView']")
    try:
        center(
            ambiguous_root, ambiguous_scroll, "Chặn quảng cáo", viewport, screen,
            safe_inset, exact_only=False,
        )
    except RuntimeError as error:
        if "more than one visible action" not in str(error):
            raise AssertionError("ambiguous status fixture rejected for the wrong reason: " + str(error)) from error
    else:
        raise AssertionError("both dynamic status descriptions visible at once were silently accepted")

    try:
        labels("unregistered menu label")
    except ValueError as error:
        if "no exact accessibility label" not in str(error):
            raise AssertionError("unregistered menu action rejected for the wrong reason: " + str(error)) from error
    else:
        raise AssertionError("unregistered menu action was accepted without a dispatch label")

    print(
        "[preflight][menu-action-accessibility-fixtures] PASS visible-label/contentDescription aliases; "
        "exact Tab mới and extended bookmark rows; dynamic ON/OFF status; ambiguous status fails closed",
        flush=True,
    )

def menu_scroll_reason_binding_violations(
    harness_source: str,
    policy_source: str,
) -> tuple[str, ...]:
    """Require every literal harness diagnostic key to exist in the shared policy registry."""
    try:
        harness_tree = ast.parse(harness_source)
        policy_tree = ast.parse(policy_source)
    except SyntaxError as error:
        return ("menu-scroll-reason-source-syntax:" + str(error),)

    registries = [
        node.value for node in policy_tree.body
        if isinstance(node, ast.Assign)
        and any(named(target, "MENU_SCROLL_CONTRACT_REASONS") for target in node.targets)
        and isinstance(node.value, ast.Dict)
    ]
    if len(registries) != 1:
        return ("menu-scroll-reason-registry-not-unique",)
    registry = registries[0]
    keys = [
        key.value for key in registry.keys
        if isinstance(key, ast.Constant) and isinstance(key.value, str)
    ]
    if len(keys) != len(registry.keys):
        return ("menu-scroll-reason-registry-has-nonliteral-key",)
    if len(keys) != len(set(keys)):
        return ("menu-scroll-reason-registry-has-duplicate-key",)

    registered = set(keys)
    violations = []
    for call in ast.walk(harness_tree):
        if not isinstance(call, ast.Call) or not named(call.func, "menu_scroll_contract_reason"):
            continue
        if (
            len(call.args) != 1
            or not isinstance(call.args[0], ast.Constant)
            or not isinstance(call.args[0].value, str)
        ):
            violations.append("menu-scroll-reason-call-must-use-one-literal-key")
            continue
        key = call.args[0].value
        if key not in registered:
            violations.append("menu-scroll-reason-unregistered:" + key)
    return tuple(sorted(set(violations)))


def run_menu_scroll_reason_binding_mutations(
    harness_source: str,
    policy_source: str,
) -> None:
    baseline = menu_scroll_reason_binding_violations(harness_source, policy_source)
    if baseline:
        raise AssertionError("Live menu-scroll diagnostic keys are not registered: " + repr(baseline))

    typo = "tap_single_point_dismiss_and_destination"
    correct = 'menu_scroll_contract_reason("tap_single_point_and_dismiss")'
    mutated_harness = harness_source.replace(
        correct,
        'menu_scroll_contract_reason("' + typo + '")',
        1,
    )
    expected = ("menu-scroll-reason-unregistered:" + typo,)
    if (
        mutated_harness == harness_source
        or menu_scroll_reason_binding_violations(mutated_harness, policy_source) != expected
    ):
        raise AssertionError("A stale/unregistered menu action diagnostic key escaped its exact-reason mutation")

    policy_tree = ast.parse(policy_source)
    registries = [
        node.value for node in policy_tree.body
        if isinstance(node, ast.Assign)
        and any(named(target, "MENU_SCROLL_CONTRACT_REASONS") for target in node.targets)
        and isinstance(node.value, ast.Dict)
    ]
    if len(registries) != 1:
        raise AssertionError("Menu-scroll reason registry mutation could not isolate one live mapping")
    removed_registry = ast.parse(policy_source)
    removed_nodes = [
        node for node in removed_registry.body
        if isinstance(node, ast.Assign)
        and any(named(target, "MENU_SCROLL_CONTRACT_REASONS") for target in node.targets)
        and isinstance(node.value, ast.Dict)
    ]
    retained = [
        (key, value)
        for key, value in zip(removed_nodes[0].value.keys, removed_nodes[0].value.values)
        if not (isinstance(key, ast.Constant) and key.value == "tap_single_point_and_dismiss")
    ]
    if len(retained) != len(registries[0].keys) - 1:
        raise AssertionError("Could not remove exactly the registered single-point dismissal reason")
    removed_nodes[0].value.keys = [item[0] for item in retained]
    removed_nodes[0].value.values = [item[1] for item in retained]
    mutated_policy = ast.unparse(removed_registry)
    if menu_scroll_reason_binding_violations(harness_source, mutated_policy) != (
        "menu-scroll-reason-unregistered:tap_single_point_and_dismiss",
    ):
        raise AssertionError("Removing a required menu-scroll diagnostic reason escaped mutation")

    new_reason_typo = "tap_destination_snapshot_retun"
    new_reason_call = 'menu_scroll_contract_reason("tap_destination_snapshot_return")'
    mutated_new_reason_harness = harness_source.replace(
        new_reason_call,
        'menu_scroll_contract_reason("' + new_reason_typo + '")',
        1,
    )
    if (
        mutated_new_reason_harness == harness_source
        or menu_scroll_reason_binding_violations(mutated_new_reason_harness, policy_source)
        != ("menu-scroll-reason-unregistered:" + new_reason_typo,)
    ):
        raise AssertionError("The verified-destination return reason escaped its stale-key mutation")

    removed_new_reason_registry = ast.parse(policy_source)
    new_reason_nodes = [
        node for node in removed_new_reason_registry.body
        if isinstance(node, ast.Assign)
        and any(named(target, "MENU_SCROLL_CONTRACT_REASONS") for target in node.targets)
        and isinstance(node.value, ast.Dict)
    ]
    if len(new_reason_nodes) != 1:
        raise AssertionError("Verified-destination reason mutation could not isolate one registry")
    new_reason_retained = [
        (key, value)
        for key, value in zip(new_reason_nodes[0].value.keys, new_reason_nodes[0].value.values)
        if not (isinstance(key, ast.Constant) and key.value == "tap_destination_snapshot_return")
    ]
    if len(new_reason_retained) != len(new_reason_nodes[0].value.keys) - 1:
        raise AssertionError("Could not remove exactly the verified-destination return reason")
    new_reason_nodes[0].value.keys = [item[0] for item in new_reason_retained]
    new_reason_nodes[0].value.values = [item[1] for item in new_reason_retained]
    if menu_scroll_reason_binding_violations(
        harness_source, ast.unparse(removed_new_reason_registry)
    ) != ("menu-scroll-reason-unregistered:tap_destination_snapshot_return",):
        raise AssertionError("Removing the verified-destination return reason escaped mutation")

    print(
        "[preflight][menu-scroll-reason-bindings] PASS all live literal callsites registered; "
        "stale-key and missing-registry-key mutations rejected=4/4",
        flush=True,
    )


def menu_action_route_acceptance_helper_violations(source: str) -> tuple[str, ...]:
    """Keep the executable menu-route acceptance helper aligned with fresh dispatch IDs and function scope."""
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        return ("menu-action-route-helper-syntax:" + str(error),)
    helpers = [
        node for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == "require_menu_action_route_contract"
    ]
    if len(helpers) != 1:
        return ("menu-action-route-helper-not-unique",)
    helper = helpers[0]
    nodes = list(ast.walk(helper))

    def exact_expression(node: ast.AST, expression: str) -> bool:
        expected = ast.parse(expression, mode="eval").body
        return ast.dump(node, include_attributes=False) == ast.dump(expected, include_attributes=False)

    # The runtime checker receives the extracted tap_menu_action member. Its
    # tree.body therefore owns the one production function; route assertions
    # must bind to that function body, not the enclosing checker module.
    tap_function_selection_condition = (
        "isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) "
        "and node.name == 'tap_menu_action'"
    )
    tap_function_bindings = [
        node for node in nodes
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and named(node.targets[0], "tap_functions")
        and isinstance(node.value, ast.ListComp)
        and len(node.value.generators) == 1
        and named(node.value.generators[0].target, "node")
        and exact_expression(node.value.generators[0].iter, "tree.body")
        and len(node.value.generators[0].ifs) == 1
        and exact_expression(
            node.value.generators[0].ifs[0], tap_function_selection_condition
        )
    ]
    tap_function_count_guards = [
        node for node in nodes
        if isinstance(node, ast.Compare)
        and isinstance(node.left, ast.Call)
        and named(node.left.func, "len")
        and len(node.left.args) == 1
        and named(node.left.args[0], "tap_functions")
        and len(node.ops) == 1 and isinstance(node.ops[0], ast.NotEq)
        and len(node.comparators) == 1
        and isinstance(node.comparators[0], ast.Constant)
        and node.comparators[0].value == 1
    ]
    tap_function_body_bindings = [
        node for node in nodes
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and named(node.targets[0], "tap_function_body")
        and exact_expression(node.value, "tap_functions[0].body")
    ]
    tap_function_node_walks = [
        node for node in nodes
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and named(node.targets[0], "tap_function_nodes")
        and isinstance(node.value, ast.ListComp)
        and len(node.value.generators) == 2
        and named(node.value.generators[0].target, "statement")
        and exact_expression(node.value.generators[0].iter, "tap_function_body")
        and not node.value.generators[0].ifs
        and named(node.value.generators[1].target, "node")
        and exact_expression(node.value.generators[1].iter, "ast.walk(statement)")
        and not node.value.generators[1].ifs
    ]

    destination_arity = [
        node for node in nodes
        if isinstance(node, ast.Compare)
        and isinstance(node.left, ast.Call)
        and named(node.left.func, "len")
        and len(node.left.args) == 1
        and exact_expression(node.left.args[0], "destination_calls[0].args")
        and len(node.ops) == 1 and isinstance(node.ops[0], ast.NotEq)
        and len(node.comparators) == 1 and isinstance(node.comparators[0], ast.Constant)
        and node.comparators[0].value == 3
    ]
    destination_result_filter_expressions = (
        "isinstance(node, ast.Assign)",
        "len(node.targets) == 1",
        "isinstance(node.targets[0], ast.Name)",
        "node.targets[0].id == 'destination_root'",
        "node.value is destination_calls[0]",
    )
    destination_result_filter_dumps = {
        ast.dump(ast.parse(expression, mode="eval").body, include_attributes=False)
        for expression in destination_result_filter_expressions
    }
    destination_result_assignments = [
        node for node in nodes
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and named(node.targets[0], "destination_result_assignments")
        and isinstance(node.value, ast.ListComp)
        and len(node.value.generators) == 1
        and named(node.value.generators[0].target, "node")
        and exact_expression(node.value.generators[0].iter, "tap_function_body")
        and len(node.value.generators[0].ifs) == 1
        and isinstance(node.value.generators[0].ifs[0], ast.BoolOp)
        and isinstance(node.value.generators[0].ifs[0].op, ast.And)
        and len(node.value.generators[0].ifs[0].values) == len(destination_result_filter_dumps)
        and {
            ast.dump(condition, include_attributes=False)
            for condition in node.value.generators[0].ifs[0].values
        } == destination_result_filter_dumps
    ]
    destination_return_filter_expressions = (
        "isinstance(node, ast.Return)",
        "isinstance(node.value, ast.Name)",
        "node.value.id == 'destination_root'",
    )
    destination_return_filter_dumps = {
        ast.dump(ast.parse(expression, mode="eval").body, include_attributes=False)
        for expression in destination_return_filter_expressions
    }
    destination_return_statements = [
        node for node in nodes
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and named(node.targets[0], "destination_return_statements")
        and isinstance(node.value, ast.ListComp)
        and len(node.value.generators) == 1
        and named(node.value.generators[0].target, "node")
        and exact_expression(node.value.generators[0].iter, "tap_function_body")
        and len(node.value.generators[0].ifs) == 1
        and isinstance(node.value.generators[0].ifs[0], ast.BoolOp)
        and isinstance(node.value.generators[0].ifs[0].op, ast.And)
        and len(node.value.generators[0].ifs[0].values) == len(destination_return_filter_dumps)
        and {
            ast.dump(condition, include_attributes=False)
            for condition in node.value.generators[0].ifs[0].values
        } == destination_return_filter_dumps
    ]
    destination_baseline = [
        node for node in nodes
        if isinstance(node, ast.Compare)
        and exact_expression(node.left, "destination_calls[0].args[2].id")
        and len(node.ops) == 1 and isinstance(node.ops[0], ast.NotEq)
        and len(node.comparators) == 1 and isinstance(node.comparators[0], ast.Constant)
        and node.comparators[0].value == "baseline_dispatch_id"
    ]
    baseline_assignment_filter_expressions = (
        "isinstance(node, ast.Assign)",
        "len(node.targets) == 1",
        "isinstance(node.targets[0], ast.Name)",
        "node.targets[0].id == 'baseline_dispatch_id'",
        "isinstance(node.value, ast.Call)",
        "isinstance(node.value.func, ast.Name)",
        "node.value.func.id == 'latest_menu_action_dispatch_id'",
        "len(node.value.args) == 2",
        "isinstance(node.value.args[0], ast.Name)",
        "node.value.args[0].id == 'label'",
        "isinstance(node.value.args[1], ast.Name)",
        "node.value.args[1].id == 'destination_deadline'",
    )
    baseline_assignment_filter_dumps = {
        ast.dump(ast.parse(expression, mode="eval").body, include_attributes=False)
        for expression in baseline_assignment_filter_expressions
    }
    baseline_assignments = [
        node for node in nodes
        if isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and named(node.targets[0], "baseline_assignments")
        and isinstance(node.value, ast.ListComp)
        and len(node.value.generators) == 1
        and named(node.value.generators[0].target, "node")
        and exact_expression(node.value.generators[0].iter, "tap_function_body")
        and len(node.value.generators[0].ifs) == 1
        and isinstance(node.value.generators[0].ifs[0], ast.BoolOp)
        and isinstance(node.value.generators[0].ifs[0].op, ast.And)
        and len(node.value.generators[0].ifs[0].values) == len(baseline_assignment_filter_dumps)
        and {
            ast.dump(condition, include_attributes=False)
            for condition in node.value.generators[0].ifs[0].values
        } == baseline_assignment_filter_dumps
    ]
    baseline_count_guard = [
        node for node in nodes
        if isinstance(node, ast.Compare)
        and isinstance(node.left, ast.Call) and named(node.left.func, "len")
        and len(node.left.args) == 1 and named(node.left.args[0], "baseline_assignments")
        and len(node.ops) == 1 and isinstance(node.ops[0], ast.NotEq)
        and len(node.comparators) == 1 and isinstance(node.comparators[0], ast.Constant)
        and node.comparators[0].value == 1
    ]
    baseline_before_tap = [
        node for node in nodes
        if isinstance(node, ast.Compare)
        and exact_expression(node.left, "baseline_assignments[0].lineno")
        and len(node.ops) == 1 and isinstance(node.ops[0], ast.GtE)
        and len(node.comparators) == 1
        and exact_expression(node.comparators[0], "tap_calls[0].lineno")
    ]
    destination_result_count_guard = [
        node for node in nodes
        if isinstance(node, ast.Compare)
        and isinstance(node.left, ast.Call) and named(node.left.func, "len")
        and len(node.left.args) == 1 and named(node.left.args[0], "destination_result_assignments")
        and len(node.ops) == 1 and isinstance(node.ops[0], ast.NotEq)
        and len(node.comparators) == 1 and isinstance(node.comparators[0], ast.Constant)
        and node.comparators[0].value == 1
    ]
    destination_return_count_guard = [
        node for node in nodes
        if isinstance(node, ast.Compare)
        and isinstance(node.left, ast.Call) and named(node.left.func, "len")
        and len(node.left.args) == 1 and named(node.left.args[0], "destination_return_statements")
        and len(node.ops) == 1 and isinstance(node.ops[0], ast.NotEq)
        and len(node.comparators) == 1 and isinstance(node.comparators[0], ast.Constant)
        and node.comparators[0].value == 1
    ]
    destination_return_terminal_guard = [
        node for node in nodes
        if isinstance(node, ast.Compare)
        and exact_expression(node.left, "destination_return_statements[0]")
        and len(node.ops) == 1 and isinstance(node.ops[0], ast.IsNot)
        and len(node.comparators) == 1
        and exact_expression(node.comparators[0], "tap_function_body[-1]")
    ]
    destination_result_order_guard = [
        node for node in nodes
        if isinstance(node, ast.Compare)
        and exact_expression(node.left, "route_assignments[0].lineno")
        and len(node.ops) == 7
        and all(isinstance(operation, ast.Lt) for operation in node.ops)
        and len(node.comparators) == 7
        and exact_expression(node.comparators[0], "point_assignments[0].lineno")
        and exact_expression(node.comparators[1], "destination_deadlines[0].lineno")
        and exact_expression(node.comparators[2], "baseline_assignments[0].lineno")
        and exact_expression(node.comparators[3], "tap_calls[0].lineno")
        and exact_expression(node.comparators[4], "close_calls[0].lineno")
        and exact_expression(node.comparators[5], "destination_result_assignments[0].lineno")
        and exact_expression(node.comparators[6], "destination_return_statements[0].lineno")
    ]
    reason_calls = [
        node for node in nodes
        if isinstance(node, ast.Call) and named(node.func, "menu_scroll_contract_reason")
        and len(node.args) == 1 and isinstance(node.args[0], ast.Constant)
        and node.args[0].value == "tap_single_point_and_dismiss"
    ]

    destination_snapshot_reason_calls = [
        node for node in nodes
        if isinstance(node, ast.Call) and named(node.func, "menu_scroll_contract_reason")
        and len(node.args) == 1 and isinstance(node.args[0], ast.Constant)
        and node.args[0].value == "tap_destination_snapshot_return"
    ]
    issues = []
    if (
        len(tap_function_bindings) != 1
        or len(tap_function_count_guards) != 1
        or len(tap_function_body_bindings) != 1
        or len(tap_function_node_walks) != 1
    ):
        issues.append("menu-action-route-must-bind-live-tap-function-scope")
    if len(destination_arity) != 1:
        issues.append("menu-action-route-destination-must-require-three-arguments")
    if len(destination_baseline) != 1:
        issues.append("menu-action-route-must-forward-the-fresh-dispatch-baseline")
    if len(baseline_assignments) != 1 or len(baseline_count_guard) != 1:
        issues.append("menu-action-route-must-validate-the-live-baseline-reader")
    if len(baseline_before_tap) != 1:
        issues.append("menu-action-route-must-capture-baseline-before-tap")
    if (
        len(destination_result_assignments) != 1
        or len(destination_return_statements) != 1
        or len(destination_result_count_guard) != 1
        or len(destination_return_count_guard) != 1
        or len(destination_return_terminal_guard) != 1
        or len(destination_result_order_guard) != 1
        or len(destination_snapshot_reason_calls) != 1
    ):
        issues.append("menu-action-route-must-return-verified-destination-snapshot")
    if len(reason_calls) != 1:
        issues.append("menu-action-route-must-use-the-registered-single-point-reason")
    return tuple(issues)

def run_menu_action_route_acceptance_mutations(source: str) -> None:
    baseline = menu_action_route_acceptance_helper_violations(source)
    if baseline:
        raise AssertionError("Live menu-route acceptance helper is stale: " + repr(baseline))

    def mutate_helper(mutation) -> str:
        tree = ast.parse(source)
        helpers = [
            node for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == "require_menu_action_route_contract"
        ]
        if len(helpers) != 1:
            raise AssertionError("Menu-route helper mutation expected one live acceptance helper")
        mutation(helpers[0])
        ast.fix_missing_locations(tree)
        return ast.unparse(tree)

    def remove_three_argument_guard(helper):
        matches = [
            node for node in ast.walk(helper)
            if isinstance(node, ast.Compare)
            and isinstance(node.left, ast.Call) and named(node.left.func, "len")
            and len(node.left.args) == 1
            and ast.dump(node.left.args[0], include_attributes=False)
                == ast.dump(ast.parse("destination_calls[0].args", mode="eval").body, include_attributes=False)
            and len(node.ops) == 1 and isinstance(node.ops[0], ast.NotEq)
            and len(node.comparators) == 1
            and isinstance(node.comparators[0], ast.Constant) and node.comparators[0].value == 3
        ]
        if len(matches) != 1:
            raise AssertionError("Destination arity mutation expected one three-argument guard")
        matches[0].comparators[0].value = 2

    def remove_baseline_forward_guard(helper):
        matches = [
            node for node in ast.walk(helper)
            if isinstance(node, ast.Compare)
            and isinstance(node.left, ast.Attribute) and node.left.attr == "id"
            and ast.dump(node.left.value, include_attributes=False)
                == ast.dump(ast.parse("destination_calls[0].args[2]", mode="eval").body, include_attributes=False)
            and len(node.ops) == 1 and isinstance(node.ops[0], ast.NotEq)
            and len(node.comparators) == 1
            and isinstance(node.comparators[0], ast.Constant)
            and node.comparators[0].value == "baseline_dispatch_id"
        ]
        if len(matches) != 1:
            raise AssertionError("Destination baseline mutation expected one forwarded baseline guard")
        matches[0].comparators[0].value = "destination_deadline"

    def remove_baseline_order_guard(helper):
        matches = [
            node for node in ast.walk(helper)
            if isinstance(node, ast.Compare)
            and ast.dump(node.left, include_attributes=False)
                == ast.dump(ast.parse("baseline_assignments[0].lineno", mode="eval").body, include_attributes=False)
            and len(node.ops) == 1 and isinstance(node.ops[0], ast.GtE)
            and len(node.comparators) == 1
            and ast.dump(node.comparators[0], include_attributes=False)
                == ast.dump(ast.parse("tap_calls[0].lineno", mode="eval").body, include_attributes=False)
        ]
        if len(matches) != 1:
            raise AssertionError("Baseline order mutation expected one baseline-before-tap guard")
        matches[0].ops[0] = ast.Gt()

    def replace_baseline_assignment_filter(helper, left_expression, current, replacement):
        expected_left = ast.parse(left_expression, mode="eval").body
        expected_dump = ast.dump(expected_left, include_attributes=False)
        matches = [
            node for node in ast.walk(helper)
            if isinstance(node, ast.Compare)
            and ast.dump(node.left, include_attributes=False) == expected_dump
            and len(node.ops) == 1 and isinstance(node.ops[0], ast.Eq)
            and len(node.comparators) == 1
            and isinstance(node.comparators[0], ast.Constant)
            and node.comparators[0].value == current
        ]
        if len(matches) != 1:
            raise AssertionError(
                "Baseline-reader AST mutation expected one exact comparison: "
                + left_expression + " == " + repr(current)
                + "; found=" + str(len(matches))
            )
        matches[0].comparators[0].value = replacement

    def mutate_tap_function_selector(helper):
        matches = [
            node for node in ast.walk(helper)
            if isinstance(node, ast.Compare)
            and isinstance(node.left, ast.Attribute)
            and named(node.left.value, "node")
            and node.left.attr == "name"
            and len(node.ops) == 1 and isinstance(node.ops[0], ast.Eq)
            and len(node.comparators) == 1
            and isinstance(node.comparators[0], ast.Constant)
            and node.comparators[0].value == "tap_menu_action"
        ]
        if len(matches) != 1:
            raise AssertionError("Tap-function selector mutation expected one exact function-name comparison")
        matches[0].comparators[0].value = "wrong_tap_function"

    def mutate_tap_function_body_binding(helper):
        matches = [
            node for node in ast.walk(helper)
            if isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and named(node.targets[0], "tap_function_body")
            and ast.dump(node.value, include_attributes=False)
                == ast.dump(ast.parse("tap_functions[0].body", mode="eval").body, include_attributes=False)
        ]
        if len(matches) != 1:
            raise AssertionError("Tap-function body mutation expected one exact body binding")
        matches[0].value = ast.parse("tap_functions[0].decorator_list", mode="eval").body

    def mutate_comprehension_iterator(helper, assignment_name, current, replacement):
        matches = [
            node for node in ast.walk(helper)
            if isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and named(node.targets[0], assignment_name)
            and isinstance(node.value, ast.ListComp)
            and node.value.generators
            and ast.dump(node.value.generators[0].iter, include_attributes=False)
                == ast.dump(ast.parse(current, mode="eval").body, include_attributes=False)
        ]
        if len(matches) != 1:
            raise AssertionError(
                assignment_name + " iterator mutation expected one exact list-comprehension source"
            )
        matches[0].value.generators[0].iter = ast.parse(replacement, mode="eval").body

    structural_mutations = (
        (
            "Wrong tap function binding",
            lambda helper: mutate_tap_function_selector(helper),
            "menu-action-route-must-bind-live-tap-function-scope",
        ),
        (
            "Wrong tap function body binding",
            lambda helper: mutate_tap_function_body_binding(helper),
            "menu-action-route-must-bind-live-tap-function-scope",
        ),
        (
            "Wrong tap function node traversal",
            lambda helper: mutate_comprehension_iterator(
                helper, "tap_function_nodes", "tap_function_body",
                "ast.walk(tree)",
            ),
            "menu-action-route-must-bind-live-tap-function-scope",
        ),
        (
            "Wrong baseline assignment scope",
            lambda helper: mutate_comprehension_iterator(
                helper, "baseline_assignments", "tap_function_body",
                "ast.walk(tree)",
            ),
            "menu-action-route-must-validate-the-live-baseline-reader",
        ),
    )
    for label, mutation, expected in structural_mutations:
        mutated = mutate_helper(mutation)
        problems = menu_action_route_acceptance_helper_violations(mutated)
        if expected not in problems:
            raise AssertionError(
                label + " escaped its function-scope AST mutation; got=" + repr(problems)
            )

    baseline_reader_mutations = (
        (
            "wrong-baseline-reader-function",
            "node.value.func.id",
            "latest_menu_action_dispatch_id",
            "wait_for_menu_action_dispatch",
        ),
        (
            "wrong-baseline-reader-arity",
            "len(node.value.args)",
            2,
            3,
        ),
        (
            "wrong-baseline-reader-label",
            "node.value.args[0].id",
            "label",
            "action_label",
        ),
        (
            "wrong-baseline-reader-deadline",
            "node.value.args[1].id",
            "destination_deadline",
            "menu_close_deadline",
        ),
        (
            "wrong-baseline-assignment-target",
            "node.targets[0].id",
            "baseline_dispatch_id",
            "stale_dispatch_id",
        ),
    )
    for label, left_expression, current, replacement_value in baseline_reader_mutations:
        mutated = mutate_helper(
            lambda helper, left_expression=left_expression, current=current,
                   replacement_value=replacement_value:
                replace_baseline_assignment_filter(
                    helper, left_expression, current, replacement_value
                )
        )
        problems = menu_action_route_acceptance_helper_violations(mutated)
        expected = "menu-action-route-must-validate-the-live-baseline-reader"
        if expected not in problems:
            raise AssertionError(
                label + " escaped its AST-layer mutation; got=" + repr(problems)
            )

    mutated_destination_result_target = mutate_helper(
        lambda helper: replace_baseline_assignment_filter(
            helper, "node.targets[0].id", "destination_root", "wrong_destination_root"
        )
    )
    if "menu-action-route-must-return-verified-destination-snapshot" not in menu_action_route_acceptance_helper_violations(mutated_destination_result_target):
        raise AssertionError("Wrong destination result assignment target escaped its AST mutation")

    mutated_destination_return_target = mutate_helper(
        lambda helper: replace_baseline_assignment_filter(
            helper, "node.value.id", "destination_root", "latest_root"
        )
    )
    if "menu-action-route-must-return-verified-destination-snapshot" not in menu_action_route_acceptance_helper_violations(mutated_destination_return_target):
        raise AssertionError("Wrong destination return target escaped its AST mutation")

    def mutate_destination_result_order(helper):
        matches = [
            node for node in ast.walk(helper)
            if isinstance(node, ast.Compare)
            and ast.dump(node.left, include_attributes=False)
                == ast.dump(ast.parse("route_assignments[0].lineno", mode="eval").body, include_attributes=False)
            and len(node.ops) == 7 and all(isinstance(operation, ast.Lt) for operation in node.ops)
            and len(node.comparators) == 7
            and ast.dump(node.comparators[0], include_attributes=False)
                == ast.dump(ast.parse("point_assignments[0].lineno", mode="eval").body, include_attributes=False)
            and ast.dump(node.comparators[1], include_attributes=False)
                == ast.dump(ast.parse("destination_deadlines[0].lineno", mode="eval").body, include_attributes=False)
            and ast.dump(node.comparators[2], include_attributes=False)
                == ast.dump(ast.parse("baseline_assignments[0].lineno", mode="eval").body, include_attributes=False)
            and ast.dump(node.comparators[3], include_attributes=False)
                == ast.dump(ast.parse("tap_calls[0].lineno", mode="eval").body, include_attributes=False)
            and ast.dump(node.comparators[4], include_attributes=False)
                == ast.dump(ast.parse("close_calls[0].lineno", mode="eval").body, include_attributes=False)
            and ast.dump(node.comparators[5], include_attributes=False)
                == ast.dump(ast.parse("destination_result_assignments[0].lineno", mode="eval").body, include_attributes=False)
            and ast.dump(node.comparators[6], include_attributes=False)
                == ast.dump(ast.parse("destination_return_statements[0].lineno", mode="eval").body, include_attributes=False)
        ]
        if len(matches) != 1:
            raise AssertionError("Destination result order mutation expected one strict chained comparison")
        matches[0].ops[5] = ast.Gt()

    mutated_destination_result_order = mutate_helper(mutate_destination_result_order)
    if "menu-action-route-must-return-verified-destination-snapshot" not in menu_action_route_acceptance_helper_violations(mutated_destination_result_order):
        raise AssertionError("Wrong destination result/return ordering escaped its AST mutation")

    def mutate_destination_return_terminal_guard(helper):
        matches = [
            node for node in ast.walk(helper)
            if isinstance(node, ast.Compare)
            and ast.dump(node.left, include_attributes=False)
                == ast.dump(ast.parse("destination_return_statements[0]", mode="eval").body, include_attributes=False)
            and len(node.ops) == 1 and isinstance(node.ops[0], ast.IsNot)
            and len(node.comparators) == 1
            and ast.dump(node.comparators[0], include_attributes=False)
                == ast.dump(ast.parse("tap_function_body[-1]", mode="eval").body, include_attributes=False)
        ]
        if len(matches) != 1:
            raise AssertionError("Destination terminal-return mutation expected one identity guard")
        matches[0].ops[0] = ast.Is()

    mutated_destination_return_terminal = mutate_helper(mutate_destination_return_terminal_guard)
    if "menu-action-route-must-return-verified-destination-snapshot" not in menu_action_route_acceptance_helper_violations(mutated_destination_return_terminal):
        raise AssertionError("Non-terminal destination return escaped its AST mutation")

    print(
        "[preflight][menu-action-route-acceptance] PASS destination arity=3; baseline assignment "
        "AST filter detects wrong reader/function/arity/label/deadline/target; forwarded baseline; "
        "baseline-before-tap; function-scope selection/body/node traversal; mutations=16/16",
        flush=True,
    )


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



def main_activity_dismiss_dispatch_violations(source: str) -> tuple[str, ...]:
    track_start = source.find("    private fun trackAcceptanceDialog(")
    track_end = source.find("\n    private fun rectSnapshot(", track_start)
    menu_start = source.find("    private fun showMoreMenu(anchor: View)")
    menu_end = source.find("\n    private fun ", menu_start + 10)
    if (
        track_start < 0 or track_end <= track_start
        or menu_start < 0 or menu_end <= menu_start
    ):
        return ("dismiss-dispatch-owner-method-boundary",)

    track_member = source[track_start:track_end]
    menu_member = source[menu_start:menu_end]
    listener_start = track_member.find("dialog.setOnDismissListener {")
    if listener_start < 0:
        return ("dismiss-dispatch-dialog-listener-missing",)
    listener_end = track_member.find("\n        }", listener_start)
    listener = track_member[listener_start:listener_end] if listener_end > listener_start else ""
    listener_required = (
        "restoreUnderlyingWebViewAccessibility(dialog)",
        "if (shouldTrack) acceptanceModalDialogs.remove(dialog)",
        'scheduleNavigationAcceptanceSnapshotCacheRefresh("dialog-dismissed-" + dismissedKind)',
        "runCatching { onDismiss?.invoke() }",
        "val dismissedResumeGeneration = activityResumeGeneration",
    )
    listener_missing = [item for item in listener_required if item not in listener]
    if listener_missing:
        return ("dismiss-dispatch-listener-callback-order:" + repr(listener_missing),)
    callback_index = listener.find("runCatching { onDismiss?.invoke() }")
    generation_index = listener.find("val dismissedResumeGeneration =")
    if not (0 <= callback_index < generation_index):
        return ("dismiss-dispatch-callback-must-run-inside-dismiss-listener",)
    removal_index = listener.find("acceptanceModalDialogs.remove(dialog)")
    publish_index = listener.find(
        'scheduleNavigationAcceptanceSnapshotCacheRefresh("dialog-dismissed-" + dismissedKind)'
    )
    if not (0 <= removal_index < publish_index < callback_index):
        return ("dismiss-dispatch-live-identity-removal-must-publish-before-action",)
    close_start = source.find("    private fun closeTab(tab: BrowserTab) {")
    close_end = source.find("\n    private fun closeActiveTab(", close_start)
    if close_start < 0 or close_end <= close_start:
        return ("dismiss-dispatch-close-tab-boundary",)
    close_member = source[close_start:close_end]
    if (
        "if (!tabs.remove(tab)) return" not in close_member
        or 'scheduleNavigationAcceptanceSnapshotCacheRefresh("tab-closed")' not in close_member
        or close_member.find("tabs.remove(tab)")
        > close_member.find('scheduleNavigationAcceptanceSnapshotCacheRefresh("tab-closed")')
    ):
        return ("dismiss-dispatch-closed-tab-live-identity-removal-not-published",)
    if "shouldTrack" in menu_member:
        return ("dismiss-dispatch-menu-callback-references-out-of-scope-shouldTrack",)
    if "dismissThenRun(label, action)" not in menu_member:
        return ("dismiss-dispatch-quick-action-label-not-canonical",)
    if track_member.count("dialog.setOnDismissListener {") != 1:
        return ("dismiss-dispatch-single-listener-owner",)
    if listener.count("onDismiss?.invoke()") != 1:
        return ("dismiss-dispatch-single-on-dismiss-callback",)

    menu_required = (
        'trackAcceptanceDialog(dialog, "menu") {',
        "val pending = actionAfterMenuDismiss",
        "val pendingDispatchId = actionAfterMenuDismissDispatchId ?: -1L",
        "SystemClock.elapsedRealtimeNanos()",
        "MENU_ACTION_ENQUEUED|label=",
        "val dispatchPending = {",
        "val stillTracked = acceptanceModalDialogs.containsKey(dialog)",
        "if (dialog.isShowing || stillTracked)",
        "MENU_ACTION_DISPATCH_COMPLETE|label=",
        "|dispatchId=",
        "if (Looper.myLooper() === Looper.getMainLooper()) {\n                    dispatchPending()",
        "} else {\n                    android.util.Log.w(",
        "uiHandler.post { dispatchPending() }",
    )
    menu_missing = [item for item in menu_required if item not in menu_member]
    if menu_missing:
        return ("dismiss-dispatch-menu-callback-contract:" + repr(menu_missing),)
    if menu_member.count('trackAcceptanceDialog(dialog, "menu") {') != 1:
        return ("dismiss-dispatch-single-menu-callback-owner",)
    if menu_member.count("val pending = actionAfterMenuDismiss") != 1:
        return ("dismiss-dispatch-single-pending-action-capture",)
    main_branch = menu_member.find("if (Looper.myLooper() === Looper.getMainLooper()) {")
    inline_call = menu_member.find("dispatchPending()", main_branch)
    else_branch = menu_member.find("} else {", main_branch)
    queued_call = menu_member.find("uiHandler.post { dispatchPending() }", else_branch)
    if not (0 <= main_branch < inline_call < else_branch < queued_call):
        return ("dismiss-dispatch-main-looper-must-run-inline-before-off-main-queue",)
    if menu_member.count("pending()") != 1:
        return ("dismiss-dispatch-single-action-invocation",)
    if not (
        menu_member.find("val pending = actionAfterMenuDismiss")
        < menu_member.find("val dispatchPending = {")
        < menu_member.find("MENU_ACTION_DISPATCH_COMPLETE|label=")
        < main_branch
    ):
        return ("dismiss-dispatch-pending-before-main-looper-route",)
    return ()


def run_main_activity_dismiss_dispatch_fixtures(source: str) -> None:
    problems = main_activity_dismiss_dispatch_violations(source)
    if problems:
        raise AssertionError("MainActivity dismiss/action dispatch contract failed: " + repr(problems))

    queued_on_main = source.replace(
        "if (Looper.myLooper() === Looper.getMainLooper()) {\n                    dispatchPending()",
        "if (Looper.myLooper() === Looper.getMainLooper()) {\n                    uiHandler.post { dispatchPending() }",
        1,
    )
    if queued_on_main == source or not main_activity_dismiss_dispatch_violations(queued_on_main):
        raise AssertionError("Posting the onDismiss action on Main escaped the MainLooper mutation")

    no_inline_dispatch = source.replace(
        "if (Looper.myLooper() === Looper.getMainLooper()) {\n                    dispatchPending()",
        "if (false) {\n                    dispatchPending()",
        1,
    )
    if no_inline_dispatch == source or not main_activity_dismiss_dispatch_violations(no_inline_dispatch):
        raise AssertionError("Removing inline Main-looper dispatch escaped mutation")

    no_dialog_owner_guard = source.replace(
        "val stillTracked = acceptanceModalDialogs.containsKey(dialog)",
        "val stillTracked = false",
        1,
    )
    if no_dialog_owner_guard == source or not main_activity_dismiss_dispatch_violations(no_dialog_owner_guard):
        raise AssertionError("Removing the actual Dialog owner guard escaped mutation")

    missing_dispatch_id = source.replace(
        "val pendingDispatchId = actionAfterMenuDismissDispatchId ?: -1L",
        "val pendingDispatchId = -1L",
        1,
    )
    if missing_dispatch_id == source or not main_activity_dismiss_dispatch_violations(missing_dispatch_id):
        raise AssertionError("Removing the pending action identity escaped mutation")

    skipped_dismiss_callback = source.replace(
        "runCatching { onDismiss?.invoke() }",
        "runCatching { Unit }",
        1,
    )
    if skipped_dismiss_callback == source or not main_activity_dismiss_dispatch_violations(skipped_dismiss_callback):
        raise AssertionError("Removing action dispatch from the Dialog dismiss listener escaped mutation")

    no_dismiss_publish = source.replace(
        'scheduleNavigationAcceptanceSnapshotCacheRefresh("dialog-dismissed-" + dismissedKind)',
        "Unit",
        1,
    )
    if no_dismiss_publish == source or not main_activity_dismiss_dispatch_violations(no_dismiss_publish):
        raise AssertionError("Removing dismissed-dialog live-identity publication escaped mutation")

    no_close_publish = source.replace(
        'scheduleNavigationAcceptanceSnapshotCacheRefresh("tab-closed")',
        "Unit",
        1,
    )
    if no_close_publish == source or not main_activity_dismiss_dispatch_violations(no_close_publish):
        raise AssertionError("Removing closed-tab live-identity publication escaped mutation")

    print(
        "[preflight][menu-dismiss-dispatch] PASS Dialog onDismiss callback + "
        "Main-looper-inline menu dispatch; Dialog-owner guard and dispatch identity; "
        "dismissed-dialog and closed-tab live-identity removal published; "
        "non-Main Handler fallback only; mutations=7/7",
        flush=True,
    )


def mutate_tap_menu_action_ast(source: str, mutation: str) -> str:
    """Replace only the selected AST expression span, preserving all other source bytes."""
    tree = ast.parse(source)
    tap_actions = [
        node for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == "tap_menu_action"
    ]
    if len(tap_actions) != 1:
        raise AssertionError("AST baseline mutation expected one live tap_menu_action")
    tap_action = tap_actions[0]

    if mutation == "destination-baseline-forwarding":
        destination_calls = [
            node for node in ast.walk(tap_action)
            if isinstance(node, ast.Call) and named(node.func, "wait_for_menu_destination")
        ]
        if len(destination_calls) != 1 or len(destination_calls[0].args) != 3:
            raise AssertionError("AST destination-baseline mutation expected one three-argument live call")
        expression = destination_calls[0].args[2]
        if not named(expression, "baseline_dispatch_id"):
            raise AssertionError("AST destination-baseline mutation expected the exact baseline argument")
    elif mutation == "baseline-reader-assignment":
        baseline_reader_assignments = [
            node for node in tap_action.body
            if isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and named(node.targets[0], "baseline_dispatch_id")
        ]
        if len(baseline_reader_assignments) != 1:
            raise AssertionError("AST baseline-reader mutation expected one direct live assignment")
        expression = baseline_reader_assignments[0].value
        if not (
            isinstance(expression, ast.Call)
            and named(expression.func, "latest_menu_action_dispatch_id")
        ):
            raise AssertionError("AST baseline-reader mutation expected the exact dispatch-id reader")
    else:
        raise AssertionError("Unknown tap_menu_action AST mutation: " + repr(mutation))

    # CPython AST column offsets are UTF-8 byte offsets. Build byte-accurate line
    # starts so non-ASCII Vietnamese source before this expression is preserved.
    encoded = source.encode("utf-8")
    line_starts = [0]
    for line in source.splitlines(keepends=True):
        line_starts.append(line_starts[-1] + len(line.encode("utf-8")))
    start = line_starts[expression.lineno - 1] + expression.col_offset
    end = line_starts[expression.end_lineno - 1] + expression.end_col_offset
    if start < 0 or end <= start or end > len(encoded):
        raise AssertionError("AST baseline mutation computed an invalid expression byte range")
    original = encoded[start:end].decode("utf-8")
    expected_original = (
        "baseline_dispatch_id"
        if mutation == "destination-baseline-forwarding"
        else "latest_menu_action_dispatch_id(label, destination_deadline)"
    )
    if original != expected_original:
        raise AssertionError(
            "AST baseline mutation selected unexpected source span: "
            + repr(original) + "; expected=" + repr(expected_original)
        )
    mutated = encoded[:start] + b"0" + encoded[end:]
    return mutated.decode("utf-8")


def run_destination_dispatch_contract_mutations(source: str) -> None:
    removed_dispatch_wait = source.replace(
        "dispatch_id = wait_for_menu_action_dispatch(label, baseline_dispatch_id, dispatch_deadline)",
        "dispatch_id = baseline_dispatch_id",
        1,
    )
    if (
        removed_dispatch_wait == source
        or "menu-destination-dispatch-wait-or-handoff-branch-missing" not in contract(removed_dispatch_wait)
    ):
        raise AssertionError("Removing fresh post-dismiss completion gate escaped mutation")

    removed_skip_policy = source.replace(
        "if not menu_destination_action_should_skip_if_active(label):",
        "if False:",
        1,
    )
    if (
        removed_skip_policy == source
        or "menu-destination-idempotent-skip-policy-not-bound" not in contract(removed_skip_policy)
    ):
        raise AssertionError("Removing action-specific idempotent skip policy escaped mutation")

    baseline_not_forwarded = mutate_tap_menu_action_ast(
        source, "destination-baseline-forwarding"
    )
    if (
        baseline_not_forwarded == source
        or "menu-action-dispatch-baseline-not-forwarded-to-destination-wait" not in contract(baseline_not_forwarded)
    ):
        raise AssertionError("Replacing the per-tap callback baseline with a constant escaped mutation")

    removed_baseline = mutate_tap_menu_action_ast(
        source, "baseline-reader-assignment"
    )
    if (
        removed_baseline == source
        or "menu-action-dispatch-baseline-not-forwarded-to-destination-wait" not in contract(removed_baseline)
    ):
        raise AssertionError("Removing per-tap dispatch baseline escaped mutation")

    helper_start = source.find("def wait_for_menu_action_dispatch(label, baseline_dispatch_id, absolute_deadline):")
    helper_end = source.find("\n\ndef wait_for_menu_destination(", helper_start)
    if helper_start < 0 or helper_end <= helper_start:
        raise AssertionError("Dispatch waiter mutation could not isolate its unique live helper")
    helper = source[helper_start:helper_end]

    unencoded_label_helper = helper.replace(
        'encoded_label = quote(dispatch_label, safe="")',
        "encoded_label = dispatch_label",
        1,
    )
    unencoded_label = source[:helper_start] + unencoded_label_helper + source[helper_end:]
    if (
        unencoded_label_helper == helper
        or "menu-post-dismiss-dispatch-wait-contract-incomplete" not in contract(unencoded_label)
    ):
        raise AssertionError("Removing URI encoding from the typed dispatch label escaped mutation")

    stale_dispatch_ids_helper = helper.replace(
        "if menu_action_dispatch_id_is_new(int(match.group(1)), int(baseline_dispatch_id))",
        "if True",
        1,
    )
    stale_dispatch_ids = source[:helper_start] + stale_dispatch_ids_helper + source[helper_end:]
    if (
        stale_dispatch_ids_helper == helper
        or "menu-post-dismiss-dispatch-wait-contract-incomplete" not in contract(stale_dispatch_ids)
    ):
        raise AssertionError("Accepting a stale callback dispatch id escaped mutation")

    unfiltered_helper = helper.replace(
        '"shell", "logcat -d -s NQV-Menu:I | grep -F MENU_ACTION_"',
        '"logcat", "-d", "-s", "NQV-Menu:I"',
        1,
    )
    unfiltered = source[:helper_start] + unfiltered_helper + source[helper_end:]
    if (
        unfiltered_helper == helper
        or "menu-post-dismiss-dispatch-wait-contract-incomplete" not in contract(unfiltered)
    ):
        raise AssertionError("Reverting to the unfiltered logcat dump escaped mutation")

    waiter_tree = ast.parse(helper)
    waiter_functions = [
        node for node in waiter_tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name == "wait_for_menu_action_dispatch"
    ]
    if len(waiter_functions) != 1:
        raise AssertionError("Dispatch failure-marker mutation expected one live waiter function")
    failed_prefix_assignments = [
        node for node in waiter_functions[0].body
        if isinstance(node, ast.Assign)
        and any(named(target, "failed_prefixes") for target in node.targets)
    ]
    if (
        len(failed_prefix_assignments) != 1
        or not isinstance(failed_prefix_assignments[0].value, ast.Tuple)
        or len(failed_prefix_assignments[0].value.elts) != 2
    ):
        raise AssertionError("Dispatch failure-marker mutation expected both typed terminal failure prefixes")

    for missing_prefix, diagnostic in (
        ("MENU_ACTION_DISPATCH_FAILED|label=", "failed"),
        ("MENU_ACTION_DISPATCH_REJECTED|label=", "rejected"),
    ):
        mutated_waiter_tree = ast.parse(ast.unparse(waiter_tree))
        mutated_functions = [
            node for node in mutated_waiter_tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name == "wait_for_menu_action_dispatch"
        ]
        mutated_assignments = [
            node for node in mutated_functions[0].body
            if isinstance(node, ast.Assign)
            and any(named(target, "failed_prefixes") for target in node.targets)
        ]
        original_prefixes = mutated_assignments[0].value.elts
        retained = [
            value for value in original_prefixes
            if not (
                isinstance(value, ast.BinOp)
                and any(
                    isinstance(part, ast.Constant)
                    and isinstance(part.value, str)
                    and missing_prefix in part.value
                    for part in ast.walk(value)
                )
            )
        ]
        if len(retained) != 1:
            raise AssertionError("Could not isolate exact " + diagnostic + " terminal prefix mutation")
        mutated_assignments[0].value = ast.Tuple(elts=retained, ctx=ast.Load())
        mutated_helper = ast.unparse(mutated_waiter_tree)
        mutated_source = source[:helper_start] + mutated_helper + source[helper_end:]
        expected_diagnostic = "menu-post-dismiss-dispatch-wait-contract-incomplete"
        if expected_diagnostic not in contract(mutated_source):
            raise AssertionError(
                "Removing the exact " + diagnostic + " callback terminal marker escaped mutation"
            )

    for mutated, diagnostic, label_text in (
        (
            source.replace(
                "wait_for_menu_action_dispatch(label, baseline_dispatch_id, dispatch_deadline)",
                "wait_for_menu_action_dispatch(label, baseline_dispatch_id, deadline)",
                1,
            ),
            "menu-destination-dispatch-reserve-not-capped",
            "uncapped dispatch wait",
        ),
        (
            source.replace(
                "observation_deadline=attempt_deadline,",
                "observation_deadline=deadline,",
                1,
            ),
            "menu-destination-poll-deadline-not-forwarded",
            "unbounded destination sample",
        ),
        (
            source.replace(
                "                previous_snapshot_root=last_verified_root,\n"
                "                seen_request_ids=seen_request_ids,",
                "                previous_snapshot_root=None,\n"
                "                seen_request_ids=seen_request_ids,",
                1,
            ),
            "menu-destination-attempt-budget-not-bound",
            "cold second destination sample",
        ),
        (
            source.replace(
                "final_sample_dispatch=final_sample,",
                "final_sample_dispatch=False,",
                1,
            ),
            "menu-destination-attempt-budget-not-bound",
            "final-sample floor not forwarded to destination dispatch",
        ),
        (
            source.replace(
                "\n    destination_root = wait_for_menu_destination(label, destination_deadline, baseline_dispatch_id, previous_snapshot_root=destination_previous_root)",
                "\n    destination_root = wait_for_menu_destination(label, destination_deadline, baseline_dispatch_id, previous_snapshot_root=None)",
                1,
            ),
            "menu-destination-verified-close-owner-not-forwarded",
            "verified menu-close owner discarded before destination",
        ),
        (
            source.replace(
                "hard_owner_change =",
                "hard_owner_change_removed =",
                1,
            ),
            "menu-destination-verified-owner-baseline-not-bound",
            "unverified sample clears warm owner baseline unconditionally",
        ),
        (
            source.replace(
                "            attempts,\n        )\n        if attempt_budget is None:",
                "            0,\n        )\n        if attempt_budget is None:",
                1,
            ),
            "menu-destination-attempt-budget-not-bound",
            "destination recovery attempt count not forwarded",
        ),
        (
            source.replace(
                "retry_floor = menu_destination_retry_floor_seconds(",
                "retry_floor_removed = menu_destination_retry_floor_seconds(",
                1,
            ),
            "menu-destination-verified-owner-baseline-not-bound",
            "destination retry sleep eats proof reserve",
        ),
        (
            source.replace(
                "final_sample = app_view_final_sample_eligible(\n"
                "        final_sample_dispatch,\n"
                "        warm_candidate,\n"
                "        absolute_deadline is not None,\n"
                "    )",
                "final_sample = bool(defer_start_stall_retry and menu_retry_state is not None)",
                1,
            ),
            "menu-destination-final-sample-floor-not-bound",
            "destination final floor re-bound to menu-close retry machinery",
        ),
        (
            source.replace(
                "progress_timeout = app_view_final_sample_progress_cap_seconds(",
                "progress_timeout = None or app_view_final_sample_progress_cap_seconds(",
                1,
            ).replace(
                "progress_timeout = None or app_view_final_sample_progress_cap_seconds(",
                "final_progress_cap_removed = app_view_final_sample_progress_cap_seconds(",
                1,
            ),
            "menu-destination-final-sample-progress-not-bound",
            "final sample progress cap unbound from progress wait",
        ),
        (
            source.replace(
                "app_view_bounded_progress_cap_eligible(\n        require_web_dom, final_sample\n    )",
                "app_view_bounded_progress_cap_eligible(\n        False, final_sample\n    )",
                1,
            ),
            "menu-destination-final-sample-progress-not-bound",
            "bounded Web-DOM destination sample loses in-window progress cap (#1596)",
        ),
        (
            source.replace(
                '"warm-receipt-missing", retry_request_id,',
                '"warm-receipt-missing", request_id,',
                1,
            ),
            "menu-destination-final-sample-progress-not-bound",
            "retry receipt rc failure reverted to plain terminal error",
        ),
    ):
        if mutated == source or diagnostic not in contract(mutated):
            raise AssertionError(
                "Destination budget mutation escaped: " + label_text
            )

    # #1566 budget fixture: menu-close worst case leaves ~15s of the 25s
    # tap deadline; the cold sample window must leave the warm second
    # sample plus focus reserve, and every floor fails closed below it.
    focus_reserve = 1.80 + 0.55
    budget_cases = (
        ((15.0, False, 0, focus_reserve), (5.50, False)),
        ((12.25, False, 0, focus_reserve), (5.50, False)),
        ((12.24, False, 0, focus_reserve), None),
        ((11.15, True, 0, focus_reserve), (4.40, False)),
        ((11.14, True, 0, focus_reserve), None),
        ((6.75, True, 1, focus_reserve), (4.40, True)),
        ((6.74, True, 1, focus_reserve), (4.39, True)),
        ((4.55, True, 1, focus_reserve), (2.20, True)),
        ((4.54, True, 1, focus_reserve), None),
        ((15.0, False, 1, focus_reserve), (5.50, False)),
        ((15.0, True, 0, focus_reserve), (4.40, False)),
        # #1589 recovery: non-ready first sample still funds two
        # ready samples; floors fail closed below them.
        ((8.95, True, 0, focus_reserve, 1), (2.20, True)),
        ((10.60, True, 0, focus_reserve, 1), (3.80, True)),
        ((15.0, True, 0, focus_reserve, 1), (4.40, True)),
        ((15.0, True, 1, focus_reserve, 2), (4.40, True)),
        ((6.75, True, 0, focus_reserve, 1), (2.20, True)),
        ((6.74, True, 0, focus_reserve, 1), None),
        ((10.05, False, 0, focus_reserve, 1), (5.50, False)),
        ((9.50, False, 0, focus_reserve, 1), (5.50, False)),
        ((7.84, False, 0, focus_reserve, 1), None),
    )
    for arguments, expected in budget_cases:
        actual = menu_destination_attempt_budget(*arguments)
        if expected is None:
            if actual is not None:
                raise AssertionError(
                    "destination budget below floor must fail closed: "
                    + repr((arguments, actual))
                )
        elif (
            actual is None
            or abs(actual[0] - expected[0]) > 1e-9
            or actual[1] is not expected[1]
        ):
            raise AssertionError(
                "destination attempt budget mismatch: "
                + repr((arguments, actual, expected))
            )
    for invalid in ((-1.0, False, 0, focus_reserve), (15.0, False, 0, 0.0), (15.0, True, 0, focus_reserve, -1), (15.0, True, 0, focus_reserve, True)):
        try:
            menu_destination_attempt_budget(*invalid)
        except (TypeError, ValueError):
            pass
        else:
            raise AssertionError(
                "invalid destination budget accepted: " + repr(invalid)
            )

    # #1590 fixture: a non-ready sample resets the streak, so the
    # retry sleep must preserve two ready samples + focus (verified)
    # or cold + warm + focus; at the exact 6.75s recovery floor the
    # sleep is zero and the funded chain 2.20 + 2.20 + 2.35 fits.
    for arguments, expected_floor in (
        ((0, True, focus_reserve), 6.75),
        ((1, True, focus_reserve), 4.55),
        ((0, False, focus_reserve), 10.05),
        ((1, False, focus_reserve), 10.05),
    ):
        if abs(menu_destination_retry_floor_seconds(*arguments) - expected_floor) > 1e-9:
            raise AssertionError(
                "destination retry floor mismatch: " + repr(arguments)
            )
    if min(0.06, max(0.0, 6.75 - menu_destination_retry_floor_seconds(0, True, focus_reserve))) != 0.0:
        raise AssertionError("destination retry sleep eats recovery reserve (#1590)")
    if abs(2.20 + 2.20 + focus_reserve - 6.75) > 1e-9:
        raise AssertionError("destination recovery chain fixture mismatch (#1590)")
    for invalid_floor in ((-1, True, focus_reserve), (0, True, 0.0), (0, 1, focus_reserve)):
        try:
            menu_destination_retry_floor_seconds(*invalid_floor)
        except (TypeError, ValueError):
            pass
        else:
            raise AssertionError(
                "invalid destination retry floor accepted: " + repr(invalid_floor)
            )

    # #1591 fixture: every funded destination final/recovery window
    # (2.20s floor through 3.80s) must clear the snapshot final-sample
    # gate for a verified warm owner; cold, non-final and
    # deadline-free calls stay on the full gates (fail closed).
    for arguments, expected in (
        ((True, True, True), True),
        ((True, False, True), False),
        ((False, True, True), False),
        ((True, True, False), False),
    ):
        if app_view_final_sample_eligible(*arguments) is not expected:
            raise AssertionError(
                "final sample eligibility mismatch (#1591): " + repr(arguments)
            )
    recovery_window, recovery_final = menu_destination_attempt_budget(
        6.75, True, 0, focus_reserve, 1
    )
    if not (
        recovery_final
        and abs(recovery_window - 2.20) <= 1e-9
        and app_view_final_sample_eligible(recovery_final, True, True)
    ):
        raise AssertionError("destination recovery window not dispatchable (#1591)")
    for invalid_eligible in ((1, True, True), (True, 1, True), (True, True, 1)):
        try:
            app_view_final_sample_eligible(*invalid_eligible)
        except TypeError:
            pass
        else:
            raise AssertionError(
                "invalid final sample eligibility accepted: " + repr(invalid_eligible)
            )

    # #1592 fixture: a 2.20s final window whose owner/dispatch
    # overhead leaves 1.50s at progress start must still fund a
    # progress wait (1.50 - 0.25 retry reserve = 1.25s); the old
    # full-reserve cap left 0.25s and any extra overhead abandoned
    # the dispatched nonce pre-publication. Below 0.37s remaining
    # the cap fails closed; invalid budgets are rejected.
    for remaining, expected_cap in (
        (1.50, 1.25),
        (0.37, 0.12),
        (0.36, None),
        (0.0, None),
    ):
        actual_cap = app_view_final_sample_progress_cap_seconds(remaining)
        if expected_cap is None:
            if actual_cap is not None:
                raise AssertionError(
                    "final sample progress cap below floor must fail closed: "
                    + repr((remaining, actual_cap))
                )
        elif actual_cap is None or abs(actual_cap - expected_cap) > 1e-9:
            raise AssertionError(
                "final sample progress cap mismatch (#1592): "
                + repr((remaining, actual_cap, expected_cap))
            )
    for invalid_cap in (-0.1, float("inf"), float("nan")):
        try:
            app_view_final_sample_progress_cap_seconds(invalid_cap)
        except ValueError:
            pass
        else:
            raise AssertionError(
                "invalid final sample progress budget accepted: " + repr(invalid_cap)
            )

    # #1596 live timeline: tabs-and-thumbnails taps "Tab mới" (home,
    # require_web_dom) with a verified close owner and 12.50s of the
    # original destination deadline left. The first funded window is
    # 4.40s non-final; cushion+dispatch leave 3.70s at progress start,
    # below watchdog+poll+DOM reserve 5.95s, so the old gate raised
    # progress-budget-unavailable before any DOM/owner/nonce sample.
    # The bounded Web-DOM cap funds a 3.45s in-window progress wait;
    # if that sample lands non-ready, recovery (2.20s final) plus the
    # second ready sample (3.55s final) plus focus reserve still fit
    # the same 12.50s. Non-Web-DOM non-final stays ineligible, and
    # below the cap floor it fails closed.
    home_first_window, home_first_final = menu_destination_attempt_budget(
        12.50, True, 0, focus_reserve, 0
    )
    home_progress_remaining = home_first_window - 0.20 - 0.50
    if (
        abs(home_first_window - 4.40) > 1e-9
        or home_first_final
        or abs(APP_VIEW_WEB_DOM_RESULT_READ_RESERVE_SECONDS - 3.5) > 1e-9
        or app_view_snapshot_progress_timeout(
            home_progress_remaining,
            result_read_reserve_seconds=APP_VIEW_WEB_DOM_RESULT_READ_RESERVE_SECONDS,
        ) is not None
        or not app_view_bounded_progress_cap_eligible(True, home_first_final)
        or abs(
            app_view_final_sample_progress_cap_seconds(home_progress_remaining)
            - 3.45
        ) > 1e-9
        or app_view_bounded_progress_cap_eligible(False, False)
        or not app_view_bounded_progress_cap_eligible(False, True)
        or app_view_final_sample_progress_cap_seconds(0.36) is not None
    ):
        raise AssertionError(
            "bounded Web-DOM home destination progress cap mismatch (#1596)"
        )
    home_recovery_window, home_recovery_final = menu_destination_attempt_budget(
        12.50 - home_first_window, True, 0, focus_reserve, 1
    )
    home_second_window, home_second_final = menu_destination_attempt_budget(
        12.50 - home_first_window - home_recovery_window,
        True, 1, focus_reserve, 2,
    )
    if (
        abs(home_recovery_window - 2.20) > 1e-9
        or not home_recovery_final
        or abs(home_second_window - 3.55) > 1e-9
        or not home_second_final
        or abs(
            home_first_window + home_recovery_window
            + home_second_window + focus_reserve - 12.50
        ) > 1e-9
    ):
        raise AssertionError(
            "bounded Web-DOM home destination recovery chain mismatch (#1596)"
        )
    for invalid_bounded_cap in ((1, False), (True, 1), (None, True)):
        try:
            app_view_bounded_progress_cap_eligible(*invalid_bounded_cap)
        except TypeError:
            pass
        else:
            raise AssertionError(
                "invalid bounded progress cap eligibility accepted: "
                + repr(invalid_bounded_cap)
            )

    # #1570 fixture: dispatch registers the nonce in the live seen set
    # before broadcast, so freshness binds to the pre-attempt snapshot;
    # a nonce from an earlier attempt stays rejected (fail closed).
    seen_live = {"nqv-view-earlier"}
    seen_before = set(seen_live)
    seen_live.add("nqv-view-current")
    if "nqv-view-current" in seen_before or "nqv-view-earlier" not in seen_before:
        raise AssertionError("destination nonce freshness fixture mismatch (#1570)")
    live_seen_check = source.replace(
        "and request_id not in seen_before_attempt",
        "and request_id not in seen_request_ids",
        1,
    )
    if (
        live_seen_check == source
        or "menu-destination-nonce-seen-check-not-bound" not in contract(live_seen_check)
    ):
        raise AssertionError(
            "Checking destination nonce against the live seen set escaped mutation"
        )

    # #1572/#1574 fixture: dispatch confirmation is capped to the
    # slack above the recovery budget (two warm samples + poll +
    # margin = 9.50s, confirm window 0.50s) inside the 10s close
    # window that starts at the tap. Two proven non-observations
    # before any sample (stall 2.555 + progress 2.692) plus the old
    # quiescence sleep left samples=0; with quiescence preserving
    # the two-sample reserve and the spent-claim recovery dispatch
    # at the final-sample floor: confirm 0.50 + stall 2.555 +
    # progress 2.692 + sample1 1.385 + poll 0.20 + sample2 1.385
    # = 8.717s, two closed samples inside the window. A third
    # non-observation still fails closed at the deadline.
    close_reserve = 2 * 4.40 + 0.7
    if abs(close_reserve - 9.50) > 1e-9 or abs(10.0 - close_reserve - 0.50) > 1e-9:
        raise AssertionError("menu-close reserve fixture mismatch (#1574)")
    if 0.50 + 2.555 + 2.692 + 1.385 + 0.20 + 1.385 >= 10.0:
        raise AssertionError("two-nonobservation timeline exceeds close window")
    if 10.0 - (0.50 + 2.555 + 2.692) >= 4.40:
        raise AssertionError("recovery dispatch unexpectedly above warm reserve")
    # #1581 live timeline: samples=1, lastState=unknown (title-only
    # partial) with 4.39s left, below the 4.40s warm reserve. The
    # final-sample floor (2.20s) funds one deadline-capped dispatch;
    # a fast closed sample (1.385s) + poll (0.20s) leaves 2.805s, so
    # the second closed sample also fits the floor. Without the
    # partial-sample recovery the gate refuses and samples stays 1.
    partial_remaining = 4.39
    if not partial_remaining < 4.40:
        raise AssertionError("partial-sample fixture must sit below warm reserve")
    if partial_remaining - 1.385 - 0.20 < 2.20:
        raise AssertionError("partial-sample recovery cannot fund second sample")
    # Quiescence after a partial sample must preserve two samples:
    # sleeping slack above only 4.40+0.45 would leave < 9.0s proof.
    if 9.45 - 0.90 >= 2 * 4.40 + 0.2:
        raise AssertionError("partial-sample quiescence fixture mismatch")
    for mutated, diagnostic, label_text in (
        (
            source.replace(
                "wait_for_menu_action_dispatch(label, baseline_dispatch_id, dispatch_confirm_deadline)",
                "wait_for_menu_action_dispatch(label, baseline_dispatch_id, menu_close_deadline)",
                1,
            ),
            "menu-action-dispatch-confirm-not-before-menu-close",
            "uncapped dispatch confirmation burning close reserve",
        ),
        (
            source.replace(
                "previous_snapshot_root=previous_root)",
                "previous_snapshot_root=None)",
                1,
            ),
            "menu-action-single-absolute-deadline-not-preserved",
            "cold first menu-close sample",
        ),
        (
            source.replace(
                "dispatch_confirm_deadline = menu_close_deadline - (\n"
                "            2 * APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS",
                "dispatch_confirm_deadline = menu_close_deadline - (\n"
                "            APP_VIEW_WARM_SNAPSHOT_REQUIRED_SECONDS"
                " + APP_VIEW_FINAL_SAMPLE_MIN_SECONDS",
                1,
            ),
            "menu-action-dispatch-confirm-not-before-menu-close",
            "dispatch confirm reserve without recovery budget",
        ),
        (
            source.replace(
                "min(destination_deadline, time.monotonic() + 10.0)",
                "min(destination_deadline, time.monotonic() + 12.0)",
                1,
            ),
            "menu-action-dispatch-confirm-not-before-menu-close",
            "menu-close window widened past 10s",
        ),
        (
            source.replace(
                "recovery_dispatch_no_sample =",
                "recovery_dispatch_no_sample_removed =",
                1,
            ),
            "menu-close-no-sample-recovery-not-bound",
            "no-sample recovery dispatch removed",
        ),
        (
            source.replace(
                "two_sample_reserve =",
                "two_sample_reserve_removed =",
                1,
            ),
            "menu-close-no-sample-recovery-not-bound",
            "pre-sample quiescence two-sample reserve removed",
        ),
        (
            source.replace(
                "False, timeout=8.0, previous_snapshot_root=previous_root",
                "False, timeout=8.0, previous_snapshot_root=None",
                1,
            ),
            "menu-close-no-sample-recovery-not-bound",
            "dismiss path cold first sample",
        ),
        (
            source.replace(
                "recovery_dispatch_partial_sample =",
                "recovery_dispatch_partial_sample_removed =",
                1,
            ),
            "menu-close-no-sample-recovery-not-bound",
            "partial-sample recovery dispatch removed",
        ),
        (
            source.replace(
                "_proof_samples_still_needed() == 2",
                "not samples",
                1,
            ),
            "menu-close-no-sample-recovery-not-bound",
            "partial-sample quiescence two-sample reserve removed",
        ),
        (
            source.replace(
                "proof_reserve_seconds=transport_recovery_floor",
                "proof_reserve_seconds=transport_proof_reserve",
                1,
            ),
            "menu-close-no-sample-recovery-not-bound",
            "transport recovery floor reverted to proof reserve",
        ),
    ):
        if mutated == source or diagnostic not in contract(mutated):
            raise AssertionError("Menu-close reserve mutation escaped: " + label_text)

    print(
        "[preflight][menu-destination-dispatch-mutations] PASS fresh dispatch wait; "
        "idempotent skip; AST-scoped baseline forwarding/reader; URI label encoding; "
        "stale ID rejection; typed failed/rejected markers; dispatch reserve cap; "
        "bounded attempt window; warm second sample; budget fixture 10/10; "
        "nonce seen-snapshot fixture; close-reserve fixture; mutations=25/25",
        flush=True,
    )



def menu_destination_snapshot_handoff_violations(source: str) -> tuple[str, ...]:
    """Require the same app-owned destination snapshot to reach the tap caller and postcondition."""
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        return ("menu-destination-snapshot-handoff-syntax:" + str(error),)
    def unique_function(name: str):
        matches = [node for node in tree.body
                   if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name]
        return matches[0] if len(matches) == 1 else None
    destination_wait = unique_function("wait_for_menu_destination")
    tap_menu = unique_function("tap_menu_action")
    tap_function = unique_function("tap")
    if destination_wait is None or tap_menu is None or tap_function is None:
        return ("menu-destination-snapshot-handoff-functions-not-unique",)
    validated_returns = [
        child for node in ast.walk(destination_wait)
        if isinstance(node, ast.If)
        and any(isinstance(candidate, ast.Call) and named(candidate.func, "menu_destination_focus_ready")
                for candidate in ast.walk(node.test))
        for statement in node.body for child in ast.walk(statement)
        if isinstance(child, ast.Return) and named(child.value, "root")
    ]
    if len(validated_returns) != 1:
        return ("menu-destination-verified-snapshot-not-returned",)
    destination_assignments = [
        statement for statement in tap_menu.body
        if isinstance(statement, ast.Assign) and len(statement.targets) == 1
        and named(statement.targets[0], "destination_root")
        and isinstance(statement.value, ast.Call) and named(statement.value.func, "wait_for_menu_destination")
    ]
    destination_returns = [
        statement for statement in tap_menu.body
        if isinstance(statement, ast.Return) and named(statement.value, "destination_root")
    ]
    if len(destination_assignments) != 1 or len(destination_returns) != 1 or destination_assignments[0].lineno >= destination_returns[0].lineno:
        return ("menu-action-verified-snapshot-not-returned",)
    skip_guards = [
        statement for statement in tap_menu.body if isinstance(statement, ast.If)
        and any(isinstance(candidate, ast.Call) and named(candidate.func, "destination_is_active")
                for candidate in ast.walk(statement.test))
    ]
    if len(skip_guards) != 1 or not any(
        isinstance(candidate, ast.Return) and named(candidate.value, "root")
        for statement in skip_guards[0].body for candidate in ast.walk(statement)
    ):
        return ("menu-action-idempotent-skip-must-return-root",)
    tap_menu_calls = [node for node in ast.walk(tap_function)
                      if isinstance(node, ast.Call) and named(node.func, "tap_menu_action")]
    forwarded_returns = [node for node in ast.walk(tap_function)
                         if isinstance(node, ast.Return) and isinstance(node.value, ast.Call)
                         and named(node.value.func, "tap_menu_action")]
    if len(tap_menu_calls) != 1 or len(forwarded_returns) != 1:
        return ("menu-action-tap-result-not-forwarded",)
    return ()


def run_menu_destination_snapshot_handoff_fixtures(source: str) -> None:
    """Mutate every edge of the verified destination-snapshot handoff and require rejection."""
    cases = (
        ("wait-destination-return", "menu-destination-verified-snapshot-not-returned"),
        ("tap-menu-return", "menu-action-verified-snapshot-not-returned"),
        ("tap-result-return", "menu-action-tap-result-not-forwarded"),
        ("already-active-return", "menu-action-idempotent-skip-must-return-root"),
    )
    for label, expected in cases:
        tree = ast.parse(source)
        if label == "wait-destination-return":
            function = _function(tree, "wait_for_menu_destination")
            returns = [
                child for node in ast.walk(function)
                if isinstance(node, ast.If)
                and any(isinstance(candidate, ast.Call) and named(candidate.func, "menu_destination_focus_ready")
                        for candidate in ast.walk(node.test))
                for statement in node.body for child in ast.walk(statement)
                if isinstance(child, ast.Return) and named(child.value, "root")
            ]
            if len(returns) != 1: raise AssertionError("expected one focus-verified root return")
            returns[0].value = ast.Constant(None)
        elif label == "tap-menu-return":
            function = _function(tree, "tap_menu_action")
            returns = [node for node in function.body if isinstance(node, ast.Return) and named(node.value, "destination_root")]
            if len(returns) != 1: raise AssertionError("expected one destination_root return")
            returns[0].value = ast.Constant(None)
        elif label == "tap-result-return":
            function = _function(tree, "tap")
            returns = [node for node in ast.walk(function)
                       if isinstance(node, ast.Return) and isinstance(node.value, ast.Call)
                       and named(node.value.func, "tap_menu_action")]
            if len(returns) != 1: raise AssertionError("expected one returned tap_menu_action call")
            returns[0].value = ast.Constant(None)
        elif label == "already-active-return":
            function = _function(tree, "tap_menu_action")
            guards = [node for node in function.body if isinstance(node, ast.If)
                      and any(isinstance(candidate, ast.Call) and named(candidate.func, "destination_is_active")
                              for candidate in ast.walk(node.test))]
            returns = [candidate for statement in guards[0].body for candidate in ast.walk(statement)
                       if isinstance(candidate, ast.Return) and named(candidate.value, "root")] if len(guards) == 1 else []
            if len(returns) != 1: raise AssertionError("expected one idempotent root return")
            returns[0].value = ast.Constant(None)
        else:
            raise AssertionError("unknown snapshot handoff fixture: " + label)
        observed = menu_destination_snapshot_handoff_violations(ast.unparse(ast.fix_missing_locations(tree)))
        if observed != (expected,):
            raise AssertionError(label + " escaped or returned the wrong diagnostic; expected="
                                 + repr((expected,)) + "; observed=" + repr(observed))
    print(
        "[preflight][menu-destination-snapshot-handoff] PASS verified app-owned root return; "
        "tap_menu_action result; tap() result; idempotent skip root; mutations=4/4",
        flush=True,
    )



def settings_home_return_contract_violations(source: str) -> tuple[str, ...]:
    """Require same-tab navigation evidence plus a fresh app-owned home DOM after Back."""
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        return ("settings-home-return-syntax:" + str(error),)
    try:
        navigation_helper = _function(tree, "settings_home_navigation_matches")
        return_helper = _function(tree, "settings_home_return_is_active")
    except AssertionError as error:
        return ("settings-home-return-helper-missing:" + str(error),)
    if [arg.arg for arg in navigation_helper.args.args] != ["snapshot", "expected_tab_id"]:
        return ("settings-home-navigation-helper-signature",)
    if [arg.arg for arg in return_helper.args.args] != ["snapshot", "root", "expected_tab_id"]:
        return ("settings-home-return-helper-signature",)

    navigation_source = ast.get_source_segment(source, navigation_helper) or ""
    navigation_requirements = (
        ('snapshot.get("tabId") == expected_tab_id', "settings-home-return-tab-identity"),
        ('snapshot.get("pageKind") == "home"', "settings-home-return-page-kind"),
        ('snapshot.get("privateMode") is False', "settings-home-return-normal-profile"),
        ('snapshot.get("activity") == "MainActivity"', "settings-home-return-main-activity"),
        ('snapshot.get("activityResumed") is True', "settings-home-return-resumed"),
        ('snapshot.get("activityForeground") is True', "settings-home-return-foreground"),
        ('snapshot.get("dockPageVisible") is False', "settings-home-return-dock-closed"),
        ('snapshot.get("chromeVisible") is True', "settings-home-return-chrome-visible"),
        ('snapshot.get("addressVisible") is True', "settings-home-return-address-visible"),
        ('snapshot.get("modalKinds") == []', "settings-home-return-no-modal"),
    )
    missing_navigation = [reason for expression, reason in navigation_requirements if expression not in navigation_source]
    if missing_navigation:
        return tuple(missing_navigation)

    return_source = ast.get_source_segment(source, return_helper) or ""
    return_requirements = (
        ("settings_home_navigation_matches(snapshot, expected_tab_id)", "settings-home-return-navigation-owner"),
        ('root.attrib.get("source") == "app-native-view-plus-webview-dom"', "settings-home-return-app-owned-source"),
        ("start_page_is_active(root)", "settings-home-return-start-page-markers"),
    )
    missing_return = [reason for expression, reason in return_requirements if expression not in return_source]
    if missing_return:
        return tuple(missing_return)

    origin_snapshot = 'settings_origin_snapshot = request_app_navigation_snapshot(timeout=3.0)'
    origin_tab = 'settings_origin_tab_id = str(settings_origin_snapshot.get("tabId") or "")'
    origin_guard = 'settings_home_navigation_matches(settings_origin_snapshot, settings_origin_tab_id)'
    menu_press = 'capture_pointer_press("Menu NQV Browser", "47-native-toolbar-liquid-touch-pressed.png")'
    if not all(item in source for item in (origin_snapshot, origin_tab, origin_guard, menu_press)):
        return ("settings-home-origin-tab-capture-missing",)
    if not (
        source.index(origin_snapshot) < source.index(menu_press)
        and source.index(origin_tab) < source.index(menu_press)
        and source.index(origin_guard) < source.index(menu_press)
    ):
        return ("settings-home-origin-tab-must-precede-menu",)

    back_anchor = 'adb("shell", "input", "keyevent", "4")\nhome_deadline = time.monotonic() + 15.0'
    if source.count(back_anchor) != 1:
        return ("settings-home-return-original-15s-deadline-required",)
    back_start = source.index(back_anchor)
    back_end = source.find('capture("49-settings-dismissed.png")', back_start)
    if back_end <= back_start:
        return ("settings-home-return-post-back-flow-missing",)
    back_source = source[back_start:back_end]
    back_requirements = (
        ("home_after_settings_snapshot = request_app_navigation_snapshot(", "settings-home-return-navigation-snapshot"),
        ("settings_home_navigation_matches(home_after_settings_snapshot, settings_origin_tab_id)", "settings-home-return-original-tab-check"),
        ("home_after_settings_root = application_ui_tree_snapshot(", "settings-home-return-app-owned-snapshot-required"),
        ('reason="settings-back-home-return"', "settings-home-return-reason-bound"),
        ("require_web_dom=True", "settings-home-return-web-dom-required"),
        ("settings_home_return_is_active(", "settings-home-return-final-postcondition"),
        ("startup_page_marker_details(home_after_settings_root)", "settings-home-return-marker-diagnostics"),
        ("[settings-back-home-return] FAIL ", "settings-home-return-log-diagnostics"),
    )
    missing_back = [reason for expression, reason in back_requirements if expression not in back_source]
    if missing_back:
        return tuple(missing_back)
    dismissed_capture = 'capture("49-settings-dismissed.png")'
    controls_capture = 'capture("36-liquid-glass-controls.png")'
    dismissed_index = source.find(dismissed_capture, back_start)
    controls_index = source.find(controls_capture, dismissed_index + len(dismissed_capture)) if dismissed_index >= 0 else -1
    if dismissed_index <= back_start or controls_index <= dismissed_index:
        return ("settings-home-return-post-capture-check-missing",)
    post_capture_source = source[dismissed_index:controls_index]
    if "home_after_settings_root = ui_tree()" in post_capture_source:
        return ("settings-home-return-second-unverified-read",)
    if "has_home_search_control(home_after_settings_root)" not in post_capture_source:
        return ("settings-home-return-post-search-control",)
    try:
        post_capture_tree = ast.parse(post_capture_source)
    except SyntaxError:
        return ("settings-home-return-post-capture-syntax",)
    post_capture_calls = [
        candidate
        for statement in ast.walk(post_capture_tree)
        if isinstance(statement, ast.If)
        for candidate in ast.walk(statement.test)
        if (
            isinstance(candidate, ast.Call)
            and named(candidate.func, "settings_home_return_is_active")
            and len(candidate.args) == 3
            and not candidate.keywords
            and named(candidate.args[0], "home_after_settings_snapshot")
            and named(candidate.args[1], "home_after_settings_root")
            and named(candidate.args[2], "settings_origin_tab_id")
        )
    ]
    if len(post_capture_calls) != 1:
        return ("settings-home-return-reuse-verified-navigation-and-root",)
    return ()


def run_startup_settings_return_mutations(source: str) -> None:
    """Reject loss of original-tab, dock, owner, home-DOM, and bounded-deadline checks."""

    def replace_function_text(function_name: str, original_text: str, mutated_text: str) -> str:
        tree = ast.parse(source)
        matches = [
            node for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == function_name
        ]
        if len(matches) != 1:
            raise AssertionError("expected one scoped helper " + function_name)
        function = matches[0]
        lines = source.splitlines(keepends=True)
        start, end = function.lineno - 1, function.end_lineno
        segment = "".join(lines[start:end])
        if segment.count(original_text) != 1:
            raise AssertionError(function_name + " mutation anchor count mismatch: " + original_text)
        return "".join(lines[:start]) + segment.replace(original_text, mutated_text, 1) + "".join(lines[end:])

    def replace_back_flow_text(original_text: str, mutated_text: str) -> str:
        back_anchor = 'adb("shell", "input", "keyevent", "4")\nhome_deadline = time.monotonic() + 15.0'
        start = source.index(back_anchor)
        end = source.index('capture("49-settings-dismissed.png")', start)
        region = source[start:end]
        if region.count(original_text) != 1:
            raise AssertionError("Settings Back flow mutation anchor count mismatch: " + original_text)
        return source[:start] + region.replace(original_text, mutated_text, 1) + source[end:]

    def replace_post_return_text(original_text: str, mutated_text: str) -> str:
        start = source.index('capture("49-settings-dismissed.png")')
        end = source.index('capture("36-liquid-glass-controls.png")', start)
        region = source[start:end]
        if original_text == "settings_home_return_is_active(home_after_settings_snapshot, home_after_settings_root, settings_origin_tab_id)":
            post_return_call_pattern = re.compile(
                r"settings_home_return_is_active\(\s*home_after_settings_snapshot\s*,"
                r"\s*home_after_settings_root\s*,\s*settings_origin_tab_id\s*\)"
            )
            matches = list(post_return_call_pattern.finditer(region))
            if len(matches) != 1:
                raise AssertionError(
                    "Settings post-return verified-call mutation anchor count mismatch: "
                    + str(len(matches))
                )
            match = matches[0]
            return (
                source[:start] + region[:match.start()] + mutated_text
                + region[match.end():] + source[end:]
            )
        if region.count(original_text) != 1:
            raise AssertionError("Settings post-return mutation anchor count mismatch: " + original_text)
        return source[:start] + region.replace(original_text, mutated_text, 1) + source[end:]

    post_start = source.index('capture("49-settings-dismissed.png")')
    post_end = source.index('capture("36-liquid-glass-controls.png")', post_start)
    post_region = source[post_start:post_end]
    post_return_call_pattern = re.compile(
        r"settings_home_return_is_active\(\s*home_after_settings_snapshot\s*,"
        r"\s*home_after_settings_root\s*,\s*settings_origin_tab_id\s*\)"
    )
    post_matches = list(post_return_call_pattern.finditer(post_region))
    if len(post_matches) != 1:
        raise AssertionError(
            "Settings post-return format fixture could not bind exactly one verified call: "
            + str(len(post_matches))
        )
    post_match = post_matches[0]
    formatted_call = (
        "settings_home_return_is_active(\n"
        "        home_after_settings_snapshot,\n"
        "        home_after_settings_root,\n"
        "        settings_origin_tab_id\n"
        ")"
    )
    formatted_source = (
        source[:post_start] + post_region[:post_match.start()] + formatted_call
        + post_region[post_match.end():] + source[post_end:]
    )
    if settings_home_return_contract_violations(formatted_source):
        raise AssertionError("Multiline Settings postcondition formatting fixture was rejected")
    print("[preflight][settings-back-home-format] PASS equivalent multiline args accepted=1/1", flush=True)

    mutations = (
        ("navigation", 'snapshot.get("tabId") == expected_tab_id', "True", "settings-home-return-tab-identity"),
        ("navigation", 'snapshot.get("dockPageVisible") is False', "True", "settings-home-return-dock-closed"),
        ("navigation", 'snapshot.get("modalKinds") == []', "True", "settings-home-return-no-modal"),
        ("return", 'root.attrib.get("source") == "app-native-view-plus-webview-dom"', "True", "settings-home-return-app-owned-source"),
        ("return", "start_page_is_active(root)", "True", "settings-home-return-start-page-markers"),
        ("back", "require_web_dom=True", "require_web_dom=False", "settings-home-return-web-dom-required"),
        ("back", 'home_after_settings_root = application_ui_tree_snapshot(', 'home_after_settings_root = ui_tree(', "settings-home-return-app-owned-snapshot-required"),
        ("back", "home_deadline = time.monotonic() + 15.0", "home_deadline = time.monotonic() + 30.0", "settings-home-return-original-15s-deadline-required"),
        ("post", "has_home_search_control(home_after_settings_root)", "True", "settings-home-return-post-search-control"),
        ("post", "settings_home_return_is_active(home_after_settings_snapshot, home_after_settings_root, settings_origin_tab_id)", "True", "settings-home-return-reuse-verified-navigation-and-root"),
        ("post", "if not has_home_search_control(home_after_settings_root) or not settings_home_return_is_active(", "home_after_settings_root = ui_tree()\nif not has_home_search_control(home_after_settings_root) or not settings_home_return_is_active(", "settings-home-return-second-unverified-read"),
    )
    for scope, original_text, mutated_text, expected_reason in mutations:
        if scope == "navigation":
            candidate = replace_function_text("settings_home_navigation_matches", original_text, mutated_text)
        elif scope == "return":
            candidate = replace_function_text("settings_home_return_is_active", original_text, mutated_text)
        elif scope == "back":
            candidate = replace_back_flow_text(original_text, mutated_text)
        elif scope == "post":
            candidate = replace_post_return_text(original_text, mutated_text)
        else:
            raise AssertionError("unknown Settings Back mutation scope: " + scope)
        observed = settings_home_return_contract_violations(candidate)
        if expected_reason not in observed:
            raise AssertionError(expected_reason + " escaped or failed for wrong reason: " + repr(observed))
    print(
        "[preflight][settings-back-home-mutations] PASS original-tab/dock/modal/owner/home-DOM; "
        "fresh app-owned tree; same-tab navigation; unchanged 15s deadline; verified-root reuse; "
        "multiline-postcondition-format-fixture=1/1; mutations=11/11",
        flush=True,
    )




def normal_profile_home_restore_contract_violations(source: str) -> tuple[str, ...]:
    """Require app-owned DOM evidence whenever private-session close restores a home tab."""
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        return ("normal-profile-home-restore-syntax:" + str(error),)
    try:
        accessibility = _function(tree, "normal_profile_accessibility_matches")
        restore = _function(tree, "wait_for_normal_profile_restore")
    except AssertionError as error:
        return ("normal-profile-home-restore-helper-missing:" + str(error),)

    accessibility_source = ast.get_source_segment(source, accessibility) or ""
    home_branch = accessibility_source.find('if expected.get("pageKind") == "home":')
    website_branch = accessibility_source.find('if expected.get("pageKind") == "website":')
    if home_branch < 0 or website_branch <= home_branch:
        return ("normal-profile-home-restore-page-kind-branch",)
    home_source = accessibility_source[home_branch:website_branch]
    if 'root.attrib.get("source") == "app-native-view-plus-webview-dom"' not in home_source:
        return ("normal-profile-home-restore-app-owned-source",)
    if "start_page_is_active(root)" not in home_source:
        return ("normal-profile-home-restore-start-page-markers",)

    restore_source = ast.get_source_segment(source, restore) or ""
    restore_requirements = (
        ("deadline = time.monotonic() + timeout", "normal-profile-home-restore-original-deadline"),
        ('if expected.get("pageKind") == "home":', "normal-profile-home-restore-home-branch"),
        ("remaining_for_home_snapshot = deadline - time.monotonic()", "normal-profile-home-restore-remaining-budget"),
        ('reason="normal-profile-home-restore"', "normal-profile-home-restore-reason"),
        ("root = application_ui_tree_snapshot(", "normal-profile-home-restore-app-owned-snapshot"),
        ("timeout=min(12.0, remaining_for_home_snapshot)", "normal-profile-home-restore-bounded-timeout"),
        ("require_web_dom=True", "normal-profile-home-restore-web-dom"),
        ("else:\n                    root = ui_tree()", "normal-profile-website-retains-uiautomator"),
    )
    missing = [reason for expression, reason in restore_requirements if expression not in restore_source]
    if missing:
        return tuple(missing)
    return ()


def run_normal_profile_home_restore_mutations(source: str) -> None:
    """Mutation-test home restore's owner/source/DOM and original timeout budget."""
    def replace_helper_text(function_name: str, original_text: str, mutated_text: str) -> str:
        tree = ast.parse(source)
        function = _function(tree, function_name)
        lines = source.splitlines(keepends=True)
        start, end = function.lineno - 1, function.end_lineno
        segment = "".join(lines[start:end])
        if segment.count(original_text) != 1:
            raise AssertionError(function_name + " mutation anchor mismatch: " + original_text)
        return "".join(lines[:start]) + segment.replace(original_text, mutated_text, 1) + "".join(lines[end:])

    mutations = (
        ("accessibility", 'root.attrib.get("source") == "app-native-view-plus-webview-dom"', "True", "normal-profile-home-restore-app-owned-source"),
        ("restore", "root = application_ui_tree_snapshot(", "root = ui_tree(", "normal-profile-home-restore-app-owned-snapshot"),
        ("restore", "require_web_dom=True", "require_web_dom=False", "normal-profile-home-restore-web-dom"),
        ("restore", "timeout=min(12.0, remaining_for_home_snapshot)", "timeout=30.0", "normal-profile-home-restore-bounded-timeout"),
    )
    for scope, original_text, mutated_text, expected_reason in mutations:
        helper = "normal_profile_accessibility_matches" if scope == "accessibility" else "wait_for_normal_profile_restore"
        candidate = replace_helper_text(helper, original_text, mutated_text)
        observed = normal_profile_home_restore_contract_violations(candidate)
        if expected_reason not in observed:
            raise AssertionError(expected_reason + " escaped or failed for wrong reason: " + repr(observed))
    print(
        "[preflight][normal-profile-home-restore-mutations] PASS app-owned source/DOM; same deadline; "
        "home-only native snapshot route; mutations=4/4",
        flush=True,
    )


def startup_settings_pointer_flow_violations(source: str) -> tuple[str, ...]:
    """Require the startup Settings press capture to use the live measured menu target."""
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        return ("startup-settings-press-flow-syntax:" + str(error),)
    settings_return_violations = settings_home_return_contract_violations(source)
    if settings_return_violations:
        return settings_return_violations

    def call_of(statement: ast.stmt, name: str) -> ast.Call | None:
        if (
            isinstance(statement, ast.Expr)
            and isinstance(statement.value, ast.Call)
            and named(statement.value.func, name)
        ):
            return statement.value
        return None

    def literal(node: ast.AST, expected: object) -> bool:
        return isinstance(node, ast.Constant) and node.value == expected

    menu_open_markers = [
        index for index, statement in enumerate(tree.body)
        if (
            (call := call_of(statement, "capture")) is not None
            and call.args and literal(call.args[0], "47-native-toolbar-menu-open.png")
        )
    ]
    if len(menu_open_markers) != 1:
        return ("startup-settings-press-flow-unique-menu-open-marker",)

    marker_index = menu_open_markers[0]
    flow = tree.body[marker_index + 1:marker_index + 5]
    if len(flow) != 4:
        return ("startup-settings-press-route-incomplete",)

    resolve_statement, pointer_statement, tap_statement, postcondition_statement = flow
    if not (
        isinstance(resolve_statement, ast.Assign)
        and len(resolve_statement.targets) == 1
        and isinstance(resolve_statement.targets[0], ast.Tuple)
        and len(resolve_statement.targets[0].elts) == 2
        and named(resolve_statement.targets[0].elts[0], "settings_press_point")
        and named(resolve_statement.targets[0].elts[1], "_")
        and isinstance(resolve_statement.value, ast.Call)
        and named(resolve_statement.value.func, "scroll_menu_until_visible")
        and resolve_statement.value.args
        and literal(resolve_statement.value.args[0], "Cài đặt")
        and {
            keyword.arg: keyword.value
            for keyword in resolve_statement.value.keywords
            if keyword.arg is not None
        }.get("max_swipes") is not None
        and literal({
            keyword.arg: keyword.value
            for keyword in resolve_statement.value.keywords
            if keyword.arg is not None
        }["max_swipes"], 16)
        and literal({
            keyword.arg: keyword.value
            for keyword in resolve_statement.value.keywords
            if keyword.arg is not None
        }.get("exact_only"), True)
        and literal({
            keyword.arg: keyword.value
            for keyword in resolve_statement.value.keywords
            if keyword.arg is not None
        }.get("return_observation"), True)
    ):
        return ("startup-settings-press-route-incomplete",)

    pointer_call = call_of(pointer_statement, "capture_pointer_press")
    if not (
        pointer_call is not None
        and len(pointer_call.args) >= 2
        and literal(pointer_call.args[0], "Cài đặt")
        and literal(pointer_call.args[1], "48-menu-settings-liquid-touch-pressed.png")
        and any(
            keyword.arg == "point" and named(keyword.value, "settings_press_point")
            for keyword in pointer_call.keywords
        )
    ):
        return ("startup-settings-press-route-incomplete",)

    tap_call = (
        tap_statement.value
        if isinstance(tap_statement, ast.Assign)
        and len(tap_statement.targets) == 1
        and named(tap_statement.targets[0], "settings_destination")
        and isinstance(tap_statement.value, ast.Call)
        and named(tap_statement.value.func, "tap")
        else None
    )
    if not (tap_call is not None and tap_call.args and literal(tap_call.args[0], "Cài đặt")):
        return ("startup-settings-press-route-incomplete",)
    postcondition_call = (
        postcondition_statement.test.operand
        if isinstance(postcondition_statement, ast.If)
        and isinstance(postcondition_statement.test, ast.UnaryOp)
        and isinstance(postcondition_statement.test.op, ast.Not)
        and isinstance(postcondition_statement.test.operand, ast.Call)
        and named(postcondition_statement.test.operand.func, "destination_is_active")
        else None
    )
    if not (
        postcondition_call is not None and len(postcondition_call.args) == 2
        and literal(postcondition_call.args[0], "Cài đặt")
        and named(postcondition_call.args[1], "settings_destination")
    ):
        return ("startup-settings-postcondition-must-use-verified-snapshot",)
    handoff_violations = menu_destination_snapshot_handoff_violations(source)
    if handoff_violations:
        return handoff_violations

    try:
        helper = _function(tree, "capture_pointer_press")
    except AssertionError:
        return ("startup-settings-pointer-helper-missing",)
    helper_parameters = [argument.arg for argument in helper.args.args]
    if not helper_parameters or helper_parameters[-1] != "point":
        return ("startup-settings-pointer-helper-does-not-accept-resolved-point",)
    if (
        not helper.args.defaults
        or not isinstance(helper.args.defaults[-1], ast.Constant)
        or helper.args.defaults[-1].value is not None
    ):
        return ("startup-settings-pointer-point-default-must-preserve-generic-lookup",)

    optional_lookup_branches = [
        node for node in ast.walk(helper)
        if (
            isinstance(node, ast.If)
            and isinstance(node.test, ast.Compare)
            and named(node.test.left, "point")
            and len(node.test.ops) == 1
            and isinstance(node.test.ops[0], ast.Is)
            and len(node.test.comparators) == 1
            and literal(node.test.comparators[0], None)
        )
    ]
    locate_calls = [
        node for node in ast.walk(helper)
        if isinstance(node, ast.Call) and named(node.func, "locate")
    ]
    if (
        len(optional_lookup_branches) != 1
        or len(locate_calls) != 1
        or locate_calls[0] not in set(ast.walk(optional_lookup_branches[0]))
    ):
        return ("startup-settings-pointer-helper-must-use-resolved-point-without-second-lookup",)

    held_calls = [
        node for node in ast.walk(helper)
        if isinstance(node, ast.Call) and named(node.func, "capture_held_coordinates")
    ]
    def point_index(node: ast.AST, index: int) -> bool:
        return (
            isinstance(node, ast.Subscript)
            and named(node.value, "point")
            and literal(node.slice, index)
        )
    if not (
        len(held_calls) == 1
        and len(held_calls[0].args) >= 3
        and point_index(held_calls[0].args[0], 0)
        and point_index(held_calls[0].args[1], 1)
    ):
        return ("startup-settings-pointer-helper-must-hold-the-resolved-center",)
    return ()


def run_startup_settings_pointer_flow_mutations(source: str) -> None:
    """Prove that bypassing scroll resolution or its exact point is rejected."""
    tree = ast.parse(source)
    markers = [
        index for index, statement in enumerate(tree.body)
        if (
            isinstance(statement, ast.Expr)
            and isinstance(statement.value, ast.Call)
            and named(statement.value.func, "capture")
            and statement.value.args
            and isinstance(statement.value.args[0], ast.Constant)
            and statement.value.args[0].value == "47-native-toolbar-menu-open.png"
        )
    ]
    if len(markers) != 1:
        raise AssertionError("startup Settings flow mutation could not bind its unique menu-open marker")
    resolve_statement = tree.body[markers[0] + 1]
    lines = source.splitlines()
    without_scroll = "\n".join(
        lines[:resolve_statement.lineno - 1] + lines[resolve_statement.end_lineno:]
    )
    violations = startup_settings_pointer_flow_violations(without_scroll)
    if "startup-settings-press-route-incomplete" not in violations:
        raise AssertionError(
            "Removing startup scroll_menu_until_visible escaped the Settings press-flow mutation: "
            + repr(violations)
        )

    without_resolved_point = source.replace(
        "point=settings_press_point",
        "point=None",
        1,
    )
    if without_resolved_point == source:
        raise AssertionError("Resolved Settings point mutation did not change the live harness source")
    violations = startup_settings_pointer_flow_violations(without_resolved_point)
    if "startup-settings-press-route-incomplete" not in violations:
        raise AssertionError(
            "Discarding the measured Settings center escaped the pointer-flow mutation: "
            + repr(violations)
        )
    without_snapshot_postcondition = source.replace(
        'destination_is_active("Cài đặt", settings_destination)',
        'destination_is_active("Cài đặt")',
        1,
    )
    if without_snapshot_postcondition == source:
        raise AssertionError("Settings snapshot postcondition mutation did not change the harness")
    violations = startup_settings_pointer_flow_violations(without_snapshot_postcondition)
    if violations != ("startup-settings-postcondition-must-use-verified-snapshot",):
        raise AssertionError("Dropping the app-owned Settings snapshot escaped mutation: " + repr(violations))


def run_warm_snapshot_receipt_reconciliation_mutations(source: str) -> None:
    baseline = contract(source)
    if baseline:
        raise AssertionError(
            "warm receipt reconciliation baseline contract failed: " + repr(baseline)
        )

    # The embedded runtime repeats the same argv in positive fixtures and
    # diagnostic checks. Bind the mutation to the one adb_reader call inside
    # the production receipt-reader function, not to a global text occurrence.
    def mutate_receipt_reader_to_broadcast() -> str:
        mutation_tree = ast.parse(source)
        receipt_reader = _function(
            mutation_tree, "_read_warm_snapshot_receipt_after_transport_timeout"
        )
        reader_calls = [
            node for node in ast.walk(receipt_reader)
            if isinstance(node, ast.Call) and named(node.func, "adb_reader")
        ]
        if len(reader_calls) != 1:
            raise AssertionError(
                "receipt reader AST mutation expected exactly one adb_reader call; "
                "found=" + str(len(reader_calls))
            )
        expected_reader_argv = ast.parse(
            '["shell", "run-as", package, "cat", receipt_path]', mode="eval"
        ).body
        reader_call = reader_calls[0]
        if (
            len(reader_call.args) != 1
            or ast.dump(reader_call.args[0], include_attributes=False)
                != ast.dump(expected_reader_argv, include_attributes=False)
        ):
            raise AssertionError(
                "unique receipt reader must retain the exact read-only nonce-scoped argv"
            )
        reader_call.args[0] = ast.parse(
            '["shell", "am", "broadcast", "-a", package, receipt_path]',
            mode="eval",
        ).body
        ast.fix_missing_locations(mutation_tree)
        return ast.unparse(mutation_tree)

    mutations = (
        (
            "receipt path remains same nonce",
            "_read_warm_snapshot_receipt_after_transport_timeout(\n                    package, receipt_path, nonobservation_deadline\n                )",
            "_read_warm_snapshot_receipt_after_transport_timeout(\n                    package, cache_path, nonobservation_deadline\n                )",
        ),
        (
            "receipt timeout derives from original deadline",
            "app_view_warm_snapshot_receipt_reconcile_timeout(\n        deadline - time.monotonic()\n    )",
            "app_view_warm_snapshot_receipt_reconcile_timeout(4.0)",
        ),
        (
            "reconciliation is restricted to timed-out dispatch",
            "if warm_dispatch_timed_out:\n                receipt_output = _read_warm_snapshot_receipt_after_transport_timeout(",
            "if False:\n                receipt_output = _read_warm_snapshot_receipt_after_transport_timeout(",
        ),
    )
    for label, before, after in mutations:
        if source.count(before) != 1:
            raise AssertionError(label + " mutation anchor must match exactly once")
        mutated = source.replace(before, after, 1)
        violations = contract(mutated)
        if violations != ("menu-warm-snapshot-receipt-reconciliation-missing",):
            raise AssertionError(
                label + " mutation rejected for the wrong reason: " + repr(violations)
            )

    read_only_violations = contract(mutate_receipt_reader_to_broadcast())
    if read_only_violations != ("menu-warm-snapshot-receipt-reconciliation-missing",):
        raise AssertionError(
            "AST-bound read-only receipt-reader mutation escaped or failed for the wrong reason: "
            + repr(read_only_violations)
        )
    print(
        "[preflight][warm-snapshot-receipt-reconcile-mutations] PASS "
        "same-nonce/original-deadline/transport-gate=3/3; "
        "AST-bound read-only receipt-reader=1/1",
        flush=True,
    )


def main() -> None:
    if (not HARNESS.is_file() or not POLICY.is_file() or
            not MENU_SCROLL_POLICY.is_file() or not MAIN_ACTIVITY.is_file()):
        raise SystemExit("menu-state, menu-scroll, or MainActivity dispatch preflight source is missing")
    match = EMBEDDED_RE.search(HARNESS.read_text(encoding="utf-8"))
    if not match:
        raise SystemExit("could not locate live embedded acceptance Python")
    embedded = match.group(1)
    menu_scroll_policy_source = MENU_SCROLL_POLICY.read_text(encoding="utf-8")
    reason_violations = menu_scroll_reason_binding_violations(
        embedded, menu_scroll_policy_source
    )
    if reason_violations:
        raise AssertionError("menu-scroll reason registry is not aligned with live harness: " + repr(reason_violations))
    run_menu_scroll_reason_binding_mutations(embedded, menu_scroll_policy_source)
    route_helper_violations = menu_action_route_acceptance_helper_violations(embedded)
    if route_helper_violations:
        raise AssertionError("menu action route acceptance helper is stale: " + repr(route_helper_violations))
    run_menu_action_route_acceptance_mutations(embedded)
    startup_flow_violations = startup_settings_pointer_flow_violations(embedded)
    if startup_flow_violations:
        raise AssertionError("startup Settings press flow is incomplete: " + repr(startup_flow_violations))
    run_startup_settings_pointer_flow_mutations(embedded)
    settings_return_violations = settings_home_return_contract_violations(embedded)
    if settings_return_violations:
        raise AssertionError("Settings Back acceptance contract is incomplete: " + repr(settings_return_violations))
    run_startup_settings_return_mutations(embedded)
    normal_restore_violations = normal_profile_home_restore_contract_violations(embedded)
    if normal_restore_violations:
        raise AssertionError("Normal-profile home restore contract is incomplete: " + repr(normal_restore_violations))
    run_normal_profile_home_restore_mutations(embedded)
    handoff_violations = menu_destination_snapshot_handoff_violations(embedded)
    if handoff_violations:
        raise AssertionError("menu destination snapshot handoff is incomplete: " + repr(handoff_violations))
    run_menu_destination_snapshot_handoff_fixtures(embedded)

    # 768: visual licences capture must scroll the licence-exception heading
    # into its measured ScrollView viewport before capturing. Live timeline:
    # gallery 9/32, licences screen showed libraries, heading below fold in
    # one giant TextView whose snapshot text is truncated to 220 chars and
    # whose bounds exceed the screen, so it could never be proven visible.
    def visual_licenses_violations(harness_src, activity_src):
        violations = []
        scroll_at = harness_src.find('scroll_container_description="Danh sách nguồn và giấy phép"')
        capture_at = harness_src.find('"licenses", "Giấy phép"')
        if scroll_at < 0 or capture_at < 0 or scroll_at > capture_at:
            violations.append("licenses-scroll-proof-before-capture")
        if 'expected="NGOẠI LỆ GIẤY PHÉP"' not in harness_src:
            violations.append("licenses-expected-heading-weakened")
        if 'contentDescription = "Danh sách nguồn và giấy phép"' not in activity_src:
            violations.append("licenses-scroll-container-description")
        if 'message.split("\\n\\n").forEachIndexed' not in activity_src:
            violations.append("licenses-paragraph-nodes")
        return violations

    activity_source = MAIN_ACTIVITY.read_text(encoding="utf-8")
    licenses_violations = visual_licenses_violations(embedded, activity_source)
    if licenses_violations:
        raise AssertionError("visual licences scroll proof incomplete: " + repr(licenses_violations))
    # Fixture: giant truncated node cannot prove the heading; split heading
    # node inside the viewport can; removing scroll/container must fail.
    giant_text = ("THƯ VIỆN / PHỤ THUỘC ĐANG DÙNG " + "x" * 300)[:220]
    assert "NGOẠI LỆ GIẤY PHÉP" not in giant_text
    heading_node = "NGOẠI LỆ GIẤY PHÉP — THÀNH PHẦN ĐỘC QUYỀN (KHÔNG PHẢI FOSS)"
    assert "NGOẠI LỆ GIẤY PHÉP" in heading_node[:220]
    for mutated_harness, mutated_activity in (
        (embedded.replace('scroll_container_description="Danh sách nguồn và giấy phép"', 'scroll_container_description=None'), activity_source),
        (embedded, activity_source.replace('contentDescription = "Danh sách nguồn và giấy phép"', 'contentDescription = None')),
        (embedded.replace('expected="NGOẠI LỆ GIẤY PHÉP"', 'expected="THƯ VIỆN"'), activity_source),
    ):
        if not visual_licenses_violations(mutated_harness, mutated_activity):
            raise AssertionError("visual licences mutation escaped: scroll/container/expected must stay locked")
    print("[preflight][visual-licenses-scroll] PASS live768 gallery9/32 heading-below-fold; paragraph-nodes; scroll-proof-before-capture; mutations=3/3", flush=True)

    run_fixtures()
    # 760: Settings home render proof must use first-viewport markers.
    # The search-engine label and the Light/Dark/video switches sit
    # below the Playback group; requiring them in the destination
    # sample or the first dump left a rendered panel partial until
    # the deadline on short viewports. They remain asserted in their
    # own measured viewports later in the section.
    policy_source = POLICY.read_text(encoding="utf-8")
    if (
        '("phát nền và đa phương tiện", "công cụ tìm kiếm mặc định")'
        not in policy_source
        or 'require_text("Chuyển đổi Kính Sáng và Kính Tối", attempts=12)\n'
        'require_text("Bật hoặc tắt thanh công cụ video", attempts=12)'
        in embedded
    ):
        raise AssertionError(
            "Settings home render proof regressed to below-fold markers (760)"
        )
    policy_tree = ast.parse(policy_source)
    action_map_nodes = [
        node.value for node in policy_tree.body
        if isinstance(node, ast.Assign)
        and any(named(target, "MENU_DESTINATION_ACTIONS") for target in node.targets)
        and isinstance(node.value, ast.Dict)
    ]
    dispatch_map_nodes = [
        node.value for node in policy_tree.body
        if isinstance(node, ast.Assign)
        and any(named(target, "MENU_DESTINATION_DISPATCH_LABELS") for target in node.targets)
        and isinstance(node.value, ast.Dict)
    ]
    harness_tree = ast.parse(embedded)
    action_set_nodes = [
        node.value for node in harness_tree.body
        if isinstance(node, ast.Assign)
        and any(named(target, "MENU_ACTIONS") for target in node.targets)
        and isinstance(node.value, ast.Set)
    ]
    if len(action_map_nodes) != 1 or len(dispatch_map_nodes) != 1 or len(action_set_nodes) != 1:
        raise AssertionError("menu action map, dispatch label map, and runtime allowlist assignments must be unique")
    policy_action_keys = {
        key.value for key in action_map_nodes[0].keys if isinstance(key, ast.Constant)
    }
    runtime_action_keys = {
        key.value for key in action_set_nodes[0].elts if isinstance(key, ast.Constant)
    }
    if runtime_action_keys != policy_action_keys:
        raise AssertionError(
            "every live menu action requires exactly one destination outcome: "
            + repr({"missing": sorted(runtime_action_keys - policy_action_keys),
                    "unexpected": sorted(policy_action_keys - runtime_action_keys)})
        )
    dispatch_action_keys = {
        key.value for key in dispatch_map_nodes[0].keys if isinstance(key, ast.Constant)
    }
    if dispatch_action_keys != policy_action_keys:
        raise AssertionError(
            "every menu action needs an exact dispatch label: "
            + repr({"missing": sorted(policy_action_keys - dispatch_action_keys),
                    "unexpected": sorted(dispatch_action_keys - policy_action_keys)})
        )
    run_main_activity_dismiss_dispatch_fixtures(
        MAIN_ACTIVITY.read_text(encoding="utf-8")
    )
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
    shared_retry_violations = menu_shared_fresh_nonce_retry_contract_violations(embedded)
    if shared_retry_violations:
        raise AssertionError(
            "menu command/deferred-HWUI retry budget is split: " + repr(shared_retry_violations)
        )
    run_menu_shared_fresh_nonce_retry_mutations(embedded)
    target_lookup_violations = menu_action_accessibility_target_violations(embedded)
    if target_lookup_violations:
        raise AssertionError(
            "live menu action accessibility resolver is incomplete: " + repr(target_lookup_violations)
        )
    run_menu_action_accessibility_target_mutations(embedded)
    run_menu_action_accessibility_target_fixtures(embedded)
    run_destination_dispatch_contract_mutations(embedded)
    embedded_mutation_count = run_embedded_mutation_fixtures(embedded)
    run_warm_snapshot_receipt_reconciliation_mutations(embedded)
    run_menu_confirmation_mutation_fixtures(embedded)
    run_live_scroll_menu_target_fixture(embedded)
    run_menu_snapshot_source_transition_fixture(embedded)

    menu_scroll_tree = ast.parse(MENU_SCROLL_POLICY.read_text(encoding="utf-8"))
    menu_scroll_binding_violations = direct_call_binding_violations(menu_scroll_tree)
    if menu_scroll_binding_violations:
        raise AssertionError(
            "menu scroll policy call binding contract is incomplete: "
            + repr(menu_scroll_binding_violations)
        )
    # Diagnostic publication is scoped to the exact Dialog session: a
    # bounded buffer's truncated older history, stream lag for the new
    # instance, and an offset before layout are pending, never ready and
    # never terminal classification errors.  Removing the window scope or
    # either pending reason must be caught here.
    menu_scroll_policy_text = MENU_SCROLL_POLICY.read_text(encoding="utf-8")

    def publication_window_violations(candidate):
        violations = []
        if "def _menu_scroll_publication_window(" not in candidate:
            violations.append("publication-window-helper")
        if "window_text = _menu_scroll_publication_window(log_text, expected_instance)" not in candidate:
            violations.append("publication-window-applied")
        if '"expected Dialog instance not yet published"' not in candidate:
            violations.append("stream-lag-pending")
        if '"offset published before layout"' not in candidate:
            violations.append("offset-before-layout-pending")
        if 'session["rawScrollY"] = new_y' not in candidate:
            violations.append("overscroll-raw-chain")
        if 'session["scrollY"] = min(max(new_y, 0), max_y)' not in candidate:
            violations.append("overscroll-clamp")
        if 'if session["lastOffset"] == (old_y, new_y, max_y):' not in candidate:
            violations.append("duplicate-offset-idempotent")
        if 'session["lastOffset"] = (old_y, new_y, max_y)' not in candidate:
            violations.append("duplicate-offset-recorded")
        return tuple(violations)

    if publication_window_violations(menu_scroll_policy_text):
        raise AssertionError(
            "menu diagnostic publication window contract is incomplete: "
            + repr(publication_window_violations(menu_scroll_policy_text))
        )
    for anchor, violation in (
        (
            "window_text = _menu_scroll_publication_window(log_text, expected_instance)",
            "publication-window-applied",
        ),
        ('"expected Dialog instance not yet published"', "stream-lag-pending"),
        ('"offset published before layout"', "offset-before-layout-pending"),
        ('session["rawScrollY"] = new_y', "overscroll-raw-chain"),
        ('session["scrollY"] = min(max(new_y, 0), max_y)', "overscroll-clamp"),
        ('if session["lastOffset"] == (old_y, new_y, max_y):', "duplicate-offset-idempotent"),
        ('session["lastOffset"] = (old_y, new_y, max_y)', "duplicate-offset-recorded"),
    ):
        mutated_policy = menu_scroll_policy_text.replace(anchor, "window_text = log_text")
        if violation not in publication_window_violations(mutated_policy):
            raise AssertionError(
                "Removing menu diagnostic publication scope escaped mutation: " + violation
            )
    menu_signature = _function(menu_scroll_tree, "menu_scroll_signature_changed")
    menu_signature_parameters = [
        argument.arg for argument in menu_signature.args.posonlyargs + menu_signature.args.args
    ]
    if menu_signature_parameters != ["previous_signature", "current_signature"]:
        raise AssertionError("menu scroll signature API changed unexpectedly: " + repr(menu_signature_parameters))

    tracker = MenuStateObservationTracker()
    assert tracker.observe("closed", ("visible-menu-button", "bounds-1")) == "unknown"
    assert tracker.observe("closed", ("visible-menu-button", "bounds-1")) == "closed"
    print(
        "[preflight][menu-state-contract] PASS live-classifier-title-only-mutation; "
        "title-only-to-full-menu-transition; stable-closed=2; "
        "partial-deadline=TIMEOUT_UI_OBSERVATION; call-binding-audit=embedded+menu-scroll-policy; "
        f"AST-mutations={embedded_mutation_count}/{embedded_mutation_count}; helper-import-mutations=2/2; all-menu-action-destination-map=PASS; "
        "all-menu-action-dispatch-labels=PASS; accessibility-label-aliases=PASS; dynamic-status=PASS; "
        "fresh-dispatch-id=PASS; menu-confirmation-budget/HWUI/nonce/owner/terminal=PASS; idempotent-skip-policy=PASS; "
        "menu-scroll-reason-bindings=PASS; menu-action-route-acceptance=3-arg-baseline; "
        "live-scroll-menu-target-call=PASS; scroll-provider-deadline-forwarding=PASS; "
        "scroll-deadline-mutations=2/2; startup-settings-scroll-resolved-press=PASS; "
        "startup-settings-flow-mutations=3/3; settings-back-home-mutations=11/11; normal-profile-home-restore-mutations=4/4; startup-settings-snapshot-handoff-mutations=4/4; "
        "menu-destination-snapshot-handoff=PASS; "
        "shared-command+HWUI-fresh-nonce-budget=one; shared-state-mutations=4/4; "
        "warm-timeout-receipt-reconciliation=PASS; #1333-provider-fixture=PASS",
        flush=True,
    )


if __name__ == "__main__":
    main()
