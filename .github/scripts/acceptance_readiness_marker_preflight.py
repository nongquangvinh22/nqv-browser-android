#!/usr/bin/env python3
"""Execute the exact embedded readiness reader in verify-emulator-ui.sh before device boot."""
import ast
import json
import re
import subprocess
import tempfile
import time
from pathlib import Path

HARNESS = Path(".github/scripts/verify-emulator-ui.sh")
PACKAGE = "vn.nongquangvinh.nqvbrowser"
READY_PATH = "cache/nqv-acceptance-snapshot-ready-main.json"


class BoundedAdbCommandTimeout(RuntimeError):
    pass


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
    names = {
        "_validate_acceptance_snapshot_focus_owner",
        "_validate_acceptance_snapshot_readiness",
        "_acceptance_readiness_read_budget_available",
        "_classify_acceptance_readiness_marker_result",
        "_acceptance_readiness_identity_problems",
        "wait_for_acceptance_snapshot_ready",
    }
    selected = [
        node for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in names
    ]
    found = {node.name for node in selected}
    if found != names:
        raise AssertionError(
            "Embedded readiness runtime is incomplete: missing=" + repr(sorted(names - found))
        )
    namespace = {
        "json": json,
        "subprocess": subprocess,
        "time": time,
        "Path": Path,
        "BoundedAdbCommandTimeout": BoundedAdbCommandTimeout,
    }
    exec(compile(ast.Module(body=selected, type_ignores=[]), str(HARNESS), "exec"), namespace)
    wait_node = next(node for node in selected if node.name == "wait_for_acceptance_snapshot_ready")
    return namespace, ast.get_source_segment(embedded, wait_node)


def require_reader_contract(source):
    required = (
        'elif last_read_state == "replace-in-progress":',
        "replace_retries += 1",
        "if replace_retries > 2:",
        "sequence < last_seen_sequence",
        'last_read_state = "sequence-regressed"',
        "_acceptance_readiness_read_budget_available(remaining)",
        "_classify_acceptance_readiness_marker_result",
    )
    missing = [item for item in required if item not in source]
    if missing:
        raise AssertionError("Embedded readiness reader lost fail-closed retry/sequence contract: " + repr(missing))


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


def run_expected_failure(namespace, fake_adb, expected_reason):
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
            if expected_reason not in str(error):
                raise AssertionError(
                    "Readiness failure was not classified as " + expected_reason + ": " + str(error)
                ) from error
        else:
            raise AssertionError("Readiness reader returned success for " + expected_reason)
        finally:
            if previous_out is None:
                namespace.pop("out", None)
            else:
                namespace["out"] = previous_out


def main():
    namespace, wait_source = extract_runtime_functions()
    require_reader_contract(wait_source)

    no_reread_mutation = wait_source.replace(
        'elif last_read_state == "replace-in-progress":',
        'elif last_read_state == "replace-in-progress-disabled":',
        1,
    )
    stale_sequence_mutation = wait_source.replace(
        "sequence < last_seen_sequence", "sequence >= last_seen_sequence", 1
    )
    for label, mutation in (
        ("missing-reread", no_reread_mutation),
        ("stale-sequence-guard", stale_sequence_mutation),
    ):
        try:
            require_reader_contract(mutation)
        except AssertionError:
            pass
        else:
            raise AssertionError("Preflight mutation escaped: " + label)

    marker341_blocked = marker_fixture(341, dock_page_visible=True)
    for poll in (48, 49, 50):
        observed = namespace["_classify_acceptance_readiness_marker_result"](
            READY_PATH,
            completed(["adb", "cat", READY_PATH], 0, json.dumps(marker341_blocked)),
        )
        validation = namespace["_validate_acceptance_snapshot_readiness"](
            observed["marker"], readiness_fixture(), "MainActivity", PACKAGE, 2713800
        )
        if (
            observed.get("sequence") != 341
            or validation["accepted"]
            or "dock-page-focus-owner-mismatch" not in validation["problems"]
        ):
            raise AssertionError("seq341 poll " + str(poll) + " must retain dock-page focus rejection")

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

    seq = [marker_fixture(342, dock_page_visible=True), marker_fixture(341)]
    seq_reads = [0]

    def sequence_adb(args, timeout=4.0, check=True, return_result=False):
        args = list(args)
        if len(args) >= 2 and args[-2] == "cat" and args[-1] == READY_PATH:
            index = min(seq_reads[0], len(seq) - 1)
            seq_reads[0] += 1
            result = completed(args, 0, json.dumps(seq[index], separators=(",", ":")))
            return result if return_result else result.stdout
        return ""

    run_expected_failure(namespace, sequence_adb, "sequence-regressed")
    if seq_reads[0] != 2:
        raise AssertionError("Old sequence fixture did not reach the embedded regression guard")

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
        "seq341-polls48-50=dock-focus-rejected; missing-reread-mutation=REJECTED; "
        "old-sequence=FAIL_CLOSED; stale-sequence-mutation=REJECTED; "
        "wrong-owner-tab-modal=FAIL_CLOSED; persistent-missing=FAIL_CLOSED; "
        "permission-transport-invalid-json=distinct; deadline-47ms=no-read",
        flush=True,
    )


if __name__ == "__main__":
    main()
