#!/usr/bin/env python3
"""Preflight for the live startup foreground, receiver-owner and parser contracts."""
import ast
import re
from pathlib import Path

HARNESS = Path(".github/scripts/verify-emulator-ui.sh")
POLICY = Path(".github/scripts/startup_foreground_policy.py")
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
    process_parser_source = ast.get_source_segment(source, functions["parse_startup_foreground_process_pids"]) or ""
    if 'if "ProcessRecord" not in line' not in process_parser_source:
        return ("startup-foreground-activity-process-parser-missing",)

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
    if "if pid not in activity_manager_pids:" not in classifier_source:
        return ("startup-foreground-activity-manager-owner-guard-missing",)
    if "if pid not in ps_pids:" not in classifier_source:
        return ("startup-foreground-ps-owner-guard-missing",)
    if "empty-success-correlated-by-activity-manager+ps" not in classifier_source:
        return ("startup-foreground-empty-pidof-corroboration-missing",)
    for name in ("parse_startup_foreground_process_pids", "parse_startup_foreground_resumed_activity",
                 "parse_startup_foreground_window_focus", "startup_foreground_owner_evidence_matches",
                 "startup_foreground_stable_signature"):
        if not _calls(classifier, name):
            return ("startup-foreground-classifier-call-missing:" + name,)
    process_parse_at = classifier_source.find("process_evidence = parse_startup_foreground_process_pids(")
    pid_gate_at = classifier_source.find("if int(pid_returncode) != 0")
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
    if "pidof -s" in probe_text or "dumpsys activity processes" not in probe_text or "dumpsys window windows" not in probe_text:
        return ("startup-live-probe-parser-source-incomplete",)
    snapshot = functions.get("application_ui_tree_snapshot")
    snapshot_text = ast.unparse(snapshot) if snapshot else ""
    for marker in ("receiver-pid", "receiver-process-instance-id", "receiver-instance-id",
                   "receiver-activity-instance-id", "receiver-ready-elapsed-realtime-ms",
                   "snapshot-receipt-request-id"):
        if marker not in snapshot_text:
            return ("startup-snapshot-receiver-owner-binding-missing:" + marker,)
    return ()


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
        if not any(item.startswith(expected) for item in observed):
            raise AssertionError(label + " escaped startup runtime contract: " + repr(observed))


def run_policy_mutation_fixtures(source):
    cases = (
        ("remove-process-pid-parser", "    process_evidence = parse_startup_foreground_process_pids(",
         "    process_evidence = parse_startup_foreground_process_pids_removed(", "startup-foreground-classifier-call-missing:parse_startup_foreground_process_pids"),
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
        ("remove-ActivityManager-live-pid-check", "if pid not in activity_manager_pids:",
         "if False:", "startup-foreground-activity-manager-owner-guard-missing"),
        ("remove-ps-live-pid-check", "if pid not in ps_pids:",
         "if False:", "startup-foreground-ps-owner-guard-missing"),
    )
    for label, old, new, expected in cases:
        if old not in source:
            raise AssertionError("startup policy mutation target missing: " + label)
        mutant = source.replace(old, new, 1)
        observed = policy_contract_violations(mutant)
        if not any(item.startswith(expected) for item in observed):
            raise AssertionError(label + " escaped policy contract: " + repr(observed))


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
    namespace = {}
    exec(compile(policy_source, str(POLICY), "exec"), namespace)
    namespace["run_startup_foreground_fixtures"]()
    run_policy_mutation_fixtures(policy_source)
    run_mutation_fixtures(embedded)
    print(
        "[preflight][startup-foreground-contract] PASS receiver/snapshot owner identity+nonce; "
        "ProcessRecord+ps parser; API35/37 Activity+window focus; two fresh samples; "
        "policy mutations=10/10 runtime mutations=7/7",
        flush=True,
    )


if __name__ == "__main__":
    main()
