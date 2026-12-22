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
    signature = (
        pid,
        process_instance,
        activity_instance,
        _normalise_owner_line(resumed_line),
        _normalise_owner_line(current_focus),
        _normalise_owner_line(focused_app),
        tuple(sorted((str(key), bool(value)) for key, value in markers.items())),
        tuple(page_signature) if isinstance(page_signature, (list, tuple)) else str(page_signature),
    )
    if missing_markers:
        return {
            "state": "home-page-markers-incomplete",
            "signature": signature,
            "details": details,
        }
    return {"state": "start-page-ready", "signature": signature, "details": details}


class StartupForegroundTracker:
    """Require two identical consecutive owner/focus/page samples."""

    def __init__(self, required_samples=STARTUP_FOREGROUND_STABLE_SAMPLES):
        if type(required_samples) is not int or required_samples < 2:
            raise ValueError("startup foreground requires at least two stable samples")
        self.required_samples = required_samples
        self.last_ready_signature = None
        self.ready_stable_samples = 0
        self.last_wrong_signature = None
        self.wrong_state_stable_samples = 0
        self.last_state = "not-observed"

    def observe(self, sample):
        if not isinstance(sample, dict):
            raise TypeError("startup foreground sample must be a dictionary")
        state = str(sample.get("state") or "unknown")
        signature = sample.get("signature")
        self.last_state = state
        if state == "start-page-ready" and signature is not None:
            if signature == self.last_ready_signature:
                self.ready_stable_samples += 1
            else:
                self.last_ready_signature = signature
                self.ready_stable_samples = 1
        else:
            self.last_ready_signature = None
            self.ready_stable_samples = 0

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
            "ready": state == "start-page-ready" and self.ready_stable_samples >= self.required_samples,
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
    """Exercise foreign windows, delayed resume, focus changes and fail-closed page states."""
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
        "home_logo": True, "app_title": True, "search_control": True,
        "no_tabs": True, "menu_closed": True,
    }

    def classify(attrs=None, source=None, activity_dump=None, window_dump=None, page=None, pid="25020"):
        candidate = dict(attributes if attrs is None else attrs)
        if source is not None:
            candidate["source"] = source
        return classify_startup_foreground_sample(
            candidate, pid, 0,
            activity_line if activity_dump is None else activity_dump, 0,
            current_focus + "\n" + focused_app if window_dump is None else window_dump, 0,
            markers if page is None else page,
            page_signature=("logo-view-1", "search-view-2", "window-root-7"),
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
    assert tracker.observe(first_ready)["stable_samples"] == 1
    assert tracker.observe(first_ready)["ready"] is True

    tracker = StartupForegroundTracker()
    foreign_focus = (
        "mCurrentFocus=Window{bb u0 com.android.permissioncontroller/.GrantPermissionsActivity}\n"
        + focused_app
    )
    focus_changed = classify(window_dump=foreign_focus)
    assert focus_changed["state"] == "foreign-window-focus"
    tracker.observe(focus_changed)
    assert tracker.observe(first_ready)["stable_samples"] == 1
    assert tracker.observe(focus_changed)["stable_samples"] == 0
    assert tracker.observe(first_ready)["stable_samples"] == 1
    assert tracker.observe(first_ready)["ready"] is True

    tracker = StartupForegroundTracker()
    incomplete_markers = dict(markers)
    incomplete_markers["home_logo"] = False
    wrong = classify(page=incomplete_markers)
    assert wrong["state"] == "home-page-markers-incomplete"
    tracker.observe(wrong)
    tracker.observe(wrong)
    assert startup_foreground_deadline_outcome(wrong["state"], tracker)[0] == "FAIL_ASSERT"

    tracker = StartupForegroundTracker()
    changing_attributes = dict(attributes)
    changing_attributes["activity-instance-id"] = "181474259"
    changed_owner = classify(attrs=changing_attributes)
    assert tracker.observe(first_ready)["stable_samples"] == 1
    assert tracker.observe(changed_owner)["stable_samples"] == 1
    assert tracker.observe(first_ready)["ready"] is False

    assert classify(pid="25021")["state"] == "process-not-live-or-changing"
    assert startup_foreground_deadline_outcome("unverified-ui-source", StartupForegroundTracker())[0] == "TIMEOUT_UI_OBSERVATION"
    print(
        "[startup-foreground-policy] PASS repeated-unverified-window; delayed-Activity-resume; "
        "focus-transition-resets-stability; two-identical-home-proofs; identity-change-resets; "
        "persistent-wrong-page-fail-closed",
        flush=True,
    )
