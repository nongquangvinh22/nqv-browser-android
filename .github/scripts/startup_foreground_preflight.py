#!/usr/bin/env python3
"""Preflight for the live startup foreground, receiver-owner and parser contracts."""
import ast
import re
from pathlib import Path

HARNESS = Path(".github/scripts/verify-emulator-ui.sh")
POLICY = Path(".github/scripts/startup_foreground_policy.py")
MAIN_ACTIVITY = Path("app/src/main/java/vn/nongquangvinh/nqvbrowser/MainActivity.kt")
EMBEDDED_RE = re.compile(
    r"(?ms)^PYTHONUNBUFFERED=1 python3 -u - <<'PY'\r?\n(.*?)^[ \t]*PY[ \t]*$"
)


def _calls(scope, name):
    return [
        node for node in ast.walk(scope)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == name
    ]


def policy_contract_violations(source):
    try:
        tree = ast.parse(source, filename="startup_foreground_policy.py")
    except SyntaxError as error:
        return ("startup-policy-syntax:" + str(error),)
    functions = {
        node.name: node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    required = (
        "parse_startup_foreground_process_pids",
        "_matches_package_executable",
        "startup_foreground_window_output_excerpt",
        "parse_startup_foreground_resumed_activity",
        "parse_startup_foreground_window_focus",
        "startup_foreground_owner_evidence_matches",
        "startup_foreground_stable_signature",
        "startup_foreground_owner_identity_matches",
        "startup_foreground_two_sample_guard",
        "classify_startup_foreground_sample",
        "run_startup_foreground_fixtures",
    )
    missing = [name for name in required if name not in functions]
    if missing:
        return ("startup-foreground-policy-functions-missing:" + ",".join(missing),)
    if "home_copyright" not in source:
        return ("startup-home-copyright-policy-marker-missing",)
    owner_evidence_source = ast.get_source_segment(source, functions["startup_foreground_owner_evidence_matches"]) or ""
    nonce_priority_return = 'return ("snapshot-receipt-nonce-mismatch",)'
    first_owner_problem = owner_evidence_source.find("problems.append(")
    if (
        nonce_priority_return not in owner_evidence_source
        or first_owner_problem < 0
        or owner_evidence_source.find(nonce_priority_return) >= first_owner_problem
    ):
        return ("startup-foreground-nonce-priority-guard-missing",)
    fixture_source = ast.get_source_segment(source, functions["run_startup_foreground_fixtures"]) or ""
    if (
        'candidate.setdefault("snapshot-receipt-request-id", candidate["snapshot-request-id"])' not in fixture_source
        or "stale_nonce_actual" not in fixture_source
        or "stale_nonce_expected" not in fixture_source
    ):
        return ("startup-foreground-fixture-preserves-receipt-nonce-missing",)

    resumed_parser_source = ast.get_source_segment(source, functions["parse_startup_foreground_resumed_activity"]) or ""
    if "mTopResumedActivity" not in resumed_parser_source:
        return ("startup-foreground-api37-resumed-parser-missing",)
    process_parser = functions["parse_startup_foreground_process_pids"]
    process_parser_source = ast.get_source_segment(source, process_parser) or ""
    if 'if "ProcessRecord" not in line' not in process_parser_source:
        return ("startup-foreground-activity-process-parser-missing",)
    if not _calls(process_parser, "_matches_package_executable"):
        return ("startup-ps-executable-token-binding-missing",)

    for token, reason in (
        ("receiver-snapshot-pid-mismatch", "startup-foreground-receiver-pid-binding-missing"),
        ("receiver-snapshot-process-instance-mismatch", "startup-foreground-process-generation-binding-missing"),
        ("receiver-snapshot-activity-instance-mismatch", "startup-foreground-activity-instance-binding-missing"),
        ("snapshot-receipt-nonce-mismatch", "startup-foreground-receipt-nonce-binding-missing"),
        ("receiver-generation-timestamps-stale", "startup-foreground-receiver-generation-freshness-missing"),
        ("startup-snapshot-nonce-not-fresh", "startup-foreground-snapshot-nonce-freshness-missing"),
    ):
        if token not in source:
            return (reason,)
    classifier = functions["classify_startup_foreground_sample"]
    classifier_source = ast.get_source_segment(source, classifier) or ""
    if "for source_name, source_pids in (" not in classifier_source or "if source_pids and pid not in source_pids:" not in classifier_source:
        return ("startup-foreground-external-pid-mismatch-guard-missing",)
    for source_binding in (
        '("activity-manager", activity_manager_pids)',
        '("ps", ps_pids)',
        '("pidof", pidof_pids)',
    ):
        if source_binding not in classifier_source:
            return ("startup-foreground-external-pid-mismatch-guard-missing",)
    if "empty-success-but-" not in classifier_source or '"-confirmed"' not in classifier_source:
        return ("startup-foreground-empty-pidof-corroboration-missing",)
    if "receiver-snapshot+activity+window-focus" not in classifier_source:
        return ("startup-foreground-receiver-correlated-proof-mode-missing",)
    if "start-page-ready-receiver-correlated" not in classifier_source:
        return ("startup-foreground-receiver-correlated-ready-state-missing",)
    signature_source = ast.get_source_segment(source, functions["startup_foreground_stable_signature"]) or ""
    if "process_evidence_mode" not in signature_source:
        return ("startup-foreground-signature-process-proof-mode-missing",)
    tracker = next((node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "StartupForegroundTracker"), None)
    tracker_source = ast.get_source_segment(source, tracker) if tracker else ""
    if '("start-page-ready", "start-page-ready-receiver-correlated")' not in (tracker_source or ""):
        return ("startup-foreground-tracker-receiver-correlated-state-missing",)
    for name in ("parse_startup_foreground_process_pids", "parse_startup_foreground_resumed_activity",
                 "parse_startup_foreground_window_focus", "startup_foreground_owner_evidence_matches",
                 "startup_foreground_stable_signature"):
        if not _calls(classifier, name):
            return ("startup-foreground-classifier-call-missing:" + name,)
    process_parse_at = classifier_source.find("process_evidence = parse_startup_foreground_process_pids(")
    pid_gate_at = classifier_source.find("elif int(pid_returncode) == 1")
    if process_parse_at < 0 or pid_gate_at < 0 or process_parse_at > pid_gate_at:
        return ("startup-foreground-process-evidence-before-pidof-gate-missing",)
    tracker = next((node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "StartupForegroundTracker"), None)
    if tracker is None:
        return ("startup-foreground-tracker-missing",)
    observe = next((node for node in tracker.body if isinstance(node, ast.FunctionDef) and node.name == "observe"), None)
    if observe is None or not _calls(observe, "startup_foreground_owner_identity_matches"):
        return ("startup-stable-owner-identity-guard-missing",)
    if not _calls(observe, "startup_foreground_two_sample_guard"):
        return ("startup-stable-owner-two-sample-call-missing",)
    if "stable_samples < required_samples" not in source or "previous_signature == current_signature" not in source:
        return ("startup-stable-owner-two-sample-guard-semantics-missing",)
    return ()


def contract_violations(source):
    try:
        tree = ast.parse(source, filename="verify-emulator-ui.sh::startup-runtime")
    except SyntaxError as error:
        return ("startup-runtime-syntax:" + str(error),)
    functions = {
        node.name: node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    wait = functions.get("wait_for_start_page_until_ready")
    if wait is None:
        return ("startup-readiness-wait-function-missing",)
    app_calls = _calls(wait, "application_ui_tree_snapshot")
    if len(app_calls) != 1:
        return ("startup-requires-app-owned-snapshot",)

    # Inspect the actual AST literals rather than source quote style. ast.unparse()
    # normalizes quotes, so text matching '"home_copyright"' falsely reported this
    # invariant as broken for unrelated runtime mutations.
    marker_details = functions.get("startup_page_marker_details")
    home_copyright_entries = [
        (key, value)
        for node in ast.walk(marker_details) if isinstance(node, ast.Dict)
        for key, value in zip(node.keys, node.values)
        if isinstance(key, ast.Constant) and key.value == "home_copyright"
    ] if marker_details else []
    has_copyright_literal = bool(marker_details) and any(
        isinstance(node, ast.Constant) and node.value == "© Nông Quang Vinh"
        for node in ast.walk(marker_details)
    )
    if len(home_copyright_entries) != 1 or not has_copyright_literal:
        return ("startup-home-copyright-extractor-missing",)

    active_home = functions.get("start_page_is_active")
    has_active_copyright_gate = bool(active_home) and any(
        isinstance(node, ast.Constant) and node.value == "© Nông Quang Vinh"
        for node in ast.walk(active_home)
    )
    if not has_active_copyright_gate:
        return ("startup-home-copyright-active-page-gate-missing",)
    if not any(
        keyword.arg == "require_web_dom" and isinstance(keyword.value, ast.Constant)
        and keyword.value.value is True for keyword in app_calls[0].keywords
    ):
        return ("startup-requires-complete-web-dom",)
    for name, reason in (
        ("read_startup_foreground_window_state", "startup-live-activity-focus-probe-missing"),
        ("classify_startup_foreground_sample", "startup-owner-focus-classifier-missing"),
        ("StartupForegroundTracker", "startup-stable-owner-tracker-missing"),
        ("startup_foreground_deadline_outcome", "startup-deadline-fail-closed-outcome-missing"),
        ("startup_page_marker_details", "startup-home-page-marker-contract-missing"),
    ):
        if len(_calls(wait, name)) != 1:
            return (reason,)
    classify = _calls(wait, "classify_startup_foreground_sample")[0]
    keywords = {item.arg for item in classify.keywords}
    if not {"process_output", "process_returncode", "ps_output", "ps_returncode"} <= keywords:
        return ("startup-live-system-process-evidence-missing",)
    keyword_values = {item.arg: item.value for item in classify.keywords}
    for argument, field in (("pid_output", "pid_output"), ("pid_returncode", "pid_returncode")):
        value = keyword_values.get(argument)
        if not (
            isinstance(value, ast.Subscript)
            and isinstance(value.value, ast.Name) and value.value.id == "probe"
            and isinstance(value.slice, ast.Constant) and value.slice.value == field
        ):
            return ("startup-live-pidof-probe-not-consumed",)
    observes = [
        node for node in ast.walk(wait)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        and node.func.attr == "observe" and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "tracker"
    ]
    valid = [node for node in observes if node.args and isinstance(node.args[0], ast.Name)
             and node.args[0].id == "last_sample"]
    resets = [
        node for node in observes if node.args and isinstance(node.args[0], ast.Dict)
        and any(isinstance(key, ast.Constant) and key.value == "state"
                and isinstance(value, ast.Constant) and value.value == "snapshot-unavailable"
                for key, value in zip(node.args[0].keys, node.args[0].values))
    ]
    if len(observes) != 2 or len(valid) != 1:
        return ("startup-stable-owner-two-sample-call-missing",)
    if len(resets) != 1:
        return ("startup-stable-owner-snapshot-reset-call-missing",)
    loops = [
        node for node in ast.walk(wait)
        if isinstance(node, ast.While) and isinstance(node.test, ast.Compare)
        and isinstance(node.test.left, ast.Call) and isinstance(node.test.left.func, ast.Attribute)
        and node.test.left.func.attr == "monotonic"
        and isinstance(node.test.left.func.value, ast.Name) and node.test.left.func.value.id == "time"
        and len(node.test.ops) == 1 and isinstance(node.test.ops[0], ast.Lt)
        and len(node.test.comparators) == 1 and isinstance(node.test.comparators[0], ast.Name)
        and node.test.comparators[0].id == "deadline"
    ]
    if len(loops) != 1:
        return ("startup-original-absolute-deadline-not-preserved",)
    if any(
        isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        and node.func.attr == "sleep" and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "time" for node in ast.walk(wait)
    ):
        return ("startup-fixed-sleep-is-not-state-wait",)
    probe = functions.get("read_startup_foreground_window_state")
    if probe is None:
        return ("startup-live-probe-function-missing",)
    probe_text = ast.unparse(probe)
    if "pidof -s" in probe_text or "dumpsys activity processes" not in probe_text:
        return ("startup-live-probe-parser-source-incomplete",)
    displays_at = probe_text.find("window_dump=$(dumpsys window displays")
    windows_at = probe_text.find("dumpsys window windows")
    if displays_at < 0 or (windows_at >= 0 and displays_at > windows_at):
        return ("startup-live-window-focus-source-missing",)
    snapshot = functions.get("application_ui_tree_snapshot")
    snapshot_text = ast.unparse(snapshot) if snapshot else ""
    for marker in ("receiver-pid", "receiver-process-instance-id", "receiver-instance-id",
                   "receiver-activity-instance-id", "receiver-ready-elapsed-realtime-ms",
                   "snapshot-receipt-request-id"):
        if marker not in snapshot_text:
            return ("startup-snapshot-receiver-owner-binding-missing:" + marker,)
    return ()


def _mutate_string_literal(source, function_name, old_value, new_value):
    tree = ast.parse(source)
    scopes = [
        node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == function_name
    ]
    if len(scopes) != 1:
        raise AssertionError("startup string mutation expected one scope " + function_name)
    matches = [
        node for node in ast.walk(scopes[0])
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and old_value in node.value
    ]
    if len(matches) != 1:
        raise AssertionError(
            "startup string mutation expected one literal in " + function_name
            + "; actualMatches=" + str(len(matches))
        )
    matches[0].value = matches[0].value.replace(old_value, new_value, 1)
    ast.fix_missing_locations(tree)
    return ast.unparse(tree)


def _rename_call_targets(source, function_name, predicate, replacement, expected_count):
    tree = ast.parse(source)
    scopes = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == function_name
    ]
    if len(scopes) != 1:
        raise AssertionError("startup AST rename expected one scope " + function_name)
    matches = [
        node for node in ast.walk(scopes[0])
        if isinstance(node, ast.Call) and predicate(node)
    ]
    if len(matches) != expected_count:
        raise AssertionError(
            "startup AST rename expected " + str(expected_count)
            + " call target(s) in " + function_name
            + "; actualMatches=" + str(len(matches))
            + "; expectedMatches=" + str(expected_count)
        )
    raw = source.encode("utf-8")
    source_lines = source.splitlines(keepends=True)
    line_offsets = []
    offset = 0
    for line in source_lines:
        line_offsets.append(offset)
        offset += len(line.encode("utf-8"))
    replacements = []
    for call in matches:
        target = call.func
        if not isinstance(target, ast.Name):
            raise AssertionError("startup AST rename target is not a name")
        start = line_offsets[target.lineno - 1] + target.col_offset
        end = line_offsets[target.end_lineno - 1] + target.end_col_offset
        replacements.append((start, end))
    for start, end in sorted(replacements, reverse=True):
        raw = raw[:start] + replacement.encode("utf-8") + raw[end:]
    return raw.decode("utf-8")


def _mutate_call(source, function_name, predicate, mutate):
    tree = ast.parse(source)
    scopes = [
        node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == function_name
    ]
    if len(scopes) != 1:
        raise AssertionError("startup mutation expected one scope " + function_name)
    matches = [node for node in ast.walk(scopes[0]) if isinstance(node, ast.Call) and predicate(node)]
    if len(matches) != 1:
        raise AssertionError("startup mutation expected one call in " + function_name)
    mutate(matches[0])
    ast.fix_missing_locations(tree)
    return ast.unparse(tree)


def _remove_dict_entry(source, function_name, key_name):
    tree = ast.parse(source)
    scopes = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == function_name
    ]
    if len(scopes) != 1:
        raise AssertionError("startup dict mutation expected one scope " + function_name)
    entries = [
        (dictionary, index)
        for dictionary in ast.walk(scopes[0]) if isinstance(dictionary, ast.Dict)
        for index, key in enumerate(dictionary.keys)
        if isinstance(key, ast.Constant) and key.value == key_name
    ]
    if len(entries) != 1:
        raise AssertionError(
            "startup dict mutation expected one " + key_name
            + " entry in " + function_name + "; actualMatches=" + str(len(entries))
        )
    dictionary, index = entries[0]
    del dictionary.keys[index]
    del dictionary.values[index]
    ast.fix_missing_locations(tree)
    return ast.unparse(tree)


def run_mutation_fixtures(source):
    def replace_keyword_value(call, keyword_name, expression):
        matches = [item for item in call.keywords if item.arg == keyword_name]
        if len(matches) != 1:
            raise AssertionError("startup PID mutation expected one " + keyword_name + " keyword")
        matches[0].value = ast.parse(expression, mode="eval").body

    cases = (
        ("replace-app-owned-source-with-uia",
         lambda node: isinstance(node.func, ast.Name) and node.func.id == "application_ui_tree_snapshot",
         lambda node: setattr(node.func, "id", "uiautomator_snapshot"), "startup-requires-app-owned-snapshot"),
        ("bypass-owner-focus-classifier",
         lambda node: isinstance(node.func, ast.Name) and node.func.id == "classify_startup_foreground_sample",
         lambda node: setattr(node.func, "id", "classifier_removed"), "startup-owner-focus-classifier-missing"),
        ("remove-stable-owner-sample-observation",
         lambda node: isinstance(node.func, ast.Attribute) and node.func.attr == "observe"
         and node.args and isinstance(node.args[0], ast.Name) and node.args[0].id == "last_sample",
         lambda node: setattr(node.func, "attr", "observe_without_stability"), "startup-stable-owner-two-sample-call-missing"),
        ("bypass-deadline-fail-closed",
         lambda node: isinstance(node.func, ast.Name) and node.func.id == "startup_foreground_deadline_outcome",
         lambda node: setattr(node.func, "id", "deadline_outcome_removed"), "startup-deadline-fail-closed-outcome-missing"),
        ("remove-system-process-proof",
         lambda node: isinstance(node.func, ast.Name) and node.func.id == "classify_startup_foreground_sample",
         lambda node: node.keywords.__setitem__(slice(None), [k for k in node.keywords if k.arg not in
             ("process_output", "process_returncode", "ps_output", "ps_returncode")]),
         "startup-live-system-process-evidence-missing"),
        ("replace-live-pidof-with-receiver-cache",
         lambda node: isinstance(node.func, ast.Name) and node.func.id == "classify_startup_foreground_sample",
         lambda node: replace_keyword_value(node, "pid_output", 'str(last_root.attrib.get("receiver-pid", ""))'),
         "startup-live-pidof-probe-not-consumed"),
        ("force-live-pidof-success",
         lambda node: isinstance(node.func, ast.Name) and node.func.id == "classify_startup_foreground_sample",
         lambda node: replace_keyword_value(node, "pid_returncode", "0"),
         "startup-live-pidof-probe-not-consumed"),
    )
    for label, predicate, mutate, expected in cases:
        mutant = _mutate_call(source, "wait_for_start_page_until_ready", predicate, mutate)
        observed = contract_violations(mutant)
        print(
            "[preflight][startup-runtime-mutation] label=" + label
            + " actual=" + repr(observed) + " expected=" + repr(expected),
            flush=True,
        )
        if not any(item.startswith(expected) for item in observed):
            raise AssertionError(
                label + " escaped startup runtime contract; actual=" + repr(observed)
                + "; expected=" + repr(expected)
            )

    copyright_extractor_mutant = _remove_dict_entry(
        source, "startup_page_marker_details", "home_copyright"
    )
    copyright_extractor_actual = contract_violations(copyright_extractor_mutant)
    copyright_extractor_expected = "startup-home-copyright-extractor-missing"
    print(
        "[preflight][startup-runtime-mutation] label=remove-home-copyright-extractor "
        + " actual=" + repr(copyright_extractor_actual)
        + " expected=" + repr(copyright_extractor_expected),
        flush=True,
    )
    if not any(item.startswith(copyright_extractor_expected) for item in copyright_extractor_actual):
        raise AssertionError(
            "Removing the home_copyright extractor entry escaped startup runtime contract; "
            + "actual=" + repr(copyright_extractor_actual)
        )

    active_copyright_mutant = _mutate_string_literal(
        source,
        "start_page_is_active",
        "© Nông Quang Vinh",
        "NQV Browser",
    )
    active_copyright_actual = contract_violations(active_copyright_mutant)
    active_copyright_expected = "startup-home-copyright-active-page-gate-missing"
    print(
        "[preflight][startup-runtime-mutation] label=remove-home-copyright-active-page-gate "
        + " actual=" + repr(active_copyright_actual)
        + " expected=" + repr(active_copyright_expected),
        flush=True,
    )
    if not any(item.startswith(active_copyright_expected) for item in active_copyright_actual):
        raise AssertionError(
            "Removing the active-home copyright gate escaped startup runtime contract; "
            + "actual=" + repr(active_copyright_actual)
        )

    window_mutant = _mutate_string_literal(
        source,
        "read_startup_foreground_window_state",
        "window_dump=$(dumpsys window displays 2>&1); window_rc=$?;",
        "window_dump=$(dumpsys window windows 2>&1); window_rc=$?;",
    )
    window_actual = contract_violations(window_mutant)
    window_expected = "startup-live-window-focus-source-missing"
    print(
        "[preflight][startup-runtime-mutation] label=replace-window-displays-with-windows-list "
        + "actual=" + repr(window_actual) + " expected=" + repr(window_expected),
        flush=True,
    )
    if not any(item.startswith(window_expected) for item in window_actual):
        raise AssertionError(
            "replace-window-displays-with-windows-list escaped startup runtime contract; "
            + "actual=" + repr(window_actual) + "; expected=" + repr(window_expected)
        )


def run_policy_mutation_fixtures(source):
    cases = (
        ("remove-API37-resumed-parser", "mTopResumedActivity", "API37_RESUMED_LABEL_REMOVED",
         "startup-foreground-api37-resumed-parser-missing"),
        ("remove-ProcessRecord-process-parser", '"ProcessRecord" not in line',
         '"ProcessRecord_REMOVED" not in line', "startup-foreground-activity-process-parser-missing"),
        ("remove-receiver-owner-binding", "owner_problems = startup_foreground_owner_evidence_matches(attributes,",
         "owner_problems = startup_foreground_owner_evidence_matches_removed(attributes,", "startup-foreground-classifier-call-missing:startup_foreground_owner_evidence_matches"),
        ("remove-owner-identity-guard", "identity_matches = startup_foreground_owner_identity_matches(previous_signature, signature)",
         "identity_matches = startup_foreground_owner_identity_matches_removed(previous_signature, signature)",
         "startup-stable-owner-identity-guard-missing"),
        ("remove-two-sample-guard", "ready = startup_foreground_two_sample_guard(",
         "ready = startup_foreground_two_sample_guard_removed(", "startup-stable-owner-two-sample-call-missing"),
        ("remove-nonce-priority-guard", '        return ("snapshot-receipt-nonce-mismatch",)',
         "        pass", "startup-foreground-nonce-priority-guard-missing"),
        ("overwrite-stale-receipt-fixture", 'candidate.setdefault("snapshot-receipt-request-id", candidate["snapshot-request-id"])',
         'candidate["snapshot-receipt-request-id"] = candidate["snapshot-request-id"]',
         "startup-foreground-fixture-preserves-receipt-nonce-missing"),
        ("remove-external-pid-mismatch-guard", "if source_pids and pid not in source_pids:",
         "if False:", "startup-foreground-external-pid-mismatch-guard-missing"),
        ("remove-ActivityManager-PID-source-binding", '("activity-manager", activity_manager_pids)',
         '("activity-manager-removed", activity_manager_pids)',
         "startup-foreground-external-pid-mismatch-guard-missing"),
        ("remove-ps-PID-source-binding", '("ps", ps_pids)',
         '("ps-removed", ps_pids)', "startup-foreground-external-pid-mismatch-guard-missing"),
        ("remove-pidof-PID-source-binding", '("pidof", pidof_pids)',
         '("pidof-removed", pidof_pids)', "startup-foreground-external-pid-mismatch-guard-missing"),
        ("remove-receiver-correlated-classifier-state", '"start-page-ready-receiver-correlated"',
         '"start-page-ready"', "startup-foreground-receiver-correlated-ready-state-missing"),
        ("remove-receiver-correlated-tracker-state",
         'ready_states = ("start-page-ready", "start-page-ready-receiver-correlated")',
         'ready_states = ("start-page-ready",)',
         "startup-foreground-tracker-receiver-correlated-state-missing"),
    )

    parser_mutant = _rename_call_targets(
        source,
        "classify_startup_foreground_sample",
        lambda node: isinstance(node.func, ast.Name)
        and node.func.id == "parse_startup_foreground_process_pids",
        "parse_startup_foreground_process_pids_removed",
        expected_count=1,
    )
    parser_actual = policy_contract_violations(parser_mutant)
    parser_expected = "startup-foreground-classifier-call-missing:parse_startup_foreground_process_pids"
    print(
        "[preflight][startup-policy-mutation] label=remove-process-pid-parser "
        + "actual=" + repr(parser_actual) + " expected=" + repr(parser_expected),
        flush=True,
    )
    if not any(item.startswith(parser_expected) for item in parser_actual):
        raise AssertionError(
            "remove-process-pid-parser escaped policy contract; actual=" + repr(parser_actual)
            + "; expected=" + repr(parser_expected)
        )

    executable_mutant = _rename_call_targets(
        source,
        "parse_startup_foreground_process_pids",
        lambda node: isinstance(node.func, ast.Name)
        and node.func.id == "_matches_package_executable",
        "_matches_package_executable_removed",
        expected_count=2,
    )
    executable_actual = policy_contract_violations(executable_mutant)
    executable_expected = "startup-ps-executable-token-binding-missing"
    print(
        "[preflight][startup-policy-mutation] label=remove-ps-executable-token-binding "
        + "actual=" + repr(executable_actual) + " expected=" + repr(executable_expected),
        flush=True,
    )
    if not any(item.startswith(executable_expected) for item in executable_actual):
        raise AssertionError(
            "remove-ps-executable-token-binding escaped policy contract; actual="
            + repr(executable_actual) + "; expected=" + repr(executable_expected)
        )

    for label, old, new, expected in cases:
        if old not in source:
            raise AssertionError("startup policy mutation target missing: " + label)
        mutant = source.replace(old, new, 1)
        observed = policy_contract_violations(mutant)
        print(
            "[preflight][startup-policy-mutation] label=" + label
            + " actual=" + repr(observed) + " expected=" + repr(expected),
            flush=True,
        )
        if not any(item.startswith(expected) for item in observed):
            raise AssertionError(
                label + " escaped policy contract; actual=" + repr(observed)
                + "; expected=" + repr(expected)
            )


def home_hero_branding_violations(source):
    hero_start = source.find('<section class="hero glass">')
    hero_end = source.find("</section>", hero_start + 1) if hero_start >= 0 else -1
    if hero_start < 0 or hero_end < 0:
        return ("startup-home-hero-html-missing",)
    hero = source[hero_start:hero_end]
    failures = []
    if 'id="hero-copyright"' not in hero or "© Nông Quang Vinh" not in hero:
        failures.append("startup-home-hero-copyright-html-missing")
    if ".hero-copy .hero-copyright" not in source:
        failures.append("startup-home-hero-copyright-style-missing")
    if 'html[data-theme="dark"] .hero-copy .hero-copyright' not in source:
        failures.append("startup-home-hero-copyright-dark-style-missing")
    return tuple(failures)


def run_home_hero_branding_mutations(source, harness_source):
    marker = '<p id="hero-copyright" class="hero-copyright" aria-label="© Nông Quang Vinh">© Nông Quang Vinh</p>'
    if source.count(marker) != 1:
        raise AssertionError("home hero copyright mutation expected one exact live HTML paragraph")
    missing_html = source.replace(marker, '<p id="hero-copyright" class="hero-copyright">Owned by NQV</p>', 1)
    observed = home_hero_branding_violations(missing_html)
    if "startup-home-hero-copyright-html-missing" not in observed:
        raise AssertionError("Removing the visible hero copyright escaped its branding mutation")
    dark_style = '            html[data-theme="dark"] .hero-copy .hero-copyright{color:#c6d4ec}\n'
    missing_dark = source.replace(dark_style, "", 1)
    observed_dark = home_hero_branding_violations(missing_dark)
    if "startup-home-hero-copyright-dark-style-missing" not in observed_dark:
        raise AssertionError("Removing dark hero copyright contrast escaped its branding mutation")
    match = EMBEDDED_RE.search(harness_source)
    if not match:
        raise AssertionError("Could not locate the live harness copyright extractor")
    embedded = match.group(1)
    expected = '"home_copyright": "© Nông Quang Vinh" in visible,'
    mutant = embedded.replace(expected, '"home_copyright": "NQV Browser" in visible,', 1)
    if mutant == embedded:
        raise AssertionError("Copyright extractor mutation did not change the live marker")
    observed_extractor = contract_violations(mutant)
    if not any(item.startswith("startup-home-copyright-extractor-missing") for item in observed_extractor):
        raise AssertionError("Removing the copyright extractor marker escaped its AST contract mutation")


def main():
    if not HARNESS.is_file() or not POLICY.is_file() or not MAIN_ACTIVITY.is_file():
        raise SystemExit("startup foreground harness, policy, or MainActivity source is missing")
    main_activity_source = MAIN_ACTIVITY.read_text(encoding="utf-8")
    harness_source = HARNESS.read_text(encoding="utf-8")
    hero_issues = home_hero_branding_violations(main_activity_source)
    if hero_issues:
        raise SystemExit("NQV start-page hero branding contract is incomplete: " + repr(hero_issues))
    run_home_hero_branding_mutations(main_activity_source, harness_source)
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
    namespace = {}
    exec(compile(policy_source, str(POLICY), "exec"), namespace)
    namespace["run_startup_foreground_fixtures"]()
    run_policy_mutation_fixtures(policy_source)
    run_mutation_fixtures(embedded)
    print(
        "[preflight][startup-foreground-contract] PASS receiver/snapshot owner identity+nonce; visible hero copyright/extractor HTML/CSS mutations; "
        "ProcessRecord+ps parser; API35/37 Activity+window focus; two fresh samples; "
        "policy mutations=15/15 runtime mutations=10/10 (app-owned+copyright AST mutations=2/2)",
        flush=True,
    )


if __name__ == "__main__":
    main()
