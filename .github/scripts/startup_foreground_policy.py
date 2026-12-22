"""Fail-closed startup foreground and home-page observation policy."""
from __future__ import annotations

import re

EXPECTED_PACKAGE = "vn.nongquangvinh.nqvbrowser"
EXPECTED_ACTIVITY = "MainActivity"
STARTUP_FOREGROUND_STABLE_SAMPLES = 2

_REQUIRED_HOME_MARKERS = (
    "home_logo", "app_title", "search_control", "no_tabs", "menu_closed",
)


def _positive_int(value):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 1 else None


def _normalise_owner_line(value):
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return re.sub(r"(ActivityRecord|Window)\{[0-9a-fA-F]+", r"\1{#}", text)


def _matches_app_component(value, package_name, activity_name):
    text = str(value or "")
    return package_name in text and activity_name in text


def startup_foreground_stable_signature(
    process_id,
    process_instance_id,
    activity_instance_id,
    resumed_activity,
    current_focus,
    focused_app,
    page_markers,
    page_signature=(),
):
    """Build one immutable owner+page signature; incomplete identity never receives a signature."""
    pid = _positive_int(process_id)
    activity_instance = _positive_int(activity_instance_id)
    process_instance = str(process_instance_id or "").strip()
    resumed = _normalise_owner_line(resumed_activity)
    current = _normalise_owner_line(current_focus)
    focused = _normalise_owner_line(focused_app)
    if (
        pid is None or activity_instance is None or not process_instance
        or not resumed or not current or not focused
        or not isinstance(page_markers, dict)
        or any(key not in page_markers or type(page_markers[key]) is not bool
               for key in _REQUIRED_HOME_MARKERS)
        or not isinstance(page_signature, (list, tuple))
    ):
        return None
    owner_identity = (
        pid,
        process_instance,
        activity_instance,
        resumed,
        current,
        focused,
    )
    page_identity = (
        tuple((key, page_markers[key]) for key in _REQUIRED_HOME_MARKERS),
        tuple(page_signature),
    )
    return ("NQV_STARTUP_FOREGROUND_V1", owner_identity, page_identity)


def startup_foreground_owner_identity_matches(previous_signature, current_signature):
    """Confirm PID, process generation, Activity instance and foreground/focus owners match."""
    if (
        not isinstance(previous_signature, tuple)
        or not isinstance(current_signature, tuple)
        or len(previous_signature) != 3
        or len(current_signature) != 3
        or previous_signature[0] != "NQV_STARTUP_FOREGROUND_V1"
        or current_signature[0] != "NQV_STARTUP_FOREGROUND_V1"
    ):
        return False
    return previous_signature[1] == current_signature[1]


def startup_foreground_two_sample_guard(
    previous_signature,
    current_signature,
    stable_samples,
    required_samples=STARTUP_FOREGROUND_STABLE_SAMPLES,
):
    """Accept only two consecutive identical signatures with the full required sample count."""
    if (
        type(stable_samples) is not int
        or type(required_samples) is not int
        or required_samples < 2
        or stable_samples < required_samples
        or previous_signature is None
        or current_signature is None
    ):
        return False
    return (
        startup_foreground_owner_identity_matches(previous_signature, current_signature)
        and previous_signature == current_signature
    )


def classify_startup_foreground_sample(
    root_attributes,
    pid_output,
    pid_returncode,
    activity_output,
    activity_returncode,
    window_output,
    window_returncode,
    page_markers,
    page_signature=(),
    expected_package=EXPECTED_PACKAGE,
    expected_activity=EXPECTED_ACTIVITY,
):
    """Classify a fresh nonce-bound app snapshot plus independent live PID/WM evidence."""
    attributes = root_attributes if isinstance(root_attributes, dict) else {}
    markers = page_markers if isinstance(page_markers, dict) else {}
    details = {
        "source": str(attributes.get("source", "")),
        "activity": str(attributes.get("activity", "")),
        "processName": str(attributes.get("process-name", "")),
        "processId": str(attributes.get("process-id", "")),
        "processInstanceId": str(attributes.get("process-instance-id", "")),
        "activityInstanceId": str(attributes.get("activity-instance-id", "")),
        "activityResumed": str(attributes.get("activity-resumed", "")),
        "activityForeground": str(attributes.get("activity-foreground", "")),
        "pidof": str(pid_output or "").strip(),
        "pidofRc": int(pid_returncode),
        "activityDumpRc": int(activity_returncode),
        "windowDumpRc": int(window_returncode),
        "pageMarkers": dict(markers),
    }
    if attributes.get("source") != "app-native-view-plus-webview-dom":
        return {"state": "unverified-ui-source", "signature": None, "details": details}

    pid = _positive_int(attributes.get("process-id"))
    activity_instance = _positive_int(attributes.get("activity-instance-id"))
    process_instance = str(attributes.get("process-instance-id") or "").strip()
    process_name = str(attributes.get("process-name") or "").strip()
    if (
        pid is None or activity_instance is None or not process_instance
        or process_name != expected_package
        or str(attributes.get("activity") or "") != expected_activity
    ):
        return {"state": "app-owned-identity-incomplete", "signature": None, "details": details}
    if (
        str(attributes.get("activity-resumed", "")).lower() != "true"
        or str(attributes.get("activity-foreground", "")).lower() != "true"
    ):
        return {"state": "activity-not-resumed", "signature": None, "details": details}

    observed_pid = None
    for token in str(pid_output or "").split():
        observed_pid = _positive_int(token)
        if observed_pid is not None:
            break
    if int(pid_returncode) != 0 or observed_pid != pid:
        details["observedPid"] = observed_pid
        return {"state": "process-not-live-or-changing", "signature": None, "details": details}

    if int(activity_returncode) != 0:
        return {"state": "activity-probe-failed", "signature": None, "details": details}
    activity_lines = [
        line.strip() for line in str(activity_output or "").splitlines()
        if "topResumedActivity" in line
    ]
    if not activity_lines:
        activity_lines = [
            line.strip() for line in str(activity_output or "").splitlines()
            if "mResumedActivity" in line
        ]
    resumed_line = activity_lines[-1] if activity_lines else ""
    details["resumedActivity"] = resumed_line
    if not resumed_line:
        return {"state": "activity-not-resumed", "signature": None, "details": details}
    if not _matches_app_component(resumed_line, expected_package, expected_activity):
        return {"state": "foreign-activity", "signature": None, "details": details}

    if int(window_returncode) != 0:
        return {"state": "window-focus-probe-failed", "signature": None, "details": details}
    focus_lines = [line.strip() for line in str(window_output or "").splitlines()]
    current_focus = next((line for line in reversed(focus_lines) if "mCurrentFocus" in line), "")
    focused_app = next((line for line in reversed(focus_lines) if "mFocusedApp" in line), "")
    details["currentFocus"] = current_focus
    details["focusedApp"] = focused_app
    if not current_focus or not focused_app:
        return {"state": "window-focus-unavailable", "signature": None, "details": details}
    if (
        not _matches_app_component(current_focus, expected_package, expected_activity)
        or not _matches_app_component(focused_app, expected_package, expected_activity)
    ):
        return {"state": "foreign-window-focus", "signature": None, "details": details}

    missing_markers = [key for key in _REQUIRED_HOME_MARKERS if markers.get(key) is not True]
    details["missingHomeMarkers"] = missing_markers
    signature = startup_foreground_stable_signature(
        process_id=pid,
        process_instance_id=process_instance,
        activity_instance_id=activity_instance,
        resumed_activity=resumed_line,
        current_focus=current_focus,
        focused_app=focused_app,
        page_markers=markers,
        page_signature=page_signature,
    )
    if signature is None:
        details["missingStableSignature"] = True
        return {
            "state": "startup-stable-signature-missing",
            "signature": None,
            "details": details,
        }
    if missing_markers:
        return {
            "state": "home-page-markers-incomplete",
            "signature": signature,
            "details": details,
        }
    return {"state": "start-page-ready", "signature": signature, "details": details}


class StartupForegroundTracker:
    """Require two identical consecutive app-owned owner/focus/page signatures."""

    def __init__(self, required_samples=STARTUP_FOREGROUND_STABLE_SAMPLES):
        if type(required_samples) is not int or required_samples < 2:
            raise ValueError("startup foreground requires at least two stable samples")
        self.required_samples = required_samples
        self.last_ready_signature = None
        self.ready_stable_samples = 0
        self.last_wrong_signature = None
        self.wrong_state_stable_samples = 0
        self.last_state = "not-observed"
        self.last_reason = "not-observed"

    def observe(self, sample):
        if not isinstance(sample, dict):
            raise TypeError("startup foreground sample must be a dictionary")
        state = str(sample.get("state") or "unknown")
        signature = sample.get("signature")
        self.last_state = state
        identity_matches = startup_foreground_owner_identity_matches(
            self.last_ready_signature, signature
        )
        previous_signature = self.last_ready_signature
        if state == "start-page-ready" and signature is not None:
            if previous_signature is None:
                self.ready_stable_samples = 1
                self.last_reason = "startup-stable-owner-two-sample-required"
            elif not identity_matches:
                self.ready_stable_samples = 1
                self.last_reason = "startup-stable-owner-identity-changed"
            elif previous_signature != signature:
                self.ready_stable_samples = 1
                self.last_reason = "startup-stable-page-or-focus-signature-changed"
            else:
                self.ready_stable_samples += 1
                self.last_reason = "startup-stable-owner-signature-confirmed"
            self.last_ready_signature = signature
        elif state == "start-page-ready" and signature is None:
            self.last_ready_signature = None
            self.ready_stable_samples = 0
            self.last_reason = "startup-stable-signature-missing"
        else:
            self.last_ready_signature = None
            self.ready_stable_samples = 0
            self.last_reason = "startup-stable-owner-sample-not-ready:" + state

        ready = startup_foreground_two_sample_guard(
            previous_signature if state == "start-page-ready" and signature is not None else None,
            signature,
            self.ready_stable_samples,
            self.required_samples,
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
    """Exercise owner signatures, identity changes, one/missing samples and fail-closed page states."""
    package = EXPECTED_PACKAGE
    activity_line = "topResumedActivity=ActivityRecord{ac u0 " + package + "/.MainActivity t9}"
    current_focus = "mCurrentFocus=Window{aa u0 " + package + "/" + package + ".MainActivity}"
    focused_app = "mFocusedApp=ActivityRecord{ac u0 " + package + "/.MainActivity t9}"
    attributes = {
        "source": "app-native-view-plus-webview-dom",
        "activity": "MainActivity",
        "activity-instance-id": "181474258",
        "process-id": "25020",
        "process-name": package,
        "process-instance-id": "fixture-process-generation",
        "activity-resumed": "true",
        "activity-foreground": "true",
    }
    markers = {
        "home_logo": True,
        "app_title": True,
        "search_control": True,
        "no_tabs": True,
        "menu_closed": True,
    }

    def classify(attrs=None, source=None, activity_dump=None, window_dump=None, page=None, page_signature=None, pid="25020"):
        candidate = dict(attributes if attrs is None else attrs)
        if source is not None:
            candidate["source"] = source
        return classify_startup_foreground_sample(
            candidate,
            pid,
            0,
            activity_line if activity_dump is None else activity_dump,
            0,
            current_focus + "\n" + focused_app if window_dump is None else window_dump,
            0,
            markers if page is None else page,
            page_signature=("logo-view-1", "search-view-2", "window-root-7")
                if page_signature is None else page_signature,
        )

    tracker = StartupForegroundTracker()
    foreign = classify(source="nqv-window")
    for _ in range(4):
        assert foreign["state"] == "unverified-ui-source"
        assert not tracker.observe(foreign)["ready"]
    assert tracker.ready_stable_samples == 0

    delayed_attributes = dict(attributes)
    delayed_attributes["activity-resumed"] = "false"
    delayed = classify(attrs=delayed_attributes)
    assert delayed["state"] == "activity-not-resumed"
    tracker.observe(delayed)

    first_ready = classify()
    assert first_ready["state"] == "start-page-ready"
    assert first_ready["signature"] == startup_foreground_stable_signature(
        25020,
        "fixture-process-generation",
        181474258,
        activity_line,
        current_focus,
        focused_app,
        markers,
        ("logo-view-1", "search-view-2", "window-root-7"),
    )

    # A single good sample is not enough; exactly two equal owner/page signatures are required.
    tracker = StartupForegroundTracker()
    first = tracker.observe(first_ready)
    assert first["stable_samples"] == 1
    assert not first["ready"]
    assert first["reason"] == "startup-stable-owner-two-sample-required"
    assert not startup_foreground_two_sample_guard(
        first_ready["signature"], first_ready["signature"], 1, 2
    )
    second = tracker.observe(first_ready)
    assert second["ready"] and second["stable_samples"] == 2
    assert second["two_sample_guard"]
    assert startup_foreground_two_sample_guard(
        first_ready["signature"], first_ready["signature"], 2, 2
    )

    # A changed Activity identity between samples must reset the two-sample proof.
    tracker = StartupForegroundTracker()
    assert not tracker.observe(first_ready)["ready"]
    changed_attributes = dict(attributes)
    changed_attributes["activity-instance-id"] = "181474259"
    changed_owner = classify(attrs=changed_attributes)
    assert changed_owner["state"] == "start-page-ready"
    assert not startup_foreground_owner_identity_matches(
        first_ready["signature"], changed_owner["signature"]
    )
    changed_result = tracker.observe(changed_owner)
    assert not changed_result["ready"]
    assert changed_result["stable_samples"] == 1
    assert changed_result["reason"] == "startup-stable-owner-identity-changed"
    assert not startup_foreground_two_sample_guard(
        first_ready["signature"], changed_owner["signature"], 2, 2
    )

    # Missing owner generation cannot create a signature and must fail closed.
    missing_signature = startup_foreground_stable_signature(
        25020, "", 181474258, activity_line, current_focus, focused_app,
        markers, ("logo-view-1",),
    )
    assert missing_signature is None
    tracker = StartupForegroundTracker()
    missing_result = tracker.observe({"state": "start-page-ready", "signature": None})
    assert not missing_result["ready"]
    assert missing_result["reason"] == "startup-stable-signature-missing"
    assert not startup_foreground_two_sample_guard(None, first_ready["signature"], 2, 2)

    # A rendered page change under the same Activity is not a repeated page signature.
    tracker = StartupForegroundTracker()
    assert not tracker.observe(first_ready)["ready"]
    changed_page = classify(page_signature=("logo-view-1", "search-view-3", "window-root-7"))
    assert startup_foreground_owner_identity_matches(first_ready["signature"], changed_page["signature"])
    page_result = tracker.observe(changed_page)
    assert not page_result["ready"]
    assert page_result["reason"] == "startup-stable-page-or-focus-signature-changed"

    tracker = StartupForegroundTracker()
    foreign_focus = (
        "mCurrentFocus=Window{bb u0 com.android.permissioncontroller/.GrantPermissionsActivity}\n"
        + focused_app
    )
    focus_changed = classify(window_dump=foreign_focus)
    assert focus_changed["state"] == "foreign-window-focus"
    tracker.observe(focus_changed)
    assert tracker.observe(first_ready)["stable_samples"] == 1
    assert not tracker.observe(focus_changed)["ready"]
    assert tracker.observe(first_ready)["stable_samples"] == 1
    assert tracker.observe(first_ready)["ready"]

    tracker = StartupForegroundTracker()
    incomplete_markers = dict(markers)
    incomplete_markers["home_logo"] = False
    wrong = classify(page=incomplete_markers)
    assert wrong["state"] == "home-page-markers-incomplete"
    tracker.observe(wrong)
    tracker.observe(wrong)
    assert startup_foreground_deadline_outcome(wrong["state"], tracker)[0] == "FAIL_ASSERT"

    assert classify(pid="25021")["state"] == "process-not-live-or-changing"
    assert startup_foreground_deadline_outcome("unverified-ui-source", StartupForegroundTracker())[0] == "TIMEOUT_UI_OBSERVATION"
    print(
        "[startup-foreground-policy] PASS stable-signature; same-owner-two-samples; "
        "changed-owner-rejected; missing-signature-rejected; one-sample-rejected; "
        "page-change-resets; focus-transition-resets; persistent-wrong-page-fail-closed",
        flush=True,
    )
