"""Fail-closed startup foreground and home-page observation policy."""
from __future__ import annotations

import re

EXPECTED_PACKAGE = "vn.nongquangvinh.nqvbrowser"
EXPECTED_ACTIVITY = "MainActivity"
STARTUP_FOREGROUND_STABLE_SAMPLES = 2
_REQUIRED_HOME_MARKERS = ("home_logo", "home_copyright", "app_title", "search_control", "no_tabs", "menu_closed")


def _positive_int(value):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 1 else None


def _nonzero_int(value):
    """Parse Android identityHashCode values; signed nonzero Ints are valid identities."""
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number != 0 else None


def _elapsed(value):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _normalise_owner_line(value):
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return re.sub(r"(ActivityRecord|Window)\{[0-9a-fA-F]+", r"\1{#}", text)


def _matches_app_component(value, package_name, activity_name):
    text = str(value or "")
    return package_name in text and activity_name in text


def _matches_package_process(value, package_name):
    return bool(re.search(
        r"(?<![A-Za-z0-9_.])" + re.escape(package_name) + r"(?=$|[:/\s])",
        str(value or ""),
    ))


def _matches_package_executable(value, package_name):
    """Match argv[0], never a package substring embedded in shell arguments."""
    tokens = str(value or "").strip().split()
    if not tokens:
        return False
    executable = tokens[0].strip().strip("'\"")
    return bool(re.fullmatch(
        re.escape(package_name) + r"(?::[A-Za-z0-9_.-]+)?",
        executable,
        re.IGNORECASE,
    ))


def startup_foreground_process_output_excerpt(value, expected_package=EXPECTED_PACKAGE):
    """Keep bounded process/header rows for API-level parser diagnosis."""
    lines = [line.strip() for line in str(value or "").splitlines() if line.strip()]
    relevant = [
        line for line in lines
        if "ProcessRecord" in line
        or expected_package.casefold() in line.casefold()
        or any(token in line.casefold() for token in ("pid", "args", "cmdline", "command", "name"))
    ]
    return "\n".join(relevant[:16])[-1800:]


def startup_foreground_window_output_excerpt(value):
    """Preserve the WindowManager focus fields in bounded diagnostics."""
    keys = ("mCurrentFocus", "mFocusedApp", "mFocusedWindow", "FocusedWindow", "FocusedApp", "FocusedApplication")
    lines = [
        line.strip() for line in str(value or "").splitlines()
        if line.strip() and any(key.casefold() in line.casefold() for key in keys)
    ]
    return "\n".join(lines[:12])[-1200:]


def parse_startup_foreground_process_pids(activity_process_output, ps_output="", expected_package=EXPECTED_PACKAGE):
    """Parse ActivityManager ProcessRecord and Android ps header variants without guessing columns."""
    activity_pids = set()
    ps_pids = set()
    for line in str(activity_process_output or "").splitlines():
        if "ProcessRecord" not in line or not _matches_package_process(line, expected_package):
            continue
        match = re.search(r"ProcessRecord\{\s*[^\s}]+\s+(\d+)(?=[:\s])", line)
        if match is None:
            match = re.search(r"\bpid\s*[=:]\s*(\d+)\b", line, re.IGNORECASE)
        if match is not None and int(match.group(1)) > 1:
            activity_pids.add(int(match.group(1)))

    lines = [line for line in str(ps_output or "").splitlines() if line.strip()]
    header_index = next((
        index for index, line in enumerate(lines)
        if "PID" in [field.upper() for field in line.split()]
    ), None)
    if header_index is not None:
        columns = [field.upper() for field in lines[header_index].split()]
        pid_column = columns.index("PID")
        command_column = next((
            columns.index(field)
            for field in ("ARGS", "CMDLINE", "COMMAND", "CMD", "NAME")
            if field in columns
        ), None)
        if command_column is not None:
            for line in lines[header_index + 1:]:
                fields = line.split(None, max(len(columns) - 1, 0))
                if len(fields) <= max(pid_column, command_column):
                    continue
                try:
                    pid = int(fields[pid_column])
                except (TypeError, ValueError):
                    continue
                command = " ".join(fields[command_column:])
                if pid > 1 and _matches_package_executable(command, expected_package):
                    ps_pids.add(pid)
    else:
        for line in lines:
            match = re.match(r"^\s*(\d+)\s+(.+?)\s*$", line)
            if match and int(match.group(1)) > 1 and _matches_package_executable(match.group(2), expected_package):
                ps_pids.add(int(match.group(1)))

    return {
        "activityManagerPids": tuple(sorted(activity_pids)),
        "psPids": tuple(sorted(ps_pids)),
    }


def parse_startup_foreground_resumed_activity(activity_dump):
    """Accept ActivityManager field names emitted across supported Android API levels."""
    fields = {}
    pattern = re.compile(
        r"^\s*(topResumedActivity|mTopResumedActivity|mResumedActivity|ResumedActivity|Resumed\s+Activity)\s*[:=]\s*(.*?)\s*$",
        re.IGNORECASE,
    )
    for line in str(activity_dump or "").splitlines():
        match = pattern.match(line)
        if match and match.group(2).strip():
            key = re.sub(r"\s+", "", match.group(1)).casefold()
            fields[key] = line.strip()
    for key in ("topresumedactivity", "mtopresumedactivity", "mresumedactivity", "resumedactivity", "resumedactivity"):
        if fields.get(key):
            return fields[key]
    return ""


def parse_startup_foreground_window_focus(window_dump):
    """Read focused window/application fields from both window-windows and display dumps."""
    fields = {}
    pattern = re.compile(
        r"^\s*(mCurrentFocus|mFocusedWindow|FocusedWindow|mFocusedApp|FocusedApp|FocusedApplication)\s*[:=]\s*(.*?)\s*$",
        re.IGNORECASE,
    )
    for line in str(window_dump or "").splitlines():
        match = pattern.match(line)
        if match:
            key = match.group(1).casefold()
            if match.group(2).strip():
                fields[key] = line.strip()
    current = (
        fields.get("mcurrentfocus")
        or fields.get("mfocusedwindow")
        or fields.get("focusedwindow")
        or ""
    )
    focused_app = fields.get("mfocusedapp") or fields.get("focusedapp") or fields.get("focusedapplication") or ""
    return current, focused_app


def startup_foreground_owner_evidence_matches(attributes, expected_package=EXPECTED_PACKAGE, expected_activity=EXPECTED_ACTIVITY):
    """Bind receiver, app snapshot and request receipt to one process/Activity generation."""
    attributes = attributes if isinstance(attributes, dict) else {}
    snapshot_nonce = str(attributes.get("snapshot-request-id") or "").strip()
    receipt_nonce = str(attributes.get("snapshot-receipt-request-id") or "").strip()
    # The dispatch nonce binds the current snapshot to its accepted receiver receipt.
    # Reject this first so stale metadata cannot be masked by any other owner defect.
    if not re.fullmatch(r"nqv-view-[0-9]+", snapshot_nonce) or receipt_nonce != snapshot_nonce:
        return ("snapshot-receipt-nonce-mismatch",)

    problems = []
    snapshot_pid = _positive_int(attributes.get("process-id"))
    receiver_pid = _positive_int(attributes.get("receiver-pid"))
    snapshot_activity = _nonzero_int(attributes.get("activity-instance-id"))
    receiver_activity = _nonzero_int(attributes.get("receiver-activity-instance-id"))
    receiver_instance = _nonzero_int(attributes.get("receiver-instance-id"))
    process_instance = str(attributes.get("process-instance-id") or "").strip()
    receiver_process_instance = str(attributes.get("receiver-process-instance-id") or "").strip()

    if str(attributes.get("source") or "") != "app-native-view-plus-webview-dom":
        problems.append("snapshot-source-unverified")
    if str(attributes.get("process-name") or "") != expected_package:
        problems.append("snapshot-process-name-mismatch")
    if str(attributes.get("activity") or "") != expected_activity:
        problems.append("snapshot-activity-name-mismatch")
    if snapshot_pid is None or receiver_pid is None or snapshot_pid != receiver_pid:
        problems.append("receiver-snapshot-pid-mismatch")
    if not process_instance or process_instance != receiver_process_instance:
        problems.append("receiver-snapshot-process-instance-mismatch")
    if snapshot_activity is None or receiver_activity is None or snapshot_activity != receiver_activity:
        problems.append("receiver-snapshot-activity-instance-mismatch")
    if receiver_instance is None:
        problems.append("receiver-instance-invalid")

    app_start = _elapsed(attributes.get("receiver-application-start-elapsed-realtime-ms"))
    receiver_ready = _elapsed(attributes.get("receiver-ready-elapsed-realtime-ms"))
    activity_lifecycle = _elapsed(attributes.get("receiver-activity-lifecycle-elapsed-realtime-ms"))
    if app_start is None or receiver_ready is None or activity_lifecycle is None:
        problems.append("receiver-generation-timestamps-missing")
    elif receiver_ready < app_start or activity_lifecycle < receiver_ready:
        problems.append("receiver-generation-timestamps-stale")
    if str(attributes.get("activity-resumed") or "").lower() != "true":
        problems.append("snapshot-activity-not-resumed")
    if str(attributes.get("activity-foreground") or "").lower() != "true":
        problems.append("snapshot-activity-not-foreground")
    return tuple(problems)


def startup_foreground_stable_signature(
    process_id, process_instance_id, activity_instance_id, resumed_activity,
    current_focus, focused_app, page_markers, page_signature=(),
    receiver_instance_id=None, application_start_elapsed_realtime_ms=None,
    process_evidence_mode="external-pid-corroborated",
):
    """Build an immutable owner+page signature; incomplete identity never receives a signature."""
    pid = _positive_int(process_id)
    activity_instance = _nonzero_int(activity_instance_id)
    receiver_instance = _nonzero_int(receiver_instance_id)
    process_instance = str(process_instance_id or "").strip()
    app_start = _elapsed(application_start_elapsed_realtime_ms)
    evidence_mode = str(process_evidence_mode or "").strip()
    resumed = _normalise_owner_line(resumed_activity)
    current = _normalise_owner_line(current_focus)
    focused = _normalise_owner_line(focused_app)
    if (
        pid is None or activity_instance is None or receiver_instance is None
        or app_start is None or not process_instance or not evidence_mode
        or not resumed or not current or not focused
        or not isinstance(page_markers, dict)
        or any(key not in page_markers or type(page_markers[key]) is not bool for key in _REQUIRED_HOME_MARKERS)
        or not isinstance(page_signature, (list, tuple))
    ):
        return None
    owner_identity = (
        pid, process_instance, activity_instance, receiver_instance, app_start,
        evidence_mode, resumed, current, focused,
    )
    page_identity = (
        tuple((key, page_markers[key]) for key in _REQUIRED_HOME_MARKERS),
        tuple(page_signature),
    )
    return ("NQV_STARTUP_FOREGROUND_V2", owner_identity, page_identity)


def startup_foreground_owner_identity_matches(previous_signature, current_signature):
    """Confirm PID, process generation, Activity/receiver instances and foreground owners match."""
    if (
        not isinstance(previous_signature, tuple) or not isinstance(current_signature, tuple)
        or len(previous_signature) != 3 or len(current_signature) != 3
        or previous_signature[0] != "NQV_STARTUP_FOREGROUND_V2"
        or current_signature[0] != "NQV_STARTUP_FOREGROUND_V2"
    ):
        return False
    return previous_signature[1] == current_signature[1]


def startup_foreground_two_sample_guard(previous_signature, current_signature, stable_samples,
                                        required_samples=STARTUP_FOREGROUND_STABLE_SAMPLES):
    """Accept only two consecutive identical signatures and a strictly increasing snapshot nonce."""
    if (
        type(stable_samples) is not int or type(required_samples) is not int
        or required_samples < 2 or stable_samples < required_samples
        or previous_signature is None or current_signature is None
    ):
        return False
    return (
        startup_foreground_owner_identity_matches(previous_signature, current_signature)
        and previous_signature == current_signature
    )


def classify_startup_foreground_sample(
    root_attributes, pid_output, pid_returncode, activity_output, activity_returncode,
    window_output, window_returncode, page_markers, page_signature=(),
    process_output="", process_returncode=0, ps_output="", ps_returncode=0,
    expected_package=EXPECTED_PACKAGE, expected_activity=EXPECTED_ACTIVITY,
):
    """Classify a nonce-bound app snapshot plus receiver and independent system owner evidence."""
    attributes = root_attributes if isinstance(root_attributes, dict) else {}
    markers = page_markers if isinstance(page_markers, dict) else {}
    details = {
        "source": str(attributes.get("source", "")),
        "activity": str(attributes.get("activity", "")),
        "processName": str(attributes.get("process-name", "")),
        "processId": str(attributes.get("process-id", "")),
        "processInstanceId": str(attributes.get("process-instance-id", "")),
        "activityInstanceId": str(attributes.get("activity-instance-id", "")),
        "receiverPid": str(attributes.get("receiver-pid", "")),
        "receiverInstanceId": str(attributes.get("receiver-instance-id", "")),
        "receiverActivityInstanceId": str(attributes.get("receiver-activity-instance-id", "")),
        "snapshotNonce": str(attributes.get("snapshot-request-id", "")),
        "pidof": str(pid_output or "").strip(),
        "pidofRc": int(pid_returncode),
        "activityDumpRc": int(activity_returncode),
        "processDumpRc": int(process_returncode),
        "psDumpRc": int(ps_returncode),
        "windowDumpRc": int(window_returncode),
        "pageMarkers": dict(markers),
    }
    owner_problems = startup_foreground_owner_evidence_matches(attributes, expected_package, expected_activity)
    if owner_problems:
        details["ownerProblems"] = owner_problems
        state = owner_problems[0]
        if state in ("receiver-snapshot-pid-mismatch", "receiver-snapshot-process-instance-mismatch",
                     "receiver-snapshot-activity-instance-mismatch", "receiver-instance-invalid"):
            return {"state": "receiver-owner-evidence-invalid", "signature": None, "details": details}
        if state == "snapshot-receipt-nonce-mismatch":
            return {"state": "startup-snapshot-nonce-invalid", "signature": None, "details": details}
        if state == "receiver-generation-timestamps-stale":
            return {"state": "receiver-generation-stale", "signature": None, "details": details}
        if state == "snapshot-activity-not-resumed":
            return {"state": "activity-not-resumed", "signature": None, "details": details}
        if state == "snapshot-activity-not-foreground":
            return {"state": "activity-not-foreground", "signature": None, "details": details}
        return {"state": "app-owned-identity-incomplete", "signature": None, "details": details}

    pid = _positive_int(attributes.get("process-id"))
    pidof_tokens = [token for token in str(pid_output or "").split() if token]
    pidof_pids = set()
    pidof_invalid_tokens = []
    for token in pidof_tokens:
        candidate = _positive_int(token)
        if candidate is None or not token.isdigit():
            pidof_invalid_tokens.append(token)
        else:
            pidof_pids.add(candidate)

    # Only a successful command can contribute PID evidence. Preserve independent
    # ActivityManager sources even when one dump fails; ignore failed command output.
    activity_manager_output = "\n".join(
        value for value, rc in (
            (process_output, process_returncode),
            (activity_output, activity_returncode),
        ) if int(rc) == 0 and str(value or "")
    )
    verified_ps_output = ps_output if int(ps_returncode) == 0 else ""
    # Any non-empty successful source that identifies another PID is a hard conflict.
    process_evidence = parse_startup_foreground_process_pids(
        activity_manager_output,
        verified_ps_output,
        expected_package,
    )
    activity_manager_pids = set(process_evidence["activityManagerPids"])
    ps_pids = set(process_evidence["psPids"])
    details["activityManagerPids"] = tuple(sorted(activity_manager_pids))
    details["psPids"] = tuple(sorted(ps_pids))
    details["activityProcessOutputPreview"] = startup_foreground_process_output_excerpt(
        str(process_output or "") + "\n" + str(activity_output or ""), expected_package
    )
    details["psOutputPreview"] = startup_foreground_process_output_excerpt(ps_output, expected_package)

    for source_name, source_pids in (
        ("activity-manager", activity_manager_pids),
        ("ps", ps_pids),
        ("pidof", pidof_pids),
    ):
        if source_pids and pid not in source_pids:
            details["processOwnerMismatch"] = source_name + "-pid-does-not-match-receiver-snapshot"
            state = "process-not-live-or-changing" if source_name == "pidof" else "system-process-owner-mismatch"
            return {"state": state, "signature": None, "details": details}
    if pidof_invalid_tokens:
        details["pidofState"] = "invalid-output"
        return {"state": "process-not-live-or-changing", "signature": None, "details": details}

    corroborating_sources = []
    if pid in activity_manager_pids:
        corroborating_sources.append("activity-manager")
    if pid in ps_pids:
        corroborating_sources.append("ps")
    if pid in pidof_pids:
        corroborating_sources.append("pidof")

    details["observedPid"] = pid if corroborating_sources else None
    if corroborating_sources:
        process_evidence_mode = "external-pid-corroborated:" + "+".join(corroborating_sources)
        details["pidofState"] = "matched" if pidof_pids else (
            "empty-success-but-" + "+".join(corroborating_sources) + "-confirmed"
            if int(pid_returncode) == 0 else "unavailable-but-system-pid-confirmed"
        )
    elif int(pid_returncode) == 0 and not pidof_tokens and int(process_returncode) == 0 and int(ps_returncode) == 0:
        # Empty PID probes are not accepted alone. After this branch, a live
        # resumed Activity AND WindowManager focus must identify this exact app.
        process_evidence_mode = "receiver-snapshot+activity+window-focus"
        details["pidofState"] = "empty-success-no-external-pid"
    elif int(pid_returncode) == 1 and not pidof_tokens:
        details["pidofState"] = "no-match"
        return {"state": "process-not-live-or-changing", "signature": None, "details": details}
    else:
        details["pidofState"] = "external-process-probes-unavailable"
        return {"state": "system-process-evidence-unavailable", "signature": None, "details": details}
    details["processEvidenceMode"] = process_evidence_mode

    if int(activity_returncode) != 0:
        return {"state": "activity-probe-failed", "signature": None, "details": details}
    resumed_line = parse_startup_foreground_resumed_activity(activity_output)
    details["resumedActivity"] = resumed_line
    if not resumed_line:
        return {"state": "activity-not-resumed", "signature": None, "details": details}
    if not _matches_app_component(resumed_line, expected_package, expected_activity):
        return {"state": "foreign-activity", "signature": None, "details": details}

    if int(window_returncode) != 0:
        return {"state": "window-focus-probe-failed", "signature": None, "details": details}
    current_focus, focused_app = parse_startup_foreground_window_focus(window_output)
    details["currentFocus"] = current_focus
    details["focusedApp"] = focused_app
    details["windowOutputPreview"] = startup_foreground_window_output_excerpt(window_output)
    if not current_focus or not focused_app:
        return {"state": "window-focus-unavailable", "signature": None, "details": details}
    if (
        not _matches_app_component(current_focus, expected_package, expected_activity)
        or not _matches_app_component(focused_app, expected_package, expected_activity)
    ):
        return {"state": "foreign-window-focus", "signature": None, "details": details}

    missing_markers = [key for key in _REQUIRED_HOME_MARKERS if markers.get(key) is not True]
    details["missingHomeMarkers"] = missing_markers
    receiver_instance = _nonzero_int(attributes.get("receiver-instance-id"))
    app_start = _elapsed(attributes.get("receiver-application-start-elapsed-realtime-ms"))
    signature = startup_foreground_stable_signature(
        process_id=pid,
        process_instance_id=attributes.get("process-instance-id"),
        activity_instance_id=attributes.get("activity-instance-id"),
        resumed_activity=resumed_line,
        current_focus=current_focus,
        focused_app=focused_app,
        page_markers=markers,
        page_signature=page_signature,
        receiver_instance_id=receiver_instance,
        application_start_elapsed_realtime_ms=app_start,
        process_evidence_mode=process_evidence_mode,
    )
    if signature is None:
        details["missingStableSignature"] = True
        return {"state": "startup-stable-signature-missing", "signature": None, "details": details}
    nonce_match = re.fullmatch(r"nqv-view-([0-9]+)", details["snapshotNonce"])
    details["snapshotNonceValue"] = int(nonce_match.group(1)) if nonce_match else None
    if missing_markers:
        return {"state": "home-page-markers-incomplete", "signature": signature, "details": details}
    if process_evidence_mode == "receiver-snapshot+activity+window-focus":
        return {"state": "start-page-ready-receiver-correlated", "signature": signature, "details": details}
    return {"state": "start-page-ready", "signature": signature, "details": details}


class StartupForegroundTracker:
    """Require two identical consecutive app-owned signatures with fresh per-sample nonces."""
    def __init__(self, required_samples=STARTUP_FOREGROUND_STABLE_SAMPLES):
        if type(required_samples) is not int or required_samples < 2:
            raise ValueError("startup foreground requires at least two stable samples")
        self.required_samples = required_samples
        self.last_ready_signature = None
        self.ready_stable_samples = 0
        self.last_wrong_signature = None
        self.wrong_state_stable_samples = 0
        self.last_snapshot_nonce = 0
        self.last_state = "not-observed"
        self.last_reason = "not-observed"

    def observe(self, sample):
        if not isinstance(sample, dict):
            raise TypeError("startup foreground sample must be a dictionary")
        state = str(sample.get("state") or "unknown")
        signature = sample.get("signature")
        details = sample.get("details") if isinstance(sample.get("details"), dict) else {}
        nonce = details.get("snapshotNonceValue")
        self.last_state = state
        previous_signature = self.last_ready_signature
        identity_matches = startup_foreground_owner_identity_matches(previous_signature, signature)
        ready_states = ("start-page-ready", "start-page-ready-receiver-correlated")
        if state in ready_states and signature is not None:
            if type(nonce) is not int or nonce <= self.last_snapshot_nonce:
                self.last_ready_signature = None
                self.ready_stable_samples = 0
                state = "startup-snapshot-nonce-not-fresh"
                self.last_state = state
                self.last_reason = state
            else:
                self.last_snapshot_nonce = nonce
                if previous_signature is None:
                    self.ready_stable_samples = 1
                    self.last_reason = "startup-stable-owner-two-sample-required"
                elif not identity_matches:
                    self.ready_stable_samples = 1
                    self.last_reason = "startup-stable-owner-identity-changed"
                elif previous_signature != signature:
                    self.ready_stable_samples = 1
                    self.last_reason = "startup-stable-owner-page-focus-or-process-proof-mode-changed"
                else:
                    self.ready_stable_samples += 1
                    self.last_reason = "startup-stable-owner-signature-confirmed"
                self.last_ready_signature = signature
        elif state in ready_states and signature is None:
            self.last_ready_signature = None
            self.ready_stable_samples = 0
            self.last_reason = "startup-stable-signature-missing"
        else:
            self.last_ready_signature = None
            self.ready_stable_samples = 0
            self.last_reason = "startup-stable-owner-sample-not-ready:" + state

        ready = startup_foreground_two_sample_guard(
            previous_signature if state in ready_states and signature is not None else None,
            signature, self.ready_stable_samples, self.required_samples,
        )
        if state == "home-page-markers-incomplete" and signature is not None:
            if signature == self.last_wrong_signature:
                self.wrong_state_stable_samples += 1
            else:
                self.last_wrong_signature = signature
                self.wrong_state_stable_samples = 1
        else:
            self.last_wrong_signature = None
            self.wrong_state_stable_samples = 0
        return {
            "state": state,
            "stable_samples": self.ready_stable_samples,
            "required_samples": self.required_samples,
            "ready": ready,
            "owner_identity_matches": identity_matches,
            "two_sample_guard": ready,
            "reason": self.last_reason,
            "snapshot_nonce": nonce,
            "persistent_wrong_state_samples": self.wrong_state_stable_samples,
        }


def startup_foreground_deadline_outcome(last_state, tracker):
    """A stable wrong app page is an assertion; missing/foreign evidence is a UI timeout."""
    if not isinstance(tracker, StartupForegroundTracker):
        raise TypeError("startup foreground deadline requires its observation tracker")
    if tracker.wrong_state_stable_samples >= 2:
        return (
            "FAIL_ASSERT",
            "NQV MainActivity remained resumed and focused, but required home-page markers stayed incomplete",
        )
    return (
        "TIMEOUT_UI_OBSERVATION",
        "No two consecutive identical app-owned, resumed, focused start-page observations before the absolute deadline; "
        + "lastState=" + str(last_state),
    )


def run_startup_foreground_fixtures():
    """Prove real-format ProcessRecord/ps/API37 parsing, receiver binding and fail-closed owner changes."""
    package = EXPECTED_PACKAGE
    activity_line = "mTopResumedActivity: ActivityRecord{ac u0 " + package + "/.MainActivity t9}"
    current_focus = "mCurrentFocus=Window{aa u0 " + package + "/" + package + ".MainActivity}"
    focused_app = "mFocusedApp=ActivityRecord{ac u0 " + package + "/.MainActivity t9}"
    process_dump = "*APP* UID 10123 ProcessRecord{cafe 4370:" + package + "/u0a123}"
    ps_dump = "PID ARGS\n4370 " + package
    ps_dump_with_shell_probe = (
        "PID ARGS\n4370 " + package
        + "\n4817 sh -c pidof " + package
    )
    markers = {
        "home_logo": True, "home_copyright": True, "app_title": True, "search_control": True,
        "no_tabs": True, "menu_closed": True,
    }
    base = {
        "source": "app-native-view-plus-webview-dom",
        "activity": "MainActivity",
        "activity-instance-id": "74460626",
        "process-id": "4370",
        "process-name": package,
        "process-instance-id": "fixture-process-generation",
        "activity-resumed": "true",
        "activity-foreground": "true",
        "receiver-pid": "4370",
        "receiver-process-instance-id": "fixture-process-generation",
        "receiver-instance-id": "106991218",
        "receiver-activity-instance-id": "74460626",
        "receiver-application-start-elapsed-realtime-ms": "10000",
        "receiver-ready-elapsed-realtime-ms": "12000",
        "receiver-activity-lifecycle-elapsed-realtime-ms": "13000",
    }

    def classify(nonce=123456, attrs=None, activity=activity_line, window=current_focus + "\n" + focused_app,
                 processes=process_dump, ps=ps_dump, page=None,
                 live_pid="4370", live_pid_returncode=0,
                 process_rc=0, ps_rc=0):
        candidate = dict(base if attrs is None else attrs)
        candidate.setdefault("snapshot-request-id", "nqv-view-" + str(nonce))
        candidate.setdefault("snapshot-receipt-request-id", candidate["snapshot-request-id"])
        return classify_startup_foreground_sample(
            candidate, live_pid, live_pid_returncode, activity, 0, window, 0,
            markers if page is None else page,
            ("logo-view-1", "search-view-2", "window-root-7"),
            process_output=processes, process_returncode=process_rc,
            ps_output=ps, ps_returncode=ps_rc,
        )

    parsed = parse_startup_foreground_process_pids(process_dump, ps_dump_with_shell_probe)
    assert parsed["activityManagerPids"] == (4370,) and parsed["psPids"] == (4370,), (
        "ps must not count a shell argv containing the package substring: " + repr(parsed)
    )
    assert parse_startup_foreground_resumed_activity(activity_line) == activity_line
    assert parse_startup_foreground_window_focus(current_focus + "\n" + focused_app) == (current_focus, focused_app)
    first_ready = classify()
    assert first_ready["state"] == "start-page-ready", first_ready
    tracker = StartupForegroundTracker()
    assert not tracker.observe(first_ready)["ready"]
    second_ready = classify(nonce=123457)
    assert tracker.observe(second_ready)["ready"]

    # API-37 image: pidof returns rc=0 with empty stdout, while ActivityManager
    # ProcessRecord and ps independently corroborate the receiver/snapshot PID.
    empty_pidof_first = classify(nonce=123463, live_pid="")
    empty_pidof_second = classify(nonce=123464, live_pid="")
    assert empty_pidof_first["state"] == "start-page-ready", empty_pidof_first
    assert empty_pidof_first["details"]["pidofState"] == "empty-success-but-activity-manager+ps-confirmed"
    empty_pidof_tracker = StartupForegroundTracker()
    assert not empty_pidof_tracker.observe(empty_pidof_first)["ready"]
    assert empty_pidof_tracker.observe(empty_pidof_second)["ready"]

    # All PID probes are empty/rc=0: only the fresh receiver snapshot, resumed
    # Activity and focused Window may establish this separately named readiness.
    receiver_correlated_first = classify(nonce=123469, live_pid="", processes="", ps="")
    receiver_correlated_second = classify(nonce=123470, live_pid="", processes="", ps="")
    receiver_correlated_expected = "start-page-ready-receiver-correlated"
    receiver_correlated_actual = receiver_correlated_first["state"]
    print(
        "[acceptance][startup-foreground-fixture] fixture=receiver_correlated_empty_process_probes "
        + "actual=" + receiver_correlated_actual
        + " expected=" + receiver_correlated_expected
        + " processEvidenceMode=" + str(receiver_correlated_first["details"].get("processEvidenceMode")),
        flush=True,
    )
    assert receiver_correlated_actual == receiver_correlated_expected, (
        "empty PID probes require fresh receiver + resumed Activity + focused Window; "
        + "actual=" + receiver_correlated_actual + "; expected=" + receiver_correlated_expected
        + "; details=" + repr(receiver_correlated_first["details"])
    )
    receiver_correlated_tracker = StartupForegroundTracker()
    assert not receiver_correlated_tracker.observe(receiver_correlated_first)["ready"]
    assert receiver_correlated_tracker.observe(receiver_correlated_second)["ready"]

    mixed_mode_tracker = StartupForegroundTracker()
    assert not mixed_mode_tracker.observe(receiver_correlated_first)["ready"]
    external_after_receiver = classify(nonce=123474, live_pid="4370")
    mixed_mode_progress = mixed_mode_tracker.observe(external_after_receiver)
    assert not mixed_mode_progress["ready"] and mixed_mode_progress["stable_samples"] == 1
    assert mixed_mode_progress["reason"] == "startup-stable-owner-identity-changed"
    external_after_receiver_again = classify(nonce=123475, live_pid="4370")
    assert mixed_mode_tracker.observe(external_after_receiver_again)["ready"]

    missing_resume = classify(nonce=123471, live_pid="", processes="", ps="", activity="no resumed activity")
    assert missing_resume["state"] == "activity-not-resumed", missing_resume
    foreign_empty_probe_window = "mCurrentFocus=Window{bb u0 com.android.permissioncontroller/.GrantPermissionsActivity}\n" + focused_app
    missing_focus = classify(nonce=123472, live_pid="", processes="", ps="", window=foreign_empty_probe_window)
    assert missing_focus["state"] == "foreign-window-focus", missing_focus

    missing_am = classify(nonce=123465, live_pid="", processes="no ProcessRecord for target")
    assert missing_am["state"] == "start-page-ready", missing_am
    assert missing_am["details"]["processEvidenceMode"] == "external-pid-corroborated:ps"
    missing_ps = classify(nonce=123466, live_pid="", ps="PID ARGS\n1 init")
    assert missing_ps["state"] == "start-page-ready", missing_ps
    assert missing_ps["details"]["processEvidenceMode"] == "external-pid-corroborated:activity-manager"
    failed_ps_probe = classify(nonce=123467, live_pid="", ps_rc=1)
    assert failed_ps_probe["state"] == "start-page-ready", failed_ps_probe
    assert failed_ps_probe["details"]["processEvidenceMode"] == "external-pid-corroborated:activity-manager"
    no_pidof_match = classify(
        nonce=123468, live_pid="", live_pid_returncode=1, processes="", ps=""
    )
    no_pidof_expected = "process-not-live-or-changing"
    no_pidof_actual = no_pidof_match["state"]
    print(
        "[acceptance][startup-foreground-fixture] fixture=process_dead_no_external_pid "
        + "actual=" + no_pidof_actual + " expected=" + no_pidof_expected,
        flush=True,
    )
    assert no_pidof_actual == no_pidof_expected, (
        "dead process without external PID corroboration must fail; actual="
        + no_pidof_actual + "; expected=" + no_pidof_expected + "; details="
        + repr(no_pidof_match["details"])
    )

    tracker = StartupForegroundTracker()
    assert not tracker.observe(classify())["ready"]
    duplicate_nonce = tracker.observe(classify()) 
    assert not duplicate_nonce["ready"] and duplicate_nonce["state"] == "startup-snapshot-nonce-not-fresh"

    changed_pid = dict(base); changed_pid["receiver-pid"] = "4371"
    assert classify(attrs=changed_pid)["state"] == "receiver-owner-evidence-invalid"
    mismatched_live_pid = classify(nonce=123462, live_pid="4371")
    assert mismatched_live_pid["state"] == "process-not-live-or-changing", (
        "live pidof PID must match receiver/snapshot PID: " + repr(mismatched_live_pid)
    )
    changed_activity = dict(base); changed_activity["receiver-activity-instance-id"] = "74460627"
    assert classify(attrs=changed_activity)["state"] == "receiver-owner-evidence-invalid"
    changed_process = dict(base); changed_process["receiver-process-instance-id"] = "stale-generation"
    assert classify(attrs=changed_process)["state"] == "receiver-owner-evidence-invalid"
    stale_nonce = dict(base)
    stale_nonce["snapshot-receipt-request-id"] = "nqv-view-older"
    # Deliberately add other invalid owner evidence: nonce failure must take precedence.
    stale_nonce["receiver-pid"] = "4371"
    stale_nonce["activity-resumed"] = "false"
    stale_nonce_result = classify(attrs=stale_nonce)
    stale_nonce_actual = stale_nonce_result["state"]
    stale_nonce_expected = "startup-snapshot-nonce-invalid"
    print(
        "[acceptance][startup-foreground-fixture] fixture=stale_nonce "
        + "actual=" + stale_nonce_actual
        + " expected=" + stale_nonce_expected
        + " ownerProblems=" + repr(stale_nonce_result["details"].get("ownerProblems", ())),
        flush=True,
    )
    assert stale_nonce_actual == stale_nonce_expected, (
        "stale receipt nonce must be rejected before PID/resumed checks; "
        + "actual=" + stale_nonce_actual + "; expected=" + stale_nonce_expected
        + "; details=" + repr(stale_nonce_result["details"])
    )

    invalid_snapshot_nonce = dict(base)
    invalid_snapshot_nonce["snapshot-request-id"] = "nqv-view-invalid"
    invalid_snapshot_nonce["snapshot-receipt-request-id"] = "nqv-view-invalid"
    invalid_snapshot_result = classify(attrs=invalid_snapshot_nonce)
    assert invalid_snapshot_result["state"] == "startup-snapshot-nonce-invalid", (
        "malformed snapshot request nonce accepted: " + repr(invalid_snapshot_result)
    )

    signed_instance = dict(base)
    signed_instance["activity-instance-id"] = "-74460626"
    signed_instance["receiver-activity-instance-id"] = "-74460626"
    signed_instance["receiver-instance-id"] = "-106991218"
    signed_instance_result = classify(nonce=123461, attrs=signed_instance)
    assert signed_instance_result["state"] == "start-page-ready", (
        "valid signed System.identityHashCode owner identity was rejected: "
        + repr(signed_instance_result)
    )
    stale_time = dict(base); stale_time["receiver-activity-lifecycle-elapsed-realtime-ms"] = "11000"
    assert classify(attrs=stale_time)["state"] == "receiver-generation-stale"
    wrong_process = "*APP* UID 10123 ProcessRecord{cafe 4371:" + package + "/u0a123}"
    assert classify(processes=wrong_process, ps="PID ARGS\n4371 " + package)["state"] == "system-process-owner-mismatch"
    foreign_window = "mCurrentFocus=Window{bb u0 com.android.permissioncontroller/.GrantPermissionsActivity}\n" + focused_app
    assert classify(nonce=123458, window=foreign_window)["state"] == "foreign-window-focus"
    assert classify(nonce=123459, activity="mResumedActivity: " )["state"] == "activity-not-resumed"
    incomplete = dict(markers); incomplete["home_logo"] = False
    assert classify(nonce=123460, page=incomplete)["state"] == "home-page-markers-incomplete"
    incomplete_copyright = dict(markers); incomplete_copyright["home_copyright"] = False
    assert classify(nonce=123476, page=incomplete_copyright)["state"] == "home-page-markers-incomplete"

    changed_activity_attrs = dict(base)
    changed_activity_attrs["activity-instance-id"] = "74460627"
    changed_activity_attrs["receiver-activity-instance-id"] = "74460627"
    tracker = StartupForegroundTracker()
    assert not tracker.observe(first_ready)["ready"]
    changed_owner = classify(nonce=123458, attrs=changed_activity_attrs)
    changed = tracker.observe(changed_owner)
    assert not changed["ready"] and changed["stable_samples"] == 1
    assert changed["reason"] == "startup-stable-owner-identity-changed"
    print(
        "[acceptance][startup-foreground-fixtures] PASS external PID+receiver PID corroboration; "
        "empty-all-PID-probes mode requires fresh receiver nonce/generation + resumed Activity + focused Window; "
        "both proof modes require two identical signatures; shell ps false positives, PID mismatch, Activity change, "
        "stale nonce and foreign focus fail closed",
        flush=True,
    )
