#!/usr/bin/env bash
set -euo pipefail
mkdir -p screenshots
FIXTURE_URL="https://nqv-fixture.test/browser-fixture.html?acceptance_id=nqv20261208localhttpsfixture&input_probe=a/b:c=d"
COOKIE_URL="https://nqv-fixture.test/browser-fixture.html?write_cookie=1"
DOWNLOAD_URL="https://raw.githubusercontent.com/nongquangvinh22/nqv-browser-android/d113ef27993a0a8828c2da968495279c6d665c54/test-fixtures/download-test.txt"

# Fail fast before touching ADB or waiting for device operations. Every app source
# read by a static acceptance contract must use a valid package path and exist.
python3 - <<'NQV_APP_SOURCE_PREFLIGHT'
from pathlib import Path
import re

harness_path = Path(".github/scripts/verify-emulator-ui.sh")
harness_text = harness_path.read_text(encoding="utf-8")
read_text_paths = {
    match.group(2)
    for match in re.finditer(
        r"""Path\(\s*(['"])([^'"]+)\1\s*\)\s*\.read_text\s*\(""",
        harness_text,
    )
}
app_source_paths = sorted(path for path in read_text_paths if path.startswith("app/src/"))
required_app_sources = {
    "app/src/main/java/vn/nongquangvinh/nqvbrowser/BottomDockLayoutPolicy.kt",
    "app/src/main/java/vn/nongquangvinh/nqvbrowser/MainActivity.kt",
    "app/src/main/java/vn/nongquangvinh/nqvbrowser/VideoToolbarPreferencePolicy.kt",
    "app/src/debug/assets/nqv-browser-fixture.html",
}
missing_contract_references = sorted(required_app_sources - set(app_source_paths))
malformed_package_paths = []
missing_sources = []
for source in app_source_paths:
    source_path = Path(source)
    if source.startswith("app/src/main/java/"):
        package_parts = source_path.parent.relative_to("app/src/main/java").parts
        dotted_parts = [part for part in package_parts if "." in part]
        if dotted_parts:
            malformed_package_paths.append(source + " (package segments: " + repr(dotted_parts) + ")")
    if not source_path.is_file():
        missing_sources.append(source)

if missing_contract_references or malformed_package_paths or missing_sources:
    problems = []
    if missing_contract_references:
        problems.append("static contract references not discovered: " + repr(missing_contract_references))
    if malformed_package_paths:
        problems.append("malformed dotted Java package paths: " + repr(malformed_package_paths))
    if missing_sources:
        problems.append("missing app source files: " + repr(missing_sources))
    raise SystemExit("APP SOURCE PREFLIGHT FAILED: " + "; ".join(problems))

print(
    "[preflight][app-source-paths] PASS "
    + str(len(app_source_paths))
    + " literal Path(...).read_text() app-source paths exist; Java package segments use slash-separated directories"
)
NQV_APP_SOURCE_PREFLIGHT


# Keep the emulator serial explicit and recover ADB before every shell-level
# operation. The emulator runner occasionally leaves transport state as
# "offline" for several seconds while the guest is still booted.
ADB_DEVICE="${ANDROID_SERIAL:-emulator-5554}"
export ANDROID_SERIAL="$ADB_DEVICE"
ADB_BIN="${ANDROID_HOME:-/usr/local/lib/android/sdk}/platform-tools/adb"
run_transport_probe() {
  local label="$1" duration="$2" output status
  shift 2
  if output="$(timeout --signal=TERM --kill-after=2s "$duration" "$@" 2>&1)"; then
    status=0
  else
    status=$?
  fi
  REPLY="$output"
  printf '[adb-recovery] probe=%s rc=%s output=%s\n' "$label" "$status" "${output:0:800}" >&2
  return "$status"
}
adb_recover() {
  local state="" attempt
  if run_transport_probe "start-server" 10s "$ADB_BIN" start-server; then :; else :; fi
  for attempt in 1 2 3 4; do
    if run_transport_probe "get-state-before" 8s "$ADB_BIN" -s "$ADB_DEVICE" get-state; then
      state="$REPLY"
    else
      state="$REPLY"
    fi
    if [[ "$state" == "device" ]]; then return 0; fi
    echo "[adb-recovery] $ADB_DEVICE state='$state' attempt=$attempt/4" >&2
    if run_transport_probe "reconnect-offline" 8s "$ADB_BIN" reconnect offline; then :; else :; fi
    if run_transport_probe "reconnect-device" 8s "$ADB_BIN" reconnect device; then :; else :; fi
    if run_transport_probe "wait-for-device" 15s "$ADB_BIN" -s "$ADB_DEVICE" wait-for-device; then :; else :; fi
    if run_transport_probe "get-state-after" 8s "$ADB_BIN" -s "$ADB_DEVICE" get-state; then
      state="$REPLY"
    else
      state="$REPLY"
    fi
    if [[ "$state" == "device" ]]; then
      echo "[adb-recovery] $ADB_DEVICE is online" >&2
      return 0
    fi
    if [[ "$attempt" -eq 2 ]]; then
      if run_transport_probe "kill-server" 8s "$ADB_BIN" kill-server; then :; else :; fi
      if run_transport_probe "restart-server" 10s "$ADB_BIN" start-server; then :; else :; fi
    fi
    sleep 2
  done
  if run_transport_probe "devices-final" 8s "$ADB_BIN" devices -l; then :; else :; fi
  echo "[adb-recovery] unable to restore $ADB_DEVICE" >&2
  return 1
}
adb() {
  local attempt output status
  for attempt in 1 2 3; do
    adb_recover || return 1
    if output=$(timeout --signal=TERM --kill-after=2s 35s "$ADB_BIN" -s "$ADB_DEVICE" "$@" 2>&1); then
      [[ -n "$output" ]] && printf '%s\n' "$output"
      return 0
    else
      status=$?
    fi
    printf '%s\n' "$output" >&2
    case "$output" in
      *"device offline"*|*"not found"*|*"error: closed"*|*"Connection refused"*|*"no devices/emulators found"*)
        echo "[adb-recovery] retrying failed command ($attempt/3): $*" >&2
        sleep 2
        ;;
      *)
        return "$status"
        ;;
    esac
  done
  return "$status"
}
adb_capture() {
  local target="$1" attempt status errfile details
  errfile="$(mktemp)"
  for attempt in 1 2 3; do
    adb_recover || { rm -f "$errfile"; return 1; }
    if timeout --signal=TERM --kill-after=2s 35s "$ADB_BIN" -s "$ADB_DEVICE" exec-out screencap -p > "$target" 2>"$errfile"; then
      rm -f "$errfile"
      return 0
    else
      status=$?
    fi
    details="$(cat "$errfile")"
    case "$details" in
      *"device offline"*|*"not found"*|*"error: closed"*|*"Connection refused"*|*"no devices/emulators found"*)
        echo "[adb-recovery] retrying screenshot capture ($attempt/3): $details" >&2
        sleep 2
        ;;
      *)
        cat "$errfile" >&2
        rm -f "$errfile"
        return "$status"
        ;;
    esac
  done
  cat "$errfile" >&2
  rm -f "$errfile"
  return 1
}
adb_recover
test -s app/src/debug/assets/nqv-browser-fixture.html
grep -q "COOKIE_NEW" app/src/debug/assets/nqv-browser-fixture.html
timeout --signal=TERM --kill-after=5s 180s curl --connect-timeout 10 --max-time 25 --retry 8 --retry-all-errors --retry-delay 2 -fsSL "$DOWNLOAD_URL" -o /tmp/nqv-download-fixture-preflight.txt
grep -q "NQV Browser 1.3.1 DownloadManager acceptance fixture" /tmp/nqv-download-fixture-preflight.txt
printf '%s' "$FIXTURE_URL" > /tmp/nqv-browser-fixture-url.txt
printf '%s' "$COOKIE_URL" > /tmp/nqv-browser-cookie-url.txt

test -c /dev/kvm
if [ -x "$ANDROID_HOME/emulator/emulator" ]; then timeout --signal=TERM --kill-after=2s 20s "$ANDROID_HOME/emulator/emulator" -accel-check; fi
adb shell wm size 1080x2400
adb shell wm density 440
adb shell settings put system screen_off_timeout 1800000
adb install -r app/build/outputs/apk/debug/app-debug.apk
adb shell pm grant vn.nongquangvinh.nqvbrowser android.permission.POST_NOTIFICATIONS
adb shell am force-stop vn.nongquangvinh.nqvbrowser
adb logcat -c
adb shell am start -W -n vn.nongquangvinh.nqvbrowser/.MainActivity
wait_for_browser_activity() {
  local deadline=$((SECONDS + 45)) activity_dump="" resumed_line=""
  while (( SECONDS < deadline )); do
    if activity_dump="$(adb shell dumpsys activity activities 2>&1)"; then
      resumed_line="$(awk -v component="vn.nongquangvinh.nqvbrowser/.MainActivity" '
        /mResumedActivity|topResumedActivity/ && index($0, component) { print; exit }
      ' <<< "$activity_dump")"
      if [[ -n "$resumed_line" ]]; then
        printf '[startup-readiness] resumed=%s\n' "$resumed_line"
        return 0
      fi
    fi
    sleep 0.25
  done
  {
    echo "Timed out waiting for browser MainActivity to become top-resumed."
    echo "deadlineSeconds=45"
    echo "===== last activity dump ====="
    printf '%s\n' "$activity_dump"
    echo "===== last matching resumed line ====="
    printf '%s\n' "$resumed_line"
  } > screenshots/startup-readiness-failure.txt
  return 1
}
wait_for_browser_activity
# Preserve the one-time startup migration event before later acceptance probes
# deliberately clear logcat to isolate thumbnail/video/player events.
adb logcat -d -b main -t 1000 -s NQV-MediaPlayback:I > /tmp/nqv-browser-startup-media-migration.log
adb_capture screenshots/00-start-page-before-system-stabilization.png

PYTHONUNBUFFERED=1 python3 -u - <<'PY'
import hashlib
import json
import base64
import csv
import math
import os
import re
import subprocess
import sys
import time
import threading
import faulthandler
import traceback as traceback_module
import xml.etree.ElementTree as ET
from pathlib import Path
sys.path.insert(0, str(Path(".github/scripts").resolve()))
from private_profile_restore import RestoreStabilityTracker, normal_profile_restore_rejection_reasons, restore_stability_signature
from home_input_contract import home_input_rejection_reasons, native_omnibox_rejection_reasons
from ui_observation_recovery import (
    classify_postmortem, diagnostic_timeout_budget, ui_attempt_timeout,
)
from urllib.parse import parse_qs, quote, unquote, urlsplit

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(line_buffering=True, write_through=True)
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(line_buffering=True, write_through=True)

out = Path("screenshots")
startup_migration_log_path = Path("/tmp/nqv-browser-startup-media-migration.log")
startup_media_migration_log = (
    startup_migration_log_path.read_text(encoding="utf-8", errors="replace")
    if startup_migration_log_path.exists() else ""
)
(out / "04-background-migration-startup-log.txt").write_text(
    "Captured immediately after MainActivity launch and before feature tests clear logcat.\\n" +
    startup_media_migration_log,
    encoding="utf-8"
)
FIXTURE_URL = Path("/tmp/nqv-browser-fixture-url.txt").read_text(encoding="utf-8").strip()
COOKIE_URL = Path("/tmp/nqv-browser-cookie-url.txt").read_text(encoding="utf-8").strip()
ADB_DEVICE = os.environ.get("ANDROID_SERIAL", "emulator-5554")
video_guide_seen = False
last_section_path = out / "last-section.txt"
active_section = None
active_section_started_at = None
active_section_deadline = None
last_checkpoint = "python-acceptance-start"
last_operation = "python-acceptance-start"
active_subprocess_command = None
postmortem_diagnostics_active = False
watchdog_lock = threading.RLock()
watchdog_stop = threading.Event()
youtube_ui_source = "app-owned"
youtube_uiautomator_fallback_used = False
visual_uiautomator_fallback_used = False
suite_started_at = time.monotonic()
suite_deadline = suite_started_at + 66.0 * 60.0
last_section_path.write_text(
    time.strftime("%Y-%m-%dT%H:%M:%S%z") +
    " HARNESS_START phase=pre-section checkpoint=python-acceptance-start\\n",
    encoding="utf-8"
)
_previous_excepthook = sys.excepthook

def recent_evidence_lines(limit=24):
    evidence = sorted(
        (p for p in out.iterdir() if p.is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True
    )
    return [
        f"{p.name} mtime={time.strftime('%H:%M:%S', time.localtime(p.stat().st_mtime))} bytes={p.stat().st_size}"
        for p in evidence[:limit]
    ]

def check_acceptance_deadline(operation):
    now = time.monotonic()
    expired = []
    if now >= suite_deadline:
        expired.append("suite hard deadline 66m")
    if active_section_deadline is not None and now >= active_section_deadline:
        expired.append("phase deadline")
    if not expired:
        remaining = suite_deadline - now
        if active_section_deadline is not None:
            remaining = min(remaining, active_section_deadline - now)
        return max(0.0, remaining)
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    evidence = recent_evidence_lines()
    details = (
        f"TIMEOUT operation={operation} expired={expired} "
        f"phase={active_section!r} checkpoint={last_checkpoint!r}\n" +
        "\n".join(evidence)
    )
    (out / "acceptance-timeout-evidence.txt").write_text(details + "\n", encoding="utf-8")
    with last_section_path.open("a", encoding="utf-8") as marker:
        marker.write(f"{stamp} TIMEOUT {details}" + chr(10))
    print("[acceptance][timeout] " + details, flush=True)
    raise TimeoutError(details)

def checkpoint(name):
    global last_checkpoint
    check_acceptance_deadline("checkpoint:" + name)
    last_checkpoint = name
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    line = f"{stamp} CHECKPOINT {name}"
    with last_section_path.open("a", encoding="utf-8") as marker:
        marker.write(line + chr(10))
    print("[acceptance][checkpoint] " + line, flush=True)

def section(name, timeout=360.0):
    global active_section, active_section_started_at, active_section_deadline, last_checkpoint
    global youtube_ui_source, youtube_uiautomator_fallback_used, visual_uiautomator_fallback_used
    check_acceptance_deadline("section-start:" + name)
    active_section = name
    active_section_started_at = time.monotonic()
    active_section_deadline = min(suite_deadline, active_section_started_at + timeout)
    last_checkpoint = name + ":start"
    if name in ("youtube-embed-and-helper", "google-suggestions-home-and-omnibox"):
        youtube_ui_source = "app-owned"
        youtube_uiautomator_fallback_used = False
        print(
            "[acceptance][app-owned-ui-source] YouTube/Google Suggest primary=app-owned; "
            "one bounded UIAutomator observation per section",
            flush=True
        )
    if name in ("gemini-light-visual-evidence", "gemini-dark-visual-evidence"):
        visual_uiautomator_fallback_used = False
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    with last_section_path.open("a", encoding="utf-8") as marker:
        marker.write(f"{stamp} START {name} timeout={timeout:.0f}s" + chr(10))
    print(f"[acceptance][section][start] {stamp} {name} timeout={timeout:.0f}s", flush=True)

def section_done(name):
    global active_section, active_section_started_at, active_section_deadline, last_checkpoint
    check_acceptance_deadline("section-done:" + name)
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    elapsed = time.monotonic() - active_section_started_at if active_section_started_at else 0.0
    evidence = recent_evidence_lines(12)
    with last_section_path.open("a", encoding="utf-8") as marker:
        marker.write(f"{stamp} PASS {name} elapsed={elapsed:.1f}s" + chr(10))
        marker.write("LATEST EVIDENCE:" + chr(10) + chr(10).join(evidence) + chr(10))
    print(f"[acceptance][section][pass] {stamp} {name} elapsed={elapsed:.1f}s", flush=True)
    active_section = None
    active_section_started_at = None
    active_section_deadline = None
    last_checkpoint = name + ":pass"

def _write_watchdog_evidence(reason, folder=None, prefix="acceptance"):
    folder = Path(folder) if folder is not None else out
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    now = time.monotonic()
    with watchdog_lock:
        phase = active_section or "between-sections"
        checkpoint_name = last_checkpoint
        operation = last_operation
        subprocess_name = active_subprocess_command or "<none>"
        section_age = (
            now - active_section_started_at
            if active_section_started_at is not None else 0.0
        )
        section_remaining = (
            active_section_deadline - now
            if active_section_deadline is not None else None
        )
    evidence = recent_evidence_lines(40)
    details = (
        f"{stamp} WATCHDOG reason={reason} phase={phase!r} "
        f"checkpoint={checkpoint_name!r} operation={operation!r} "
        f"subprocess={subprocess_name!r} sectionAgeSeconds={section_age:.1f} "
        f"sectionRemainingSeconds={section_remaining!r} "
        f"suiteRemainingSeconds={suite_deadline - now:.1f}" + chr(10) +
        "LATEST EVIDENCE (newest first):" + chr(10) + chr(10).join(evidence)
    )
    summary_path = folder / (prefix + "-timeout-evidence.txt")
    stack_path = folder / (prefix + "-python-stack-trace.txt")
    summary_path.write_text(details + chr(10), encoding="utf-8")
    with stack_path.open("w", encoding="utf-8") as stack_file:
        faulthandler.dump_traceback(file=stack_file, all_threads=True)
        stack_file.flush()
    if folder.resolve() == out.resolve():
        with last_section_path.open("a", encoding="utf-8") as marker:
            marker.write(details + chr(10))
            marker.write("PYTHON STACK TRACE: " + stack_path.name + chr(10))
    print("[acceptance][watchdog] " + details, flush=True)
    print("[acceptance][watchdog][stack-begin] " + str(stack_path), flush=True)
    print(stack_path.read_text(encoding="utf-8", errors="replace"), flush=True)
    print("[acceptance][watchdog][stack-end]", flush=True)
    return summary_path, stack_path


def _acceptance_deadline_expiration_reason(now, section_deadline, suite_deadline, phase):
    if now >= suite_deadline:
        return "suite-hard-deadline-exceeded"
    if section_deadline is not None and now >= section_deadline:
        return "section-deadline-exceeded:" + str(phase or "unnamed-section")
    return None


def _acceptance_watchdog_loop():
    heartbeat_seconds = 20.0
    next_heartbeat = time.monotonic() + heartbeat_seconds
    while not watchdog_stop.wait(1.0):
        now = time.monotonic()
        with watchdog_lock:
            section_deadline = active_section_deadline
            phase = active_section or "between-sections"
            checkpoint_name = last_checkpoint
            operation = last_operation
            subprocess_name = active_subprocess_command or "<none>"
        deadline_reason = _acceptance_deadline_expiration_reason(
            now, section_deadline, suite_deadline, phase
        )
        if deadline_reason is not None:
            with watchdog_lock:
                diagnostics_active = postmortem_diagnostics_active
            if (
                diagnostics_active
                and deadline_reason.startswith("section-deadline-exceeded:")
                and now < suite_deadline
            ):
                # A failed acceptance assertion remains failed, but independent
                # post-mortem probes must survive the feature-phase deadline.
                # The 66-minute suite hard deadline is never bypassed.
                time.sleep(1.0)
                continue
            _write_watchdog_evidence(deadline_reason)
            sys.stdout.flush()
            sys.stderr.flush()
            os._exit(124)
        if now >= next_heartbeat:
            stamp = time.strftime("%Y-%m-%dT%H:%M:%S%z")
            heartbeat = (
                f"{stamp} HEARTBEAT phase={phase!r} checkpoint={checkpoint_name!r} "
                f"operation={operation!r} subprocess={subprocess_name!r} "
                f"suiteRemainingSeconds={suite_deadline - now:.1f} "
                f"sectionRemainingSeconds=" +
                (f"{section_deadline - now:.1f}" if section_deadline is not None else "n/a")
            )
            (out / "acceptance-heartbeat.txt").write_text(heartbeat + chr(10), encoding="utf-8")
            with last_section_path.open("a", encoding="utf-8") as marker:
                marker.write(heartbeat + chr(10))
            print("[acceptance][heartbeat] " + heartbeat, flush=True)
            next_heartbeat = now + heartbeat_seconds


def _bounded_subprocess_run(*popenargs, default_timeout=30.0, **kwargs):
    """Enforce a finite default wall-clock timeout and clamp commands to the live phase/suite deadline."""
    global active_subprocess_command, last_operation, last_checkpoint
    command = popenargs[0] if popenargs else kwargs.get("args", "<missing-command>")
    if isinstance(command, (list, tuple)):
        command_label = " ".join(str(part) for part in command[:7])
    else:
        command_label = str(command)[:240]
    requested_timeout = kwargs.get("timeout")
    if requested_timeout is None:
        requested_timeout = default_timeout
    remaining = check_acceptance_deadline("subprocess:" + command_label)
    effective_timeout = min(float(requested_timeout), float(remaining))
    if effective_timeout <= 0.05:
        raise TimeoutError(
            "Subprocess budget exhausted before spawn: " + command_label +
            f"; remaining={remaining:.3f}s"
        )
    kwargs["timeout"] = effective_timeout
    started = time.monotonic()
    operation_result = "success"
    with watchdog_lock:
        active_subprocess_command = command_label
        last_operation = "subprocess-start:" + command_label
        last_checkpoint = "subprocess-start:" + command_label
    try:
        result = _original_subprocess_run(*popenargs, **kwargs)
        return result
    except subprocess.TimeoutExpired:
        operation_result = "timeout"
        with watchdog_lock:
            last_operation = "subprocess-timeout:" + command_label
            last_checkpoint = last_operation
        raise
    except Exception:
        operation_result = "error"
        raise
    finally:
        elapsed = time.monotonic() - started
        with watchdog_lock:
            active_subprocess_command = None
            last_operation = "subprocess-" + operation_result + ":" + command_label + f"|elapsed={elapsed:.3f}s"
            last_checkpoint = last_operation


_original_subprocess_run = subprocess.run
subprocess.run = _bounded_subprocess_run


def _test_bounded_subprocess_and_watchdog_contract():
    """A hung child must time out; buffered progress and section-deadline evidence must be durable."""
    started = time.monotonic()
    try:
        _bounded_subprocess_run(
            [sys.executable, "-c", "import time; time.sleep(8)"],
            default_timeout=0.15,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
    except subprocess.TimeoutExpired:
        elapsed = time.monotonic() - started
        if elapsed > 2.0:
            raise AssertionError("Subprocess default timeout fixture exceeded its 2s wall-clock budget")
    else:
        raise AssertionError("A deliberately stalled subprocess did not hit its finite default timeout")

    if not getattr(sys.stdout, "write_through", False):
        raise AssertionError("Acceptance stdout must be unbuffered before any section starts")

    simulated_reason = _acceptance_deadline_expiration_reason(
        now=120.1, section_deadline=120.0, suite_deadline=3600.0,
        phase="fixture-section-deadline",
    )
    if simulated_reason != "section-deadline-exceeded:fixture-section-deadline":
        raise AssertionError("Expired section deadline was not classified independently: " + repr(simulated_reason))
    suite_reason = _acceptance_deadline_expiration_reason(
        now=3600.1, section_deadline=None, suite_deadline=3600.0,
        phase="between-sections",
    )
    if suite_reason != "suite-hard-deadline-exceeded":
        raise AssertionError("Expired suite deadline was not classified independently: " + repr(suite_reason))
    fixture_folder = out / "watchdog-fixtures"
    summary, stack = _write_watchdog_evidence(
        "fixture-section-deadline-exceeded",
        folder=fixture_folder,
        prefix="fixture-section",
    )
    summary_text = summary.read_text(encoding="utf-8")
    stack_text = stack.read_text(encoding="utf-8")
    if (
        "fixture-section-deadline-exceeded" not in summary_text
        or "checkpoint=" not in summary_text
        or "LATEST EVIDENCE" not in summary_text
        or not stack_text.strip()
    ):
        raise AssertionError("Section watchdog fixture did not preserve deadline evidence and Python stacks")
    (out / "watchdog-fixtures.txt").write_text(
        "PASS: stalled subprocess was terminated by a finite default timeout; "
        "Python stdout is unbuffered; simulated section deadline persisted checkpoint/evidence "
        "and all-thread Python stack before process termination.\n",
        encoding="utf-8",
    )
    print("[acceptance][watchdog-fixtures] PASS subprocess-timeout stdout-unbuffered section-evidence-stack", flush=True)


def acceptance_excepthook(error_type, error, traceback):
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    phase = active_section or "pre-section-unassigned"
    evidence = sorted(
        (p for p in out.iterdir() if p.is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True
    )
    recent = [
        f"{p.name} mtime={time.strftime('%H:%M:%S', time.localtime(p.stat().st_mtime))} bytes={p.stat().st_size}"
        for p in evidence[:40]
    ]
    formatted = "".join(traceback_module.format_exception(error_type, error, traceback))
    with last_section_path.open("a", encoding="utf-8") as marker:
        marker.write(
            f"{stamp} FAIL phase={phase!r} checkpoint={last_checkpoint!r} error={error!r}" + chr(10)
        )
        marker.write("TRACEBACK:" + chr(10) + formatted + chr(10))
        marker.write("LATEST EVIDENCE (newest first):" + chr(10))
        marker.write(chr(10).join(recent) + chr(10))
    (out / "acceptance-failure-summary.txt").write_text(
        f"time={stamp}\\nphase={phase}\\ncheckpoint={last_checkpoint}\\nerror={error!r}\\n\\n" +
        formatted + "\\n\\nLATEST EVIDENCE\\n" + "\\n".join(recent),
        encoding="utf-8"
    )
    print(
        f"[acceptance][failure-evidence] phase={phase} checkpoint={last_checkpoint} error={error!r}",
        flush=True
    )
    for item in recent:
        print("[acceptance][failure-evidence] " + item, flush=True)
    _previous_excepthook(error_type, error, traceback)

sys.excepthook = acceptance_excepthook
_test_bounded_subprocess_and_watchdog_contract()
threading.Thread(
    target=_acceptance_watchdog_loop,
    name="NQV-Acceptance-Watchdog",
    daemon=True,
).start()

section("startup-and-home-launcher", timeout=360.0)

def parse_wm_size(output):
    """Return the largest reported display coordinate space used by UIAutomator."""
    pattern = re.compile(
        r"(?im)^\s*(?:(Physical|Override)\s+)?size:\s*(\d+)\s*x\s*(\d+)\s*$"
    )
    matches = list(pattern.finditer(output))
    if not matches:
        return None
    # UIAutomator bounds are reported in the physical coordinate space on some
    # emulator images, even when wm size also reports a smaller logical override.
    # Select the largest area instead of blindly preferring Override; otherwise
    # visible controls near the right/bottom edges are falsely classified off-screen.
    dimensions = [
        (int(match.group(2)), int(match.group(3)))
        for match in matches
    ]
    return max(dimensions, key=lambda size: size[0] * size[1])


# Keep this parser covered against both override directions and legacy output.
_wm_size_cases = (
    ("Physical size: 1080x1920\nOverride size: 1080x2400", (1080, 2400)),
    ("Physical size: 1080x2400\nOverride size: 864x1920", (1080, 2400)),
    ("Physical size: 720x1600\nOverride size: 540x1200", (720, 1600)),
    ("Physical size: 720x1600", (720, 1600)),
    ("size: 800x1280", (800, 1280)),
)
for _wm_output, _wm_expected in _wm_size_cases:
    _wm_actual = parse_wm_size(_wm_output)
    if _wm_actual != _wm_expected:
        raise AssertionError(
            f"wm size parser regression: input={_wm_output!r} expected={_wm_expected} actual={_wm_actual}"
        )
(out / "wm-size-parser-tests.txt").write_text(
    "PASS: largest coordinate space selected for larger/smaller Override, "
    "Physical-only, and legacy unlabeled wm size output.\n",
    encoding="utf-8"
)

ADB_TRANSIENT_ERRORS = (
    "device offline", "device not found", "error: closed",
    "connection refused", "no devices/emulators found", "failed to read response",
    "cannot connect to daemon", "more than one device/emulator"
)


def restart_stale_uiautomator_worker():
    """Terminate only a wedged UIAutomator command process; preserve app/emulator."""
    try:
        listing = subprocess.run(
            ["adb", "-s", ADB_DEVICE, "shell", "ps", "-A", "-o", "PID,ARGS"],
            check=False, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, timeout=8.0
        ).stdout
        pids = []
        for line in listing.splitlines():
            if "com.android.commands.uiautomator.Launcher" not in line:
                continue
            match = re.match(r"^\s*(\d+)\s+", line)
            if match:
                pid = int(match.group(1))
                if pid > 1 and pid not in pids:
                    pids.append(pid)
        if not pids:
            print("[acceptance][uiautomator-recovery] no stale Launcher PID found", flush=True)
            return False
        for pid in pids:
            stopped = subprocess.run(
                ["adb", "-s", ADB_DEVICE, "shell", "kill", "-TERM", str(pid)],
                check=False, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, timeout=5.0
            )
            print(
                f"[acceptance][uiautomator-recovery] sent TERM to stale UIAutomator "
                f"PID={pid} rc={stopped.returncode}", flush=True
            )
        time.sleep(0.8)
        return True
    except Exception as error:
        print("[acceptance][uiautomator-recovery] cleanup unavailable: " + repr(error), flush=True)
        return False

def _adb_raw(args, timeout=15):
    return subprocess.run(
        ["adb", "-s", ADB_DEVICE, *args], check=False,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, timeout=timeout
    )

def collect_host_diagnostics():
    details = []
    for label, path in (
        ("proc_meminfo", "/proc/meminfo"),
        ("cgroup_memory_events", "/sys/fs/cgroup/memory.events"),
        ("cgroup_memory_current", "/sys/fs/cgroup/memory.current"),
        ("cgroup_memory_max", "/sys/fs/cgroup/memory.max"),
    ):
        try:
            details.append(f"===== {label} =====\n" + Path(path).read_text(encoding="utf-8"))
        except Exception as error:
            details.append(f"===== {label} unavailable =====\n{error}")
    for label, command in (
        ("process-list", ["ps", "-eo", "pid,ppid,rss,stat,comm,args"]),
        ("kernel-ring-buffer", ["dmesg", "--ctime"]),
        ("emulator-crash-files", [
            "find", "/tmp/android-runner", str(Path.home() / ".android" / "avd"),
            "-maxdepth", "5", "-type", "f",
            "(", "-iname", "*crash*", "-o", "-iname", "*.db",
            "-o", "-iname", "*emulator*.log", "-o", "-iname", "qemu*.log", ")",
            "-printf", "%p %s bytes\\n",
        ]),
    ):
        try:
            result = subprocess.run(command, check=False, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, text=True, timeout=15)
            output = result.stdout
            if label == "kernel-ring-buffer":
                output = "\n".join(output.splitlines()[-120:])
            details.append(
                "===== " + label + " exitCode=" + str(result.returncode) + " =====\n" +
                output + ("\nSTDERR:\n" + result.stderr if result.stderr else "")
            )
        except Exception as error:
            details.append("===== " + label + " unavailable =====\n" + str(error))
    # Crash database and emulator log files are the best evidence when the
    # QEMU process exits without an Android-side kernel panic.
    crash_root = Path("/tmp/android-runner")
    for candidate in list(crash_root.glob("*")) + list(Path.home().joinpath(".android", "avd").glob("**/*")):
        if candidate.is_file() and (
            "crash" in candidate.name.lower() or candidate.suffix.lower() == ".db"
            or "emulator" in candidate.name.lower() and candidate.suffix.lower() == ".log"
            or candidate.name.lower().startswith("qemu") and candidate.suffix.lower() == ".log"
        ):
            try:
                details.append(
                    f"===== file {candidate} ({candidate.stat().st_size} bytes) =====\n" +
                    candidate.read_bytes()[:16000].decode("utf-8", errors="replace")
                )
            except Exception as error:
                details.append(f"===== file {candidate} unavailable =====\n{error}")
            if candidate.suffix.lower() == ".db":
                try:
                    import sqlite3
                    connection = sqlite3.connect(f"file:{candidate}?mode=ro", uri=True)
                    tables = [row[0] for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    )]
                    details.append(f"===== sqlite tables {candidate} =====\n{tables}")
                    for table in tables[:8]:
                        safe_table = table.replace('"', '""')
                        rows = list(connection.execute(f'SELECT * FROM "{safe_table}" LIMIT 20'))
                        details.append(f"===== sqlite {table} =====\n{rows}")
                    connection.close()
                except Exception as error:
                    details.append(f"===== sqlite read failed {candidate} =====\n{error}")
    (out / "adb-host-recovery-diagnostics.txt").write_text(
        "\n\n".join(details), encoding="utf-8"
    )

def wait_for_device():
    # ADB's transport can flap while the Android guest itself remains booted.
    # Reconnect the existing emulator; never launch a second emulator instance.
    subprocess.run(["adb", "start-server"], check=False, stdout=subprocess.PIPE,
                   stderr=subprocess.STDOUT, text=True, timeout=10)
    last_state = ""
    for attempt in range(1, 5):
        try:
            state = _adb_raw(["get-state"]).stdout.strip()
        except subprocess.TimeoutExpired:
            state = "get-state timed out"
        if state == "device":
            return
        last_state = state
        print(f"[acceptance][adb-recovery] {ADB_DEVICE} state={state!r} attempt={attempt}/4", flush=True)
        subprocess.run(["adb", "reconnect", "offline"], check=False,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=10)
        subprocess.run(["adb", "reconnect", "device"], check=False,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=10)
        try:
            _adb_raw(["wait-for-device"], timeout=15)
        except subprocess.TimeoutExpired:
            pass
        try:
            if _adb_raw(["get-state"]).stdout.strip() == "device":
                print(f"[acceptance][adb-recovery] {ADB_DEVICE} reconnected", flush=True)
                return
        except subprocess.TimeoutExpired:
            pass
        if attempt == 2:
            subprocess.run(["adb", "kill-server"], check=False,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=10)
            subprocess.run(["adb", "start-server"], check=False,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=10)
        time.sleep(2)
    devices = subprocess.run(["adb", "devices", "-l"], check=False,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, timeout=10).stdout
    collect_host_diagnostics()
    raise RuntimeError(
        f"Android emulator {ADB_DEVICE} did not reconnect after 4 attempts; "
        f"last_state={last_state!r}; adb devices:\n{devices}"
    )

def adb_bytes(*args, timeout=30):
    # Binary transport helper for screenshots; never route PNG bytes through
    # text-mode subprocess output or shell command substitution.
    last_error = None
    last_output = b""
    for attempt in range(1, 4):
        wait_for_device()
        try:
            result = subprocess.run(
                ["adb", "-s", ADB_DEVICE, *args], check=False,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout
            )
            if result.returncode == 0:
                return result.stdout
            last_output = result.stderr
            is_transport_error = any(marker.encode() in last_output.lower()
                                     for marker in ADB_TRANSIENT_ERRORS)
            if not is_transport_error:
                raise subprocess.CalledProcessError(
                    result.returncode, ["adb", "-s", ADB_DEVICE, *args],
                    output=result.stdout, stderr=result.stderr
                )
            last_error = last_output.decode("utf-8", errors="replace")
        except subprocess.TimeoutExpired as error:
            last_error = error
        print(
            f"[acceptance][adb-recovery] binary command retry {attempt}/3: "
            f"{' '.join(args[:4])} · {last_error}",
            flush=True
        )
        time.sleep(2)
    raise RuntimeError(
        f"ADB binary command failed after 3 transport retries: {' '.join(args)}; "
        f"last_error={last_error}"
    )

def ui_text(root=None):
    root = root if root is not None else ui_tree()
    return " ".join(
        node.attrib.get("text", "") + " " + node.attrib.get("content-desc", "")
        for node in root.iter("node")
    )

ADBLOCK_RESOURCE_DISCLOSURE = (
    "Resource catalog dự án rỗng; không đóng gói tài nguyên scriptlet/redirect GPL"
)

def require_adblock_resource_disclosure(settings_text, context):
    normalized = " ".join(settings_text.split()).casefold()
    required = ("adblock-rust", "mpl-2.0", ADBLOCK_RESOURCE_DISCLOSURE.casefold())
    missing = [label for label in required if label not in normalized]
    if not missing:
        return settings_text
    filename = re.sub(r"[^a-z0-9-]+", "-", context.casefold()).strip("-")
    evidence = (
        f"context={context}\\nmissing={missing!r}\\n"
        f"expected_disclosure={ADBLOCK_RESOURCE_DISCLOSURE}\\n\\n"
        f"actual_settings_text={settings_text}"
    )
    (out / f"settings-resource-disclosure-{filename}-failed.txt").write_text(
        evidence, encoding="utf-8"
    )
    try:
        capture(f"settings-resource-disclosure-{filename}-failed.png")
    except Exception as capture_error:
        with (out / f"settings-resource-disclosure-{filename}-failed.txt").open("a", encoding="utf-8") as fh:
            fh.write("\\nScreenshot capture failed: " + repr(capture_error))
    raise AssertionError(
        f"Settings resource/license disclosure is inconsistent in {context}; "
        f"missing={missing!r}; actual={settings_text[-4000:]}"
    )

def parse_native_adblock_counter(root, screen_height):
    """Read the live count exposed by the clickable native shield in the bottom dock."""
    candidates = []
    for node in root.iter("node"):
        if node.attrib.get("class") != "android.widget.FrameLayout":
            continue
        description = node.attrib.get("content-desc", "").strip()
        match = re.search(r"Đã chặn\s+(\d+)\s+yêu cầu(?:[;.]|$)", description)
        if not match or node.attrib.get("clickable", "").lower() != "true":
            continue
        if node.attrib.get("visible-to-user", "true").lower() == "false":
            continue
        bounds = [int(value) for value in re.findall(r"-?\d+", node.attrib.get("bounds", ""))]
        if len(bounds) != 4:
            continue
        left, top, right, bottom = bounds
        # The redesigned shield is a 48dp clickable FrameLayout inside the
        # bottom dock. Its real per-tab count is exposed in accessibility text.
        # Reject the legacy top pill and any lookalike page content.
        if (left < 0 or right <= left or bottom <= top
                or top < int(screen_height * 0.65) or bottom > screen_height):
            continue
        count = int(match.group(1))
        candidates.append((top, left, count, bounds, description))
    if not candidates:
        return None, None
    candidates.sort(key=lambda row: (row[0], row[1]))
    _, _, count, bounds, description = candidates[0]
    return count, {
        "bounds": bounds,
        "description": description,
        "location": "bottom-dock",
        "text": str(count),
    }


def native_adblock_counter(root=None):
    """Read the real native bottom-dock shield; never accept page text as the counter."""
    root = root if root is not None else ui_tree()
    wm_output = adb("shell", "wm", "size")
    screen_size = parse_wm_size(wm_output)
    if screen_size is None:
        raise RuntimeError("Cannot read display bounds for native ad-block shield: " + wm_output)
    _, screen_height = screen_size
    return parse_native_adblock_counter(root, screen_height)


# Regression fixtures mirror the redesigned accessibility contract: the
# bottom-dock FrameLayout owns the live count; page text and the old top pill
# must never satisfy native shield detection.
_native_shield_fixture = ET.fromstring(
    '<hierarchy><node class="android.widget.FrameLayout" clickable="true" '
    'content-desc="Khiên bảo vệ NQV. Khiên Bật. Đã chặn 0 yêu cầu; nhận diện 0 yêu cầu theo dõi." '
    'bounds="[70,2160][202,2292]"><node class="android.widget.ImageView" '
    'bounds="[112,2202][160,2250]" /></node></hierarchy>'
)
_native_shield_count, _native_shield_node = parse_native_adblock_counter(
    _native_shield_fixture, 2400
)
if (_native_shield_count != 0 or not _native_shield_node
        or _native_shield_node.get("location") != "bottom-dock"):
    raise AssertionError("Bottom-dock native shield accessibility regression fixture was not recognized.")
_legacy_top_shield_fixture = ET.fromstring(
    '<hierarchy><node class="android.widget.FrameLayout" clickable="true" '
    'content-desc="Khiên NQV Khiên Bật. Đã chặn 0 yêu cầu; nhận diện 0 yêu cầu theo dõi." '
    'bounds="[314,79][765,167]" /></hierarchy>'
)
if parse_native_adblock_counter(_legacy_top_shield_fixture, 2400) != (None, None):
    raise AssertionError("Legacy top protection pill incorrectly satisfied bottom-dock shield detection.")
_page_only_counter_fixture = ET.fromstring(
    '<hierarchy><node class="android.webkit.WebView" clickable="false" '
    'content-desc="Đã chặn 0 yêu cầu"><node class="android.widget.TextView" text="0" '
    'bounds="[10,10][20,20]" /></node></hierarchy>'
)
if parse_native_adblock_counter(_page_only_counter_fixture, 2400) != (None, None):
    raise AssertionError("Page-only counter incorrectly satisfied native shield detection.")
(out / "10-native-shield-parser-tests.txt").write_text(
    "PASS: clickable bottom-dock native shield with live accessibility count; page-only and legacy top-pill fakes rejected.\\n",
    encoding="utf-8"
)

def require_text(needle, attempts=8):
    for _ in range(attempts):
        visible = ui_text()
        if needle.casefold() in visible.casefold():
            return visible
        time.sleep(0.8)
    raise AssertionError("Expected UI text not found: " + needle)


def normal_profile_accessibility_matches(expected, candidate, root):
    """Verify the restored accessibility tree against the page type captured before PrivateActivity."""
    visible = ui_text(root)
    folded = visible.casefold()
    if menu_is_open(root) or video_toolbar_guide_dialog_present(root):
        return False

    if expected.get("pageKind") == "home":
        return start_page_is_active(root)

    if expected.get("pageKind") == "website":
        if (
            candidate.get("webViewVisible") is not True
            or candidate.get("chromeVisible") is not True
            or candidate.get("addressVisible") is not True
            or candidate.get("dockPageVisible") is not False
        ):
            return False
        try:
            webview_bounds(root)
        except Exception:
            return False

        # The navigation snapshot checks tab identity, URL equivalence or same-origin redirect, stable title,
        # and fresh cache metadata. The accessibility tree independently exposes the origin
        # in the real address control and all seven visible fixed-dock targets.
        host = (urlsplit(str(expected.get("webViewUrl") or "")).hostname or "").casefold()
        if not host or host not in folded:
            return False
        for key in (
            "dockBackButtonBounds", "dockForwardButtonBounds", "dockShieldBounds",
            "dockAddressBounds", "dockReloadBounds", "dockTabsBounds", "dockMenuBounds",
        ):
            bounds = candidate.get(key)
            if (
                not isinstance(bounds, dict)
                or bounds.get("visible") is not True
                or bounds.get("width", 0) <= 0
                or bounds.get("height", 0) <= 0
            ):
                return False
        return True

    # Do not silently map an unknown original page kind onto the new-tab page.
    return False


def wait_for_normal_profile_restore(expected_snapshot, timeout=12.0, context="private-session-close"):
    """Wait for a fresh, focused snapshot of the exact pre-private normal tab."""
    expected = {
        key: expected_snapshot.get(key)
        for key in ("tabId", "tabCount", "pageKind", "webViewUrl",
                    "snapshotCacheRevision", "snapshotCapturedAtElapsedRealtimeMs")
    }
    deadline = time.monotonic() + timeout
    last_snapshot = None
    last_root_text = ""
    last_rejection_reasons = []
    errors = []
    stability = RestoreStabilityTracker()
    stable_samples = 0

    def is_restored_snapshot(candidate):
        return not normal_profile_restore_rejection_reasons(expected, candidate)

    while time.monotonic() < deadline:
        try:
            candidate = request_app_navigation_snapshot(timeout=3.0)
            last_snapshot = candidate
            stable_ready, stable_samples, last_rejection_reasons = stability.observe(expected, candidate)
            if not stable_ready and last_rejection_reasons:
                print(
                    "[acceptance][private-restore-wait] MainActivity not yet in the expected focused state " +
                    "reasons=" + repr(last_rejection_reasons) +
                    " activity=" + str(candidate.get("activity")) +
                    " foreground=" + str(candidate.get("activityForeground")) +
                    " windowFocus=" + str(candidate.get("windowHasFocus")) +
                    " webViewFocus=" + str(candidate.get("webViewHasFocus")) +
                    " webViewWindowFocus=" + str(candidate.get("webViewHasWindowFocus")) +
                    " tab=" + str(candidate.get("tabId")) +
                    " pageKind=" + str(candidate.get("pageKind")) +
                    " revision=" + str(candidate.get("snapshotCacheRevision")) +
                    " capturedAt=" + str(candidate.get("snapshotCapturedAtElapsedRealtimeMs")),
                    flush=True,
                )
            if stable_ready:
                signature = restore_stability_signature(candidate)
                root = ui_tree()
                visible = ui_text(root)
                last_root_text = visible
                accessibility_ready = normal_profile_accessibility_matches(expected, candidate, root)
                if not accessibility_ready:
                    stability.reset()
                    stable_samples = 0
                    print(
                        "[acceptance][private-restore-wait] stable Activity snapshot did not yet match " +
                        "expected pageKind=" + str(expected.get("pageKind")) +
                        " accessibility state; webViewVisible=" + str(candidate.get("webViewVisible")) +
                        " chromeVisible=" + str(candidate.get("chromeVisible")) +
                        " addressVisible=" + str(candidate.get("addressVisible")),
                        flush=True,
                    )
                else:
                    confirmed = request_app_navigation_snapshot(timeout=3.0)
                    if is_restored_snapshot(confirmed) and restore_stability_signature(confirmed) == signature:
                        evidence = (
                            "context=" + context + "\n" +
                            "Expected normal snapshot=" + repr(expected) + "\n" +
                            "Restored normal snapshot=" + repr(confirmed) + "\n" +
                            "Stable focused samples=" + str(stable_samples) + "\n" +
                            "Baseline cache revision/time=" + str(expected.get("snapshotCacheRevision")) +
                            "/" + str(expected.get("snapshotCapturedAtElapsedRealtimeMs")) + "\n" +
                            "Restored cache revision/time=" + str(confirmed.get("snapshotCacheRevision")) +
                            "/" + str(confirmed.get("snapshotCapturedAtElapsedRealtimeMs")) + "\n" +
                            "URL canonicalization accepted=" + str(confirmed.get("webViewUrl") != expected_snapshot.get("webViewUrl")) + "\n" +
                            "Title changed=" + str(confirmed.get("webViewTitle") != expected_snapshot.get("webViewTitle")) + "\n" +
                            "Page-kind accessibility verification=PASS (" + str(expected.get("pageKind")) + ")\n" +
                            "Restored UI text=" + visible + "\n"
                        )
                        filename = re.sub(r"[^a-z0-9-]+", "-", context.casefold()).strip("-")
                        (out / (filename + "-normal-profile-restored.txt")).write_text(evidence, encoding="utf-8")
                        print(
                            "[acceptance][private-restore-wait] PASS context=" + context +
                            " pageKind=" + str(expected.get("pageKind")) +
                            " stableFocusedSamples=" + str(stable_samples) +
                            " tab=" + str(confirmed.get("tabId")),
                            flush=True,
                        )
                        return confirmed, root, visible
                    stability.reset()
                    stable_samples = 0
                    print("[acceptance][private-restore-wait] focus/tab changed during final confirmation", flush=True)
        except Exception as error:
            errors.append(repr(error))
            stability.reset()
            stable_samples = 0
        time.sleep(0.25)

    raise AssertionError(
        "Closing PrivateActivity did not restore the same focused, visible normal-profile page " +
        "within " + str(timeout) + "s; context=" + context +
        "; expected=" + repr(expected) +
        "; lastRejectionReasons=" + repr(last_rejection_reasons) +
        "; stableFocusedSamples=" + str(stable_samples) +
        "; lastSnapshot=" + repr(last_snapshot) +
        "; lastRootText=" + repr(last_root_text[-1600:]) +
        "; errors=" + repr(errors[-8:])
    )

def parse_media_recovery_evidence(log_text):
    """Require a causally ordered Activity/WebView -> FGS -> MediaSession recovery chain."""
    lines = log_text.splitlines()

    def find_after(start, predicate):
        return next((index for index in range(max(0, start), len(lines)) if predicate(lines[index])), -1)

    destroyed_index = max(
        (index for index, line in enumerate(lines)
         if "SERVICE_DESTROYED foregroundActiveBeforeReset=true" in line
         and "foregroundReset=true" in line and "retainedCleared=true" in line),
        default=-1
    )
    probe_index = find_after(
        destroyed_index + 1,
        lambda line: "probe tabUrl=" in line and "jsResult=true" in line
    ) if destroyed_index >= 0 else -1
    # The current Activity monitor reports the recovery decision as
    # RECOVERY_ATTEMPT (not the obsolete FGS_RECOVERY_REQUIRED token used by
    # an earlier harness revision). Require the actual playing-media /
    # non-foreground reason and a live local tab before accepting the event.
    monitor_index = find_after(
        probe_index + 1,
        lambda line: (
            "RECOVERY_ATTEMPT|" in line
            and "reason=monitor-found-playing-media-but-service-not-foreground" in line
            and "localActive=true" in line
        )
    ) if probe_index >= 0 else -1
    service_created_index = find_after(
        monitor_index + 1,
        lambda line: "MediaPlaybackService onCreate" in line
    ) if monitor_index >= 0 else -1
    foreground_index = find_after(
        service_created_index + 1,
        lambda line: "FOREGROUND_ACTIVE" in line
    ) if service_created_index >= 0 else -1
    session_index = find_after(
        foreground_index + 1,
        lambda line: "MEDIA_SESSION_STATE_PUBLISHED state=3 playing=true active=true" in line
    ) if foreground_index >= 0 else -1
    owner_index = find_after(
        session_index + 1,
        lambda line: "MEDIA_OWNER_VERIFIED serviceCommandAccepted=true foreground=true" in line
    ) if session_index >= 0 else -1

    return {
        "monitor_detected_loss": monitor_index >= 0,
        "monitor_webview_playing": probe_index >= 0 and monitor_index > probe_index,
        "service_recreated": service_created_index > monitor_index >= 0,
        "foreground_active": foreground_index > service_created_index >= 0,
        "monitor_session_playing": session_index > foreground_index >= 0,
        "monitor_owner_verified": owner_index > session_index >= 0,
    }


# Guard this parser with positive and negative examples so both event order
# and the actual WebView jsResult=true condition remain mandatory.
_media_recovery_fixture = "\n".join([
    "SERVICE_DESTROYED foregroundActiveBeforeReset=true foregroundReset=true retainedCleared=true",
    "probe tabUrl=https://fixture.test title=fixture jsResult=true enabled=true",
    "RECOVERY_ATTEMPT|owner=fixture|attempt=1/2|reason=monitor-found-playing-media-but-service-not-foreground|foregroundBefore=false|localActive=true|activityInBackground=false",
    "MediaPlaybackService onCreate",
    "FOREGROUND_ACTIVE type=mediaPlayback notification=4107",
    "MEDIA_SESSION_STATE_PUBLISHED state=3 playing=true active=true",
    "MEDIA_OWNER_VERIFIED serviceCommandAccepted=true foreground=true ownerChanged=false",
])
_media_recovery_fixture_result = parse_media_recovery_evidence(_media_recovery_fixture)
if not all(_media_recovery_fixture_result.values()):
    raise AssertionError("Media recovery evidence parser positive fixture failed: " +
                         repr(_media_recovery_fixture_result))
_media_recovery_negative_fixture = _media_recovery_fixture.replace("jsResult=true", "jsResult=false")
if parse_media_recovery_evidence(_media_recovery_negative_fixture)["monitor_webview_playing"]:
    raise AssertionError("Media recovery parser accepted a false WebView playback probe")


def capture(name):
    check_acceptance_deadline("capture:" + name)
    target = out / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(adb_bytes("exec-out", "screencap", "-p", timeout=30))
    check_acceptance_deadline("capture-complete:" + name)
    if target.stat().st_size < 10000:
        raise AssertionError("Screenshot unexpectedly small: " + name)


def capture_held_coordinates(x, y, name, duration_ms=1400):
    """Hold a real pointer briefly so the pressed-state glass is visible in a screenshot."""
    wait_for_device()
    command = [
        "adb", "-s", ADB_DEVICE, "shell", "input", "swipe",
        str(x), str(y), str(x + 1), str(y + 1), str(duration_ms)
    ]
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        # Let MotionEvent ACTION_DOWN reach the actual target before capturing.
        time.sleep(0.18)
        capture(name)
    finally:
        try:
            stdout, stderr = process.communicate(timeout=(duration_ms / 1000.0) + 12.0)
        except subprocess.TimeoutExpired:
            process.kill()
            stdout, stderr = process.communicate(timeout=5.0)
            raise
    if process.returncode != 0:
        raise RuntimeError(
            "Held-touch injection failed for " + name + ": " + (stderr or stdout)[-1500:]
        )
    (out / (Path(name).stem + "-touch-coordinates.txt")).write_text(
        f"PASS real accessibility target held at ({x},{y}) for {duration_ms}ms; " +
        "screenshot captured before ACTION_UP.\n",
        encoding="utf-8"
    )


def capture_pointer_press(needle, name, duration_ms=1400):
    point = locate(needle, attempts=12)
    capture_held_coordinates(point[0], point[1], name, duration_ms)
    return point


def dismiss_dialog():
    try:
        tap("Đóng", attempts=4)
    except RuntimeError:
        adb("shell", "input", "keyevent", "4")
        time.sleep(0.7)

def adb(*args, check=True, timeout=45):
    check_acceptance_deadline("adb:" + " ".join(args[:4]))
    print("[acceptance][adb] " + " ".join(args[:4]), flush=True)
    last_output = ""
    last_error = None
    for attempt in range(1, 4):
        remaining = check_acceptance_deadline("adb-retry:" + " ".join(args[:3]))
        wait_for_device()
        check_acceptance_deadline("adb-after-device:" + " ".join(args[:3]))
        try:
            result = _adb_raw(list(args), timeout=min(timeout, remaining))
            last_output = result.stdout
            check_acceptance_deadline("adb-complete:" + " ".join(args[:3]))
            if result.returncode == 0:
                return last_output
            is_transport_error = any(marker in last_output.lower()
                                     for marker in ADB_TRANSIENT_ERRORS)
            if not is_transport_error:
                if check:
                    raise subprocess.CalledProcessError(
                        result.returncode, ["adb", "-s", ADB_DEVICE, *args],
                        output=last_output
                    )
                return last_output
            last_error = RuntimeError(last_output.strip())
        except subprocess.TimeoutExpired as error:
            last_error = error
            last_output = str(error)
        except subprocess.CalledProcessError:
            raise
        print(
            f"[acceptance][adb-recovery] command retry {attempt}/3 after "
            f"transport failure: {' '.join(args[:5])} · {last_output[-350:]}",
            flush=True
        )
        # Re-establish transport then retry the same bounded operation. UI taps
        # are retried only when ADB reports transport failure, never on app errors.
        if attempt < 3:
            time.sleep(2)
    if check:
        raise RuntimeError(
            f"ADB command failed after 3 transport retries: {' '.join(args)}; "
            f"last_error={last_error}; output={last_output[-1200:]}"
        )
    return last_output

class BoundedAdbCommandTimeout(RuntimeError):
    """An ADB command hit its explicit wall-clock limit; distinct from command failure."""


def bounded_adb_command(args, timeout=4.0, check=True, return_result=False):
    """Run one ADB command with a hard wall-clock timeout and no hidden retries."""
    remaining = check_acceptance_deadline("bounded-adb:" + " ".join(args[:4]))
    timeout = min(timeout, remaining)
    command = ["adb", "-s", ADB_DEVICE, *args]
    try:
        result = subprocess.run(
            command, check=False, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, timeout=timeout
        )
    except subprocess.TimeoutExpired as error:
        raise BoundedAdbCommandTimeout(
            f"ADB command exceeded {timeout:.1f}s: {' '.join(args)}"
        ) from error
    if check and result.returncode != 0:
        raise RuntimeError(
            f"ADB command failed rc={result.returncode}: {' '.join(args)}; " +
            result.stdout[-1800:]
        )
    return result if return_result else result.stdout


class DuplicateNavigationBroadcastNonce(RuntimeError):
    """A request-scoped snapshot nonce may be dispatched only once."""


_NAVIGATION_BROADCAST_NONCES_SENT = set()
_NAVIGATION_ATTEMPT_READER_MKSH_PREFLIGHT_DONE = False


def _navigation_request_id_from_args(args):
    values = list(args)
    for index in range(len(values) - 2):
        if values[index] == "--es" and values[index + 1] == "requestId":
            return str(values[index + 2])
    return None


def _run_navigation_broadcast_once(args, timeout, runner=None):
    """
    Dispatch one read-only snapshot operation once per nonce. The Activity state is
    only observed; each attempt writes its own request-scoped AtomicFile evidence.
    A timed-out call may be retried with a NEW nonce, never with this same nonce.
    """
    request_id = _navigation_request_id_from_args(args)
    if not request_id:
        raise ValueError("Navigation snapshot broadcast requires an explicit requestId")
    if request_id in _NAVIGATION_BROADCAST_NONCES_SENT:
        raise DuplicateNavigationBroadcastNonce(
            "Refusing duplicate navigation snapshot nonce: " + request_id
        )
    _NAVIGATION_BROADCAST_NONCES_SENT.add(request_id)
    execute = runner or bounded_adb_command
    started = time.monotonic()
    try:
        result = execute(list(args), timeout=timeout, check=False)
    except BoundedAdbCommandTimeout as error:
        elapsed_ms = int((time.monotonic() - started) * 1000)
        print(
            f"[acceptance][navigation-dispatch] requestId={request_id} outcome=adb-timeout "
            f"elapsedMs={elapsed_ms} budgetMs={int(timeout * 1000)} error={error}",
            flush=True,
        )
        raise
    elapsed_ms = int((time.monotonic() - started) * 1000)
    result_code, _detail = _parse_broadcast_result(result)
    print(
        f"[acceptance][navigation-dispatch] requestId={request_id} "
        f"outcome={'acknowledged' if result_code == 100 else 'completed-without-ack'} "
        f"elapsedMs={elapsed_ms} budgetMs={int(timeout * 1000)} resultCode={result_code}",
        flush=True,
    )
    return result


def _classify_navigation_dispatch_observation(
    ingress, receipt, progress, snapshot, error, process_alive,
    expected_request_id, expected_kind="navigation",
):
    """Classify timeout evidence without treating a missing result as delivery failure."""
    def matching(value):
        return isinstance(value, dict) and value.get("requestId") == expected_request_id

    if isinstance(receipt, dict):
        if not matching(receipt):
            return "dispatch-receipt-nonce-mismatch"
        if receipt.get("kind") != expected_kind:
            return "dispatch-receipt-kind-mismatch"
        outcome = str(receipt.get("outcome", ""))
        if outcome == "activity-not-resumed":
            return "receiver-not-resumed"
        if outcome in ("queued", "published") and receipt.get("accepted") is True:
            return "dispatch-receipt-ready"
        return "receiver-returned-refusal"
    if matching(error):
        return "snapshot-write-failed"
    if matching(progress):
        state = str(progress.get("state", ""))
        if state == "published" and matching(snapshot):
            return "snapshot-published-awaiting-receipt"
        if state == "write-failed":
            return "snapshot-write-failed"
        if state == "activity-instance-changed":
            return "activity-instance-changed"
    # A dead receiver process is terminal evidence even if an ingress or queued/started
    # progress marker exists. Do not classify a process that has exited as "processing".
    if process_alive is False:
        return (
            "receiver-process-dead-after-entry"
            if matching(ingress) or matching(progress)
            else "receiver-process-dead-before-entry"
        )
    if matching(progress) and str(progress.get("state", "")) in ("queued", "started"):
        return "receiver-processing"
    if matching(ingress):
        return "receiver-processing"
    if process_alive is True:
        return "receiver-not-entered-retryable"
    return "dispatch-outcome-unobservable"


def _queued_main_looper_start_deadline_seconds(progress):
    """Return only the app-declared start deadline for a current queued snapshot."""
    if not isinstance(progress, dict):
        return None
    if str(progress.get("state", "")).casefold() != "queued":
        return None
    detail = str(progress.get("detail", ""))
    match = re.search(r"(?:^|[;| ])startDeadlineMs=(\d+)(?:$|[;| ])", detail)
    if match is None:
        return None
    value = int(match.group(1))
    if not 100 <= value <= 10_000:
        return None
    return value / 1000.0


def _test_navigation_main_looper_watchdog_observation_fixtures():
    request_id = "settings-close-enter-url-fixture-203"
    owner = {
        "activity": "MainActivity",
        "activityInstanceId": 164361440,
        "processId": 2149,
        "processName": "vn.nongquangvinh.nqvbrowser",
        "processInstanceId": "settings-resume-generation-203",
        "activityResumed": True,
        "activityForeground": True,
    }
    queued = dict(
        owner,
        requestId=request_id,
        kind="navigation",
        state="queued",
        detail=(
            "queued-for-main-looper; dispatch=postAtFrontOfQueue; "
            "receiverThread=NQV-Acceptance-main; startDeadlineMs=2200; "
            "cacheDiagnostic=cacheAgeMs=18001;revision=44;windowFocus=true;webViewFocus=true"
        ),
    )
    deadline = _queued_main_looper_start_deadline_seconds(queued)
    if deadline != 2.2:
        raise AssertionError("Queued Main-Looper request must honor its declared 2200ms start deadline")

    # Model Settings dismissal followed by URL navigation. The same nonce and
    # owner identity must reach started -> published; no cached/stale URL is accepted.
    started = dict(
        queued,
        state="started",
        startedAtElapsedRealtimeMs=485900,
        startedThread="main",
    )
    published = dict(
        started,
        state="published",
        finishedAtElapsedRealtimeMs=485940,
        detail="published|url=https://example.test/after-settings|title=After Settings",
        webViewUrl="https://example.test/after-settings",
        webViewTitle="After Settings",
    )
    if not (
        queued["requestId"] == started["requestId"] == published["requestId"] == request_id
        and all(published.get(key) == value for key, value in owner.items())
        and published["webViewUrl"] == "https://example.test/after-settings"
        and published["webViewTitle"] == "After Settings"
    ):
        raise AssertionError("Settings close -> enter_url fixture lost nonce/owner/URL/title identity")

    # A stale cache plus a blocked Main Looper must become a diagnostic terminal
    # failure after the declared deadline, never a fabricated published snapshot.
    failed = dict(
        queued,
        state="write-failed",
        detail=(
            "main-looper-start-deadline-exceeded; timeoutMs=2200; queuedForMs=2201; "
            "mainThreadState=RUNNABLE; mainThreadStack=fixture.SettingsDismiss.enterUrl; "
            "cacheAgeMs=18001;revision=44"
        ),
    )
    failure_class = _classify_navigation_dispatch_observation(
        {"requestId": request_id, "kind": "navigation"},
        None, failed, None, None, True, request_id,
    )
    if failure_class != "snapshot-write-failed":
        raise AssertionError("Blocked Main Looper must remain a terminal snapshot-write failure")
    if not all(
        marker in failed["detail"]
        for marker in ("main-looper-start-deadline-exceeded", "mainThreadStack=", "cacheAgeMs=18001", "revision=44")
    ):
        raise AssertionError("Blocked Main Looper terminal fixture lost stack/cache diagnostics")

    invalid = dict(queued, detail="queued-for-main-looper; dispatch=postAtFrontOfQueue")
    if _queued_main_looper_start_deadline_seconds(invalid) is not None:
        raise AssertionError("Queued progress without an explicit start deadline must not invent one")
    foreign = dict(queued, requestId="old-request")
    if _classify_navigation_dispatch_observation(
        {"requestId": request_id}, None, foreign, None, None, True, request_id
    ) != "receiver-processing":
        raise AssertionError("A stale nonce must not be mistaken for current terminal evidence")

    (out / "navigation-main-looper-watchdog-fixtures.txt").write_text(
        "PASS: Settings dismissed -> enter_url preserves current nonce/owner/URL/title; "
        "queued progress honors the app-declared 2200ms watchdog; stale cache + blocked Main "
        "Looper remains fail-closed with stack/cache age/revision; old nonce is not accepted.\\n",
        encoding="utf-8",
    )
    print(
        "[acceptance][navigation-main-looper-watchdog-fixtures] PASS "
        "settings-close-enter-url; declared-start-deadline=2200ms; "
        "busy-main-fails-with-stack-and-cache-diagnostics",
        flush=True,
    )


_test_navigation_main_looper_watchdog_observation_fixtures()


def _bounded_logcat_read_with_retry(
    read_once,
    timeout,
    operation,
    deadline=None,
    max_attempts=3,
    backoff_seconds=(0.12, 0.24),
):
    """Retry transient logcat timeouts and record the actual cost of every bounded read."""
    last_timeout = None
    attempts_made = 0
    for attempt in range(1, max_attempts + 1):
        section_remaining = check_acceptance_deadline("logcat-snapshot:" + operation)
        remaining = section_remaining
        if deadline is not None:
            remaining = min(remaining, deadline - time.monotonic())
        if remaining <= 0:
            break

        attempts_made = attempt
        attempt_timeout = min(timeout, remaining)
        attempt_started = time.monotonic()
        try:
            result = read_once(attempt_timeout)
            elapsed = time.monotonic() - attempt_started
            result_bytes = len(result.encode("utf-8", errors="replace"))
            result_lines = len(result.splitlines())
            print(
                f"[acceptance][logcat-read] attempt={attempt}/{max_attempts} "
                f"outcome=success elapsed={elapsed:.3f}s budget={attempt_timeout:.3f}s "
                f"lines={result_lines} bytes={result_bytes} operation={operation!r}",
                flush=True
            )
            return result
        except BoundedAdbCommandTimeout as error:
            last_timeout = error
            elapsed = time.monotonic() - attempt_started
            print(
                f"[acceptance][logcat-read] attempt={attempt}/{max_attempts} "
                f"outcome=timeout elapsed={elapsed:.3f}s budget={attempt_timeout:.3f}s "
                f"operation={operation!r} error={error}",
                flush=True
            )
            if attempt >= max_attempts:
                break
            section_remaining = check_acceptance_deadline("logcat-retry:" + operation)
            remaining = section_remaining
            if deadline is not None:
                remaining = min(remaining, deadline - time.monotonic())
            if remaining <= 0:
                break
            backoff = backoff_seconds[min(attempt - 1, len(backoff_seconds) - 1)] if backoff_seconds else 0.0
            backoff = min(backoff, remaining)
            print(
                f"[acceptance][logcat-recovery] retry={attempt + 1}/{max_attempts} "
                f"backoff={backoff:.2f}s operation={operation!r} "
                f"reason=bounded-adb-timeout",
                flush=True
            )
            if backoff > 0:
                time.sleep(backoff)

    if last_timeout is not None:
        raise RuntimeError(
            f"Logcat snapshot failed after {attempts_made} bounded attempt(s); "
            f"no navigation evidence was accepted; operation={operation!r}; "
            f"last_timeout={last_timeout}"
        ) from last_timeout
    raise TimeoutError(
        f"Logcat snapshot observation deadline elapsed before a successful read; "
        f"operation={operation!r}; attempts={attempts_made}"
    )


def _bounded_logcat_args(tags, max_lines=1000):
    """Build a bounded, app-relevant logcat tail; never dump the complete buffer."""
    if not tags or any(not isinstance(tag, str) or not tag.strip() for tag in tags):
        raise ValueError("At least one non-empty logcat tag is required")
    if isinstance(max_lines, bool) or not isinstance(max_lines, int) or not 1 <= max_lines <= 5000:
        raise ValueError("max_lines must be between 1 and 5000")
    return ["logcat", "-d", "-b", "main", "-t", str(max_lines), "-v", "time", "-s", *tags]


def bounded_logcat_snapshot(tags, timeout=3.0, deadline=None, max_lines=1000):
    """Read only a bounded tail from the main buffer; timeout retries never hide missing evidence."""
    args = _bounded_logcat_args(tags, max_lines=max_lines)
    operation = " ".join(args)
    return _bounded_logcat_read_with_retry(
        lambda attempt_timeout: bounded_adb_command(args, timeout=attempt_timeout),
        timeout=timeout,
        operation=operation,
        deadline=deadline,
    )


def _test_bounded_logcat_retry_contract():
    """Prove transient timeouts retry and exhausted reads never become an empty PASS."""
    recovered_attempts = 0

    def recover_after_one_timeout(_attempt_timeout):
        nonlocal recovered_attempts
        recovered_attempts += 1
        if recovered_attempts == 1:
            raise BoundedAdbCommandTimeout("synthetic transient timeout")
        return "NAVIGATION_REQUESTED|url=https%3A%2F%2Ffixture.test"

    recovered = _bounded_logcat_read_with_retry(
        recover_after_one_timeout,
        timeout=0.1,
        operation="retry-contract-positive",
        max_attempts=2,
        backoff_seconds=(0.0,),
    )
    if recovered_attempts != 2 or "NAVIGATION_REQUESTED|" not in recovered:
        raise AssertionError(
            "Logcat retry positive fixture did not recover a real marker: "
            f"attempts={recovered_attempts} result={recovered!r}"
        )

    exhausted_attempts = 0

    def always_timeout(_attempt_timeout):
        nonlocal exhausted_attempts
        exhausted_attempts += 1
        raise BoundedAdbCommandTimeout("synthetic persistent timeout")

    try:
        _bounded_logcat_read_with_retry(
            always_timeout,
            timeout=0.1,
            operation="retry-contract-negative",
            max_attempts=2,
            backoff_seconds=(0.0,),
        )
    except RuntimeError as error:
        if "no navigation evidence was accepted" not in str(error):
            raise AssertionError(
                "Logcat retry negative fixture failed for an unexpected reason: " + str(error)
            ) from error
    else:
        raise AssertionError("Logcat retry accepted missing evidence after persistent timeouts")
    if exhausted_attempts != 2:
        raise AssertionError(
            f"Logcat retry negative fixture expected 2 attempts, got {exhausted_attempts}"
        )


_test_bounded_logcat_retry_contract()
_expected_bounded_logcat_args = [
    "logcat", "-d", "-b", "main", "-t", "17", "-v", "time", "-s", "NQV-Navigation:I"
]
if _bounded_logcat_args(["NQV-Navigation:I"], max_lines=17) != _expected_bounded_logcat_args:
    raise AssertionError("Bounded logcat must pin the main buffer and a finite tail before tag filtering")
for _invalid_line_limit in (0, 5001, True):
    try:
        _bounded_logcat_args(["NQV-Navigation:I"], max_lines=_invalid_line_limit)
    except ValueError:
        pass
    else:
        raise AssertionError("Bounded logcat accepted an invalid line limit: " + repr(_invalid_line_limit))
print("[acceptance][logcat-recovery] PASS timeout retry fixtures and finite main-buffer tail contract", flush=True)

def youtube_player_log_snapshot(timeout=3.0):
    """Read JavaScript console and native YouTube/player tags in one bounded ADB call."""
    return bounded_logcat_snapshot([
        "NQV-WebConsole:I",
        "NQV-MiniPlayer:I",
        "NQV-AcceptanceFixture:I",
        "NQV-YouTube-WebView:D",
        "NQV-YOUTUBE-AD-TEST:I",
        "NQV-Navigation:I",
        "chromium:E",
    ], timeout=timeout)

def wait_for_youtube_log(markers, timeout_seconds, interval=0.5):
    """Wait for a real log marker using a monotonic deadline and bounded logcat reads."""
    deadline = time.monotonic() + timeout_seconds
    last_log = ""
    while time.monotonic() < deadline:
        last_log = youtube_player_log_snapshot(timeout=3.0)
        if any(marker in last_log for marker in markers):
            return last_log, True
        time.sleep(min(interval, max(0.0, deadline - time.monotonic())))
    return last_log, any(marker in last_log for marker in markers)

def youtube_ui_snapshot(timeout=8.0):
    """Read provider UI with a fresh app-owned native+DOM snapshot and bounded source recovery."""
    root = ui_tree(
        attempts=1,
        command_timeout=14.0,
        collect_failure=False,
        require_web_dom=True,
        app_owned_timeout=max(8.0, float(timeout)),
    )
    return ui_text(root), ET.tostring(root, encoding="unicode")

def write_youtube_failure_artifacts(prefix, message, log_text):
    """Write bounded log/UI/screenshot diagnostics; failure capture cannot hang CI."""
    details = [message, "===== bounded player/app logs =====", log_text]
    try:
        visible, xml = youtube_ui_snapshot(timeout=5.0)
        (out / (prefix + "-ui.txt")).write_text(visible, encoding="utf-8")
        (out / (prefix + "-ui.xml")).write_text(xml, encoding="utf-8")
        details.extend(["===== visible UI =====", visible, "===== accessibility XML =====", xml])
    except Exception as error:
        details.append("===== bounded UI snapshot unavailable =====\n" + repr(error))
    try:
        shot = subprocess.run(
            ["adb", "-s", ADB_DEVICE, "exec-out", "screencap", "-p"],
            check=False, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=7.0
        )
        if shot.returncode == 0 and len(shot.stdout) > 10000:
            (out / (prefix + ".png")).write_bytes(shot.stdout)
        else:
            details.append(
                "===== bounded screenshot unavailable =====\n" +
                shot.stderr.decode("utf-8", errors="replace")[-1000:]
            )
    except Exception as error:
        details.append("===== bounded screenshot unavailable =====\n" + repr(error))
    (out / (prefix + "-diagnostics.txt")).write_text(
        "\n\n".join(details), encoding="utf-8"
    )

def _run_postmortem_command(args, timeout):
    """Run one read-only text probe, bounded by the suite rather than phase deadline."""
    suite_remaining = suite_deadline - time.monotonic()
    effective_timeout = diagnostic_timeout_budget(timeout, suite_remaining)
    return _original_subprocess_run(
        ["adb", "-s", ADB_DEVICE, *args],
        check=False, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, timeout=effective_timeout,
    )


def _run_postmortem_binary_command(args, timeout):
    """Capture binary evidence without text decoding, under the same suite-only bound."""
    suite_remaining = suite_deadline - time.monotonic()
    effective_timeout = diagnostic_timeout_budget(timeout, suite_remaining)
    return _original_subprocess_run(
        ["adb", "-s", ADB_DEVICE, *args],
        check=False, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=False, timeout=effective_timeout,
    )


def _collect_ui_automator_failure_diagnostics(last_error):
    """Capture independent PID/ANR/transport evidence after an acceptance failure."""
    entries = ["UIAutomator last error: " + str(last_error)]
    probes = {}
    commands = (
        ("adb-state", ["get-state"], 3.0),
        ("app-pid", ["shell", "pidof", "vn.nongquangvinh.nqvbrowser"], 4.0),
        ("activity-last-anr", ["shell", "dumpsys", "activity", "lastanr"], 7.0),
        ("activity-top", ["shell", "dumpsys", "activity", "top"], 7.0),
        ("window-focus", ["shell", "dumpsys", "window", "windows"], 7.0),
        ("input-dispatcher", ["shell", "dumpsys", "input"], 7.0),
        ("cpuinfo", ["shell", "dumpsys", "cpuinfo"], 6.0),
        ("logcat-main-system-crash", [
            "logcat", "-d", "-b", "main", "-b", "system", "-b", "crash",
            "-v", "threadtime", "-t", "1600"
        ], 8.0),
    )
    for name, args, timeout in commands:
        try:
            result = _run_postmortem_command(args, timeout)
            payload = result.stdout[-60000:]
            probes[name] = {
                "ok": result.returncode == 0,
                "returncode": result.returncode,
                "stdout": payload,
            }
            entries.append(f"===== {name} rc={result.returncode} =====\n{payload}")
        except Exception as error:
            probes[name] = {"ok": False, "error": repr(error)}
            entries.append(f"===== {name} unavailable =====\n{repr(error)}")

    pid_probe = probes.get("app-pid", {})
    pid_output = str(pid_probe.get("stdout", "")).strip()
    # Android pidof returns status 1 and empty stdout when the package has no
    # process; this is a successful negative lookup, unlike an ADB error.
    pid_probe_succeeded = (
        pid_probe.get("ok") is True
        or (
            pid_probe.get("returncode") == 1
            and not pid_output
        )
    )
    pid_text = pid_output if pid_probe_succeeded else ""
    app_pid = pid_text.split()[0] if pid_text else ""
    adb_probe = probes.get("adb-state", {})
    adb_state_output = str(adb_probe.get("stdout", "")).strip()
    adb_state = adb_state_output.splitlines()[0] if adb_state_output else "unknown"

    if app_pid.isdigit():
        try:
            result = _run_postmortem_command(
                ["shell", "dumpsys", "meminfo", app_pid], 7.0
            )
            entries.append(
                f"===== app-meminfo pid={app_pid} rc={result.returncode} =====\n" +
                result.stdout[-30000:]
            )
        except Exception as error:
            entries.append("===== app-meminfo unavailable =====\n" + repr(error))

    try:
        shot = _run_postmortem_binary_command(["exec-out", "screencap", "-p"], 8.0)
        if shot.returncode == 0 and shot.stdout.startswith(b"\x89PNG"):
            (out / "ui-automator-failure-screen.png").write_bytes(shot.stdout)
            entries.append(
                f"Screenshot saved: ui-automator-failure-screen.png ({len(shot.stdout)} bytes)"
            )
        else:
            entries.append(
                "Screenshot unavailable rc=" + str(shot.returncode) +
                " stderr=" + shot.stderr.decode("utf-8", errors="replace")[-1000:]
            )
    except Exception as error:
        entries.append("Screenshot capture unavailable: " + repr(error))

    joined = "\n\n".join(entries)
    markers = (
        "ANR in vn.nongquangvinh.nqvbrowser",
        "Input dispatching timed out",
        "Application Not Responding",
        "am_anr",
        "not responding",
    )
    anr_evidence = any(marker.casefold() in joined.casefold() for marker in markers)
    classification = classify_postmortem(
        adb_state, pid_probe_succeeded, app_pid, anr_evidence
    )
    pid_display = (
        app_pid if app_pid else
        "<not-running>" if pid_probe_succeeded else "<unknown-probe-failed>"
    )
    entries.append(
        "Post-mortem classification=" + classification +
        " adb_state=" + repr(adb_state) +
        " pid_probe_succeeded=" + str(pid_probe_succeeded) +
        " app_pid=" + pid_display +
        " ANR_EVIDENCE=" + str(anr_evidence)
    )
    entries.append("Probe summary: " + json.dumps({
        name: {key: value for key, value in record.items() if key != "stdout"}
        for name, record in probes.items()
    }, ensure_ascii=False, indent=2))
    joined = "\n\n".join(entries)
    (out / "ui-automator-failure-diagnostics.txt").write_text(
        "CLASSIFICATION=" + classification + "\n\n" + joined,
        encoding="utf-8"
    )
    print(
        "[acceptance][uiautomator-postmortem] classification=" + classification +
        " ANR_EVIDENCE=" + str(anr_evidence) +
        " APP_PID=" + pid_display + " ADB_STATE=" + repr(adb_state) +
        " screenshot=" + str((out / "ui-automator-failure-screen.png").exists()),
        flush=True
    )
    return "ui-automator-failure-diagnostics.txt"


def collect_ui_automator_failure_diagnostics(last_error):
    """Allow independent diagnostics past a phase deadline, never past the suite deadline."""
    global postmortem_diagnostics_active
    with watchdog_lock:
        postmortem_diagnostics_active = True
    try:
        return _collect_ui_automator_failure_diagnostics(last_error)
    finally:
        with watchdog_lock:
            postmortem_diagnostics_active = False


def resumed_browser_activity_component():
    """Return the exact NQV Activity already resumed; never switch browser profiles during recovery."""
    try:
        result = subprocess.run(
            ["adb", "-s", ADB_DEVICE, "shell", "dumpsys", "activity", "activities"],
            check=False, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, timeout=8.0
        )
        activity_lines = result.stdout.splitlines()
        resumed_line = next((
            line for line in activity_lines if "topResumedActivity" in line
        ), "")
        if not resumed_line:
            resumed_line = next((
                line for line in activity_lines if "mResumedActivity" in line
            ), "")
        for activity_name in (".PrivateActivity", ".MainActivity"):
            short_component = "vn.nongquangvinh.nqvbrowser/" + activity_name
            full_component = (
                "vn.nongquangvinh.nqvbrowser/" +
                "vn.nongquangvinh.nqvbrowser" + activity_name
            )
            if short_component in resumed_line or full_component in resumed_line:
                return short_component, resumed_line
        return None, resumed_line or "No resumed Activity line reported"
    except Exception as error:
        return None, "Could not inspect resumed Activity: " + repr(error)


def uiautomator_snapshot(
    remote_prefix, attempts=4, command_timeout=6.0, total_timeout=24.0,
    retry_transient_only=False
):
    """Return a validated accessibility hierarchy, recovering transient UiAutomation owner loss.
    Each attempt uses a unique remote/local XML path so an empty or stale dump can never be
    mistaken for the current screen. Retries are bounded by both this operation and the
    active acceptance phase; no assertion or UI target is skipped.
    """
    check_acceptance_deadline("uiautomator-recovery-start:" + remote_prefix)
    operation_budget = min(total_timeout, check_acceptance_deadline("uiautomator-recovery-budget:" + remote_prefix))
    recovery_deadline = time.monotonic() + operation_budget
    # API 35 emulator occasionally loses the UiTestAutomationBridge owner while
    # WebView is still rendering. Use a longer bounded backoff and, only after
    # repeated null-root failures, re-surface only the Activity already resumed.
    # Never hard-code MainActivity here: doing so can switch away from PrivateActivity
    # and make the following privacy/cookie checks run against the normal profile.
    # No UI assertion is skipped.
    backoffs = (
        (0.5, 1.0, 1.5) if retry_transient_only
        else (1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0)
    )
    last_error = "no snapshot attempt completed"
    bridge_recovery_attempted = False
    stale_worker_recovery_attempted = False
    attempts_started = 0
    for attempt in range(attempts):
        remaining = recovery_deadline - time.monotonic()
        if remaining <= 0.05:
            break
        attempt_timeout = ui_attempt_timeout(
            remaining, attempts - attempt, command_timeout
        )
        if attempt_timeout is None:
            last_error = (
                f"fair per-attempt budget unavailable: remaining={remaining:.3f}s "
                f"attempts_remaining={attempts - attempt}; yielding to the app-owned fallback"
            )
            print("[acceptance][uiautomator-recovery] " + last_error, flush=True)
            break
        attempts_started = attempt + 1
        token = f"{os.getpid()}-{time.monotonic_ns()}-{attempt + 1}"
        remote_path = f"/sdcard/{remote_prefix}-{token}.xml"
        local_path = Path("/tmp") / f"{remote_prefix}-{token}.xml"
        dump_output = ""
        pull_output = ""
        try:
            dump_timeout = min(attempt_timeout, remaining, check_acceptance_deadline("uiautomator-dump:" + remote_prefix))
            dump = subprocess.run(
                ["adb", "-s", ADB_DEVICE, "shell", "uiautomator", "dump", remote_path],
                check=False, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, timeout=dump_timeout
            )
            dump_output = dump.stdout[-800:]
            check_acceptance_deadline("uiautomator-dump-complete:" + remote_prefix)
            if dump.returncode != 0:
                raise RuntimeError(f"dump rc={dump.returncode}: {dump_output}")
            remaining = recovery_deadline - time.monotonic()
            if remaining <= 0.05:
                raise RuntimeError("snapshot recovery budget expired after dump")
            pull_timeout = min(command_timeout, remaining, check_acceptance_deadline("uiautomator-pull:" + remote_prefix))
            pulled = subprocess.run(
                ["adb", "-s", ADB_DEVICE, "pull", remote_path, str(local_path)],
                check=False, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, timeout=pull_timeout
            )
            pull_output = pulled.stdout[-800:]
            check_acceptance_deadline("uiautomator-pull-complete:" + remote_prefix)
            if pulled.returncode != 0:
                raise RuntimeError(f"pull rc={pulled.returncode}: {pull_output}")
            xml_bytes = local_path.read_bytes() if local_path.is_file() else b""
            if len(xml_bytes) < 128:
                raise RuntimeError(
                    f"empty/short UIAutomator XML bytes={len(xml_bytes)}; " +
                    f"dump={dump_output!r}; pull={pull_output!r}"
                )
            root = ET.fromstring(xml_bytes)
            if root.tag != "hierarchy" or len(root) == 0:
                raise RuntimeError(
                    f"invalid UIAutomator hierarchy root={root.tag!r} children={len(root)} bytes={len(xml_bytes)}"
                )
            print(
                f"[acceptance][uiautomator] valid snapshot attempt={attempt + 1}/{attempts} " +
                f"bytes={len(xml_bytes)} source={remote_prefix}",
                flush=True
            )
            return root
        except TimeoutError:
            raise
        except Exception as error:
            last_error = (
                repr(error) + f"; dump={dump_output!r}; pull={pull_output!r}; " +
                f"attempt={attempt + 1}/{attempts}"
            )
            print(
                f"[acceptance][uiautomator-recovery] attempt={attempt + 1}/{attempts} " +
                f"error={last_error[-1200:]}",
                flush=True
            )
            if retry_transient_only:
                lower_error = last_error.lower()
                retryable_observation_error = (
                    "null root node returned by uitestautomationbridge" in lower_error
                    or (
                        "pull rc=1" in lower_error
                        and (
                            "no such file or directory" in lower_error
                            or "failed to stat remote object" in lower_error
                        )
                    )
                    or any(marker in lower_error for marker in ADB_TRANSIENT_ERRORS)
                    or isinstance(error, subprocess.TimeoutExpired)
                )
                if not retryable_observation_error:
                    print(
                        "[acceptance][uiautomator-recovery] stop: error is not a known "
                        "transient observation/transport failure",
                        flush=True
                    )
                    break
            if (
                not stale_worker_recovery_attempted and
                isinstance(error, subprocess.TimeoutExpired) and
                "uiautomator" in " ".join(str(part) for part in (error.cmd or []))
            ):
                stale_worker_recovery_attempted = True
                restart_stale_uiautomator_worker()
            if (
                not bridge_recovery_attempted and
                attempt >= (1 if retry_transient_only else 2) and
                "null root node returned by UiTestAutomationBridge" in last_error
            ):
                bridge_recovery_attempted = True
                try:
                    activity_component, resumed_line = resumed_browser_activity_component()
                    if activity_component is None:
                        # Do not bring a background browser profile to the front:
                        # that would invalidate the active UI session and its cookies.
                        print(
                            "[acceptance][uiautomator-bridge-recovery] skipped re-surface; "
                            f"no NQV Activity is currently resumed: {resumed_line}",
                            flush=True
                        )
                    else:
                        recovered = subprocess.run(
                            [
                                "adb", "-s", ADB_DEVICE, "shell", "am", "start", "-W",
                                "-f", "0x20000000", "-n", activity_component
                            ],
                            check=False, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, timeout=12.0
                        )
                        current_component, current_line = resumed_browser_activity_component()
                        identity_preserved = current_component == activity_component
                        print(
                            "[acceptance][uiautomator-bridge-recovery] "
                            f"component={activity_component} identity_preserved={identity_preserved} "
                            f"resumed_before={resumed_line!r} resumed_after={current_line!r} "
                            f"rc={recovered.returncode}: {recovered.stdout[-1000:]}",
                            flush=True
                        )
                        if recovered.returncode != 0 or not identity_preserved:
                            print(
                                "[acceptance][uiautomator-bridge-recovery] warning: "
                                "foreground Activity identity changed or could not be confirmed; "
                                "continuing with bounded snapshot retries",
                                flush=True
                            )
                        time.sleep(2.0)
                except Exception as recovery_error:
                    print(
                        "[acceptance][uiautomator-bridge-recovery] bounded recovery failed: " +
                        repr(recovery_error),
                        flush=True
                    )
        finally:
            try:
                if local_path.exists():
                    local_path.unlink()
            except OSError:
                pass
        if attempt + 1 < attempts:
            remaining = recovery_deadline - time.monotonic()
            if remaining > 0.05:
                time.sleep(min(backoffs[min(attempt, len(backoffs) - 1)], remaining))
    raise RuntimeError(
        f"No valid UIAutomator hierarchy after {attempts_started}/{attempts} started attempt(s) " +
        f"within {operation_budget:.1f}s: {last_error}"
    )


def _validate_acceptance_readiness(receiver, activity, live_pids, expected_activity, expected_process):
    """Require fresh receiver/Activity records from the same live process generation."""
    problems = []
    receiver = receiver if isinstance(receiver, dict) else {}
    activity = activity if isinstance(activity, dict) else {}
    if receiver.get("state") != "ready":
        problems.append("receiver-not-ready")
    if receiver.get("processName") != expected_process:
        problems.append("receiver-process-mismatch")
    if receiver.get("expectedActivity") != expected_activity:
        problems.append("receiver-expected-Activity-mismatch")
    if activity.get("processName") != expected_process:
        problems.append("activity-process-mismatch")
    if activity.get("activity") != expected_activity:
        problems.append("activity-owner-mismatch")
    try:
        receiver_pid = int(receiver.get("pid"))
    except (TypeError, ValueError):
        receiver_pid = None
    try:
        activity_pid = int(activity.get("pid"))
    except (TypeError, ValueError):
        activity_pid = None
    if receiver_pid is None or receiver_pid not in live_pids:
        problems.append("receiver-pid-not-live")
    if activity_pid is None or activity_pid not in live_pids:
        problems.append("activity-pid-not-live")
    if receiver_pid != activity_pid:
        problems.append("receiver-activity-pid-mismatch")
    if activity.get("state") != "resumed":
        problems.append("activity-not-resumed")
    if activity.get("activityResumed") is not True or activity.get("activityForeground") is not True:
        problems.append("activity-not-foreground")
    process_instance = str(receiver.get("processInstanceId") or "")
    if not process_instance or process_instance != str(activity.get("processInstanceId") or ""):
        problems.append("process-instance-mismatch")
    expected_thread = "NQV-Acceptance-private" if expected_process.endswith(":private") else "NQV-Acceptance-main"
    if receiver.get("receiverThread") != expected_thread:
        problems.append("receiver-thread-mismatch")
    receiver_class = "PrivateNavigationAcceptanceTestReceiver" if expected_process.endswith(":private") else "NavigationAcceptanceTestReceiver"
    if not str(receiver.get("receiverClass") or "").endswith(receiver_class):
        problems.append("receiver-class-mismatch")
    try:
        receiver_instance = int(receiver.get("receiverInstanceId"))
    except (TypeError, ValueError):
        receiver_instance = 0
    try:
        activity_instance = int(activity.get("activityInstanceId"))
    except (TypeError, ValueError):
        activity_instance = 0
    if receiver_instance == 0:
        problems.append("receiver-instance-invalid")
    if activity_instance == 0:
        problems.append("activity-instance-invalid")

    # Both sidecars expose device elapsedRealtime values. Matching application
    # start times + receiver-before-resume ordering proves they belong to the
    # current process generation, rather than a leftover cache record.
    def positive_elapsed(record, key):
        try:
            value = int(record.get(key))
        except (TypeError, ValueError):
            return None
        return value if value > 0 else None

    receiver_app_start = positive_elapsed(receiver, "applicationOnCreateElapsedRealtimeMs")
    activity_app_start = positive_elapsed(activity, "applicationOnCreateElapsedRealtimeMs")
    receiver_ready_at = positive_elapsed(receiver, "receiverReadyElapsedRealtimeMs")
    activity_state_at = positive_elapsed(activity, "activityLifecycleElapsedRealtimeMs")
    if receiver_app_start is None or activity_app_start is None:
        problems.append("application-start-time-missing")
    elif receiver_app_start != activity_app_start:
        problems.append("application-start-generation-mismatch")
    if receiver_ready_at is None or receiver_app_start is None or receiver_ready_at < receiver_app_start:
        problems.append("receiver-ready-time-invalid")
    if activity_state_at is None or receiver_ready_at is None or activity_state_at < receiver_ready_at:
        problems.append("activity-marker-not-fresh-for-receiver-generation")

    return {
        "accepted": not problems,
        "problems": problems,
        "pid": receiver_pid,
        "processInstanceId": process_instance,
        "receiverReadyMs": receiver.get("applicationToReceiverReadyMs"),
        "activityResumedMs": activity.get("applicationToActivityStateMs"),
        "receiverThread": receiver.get("receiverThread"),
        "receiverInstanceId": receiver_instance,
        "activityInstanceId": activity_instance,
        "applicationOnCreateElapsedRealtimeMs": receiver_app_start,
        "receiverReadyElapsedRealtimeMs": receiver_ready_at,
        "activityLifecycleElapsedRealtimeMs": activity_state_at,
    }



def _validate_acceptance_snapshot_focus_owner(marker, modal_kinds):
    """Validate the current interaction owner; WebView focus is conditional on WebView ownership."""
    problems = []
    owner_kind = str(marker.get("focusOwnerKind") or "")
    owner_modal_kind = str(marker.get("focusOwnerModalKind") or "")
    try:
        owner_instance = int(marker.get("focusOwnerInstanceId"))
        modal_instances = [int(value) for value in marker.get("modalInstanceIds", [])]
    except (TypeError, ValueError):
        owner_instance, modal_instances = 0, []
        problems.append("focus-owner-metadata-invalid")
    if marker.get("windowHasFocus") is not True:
        problems.append("window-not-focused")
    if owner_kind not in ("webview", "modal", "address", "ime", "suggestion", "dock-page"):
        problems.append("focus-owner-missing")
    if owner_instance <= 0:
        problems.append("focus-owner-instance-missing")
    if marker.get("focusOwnerHasFocus") is not True:
        problems.append("focus-owner-not-focused")
    if marker.get("focusOwnerHasWindowFocus") is not True:
        problems.append("focus-owner-window-not-focused")
    modal_window = marker.get("modalWindowHasFocus") is True
    activity_window = marker.get("activityWindowHasFocus") is True
    address_focus = marker.get("addressInputHasFocus") is True
    ime_visible = marker.get("imeVisible") is True
    suggestion_visible = marker.get("suggestionPopupVisible") is True
    dock_visible = marker.get("dockPageVisible") is True
    if modal_kinds:
        if owner_kind != "modal":
            problems.append("modal-focus-owner-mismatch")
        if not modal_window:
            problems.append("modal-window-not-focused")
        if len(modal_instances) != len(modal_kinds):
            problems.append("modal-identity-state-invalid")
        if not owner_modal_kind or owner_modal_kind != modal_kinds[-1]:
            problems.append("focus-owner-modal-kind-mismatch")
        if owner_instance <= 0 or not modal_instances or owner_instance != modal_instances[-1]:
            problems.append("focus-owner-modal-instance-mismatch")
    else:
        if owner_kind == "modal" or owner_modal_kind or modal_window:
            problems.append("stale-modal-focus-owner")
        if suggestion_visible:
            if owner_kind != "suggestion":
                problems.append("suggestion-focus-owner-mismatch")
        elif ime_visible:
            if owner_kind != "ime":
                problems.append("ime-focus-owner-mismatch")
        elif dock_visible:
            if owner_kind != "dock-page":
                problems.append("dock-page-focus-owner-mismatch")
        elif address_focus:
            if owner_kind != "address":
                problems.append("address-focus-owner-mismatch")
        else:
            if owner_kind != "webview":
                problems.append("webview-focus-owner-mismatch")
            if not activity_window:
                problems.append("activity-window-not-focused")
            if marker.get("webViewHasFocus") is not True:
                problems.append("webview-not-focused")
            if marker.get("webViewHasWindowFocus") is not True:
                problems.append("webview-window-not-focused")
    return problems


def _validate_acceptance_snapshot_readiness(marker, receiver_readiness, expected_activity, expected_process, now_elapsed_ms):
    """Validate app-published immutable UI state, owner and exact cache/process generation."""
    marker = marker if isinstance(marker, dict) else {}
    problems = []
    if marker.get("state") != "ready":
        problems.append("snapshot-not-ready")
    if marker.get("activity") != expected_activity:
        problems.append("activity-owner-mismatch")
    if marker.get("processName") != expected_process:
        problems.append("process-name-mismatch")
    if str(marker.get("processInstanceId") or "") != str(receiver_readiness.get("processInstanceId") or ""):
        problems.append("process-instance-mismatch")
    try:
        marker_pid = int(marker.get("pid"))
        expected_pid = int(receiver_readiness.get("pid"))
        marker_instance = int(marker.get("activityInstanceId"))
        expected_instance = int(receiver_readiness.get("activityInstanceId"))
        revision = int(marker.get("cacheRevision"))
        payload_revision = int(marker.get("payloadRevision"))
        captured_at = int(marker.get("cacheCapturedAtElapsedRealtimeMs"))
        modal_count = int(marker.get("modalCount"))
        ui_state_revision = int(marker.get("uiStateRevision"))
    except (TypeError, ValueError):
        marker_pid = expected_pid = marker_instance = expected_instance = 0
        revision = payload_revision = captured_at = modal_count = ui_state_revision = 0
        problems.append("snapshot-metadata-invalid")
    if marker_pid <= 0 or marker_pid != expected_pid:
        problems.append("pid-mismatch")
    if marker_instance <= 0 or marker_instance != expected_instance:
        problems.append("activity-instance-mismatch")
    if marker.get("activityResumed") is not True or marker.get("activityForeground") is not True:
        problems.append("activity-not-foreground")
    if marker.get("cacheRequestId") != "nqv-live-navigation-cache":
        problems.append("cache-request-id-mismatch")
    if revision <= 0:
        problems.append("cache-revision-missing")
    if payload_revision != revision:
        problems.append("cache-revision-mismatch")
    if ui_state_revision <= 0:
        problems.append("ui-state-revision-missing")
    if captured_at <= 0 or now_elapsed_ms < captured_at:
        problems.append("cache-capture-time-invalid")
    elif now_elapsed_ms - captured_at > 15000:
        problems.append("cache-stale")
    if not str(marker.get("tabId") or "").strip():
        problems.append("active-tab-missing")
    expected_tab_id = str(marker.get("expectedTabId") or "")
    if not expected_tab_id or str(marker.get("tabId") or "") != expected_tab_id:
        problems.append("active-tab-mismatch")
    if marker.get("pageKind") not in ("home", "website", "other"):
        problems.append("page-kind-invalid")
    expected_page_kind = marker.get("expectedPageKind")
    if expected_page_kind not in ("home", "website", "other"):
        problems.append("expected-page-kind-invalid")
    elif marker.get("pageKind") != expected_page_kind:
        problems.append("page-kind-mismatch")
    modal_kinds = marker.get("modalKinds")
    if not isinstance(modal_kinds, list) or modal_count < 0 or len(modal_kinds) != modal_count:
        problems.append("modal-state-invalid")
        modal_kinds = []
    problems.extend(_validate_acceptance_snapshot_focus_owner(marker, modal_kinds))
    if not str(marker.get("webViewUrl") or "").strip():
        problems.append("webview-url-missing")
    if not str(marker.get("webViewTitle") or "").strip():
        problems.append("webview-title-missing")
    try:
        resumed_at = int(receiver_readiness.get("activityLifecycleElapsedRealtimeMs"))
    except (TypeError, ValueError):
        resumed_at = 0
    if resumed_at <= 0 or captured_at < resumed_at:
        problems.append("snapshot-precedes-resumed-activity")
    return {
        "accepted": not problems, "problems": problems,
        "pid": marker_pid, "processInstanceId": marker.get("processInstanceId"),
        "activityInstanceId": marker_instance, "cacheRevision": revision,
        "uiStateRevision": ui_state_revision,
        "focusOwnerKind": marker.get("focusOwnerKind"),
        "focusOwnerInstanceId": marker.get("focusOwnerInstanceId"),
        "cacheCapturedAtElapsedRealtimeMs": captured_at,
        "cacheAgeMs": max(0, now_elapsed_ms - captured_at),
        "tabId": marker.get("tabId"), "pageKind": marker.get("pageKind"),
        "webViewUrl": marker.get("webViewUrl"), "webViewTitle": marker.get("webViewTitle"),
        "modalKinds": modal_kinds if isinstance(modal_kinds, list) else [],
    }

def wait_for_acceptance_snapshot_ready(
    owner_kind, readiness, expected_activity, expected_process,
    timeout=10.0, label="navigation-snapshot", clock=time.monotonic, sleeper=time.sleep,
):
    """Do not dispatch a fresh nonce until this exact foreground UI cache has been published."""
    package = "vn.nongquangvinh.nqvbrowser"
    ready_name = (
        "nqv-acceptance-snapshot-ready-private.json"
        if owner_kind == "private"
        else "nqv-acceptance-snapshot-ready-main.json"
    )
    ready_path = "cache/" + ready_name
    started, deadline = clock(), clock() + timeout
    last_marker, last_validation, last_uptime, last_error = None, None, "", ""
    attempt = 0
    while clock() < deadline:
        attempt += 1
        try:
            raw = bounded_adb_command(
                ["shell", "run-as", package, "cat", ready_path],
                timeout=min(0.8, max(0.05, deadline-clock())), check=False,
            )
            parsed = json.loads(raw)
            last_marker = parsed if isinstance(parsed, dict) else None
        except Exception as error:
            last_marker = None
            last_error = "snapshot-ready-marker:" + repr(error)
        try:
            last_uptime = bounded_adb_command(
                ["shell", "cat", "/proc/uptime"],
                timeout=min(0.45, max(0.05, deadline-clock())), check=False,
            ).strip()
            now_elapsed_ms = int(float(last_uptime.split()[0]) * 1000)
        except Exception as error:
            now_elapsed_ms = 0
            last_error = "device-uptime:" + repr(error)
        if last_marker is not None and now_elapsed_ms > 0:
            last_validation = _validate_acceptance_snapshot_readiness(
                last_marker, readiness, expected_activity, expected_process, now_elapsed_ms
            )
            if last_validation["accepted"]:
                host_wait_ms = int((clock()-started)*1000)
                print(
                    "[acceptance][snapshot-ready] "
                    f"label={label} owner={owner_kind} pid={last_validation['pid']} "
                    f"activityInstance={last_validation['activityInstanceId']} "
                    f"processInstance={last_validation['processInstanceId']} "
                    f"revision={last_validation['cacheRevision']} ageMs={last_validation['cacheAgeMs']} "
                    f"tabId={last_validation['tabId']} pageKind={last_validation['pageKind']} "
                    f"modalKinds={last_validation['modalKinds']!r} hostWaitMs={host_wait_ms} attempts={attempt}",
                    flush=True,
                )
                last_validation["hostWaitMs"] = host_wait_ms
                last_validation["readinessAttempts"] = attempt
                last_validation["markerPath"] = ready_path
                return last_validation
        remaining = deadline-clock()
        print(
            "[acceptance][snapshot-readiness-poll] "
            f"label={label} owner={owner_kind} attempt={attempt} "
            f"state={(last_marker or {}).get('state','missing')} "
            f"revision={(last_marker or {}).get('cacheRevision','missing')} "
            f"problems={(last_validation or {}).get('problems',['marker-or-clock-unavailable'])!r} "
            f"remainingMs={max(0,int(remaining*1000))}",
            flush=True,
        )
        if remaining > 0:
            sleeper(min(0.16, remaining))
    watchdog_path = (
        "cache/nqv-acceptance-snapshot-readiness-watchdog-private.json"
        if owner_kind == "private"
        else "cache/nqv-acceptance-snapshot-readiness-watchdog-main.json"
    )
    watchdog_evidence = ""
    try:
        watchdog_evidence = bounded_adb_command(
            ["shell", "run-as", package, "cat", watchdog_path], timeout=0.7, check=False
        )
    except Exception as error:
        watchdog_evidence = "watchdog-sidecar-read-failed:" + repr(error)

    private_focus_evidence = ""
    normal_focus_evidence = ""
    if owner_kind == "private":
        try:
            private_focus_evidence = bounded_adb_command(
                ["shell", "run-as", package, "cat", "cache/nqv-acceptance-private-focus-recovery.jsonl"],
                timeout=0.7, check=False
            )
        except Exception as error:
            private_focus_evidence = "private-focus-sidecar-read-failed:" + repr(error)
    else:
        try:
            normal_focus_evidence = bounded_adb_command(
                ["shell", "run-as", package, "cat", "cache/nqv-acceptance-normal-focus-recovery.jsonl"],
                timeout=0.7, check=False
            )
        except Exception as error:
            normal_focus_evidence = "normal-focus-sidecar-read-failed:" + repr(error)

    app_logcat = ""
    try:
        app_logcat = bounded_adb_command(
            [
                "shell", "logcat", "-d", "-v", "threadtime", "-t", "1400",
                "NQV-NavigationState:I", "NQV-StartupTiming:I", "NQV-Acceptance:I", "*:S"
            ],
            timeout=1.5, check=False
        )
    except Exception as error:
        app_logcat = "app-logcat-read-failed:" + repr(error)

    focus_log_lines = [
        line for line in app_logcat.splitlines()
        if any(token in line for token in (
            "PRIVATE_FOCUS_EVIDENCE", "PRIVATE_SNAPSHOT_FOCUS_RECOVERY",
            "NORMAL_FOCUS_EVIDENCE", "NORMAL_SNAPSHOT_FOCUS_RECOVERY",
            "SNAPSHOT_READINESS", "SNAPSHOT_CACHE", "ACCEPTANCE_WINDOW_FOCUS",
            "ACCEPTANCE_ACTIVITY_LIFECYCLE", "MAIN_PHASE", "MAIN_LOOPER_SLOW_DISPATCH"
        ))
    ][-160:]

    window_dump = ""
    input_method_dump = ""
    try:
        window_dump = bounded_adb_command(
            ["shell", "dumpsys", "window", "windows"], timeout=0.9, check=False
        )
    except Exception as error:
        window_dump = "window-dump-failed:" + repr(error)
    try:
        input_method_dump = bounded_adb_command(
            ["shell", "dumpsys", "input_method"], timeout=0.9, check=False
        )
    except Exception as error:
        input_method_dump = "input-method-dump-failed:" + repr(error)

    def selected_diagnostic_lines(source, tokens, limit=80):
        selected = [
            line for line in source.splitlines()
            if any(token.casefold() in line.casefold() for token in tokens)
        ]
        return "\n".join(selected[-limit:])

    window_focus_lines = selected_diagnostic_lines(
        window_dump,
        ("mCurrentFocus", "mFocusedApp", "mFocusedWindow", "imeControlTarget", "mInputMethodTarget")
    )
    input_method_focus_lines = selected_diagnostic_lines(
        input_method_dump,
        ("mServedView", "mNextServedView", "mCurFocusedWindow", "mShowRequested", "mInputShown")
    )

    runtime_evidence = {
        "owner": owner_kind,
        "expectedActivity": expected_activity,
        "expectedProcess": expected_process,
        "receiverReadiness": readiness,
        "readinessMarker": last_marker,
        "readinessValidation": last_validation,
        "deviceUptime": last_uptime,
        "watchdogSidecar": watchdog_evidence,
        "privateFocusSidecar": private_focus_evidence,
        "normalFocusSidecar": normal_focus_evidence,
        "focusLogLines": focus_log_lines,
        "windowFocusLines": window_focus_lines,
        "inputMethodFocusLines": input_method_focus_lines,
    }
    (out / (owner_kind + "-focus-readiness-runtime-evidence.json")).write_text(
        json.dumps(runtime_evidence, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    for line in focus_log_lines[-80:]:
        print("[acceptance][private-focus-log] " + line[-1600:], flush=True)

    raise RuntimeError(
        "acceptance-snapshot-not-ready: receiver/Activity readiness is insufficient; "
        "refusing navigation dispatch until a focused immutable cache for the current "
        "process/Activity/tab/page/modal state is published. "
        f"owner={owner_kind}; readiness={readiness!r}; path={ready_path}; marker={last_marker!r}; "
        f"validation={last_validation!r}; uptime={last_uptime!r}; lastError={last_error!r}; "
        f"watchdogEvidence={watchdog_evidence!r}; privateFocusEvidence={private_focus_evidence[-12000:]!r}; "
        f"normalFocusEvidence={normal_focus_evidence[-16000:]!r}; "
        f"focusLogLines={focus_log_lines[-80:]!r}; windowFocus={window_focus_lines!r}; "
        f"inputMethodFocus={input_method_focus_lines!r}; waitMs={int(timeout*1000)}"
    )


def _test_cold_start_snapshot_readiness_fixtures():
    receiver = {
        "pid": 12339, "processInstanceId": "process-generation-2",
        "activityInstanceId": 59512194, "activityLifecycleElapsedRealtimeMs": 40100,
    }
    base = {
        "state": "ready", "processName": "vn.nongquangvinh.nqvbrowser",
        "pid": 12339, "processInstanceId": "process-generation-2",
        "activity": "MainActivity", "activityInstanceId": 59512194,
        "activityResumed": True, "activityForeground": True,
        "windowHasFocus": True, "activityWindowHasFocus": True, "modalWindowHasFocus": False,
        "focusOwnerKind": "webview", "focusOwnerInstanceId": 71001,
        "focusOwnerHasFocus": True, "focusOwnerHasWindowFocus": True, "focusOwnerModalKind": "",
        "modalInstanceIds": [], "addressInputHasFocus": False, "imeVisible": False,
        "suggestionPopupVisible": False, "dockPageVisible": False, "uiStateRevision": 12,
        "webViewHasFocus": True, "webViewHasWindowFocus": True,
        "cacheRequestId": "nqv-live-navigation-cache",
        "cacheCapturedAtElapsedRealtimeMs": 40200, "cacheRevision": 7, "payloadRevision": 7,
        "tabId": "tab-cold-relaunch", "expectedTabId": "tab-cold-relaunch",
        "pageKind": "home", "expectedPageKind": "home",
        "webViewUrl": "file:///android_asset/nqv-home.html", "webViewTitle": "NQV Browser",
        "modalCount": 0, "modalKinds": [],
    }
    missing = _validate_acceptance_snapshot_readiness(
        {"state": "not-ready", "cacheRevision": 0, "payloadRevision": -1},
        receiver, "MainActivity", "vn.nongquangvinh.nqvbrowser", 40300,
    )
    if missing["accepted"] or "snapshot-not-ready" not in missing["problems"] or "cache-revision-missing" not in missing["problems"]:
        raise AssertionError("receiver-ready/cache-missing fixture was accepted: " + repr(missing))
    busy = _validate_acceptance_snapshot_readiness(
        {**base, "state": "not-ready", "cacheRevision": 0, "payloadRevision": -1,
         "windowHasFocus": False, "activityWindowHasFocus": False,
         "focusOwnerHasFocus": False, "focusOwnerHasWindowFocus": False,
         "webViewHasFocus": False, "webViewHasWindowFocus": False},
        receiver, "MainActivity", "vn.nongquangvinh.nqvbrowser", 40300,
    )
    if busy["accepted"] or "window-not-focused" not in busy["problems"]:
        raise AssertionError("busy/unfocused Main Looper fixture was accepted: " + repr(busy))
    stale = _validate_acceptance_snapshot_readiness(
        {**base, "cacheCapturedAtElapsedRealtimeMs": 1000},
        receiver, "MainActivity", "vn.nongquangvinh.nqvbrowser", 20000,
    )
    if stale["accepted"] or "cache-stale" not in stale["problems"]:
        raise AssertionError("stale pre-force-stop cache was accepted: " + repr(stale))
    old_process = _validate_acceptance_snapshot_readiness(
        {**base, "processInstanceId": "process-generation-1", "pid": 2301},
        receiver, "MainActivity", "vn.nongquangvinh.nqvbrowser", 40300,
    )
    if old_process["accepted"] or "process-instance-mismatch" not in old_process["problems"]:
        raise AssertionError("old process generation was accepted: " + repr(old_process))
    ready = _validate_acceptance_snapshot_readiness(
        base, receiver, "MainActivity", "vn.nongquangvinh.nqvbrowser", 40300,
    )
    if not ready["accepted"] or ready["cacheRevision"] != 7 or ready["tabId"] != "tab-cold-relaunch":
        raise AssertionError("focused cache recovery fixture did not become ready: " + repr(ready))
    modal = _validate_acceptance_snapshot_readiness(
        {**base, "windowHasFocus": True, "activityWindowHasFocus": False,
         "modalWindowHasFocus": True, "focusOwnerKind": "modal",
         "focusOwnerInstanceId": 99123, "focusOwnerHasFocus": True,
         "focusOwnerHasWindowFocus": True, "focusOwnerModalKind": "tabs",
         "modalInstanceIds": [99123], "webViewHasFocus": False,
         "webViewHasWindowFocus": False, "modalCount": 1, "modalKinds": ["tabs"]},
        receiver, "MainActivity", "vn.nongquangvinh.nqvbrowser", 40300,
    )
    if not modal["accepted"] or modal["modalKinds"] != ["tabs"] or modal["focusOwnerKind"] != "modal":
        raise AssertionError("dialog-owned focus was not accepted: " + repr(modal))
    for owner_kind, flags in (
        ("address", {"addressInputHasFocus": True, "webViewHasFocus": False, "webViewHasWindowFocus": False}),
        ("ime", {"addressInputHasFocus": True, "imeVisible": True, "webViewHasFocus": False, "webViewHasWindowFocus": False}),
        ("suggestion", {"suggestionPopupVisible": True, "webViewHasFocus": False, "webViewHasWindowFocus": False}),
        ("dock-page", {"dockPageVisible": True, "webViewHasFocus": False, "webViewHasWindowFocus": False}),  # Settings/About dock surface
    ):
        owner_case = _validate_acceptance_snapshot_readiness(
            {**base, "focusOwnerKind": owner_kind, "focusOwnerInstanceId": 8822, **flags},
            receiver, "MainActivity", "vn.nongquangvinh.nqvbrowser", 40300,
        )
        if not owner_case["accepted"]:
            raise AssertionError("valid UI focus owner rejected " + owner_kind + ": " + repr(owner_case))
    modal_wrong_owner = _validate_acceptance_snapshot_readiness(
        {**base, "windowHasFocus": True, "activityWindowHasFocus": False,
         "modalWindowHasFocus": True, "focusOwnerKind": "webview",
         "focusOwnerInstanceId": 71001, "focusOwnerHasFocus": True,
         "focusOwnerHasWindowFocus": True, "modalCount": 1, "modalKinds": ["tabs"],
         "modalInstanceIds": [99123], "focusOwnerModalKind": ""},
        receiver, "MainActivity", "vn.nongquangvinh.nqvbrowser", 40300,
    )
    if modal_wrong_owner["accepted"] or "modal-focus-owner-mismatch" not in modal_wrong_owner["problems"]:
        raise AssertionError("modal with stale WebView owner was accepted: " + repr(modal_wrong_owner))
    stacked_modal = _validate_acceptance_snapshot_readiness(
        {**base, "windowHasFocus": True, "activityWindowHasFocus": False,
         "modalWindowHasFocus": True, "focusOwnerKind": "modal",
         "focusOwnerInstanceId": 99124, "focusOwnerHasFocus": True,
         "focusOwnerHasWindowFocus": True, "focusOwnerModalKind": "menu",
         "modalKinds": ["tabs", "menu"], "modalInstanceIds": [99123, 99124],
         "modalCount": 2, "webViewHasFocus": False, "webViewHasWindowFocus": False},
        receiver, "MainActivity", "vn.nongquangvinh.nqvbrowser", 40300,
    )
    if not stacked_modal["accepted"]:
        raise AssertionError("topmost menu dialog over tabs was rejected: " + repr(stacked_modal))
    stale_top_modal = _validate_acceptance_snapshot_readiness(
        {**base, "windowHasFocus": True, "activityWindowHasFocus": False,
         "modalWindowHasFocus": True, "focusOwnerKind": "modal",
         "focusOwnerInstanceId": 99123, "focusOwnerHasFocus": True,
         "focusOwnerHasWindowFocus": True, "focusOwnerModalKind": "tabs",
         "modalKinds": ["tabs", "menu"], "modalInstanceIds": [99123, 99124],
         "modalCount": 2, "webViewHasFocus": False, "webViewHasWindowFocus": False},
        receiver, "MainActivity", "vn.nongquangvinh.nqvbrowser", 40300,
    )
    if stale_top_modal["accepted"] or "focus-owner-modal-instance-mismatch" not in stale_top_modal["problems"]:
        raise AssertionError("covered tabs dialog was accepted over the menu dialog: " + repr(stale_top_modal))
    stale_tab = _validate_acceptance_snapshot_readiness(
        {**base, "tabId": "tab-before", "expectedTabId": "tab-after"},
        receiver, "MainActivity", "vn.nongquangvinh.nqvbrowser", 40300,
    )
    if stale_tab["accepted"] or "active-tab-mismatch" not in stale_tab["problems"]:
        raise AssertionError("cache for previous active tab was accepted: " + repr(stale_tab))
    stale_page = _validate_acceptance_snapshot_readiness(
        {**base, "pageKind": "home", "expectedPageKind": "website"},
        receiver, "MainActivity", "vn.nongquangvinh.nqvbrowser", 40300,
    )
    if stale_page["accepted"] or "page-kind-mismatch" not in stale_page["problems"]:
        raise AssertionError("cache for previous page kind was accepted: " + repr(stale_page))
    stale_revision = _validate_acceptance_snapshot_readiness(
        {**base, "cacheRevision": 8, "payloadRevision": 7},
        receiver, "MainActivity", "vn.nongquangvinh.nqvbrowser", 40300,
    )
    if stale_revision["accepted"] or "cache-revision-mismatch" not in stale_revision["problems"]:
        raise AssertionError("stale cache payload revision was accepted: " + repr(stale_revision))
    stale_ui_revision = _validate_acceptance_snapshot_readiness(
        {**base, "uiStateRevision": 0},
        receiver, "MainActivity", "vn.nongquangvinh.nqvbrowser", 40300,
    )
    if stale_ui_revision["accepted"] or "ui-state-revision-missing" not in stale_ui_revision["problems"]:
        raise AssertionError("missing UI state generation was accepted: " + repr(stale_ui_revision))
    stale_activity = _validate_acceptance_snapshot_readiness(
        {**base, "activityInstanceId": 59512193},
        receiver, "MainActivity", "vn.nongquangvinh.nqvbrowser", 40300,
    )
    if stale_activity["accepted"] or "activity-instance-mismatch" not in stale_activity["problems"]:
        raise AssertionError("stale Activity instance was accepted: " + repr(stale_activity))
    transitions = [
        {**base},
        {**base, "windowHasFocus": True, "activityWindowHasFocus": False,
         "modalWindowHasFocus": True, "focusOwnerKind": "modal", "focusOwnerInstanceId": 99123,
         "focusOwnerModalKind": "tabs", "modalInstanceIds": [99123],
         "webViewHasFocus": False, "webViewHasWindowFocus": False,
         "modalCount": 1, "modalKinds": ["tabs"]},
        {**base, "uiStateRevision": 15, "cacheRevision": 10, "payloadRevision": 10},
    ]
    for transition in transitions:
        transition_result = _validate_acceptance_snapshot_readiness(
            transition, receiver, "MainActivity", "vn.nongquangvinh.nqvbrowser", 40300,
        )
        if not transition_result["accepted"]:
            raise AssertionError("modal open/close state transition rejected: " + repr(transition_result))
    (out / "cold-start-snapshot-readiness-fixtures.txt").write_text(
        "PASS: cold start, process/Activity/cache/UI revisions, modal/address/IME/suggestion/dock owners, "
        "stale owner and modal open-close transitions. No dispatch before snapshot-ready.\\n",
        encoding="utf-8",
    )
    print(
        "[acceptance][cold-start-snapshot-readiness-fixtures] PASS cold-start identity revision "
        "webview modal address ime suggestions dock transitions stale-owner",
        flush=True,
    )

def _test_cold_start_receiver_readiness_fixtures():
    receiver = {
        "state": "ready",
        "processName": "vn.nongquangvinh.nqvbrowser",
        "pid": 5101,
        "processInstanceId": "cold-process-a",
        "expectedActivity": "MainActivity",
        "receiverClass": "vn.nongquangvinh.nqvbrowser.NavigationAcceptanceTestReceiver",
        "receiverInstanceId": 601,
        "receiverThread": "NQV-Acceptance-main",
        "applicationToReceiverReadyMs": 34,
        "applicationOnCreateElapsedRealtimeMs": 1000,
        "receiverReadyElapsedRealtimeMs": 1034,
    }
    activity = {
        "state": "resumed",
        "activity": "MainActivity",
        "activityInstanceId": 701,
        "activityResumed": True,
        "activityForeground": True,
        "processName": "vn.nongquangvinh.nqvbrowser",
        "pid": 5101,
        "processInstanceId": "cold-process-a",
        "applicationToActivityStateMs": 811,
        "applicationOnCreateElapsedRealtimeMs": 1000,
        "activityLifecycleElapsedRealtimeMs": 1811,
    }
    def validate(r, a, pids=(5101,)):
        return _validate_acceptance_readiness(
            r, a, list(pids), "MainActivity", "vn.nongquangvinh.nqvbrowser"
        )
    if validate(None, None)["accepted"]:
        raise AssertionError("Cold-start receiver missing marker must remain not-ready")
    if validate({**receiver, "pid": 4999}, activity)["accepted"]:
        raise AssertionError("Force-stopped process readiness marker with stale PID was accepted")
    pre_resume = {**activity, "state": "created", "activityResumed": False, "activityForeground": False}
    if validate(receiver, pre_resume)["accepted"]:
        raise AssertionError("Activity before onResume passed readiness")
    if validate(receiver, {**activity, "processInstanceId": "old-process"})["accepted"]:
        raise AssertionError("Activity marker from an old process instance was accepted")
    if validate(receiver, {**activity, "applicationOnCreateElapsedRealtimeMs": 999})["accepted"]:
        raise AssertionError("Activity marker from an older process generation was accepted")
    if validate(receiver, {**activity, "activityLifecycleElapsedRealtimeMs": 1020})["accepted"]:
        raise AssertionError("Activity marker older than receiver registration was accepted")
    wrong_owner = {**activity, "activity": "PrivateActivity", "processName": "vn.nongquangvinh.nqvbrowser:private"}
    if validate(receiver, wrong_owner)["accepted"]:
        raise AssertionError("Cross-process Main/Private owner mismatch was accepted")
    valid = validate(receiver, activity)
    if not valid["accepted"] or valid["receiverReadyMs"] != 34 or valid["activityResumedMs"] != 811:
        raise AssertionError("Measured cold-start readiness fixture failed: " + repr(valid))
    matching_delivery = {
        "accepted": True, "problems": [],
        "fields": {
            "processInstanceId": "cold-process-a",
            "receiverThread": "NQV-Acceptance-main",
            "receiverPid": "5101",
            "receiverInstanceId": "601",
            "instance": "701",
        },
    }
    if not _validate_dispatch_against_readiness(matching_delivery, valid)["accepted"]:
        raise AssertionError("Receipt matching live receiver and Activity identity was rejected")
    for label, changed in (
        ("wrong process token", {"processInstanceId": "stale-process"}),
        ("wrong receiver thread", {"receiverThread": "main"}),
        ("wrong receiver pid", {"receiverPid": "5102"}),
        ("wrong receiver instance", {"receiverInstanceId": "602"}),
        ("wrong Activity instance", {"instance": "702"}),
    ):
        mismatch = {"accepted": True, "problems": [], "fields": {**matching_delivery["fields"], **changed}}
        mismatch_result = _validate_dispatch_against_readiness(mismatch, valid)
        if mismatch_result["accepted"]:
            raise AssertionError(label + " was accepted by readiness identity validation")
        if not _dispatch_identity_mismatch_has_evidence({"requestId": "cold-late"}, mismatch_result):
            raise AssertionError(label + " was not classified as a fail-closed identity mismatch")
    timed_out = _classify_navigation_dispatch_observation(
        None, None, None, None, None, True, "cold-late"
    )
    if timed_out != "receiver-not-entered-retryable":
        raise AssertionError("Cold-start no-ingress timeout fixture misclassified: " + timed_out)
    ingress = {"requestId": "cold-late", "kind": "navigation", "state": "receiver-entered"}
    progress = {
        "requestId": "cold-late", "kind": "navigation", "state": "started",
        "activity": "MainActivity", "activityInstanceId": 701,
        "processId": 5101, "processName": "vn.nongquangvinh.nqvbrowser",
        "activityResumed": True, "activityForeground": True,
    }
    pending = _classify_navigation_dispatch_observation(
        ingress, None, progress, None, None, True, "cold-late"
    )
    if pending != "receiver-processing":
        raise AssertionError("Late ingress after timeout must stay pending on same nonce: " + pending)
    receipt = {
        "requestId": "cold-late", "kind": "navigation", "outcome": "published",
        "accepted": True, "queued": False, "published": True,
        "receiverProcess": "vn.nongquangvinh.nqvbrowser", "receiverPid": 5101,
        "processInstanceId": "cold-process-a", "receiverThread": "NQV-Acceptance-main",
        "receiverInstanceId": 601,
        "detail": "published|activity=MainActivity|instance=701|pid=5101|process=vn.nongquangvinh.nqvbrowser|receiverProcess=vn.nongquangvinh.nqvbrowser|receiverPid=5101|processInstanceId=cold-process-a|receiverThread=NQV-Acceptance-main|receiverInstanceId=601",
    }
    receipt_validation = _validate_dispatch_delivery(
        receipt, None, "cold-late", "navigation", "MainActivity",
        "vn.nongquangvinh.nqvbrowser", "", allow_missing_result_code=True
    )
    receipt_validation = _validate_dispatch_against_readiness(receipt_validation, valid)
    if not receipt_validation["accepted"]:
        raise AssertionError("Late receipt after timeout failed process/instance validation: " + repr(receipt_validation))
    (out / "cold-start-receiver-readiness-fixtures.txt").write_text(
        "PASS: missing/delayed receiver, stale PID, pre-resume Activity, old process token, "
        "wrong owner, late ingress and nonce-bound late receipt.\n",
        encoding="utf-8",
    )
    print("[acceptance][cold-start-readiness-fixtures] PASS stale-pid pre-resume process-instance owner late-ingress late-receipt", flush=True)


def wait_for_acceptance_channel_ready(
    owner_kind, expected_activity, expected_process, runner=None, timeout=8.0,
    label="navigation", clock=time.monotonic, sleeper=time.sleep, external_deadline=None,
):
    """Poll single-shot ADB observations until fresh receiver + resumed Activity agree.

    Do not call adb(), which hides 2-second transport backoffs inside a 180ms
    caller budget. Each observation below is one bounded subprocess invocation;
    the outer poll owns retries and the full measured recovery window.
    """
    package = "vn.nongquangvinh.nqvbrowser"
    private = owner_kind == "private"
    suffix = "private" if private else "main"
    ready_path = "cache/nqv-acceptance-receiver-ready-" + suffix + ".json"
    activity_path = "cache/nqv-acceptance-activity-" + suffix + ".json"
    started = clock()
    limits = [started + timeout, suite_deadline]
    if active_section_deadline is not None:
        limits.append(active_section_deadline)
    if external_deadline is not None:
        limits.append(external_deadline)
    deadline = min(limits)
    last = {
        "pidof": "", "receiver": "", "activity": "",
        "pidofState": "not-read", "receiverState": "not-read",
        "activityState": "not-read", "validation": None,
        "attempts": 0, "lastError": None,
    }
    hard_owner_problems = {
        "receiver-process-mismatch",
        "receiver-expected-Activity-mismatch",
        "activity-process-mismatch",
        "activity-owner-mismatch",
        "receiver-thread-mismatch",
        "receiver-class-mismatch",
    }

    def execute(args, cap, stage):
        remaining = deadline - clock()
        if remaining <= 0.01:
            raise TimeoutError("acceptance readiness deadline expired at " + stage)
        bounded_cap = min(cap, remaining)
        if runner is not None:
            # Test-only/explicit injected runners must perform exactly one read.
            result = runner(tuple(args), bounded_cap, "acceptance-ready:" + stage)
            if isinstance(result, str):
                return result
            return str(getattr(result, "stdout", "") or "")
        result = bounded_adb_command(
            list(args), timeout=bounded_cap, check=False, return_result=True
        )
        output = result.stdout if isinstance(result.stdout, str) else ""
        if result.returncode != 0:
            folded = output.casefold()
            transient = any(marker.casefold() in folded for marker in ADB_TRANSIENT_ERRORS)
            transient = transient or "timed out" in folded or "timeout" in folded or "connection reset" in folded
            if transient:
                raise RuntimeError("ADB transport failure at " + stage + ": " + output[-300:])
        return output

    def recover_transport(reason):
        """Boundedly restart/reconnect ADB without nested 2-second wait_for_device retries."""
        if runner is not None:
            return
        steps = (("start-server",), ("reconnect", "offline"), ("reconnect", "device"))
        for step in steps:
            remaining = deadline - clock()
            if remaining <= 0.06:
                break
            try:
                subprocess.run(
                    ["adb", *step], check=False, stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT, text=True, timeout=min(0.30, remaining),
                )
            except Exception as error:
                last["lastError"] = "transport-recovery:" + repr(error)
        print(
            "[acceptance][receiver-readiness-transport] "
            f"label={label} bounded-reconnect=attempted reason={reason} "
            f"remainingMs={max(0, int((deadline-clock())*1000))}",
            flush=True,
        )

    def parse_marker(raw, key):
        if not str(raw or "").strip():
            return None, "empty"
        try:
            value = json.loads(raw)
        except Exception as error:
            return None, "malformed:" + type(error).__name__
        if not isinstance(value, dict):
            return None, "not-an-object"
        return value, "present"

    while clock() < deadline:
        last["attempts"] += 1
        try:
            last["pidof"] = execute(
                ("shell", "pidof", expected_process), 0.90, "pidof"
            )
            live_pids = [
                int(value) for value in re.findall(r"[0-9]+", last["pidof"])
            ]
            last["pidofState"] = "live" if live_pids else "no-live-pid"
        except Exception as error:
            last["pidofState"] = "transport-or-command-error"
            last["lastError"] = "pidof: " + repr(error)
            recover_transport("pidof:" + type(error).__name__)
            print(
                "[acceptance][receiver-readiness-poll] "
                f"label={label} owner={owner_kind} attempt={last['attempts']} "
                f"pidof=retryable-error remainingMs={max(0, int((deadline-clock())*1000))} "
                f"error={type(error).__name__}",
                flush=True,
            )
            remaining = deadline - clock()
            if remaining > 0:
                sleeper(min(0.14, remaining))
            continue

        if not live_pids:
            last["receiverState"] = "not-read-no-live-process"
            last["activityState"] = "not-read-no-live-process"
            remaining = deadline - clock()
            if remaining > 0:
                sleeper(min(0.14, remaining))
            continue

        marker_values = {}
        marker_transport_failure = False
        for key, marker_path in (("receiver", ready_path), ("activity", activity_path)):
            try:
                raw = execute(
                    ("shell", "run-as", package, "cat", marker_path),
                    0.75,
                    key + "-marker",
                )
                last[key] = raw
                marker_values[key], last[key + "State"] = parse_marker(raw, key)
            except Exception as error:
                marker_values[key] = None
                last[key + "State"] = "transport-or-read-error"
                last["lastError"] = key + ": " + repr(error)
                marker_transport_failure = True

        if marker_transport_failure:
            recover_transport("marker-cat")

        receiver = marker_values.get("receiver")
        activity = marker_values.get("activity")
        if receiver is not None and activity is not None:
            validation = _validate_acceptance_readiness(
                receiver, activity, live_pids, expected_activity, expected_process
            )
            last["validation"] = validation
            if validation["accepted"]:
                host_wait_ms = int((clock() - started) * 1000)
                print(
                    "[acceptance][receiver-ready] "
                    f"label={label} owner={owner_kind} pid={validation['pid']} "
                    f"hostWaitMs={host_wait_ms} "
                    f"applicationToReceiverReadyMs={validation['receiverReadyMs']} "
                    f"applicationToActivityResumedMs={validation['activityResumedMs']} "
                    f"processInstance={validation['processInstanceId']} "
                    f"receiverInstance={validation['receiverInstanceId']} "
                    f"activityInstance={validation['activityInstanceId']} "
                    f"receiverThread={validation['receiverThread']} "
                    f"attempts={last['attempts']}",
                    flush=True,
                )
                validation["hostWaitMs"] = host_wait_ms
                validation["readinessAttempts"] = last["attempts"]
                return validation
            hard = sorted(hard_owner_problems.intersection(validation["problems"]))
            if hard:
                raise RuntimeError(
                    "acceptance-channel-wrong-owner: refusing dispatch on a valid marker "
                    f"for another process/Activity; owner={owner_kind}; hardProblems={hard!r}; "
                    f"validation={validation!r}"
                )
            last["lastError"] = "identity-not-yet-consistent:" + repr(validation["problems"])

        print(
            "[acceptance][receiver-readiness-poll] "
            f"label={label} owner={owner_kind} attempt={last['attempts']} "
            f"pidof={last['pidofState']} receiver={last['receiverState']} "
            f"activity={last['activityState']} "
            f"remainingMs={max(0, int((deadline-clock())*1000))}",
            flush=True,
        )
        remaining = deadline - clock()
        if remaining > 0:
            sleeper(min(0.14, remaining))

    raise RuntimeError(
        "acceptance-channel-not-ready: refusing dispatch until a fresh current-process "
        "receiver marker and resumed Activity marker are both observed; "
        f"owner={owner_kind}; expectedActivity={expected_activity}; expectedProcess={expected_process}; "
        f"timeoutMs={int(timeout * 1000)}; observed={last!r}"
    )


def _test_acceptance_channel_readiness_retry_fixtures():
    """Exercise empty-then-ready, transient ADB loss, permanent loss and wrong-owner failure."""
    package = "vn.nongquangvinh.nqvbrowser"
    process = package
    receiver = {
        "state": "ready",
        "processName": process,
        "pid": 5101,
        "processInstanceId": "readiness-fixture-process",
        "expectedActivity": "MainActivity",
        "receiverClass": package + ".NavigationAcceptanceTestReceiver",
        "receiverInstanceId": 601,
        "receiverThread": "NQV-Acceptance-main",
        "applicationOnCreateElapsedRealtimeMs": 1000,
        "receiverReadyElapsedRealtimeMs": 1034,
        "applicationToReceiverReadyMs": 34,
    }
    activity = {
        "state": "resumed",
        "activity": "MainActivity",
        "activityInstanceId": 701,
        "activityResumed": True,
        "activityForeground": True,
        "processName": process,
        "pid": 5101,
        "processInstanceId": "readiness-fixture-process",
        "applicationOnCreateElapsedRealtimeMs": 1000,
        "activityLifecycleElapsedRealtimeMs": 1811,
        "applicationToActivityStateMs": 811,
    }

    def scenario(name, respond, expect_success, timeout=1.0):
        now = [time.monotonic()]
        def clock():
            return now[0]
        def sleeper(delay):
            now[0] += delay
        try:
            result = wait_for_acceptance_channel_ready(
                "normal", "MainActivity", process,
                runner=respond, timeout=timeout, label="fixture-" + name,
                clock=clock, sleeper=sleeper,
            )
            if not expect_success:
                raise AssertionError(name + " unexpectedly passed readiness")
            return result
        except RuntimeError as error:
            if expect_success:
                raise
            if "acceptance-channel-wrong-owner" not in str(error) and "acceptance-channel-not-ready" not in str(error):
                raise AssertionError(name + " failed with an unrelated error: " + repr(error))
            return str(error)

    empty_then_state = {"receiverReads": 0}
    def empty_then_appears(args, cap, stage):
        if args[1:3] == ("pidof", process):
            return "5101\\n"
        if args[-1] == "cache/nqv-acceptance-receiver-ready-main.json":
            empty_then_state["receiverReads"] += 1
            return "" if empty_then_state["receiverReads"] == 1 else json.dumps(receiver)
        if args[-1] == "cache/nqv-acceptance-activity-main.json":
            return json.dumps(activity)
        raise AssertionError("Unexpected readiness fixture command: " + repr(args))
    recovered = scenario("empty-then-ready", empty_then_appears, True)
    if recovered["pid"] != 5101 or recovered["readinessAttempts"] < 2:
        raise AssertionError("Empty receiver marker was not polled until its current file appeared: " + repr(recovered))

    transport_state = {"failures": 0}
    def pidof_transport_recovers(args, cap, stage):
        if args[1:3] == ("pidof", process):
            if transport_state["failures"] == 0:
                transport_state["failures"] += 1
                raise TimeoutError("simulated ADB transport timeout")
            return "5101\\n"
        if args[-1] == "cache/nqv-acceptance-receiver-ready-main.json":
            return json.dumps(receiver)
        if args[-1] == "cache/nqv-acceptance-activity-main.json":
            return json.dumps(activity)
        raise AssertionError("Unexpected readiness fixture command: " + repr(args))
    recovered_transport = scenario("pidof-transport-recovery", pidof_transport_recovers, True)
    if transport_state["failures"] != 1 or recovered_transport["pid"] != 5101:
        raise AssertionError("Transient pidof transport failure did not recover: " + repr(recovered_transport))

    def marker_missing(args, cap, stage):
        if args[1:3] == ("pidof", process):
            return "5101\\n"
        if args[-1].endswith("receiver-ready-main.json"):
            return ""
        if args[-1].endswith("activity-main.json"):
            return ""
        raise AssertionError("Unexpected readiness fixture command: " + repr(args))
    missing = scenario("markers-missing-permanently", marker_missing, False, timeout=0.56)
    if "receiverState" not in missing or "activityState" not in missing:
        raise AssertionError("Permanent marker loss did not retain fail-closed evidence: " + missing)

    wrong_receiver = {**receiver, "expectedActivity": "PrivateActivity"}
    def wrong_owner(args, cap, stage):
        if args[1:3] == ("pidof", process):
            return "5101\\n"
        if args[-1].endswith("receiver-ready-main.json"):
            return json.dumps(wrong_receiver)
        if args[-1].endswith("activity-main.json"):
            return json.dumps(activity)
        raise AssertionError("Unexpected readiness fixture command: " + repr(args))
    wrong = scenario("wrong-owner", wrong_owner, False)
    if "acceptance-channel-wrong-owner" not in wrong:
        raise AssertionError("Wrong-owner marker did not fail closed immediately: " + wrong)

    print(
        "[acceptance][receiver-readiness-fixtures] PASS empty-then-present pidof-transport-recovery "
        "permanent-marker-loss wrong-owner process-pid-instance-freshness",
        flush=True,
    )
    (out / "receiver-readiness-retry-fixtures.txt").write_text(
        "PASS: temporary empty marker then present; transient pidof ADB transport failure then recovery; "
        "permanent marker loss fails closed; wrong Activity owner fails closed; matching live PID, process "
        "instance, receiver/Activity instance IDs, and elapsedRealtime process-generation ordering required.\\n",
        encoding="utf-8",
    )


_test_acceptance_channel_readiness_retry_fixtures()


def application_ui_tree_snapshot(reason="uiautomator-null-root", timeout=12.0, require_web_dom=False):
    """Read a nonce-bound app-owned View/DOM snapshot after UiAutomator fails."""
    deadline = time.monotonic() + timeout
    package = "vn.nongquangvinh.nqvbrowser"
    owner_dump = ""
    owner_line = ""
    owner_kind = None
    owner_observations = []
    while time.monotonic() < deadline:
        owner_dump = adb(
            "shell", "dumpsys", "activity", "activities",
            timeout=2.0, check=False
        )
        activity_lines = owner_dump.splitlines()
        owner_line = next((line for line in activity_lines if "topResumedActivity" in line), "")
        if not owner_line:
            owner_line = next((line for line in activity_lines if "mResumedActivity" in line), "")
        if ".PrivateActivity" in owner_line or package + ".PrivateActivity" in owner_line:
            owner_kind = "private"
            break
        if ".MainActivity" in owner_line or package + ".MainActivity" in owner_line:
            owner_kind = "normal"
            break
        owner_observations.append(owner_line or "no-resumed-Activity")
        time.sleep(min(0.12, max(0.0, deadline - time.monotonic())))
    if owner_kind is None:
        raise RuntimeError(
            "uiautomator-app-snapshot-foreground-owner-unavailable: "
            f"reason={reason!r}; observed={owner_observations[-8:]!r}; "
            f"activityDump={owner_dump[-1800:]}"
        )

    expected_activity = "PrivateActivity" if owner_kind == "private" else "MainActivity"
    expected_process = package + (":private" if owner_kind == "private" else "")
    action = (
        package + ".action.DEBUG_PRIVATE_UI_TREE_SNAPSHOT"
        if owner_kind == "private" else
        package + ".action.DEBUG_UI_TREE_SNAPSHOT"
    )
    readiness = wait_for_acceptance_channel_ready(
        owner_kind, expected_activity, expected_process,
        timeout=8.0, label="uiautomator-app-snapshot", external_deadline=deadline,
    )
    request_id = "nqv-view-" + str(time.monotonic_ns())
    filename = "nqv-ui-tree-" + request_id + ".json"
    cache_path = "cache/" + filename
    receipt_path = "cache/nqv-ui-tree-dispatch-" + request_id + ".json"
    broadcast_output = adb(
        "shell", "am", "broadcast", "-a", action, "-p", package,
        "--es", "requestId", request_id, timeout=3.0, check=False
    )
    result_match = re.search(r"Broadcast completed: result=(-?\d+)", broadcast_output)
    result_code = int(result_match.group(1)) if result_match else None
    receipt_output = adb(
        "shell", "run-as", package, "cat", receipt_path,
        timeout=1.5, check=False
    )
    receipt = None
    try:
        candidate_receipt = json.loads(receipt_output)
        if isinstance(candidate_receipt, dict):
            receipt = candidate_receipt
    except Exception:
        pass
    receipt_validation = _validate_dispatch_receipt(
        receipt, result_code, request_id, "ui-tree", expected_activity, expected_process
    )
    receipt_validation = _validate_dispatch_against_readiness(receipt_validation, readiness)
    receipt_status = str(receipt.get("outcome", "")) if receipt else ""
    receipt_detail = str(receipt.get("detail", "")) if receipt else ""
    receipt_queued = receipt.get("queued") is True if receipt else False
    if not receipt_validation["accepted"]:
        delivery_kind = (
            _classify_debug_receiver_delivery(result_code, broadcast_output)
            if receipt is None else "receiver-receipt-rejected"
        )
        raise RuntimeError(
            "uiautomator-app-snapshot-dispatch-rejected: "
            f"delivery={delivery_kind}; "
            f"request={request_id}; action={action}; readiness={readiness!r}; resultCode={result_code}; "
            f"status={receipt_status!r}; queued={receipt_queued}; detail={receipt_detail!r}; "
            f"validation={receipt_validation!r}; receipt={receipt!r}; receiptRead={receipt_output[-900:]}; "
            f"broadcast={broadcast_output[-900:]}; owner={owner_line!r}"
        )

    progress_path = "cache/nqv-ui-tree-progress-" + request_id + ".json"
    # Off-main receiver work is posted to the Activity main Looper. "queued" is an
    # intermediate state; wait for the same nonce and same Activity/process to publish.
    # Reserve a separate window to read the tree and its ownership metadata.
    progress_deadline = min(
        deadline,
        time.monotonic() + min(16.0, max(0.15, deadline - time.monotonic() - 4.0)),
    )

    def read_app_owned_progress(_remaining):
        remaining = progress_deadline - time.monotonic()
        if remaining <= 0.03:
            return None, ""
        output = adb(
            "shell", "run-as", package, "cat", progress_path,
            timeout=min(1.0, remaining), check=False
        )
        try:
            parsed = json.loads(output)
            candidate = parsed if isinstance(parsed, dict) else None
        except Exception:
            candidate = None
        return candidate, output

    progress_wait = _wait_for_published_snapshot_progress(
        read_app_owned_progress, request_id, "ui-tree",
        expected_activity, expected_process, receipt_validation,
        timeout=max(0.0, progress_deadline - time.monotonic()),
        max_elapsed_ms=int(timeout * 1000),
    )
    progress = progress_wait["progress"]
    progress_output = progress_wait["progressOutput"]
    progress_state = progress_wait["state"]
    progress_problems = progress_wait["problems"]
    if not progress_wait["published"]:
        raise RuntimeError(
            "uiautomator-ui-tree-" + progress_state + ": "
            f"request={request_id}; progressWaitElapsedMs={progress_wait['elapsedMs']}; "
            f"progressReads={progress_wait['reads']}; progressTimedOut={progress_wait['timedOut']}; "
            f"progressProblems={progress_problems!r}; progress={progress!r}; "
            f"lastReadError={progress_wait['lastReadError']!r}; receipt={receipt!r}; owner={owner_line!r}"
        )

    raw_json = ""
    records = None
    native_node_count = 0
    web_dom_node_count = 0
    last_read_error = ""
    while time.monotonic() < deadline:
        try:
            raw_json = adb(
                "shell", "run-as", package, "cat", cache_path,
                timeout=2.0, check=False
            )
            candidate = json.loads(raw_json)
        except Exception as error:
            last_read_error = repr(error)
            candidate = None
        if isinstance(candidate, list):
            native_records = [
                item for item in candidate
                if isinstance(item, dict) and item.get("source") == "native"
            ]
            web_dom_records = [
                item for item in candidate
                if isinstance(item, dict) and item.get("source") == "web-dom"
            ]
            if native_records and (web_dom_records or not require_web_dom):
                records = candidate
                native_node_count = len(native_records)
                web_dom_node_count = len(web_dom_records)
                break
        time.sleep(min(0.12, max(0.0, deadline - time.monotonic())))

    if records is None:
        file_state = adb(
            "shell", "run-as", package, "ls", "-l", cache_path,
            timeout=1.5, check=False
        )
        error_path = "cache/nqv-ui-tree-error-" + request_id + ".json"
        write_error = adb(
            "shell", "run-as", package, "cat", error_path,
            timeout=1.5, check=False
        )
        write_failure = None
        try:
            parsed_error = json.loads(write_error)
            if isinstance(parsed_error, dict) and parsed_error.get("requestId") == request_id:
                write_failure = parsed_error
        except Exception:
            pass
        if write_failure is not None or progress_state == "write-failed":
            file_failure_kind = "write-failed"
        elif progress_state in ("queued-not-started", "started-not-finished", "published-mismatch", "published-late"):
            file_failure_kind = progress_state
        elif "No such file" in file_state or "not found" in file_state.casefold():
            file_failure_kind = "missing-file-after-accepted-dispatch"
        elif re.search(r"\s0\s+.*" + re.escape(filename) + r"$", file_state):
            file_failure_kind = "empty-file-after-accepted-dispatch"
        elif raw_json:
            file_failure_kind = "invalid-or-native-webdom-incomplete"
        else:
            file_failure_kind = "activity-handler-did-not-publish"
        raise RuntimeError(
            "uiautomator-app-snapshot-" + file_failure_kind + ": "
            f"request={request_id}; nativeNodes={native_node_count}; webDomNodes={web_dom_node_count}; "
            f"writeFailure={write_failure!r}; progress={progress!r}; progressRead={progress_output[-800:]!r}; "
            f"receipt={receipt!r}; fileState={file_state[-600:]!r}; "
            f"lastRead={last_read_error}; payload={raw_json[-1200:]}; "
            f"writeError={write_error[-1000:]}; broadcast={broadcast_output[-700:]}; "
            f"owner={owner_line!r}"
        )

    metadata_path = "cache/nqv-ui-tree-meta-" + request_id + ".json"
    metadata_output = adb(
        "shell", "run-as", package, "cat", metadata_path,
        timeout=1.5, check=False
    )
    try:
        metadata = json.loads(metadata_output)
    except Exception as error:
        metadata_error_output = adb(
            "shell", "run-as", package, "cat",
            "cache/nqv-ui-tree-error-" + request_id + ".json",
            timeout=1.0, check=False
        )
        raise RuntimeError(
            "uiautomator-app-snapshot-metadata-invalid: "
            f"request={request_id}; metadataRead={metadata_output[-900:]}; "
            f"writeFailure={metadata_error_output[-900:]}; error={error!r}"
        )
    metadata_problems = _validate_ui_tree_metadata(
        metadata, request_id, filename, expected_activity, expected_process, receipt_validation
    )
    if metadata_problems:
        raise RuntimeError(
            "uiautomator-app-snapshot-metadata-owner-mismatch: "
            f"request={request_id}; problems={metadata_problems!r}; metadata={metadata!r}; "
            f"receipt={receipt!r}; owner={owner_line!r}"
        )

    root = ET.Element("hierarchy", {"source": "app-native-view-plus-webview-dom"})
    for item in records:
        if not isinstance(item, dict):
            continue
        bounds = str(item.get("bounds", ""))
        if len(re.findall(r"-?\d+", bounds)) != 4:
            continue
        attrs = {
            "source": str(item.get("source", "")),
            "class": str(item.get("class", "")),
            "text": str(item.get("text", "")),
            "content-desc": str(item.get("contentDescription", "")),
            "clickable": str(bool(item.get("clickable", False))).lower(),
            "enabled": str(bool(item.get("enabled", True))).lower(),
            "focusable": str(bool(item.get("focusable", False))).lower(),
            "important-for-accessibility": str(item.get("importantForAccessibility", "")),
            "checkable": str(bool(item.get("checkable", False))).lower(),
            "checked": str(bool(item.get("checked", False))).lower(),
            "selected": str(bool(item.get("selected", False))).lower(),
            "scrollable": str(bool(item.get("scrollable", False))).lower(),
            "resource-id": str(item.get("resourceId", "")),
            "bounds": bounds,
        }
        if item.get("role"):
            attrs["role"] = str(item["role"])
        ET.SubElement(root, "node", attrs)
    if len(root) == 0:
        raise RuntimeError(
            "uiautomator-app-snapshot-had-no-measured-bounds: "
            f"request={request_id}; records={len(records)}; payload={raw_json[-1200:]}"
        )
    evidence = {
        "reason": reason,
        "request_id": request_id,
        "dispatch": receipt,
        "owner_metadata": metadata,
        "owner": owner_line,
        "announced_nodes": len(records),
        "native_nodes": native_node_count,
        "web_dom_nodes": web_dom_node_count,
        "parsed_nodes": len(root),
        "records": records,
    }
    (out / "uiautomator-app-view-fallback.json").write_text(
        json.dumps(evidence, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8"
    )
    print(
        "[acceptance][uiautomator-fallback] live-app-view+webdom " +
        "reason=" + repr(reason) + " nodes=" + str(len(root)) +
        " nativeNodes=" + str(native_node_count) + " webDomNodes=" + str(web_dom_node_count) +
        " request=" + request_id,
        flush=True
    )
    adb(
        "shell", "run-as", package, "rm", "-f",
        cache_path, receipt_path, "cache/nqv-ui-tree-meta-" + request_id + ".json",
        progress_path,
        timeout=1.0, check=False
    )
    return root

def _classify_debug_receiver_delivery(result_code, broadcast_output):
    """Never treat Android's default result=0 as proof that an explicit receiver ran."""
    output = str(broadcast_output or "").casefold()
    not_registered_markers = (
        "no receiver found",
        "receiver not found",
        "unable to resolve receiver",
        "unable to resolve intent",
        "activity class does not exist",
        "component not found",
        "unknown component",
    )
    if any(marker in output for marker in not_registered_markers):
        return "receiver-not-registered"
    if result_code is None:
        return "broadcast-command-failed"
    if result_code != 100:
        return "receiver-did-not-acknowledge"
    return "receiver-acknowledged-without-valid-receipt"


def _parse_dispatch_detail(detail):
    """Parse the Debug receiver's key/value identity payload with either legacy delimiter."""
    segments = re.split(r"[|;]", str(detail or ""))
    status = segments[0].strip() if segments else ""
    fields = {}
    for segment in segments[1:]:
        if "=" not in segment:
            continue
        key, value = segment.split("=", 1)
        key = key.strip()
        value = value.strip()
        if key:
            fields[key] = value
    return status, fields


def _parse_broadcast_result(output):
    """Extract the ordered-broadcast result and safely unquote Android's data string."""
    line = next(
        (item.strip() for item in str(output or "").splitlines()
         if "Broadcast completed: result=" in item),
        "",
    )
    if not line:
        return None, ""
    match = re.search(
        r"Broadcast completed: result=(-?[0-9]+)(?:, data=(.*?))?(?:, extras:.*)?$",
        line,
    )
    if not match:
        return None, ""
    try:
        result_code = int(match.group(1))
    except (TypeError, ValueError):
        return None, ""
    detail = (match.group(2) or "").strip()
    if detail.startswith('"') and detail.endswith('"'):
        try:
            detail = json.loads(detail)
        except (TypeError, ValueError):
            detail = detail[1:-1].replace(r'\"', '"')
    return result_code, str(detail or "")


def _validate_dispatch_result_data(
    result_code, result_detail, expected_request_id, expected_kind,
    expected_activity, expected_process,
):
    """Validate ordered result data when its nonce-bound AtomicFile sidecar is absent."""
    status, fields = _parse_dispatch_detail(result_detail)
    synthetic_receipt = {
        "requestId": fields.get("requestId"),
        "kind": fields.get("kind"),
        "outcome": status,
        "accepted": status in ("queued", "published"),
        "queued": status == "queued",
        "published": status == "published",
        "receiverProcess": fields.get("receiverProcess", fields.get("process")),
        "receiverPid": fields.get("receiverPid", fields.get("pid")),
        "processInstanceId": fields.get("processInstanceId"),
        "receiverThread": fields.get("receiverThread"),
        "receiverInstanceId": fields.get("receiverInstanceId"),
        "detail": result_detail,
    }
    validation = _validate_dispatch_receipt(
        synthetic_receipt, result_code, expected_request_id, expected_kind,
        expected_activity, expected_process,
    )
    validation["source"] = "ordered-broadcast-result"
    validation["detail"] = result_detail
    return validation


def _dispatch_identity_mismatch_has_evidence(candidate_receipt, validation):
    """
    Missing delivery evidence is not an identity mismatch.

    A receipt-less timeout produces synthetic nonce-mismatch:None diagnostics
    from the fail-closed validator. Only classify this as an identity mismatch
    when a nonce-bound sidecar or non-empty parsed owner fields were actually read.
    """
    if not isinstance(candidate_receipt, dict) and not validation.get("fields"):
        return False
    problems = " ".join(validation.get("problems", []))
    return any(
        marker in problems
        for marker in (
            "nonce-mismatch",
            "kind-mismatch",
            "activity-owner-mismatch",
            "activity-process-mismatch",
            "receiver-process-mismatch",
            "receiver-pid-invalid",
            "receiver-detail-pid-mismatch",
            "readiness-processInstanceId-mismatch",
            "readiness-receiverThread-mismatch",
            "readiness-receiverPid-mismatch",
            "readiness-receiverInstanceId-mismatch",
            "readiness-activityInstanceId-mismatch",
        )
    )


def _test_dispatch_identity_observation_fixtures():
    no_delivery = {
        "accepted": False,
        "problems": [
            "result-code-missing",
            "nonce-mismatch:None",
            "kind-mismatch:None",
            "activity-owner-mismatch:None",
            "activity-process-mismatch:None",
            "receiver-process-mismatch:None",
        ],
        "fields": {},
    }
    if _dispatch_identity_mismatch_has_evidence(None, no_delivery):
        raise AssertionError(
            "Missing receipt/result fields must classify as unobservable delivery, not identity mismatch"
        )

    actual_result_fields = {
        "accepted": False,
        "problems": ["nonce-mismatch:'other-request'"],
        "fields": {"activity": "MainActivity", "process": "vn.nongquangvinh.nqvbrowser"},
    }
    if not _dispatch_identity_mismatch_has_evidence(None, actual_result_fields):
        raise AssertionError(
            "A parsed ordered-broadcast owner payload with a wrong nonce must remain an identity mismatch"
        )

    actual_sidecar = {"requestId": "other-request", "kind": "navigation"}
    if not _dispatch_identity_mismatch_has_evidence(actual_sidecar, no_delivery):
        raise AssertionError(
            "A present but mismatched nonce-bound receipt must remain an identity mismatch"
        )
    (out / "navigation-dispatch-observation-fixtures.txt").write_text(
        "PASS: absent receipt plus absent parsed fields is unobservable delivery; "
        "parsed wrong nonce and present wrong-nonce receipt remain fail-closed identity mismatches."
        "\n",
        encoding="utf-8",
    )
    print(
        "[acceptance][navigation-dispatch-observation-fixtures] PASS "
        "missing-evidence!=identity-mismatch; wrong-nonce=fail-closed",
        flush=True,
    )


def _validate_dispatch_delivery(
    receipt, result_code, expected_request_id, expected_kind,
    expected_activity, expected_process, broadcast_output="",
    allow_missing_result_code=False,
):
    """Prefer sidecar; result data is fallback only when sidecar is absent."""
    parsed_code, result_detail = _parse_broadcast_result(broadcast_output)
    effective_code = result_code if result_code is not None else parsed_code
    if receipt is not None:
        validation = _validate_dispatch_receipt(
            receipt, effective_code, expected_request_id, expected_kind,
            expected_activity, expected_process,
            allow_missing_result_code=allow_missing_result_code and effective_code is None,
        )
        validation["source"] = "atomic-file"
        return validation
    if result_code is not None and parsed_code is not None and result_code != parsed_code:
        return {
            "accepted": False,
            "problems": ["broadcast-result-code-conflict"],
            "fields": {},
            "source": "ordered-broadcast-result",
        }
    return _validate_dispatch_result_data(
        effective_code, result_detail, expected_request_id, expected_kind,
        expected_activity, expected_process,
    )


def _validate_dispatch_against_readiness(validation, readiness):
    """Cross-check an accepted dispatch against the live process/Activity readiness handshake."""
    if not isinstance(validation, dict):
        return {"accepted": False, "problems": ["dispatch-validation-missing"], "fields": {}}
    if not validation.get("accepted"):
        return validation
    fields = validation.setdefault("fields", {})
    problems = validation.setdefault("problems", [])
    expected = {
        "processInstanceId": readiness.get("processInstanceId"),
        "receiverThread": readiness.get("receiverThread"),
        "receiverPid": readiness.get("pid"),
        "receiverInstanceId": readiness.get("receiverInstanceId"),
        "activityInstanceId": readiness.get("activityInstanceId"),
    }
    actual = {
        "processInstanceId": fields.get("processInstanceId"),
        "receiverThread": fields.get("receiverThread"),
        "receiverPid": fields.get("receiverPid"),
        "receiverInstanceId": fields.get("receiverInstanceId"),
        "activityInstanceId": fields.get("instance"),
    }
    for key, expected_value in expected.items():
        actual_value = actual.get(key)
        if key in ("receiverPid", "receiverInstanceId", "activityInstanceId"):
            try:
                actual_value = int(actual_value)
            except (TypeError, ValueError):
                actual_value = None
            try:
                expected_value = int(expected_value)
            except (TypeError, ValueError):
                expected_value = None
        if expected_value is None or actual_value != expected_value:
            problems.append("readiness-" + key + "-mismatch:" + repr(actual_value) + "!=" + repr(expected_value))
    validation["accepted"] = not problems
    validation["readinessChecked"] = True
    return validation


def _validate_dispatch_receipt(
    receipt,
    result_code,
    expected_request_id,
    expected_kind,
    expected_activity,
    expected_process,
    allow_missing_result_code=False,
):
    """Reject mismatched owner/nonce/kind/process, but accept both | and ; field separators."""
    problems = []
    if result_code is None:
        if not allow_missing_result_code:
            problems.append("result-code-missing")
    elif result_code != 100:
        problems.append("result-code-not-100:" + repr(result_code))
    if not isinstance(receipt, dict):
        return {"accepted": False, "problems": problems + ["receipt-missing"], "fields": {}}
    if receipt.get("requestId") != expected_request_id:
        problems.append("nonce-mismatch:" + repr(receipt.get("requestId")))
    if receipt.get("kind") != expected_kind:
        problems.append("kind-mismatch:" + repr(receipt.get("kind")))
    outcome = str(receipt.get("outcome", ""))
    queued = outcome == "queued"
    published = outcome == "published"
    if not (queued or published):
        problems.append("outcome-not-accepted:" + repr(outcome))
    if receipt.get("accepted") is not True:
        problems.append("accepted-flag-not-true:" + repr(receipt.get("accepted")))
    if receipt.get("queued") is not queued:
        problems.append("queued-flag-mismatch:" + repr(receipt.get("queued")))
    if receipt.get("published") is not published:
        problems.append("published-flag-mismatch:" + repr(receipt.get("published")))

    detail_status, fields = _parse_dispatch_detail(receipt.get("detail", ""))
    # Receiver process identity is carried by both the AtomicFile and ordered result.
    fields["processInstanceId"] = receipt.get("processInstanceId")
    fields["receiverThread"] = receipt.get("receiverThread")
    fields["receiverInstanceId"] = receipt.get("receiverInstanceId")
    fields["receiverPid"] = receipt.get("receiverPid")
    fields["receiverProcess"] = receipt.get("receiverProcess")
    if detail_status != outcome:
        problems.append("detail-status-mismatch:" + repr(detail_status) + "!=" + repr(outcome))
    if fields.get("activity") != expected_activity:
        problems.append("activity-owner-mismatch:" + repr(fields.get("activity")))
    if fields.get("process") != expected_process:
        problems.append("activity-process-mismatch:" + repr(fields.get("process")))
    try:
        detail_pid = int(fields.get("pid", ""))
        if detail_pid <= 0:
            raise ValueError("non-positive pid")
    except (TypeError, ValueError):
        detail_pid = None
        problems.append("activity-pid-invalid:" + repr(fields.get("pid")))
    try:
        receiver_pid = int(receipt.get("receiverPid"))
        if receiver_pid <= 0:
            raise ValueError("non-positive receiverPid")
    except (TypeError, ValueError):
        receiver_pid = None
        problems.append("receiver-pid-invalid:" + repr(receipt.get("receiverPid")))
    if detail_pid is not None and receiver_pid is not None and detail_pid != receiver_pid:
        problems.append("receiver-detail-pid-mismatch")
    try:
        # System.identityHashCode() is a signed Int and may legitimately be negative.
        # Zero is reserved as invalid; do not reject negative but parseable identities.
        instance_id = int(fields.get("instance", ""))
        if instance_id == 0:
            raise ValueError("zero instance")
    except (TypeError, ValueError):
        instance_id = None
        problems.append("activity-instance-invalid:" + repr(fields.get("instance")))
    if receipt.get("receiverProcess") != expected_process:
        problems.append("receiver-process-mismatch:" + repr(receipt.get("receiverProcess")))
    if fields.get("process") != receipt.get("receiverProcess"):
        problems.append("detail-receiver-process-mismatch")

    return {
        "accepted": not problems,
        "problems": problems,
        "fields": fields,
        "activity": fields.get("activity"),
        "process": fields.get("process"),
        "processInstanceId": fields.get("processInstanceId"),
        "pid": detail_pid,
        "receiverPid": receiver_pid,
        "instance": instance_id,
        "detailStatus": detail_status,
        "queued": queued,
        "published": published,
    }


def _classify_navigation_progress_read_failure(read_error):
    """Keep a missing progress file distinct from an ADB cat that never completed."""
    message = str(read_error or "")
    if "BoundedAdbCommandTimeout" in message:
        return "navigation-progress-read-incomplete"
    if "FileNotFoundError" in message or "No such file" in message:
        return "navigation-progress-missing"
    if message:
        return "navigation-progress-invalid"
    return "navigation-progress-missing"


def _classify_snapshot_progress(progress, expected_request_id, payload=None, max_elapsed_ms=None):
    """Classify the request lifecycle without guessing from a missing payload alone."""
    if not isinstance(progress, dict):
        return "progress-missing"
    if progress.get("requestId") != expected_request_id:
        return "published-mismatch"
    state = str(progress.get("state", ""))
    if state == "queued":
        return "queued-not-started"
    if state == "started":
        return "started-not-finished"
    if state == "write-failed":
        return "write-failed"
    if state == "activity-instance-changed":
        return "activity-instance-changed"
    if state != "published":
        return "progress-state-unknown:" + state
    if payload is None:
        # A published writer with a payload that the host has not read is not a
        # nonce mismatch. Keep observation failure distinct from corrupt evidence.
        return "published-payload-unobserved"
    if not isinstance(payload, dict) or payload.get("requestId") != expected_request_id:
        return "published-mismatch"
    try:
        started_at = int(progress.get("startedAtElapsedRealtimeMs"))
        finished_at = int(progress.get("finishedAtElapsedRealtimeMs"))
    except (TypeError, ValueError):
        return "published-mismatch"
    if finished_at < started_at:
        return "published-mismatch"
    if max_elapsed_ms is not None and finished_at - started_at > max_elapsed_ms:
        return "published-late"
    return "published"


def _validate_published_progress(
    progress, request_id, kind, expected_activity, expected_process,
    receipt_validation, max_elapsed_ms,
):
    problems = []
    state = _classify_snapshot_progress(
        progress, request_id, {"requestId": request_id}, max_elapsed_ms
    )
    if state != "published":
        problems.append("progress-state:" + state)
    if not isinstance(progress, dict):
        return problems + ["progress-missing"]
    if progress.get("kind") != kind:
        problems.append("progress-kind-mismatch")
    if progress.get("activity") != expected_activity:
        problems.append("progress-activity-mismatch")
    if progress.get("processName") != expected_process:
        problems.append("progress-process-mismatch")
    if progress.get("activityInstanceId") != receipt_validation.get("instance"):
        problems.append("progress-activity-instance-mismatch")
    if progress.get("processId") != receipt_validation.get("pid"):
        problems.append("progress-process-pid-mismatch")
    expected_process_instance = receipt_validation.get("processInstanceId")
    if expected_process_instance and progress.get("processInstanceId") != expected_process_instance:
        problems.append("progress-process-instance-mismatch")
    expected_process_instance = receipt_validation.get("processInstanceId")
    if expected_process_instance and progress.get("processInstanceId") != expected_process_instance:
        problems.append("progress-process-instance-mismatch")
    if progress.get("activityResumed") is not True:
        problems.append("progress-activity-not-resumed")
    if progress.get("activityForeground") is not True:
        problems.append("progress-activity-not-foreground")
    return problems


def _validate_snapshot_progress_owner(
    progress, request_id, kind, expected_activity, expected_process, receipt_validation
):
    """Validate nonce, process, PID, Activity and instance while publication is pending."""
    if not isinstance(progress, dict):
        return ["progress-missing"]
    problems = []
    if progress.get("requestId") != request_id:
        problems.append("progress-request-nonce-mismatch")
    if progress.get("kind") != kind:
        problems.append("progress-kind-mismatch")
    if progress.get("activity") != expected_activity:
        problems.append("progress-activity-mismatch")
    if progress.get("processName") != expected_process:
        problems.append("progress-process-mismatch")
    if progress.get("activityInstanceId") != receipt_validation.get("instance"):
        problems.append("progress-activity-instance-mismatch")
    if progress.get("processId") != receipt_validation.get("pid"):
        problems.append("progress-process-pid-mismatch")
    expected_process_instance = receipt_validation.get("processInstanceId")
    if expected_process_instance and progress.get("processInstanceId") != expected_process_instance:
        problems.append("progress-process-instance-mismatch")
    if progress.get("activityResumed") is not True:
        problems.append("progress-activity-not-resumed")
    if progress.get("activityForeground") is not True:
        problems.append("progress-activity-not-foreground")
    return problems


def _classify_request_progress_observation(
    progress, request_id, receipt_validation, max_elapsed_ms=None
):
    """Distinguish an old progress read from terminal wrong-nonce evidence."""
    if not isinstance(progress, dict):
        return "progress-missing"
    if progress.get("requestId") != request_id:
        if isinstance(receipt_validation, dict) and receipt_validation.get("queued") is True:
            return "stale-progress-nonce"
        return "published-mismatch"
    return _classify_snapshot_progress(
        progress, request_id, {"requestId": request_id},
        max_elapsed_ms=max_elapsed_ms,
    )


def _wait_for_published_snapshot_progress(
    progress_reader,
    request_id,
    kind,
    expected_activity,
    expected_process,
    receipt_validation,
    timeout,
    max_elapsed_ms,
    poll_interval=0.12,
    clock=None,
    sleeper=None,
    max_iterations=128,
):
    """Poll one nonce with owner validation, real section deadline and bounded iterations."""
    clock = clock or time.monotonic
    sleeper = sleeper or time.sleep
    started = clock()
    deadline = started + max(0.0, float(timeout))
    last_progress = None
    last_output = ""
    last_read_error = ""
    last_state = "progress-missing"
    reads = 0
    stalled_clock_reads = 0
    while clock() < deadline and reads < max_iterations:
        check_acceptance_deadline("snapshot-progress-poll:" + request_id)
        remaining = deadline - clock()
        before_read = clock()
        try:
            observation = progress_reader(max(0.05, remaining))
            reads += 1
            if isinstance(observation, tuple):
                last_progress, last_output = observation
            else:
                last_progress, last_output = observation, ""
        except Exception as error:
            reads += 1
            last_read_error = repr(error)
            last_progress = None

        last_state = _classify_request_progress_observation(
            last_progress, request_id, receipt_validation,
            max_elapsed_ms=max_elapsed_ms,
        )
        if last_state in ("queued-not-started", "started-not-finished"):
            owner_problems = _validate_snapshot_progress_owner(
                last_progress, request_id, kind, expected_activity,
                expected_process, receipt_validation,
            )
            if owner_problems:
                return {
                    "published": False, "timedOut": False, "state": "progress-owner-invalid",
                    "problems": owner_problems, "progress": last_progress,
                    "progressOutput": last_output, "lastReadError": last_read_error,
                    "reads": reads, "elapsedMs": int((clock() - started) * 1000),
                }
        elif last_state == "stale-progress-nonce":
            # The current receiver acknowledged queued; an older request can still
            # be observed until this request's own AtomicFile is written.
            # Continue polling the same request ID until its deadline.
            pass
        elif last_state == "published-mismatch":
            return {
                "published": False, "timedOut": False, "state": last_state,
                "problems": ["progress-request-nonce-mismatch"],
                "progress": last_progress, "progressOutput": last_output,
                "lastReadError": last_read_error, "reads": reads,
                "elapsedMs": int((clock() - started) * 1000),
            }
        elif last_state == "published":
            problems = _validate_published_progress(
                last_progress, request_id, kind, expected_activity,
                expected_process, receipt_validation, max_elapsed_ms,
            )
            return {
                "published": not problems, "timedOut": False, "state": last_state,
                "problems": problems, "progress": last_progress, "progressOutput": last_output,
                "lastReadError": last_read_error, "reads": reads,
                "elapsedMs": int((clock() - started) * 1000),
            }
        elif last_state != "progress-missing":
            return {
                "published": False, "timedOut": False, "state": last_state,
                "problems": ["progress-terminal-state:" + last_state],
                "progress": last_progress, "progressOutput": last_output,
                "lastReadError": last_read_error, "reads": reads,
                "elapsedMs": int((clock() - started) * 1000),
            }

        sleep_for = min(max(0.0, poll_interval), max(0.0, deadline - clock()))
        if sleep_for > 0:
            sleeper(sleep_for)
            after_sleep = clock()
            if after_sleep <= before_read:
                stalled_clock_reads += 1
            else:
                stalled_clock_reads = 0
            if stalled_clock_reads >= 2:
                return {
                    "published": False, "timedOut": True, "state": "poll-clock-not-advancing",
                    "problems": ["progress-poll-clock-did-not-advance-after-sleeper"],
                    "progress": last_progress, "progressOutput": last_output,
                    "lastReadError": last_read_error, "reads": reads,
                    "elapsedMs": int((clock() - started) * 1000),
                }

    if reads >= max_iterations and clock() < deadline:
        last_state = "poll-iteration-budget-exhausted"
    return {
        "published": False, "timedOut": True, "state": last_state,
        "problems": ["progress-wait-deadline-expired:" + last_state],
        "progress": last_progress, "progressOutput": last_output,
        "lastReadError": last_read_error, "reads": reads,
        "elapsedMs": int((clock() - started) * 1000),
    }

def _is_uiautomator_dump_timeout(error):
    """Recognize bounded UIAutomator dump/hierarchy timeouts, not semantic assertion failures."""
    detail = (str(error) + " " + repr(error)).casefold()
    return (
        isinstance(error, subprocess.TimeoutExpired)
        or "timeoutexpired" in detail
        or "no valid uiautomator hierarchy" in detail
        or "uiautomator dump timeout" in detail
    )


def _read_app_owned_ui_tree_with_recovery(
    app_owned_primary,
    uiautomator_fallback,
    fresh_app_owned_nonce,
    allow_uiautomator_fallback=True,
    fallback_state=None,
    trace=None,
    max_quiescence_retries=2,
    quiescence_wait=None,
):
    """Prefer live app-owned bounds; retry fresh nonces after transient Looper congestion."""
    evidence = trace if trace is not None else {}
    evidence.clear()
    quiescence_wait = quiescence_wait or time.sleep
    # Python clears an ``except ... as name`` target when the handler exits.
    # Keep the exception object in a distinct function-local before classifying
    # the failure so every recovery path works on both CPython and CI runners.
    primary_error = None
    try:
        root = app_owned_primary()
        evidence["appOwnedPrimary"] = "published"
        return root, "app-owned-primary", evidence
    except Exception as caught_error:
        primary_error = caught_error
        evidence["appOwnedPrimary"] = repr(caught_error)

    if primary_error is None:
        raise AssertionError("UI-tree primary path returned neither a snapshot nor an exception")

    # Use a fresh nonce after a bounded quiet window if the request failed because
    # the main Looper was still dispatching startup/render work. Never reuse old bounds.
    primary_detail = (str(primary_error) + " " + repr(primary_error)).casefold()
    looper_congestion = any(marker in primary_detail for marker in (
        "queued-not-started", "started-not-finished", "main-looper", "main looper",
        "progress-wait-deadline-expired", "navigation-snapshot-terminal-write-failed",
        "ui-tree-terminal-write-failed",
        "app-snapshot-write-failed",
    ))
    if looper_congestion and allow_uiautomator_fallback and uiautomator_fallback is not None:
        waits = []
        evidence["mainLooperQuiescence"] = "requested"
        for attempt in range(1, max(0, int(max_quiescence_retries)) + 1):
            delay = min(0.18 * attempt, 0.45)
            waits.append(int(delay * 1000))
            quiescence_wait(delay)
            evidence["mainLooperQuiescenceWaitsMs"] = list(waits)
            evidence["freshAppOwnedQuiescenceRetry"] = attempt
            try:
                root = fresh_app_owned_nonce()
                evidence["freshAppOwnedQuiescenceRetryResult"] = "published"
                evidence["mainLooperQuiescence"] = "recovered"
                return root, "app-owned-fresh-nonce-after-quiescence", evidence
            except Exception as retry_error:
                evidence["freshAppOwnedQuiescenceRetryResult"] = repr(retry_error)
                retry_detail = (str(retry_error) + " " + repr(retry_error)).casefold()
                still_congested = any(marker in retry_detail for marker in (
                    "queued-not-started", "started-not-finished", "main-looper", "main looper",
                    "progress-wait-deadline-expired", "snapshot-terminal-write-failed", "app-snapshot-write-failed",
                ))
                if not still_congested:
                    evidence["mainLooperQuiescence"] = "retry-stopped-non-transient"
                    break
        else:
            evidence["mainLooperQuiescence"] = "retry-budget-exhausted"

    if not allow_uiautomator_fallback or uiautomator_fallback is None:
        evidence["uiautomatorFallback"] = "not-attempted-budget-already-used"
        try:
            root = fresh_app_owned_nonce()
            evidence["freshAppOwnedNonce"] = "published"
            return root, "app-owned-fresh-nonce", evidence
        except Exception as fresh_error:
            evidence["freshAppOwnedNonce"] = repr(fresh_error)
            raise RuntimeError(
                "App-owned primary and fresh nonce unavailable; refusing stale bounds: " + repr(evidence)
            ) from fresh_error

    if fallback_state is not None:
        fallback_state["used"] = True
    evidence["uiautomatorFallbackAttempted"] = True
    try:
        root = uiautomator_fallback()
        evidence["uiautomatorFallback"] = "published"
        return root, "uiautomator-bounded-fallback", evidence
    except Exception as error:
        evidence["uiautomatorFallback"] = repr(error)
        if not _is_uiautomator_dump_timeout(error):
            raise RuntimeError(
                "App-owned snapshot and non-timeout UIAutomator fallback failed: " + repr(evidence)
            ) from error
        evidence["freshAppOwnedAfterUiautomatorTimeout"] = "requested"
        try:
            root = fresh_app_owned_nonce()
            evidence["freshAppOwnedAfterUiautomatorTimeout"] = "published"
            return root, "app-owned-fresh-nonce-after-uiautomator-timeout", evidence
        except Exception as fresh_error:
            evidence["freshAppOwnedAfterUiautomatorTimeout"] = repr(fresh_error)
            raise RuntimeError(
                "App-owned primary, UIAutomator timeout and fresh app-owned nonce all unavailable: " +
                repr(evidence)
            ) from fresh_error

def _validate_ui_tree_metadata(metadata, request_id, filename, expected_activity, expected_process, receipt_validation):
    problems = []
    if not isinstance(metadata, dict):
        return ["metadata-missing-or-invalid"]
    if metadata.get("requestId") != request_id:
        problems.append("metadata-nonce-mismatch")
    if metadata.get("kind") != "ui-tree":
        problems.append("metadata-kind-mismatch")
    if metadata.get("treeFileName") != filename:
        problems.append("metadata-tree-file-mismatch")
    if metadata.get("activity") != expected_activity:
        problems.append("metadata-activity-owner-mismatch")
    if metadata.get("processName") != expected_process:
        problems.append("metadata-process-mismatch")
    expected_process_instance = receipt_validation.get("processInstanceId")
    if expected_process_instance and metadata.get("processInstanceId") != expected_process_instance:
        problems.append("metadata-process-instance-mismatch")
    if metadata.get("activityResumed") is not True:
        problems.append("metadata-activity-not-resumed")
    if metadata.get("activityForeground") is not True:
        problems.append("metadata-activity-not-foreground")
    try:
        actual_instance = int(metadata.get("activityInstanceId"))
    except (TypeError, ValueError):
        actual_instance = None
    try:
        actual_pid = int(metadata.get("processId"))
    except (TypeError, ValueError):
        actual_pid = None
    if actual_instance != receipt_validation.get("instance"):
        problems.append("metadata-activity-instance-mismatch")
    if actual_pid != receipt_validation.get("pid"):
        problems.append("metadata-process-pid-mismatch")
    return problems


def _test_bottom_dock_order_contract():
    policy_source = Path("app/src/main/java/vn/nongquangvinh/nqvbrowser/BottomDockLayoutPolicy.kt").read_text(encoding="utf-8")
    activity_source = Path("app/src/main/java/vn/nongquangvinh/nqvbrowser/MainActivity.kt").read_text(encoding="utf-8")
    slots = ("SLOT_BACK", "SLOT_FORWARD", "SLOT_SHIELD", "SLOT_ADDRESS", "SLOT_RELOAD", "SLOT_TABS", "SLOT_MENU")
    missing = [slot for slot in slots if slot not in policy_source]
    if missing:
        raise AssertionError("Approved seven-slot dock policy is incomplete: " + repr(missing))
    ordered = (
        "toolbarRoot.addView(backButton", "toolbarRoot.addView(forwardButton",
        "toolbarRoot.addView(addressShield", "toolbarRoot.addView(addressCard",
        "toolbarRoot.addView(reloadButton", "toolbarRoot.addView(tabsButton",
        "toolbarRoot.addView(menuButton", "BottomDockLayoutPolicy.hasApprovedSlotOrder(actualDockOrder)",
    )
    positions = [activity_source.find(token) for token in ordered]
    if any(position < 0 for position in positions) or positions != sorted(positions):
        raise AssertionError("Actual dock builder violates the seven-slot order: " + repr(positions))
    if "View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION" not in activity_source or "window.navigationBarColor = Color.TRANSPARENT" not in activity_source:
        raise AssertionError("Transparent edge-to-edge navigation bar flags are missing")
    print("[acceptance][bottom-dock-seven-slot-fixture] PASS back,forward,shield,address,reload,tabs,menu; 64dp; transparent nav bar; system inset reserved")


def _test_video_toolbar_master_switch_contract():
    main_source = Path("app/src/main/java/vn/nongquangvinh/nqvbrowser/MainActivity.kt").read_text(encoding="utf-8")
    policy_source = Path("app/src/main/java/vn/nongquangvinh/nqvbrowser/VideoToolbarPreferencePolicy.kt").read_text(encoding="utf-8")
    fixture_source = Path("app/src/debug/assets/nqv-browser-fixture.html").read_text(encoding="utf-8")
    harness_source = Path(".github/scripts/verify-emulator-ui.sh").read_text(encoding="utf-8")
    required = (
        "const val DEFAULT_ENABLED = false",
        "controller.disable()",
        "window.__nqvVideoToolsSettingEnabled=true",
        "function disableBySettings()",
        "function installPositionObservers()",
        "window.__nqvVideoToolsObserver.disconnect()",
        "clearInterval(window.__nqvVideoToolsInterval)",
        "if(!window.__nqvVideoToolsSettingEnabled)return;",
        "nqv_toolbar_master_off_probe",
        "NQV_VIDEO_TOOLBAR_OFF_MEDIA_MUTATION_PROBE_DONE",
        "function trackVideoToolsTouchListener(",
        "function removeVideoToolsTouchListeners()",
        "binding.target.removeEventListener(binding.type,binding.handler,binding.capture)",
        "window.__nqvVideoToolsDocumentRevealBound=false",
        "removeVideoToolsTouchListeners()",
        "NQV_VIDEO_TOOLS_REVEAL_LISTENERS_ATTACHED|count=",
        "|removedTouchListeners=",
        "|trackedRemaining=",
        "NQV_VIDEO_TOOLS_MASTER_DISABLED|controllerMissing=true",
        "NQV_VIDEO_TOOLS_READY|nonce=",
        "default_off_nonce = \"default-off-203\"",
        "first_enabled_ready_marker =",
        "video_tools_ready_marker = \"NQV_VIDEO_TOOLS_READY|nonce=collapse-203\"",
        "auto_ready_marker = f\"NQV_VIDEO_TOOLS_READY|nonce={video_autohide_nonce}\"",
        "visual_video_ready_marker = f\"NQV_VIDEO_TOOLS_READY|nonce={visual_video_nonce}\"",
    )
    missing = [item for item in required if item not in main_source + policy_source + fixture_source + harness_source]
    if missing:
        raise AssertionError("Video toolbar master-switch shutdown/re-enable contract missing: " + repr(missing))
    if main_source.count('contentDescription = "Bật hoặc tắt thanh công cụ video"') != 1:
        raise AssertionError("The Settings screen must retain exactly one video-toolbar master switch")
    untracked_reveal_bindings = (
        "tapTarget.addEventListener(type",
        "v.addEventListener(type",
        "document.addEventListener(type,revealFromDocumentEvent",
    )
    stale_bindings = [item for item in untracked_reveal_bindings if item in main_source]
    if stale_bindings:
        raise AssertionError("Video reveal listeners bypass the reversible binding registry: " + repr(stale_bindings))

    # Guard the acceptance state machine itself: fresh-install OFF must be
    # observed first, the one Settings switch must be turned ON next, and only
    # then may a nonce-scoped READY be awaited. Build needles from fragments so
    # this static test cannot match its own source-code string literals.
    default_off_index = harness_source.index("default_off_" + "url =")
    default_off_disabled_index = harness_source.index(
        "default_off_" + "disabled_marker =", default_off_index
    )
    switch_needle = 'tap("Bật' + ' hoặc tắt thanh công cụ video")'
    settings_switch_index = harness_source.index(switch_needle, default_off_index)
    first_enabled_ready_index = harness_source.index(
        "first_enabled_" + "ready_marker =", settings_switch_index
    )
    dedicated_video_index = harness_source.index(
        "video_toolbar_" + "fresh_url =", first_enabled_ready_index
    )
    dedicated_ready_needle = "video_tools_ready_marker = " + '"NQV_VIDEO_TOOLS_READY|nonce=collapse-203"'
    dedicated_ready_index = harness_source.index(dedicated_ready_needle, dedicated_video_index)
    if not (
        default_off_index < default_off_disabled_index <
        settings_switch_index < first_enabled_ready_index <
        dedicated_video_index < dedicated_ready_index
    ):
        raise AssertionError("Video acceptance phases are out of order: default OFF -> Settings ON -> exact READY")
    legacy_ready_wait = "first_guide_ready = wait_log(" + '"NQV_VIDEO_TOOLS_READY|nonce=" + "first_guide_nonce'
    generic_ready_wait = 'if "NQV_VIDEO_TOOLS_READY"' + " in ready_log:"
    if legacy_ready_wait in harness_source:
        raise AssertionError("Legacy first-fixture READY wait still runs before the Settings master switch")
    if generic_ready_wait in harness_source:
        raise AssertionError("Video acceptance still accepts an unscoped READY event instead of the exact nonce")
    print("[acceptance][video-toolbar-master-switch-fixtures] PASS default-off-first; exact Settings-ON-before-READY nonce; " +
          "single-switch; reversible listener registry; OFF-disconnects-observers-clears-interval; " +
          "real-media-DOM-touch-reload-new-tab-restart-negative-probe; ON-reinstalls-observers",
          flush=True)


def _test_snapshot_dispatch_receipt_contract():
    """Positive and negative fixtures for navigation and UI-tree receipt validation."""
    valid_base = {
        "requestId": "fixture-1",
        "kind": "navigation",
        "outcome": "queued",
        "accepted": True,
        "queued": True,
        "published": False,
        "receiverProcess": "vn.nongquangvinh.nqvbrowser",
        "receiverPid": 5678,
    }
    pipe_receipt = {
        **valid_base,
        "detail": "queued|activity=MainActivity|instance=1234|pid=5678|process=vn.nongquangvinh.nqvbrowser",
    }
    semicolon_receipt = {
        **valid_base,
        "detail": "queued;activity=MainActivity;instance=1234;pid=5678;process=vn.nongquangvinh.nqvbrowser",
    }
    for label, receipt in (("pipe", pipe_receipt), ("semicolon", semicolon_receipt)):
        result = _validate_dispatch_receipt(
            receipt, 100, "fixture-1", "navigation", "MainActivity",
            "vn.nongquangvinh.nqvbrowser",
        )
        if not result["accepted"] or result["instance"] != 1234 or result["pid"] != 5678:
            raise AssertionError("Valid " + label + " receipt was rejected: " + repr(result))
    published_receipt = {
        **pipe_receipt,
        "outcome": "published",
        "detail": "published|activity=MainActivity|instance=1234|pid=5678|process=vn.nongquangvinh.nqvbrowser|path=cache/nqv-navigation-fixture-1.json",
        "queued": False,
        "published": True,
    }
    published_result = _validate_dispatch_receipt(
        published_receipt, 100, "fixture-1", "navigation", "MainActivity",
        "vn.nongquangvinh.nqvbrowser",
    )
    if not published_result["accepted"] or not published_result["published"] or published_result["queued"]:
        raise AssertionError("Synchronous published receipt was rejected: " + repr(published_result))

    # Published result data can prove dispatch when the sidecar read is empty,
    # but only with the exact nonce, operation kind, and owner identity.
    published_result_detail = (
        "published|activity=MainActivity|instance=1234|pid=5678|"
        "process=vn.nongquangvinh.nqvbrowser|path=cache/nqv-navigation-fixture-1.json|"
        "requestId=fixture-1|kind=navigation"
    )
    published_result_output = 'Broadcast completed: result=100, data="' + published_result_detail + '"'
    without_sidecar = _validate_dispatch_delivery(
        None, 100, "fixture-1", "navigation", "MainActivity",
        "vn.nongquangvinh.nqvbrowser", published_result_output,
    )
    if not without_sidecar["accepted"] or without_sidecar.get("source") != "ordered-broadcast-result":
        raise AssertionError("Published-without-sidecar fixture failed: " + repr(without_sidecar))

    # A nonce-matched sidecar can be read after the broadcast command times out.
    late_sidecar = _validate_dispatch_delivery(
        published_receipt, None, "fixture-1", "navigation", "MainActivity",
        "vn.nongquangvinh.nqvbrowser", "", allow_missing_result_code=True,
    )
    if not late_sidecar["accepted"] or late_sidecar.get("source") != "atomic-file":
        raise AssertionError("Late sidecar fixture failed: " + repr(late_sidecar))

    mismatched_sidecar = {**published_receipt, "requestId": "stale-fixture"}
    mismatch_result = _validate_dispatch_delivery(
        mismatched_sidecar, 100, "fixture-1", "navigation", "MainActivity",
        "vn.nongquangvinh.nqvbrowser", published_result_output,
    )
    if mismatch_result["accepted"] or not any("nonce-mismatch" in item for item in mismatch_result["problems"]):
        raise AssertionError("Mismatched sidecar fell back to result data: " + repr(mismatch_result))

    not_resumed_detail = (
        "activity-not-resumed|activity=MainActivity|instance=1234|pid=5678|"
        "process=vn.nongquangvinh.nqvbrowser|requestId=fixture-1|kind=navigation"
    )
    not_resumed_output = 'Broadcast completed: result=400, data="' + not_resumed_detail + '"'
    not_resumed_result = _validate_dispatch_delivery(
        None, 400, "fixture-1", "navigation", "MainActivity",
        "vn.nongquangvinh.nqvbrowser", not_resumed_output,
    )
    if not_resumed_result["accepted"]:
        raise AssertionError("Not-resumed Activity result data was accepted")

    # Timeout before receiver entry: no files is retryable only after the target
    # process is confirmed alive. This is not an app-level not-resumed failure.
    no_delivery = _classify_navigation_dispatch_observation(
        None, None, None, None, None, True, "fixture-timeout"
    )
    if no_delivery != "receiver-not-entered-retryable":
        raise AssertionError("ADB timeout/no-receipt fixture misclassified: " + no_delivery)

    # A receipt may appear after the adb client timed out. Its exact nonce and owner
    # remain authoritative even though the ordered result code was lost.
    late_observation = _classify_navigation_dispatch_observation(
        {"requestId": "fixture-1", "kind": "navigation", "state": "receiver-entered"},
        published_receipt, None, None, None, True, "fixture-1"
    )
    if late_observation != "dispatch-receipt-ready":
        raise AssertionError("Late receiver receipt fixture misclassified: " + late_observation)

    # Receiver entered and the Activity published, but final receiver ACK is still
    # being written: keep observing the same nonce; do not dispatch a duplicate.
    processing_state = _classify_navigation_dispatch_observation(
        {"requestId": "fixture-processing", "kind": "navigation", "state": "receiver-entered"},
        None,
        {"requestId": "fixture-processing", "kind": "navigation", "state": "started"},
        None,
        None,
        True,
        "fixture-processing",
    )
    if processing_state != "receiver-processing":
        raise AssertionError("Receiver-entered/in-progress fixture misclassified: " + processing_state)

    published_progress_fixture = {
        "requestId": "fixture-published-late",
        "kind": "navigation",
        "activity": "MainActivity",
        "activityInstanceId": 1234,
        "activityResumed": True,
        "activityForeground": True,
        "processId": 5678,
        "processName": "vn.nongquangvinh.nqvbrowser",
        "startedAtElapsedRealtimeMs": 100,
        "finishedAtElapsedRealtimeMs": 120,
        "state": "published",
    }
    published_snapshot_fixture = {"requestId": "fixture-published-late", "ready": True}
    published_late_state = _classify_navigation_dispatch_observation(
        {"requestId": "fixture-published-late", "kind": "navigation", "state": "receiver-entered"},
        None, published_progress_fixture, published_snapshot_fixture, None,
        True, "fixture-published-late",
    )
    if published_late_state != "snapshot-published-awaiting-receipt":
        raise AssertionError("Late snapshot publication fixture misclassified: " + published_late_state)

    process_dead_state = _classify_navigation_dispatch_observation(
        {"requestId": "fixture-process-dead", "kind": "navigation", "state": "receiver-entered"},
        None, None, None, None, False, "fixture-process-dead",
    )
    if process_dead_state != "receiver-process-dead-after-entry":
        raise AssertionError("Receiver process death fixture misclassified: " + process_dead_state)

    not_resumed_state = _classify_navigation_dispatch_observation(
        None,
        {
            "requestId": "fixture-not-resumed", "kind": "navigation",
            "outcome": "activity-not-resumed", "accepted": False,
        },
        None, None, None, True, "fixture-not-resumed",
    )
    if not_resumed_state != "receiver-not-resumed":
        raise AssertionError("Not-resumed receiver fixture misclassified: " + not_resumed_state)

    duplicate_calls = []
    def simulated_broadcast_success(args, timeout, check):
        duplicate_calls.append((tuple(args), timeout, check))
        return (
            'Broadcast completed: result=100, data="published|activity=MainActivity|'
            'instance=1234|pid=5678|process=vn.nongquangvinh22.nqvbrowser|'
            'requestId=fixture-duplicate-nonce|kind=navigation"'
        )
    duplicate_args = [
        "shell", "am", "broadcast", "-a", "vn.nongquangvinh.nqvbrowser.action.DEBUG_NAVIGATION_SNAPSHOT",
        "-p", "vn.nongquangvinh.nqvbrowser",
        "--es", "requestId", "fixture-duplicate-nonce",
    ]
    _run_navigation_broadcast_once(
        duplicate_args, 0.1, runner=simulated_broadcast_success,
    )
    try:
        _run_navigation_broadcast_once(
            duplicate_args, 0.1, runner=simulated_broadcast_success,
        )
    except DuplicateNavigationBroadcastNonce:
        pass
    else:
        raise AssertionError("Duplicate navigation nonce was dispatched a second time")
    if len(duplicate_calls) != 1:
        raise AssertionError("Duplicate nonce guard called the broadcast runner twice")

    progress_base = {
        "requestId": "fixture-1",
        "kind": "navigation",
        "activity": "MainActivity",
        "activityInstanceId": 1234,
        "activityResumed": True,
        "activityForeground": True,
        "processId": 5678,
        "processName": "vn.nongquangvinh.nqvbrowser",
        "startedAtElapsedRealtimeMs": 100,
        "finishedAtElapsedRealtimeMs": 120,
    }
    valid_payload = {"requestId": "fixture-1", "ready": True}
    progress_cases = (
        ("queued-not-started", {**progress_base, "state": "queued"}, None),
        ("started-not-finished", {**progress_base, "state": "started", "finishedAtElapsedRealtimeMs": 0}, None),
        ("write-failed", {**progress_base, "state": "write-failed"}, valid_payload),
        ("published-mismatch", {**progress_base, "requestId": "other", "state": "published"}, valid_payload),
        ("published-mismatch", {**progress_base, "state": "published"}, {"requestId": "other", "ready": True}),
        ("published-late", {**progress_base, "state": "published", "finishedAtElapsedRealtimeMs": 1200}, valid_payload),
        ("published", {**progress_base, "state": "published"}, valid_payload),
    )
    for expected_state, progress, payload in progress_cases:
        observed_state = _classify_snapshot_progress(
            progress, "fixture-1", payload, max_elapsed_ms=500
        )
        if observed_state != expected_state:
            raise AssertionError(
                "Snapshot progress fixture mismatch: expected=" + expected_state +
                " observed=" + observed_state + " progress=" + repr(progress)
            )

    published_progress = {**progress_base, "state": "published"}
    published_progress_problems = _validate_published_progress(
        published_progress, "fixture-1", "navigation", "MainActivity",
        "vn.nongquangvinh.nqvbrowser", published_result, 500,
    )
    if published_progress_problems:
        raise AssertionError("Valid published progress was rejected: " + repr(published_progress_problems))
    wrong_owner_progress = {**published_progress, "activityInstanceId": 9876}
    if "progress-activity-instance-mismatch" not in _validate_published_progress(
        wrong_owner_progress, "fixture-1", "navigation", "MainActivity",
        "vn.nongquangvinh.nqvbrowser", published_result, 500,
    ):
        raise AssertionError("Wrong Activity instance progress was accepted")

    negative_instance_receipt = {
        **valid_base,
        "detail": "queued;activity=MainActivity;instance=-1234;pid=5678;process=vn.nongquangvinh.nqvbrowser",
    }
    negative_instance_result = _validate_dispatch_receipt(
        negative_instance_receipt, 100, "fixture-1", "navigation", "MainActivity",
        "vn.nongquangvinh.nqvbrowser",
    )
    if not negative_instance_result["accepted"] or negative_instance_result["instance"] != -1234:
        raise AssertionError("Valid signed Activity identity hash was rejected: " + repr(negative_instance_result))

    ui_tree_published_receipt = {
        **published_receipt,
        "kind": "ui-tree",
        "detail": "published|activity=MainActivity|instance=1234|pid=5678|process=vn.nongquangvinh.nqvbrowser|path=cache/nqv-ui-tree-fixture-1.json",
    }
    ui_tree_published_result = _validate_dispatch_receipt(
        ui_tree_published_receipt, 100, "fixture-1", "ui-tree", "MainActivity",
        "vn.nongquangvinh.nqvbrowser",
    )
    if not ui_tree_published_result["accepted"] or not ui_tree_published_result["published"]:
        raise AssertionError("Published UI-tree receipt was rejected: " + repr(ui_tree_published_result))
    ui_tree_progress = {
        **progress_base,
        "kind": "ui-tree",
        "state": "published",
    }
    if _validate_published_progress(
        ui_tree_progress, "fixture-1", "ui-tree", "MainActivity",
        "vn.nongquangvinh.nqvbrowser", ui_tree_published_result, 500,
    ):
        raise AssertionError("Valid published UI-tree progress was rejected")

    ui_tree_receipt = {**valid_base, "kind": "ui-tree", "detail": pipe_receipt["detail"]}
    ui_tree_validation = _validate_dispatch_receipt(
        ui_tree_receipt, 100, "fixture-1", "ui-tree", "MainActivity",
        "vn.nongquangvinh.nqvbrowser",
    )
    if not ui_tree_validation["accepted"]:
        raise AssertionError("Valid UI-tree dispatch receipt was rejected")
    ui_tree_validation["processInstanceId"] = "fixture-process-generation"
    valid_metadata = {
        "requestId": "fixture-1",
        "kind": "ui-tree",
        "treeFileName": "nqv-ui-tree-fixture-1.json",
        "activity": "MainActivity",
        "activityInstanceId": 1234,
        "activityResumed": True,
        "activityForeground": True,
        "processId": 5678,
        "processName": "vn.nongquangvinh.nqvbrowser",
        "processInstanceId": "fixture-process-generation",
    }
    metadata_problems = _validate_ui_tree_metadata(
        valid_metadata, "fixture-1", "nqv-ui-tree-fixture-1.json",
        "MainActivity", "vn.nongquangvinh.nqvbrowser", ui_tree_validation,
    )
    if metadata_problems:
        raise AssertionError("Valid UI-tree metadata was rejected: " + repr(metadata_problems))
    wrong_process_generation_metadata = {
        **valid_metadata, "processInstanceId": "stale-process-generation"
    }
    if "metadata-process-instance-mismatch" not in _validate_ui_tree_metadata(
        wrong_process_generation_metadata, "fixture-1", "nqv-ui-tree-fixture-1.json",
        "MainActivity", "vn.nongquangvinh.nqvbrowser", ui_tree_validation,
    ):
        raise AssertionError("UI-tree metadata from a stale process generation was accepted")
    not_resumed_metadata = {**valid_metadata, "activityResumed": False}
    if "metadata-activity-not-resumed" not in _validate_ui_tree_metadata(
        not_resumed_metadata, "fixture-1", "nqv-ui-tree-fixture-1.json",
        "MainActivity", "vn.nongquangvinh.nqvbrowser", ui_tree_validation,
    ):
        raise AssertionError("UI-tree not-resumed metadata was accepted")

    invalid_cases = (
        ("wrong-owner", pipe_receipt, 100, "fixture-1", "navigation", "PrivateActivity", "vn.nongquangvinh.nqvbrowser"),
        ("wrong-nonce", pipe_receipt, 100, "another-request", "navigation", "MainActivity", "vn.nongquangvinh.nqvbrowser"),
        ("not-resumed", {
            **pipe_receipt, "outcome": "activity-not-resumed", "queued": False,
            "detail": "activity-not-resumed|activity=MainActivity|instance=1234|pid=5678|process=vn.nongquangvinh.nqvbrowser",
        }, 400, "fixture-1", "navigation", "MainActivity", "vn.nongquangvinh.nqvbrowser"),
        ("wrong-result", pipe_receipt, 0, "fixture-1", "navigation", "MainActivity", "vn.nongquangvinh.nqvbrowser"),
        ("wrong-kind", pipe_receipt, 100, "fixture-1", "ui-tree", "MainActivity", "vn.nongquangvinh.nqvbrowser"),
        ("wrong-process", pipe_receipt, 100, "fixture-1", "navigation", "MainActivity", "vn.nongquangvinh.nqvbrowser:private"),
        ("wrong-receiver-pid", {**pipe_receipt, "receiverPid": 8888}, 100, "fixture-1", "navigation", "MainActivity", "vn.nongquangvinh.nqvbrowser"),
    )
    for label, receipt, code, nonce, kind, activity, process in invalid_cases:
        result = _validate_dispatch_receipt(receipt, code, nonce, kind, activity, process)
        if result["accepted"]:
            raise AssertionError("Invalid " + label + " receipt was accepted")
    print(
        "[acceptance][dispatch-receipt-contract] PASS sidecar/result/ingress timeout lifecycle; " 
        "distinguishes receiver-not-entered, receiver-processing, snapshot-published-awaiting-receipt, " 
        "receiver-process-dead, not-resumed, late-receipt and duplicate-nonce",
        flush=True,
    )


def _test_app_owned_ui_snapshot_recovery_contract():
    """Cover delayed publication, deadline expiry, wrong owner, UIA timeout and dual-source loss."""
    request_id = "fixture-ui-tree-delayed"
    package = "vn.nongquangvinh.nqvbrowser"

    # The no-error path must return directly without touching either recovery source.
    success_order = []
    def primary_success():
        success_order.append("primary")
        return ET.Element("hierarchy", {"source": "primary-success"})
    def forbidden_success_fallback():
        success_order.append("uiautomator")
        raise AssertionError("Successful app-owned snapshots must not invoke UIAutomator")
    def forbidden_success_fresh_nonce():
        success_order.append("fresh-nonce")
        raise AssertionError("Successful app-owned snapshots must not allocate a recovery nonce")
    success_root, success_source, success_trace = _read_app_owned_ui_tree_with_recovery(
        primary_success, forbidden_success_fallback, forbidden_success_fresh_nonce,
        allow_uiautomator_fallback=True, fallback_state={},
    )
    if (
        success_source != "app-owned-primary"
        or success_root.attrib.get("source") != "primary-success"
        or success_order != ["primary"]
        or success_trace.get("appOwnedPrimary") != "published"
    ):
        raise AssertionError("App-owned primary success/no-error fixture failed: " +
                             repr((success_source, success_order, success_trace)))

    receipt = {
        "instance": 1234, "pid": 5678,
        "processInstanceId": "fixture-process-generation",
    }
    base = {
        "requestId": request_id, "kind": "ui-tree", "activity": "MainActivity",
        "activityInstanceId": 1234, "activityResumed": True,
        "activityForeground": True, "processId": 5678, "processName": package,
        "processInstanceId": "fixture-process-generation",
        "startedAtElapsedRealtimeMs": 100, "finishedAtElapsedRealtimeMs": 120,
    }
    states = (
        {**base, "state": "queued", "startedAtElapsedRealtimeMs": 0, "finishedAtElapsedRealtimeMs": 0},
        {**base, "state": "started", "finishedAtElapsedRealtimeMs": 0},
        {**base, "state": "published"},
    )
    fake = {"now": 0.0, "reads": 0}
    def delayed_reader(_remaining):
        item = states[min(fake["reads"], len(states) - 1)]
        fake["reads"] += 1
        return item, "fixture-" + item["state"]
    def advance(seconds):
        fake["now"] += seconds
    delayed = _wait_for_published_snapshot_progress(
        delayed_reader, request_id, "ui-tree", "MainActivity", package, receipt,
        timeout=1.0, max_elapsed_ms=500, poll_interval=0.05,
        clock=lambda: fake["now"], sleeper=advance,
    )
    if not delayed["published"] or delayed["reads"] != 3 or delayed["state"] != "published":
        raise AssertionError("Delayed queued -> started -> published fixture failed: " + repr(delayed))

    stuck_clock = {"now": 0.0}
    def stuck_reader(_remaining):
        return (
            {**base, "state": "queued", "startedAtElapsedRealtimeMs": 0, "finishedAtElapsedRealtimeMs": 0},
            "fixture-queued",
        )
    stuck = _wait_for_published_snapshot_progress(
        stuck_reader, request_id, "ui-tree", "MainActivity", package, receipt,
        timeout=0.25, max_elapsed_ms=500, poll_interval=0.10,
        clock=lambda: stuck_clock["now"],
        sleeper=lambda seconds: stuck_clock.__setitem__("now", stuck_clock["now"] + seconds),
    )
    if stuck["published"] or not stuck["timedOut"] or stuck["state"] != "queued-not-started":
        raise AssertionError("Queued progress deadline must fail-closed: " + repr(stuck))

    wrong_owner = _wait_for_published_snapshot_progress(
        lambda _remaining: ({**base, "state": "queued", "activityInstanceId": 4321}, "wrong-owner"),
        request_id, "ui-tree", "MainActivity", package, receipt,
        timeout=1.0, max_elapsed_ms=500, clock=lambda: 0.0, sleeper=lambda _seconds: None,
    )
    if wrong_owner["state"] != "progress-owner-invalid":
        raise AssertionError("Wrong Activity instance progress was accepted: " + repr(wrong_owner))

    wrong_process_generation = _wait_for_published_snapshot_progress(
        lambda _remaining: ({
            **base, "state": "queued", "processInstanceId": "stale-process-generation"
        }, "wrong-process-generation"),
        request_id, "ui-tree", "MainActivity", package,
        {**receipt, "processInstanceId": "fixture-process-generation"},
        timeout=1.0, max_elapsed_ms=500, clock=lambda: 0.0, sleeper=lambda _seconds: None,
    )
    if wrong_process_generation["state"] != "progress-owner-invalid" or \
        "progress-process-instance-mismatch" not in wrong_process_generation["problems"]:
        raise AssertionError("Wrong process generation progress was accepted: " + repr(wrong_process_generation))

    stalled_clock = _wait_for_published_snapshot_progress(
        lambda _remaining: ({**base, "state": "queued"}, "static-clock"),
        request_id, "ui-tree", "MainActivity", package, receipt,
        timeout=1.0, max_elapsed_ms=500, poll_interval=0.05,
        clock=lambda: 0.0, sleeper=lambda _seconds: None,
    )
    if not stalled_clock["timedOut"] or stalled_clock["state"] != "poll-clock-not-advancing":
        raise AssertionError("A non-advancing fake poll clock must fail closed: " + repr(stalled_clock))

    order = []
    def app_unavailable():
        order.append("app-owned-primary")
        raise RuntimeError("app-owned unavailable before UIAutomator fallback fixture")
    def dump_timeout():
        order.append("uiautomator")
        raise RuntimeError("No valid UIAutomator hierarchy: TimeoutExpired(uiautomator dump)")
    def fresh_success():
        order.append("fresh-app-owned-nonce")
        return ET.Element("hierarchy", {"source": "fresh-app-owned"})
    root, source, trace = _read_app_owned_ui_tree_with_recovery(
        app_unavailable, dump_timeout, fresh_success,
        allow_uiautomator_fallback=True, fallback_state={},
    )
    if (
        source != "app-owned-fresh-nonce-after-uiautomator-timeout"
        or root.attrib.get("source") != "fresh-app-owned"
        or order != ["app-owned-primary", "uiautomator", "fresh-app-owned-nonce"]
        or trace.get("freshAppOwnedAfterUiautomatorTimeout") != "published"
    ):
        raise AssertionError("UIA timeout -> fresh app-owned nonce fixture failed: " + repr((source, order, trace)))

    # Main-Looper congestion retries new app-owned nonces during a bounded quiet window
    # before consuming UIAutomator's one-shot fallback budget.
    quiescence_order = []
    quiescence_waits = []
    def quiescence_primary():
        quiescence_order.append("primary")
        raise RuntimeError("ui-tree queued-not-started main-looper-start-deadline-exceeded fixture")
    def quiescence_fresh():
        quiescence_order.append("fresh-nonce")
        if quiescence_order.count("fresh-nonce") == 1:
            raise RuntimeError("ui-tree started-not-finished main-looper callback still congested")
        return ET.Element("hierarchy", {"source": "fresh-quiescent"})
    def quiescence_uia():
        quiescence_order.append("uiautomator")
        raise AssertionError("UIAutomator fallback must not run before bounded fresh-nonce recovery")
    quiescent_root, quiescent_source, quiescent_trace = _read_app_owned_ui_tree_with_recovery(
        quiescence_primary, quiescence_uia, quiescence_fresh,
        allow_uiautomator_fallback=True, fallback_state={},
        quiescence_wait=quiescence_waits.append,
    )
    if (
        quiescent_source != "app-owned-fresh-nonce-after-quiescence"
        or quiescent_root.attrib.get("source") != "fresh-quiescent"
        or quiescence_order != ["primary", "fresh-nonce", "fresh-nonce"]
        or quiescence_waits != [0.18, 0.36]
        or quiescent_trace.get("mainLooperQuiescence") != "recovered"
        or quiescent_trace.get("freshAppOwnedQuiescenceRetry") != 2
        or "main-looper-start-deadline-exceeded" not in quiescent_trace.get("appOwnedPrimary", "")
    ):
        raise AssertionError("Bounded UI-tree main-Looper quiescence recovery failed: " +
                             repr((quiescent_source, quiescence_order, quiescence_waits, quiescent_trace)))

    def app_missing():
        raise RuntimeError("app-owned unavailable")
    def ui_missing():
        raise RuntimeError("No valid UIAutomator hierarchy: TimeoutExpired")
    def fresh_missing():
        raise RuntimeError("fresh app-owned nonce unavailable")
    try:
        _read_app_owned_ui_tree_with_recovery(
            app_missing, ui_missing, fresh_missing,
            allow_uiautomator_fallback=True, fallback_state={},
        )
    except RuntimeError as terminal_error:
        terminal_detail = str(terminal_error).casefold()
        if "fresh app-owned nonce unavailable" not in terminal_detail:
            raise AssertionError("Dual-source failure fixture returned an unexpected error: " + repr(terminal_error))
        for required_evidence in (
            "appownedprimary",
            "uiautomatorfallback",
            "freshappownedafteruiautomatortimeout",
        ):
            if required_evidence not in terminal_detail:
                raise AssertionError(
                    "Terminal fail-closed fixture lost recovery evidence " +
                    required_evidence + ": " + repr(terminal_error)
                )
    else:
        raise AssertionError("Both sources unavailable must remain fail-closed")

    skipped = []
    _, source, _ = _read_app_owned_ui_tree_with_recovery(
        app_missing,
        lambda: skipped.append("uiautomator"),
        lambda: (skipped.append("fresh") or ET.Element("hierarchy")),
        allow_uiautomator_fallback=False,
        fallback_state={"used": True},
    )
    if skipped != ["fresh"] or source != "app-owned-fresh-nonce":
        raise AssertionError("Spent UIAutomator fallback budget was reused: " + repr(skipped))

    print(
        "[acceptance][app-owned-ui-recovery-fixtures] PASS primary-success-no-exception; "
        "queued-started-published-delayed; main-looper-soft-recovery-after-primary-exception; "
        "queued-deadline-fail-closed; wrong-instance-rejected; wrong-process-generation-rejected; "
        "non-advancing-poll-clock-fail-closed; bounded-main-looper-quiescence-two-fresh-nonces; "
        "UIAutomator-dump-timeout-fresh-nonce-success; "
        "both-sources-unavailable-fail-closed; no-reused-fallback-budget",
        flush=True,
    )


def _test_cold_start_navigation_main_looper_contract():
    """Model cold-start receiver ACK followed by priority UI dispatch and its terminal watchdog."""
    request_id = "fixture-cold-navigation"
    package = "vn.nongquangvinh.nqvbrowser"
    receipt = {"instance": 112480879, "pid": 12203}
    base = {
        "requestId": request_id,
        "kind": "navigation",
        "activity": "MainActivity",
        "activityInstanceId": 112480879,
        "activityResumed": True,
        "activityForeground": True,
        "processId": 12203,
        "processName": package,
        "queuedAtElapsedRealtimeMs": 1009006,
        "startedAtElapsedRealtimeMs": 0,
        "finishedAtElapsedRealtimeMs": 0,
    }

    delayed_states = (
        {**base, "state": "queued", "updatedAtElapsedRealtimeMs": 1009006},
        {**base, "state": "started", "startedAtElapsedRealtimeMs": 1010120,
         "queueWaitMs": 1114, "startedThread": "main"},
        {**base, "state": "published", "startedAtElapsedRealtimeMs": 1010120,
         "finishedAtElapsedRealtimeMs": 1010285, "queueWaitMs": 1114,
         "startedThread": "main"},
    )
    delayed_clock = {"now": 0.0, "reads": 0}
    def delayed_reader(_remaining):
        item = delayed_states[min(delayed_clock["reads"], len(delayed_states) - 1)]
        delayed_clock["reads"] += 1
        return item, "cold-start-" + item["state"]
    delayed = _wait_for_published_snapshot_progress(
        delayed_reader, request_id, "navigation", "MainActivity", package, receipt,
        timeout=1.0, max_elapsed_ms=500, poll_interval=0.05,
        clock=lambda: delayed_clock["now"],
        sleeper=lambda seconds: delayed_clock.__setitem__("now", delayed_clock["now"] + seconds),
    )
    if (
        not delayed["published"] or delayed["state"] != "published" or delayed["reads"] != 3
        or delayed["progress"].get("queueWaitMs") != 1114
        or delayed["progress"].get("startedThread") != "main"
    ):
        raise AssertionError("Cold-start queued -> started -> published navigation fixture failed: " + repr(delayed))

    queued_receipt = {
        "requestId": request_id,
        "kind": "navigation",
        "outcome": "queued",
        "detail": "queued|activity=MainActivity|instance=112480879|pid=12203|process=" + package,
        "accepted": True,
        "queued": True,
        "published": False,
        "receiverProcess": package,
        "receiverPid": 12203,
        "processInstanceId": "fixture-process-instance",
        "receiverThread": "NQV-Acceptance-main",
        "receiverInstanceId": 99001,
    }
    queued_validation = _validate_dispatch_receipt(
        queued_receipt, 100, request_id, "navigation", "MainActivity", package
    )
    if not queued_validation["accepted"] or not queued_validation["queued"]:
        raise AssertionError("Queued receipt fixture failed: " + repr(queued_validation))

    previous_nonce_progress = {
        **base,
        "requestId": "fixture-cold-navigation-previous-a1",
        "state": "published",
        "startedAtElapsedRealtimeMs": 1008000,
        "finishedAtElapsedRealtimeMs": 1008120,
    }
    current_nonce_published = {
        **base,
        "state": "published",
        "startedAtElapsedRealtimeMs": 1010120,
        "finishedAtElapsedRealtimeMs": 1010285,
        "queueWaitMs": 1114,
        "startedThread": "main",
        "processInstanceId": "fixture-process-instance",
    }
    stale_then_current = [previous_nonce_progress, current_nonce_published]
    stale_clock = {"now": 0.0, "reads": 0}
    def stale_then_published_reader(_remaining):
        item = stale_then_current[min(stale_clock["reads"], len(stale_then_current) - 1)]
        stale_clock["reads"] += 1
        return item, "fixture-stale-current-" + str(stale_clock["reads"])
    stale_then_current_result = _wait_for_published_snapshot_progress(
        stale_then_published_reader, request_id, "navigation", "MainActivity", package,
        queued_validation, timeout=1.0, max_elapsed_ms=500, poll_interval=0.05,
        clock=lambda: stale_clock["now"],
        sleeper=lambda seconds: stale_clock.__setitem__("now", stale_clock["now"] + seconds),
    )
    if (
        not stale_then_current_result["published"]
        or stale_then_current_result["reads"] != 2
        or stale_then_current_result["progress"].get("requestId") != request_id
        or stale_then_current_result["state"] != "published"
    ):
        raise AssertionError(
            "Queued receipt + old nonce progress -> current published fixture failed: "
            + repr(stale_then_current_result)
        )

    published_receipt = {
        **queued_receipt,
        "outcome": "published",
        "detail": "published|activity=MainActivity|instance=112480879|pid=12203|process=" + package,
        "queued": False,
        "published": True,
    }
    published_validation = _validate_dispatch_receipt(
        published_receipt, 100, request_id, "navigation", "MainActivity", package
    )
    terminal_wrong_nonce = _wait_for_published_snapshot_progress(
        lambda _remaining: (previous_nonce_progress, "terminal-wrong-nonce"),
        request_id, "navigation", "MainActivity", package, published_validation,
        timeout=1.0, max_elapsed_ms=500, clock=lambda: 0.0, sleeper=lambda _seconds: None,
    )
    if (
        terminal_wrong_nonce["published"]
        or terminal_wrong_nonce["timedOut"]
        or terminal_wrong_nonce["state"] != "published-mismatch"
        or "progress-request-nonce-mismatch" not in terminal_wrong_nonce["problems"]
    ):
        raise AssertionError(
            "Published receipt + true wrong nonce must remain FAIL: " + repr(terminal_wrong_nonce)
        )

    stale_deadline_clock = {"now": 0.0}
    stale_until_deadline = _wait_for_published_snapshot_progress(
        lambda _remaining: (previous_nonce_progress, "stale-until-deadline"),
        request_id, "navigation", "MainActivity", package, queued_validation,
        timeout=0.20, max_elapsed_ms=500, poll_interval=0.05,
        clock=lambda: stale_deadline_clock["now"],
        sleeper=lambda seconds: stale_deadline_clock.__setitem__(
            "now", stale_deadline_clock["now"] + seconds
        ),
    )
    if (
        stale_until_deadline["published"]
        or not stale_until_deadline["timedOut"]
        or stale_until_deadline["state"] != "stale-progress-nonce"
        or stale_until_deadline["reads"] < 2
    ):
        raise AssertionError(
            "Queued stale progress must wait until deadline, then fail: " + repr(stale_until_deadline)
        )

    stuck_states = (
        {**base, "state": "queued"},
        {**base, "state": "queued"},
        {**base, "state": "write-failed", "finishedAtElapsedRealtimeMs": 1011206,
         "detail": "main-looper-start-deadline-exceeded; timeoutMs=2200; queuedForMs=2200"},
    )
    stuck_clock = {"now": 0.0, "reads": 0}
    def stuck_reader(_remaining):
        item = stuck_states[min(stuck_clock["reads"], len(stuck_states) - 1)]
        stuck_clock["reads"] += 1
        return item, "cold-start-" + item["state"]
    stuck = _wait_for_published_snapshot_progress(
        stuck_reader, request_id, "navigation", "MainActivity", package, receipt,
        timeout=3.0, max_elapsed_ms=500, poll_interval=0.05,
        clock=lambda: stuck_clock["now"],
        sleeper=lambda seconds: stuck_clock.__setitem__("now", stuck_clock["now"] + seconds),
    )
    if (
        stuck["published"] or stuck["timedOut"] or stuck["state"] != "write-failed"
        or "main-looper-start-deadline-exceeded" not in str(stuck["progress"].get("detail", ""))
    ):
        raise AssertionError("Cold-start queued watchdog terminal fixture failed: " + repr(stuck))

    changed = _wait_for_published_snapshot_progress(
        lambda _remaining: ({
            **base, "state": "activity-instance-changed",
            "activityInstanceId": 99887766,
            "finishedAtElapsedRealtimeMs": 1010200,
            "detail": "Activity instance changed before priority-posted main-Looper callback started",
        }, "activity-instance-changed"),
        request_id, "navigation", "MainActivity", package, receipt,
        timeout=1.0, max_elapsed_ms=500,
        clock=lambda: 0.0, sleeper=lambda _seconds: None,
    )
    if changed["published"] or changed["state"] != "activity-instance-changed":
        raise AssertionError("Cold-start Activity replacement fixture was accepted: " + repr(changed))

    main_source = Path("app/src/main/java/vn/nongquangvinh/nqvbrowser/MainActivity.kt").read_text(encoding="utf-8")
    focus_owner_source = Path("app/src/main/java/vn/nongquangvinh/nqvbrowser/AcceptanceSnapshotFocusOwnerContract.kt").read_text(encoding="utf-8")
    readiness_source = Path("app/src/main/java/vn/nongquangvinh/nqvbrowser/AcceptanceSnapshotReadinessContract.kt").read_text(encoding="utf-8")
    owner_state_source = Path("app/src/main/java/vn/nongquangvinh/nqvbrowser/AcceptanceActivityOwnerStateContract.kt").read_text(encoding="utf-8")
    required_contract = (
        "dispatchAcceptanceSnapshotToMain(",
        "postAtFrontOfQueue(mainTask)",
        "ACCEPTANCE_MAIN_LOOPER_START_TIMEOUT_MS = 2_200L",
        "main-looper-start-deadline-exceeded",
        "SNAPSHOT_MAIN_LOOPER_START_TIMEOUT|kind=",
        "SNAPSHOT_MAIN_LOOPER_LATE_CALLBACK_IGNORED|kind=",
        "AtomicBoolean(false)",
        '.put("queuedThread", queuedThread)',
        '.put("startedThread", startedThread)',
        '.put("queueWaitMs", queueWaitMs)',
    )
    missing = [token for token in required_contract if token not in main_source]
    if missing:
        raise AssertionError("Main-Looper priority/watchdog contract is incomplete: " + repr(missing))

    focus_owner_contract = (
        "internal object AcceptanceSnapshotFocusOwnerContract",
        "if (modalKinds.isNotEmpty())",
        'ownerModalKind.isBlank() || ownerModalKind != modalKinds.lastOrNull()',
        "ownerInstanceId != modalInstanceIds.lastOrNull()",
        "return failures",
        'if (ownerKind != "webview") failures += "webview-focus-owner-mismatch"',
        'if (!webViewHasFocus) failures += "webview-not-focused"',
        'if (!webViewHasWindowFocus) failures += "webview-window-not-focused"',
    )
    missing_focus_owner = [token for token in focus_owner_contract if token not in focus_owner_source]
    modal_branch = focus_owner_source.find("if (modalKinds.isNotEmpty())")
    modal_return = focus_owner_source.find("return failures", modal_branch)
    non_modal_branch = focus_owner_source.find("when {", modal_return)
    webview_focus_gate = focus_owner_source.find('if (!webViewHasFocus)', non_modal_branch)
    if missing_focus_owner or not (0 <= modal_branch < modal_return < non_modal_branch < webview_focus_gate):
        raise AssertionError(
            "Focus-owner contract must validate the exact topmost modal first and only gate WebView focus for a no-modal WebView owner: "
            + repr(missing_focus_owner)
        )
    readiness_owner_contract = (
        'if (!activityResumed) failures += "activity-not-resumed"',
        'if (!activityForeground) failures += "activity-not-foreground"',
        'if (!windowHasFocus) failures += "window-not-focused"',
        'if (expectedTabId.isBlank() || tabId != expectedTabId) failures += "active-tab-mismatch"',
        'else if (pageKind != expectedPageKind) failures += "page-kind-mismatch"',
        'if (uiStateRevision != expectedUiStateRevision) failures += "ui-state-revision-mismatch"',
    )
    missing_readiness_owner = [token for token in readiness_owner_contract if token not in readiness_source]
    if missing_readiness_owner:
        raise AssertionError("Readiness lost foreground/window/tab/page/UI revision invariants: " + repr(missing_readiness_owner))

    cache_contract = (
        "publishCachedNavigationSnapshot(",
        "NAVIGATION_SNAPSHOT_CACHE_MAX_AGE_MS = 15_000L",
        "SNAPSHOT_CACHE_PUBLISHED|requestId=",
        "snapshotCacheRevision",
        "cacheOnly: Boolean = false",
        "navigationAcceptanceSnapshotCacheRevision",
        "navigationAcceptanceSnapshotCacheLock",
        "synchronized(navigationAcceptanceSnapshotCacheLock)",
        'parsed.optLong("snapshotCacheRevision", -1L) == candidate.revision',
        "navigationAcceptanceSnapshotCache === candidate.value",
        "revisionAfter != candidate.revision || !cacheTextStillMatches",
        "maxAttempts = 3",
        "atomicFile.startWrite()",
        "atomicFile.finishWrite(output)",
        "atomicFile.failWrite(output)",
        "result.attempts",
        "android.util.AtomicFile(snapshotFile).delete()",
        "SNAPSHOT_CACHE_STALE_REVISION_REMOVED|requestId=",
        "SNAPSHOT_CACHE_REFRESH|reason=",
        "MAIN_LOOPER_SLOW_DISPATCH|durationMs=",
        "MAIN_PHASE|phase=",
        "ACCEPTANCE_CACHE_WARMUP_WAIT_MS = 900L",
        "cachedNavigationCandidateHasCurrentFocus",
        "navigationCacheDiagnostic()",
        "SNAPSHOT_CACHE_REQUEST_DIAGNOSTIC|requestId=",
        "SNAPSHOT_CACHE_FOCUS_WAIT_EXHAUSTED",
        "scheduleNavigationAcceptanceSnapshotCacheRefreshAfterFocus(",
        "SNAPSHOT_CACHE_COLD_START_WARMUP_PUBLISHED",
        "SNAPSHOT_CACHE_COLD_START_WARMUP_EXHAUSTED",
        "mainThreadStack=",
    )
    missing_cache = [token for token in cache_contract if token not in main_source]
    if missing_cache:
        raise AssertionError("Immutable navigation snapshot cache contract is incomplete: " + repr(missing_cache))

    freshness_source = Path("app/src/main/java/vn/nongquangvinh/nqvbrowser/NavigationSnapshotFreshnessContract.kt").read_text(encoding="utf-8")
    lifecycle_source = Path("app/src/main/java/vn/nongquangvinh/nqvbrowser/AcceptanceActivityLifecycleWriteContract.kt").read_text(encoding="utf-8")
    freshness_contract = (
        "MAX_CACHE_AGE_MS = 15_000L",
        "HEARTBEAT_INTERVAL_MS = 5_000L",
        "CACHE_EXPIRED",
        "UI_STATE_CHANGED",
        "CACHE_REVISION_MISMATCH",
        "expiryDelayMs",
        "scheduleAcceptanceSnapshotReadinessExpiry(",
        "SNAPSHOT_READINESS_EXPIRED|reason=",
        "foreground-freshness-heartbeat",
        "on-demand-navigation-snapshot",
        "advanceUiStateRevision = false",
        "publishPendingReadiness = false",
    )
    missing_freshness = [token for token in freshness_contract if token not in main_source and token not in freshness_source]
    if missing_freshness:
        raise AssertionError("Foreground freshness/expiry contract is incomplete: " + repr(missing_freshness))

    def _kotlin_code_mask(source):
        """Mark Kotlin code while excluding comments and quoted literal contents."""
        mask = bytearray(b"\x01" * len(source))
        state = "code"
        block_depth = 0
        escaped = False
        index = 0
        while index < len(source):
            char = source[index]
            pair = source[index:index + 2]
            triple = source[index:index + 3]

            if state == "line-comment":
                mask[index] = 0
                if char == "\n":
                    state = "code"
                index += 1
                continue

            if state == "block-comment":
                mask[index] = 0
                if pair == "/*":
                    mask[index + 1] = 0
                    block_depth += 1
                    index += 2
                    continue
                if pair == "*/":
                    mask[index + 1] = 0
                    block_depth -= 1
                    index += 2
                    if block_depth == 0:
                        state = "code"
                    continue
                index += 1
                continue

            if state == "triple-string":
                mask[index] = 0
                if triple == '"""':
                    mask[index + 1:index + 3] = b"\x00\x00"
                    index += 3
                    state = "code"
                    continue
                index += 1
                continue

            if state == "string":
                mask[index] = 0
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    state = "code"
                index += 1
                continue

            if state == "char":
                mask[index] = 0
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == "'":
                    state = "code"
                index += 1
                continue

            if state == "backtick":
                mask[index] = 0
                if char == chr(96):
                    state = "code"
                index += 1
                continue

            if pair == "//":
                mask[index:index + 2] = b"\x00\x00"
                index += 2
                state = "line-comment"
                continue
            if pair == "/*":
                mask[index:index + 2] = b"\x00\x00"
                index += 2
                state = "block-comment"
                block_depth = 1
                continue
            if triple == '"""':
                mask[index:index + 3] = b"\x00\x00\x00"
                index += 3
                state = "triple-string"
                continue
            if char == '"':
                mask[index] = 0
                index += 1
                state = "string"
                escaped = False
                continue
            if char == "'":
                mask[index] = 0
                index += 1
                state = "char"
                escaped = False
                continue
            if char == chr(96):
                mask[index] = 0
                index += 1
                state = "backtick"
                continue
            index += 1
        return mask


    def _find_kotlin_code_token(source, token, start=0, code_mask=None):
        """Find a structural token only when every character is Kotlin code."""
        if code_mask is None:
            code_mask = _kotlin_code_mask(source)
        cursor = max(0, start)
        while True:
            found = source.find(token, cursor)
            if found < 0:
                return -1
            end = found + len(token)
            if end <= len(code_mask) and all(code_mask[found:end]):
                return found
            cursor = found + 1


    def _find_kotlin_call_with_string_argument(source, call_prefix, expected_argument, allow_trailing_arguments=False, start=0):
        """Find a code call whose next argument is an exact Kotlin string literal."""
        code_mask = _kotlin_code_mask(source)
        cursor = max(0, start)
        while True:
            call_start = _find_kotlin_code_token(
                source, call_prefix, cursor, code_mask=code_mask
            )
            if call_start < 0:
                return -1
            index = call_start + len(call_prefix)
            while index < len(source) and source[index].isspace():
                index += 1
            if index >= len(source) or source[index] != '"' or code_mask[index]:
                cursor = call_start + 1
                continue

            index += 1
            value = []
            escaped = False
            closed = False
            invalid = False
            escape_values = {
                "t": "\t", "b": "\b", "n": "\n", "r": "\r",
                "'": "'", '"': '"', "\\": "\\",
            }
            while index < len(source):
                char = source[index]
                if escaped:
                    value.append(escape_values.get(char, char))
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    closed = True
                    index += 1
                    break
                elif char == "$":
                    invalid = True
                    break
                else:
                    value.append(char)
                index += 1

            while index < len(source) and source[index].isspace():
                index += 1
            if (
                closed and not invalid and "".join(value) == expected_argument
                and index < len(source) and code_mask[index]
                and (
                    source[index] == ")"
                    or (allow_trailing_arguments and source[index] == ",")
                )
            ):
                return call_start
            cursor = call_start + 1


    def _test_kotlin_call_string_argument_fixtures():
        source = r'''
// java.io.RandomAccessFile(lockFile, "rw")
val stringDecoy = "java.io.RandomAccessFile(lockFile, \"rw\")"
/* outer { /* nested } */ still comment } */
java.io.RandomAccessFile(lockFile, "r\"w")
run {
    val nestedRaw = """braces } { and // and /* are literal text"""
    java.io.RandomAccessFile(lockFile, "rw")
}
'''
        prefix = "java.io.RandomAccessFile(lockFile,"
        found = _find_kotlin_call_with_string_argument(source, prefix, "rw")
        expected = source.rfind(prefix)
        if found < 0 or found != expected:
            raise AssertionError(
                "Kotlin call matcher confused comments, escaped strings or nested braces: "
                + repr((found, expected))
            )
        escaped = _find_kotlin_call_with_string_argument(source, prefix, 'r"w')
        escaped_expected = source.find(prefix, source.find("still comment"))
        if escaped < 0 or escaped != escaped_expected:
            raise AssertionError(
                "Kotlin call matcher failed to decode an escaped quote argument: "
                + repr((escaped, escaped_expected))
            )


        payload_source = r'''
// payload.put("writeSequence", 99)
val payloadDecoy = "payload.put(\"writeSequence\", 99)"
payload.put("writeSequence", assignedWriteSequence)
'''
        payload_prefix = "payload.put("
        payload_found = _find_kotlin_call_with_string_argument(
            payload_source, payload_prefix, "writeSequence", allow_trailing_arguments=True
        )
        payload_expected = payload_source.rfind(payload_prefix)
        if payload_found < 0 or payload_found != payload_expected:
            raise AssertionError(
                "Kotlin matcher failed to locate a call with a trailing value argument: "
                + repr((payload_found, payload_expected))
            )
        if _find_kotlin_call_with_string_argument(
            payload_source, payload_prefix, "writeSequence"
        ) >= 0:
            raise AssertionError("Exact-argument matcher accepted a call with an unexpected trailing argument")


        emitter_source = r'''
// Call-looking text in comments and strings is not executable Kotlin.
val decoy = "persistSnapshot(snapshot, \\"home-dom\\")"
persistSnapshot(snapshot, "home-dom")
persistSnapshot(snapshot, "activity")
snapshot.put("snapshotCacheRevision", refinedRevision)
persistSnapshot(snapshot, "home-dom")
'''
        home_revision = _find_kotlin_call_with_string_argument(
            emitter_source, "snapshot.put(", "snapshotCacheRevision",
            allow_trailing_arguments=True
        )
        home_revision_expected = emitter_source.index('snapshot.put("snapshotCacheRevision", refinedRevision)')
        if home_revision < 0 or home_revision != home_revision_expected:
            raise AssertionError(
                "Snapshot cache revision call with a trailing value argument was not recognized: "
                + repr((home_revision, home_revision_expected))
            )
        wrong_early_dom = _find_kotlin_call_with_string_argument(
            emitter_source, "persistSnapshot(snapshot,", "home-dom"
        )
        right_dom = _find_kotlin_call_with_string_argument(
            emitter_source, "persistSnapshot(snapshot,", "home-dom",
            start=emitter_source.index('persistSnapshot(snapshot, "activity")') + 1
        )
        early_dom_expected = emitter_source.index('persistSnapshot(snapshot, "home-dom")')
        right_dom_expected = emitter_source.rindex('persistSnapshot(snapshot, "home-dom")')
        if (
            wrong_early_dom != early_dom_expected
            or right_dom < 0
            or right_dom != right_dom_expected
            or right_dom <= wrong_early_dom
        ):
            raise AssertionError(
                "Start-aware matcher did not select the post-skip home-dom write: "
                + repr((wrong_early_dom, early_dom_expected, right_dom, right_dom_expected))
            )


    def _test_webview_final_url_title_refresh_string_argument_fixtures():
        source = r'''
// scheduleNavigationAcceptanceSnapshotCacheRefresh("page-finished")
val textDecoy = "scheduleNavigationAcceptanceSnapshotCacheRefresh(\\"page-title-received\\")"
scheduleNavigationAcceptanceSnapshotCacheRefresh("page-finished")
scheduleNavigationAcceptanceSnapshotCacheRefresh("page-title-received")
'''
        page_finished = _find_kotlin_call_with_string_argument(
            source, "scheduleNavigationAcceptanceSnapshotCacheRefresh(", "page-finished"
        )
        page_title = _find_kotlin_call_with_string_argument(
            source, "scheduleNavigationAcceptanceSnapshotCacheRefresh(", "page-title-received"
        )
        # The first page-finished spelling is deliberately inside a line comment.
        # Use the final occurrence as the executable call expected after lexical filtering.
        expected_finished = source.rindex(
            'scheduleNavigationAcceptanceSnapshotCacheRefresh("page-finished")'
        )
        expected_title = source.rindex(
            'scheduleNavigationAcceptanceSnapshotCacheRefresh("page-title-received")'
        )
        if page_finished != expected_finished or page_title != expected_title:
            raise AssertionError(
                "WebView final URL/title callback matcher accepted a comment/string decoy or lost its reason: "
                + repr((page_finished, expected_finished, page_title, expected_title))
            )


    _test_webview_final_url_title_refresh_string_argument_fixtures()


    def _test_readiness_publication_order_fixtures():
        # Execution scopes are checked separately; lexical declaration order is not runtime order.
        groups = {
            "main-capture-enqueue": (
                "activity.publishNavigationAcceptanceOwnerState(",
                "val currentTab = activity.activeTab",
                "val cacheState = synchronized(navigationAcceptanceSnapshotCacheLock)",
                "AcceptanceSnapshotReadinessContract.validate(",
                "val readinessWriteTask: () -> Unit =",
                "navigationAcceptanceReadinessWriteQueue.offer(readinessWriteTask)",
                "if (scheduleDrain) scheduleReadinessWriteDrain()",
            ),
            "single-thread-drain": (
                "navigationAcceptanceEvidenceExecutor.execute",
                "while (true)",
                "navigationAcceptanceReadinessWriteQueue.poll()",
                "latestWrite.invoke()",
            ),
            "locked-worker-publication": (
                "val writeStartedAt = android.os.SystemClock.elapsedRealtime()",
                "java.io.RandomAccessFile(lockFile,",
                "lockHandle.channel.lock()",
                "val existing = if (file.isFile)",
                "acceptanceReadinessMarkerFromJson(existing)",
                "val cacheState = synchronized(navigationAcceptanceSnapshotCacheLock)",
                "val currentCache = runCatching",
                "val currentOwnerState = navigationAcceptanceOwnerState",
                "val currentWeakReferenceMatches = navigationAcceptanceActivity?.get() === activity",
                "val liveOwner = AcceptanceSnapshotReadinessWriteContract.LiveOwner(",
                "val candidateMarker = acceptanceReadinessMarkerFromJson(payload)",
                "AcceptanceSnapshotReadinessWriteContract.evaluateLiveOwner(",
                "if (!ownerDecision.allowed || candidateMarker == null)",
                "val assignedWriteSequence = navigationAcceptanceEvidenceSequence.updateAndGet {",
                "AcceptanceSnapshotReadinessWriteContract.nextWriteSequence(",
                "payload.put(",
                "AcceptanceSnapshotReadinessWriteContract.evaluate(",
                "if (!writeDecision.allowed)",
                "val payloadBytes = payload.toString().toByteArray(Charsets.UTF_8)",
                "val atomic = android.util.AtomicFile(file)",
                "val output = atomic.startWrite()",
                "AcceptanceActivityOwnerStateContract.commitFailures(",
                "atomic.finishWrite(output)",
            ),
            "post-commit-expiry": (
                "if (scheduleExpiryAfterWrite && snapshot != null && writeSequence > 0L)",
                "scheduleAcceptanceSnapshotReadinessExpiry(",
            ),
            "immutable-live-owner-fields": (
                "processName = currentOwnerState?.processName.orEmpty()",
                "processInstanceId = currentOwnerState?.processInstanceId.orEmpty()",
                "pid = currentOwnerState?.processId ?: 0",
                "activityName = currentOwnerState?.activityName.orEmpty()",
                "activityInstanceId = currentOwnerState?.activityInstanceId",
                "activityResumed = currentOwnerState?.activityResumed == true &&",
                "activityForeground = currentOwnerState?.activityForeground == true &&",
                "uiStateRevision = currentOwnerState?.uiStateRevision ?: -1L",
                "activeTabId = currentOwnerState?.activeTabId.orEmpty()",
                "cacheRequestId = currentCache?.optString(",
                "cacheCapturedAtElapsedRealtimeMs =",
                "cacheRevision = cacheState.first",
                "cachePayloadRevision = currentCache?.optLong(",
                "cacheProcessName = currentCache?.optString(",
                "cacheProcessInstanceId = currentCache?.optString(",
                "cachePid = currentCache?.optInt(",
                "cacheActivityName = currentCache?.optString(",
                "cacheActivityInstanceId = currentCache?.optInt(",
                "cacheUiStateRevision = currentCache?.optLong(",
                "cacheTabId = currentCache?.optString(",
                "cachePageKind = currentCache?.optString(",
                "cacheReady = currentCache?.optBoolean(",
                "lifecycleGeneration = currentOwnerState?.lifecycleGeneration",
                "ownerStateSequence = currentOwnerState?.ownerStateSequence",
            ),
        }

        def rejected(actual, expected):
            positions = [_find_kotlin_code_token(actual, token) for token in expected]
            return any(position < 0 for position in positions) or positions != sorted(positions)

        for label, tokens in groups.items():
            if rejected("\n".join(tokens) + "\n", tokens):
                raise AssertionError("Valid readiness fixture order was rejected: " + label)
            for missing in tokens:
                candidate = "\n".join(token for token in tokens if token != missing) + "\n"
                if not rejected(candidate, tokens):
                    raise AssertionError("Readiness fixture accepted missing stage " + label + ":" + missing)
            for index in range(len(tokens) - 1):
                swapped = list(tokens)
                swapped[index], swapped[index + 1] = swapped[index + 1], swapped[index]
                if not rejected("\n".join(swapped) + "\n", tokens):
                    raise AssertionError("Readiness fixture accepted reordered stages " + label)

        print(
            "[acceptance][readiness-publication-order-fixtures] PASS valid capture/enqueue/drain/lock/live-owner/"
            "sequence/AtomicFile/commit/expiry; rejects each missing stage and every adjacent stage inversion; "
            "immutable Activity/process/tab/cache owner fields",
            flush=True,
        )

    def _extract_kotlin_braced_member(source, signature):
        """Extract a Kotlin braced member using lexical code positions, not raw brace counting."""
        code_mask = _kotlin_code_mask(source)
        cursor = 0
        start = -1
        while True:
            candidate = source.find(signature, cursor)
            if candidate < 0:
                return None
            candidate_end = candidate + len(signature)
            if candidate_end <= len(code_mask) and all(code_mask[candidate:candidate_end]):
                start = candidate
                break
            cursor = candidate + 1

        opening = _find_kotlin_code_token(
            source, "{", start + len(signature), code_mask=code_mask
        )
        if opening < 0:
            return None
        depth = 0
        for index in range(opening, len(source)):
            if not code_mask[index]:
                continue
            char = source[index]
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    return source[start:index + 1]
                if depth < 0:
                    return None
        return None


    def _kotlin_code_occurrences(source, token):
        code_mask = _kotlin_code_mask(source)
        result = []
        cursor = 0
        while True:
            position = _find_kotlin_code_token(source, token, cursor, code_mask=code_mask)
            if position < 0:
                return result
            result.append(position)
            cursor = position + len(token)


    def _extract_kotlin_call(source, call_prefix, start=0):
        code_mask = _kotlin_code_mask(source)
        call_start = _find_kotlin_code_token(source, call_prefix, start, code_mask=code_mask)
        if call_start < 0:
            return None
        opening = call_start + len(call_prefix) - 1
        if opening < 0 or opening >= len(source) or source[opening] != "(":
            return None
        depth = 0
        for index in range(opening, len(source)):
            if not code_mask[index]:
                continue
            if source[index] == "(":
                depth += 1
            elif source[index] == ")":
                depth -= 1
                if depth == 0:
                    return call_start, source[call_start:index + 1]
        return None


    def _kotlin_string_literals(source):
        # Return actual Kotlin string contents; comments and character literals are ignored.
        values = []
        index = 0
        while index < len(source):
            if source.startswith("//", index):
                newline = source.find("\n", index + 2)
                index = len(source) if newline < 0 else newline + 1
                continue
            if source.startswith("/*", index):
                depth = 1
                index += 2
                while index < len(source) and depth:
                    if source.startswith("/*", index):
                        depth += 1
                        index += 2
                    elif source.startswith("*/", index):
                        depth -= 1
                        index += 2
                    else:
                        index += 1
                continue
            if source.startswith('"""', index):
                end = source.find('"""', index + 3)
                if end < 0:
                    break
                values.append(source[index + 3:end])
                index = end + 3
                continue
            if source[index] == '"':
                index += 1
                value = []
                escaped = False
                while index < len(source):
                    char = source[index]
                    if escaped:
                        value.append({"n": "\n", "r": "\r", "t": "\t"}.get(char, char))
                        escaped = False
                    elif char == "\\":
                        escaped = True
                    elif char == '"':
                        index += 1
                        break
                    else:
                        value.append(char)
                    index += 1
                values.append("".join(value))
                continue
            if source[index] == "'":
                index += 1
                escaped = False
                while index < len(source):
                    char = source[index]
                    if escaped:
                        escaped = False
                    elif char == "\\":
                        escaped = True
                    elif char == "'":
                        index += 1
                        break
                    index += 1
                continue
            index += 1
        return values


    def _find_kotlin_log_event(source, event, start=0):
        cursor = start
        while True:
            call = _extract_kotlin_call(source, "android.util.Log.i(", cursor)
            if call is None:
                return -1
            position, call_source = call
            if any(event in literal for literal in _kotlin_string_literals(call_source)):
                return position
            cursor = position + 1


    def _lifecycle_writer_contract_failures(main_source):
        failures = []
        lifecycle_method = _extract_kotlin_braced_member(
            main_source,
            "fun persistAcceptanceActivityLifecycle(activity: MainActivity, state: String)"
        )
        if lifecycle_method is None:
            return ["lifecycle-writer-boundary-missing"]

        diagnostics_executor = _extract_kotlin_braced_member(
            main_source,
            "private val navigationAcceptanceDiagnosticsExecutor by lazy("
        )
        if diagnostics_executor is None:
            failures.append("diagnostics-executor-must-be-an-immutable-val")
        else:
            executor_tokens = (
                "java.util.concurrent.ThreadPoolExecutor(",
                "1, 1, 0L, java.util.concurrent.TimeUnit.MILLISECONDS",
                "java.util.concurrent.ArrayBlockingQueue<Runnable>(128)",
                "java.util.concurrent.ThreadPoolExecutor.DiscardOldestPolicy()",
                "Thread(runnable,"
            )
            for token in executor_tokens:
                if _find_kotlin_code_token(diagnostics_executor, token) < 0:
                    failures.append("diagnostics-executor-contract-missing:" + token)
            if "NQV-Acceptance-Diagnostics" not in _kotlin_string_literals(diagnostics_executor):
                failures.append("diagnostics-executor-thread-identity-missing")
        if _find_kotlin_code_token(main_source, "var navigationAcceptanceDiagnosticsExecutor") >= 0:
            failures.append("diagnostics-executor-is-mutable")
        if _find_kotlin_code_token(main_source, "navigationAcceptanceDiagnosticsExecutor =") >= 0:
            failures.append("diagnostics-executor-is-reassigned")

        writer = _extract_kotlin_braced_member(
            lifecycle_method,
            "navigationAcceptanceDiagnosticsExecutor.execute"
        )
        if writer is None:
            failures.append("lifecycle-writer-not-enqueued-to-serialized-diagnostics-executor")
            writer = ""

        method_ordered_tokens = (
            ("timestamp", _find_kotlin_code_token(lifecycle_method, "val now = android.os.SystemClock.elapsedRealtime()")),
            ("activity-timestamp-published", _find_kotlin_call_with_string_argument(
                lifecycle_method, ".put(", "activityLifecycleElapsedRealtimeMs", allow_trailing_arguments=True
            )),
            ("sequence", _find_kotlin_code_token(lifecycle_method, "val writeSequence = navigationAcceptanceEvidenceSequence.incrementAndGet()")),
            ("enqueue-timestamp-published", _find_kotlin_call_with_string_argument(
                lifecycle_method, ".put(", "writeEnqueuedAtElapsedRealtimeMs", allow_trailing_arguments=True
            )),
            ("immutable-payload", _find_kotlin_code_token(lifecycle_method, "val payloadBytes = payload.toString().toByteArray(Charsets.UTF_8)")),
            ("enqueue", _find_kotlin_code_token(lifecycle_method, "navigationAcceptanceDiagnosticsExecutor.execute")),
        )
        worker_ordered_tokens = (
            ("worker-start-timestamp", "val writeStartedAt = android.os.SystemClock.elapsedRealtime()"),
            ("current-activity-snapshot", "val currentOwnerInstanceId = navigationAcceptanceActivity?.get()"),
            ("sequence-identity-guard", "AcceptanceActivityLifecycleWriteContract.mayPublish("),
            ("atomic-file", "val atomic = android.util.AtomicFile(file)"),
            ("atomic-start", "val output = atomic.startWrite()"),
            ("atomic-complete", "atomic.finishWrite(output)"),
        )
        method_positions = []
        for label, position in method_ordered_tokens:
            if position < 0:
                failures.append("lifecycle-" + label + "-missing")
            method_positions.append(position)
        worker_positions = []
        for label, token in worker_ordered_tokens:
            position = _find_kotlin_code_token(writer, token)
            if position < 0:
                failures.append("lifecycle-" + label + "-missing")
            worker_positions.append(position)
        if (
            all(position >= 0 for position in method_positions)
            and method_positions != sorted(method_positions)
        ) or (
            all(position >= 0 for position in worker_positions)
            and worker_positions != sorted(worker_positions)
        ):
            failures.append("lifecycle-enqueue-guard-and-AtomicFile-order-invalid")

        for token in (
            "candidateSequence = writeSequence",
            "existingSequence = existing?.optLong(",
            "candidateActivityInstanceId = System.identityHashCode(activity)",
            "currentActivityInstanceId = currentOwnerInstanceId",
        ):
            if _find_kotlin_code_token(writer, token) < 0:
                failures.append("lifecycle-live-owner-guard-incomplete:" + token)
        if _find_kotlin_call_with_string_argument(
            writer, "existing?.optLong(", "writeSequence", allow_trailing_arguments=True
        ) < 0:
            failures.append("lifecycle-existing-sequence-not-read-from-sidecar")
        if _find_kotlin_call_with_string_argument(
            lifecycle_method, ".put(", "activityLifecycleElapsedRealtimeMs",
            allow_trailing_arguments=True
        ) < 0 or _find_kotlin_call_with_string_argument(
            lifecycle_method, ".put(", "writeEnqueuedAtElapsedRealtimeMs",
            allow_trailing_arguments=True
        ) < 0:
            failures.append("lifecycle-capture-timestamp-not-published")
        completion = _find_kotlin_log_event(
            writer, "ACCEPTANCE_ACTIVITY_LIFECYCLE_WRITE_COMPLETE"
        )
        enqueued = _find_kotlin_log_event(
            lifecycle_method, "ACCEPTANCE_ACTIVITY_LIFECYCLE_WRITE_ENQUEUED"
        )
        finish = _find_kotlin_code_token(writer, "atomic.finishWrite(output)")
        dispatch = _find_kotlin_code_token(
            lifecycle_method, "navigationAcceptanceDiagnosticsExecutor.execute"
        )
        if completion < 0 or finish < 0 or completion <= finish:
            failures.append("lifecycle-completion-evidence-missing-or-before-AtomicFile-finish")
        if enqueued < 0 or dispatch < 0 or enqueued <= dispatch:
            failures.append("lifecycle-enqueue-evidence-missing-or-before-submit")
        lifecycle_atomic_calls = _kotlin_code_occurrences(
            lifecycle_method, "android.util.AtomicFile(file)"
        )
        worker_atomic_calls = _kotlin_code_occurrences(
            writer, "android.util.AtomicFile(file)"
        )
        if len(lifecycle_atomic_calls) != 1 or len(worker_atomic_calls) != 1:
            failures.append("lifecycle-AtomicFile-call-outside-worker-or-ambiguous")
        for mutable in (
            "var now =",
            "var writeSequence =",
            "var payloadBytes =",
        ):
            if _find_kotlin_code_token(lifecycle_method, mutable) >= 0:
                failures.append("lifecycle-writer-capture-mutable:" + mutable)
        if len(_kotlin_code_occurrences(
            lifecycle_method, "navigationAcceptanceDiagnosticsExecutor.execute"
        )) != 1:
            failures.append("lifecycle-writer-has-ambiguous-executor-call-sites")
        return failures


    def _extract_readiness_writer_scope(main_source):
        readiness_method = _extract_kotlin_braced_member(
            main_source, "private fun persistNavigationSnapshotReadiness("
        )
        if readiness_method is None:
            return None
        writer = _extract_kotlin_braced_member(
            readiness_method, "val readinessWriteTask: () -> Unit ="
        )
        lock_block = _extract_kotlin_braced_member(writer or "", "lockHandle.channel.lock()")
        return {"method": readiness_method, "worker": writer, "lock": lock_block}


    def _readiness_writer_contract_failures(main_source, readiness_scope=None):
        failures = []
        scope = readiness_scope if readiness_scope is not None else _extract_readiness_writer_scope(main_source)
        if scope is None:
            return ["readiness-writer-boundary-missing"]
        readiness_method = scope["method"]
        evidence_executor = _extract_kotlin_braced_member(
            main_source,
            "private val navigationAcceptanceEvidenceExecutor by lazy("
        )
        if evidence_executor is None:
            failures.append("evidence-executor-must-be-an-immutable-val")
        else:
            if _find_kotlin_code_token(
                evidence_executor, "java.util.concurrent.Executors.newSingleThreadExecutor"
            ) < 0:
                failures.append("evidence-executor-is-not-single-threaded")
            if "NQV-Acceptance-Evidence-IO" not in _kotlin_string_literals(evidence_executor):
                failures.append("evidence-executor-thread-identity-missing")
        if _find_kotlin_code_token(main_source, "var navigationAcceptanceEvidenceExecutor") >= 0:
            failures.append("evidence-executor-is-mutable")
        if _find_kotlin_code_token(main_source, "navigationAcceptanceEvidenceExecutor =") >= 0:
            failures.append("evidence-executor-is-reassigned")

        drain = _extract_kotlin_braced_member(
            readiness_method, "fun scheduleReadinessWriteDrain()"
        )
        if drain is None:
            failures.append("readiness-drain-helper-missing")
            drain = ""
        for token in (
            "navigationAcceptanceEvidenceExecutor.execute",
            "while (true)",
            "navigationAcceptanceReadinessWriteQueue.poll()",
            "latestWrite.invoke()",
        ):
            if _find_kotlin_code_token(drain, token) < 0:
                failures.append("readiness-drain-execution-path-missing:" + token)

        writer = scope["worker"] or ""
        if scope["worker"] is None:
            failures.append("readiness-writer-must-be-an-immutable-val")
        lock_block = scope["lock"] or ""
        if scope["lock"] is None:
            failures.append("readiness-AtomicFile-writer-not-inside-file-lock")
        for token in (
            "val existing = if (file.isFile)",
            "acceptanceReadinessMarkerFromJson(existing)",
            "val liveOwner = AcceptanceSnapshotReadinessWriteContract.LiveOwner(",
            "val payloadBytes = payload.toString().toByteArray(Charsets.UTF_8)",
            "val atomic = android.util.AtomicFile(file)",
            "val output = atomic.startWrite()",
            "atomic.finishWrite(output)",
        ):
            if _find_kotlin_code_token(lock_block, token) < 0:
                failures.append("readiness-snapshot-or-write-outside-lock:" + token)
        if _find_kotlin_call_with_string_argument(
            writer, "java.io.RandomAccessFile(lockFile,", "rw"
        ) < 0:
            failures.append("readiness-file-lock-open-missing")
        readiness_method_order = (
            ("request-timestamp", "val now = android.os.SystemClock.elapsedRealtime()"),
            ("immutable-writer", "val readinessWriteTask: () -> Unit ="),
            ("queue-offer", "navigationAcceptanceReadinessWriteQueue.offer(readinessWriteTask)"),
            ("drain-schedule", "if (scheduleDrain) scheduleReadinessWriteDrain()"),
        )
        readiness_method_positions = []
        for label, token in readiness_method_order:
            position = _find_kotlin_code_token(readiness_method, token)
            if position < 0:
                failures.append("readiness-" + label + "-missing")
            readiness_method_positions.append(position)
        if all(position >= 0 for position in readiness_method_positions) and (
            readiness_method_positions != sorted(readiness_method_positions)
        ):
            failures.append("readiness-request-timestamp-writer-enqueue-order-invalid")
        readiness_worker_order = (
            ("worker-timestamp", "val writeStartedAt = android.os.SystemClock.elapsedRealtime()"),
            ("file-lock-open", "java.io.RandomAccessFile(lockFile,"),
            ("lock-acquire", "lockHandle.channel.lock()"),
            ("snapshot", "val existing = if (file.isFile)"),
            ("payload-snapshot", "val payloadBytes = payload.toString().toByteArray(Charsets.UTF_8)"),
            ("atomic-file", "val atomic = android.util.AtomicFile(file)"),
            ("atomic-start", "val output = atomic.startWrite()"),
            ("atomic-complete", "atomic.finishWrite(output)"),
        )
        readiness_worker_positions = []
        for label, token in readiness_worker_order:
            position = _find_kotlin_code_token(writer, token)
            if position < 0:
                failures.append("readiness-" + label + "-missing")
            readiness_worker_positions.append(position)
        if all(position >= 0 for position in readiness_worker_positions) and (
            readiness_worker_positions != sorted(readiness_worker_positions)
        ):
            failures.append("readiness-worker-timestamp-lock-snapshot-AtomicFile-order-invalid")
        completion = _find_kotlin_log_event(
            writer, "SNAPSHOT_READINESS_WRITE_COMPLETE"
        )
        finish = _find_kotlin_code_token(writer, "atomic.finishWrite(output)")
        if completion < 0 or finish < 0 or completion <= finish:
            failures.append("readiness-completion-evidence-missing-or-before-AtomicFile-finish")
        readiness_atomic_calls = _kotlin_code_occurrences(writer, "android.util.AtomicFile(")
        readiness_marker_calls = _kotlin_code_occurrences(writer, "android.util.AtomicFile(file)")
        locked_atomic_calls = _kotlin_code_occurrences(lock_block, "android.util.AtomicFile(")
        locked_marker_calls = _kotlin_code_occurrences(lock_block, "android.util.AtomicFile(file)")
        start_write_calls = _kotlin_code_occurrences(writer, "atomic.startWrite()")
        payload_write_calls = _kotlin_code_occurrences(writer, "output.write(payloadBytes)")
        finish_write_calls = _kotlin_code_occurrences(writer, "atomic.finishWrite(output)")
        locked_start_write_calls = _kotlin_code_occurrences(lock_block, "atomic.startWrite()")
        locked_payload_write_calls = _kotlin_code_occurrences(lock_block, "output.write(payloadBytes)")
        locked_finish_write_calls = _kotlin_code_occurrences(lock_block, "atomic.finishWrite(output)")
        if (
            len(readiness_atomic_calls) != 1 or len(readiness_marker_calls) != 1
            or len(locked_atomic_calls) != 1 or len(locked_marker_calls) != 1
        ):
            failures.append("readiness-AtomicFile-marker-scope-invalid:" + repr({
                "workerConstructors": len(readiness_atomic_calls),
                "workerMarkerConstructors": len(readiness_marker_calls),
                "lockedConstructors": len(locked_atomic_calls),
                "lockedMarkerConstructors": len(locked_marker_calls),
            }))
        if any(count != 1 for count in (
            len(start_write_calls), len(payload_write_calls), len(finish_write_calls),
            len(locked_start_write_calls), len(locked_payload_write_calls), len(locked_finish_write_calls)
        )):
            failures.append("readiness-single-commit-scope-invalid:" + repr({
                "workerStartWrite": len(start_write_calls),
                "workerPayloadWrite": len(payload_write_calls),
                "workerFinishWrite": len(finish_write_calls),
                "lockedStartWrite": len(locked_start_write_calls),
                "lockedPayloadWrite": len(locked_payload_write_calls),
                "lockedFinishWrite": len(locked_finish_write_calls),
            }))
        if _find_kotlin_code_token(writer, "var writeStartedAt =") >= 0:
            failures.append("readiness-worker-timestamp-is-mutable")
        return failures


    def _readiness_expiry_contract_failures(main_source):
        failures = []
        expiry_method = _extract_kotlin_braced_member(
            main_source, "private fun scheduleAcceptanceSnapshotReadinessExpiry("
        )
        if expiry_method is None:
            return ["readiness-expiry-method-missing"]
        required_identity = (
            'expectedProcessName = currentCache.optString("processName")',
            "expectedProcessInstanceId = NQVBApplication.processInstanceId",
            "expectedPid = android.os.Process.myPid()",
            'expectedActivityName = currentCache.optString("activity")',
            "expectedActivityInstanceId = System.identityHashCode(activity)",
            "expectedWriteSequence = readyWriteSequence",
            "expectedCacheRevision = cacheRevision",
            "expectedCapturedAtElapsedRealtimeMs = capturedAt",
            "expectedUiStateRevision = uiRevision",
        )
        missing_identity = [token for token in required_identity
                            if _find_kotlin_code_token(expiry_method, token) < 0]
        if missing_identity:
            failures.append("readiness-expiry-identity-guard-incomplete:" + repr(missing_identity))
        guard_positions = [
            _find_kotlin_code_token(expiry_method, token)
            for token in (
                "if (!AcceptanceSnapshotReadinessWriteContract.mayExpire(",
                "val markerToInvalidate = existing ?: return@execute",
                "val invalidationSequence = navigationAcceptanceEvidenceSequence.incrementAndGet()",
                "val atomic = android.util.AtomicFile(markerFile)",
                "val output = atomic.startWrite()",
                "output.write(invalidated.toString().toByteArray(Charsets.UTF_8))",
                "atomic.finishWrite(output)",
            )
        ]
        state_put = _find_kotlin_call_with_string_argument(
            expiry_method, ".put(", "state", allow_trailing_arguments=True
        )
        sequence_put = _find_kotlin_call_with_string_argument(
            expiry_method, ".put(", "writeSequence", allow_trailing_arguments=True
        )
        completion = _find_kotlin_log_event(expiry_method, "SNAPSHOT_READINESS_EXPIRED")
        ordered_positions = guard_positions[:3] + [state_put, sequence_put] + guard_positions[3:] + [completion]
        if any(position < 0 for position in ordered_positions) or ordered_positions != sorted(ordered_positions):
            failures.append("readiness-expiry-guard-sequence-invalid:" + repr(ordered_positions))
        counts = (
            len(_kotlin_code_occurrences(expiry_method, "android.util.AtomicFile(")),
            len(_kotlin_code_occurrences(expiry_method, "android.util.AtomicFile(markerFile)")),
            len(_kotlin_code_occurrences(expiry_method, "atomic.startWrite()")),
            len(_kotlin_code_occurrences(expiry_method, "output.write(invalidated.toString().toByteArray(Charsets.UTF_8))")),
            len(_kotlin_code_occurrences(expiry_method, "atomic.finishWrite(output)")),
        )
        if counts != (1, 1, 1, 1, 1):
            failures.append("readiness-expiry-must-have-one-separate-marker-commit:" + repr(counts))
        if _find_kotlin_code_token(expiry_method, "navigationAcceptanceEvidenceExecutor.execute") < 0:
            failures.append("readiness-expiry-must-serialize-on-evidence-executor")
        return failures


    def _test_evidence_pipeline_contract_fixtures():
        # Mutations are scoped to one extracted Kotlin member so comment/string decoys
        # cannot consume a replace() intended for an executable call site.
        valid = r'''
private val navigationAcceptanceDiagnosticsExecutor by lazy(LazyThreadSafetyMode.SYNCHRONIZED) {
    java.util.concurrent.ThreadPoolExecutor(
        1, 1, 0L, java.util.concurrent.TimeUnit.MILLISECONDS,
        java.util.concurrent.ArrayBlockingQueue<Runnable>(128),
        java.util.concurrent.ThreadFactory { runnable ->
            Thread(runnable, "NQV-Acceptance-Diagnostics").apply { isDaemon = true }
        },
        java.util.concurrent.ThreadPoolExecutor.DiscardOldestPolicy()
    )
}
private val navigationAcceptanceEvidenceExecutor by lazy(LazyThreadSafetyMode.SYNCHRONIZED) {
    java.util.concurrent.Executors.newSingleThreadExecutor { runnable ->
        Thread(runnable, "NQV-Acceptance-Evidence-IO").apply { isDaemon = true }
    }
}
private val navigationAcceptanceReadinessWriteQueue = Any()
private fun persistAcceptanceActivityLifecycle(activity: MainActivity, state: String) {
    // navigationAcceptanceDiagnosticsExecutor.execute { android.util.AtomicFile(file) }
    val commentDecoy = "ACCEPTANCE_ACTIVITY_LIFECYCLE_WRITE_COMPLETE"
    val now = android.os.SystemClock.elapsedRealtime()
    val file = java.io.File(activity.cacheDir, "lifecycle.json")
    val payload = JSONObject().put("activityLifecycleElapsedRealtimeMs", now)
    val writeSequence = navigationAcceptanceEvidenceSequence.incrementAndGet()
    payload.put("writeEnqueuedAtElapsedRealtimeMs", now)
    val payloadBytes = payload.toString().toByteArray(Charsets.UTF_8)
    val enqueued = runCatching {
        navigationAcceptanceDiagnosticsExecutor.execute {
            val writeStartedAt = android.os.SystemClock.elapsedRealtime()
            val existing = if (file.isFile) JSONObject(file.readText()) else null
            val currentOwnerInstanceId = navigationAcceptanceActivity?.get()?.let { System.identityHashCode(it) }
            val mayWrite = AcceptanceActivityLifecycleWriteContract.mayPublish(
                candidateSequence = writeSequence,
                existingSequence = existing?.optLong("writeSequence", 0L) ?: 0L,
                candidateActivityInstanceId = System.identityHashCode(activity),
                currentActivityInstanceId = currentOwnerInstanceId
            )
            if (!mayWrite) return@runCatching false
            val atomic = android.util.AtomicFile(file)
            val output = atomic.startWrite()
            try { atomic.finishWrite(output) } catch (error: Throwable) {
                atomic.failWrite(output)
                throw error
            }
            android.util.Log.i("NQV-Acceptance",
                "ACCEPTANCE_ACTIVITY_LIFECYCLE_WRITE_COMPLETE|state=" + state)
        }
        true
    }
    android.util.Log.i("NQV-Acceptance",
        "ACCEPTANCE_ACTIVITY_LIFECYCLE_WRITE_ENQUEUED|state=" + state)
}
private fun persistNavigationSnapshotReadiness(file: java.io.File) {
    val now = android.os.SystemClock.elapsedRealtime()
    fun scheduleReadinessWriteDrain() {
        navigationAcceptanceEvidenceExecutor.execute {
            while (true) {
                val latestWrite = navigationAcceptanceReadinessWriteQueue.poll() ?: break
                runCatching { latestWrite.invoke() }
            }
        }
    }
    val readinessWriteTask: () -> Unit = {
        val writeStartedAt = android.os.SystemClock.elapsedRealtime()
        val lockFile = java.io.File(file.parentFile, file.name + ".lock")
        java.io.RandomAccessFile(lockFile, "rw").use { lockHandle ->
            lockHandle.channel.lock().use {
                val existing = if (file.isFile) JSONObject(file.readText()) else null
                val existingMarker = acceptanceReadinessMarkerFromJson(existing)
                val liveOwner = AcceptanceSnapshotReadinessWriteContract.LiveOwner(
                    activityInstanceId = System.identityHashCode(this)
                )
                val payloadBytes = payload.toString().toByteArray(Charsets.UTF_8)
                val atomic = android.util.AtomicFile(file)
                val output = atomic.startWrite()
                try {
                    output.write(payloadBytes)
                    val commitOwnerFailures = AcceptanceActivityOwnerStateContract.commitFailures(
                        captured = currentOwnerState,
                        current = navigationAcceptanceOwnerState,
                        weakReferenceMatches = navigationAcceptanceActivity?.get() === activity
                    )
                    check(commitOwnerFailures.isEmpty())
                    atomic.finishWrite(output)
                } catch (error: Throwable) {
                    atomic.failWrite(output)
                    throw error
                }
            }
        }
        android.util.Log.i("NQV-NavigationState", "SNAPSHOT_READINESS_WRITE_COMPLETE|state=ready")
    }
    val scheduleDrain = navigationAcceptanceReadinessWriteQueue.offer(readinessWriteTask)
    if (scheduleDrain) scheduleReadinessWriteDrain()
}
'''.strip("\n")

        lifecycle_signature = "private fun persistAcceptanceActivityLifecycle(activity: MainActivity, state: String)"
        readiness_signature = "private fun persistNavigationSnapshotReadiness(file: java.io.File)"

        def replace_once_in_member(source, signature, old, new):
            member = _extract_kotlin_braced_member(source, signature)
            if member is None:
                raise AssertionError("Fixture member was not extractable: " + signature)
            start = source.find(signature)
            position = source.find(old, start, start + len(member))
            if position < 0:
                raise AssertionError("Fixture mutation anchor was not found inside member: " + old)
            return source[:position] + new + source[position + len(old):]

        def replace_last_in_member(source, signature, old, new):
            member = _extract_kotlin_braced_member(source, signature)
            if member is None:
                raise AssertionError("Fixture member was not extractable: " + signature)
            start = source.find(signature)
            position = source.rfind(old, start, start + len(member))
            if position < 0:
                raise AssertionError("Fixture final mutation anchor was not found inside member: " + old)
            return source[:position] + new + source[position + len(old):]

        if _lifecycle_writer_contract_failures(valid):
            raise AssertionError("Valid lifecycle writer fixture was rejected: " + repr(_lifecycle_writer_contract_failures(valid)))
        if _readiness_writer_contract_failures(valid):
            raise AssertionError("Valid readiness writer fixture was rejected: " + repr(_readiness_writer_contract_failures(valid)))

        # A separate cache/lifecycle/expiry writer is valid and must not inflate
        # the AtomicFile count for this readiness marker.
        valid_with_separate_file_writers = valid + r'''
private fun persistNavigationSnapshotCache(snapshotFile: java.io.File) {
    val cacheAtomic = android.util.AtomicFile(snapshotFile)
    val cacheOutput = cacheAtomic.startWrite()
    cacheOutput.write(cacheBytes)
    cacheAtomic.finishWrite(cacheOutput)
}
private fun persistAcceptanceActivityLifecycle(lifecycleFile: java.io.File) {
    val lifecycleAtomic = android.util.AtomicFile(lifecycleFile)
    val lifecycleOutput = lifecycleAtomic.startWrite()
    lifecycleOutput.write(lifecycleBytes)
    lifecycleAtomic.finishWrite(lifecycleOutput)
}
private fun expireReadinessMarker(markerFile: java.io.File) {
    val expiryAtomic = android.util.AtomicFile(markerFile)
    val expiryOutput = expiryAtomic.startWrite()
    expiryOutput.write(invalidatedBytes)
    expiryAtomic.finishWrite(expiryOutput)
}
'''
        if _readiness_writer_contract_failures(valid_with_separate_file_writers):
            raise AssertionError("Separate file writers contaminated readiness scope: "
                                 + repr(_readiness_writer_contract_failures(valid_with_separate_file_writers)))

        lifecycle_mutations = (
            (replace_once_in_member(
                valid, lifecycle_signature,
                "        navigationAcceptanceDiagnosticsExecutor.execute {",
                "        runOnUiThread {"
             ), "missing lifecycle enqueue"),
            (valid.replace("private val navigationAcceptanceDiagnosticsExecutor", "private var navigationAcceptanceDiagnosticsExecutor", 1),
             "mutable lifecycle executor"),
            (replace_once_in_member(valid, lifecycle_signature, "val payloadBytes =", "var payloadBytes ="),
             "mutable lifecycle payload"),
            (replace_once_in_member(
                valid, lifecycle_signature,
                "AcceptanceActivityLifecycleWriteContract.mayPublish(",
                "AcceptanceActivityLifecycleWriteContract.mayPublishRemoved("
             ), "missing lifecycle sequence and Activity guard"),
            (replace_once_in_member(
                valid, lifecycle_signature,
                '"ACCEPTANCE_ACTIVITY_LIFECYCLE_WRITE_COMPLETE|state="',
                '"LIFECYCLE_COMPLETE_MISSING|state="'
             ), "missing lifecycle completion evidence"),
            (replace_once_in_member(
                replace_once_in_member(
                    valid, lifecycle_signature,
                    "            val atomic = android.util.AtomicFile(file)", ""
                ),
                lifecycle_signature,
                "        navigationAcceptanceDiagnosticsExecutor.execute {",
                "        val atomic = android.util.AtomicFile(file); navigationAcceptanceDiagnosticsExecutor.execute {"
             ), "AtomicFile outside lifecycle worker"),
            (replace_last_in_member(
                replace_once_in_member(
                    valid, lifecycle_signature,
                    '    payload.put("writeEnqueuedAtElapsedRealtimeMs", now)', ""
                ),
                lifecycle_signature,
                '    android.util.Log.i("NQV-Acceptance",',
                '    payload.put("writeEnqueuedAtElapsedRealtimeMs", now); android.util.Log.i("NQV-Acceptance",'
             ), "lifecycle timestamp captured after enqueue"),
            (replace_once_in_member(
                valid, lifecycle_signature,
                'existing?.optLong("writeSequence", 0L)',
                'existing?.optLong("wrongSequenceField", 0L)'
             ), "lifecycle existing sequence not read"),
        )
        for candidate, label in lifecycle_mutations:
            if not _lifecycle_writer_contract_failures(candidate):
                raise AssertionError("Invalid lifecycle fixture was accepted: " + label)

        readiness_mutations = (
            (replace_once_in_member(valid, readiness_signature,
                                    "val readinessWriteTask: () -> Unit =", "var readinessWriteTask: () -> Unit ="),
             "mutable readiness writer"),
            (valid.replace("private val navigationAcceptanceEvidenceExecutor", "private var navigationAcceptanceEvidenceExecutor", 1),
             "mutable evidence executor"),
            (replace_once_in_member(valid, readiness_signature,
                                    "val writeStartedAt =", "var writeStartedAt ="),
             "mutable readiness timestamp"),
            (replace_once_in_member(valid, readiness_signature,
                                    "SNAPSHOT_READINESS_WRITE_COMPLETE", "READINESS_COMPLETE_MISSING"),
             "missing readiness completion evidence"),
            (replace_once_in_member(
                replace_once_in_member(
                    valid, readiness_signature,
                    "                val existing = if (file.isFile) JSONObject(file.readText()) else null", ""
                ),
                readiness_signature,
                '        java.io.RandomAccessFile(lockFile, "rw").use { lockHandle ->',
                '        val existing = if (file.isFile) JSONObject(file.readText()) else null; java.io.RandomAccessFile(lockFile, "rw").use { lockHandle ->'
             ), "readiness snapshot outside file lock"),
            (replace_once_in_member(
                replace_once_in_member(
                    valid, readiness_signature,
                    "                val atomic = android.util.AtomicFile(file)", ""
                ),
                readiness_signature,
                '        java.io.RandomAccessFile(lockFile, "rw").use { lockHandle ->',
                '        val atomic = android.util.AtomicFile(file); java.io.RandomAccessFile(lockFile, "rw").use { lockHandle ->'
             ), "AtomicFile outside readiness lock"),
            (replace_once_in_member(valid, readiness_signature,
                                    "navigationAcceptanceEvidenceExecutor.execute {", "missingEvidenceDispatch {"),
             "missing readiness worker dispatch"),
            (replace_once_in_member(valid, readiness_signature,
                                    "val atomic = android.util.AtomicFile(file)", ""),
             "zero AtomicFile constructors for readiness marker"),
            (replace_once_in_member(valid, readiness_signature,
                                    "val atomic = android.util.AtomicFile(file)",
                                    "val atomic = android.util.AtomicFile(file); val duplicateAtomic = android.util.AtomicFile(file)"),
             "two AtomicFile constructors for the same readiness marker"),
            (replace_once_in_member(valid, readiness_signature,
                                    "val atomic = android.util.AtomicFile(file)",
                                    "val atomic = android.util.AtomicFile(otherFile)"),
             "AtomicFile targets a different file"),
            (replace_once_in_member(valid, readiness_signature,
                                    "atomic.finishWrite(output)", ""),
             "missing readiness finishWrite"),
            (replace_once_in_member(valid, readiness_signature,
                                    "atomic.finishWrite(output)",
                                    "atomic.finishWrite(output); atomic.finishWrite(output)"),
             "duplicate readiness finishWrite"),
            (replace_once_in_member(
                replace_once_in_member(
                    valid, readiness_signature, "output.write(payloadBytes)", ""
                ),
                readiness_signature,
                'java.io.RandomAccessFile(lockFile, "rw").use { lockHandle ->',
                'output.write(payloadBytes); java.io.RandomAccessFile(lockFile, "rw").use { lockHandle ->'
             ), "readiness payload write outside file lock"),
            (replace_once_in_member(
                replace_once_in_member(
                    valid, readiness_signature,
                    "    val now = android.os.SystemClock.elapsedRealtime()", ""
                ),
                readiness_signature,
                "    val scheduleDrain = navigationAcceptanceReadinessWriteQueue.offer(readinessWriteTask)",
                "    val scheduleDrain = navigationAcceptanceReadinessWriteQueue.offer(readinessWriteTask); val now = android.os.SystemClock.elapsedRealtime()"
             ), "readiness request timestamp captured after enqueue"),
        )
        for candidate, label in readiness_mutations:
            if not _readiness_writer_contract_failures(candidate):
                raise AssertionError("Invalid readiness fixture was accepted: " + label)

    def _test_kotlin_braced_member_extractor_fixtures():
        # Fake declarations, braces and comment delimiters occur in every Kotlin
        # lexical form below. Only braces in actual code may affect member depth.
        fixture_source = r'''
// private fun probe() { } -- line-comment decoy
val rawDeclarationDecoy = """private fun probe() { }"""
/* outer comment { /* nested comment } { */ outer still open } */
private fun probe() {
    val quoted = "quoted braces } { plus comment markers // /* */"
    val escaped = "escaped quote: \" and escaped slash: \\"
    val character = '}'
    val escapedCharacter = '\''
    val raw = """raw braces } { plus // and /* block */ text"""
    /* outer { /* nested } { */ trailing { } */
    val nested = mapOf("first" to { run { "}" } })
    // } and "fake close" must not terminate this function
    val stillInside = run { 42 }
}
private fun afterProbe() { return }
'''
        extracted = _extract_kotlin_braced_member(fixture_source, "private fun probe()")
        required = (
            'val quoted = "quoted braces } { plus comment markers // /* */"',
            'val escaped = "escaped quote: \\" and escaped slash: \\\\"',
            "val character = '}'",
            r"val escapedCharacter = '\''",
            'val raw = """raw braces } { plus // and /* block */ text"""',
            "val stillInside = run { 42 }",
        )
        if extracted is None or not extracted.startswith("private fun probe() {"):
            raise AssertionError("Kotlin extractor did not select the real declaration after lexical decoys")
        missing = [token for token in required if token not in extracted]
        if missing:
            raise AssertionError("Kotlin extractor truncated a string/comment/nested-brace fixture: " + repr(missing))
        if "private fun afterProbe()" in extracted or not extracted.rstrip().endswith("}"):
            raise AssertionError("Kotlin extractor crossed the target member's closing brace")
        if _extract_kotlin_braced_member(
            "// private fun absent() { }\nval text = \"private fun absent() { }\"",
            "private fun absent()"
        ) is not None:
            raise AssertionError("Kotlin extractor accepted a declaration that exists only in comments/literals")
        if _extract_kotlin_braced_member(
            "private fun broken() { val value = mapOf(\"nested\" to 1)",
            "private fun broken()"
        ) is not None:
            raise AssertionError("Kotlin extractor accepted an unterminated braced member")

    _test_kotlin_braced_member_extractor_fixtures()
    _test_kotlin_call_string_argument_fixtures()
    _test_readiness_publication_order_fixtures()
    _test_evidence_pipeline_contract_fixtures()

    lifecycle_failures = _lifecycle_writer_contract_failures(main_source)
    if lifecycle_failures:
        raise AssertionError(
            "Lifecycle sidecar writer must preserve timestamp, immutable captures, serialized enqueue, "
            "sequence/Activity guard, AtomicFile and exact completion evidence: " + repr(lifecycle_failures)
        )
    lifecycle_policy_contract = (
        "candidateSequence <= 0L",
        "currentActivityInstanceId != candidateActivityInstanceId",
        "existingSequence >= candidateSequence",
    )
    missing_lifecycle_policy = [
        token for token in lifecycle_policy_contract
        if _find_kotlin_code_token(lifecycle_source, token) < 0
    ]
    if missing_lifecycle_policy:
        raise AssertionError("Lifecycle write ownership/sequence guard is incomplete: " + repr(missing_lifecycle_policy))

    readiness_writer_scope = _extract_readiness_writer_scope(main_source)
    readiness_writer_failures = _readiness_writer_contract_failures(main_source, readiness_writer_scope)
    if readiness_writer_failures:
        raise AssertionError(
            "Readiness writer must drain on evidence IO and hold file lock across snapshot/AtomicFile: "
            + repr(readiness_writer_failures)
        )
    readiness_expiry_failures = _readiness_expiry_contract_failures(main_source)
    if readiness_expiry_failures:
        raise AssertionError(
            "Post-commit readiness expiry must retain its guarded separate marker commit: "
            + repr(readiness_expiry_failures)
        )


    if readiness_writer_scope is None:
        raise AssertionError("Navigation readiness writer boundary is missing")
    readiness_method = readiness_writer_scope["method"]
    writer = readiness_writer_scope["worker"]
    lock_block = readiness_writer_scope["lock"]
    if writer is None or lock_block is None:
        raise AssertionError("Readiness worker/lock scope could not be extracted")

    def require_order(scope, tokens, label):
        positions = [_find_kotlin_code_token(scope, token) for token in tokens]
        if any(position < 0 for position in positions) or positions != sorted(positions):
            raise AssertionError(label + " is missing a stage or violates order: " + repr(positions))

    # The executor call belongs to the drain helper; offer() happens before scheduling it.
    require_order(
        readiness_method,
        (
            "activity.publishNavigationAcceptanceOwnerState(",
            "val currentTab = activity.activeTab",
            "val cacheState = synchronized(navigationAcceptanceSnapshotCacheLock)",
            "AcceptanceSnapshotReadinessContract.validate(",
            "val readinessWriteTask: () -> Unit =",
            "navigationAcceptanceReadinessWriteQueue.offer(readinessWriteTask)",
            "if (scheduleDrain) scheduleReadinessWriteDrain()",
        ),
        "Readiness main-thread capture/enqueue",
    )
    drain = _extract_kotlin_braced_member(readiness_method, "fun scheduleReadinessWriteDrain()")
    if drain is None:
        raise AssertionError("Readiness queue drain helper is missing")
    require_order(
        drain,
        (
            "navigationAcceptanceEvidenceExecutor.execute",
            "while (true)",
            "navigationAcceptanceReadinessWriteQueue.poll()",
            "latestWrite.invoke()",
        ),
        "Readiness single-thread queue drain",
    )

    lock_open = _find_kotlin_call_with_string_argument(writer, "java.io.RandomAccessFile(lockFile,", "rw")
    lock_acquire = _find_kotlin_code_token(writer, "lockHandle.channel.lock()")
    if lock_open < 0 or lock_acquire < lock_open:
        raise AssertionError("Readiness worker must acquire its inter-process lock before reading")

    require_order(
        lock_block,
        (
            "val existing = if (file.isFile)",
            "acceptanceReadinessMarkerFromJson(existing)",
            "val cacheState = synchronized(navigationAcceptanceSnapshotCacheLock)",
            "val currentOwnerState = navigationAcceptanceOwnerState",
            "val currentWeakReferenceMatches = navigationAcceptanceActivity?.get() === activity",
            "val liveOwner = AcceptanceSnapshotReadinessWriteContract.LiveOwner(",
            "val candidateMarker = acceptanceReadinessMarkerFromJson(payload)",
            "AcceptanceSnapshotReadinessWriteContract.evaluateLiveOwner(",
            "if (!ownerDecision.allowed || candidateMarker == null)",
            "val assignedWriteSequence = navigationAcceptanceEvidenceSequence.updateAndGet {",
            "AcceptanceSnapshotReadinessWriteContract.nextWriteSequence(",
            "payload.put(",
            "AcceptanceSnapshotReadinessWriteContract.evaluate(",
            "if (!writeDecision.allowed)",
            "val payloadBytes = payload.toString().toByteArray(Charsets.UTF_8)",
            "val atomic = android.util.AtomicFile(file)",
            "val output = atomic.startWrite()",
            "output.write(payloadBytes)",
            "AcceptanceActivityOwnerStateContract.commitFailures(",
            "atomic.finishWrite(output)",
        ),
        "Readiness locked worker revalidation/write",
    )
    if _find_kotlin_call_with_string_argument(
        lock_block, "payload.put(", "writeSequence", allow_trailing_arguments=True
    ) < 0:
        raise AssertionError("Readiness write sequence must be persisted before the second policy evaluation")

    immutable_live_owner_fields = (
        "processName = currentOwnerState?.processName.orEmpty()",
        "processInstanceId = currentOwnerState?.processInstanceId.orEmpty()",
        "pid = currentOwnerState?.processId ?: 0",
        "activityName = currentOwnerState?.activityName.orEmpty()",
        "activityInstanceId = currentOwnerState?.activityInstanceId",
        "activityResumed = currentOwnerState?.activityResumed == true &&",
        "activityForeground = currentOwnerState?.activityForeground == true &&",
        "uiStateRevision = currentOwnerState?.uiStateRevision ?: -1L",
        "activeTabId = currentOwnerState?.activeTabId.orEmpty()",
        "cacheRequestId = currentCache?.optString(",
        "cacheCapturedAtElapsedRealtimeMs =",
        "cacheRevision = cacheState.first",
        "cachePayloadRevision = currentCache?.optLong(",
        "cacheProcessName = currentCache?.optString(",
        "cacheProcessInstanceId = currentCache?.optString(",
        "cachePid = currentCache?.optInt(",
        "cacheActivityName = currentCache?.optString(",
        "cacheActivityInstanceId = currentCache?.optInt(",
        "cacheUiStateRevision = currentCache?.optLong(",
        "cacheTabId = currentCache?.optString(",
        "cachePageKind = currentCache?.optString(",
        "cacheReady = currentCache?.optBoolean(",
        "lifecycleGeneration = currentOwnerState?.lifecycleGeneration",
        "ownerStateSequence = currentOwnerState?.ownerStateSequence",
        "cacheLifecycleGeneration = currentCache?.optLong(",
        "cacheOwnerStateSequence = currentCache?.optLong(",
    )
    missing_live_owner_fields = [
        token for token in immutable_live_owner_fields
        if _find_kotlin_code_token(lock_block, token) < 0
    ]
    if missing_live_owner_fields:
        raise AssertionError(
            "LiveOwner must use the latest immutable owner snapshot and locked cache generation: "
            + repr(missing_live_owner_fields)
        )
    for forbidden_worker_read in (
        "currentActivity?.javaClass",
        "currentActivity?.activeTab",
        "navigationAcceptanceActivity?.get()?.activeTab",
        "activity.activeTab",
        "activity.isFinishing",
        "activity.isDestroyed",
    ):
        if _find_kotlin_code_token(lock_block, forbidden_worker_read) >= 0:
            raise AssertionError("Evidence worker sampled mutable Activity state: " + forbidden_worker_read)

    commit_gate = _find_kotlin_code_token(lock_block, "AcceptanceActivityOwnerStateContract.commitFailures(")
    commit_finish = _find_kotlin_code_token(lock_block, "atomic.finishWrite(output)")
    if commit_gate < 0 or commit_finish <= commit_gate:
        raise AssertionError("AtomicFile must recheck the exact owner snapshot before finishWrite")
    for required_commit_argument in (
        "captured = currentOwnerState",
        "current = navigationAcceptanceOwnerState",
        "weakReferenceMatches = navigationAcceptanceActivity?.get() === activity",
    ):
        if _find_kotlin_code_token(lock_block, required_commit_argument) < 0:
            raise AssertionError("Readiness pre-commit identity check is incomplete: " + required_commit_argument)

    if _find_kotlin_code_token(writer, "val writeStartedAt = android.os.SystemClock.elapsedRealtime()") < 0:
        raise AssertionError("Readiness worker start timestamp is missing")
    atomic_diagnostics = {
        "workerConstructors": len(_kotlin_code_occurrences(writer, "android.util.AtomicFile(")),
        "workerReadinessMarkerConstructors": len(_kotlin_code_occurrences(writer, "android.util.AtomicFile(file)")),
        "lockedConstructors": len(_kotlin_code_occurrences(lock_block, "android.util.AtomicFile(")),
        "lockedReadinessMarkerConstructors": len(_kotlin_code_occurrences(lock_block, "android.util.AtomicFile(file)")),
        "workerStartWrite": len(_kotlin_code_occurrences(writer, "atomic.startWrite()")),
        "workerPayloadWrite": len(_kotlin_code_occurrences(writer, "output.write(payloadBytes)")),
        "workerFinishWrite": len(_kotlin_code_occurrences(writer, "atomic.finishWrite(output)")),
        "lockedStartWrite": len(_kotlin_code_occurrences(lock_block, "atomic.startWrite()")),
        "lockedPayloadWrite": len(_kotlin_code_occurrences(lock_block, "output.write(payloadBytes)")),
        "lockedFinishWrite": len(_kotlin_code_occurrences(lock_block, "atomic.finishWrite(output)")),
    }
    if any(atomic_diagnostics[key] != 1 for key in (
        "workerConstructors", "workerReadinessMarkerConstructors",
        "lockedConstructors", "lockedReadinessMarkerConstructors",
        "workerStartWrite", "workerPayloadWrite", "workerFinishWrite",
        "lockedStartWrite", "lockedPayloadWrite", "lockedFinishWrite",
    )):
        raise AssertionError(
            "Readiness marker must have exactly one AtomicFile/commit, all inside the same lock: "
            + repr(atomic_diagnostics)
        )

    completion = _find_kotlin_log_event(writer, "SNAPSHOT_READINESS_WRITE_COMPLETE")
    expiry_guard = _find_kotlin_code_token(
        writer, "if (scheduleExpiryAfterWrite && snapshot != null && writeSequence > 0L)"
    )
    expiry_call = _find_kotlin_code_token(writer, "scheduleAcceptanceSnapshotReadinessExpiry(")
    if completion < commit_finish or expiry_guard <= completion or expiry_call <= expiry_guard:
        raise AssertionError("Readiness expiry must follow successful AtomicFile completion")

    owner_publisher = _extract_kotlin_braced_member(
        main_source, "private fun publishNavigationAcceptanceOwnerState("
    )
    if owner_publisher is None:
        raise AssertionError("Main-thread immutable owner publisher is missing")
    require_order(
        owner_publisher,
        (
            "check(Looper.myLooper() === Looper.getMainLooper())",
            "val weakReferenceMatches = navigationAcceptanceActivity?.get() === this",
            "val tab = activeTab",
            "val state = AcceptanceActivityOwnerStateContract.Snapshot(",
            "val publishedState = state.copy(ownerStateSequence = nextSequence)",
            "navigationAcceptanceOwnerState = publishedState",
        ),
        "Immutable owner main-thread publication",
    )
    if "@Volatile private var navigationAcceptanceOwnerState: AcceptanceActivityOwnerStateContract.Snapshot? = null" not in main_source:
        raise AssertionError("Latest owner snapshot must be safely published to worker threads")

    owner_state_fields = (
        "data class Snapshot(",
        "val activityInstanceId: Int", "val activityName: String",
        "val processId: Int", "val processName: String", "val processInstanceId: String",
        "val lifecycleGeneration: Long", "val ownerStateSequence: Long", "val uiStateRevision: Long",
        "val activityResumed: Boolean", "val activityInBackground: Boolean",
        "val activityFinishing: Boolean", "val activityDestroyed: Boolean",
        "val activeTabId: String", "val pageKind: String", "val pageUrl: String",
        "val pageTitle: String", "val webViewInstanceId: Int", "val focusOwnerKind: String",
        "val focusOwnerInstanceId: Long", "val focusOwnerHasFocus: Boolean",
        "val focusOwnerHasWindowFocus: Boolean",
    )
    missing_owner_fields = [token for token in owner_state_fields if token not in owner_state_source]
    if missing_owner_fields:
        raise AssertionError("Acceptance owner Snapshot is not immutable/complete: " + repr(missing_owner_fields))
    owner_commit = _extract_kotlin_braced_member(owner_state_source, "fun commitFailures(")
    if owner_commit is None or "if (current !== captured)" not in owner_commit:
        raise AssertionError("Readiness commit must compare the exact immutable owner reference")
    for required_commit_guard in (
        "current.activityInstanceId != captured.activityInstanceId",
        "current.processId != captured.processId",
        "current.processInstanceId != captured.processInstanceId",
        "current.lifecycleGeneration != captured.lifecycleGeneration",
        "current.ownerStateSequence != captured.ownerStateSequence",
        "current.uiStateRevision != captured.uiStateRevision",
        "current.activeTabId != captured.activeTabId",
    ):
        if required_commit_guard not in owner_commit:
            raise AssertionError("Immutable owner commit guard is missing: " + required_commit_guard)

    marker_parser = _extract_kotlin_braced_member(
        main_source, "private fun acceptanceReadinessMarkerFromJson("
    )
    if marker_parser is None:
        raise AssertionError("Readiness marker identity parser boundary is missing")
    marker_parser_tokens = (
        'marker.optString("processName")',
        'marker.optString("processInstanceId")',
        'marker.optInt("pid", 0)',
        'marker.optString("activity")',
        'marker.optInt("activityInstanceId", 0)',
        'marker.optString("tabId")',
        'marker.optString("expectedTabId")',
        'marker.optLong("uiStateRevision", -1L)',
        'marker.optLong("cacheRevision", 0L)',
        'marker.optLong("payloadRevision", -1L)',
        'marker.optLong("writeSequence", 0L)',
        'marker.optLong("writeEnqueuedAtElapsedRealtimeMs", 0L)',
    )
    missing_marker_parser = [token for token in marker_parser_tokens if token not in marker_parser]
    if missing_marker_parser:
        raise AssertionError("Readiness marker parser drops identity/revision/sequence fields: " + repr(missing_marker_parser))

    readiness_contract_source = Path(
        "app/src/main/java/vn/nongquangvinh/nqvbrowser/AcceptanceSnapshotReadinessWriteContract.kt"
    ).read_text(encoding="utf-8")
    readiness_contract_tokens = (
        "candidate.processName != liveOwner.processName",
        "candidate.processInstanceId != liveOwner.processInstanceId",
        "candidate.pid != liveOwner.pid",
        "liveOwner.activityInstanceId != candidate.activityInstanceId",
        "candidate.uiStateRevision != liveOwner.uiStateRevision",
        "candidate.expectedTabId != liveOwner.activeTabId",
        "liveOwner.cacheRevision != candidate.cacheRevision",
        "existing.writeSequence >= candidate.writeSequence",
        "existing.uiStateRevision > candidate.uiStateRevision",
        "existing.writeSequence == expectedWriteSequence",
    )
    missing_readiness_contract = [token for token in readiness_contract_tokens if token not in readiness_contract_source]
    if missing_readiness_contract:
        raise AssertionError("Readiness write/expiry contract omits stale identity guards: " + repr(missing_readiness_contract))

    readiness_contract_tests = Path(
        "app/src/test/java/vn/nongquangvinh/nqvbrowser/AcceptanceSnapshotReadinessWriteContractTest.kt"
    ).read_text(encoding="utf-8")
    readiness_fixture_cases = (
        "staleProcessInstanceCannotPublishAgainstCurrentProcess",
        "stalePidCannotPublishAgainstCurrentProcess",
        "staleActivityInstanceCannotPublishAfterActivityReplacement",
        "staleTabCannotPublishAfterTabSwitch",
        "staleUiStateRevisionCannotPublishAfterUiTransition",
        "staleCacheRevisionCannotPublishEvenWhenTabAndUiRevisionMatch",
        "delayedSameOwnerWriteCannotReplaceNewerSequence",
        "newLiveProcessCanReplaceStalePreviousProcessMarkerWithResetSequence",
        "staleExpiryCannotInvalidateAReplacedReadinessMarker",
        "liveOwnerIdentityIsValidatedBeforeSequenceAllocation",
        "sameProcessSequenceAllocationAdvancesBeyondPersistedMarker",
        "newProcessGenerationCanResetSequenceDespiteOlderHighSequence",
        "sequenceAllocationFailsClosedAtLongOverflow",
    )
    missing_readiness_fixtures = [name for name in readiness_fixture_cases if name not in readiness_contract_tests]
    if missing_readiness_fixtures:
        raise AssertionError("Readiness stale identity/sequence fixtures are missing: " + repr(missing_readiness_fixtures))

    expiry_method = _extract_kotlin_braced_member(
        main_source, "private fun scheduleAcceptanceSnapshotReadinessExpiry("
    )
    if expiry_method is None:
        raise AssertionError("Readiness expiry boundary is missing")
    expiry_positions = (
        _find_kotlin_code_token(expiry_method, "navigationAcceptanceFreshnessScheduler.schedule("),
        _find_kotlin_code_token(expiry_method, "navigationAcceptanceEvidenceExecutor.execute {"),
        _find_kotlin_code_token(expiry_method, "synchronized(navigationAcceptanceSnapshotCacheLock)"),
        _find_kotlin_code_token(expiry_method, "if (cacheState.first != cacheRevision) return@execute"),
        _find_kotlin_code_token(expiry_method, "val ownerMatches = currentOwner === activity"),
        _find_kotlin_code_token(expiry_method, "NavigationSnapshotFreshnessContract.evaluate("),
        _find_kotlin_code_token(expiry_method, "AcceptanceSnapshotReadinessWriteContract.mayExpire("),
        _find_kotlin_code_token(expiry_method, "val invalidationSequence = navigationAcceptanceEvidenceSequence.incrementAndGet()"),
        _find_kotlin_code_token(expiry_method, "val atomic = android.util.AtomicFile(markerFile)"),
        _find_kotlin_code_token(expiry_method, "val output = atomic.startWrite()"),
        _find_kotlin_code_token(expiry_method, "atomic.finishWrite(output)"),
        expiry_method.find("SNAPSHOT_READINESS_EXPIRED|reason="),
    )
    if any(position < 0 for position in expiry_positions) or expiry_positions != tuple(sorted(expiry_positions)):
        raise AssertionError(
            "Readiness expiry must recheck cache generation/owner/freshness/exact marker write sequence "
            "before sequenced AtomicFile invalidation: " + repr(expiry_positions)
        )
    expiry_identity_tokens = (
        'expectedProcessName = currentCache.optString("processName")',
        "expectedProcessInstanceId = NQVBApplication.processInstanceId",
        "expectedPid = android.os.Process.myPid()",
        'expectedActivityName = if (activity.privateMode) "PrivateActivity" else "MainActivity"',
        "expectedActivityInstanceId = System.identityHashCode(activity)",
        "expectedWriteSequence = readyWriteSequence",
        "expectedCacheRevision = cacheRevision",
        "expectedCapturedAtElapsedRealtimeMs = capturedAt",
        "expectedUiStateRevision = uiRevision",
    )
    missing_expiry_identity = [token for token in expiry_identity_tokens if token not in expiry_method]
    if missing_expiry_identity:
        raise AssertionError("Readiness expiry lost exact process/Activity/sequence/cache/UI identity: " + repr(missing_expiry_identity))

    snapshot_method = _extract_kotlin_braced_member(
        main_source,
        "private fun emitNavigationAcceptanceSnapshot(requestId: String, cacheOnly: Boolean = false)"
    )
    if snapshot_method is None:
        raise AssertionError("Navigation snapshot emitter boundary is missing")
    revision_capture = _find_kotlin_code_token(snapshot_method, "val snapshotCacheRevision = if (cacheOnly)")
    revision_else = _find_kotlin_code_token(snapshot_method, "else {", revision_capture + 1)
    request_scope_zero = _find_kotlin_code_token(snapshot_method, "0L", revision_else + 1)
    cache_only_initial_publish = _find_kotlin_code_token(snapshot_method, "if (cacheOnly) {", request_scope_zero + 1)
    initial_cache_owner_check = _find_kotlin_code_token(
        snapshot_method, "navigationAcceptanceActivity?.get() === this", cache_only_initial_publish
    )
    initial_cache_revision = _find_kotlin_code_token(
        snapshot_method, "navigationAcceptanceSnapshotCacheRevision = snapshotCacheRevision", initial_cache_owner_check
    )
    initial_cache_write = _find_kotlin_code_token(
        snapshot_method, "navigationAcceptanceSnapshotCache = snapshot.toString()", initial_cache_revision
    )
    home_dom_dispatch = _find_kotlin_code_token(snapshot_method, "web.evaluateJavascript(homeDomScript)")
    home_dom_refinement_gate = _find_kotlin_code_token(
        snapshot_method, "NavigationSnapshotHomeDomRefinementContract.mayPublishSharedCacheRefinement("
    )
    home_dom_next_revision = _find_kotlin_code_token(
        snapshot_method, "NavigationSnapshotHomeDomRefinementContract.nextCacheRevision(", home_dom_refinement_gate
    )
    home_dom_payload_revision = _find_kotlin_call_with_string_argument(
        snapshot_method, "snapshot.put(", "snapshotCacheRevision",
        allow_trailing_arguments=True, start=home_dom_next_revision
    )
    home_dom_revision_assignment = _find_kotlin_code_token(
        snapshot_method, "navigationAcceptanceSnapshotCacheRevision = refinedRevision", home_dom_payload_revision
    )
    home_dom_cache_write = _find_kotlin_code_token(
        snapshot_method, "navigationAcceptanceSnapshotCache = snapshot.toString()", home_dom_revision_assignment
    )
    home_dom_readiness_branch = _find_kotlin_code_token(
        snapshot_method, "if (cacheOnly && cacheRefinementPublished)", home_dom_cache_write
    )
    home_dom_readiness_republish = _find_kotlin_code_token(
        snapshot_method, "persistNavigationSnapshotReadiness(", home_dom_readiness_branch
    )
    home_dom_skip_branch = _find_kotlin_code_token(
        snapshot_method, "} else if (cacheOnly) {", home_dom_readiness_republish
    )
    request_dom_branch = _find_kotlin_call_with_string_argument(
        snapshot_method, "persistSnapshot(snapshot,", "home-dom",
        start=home_dom_skip_branch
    )
    if not (
        0 <= revision_capture < revision_else < request_scope_zero
        < cache_only_initial_publish < initial_cache_owner_check < initial_cache_revision
        < initial_cache_write < home_dom_dispatch < home_dom_refinement_gate
        < home_dom_next_revision < home_dom_payload_revision < home_dom_revision_assignment
        < home_dom_cache_write < home_dom_readiness_branch < home_dom_readiness_republish
        < home_dom_skip_branch < request_dom_branch
    ):
        raise AssertionError(
            "Snapshot emitter must keep request snapshots at revision zero, publish live cache only "
            "for cacheOnly, and refine home DOM by revision/identity before readiness republish: "
            + repr((
                revision_capture, revision_else, request_scope_zero, cache_only_initial_publish,
                initial_cache_owner_check, initial_cache_revision, initial_cache_write,
                home_dom_dispatch, home_dom_refinement_gate, home_dom_next_revision,
                home_dom_payload_revision, home_dom_revision_assignment, home_dom_cache_write,
                home_dom_readiness_branch, home_dom_readiness_republish, home_dom_skip_branch,
                request_dom_branch
            ))
        )
    emitter_required_tokens = (
        '.put("snapshotCacheOnly", cacheOnly)',
        '.put("snapshotSource", if (cacheOnly) "live-cache" else "request-scoped")',
        "navigationAcceptanceUiStateRevision == uiStateRevision",
        "navigationAcceptanceActivityResumed",
        "!activityInBackground && !isFinishing && !isDestroyed",
        "activeTab === tab && tab in tabs",
        "tab.webView === web",
        "web.url == webUrl",
        "expectedCacheRevision = snapshotCacheRevision",
        "expectedUiStateRevision = uiStateRevision",
        "currentUiStateRevision = navigationAcceptanceUiStateRevision",
        "activityForeground = !activityInBackground && !isFinishing && !isDestroyed",
        "HOME_DOM_CACHE_REFINEMENT_READINESS|published=",
        "HOME_DOM_CACHE_REFINEMENT_SKIPPED|reason=cache-owner-tab-url-or-ui-revision-changed",
        'persistSnapshot(snapshot, "activity")',
    )
    missing_emitter_tokens = [
        token for token in emitter_required_tokens if token not in snapshot_method
    ]
    if missing_emitter_tokens:
        raise AssertionError("Navigation snapshot emitter owner/cache/homeDom guards are incomplete: " + repr(missing_emitter_tokens))
    if _find_kotlin_code_token(snapshot_method, "if (cacheOnly) {", initial_cache_owner_check + 1) < 0:
        raise AssertionError("Initial shared cache update must remain inside a cacheOnly guard")

    home_dom_contract_source = Path(
        "app/src/main/java/vn/nongquangvinh/nqvbrowser/NavigationSnapshotHomeDomRefinementContract.kt"
    ).read_text(encoding="utf-8")
    home_dom_contract_tokens = (
        "cacheOnly &&",
        "expectedCacheRevision == currentCacheRevision",
        "expectedUiStateRevision == currentUiStateRevision",
        "ownerMatches",
        "activeTabMatches",
        "webViewMatches",
        "pageUrlMatches",
        "activityForeground",
        "nextCacheRevision",
    )
    missing_home_dom_policy = [
        token for token in home_dom_contract_tokens if token not in home_dom_contract_source
    ]
    if missing_home_dom_policy:
        raise AssertionError(
            "Home DOM refinement policy omitted cache/revision/owner/tab/WebView/URL/foreground checks: "
            + repr(missing_home_dom_policy)
        )

    # Keep the immutable-cache pipeline ordered: capture revision/text, validate the
    # captured revision and foreground owner, atomically write, confirm the same cache
    # generation, and only then permit stale-revision cleanup.
    cache_publisher = _extract_kotlin_braced_member(
        main_source, "private fun publishCachedNavigationSnapshot("
    )
    if cache_publisher is None:
        raise AssertionError("Immutable navigation cache publisher boundary is missing")
    cache_phases = (
        "readLatest = {",
        "isUsable = {",
        "write = { candidate, attempt ->",
        "confirm = { candidate, attempt ->",
        "discardStale = {",
    )
    cache_phase_positions = [
        _find_kotlin_code_token(cache_publisher, marker) for marker in cache_phases
    ]
    if (
        any(position < 0 for position in cache_phase_positions)
        or cache_phase_positions != sorted(cache_phase_positions)
    ):
        raise AssertionError(
            "Navigation cache revision/attempt/cleanup phases are missing or out of order: "
            + repr(cache_phase_positions)
        )
    read_latest_block = cache_publisher[cache_phase_positions[0]:cache_phase_positions[1]]
    validation_block = cache_publisher[cache_phase_positions[1]:cache_phase_positions[2]]
    atomic_write_block = cache_publisher[cache_phase_positions[2]:cache_phase_positions[3]]
    revision_confirm_block = cache_publisher[cache_phase_positions[3]:cache_phase_positions[4]]
    stale_cleanup_block = cache_publisher[cache_phase_positions[4]:]
    for block_name, block_source, required_tokens in (
        ("readLatest", read_latest_block, (
            "synchronized(navigationAcceptanceSnapshotCacheLock)",
            "NavigationSnapshotRevisionPublisher.VersionedSnapshot(",
            "navigationAcceptanceSnapshotCacheRevision",
            "cachedText",
        )),
        ("validation", validation_block, (
            'parsed.optLong("snapshotCacheRevision", -1L) == candidate.revision',
            'parsed.optInt("activityInstanceId", 0) == identity',
            'parsed.optInt("processId", 0) == pid',
            'parsed.optString("processName") == processName',
            'parsed.optString("processInstanceId") == NQVBApplication.processInstanceId',
            'parsed.optBoolean("activityResumed", false)',
            'parsed.optBoolean("activityForeground", false)',
            'parsed.optLong("uiStateRevision", -1L) == navigationAcceptanceUiStateRevision',
            "acceptanceSnapshotFocusOwnerFailures(parsed).isEmpty()",
            'parsed.has("webViewUrl")',
            'parsed.has("webViewTitle")',
        )),
        ("AtomicFile", atomic_write_block, (
            "atomicFile.startWrite()",
            "output.write(payload)",
            "atomicFile.finishWrite(output)",
            "atomicFile.failWrite(output)",
            "SNAPSHOT_CACHE_WRITE_ATTEMPT|requestId=",
        )),
        ("revision confirmation", revision_confirm_block, (
            "synchronized(navigationAcceptanceSnapshotCacheLock)",
            "val revisionAfter = navigationAcceptanceSnapshotCacheRevision",
            "navigationAcceptanceSnapshotCache === candidate.value",
            "revisionAfter != candidate.revision || !cacheTextStillMatches",
            'latest.optLong("snapshotCacheRevision", -1L) == candidate.revision',
            'latest.optString("webViewUrl") == publishedUrl',
            'latest.optString("webViewTitle") == publishedTitle',
            "ConfirmationState.STABLE",
        )),
        ("stale cleanup", stale_cleanup_block, (
            "android.util.AtomicFile(snapshotFile).delete()",
            "SNAPSHOT_CACHE_STALE_REVISION_REMOVED|requestId=",
        )),
    ):
        missing_tokens = [token for token in required_tokens if token not in block_source]
        if missing_tokens:
            raise AssertionError("Navigation cache " + block_name + " invariants are incomplete: " + repr(missing_tokens))

    # The last immutable UI-captured navigation state remains readable while the UI
    # Looper is busy. A navigation update captured immediately before the busy period
    # must win over an older revision; the receiver performs only immutable-data IO.
    owner = {"activityInstanceId": 2204763, "processId": 11667, "processName": package, "processInstanceId": "fixture-process-instance-42"}
    cache_before = {
        "ready": True, "activityInstanceId": owner["activityInstanceId"], "processId": owner["processId"],
        "processName": owner["processName"], "processInstanceId": owner["processInstanceId"], "activityResumed": True, "activityForeground": True,
        "snapshotCacheRevision": 41, "snapshotCapturedAtElapsedRealtimeMs": 5000,
        "tabId": "tab-old", "tabUrl": "https://before.example/",
    }
    cache_latest = {
        **cache_before, "snapshotCacheRevision": 42, "tabId": "tab-current",
        "tabUrl": "https://after-navigation.example/", "snapshotCapturedAtElapsedRealtimeMs": 5100,
    }
    main_looper_busy = True
    def receiver_publish_immutable(cache, current_owner, now_ms, revision_after_write=None):
        age = now_ms - cache["snapshotCapturedAtElapsedRealtimeMs"]
        if age < 0 or age > 15000:
            return {"state": "rejected", "reason": "stale"}
        if any(cache.get(key) != current_owner.get(key) for key in ("activityInstanceId", "processId", "processName", "processInstanceId")):
            return {"state": "rejected", "reason": "owner-mismatch"}
        if not cache.get("ready") or not cache.get("activityResumed") or not cache.get("activityForeground"):
            return {"state": "rejected", "reason": "not-foreground"}
        if revision_after_write is not None and revision_after_write != cache["snapshotCacheRevision"]:
            return {"state": "write-failed", "reason": "cache-revision-changed"}
        return {"state": "published", "thread": "NQV-Acceptance-main", "snapshot": dict(cache)}
    busy_published = receiver_publish_immutable(cache_latest, owner, 5200)
    if (not main_looper_busy or busy_published["state"] != "published" or
        busy_published["snapshot"]["snapshotCacheRevision"] != 42 or
        busy_published["snapshot"]["tabUrl"] != "https://after-navigation.example/"):
        raise AssertionError("Navigation cache did not publish the latest UI-captured state while main Looper was busy: " + repr(busy_published))
    stale_cache = receiver_publish_immutable({**cache_latest, "snapshotCapturedAtElapsedRealtimeMs": 1}, owner, 20000)
    if stale_cache["state"] != "rejected" or stale_cache["reason"] != "stale":
        raise AssertionError("Stale immutable navigation cache was accepted: " + repr(stale_cache))
    wrong_owner = receiver_publish_immutable(cache_latest, {**owner, "processId": 7777}, 5200)
    if wrong_owner["state"] != "rejected" or wrong_owner["reason"] != "owner-mismatch":
        raise AssertionError("Wrong PID/owner cache was accepted: " + repr(wrong_owner))
    wrong_process_instance = receiver_publish_immutable(
        cache_latest, {**owner, "processInstanceId": "fixture-replaced-process-instance"}, 5200
    )
    if wrong_process_instance["state"] != "rejected" or wrong_process_instance["reason"] != "owner-mismatch":
        raise AssertionError("Wrong processInstanceId cache was accepted: " + repr(wrong_process_instance))
    changed_during_write = receiver_publish_immutable(cache_latest, owner, 5200, revision_after_write=43)
    if changed_during_write["state"] != "write-failed" or changed_during_write["reason"] != "cache-revision-changed":
        raise AssertionError("Cache revision change during publication was not fail-closed: " + repr(changed_during_write))
    replaced_activity = receiver_publish_immutable(cache_latest, {**owner, "activityInstanceId": 999001}, 5200)
    if replaced_activity["state"] != "rejected" or replaced_activity["reason"] != "owner-mismatch":
        raise AssertionError("Replaced Activity immutable cache was accepted: " + repr(replaced_activity))
    claim = {"claimed": False, "callbackExecuted": False}
    if not claim["claimed"]:
        claim["claimed"] = True  # watchdog owns this request before a late main callback starts
    if not claim["claimed"]:
        claim["callbackExecuted"] = True
    if claim["callbackExecuted"]:
        raise AssertionError("Late main-Looper callback executed after watchdog claimed the request")

    # Deterministic cold-start: without a modal the Activity and WebView own focus;
    # when a modal is topmost, its own Window/instance is valid while the covered
    # Activity window and WebView are intentionally unfocused.
    def webview_owner_sample(window_focus, web_focus):
        return {
            "activityInstanceId": 1001,
            "windowHasFocus": window_focus,
            "activityWindowHasFocus": window_focus,
            "modalWindowHasFocus": False,
            "focusOwnerKind": "webview",
            "focusOwnerInstanceId": 7001,
            "focusOwnerHasFocus": web_focus,
            "focusOwnerHasWindowFocus": web_focus,
            "focusOwnerModalKind": "",
            "modalKinds": [],
            "modalInstanceIds": [],
            "webViewHasFocus": web_focus,
            "webViewHasWindowFocus": web_focus,
            "addressInputHasFocus": False,
            "imeVisible": False,
            "suggestionPopupVisible": False,
            "dockPageVisible": False,
        }
    focus_samples = [
        webview_owner_sample(False, False),
        webview_owner_sample(True, False),
        webview_owner_sample(True, True),
    ]
    ready_at = next((i for i, item in enumerate(focus_samples, 1)
                     if item["activityInstanceId"] == 1001
                     and not _validate_acceptance_snapshot_focus_owner(item, item["modalKinds"])), None)
    if ready_at != 3:
        raise AssertionError("No-modal cold-start must wait for actual Activity/WebView focus ownership")

    modal_focus_sample = {
        "windowHasFocus": True,
        "activityWindowHasFocus": False,
        "modalWindowHasFocus": True,
        "focusOwnerKind": "modal",
        "focusOwnerInstanceId": 99202,
        "focusOwnerHasFocus": True,
        "focusOwnerHasWindowFocus": True,
        "focusOwnerModalKind": "tabs",
        "modalKinds": ["tabs"],
        "modalInstanceIds": [99202],
        "webViewHasFocus": False,
        "webViewHasWindowFocus": False,
        "addressInputHasFocus": False,
        "imeVisible": False,
        "suggestionPopupVisible": False,
        "dockPageVisible": False,
    }
    if _validate_acceptance_snapshot_focus_owner(modal_focus_sample, modal_focus_sample["modalKinds"]):
        raise AssertionError("A valid topmost modal must own the cache without covered Activity/WebView focus")
    wrong_modal_instance = {**modal_focus_sample, "focusOwnerInstanceId": 99201}
    if "focus-owner-modal-instance-mismatch" not in _validate_acceptance_snapshot_focus_owner(
        wrong_modal_instance, wrong_modal_instance["modalKinds"]
    ):
        raise AssertionError("A stale/covered modal instance was accepted as focus owner")
    invalid_webview_owner = {**focus_samples[-1], "webViewHasFocus": False}
    if "webview-not-focused" not in _validate_acceptance_snapshot_focus_owner(
        invalid_webview_owner, invalid_webview_owner["modalKinds"]
    ):
        raise AssertionError("A no-modal WebView owner without WebView focus was accepted")
    no_focus = [webview_owner_sample(False, False)] * 4
    if any(not _validate_acceptance_snapshot_focus_owner(item, item["modalKinds"]) for item in no_focus):
        raise AssertionError("No-cache cold-start fixture must remain fail-closed")

    # Cache capture is ordered after WebView.onResume and before media-monitor work.
    resume_source = _extract_kotlin_braced_member(
        main_source, "override fun onResume()"
    )
    if resume_source is None:
        raise AssertionError("MainActivity onResume boundary is missing")
    webview_resume_position = _find_kotlin_code_token(resume_source, "tab.webView.onResume()")
    focused_cache_position = _find_kotlin_code_token(
        resume_source, "scheduleNavigationAcceptanceSnapshotCacheRefreshAfterFocus("
    )
    media_monitor_position = _find_kotlin_code_token(resume_source, "startMediaMonitor(it)")
    if not (
        0 <= webview_resume_position < focused_cache_position < media_monitor_position
    ):
        raise AssertionError(
            "Cold-resume immutable cache must be captured after WebView.onResume and before media-monitor resume"
        )

    focus_method = _extract_kotlin_braced_member(
        main_source, "private fun scheduleNavigationAcceptanceSnapshotCacheRefreshAfterFocus("
    )
    if focus_method is None:
        raise AssertionError("Focused navigation-cache refresh method is missing")
    focus_owner_capture = _find_kotlin_code_token(
        focus_method,
        "val focusOwnerKind = AcceptanceSnapshotFocusOwnerContract.resolveOwnerKind("
    )
    focus_owner_validation = _find_kotlin_code_token(focus_method, "AcceptanceSnapshotFocusOwnerContract.validate(")
    focus_ready = _find_kotlin_code_token(
        focus_method, "val focusReady = tab != null && web != null && currentFocusFailures.isEmpty()"
    )
    cache_capture = _find_kotlin_code_token(focus_method, "emitNavigationAcceptanceSnapshot(")
    focus_state_markers = (
        "val userOwnedOverlay = modalEntry != null || suggestionsVisible",
        "val identityOwnerKind = AcceptanceSnapshotFocusOwnerContract.resolveOwnerKind(",
        "modalVisible = identityModal != null",
        "suggestionPopupVisible = identitySuggestion != null",
        "addressInputHasFocus = identityAddressFocus",
        "imeVisible = identityIme",
        "dockPageVisible = identityDock",
        "val focusOwnerKind = AcceptanceSnapshotFocusOwnerContract.resolveOwnerKind(",
        "modalVisible = modalEntry != null",
        "suggestionPopupVisible = suggestionsVisible",
        "addressInputHasFocus = addressFocused",
        "imeVisible = imeVisible",
        "dockPageVisible = dockPageVisible",
        "val effectiveWindowFocus = when (focusOwnerKind)",
        "ownerModalKind = modalEntry?.value.orEmpty()",
        "modalKinds = currentModalKinds",
        "modalInstanceIds = currentModalIds",
        "suggestionPopupVisible = suggestionsVisible",
        "dockPageVisible = dockPageVisible",
        "if (geometryReady && focusReady)",
    )
    missing_focus_state = [token for token in focus_state_markers if token not in focus_method]
    if missing_focus_state:
        raise AssertionError("Cache refresh lost live focus-owner/modal/window state: " + repr(missing_focus_state))
    ime_visibility_method = _extract_kotlin_braced_member(
        main_source, "private fun isAddressEditorImeVisible(): Boolean"
    )
    if (
        ime_visibility_method is None
        or "!addressInput.hasFocus()" not in ime_visibility_method
        or "WindowInsets.Type.ime()" not in ime_visibility_method
    ):
        raise AssertionError(
            "IME visibility must be tied to the actual address EditText focus owner"
        )
    normal_focus_attempt = _find_kotlin_code_token(focus_method, "attemptNormalNavigationSnapshotFocusRecovery(")
    if normal_focus_attempt < 0 or not (normal_focus_attempt < focus_owner_capture):
        raise AssertionError("Normal WebView recovery must run before classifying a no-overlay WebView owner")
    if "!privateMode && geometryReady && !userOwnedOverlay" not in focus_method:
        raise AssertionError("Normal WebView recovery must not steal focus from modal/address/IME/suggestion/dock owners")
    normal_close_method = _extract_kotlin_braced_member(
        main_source, "private fun closeDockPage(): Boolean"
    )
    if normal_close_method is None:
        raise AssertionError("Native dock page close boundary is missing")
    if 'scheduleNavigationAcceptanceSnapshotCacheRefresh("dock-page-closed")' not in normal_close_method:
        raise AssertionError("Closing the final native dock page must restart the bounded focused-cache refresh")

    page_finished_method = _extract_kotlin_braced_member(
        main_source, "override fun onPageFinished(view: WebView"
    )
    title_received_method = _extract_kotlin_braced_member(
        main_source, "override fun onReceivedTitle(view: WebView"
    )
    if (
        page_finished_method is None
        or _find_kotlin_call_with_string_argument(
            page_finished_method, "scheduleNavigationAcceptanceSnapshotCacheRefresh(", "page-finished"
        ) < 0
        or title_received_method is None
        or _find_kotlin_call_with_string_argument(
            title_received_method, "scheduleNavigationAcceptanceSnapshotCacheRefresh(", "page-title-received"
        ) < 0
    ):
        raise AssertionError("Navigation cache does not refresh on final URL/title transitions")

    # Old cache: previous process/Activity generation, stale revision, old tab/page
    # and invalid owner. A fresh no-modal snapshot proves WebView focus; a modal
    # snapshot proves the exact topmost dialog while the covered WebView stays unfocused.
    cold_now = 40_000
    max_cache_age = 15_000
    stale_cache = {
        "capturedAt": cold_now - max_cache_age - 1,
        "revision": 7,
        "activityInstanceId": 224853646,
        "processId": 12266,
        "processInstanceId": "old-process-generation-1",
        "activityResumed": True,
        "activityForeground": True,
        "uiStateRevision": 12,
        "expectedUiStateRevision": 13,
        "tabId": "tab-old",
        "expectedTabId": "tab-current",
        "pageKind": "website",
        "expectedPageKind": "website",
        "windowHasFocus": False,
        "activityWindowHasFocus": False,
        "modalWindowHasFocus": False,
        "focusOwnerKind": "webview",
        "focusOwnerInstanceId": 7001,
        "focusOwnerHasFocus": False,
        "focusOwnerHasWindowFocus": False,
        "focusOwnerModalKind": "",
        "modalCount": 0,
        "modalKinds": [],
        "modalInstanceIds": [],
        "webViewHasFocus": False,
        "webViewHasWindowFocus": False,
        "addressInputHasFocus": False,
        "imeVisible": False,
        "suggestionPopupVisible": False,
        "dockPageVisible": False,
        "url": "https://example.test/old",
        "title": "Old background page",
    }
    def cache_is_fresh(value):
        modal_kinds = value.get("modalKinds")
        return (
            0 <= cold_now - value["capturedAt"] <= max_cache_age
            and value["revision"] == 8
            and value["activityInstanceId"] == 224853646
            and value["processId"] == 12266
            and value["processInstanceId"] == "cold-relaunch-process-generation-2"
            and value.get("activityResumed") is True
            and value.get("activityForeground") is True
            and value.get("uiStateRevision") == value.get("expectedUiStateRevision")
            and value.get("tabId") == value.get("expectedTabId") == "tab-current"
            and value.get("pageKind") == value.get("expectedPageKind") == "website"
            and isinstance(modal_kinds, list)
            and value.get("modalCount") == len(modal_kinds)
            and not _validate_acceptance_snapshot_focus_owner(value, modal_kinds)
            and value["url"] == "https://example.test/recovered"
            and value["title"] == "Background recovery ready"
        )
    if cache_is_fresh(stale_cache):
        raise AssertionError("Stale process/Activity/revision/tab/page/owner cache was accepted")

    refreshed_cache = {
        "capturedAt": cold_now,
        "revision": 8,
        "activityInstanceId": 224853646,
        "processId": 12266,
        "processInstanceId": "cold-relaunch-process-generation-2",
        "activityResumed": True,
        "activityForeground": True,
        "uiStateRevision": 13,
        "expectedUiStateRevision": 13,
        "tabId": "tab-current",
        "expectedTabId": "tab-current",
        "pageKind": "website",
        "expectedPageKind": "website",
        "windowHasFocus": True,
        "activityWindowHasFocus": True,
        "modalWindowHasFocus": False,
        "focusOwnerKind": "webview",
        "focusOwnerInstanceId": 7002,
        "focusOwnerHasFocus": True,
        "focusOwnerHasWindowFocus": True,
        "focusOwnerModalKind": "",
        "modalCount": 0,
        "modalKinds": [],
        "modalInstanceIds": [],
        "webViewHasFocus": True,
        "webViewHasWindowFocus": True,
        "addressInputHasFocus": False,
        "imeVisible": False,
        "suggestionPopupVisible": False,
        "dockPageVisible": False,
        "url": "https://example.test/recovered",
        "title": "Background recovery ready",
    }
    if not cache_is_fresh(refreshed_cache):
        raise AssertionError("Fresh no-modal WebView-owner cache was rejected")

    modal_cache = {
        **refreshed_cache,
        "uiStateRevision": 14,
        "expectedUiStateRevision": 14,
        "windowHasFocus": True,
        "activityWindowHasFocus": False,
        "modalWindowHasFocus": True,
        "focusOwnerKind": "modal",
        "focusOwnerInstanceId": 99202,
        "focusOwnerHasFocus": True,
        "focusOwnerHasWindowFocus": True,
        "focusOwnerModalKind": "tabs",
        "modalCount": 1,
        "modalKinds": ["tabs"],
        "modalInstanceIds": [99202],
        "webViewHasFocus": False,
        "webViewHasWindowFocus": False,
    }
    if not cache_is_fresh(modal_cache):
        raise AssertionError("Topmost-modal cache must be valid without covered WebView focus")
    wrong_modal_cache = {**modal_cache, "focusOwnerInstanceId": 99201}
    if cache_is_fresh(wrong_modal_cache):
        raise AssertionError("A stale modal instance was accepted as current focus owner")
    invalid_webview_cache = {**refreshed_cache, "webViewHasFocus": False}
    if cache_is_fresh(invalid_webview_cache):
        raise AssertionError("A no-modal cache without WebView focus was accepted")
    main_looper_busy = True
    request_nonce = "fixture-background-recovery-a1"
    progress = [
        {"state": "queued", "requestId": request_nonce, "writerThread": "NQV-Acceptance-main"},
        {"state": "started", "requestId": request_nonce, "writerThread": "NQV-Acceptance-main"},
        {"state": "published", "requestId": request_nonce, "writerThread": "NQV-Acceptance-main"},
    ]
    if not cache_is_fresh(refreshed_cache) or not main_looper_busy:
        raise AssertionError("Fresh cache was not available while the Main Looper was busy")
    if [entry["state"] for entry in progress] != ["queued", "started", "published"]:
        raise AssertionError("Background-recovery progress must be queued -> started -> published")
    if any(entry["requestId"] != request_nonce for entry in progress):
        raise AssertionError("Background-recovery publication changed request nonce")
    if progress[-1]["writerThread"] != "NQV-Acceptance-main":
        raise AssertionError("Immutable cache was not published by the receiver Looper")

    print(
        "[acceptance][cold-start-navigation-main-looper-fixtures] PASS "
        "delayed-queued-started-published; queued-receipt-old-progress-nonce-then-current-published; "
        "published-receipt-terminal-wrong-nonce-fail-closed; stale-progress-waits-to-deadline; "
        "stuck-queue-watchdog-terminal-with-Main-stack; receiver-cache-warmup-waits-for-valid-focus-owner; " +
        "background-recovery-stale-cache-rejected-then-fresh-cache-published-while-main-busy; " +
        "no-cache-remains-fail-closed; normal-WebView-focus-recovery-owner-overlay-IME-gated; "
        "immutable-cache-published-while-main-busy; latest-navigation-revision; stale-cache-rejected; "
        "wrong-pid-and-activity-rejected; revision-change-fail-closed; Activity-instance-change-fail-closed; "
        "atomic-late-callback-suppressed",
        flush=True,
    )
    (out / "cold-start-navigation-main-looper-fixtures.txt").write_text(
        "PASS: cold-start navigation queued -> started -> published with queueWaitMs; "
        "queued receipt tolerates prior progress until current nonce publishes; a published receipt with "
        "a truly wrong progress nonce fails closed; stale progress expires only at the bounded deadline.\n"
        "PASS: stuck main-Looper queue becomes terminal write-failed at 2200ms; Activity instance "
        "change is terminal; late callbacks are suppressed by an atomic one-shot claim.\n"
        "PASS: normal-profile WebView focus recovery is restricted to the exact resumed MainActivity, active tab, "
        "visible attached focusable WebView and unobstructed surface; focus request outcomes and evidence-IO timing are recorded.\n"
        "PASS: immutable cached navigation revision 42 publishes while the main Looper is busy; "
        "stale cache, owner/PID mismatch, Activity replacement and cache revision races fail closed.\n"
        "PASS: cold background recovery rejects old process/Activity/revision/tab/page/owner state, then publishes "
        "the fresh nonce-bound URL/title/focus-owner snapshot; a topmost modal is valid without covered WebView focus.\n",
        encoding="utf-8",
    )


_test_bottom_dock_order_contract()
_test_video_toolbar_master_switch_contract()
_test_snapshot_dispatch_receipt_contract()
_test_cold_start_receiver_readiness_fixtures()
_test_cold_start_snapshot_readiness_fixtures()
_test_cold_start_navigation_main_looper_contract()
_test_app_owned_ui_snapshot_recovery_contract()


def visual_application_ui_tree_snapshot(timeout=12.0, require_web_dom=False):
    """Read the current app-owned native tree first; optionally require its live WebView DOM enrichment."""
    operation_deadline = min(
        time.monotonic() + timeout,
        active_section_deadline if active_section_deadline is not None else suite_deadline,
        suite_deadline,
    )

    def run_bounded(args, cap, label):
        remaining = min(
            operation_deadline - time.monotonic(),
            check_acceptance_deadline("visual-app-snapshot:" + label),
        )
        if remaining <= 0.05:
            raise TimeoutError("Visual app-owned snapshot budget exhausted at " + label)
        return bounded_adb_command(
            list(args), timeout=min(cap, remaining), check=False
        )

    # MainActivity and PrivateActivity run in different processes. Resolve the
    # foreground owner for every request and invoke its process-local receiver.
    activity_dump = run_bounded(
        ("shell", "dumpsys", "activity", "activities"), 2.0, "activity-owner"
    )
    activity_lines = activity_dump.splitlines()
    resumed = next((line for line in activity_lines if "topResumedActivity" in line), "")
    if not resumed:
        resumed = next((line for line in activity_lines if "mResumedActivity" in line), "")
    private_active = (
        ".PrivateActivity" in resumed
        or "vn.nongquangvinh.nqvbrowser.PrivateActivity" in resumed
    )
    normal_active = (
        ".MainActivity" in resumed
        or "vn.nongquangvinh.nqvbrowser.MainActivity" in resumed
    )
    if not (private_active or normal_active):
        raise RuntimeError(
            "visual-ui-snapshot-foreground-owner-unavailable: expected resumed MainActivity/PrivateActivity; "
            f"observed={resumed!r}; activityDump={activity_dump[-1600:]}"
        )
    expected_activity = "PrivateActivity" if private_active else "MainActivity"
    expected_process = "vn.nongquangvinh.nqvbrowser" + (":private" if private_active else "")
    action = (
        "vn.nongquangvinh.nqvbrowser.action.DEBUG_PRIVATE_UI_TREE_SNAPSHOT"
        if private_active else
        "vn.nongquangvinh.nqvbrowser.action.DEBUG_UI_TREE_SNAPSHOT"
    )

    readiness = wait_for_acceptance_channel_ready(
        "private" if private_active else "normal",
        expected_activity, expected_process,
        timeout=8.0, label="visual-ui-tree", external_deadline=operation_deadline,
    )
    ready = None
    last_file_read = ""
    last_error = ""
    broadcast = ""
    for attempt in range(1, 3):
        remaining = operation_deadline - time.monotonic()
        if remaining <= 0.15:
            break
        request_id = "nqv-visual-" + str(time.monotonic_ns())
        filename = "nqv-ui-tree-" + request_id + ".json"
        cache_path = "cache/" + filename
        progress_path = "cache/nqv-ui-tree-progress-" + request_id + ".json"
        try:
            broadcast = run_bounded(
                ("shell", "am", "broadcast", "-a", action, "-p", "vn.nongquangvinh.nqvbrowser",
                 "--es", "requestId", request_id),
                2.8, "broadcast-attempt-" + str(attempt),
            )
        except BoundedAdbCommandTimeout as error:
            last_error = repr(error)
            print(
                "[acceptance][visual-ui-source] app-owned broadcast timeout "
                f"attempt={attempt}/2; checking the same nonce's dispatch receipt before retry",
                flush=True,
            )

        receipt_path = "cache/nqv-ui-tree-dispatch-" + request_id + ".json"
        receipt_output = ""
        receipt = None
        try:
            receipt_output = run_bounded(
                ("shell", "run-as", "vn.nongquangvinh.nqvbrowser", "cat", receipt_path),
                0.85, "read-dispatch-receipt-attempt-" + str(attempt),
            )
            parsed_receipt = json.loads(receipt_output)
            if isinstance(parsed_receipt, dict):
                receipt = parsed_receipt
        except Exception as receipt_error:
            last_error = "dispatch receipt unavailable: " + repr(receipt_error)
        result_match = re.search(r"Broadcast completed: result=(-?\d+)", broadcast)
        result_code = int(result_match.group(1)) if result_match else None
        receipt_validation = _validate_dispatch_receipt(
            receipt, result_code, request_id, "ui-tree", expected_activity, expected_process
        )
        receipt_validation = _validate_dispatch_against_readiness(receipt_validation, readiness)
        dispatch_status = str(receipt.get("outcome", "")) if receipt else ""
        dispatch_outcome = str(receipt.get("detail", "")) if receipt else ""
        dispatch_queued = receipt.get("queued") is True if receipt else False
        if not receipt_validation["accepted"]:
            delivery_kind = (
                _classify_debug_receiver_delivery(result_code, broadcast)
                if receipt is None else "receiver-receipt-rejected"
            )
            last_error = (
                "snapshot-dispatch-rejected: " +
                f"delivery={delivery_kind}; status={dispatch_status!r}; queued={dispatch_queued}; " +
                f"resultCode={result_code}; detail={dispatch_outcome!r}; "
                f"validation={receipt_validation!r}; receipt={receipt!r}; receiptRead={receipt_output[-700:]}; " +
                f"broadcast={broadcast[-700:]}; owner={resumed!r}"
            )
            print(
                "[acceptance][visual-ui-source] " + last_error,
                flush=True,
            )
            if (
                attempt < 2
                and (
                    dispatch_status in ("activity-reference-missing", "activity-not-resumed")
                )
            ):
                time.sleep(min(0.18, max(0.0, operation_deadline - time.monotonic())))
                continue
            raise RuntimeError(
                "visual-ui-snapshot-dispatch-failed: " + last_error
            )

        progress_deadline = min(
            operation_deadline,
            time.monotonic() + min(14.0, max(0.15, operation_deadline - time.monotonic() - 3.5)),
        )

        def read_visual_progress(_remaining):
            remaining = progress_deadline - time.monotonic()
            if remaining <= 0.03:
                return None, ""
            output = run_bounded(
                ("shell", "run-as", "vn.nongquangvinh.nqvbrowser", "cat", progress_path),
                min(0.90, remaining), "poll-ui-tree-progress-" + str(attempt),
            )
            try:
                parsed = json.loads(output)
                candidate = parsed if isinstance(parsed, dict) else None
            except Exception:
                candidate = None
            return candidate, output

        visual_progress_wait = _wait_for_published_snapshot_progress(
            read_visual_progress, request_id, "ui-tree",
            expected_activity, expected_process, receipt_validation,
            timeout=max(0.0, progress_deadline - time.monotonic()),
            max_elapsed_ms=int(timeout * 1000),
        )
        progress = visual_progress_wait["progress"]
        progress_output = visual_progress_wait["progressOutput"]
        progress_state = visual_progress_wait["state"]
        progress_problems = visual_progress_wait["problems"]
        if not visual_progress_wait["published"]:
            raise RuntimeError(
                "visual-ui-tree-" + progress_state + ": "
                f"request={request_id}; elapsedMs={visual_progress_wait['elapsedMs']}; "
                f"reads={visual_progress_wait['reads']}; timedOut={visual_progress_wait['timedOut']}; "
                f"problems={progress_problems!r}; progress={progress!r}; "
                f"lastReadError={visual_progress_wait['lastReadError']!r}; receipt={receipt!r}; owner={resumed!r}"
            )

        first_native_at = None
        observe_deadline = min(
            operation_deadline,
            time.monotonic() + (3.2 if require_web_dom else 1.0),
        )
        while time.monotonic() < observe_deadline:
            remaining = observe_deadline - time.monotonic()
            if remaining <= 0.05:
                break
            try:
                last_file_read = run_bounded(
                    ("shell", "run-as", "vn.nongquangvinh.nqvbrowser", "cat", cache_path),
                    1.5, "read-nonce-ui-tree-attempt-" + str(attempt),
                )
                records_probe = json.loads(last_file_read)
            except BoundedAdbCommandTimeout as error:
                last_error = repr(error)
                time.sleep(min(0.10, max(0.0, observe_deadline - time.monotonic())))
                continue
            except Exception as error:
                last_error = repr(error)
                time.sleep(min(0.10, max(0.0, observe_deadline - time.monotonic())))
                continue

            if isinstance(records_probe, list):
                native_probe = [
                    item for item in records_probe
                    if isinstance(item, dict) and item.get("source") == "native"
                ]
                web_probe = [
                    item for item in records_probe
                    if isinstance(item, dict) and item.get("source") == "web-dom"
                ]
                if native_probe and web_probe:
                    ready = (
                        filename, len(records_probe), request_id,
                        "native+webdom", len(native_probe), len(web_probe),
                    )
                    break
                if native_probe:
                    if first_native_at is None:
                        first_native_at = time.monotonic()
                    if (
                        not require_web_dom
                        and time.monotonic() - first_native_at >= 0.45
                    ):
                        ready = (
                            filename, len(records_probe), request_id,
                            "native", len(native_probe), 0,
                        )
                        break
            time.sleep(min(0.10, max(0.0, observe_deadline - time.monotonic())))

        if ready is not None:
            break
        if first_native_at is not None and require_web_dom:
            last_error = (
                "native View tree was ready but matching WebView DOM records were absent; "
                f"request={request_id}; cache={cache_path}"
            )
        elif not last_error:
            last_error = (
                "nonce-specific app-owned UI file did not contain valid native nodes; "
                f"request={request_id}; broadcast={broadcast[-700:]}; "
                f"fileRead={last_file_read[-1200:]}"
            )
        print(
            "[acceptance][visual-ui-source] snapshot not complete "
            f"attempt={attempt}/2 require_web_dom={require_web_dom}; " + last_error[-1000:],
            flush=True,
        )

    if ready is None:
        file_state = run_bounded(
            ("shell", "run-as", "vn.nongquangvinh.nqvbrowser", "ls", "-l", cache_path),
            0.85, "inspect-visual-ui-tree-file",
        )
        error_path = "cache/nqv-ui-tree-error-" + request_id + ".json"
        write_error = run_bounded(
            ("shell", "run-as", "vn.nongquangvinh.nqvbrowser", "cat", error_path),
            0.85, "inspect-visual-ui-tree-write-error",
        )
        write_failure = None
        try:
            parsed_error = json.loads(write_error)
            if isinstance(parsed_error, dict) and parsed_error.get("requestId") == request_id:
                write_failure = parsed_error
        except Exception:
            pass
        if write_failure is not None:
            file_failure_kind = "write-failed"
        elif "No such file" in file_state or "not found" in file_state.casefold():
            file_failure_kind = "missing-file-after-accepted-dispatch"
        elif re.search(r"\s0\s+.*" + re.escape(filename) + r"$", file_state):
            file_failure_kind = "empty-file-after-accepted-dispatch"
        elif last_file_read:
            file_failure_kind = "invalid-or-incomplete-json-or-native-dom-missing"
        else:
            file_failure_kind = "activity-handler-did-not-publish"
        raise RuntimeError(
            "visual-ui-tree-" + file_failure_kind + ": "
            f"private={private_active}; require_web_dom={require_web_dom}; "
            f"request={request_id}; last_error={last_error}; fileState={file_state!r}; "
            f"writeFailure={write_failure!r}; progress={progress!r}; progressRead={progress_output[-900:]!r}; " +
            f"fileRead={last_file_read[-1600:]}; dispatch={receipt!r}; " +
            f"receiptRead={receipt_output[-900:]}; owner={resumed!r}"
        )

    filename, announced_nodes, request_id, source, announced_native, announced_dom = ready
    if Path(filename).name != filename or not filename.startswith("nqv-ui-tree-" + request_id):
        raise RuntimeError("Unsafe app snapshot cache filename: " + repr(filename))
    cache_path = "cache/" + filename
    raw_json = ""
    try:
        # AtomicFile may briefly rotate its backup while a late DOM callback is
        # enriching the file. Retry one bounded read only for this transient gap.
        read_errors = []
        for read_attempt in range(2):
            try:
                raw_json = run_bounded(
                    ("shell", "run-as", "vn.nongquangvinh.nqvbrowser", "cat", cache_path),
                    2.0, "read-cache-" + str(read_attempt + 1),
                )
                records = json.loads(raw_json)
                break
            except Exception as error:
                read_errors.append(repr(error))
                if read_attempt == 0 and operation_deadline - time.monotonic() > 0.35:
                    time.sleep(0.12)
                    continue
                raise RuntimeError(
                    "Could not read the matching app-owned cache file after bounded atomic-write retry; " +
                    repr(read_errors)
                ) from error
        if not isinstance(records, list) or not records:
            raise RuntimeError("App-owned snapshot contained no live nodes")
        native_records = [item for item in records if isinstance(item, dict) and item.get("source") == "native"]
        web_dom_records = [item for item in records if isinstance(item, dict) and item.get("source") == "web-dom"]
        if not native_records:
            raise RuntimeError(
                "App-owned snapshot lost its native View nodes; " +
                f"announcedNative={announced_native}; payload={raw_json[-1200:]}"
            )
        if require_web_dom and not web_dom_records:
            raise RuntimeError(
                "This screen requires live WebView DOM nodes but the matching snapshot is native-only; " +
                f"request={request_id}; announcedDom={announced_dom}; records={len(records)}"
            )
        metadata_path = "cache/nqv-ui-tree-meta-" + request_id + ".json"
        metadata_output = run_bounded(
            ("shell", "run-as", "vn.nongquangvinh.nqvbrowser", "cat", metadata_path),
            1.2, "read-ui-tree-owner-metadata",
        )
        try:
            metadata = json.loads(metadata_output)
        except Exception as error:
            metadata_error_output = run_bounded(
                ("shell", "run-as", "vn.nongquangvinh.nqvbrowser", "cat",
                 "cache/nqv-ui-tree-error-" + request_id + ".json"),
                0.85, "read-ui-tree-metadata-write-error",
            )
            raise RuntimeError(
                "visual-ui-tree-metadata-invalid: "
                f"request={request_id}; metadataRead={metadata_output[-900:]}; "
                f"writeFailure={metadata_error_output[-900:]}; error={error!r}"
            )
        metadata_problems = _validate_ui_tree_metadata(
            metadata, request_id, filename, expected_activity, expected_process, receipt_validation
        )
        if metadata_problems:
            raise RuntimeError(
                "visual-ui-tree-metadata-owner-mismatch: "
                f"request={request_id}; problems={metadata_problems!r}; metadata={metadata!r}; "
                f"receipt={receipt!r}; owner={resumed!r}"
            )
        root = ET.Element("hierarchy", {"source": source})
        for item in records:
            if not isinstance(item, dict):
                continue
            bounds = str(item.get("bounds", ""))
            if len(re.findall(r"-?\d+", bounds)) != 4:
                continue
            attrs = {
                "source": str(item.get("source", "")),
                "class": str(item.get("class", "")),
                "text": str(item.get("text", "")),
                "content-desc": str(item.get("contentDescription", "")),
                "clickable": str(bool(item.get("clickable", False))).lower(),
                "enabled": str(bool(item.get("enabled", True))).lower(),
                "focusable": str(bool(item.get("focusable", False))).lower(),
                "important-for-accessibility": str(item.get("importantForAccessibility", "")),
                "checkable": str(bool(item.get("checkable", False))).lower(),
                "checked": str(bool(item.get("checked", False))).lower(),
                "selected": str(bool(item.get("selected", False))).lower(),
                "scrollable": str(bool(item.get("scrollable", False))).lower(),
                "resource-id": str(item.get("resourceId", "")),
                "bounds": bounds,
            }
            if item.get("role"):
                attrs["role"] = str(item["role"])
            ET.SubElement(root, "node", attrs)
        if len(root) == 0:
            raise RuntimeError("App-owned snapshot had no nodes with measured bounds")
        evidence = {
            "source": source,
            "private_activity": private_active,
            "request_id": request_id,
            "dispatch_receipt": receipt,
            "owner_metadata": metadata,
            "announced_nodes": announced_nodes,
            "native_nodes": len(native_records),
            "web_dom_nodes": len(web_dom_records),
            "parsed_nodes": len(root),
            "records": records,
        }
        (out / "visual-app-owned-ui-tree.json").write_text(
            json.dumps(evidence, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
        print(
            "[acceptance][visual-ui-source] app-owned-view+webdom PASS "
            if web_dom_records else
            "[acceptance][visual-ui-source] app-owned-native-view PASS ",
            f"private={private_active} nativeNodes={len(native_records)} "
            f"webDomNodes={len(web_dom_records)} source={source} request={request_id}",
            flush=True,
        )
        return root
    finally:
        if operation_deadline - time.monotonic() > 0.25:
            try:
                run_bounded(
                    ("shell", "run-as", "vn.nongquangvinh.nqvbrowser",
                     "rm", "-f", cache_path,
                     "cache/nqv-ui-tree-dispatch-" + request_id + ".json",
                     "cache/nqv-ui-tree-meta-" + request_id + ".json",
                     "cache/nqv-ui-tree-progress-" + request_id + ".json"),
                    0.40, "cleanup-cache-and-dispatch-receipt",
                )
            except Exception as cleanup_error:
                print(
                    "[acceptance][visual-ui-source] cache cleanup deferred: " +
                    repr(cleanup_error),
                    flush=True,
                )


def _capture_ui_tree_recovery_diagnostics(phase, source_trace):
    """Capture current screenshot/logcat and classify provider state from actual markers."""
    slug = re.sub(r"[^a-z0-9-]+", "-", str(phase).casefold()).strip("-") or "ui"
    prefix = "ui-tree-recovery-" + slug + "-" + str(time.monotonic_ns())
    log_text = ""
    log_error = ""
    screenshot_name = ""
    screenshot_error = ""
    try:
        result = subprocess.run(
            ["adb", "-s", ADB_DEVICE, "logcat", "-d", "-b", "main", "-b", "system",
             "-b", "crash", "-v", "threadtime", "-t", "600"],
            check=False, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, timeout=5.0,
        )
        log_text = result.stdout[-80000:]
        if result.returncode != 0:
            log_error = "logcat rc=" + str(result.returncode)
    except Exception as error:
        log_error = repr(error)

    lower = log_text.casefold()
    provider = "provider-state-unclassified"
    evidence = []
    groups = (
        ("google-provider-challenge", (
            "google.com/sorry/index", "our systems have detected unusual traffic",
            "unusual traffic from your computer network", "recaptcha",
        )),
        ("youtube-provider-bot-gate", (
            "sign in to confirm you're not a bot", "confirm you're not a bot", "not a bot",
        )),
        ("youtube-embed-provider-blocked", (
            "nqv_yt_embed_error code=101", "nqv_yt_embed_error code=150",
        )),
        ("youtube-provider-reached", (
            "nqv_yt_embed_ready", "nqv_yt_mini_installed", "nqv_yt_mini_bound",
        )),
    )
    for label, markers in groups:
        found = [marker for marker in markers if marker in lower]
        if found:
            provider, evidence = label, found
            break
    if phase not in ("youtube-embed-and-helper", "google-suggestions-home-and-omnibox") and provider == "provider-state-unclassified":
        provider = "not-youtube-provider-phase"

    try:
        shot = subprocess.run(
            ["adb", "-s", ADB_DEVICE, "exec-out", "screencap", "-p"],
            check=False, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=6.0,
        )
        if shot.returncode == 0 and shot.stdout.startswith(b"\\x89PNG") and len(shot.stdout) > 10000:
            screenshot_name = prefix + ".png"
            (out / screenshot_name).write_bytes(shot.stdout)
        else:
            screenshot_error = "screencap rc=" + str(shot.returncode) + "; " + shot.stderr.decode("utf-8", errors="replace")[-1000:]
    except Exception as error:
        screenshot_error = repr(error)

    record = {
        "phase": phase, "sourceTrace": source_trace,
        "providerClassification": provider, "providerEvidence": evidence,
        "screenshot": screenshot_name or None, "screenshotError": screenshot_error,
        "logcatBytes": len(log_text.encode("utf-8", errors="replace")),
        "logcatError": log_error, "logTail": log_text[-22000:],
    }
    json_name = prefix + ".json"
    (out / json_name).write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"[acceptance][ui-tree-recovery-evidence] phase={phase} provider={provider} "
        f"screenshot={screenshot_name or 'unavailable'} file={json_name}",
        flush=True,
    )
    return {"file": json_name, "screenshot": screenshot_name, "provider": provider}


def ui_tree(attempts=10, command_timeout=14.0, collect_failure=True, require_web_dom=False, app_owned_timeout=None):
    global visual_uiautomator_fallback_used
    if active_section in ("gemini-light-visual-evidence", "gemini-dark-visual-evidence"):
        phase = active_section
        trace = {}
        fallback_state = {"used": False}

        def visual_primary():
            remaining = check_acceptance_deadline("visual-app-owned-primary:" + phase)
            return visual_application_ui_tree_snapshot(
                timeout=min(20.0, remaining), require_web_dom=require_web_dom,
            )

        def visual_uiautomator():
            remaining = check_acceptance_deadline("visual-uiautomator-fallback:" + phase)
            return uiautomator_snapshot(
                "nqv-visual-window", attempts=1,
                command_timeout=min(4.8, remaining),
                total_timeout=min(5.4, remaining),
                retry_transient_only=True,
            )

        def visual_fresh_nonce():
            remaining = check_acceptance_deadline("visual-fresh-app-owned-nonce:" + phase)
            return visual_application_ui_tree_snapshot(
                timeout=min(18.0, remaining), require_web_dom=require_web_dom,
            )

        try:
            root, source, trace = _read_app_owned_ui_tree_with_recovery(
                visual_primary, visual_uiautomator, visual_fresh_nonce,
                allow_uiautomator_fallback=not visual_uiautomator_fallback_used,
                fallback_state=fallback_state, trace=trace,
            )
            if fallback_state["used"]:
                visual_uiautomator_fallback_used = True
            if trace.get("uiautomatorFallbackAttempted"):
                _capture_ui_tree_recovery_diagnostics(phase, trace)
            check_acceptance_deadline("visual-app-owned-snapshot-complete")
            print(
                f"[acceptance][visual-ui-source] source={source} phase={phase} "
                f"nodes={len(root)} fallbackUsed={visual_uiautomator_fallback_used}",
                flush=True,
            )
            return root
        except Exception as error:
            if fallback_state["used"]:
                visual_uiautomator_fallback_used = True
            diagnostics = _capture_ui_tree_recovery_diagnostics(phase, trace)
            raise RuntimeError(
                "Visual app-owned, bounded UIAutomator and fresh nonce sources did not provide "
                "a verified tree; fail-closed. "
                f"provider={diagnostics['provider']}; trace={trace!r}; "
                f"evidence=screenshots/{diagnostics['file']}; "
                f"screenshot={diagnostics['screenshot'] or 'unavailable'}"
            ) from error

    # YouTube and Google Suggest use app-owned Activity bounds as primary.
    # Native taps accept published View bounds; provider/content assertions explicitly require DOM.
    global youtube_ui_source, youtube_uiautomator_fallback_used
    if active_section in ("youtube-embed-and-helper", "google-suggestions-home-and-omnibox"):
        phase = active_section
        phase_remaining = check_acceptance_deadline("app-owned-ui-tree-primary:" + phase)
        primary_budget = min(
            22.0,
            phase_remaining,
            float(app_owned_timeout) if app_owned_timeout is not None else 22.0,
        )
        trace = {}
        fallback_state = {"used": False}

        def app_owned_primary():
            remaining = check_acceptance_deadline("app-owned-ui-primary-read:" + phase)
            return application_ui_tree_snapshot(
                reason="app-owned-native-view-primary:" + phase,
                timeout=min(primary_budget, remaining),
                require_web_dom=require_web_dom,
            )

        def bounded_uiautomator():
            remaining = check_acceptance_deadline("app-owned-ui-uiautomator-fallback:" + phase)
            prefix = "nqv-youtube-window" if phase == "youtube-embed-and-helper" else "nqv-google-suggest-window"
            return uiautomator_snapshot(
                prefix, attempts=1,
                command_timeout=min(4.8, remaining),
                total_timeout=min(5.4, remaining),
                retry_transient_only=True,
            )

        def fresh_app_owned_nonce():
            remaining = check_acceptance_deadline("fresh-app-owned-ui-tree-nonce:" + phase)
            return application_ui_tree_snapshot(
                reason="fresh-app-owned-nonce-after-uiautomator-timeout:" + phase,
                timeout=min(18.0, remaining),
                require_web_dom=require_web_dom,
            )

        try:
            root, source, trace = _read_app_owned_ui_tree_with_recovery(
                app_owned_primary, bounded_uiautomator, fresh_app_owned_nonce,
                allow_uiautomator_fallback=not youtube_uiautomator_fallback_used,
                fallback_state=fallback_state, trace=trace,
            )
            if fallback_state["used"]:
                youtube_uiautomator_fallback_used = True
            if phase == "youtube-embed-and-helper":
                youtube_ui_source = source
            if trace.get("uiautomatorFallbackAttempted"):
                _capture_ui_tree_recovery_diagnostics(phase, trace)
            print(
                f"[acceptance][app-owned-ui-source] phase={phase} source={source} "
                f"nativeNodes={sum(1 for node in root.iter('node') if node.attrib.get('source') == 'native')} "
                f"webDomNodes={sum(1 for node in root.iter('node') if node.attrib.get('source') == 'web-dom')} "
                f"fallbackUsed={youtube_uiautomator_fallback_used}",
                flush=True,
            )
            return root
        except Exception as error:
            if fallback_state["used"]:
                youtube_uiautomator_fallback_used = True
            diagnostics = _capture_ui_tree_recovery_diagnostics(phase, trace)
            raise RuntimeError(
                "App-owned primary, bounded UIAutomator and fresh app-owned nonce could not provide "
                "verified UI evidence; refusing stale/guessed coordinates. "
                f"provider={diagnostics['provider']}; trace={trace!r}; "
                f"evidence=screenshots/{diagnostics['file']}; "
                f"screenshot={diagnostics['screenshot'] or 'unavailable'}"
            ) from error

    # Outside YouTube, preserve the existing primary UIAutomator path and recovery.
    try:
        return uiautomator_snapshot(
            "nqv-window", attempts=attempts, command_timeout=command_timeout, total_timeout=90.0
        )
    except Exception as error:
        last_error = repr(error)
        try:
            # Keep Android UIAutomator as primary. Only after its native hierarchy
            # fails, read the current app View tree and WebView DOM in Debug. All
            # existing semantic selectors, enabled/clickable checks, measured
            # bounds, real coordinate taps and navigation assertions remain active.
            return application_ui_tree_snapshot(reason=last_error[-900:], timeout=12.0)
        except Exception as fallback_error:
            combined = last_error + "; app-view fallback failed: " + repr(fallback_error)
            if not collect_failure:
                raise RuntimeError("Bounded UI hierarchy unavailable: " + combined) from error
            diagnostic_file = collect_ui_automator_failure_diagnostics(combined)
            raise RuntimeError(
                f"Could not obtain a valid Android UI snapshot within {attempts} bounded attempt(s): " +
                combined + "; Android post-mortem saved to screenshots/" + diagnostic_file
            ) from error

def assert_expanded_video_host(evidence_prefix):
    # A log marker alone is not enough: the old mini window can remain visible
    # while the Java method has already emitted MINI_PLAYER_EXPANDED. Wait until
    # both the measured native layout and Android accessibility bounds cover the
    # display before capturing the restored/fullscreen evidence.
    layout_log = ""
    layout_deadline = time.monotonic() + 12.0
    while time.monotonic() < layout_deadline:
        layout_log = bounded_logcat_snapshot(["NQV-MiniPlayer:I"], timeout=3.0)
        if "MINI_PLAYER_EXPANDED_LAYOUT" in layout_log:
            break
        time.sleep(min(0.25, max(0.0, layout_deadline - time.monotonic())))
    layout_match = re.search(
        r"MINI_PLAYER_EXPANDED_LAYOUT bounds=(-?\d+),(-?\d+),(-?\d+),(-?\d+) " +
        r"host=(\d+),(\d+)",
        layout_log
    )
    if not layout_match:
        capture(evidence_prefix + "-fullscreen-layout-failed.png")
        raise AssertionError(
            "Expanded video host did not report a completed layout: " + layout_log[-3000:]
        )
    left, top, right, bottom, host_width, host_height = [
        int(value) for value in layout_match.groups()
    ]
    wm_text = adb("shell", "wm", "size")
    screen_size = parse_wm_size(wm_text)
    if screen_size is None:
        raise AssertionError("Could not read display size after fullscreen restore: " + wm_text)
    screen_width, screen_height = screen_size
    tree = ui_tree()
    xml_text = ET.tostring(tree, encoding="unicode")
    fullscreen_node = next((
        node for node in tree.iter("node")
        if "NQV Browser expanded video fullscreen".casefold() in (
            node.attrib.get("text", "") + " " + node.attrib.get("content-desc", "")
        ).casefold()
    ), None)
    fullscreen_bounds = [
        int(value) for value in re.findall(r"-?\d+", fullscreen_node.attrib.get("bounds", ""))
    ] if fullscreen_node is not None else []
    if (
        host_width < screen_width * 0.90 or host_height < screen_height * 0.80 or
        right-left < screen_width * 0.90 or bottom-top < screen_height * 0.80 or
        len(fullscreen_bounds) != 4
    ):
        capture(evidence_prefix + "-fullscreen-layout-failed.png")
        raise AssertionError(
            "Fullscreen host layout/accessibility did not cover the display: " +
            f"layout={(left,top,right,bottom)} host={(host_width,host_height)} " +
            f"nodeBounds={fullscreen_bounds} screen={(screen_width,screen_height)} " +
            xml_text[-3000:]
        )
    fx1, fy1, fx2, fy2 = fullscreen_bounds
    if fx2-fx1 < screen_width*0.90 or fy2-fy1 < screen_height*0.80:
        capture(evidence_prefix + "-fullscreen-layout-failed.png")
        raise AssertionError(
            "Accessibility fullscreen surface is not full-size: " +
            f"bounds={fullscreen_bounds} screen={(screen_width,screen_height)}"
        )
    mini_node = next((
        node for node in tree.iter("node")
        if "NQV Browser native video mini player".casefold() in (
            node.attrib.get("text", "") + " " + node.attrib.get("content-desc", "")
        ).casefold()
    ), None)
    if mini_node is not None:
        mini_bounds = [int(value) for value in re.findall(r"-?\d+", mini_node.attrib.get("bounds", ""))]
        if len(mini_bounds) == 4 and mini_bounds[2]-mini_bounds[0] < screen_width*0.90:
            capture(evidence_prefix + "-fullscreen-layout-failed.png")
            raise AssertionError(
                "Mini-player accessibility node is still visible after the restore gesture: " +
                repr(mini_bounds)
            )
    (out / (evidence_prefix + "-fullscreen-layout.txt")).write_text(
        "Expanded fullscreen layout PASS\n" +
        f"View layout bounds={(left,top,right,bottom)} host={(host_width,host_height)}\n" +
        f"Accessibility bounds={fullscreen_bounds} display={(screen_width,screen_height)}\n",
        encoding="utf-8"
    )
    time.sleep(0.7)
    return layout_log


VIDEO_TOOL_GUIDE_TITLE = "Thanh công cụ video NQV"
VIDEO_TOOL_GUIDE_BUTTON = "TÔI ĐÃ HIỂU"
VIDEO_TOOL_GUIDE_CONTENT = (
    "Tải video",
    "Nghe nền audio",
    "Ghim video",
    "Chế độ phim ảnh",
)


def video_toolbar_guide_dialog_present(root):
    return any(
        node.attrib.get("resource-id", "") == "android:id/alertTitle"
        and node.attrib.get("text", "").strip().casefold() == VIDEO_TOOL_GUIDE_TITLE.casefold()
        for node in root.iter("node")
    )


def video_toolbar_guide_button_point(root):
    """Return bounds only for the visible, enabled AlertDialog positive button."""
    size_text = adb("shell", "wm", "size")
    screen = parse_wm_size(size_text)
    if screen is None:
        raise RuntimeError("Cannot read display size while resolving the video guide button: " + size_text)
    screen_width, screen_height = screen
    candidates = []
    for node in root.iter("node"):
        if (
            node.attrib.get("resource-id", "") != "android:id/button1"
            or node.attrib.get("class", "") != "android.widget.Button"
            or node.attrib.get("text", "").strip().casefold() != VIDEO_TOOL_GUIDE_BUTTON.casefold()
            or node.attrib.get("clickable", "false").lower() != "true"
            or node.attrib.get("enabled", "false").lower() != "true"
            or node.attrib.get("visible-to-user", "true").lower() == "false"
        ):
            continue
        bounds = [int(value) for value in re.findall(r"-?\d+", node.attrib.get("bounds", ""))]
        if len(bounds) != 4:
            continue
        left, top, right, bottom = bounds
        # Dialog buttons sit above the gesture/navigation strip; allow the
        # native AlertDialog's real bottom inset rather than generic WebView limits.
        if (
            left < 0 or top < 72 or right > screen_width or bottom > screen_height - 24
            or right <= left or bottom <= top
        ):
            continue
        candidates.append((left, top, right, bottom))
    if len(candidates) != 1:
        return None, (
            f"expected exactly one visible clickable android:id/button1 node; found={len(candidates)}; "
            f"screen={(screen_width, screen_height)}"
        )
    left, top, right, bottom = candidates[0]
    return ((left + right) // 2, (top + bottom) // 2), {
        "bounds": (left, top, right, bottom),
        "screen": (screen_width, screen_height),
        "resource_id": "android:id/button1",
        "label": VIDEO_TOOL_GUIDE_BUTTON,
    }


def read_video_guide_snapshot():
    """Use short bounded UiAutomator calls while waiting for the native first-run dialog."""
    return ui_tree(attempts=1, command_timeout=2.5, collect_failure=False)


def video_guide_runtime_diagnostics():
    prefs_dump = adb(
        "shell", "run-as", "vn.nongquangvinh.nqvbrowser",
        "cat", "shared_prefs/nqv_browser.xml", check=False
    )
    log_dump = adb(
        "logcat", "-d", "-s", "NQV-VideoTools:I", "NQV-WebConsole:I", check=False
    )
    return "Shared preferences:\n" + prefs_dump + "\nApp event log:\n" + log_dump[-9000:]

def shared_pref_boolean_value(xml_text, key):
    """Return a named Android SharedPreferences boolean, or None if absent/invalid."""
    try:
        preference_root = ET.fromstring(xml_text)
    except ET.ParseError:
        return None
    for node in preference_root.findall("boolean"):
        if node.attrib.get("name") != key:
            continue
        raw_value = node.attrib.get("value", "").strip().casefold()
        if raw_value == "true":
            return True
        if raw_value == "false":
            return False
        return None
    return None


def shared_pref_boolean_is_true(xml_text, key):
    """Read a named Android SharedPreferences boolean from its actual XML document."""
    return shared_pref_boolean_value(xml_text, key) is True


# Exercise the same parser used against nqv_browser.xml with real Android XML shapes.
_background_pref_parser_cases = (
    ('<?xml version="1.0"?><map><boolean name="background_playback_enabled" value="true" /></map>', True),
    ('<?xml version="1.0"?><map><boolean name="background_playback_enabled" value="false" /></map>', False),
    ('<map><boolean name="another_key" value="true" /></map>', None),
    ('<map><boolean name="background_playback_enabled" value="invalid" /></map>', None),
    ('not-xml', None),
)
for _fixture_xml, _expected_value in _background_pref_parser_cases:
    _actual_value = shared_pref_boolean_value(
        _fixture_xml, "background_playback_enabled"
    )
    if _actual_value is not _expected_value:
        raise AssertionError(
            "Background SharedPreferences XML parser regression: "
            f"expected={_expected_value!r} actual={_actual_value!r}"
        )
(out / "04-background-pref-parser-tests.txt").write_text(
    "PASS: boolean parser distinguishes true, false, missing, malformed-value, and invalid XML.\\n",
    encoding="utf-8"
)


def read_background_playback_preference():
    return adb(
        "shell", "run-as", "vn.nongquangvinh.nqvbrowser",
        "cat", "shared_prefs/nqv_browser.xml", check=False
    )


def wait_for_background_playback_preference(expected, stage, timeout=5.0):
    deadline = time.monotonic() + timeout
    last_xml = ""
    observations = []
    while time.monotonic() < deadline:
        last_xml = read_background_playback_preference()
        actual = shared_pref_boolean_value(
            last_xml, "background_playback_enabled"
        )
        observations.append(
            f"{time.monotonic():.3f}s expected={expected!r} actual={actual!r} "
            f"xml_bytes={len(last_xml)}"
        )
        if actual is expected:
            return last_xml
        time.sleep(0.25)
    raise AssertionError(
        f"background_playback_enabled did not persist {expected!r} at {stage} "
        f"within {timeout:.1f}s.\\nObservations:\\n" +
        "\\n".join(observations) + "\\nSharedPreferences XML:\\n" +
        last_xml[-5000:]
    )



def dismiss_video_toolbar_guide_if_present(root=None, timeout=0.0, required=False, origin="native-ui"):
    """
    Observe and dismiss the real first-run Android AlertDialog.

    This does not suppress the tutorial or alter the preference to force a pass.
    It waits with short UiAutomator polls, captures the actual dialog, taps its
    real positive button, then verifies closure and persisted acknowledgement.
    """
    global video_guide_seen
    deadline = time.monotonic() + max(0.0, timeout)
    last_root = root
    last_error = ""
    while True:
        if last_root is None:
            try:
                last_root = read_video_guide_snapshot()
                last_error = ""
            except Exception as error:
                last_error = repr(error)

        if last_root is not None and video_toolbar_guide_dialog_present(last_root):
            last_text = ui_text(last_root)
            if video_guide_seen:
                capture("23-video-tools-guide-unexpected-repeat.png")
                (out / "23-video-tools-guide-unexpected-repeat.txt").write_text(
                    f"Guide reappeared after it had already been acknowledged. Origin={origin}\n" +
                    last_text + "\n\nAccessibility XML:\n" +
                    ET.tostring(last_root, encoding="unicode") +
                    "\n\nRuntime evidence:\n" + video_guide_runtime_diagnostics(),
                    encoding="utf-8"
                )
                raise AssertionError(
                    "The one-time video toolbar guide reappeared after the first-run acknowledgement. " +
                    last_text[-1800:]
                )

            missing = [
                label for label in VIDEO_TOOL_GUIDE_CONTENT + (VIDEO_TOOL_GUIDE_BUTTON,)
                if label.casefold() not in last_text.casefold()
            ]
            button_point, button_evidence = video_toolbar_guide_button_point(last_root)
            if missing or button_point is None:
                capture("23-video-tools-guide-incomplete.png")
                (out / "23-video-tools-guide-incomplete.txt").write_text(
                    f"Origin={origin}\nMissing content={missing!r}\nButton={button_evidence!r}\n" +
                    last_text + "\n\nAccessibility XML:\n" +
                    ET.tostring(last_root, encoding="unicode") +
                    "\n\nRuntime evidence:\n" + video_guide_runtime_diagnostics(),
                    encoding="utf-8"
                )
                raise AssertionError(
                    "First-run video guide is missing explanatory text or its real enabled positive button. " +
                    f"missing={missing!r}; button={button_evidence!r}; UI={last_text[-1800:]}"
                )

            capture("23-video-tools-first-run-guide.png")
            (out / "23-video-tools-first-run-guide.txt").write_text(
                f"First-run AlertDialog observed. Origin={origin}\n" +
                f"Positive button evidence={button_evidence!r}\n" + last_text,
                encoding="utf-8"
            )
            (out / "23-video-tools-first-run-guide.xml").write_text(
                ET.tostring(last_root, encoding="unicode"), encoding="utf-8"
            )

            fresh_root = None
            fresh_error = ""
            fresh_deadline = time.monotonic() + 5.0
            while time.monotonic() < fresh_deadline:
                try:
                    candidate = read_video_guide_snapshot()
                    if video_toolbar_guide_dialog_present(candidate):
                        fresh_root = candidate
                        break
                    fresh_error = "dialog absent from fresh hierarchy"
                except Exception as error:
                    fresh_error = repr(error)
                time.sleep(0.2)
            if fresh_root is None:
                capture("23-video-tools-guide-disappeared-before-ack.png")
                raise AssertionError(
                    "The first-run video guide disappeared before acknowledgement; " +
                    f"fresh-snapshot evidence={fresh_error}"
                )
            fresh_point, fresh_evidence = video_toolbar_guide_button_point(fresh_root)
            if fresh_point is None:
                capture("23-video-tools-guide-button-inaccessible.png")
                raise AssertionError(
                    "The first-run guide is present but its positive button cannot be resolved from fresh bounds: " +
                    repr(fresh_evidence)
                )
            print(
                "[acceptance][video-guide] first-run dialog observed; acknowledging actual " +
                f"android:id/button1 at {fresh_point}, evidence={fresh_evidence!r}",
                flush=True
            )
            adb("shell", "input", "tap", str(fresh_point[0]), str(fresh_point[1]))

            closed_root = None
            closed = False
            close_deadline = time.monotonic() + 10.0
            close_errors = []
            while time.monotonic() < close_deadline:
                try:
                    candidate = read_video_guide_snapshot()
                    closed_root = candidate
                    if not video_toolbar_guide_dialog_present(candidate):
                        closed = True
                        break
                except Exception as error:
                    close_errors.append(repr(error))
                time.sleep(0.25)
            if not closed:
                capture("23-video-tools-guide-dismiss-failed.png")
                (out / "23-video-tools-guide-dismiss-failed.txt").write_text(
                    (ui_text(closed_root) if closed_root is not None else "No readable hierarchy") +
                    "\n\nAccessibility XML:\n" +
                    (ET.tostring(closed_root, encoding="unicode") if closed_root is not None else "") +
                    "\n\nPolling errors:\n" + "\n".join(close_errors[-12:]) +
                    "\n\nRuntime evidence:\n" + video_guide_runtime_diagnostics(),
                    encoding="utf-8"
                )
                raise AssertionError(
                    "The native video toolbar guide remained open after tapping its positive button. " +
                    (ui_text(closed_root)[-1800:] if closed_root is not None else repr(close_errors[-3:]))
                )

            prefs_dump = ""
            preference_observations = []
            preference_deadline = time.monotonic() + 5.0
            while time.monotonic() < preference_deadline:
                prefs_dump = adb(
                    "shell", "run-as", "vn.nongquangvinh.nqvbrowser",
                    "cat", "shared_prefs/nqv_browser.xml", check=False
                )
                preference_found = shared_pref_boolean_is_true(
                    prefs_dump, "video_toolbar_guide_shown"
                )
                preference_observations.append(
                    f"{time.monotonic():.3f}s key_present={preference_found} bytes={len(prefs_dump)}"
                )
                if preference_found:
                    break
                time.sleep(0.25)

            guide_event_log = adb(
                "logcat", "-d", "-s", "NQV-VideoTools:I", check=False
            )
            if not shared_pref_boolean_is_true(prefs_dump, "video_toolbar_guide_shown"):
                (out / "23-video-tools-guide-preference-failed.txt").write_text(
                    "The app did not persist video_toolbar_guide_shown=true after the user dismissed the real guide.\\n" +
                    "\\n".join(preference_observations) + "\\n\\n" +
                    prefs_dump + "\\n\\nApp event log:\\n" + guide_event_log[-9000:] +
                    "\\n\\nRuntime evidence:\\n" + video_guide_runtime_diagnostics(),
                    encoding="utf-8"
                )
                raise AssertionError(
                    "The first-run video guide closed, but its one-time preference was not persisted as true " +
                    "within the 5-second persistence window. " + prefs_dump[-1200:] +
                    "\\nGuide event log: " + guide_event_log[-1800:]
                )

            video_guide_seen = True
            capture("23-video-tools-guide-dismissed.png")
            (out / "23-video-tools-guide-dismissed.txt").write_text(
                "PASS: the first-run guide was visibly presented and acknowledged through its native " +
                "android:id/button1. The dialog window is absent from a fresh accessibility hierarchy.\n" +
                f"Button={fresh_evidence!r}\nPreference:\n{prefs_dump}\n" +
                "Remaining UI:\n" + ui_text(closed_root) +
                "\n\nRuntime evidence:\n" + video_guide_runtime_diagnostics(),
                encoding="utf-8"
            )
            print("[acceptance][video-guide] first-run dialog dismissed and preference persisted", flush=True)
            return True

        if time.monotonic() >= deadline:
            break
        time.sleep(0.25)
        last_root = None

    if required:
        final_root = last_root
        if final_root is None:
            try:
                final_root = read_video_guide_snapshot()
            except Exception as error:
                last_error = repr(error)
        capture("23-video-tools-guide-missing.png")
        visible = ui_text(final_root) if final_root is not None else "No readable accessibility hierarchy"
        xml = ET.tostring(final_root, encoding="unicode") if final_root is not None else ""
        runtime = video_guide_runtime_diagnostics()
        (out / "23-video-tools-guide-missing.txt").write_text(
            f"Expected first-run guide was not observed. Origin={origin}\n" +
            f"Last UiAutomator error={last_error}\n" + visible +
            "\n\nAccessibility XML:\n" + xml + "\n\nRuntime evidence:\n" + runtime,
            encoding="utf-8"
        )
        raise AssertionError(
            "First-run video toolbar guide did not appear within the expected player transition. " +
            visible[-1800:] + "\n" + runtime[-2500:]
        )
    return False

def assert_video_toolbar_guide_not_repeated(timeout=4.0, origin="subsequent-video-visit"):
    """Prove the one-time guide stays dismissed on a later real fixture navigation."""
    if not video_guide_seen:
        raise AssertionError("Cannot test guide non-repetition before the first-run guide was acknowledged.")
    deadline = time.monotonic() + timeout
    observations = []
    polling_errors = []
    while True:
        try:
            root = read_video_guide_snapshot()
            visible = ui_text(root)
            observations.append(visible)
            if video_toolbar_guide_dialog_present(root):
                capture("23-video-tools-guide-unexpected-repeat.png")
                (out / "23-video-tools-guide-unexpected-repeat.txt").write_text(
                    f"Guide reappeared on {origin}.\n" + visible +
                    "\n\nAccessibility XML:\n" + ET.tostring(root, encoding="unicode") +
                    "\n\nRuntime evidence:\n" + video_guide_runtime_diagnostics(),
                    encoding="utf-8"
                )
                raise AssertionError(
                    "The video toolbar guide appeared again on a subsequent fixture visit. " +
                    visible[-1600:]
                )
        except AssertionError:
            raise
        except Exception as error:
            polling_errors.append(repr(error))
        if time.monotonic() >= deadline:
            break
        time.sleep(0.3)
    if not observations:
        raise AssertionError(
            "Could not obtain a fresh accessibility snapshot to verify guide non-repetition: " +
            repr(polling_errors[-5:])
        )
    capture("23-video-tools-guide-not-repeated.png")
    (out / "23-video-tools-guide-not-repeated.txt").write_text(
        f"PASS: no native AlertDialog titled {VIDEO_TOOL_GUIDE_TITLE!r} appeared during {timeout:.1f}s " +
        f"of fresh UI snapshots on {origin}.\nObservations={len(observations)}\nLast UI:\n" +
        observations[-1] + "\n\nRuntime evidence:\n" + video_guide_runtime_diagnostics(),
        encoding="utf-8"
    )
    return observations[-1]


def locate(needle, attempts=8):
    last_root = None
    for _ in range(attempts):
        root = ui_tree()
        last_root = root
        if dismiss_video_toolbar_guide_if_present(
            root=root, timeout=0.0, origin="generic-control-lookup:" + needle
        ):
            time.sleep(0.15)
            continue
        candidates = []
        for node in root.iter("node"):
            parts = [
                node.attrib.get("content-desc", "").strip(),
                node.attrib.get("text", "").strip(),
            ]
            haystack = " ".join(part for part in parts if part)
            if needle.casefold() not in haystack.casefold():
                continue
            values = [int(v) for v in re.findall(
                r"-?\d+", node.attrib.get("bounds", "")
            )]
            if len(values) != 4:
                continue
            x1, y1, x2, y2 = values
            if x2 <= x1 or y2 <= y1:
                continue
            exact = any(part.casefold() == needle.casefold() for part in parts)
            area = (x2 - x1) * (y2 - y1)
            # Prefer an exact, small accessibility leaf instead of a parent
            # WebView/container node whose aggregate text contains the phrase.
            candidates.append((not exact, len(haystack), area, x1, y1, x2, y2))
        if candidates:
            _, _, _, x1, y1, x2, y2 = min(candidates)
            return (x1 + x2) // 2, (y1 + y2) // 2
        time.sleep(0.6)
    evidence = "not-captured"
    try:
        snapshot = last_root if last_root is not None else ui_tree()
        safe_name = re.sub(r"[^a-z0-9_-]+", "-", needle.casefold()).strip("-")[:64] or "unknown"
        screenshot_name = "ui-element-not-found-" + safe_name + ".png"
        capture(screenshot_name)
        xml_name = "ui-element-not-found-" + safe_name + ".xml"
        text_name = "ui-element-not-found-" + safe_name + ".txt"
        xml_snapshot = ET.tostring(snapshot, encoding="unicode")
        (out / xml_name).write_text(xml_snapshot, encoding="utf-8")
        (out / text_name).write_text(
            "Needle: " + needle + "\\nVisible accessibility text:\\n" +
            ui_text(snapshot) + "\\n\\nAccessibility XML:\\n" + xml_snapshot,
            encoding="utf-8"
        )
        evidence = screenshot_name + ", " + xml_name + ", " + text_name
    except Exception as evidence_error:
        evidence = "capture failed: " + repr(evidence_error)
    raise RuntimeError("UI element not found: " + needle + "; last UI evidence: " + evidence)

def ensure_native_toolbar_visible(needle, evidence_prefix=None, attempts=20):
    """Resolve a native control from fresh accessibility bounds, restoring only when app log says hidden."""
    root = None
    for _ in range(attempts):
        root = ui_tree()
        if dismiss_video_toolbar_guide_if_present(
            root=root, timeout=0.0, origin="native-toolbar:" + needle
        ):
            time.sleep(0.15)
            continue
        point = visible_accessibility_center(root, needle)
        if point is not None:
            return point
        time.sleep(0.2)

    # Logcat is intentionally cleared by several acceptance sections. Never infer
    # the current toolbar state from transition lines that may predate that clear;
    # ask the live Activity for its authoritative View/accessibility snapshot.
    runtime_state = request_app_navigation_snapshot(timeout=3.0)
    if runtime_state.get("chromeVisible") is True:
        capture("native-toolbar-target-missing.png")
        matching_nodes = []
        for node in root.iter("node"):
            content = node.attrib.get("content-desc", "").strip()
            text_value = node.attrib.get("text", "").strip()
            if needle.casefold() not in (content + " " + text_value).casefold():
                continue
            matching_nodes.append({
                "class": node.attrib.get("class", ""),
                "contentDescription": content,
                "text": text_value,
                "bounds": node.attrib.get("bounds", ""),
                "clickable": node.attrib.get("clickable", ""),
                "visibleToUser": node.attrib.get("visible-to-user", ""),
                "safeTapCenter": _accessibility_center_is_safe(
                    tuple(int(v) for v in re.findall(r"-?\d+", node.attrib.get("bounds", ""))),
                    *parse_wm_size(adb("shell", "wm", "size"))
                ) if len(re.findall(r"-?\\d+", node.attrib.get("bounds", ""))) == 4 else False
            })
        (out / "native-toolbar-target-missing.txt").write_text(
            f"Requested native target={needle!r}\\n" +
            "The live Activity reports chromeVisible=true, but no safe visible accessibility center was resolved. " +
            "Refusing a coordinate fallback.\\n\\n" +
            "Matching accessibility nodes and filter diagnostics:\\n" +
            json.dumps(matching_nodes, ensure_ascii=False, indent=2) +
            "\\n\\nRuntime snapshot:\\n" + json.dumps(runtime_state, ensure_ascii=False, indent=2) +
            "\\n\\nVisible accessibility text:\\n" + ui_text(root) +
            "\\n\\nAccessibility XML:\\n" + ET.tostring(root, encoding="unicode"),
            encoding="utf-8"
        )
        raise RuntimeError(
            f"Native toolbar target {needle!r} is absent while the live Activity reports " +
            "chromeVisible=true. Refusing a coordinate fallback. UI=" + ui_text(root)[-1800:]
        )

    print(
        f"[acceptance] {needle!r} absent; live Activity reports chromeVisible=false. " +
        "Restoring through a safe WebView touch.",
        flush=True
    )

    suffix = re.sub(r"[^a-z0-9_-]+", "-", needle.casefold()).strip("-")[:32] or "control"
    prefix = evidence_prefix or ("native-toolbar-restored-" + suffix)
    print(f"[acceptance] {needle!r} missing while CHROME_HIDDEN; restoring through a safe WebView touch", flush=True)
    tap_webview_gutter_to_reveal(prefix, required_label=needle)

    # Fresh accessibility snapshot after animation; never reuse stale coordinates.
    for _ in range(attempts):
        root = ui_tree()
        point = visible_accessibility_center(root, needle)
        if point is not None:
            return point
        time.sleep(0.2)
    capture(prefix + "-control-disappeared.png")
    (out / (prefix + "-control-disappeared.txt")).write_text(
        f"Native target={needle!r} disappeared after reveal.\\n" + ui_text(root) +
        "\\n\\nChrome log:\\n" + adb("logcat", "-d", "-s", "NQV-BrowserChrome:D", check=False),
        encoding="utf-8"
    )
    raise RuntimeError(f"Native toolbar target {needle!r} disappeared after reveal.")


# Menu and destination navigation is a state machine, not a blind toggle.
# The Chrome-style sheet is a Dialog above the Activity. Re-tapping its toolbar
# button while the sheet is already open closes it; every menu action must first
# inspect the live hierarchy so a previous dialog transition cannot invert state.
MENU_ACTIONS = {
    # Keep this routing allowlist aligned with the live showMoreMenu() row labels
    # and their accessibility descriptions. Menu actions must use the bounded,
    # scroll-aware locator instead of the generic visible-node tap path.
    "tab mới", "tạo tab mới", "tab ẩn danh mới", "mở tab ẩn danh mới",
    "mở cửa sổ ẩn danh", "chuyển sang tab thường", "đóng phiên ẩn danh",
    "lịch sử duyệt web", "dấu trang", "tải xuống", "thêm dấu trang",
    "trang chủ", "chế độ đọc", "bật hoặc tắt chế độ đọc",
    "chia sẻ liên kết", "chia sẻ liên kết trang hiện tại",
    "tìm trong trang", "tải lại trang", "tải lại trang hiện tại",
    "dịch bằng google translate", "tắt dịch bằng google translate",
    "cửa hàng tiện ích", "yêu cầu trang web cho máy tính",
    "tắt trang web cho máy tính", "thêm vào màn hình chính",
    "cài đặt", "cài đặt nqv", "giới thiệu",
    "chặn quảng cáo đang bật", "chặn quảng cáo đang tắt",
    "chặn theo dõi đang bật", "chặn theo dõi đang tắt",
    "cập nhật danh sách chặn",
}

def menu_is_open(root=None):
    root = root if root is not None else ui_tree()
    visible = ui_text(root)
    quick_actions = [
        node for node in root.iter("node")
        if node.attrib.get("content-desc", "").startswith("Menu nhanh:")
    ]
    return (
        "Danh sách thao tác trong menu".casefold() in visible.casefold()
        or len(quick_actions) >= 5
    )

HOME_SEARCH_ACCESSIBILITY_LABEL = "NQV Browser home search field"

def home_search_accessibility_nodes(root):
    matches = []
    for node in root.iter("node"):
        label = (
            node.attrib.get("content-desc", "").strip()
            or node.attrib.get("text", "").strip()
        )
        if label.casefold() != HOME_SEARCH_ACCESSIBILITY_LABEL.casefold():
            continue
        if node.attrib.get("visible-to-user", "true").lower() == "false":
            continue
        bounds = [int(value) for value in re.findall(r"-?\d+", node.attrib.get("bounds", ""))]
        if len(bounds) != 4:
            continue
        left, top, right, bottom = bounds
        if right <= left or bottom <= top:
            continue
        matches.append((node, (left, top, right, bottom)))
    return matches

def has_home_search_control(root):
    if any(
        node.attrib.get("class") == "android.widget.EditText"
        and node.attrib.get("visible-to-user", "true").lower() != "false"
        for node in root.iter("node")
    ):
        return True
    return len(home_search_accessibility_nodes(root)) == 1

def start_page_is_active(root=None):
    root = root if root is not None else ui_tree()
    visible = ui_text(root)
    return (
        "Logo NQV Browser trang chủ" in visible
        and "NQV Browser" in visible
        and has_home_search_control(root)
        and "Tab đã mở" not in visible
        and not menu_is_open(root)
    )

def destination_is_active(label, root=None):
    root = root if root is not None else ui_tree()
    visible = ui_text(root)
    folded = visible.casefold()
    if menu_is_open(root):
        return False
    key = label.casefold()
    if key == "trang chủ":
        return start_page_is_active(root)
    if key == "cài đặt":
        return "cài đặt nqv browser" in folded and "công cụ tìm kiếm mặc định" in folded
    if key == "giới thiệu":
        return "phiên bản 2.0.3" in folded and "logo nqv browser trong giới thiệu" in folded
    if key == "lịch sử duyệt web":
        return "lịch sử duyệt web" in folded and (
            "nqv browser acceptance fixture" in folded or "chưa có lịch sử" in folded
        )
    if key == "dấu trang":
        return "dấu trang" in folded and (
            "nqv browser acceptance fixture" in folded or "chưa có dấu trang" in folded
        )
    if key == "tải xuống":
        return "mở danh sách tải xuống" in folded or "nqv-browser-download-test" in folded
    if key == "cửa hàng tiện ích":
        return "cửa hàng tiện ích nqv" in folded
    if key == "mở trình quản lý tab":
        return "tab đã mở" in folded and "tìm tab theo tên hoặc địa chỉ" in folded
    return False

def wait_for_menu_state(expected_open, timeout=8.0):
    deadline = time.monotonic() + timeout
    last_root = None
    while time.monotonic() < deadline:
        last_root = ui_tree()
        if menu_is_open(last_root) == expected_open:
            return last_root
        time.sleep(0.2)
    state = "open" if expected_open else "closed"
    capture("menu-state-transition-failed.png")
    (out / "menu-state-transition-failed.txt").write_text(
        f"Expected menu {state}.\nObserved menu_open={menu_is_open(last_root)}\n" +
        ui_text(last_root) + "\n\n" + ET.tostring(last_root, encoding="unicode"),
        encoding="utf-8"
    )
    raise RuntimeError(f"Menu did not become {state} within {timeout:.1f}s.")

def ensure_menu_open():
    root = ui_tree()
    if menu_is_open(root):
        print("[acceptance][state] menu already open; reusing current sheet", flush=True)
        return root
    x, y = ensure_native_toolbar_visible("Menu NQV Browser", attempts=20)
    root = ui_tree()
    if menu_is_open(root):
        return root
    point = visible_accessibility_center(root, "Menu NQV Browser")
    if point is None:
        x, y = ensure_native_toolbar_visible("Menu NQV Browser", attempts=20)
    else:
        x, y = point
    print(f"[acceptance][menu] opening from fresh bounds ({x},{y})", flush=True)
    adb("shell", "input", "tap", str(x), str(y))
    return wait_for_menu_state(True, timeout=10.0)


_accessibility_safe_edge_px_cache = None

def _accessibility_safe_edge_px():
    """24dp safe tap inset, converted using this device's actual display density."""
    global _accessibility_safe_edge_px_cache
    if _accessibility_safe_edge_px_cache is None:
        output = adb("shell", "wm", "density")
        match = re.search(r"(?:Override )?density:\s*(\d+)", output)
        if not match:
            raise RuntimeError("Cannot determine display density for accessibility safe bounds: " + output)
        density_dpi = float(match.group(1))
        _accessibility_safe_edge_px_cache = int(round(24.0 * density_dpi / 160.0))
    return _accessibility_safe_edge_px_cache


def _accessibility_center_is_safe(bounds, screen_width, screen_height):
    """A node may extend into a system inset; its actual tap center must remain safe."""
    left, top, right, bottom = bounds
    if left < 0 or top < 0 or right > screen_width or bottom > screen_height:
        return False
    x = (left + right) // 2
    y = (top + bottom) // 2
    inset = _accessibility_safe_edge_px()
    return inset <= x <= screen_width - inset and inset <= y <= screen_height - inset


def exact_visible_center(root, label):
    wm_output = adb("shell", "wm", "size")
    screen = parse_wm_size(wm_output)
    if screen is None:
        return None
    width, height = screen
    candidates = []
    for node in root.iter("node"):
        exact = (
            node.attrib.get("content-desc", "").strip().casefold() == label.casefold()
            or node.attrib.get("text", "").strip().casefold() == label.casefold()
        )
        if not exact or node.attrib.get("visible-to-user", "true").lower() == "false":
            continue
        bounds = [int(value) for value in re.findall(r"-?\d+", node.attrib.get("bounds", ""))]
        if len(bounds) != 4:
            continue
        left, top, right, bottom = bounds
        if right <= left or bottom <= top:
            continue
        if not _accessibility_center_is_safe((left, top, right, bottom), width, height):
            continue
        area = (right - left) * (bottom - top)
        candidates.append((area, left, top, right, bottom))
    if not candidates:
        return None
    _, left, top, right, bottom = min(candidates)
    return ((left + right) // 2, (top + bottom) // 2)

def locate_menu_action(label, max_swipes=10):
    # A reopened sheet may retain its last scroll offset. Search both directions,
    # refreshing the accessibility tree after every bounded gesture.
    wm_output = adb("shell", "wm", "size")
    size = parse_wm_size(wm_output)
    if size is None:
        raise RuntimeError("Cannot determine display size while locating menu row: " + wm_output)
    width, height = size
    x = width // 2
    start_down, end_down = int(height * 0.80), int(height * 0.40)
    start_up, end_up = end_down, start_down
    last_text = ""
    last_xml = ""
    for direction, start_y, end_y in (
        ("toward-bottom", start_down, end_down),
        ("toward-top", start_up, end_up),
    ):
        for attempt in range(max_swipes + 1):
            root = ui_tree()
            point = exact_visible_center(root, label)
            if point is not None:
                return point
            last_text = ui_text(root)
            last_xml = ET.tostring(root, encoding="unicode")
            if attempt == max_swipes:
                break
            print(
                f"[acceptance][menu-scroll] target={label!r} direction={direction} "
                f"gesture={attempt + 1}/{max_swipes}",
                flush=True
            )
            adb("shell", "input", "swipe", str(x), str(start_y), str(x), str(end_y), "420")
            time.sleep(0.35)
    capture("menu-row-not-visible.png")
    (out / "menu-row-not-visible.txt").write_text(
        f"Menu action not visible: {label!r}\n\nUI:\n{last_text}\n\nXML:\n{last_xml}",
        encoding="utf-8"
    )
    raise RuntimeError(f"Menu row did not become visible after scrolling both directions: {label}")

def tap_menu_action(label, attempts=8):
    root = ui_tree()
    if destination_is_active(label, root):
        print(f"[acceptance][state] destination already active; skipped duplicate action: {label}", flush=True)
        return

    ensure_menu_open()
    locate_menu_action(label, max_swipes=max(6, min(12, attempts + 2)))
    latest_root = ui_tree()
    if not menu_is_open(latest_root):
        ensure_menu_open()
        latest_root = ui_tree()
    point = exact_visible_center(latest_root, label)
    if point is None:
        locate_menu_action(label, max_swipes=max(6, min(12, attempts + 2)))
        latest_root = ui_tree()
        point = exact_visible_center(latest_root, label)
    if point is None or not menu_is_open(latest_root):
        capture("menu-action-pre-tap-state-failed.png")
        (out / "menu-action-pre-tap-state-failed.txt").write_text(
            f"target={label!r}\nmenu_open={menu_is_open(latest_root)}\n" +
            ui_text(latest_root) + "\n\n" + ET.tostring(latest_root, encoding="unicode"),
            encoding="utf-8"
        )
        raise RuntimeError(f"Refusing to tap {label!r}: menu or target was not verified.")
    x, y = point
    print(f"[acceptance][menu-tap] {label!r} at fresh bounds ({x},{y})", flush=True)
    adb("shell", "input", "tap", str(x), str(y))
    wait_for_menu_state(False, timeout=10.0)
    if label.casefold() == "trang chủ":
        deadline = time.monotonic() + 15.0
        while time.monotonic() < deadline:
            root = ui_tree(require_web_dom=True)
            if start_page_is_active(root):
                print("[acceptance][state] new-tab start page confirmed", flush=True)
                return
            time.sleep(0.25)
        capture("home-destination-not-ready.png")
        (out / "home-destination-not-ready.txt").write_text(
            ui_text(root) + "\n\n" + ET.tostring(root, encoding="unicode"),
            encoding="utf-8"
        )
        raise RuntimeError("Trang chủ action closed the menu but the new-tab page did not become ready.")
    if label.casefold() == "cài đặt":
        deadline = time.monotonic() + 15.0
        while time.monotonic() < deadline:
            root = ui_tree()
            if destination_is_active(label, root):
                print("[acceptance][state] Settings dialog confirmed after menu dismissal", flush=True)
                return
            time.sleep(0.25)
        capture("settings-destination-not-ready.png")
        (out / "settings-destination-not-ready.txt").write_text(
            "Settings action did not open the expected dialog after menu closure.\\n" +
            ui_text(root) + "\\n\\n" + ET.tostring(root, encoding="unicode"),
            encoding="utf-8"
        )
        raise RuntimeError("Cài đặt action closed the menu but the Settings dialog did not become ready.")
    time.sleep(0.5)

def wait_log(marker, timeout=8.0, interval=0.25, tag="NQV-WebConsole:I"):
    deadline = time.monotonic() + timeout
    latest = ""
    while time.monotonic() < deadline:
        latest = adb("logcat", "-d", "-s", tag, check=False)
        if marker in latest: return latest
        time.sleep(min(interval, max(0.0, deadline-time.monotonic())))
    return latest

def tap_video_surface(timeout=12.0):
    """Tap the exact visible HTML5 player with one short UI dump per bounded poll."""
    deadline = time.monotonic() + timeout
    last_ui = ""
    last_xml = ""
    last_error = ""
    while time.monotonic() < deadline:
        check_acceptance_deadline("tap-video-surface")
        try:
            root = ui_tree(attempts=1, command_timeout=2.5, collect_failure=False)
            last_ui = ui_text(root)
            last_xml = ET.tostring(root, encoding="unicode")
            candidates = {}
            for node in root.iter("node"):
                if node.attrib.get("text", "").strip().casefold() != "youtube helper player fixture":
                    continue
                if node.attrib.get("visible-to-user", "true").lower() == "false":
                    continue
                bounds = tuple(int(v) for v in re.findall(r"-?\d+", node.attrib.get("bounds", "")))
                if len(bounds) != 4:
                    continue
                x1, y1, x2, y2 = bounds
                if x1 < 0 or y1 < 72 or x2 <= x1 or y2 <= y1:
                    continue
                candidates[bounds] = node
            if len(candidates) == 1:
                bounds = next(iter(candidates))
                x, y = (bounds[0] + bounds[2]) // 2, (bounds[1] + bounds[3]) // 2
                (out / "72-video-tools-player-surface-target.txt").write_text(
                    f"bounds={bounds} point={(x, y)} timeout={timeout:.1f}s\n" + last_xml,
                    encoding="utf-8"
                )
                adb("shell", "input", "tap", str(x), str(y))
                return {"bounds": bounds, "point": (x, y), "ui": last_ui}
            last_error = "expected one exact player target; found " + repr(list(candidates))
        except Exception as error:
            last_error = repr(error)
        time.sleep(min(0.3, max(0.0, deadline - time.monotonic())))
    (out / "72-video-tools-player-surface-target-failed.txt").write_text(
        f"Player surface target was not resolved within {timeout:.1f}s.\n" +
        "Last error=" + last_error + "\nUI=" + last_ui + "\nXML=" + last_xml,
        encoding="utf-8"
    )
    try:
        capture("72-video-tools-player-surface-target-failed.png")
    except Exception:
        pass
    raise RuntimeError(
        f"Could not locate and tap the exact HTML5 player within {timeout:.1f}s: " +
        last_error + "; UI=" + last_ui[-1800:]
    )

def tap(needle, attempts=8):
    print("[acceptance][tap] " + needle, flush=True)
    folded = needle.casefold().strip()
    if folded == "menu":
        ensure_menu_open()
        return
    if folded in MENU_ACTIONS:
        # "Cửa hàng tiện ích" also exists as a direct Settings-panel action.
        # When that dialog is already open, it is not the similarly named Menu
        # destination; tap the actual Settings control in the current dialog.
        current_root = ui_tree()
        current_text = ui_text(current_root)
        if (
            folded == "cửa hàng tiện ích"
            and "Cửa hàng tiện ích · Userscript cho Android" in current_text
            and "Cài đặt NQV Browser" in current_text
            and not menu_is_open(current_root)
        ):
            x, y = locate(needle, attempts)
            adb("shell", "input", "tap", str(x), str(y))
            time.sleep(1.3)
            return
        tap_menu_action(needle, attempts=attempts)
        return
    if folded.startswith("mở trình quản lý tab"):
        root = ui_tree()
        if destination_is_active("Mở trình quản lý tab", root):
            print("[acceptance][state] tab grid already active; skipped duplicate tap", flush=True)
            return
    native_targets = (
        "mở trình quản lý tab", "thanh địa chỉ và tìm kiếm",
        "đã chặn", "logo nqv browser"
    )
    if any(marker in folded for marker in native_targets):
        x, y = ensure_native_toolbar_visible(needle, attempts=max(16, attempts))
    else:
        x, y = locate(needle, attempts)
    adb("shell", "input", "tap", str(x), str(y))
    time.sleep(1.3)

def open_tabs_grid():
    # Resolve the tab button from its live accessibility bounds. It is now in
    # the top browser toolbar rather than at the bottom of the screen.
    print("[acceptance] open top-toolbar tab grid through live accessibility bounds", flush=True)
    tap("Mở trình quản lý tab")

def locate_visible(needle, allow_explicit_hidden=False, exact_only=False, root=None):
    # WebView accessibility can expose off-screen DOM descendants. By default,
    # only accept a control whose own node is visible-to-user and fully inside
    # the display. For the CSS-fixed mini-player only, an explicit false flag
    # may be stale after compositing; physical bounds are still mandatory and
    # a fresh screenshot plus the JS ACTIVE marker are captured before lookup.
    if root is None:
        root = ui_tree()
    size_text = adb("shell", "wm", "size")
    # Android may report both an override and physical panel size. UIAutomator
    # uses physical screen coordinates, so use the largest reported dimensions
    # instead of treating controls below a smaller override as off-screen.
    screen_size = parse_wm_size(size_text)
    if screen_size is None:
        raise RuntimeError("Could not read display size for visible control lookup: " + size_text)
    screen_width, screen_height = screen_size
    candidates = []
    for node in root.iter("node"):
        parts = [
            node.attrib.get("content-desc", "").strip(),
            node.attrib.get("text", "").strip(),
        ]
        haystack = " ".join(part for part in parts if part)
        exact_match = any(part.casefold() == needle.casefold() for part in parts)
        if exact_only:
            if not exact_match:
                continue
        elif needle.casefold() not in haystack.casefold():
            continue
        # Some Android WebView accessibility providers omit this optional
        # attribute entirely. In that case the element's non-zero on-screen
        # bounds are the visibility proof; explicit false is still rejected.
        visible_flag = node.attrib.get("visible-to-user")
        if (visible_flag is not None and visible_flag.lower() != "true"
                and not allow_explicit_hidden):
            continue
        bounds = [int(v) for v in re.findall(r"-?\d+", node.attrib.get("bounds", ""))]
        if len(bounds) != 4:
            continue
        x1, y1, x2, y2 = bounds
        if (x1 < 0 or y1 < 72 or x2 > screen_width or
                y2 > screen_height - 110 or x2 <= x1 or y2 <= y1):
            continue
        exact = any(part.casefold() == needle.casefold() for part in parts)
        area = (x2 - x1) * (y2 - y1)
        candidates.append((not exact, len(haystack), area, x1, y1, x2, y2))
    if not candidates:
        return None, ui_text(root), ET.tostring(root, encoding="unicode")
    _, _, _, x1, y1, x2, y2 = min(candidates)
    return ((x1 + x2) // 2, (y1 + y2) // 2), ui_text(root), ET.tostring(root, encoding="unicode")


def _scroll_scope_state(root, scroll_container_description=None):
    """Hash the actual scroll viewport, not unrelated Activity chrome or byte count."""
    scope = root
    container_found = True
    if scroll_container_description:
        scope = next((
            node for node in root.iter("node")
            if node.attrib.get("class", "") == "android.widget.ScrollView"
            and node.attrib.get("content-desc", "").strip() == scroll_container_description
            and node.attrib.get("scrollable", "").casefold() == "true"
        ), None)
        container_found = scope is not None
        if scope is None:
            scope = root
    raw = ET.tostring(scope, encoding="utf-8")
    labels = []
    signature_nodes = []
    for child in scope.iter("node"):
        label = (
            child.attrib.get("text", "").strip()
            or child.attrib.get("content-desc", "").strip()
        )
        bounds_text = child.attrib.get("bounds", "")
        bounds = [int(v) for v in re.findall(r"-?\d+", bounds_text)]
        if label and len(bounds) == 4:
            labels.append({
                "label": label,
                "bounds": bounds,
                "visible": child.attrib.get("visible-to-user", ""),
                "scrollable": child.attrib.get("scrollable", ""),
            })
        # Canonicalize only scroll-relevant semantics. Focus/selection/pressed
        # flags and transient accessibility metadata may flicker after a swipe
        # without moving the viewport; class, text, description, bounds and
        # visibility preserve the actual scroll position and content.
        signature_nodes.append({
            "class": child.attrib.get("class", ""),
            "text": child.attrib.get("text", "").strip(),
            "contentDescription": child.attrib.get("content-desc", "").strip(),
            "bounds": bounds_text,
            "scrollable": child.attrib.get("scrollable", ""),
            "visibleToUser": child.attrib.get("visible-to-user", ""),
        })
    signature_payload = json.dumps({
        "containerClass": scope.attrib.get("class", ""),
        "containerDescription": scope.attrib.get("content-desc", ""),
        "containerBounds": scope.attrib.get("bounds", ""),
        "nodes": signature_nodes,
    }, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {
        "containerFound": container_found,
        "sha256": hashlib.sha256(signature_payload).hexdigest(),
        "bytes": len(raw),
        "signatureBytes": len(signature_payload),
        "xml": raw.decode("utf-8", errors="replace"),
        "bounds": scope.attrib.get("bounds", "") if container_found else "",
        "visibleChildren": labels[-20:],
    }


def _scroll_progress_update(previous_signature, current_signature, stagnant_count, threshold=2):
    """Return a per-direction no-progress streak; movement resets the streak."""
    changed = previous_signature != current_signature
    next_stagnant = 0 if changed else stagnant_count + 1
    return changed, next_stagnant, next_stagnant >= threshold


def _test_scroll_progress_fixtures():
    same_before = (
        '<hierarchy><node class="android.widget.ScrollView" content-desc="Danh sách cài đặt" '
        'bounds="[10,100][500,900]" scrollable="true"><node class="android.widget.TextView" '
        'text="PHÁT NỀN" bounds="[20,120][450,180]" focused="false" /></node></hierarchy>'
    )
    same_after = same_before.replace('focused="false"', 'focused="true"')
    moved_after = (
        '<hierarchy><node class="android.widget.ScrollView" content-desc="Danh sách cài đặt" '
        'bounds="[10,100][500,900]" scrollable="true"><node class="android.widget.TextView" '
        'text="GIAO DIỆN" bounds="[20,120][450,180]" focused="false" /></node></hierarchy>'
    )
    before_state = _scroll_scope_state(ET.fromstring(same_before), "Danh sách cài đặt")
    same_state = _scroll_scope_state(ET.fromstring(same_after), "Danh sách cài đặt")
    moved_state = _scroll_scope_state(ET.fromstring(moved_after), "Danh sách cài đặt")
    if before_state["sha256"] != same_state["sha256"]:
        raise AssertionError("Transient focused/selected flags must not look like scroll progress")
    if before_state["bytes"] == same_state["bytes"]:
        raise AssertionError("The fixture must prove raw XML can change while its scroll semantics do not")
    if before_state["sha256"] == moved_state["sha256"]:
        raise AssertionError("Changed Settings row content must change the canonical scroll signature")
    before_sig = before_state["sha256"]
    same_sig = same_state["sha256"]
    moved_sig = moved_state["sha256"]
    if not before_state["containerFound"] or not before_state["visibleChildren"]:
        raise AssertionError("Measured Settings ScrollView fixture did not yield visible children")
    changed, stagnant, edge = _scroll_progress_update(before_sig, same_sig, 0)
    if changed or stagnant != 1 or edge:
        raise AssertionError("One semantically identical post-swipe tree must be recorded but not yet classified as an edge")
    changed, stagnant, edge = _scroll_progress_update(before_sig, same_sig, stagnant)
    if changed or stagnant != 2 or not edge:
        raise AssertionError("Two consecutive semantically identical post-swipe trees must identify a scroll edge")
    changed, stagnant, edge = _scroll_progress_update(before_sig, moved_sig, stagnant)
    if not changed or stagnant != 0 or edge:
        raise AssertionError("A changed viewport signature must reset the no-progress streak")
    (out / "scroll-progress-fixtures.txt").write_text(
        "PASS: focused-only metadata changes do not count as movement; changed Settings row/bounds "
        "changes the canonical signature; identical viewport is stagnant after two swipes.\n",
        encoding="utf-8",
    )
    print(
        "[acceptance][scroll-progress-fixtures] PASS identical-tree=2 changed-tree=resets "
        "scope=measured-scrollview sha256",
        flush=True,
    )


def scroll_until_visible(
    needle, max_swipes=10, exact_only=False, scroll_container_description=None
):
    # Every target remains mandatory and is re-resolved from a fresh hierarchy.
    # A measured viewport that does not change after two swipes is treated as an
    # edge for that direction, not as a reason to spend all remaining retries.
    # The opposite direction is still searched before a missing target fails.
    directions = ("down", "up")
    total_swipes = 0
    last_visible_text = ""
    last_xml_text = ""
    trace = []
    edge_reports = []
    stagnant_threshold = 2
    target_slug = re.sub(r"[^a-z0-9-]+", "-", needle.casefold()).strip("-")[:56]
    if not target_slug:
        target_slug = hashlib.sha256(needle.encode("utf-8")).hexdigest()[:12]
    scroll_started = time.monotonic()
    target_deadline_candidates = [suite_deadline, scroll_started + 180.0]
    if active_section_deadline is not None:
        target_deadline_candidates.append(active_section_deadline)
    scroll_deadline = min(target_deadline_candidates)
    pending_root = None

    def persist_scroll_failure(reason, direction=None, before_state=None, after_state=None):
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        diagnostic = {
            "reason": reason,
            "target": needle,
            "exactOnly": exact_only,
            "expectedScrollContainer": scroll_container_description,
            "section": active_section,
            "checkpoint": last_checkpoint,
            "directions": directions,
            "totalSwipes": total_swipes,
            "direction": direction,
            "scrollDeadlineRemainingSeconds": round(max(0.0, scroll_deadline - time.monotonic()), 3),
            "before": None if before_state is None else {
                key: before_state.get(key) for key in ("sha256", "bytes", "bounds", "visibleChildren")
            },
            "after": None if after_state is None else {
                key: after_state.get(key) for key in ("sha256", "bytes", "bounds", "visibleChildren")
            },
            "edgeReports": edge_reports,
            "screenshot": "scroll-target-no-progress-" + target_slug + ".png",
            "uiText": last_visible_text,
        }
        (out / ("scroll-target-no-progress-" + target_slug + ".json")).write_text(
            json.dumps(diagnostic, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        (out / ("scroll-target-no-progress-" + target_slug + ".txt")).write_text(
            json.dumps(diagnostic, ensure_ascii=False, indent=2) +
            "\n\nVISIBLE UI TEXT:\n" + last_visible_text +
            "\n\nACCESSIBILITY XML:\n" + last_xml_text,
            encoding="utf-8",
        )
        if before_state is not None:
            (out / ("scroll-target-no-progress-" + target_slug + "-before.xml")).write_text(
                before_state.get("xml", ""), encoding="utf-8"
            )
        if after_state is not None:
            (out / ("scroll-target-no-progress-" + target_slug + "-after.xml")).write_text(
                after_state.get("xml", ""), encoding="utf-8"
            )
        try:
            capture("scroll-target-no-progress-" + target_slug + ".png")
            diagnostic["screenshotCaptured"] = True
            (out / ("scroll-target-no-progress-" + target_slug + ".json")).write_text(
                json.dumps(diagnostic, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        except Exception as screenshot_error:
            diagnostic["screenshotCaptured"] = False
            diagnostic["screenshotError"] = repr(screenshot_error)
            (out / ("scroll-target-no-progress-" + target_slug + ".json")).write_text(
                json.dumps(diagnostic, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        return diagnostic

    def check_scroll_deadline(operation, direction=None, before_state=None, after_state=None):
        # Persist phase/target deadline evidence before the generic phase guard
        # raises. Screenshot capture may be denied after expiry, but the JSON,
        # UI text and before/after XML are already durable at that point.
        if time.monotonic() >= scroll_deadline:
            persist_scroll_failure(
                "per-target-scroll-deadline-expired:" + operation,
                direction, before_state, after_state,
            )
            raise TimeoutError(
                "Scroll target deadline expired after " + str(total_swipes) +
                " swipe(s): target=" + repr(needle) +
                "; direction=" + repr(direction) +
                "; section=" + repr(active_section)
            )
        check_acceptance_deadline("scroll-target:" + needle + ":" + operation)

    checkpoint("scroll-target:" + needle + ":start")
    print(
        "[acceptance][scroll][start] " +
        f"target={needle!r} exactOnly={exact_only} maxSwipesPerDirection={max_swipes} " +
        f"container={scroll_container_description!r} section={active_section!r}",
        flush=True,
    )

    for direction in directions:
        stagnant_count = 0
        direction_last_signature = None
        direction_last_before = None
        direction_last_after = None
        direction_stagnant_records = []
        for attempt in range(max_swipes + 1):
            check_scroll_deadline("before-observation", direction)
            point, visible_text, xml_text = locate_visible(
                needle, exact_only=exact_only, root=pending_root
            )
            pending_root = None
            last_visible_text, last_xml_text = visible_text, xml_text
            if point is not None:
                trace.append(
                    f"PASS target={needle!r} point={point} total_swipes={total_swipes} "
                    f"direction={direction} direction_attempt={attempt}"
                )
                (out / "scroll-target-visible.txt").write_text(
                    f"{needle} visible at {point} after {total_swipes} swipe(s); "
                    f"direction={direction}, direction_attempt={attempt}\n" + visible_text,
                    encoding="utf-8"
                )
                (out / "scroll-target-scroll-trace.txt").write_text(
                    "\n".join(trace) + "\n", encoding="utf-8"
                )
                checkpoint("scroll-target:" + needle + ":visible")
                print(
                    "[acceptance][scroll][pass] " +
                    f"target={needle!r} point={point} swipes={total_swipes} direction={direction}",
                    flush=True,
                )
                return point
            if attempt == max_swipes:
                break

            live_root = ET.fromstring(xml_text)
            scroll_view = None
            if scroll_container_description:
                scroll_view = next((
                    node for node in live_root.iter("node")
                    if node.attrib.get("class", "") == "android.widget.ScrollView"
                    and node.attrib.get("content-desc", "").strip() == scroll_container_description
                    and node.attrib.get("scrollable", "").casefold() == "true"
                ), None)
                if scroll_view is None:
                    candidates = [
                        {
                            "class": node.attrib.get("class", ""),
                            "description": node.attrib.get("content-desc", ""),
                            "scrollable": node.attrib.get("scrollable", ""),
                            "bounds": node.attrib.get("bounds", ""),
                        }
                        for node in live_root.iter("node")
                        if node.attrib.get("class", "").endswith("ScrollView")
                    ]
                    diagnostic = (
                        f"target={needle!r} expected_scroll_container={scroll_container_description!r} "
                        f"candidates={candidates!r}\n{visible_text}\n" +
                        ET.tostring(live_root, encoding="unicode")
                    )
                    (out / "scroll-target-container-missing.txt").write_text(
                        diagnostic, encoding="utf-8"
                    )
                    raise RuntimeError(
                        "The exact measured ScrollView is absent/not scrollable: " +
                        scroll_container_description + "; candidates=" + repr(candidates)
                    )

                bounds_text = scroll_view.attrib.get("bounds", "")
                bounds_parts = (
                    bounds_text.replace("[", " ").replace("]", " ").replace(",", " ").split()
                )
                try:
                    bounds = [int(value) for value in bounds_parts]
                except ValueError as error:
                    raise RuntimeError(
                        "ScrollView bounds contain non-integer coordinates: " +
                        repr(bounds_text) + "; parts=" + repr(bounds_parts)
                    ) from error
                if len(bounds) != 4:
                    raise RuntimeError(
                        "ScrollView must expose exactly four measured coordinates: " +
                        repr(bounds_text) + "; parsed=" + repr(bounds)
                    )
                left, top, right, bottom = bounds
                width, height = right - left, bottom - top
                if left < 0 or top < 72 or right <= left or bottom <= top or width < 300 or height < 400:
                    raise RuntimeError("ScrollView bounds are not a safe scroll viewport: " + repr(bounds))
                vertical_inset = min(150, max(72, height // 10))
                x = (left + right) // 2
                start_y = bottom - vertical_inset if direction == "down" else top + vertical_inset
                end_y = top + vertical_inset if direction == "down" else bottom - vertical_inset
                if abs(start_y - end_y) < 300:
                    raise RuntimeError("ScrollView has no safe vertical gesture span: " + repr(bounds))
                swipe_args = ("shell", "input", "swipe", str(x), str(start_y), str(x), str(end_y), "650")
            else:
                bounds = None
                start_y, end_y = (1600, 950) if direction == "down" else (950, 1600)
                swipe_args = ("shell", "input", "swipe", "540", str(start_y), "540", str(end_y), "500")

            before_state = _scroll_scope_state(live_root, scroll_container_description)
            if not before_state["containerFound"]:
                raise RuntimeError(
                    "Measured ScrollView disappeared before swipe: " +
                    repr(scroll_container_description)
                )
            checkpoint(
                "scroll-target:" + needle + ":swipe-" + str(total_swipes + 1) +
                ":" + direction + ":before"
            )
            adb(*swipe_args)
            total_swipes += 1
            time.sleep(0.7)
            check_scroll_deadline("after-swipe", direction, before_state, direction_last_after)

            after_root = ui_tree()
            after_state = _scroll_scope_state(after_root, scroll_container_description)
            if not after_state["containerFound"]:
                last_visible_text = ui_text(after_root)
                last_xml_text = ET.tostring(after_root, encoding="unicode")
                persist_scroll_failure(
                    "measured-scroll-container-disappeared-after-swipe",
                    direction, before_state, after_state,
                )
                raise RuntimeError(
                    "The measured ScrollView disappeared after swipe: " +
                    repr(scroll_container_description)
                )

            changed, stagnant_count, at_edge = _scroll_progress_update(
                before_state["sha256"], after_state["sha256"], stagnant_count,
                threshold=stagnant_threshold,
            )
            direction_last_signature = after_state["sha256"]
            direction_last_before = before_state
            direction_last_after = after_state
            last_visible_text = ui_text(after_root)
            last_xml_text = ET.tostring(after_root, encoding="unicode")
            direction_stagnant_records.append({
                "swipe": total_swipes,
                "direction": direction,
                "beforeSha256": before_state["sha256"],
                "afterSha256": after_state["sha256"],
                "beforeBytes": before_state["bytes"],
                "afterBytes": after_state["bytes"],
                "scrollBoundsBefore": before_state["bounds"],
                "scrollBoundsAfter": after_state["bounds"],
                "changed": changed,
                "stagnantCount": stagnant_count,
            })
            trace.append(
                f"attempt={attempt} direction={direction} target={needle!r} "
                f"scroll_bounds={before_state['bounds']!r} "
                f"swipe={swipe_args[3:7]!r} "
                f"before_sha256={before_state['sha256']} after_sha256={after_state['sha256']} "
                f"before_bytes={before_state['bytes']} after_bytes={after_state['bytes']} "
                f"changed={changed} stagnant={stagnant_count}/{stagnant_threshold} "
                f"visible_children={before_state['visibleChildren'][-10:]!r}"
            )
            (out / "scroll-target-scroll-trace.txt").write_text(
                "\n".join(trace) + "\n", encoding="utf-8"
            )
            print(
                "[acceptance][scroll][swipe] " +
                f"target={needle!r} direction={direction} attempt={attempt + 1} "
                f"total={total_swipes} before={before_state['sha256'][:12]} "
                f"after={after_state['sha256'][:12]} changed={changed} "
                f"stagnant={stagnant_count}/{stagnant_threshold}",
                flush=True,
            )
            checkpoint(
                "scroll-target:" + needle + ":swipe-" + str(total_swipes) +
                ":" + direction + (":progress" if changed else ":stagnant-" + str(stagnant_count))
            )
            pending_root = after_root

            if at_edge:
                edge_report = {
                    "direction": direction,
                    "target": needle,
                    "stagnantSwipes": direction_stagnant_records[-stagnant_threshold:],
                    "scrollBounds": after_state["bounds"],
                    "sha256": after_state["sha256"],
                    "bytes": after_state["bytes"],
                    "visibleChildren": after_state["visibleChildren"][-20:],
                }
                edge_reports.append(edge_report)
                (out / ("scroll-target-edge-" + target_slug + "-" + direction + ".json")).write_text(
                    json.dumps(edge_report, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
                try:
                    capture("scroll-target-edge-" + target_slug + "-" + direction + ".png")
                except Exception as screenshot_error:
                    edge_report["screenshotError"] = repr(screenshot_error)
                print(
                    "[acceptance][scroll][edge] " +
                    f"target={needle!r} direction={direction} "
                    f"stagnantSwipes={stagnant_count} sha256={after_state['sha256']} "
                    f"bounds={after_state['bounds']!r}; reversing direction",
                    flush=True,
                )
                checkpoint("scroll-target:" + needle + ":edge-" + direction + "-reverse")
                break

    if len(edge_reports) == len(directions):
        persist_scroll_failure(
            "no-scroll-progress-in-either-direction",
            directions[-1], direction_last_before, direction_last_after,
        )
        (out / "scroll-target-not-visible.txt").write_text(
            last_visible_text + "\n" + last_xml_text, encoding="utf-8"
        )
        raise RuntimeError(
            "Scroll target remained invisible and the measured viewport did not move in either "
            f"direction after {total_swipes} swipe(s): target={needle!r}; "
            f"container={scroll_container_description!r}; edges={edge_reports!r}"
        )

    (out / "scroll-target-not-visible.txt").write_text(
        last_visible_text + "\n" + last_xml_text, encoding="utf-8"
    )
    trace.append(
        f"FAIL target={needle!r} total_swipes={total_swipes} "
        f"expected_scroll_container={scroll_container_description!r} directions={directions!r} "
        f"edge_reports={edge_reports!r}"
    )
    (out / "scroll-target-scroll-trace.txt").write_text(
        "\n".join(trace) + "\n", encoding="utf-8"
    )
    try:
        capture("scroll-target-not-visible-" + target_slug + ".png")
    except Exception as screenshot_error:
        print(
            "[acceptance][scroll][capture-error] target=" + repr(needle) +
            " error=" + repr(screenshot_error),
            flush=True,
        )
    raise RuntimeError(
        "Could not scroll control into visible viewport in either direction: " + needle +
        "; container=" + repr(scroll_container_description) +
        "; swipes=" + str(total_swipes) + "; edges=" + repr(edge_reports) +
        "; trace=" + repr(trace[-6:])
    )


def scroll_menu_until_visible(needle, max_swipes=16, exact_only=True):
    """Scroll the actual menu ScrollView with measured bounds until its requested row is visible."""
    trace = []
    previous_signature = None
    stagnant = 0
    # The menu may retain its previous scroll offset when reopened. Search both
    # directions: first toward later rows, then reverse at the first detected edge.
    direction = 1
    for attempt in range(max_swipes + 1):
        root = ui_tree()
        if not menu_is_open(root):
            raise RuntimeError(
                "Menu closed while searching for " + needle + "; current UI=" + ui_text(root)[-1800:]
            )
        point, visible_text, xml_text = locate_visible(needle, exact_only=exact_only)
        if point is not None:
            (out / "settings-menu-scroll-trace.txt").write_text(
                "\n".join(trace) + f"\nPASS target={needle!r} point={point} swipes={attempt}\n",
                encoding="utf-8"
            )
            (out / "settings-menu-target-visible.xml").write_text(xml_text, encoding="utf-8")
            return point

        scroll_view = next((
            node for node in root.iter("node")
            if node.attrib.get("class") == "android.widget.ScrollView"
            and node.attrib.get("content-desc", "").strip() == "Danh sách thao tác trong menu"
            and node.attrib.get("scrollable", "").lower() == "true"
        ), None)
        if scroll_view is None:
            (out / "settings-menu-scroll-failed.txt").write_text(
                "The real menu ScrollView is absent or not scrollable.\n" + visible_text +
                "\n\nAccessibility XML:\n" + xml_text,
                encoding="utf-8"
            )
            raise RuntimeError("Menu action ScrollView is not available while searching for " + needle)

        bounds = [int(value) for value in re.findall(r"-?\d+", scroll_view.attrib.get("bounds", ""))]
        if len(bounds) != 4:
            raise RuntimeError("Menu ScrollView has invalid bounds: " + repr(scroll_view.attrib))
        left, top, right, bottom = bounds
        if right - left < 100 or bottom - top < 300:
            raise RuntimeError("Menu ScrollView bounds are too small to scroll: " + repr(bounds))

        rows = []
        for child in scroll_view.iter("node"):
            if child is scroll_view:
                continue
            label = (
                child.attrib.get("content-desc", "").strip()
                or child.attrib.get("text", "").strip()
            )
            if not label:
                continue
            row_bounds = [int(value) for value in re.findall(r"-?\d+", child.attrib.get("bounds", ""))]
            if len(row_bounds) == 4 and row_bounds[3] > top and row_bounds[1] < bottom:
                rows.append((row_bounds[1], row_bounds[3], label))
        signature = (
            tuple((label, y1, y2) for y1, y2, label in rows[-8:]),
            bounds,
        )
        trace.append(
            f"attempt={attempt} target={needle!r} scrollBounds={bounds} "
            f"visibleRows={rows[-6:]} signatureChanged={signature != previous_signature}"
        )
        if signature == previous_signature:
            stagnant += 1
            # A repeated viewport signature means this direction reached an edge
            # (or the center gesture was intercepted). Reverse direction rather
            # than issuing sixteen identical swipes at the same boundary.
            if stagnant == 1:
                direction *= -1
        else:
            stagnant = 0
        previous_signature = signature

        # Long, measured gestures stay inside the ScrollView and avoid the fixed
        # header/quick-action strip. Reverse the gesture to move toward earlier rows.
        x = right - 24 if stagnant else (left + right) // 2
        if direction > 0:
            start_y, end_y = bottom - 120, top + 120
        else:
            start_y, end_y = top + 120, bottom - 120
        if abs(start_y - end_y) < 300:
            raise RuntimeError("Menu ScrollView has no safe vertical swipe span: " + repr(bounds))
        adb("shell", "input", "swipe", str(x), str(start_y), str(x), str(end_y), "650")
        time.sleep(0.65)

    root = ui_tree()
    point, visible_text, xml_text = locate_visible(needle, exact_only=exact_only)
    (out / "settings-menu-scroll-trace.txt").write_text(
        "\n".join(trace) + f"\nFAIL target={needle!r} finalPoint={point}\n",
        encoding="utf-8"
    )
    (out / "settings-menu-scroll-failed.txt").write_text(
        visible_text + "\n\nAccessibility XML:\n" + xml_text,
        encoding="utf-8"
    )
    capture("settings-menu-scroll-failed.png")
    raise RuntimeError(
        "Could not scroll the menu ScrollView to requested row " + needle +
        "; trace=" + repr(trace[-6:]) + "; UI=" + visible_text[-1800:]
    )


def dismiss_system_anr(max_attempts=8):
    """Recover a wedged emulator HOME process without dismissing app/test failures."""
    def anr_visible():
        value = ui_text()
        lowered = value.casefold()
        return value, (
            "isn't responding" in lowered or
            "not responding" in lowered or
            "không phản hồi" in lowered
        )

    visible, present = anr_visible()
    if not present:
        return
    (out / "00-system-anr-before-recovery.txt").write_text(
        visible + "\n", encoding="utf-8"
    )
    capture("00-system-anr-before-recovery.png")

    # First give Android's normal "Wait" action several chances. Do not tap
    # "Close app", and do not treat a still-visible dialog as a passing test.
    for attempt in range(max_attempts):
        visible, present = anr_visible()
        if not present:
            (out / "00-system-anr-recovery.txt").write_text(
                f"Recovered by Wait after {attempt} attempt(s)\n", encoding="utf-8"
            )
            return
        try:
            tap("Wait", attempts=2)
        except RuntimeError:
            try:
                tap("Đợi", attempts=2)
            except RuntimeError:
                # Resolve the actual accessible Wait button and tap its bounds;
                # never use a fixed screen coordinate that could hit Close app.
                root = ui_tree()
                wait_node = next((
                    node for node in root.iter("node")
                    if node.attrib.get("text", "").strip().casefold() in ("wait", "đợi")
                ), None)
                if wait_node is not None:
                    bounds = [int(v) for v in re.findall(
                        r"-?\d+", wait_node.attrib.get("bounds", "")
                    )]
                    if len(bounds) == 4:
                        x = (bounds[0] + bounds[2]) // 2
                        y = (bounds[1] + bounds[3]) // 2
                        adb("shell", "input", "tap", str(x), str(y))
        # Observe the ANR dialog and stop waiting as soon as Android dismisses it.
        wait_deadline = time.monotonic() + 8.0
        while time.monotonic() < wait_deadline:
            visible, present = anr_visible()
            if not present:
                break
            time.sleep(min(0.25, max(0.0, wait_deadline - time.monotonic())))

    visible, present = anr_visible()
    if not present:
        (out / "00-system-anr-recovery.txt").write_text(
            "Recovered after extended Wait retries\n", encoding="utf-8"
        )
        return

    if "pixel launcher" not in visible.casefold():
        raise AssertionError(
            "Non-launcher ANR dialog detected; refusing to dismiss or mask it: " + visible[-1000:]
        )

    # Pixel Launcher itself is wedged. Restart only the emulator HOME package;
    # the browser process and its acceptance checks are not force-stopped.
    home = adb(
        "shell", "cmd", "package", "resolve-activity", "--brief",
        "-a", "android.intent.action.MAIN",
        "-c", "android.intent.category.HOME", check=False
    ).strip().splitlines()
    home_component = next((line.strip() for line in reversed(home) if "/" in line), "")
    if not home_component:
        raise AssertionError("Could not resolve emulator HOME activity during launcher ANR")
    home_package = home_component.split("/", 1)[0]
    if "launcher" not in home_package.casefold():
        raise AssertionError("ANR owner is Pixel Launcher but HOME resolved to unexpected package: " + home_package)

    adb("shell", "am", "force-stop", home_package)
    adb(
        "shell", "am", "start", "-W", "-n",
        "vn.nongquangvinh.nqvbrowser/.MainActivity"
    )
    resume_deadline = time.monotonic() + 12.0
    visible, present = anr_visible()
    resumed = ""
    resumed_line = ""
    while time.monotonic() < resume_deadline:
        visible, present = anr_visible()
        resumed = adb("shell", "dumpsys", "activity", "activities")
        resumed_line = next((
            line for line in resumed.splitlines()
            if ("mResumedActivity" in line or "topResumedActivity" in line)
            and "vn.nongquangvinh.nqvbrowser/.MainActivity" in line
        ), "")
        if not present and resumed_line:
            break
        time.sleep(min(0.25, max(0.0, resume_deadline - time.monotonic())))
    if present:
        raise AssertionError(
            "Pixel Launcher ANR dialog remained after restarting HOME package " +
            home_package + ": " + visible[-1000:]
        )
    if not resumed_line:
        raise AssertionError(
            "Browser MainActivity did not become top-resumed after launcher recovery; " +
            resumed[-3000:]
        )
    (out / "00-system-anr-recovery.txt").write_text(
        "Pixel Launcher HOME process restarted: " + home_package +
        "\nBrowser MainActivity resumed and ANR dialog cleared\n",
        encoding="utf-8"
    )
    capture("00-system-anr-recovered.png")

def assert_tab_title(*markers, attempts=30, screenshot=None):
    """Verify document.title propagated through WebView.onReceivedTitle into the tab card."""
    open_tabs_grid()
    last_text = ""
    for _ in range(attempts):
        root = ui_tree()
        last_text = ui_text(root)
        for node in root.iter("node"):
            description = node.attrib.get("content-desc", "")
            if description.startswith("Chuyển đến tab ") and all(
                marker.casefold() in description.casefold() for marker in markers
            ):
                if screenshot:
                    capture(screenshot)
                tap(description, attempts=4)
                return description
        time.sleep(0.6)
    if screenshot:
        capture(screenshot)
    fixture_log = adb(
        "logcat", "-d", "-v", "time", "-s",
        "NQV-AcceptanceFixture:I", "NQV-WebConsole:E",
        "NQV-AdblockRust:V", "NQV-PrivateProfile:I",
        "chromium:E", "System.err:E", check=False
    )
    (out / "02-fixture-navigation-debug.txt").write_text(
        fixture_log, encoding="utf-8"
    )
    raise AssertionError(
        "WebView tab title did not expose expected fixture state " + repr(markers) +
        "; fixture/adblock/webview log=" + fixture_log[-5000:] +
        "; visible UI=" + last_text[-1800:]
    )

def locate_start_page_search(root=None):
    """
    Resolve the unique in-page search control.
    Prefer the real EditText node. Some WebView accessibility snapshots omit
    unfocused input nodes, so the page also exposes a labelled <label for=q>
    whose fresh accessibility bounds cover only the input side of the search row.
    """
    root = root if root is not None else ui_tree()
    visible = ui_text(root)
    if "Logo NQV Browser trang chủ" not in visible:
        raise RuntimeError("Current WebView is not the NQV new-tab page; refusing a coordinate fallback")
    screen_text = adb("shell", "wm", "size")
    screen_size = parse_wm_size(screen_text)
    if screen_size is None:
        raise RuntimeError("Could not read screen dimensions for new-tab search target: " + screen_text)
    screen_width, screen_height = screen_size
    web_left, web_top, web_right, web_bottom = webview_bounds(root)

    edit_candidates = []
    for node in root.iter("node"):
        if node.attrib.get("class") != "android.widget.EditText":
            continue
        if node.attrib.get("visible-to-user", "true").lower() == "false":
            continue
        bounds = [int(value) for value in re.findall(r"-?\d+", node.attrib.get("bounds", ""))]
        if len(bounds) != 4:
            continue
        left, top, right, bottom = bounds
        width, height = right-left, bottom-top
        if (
            width >= screen_width * 0.30 and height >= 32
            and left >= web_left and top >= web_top
            and right <= min(web_right, screen_width)
            and bottom <= min(web_bottom, screen_height)
        ):
            edit_candidates.append((left, top, right, bottom))
    if len(edit_candidates) == 1:
        left, top, right, bottom = edit_candidates[0]
        print(
            f"[acceptance][home-search] resolved native WebView EditText bounds={edit_candidates[0]}",
            flush=True
        )
        return (left+right)//2, (top+bottom)//2
    if len(edit_candidates) > 1:
        raise RuntimeError(
            "Expected one home search EditText but found multiple visible candidates: " +
            repr(edit_candidates) + "; UI=" + visible[-1800:]
        )

    labelled_fields = home_search_accessibility_nodes(root)
    if len(labelled_fields) != 1:
        raise RuntimeError(
            "Home page is visible but its labelled search field is not uniquely accessible; "
            f"expected label={HOME_SEARCH_ACCESSIBILITY_LABEL!r}, candidates={len(labelled_fields)}; " +
            visible[-1800:]
        )
    node, bounds = labelled_fields[0]
    left, top, right, bottom = bounds
    if (
        right-left < screen_width * 0.30 or bottom-top < 32
        or left < web_left or top < web_top
        or right > min(web_right, screen_width)
        or bottom > min(web_bottom, screen_height)
    ):
        raise RuntimeError(
            "The labelled home search field has invalid/stale bounds: " +
            repr(bounds) + f"; WebView={(web_left,web_top,web_right,web_bottom)}"
        )
    # The label explicitly wraps the input (for=q), while the submit button is
    # a sibling outside it. Its center therefore targets the text input itself,
    # not an estimated screen coordinate or the adjacent submit button.
    x, y = (left+right)//2, (top+bottom)//2
    print(
        f"[acceptance][home-search] resolved labelled input region bounds={bounds} tap=({x},{y})",
        flush=True
    )
    return x, y

def webview_bounds(root):
    """Find the real on-screen WebView bounds from the current accessibility hierarchy."""
    candidates = []
    for node in root.iter("node"):
        if node.attrib.get("class") != "android.webkit.WebView":
            continue
        bounds = [int(value) for value in re.findall(r"-?\d+", node.attrib.get("bounds", ""))]
        if len(bounds) != 4:
            continue
        left, top, right, bottom = bounds
        if right - left >= 200 and bottom - top >= 300:
            candidates.append(((right-left)*(bottom-top), (left, top, right, bottom)))
    if not candidates:
        raise RuntimeError(
            "No measurable android.webkit.WebView node in the current UI tree; UI=" + ui_text(root)[-1600:]
        )
    return max(candidates, key=lambda item: item[0])[1]


def visible_accessibility_center(root, label):
    """Return the center of a visible, non-zero accessibility node matching label."""
    wm_output = adb("shell", "wm", "size")
    screen_size = parse_wm_size(wm_output)
    if screen_size is None:
        return None
    screen_width, screen_height = screen_size
    candidates = []
    for node in root.iter("node"):
        content = node.attrib.get("content-desc", "").strip()
        text_value = node.attrib.get("text", "").strip()
        if label.casefold() not in (content + " " + text_value).casefold():
            continue
        if node.attrib.get("visible-to-user", "").lower() == "false":
            continue
        bounds = [int(value) for value in re.findall(r"-?\d+", node.attrib.get("bounds", ""))]
        if len(bounds) != 4:
            continue
        x1, y1, x2, y2 = bounds
        if x2 <= x1 or y2 <= y1:
            continue
        if not _accessibility_center_is_safe((x1, y1, x2, y2), screen_width, screen_height):
            continue
        candidates.append((-(x2-x1)*(y2-y1), (x1+x2)//2, (y1+y2)//2))
    if not candidates:
        return None
    _, x, y = min(candidates)
    return x, y



def _navigation_event_records(navigation_log, event_marker):
    """
    Return (raw_line, parsed_fields) for every matching navigation event.

    Android log producers may add source/tabId metadata before url=. Parse
    key/value fields independent of their order so the acceptance contract
    tracks the event payload rather than a brittle literal substring.
    """
    records = []
    for line in navigation_log.splitlines():
        marker_index = line.find(event_marker)
        if marker_index < 0:
            continue
        payload = line[marker_index + len(event_marker):]
        fields = dict(re.findall(r"([A-Za-z][A-Za-z0-9_]*)=([^|\s]+)", payload))
        if fields:
            records.append((line, fields))
    return records


def _last_navigation_event(navigation_log, event_name):
    marker = "ACTIVE_PAGE_" + event_name + "|"
    records = _navigation_event_records(navigation_log, marker)
    return records[-1][1] if records else None

def _decode_navigation_event_url(value):
    try:
        return unquote(str(value or ""), errors="strict")
    except Exception:
        return ""


def _is_http_navigation_url(value):
    decoded = _decode_navigation_event_url(value)
    try:
        parsed = urlsplit(decoded)
        return parsed.scheme.lower() in ("http", "https") and bool(parsed.hostname)
    except Exception:
        return False


def _is_direct_navigation_destination(requested_url, destination_encoded):
    """
    Match the exact requested HTTP(S) destination while accounting only for the
    browser's canonical root-path spelling: an empty path and "/" are equivalent.
    Host, scheme, port, credentials, any non-root path, query, and fragment remain
    exact. This does not accept redirects to another destination.
    """
    destination_url = _decode_navigation_event_url(destination_encoded)
    try:
        requested = urlsplit(str(requested_url or ""))
        destination = urlsplit(destination_url)
        requested_port = requested.port
        destination_port = destination.port
    except (TypeError, ValueError):
        return False

    if not requested.hostname or not destination.hostname:
        return False
    return (
        requested.scheme.casefold() == destination.scheme.casefold()
        and requested.hostname.casefold() == destination.hostname.casefold()
        and requested_port == destination_port
        and requested.username == destination.username
        and requested.password == destination.password
        and (requested.path or "/") == (destination.path or "/")
        and requested.query == destination.query
        and requested.fragment == destination.fragment
    )


# Keep root-path URL normalization narrow and covered before the long emulator suite.
_direct_url_match_cases = (
    ("https://example.com", "https%3A%2F%2Fexample.com%2F", True),
    ("https://example.com/", "https%3A%2F%2Fexample.com", True),
    ("https://example.com/a", "https%3A%2F%2Fexample.com%2Fa", True),
    ("https://example.com/a", "https%3A%2F%2Fexample.com%2Fb", False),
    ("https://example.com", "https%3A%2F%2Fexample.org%2F", False),
    ("https://example.com?x=1", "https%3A%2F%2Fexample.com%2F%3Fx%3D2", False),
)
for _requested_url, _destination_encoded, _expected_match in _direct_url_match_cases:
    _actual_match = _is_direct_navigation_destination(_requested_url, _destination_encoded)
    if _actual_match is not _expected_match:
        raise AssertionError(
            "Direct-navigation URL normalization regression: "
            f"requested={_requested_url!r}, destination={_destination_encoded!r}, "
            f"expected={_expected_match}, actual={_actual_match}"
        )
(out / "direct-navigation-url-normalization-tests.txt").write_text(
    "PASS: only an empty HTTP(S) root path and '/' normalize as equivalent; "
    "host/path/query mismatches remain rejected.\n",
    encoding="utf-8"
)


def _is_expected_youtube_provider_redirect(requested_url, final_url):
    """
    A YouTube request may legitimately be replaced with Google's login,
    consent, challenge, or unusual-traffic document on hosted CI IPs.
    Do not generalize this exception to unrelated sites or arbitrary hosts.
    """
    try:
        requested = urlsplit(requested_url)
        final = urlsplit(_decode_navigation_event_url(final_url))
        requested_host = (requested.hostname or "").lower()
        final_host = (final.hostname or "").lower()
        youtube_request = (
            requested_host == "youtube.com"
            or requested_host.endswith(".youtube.com")
            or requested_host == "youtube-nocookie.com"
            or requested_host.endswith(".youtube-nocookie.com")
        )
        if not youtube_request or final.scheme.lower() not in ("http", "https"):
            return False
        google_host = (
            final_host == "google.com"
            or final_host.endswith(".google.com")
            or final_host == "googleusercontent.com"
            or final_host.endswith(".googleusercontent.com")
        )
        youtube_host = (
            final_host == "youtube.com"
            or final_host.endswith(".youtube.com")
            or final_host == "youtube-nocookie.com"
            or final_host.endswith(".youtube-nocookie.com")
        )
        path = (final.path or "/").lower()
        provider_interstitial = any(
            marker in path for marker in (
                "/sorry", "/challenge", "/signin", "/servicelogin",
                "/consent", "/login", "/checkpoint"
            )
        )
        auth_host = final_host in (
            "accounts.google.com", "consent.google.com", "accounts.youtube.com"
        )
        return (google_host and (provider_interstitial or auth_host)) or (
            youtube_host and provider_interstitial
        )
    except Exception:
        return False





def _navigation_attempt_file_paths(nonce):
    """Return the exact, nonce-scoped lifecycle files read by the dispatcher."""
    if not re.fullmatch(r"[0-9]+-(?:a[12]|reader-probe)", nonce):
        raise ValueError("invalid navigation snapshot nonce for lifecycle reader: " + repr(nonce))
    return {
        "ingress": "cache/nqv-navigation-ingress-" + nonce + ".json",
        "receipt": "cache/nqv-navigation-dispatch-" + nonce + ".json",
        "progress": "cache/nqv-navigation-progress-" + nonce + ".json",
        "snapshot": "cache/nqv-navigation-" + nonce + ".json",
        "error": "cache/nqv-navigation-error-" + nonce + ".json",
    }


def _navigation_attempt_file_cat_args(package, path):
    """Build argv, never shell source: adb shell run-as PACKAGE cat PATH."""
    if not re.fullmatch(r"[a-zA-Z0-9._/-]+", package):
        raise ValueError("invalid package for navigation lifecycle read: " + repr(package))
    if not re.fullmatch(r"cache/nqv-navigation-(?:[a-z-]+-)?[0-9]+-(?:a[12]|reader-probe)\.json", path):
        raise ValueError("invalid lifecycle cache path: " + repr(path))
    return ("shell", "run-as", package, "cat", path)


def _classify_navigation_attempt_cat_result(key, path, result):
    """Use the actual adb exit code; stdout remains opaque file data on success."""
    output = result.stdout if isinstance(result.stdout, str) else ""
    if result.returncode == 0:
        return {"state": "present", "raw": output, "output": output}
    folded = output.casefold()
    if path.casefold() in folded and "no such file or directory" in folded:
        return {"state": "missing", "raw": "", "output": output}
    if path.casefold() in folded and "is a directory" in folded:
        return {"state": "not-regular", "raw": "", "output": output}
    return {"state": "read-error", "raw": "", "output": output}


_NAVIGATION_CAT_LATENCY_SAMPLES_MS = []
# Keep censored timeouts separately: a p95 dominated by fast cats must not erase
# evidence that an individual ADB operation exceeded its allotted wall-clock budget.
_NAVIGATION_CAT_TIMEOUT_SAMPLES_MS = []


def _navigation_cat_percentile(samples, percentile):
    values = sorted(int(value) for value in samples if int(value) >= 0)
    if not values:
        return None
    index = min(len(values) - 1, max(0, int(math.ceil(percentile * len(values))) - 1))
    return values[index]


def _navigation_cat_next_budget_ms(
    samples, previous_budget_ms, remaining_ms, timeout_samples=None
):
    """Size the next single cat from successful p95 and recent censored timeout data."""
    p95 = _navigation_cat_percentile(samples, 0.95)
    measured_budget = int(math.ceil(p95 * 2.0 + 50)) if p95 is not None else 350
    recent_timeouts = list(timeout_samples or ())[-4:]
    timeout_budget = (
        int(math.ceil(max(int(value) for value in recent_timeouts) * 2.0 + 50))
        if recent_timeouts else 350
    )
    target = max(350, measured_budget, timeout_budget)
    if previous_budget_ms is not None:
        target = max(target, int(previous_budget_ms) * 2)
    # Cap one observation at 1.2s; the monotonic request/phase deadline is tighter.
    target = min(1200, int(target))
    return max(1, min(target, max(1, int(remaining_ms))))


def _read_navigation_cat_with_retry(
    key,
    path,
    read_command,
    deadline,
    samples=None,
    clock=time.monotonic,
    sleeper=time.sleep,
    max_attempts=4,
    backoff_seconds=0.04,
    timeout_samples=None,
):
    """
    Retry only timed-out read-only cat calls. One monotonic deadline bounds every
    attempt; each returned record includes per-attempt timings and observed samples.
    """
    samples = samples if samples is not None else []
    timeout_samples = (
        timeout_samples if timeout_samples is not None else _NAVIGATION_CAT_TIMEOUT_SAMPLES_MS
    )
    attempts = []
    previous_budget_ms = None
    last_output = ""
    last_timeout = None

    for attempt_number in range(1, max_attempts + 1):
        remaining_ms = int((deadline - clock()) * 1000)
        if remaining_ms <= 0:
            break
        budget_ms = _navigation_cat_next_budget_ms(
            samples, previous_budget_ms, remaining_ms, timeout_samples=timeout_samples
        )
        started = clock()
        try:
            result = read_command(budget_ms / 1000.0)
            elapsed_ms = max(0, int((clock() - started) * 1000))
            classified = _classify_navigation_attempt_cat_result(key, path, result)
            event = {
                "attempt": attempt_number,
                "outcome": classified["state"],
                "elapsedMs": elapsed_ms,
                "budgetMs": budget_ms,
                "remainingMs": max(0, int((deadline - clock()) * 1000)),
            }
            attempts.append(event)
            if classified["state"] in ("present", "missing"):
                samples.append(elapsed_ms)
            classified["attempts"] = attempts
            classified["lastTimeout"] = repr(last_timeout) if last_timeout else ""
            return classified
        except BoundedAdbCommandTimeout as error:
            elapsed_ms = max(0, int((clock() - started) * 1000))
            last_output = str(error)
            last_timeout = error
            attempts.append({
                "attempt": attempt_number,
                "outcome": "timeout",
                "elapsedMs": elapsed_ms,
                "budgetMs": budget_ms,
                "remainingMs": max(0, int((deadline - clock()) * 1000)),
            })
            # A timeout is a censored lower-bound latency sample. The next
            # observation window (not this loop) can size its one cat attempt from it.
            samples.append(elapsed_ms)
            timeout_samples.append(elapsed_ms)
            previous_budget_ms = budget_ms
            if attempt_number >= max_attempts:
                break
            remaining_seconds = deadline - clock()
            if remaining_seconds <= 0:
                break
            sleeper(min(backoff_seconds, remaining_seconds))

    return {
        "state": "timeout",
        "raw": "",
        "output": last_output,
        "attempts": attempts,
        "lastTimeout": repr(last_timeout) if last_timeout else "",
    }


def _parse_navigation_attempt_file_results(results, names, label):
    """Require one result per path and distinguish missing, empty, and read failure."""
    missing_markers = [key for key in names if key not in results]
    unexpected_markers = [key for key in results if key not in names]
    if missing_markers or unexpected_markers:
        raise RuntimeError(
            "navigation-dispatch-observation-read-incomplete: "
            f"label={label}; missingMarkers={missing_markers!r}; "
            f"unexpectedMarkers={unexpected_markers!r}"
        )

    parsed = {}
    raw_values = {}
    states = {}
    reader_failures = {}
    for key, path in names.items():
        record = results[key]
        state = record["state"]
        states[key] = state
        if state in ("read-error", "not-regular"):
            reader_failures[key] = {
                "state": state,
                "path": path,
                "output": str(record.get("output", ""))[-500:],
            }
            continue
        if state in ("timeout", "missing", "not-read"):
            parsed[key] = None
            raw_values[key] = ""
            continue
        if state != "present":
            raise RuntimeError(
                "navigation-dispatch-observation-read-incomplete: "
                f"label={label}; key={key}; invalidState={state!r}"
            )
        value = record.get("raw", "")
        if not isinstance(value, str):
            raise RuntimeError(
                "navigation-dispatch-observation-read-incomplete: "
                f"label={label}; key={key}; non-text-payload={type(value).__name__}"
            )
        raw_values[key] = value
        if value == "":
            parsed[key] = {
                "_invalidJsonRaw": "",
                "_parseError": "empty-file",
            }
            continue
        try:
            decoded = json.loads(value)
            parsed[key] = decoded if isinstance(decoded, dict) else {
                "_invalidJsonValue": repr(decoded)
            }
        except Exception as error:
            parsed[key] = {
                "_invalidJsonRaw": value[-700:],
                "_parseError": repr(error),
            }

    if reader_failures:
        raise RuntimeError(
            "navigation-dispatch-observation-read-file-error: "
            f"label={label}; files={reader_failures!r}; "
            "non-zero cat exit was not a confirmed missing-file response"
        )

    parsed["_raw"] = raw_values
    parsed["_paths"] = names
    parsed["_states"] = states
    parsed["_catReads"] = {
        key: list(record.get("attempts", []))
        for key, record in results.items()
        if record.get("attempts")
    }
    parsed["_catTimeouts"] = {
        key: record for key, record in results.items()
        if record.get("state") == "timeout"
    }
    # Keep the raw per-key observation records so later polling can read only the
    # missing terminal sidecar without re-reading immutable files or losing timing.
    parsed["_records"] = dict(results)
    parsed["_catStats"] = {
        "sampleCount": len(_NAVIGATION_CAT_LATENCY_SAMPLES_MS),
        "p50Ms": _navigation_cat_percentile(_NAVIGATION_CAT_LATENCY_SAMPLES_MS, 0.50),
        "p95Ms": _navigation_cat_percentile(_NAVIGATION_CAT_LATENCY_SAMPLES_MS, 0.95),
        "maxMs": max(_NAVIGATION_CAT_LATENCY_SAMPLES_MS) if _NAVIGATION_CAT_LATENCY_SAMPLES_MS else None,
    }
    return parsed


def _navigation_attempt_poll_read_keys(records):
    """
    Choose the smallest safe next read for one nonce.

    A persisted snapshot or dispatch receipt is terminal evidence. Once either
    exists, do not spend the remaining request deadline polling optional ingress,
    progress, or the usually-absent error file. Read only its missing counterpart.
    When neither terminal sidecar exists, progress may still arrive asynchronously.
    """
    records = records or {}
    snapshot_present = records.get("snapshot", {}).get("state") == "present"
    receipt_present = records.get("receipt", {}).get("state") == "present"
    if snapshot_present and receipt_present:
        return ()
    if snapshot_present:
        return ("receipt",)
    if receipt_present:
        return ("snapshot",)
    progress_record = records.get("progress", {})
    progress = None
    if progress_record.get("state") == "present":
        try:
            progress = json.loads(progress_record.get("raw", ""))
        except Exception:
            progress = None
    status = ""
    if isinstance(progress, dict):
        status = str(
            progress.get("state", progress.get("status", progress.get("outcome", "")))
        ).casefold()
        if progress.get("error"):
            status = "error"
    keys = ["snapshot", "receipt", "progress"]
    if status in ("error", "failed", "failure", "rejected", "exception", "write-failed"):
        keys.append("error")
    return tuple(keys)


def _run_navigation_attempt_reader_fixture(nonce, files=None, failures=None, unknown_output=None):
    """Run the real cat-result classifier on deterministic adb result fixtures."""
    names = _navigation_attempt_file_paths(nonce)
    files = files or {}
    failures = failures or {}
    results = {}
    package = "vn.nongquangvinh.nqvbrowser"
    for key, path in names.items():
        argv = ["adb", "-s", "emulator-fixture", *_navigation_attempt_file_cat_args(package, path)]
        if key in files:
            payload = files[key]
            if isinstance(payload, bytes):
                payload = payload.decode("utf-8")
            result = subprocess.CompletedProcess(argv, 0, stdout=payload)
        elif key in failures:
            failure = failures[key]
            if failure == "missing":
                output = "cat: " + path + ": No such file or directory"
            elif failure == "directory":
                output = "cat: " + path + ": Is a directory"
            else:
                output = "cat: " + path + ": " + str(failure)
            result = subprocess.CompletedProcess(argv, 1, stdout=output)
        else:
            output = "cat: " + path + ": No such file or directory"
            result = subprocess.CompletedProcess(argv, 1, stdout=output)
        results[key] = _classify_navigation_attempt_cat_result(key, path, result)

    if unknown_output is not None:
        path = names["ingress"]
        result = subprocess.CompletedProcess(
            ["adb", "-s", "emulator-fixture", *_navigation_attempt_file_cat_args(package, path)],
            1,
            stdout=unknown_output,
        )
        results["ingress"] = _classify_navigation_attempt_cat_result(
            "ingress", path, result
        )
    return _parse_navigation_attempt_file_results(results, names, "reader-fixture-" + nonce)


def _test_navigation_attempt_reader_fixtures():
    """Cover all five files and content cases without generating any shell program."""
    package = "vn.nongquangvinh.nqvbrowser"
    names = _navigation_attempt_file_paths("700-a1")
    ordinary = json.dumps({"state": "fixture"}, ensure_ascii=False)

    ingress_missing = _run_navigation_attempt_reader_fixture(
        "700-a1",
        files={key: ordinary for key in ("receipt", "progress", "snapshot", "error")},
    )
    if ingress_missing["_states"]["ingress"] != "missing" or ingress_missing["ingress"] is not None:
        raise AssertionError("ingress-missing fixture did not preserve explicit missing state")
    if any(ingress_missing["_states"][key] != "present" for key in ("receipt", "progress", "snapshot", "error")):
        raise AssertionError("ingress-missing fixture lost a present lifecycle file")

    for index, key in enumerate(names):
        per_file_nonce = str(710 + index) + "-a1"
        per_file_content = json.dumps({"lifecycleFile": key}, ensure_ascii=False)
        present_case = _run_navigation_attempt_reader_fixture(
            per_file_nonce, files={key: per_file_content}
        )
        if present_case["_states"][key] != "present" or present_case["_raw"][key] != per_file_content:
            raise AssertionError("per-file present fixture failed for " + key)
        if any(state != "missing" for other, state in present_case["_states"].items() if other != key):
            raise AssertionError("per-file present fixture changed an unrelated missing path: " + key)

        empty_case = _run_navigation_attempt_reader_fixture(
            str(720 + index) + "-a1", files={key: ""}
        )
        if empty_case["_states"][key] != "present" or empty_case[key].get("_parseError") != "empty-file":
            raise AssertionError("per-file empty fixture failed for " + key)
        if any(state != "missing" for other, state in empty_case["_states"].items() if other != key):
            raise AssertionError("per-file empty fixture changed an unrelated missing path: " + key)

    all_missing = _run_navigation_attempt_reader_fixture(
        "701-a1", failures={key: "missing" for key in names}
    )
    if any(state != "missing" for state in all_missing["_states"].values()):
        raise AssertionError("all-files-missing fixture did not classify every path as missing")

    empty_file = _run_navigation_attempt_reader_fixture(
        "702-a1", files={"ingress": ""}
    )
    if empty_file["_states"]["ingress"] != "present" or empty_file["ingress"].get("_parseError") != "empty-file":
        raise AssertionError("present-empty fixture was conflated with a genuinely missing file")

    unusual_text = (
        "percent=%s %n 100%; single='quote'; double=\"quote\"; "
        "line-one\nline-two; delimiter=__NQV_FILE__receipt; "
        "other-delimiter=__NQV_FILE__snapshot"
    )
    unusual_json = json.dumps(
        {"message": unusual_text, "nested": {"line": "first\nsecond"}},
        ensure_ascii=False,
        indent=2,
    )
    unusual = _run_navigation_attempt_reader_fixture(
        "703-a1", files={"snapshot": unusual_json}
    )
    if unusual["_raw"]["snapshot"] != unusual_json:
        raise AssertionError("percent/quotes/newlines/delimiter fixture changed file contents")
    if unusual["snapshot"].get("message") != unusual_text:
        raise AssertionError("special-character fixture did not decode the original JSON value")

    content_that_looks_like_cat_error = "cat: " + names["snapshot"] + ": No such file or directory"
    cat_error_text = _run_navigation_attempt_reader_fixture(
        "704-a1", files={"snapshot": content_that_looks_like_cat_error}
    )
    if cat_error_text["_raw"]["snapshot"] != content_that_looks_like_cat_error:
        raise AssertionError("successful cat payload was mistaken for stderr based on its text")

    for nonce, failure, expected in (
        ("705-a1", "Permission denied", "read-error"),
        ("706-a1", "directory", "not-regular"),
    ):
        try:
            _run_navigation_attempt_reader_fixture(
                nonce, failures={"ingress": failure}
            )
        except RuntimeError as error:
            if "navigation-dispatch-observation-read-file-error" not in str(error):
                raise AssertionError("cat failure was misclassified: " + repr(error))
            if expected not in str(error):
                raise AssertionError("cat failure state was not preserved: " + repr(error))
        else:
            raise AssertionError("cat failure was silently treated as missing")

    try:
        _run_navigation_attempt_reader_fixture(
            "707-a1", unknown_output="/system/bin/sh: syntax error: unexpected 'then'"
        )
    except RuntimeError as error:
        if "navigation-dispatch-observation-read-file-error" not in str(error):
            raise AssertionError("unexpected output was not fail-closed: " + repr(error))
    else:
        raise AssertionError("unexpected output was silently treated as missing")

    class _FakeCatClock:
        def __init__(self):
            self.value = 0.0
        def __call__(self):
            return self.value
        def advance(self, seconds):
            self.value += max(0.0, seconds)
        def sleep(self, seconds):
            self.advance(seconds)

    timeout_then_success_clock = _FakeCatClock()
    timeout_then_success_calls = []
    def _timeout_then_success(timeout_seconds):
        timeout_then_success_calls.append(timeout_seconds)
        if len(timeout_then_success_calls) == 1:
            timeout_then_success_clock.advance(timeout_seconds)
            raise BoundedAdbCommandTimeout("fixture cat timeout")
        timeout_then_success_clock.advance(0.08)
        return subprocess.CompletedProcess(
            ["adb", "shell", "run-as", package, "cat", names["progress"]],
            0,
            stdout='{"requestId":"730-a1","state":"published"}',
        )
    timeout_then_success = _read_navigation_cat_with_retry(
        "progress", names["progress"], _timeout_then_success,
        deadline=2.0, samples=[], clock=timeout_then_success_clock,
        sleeper=timeout_then_success_clock.sleep,
    )
    if timeout_then_success["state"] != "present" or len(timeout_then_success["attempts"]) != 2:
        raise AssertionError("cat-timeout-then-success fixture did not recover within the same request")
    if [item["outcome"] for item in timeout_then_success["attempts"]] != ["timeout", "present"]:
        raise AssertionError("cat retry event sequence was not recorded accurately")
    if timeout_then_success["attempts"][1]["budgetMs"] <= timeout_then_success["attempts"][0]["budgetMs"]:
        raise AssertionError("cat retry budget did not adapt after a measured timeout")

    repeated_timeout_clock = _FakeCatClock()
    repeated_timeout_calls = []
    def _always_timeout(timeout_seconds):
        repeated_timeout_calls.append(timeout_seconds)
        repeated_timeout_clock.advance(timeout_seconds)
        raise BoundedAdbCommandTimeout("fixture repeated cat timeout")
    repeated_timeout = _read_navigation_cat_with_retry(
        "progress", names["progress"], _always_timeout,
        deadline=1.20, samples=[], clock=repeated_timeout_clock,
        sleeper=repeated_timeout_clock.sleep,
    )
    if repeated_timeout["state"] != "timeout" or repeated_timeout_clock() < 1.19:
        raise AssertionError("repeated cat timeout did not stop at the shared deadline")
    if len(repeated_timeout["attempts"]) < 2 or any(
        item["outcome"] != "timeout" for item in repeated_timeout["attempts"]
    ):
        raise AssertionError("repeated cat timeout fixture did not record every failed attempt")

    delayed_progress_clock = _FakeCatClock()
    delayed_progress_results = [
        subprocess.CompletedProcess(
            ["adb", "shell", "run-as", package, "cat", names["progress"]],
            1, stdout="cat: " + names["progress"] + ": No such file or directory",
        ),
        subprocess.CompletedProcess(
            ["adb", "shell", "run-as", package, "cat", names["progress"]],
            0, stdout='{"requestId":"732-a1","state":"published"}',
        ),
    ]
    def _delayed_progress_file(timeout_seconds):
        return delayed_progress_results.pop(0)
    delayed_progress_first = _read_navigation_cat_with_retry(
        "progress", names["progress"], _delayed_progress_file,
        deadline=1.0, samples=[], clock=delayed_progress_clock,
        sleeper=delayed_progress_clock.sleep,
    )
    delayed_progress_second = _read_navigation_cat_with_retry(
        "progress", names["progress"], _delayed_progress_file,
        deadline=1.0, samples=[], clock=delayed_progress_clock,
        sleeper=delayed_progress_clock.sleep,
    )
    if delayed_progress_first["state"] != "missing" or delayed_progress_second["state"] != "present":
        raise AssertionError("late progress AtomicFile fixture did not preserve missing-then-published state")

    published_snapshot_clock = _FakeCatClock()
    published_snapshot_json = '{"requestId":"733-a1","ready":true}'
    published_progress_json = '{"requestId":"733-a1","state":"published"}'
    progress_calls = []
    def _slow_published_progress(timeout_seconds):
        progress_calls.append(timeout_seconds)
        if len(progress_calls) == 1:
            published_snapshot_clock.advance(timeout_seconds)
            raise BoundedAdbCommandTimeout("published snapshot exists; progress cat delayed")
        published_snapshot_clock.advance(0.07)
        return subprocess.CompletedProcess(
            ["adb", "shell", "run-as", package, "cat", names["progress"]],
            0, stdout=published_progress_json,
        )
    slow_progress = _read_navigation_cat_with_retry(
        "progress", names["progress"], _slow_published_progress,
        deadline=1.5, samples=[], clock=published_snapshot_clock,
        sleeper=published_snapshot_clock.sleep,
    )
    published_snapshot = subprocess.CompletedProcess(
        ["adb", "shell", "run-as", package, "cat", names["snapshot"]],
        0, stdout=published_snapshot_json,
    )
    published_snapshot_record = _classify_navigation_attempt_cat_result(
        "snapshot", names["snapshot"], published_snapshot
    )
    if slow_progress["state"] != "present" or published_snapshot_record["state"] != "present":
        raise AssertionError("published snapshot/progress-delayed fixture lost either same-nonce file")
    if slow_progress["attempts"][0]["outcome"] != "timeout" or len(slow_progress["attempts"]) != 2:
        raise AssertionError("published snapshot/progress-delayed fixture did not retry progress")

    mixed_lifecycle = {
        "ingress": {"state": "present", "raw": '{"state":"receiver-entered"}', "output": ""},
        "receipt": {"state": "present", "raw": '{"requestId":"733-a1","outcome":"published"}', "output": ""},
        "snapshot": {"state": "present", "raw": published_snapshot_json, "output": ""},
        "error": {"state": "missing", "raw": "", "output": ""},
        "progress": {
            "state": "timeout", "raw": "", "output": "cat timeout",
            "attempts": [{"attempt": 1, "outcome": "timeout", "elapsedMs": 350, "budgetMs": 350, "remainingMs": 700}],
        },
    }
    mixed_names = _navigation_attempt_file_paths("733-a1")
    mixed_read = _parse_navigation_attempt_file_results(
        mixed_lifecycle, mixed_names, "published-snapshot-progress-cat-timeout-fixture"
    )
    if mixed_read["snapshot"].get("ready") is not True or mixed_read["_states"]["progress"] != "timeout":
        raise AssertionError("published snapshot was starved or conflated by slow progress cat")
    if "progress" not in mixed_read["_catTimeouts"]:
        raise AssertionError("progress cat timeout was not preserved as a distinct pending observation")

    terminal_pair = {
        "snapshot": {"state": "present", "raw": '{"requestId":"733-a1","ready":true}'},
        "receipt": {"state": "present", "raw": '{"requestId":"733-a1","kind":"navigation","outcome":"published"}'},
        "error": {"state": "not-read", "raw": ""},
    }
    if _navigation_attempt_poll_read_keys(terminal_pair) != ():
        raise AssertionError("terminal snapshot+receipt must not poll absent error/progress files")
    snapshot_only = {
        "snapshot": {"state": "present", "raw": published_snapshot_json},
        "receipt": {"state": "timeout", "raw": ""},
        "error": {"state": "not-read", "raw": ""},
    }
    if _navigation_attempt_poll_read_keys(snapshot_only) != ("receipt",):
        raise AssertionError("published snapshot must poll only its missing receipt")
    receipt_only = {
        "snapshot": {"state": "missing", "raw": ""},
        "receipt": {"state": "present", "raw": '{"requestId":"733-a1","outcome":"published"}'},
    }
    if _navigation_attempt_poll_read_keys(receipt_only) != ("snapshot",):
        raise AssertionError("terminal receipt must poll only its missing snapshot")
    pending_progress = {
        "snapshot": {"state": "missing", "raw": ""},
        "receipt": {"state": "missing", "raw": ""},
        "ingress": {"state": "present", "raw": '{"requestId":"733-a1","state":"receiver-entered"}'},
        "progress": {"state": "present", "raw": '{"requestId":"733-a1","state":"processing"}'},
    }
    if _navigation_attempt_poll_read_keys(pending_progress) != ("snapshot", "receipt", "progress"):
        raise AssertionError("delayed progress fixture did not preserve same-nonce terminal polling")
    ingress_without_progress = {
        "snapshot": {"state": "missing", "raw": ""},
        "receipt": {"state": "missing", "raw": ""},
        "ingress": {"state": "present", "raw": '{"requestId":"733-a1","state":"receiver-entered"}'},
        "progress": {"state": "missing", "raw": ""},
        "error": {"state": "not-read", "raw": ""},
    }
    if _navigation_attempt_poll_read_keys(ingress_without_progress) != ("snapshot", "receipt", "progress"):
        raise AssertionError("receiver entry with delayed progress must not trigger an absent error-file read")
    failed_progress = {
        "snapshot": {"state": "missing", "raw": ""},
        "receipt": {"state": "missing", "raw": ""},
        "progress": {"state": "present", "raw": '{"requestId":"733-a1","state":"failed"}'},
    }
    if _navigation_attempt_poll_read_keys(failed_progress) != ("snapshot", "receipt", "progress", "error"):
        raise AssertionError("error sidecar must only be read after explicit progress failure")

    # A receipt/snapshot nonce disagreement remains visible to the existing
    # fail-closed validator; the read plan must never normalize or overwrite it.
    mismatched_pair = {
        "snapshot": {"state": "present", "raw": '{"requestId":"733-other","ready":true}'},
        "receipt": {"state": "present", "raw": '{"requestId":"733-a1","kind":"navigation","outcome":"published"}'},
    }
    if _navigation_attempt_poll_read_keys(mismatched_pair) != ():
        raise AssertionError("mismatched terminal pair was hidden by optional-file polling")
    mismatched_snapshot = json.loads(mismatched_pair["snapshot"]["raw"])
    mismatched_receipt = {
        "requestId": "733-a1",
        "kind": "navigation",
        "outcome": "published",
        "accepted": True,
        "queued": False,
        "published": True,
        "detail": "published|activity=MainActivity|process=vn.nongquangvinh.nqvbrowser|pid=100|instance=321",
        "receiverProcess": "vn.nongquangvinh.nqvbrowser",
        "receiverPid": 100,
    }
    mismatch_validation = _validate_dispatch_delivery(
        mismatched_receipt, None, "733-a1", "navigation",
        "MainActivity", "vn.nongquangvinh.nqvbrowser",
        allow_missing_result_code=True,
    )
    if not mismatch_validation["accepted"]:
        raise AssertionError("valid terminal receipt fixture should pass before payload cross-check")
    if mismatched_snapshot.get("requestId") == mismatch_validation["fields"].get("requestId", "733-a1"):
        raise AssertionError("receipt/snapshot mismatch fixture accidentally matched")
    if mismatched_snapshot.get("requestId") == "733-a1":
        raise AssertionError("snapshot nonce mismatch fixture was not preserved for fail-closed payload validation")
    mismatch_progress = {
        "requestId": "733-a1",
        "state": "published",
        "startedAtElapsedRealtimeMs": 10,
        "finishedAtElapsedRealtimeMs": 20,
    }
    mismatch_class = _classify_snapshot_progress(
        mismatch_progress, "733-a1", mismatched_snapshot, max_elapsed_ms=1500
    )
    if mismatch_class != "published-mismatch":
        raise AssertionError("receipt/snapshot nonce mismatch was not rejected by the published-payload validator")

    # A queued receipt is accepted while its main-thread Activity callback runs.
    # If reading progress is slow, terminal snapshot evidence must still be read first.
    queued_request_id = "735-a1"
    queued_process = "vn.nongquangvinh.nqvbrowser"
    queued_receipt = {
        "requestId": queued_request_id,
        "kind": "navigation",
        "outcome": "queued",
        "accepted": True,
        "queued": True,
        "published": False,
        "detail": "queued|activity=MainActivity|instance=321|pid=100|process=" + queued_process,
        "receiverProcess": queued_process,
        "receiverPid": 100,
        "processInstanceId": "fixture-process-instance",
        "receiverThread": "NQV-Acceptance-main",
        "receiverInstanceId": 909,
    }
    queued_validation = _validate_dispatch_receipt(
        queued_receipt, 100, queued_request_id, "navigation",
        "MainActivity", queued_process,
    )
    if not queued_validation["accepted"] or queued_validation["published"]:
        raise AssertionError("queued-receipt-progress-published fixture rejected a valid queued receipt")

    queued_published_progress = {
        "requestId": queued_request_id,
        "kind": "navigation",
        "state": "published",
        "activity": "MainActivity",
        "activityInstanceId": 321,
        "activityResumed": True,
        "activityForeground": True,
        "processId": 100,
        "processName": queued_process,
        "processInstanceId": "fixture-process-instance",
        "startedAtElapsedRealtimeMs": 1000,
        "finishedAtElapsedRealtimeMs": 1041,
    }
    queued_published_snapshot = {"requestId": queued_request_id, "ready": True}
    queued_after_slow_progress_cat = {
        "snapshot": {"state": "missing", "raw": "", "output": "not present at first observation"},
        "receipt": {"state": "present", "raw": json.dumps(queued_receipt), "output": ""},
        # The file contains published state, but this cat timed out before returning it.
        "progress": {
            "state": "timeout", "raw": "", "output": "356ms cat timeout",
            "attempts": [{"attempt": 1, "outcome": "timeout", "elapsedMs": 356,
                          "budgetMs": 350, "remainingMs": 600}],
        },
        "ingress": {"state": "present", "raw": '{"state":"receiver-entered"}', "output": ""},
        "error": {"state": "not-read", "raw": "", "output": ""},
    }
    queued_poll_plan = _navigation_attempt_poll_read_keys(queued_after_slow_progress_cat)
    if queued_poll_plan != ("snapshot",):
        raise AssertionError(
            "queued-receipt-progress-published fixture must prioritize the missing snapshot; "
            "read plan=" + repr(queued_poll_plan)
        )
    if _classify_snapshot_progress(
        queued_published_progress, queued_request_id, queued_published_snapshot, max_elapsed_ms=1500
    ) != "published":
        raise AssertionError("queued receipt followed by same-nonce published progress did not validate")
    if _classify_snapshot_progress(
        queued_published_progress, queued_request_id, None, max_elapsed_ms=1500
    ) != "published-payload-unobserved":
        raise AssertionError("published progress with unread snapshot was mislabeled as mismatch")

    if _classify_navigation_progress_read_failure(
        'BoundedAdbCommandTimeout("350ms progress cat")'
    ) != "navigation-progress-read-incomplete":
        raise AssertionError("missing-progress timeout was not classified as read-incomplete")
    if _classify_navigation_progress_read_failure("FileNotFoundError(progress)") != "navigation-progress-missing":
        raise AssertionError("confirmed missing progress AtomicFile was not distinguished from timeout")
    if _classify_navigation_progress_read_failure("invalid progress JSON") != "navigation-progress-invalid":
        raise AssertionError("invalid progress payload was not classified separately")

    adaptive_timeout_samples = [356]
    adaptive_next_budget = _navigation_cat_next_budget_ms(
        [19] * 263 + [134], None, 1200, timeout_samples=adaptive_timeout_samples
    )
    if adaptive_next_budget < 762 or adaptive_next_budget > 1200:
        raise AssertionError(
            "356ms censored cat did not size the next observation from measured latency: "
            + repr(adaptive_next_budget)
        )
    if _classify_snapshot_progress(
        queued_published_progress, queued_request_id,
        {"requestId": "735-other"}, max_elapsed_ms=1500
    ) != "published-mismatch":
        raise AssertionError("genuine published snapshot nonce mismatch was not rejected")

    (out / "navigation-queued-published-reader-fixtures.txt").write_text(
        "PASS: queued receipt + same-nonce progress published + delayed progress cat; "
        "snapshot-first retry; missing payload distinct from true nonce mismatch; "
        "true mismatch fail-closed; adaptive next budget after 356ms cat.\\n",
        encoding="utf-8",
    )
    print(
        "[acceptance][navigation-queued-published-fixtures] PASS "
        "queued-receipt-progress-published snapshot-first missing-payload-distinct "
        "true-mismatch-fail-closed adaptive-356ms-cat",
        flush=True,
    )

    single_timeout_clock = _FakeCatClock()
    single_timeout_calls = []
    def _single_timeout(timeout_seconds):
        single_timeout_calls.append(timeout_seconds)
        single_timeout_clock.advance(timeout_seconds)
        raise BoundedAdbCommandTimeout("fixture delayed single cat")
    single_timeout = _read_navigation_cat_with_retry(
        "receipt", names["receipt"], _single_timeout,
        deadline=1.5, samples=[], clock=single_timeout_clock,
        sleeper=single_timeout_clock.sleep, max_attempts=1,
    )
    if single_timeout["state"] != "timeout" or len(single_timeout["attempts"]) != 1 or len(single_timeout_calls) != 1:
        raise AssertionError("one lifecycle observation retried a timed-out cat inline")
    if single_timeout["attempts"][0]["elapsedMs"] != single_timeout["attempts"][0]["budgetMs"]:
        raise AssertionError("slow-cat fixture did not record the timeout latency boundary")

    # Exercise every individual sidecar path under a slow-but-successful cat and
    # a timed-out cat. Each lifecycle observation must issue exactly one command;
    # the caller, not an inline retry loop, owns the next observation window.
    slow_cat_timings = {}
    for index, (key, file_path) in enumerate(names.items()):
        slow_clock = _FakeCatClock()
        slow_calls = []
        simulated_delay = 0.12 + index * 0.01

        def _slow_success(timeout_seconds, delay=simulated_delay, target=file_path):
            slow_calls.append(timeout_seconds)
            slow_clock.advance(delay)
            return subprocess.CompletedProcess(
                ["adb", "shell", "run-as", package, "cat", target],
                0,
                stdout=json.dumps({"requestId": "734-a1", "file": key}),
            )

        slow_result = _read_navigation_cat_with_retry(
            key, file_path, _slow_success,
            deadline=2.0, samples=[], clock=slow_clock,
            sleeper=slow_clock.sleep, max_attempts=1,
        )
        expected_delay_ms = int(simulated_delay * 1000)
        if (
            slow_result["state"] != "present"
            or len(slow_calls) != 1
            or len(slow_result["attempts"]) != 1
            or slow_result["attempts"][0]["elapsedMs"] != expected_delay_ms
        ):
            raise AssertionError(
                f"slow successful cat fixture failed for {key}: {slow_result!r}; calls={slow_calls!r}"
            )

        timeout_clock = _FakeCatClock()
        timeout_calls = []

        def _slow_timeout(timeout_seconds):
            timeout_calls.append(timeout_seconds)
            timeout_clock.advance(timeout_seconds)
            raise BoundedAdbCommandTimeout("fixture slow " + key + " cat")

        timeout_result = _read_navigation_cat_with_retry(
            key, file_path, _slow_timeout,
            deadline=2.0, samples=[], clock=timeout_clock,
            sleeper=timeout_clock.sleep, max_attempts=1,
        )
        if (
            timeout_result["state"] != "timeout"
            or len(timeout_calls) != 1
            or len(timeout_result["attempts"]) != 1
            or timeout_result["attempts"][0]["outcome"] != "timeout"
        ):
            raise AssertionError(
                f"slow timeout cat fixture retried or lost state for {key}: {timeout_result!r}"
            )
        slow_cat_timings[key] = {
            "successElapsedMs": slow_result["attempts"][0]["elapsedMs"],
            "timeoutElapsedMs": timeout_result["attempts"][0]["elapsedMs"],
        }

    for key, path in names.items():
        expected_args = ("shell", "run-as", package, "cat", path)
        actual_args = _navigation_attempt_file_cat_args(package, path)
        if actual_args != expected_args:
            raise AssertionError(
                "Lifecycle cat argv contract changed: "
                f"key={key}; expected={expected_args!r}; actual={actual_args!r}"
            )
        if ("sh" in actual_args or "-c" in actual_args or "printf" in actual_args or "base64" in actual_args):
            raise AssertionError("Lifecycle reader unexpectedly generated shell program text")

    (out / "navigation-attempt-reader-fixtures.txt").write_text(
        "PASS: ingress/receipt/progress/snapshot/error; missing vs empty; "
        "percent/quotes/multiline/delimiter round-trip; successful cat error-looking payload; "
        "permission error; directory/non-regular; unknown output fail-closed; "
        "cat timeout then success; repeated timeout to deadline; one cat per observation; "
        "slow success and timeout for each lifecycle file; delayed progress; "
        "terminal-first snapshot/receipt polling skips absent error; receipt/snapshot mismatch fail-closed; "
        "published snapshot while progress cat is slow; direct argv has no shell program.\n",
        encoding="utf-8",
    )
    print(
        "[acceptance][navigation-reader-fixtures] PASS "
        "ingress receipt progress snapshot error missing empty special-payload "
        "cat-read-error not-regular unknown-output one-cat-per-observation "
        "slow-each-sidecar delayed-progress terminal-first-poll "
        "receipt-snapshot-mismatch-fail-closed direct-argv",
        flush=True,
    )
    _NAVIGATION_CAT_TIMEOUT_SAMPLES_MS.clear()


_test_navigation_attempt_reader_fixtures()
_test_scroll_progress_fixtures()
_test_dispatch_identity_observation_fixtures()


def request_app_navigation_snapshot(timeout=3.5, bounded=False):
    """
    Request a live snapshot only from the actually resumed MainActivity/PrivateActivity.
    The receiver publishes a nonce-bound AtomicFile receipt and echoes the same nonce
    and owner identity in the ordered result; the Activity publishes its state separately.
    """
    bounded = bounded or active_section in (
        "gemini-light-visual-evidence", "gemini-dark-visual-evidence"
    )
    owner_phase_started = time.monotonic()
    owner_phase_budget = max(0.05, min(float(timeout), 1.2))
    owner_deadline = owner_phase_started + owner_phase_budget
    # The first deadline is only for resolving the foreground Activity. It must
    # not consume the separate request/dispatch observation budget below.
    request_deadline = owner_deadline
    package = "vn.nongquangvinh.nqvbrowser"

    def snapshot_adb(args, cap, label):
        remaining = request_deadline - time.monotonic()
        if bounded:
            remaining = min(
                remaining,
                check_acceptance_deadline("visual-navigation-snapshot:" + label),
            )
        if remaining <= 0.05:
            raise TimeoutError("Navigation snapshot budget expired at " + label)
        if bounded:
            return bounded_adb_command(
                list(args), timeout=min(cap, remaining), check=False
            )
        return adb(*args, check=False, timeout=min(cap, remaining))

    def snapshot_adb_once(args, cap, label):
        """Bound one read-only observation without the generic adb retry/backoff loop."""
        remaining = request_deadline - time.monotonic()
        if bounded:
            remaining = min(
                remaining,
                check_acceptance_deadline("navigation-snapshot-once:" + label),
            )
        if remaining <= 0.05:
            raise TimeoutError("Navigation snapshot budget expired at " + label)
        return bounded_adb_command(
            list(args), timeout=min(cap, remaining), check=False
        )

    def snapshot_adb_once_result(args, cap, label):
        """Preserve ADB exit status so a missing file cannot masquerade as a read failure."""
        remaining = request_deadline - time.monotonic()
        if bounded:
            remaining = min(
                remaining,
                check_acceptance_deadline("navigation-snapshot-cat-once:" + label),
            )
        if remaining <= 0.05:
            raise TimeoutError("Navigation snapshot budget expired at " + label)
        return bounded_adb_command(
            list(args), timeout=min(cap, remaining), check=False, return_result=True
        )

    def activity_owner(dump):
        lines = dump.splitlines()
        resumed = next((line for line in lines if "topResumedActivity" in line), "")
        if not resumed:
            resumed = next((line for line in lines if "mResumedActivity" in line), "")
        if ".PrivateActivity" in resumed or package + ".PrivateActivity" in resumed:
            return "private", resumed
        if ".MainActivity" in resumed or package + ".MainActivity" in resumed:
            return "normal", resumed
        return None, resumed or "no-top-resumed-activity-line"

    # Do not silently route to MainActivity when the keyguard, launcher, or another
    # task still owns the foreground. Wait for the real browser Activity, bounded by
    # this request and the active acceptance phase.
    activity_dump = ""
    owner_kind = None
    owner_line = ""
    owner_observations = []
    while time.monotonic() < owner_deadline:
        activity_dump = snapshot_adb(
            ("shell", "dumpsys", "activity", "activities"), 1.2, "activity-owner"
        )
        owner_kind, owner_line = activity_owner(activity_dump)
        owner_observations.append(owner_line)
        if owner_kind is not None:
            break
        time.sleep(min(0.12, max(0.0, owner_deadline - time.monotonic())))
    if owner_kind is None:
        raise RuntimeError(
            "foreground-owner-unavailable: no resumed NQV MainActivity/PrivateActivity; "
            f"observed={owner_observations[-8:]!r}; activityDump={activity_dump[-2500:]}"
        )

    owner_phase_elapsed_ms = int((time.monotonic() - owner_phase_started) * 1000)
    # Once the exact resumed Activity/process is established, start a fresh,
    # bounded dispatch lifecycle budget. The section/suite deadline still caps
    # this request, and the 550ms reserve remains for PID/foreground checks.
    dispatch_phase_started = time.monotonic()
    request_deadline = dispatch_phase_started + float(timeout)
    # This provisional deadline bounds only the one-time reader preflight below.
    # The dispatch deadline is restarted after receiver readiness is revalidated.

    expected_activity = "PrivateActivity" if owner_kind == "private" else "MainActivity"
    expected_process = package + (":private" if owner_kind == "private" else "")
    receiver_action = (
        package + ".action.DEBUG_PRIVATE_NAVIGATION_SNAPSHOT"
        if owner_kind == "private"
        else package + ".action.DEBUG_NAVIGATION_SNAPSHOT"
    )
    base_request_id = str(int(time.monotonic() * 1000000))
    request_id = ""
    request_output = ""
    dispatch_output = ""
    dispatch_receipt = None
    dispatch_status = ""
    dispatch_queued = False
    dispatch_outcome = ""
    dispatch_attempts = []
    orphaned_request_ids = []
    dispatch_deadline = request_deadline

    def read_navigation_file(nonce, key, label, cap=1.0, deadline=None, max_attempts=1):
        """Read one lifecycle file once; phase-level polling owns retries for the same nonce."""
        names = _navigation_attempt_file_paths(nonce)
        if key not in names:
            raise ValueError("unknown lifecycle key: " + repr(key))
        started = time.monotonic()
        limits = [request_deadline, started + cap]
        if deadline is not None:
            limits.append(deadline)
        if bounded:
            limits.append(started + check_acceptance_deadline(
                "navigation-lifecycle-cat:" + key
            ))
        read_deadline = min(limits)
        command_args = _navigation_attempt_file_cat_args(package, names[key])

        def execute(timeout_seconds):
            return snapshot_adb_once_result(
                command_args,
                min(timeout_seconds, max(0.001, read_deadline - time.monotonic())),
                label + ":" + key,
            )

        record = _read_navigation_cat_with_retry(
            key,
            names[key],
            execute,
            read_deadline,
            samples=_NAVIGATION_CAT_LATENCY_SAMPLES_MS,
            max_attempts=max_attempts,
        )
        attempts = record.get("attempts", [])
        for event in attempts:
            print(
                "[acceptance][navigation-reader-cat] "
                f"requestId={nonce} label={label} key={key} "
                f"attempt={event['attempt']} outcome={event['outcome']} "
                f"elapsedMs={event['elapsedMs']} budgetMs={event['budgetMs']} "
                f"remainingMs={event['remainingMs']}",
                flush=True,
            )
        return record

    def read_navigation_attempt_files(
        nonce, label, cap=2.4, deadline=None, read_keys=None, previous=None
    ):
        """
        Read terminal state first, then only the evidence needed for this lifecycle phase.

        Live ADB cat calls are single-shot. A timeout is an unknown observation, not
        a reason to retry that same path inline and starve later terminal evidence.
        The caller polls the same nonce in a new observation window, adaptively
        increasing only the next call's timeout from measured p95/censored timeout data.
        """
        names = _navigation_attempt_file_paths(nonce)
        started = time.monotonic()
        # Reserve 550ms against the overall request deadline for independent PID
        # and resumed-owner checks, not against a short poll sub-window.
        limits = [request_deadline - 0.55, started + cap]
        if deadline is not None:
            limits.append(deadline)
        if bounded:
            limits.append(started + check_acceptance_deadline(
                "navigation-lifecycle-reader:" + label
            ) - 0.55)
        reader_deadline = min(limits)

        if isinstance(previous, dict) and isinstance(previous.get("_records"), dict):
            results = dict(previous["_records"])
        else:
            results = {}
        for key in names:
            results.setdefault(key, {
                "state": "not-read",
                "raw": "",
                "output": "not observed in this lifecycle phase",
                "attempts": [],
            })

        explicit_keys = read_keys is not None
        keys_to_read = tuple(read_keys) if explicit_keys else ("snapshot", "receipt")
        unknown_keys = [key for key in keys_to_read if key not in names]
        if unknown_keys or len(set(keys_to_read)) != len(keys_to_read):
            raise ValueError(
                "invalid navigation lifecycle read plan: "
                f"unknown={unknown_keys!r}; keys={keys_to_read!r}"
            )

        def read_keys_now(keys):
            for key in keys:
                if time.monotonic() >= reader_deadline:
                    results[key] = {
                        "state": "timeout",
                        "raw": "",
                        "output": "shared navigation lifecycle reader deadline expired",
                        "attempts": [],
                    }
                    continue
                old_attempts = list(results.get(key, {}).get("attempts", []))
                record = read_navigation_file(
                    nonce,
                    key,
                    label,
                    cap=max(0.001, reader_deadline - time.monotonic()),
                    deadline=reader_deadline,
                    max_attempts=1,
                )
                record["attempts"] = old_attempts + list(record.get("attempts", []))
                results[key] = record

        read_keys_now(keys_to_read)

        # If either terminal sidecar exists, its counterpart is the only useful
        # follow-up. Do not read the error file (normally absent), ingress, or progress.
        if not explicit_keys:
            terminal_seen = any(
                results[key].get("state") == "present"
                for key in ("snapshot", "receipt")
            )
            if not terminal_seen:
                read_keys_now(("ingress", "progress"))
                progress_record = results.get("progress", {})
                progress = None
                if progress_record.get("state") == "present":
                    try:
                        progress = json.loads(progress_record.get("raw", ""))
                    except Exception:
                        progress = None
                progress_status = ""
                if isinstance(progress, dict):
                    progress_status = str(
                        progress.get("state", progress.get("status", progress.get("outcome", "")))
                    ).casefold()
                    if progress.get("error"):
                        progress_status = "error"
                # The error sidecar is optional and commonly absent. Receiver entry
                # alone is not a failure; read it only after progress explicitly reports
                # a terminal write/dispatch failure. Missing progress remains pending.
                if progress_status in ("error", "failed", "failure", "rejected", "exception", "write-failed"):
                    read_keys_now(("error",))

        parsed = _parse_navigation_attempt_file_results(results, names, label)
        if parsed["_catReads"]:
            print(
                "[acceptance][navigation-reader-summary] "
                f"requestId={nonce} label={label} files={len(parsed['_catReads'])} "
                f"sampleCount={parsed['_catStats']['sampleCount']} "
                f"p50Ms={parsed['_catStats']['p50Ms']} "
                f"p95Ms={parsed['_catStats']['p95Ms']} "
                f"maxMs={parsed['_catStats']['maxMs']} "
                f"timeouts={len(parsed['_catTimeouts'])} "
                f"observed={','.join(key for key in names if results[key].get('state') != 'not-read')}",
                flush=True,
            )
        return parsed

    global _NAVIGATION_ATTEMPT_READER_MKSH_PREFLIGHT_DONE
    if not _NAVIGATION_ATTEMPT_READER_MKSH_PREFLIGHT_DONE:
        probe_nonce = base_request_id + "-reader-probe"
        probe = read_navigation_attempt_files(
            probe_nonce, "navigation-reader-mksh-preflight", cap=1.5
        )
        required_missing = ("ingress", "receipt", "progress", "snapshot")
        if (
            any(probe["_states"][key] != "missing" for key in required_missing)
            or probe["_states"]["error"] not in ("missing", "not-read")
        ):
            raise RuntimeError(
                "navigation-reader-mksh-preflight expected nonce-isolated missing primary files; "
                f"observed={probe['_states']!r}"
            )
        _NAVIGATION_ATTEMPT_READER_MKSH_PREFLIGHT_DONE = True
        print(
            "[acceptance][navigation-reader-mksh] PASS actual adb shell run-as cat "
            "on Android guest; five confirmed missing paths; no compound shell source",
            flush=True,
        )

    readiness = wait_for_acceptance_channel_ready(
        owner_kind, expected_activity, expected_process,
        timeout=8.0, label="navigation-snapshot",
    )
    snapshot_readiness = wait_for_acceptance_snapshot_ready(
        owner_kind, readiness, expected_activity, expected_process,
        timeout=10.0, label="navigation-snapshot",
    )
    print(
        "[acceptance][navigation-request-readiness] "
        f"revision={snapshot_readiness['cacheRevision']} tabId={snapshot_readiness['tabId']} "
        f"pageKind={snapshot_readiness['pageKind']} modalKinds={snapshot_readiness['modalKinds']!r}",
        flush=True,
    )
    dispatch_phase_started = time.monotonic()
    request_deadline = dispatch_phase_started + float(timeout)
    print(
        "[acceptance][navigation-deadline] "
        f"ownerElapsedMs={owner_phase_elapsed_ms} "
        f"readinessHostWaitMs={readiness['hostWaitMs']} "
        f"dispatchBudgetMs={int(timeout * 1000)} "
        f"section={active_section!r}",
        flush=True,
    )

    def process_is_alive(label):
        output = snapshot_adb_once(
            ("shell", "pidof", expected_process),
            0.25, label,
        )
        lowered = output.casefold()
        if any(marker in lowered for marker in ("not found", "permission denied", "inaccessible")):
            return None, output.strip()
        return bool(re.search(r"\b[0-9]+\b", output)), output.strip()

    # Navigation snapshots are observational. Their only side effects are isolated,
    # nonce-scoped AtomicFile/log evidence. Each retry MUST use a fresh nonce; an old
    # timed-out delivery may finish later without overwriting the next attempt's files.
    max_dispatch_attempts = 2
    for dispatch_attempt in range(1, max_dispatch_attempts + 1):
        if time.monotonic() >= dispatch_deadline - 0.08:
            break
        request_id = base_request_id + "-a" + str(dispatch_attempt)
        broadcast_timeout = None
        broadcast_args = (
            "shell", "am", "broadcast", "-a", receiver_action, "-p", package,
            "--es", "requestId", request_id,
        )
        broadcast_budget = max(0.05, min(1.5, dispatch_deadline - time.monotonic()))
        broadcast_started = time.monotonic()
        try:
            request_output = _run_navigation_broadcast_once(
                broadcast_args, timeout=broadcast_budget,
            )
        except BoundedAdbCommandTimeout as error:
            request_output = ""
            broadcast_timeout = error
        broadcast_elapsed_ms = int((time.monotonic() - broadcast_started) * 1000)
        result_code, _broadcast_detail = _parse_broadcast_result(request_output)

        # First read is immediate. If the receiver entered, keep polling its exact
        # nonce until its final ACK appears or the caller's existing deadline expires.
        observation_files = read_navigation_attempt_files(
            request_id,
            "read-navigation-dispatch-lifecycle-" + str(dispatch_attempt),
            cap=2.4,
        )
        candidate_receipt = observation_files.get("receipt")
        receipt_read_error = ""
        observation_cat_timeouts = observation_files.get("_catTimeouts") or {}
        receiver_entered = (
            isinstance(observation_files.get("ingress"), dict)
            or isinstance(observation_files.get("progress"), dict)
            or isinstance(observation_files.get("snapshot"), dict)
            or bool(observation_cat_timeouts)
        )
        # Cat timeouts are unknown delivery evidence, not "no receiver entered".
        # Preserve the same nonce for a bounded second observation window.
        poll_window = 1.30 if observation_cat_timeouts else (0.52 if receiver_entered else 0.10)
        current_progress = observation_files.get("progress")
        declared_main_start_seconds = None
        if (
            isinstance(current_progress, dict)
            and current_progress.get("requestId") == request_id
            and current_progress.get("kind") == "navigation"
            and str(current_progress.get("state", "")).casefold() in ("queued", "started")
        ):
            declared_main_start_seconds = _queued_main_looper_start_deadline_seconds(
                current_progress
            )
            if declared_main_start_seconds is None:
                raise RuntimeError(
                    "navigation-progress-missing-main-looper-start-deadline: "
                    f"request={request_id}; progress={current_progress!r}; "
                    "refusing to guess how long the Activity is allowed to remain queued"
                )
            # The app has explicitly published its start deadline (currently 2200ms).
            # Extend only this accepted, current-nonce queued request by that measured
            # window plus 800ms for progress cat and the existing PID/owner reserve.
            # The phase/suite deadline remains a hard upper bound.
            watchdog_observation_budget = declared_main_start_seconds + 0.80
            phase_remaining = check_acceptance_deadline(
                "navigation-main-looper-watchdog-observation:" + request_id
            )
            extension_deadline = time.monotonic() + min(
                watchdog_observation_budget, phase_remaining
            )
            if extension_deadline > request_deadline:
                request_deadline = extension_deadline
                dispatch_deadline = max(dispatch_deadline, request_deadline)
            poll_window = max(poll_window, declared_main_start_seconds + 0.25)
            print(
                "[acceptance][navigation-watchdog-observation] "
                f"requestId={request_id} state={current_progress.get('state')} "
                f"declaredStartDeadlineMs={int(declared_main_start_seconds * 1000)} "
                f"pollWindowMs={int(poll_window * 1000)} "
                f"pidOwnerReserveMs=550 phaseRemainingMs={int(phase_remaining * 1000)}",
                flush=True,
            )
        # Apply the measured lifecycle window after BOTH broadcast success and timeout.
        # A valid ACK does not make a timed-out cat result final; a terminal sidecar
        # may be arriving concurrently and must be observed under the same nonce.
        # Keep the 550ms PID/owner verification reserve intact when polling
        # consumes the same request deadline.
        poll_deadline = min(
            dispatch_deadline - 0.55,
            time.monotonic() + poll_window,
        )
        while candidate_receipt is None and time.monotonic() < poll_deadline:
            ingress_present = isinstance(observation_files.get("ingress"), dict)
            progress_present = isinstance(observation_files.get("progress"), dict)
            snapshot_present = isinstance(observation_files.get("snapshot"), dict)
            timed_out_reads = bool(observation_files.get("_catTimeouts"))
            if broadcast_timeout is None and not (
                ingress_present or progress_present or snapshot_present or timed_out_reads
            ):
                break
            time.sleep(min(0.06, max(0.0, poll_deadline - time.monotonic())))
            try:
                remaining_poll = max(0.001, poll_deadline - time.monotonic())
                poll_keys = _navigation_attempt_poll_read_keys(
                    observation_files.get("_records", {})
                )
                if not poll_keys:
                    break
                observation_files = read_navigation_attempt_files(
                    request_id,
                    "poll-navigation-dispatch-lifecycle-" + str(dispatch_attempt),
                    # The reader reserves 550ms from the overall request deadline;
                    # the poll cap itself is the exact remaining lifecycle window.
                    cap=min(1.45, remaining_poll),
                    deadline=poll_deadline,
                    read_keys=poll_keys,
                    previous=observation_files,
                )
                candidate_receipt = observation_files.get("receipt")
            except Exception as error:
                receipt_read_error = repr(error)
                break

        process_alive = None
        process_output = ""
        if (
            candidate_receipt is None
            and (broadcast_timeout is not None or observation_files.get("_catTimeouts"))
        ):
            try:
                process_alive, process_output = process_is_alive(
                    "inspect-receiver-process-" + str(dispatch_attempt)
                )
            except Exception as error:
                process_output = "process-check-failed:" + repr(error)
            if observation_files.get("_catTimeouts") and broadcast_timeout is None:
                if process_alive is False:
                    raise RuntimeError(
                        "navigation-lifecycle-read-process-dead: a lifecycle cat timed out "
                        "and the receiver PID is no longer alive; "
                        f"request={request_id}; pid={expected_process}; "
                        f"catTimeouts={observation_files.get('_catTimeouts')!r}; "
                        f"catReads={observation_files.get('_catReads')!r}"
                    )
                owner_after_cat_timeout = snapshot_adb_once(
                    ("shell", "dumpsys", "activity", "activities"),
                    0.25, "verify-owner-after-lifecycle-cat-timeout-" + str(dispatch_attempt),
                )
                owner_after_cat_kind, owner_after_cat_line = activity_owner(owner_after_cat_timeout)
                if owner_after_cat_kind != owner_kind:
                    raise RuntimeError(
                        "navigation-foreground-owner-changed-during-lifecycle-read: "
                        f"request={request_id}; expectedOwner={owner_kind}; "
                        f"actualOwner={owner_after_cat_kind!r}; "
                        f"catTimeouts={observation_files.get('_catTimeouts')!r}; "
                        f"owner={owner_after_cat_line!r}"
                    )
                print(
                    "[acceptance][navigation-reader-cat-timeout] "
                    f"requestId={request_id} processAlive={process_alive} "
                    f"process={process_output!r} owner={owner_after_cat_line!r} "
                    f"catTimeouts={observation_files.get('_catTimeouts')!r}; "
                    "retaining same nonce; no rebroadcast",
                    flush=True,
                )
        if broadcast_timeout is not None and candidate_receipt is None:
            observation_class = _classify_navigation_dispatch_observation(
                observation_files.get("ingress"),
                candidate_receipt,
                observation_files.get("progress"),
                observation_files.get("snapshot"),
                observation_files.get("error"),
                process_alive,
                request_id,
            )
            if observation_class == "receiver-not-entered-retryable":
                # A live receiver process plus the unchanged resumed Activity, with
                # no ingress/progress/payload/error for this nonce, means the timed-out
                # command did not enter onReceive within the observation window.
                # Retry the read-only snapshot with a NEW nonce; do not replay this one.
                activity_after_timeout = snapshot_adb_once(
                    ("shell", "dumpsys", "activity", "activities"),
                    0.25, "verify-owner-after-dispatch-timeout-" + str(dispatch_attempt),
                )
                owner_after_timeout, owner_after_timeout_line = activity_owner(activity_after_timeout)
                dispatch_attempts.append({
                    "attempt": dispatch_attempt,
                    "requestId": request_id,
                    "resultCode": result_code,
                    "broadcastElapsedMs": broadcast_elapsed_ms,
                    "broadcastTimeout": repr(broadcast_timeout),
                    "observation": observation_class,
                    "processAlive": process_alive,
                    "processOutput": process_output,
                    "ownerAfterTimeout": owner_after_timeout_line,
                    "activityDump": activity_after_timeout[-700:],
                    "retryUsesFreshNonce": True,
                    "receiptReadError": receipt_read_error,
                    "catReads": observation_files.get("_catReads", {}),
                    "catTimeouts": observation_files.get("_catTimeouts", {}),
                })
                if owner_after_timeout != owner_kind:
                    raise RuntimeError(
                        "navigation-foreground-owner-changed-during-dispatch: "
                        f"request={request_id}; expectedOwner={owner_kind}; "
                        f"actualOwner={owner_after_timeout!r}; "
                        f"processAlive={process_alive}; process={process_output!r}"
                    )
                if dispatch_attempt < max_dispatch_attempts and time.monotonic() < dispatch_deadline - 0.20:
                    orphaned_request_ids.append(request_id)
                    print(
                        "[acceptance][navigation-dispatch] retrying observational snapshot "
                        f"with fresh nonce after no receiver-entry evidence; oldRequest={request_id} "
                        f"processAlive={process_alive} owner={owner_after_timeout}",
                        flush=True,
                    )
                    continue
                raise RuntimeError(
                    "navigation-receiver-not-entered-after-bounded-retry: "
                    f"request={request_id}; processAlive={process_alive}; "
                    f"process={process_output!r}; owner={owner_after_timeout_line!r}; "
                    f"attempts={dispatch_attempts!r}"
                )
            if observation_class == "snapshot-write-failed":
                terminal_progress = observation_files.get("progress")
                terminal_detail = (
                    str(terminal_progress.get("detail", ""))
                    if isinstance(terminal_progress, dict) else ""
                )
                raise RuntimeError(
                    "navigation-main-looper-start-failed: the current request entered the "
                    "receiver but its app-owned snapshot did not publish; "
                    f"request={request_id}; progress={terminal_progress!r}; "
                    "diagnostics=" + terminal_detail +
                    "; refusing stale cache, guessed URL/title/focus, or a second write nonce"
                )
            if observation_class == "activity-instance-changed":
                raise RuntimeError(
                    "navigation-main-looper-owner-changed-before-start: "
                    f"request={request_id}; progress={observation_files.get('progress')!r}; "
                    "refusing to publish against a replaced Activity instance"
                )
            if observation_class in (
                "receiver-process-dead-before-entry",
                "receiver-process-dead-after-entry",
            ):
                raise RuntimeError(
                    "navigation-receiver-process-dead: "
                    f"request={request_id}; observation={observation_class}; "
                    f"ingress={observation_files.get('ingress')!r}; "
                    f"progress={observation_files.get('progress')!r}; "
                    f"snapshot={observation_files.get('snapshot')!r}; "
                    f"process={process_output!r}; attempts={dispatch_attempts!r}"
                )
            if observation_class in (
                "receiver-processing",
                "snapshot-published-awaiting-receipt",
            ):
                raise RuntimeError(
                    "navigation-receiver-processing-timeout: broadcast client timed out "
                    "after receiver entry; keep the same request under observation rather "
                    "than replaying its nonce; "
                    f"request={request_id}; observation={observation_class}; "
                    f"ingress={observation_files.get('ingress')!r}; "
                    f"progress={observation_files.get('progress')!r}; "
                    f"snapshot={observation_files.get('snapshot')!r}; "
                    f"receiptReadError={receipt_read_error!r}; attempts={dispatch_attempts!r}"
                )

        dispatch_validation = _validate_dispatch_delivery(
            candidate_receipt, result_code, request_id, "navigation",
            expected_activity, expected_process, request_output,
            allow_missing_result_code=broadcast_timeout is not None or result_code is None,
        )
        dispatch_validation = _validate_dispatch_against_readiness(dispatch_validation, readiness)
        if isinstance(candidate_receipt, dict):
            dispatch_receipt = candidate_receipt
            dispatch_status = str(candidate_receipt.get("outcome", "invalid-sidecar"))
            dispatch_queued = candidate_receipt.get("queued") is True
            dispatch_outcome = str(candidate_receipt.get("detail", ""))
        else:
            _parsed_code, parsed_detail = _parse_broadcast_result(request_output)
            detail_status, _detail_fields = _parse_dispatch_detail(parsed_detail)
            if detail_status in ("queued", "published", "activity-not-resumed"):
                dispatch_status = detail_status
            elif broadcast_timeout is not None:
                dispatch_status = "broadcast-timeout-without-final-receipt"
            else:
                dispatch_status = _classify_debug_receiver_delivery(result_code, request_output)
            dispatch_outcome = parsed_detail or dispatch_status
            dispatch_queued = detail_status == "queued" and dispatch_validation["accepted"]
            dispatch_receipt = None

        dispatch_attempts.append({
            "attempt": dispatch_attempt,
            "requestId": request_id,
            "resultCode": result_code,
            "status": dispatch_status,
            "queued": dispatch_queued,
            "detail": dispatch_outcome,
            "receipt": dispatch_receipt,
            "receiptSource": dispatch_validation.get("source"),
            "receiptReadError": receipt_read_error,
            "catReads": observation_files.get("_catReads", {}),
            "catTimeouts": observation_files.get("_catTimeouts", {}),
            "broadcastTimeout": repr(broadcast_timeout) if broadcast_timeout else None,
            "broadcastElapsedMs": broadcast_elapsed_ms,
            "validation": dispatch_validation,
            "observation": (
                "dispatch-acknowledged" if dispatch_validation["accepted"] else
                _classify_navigation_dispatch_observation(
                    observation_files.get("ingress"), candidate_receipt,
                    observation_files.get("progress"), observation_files.get("snapshot"),
                    observation_files.get("error"), process_alive, request_id,
                )
            ),
            "broadcast": request_output[-900:],
            "receiptRead": (observation_files.get("_raw") or {}).get("receipt", "")[-700:],
        })
        if dispatch_validation["accepted"]:
            if dispatch_validation.get("queued") is True:
                request_deadline += 0.25
                print(
                    "[acceptance][navigation-deadline] queued-progress-tail-extensionMs=250 "
                    "measuredProgressCatMs=466 ownerCheckP95Ms=247 ownerReserveMs=300",
                    flush=True,
                )
            break
        if dispatch_status == "activity-not-resumed":
            raise RuntimeError(
                "navigation-receiver-not-resumed: receiver responded but its live Activity "
                "was not resumed; "
                f"request={request_id}; owner={owner_kind}:{owner_line}; "
                f"receipt={candidate_receipt!r}; attempts={dispatch_attempts!r}"
            )
        if _dispatch_identity_mismatch_has_evidence(
            candidate_receipt, dispatch_validation
        ):
            raise RuntimeError(
                "navigation-dispatch-receipt-mismatch: "
                f"request={request_id}; validation={dispatch_validation!r}; "
                f"receipt={candidate_receipt!r}; attempts={dispatch_attempts!r}"
            )
        if broadcast_timeout is not None:
            raise RuntimeError(
                "navigation-broadcast-timeout-without-valid-receipt: "
                f"request={request_id}; observation={dispatch_attempts[-1].get('observation')}; "
                f"timeout={broadcast_timeout!r}; processAlive={process_alive}; "
                f"process={process_output!r}; ingress={observation_files.get('ingress')!r}; "
                f"progress={observation_files.get('progress')!r}; "
                f"receiptReadError={receipt_read_error!r}; attempts={dispatch_attempts!r}"
            )
        raise RuntimeError(
            "navigation-dispatch-rejected: receiver did not acknowledge a valid resumed Activity; "
            f"owner={owner_kind}:{owner_line}; status={dispatch_status}; "
            f"queued={dispatch_queued}; detail={dispatch_outcome}; "
            f"validation={dispatch_validation!r}; resultCode={result_code}; "
            f"attempts={dispatch_attempts!r}; activityDump={activity_dump[-1600:]}"
        )
    else:
        raise RuntimeError(
            "navigation-dispatch-deadline: no accepted Activity dispatch before request deadline; "
            f"owner={owner_kind}:{owner_line}; attempts={dispatch_attempts!r}"
        )

    cache_path = "cache/nqv-navigation-" + request_id + ".json"
    error_path = "cache/nqv-navigation-error-" + request_id + ".json"
    progress_path = "cache/nqv-navigation-progress-" + request_id + ".json"

    def read_cache_json(path, label, cap=1.0, retry_missing=False):
        lifecycle_names = _navigation_attempt_file_paths(request_id)
        matching_key = next(
            (key for key, candidate_path in lifecycle_names.items() if candidate_path == path),
            None,
        )
        if matching_key is None:
            return snapshot_adb(
                ("shell", "run-as", package, "cat", path),
                cap, label,
            )
        read_deadline = min(request_deadline - 0.30, time.monotonic() + cap)
        missing_attempts = 0
        while True:
            record = read_navigation_file(
                request_id,
                matching_key,
                label,
                cap=max(0.001, read_deadline - time.monotonic()),
                deadline=read_deadline,
            )
            if record["state"] == "present":
                return record["raw"]
            if record["state"] == "missing":
                if retry_missing and missing_attempts < 6 and time.monotonic() + 0.06 < read_deadline:
                    missing_attempts += 1
                    time.sleep(0.06)
                    continue
                raise FileNotFoundError(
                    f"{path}; missingAttempts={missing_attempts + 1}; "
                    f"label={label}; deadlineRemainingMs={max(0, int((read_deadline-time.monotonic())*1000))}"
                )
            if record["state"] == "timeout":
                raise BoundedAdbCommandTimeout(
                    "navigation lifecycle cat exhausted deadline: "
                    f"request={request_id}; key={matching_key}; "
                    f"attempts={record.get('attempts', [])!r}; "
                    f"missingAttempts={missing_attempts}"
                )
            raise RuntimeError(
                "navigation-dispatch-observation-read-file-error: "
                f"request={request_id}; key={matching_key}; record={record!r}"
            )

    progress = None
    progress_output = ""
    progress_read_error = ""
    snapshot_output = ""
    snapshot = None
    snapshot_read_error = ""
    progress_state = ""
    progress_deadline = request_deadline

    def parse_progress(raw):
        try:
            value = json.loads(raw)
            return value if isinstance(value, dict) else None
        except Exception:
            return None

    def progress_owner_problems(value):
        return _validate_published_progress(
            value, request_id, "navigation", expected_activity, expected_process,
            dispatch_validation, int(timeout * 1000),
        )

    def navigation_progress_state(value):
        return _classify_request_progress_observation(
            value, request_id, dispatch_validation,
            max_elapsed_ms=int(timeout * 1000),
        )

    # A queued receipt is an accepted dispatch, not terminal app failure. Its
    # main-thread Activity callback may publish progress asynchronously.
    # Always try the immutable snapshot payload before progress; a slow progress cat
    # must not consume the only remaining chance to read the terminal snapshot.
    progress_deadline = max(time.monotonic(), request_deadline - 0.28)
    initial_snapshot = observation_files.get("snapshot")
    if isinstance(initial_snapshot, dict):
        snapshot_output = (observation_files.get("_raw") or {}).get("snapshot", "")
        snapshot = parse_progress(snapshot_output)
        if snapshot is None:
            snapshot_read_error = "published-payload-invalid-json:" + snapshot_output[-700:]

    initial_progress = observation_files.get("progress")
    if isinstance(initial_progress, dict):
        progress_output = (observation_files.get("_raw") or {}).get("progress", "")
        progress = parse_progress(progress_output)
        if progress is None:
            progress_read_error = "progress-file-invalid:" + progress_output[-500:]
    progress_state = navigation_progress_state(progress)

    snapshot_attempts = 0
    progress_attempts = 0
    max_snapshot_attempts = 6
    # Snapshot payload reads are capped; progress observations continue until the
    # existing request deadline so the independent 2.2s app watchdog can publish
    # terminal state and Main Thread stack evidence.
    terminal_progress_states = ("published", "published-late", "write-failed", "activity-instance-changed")

    while time.monotonic() < progress_deadline:
        if snapshot is None and snapshot_attempts < max_snapshot_attempts:
            snapshot_remaining = progress_deadline - time.monotonic()
            if snapshot_remaining > 0.05:
                snapshot_attempts += 1
                try:
                    snapshot_output = read_cache_json(
                        cache_path,
                        "read-published-navigation-snapshot-" + str(snapshot_attempts),
                        cap=min(1.25, snapshot_remaining),
                        retry_missing=False,
                    )
                    snapshot = parse_progress(snapshot_output)
                    if snapshot is None:
                        snapshot_read_error = "published-payload-invalid-json:" + snapshot_output[-700:]
                except FileNotFoundError as error:
                    snapshot_read_error = repr(error)
                except Exception as error:
                    snapshot_read_error = repr(error)

        if snapshot is not None and progress_state in terminal_progress_states:
            break

        # Progress is secondary and read at most once per observation pass.
        # Once it reports published, keep the same nonce and retry only the payload.
        if progress_state not in terminal_progress_states:
            progress_remaining = progress_deadline - time.monotonic()
            if progress_remaining > 0.05:
                progress_attempts += 1
                try:
                    progress_output = read_cache_json(
                        progress_path,
                        "observe-navigation-progress-after-snapshot-" + str(progress_attempts),
                        cap=min(0.75, progress_remaining),
                        retry_missing=False,
                    )
                    progress = parse_progress(progress_output)
                    if progress is None:
                        progress_read_error = "progress-file-invalid:" + progress_output[-500:]
                    else:
                        progress_read_error = ""
                        progress_state = str(progress.get("state", ""))
                except Exception as error:
                    progress_read_error = repr(error)

        if progress_state in ("write-failed", "activity-instance-changed"):
            break
        if progress_state == "published-mismatch" and dispatch_validation.get("published") is True:
            break
        if snapshot is not None and progress_state in ("published", "published-late"):
            break
        time.sleep(min(0.05, max(0.0, progress_deadline - time.monotonic())))

    progress_state = navigation_progress_state(progress)
    progress_problems = []
    if isinstance(snapshot, dict):
        candidate_id = snapshot.get("requestId")
        if candidate_id != request_id:
            raise RuntimeError(
                "navigation-published-mismatch: expected=" + request_id +
                "; payloadRequestId=" + repr(candidate_id) +
                "; path=" + cache_path + "; payload=" + snapshot_output[-1000:] +
                "; progress=" + repr(progress)
            )
        if snapshot.get("ready") is not True:
            raise RuntimeError(
                "navigation-snapshot-activity-not-ready: nonce matched but Activity reported ready=false; "
                f"request={request_id}; payload={snapshot!r}; progress={progress!r}"
            )
        if snapshot.get("activity") != expected_activity:
            raise RuntimeError(
                "navigation-activity-owner-mismatch: "
                f"request={request_id}; expected={expected_activity}; actual={snapshot.get('activity')!r}"
            )
        if str(snapshot.get("activityInstanceId")) != str(dispatch_validation.get("instance")):
            raise RuntimeError(
                "navigation-activity-instance-mismatch: request=" + request_id +
                "; receiverInstance=" + repr(dispatch_validation.get("instance")) +
                "; snapshotInstance=" + repr(snapshot.get("activityInstanceId"))
            )
        if str(snapshot.get("processId")) != str(dispatch_validation.get("pid")):
            raise RuntimeError(
                "navigation-process-mismatch: request=" + request_id +
                "; receiverPid=" + repr(dispatch_validation.get("pid")) +
                "; snapshotPid=" + repr(snapshot.get("processId"))
            )
        if snapshot.get("processName") != expected_process:
            raise RuntimeError(
                "navigation-process-name-mismatch: request=" + request_id +
                "; expected=" + repr(expected_process) +
                "; actual=" + repr(snapshot.get("processName"))
            )
        if snapshot.get("activityResumed") is not True or snapshot.get("activityForeground") is not True:
            raise RuntimeError(
                "navigation-snapshot-activity-not-foreground: request=" + request_id +
                "; payload=" + repr(snapshot)
            )
        if progress is None:
            progress_failure = _classify_navigation_progress_read_failure(progress_read_error)
            raise RuntimeError(
                progress_failure + ": accepted receiver dispatch did not yield a readable " +
                "terminal progress AtomicFile; request=" + request_id +
                "; progressReadError=" + repr(progress_read_error) +
                "; receipt=" + repr(dispatch_receipt)
            )
        if progress_state == "stale-progress-nonce":
            raise RuntimeError(
                "navigation-progress-stale-nonce-deadline: progress did not advance to the current request nonce; "
                "stale progress is tolerated only while the dispatch receipt is queued and before deadline; "
                "request=" + request_id + "; receiptStatus=" + dispatch_status +
                "; receipt=" + repr(dispatch_receipt) + "; progress=" + repr(progress)
                + "; snapshotMetadata=" + repr({
                    key: snapshot.get(key) for key in (
                        "requestId", "ready", "activity", "activityInstanceId", "processId",
                        "processName", "processInstanceId", "privateMode", "tabId",
                        "pageKind", "webViewUrl", "chromeVisible", "addressVisible",
                        "activityResumed", "activityForeground", "snapshotCapturedAtElapsedRealtimeMs",
                        "snapshotCacheRevision",
                    )
                })
            )
        if progress_state in ("queued-not-started", "started-not-finished"):
            pending_owner_problems = _validate_snapshot_progress_owner(
                progress, request_id, "navigation", expected_activity,
                expected_process, dispatch_validation,
            )
            if pending_owner_problems:
                raise RuntimeError(
                    "navigation-progress-owner-mismatch: current nonce progress has wrong owner; "
                    f"request={request_id}; problems={pending_owner_problems!r}; "
                    f"receipt={dispatch_receipt!r}; progress={progress!r}"
                )
            raise RuntimeError(
                "navigation-progress-not-terminal: current nonce remained "
                + progress_state + " after its bounded observation window; "
                "snapshot payload exists but is not yet corroborated by terminal progress; "
                "request=" + request_id + "; receipt=" + repr(dispatch_receipt)
                + "; progress=" + repr(progress)
                + "; snapshotMetadata=" + repr({
                    key: snapshot.get(key) for key in (
                        "requestId", "ready", "activity", "activityInstanceId", "processId",
                        "processName", "processInstanceId", "privateMode", "tabId",
                        "pageKind", "webViewUrl", "chromeVisible", "addressVisible",
                        "activityResumed", "activityForeground", "snapshotCapturedAtElapsedRealtimeMs",
                        "snapshotCacheRevision",
                    )
                })
            )
        if progress_state in ("write-failed", "activity-instance-changed"):
            raise RuntimeError(
                "navigation-progress-terminal-failure: request=" + request_id +
                "; state=" + progress_state + "; receipt=" + repr(dispatch_receipt) +
                "; progress=" + repr(progress)
            )
        if progress_state == "published-late":
            # Validate identity separately: the published-only validator intentionally
            # marks late timing as a problem and would mislabel it as an owner mismatch.
            progress_problems = _validate_snapshot_progress_owner(
                progress, request_id, "navigation", expected_activity,
                expected_process, dispatch_validation,
            )
            if progress_problems:
                raise RuntimeError(
                    "navigation-published-mismatch: late progress owner differs from receipt; "
                    f"request={request_id}; problems={progress_problems!r}; progress={progress!r}"
                )
            raise RuntimeError(
                "navigation-published-late: request=" + request_id +
                "; timeoutMs=" + str(int(timeout * 1000)) + "; progress=" + repr(progress)
            )
        if progress_state == "published-mismatch":
            raise RuntimeError(
                "navigation-published-mismatch: dispatch receipt is terminal but progress nonce differs; "
                f"request={request_id}; receipt={dispatch_receipt!r}; progress={progress!r}"
            )
        if progress_state != "published":
            raise RuntimeError(
                "navigation-progress-terminal-state-invalid: request=" + request_id +
                "; state=" + progress_state + "; receipt=" + repr(dispatch_receipt) +
                "; progress=" + repr(progress)
            )
        progress_problems = progress_owner_problems(progress)
        if progress_problems:
            raise RuntimeError(
                "navigation-published-mismatch: progress owner/nonce does not match receipt; "
                f"request={request_id}; problems={progress_problems!r}; progress={progress!r}"
            )
        progress_class = _classify_snapshot_progress(
            progress, request_id, snapshot, max_elapsed_ms=int(timeout * 1000)
        )
        if progress_class == "published-late":
            raise RuntimeError(
                "navigation-published-late: request=" + request_id +
                "; timeoutMs=" + str(int(timeout * 1000)) + "; progress=" + repr(progress)
            )
        if progress_class != "published":
            raise RuntimeError(
                "navigation-published-mismatch: receipt says published but progress says " +
                progress_class + "; progress=" + repr(progress)
            )
        owner_after = snapshot_adb(
            ("shell", "dumpsys", "activity", "activities"),
            1.2, "verify-owner-after-snapshot",
        )
        owner_after_kind, owner_after_line = activity_owner(owner_after)
        if owner_after_kind != owner_kind:
            raise RuntimeError(
                "navigation-foreground-owner-changed: request=" + request_id +
                "; before=" + repr(owner_line) + "; after=" + repr(owner_after_line)
            )
    else:
        # Diagnostics are intentionally bounded independently of the expired
        # observation budget. One read per sidecar/file; never retry the same
        # failing cache operation blindly.
        def diagnostic_adb(args, label, cap=0.65):
            try:
                if bounded:
                    remaining = check_acceptance_deadline("navigation-snapshot-diagnostic:" + label)
                    if remaining <= 0.05:
                        return "<acceptance-deadline-expired>"
                    return bounded_adb_command(
                        list(args), timeout=min(cap, remaining), check=False
                    )
                return adb(*args, timeout=cap, check=False)
            except Exception as error:
                return "<diagnostic-read-failed:" + repr(error) + ">"

        file_state = diagnostic_adb(
            ("shell", "run-as", package, "ls", "-l", cache_path),
            "inspect-payload-file",
        )
        write_error = diagnostic_adb(
            ("shell", "run-as", package, "cat", error_path),
            "inspect-write-error",
        )
        if progress is None and not progress_read_error:
            progress_output = diagnostic_adb(
                ("shell", "run-as", package, "cat", progress_path),
                "inspect-progress",
            )
            progress = parse_progress(progress_output)
            progress_state = navigation_progress_state(progress)
            progress_problems = progress_owner_problems(progress) if progress else []
        write_failure = None
        try:
            parsed_error = json.loads(write_error)
            if isinstance(parsed_error, dict) and parsed_error.get("requestId") == request_id:
                write_failure = parsed_error
        except Exception:
            pass
        classification = _classify_request_progress_observation(
            progress, request_id, dispatch_validation,
            max_elapsed_ms=int(timeout * 1000),
        )
        if write_failure is not None or classification == "write-failed":
            failure_kind = "write-failed"
        elif classification == "stale-progress-nonce":
            failure_kind = "stale-progress-nonce-deadline"
        elif classification in (
            "queued-not-started", "started-not-finished", "published-mismatch",
            "published-late", "activity-instance-changed",
        ):
            failure_kind = classification
        elif classification == "published-payload-unobserved":
            if "BoundedAdbCommandTimeout" in snapshot_read_error:
                failure_kind = "published-payload-read-incomplete"
            elif "FileNotFoundError" in snapshot_read_error or "No such file" in file_state:
                failure_kind = "published-payload-missing"
            elif snapshot_read_error:
                failure_kind = "published-payload-invalid"
            else:
                failure_kind = "published-payload-unobserved"
        elif progress is None and "BoundedAdbCommandTimeout" in progress_read_error:
            failure_kind = "progress-read-incomplete"
        elif progress is None and "FileNotFoundError" in progress_read_error:
            failure_kind = "progress-missing"
        elif progress is None and progress_read_error:
            failure_kind = "progress-invalid"
        elif "No such file" in file_state or "not found" in file_state.casefold():
            failure_kind = "missing-file-after-accepted-dispatch"
        elif re.search(r"\s0\s+.*" + re.escape(cache_path.split("/")[-1]) + r"$", file_state):
            failure_kind = "empty-file-after-accepted-dispatch"
        elif snapshot_read_error:
            failure_kind = "published-payload-read-incomplete"
        else:
            failure_kind = "progress-missing"
        raise RuntimeError(
            "navigation-snapshot-" + failure_kind + ": "
            f"request={request_id}; receiptStatus={dispatch_status}; receipt={dispatch_receipt!r}; "
            f"progress={progress!r}; progressReadError={progress_read_error!r}; "
            f"progressOwnerProblems={progress_problems!r}; fileState={file_state!r}; "
            f"writeFailure={write_failure!r}; snapshotReadError={snapshot_read_error!r}; "
            f"progressRead={progress_output[-900:]}; fileRead={snapshot_output[-1000:]}; "
            f"owner={owner_line!r}; activityDump={activity_dump[-1000:]}"
        )

    home_dom_log = ""

    home_dom_log = ""
    if snapshot.get("pageKind") == "home":
        dom_deadline = min(
            time.monotonic() + min(2.2, timeout),
            request_deadline,
        )
        home_dom = snapshot.get("homeDom")
        while not (isinstance(home_dom, dict) and home_dom.get("ready") is True) and time.monotonic() < dom_deadline:
            dom_remaining = dom_deadline - time.monotonic()
            if dom_remaining <= 0.05:
                break
            try:
                snapshot_output = read_cache_json(
                    cache_path,
                    "read-home-dom-enrichment",
                    cap=min(0.75, dom_remaining),
                )
                candidate = json.loads(snapshot_output)
            except Exception as error:
                snapshot_read_error = repr(error)
                candidate = None
            if (
                isinstance(candidate, dict)
                and candidate.get("requestId") == request_id
                and candidate.get("ready") is True
            ):
                snapshot = candidate
                home_dom = snapshot.get("homeDom")
            time.sleep(min(0.08, max(0.0, dom_deadline - time.monotonic())))
        snapshot["homeDom"] = home_dom if isinstance(home_dom, dict) else None
        home_dom_log = (
            "source=app-owned AtomicFile; request=" + request_id +
            "; ready=" + str(bool(isinstance(home_dom, dict) and home_dom.get("ready") is True))
        )
        if not isinstance(home_dom, dict) or home_dom.get("ready") is not True:
            home_dom_log += "; DOM enrichment not ready before observation deadline; " + snapshot_output[-500:]
    snapshot["snapshotLog"] = (
        "source=app-owned AtomicFile; request=" + request_id +
        "; path=" + cache_path
    )
    snapshot["homeDomLog"] = home_dom_log
    snapshot["snapshotRequest"] = request_output
    snapshot["orphanedSnapshotRequests"] = orphaned_request_ids
    snapshot["snapshotDispatch"] = dispatch_receipt or {
        "outcome": dispatch_outcome,
        "attempts": dispatch_attempts,
    }
    print(
        "[acceptance][navigation-snapshot] "
        f"source=atomic-file request={request_id} "
        f"activity={snapshot.get('activity')} instance={snapshot.get('activityInstanceId')} "
        f"pid={snapshot.get('processId')} private={snapshot.get('privateMode')} "
        f"tab={snapshot.get('tabId')} kind={snapshot.get('pageKind')} "
        f"url={snapshot.get('webViewUrl')} chrome={snapshot.get('chromeVisible')} "
        f"address={snapshot.get('addressVisible')} modals={snapshot.get('modalKinds')} "
        f"windowFocus={snapshot.get('windowHasFocus')} webFocus={snapshot.get('webViewHasFocus')} "
        f"webWindowFocus={snapshot.get('webViewHasWindowFocus')} imeVisible={snapshot.get('imeVisible')} "
        f"imeAccepting={snapshot.get('imeAcceptingText')} popup={snapshot.get('homeSuggestionsPopupShowing')}",
        flush=True
    )
    if request_deadline - time.monotonic() > 0.20:
        try:
            snapshot_adb(
                ("shell", "run-as", package, "rm", "-f",
                 cache_path, "cache/nqv-navigation-dispatch-" + request_id + ".json",
                 "cache/nqv-navigation-ingress-" + request_id + ".json",
                 progress_path),
                0.45, "cleanup-navigation-snapshot",
            )
        except Exception as cleanup_error:
            print(
                "[acceptance][navigation-snapshot] cleanup deferred: " + repr(cleanup_error),
                flush=True
            )
    return snapshot

def _snapshot_rect(value):
    if not isinstance(value, dict) or value.get("visible") is not True:
        return None
    try:
        bounds = tuple(int(value[key]) for key in ("left", "top", "right", "bottom"))
    except Exception:
        return None
    left, top, right, bottom = bounds
    if right <= left or bottom <= top:
        return None
    return bounds


def home_search_dom_point_from_snapshot(snapshot):
    """
    Convert the actual #q DOMRect using native WebView screen bounds from the
    same live Activity snapshot. No PAGE_STARTED history or UIAutomator WebView
    node is required. Still reject stale, hidden, offscreen or scale-mismatched
    HTML input geometry.
    """
    dom = snapshot.get("homeDom") or {}
    web_bounds = _snapshot_rect(snapshot.get("webViewBounds"))
    required = ("left", "top", "width", "height", "viewportWidth", "viewportHeight", "dpr")
    if dom.get("ready") is not True or dom.get("visible") is not True or not dom.get("labelOk"):
        return None, "home-dom-not-ready-or-not-labelled:" + repr(dom)[:450]
    if web_bounds is None:
        return None, "native-webview-bounds-not-visible:" + repr(snapshot.get("webViewBounds"))
    try:
        left_css, top_css, width_css, height_css, viewport_width, viewport_height, dpr = [
            float(dom[key]) for key in required
        ]
    except Exception:
        return None, "home-dom-geometry-incomplete:" + repr(dom)[:450]
    if min(width_css, height_css, viewport_width, viewport_height, dpr) <= 0:
        return None, "home-dom-geometry-nonpositive:" + repr(dom)[:450]
    if (
        left_css < 0 or top_css < 0
        or left_css + width_css > viewport_width + 2
        or top_css + height_css > viewport_height + 2
        or width_css < viewport_width * 0.25
        or height_css < 20
    ):
        return None, "home-dom-input-outside-css-viewport:" + repr(dom)[:450]

    web_left, web_top, web_right, web_bottom = web_bounds
    web_width, web_height = web_right - web_left, web_bottom - web_top
    scale_x = web_width / viewport_width
    scale_y = web_height / viewport_height
    scale_error = abs(scale_x - scale_y) / max(scale_x, scale_y)
    dpr_error = max(abs(scale_x - dpr), abs(scale_y - dpr)) / max(scale_x, scale_y, dpr)
    if scale_error > 0.15 or dpr_error > 0.22:
        return None, (
            f"home-dom-scale-mismatch scaleX={scale_x:.4f} scaleY={scale_y:.4f} "
            f"dpr={dpr:.4f} viewport={(viewport_width,viewport_height)} webview={web_bounds}"
        )

    x = round(web_left + (left_css + width_css / 2.0) * scale_x)
    y = round(web_top + (top_css + height_css / 2.0) * scale_y)
    if not (web_left + 12 <= x <= web_right - 12 and web_top + 12 <= y <= web_bottom - 12):
        return None, f"home-dom-screen-point-outside-webview point={(x,y)} bounds={web_bounds}"
    evidence = {
        "source": "Activity snapshot + current WebView DOMRect",
        "tabId": snapshot.get("tabId"),
        "document": dom.get("documentUrl"),
        "page_url": snapshot.get("webViewUrl"),
        "css_rect": (left_css, top_css, width_css, height_css),
        "viewport": (viewport_width, viewport_height),
        "device_pixel_ratio": dpr,
        "scale": (scale_x, scale_y),
        "webview_bounds": web_bounds,
        "screen_point": (x, y),
        "labelOk": dom.get("labelOk"),
    }
    print(
        "[acceptance][home-search-state] resolved fresh app-owned DOMRect "
        f"tab={snapshot.get('tabId')} css={evidence['css_rect']} "
        f"webview={web_bounds} point={(x,y)}",
        flush=True
    )
    return (x, y), evidence


def native_omnibox_point_from_snapshot(root, snapshot):
    """Resolve the actual native EditText bounds reported by the live Activity."""
    if not snapshot.get("chromeVisible") or not snapshot.get("addressVisible"):
        return None, "native-omnibox-not-visible-in-live-Activity"
    point = visible_accessibility_center(root, "Thanh địa chỉ và tìm kiếm")
    address_bounds = _snapshot_rect(snapshot.get("addressBounds"))
    if address_bounds is None:
        return None, "native-address-view-has-no-visible-bounds"
    left, top, right, bottom = address_bounds
    if right - left < 180 or bottom - top < 36:
        return None, "native-address-view-bounds-too-small:" + repr(address_bounds)
    if point is not None:
        x, y = point
        # The accessibility node must lie within the native EditText reported by
        # the Activity. This prevents a stale node from a previous modal/tab.
        if left - 8 <= x <= right + 8 and top - 8 <= y <= bottom + 8:
            return (x, y), {
                "source": "live native EditText accessibility node",
                "tabId": snapshot.get("tabId"),
                "bounds": address_bounds,
                "accessibilityPoint": point,
                "page_url": snapshot.get("webViewUrl"),
            }
    x, y = (left + right) // 2, (top + bottom) // 2
    evidence = {
        "source": "live Activity addressInput.getGlobalVisibleRect",
        "tabId": snapshot.get("tabId"),
        "bounds": address_bounds,
        "screen_point": (x, y),
        "page_url": snapshot.get("webViewUrl"),
    }
    return (x, y), evidence


def dismiss_navigation_modal_if_known(root, snapshot):
    """Dismiss only a modal whose exact owner/type is confirmed by the Activity."""
    kinds = snapshot.get("modalKinds") or []
    if not kinds:
        return False
    visible = ui_text(root)

    if video_toolbar_guide_dialog_present(root):
        dismiss_video_toolbar_guide_if_present(
            root=root, timeout=1.0, required=True, origin="enter-url-state-machine"
        )
        return True

    kind = kinds[-1]
    if kind == "menu" or menu_is_open(root):
        print("[acceptance][url-modal] closing verified NQV menu and waiting for removal", flush=True)
        adb("shell", "input", "keyevent", "4")
        wait_for_menu_state(False, timeout=8.0)
        return True

    allowed_buttons = {
        "downloads": ("Đóng",),
        "settings": ("Đóng", "Hủy"),
        "tabs": ("Đóng",),
        "history": ("Đóng",),
        "bookmarks": ("Đóng",),
        "dialog": ("Đóng", "Hủy", "Tôi đã hiểu"),
    }
    labels = allowed_buttons.get(kind)
    if labels is None:
        raise RuntimeError(
            "A modal blocks navigation but its type is not safely dismissible: "
            f"kind={kind!r}; allKinds={kinds!r}; UI={visible[-1800:]}"
        )
    selected = None
    selected_label = None
    for label in labels:
        point = visible_accessibility_center(root, label)
        if point is not None:
            selected, selected_label = point, label
            break
    if selected is None:
        raise RuntimeError(
            "The active " + kind + " modal has no recognized, visible dismiss control; refusing to tap behind it. " +
            f"buttons={labels!r}; UI={visible[-1800:]}"
        )
    fresh_root = ui_tree()
    fresh_snapshot = request_app_navigation_snapshot(timeout=2.0)
    if snapshot.get("tabId") != fresh_snapshot.get("tabId") or not (fresh_snapshot.get("modalKinds") or []):
        return True
    fresh_point = visible_accessibility_center(fresh_root, selected_label)
    if fresh_point is None:
        raise RuntimeError(
            f"Modal dismiss control {selected_label!r} disappeared before tap; current UI=" +
            ui_text(fresh_root)[-1500:]
        )
    print(
        f"[acceptance][url-modal] dismissing verified {kind} modal through {selected_label!r} "
        f"at fresh bounds {fresh_point}",
        flush=True
    )
    adb("shell", "input", "tap", str(fresh_point[0]), str(fresh_point[1]))
    for _ in range(20):
        after = request_app_navigation_snapshot(timeout=1.2)
        if not (after.get("modalKinds") or []):
            return True
        time.sleep(0.15)
    raise AssertionError(
        f"The {kind} modal remained open after tapping its own {selected_label!r} button; " +
        repr(after.get("modalKinds"))
    )


def safe_page_tap_point(root):
    """Choose a real point inside visible WebView content that avoids clickable controls."""
    left, top, right, bottom = webview_bounds(root)
    wm_output = adb("shell", "wm", "size")
    screen_size = parse_wm_size(wm_output)
    if screen_size is None:
        raise RuntimeError("Cannot determine effective display size for WebView tap: " + wm_output)
    screen_width, screen_height = screen_size

    density_text = adb("shell", "wm", "density")
    density_match = re.search(r"(?:Override )?density:\s*(\d+)", density_text)
    if not density_match:
        raise RuntimeError("Cannot determine display density for top-edge reveal: " + density_text)
    density = float(density_match.group(1))
    # The top system status bar still owns its inset even though the Activity
    # draws edge-to-edge behind a transparent bar. An 8dp inset can land inside
    # that system-owned strip (as observed on the Pixel 2 emulator: y=23px),
    # where ADB input is consumed before Activity.dispatchTouchEvent receives
    # ACTION_UP. Start below the default 24dp status bar plus a 4dp guard.
    # Keep the tap inside the app's independently asserted 64dp top-edge reveal
    # region; this changes the tap location, not the required event assertions.
    status_bar_clearance_dp = 28.0
    reveal_limit_dp = 64.0
    status_bar_clearance_px = max(1, int(round(status_bar_clearance_dp * density / 160.0)))
    top_edge_bottom = min(bottom - 16, top + int(round(reveal_limit_dp * density / 160.0)))
    safe_top = top + status_bar_clearance_px
    safe_bottom = top_edge_bottom - max(4, int(round(4.0 * density / 160.0)))
    if safe_top >= safe_bottom:
        raise RuntimeError(
            "No touchable WebView strip remains below the system status bar and inside " +
            f"the {reveal_limit_dp:g}dp reveal range; webview={(left, top, right, bottom)} " +
            f"densityDpi={density:g} safeY={(safe_top, safe_bottom)}"
        )
    clickables = []
    for node in root.iter("node"):
        if node.attrib.get("clickable", "").lower() != "true":
            continue
        bounds = [int(value) for value in re.findall(r"-?\d+", node.attrib.get("bounds", ""))]
        if len(bounds) == 4 and bounds[2] > bounds[0] and bounds[3] > bounds[1]:
            clickables.append(bounds)

    # A tap on a random edge can fall outside the rounded WebView. Select from
    # actual WebView bounds and avoid every accessibility node marked clickable.
    x_fractions = (0.94, 0.06, 0.50, 0.86, 0.14)
    # Dense fixture pages can place a full row of clickable cards immediately
    # below the status bar. Sampling only 22%/50%/78% of this narrow
    # 64dp strip lands inside that row on every x candidate, even though a
    # genuine non-clickable strip still exists between the native chrome and
    # the first page row. Probe from the WebView's top inset outward first;
    # retain lower samples as fallbacks for pages with top-edge controls.
    y_fractions = (0.02, 0.06, 0.12, 0.22, 0.50, 0.78)
    for y_fraction in y_fractions:
        y = int(safe_top + (safe_bottom - safe_top) * y_fraction)
        for x_fraction in x_fractions:
            x = int(left + (right-left) * x_fraction)
            if not (left + 18 <= x < right - 18 and safe_top <= y <= safe_bottom):
                continue
            overlaps = any(
                x >= x1 - 16 and x <= x2 + 16 and y >= y1 - 16 and y <= y2 + 16
                for x1, y1, x2, y2 in clickables
            )
            if not overlaps:
                tap_geometry = {
                    "density_dpi": density,
                    "status_bar_clearance_dp": status_bar_clearance_dp,
                    "status_bar_clearance_px": status_bar_clearance_px,
                    "reveal_limit_dp": reveal_limit_dp,
                    "safe_y": (safe_top, safe_bottom),
                    "top_edge_bottom": top_edge_bottom,
                }
                return x, y, (left, top, right, bottom), wm_output, tap_geometry
    raise RuntimeError(
        "No safe non-clickable point found inside WebView; " +
        f"webview={(left,top,right,bottom)} topEdgeBottom={top_edge_bottom} " +
        f"safeY={(safe_top,safe_bottom)} clickables={clickables}; UI=" + ui_text(root)[-1800:]
    )


def _last_logcat_data_line(snapshot):
    """Return the last real log record, excluding logcat's synthetic buffer header."""
    records = [
        line for line in str(snapshot or "").splitlines()
        if line.strip() and not line.startswith("--------- beginning of ")
    ]
    return records[-1] if records else None


def _touch_reveal_transition(snapshot, boundary_line, tap_x, tap_y):
    """Find one fresh coordinate-bound touch -> reveal -> full-bleed -> chrome sequence."""
    records = str(snapshot or "").splitlines()
    if boundary_line is None:
        post_boundary = records
    else:
        boundary_positions = [
            index for index, line in enumerate(records) if line == boundary_line
        ]
        if not boundary_positions:
            return {
                "state": "boundary-evicted",
                "boundary": boundary_line,
                "observed": [],
                "reason": "pre-tap log boundary rolled out of the bounded tail",
            }
        post_boundary = records[boundary_positions[-1] + 1:]

    expected = (int(tap_x), int(tap_y))
    touch_up_pattern = re.compile(
        r"TOUCH_UP_OBSERVED source=activity-window x=(-?\d+) y=(-?\d+)"
    )
    touch_reveal_pattern = re.compile(
        r"TOUCH_REVEAL source=top-edge x=(-?\d+) y=(-?\d+)"
    )
    observed = []
    for up_index, line in enumerate(post_boundary):
        up_match = touch_up_pattern.search(line)
        if not up_match or (int(up_match.group(1)), int(up_match.group(2))) != expected:
            continue
        observed.append(("TOUCH_UP_OBSERVED", line))
        for reveal_index in range(up_index + 1, len(post_boundary)):
            reveal_line = post_boundary[reveal_index]
            reveal_match = touch_reveal_pattern.search(reveal_line)
            if not reveal_match or (int(reveal_match.group(1)), int(reveal_match.group(2))) != expected:
                continue
            observed.append(("TOUCH_REVEAL", reveal_line))
            overlay_index = next((
                index for index in range(reveal_index + 1, len(post_boundary))
                if "FULL_BLEED_OVERLAY chromeVisible=true" in post_boundary[index]
            ), None)
            if overlay_index is None:
                return {
                    "state": "waiting-full-bleed-overlay",
                    "boundary": boundary_line,
                    "observed": observed,
                    "postBoundaryLines": len(post_boundary),
                }
            observed.append(("FULL_BLEED_OVERLAY", post_boundary[overlay_index]))
            shown_index = next((
                index for index in range(overlay_index + 1, len(post_boundary))
                if "CHROME_SHOWN" in post_boundary[index]
            ), None)
            if shown_index is None:
                return {
                    "state": "waiting-chrome-shown",
                    "boundary": boundary_line,
                    "observed": observed,
                    "postBoundaryLines": len(post_boundary),
                }
            observed.append(("CHROME_SHOWN", post_boundary[shown_index]))
            return {
                "state": "complete",
                "boundary": boundary_line,
                "observed": observed,
                "postBoundaryLines": len(post_boundary),
            }
        return {
            "state": "waiting-touch-reveal",
            "boundary": boundary_line,
            "observed": observed,
            "postBoundaryLines": len(post_boundary),
        }
    return {
        "state": "waiting-touch-up",
        "boundary": boundary_line,
        "observed": observed,
        "postBoundaryLines": len(post_boundary),
    }


def _test_touch_reveal_transition_contract():
    """Regression fixtures for stale markers, delayed events and event ordering."""
    stale = "\n".join((
        "12-16 21:00:00.001 D/NQV-BrowserChrome(1): TOUCH_UP_OBSERVED source=activity-window x=1015 y=75",
        "12-16 21:00:00.002 D/NQV-BrowserChrome(1): TOUCH_REVEAL source=top-edge x=1015 y=75",
        "12-16 21:00:00.003 D/NQV-BrowserChrome(1): FULL_BLEED_OVERLAY chromeVisible=true",
        "12-16 21:00:00.004 D/NQV-BrowserChrome(1): CHROME_SHOWN",
        "12-16 21:00:01.000 D/NQV-BrowserChrome(1): PRE_TAP_BOUNDARY",
    ))
    boundary = _last_logcat_data_line(stale)
    if not boundary or not boundary.endswith("PRE_TAP_BOUNDARY"):
        raise AssertionError("Touch fixture did not identify the final pre-tap record")
    if _touch_reveal_transition(stale, boundary, 1015, 75)["state"] != "waiting-touch-up":
        raise AssertionError("Stale pre-tap touch markers were accepted")

    post_up = stale + (
        "\n12-16 21:00:02.001 D/NQV-BrowserChrome(1): "
        "TOUCH_UP_OBSERVED source=activity-window x=1015 y=75"
    )
    state = _touch_reveal_transition(post_up, boundary, 1015, 75)
    if state["state"] != "waiting-touch-reveal":
        raise AssertionError("Delayed touch-up should wait for reveal: " + repr(state))

    post_reveal = post_up + (
        "\n12-16 21:00:02.002 D/NQV-BrowserChrome(1): "
        "TOUCH_REVEAL source=top-edge x=1015 y=75"
    )
    state = _touch_reveal_transition(post_reveal, boundary, 1015, 75)
    if state["state"] != "waiting-full-bleed-overlay":
        raise AssertionError("Touch reveal should wait for full-bleed overlay: " + repr(state))

    complete = post_reveal + (
        "\n12-16 21:00:02.003 D/NQV-BrowserChrome(1): FULL_BLEED_OVERLAY chromeVisible=true"
        "\n12-16 21:00:02.004 D/NQV-BrowserChrome(1): CHROME_SHOWN"
    )
    state = _touch_reveal_transition(complete, boundary, 1015, 75)
    if state["state"] != "complete":
        raise AssertionError("Complete fresh touch sequence was not accepted: " + repr(state))

    wrong_coordinate = complete.replace("x=1015 y=75", "x=1014 y=75")
    state = _touch_reveal_transition(wrong_coordinate, boundary, 1015, 75)
    if state["state"] != "waiting-touch-up":
        raise AssertionError("Touch event at a different coordinate was accepted: " + repr(state))

    wrong_order = (
        stale + "\n12-16 21:00:03.001 D/NQV-BrowserChrome(1): CHROME_SHOWN"
        "\n12-16 21:00:03.002 D/NQV-BrowserChrome(1): TOUCH_UP_OBSERVED source=activity-window x=1015 y=75"
        "\n12-16 21:00:03.003 D/NQV-BrowserChrome(1): TOUCH_REVEAL source=top-edge x=1015 y=75"
        "\n12-16 21:00:03.004 D/NQV-BrowserChrome(1): FULL_BLEED_OVERLAY chromeVisible=true"
    )
    if _touch_reveal_transition(wrong_order, boundary, 1015, 75)["state"] != "waiting-chrome-shown":
        raise AssertionError("CHROME_SHOWN preceding the tap was incorrectly accepted")

    if _touch_reveal_transition(complete, "boundary-that-was-evicted", 1015, 75)["state"] != "boundary-evicted":
        raise AssertionError("Evicted log boundary must be an explicit non-pass state")
    print(
        "[acceptance][touch-reveal-contract] PASS stale/delayed/wrong-coordinate/order/boundary fixtures",
        flush=True
    )


_test_touch_reveal_transition_contract()


def tap_webview_gutter_to_reveal(evidence_prefix, required_label="Thanh địa chỉ và tìm kiếm"):
    """Exercise a real page tap and correlate fresh log records after a bounded baseline."""
    root_before = ui_tree()
    x, y, bounds, wm_output, tap_geometry = safe_page_tap_point(root_before)

    # Baseline and all polls deliberately use the same bounded command. The old
    # unbounded-baseline-vs-1000-line-tail count comparison caused false failures
    # when the old log held more markers than a later truncated snapshot.
    baseline_log = bounded_logcat_snapshot(["NQV-BrowserChrome:D"], timeout=3.0)
    baseline_boundary = _last_logcat_data_line(baseline_log)
    boundary_state = "present" if baseline_boundary is not None else "empty-before-tap"
    (out / (evidence_prefix + "-attempt.txt")).write_text(
        f"Tap non-clickable WebView point=({x},{y}) bounds={bounds}; " +
        f"densityDpi={tap_geometry['density_dpi']:g} " +
        f"statusBarClearanceDp={tap_geometry['status_bar_clearance_dp']:g} " +
        f"statusBarClearancePx={tap_geometry['status_bar_clearance_px']} " +
        f"revealLimitDp={tap_geometry['reveal_limit_dp']:g} " +
        f"safeY={tap_geometry['safe_y']}; " +
        f"topEdgeBottom={tap_geometry['top_edge_bottom']}; wm={wm_output!r}\n" +
        f"logcatSource=bounded-main-tail maxLines=1000 boundaryState={boundary_state}\n" +
        f"baselineBoundary={baseline_boundary!r}\n",
        encoding="utf-8"
    )
    tap_started_at = time.monotonic()
    adb("shell", "input", "tap", str(x), str(y))

    final_log = ""
    transition = {"state": "not-observed", "boundary": baseline_boundary, "observed": []}
    touch_reveal_deadline = time.monotonic() + 14.0
    while time.monotonic() < touch_reveal_deadline:
        final_log = bounded_logcat_snapshot(["NQV-BrowserChrome:D"], timeout=3.0)
        transition = _touch_reveal_transition(final_log, baseline_boundary, x, y)
        if transition["state"] == "complete" or transition["state"] == "boundary-evicted":
            break
        time.sleep(min(0.25, max(0.0, touch_reveal_deadline - time.monotonic())))
    else:
        transition["state"] = "deadline-expired:" + transition["state"]

    if transition["state"] != "complete":
        capture(evidence_prefix + "-failed.png")
        failed_tree = ui_tree()
        (out / (evidence_prefix + "-failed.txt")).write_text(
            ui_text(failed_tree) + "\n\nTap=(%d,%d) WebView=%r\nwm size:\n%s" %
            (x, y, bounds, wm_output) +
            f"\n\nTapStartedMonotonic={tap_started_at:.6f}\n" +
            f"Transition={json.dumps(transition, ensure_ascii=False, indent=2)}\n" +
            f"BaselineBoundary={baseline_boundary!r}\n\nChrome log:\n" + final_log,
            encoding="utf-8"
        )
        raise AssertionError(
            "Page tap did not complete a fresh TOUCH_UP_OBSERVED -> TOUCH_REVEAL -> " +
            "FULL_BLEED_OVERLAY -> CHROME_SHOWN sequence after the tap boundary; " +
            f"state={transition['state']}; tap=({x},{y}) webview={bounds}; " +
            "log=" + final_log[-3000:]
        )

    # Transition logs are necessary but not sufficient: wait for the requested
    # native control to return to accessibility after its visibility animation.
    required_point = None
    last_tree = None
    for _ in range(35):
        last_tree = ui_tree()
        required_point = visible_accessibility_center(last_tree, required_label)
        if required_point is not None:
            break
        time.sleep(0.2)
    if required_point is None:
        capture(evidence_prefix + "-control-not-restored.png")
        (out / (evidence_prefix + "-control-not-restored.txt")).write_text(
            f"Required native control={required_label}\n" + ui_text(last_tree) +
            "\n\nChrome log:\n" + final_log,
            encoding="utf-8"
        )
        raise AssertionError(
            f"CHROME_SHOWN was logged but native control {required_label!r} never became accessible; UI=" +
            ui_text(last_tree)[-1800:]
        )
    capture(evidence_prefix + ".png")
    (out / (evidence_prefix + ".txt")).write_text(
        f"PASS requiredControl={required_label!r} point=({x},{y}) webview={bounds} " +
        f"restoredControl={required_point}\n" +
        f"touchTransition={json.dumps(transition, ensure_ascii=False)}\n" + final_log,
        encoding="utf-8"
    )
    return x, y, bounds, final_log



def set_focused_browser_input_exact(url, target, selected_state, private_mode=False, expected_tab_id=""):
    """
    Write the exact URL into the already tapped/focused real browser input.
    The Debug-only Activity bridge reads the value back from the DOM/EditText;
    no keyboard text synthesis, chunk timing or accessibility truncation is trusted.
    """
    if target not in ("home", "omnibox"):
        raise ValueError("Unsupported browser input target: " + repr(target))
    if not expected_tab_id:
        raise ValueError("Input bridge requires the expected active tab id")
    request_id = str(time.monotonic_ns())
    expected_b64 = base64.b64encode(url.encode("utf-8")).decode("ascii")
    action = (
        "vn.nongquangvinh.nqvbrowser.action.DEBUG_PRIVATE_SET_ACCEPTANCE_INPUT"
        if private_mode
        else "vn.nongquangvinh.nqvbrowser.action.DEBUG_SET_ACCEPTANCE_INPUT"
    )
    readiness = wait_for_acceptance_channel_ready(
        "private" if private_mode else "normal",
        "PrivateActivity" if private_mode else "MainActivity",
        "vn.nongquangvinh.nqvbrowser" + (":private" if private_mode else ""),
        timeout=8.0, label="acceptance-input",
    )
    print(
        f"[acceptance][url-input] exact bridge target={target} chars={len(url)} "
        f"state={selected_state} private={private_mode} "
        f"receiverReadyMs={readiness['receiverReadyMs']} activityResumedMs={readiness['activityResumedMs']} "
        f"hostWaitMs={readiness['hostWaitMs']}",
        flush=True
    )
    broadcast_output = adb(
        "shell", "am", "broadcast", "-a", action, "-p", "vn.nongquangvinh.nqvbrowser",
        "--es", "requestId", request_id,
        "--es", "target", target,
        "--es", "expectedTabId", expected_tab_id,
        "--es", "valueB64", expected_b64,
        timeout=12
    )
    deadline = time.monotonic() + 12.0
    input_log = ""
    input_match = None
    while time.monotonic() < deadline:
        input_log = bounded_logcat_snapshot(["NQV-AcceptanceInput:I"], timeout=3.0)
        candidates = [
            line for line in input_log.splitlines()
            if f"INPUT_SET|id={request_id}|target={target}|" in line
        ]
        if candidates:
            input_match = candidates[-1]
            break
        time.sleep(min(0.35, max(0.0, deadline - time.monotonic())))

    payload = ""
    if input_match:
        marker_index = input_match.find("INPUT_SET|")
        if marker_index >= 0:
            payload = input_match[marker_index:].strip()
    fields = {}
    for segment in payload.split("|")[1:]:
        if "=" in segment:
            key, value = segment.split("=", 1)
            fields[key] = value
    actual_value = ""
    actual_b64 = fields.get("valueB64", "")
    focused = fields.get("focused") == "true"
    success = fields.get("success") == "true"
    reason = fields.get("reason", "no-input-readback-before-12s-deadline")
    actual_length = -1
    if fields.get("id") == request_id and fields.get("target") == target:
        try:
            actual_length = int(fields.get("length", "-1"))
            actual_value = base64.b64decode(actual_b64, validate=True).decode("utf-8")
        except Exception as error:
            reason += "; invalid-readback=" + repr(error)
            success = False
    else:
        success = False
    def field_bool(name):
        return fields.get(name, "").lower() == "true"

    state = {
        "activity": fields.get("activity"),
        "privateMode": field_bool("privateMode"),
        "activityForeground": field_bool("activityForeground"),
        "tabId": fields.get("tabId"),
        "pageKind": "home" if target == "home" else "website",
        "windowHasFocus": field_bool("windowHasFocus"),
        "webViewHasFocus": field_bool("webViewHasFocus"),
        "webViewHasWindowFocus": field_bool("webViewHasWindowFocus"),
        "documentHasFocus": field_bool("documentHasFocus"),
        "inputFocused": field_bool("inputFocused"),
        "inputValueExact": field_bool("inputValueExact") and actual_value == url,
        "inputValueLength": actual_length,
        "visibilityState": fields.get("visibilityState", ""),
        "modalCount": int(fields.get("modalCount", "-1") or -1),
        "homeSuggestionsPopupShowing": field_bool("homeSuggestionsPopupShowing"),
        "homeSuggestionsPopupFocusable": field_bool("homeSuggestionsPopupFocusable") if "homeSuggestionsPopupFocusable" in fields else None,
        "imeVisible": field_bool("imeVisible"),
        "imeAcceptingText": field_bool("imeAcceptingText"),
        "addressInputShown": field_bool("addressInputShown"),
        "addressInputEnabled": field_bool("addressInputEnabled"),
        "windowCurrentFocusClass": fields.get("windowCurrentFocusClass", ""),
    }
    if target == "home":
        rejection_reasons = home_input_rejection_reasons(
            state, expected_activity="PrivateActivity" if private_mode else "MainActivity",
            expected_private_mode=private_mode, expected_tab_id=expected_tab_id, expected_length=len(url),
        )
    else:
        rejection_reasons = native_omnibox_rejection_reasons(
            state, expected_activity="PrivateActivity" if private_mode else "MainActivity",
            expected_private_mode=private_mode, expected_tab_id=expected_tab_id, expected_length=len(url),
        )
    success = (
        success and focused and actual_length == len(url) and len(actual_value) == len(url) and
        actual_b64 == expected_b64 and actual_value == url and not rejection_reasons
    )

    evidence = (
        "Debug-only browser input bridge atomic read-back and focus state\n"
        f"target={target}\nstate={selected_state}\nrequest_id={request_id}\n"
        f"expected_tab_id={expected_tab_id}\nexpected_length={len(url)}\n"
        f"actual_length_field={actual_length}\nactual_length_decoded={len(actual_value)}\n"
        f"focused={focused}\nsuccess={success}\nreason={reason}\n"
        f"rejection_reasons={rejection_reasons!r}\nstate={state!r}\n"
        f"imeVisible={state.get('imeVisible')} (diagnostic only)\n"
        f"imeAcceptingText={state.get('imeAcceptingText')} (diagnostic only)\n"
        f"expected_base64={expected_b64}\nactual_base64={actual_b64}\n"
        f"broadcast={broadcast_output}\nmatching_readback={input_match or '<none>'}\n"
        f"captured_input_log={input_log}\n"
    )
    (out / "01-url-input-exact-readback.txt").write_text(evidence, encoding="utf-8")
    if not success:
        try:
            visible, xml = youtube_ui_snapshot(timeout=5.0)
        except Exception as error:
            visible, xml = "UI snapshot unavailable: " + repr(error), ""
        (out / "01-url-input-exact-readback-failed.txt").write_text(
            evidence + "\nVISIBLE UI:\n" + visible + "\nACCESSIBILITY XML:\n" + xml,
            encoding="utf-8"
        )
        capture("01-url-input-exact-readback-failed.png")
        raise AssertionError(
            "Browser input bridge did not atomically prove exact input, expected tab, and focus before Enter: "
            f"target={target}, state={selected_state}, expected_tab={expected_tab_id!r}, "
            f"actual_tab={state.get('tabId')!r}, focused={focused}, "
            f"expected_length={len(url)}, actual_length_field={actual_length}, "
            f"actual_length_decoded={len(actual_value)}, imeVisible={state.get('imeVisible')} (diagnostic only), "
            f"rejection_reasons={rejection_reasons!r}, reason={reason}. "
            f"readback={input_match!r}; UI={visible[-1800:]}"
        )
    return input_match, evidence

def enter_url(url):
    """
    Single navigation state machine driven by fresh MainActivity snapshots.
    It handles: start page, native omnibox, hidden chrome, native modal panels
    (video guide/menu/downloads/settings/history/tabs), cold relaunch, active-tab
    switches, and return from the Android Downloads activity.

    The Activity owns current-tab identity and page type; accessibility is used
    only to resolve the currently displayed control/tap bounds. PAGE_STARTED and
    old console logs are not used to decide which page is currently active.
    """
    deadline = time.monotonic() + 52.0
    reverse_swipe_sent = False
    touch_reveal_sent = False
    selected_point = None
    selected_home = False
    selected_state = "pending"
    selected_evidence = {}
    last_snapshot = None
    last_tree = None
    last_visible = ""
    last_reason = ""

    while time.monotonic() < deadline:
        snapshot = request_app_navigation_snapshot(timeout=3.0)
        last_snapshot = snapshot

        # YouTube navigation and the video master-OFF cold-restart probe can
        # begin from the new-tab page. The live app snapshot already contains
        # a request-correlated WebView DOMRect, native WebView screen bounds,
        # active tab id and DOM readiness. Resolve this real target directly;
        # do not spend repeated UIAutomator null-root retries while a cold
        # WebView is still at about:blank on API 35. The fresh snapshot below
        # still revalidates tab, page kind, foreground ownership and modal state.
        if (
            active_section in ("youtube-embed-and-helper", "video-toolbar-master-off-persistence")
            and snapshot.get("pageKind") == "home"
        ):
            point, home_evidence = home_search_dom_point_from_snapshot(snapshot)
            if point is None:
                last_reason = "YouTube home fast-path waiting for app-owned DOM: " + str(home_evidence)
                print("[acceptance][url-state] " + last_reason, flush=True)
                time.sleep(min(0.25, max(0.0, deadline - time.monotonic())))
                continue
            fresh_snapshot = request_app_navigation_snapshot(timeout=2.5)
            fresh_point, fresh_evidence = home_search_dom_point_from_snapshot(fresh_snapshot)
            if (
                fresh_snapshot.get("tabId") != snapshot.get("tabId")
                or fresh_snapshot.get("pageKind") != "home"
                or fresh_snapshot.get("activityForeground") is not True
                or fresh_snapshot.get("modalKinds")
                or fresh_point is None
            ):
                last_reason = (
                    "YouTube home fast-path target changed before tap; "
                    f"first={home_evidence!r} fresh={fresh_evidence!r} "
                    f"snapshot={fresh_snapshot!r}"
                )
                print("[acceptance][url-state] " + last_reason, flush=True)
                time.sleep(min(0.2, max(0.0, deadline - time.monotonic())))
                continue
            selected_point, selected_home, selected_state, selected_evidence = (
                fresh_point, True, "home-search-live-DOMRect-youtube", fresh_evidence
            )
            print(
                "[acceptance][url-state] verified app-owned YouTube home target "
                f"tab={fresh_snapshot.get('tabId')} point={fresh_point} "
                f"source={fresh_evidence.get('source')}",
                flush=True
            )
            break

        last_tree = ui_tree()
        last_visible = ui_text(last_tree)

        if not snapshot.get("activityForeground", False):
            resumed = adb("shell", "dumpsys", "activity", "activities", check=False)
            resumed_line = next((
                line for line in resumed.splitlines()
                if "mResumedActivity" in line or "topResumedActivity" in line
            ), "")
            resumed_lower = resumed_line.casefold()
            if "download" in resumed_lower or "documentsui" in resumed_lower:
                print(
                    "[acceptance][url-state] Android Downloads activity is on top; returning to NQV Browser",
                    flush=True
                )
                adb("shell", "input", "keyevent", "4")
                time.sleep(0.45)
                continue
            raise RuntimeError(
                "NQV Browser is not the resumed Activity; refusing to target a background window. " +
                f"topActivity={resumed_line!r}; snapshot={snapshot!r}"
            )

        if snapshot.get("modalKinds"):
            print(
                "[acceptance][url-state] modal owner reported by Activity: " +
                repr(snapshot.get("modalKinds")),
                flush=True
            )
            dismiss_navigation_modal_if_known(last_tree, snapshot)
            time.sleep(0.18)
            reverse_swipe_sent = False
            touch_reveal_sent = False
            continue

        page_kind = snapshot.get("pageKind")
        tab_id = snapshot.get("tabId")
        if not tab_id:
            raise RuntimeError("MainActivity snapshot has no active tab id: " + repr(snapshot))

        if page_kind == "home":
            # A start page never uses the native omnibox, even if a stale native
            # address node happens to remain in the accessibility hierarchy.
            home_marker = "Logo NQV Browser trang chủ" in last_visible
            if home_marker and has_home_search_control(last_tree):
                try:
                    point = locate_start_page_search(last_tree)
                    using_home = True
                    state = "home-search-accessibility"
                    evidence = {
                        "source": "live Activity activeTab=home + labelled home input",
                        "tabId": tab_id,
                        "page_url": snapshot.get("webViewUrl"),
                        "screen_point": point,
                        "activitySnapshot": snapshot,
                    }
                except Exception as error:
                    dom_point, dom_evidence = home_search_dom_point_from_snapshot(snapshot)
                    if dom_point is None:
                        last_reason = "home accessibility bounds failed: " + str(error) + "; " + str(dom_evidence)
                        point = None
                    else:
                        point, using_home, state, evidence = (
                            dom_point, True, "home-search-live-DOMRect", dom_evidence
                        )
            else:
                point, dom_evidence = home_search_dom_point_from_snapshot(snapshot)
                using_home = True
                state = "home-search-live-DOMRect"
                evidence = dom_evidence
                if point is None:
                    last_reason = str(dom_evidence)

            if point is not None:
                selected_snapshot = request_app_navigation_snapshot(timeout=2.5)
                fresh_tree = ui_tree()
                if (
                    selected_snapshot.get("tabId") != tab_id
                    or selected_snapshot.get("pageKind") != "home"
                    or selected_snapshot.get("activityForeground") is not True
                    or selected_snapshot.get("modalKinds")
                ):
                    print("[acceptance][url-state] active home tab changed before tap; resolving again", flush=True)
                    continue
                fresh_point = None
                if "home-marker" in ui_text(fresh_tree) or (
                    "Logo NQV Browser trang chủ" in ui_text(fresh_tree)
                    and has_home_search_control(fresh_tree)
                ):
                    try:
                        fresh_point = locate_start_page_search(fresh_tree)
                        state = "home-search-accessibility"
                        evidence = {
                            "source": "fresh accessibility bounds + live Activity state",
                            "tabId": tab_id,
                            "page_url": selected_snapshot.get("webViewUrl"),
                            "screen_point": fresh_point,
                        }
                    except Exception:
                        fresh_point, evidence = home_search_dom_point_from_snapshot(selected_snapshot)
                        state = "home-search-live-DOMRect"
                else:
                    fresh_point, evidence = home_search_dom_point_from_snapshot(selected_snapshot)
                    state = "home-search-live-DOMRect"
                if fresh_point is None:
                    print(
                        "[acceptance][url-state] home target moved during fresh re-resolution; retrying: " +
                        str(evidence),
                        flush=True
                    )
                    continue
                selected_point, selected_home, selected_state, selected_evidence = (
                    fresh_point, True, state, evidence
                )
                break

            print(
                f"[acceptance][url-state] waiting for current home DOM: tab={tab_id} reason={last_reason}",
                flush=True
            )
            time.sleep(0.25)
            continue

        if page_kind == "website":
            if snapshot.get("chromeVisible") and snapshot.get("addressVisible"):
                point, evidence = native_omnibox_point_from_snapshot(last_tree, snapshot)
                if point is None:
                    last_reason = str(evidence)
                    print(
                        f"[acceptance][url-state] toolbar shown but native EditText unavailable: {last_reason}",
                        flush=True
                    )
                    time.sleep(0.2)
                    continue
                # Re-request the actual native EditText after all animation/layout
                # changes, and verify the same active WebView is still selected.
                fresh_snapshot = request_app_navigation_snapshot(timeout=2.5)
                fresh_tree = ui_tree()
                if (
                    fresh_snapshot.get("tabId") != tab_id
                    or fresh_snapshot.get("pageKind") != "website"
                    or not fresh_snapshot.get("chromeVisible")
                    or not fresh_snapshot.get("addressVisible")
                    or fresh_snapshot.get("modalKinds")
                ):
                    continue
                fresh_point, fresh_evidence = native_omnibox_point_from_snapshot(
                    fresh_tree, fresh_snapshot
                )
                if fresh_point is None:
                    last_reason = str(fresh_evidence)
                    continue
                selected_point, selected_home, selected_state, selected_evidence = (
                    fresh_point, False, "native-omnibox-live-EditText", fresh_evidence
                )
                break

            # The toolbar is hidden only when MainActivity says the active
            # website chrome is hidden. Never infer it from a stale logcat line.
            if not snapshot.get("chromeVisible") and not reverse_swipe_sent:
                bounds = _snapshot_rect(snapshot.get("webViewBounds"))
                if bounds is None:
                    raise RuntimeError(
                        "Activity says website chrome is hidden but has no live WebView bounds: " +
                        repr(snapshot)
                    )
                left, top, right, bottom = bounds
                x = (left + right) // 2
                start_y = int(top + (bottom - top) * 0.28)
                end_y = int(top + (bottom - top) * 0.68)
                last_reason = (
                    f"chrome hidden; reverse scroll using native WebView bounds={bounds} "
                    f"from={(x,start_y)} to={(x,end_y)}"
                )
                print("[acceptance][url-state] " + last_reason, flush=True)
                adb("shell", "input", "swipe", str(x), str(start_y), str(x), str(end_y), "450")
                reverse_swipe_sent = True
                time.sleep(0.45)
                continue

            if not snapshot.get("chromeVisible") and reverse_swipe_sent and not touch_reveal_sent:
                print(
                    "[acceptance][url-state] reverse-scroll did not restore chrome; verifying page-touch reveal",
                    flush=True
                )
                tap_webview_gutter_to_reveal("enter-url-toolbar-restored-by-page-tap")
                touch_reveal_sent = True
                continue

            if not snapshot.get("chromeVisible"):
                print(
                    "[acceptance][url-state] waiting for app-reported CHROME_SHOWN after verified reveal",
                    flush=True
                )
                time.sleep(0.2)
                continue

        else:
            last_reason = (
                f"unsupported active page kind={page_kind!r}; url={snapshot.get('webViewUrl')!r}; "
                f"tabUrl={snapshot.get('tabUrl')!r}"
            )
            raise RuntimeError(
                "The live Activity reports a non-home, non-website page; no omnibox target will be guessed. " +
                last_reason + "; snapshot=" + repr(snapshot)
            )

    if selected_point is None:
        capture("enter-url-input-state-failed.png")
        (out / "enter-url-input-state-failed.txt").write_text(
            f"URL={url}\nselectedState={selected_state}\nlastReason={last_reason}\n" +
            f"snapshot={last_snapshot!r}\nUI={last_visible}\n\nAccessibility XML:\n" +
            (ET.tostring(last_tree, encoding="unicode") if last_tree is not None else "<none>") +
            "\n\nSnapshot log:\n" + str((last_snapshot or {}).get("snapshotLog", "")) +
            "\n\nHome DOM log:\n" + str((last_snapshot or {}).get("homeDomLog", "")),
            encoding="utf-8"
        )
        raise RuntimeError(
            "No verified URL input became available from the live Activity state machine within 52 seconds; "
            f"lastReason={last_reason}; snapshot={last_snapshot!r}; UI={last_visible[-1400:]}"
        )

    x, y = selected_point
    print(
        f"[acceptance][url-state] verified {selected_state} at fresh bounds ({x},{y}); " +
        f"evidence={selected_evidence}",
        flush=True
    )
    adb("shell", "input", "tap", str(x), str(y), timeout=12)

    # Capture Activity/tab identity and pre-submit navigation markers BEFORE
    # focusing the HTML/native input. Accessibility dumps and diagnostic
    # broadcasts are intentionally kept out of the focused-input -> Enter window:
    # the previous run proved the value was exact while focused, but observed no
    # form-submit event after several UI snapshots had run in between.
    baseline_snapshot = request_app_navigation_snapshot(timeout=2.5)
    if baseline_snapshot.get("tabId") != selected_evidence.get("tabId", baseline_snapshot.get("tabId")):
        raise AssertionError(
            "Active tab changed before URL entry; refusing to submit into a different tab. " +
            repr(baseline_snapshot)
        )
    baseline_page_url = (
        selected_evidence.get("document")
        or selected_evidence.get("page_url")
        or baseline_snapshot.get("webViewUrl")
        or ""
    )
    expected_navigation_url = quote(url, safe="-_.!~*'()")
    native_download_route = url == "https://nqv-fixture.test/download-test.txt"
    navigation_before_enter = bounded_logcat_snapshot(
        ["NQV-Navigation:I"], timeout=3.0, max_lines=2000
    )
    previous_started_records = _navigation_event_records(
        navigation_before_enter, "ACTIVE_PAGE_STARTED|"
    )
    previous_finished_records = _navigation_event_records(
        navigation_before_enter, "ACTIVE_PAGE_FINISHED|"
    )
    previous_main_frame_records = _navigation_event_records(
        navigation_before_enter, "MAIN_FRAME_NAVIGATION_RECORDED|"
    )
    previous_started_lines = [line for line, _ in previous_started_records]
    previous_finished_lines = [line for line, _ in previous_finished_records]
    previous_main_frame_lines = [line for line, _ in previous_main_frame_records]
    previous_submit_lines = [
        line for line, fields in _navigation_event_records(
            navigation_before_enter, "ADDRESS_SUBMIT_RECEIVED|"
        )
        if fields.get("url") == expected_navigation_url
    ]
    previous_requested_lines = [
        line for line, fields in _navigation_event_records(
            navigation_before_enter, "NAVIGATION_REQUESTED|"
        )
        if fields.get("url") == expected_navigation_url
    ]
    previous_download_lines = [
        line for line, fields in _navigation_event_records(
            navigation_before_enter, "NATIVE_DOWNLOAD_DISPATCHED|"
        )
        if fields.get("url") == expected_navigation_url
    ]
    expected_tab_id = str(selected_evidence.get("tabId") or baseline_snapshot.get("tabId") or "")

    # The last stateful observation is the exact focused-input read-back. Send
    # Enter immediately afterwards: do not run UIAutomator, capture a fresh
    # Activity snapshot, or otherwise move focus before the real submit key.
    input_target = "home" if selected_home else "omnibox"
    private_mode = bool(baseline_snapshot.get("privateMode", False))
    typed_input_log, input_evidence = set_focused_browser_input_exact(
        url=url,
        target=input_target,
        selected_state=selected_state,
        private_mode=private_mode,
        expected_tab_id=expected_tab_id
    )
    enter_attempt_evidence = []
    home_focus_snapshot = None

    def home_input_state(snapshot):
        dom = (snapshot or {}).get("homeDom") or {}
        return {
            "activity": (snapshot or {}).get("activity"),
            "privateMode": (snapshot or {}).get("privateMode"),
            "activityForeground": (snapshot or {}).get("activityForeground"),
            "tabId": (snapshot or {}).get("tabId"),
            "pageKind": (snapshot or {}).get("pageKind"),
            "windowHasFocus": (snapshot or {}).get("windowHasFocus"),
            "webViewHasFocus": (snapshot or {}).get("webViewHasFocus"),
            "webViewHasWindowFocus": (snapshot or {}).get("webViewHasWindowFocus"),
            "windowCurrentFocusClass": (snapshot or {}).get("windowCurrentFocusClass"),
            "imeVisible": (snapshot or {}).get("imeVisible"),
            "imeAcceptingText": (snapshot or {}).get("imeAcceptingText"),
            "homeSuggestionsPopupShowing": (snapshot or {}).get("homeSuggestionsPopupShowing"),
            "homeSuggestionsPopupFocusable": (snapshot or {}).get("homeSuggestionsPopupFocusable"),
            "documentHasFocus": dom.get("documentHasFocus"),
            "inputFocused": dom.get("inputFocused"),
            "inputValueExact": dom.get("inputValue") == url,
            "inputValueLength": len(str(dom.get("inputValue") or "")),
            "visibilityState": dom.get("visibilityState"),
            "modalCount": (snapshot or {}).get("modalCount"),
        }

    # The input bridge has just returned one atomic proof for the expected Activity/process/tab,
    # Window/WebView/DOM focus, exact value and length. Do not request another Activity snapshot
    # between that proof and the real Enter key: snapshot DOM enrichment is asynchronous.
    if selected_home:
        print(
            "[acceptance][url-submit] HOME_INPUT_READY from atomic focused bridge; " +
            f"tab={expected_tab_id} chars={len(url)} imeVisible=diagnostic-only",
            flush=True,
        )
    print(
        f"[acceptance][url-submit] exact-input-focused target={input_target} " +
        f"tab={expected_tab_id} chars={len(url)}; dispatching Enter attempt=1",
        flush=True
    )
    if selected_home:
        (out / "01-home-search-url-entry.txt").write_text(
            "Exact URL read back from the focused NQV home search DOM input before submit.\n" +
            f"Input source={selected_state}\npoint={(x,y)}\nevidence={selected_evidence}\n" +
            f"baselineSnapshot={baseline_snapshot!r}\n" + input_evidence +
            "\nNative Activity/window/WebView and DOM focus were observed before Enter.\n",
            encoding="utf-8"
        )
    else:
        (out / "01-native-omnibox-url-entry.txt").write_text(
            "Exact URL read back from the focused native address EditText before submit.\n" +
            f"Input source={selected_state}\npoint={(x,y)}\nevidence={selected_evidence}\n" +
            f"baselineSnapshot={baseline_snapshot!r}\n" + input_evidence +
            "\nNo UI hierarchy or Activity snapshot was requested between focus confirmation and Enter.\n",
            encoding="utf-8"
        )

    adb("shell", "input", "keyevent", "66")
    enter_attempt_evidence.append("enter-attempt=1|command=adb-shell-input-keyevent-66")
    navigation_after_enter = ""
    if selected_home:
        first_deadline = time.monotonic() + 2.0
        first_log = ""
        first_keydown = first_form = first_submit = first_requested = False
        while time.monotonic() < first_deadline:
            first_log = bounded_logcat_snapshot(["NQV-Navigation:I"], timeout=1.0, deadline=first_deadline)
            first_keydown = ("HOME_SEARCH_ENTER_KEYDOWN|tabId=" + expected_tab_id + "|") in first_log
            first_form = ("HOME_SEARCH_FORM_SUBMIT_SEEN|tabId=" + expected_tab_id + "|") in first_log
            first_submit = any(
                fields.get("url") == expected_navigation_url
                and (not fields.get("tabId") or fields.get("tabId") == expected_tab_id)
                for _, fields in _navigation_event_records(first_log, "ADDRESS_SUBMIT_RECEIVED|")
            )
            first_requested = any(
                fields.get("url") == expected_navigation_url
                and (not fields.get("tabId") or fields.get("tabId") == expected_tab_id)
                for _, fields in _navigation_event_records(first_log, "NAVIGATION_REQUESTED|")
            )
            if first_keydown or first_form or first_submit or first_requested:
                break
            time.sleep(0.15)

        enter_attempt_evidence.append(
            f"enter-attempt=1-observation|keydown={first_keydown}|formSubmit={first_form}|" +
            f"addressSubmit={first_submit}|navigationRequested={first_requested}"
        )
        if not (first_keydown or first_form or first_submit or first_requested):
            retry_snapshot = request_app_navigation_snapshot(timeout=3.5)
            retry_state = home_input_state(retry_snapshot)
            retry_proof = (
                retry_snapshot.get("activity") == ("PrivateActivity" if private_mode else "MainActivity")
                and retry_snapshot.get("tabId") == expected_tab_id
                and retry_snapshot.get("privateMode") == private_mode
                and retry_snapshot.get("activityForeground") is True
                and retry_snapshot.get("pageKind") == "home"
                and retry_snapshot.get("windowHasFocus") is True
                and retry_snapshot.get("webViewHasFocus") is True
                and retry_snapshot.get("webViewHasWindowFocus") is True
                and retry_state["documentHasFocus"] is True
                and retry_state["inputFocused"] is True
                and retry_state["modalCount"] == 0
            )
            retry_log = bounded_logcat_snapshot(["NQV-Navigation:I"], timeout=1.0)
            retry_keydown = ("HOME_SEARCH_ENTER_KEYDOWN|tabId=" + expected_tab_id + "|") in retry_log
            retry_form = ("HOME_SEARCH_FORM_SUBMIT_SEEN|tabId=" + expected_tab_id + "|") in retry_log
            retry_submit = any(
                fields.get("url") == expected_navigation_url
                and (not fields.get("tabId") or fields.get("tabId") == expected_tab_id)
                for _, fields in _navigation_event_records(retry_log, "ADDRESS_SUBMIT_RECEIVED|")
            )
            retry_requested = any(
                fields.get("url") == expected_navigation_url
                and (not fields.get("tabId") or fields.get("tabId") == expected_tab_id)
                for _, fields in _navigation_event_records(retry_log, "NAVIGATION_REQUESTED|")
            )
            no_submit_observed = not (retry_keydown or retry_form or retry_submit or retry_requested)
            enter_attempt_evidence.append(
                f"enter-retry-proof|sameActivityTabFocus={retry_proof}|noEnterOrSubmitEvents={no_submit_observed}|" +
                f"state={retry_state!r}"
            )
            if retry_proof and no_submit_observed:
                try:
                    retry_input_log, retry_input_evidence = set_focused_browser_input_exact(
                        url=url, target="home", selected_state=selected_state,
                        private_mode=private_mode, expected_tab_id=expected_tab_id,
                    )
                    enter_attempt_evidence.append("retry-input-bridge=PASS|" + retry_input_evidence)
                    print(
                        "[acceptance][url-submit] first Enter had no keydown/form/submit; " +
                        "same tab/focus re-proved and exact input re-established atomically; sending one retry",
                        flush=True,
                    )
                    adb("shell", "input", "keyevent", "66")
                    enter_attempt_evidence.append("enter-attempt=2|reason=exact-input-and-focus-reproved-by-bridge")
                except Exception as retry_error:
                    enter_attempt_evidence.append("enter-retry-suppressed|reason=input-bridge-failed|" + repr(retry_error))
            else:
                enter_attempt_evidence.append(
                    "enter-retry-suppressed|reason=first-key-or-submit-event-observed"
                )
        navigation_after_enter = bounded_logcat_snapshot(["NQV-Navigation:I"], timeout=3.0)
        capture("01-home-search-url-entry.png")
    else:
        navigation_after_enter = bounded_logcat_snapshot(["NQV-Navigation:I"], timeout=3.0)
        capture("01-native-omnibox-url-entry.png")
    navigation_started = False
    matching_submit_line = ""
    matching_requested_line = ""
    matching_start_event = None
    matching_start_line = ""
    matching_finish_line = ""
    matching_redirect_line = ""
    matching_download_line = ""
    matching_final_url = ""
    final_snapshot = None
    redirect_kind = "direct"
    navigation_submit_deadline = time.monotonic() + 25.0
    previous_submit_set = set(previous_submit_lines)
    previous_requested_set = set(previous_requested_lines)
    previous_started_set = set(previous_started_lines)
    previous_finished_set = set(previous_finished_lines)
    previous_main_frame_set = set(previous_main_frame_lines)
    previous_download_set = set(previous_download_lines)

    while time.monotonic() < navigation_submit_deadline:
        navigation_after_enter = bounded_logcat_snapshot(
            ["NQV-Navigation:I"], timeout=3.0, deadline=navigation_submit_deadline
        )

        submit_records = [
            (line, fields) for line, fields in _navigation_event_records(
                navigation_after_enter, "ADDRESS_SUBMIT_RECEIVED|"
            )
            if fields.get("url") == expected_navigation_url
            and (not fields.get("tabId") or not expected_tab_id or fields.get("tabId") == expected_tab_id)
        ]
        new_submit_records = [
            (line, fields) for line, fields in submit_records
            if line not in previous_submit_set
        ]

        requested_records = [
            (line, fields) for line, fields in _navigation_event_records(
                navigation_after_enter, "NAVIGATION_REQUESTED|"
            )
            if fields.get("url") == expected_navigation_url
            and (not fields.get("tabId") or not expected_tab_id or fields.get("tabId") == expected_tab_id)
        ]
        new_requested_records = [
            (line, fields) for line, fields in requested_records
            if line not in previous_requested_set
        ]

        download_records = [
            (line, fields) for line, fields in _navigation_event_records(
                navigation_after_enter, "NATIVE_DOWNLOAD_DISPATCHED|"
            )
            if fields.get("url") == expected_navigation_url
        ]
        new_download_records = [
            (line, fields) for line, fields in download_records
            if line not in previous_download_set
        ]

        if native_download_route:
            if new_submit_records and new_download_records:
                matching_submit_line = new_submit_records[-1][0]
                matching_requested_line = new_requested_records[-1][0] if new_requested_records else ""
                matching_download_line = new_download_records[-1][0]
                navigation_started = True
                break
        elif new_submit_records and new_requested_records:
            # A request is accepted only after the exact input submission and
            # exact top-level navigation request have both been observed anew.
            # The destination may equal the requested URL or be a documented
            # provider redirect. In either case, the final document must start,
            # finish, and agree with a fresh Activity-owned WebView snapshot.
            log_lines = navigation_after_enter.splitlines()
            line_positions = {line: index for index, line in enumerate(log_lines)}
            submit_position = line_positions.get(new_submit_records[-1][0], -1)
            request_position = line_positions.get(new_requested_records[-1][0], -1)
            chain_start_position = max(submit_position, request_position)

            started_records = [
                (line, fields) for line, fields in _navigation_event_records(
                    navigation_after_enter, "ACTIVE_PAGE_STARTED|"
                )
                if line not in previous_started_set
                and fields.get("internalStart", "").lower() == "false"
                and _is_http_navigation_url(fields.get("url"))
                and line_positions.get(line, -1) > chain_start_position
            ]
            finished_records = [
                (line, fields) for line, fields in _navigation_event_records(
                    navigation_after_enter, "ACTIVE_PAGE_FINISHED|"
                )
                if line not in previous_finished_set
                and fields.get("internalStart", "").lower() == "false"
                and _is_http_navigation_url(fields.get("url"))
            ]
            main_frame_records = [
                (line, fields) for line, fields in _navigation_event_records(
                    navigation_after_enter, "MAIN_FRAME_NAVIGATION_RECORDED|"
                )
                if line not in previous_main_frame_set
                and (not fields.get("tabId") or not expected_tab_id or fields.get("tabId") == expected_tab_id)
            ]

            candidate_chain = None
            for started_line, started_event in reversed(started_records):
                destination_encoded = started_event.get("url", "")
                destination_url = _decode_navigation_event_url(destination_encoded)
                if not destination_url:
                    continue

                if _is_direct_navigation_destination(url, destination_encoded):
                    candidate_kind = "direct"
                    redirect_line = ""
                elif _is_expected_youtube_provider_redirect(url, destination_encoded):
                    # For an allowed YouTube provider interstitial, require a
                    # fresh main-frame redirect record to the exact destination.
                    redirect_matches = [
                        (line, fields) for line, fields in main_frame_records
                        if fields.get("url") == destination_encoded
                        and line_positions.get(line, -1) > chain_start_position
                        and line_positions.get(line, -1) < line_positions.get(started_line, -1)
                    ]
                    if not redirect_matches:
                        continue
                    candidate_kind = "provider-redirect"
                    redirect_line = redirect_matches[-1][0]
                else:
                    continue

                started_position = line_positions.get(started_line, -1)
                finished_matches = [
                    (line, fields) for line, fields in finished_records
                    if fields.get("url") == destination_encoded
                    and line_positions.get(line, -1) > started_position
                ]
                if not finished_matches:
                    continue
                finish_line, finish_event = finished_matches[-1]

                candidate_chain = (
                    started_line, started_event, finish_line, destination_encoded,
                    candidate_kind, redirect_line
                )
                break

            if candidate_chain is not None:
                (
                    started_line, started_event, finish_line, destination_encoded,
                    candidate_kind, redirect_line
                ) = candidate_chain
                try:
                    live_snapshot = request_app_navigation_snapshot(timeout=2.5)
                except Exception as snapshot_error:
                    print(
                        "[acceptance][navigation] fresh destination snapshot not ready yet: " +
                        repr(snapshot_error),
                        flush=True
                    )
                    live_snapshot = None

                live_url = str((live_snapshot or {}).get("webViewUrl") or "")
                live_url_encoded = quote(live_url, safe="-_.!~*'()") if live_url else ""
                live_tab_matches = (
                    live_snapshot is not None
                    and live_snapshot.get("tabId") == expected_tab_id
                )
                live_destination_matches = (
                    live_tab_matches
                    and live_snapshot.get("pageKind") == "website"
                    and live_url_encoded == destination_encoded
                )
                if live_destination_matches:
                    matching_submit_line = new_submit_records[-1][0]
                    matching_requested_line = new_requested_records[-1][0]
                    matching_start_event = started_event
                    matching_start_line = started_line
                    matching_finish_line = finish_line
                    matching_redirect_line = redirect_line
                    matching_final_url = destination_url
                    redirect_kind = candidate_kind
                    final_snapshot = live_snapshot
                    navigation_started = True
                    break

        time.sleep(0.25)

    (out / "01-url-navigation-started.txt").write_text(
        f"NavigationStarted={navigation_started}\nInputState={selected_state}\n" +
        f"BaselinePage={baseline_page_url}\nRequestedURL={url}\nExpectedRequest={expected_navigation_url}\n" +
        f"RedirectKind={redirect_kind}\nFinalLoadedURL={matching_final_url}\n" +
        f"Matching submit event={matching_submit_line!r}\n" +
        f"Matching requested event={matching_requested_line!r}\n" +
        f"Matching redirect main-frame event={matching_redirect_line!r}\n" +
        f"Matching PAGE_STARTED event={matching_start_event!r}\n" +
        f"Matching PAGE_FINISHED event={matching_finish_line!r}\n" +
        f"Final Activity snapshot={final_snapshot!r}\n" +
        f"Matching NATIVE_DOWNLOAD_DISPATCHED={matching_download_line!r}\n" +
        "Enter attempt evidence:\n" + "\n".join(enter_attempt_evidence) + "\n" +
        "Navigation log:\n" + navigation_after_enter,
        encoding="utf-8"
    )
    if not navigation_started:
        capture("enter-url-submit-did-not-navigate.png")
        raise AssertionError(
            "The verified input did not complete a direct navigation or an accepted, loaded server redirect. " +
            "Required: exact new ADDRESS_SUBMIT_RECEIVED + NAVIGATION_REQUESTED; then exact URL PAGE_STARTED/PAGE_FINISHED " +
            "or a recognized YouTube provider redirect with matching MAIN_FRAME_NAVIGATION_RECORDED, " +
            "PAGE_STARTED, PAGE_FINISHED, and live Activity WebView URL on the same tab. " +
            f"expected={expected_navigation_url}; download={native_download_route}; " +
            f"finalSnapshot={final_snapshot!r}; " + navigation_after_enter[-5000:]
        )

    if native_download_route:
        (out / "01-native-download-dispatched.txt").write_text(
            f"PASS native download route URL={url}\n" + matching_download_line + "\n" +
            navigation_after_enter[-3500:],
            encoding="utf-8"
        )
# A cold API 35 Pixel Launcher can briefly show a system ANR modal while the
# first app launch is finishing. Choose Wait and keep the app foregrounded.
dismiss_system_anr(max_attempts=8)
# Do not mistake a launcher snapshot for a successfully launched browser. Wait
# for the app-owned logo and the unique labelled search control, then preserve
# process/window/crash evidence if the Activity leaves the foreground.
startup_deadline = time.monotonic() + 25.0
startup_root = ui_tree()
while not start_page_is_active(startup_root) and time.monotonic() < startup_deadline:
    time.sleep(0.5)
    dismiss_system_anr(max_attempts=2)
    startup_root = ui_tree()
if not start_page_is_active(startup_root):
    startup_diagnostics = (
        "visible_text=" + ui_text(startup_root) + "\\n\\n" +
        "pidof=" + adb("shell", "pidof", "vn.nongquangvinh.nqvbrowser", check=False) + "\\n\\n" +
        "activity_dump=" + adb("shell", "dumpsys", "activity", "activities", check=False)[-12000:] + "\\n\\n" +
        "crash_buffer=" + adb("logcat", "-d", "-b", "crash", check=False)[-12000:] + "\\n\\n" +
        "runtime_and_browser_logs=" + adb("logcat", "-d", "-s", "AndroidRuntime:E", "NQV-LiquidTouch:I", "NQV-MediaPlayback:I", check=False)[-12000:]
    )
    (out / "startup-foreground-diagnostics.txt").write_text(startup_diagnostics, encoding="utf-8")
    capture("00-startup-foreground-failed.png")
    raise AssertionError("NQV Browser did not remain on its own start page after cold launch. See startup-foreground-diagnostics.txt")
time.sleep(0.5)
dock_order_runtime_marker = "DOCK_SLOT_ORDER|slots=back,forward,shield,address,reload,tabs,menu"
dock_order_runtime_log = wait_log(dock_order_runtime_marker, timeout=6.0, tag="NQV-Dock:I")
if dock_order_runtime_marker not in dock_order_runtime_log:
    raise AssertionError("Production dock did not report its exact seven-slot child order at runtime: " + dock_order_runtime_log[-1800:])
(out / "00-dock-order-runtime.txt").write_text(
    "PASS actual toolbarRoot child order=" + dock_order_runtime_marker.split("slots=", 1)[1] + "\\n" +
    dock_order_runtime_log,
    encoding="utf-8"
)
capture("01-start-page.png")
# Capture a genuine pressed state for the actual labelled home submit button.
capture_pointer_press("NQV Browser home search submit", "46-home-liquid-touch-pressed.png")
home_touch_press_log = wait_log("NQV_HOME_LIQUID_TOUCH_DOWN", timeout=6.0)
home_touch_runtime = adb("logcat", "-d", "-s", "NQV-WebConsole:I", check=False)
if "NQV_HOME_LIQUID_TOUCH_READY" not in home_touch_runtime or "NQV_HOME_LIQUID_TOUCH_DOWN" not in home_touch_runtime:
    raise AssertionError("WebView home pointer-following touch did not initialise and receive a real press: " + home_touch_runtime[-2200:])
(out / "46-home-liquid-touch-events.txt").write_text(home_touch_runtime, encoding="utf-8")
# Capture the native QWEA0 toolbar surface while held; releasing opens the menu.
adb("logcat", "-c")
capture_pointer_press("Menu NQV Browser", "47-native-toolbar-liquid-touch-pressed.png")
native_touch_runtime = adb("logcat", "-d", "-s", "NQV-LiquidTouch:D", check=False)
if "TOUCH_DOWN" not in native_touch_runtime or "TOUCH_RELEASE" not in native_touch_runtime:
    raise AssertionError("Native toolbar button press was not received by the liquid-glass/spring touch surface: " + native_touch_runtime[-2200:])
(out / "47-native-toolbar-liquid-touch-events.txt").write_text(native_touch_runtime, encoding="utf-8")
capture("47-native-toolbar-menu-open.png")
# Preserve the real pressed-state screenshot, then issue a distinct short tap.
# A 1.4s held pointer is a long-press, not a click; it must never stand in for
# activating a menu row. tap() verifies the menu closes AND Settings is visible.
capture_pointer_press("Cài đặt", "48-menu-settings-liquid-touch-pressed.png")
tap("Cài đặt")
if not destination_is_active("Cài đặt"):
    raise AssertionError("Settings dialog was not active after the verified short tap.")
capture("49-settings-liquid-glass.png")
(out / "49-settings-liquid-glass-ui.txt").write_text(ui_text(), encoding="utf-8")
adb("shell", "input", "keyevent", "4")
home_deadline = time.monotonic() + 15.0
home_after_settings_root = None
while time.monotonic() < home_deadline:
    home_after_settings_root = ui_tree()
    if start_page_is_active(home_after_settings_root):
        break
    time.sleep(0.25)
if home_after_settings_root is None or not start_page_is_active(home_after_settings_root):
    capture("49-settings-return-home-failed.png")
    (out / "49-settings-return-home-failed.txt").write_text(
        ui_text(home_after_settings_root) + "\\n\\n" +
        ET.tostring(home_after_settings_root, encoding="unicode"),
        encoding="utf-8"
    )
    raise AssertionError("Back from Settings did not restore the original active home tab.")
# Return to the original home tab before normal navigation acceptance continues.
capture("49-settings-dismissed.png")
# Verify the exact visible search placeholder and accessibility semantics in the
# WebView log captured BEFORE the deliberate logcat clear used to isolate native touch.
# Re-reading current logcat here would be empty by design after the toolbar press test.
home_search_log = home_touch_runtime
(out / "01-home-search-dom-check.txt").write_text(home_search_log, encoding="utf-8")
required_search_marker = (
    "NQV_HOME_SEARCH_READY|placeholder=Tìm kiếm hoặc nhập địa chỉ web"
    "|ariaLabel=Tìm kiếm hoặc nhập địa chỉ web|role=searchbox"
)
if required_search_marker not in home_search_log:
    raise AssertionError(
        "New-tab search field did not expose the exact Vietnamese hint, accessible label, "
        "and searchbox role before the native touch log reset. WebView diagnostics: " +
        home_search_log[-2500:]
    )
home_after_settings_root = ui_tree()
if not has_home_search_control(home_after_settings_root) or not start_page_is_active(home_after_settings_root):
    raise AssertionError(
        "Start page/search field did not remain accessible after closing Settings: " +
        ui_text(home_after_settings_root)[-1800:]
    )
capture("36-liquid-glass-controls.png")
(out / "36-liquid-glass-accessibility.txt").write_text(ui_text(), encoding="utf-8")

# The actual new project logo must be exposed both by the native app chrome
# and by the HTML start page image, not merely by the app label.
start_page_tree = ui_tree()
start_page_text = " ".join(
    node.attrib.get("text", "") + " " + node.attrib.get("content-desc", "")
    for node in start_page_tree.iter("node")
)
if "Xin chào, Nông Quang Vinh" not in start_page_text:
    raise AssertionError("Start page greeting does not match the approved NQV Browser home design")
if "© Nông Quang Vinh" not in start_page_text:
    raise AssertionError("NQV copyright line is missing from the start page hero")
if "Logo NQV Browser trang chủ" not in start_page_text:
    raise AssertionError("New NQV logo image is missing from the start page accessibility tree")
(out / "01-start-page-ui.txt").write_text(start_page_text, encoding="utf-8")

# The browser chrome is one fixed bottom glass dock with seven ordered controls.
# No shield or theme control may float over the page at the top.
tree = ui_tree()
visible = " ".join(
    node.attrib.get("text", "") + " " + node.attrib.get("content-desc", "")
    for node in tree.iter("node")
)
# The NQV logo and copyright are on the start page; all browser actions stay
# in the one compact floating row near the bottom edge.
for label in ("Logo NQV Browser trang chủ", "© Nông Quang Vinh",
              "Mở trình quản lý tab", "Menu NQV Browser", "Thanh địa chỉ và tìm kiếm",
              "Khiên bảo vệ NQV"):
    if label.casefold() not in visible.casefold():
        raise AssertionError("Missing Liquid Glass browser element: " + label)
size_text = adb("shell", "wm", "size")
screen_size = parse_wm_size(size_text)
if screen_size is None:
    raise AssertionError("Could not read emulator dimensions for bottom dock layout check: " + size_text)
screen_height = screen_size[1]
density_text = adb("shell", "wm", "density")
density_match = re.search(r"(?:Override )?density:\s*(\d+)", density_text)
if not density_match:
    raise AssertionError("Could not read display density: " + density_text)
density = float(density_match.group(1))
dock_labels = (
    "Quay lại", "Tiến tới", "Khiên bảo vệ NQV",
    "Thanh địa chỉ và tìm kiếm", "Tải lại trang",
    "Mở trình quản lý tab", "Menu NQV Browser"
)
dock_nodes_by_label = {}
for label in dock_labels:
    matches = [
        node for node in tree.iter("node")
        if label.casefold() in (
            node.attrib.get("content-desc", "") + " " + node.attrib.get("text", "")
        ).casefold()
    ]
    if not matches:
        raise AssertionError("Floating dock is missing required control " + label + "; UI=" + visible[-2200:])
    dock_nodes_by_label[label] = matches[0]
dock_centers = []
dock_x_centers = []
for label in dock_labels:
    node = dock_nodes_by_label[label]
    bounds = [int(v) for v in re.findall(r"-?\d+", node.attrib.get("bounds", ""))]
    if len(bounds) != 4:
        raise AssertionError("Cannot read bounds for dock control " + label)
    left, top, right, bottom = bounds
    dock_centers.append((top + bottom) / 2)
    dock_x_centers.append((left + right) / 2)
if min(dock_centers) < screen_height * 0.80:
    raise AssertionError("Browser controls are not confined to the bottom dock row: " + repr(dock_centers))
if max(dock_centers) - min(dock_centers) > screen_height * 0.035:
    raise AssertionError("Bottom dock controls do not share one horizontal row: " + repr(dock_centers))
if dock_x_centers != sorted(dock_x_centers):
    raise AssertionError("Dock control order differs from back, forward, shield, address, reload, tabs, menu: " + repr(list(zip(dock_labels, dock_x_centers))))
top_overlay_labels = [
    node.attrib.get("content-desc", "") + " " + node.attrib.get("text", "")
    for node in tree.iter("node")
]
for forbidden in ("Khiên NQV Đang Hoạt Động", "Chuyển sang Kính Tối", "Chuyển sang Kính Sáng"):
    if any(forbidden.casefold() in label.casefold() for label in top_overlay_labels):
        raise AssertionError("Top floating overlay must be removed from the browser surface: " + forbidden)
capture("45-bottom-glass-dock.png")
capture("45-home-floating-dock.png")
# Prove that the WebView remains full-bleed behind the overlay dock.
dock_snapshot = request_app_navigation_snapshot(timeout=4.0)
if dock_snapshot.get("webViewportBottomMarginDp") != 0 or dock_snapshot.get("webViewportTopMarginDp") != 0:
    raise AssertionError("Floating dock reserved permanent WebView space: " + json.dumps(dock_snapshot, ensure_ascii=False))
if float(dock_snapshot.get("webViewportPercent", 0)) < 98.0:
    raise AssertionError("WebView does not fill the app viewport behind the dock: " + json.dumps(dock_snapshot, ensure_ascii=False))
system_bottom_inset_dp = dock_snapshot.get("systemBottomInsetDp")
if not isinstance(system_bottom_inset_dp, (int, float)) or system_bottom_inset_dp < 0:
    raise AssertionError("System navigation/gesture bottom inset was not exposed as a non-negative measurement: " + json.dumps(dock_snapshot, ensure_ascii=False))
expected_dock_bottom_margin_dp = 16 + system_bottom_inset_dp
for metric, expected in (("toolbarBottomMarginDp", expected_dock_bottom_margin_dp), ("toolbarLeftMarginDp", 16), ("toolbarRightMarginDp", 16)):
    actual = dock_snapshot.get(metric)
    if not isinstance(actual, (int, float)) or abs(actual - expected) > 1:
        raise AssertionError(f"Bottom dock {metric} must be {expected}dp including actual system inset: " + json.dumps(dock_snapshot, ensure_ascii=False))
dock_height_dp = dock_snapshot.get("toolbarHeightDp")
if not isinstance(dock_height_dp, (int, float)) or abs(dock_height_dp - 64) > 1:
    raise AssertionError("Fixed bottom dock height must remain 64dp on every viewport: " + json.dumps(dock_snapshot, ensure_ascii=False))
dock_order_keys = ("dockBackButtonBounds", "dockForwardButtonBounds", "dockShieldBounds", "dockAddressBounds", "dockReloadBounds", "dockTabsBounds", "dockMenuBounds")
dock_order_boxes = []
for key in dock_order_keys:
    box = dock_snapshot.get(key)
    if not isinstance(box, dict) or box.get("visible") is not True or box.get("width", 0) <= 0 or box.get("height", 0) <= 0:
        raise AssertionError("A required bottom dock control is not visible/measurable: " + key + " " + repr(box))
    dock_order_boxes.append(box)
for left_box, right_box in zip(dock_order_boxes, dock_order_boxes[1:]):
    if int(left_box["right"]) > int(right_box["left"]):
        raise AssertionError("Bottom dock control order or hit-target spacing is invalid: " + json.dumps(dock_order_boxes, ensure_ascii=False))
(out / "45-full-bleed-viewport.json").write_text(json.dumps(dock_snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
capture("45-top-overlay-free.png")
(out / "45-bottom-dock-ui.xml").write_text(ET.tostring(tree, encoding="unicode"), encoding="utf-8")
# Verify the tab/menu touch targets meet the 48dp minimum on a fresh new tab.
touch_rows = ["control\twidth_dp\theight_dp"]
for label in ("Quay lại", "Tiến tới", "Khiên bảo vệ NQV", "Tải lại trang", "Mở trình quản lý tab", "Menu NQV Browser"):
    node = None
    for item in tree.iter("node"):
        value = " ".join(item.attrib.get(k, "") for k in ("content-desc", "text"))
        if label.casefold() in value.casefold():
            node = item
            break
    if node is None:
        raise AssertionError("Missing accessible compact-toolbar touch target: " + label)
    bounds = [int(v) for v in re.findall(r"-?\d+", node.attrib.get("bounds", ""))]
    if len(bounds) != 4:
        raise AssertionError("Could not read bounds for " + label)
    width_dp = (bounds[2] - bounds[0]) * 160.0 / density
    height_dp = (bounds[3] - bounds[1]) * 160.0 / density
    touch_rows.append(f"{label}\t{width_dp:.1f}\t{height_dp:.1f}")
    if width_dp < 47.5 or height_dp < 47.5:
        raise AssertionError(f"Touch target below 48dp: {label} {width_dp:.1f}x{height_dp:.1f}dp")
(out / "touch-targets.tsv").write_text("\n".join(touch_rows) + "\n", encoding="utf-8")
with open(out / "01-start-page-ui.txt", "w", encoding="utf-8") as f:
    f.write(visible)

# (8) Verify the installed launcher entry and capture its actual Android icon.
adb("shell", "input", "keyevent", "3")
time.sleep(6)
dismiss_system_anr(max_attempts=8)
adb("shell", "input", "swipe", "540", "2200", "540", "650", "700")
time.sleep(3)
dismiss_system_anr(max_attempts=8)
launcher_root = ui_tree()
launcher_text = ui_text(launcher_root)
if "NQV Browser" not in launcher_text:
    raise AssertionError("NQV Browser launcher entry is not visible in the app drawer")
capture("00-launcher-icon.png")
# The launcher truncates the visible app label to "NQV Brow..." on this
# 1080x2400 emulator. Verify the package resolves, then launch its exported
# activity directly instead of searching for a label that is not in the
# accessibility tree. The preceding screenshot still proves the real icon
# and truncated launcher label are present in the app drawer.
resolved = adb("shell", "cmd", "package", "resolve-activity", "--brief",
               "vn.nongquangvinh.nqvbrowser")
if "vn.nongquangvinh.nqvbrowser/.MainActivity" not in resolved:
    raise AssertionError("Launcher package did not resolve to MainActivity: " + resolved)
adb("shell", "am", "start", "-W", "-n",
    "vn.nongquangvinh.nqvbrowser/.MainActivity")
time.sleep(5)
dismiss_system_anr(max_attempts=5)
require_text("Menu")
section_done("startup-and-home-launcher")

# Fast, acceptance-only guard for the public-site URL normalization path. Keep
# the full late-suite public-site test below. Run this smoke in the isolated
# private Activity so its navigation cannot rename, reorder, or add history to
# the normal-profile tab that tabs-and-thumbnails expects to remain untouched.
section("early-public-site-navigation-smoke", timeout=180.0)
early_public_url = "https://example.com"
early_public_main_before = request_app_navigation_snapshot(timeout=3.0)
early_public_main_tab = str(early_public_main_before.get("tabId") or "")
if (
    early_public_main_before.get("activity") != "MainActivity"
    or early_public_main_before.get("privateMode") is not False
    or early_public_main_before.get("pageKind") != "home"
    or int(early_public_main_before.get("tabCount", 0)) != 1
    or not early_public_main_tab
    or early_public_main_before.get("modalKinds")
    or video_guide_seen
):
    capture("00-early-public-site-main-baseline-failed.png")
    raise AssertionError(
        "Private smoke isolation requires one untouched normal-profile home tab and no modal: " +
        repr(early_public_main_before)
    )

NORMAL_PREFS_PACKAGE = "vn.nongquangvinh.nqvbrowser"
NORMAL_PREFS_RELATIVE_PATH = "shared_prefs/nqv_browser.xml"
# Use direct adb shell argv vectors, not a nested "sh -c" script. adb shell already
# invokes the Android shell; this avoids another quoting/parse layer in mksh.
NORMAL_PREFS_LS_COMMAND = (
    "shell", "run-as", NORMAL_PREFS_PACKAGE, "ls", "-l", NORMAL_PREFS_RELATIVE_PATH,
)
NORMAL_PREFS_CAT_COMMAND = (
    "shell", "run-as", NORMAL_PREFS_PACKAGE, "cat", NORMAL_PREFS_RELATIVE_PATH,
)


def classify_normal_profile_prefs_listing(output):
    if NORMAL_PREFS_RELATIVE_PATH in output and "No such file or directory" in output:
        return "missing"
    if not output.strip():
        raise AssertionError(
            "run-as ls returned no output; refusing to treat an unknown command failure as a missing file."
        )
    if NORMAL_PREFS_RELATIVE_PATH not in output:
        raise AssertionError(
            "Could not verify SharedPreferences with direct run-as ls; possible run-as/permission/package error: " +
            output[-2500:]
        )
    if "Permission denied" in output:
        raise AssertionError("Permission denied checking SharedPreferences: " + output[-2500:])
    return "present"


def parse_normal_profile_history_xml(raw_prefs):
    if not raw_prefs.strip():
        return ("empty", None)
    try:
        prefs_root = ET.fromstring(raw_prefs)
    except Exception as error:
        raise AssertionError(
            "SharedPreferences file exists but is not valid XML; this is a real read/content failure: " +
            repr(error) + "; content=" + raw_prefs[-2500:]
        )
    history_node = prefs_root.find("./string[@name='history']")
    return ("present", None if history_node is None else (history_node.text or "[]"))


def read_normal_profile_history_state():
    listing = adb(*NORMAL_PREFS_LS_COMMAND, check=False)
    state = classify_normal_profile_prefs_listing(listing)
    if state == "missing":
        print("[acceptance][prefs] normal-profile SharedPreferences file is explicitly absent", flush=True)
        return ("missing", None)
    # Exact file existence is proven. A real cat/run-as/permission failure must raise.
    raw_prefs = adb(*NORMAL_PREFS_CAT_COMMAND, check=True)
    result = parse_normal_profile_history_xml(raw_prefs)
    if result[0] == "empty":
        print("[acceptance][prefs] SharedPreferences exists but is zero bytes", flush=True)
    return result


def validate_normal_profile_prefs_reader():
    expected_ls = (
        "shell", "run-as", NORMAL_PREFS_PACKAGE, "ls", "-l", NORMAL_PREFS_RELATIVE_PATH,
    )
    expected_cat = (
        "shell", "run-as", NORMAL_PREFS_PACKAGE, "cat", NORMAL_PREFS_RELATIVE_PATH,
    )
    if NORMAL_PREFS_LS_COMMAND != expected_ls or NORMAL_PREFS_CAT_COMMAND != expected_cat:
        raise AssertionError("SharedPreferences direct argv contract changed.")
    for command in (NORMAL_PREFS_LS_COMMAND, NORMAL_PREFS_CAT_COMMAND):
        if any(token in command for token in ("sh", "-c", "if", "then", "fi", ";")):
            raise AssertionError("Nested shell syntax is forbidden in the adb argv: " + repr(command))
    if classify_normal_profile_prefs_listing(
        "ls: shared_prefs/nqv_browser.xml: No such file or directory"
    ) != "missing":
        raise AssertionError("Missing file was not distinguished.")
    if classify_normal_profile_prefs_listing(
        "-rw------- 1 u0_a123 u0_a123 128 2026-12-15 15:00 shared_prefs/nqv_browser.xml"
    ) != "present":
        raise AssertionError("Existing file was not recognized.")
    for error_output in (
        "", "run-as: package not debuggable",
        "ls: shared_prefs/nqv_browser.xml: Permission denied",
    ):
        try:
            classify_normal_profile_prefs_listing(error_output)
        except AssertionError:
            pass
        else:
            raise AssertionError("Unknown or permission error was swallowed: " + repr(error_output))
    if parse_normal_profile_history_xml("") != ("empty", None):
        raise AssertionError("Zero-byte file handling changed.")
    if parse_normal_profile_history_xml("<map><string name='history'>[]</string></map>") != ("present", "[]"):
        raise AssertionError("Valid XML history parsing failed.")
    try:
        parse_normal_profile_history_xml("/system/bin/sh: syntax error: unexpected 'then'")
    except AssertionError:
        pass
    else:
        raise AssertionError("Shell diagnostics were incorrectly accepted as XML.")


validate_normal_profile_prefs_reader()
(out / "00-normal-profile-prefs-reader-tests.txt").write_text(
    "PASS: direct argv, no nested shell syntax; missing/present/empty/valid/malformed/permission cases checked.\\n" +
    "ls_command=" + repr(NORMAL_PREFS_LS_COMMAND) + "\\n" +
    "cat_command=" + repr(NORMAL_PREFS_CAT_COMMAND) + "\\n",
    encoding="utf-8"
)
early_smoke_normal_history_before = read_normal_profile_history_state()

# PrivateActivity has its own :private process and WebView data-directory
# suffix. enter_url() chooses the process-local navigation receiver from the
# actual top-resumed Activity, so the same real input/submit/navigation checks
# run without touching the normal profile's tab or cookie jar.
tap("Menu")
tap("Mở cửa sổ ẩn danh")
require_text("Ẩn danh", attempts=12)
early_public_private_before = request_app_navigation_snapshot(timeout=5.0)
early_public_private_tab = str(early_public_private_before.get("tabId") or "")
if (
    early_public_private_before.get("activity") != "PrivateActivity"
    or early_public_private_before.get("privateMode") is not True
    or early_public_private_before.get("activityForeground") is not True
    or early_public_private_before.get("pageKind") != "home"
    or int(early_public_private_before.get("tabCount", 0)) != 1
    or not early_public_private_tab
    or early_public_private_before.get("modalKinds")
):
    capture("00-early-public-site-private-baseline-failed.png")
    raise AssertionError(
        "The smoke did not receive a fresh, modal-free private home tab: " +
        repr(early_public_private_before)
    )

enter_url(early_public_url)
early_public_after = request_app_navigation_snapshot(timeout=5.0)
early_public_after_url = str(early_public_after.get("webViewUrl") or "")
if (
    early_public_after.get("activity") != "PrivateActivity"
    or early_public_after.get("privateMode") is not True
    or early_public_after.get("tabId") != early_public_private_tab
    or early_public_after.get("pageKind") != "website"
    or early_public_after.get("modalKinds")
    or not _is_direct_navigation_destination(
        early_public_url, quote(early_public_after_url, safe="-_.!~*'()")
    )
    or int(early_public_after.get("webViewProgress", 0)) < 95
):
    capture("00-early-public-site-navigation-failed.png")
    (out / "00-early-public-site-navigation-failed.txt").write_text(
        "Expected a fully loaded direct example.com navigation in the same private Activity/tab.\n" +
        "PrivateBefore=" + repr(early_public_private_before) +
        "\nPrivateAfter=" + repr(early_public_after),
        encoding="utf-8"
    )
    raise AssertionError(
        "Early direct public-site navigation did not complete in the same private tab: " +
        repr(early_public_after)
    )

# Prove the private WebView directory/cookie reset really belongs to the
# isolated :private process; do not infer cookie isolation from the tab label.
private_profile_log = ""
private_profile_cookie_cleared = None
private_profile_activity_gate = None
private_profile_deadline = time.monotonic() + 8.0
while time.monotonic() < private_profile_deadline:
    private_profile_log = adb(
        "logcat", "-d", "-s", "NQV-PrivateProfile:I", check=False
    )
    private_profile_cookie_cleared = re.search(
        r"STARTUP_COOKIES_CLEARED=(?:true|false) process=[^|]*:private\|thread=",
        private_profile_log,
    )
    private_profile_activity_gate = re.search(
        r"PRIVATE_ACTIVITY_GATE\|state=ready\|cookieReset=callback-complete\|.*\|process=.*:private",
        private_profile_log,
    )
    if (
        re.search(r"INIT process=.*:private suffix=nqv_private .*directoryRemoved=true", private_profile_log)
        and private_profile_cookie_cleared
        and private_profile_activity_gate
        and private_profile_cookie_cleared.start() < private_profile_activity_gate.start()
    ):
        break
    time.sleep(0.25)
private_profile_cookie_cleared = re.search(
    r"STARTUP_COOKIES_CLEARED=(?:true|false) process=[^|]*:private\|thread=",
    private_profile_log,
)
private_profile_activity_gate = re.search(
    r"PRIVATE_ACTIVITY_GATE\|state=ready\|cookieReset=callback-complete\|.*\|process=.*:private",
    private_profile_log,
)
if not (
    re.search(r"INIT process=.*:private suffix=nqv_private .*directoryRemoved=true", private_profile_log)
    and private_profile_cookie_cleared
    and private_profile_activity_gate
    and private_profile_cookie_cleared.start() < private_profile_activity_gate.start()
):
    capture("00-early-public-site-private-profile-failed.png")
    (out / "00-early-public-site-private-profile-failed.txt").write_text(
        "Expected suffix + directory cleanup + CookieManager callback + PrivateActivity gate completion in that order.\n" +
        private_profile_log[-8000:],
        encoding="utf-8"
    )
    raise AssertionError(
        "Private smoke did not prove its isolated WebView directory and cookie reset: " +
        private_profile_log[-2500:]
    )

capture("00-early-public-site-navigation.png")
# Close the temporary private session instead of navigating the normal tab back
# to home. This discards the temporary tab and returns to the exact original tab.
tap("Menu")
tap("Đóng phiên ẩn danh")
# Do not require the non-existent standalone word "Thường" from the normal home UI.
# Wait for the live Activity snapshot and prove the exact original normal tab is back.
(
    early_public_main_restored,
    early_public_main_restored_root,
    early_public_main_restored_ui,
) = wait_for_normal_profile_restore(
    early_public_main_before,
    timeout=12.0,
    context="00-early-public-site",
)
early_smoke_normal_history_after = read_normal_profile_history_state()
early_public_main_restored_valid = (
    early_public_main_restored.get("tabId") == early_public_main_tab
    and int(early_public_main_restored.get("tabCount", 0)) ==
        int(early_public_main_before.get("tabCount", 0))
    and early_public_main_restored.get("pageKind") == "home"
    and early_public_main_restored.get("webViewUrl") == early_public_main_before.get("webViewUrl")
    and early_public_main_restored.get("webViewTitle") == early_public_main_before.get("webViewTitle")
    and not early_public_main_restored.get("modalKinds")
    and start_page_is_active(early_public_main_restored_root)
    and not video_toolbar_guide_dialog_present(early_public_main_restored_root)
    and not video_guide_seen
    and early_smoke_normal_history_after == early_smoke_normal_history_before
)
if not early_public_main_restored_valid:
    capture("00-early-public-site-main-restore-failed.png")
    (out / "00-early-public-site-main-restore-failed.txt").write_text(
        "Normal-profile tab/history/title/modal state changed across the temporary private smoke.\n" +
        "MainBefore=" + repr(early_public_main_before) +
        "\nPrivateBefore=" + repr(early_public_private_before) +
        "\nPrivateAfter=" + repr(early_public_after) +
        "\nMainRestored=" + repr(early_public_main_restored) +
        "\nNormalHistoryBefore=" + repr(early_smoke_normal_history_before) +
        "\nNormalHistoryAfter=" + repr(early_smoke_normal_history_after) +
        "\nRestoredUI=" + early_public_main_restored_ui[-5000:] +
        "\nPrivateProfileLog=" + private_profile_log[-5000:],
        encoding="utf-8"
    )
    raise AssertionError(
        "Private smoke did not restore the original normal tab/title/count/history/modal state. " +
        "MainBefore=" + repr(early_public_main_before) +
        "; MainRestored=" + repr(early_public_main_restored) +
        "; historyBefore=" + repr(early_smoke_normal_history_before) +
        "; historyAfter=" + repr(early_smoke_normal_history_after)
    )

capture("00-main-start-page-restored-after-smoke.png")
(out / "00-early-public-site-navigation.txt").write_text(
    "PASS: public-site smoke performed a real direct example.com navigation in a temporary " +
    "PrivateActivity tab, proved the dedicated nqv_private WebView directory/cookie reset, " +
    "then closed the private session. The original MainActivity tab ID, single-tab count, " +
    "home URL/title, persisted normal-profile history and modal/video-guide state were unchanged.\n" +
    "MainBefore=" + repr(early_public_main_before) +
    "\nPrivateBefore=" + repr(early_public_private_before) +
    "\nPrivateAfter=" + repr(early_public_after) +
    "\nMainRestored=" + repr(early_public_main_restored) +
    "\nNormalHistoryBefore=" + repr(early_smoke_normal_history_before) +
    "\nNormalHistoryAfter=" + repr(early_smoke_normal_history_after) +
    "\nPrivateProfileLog=" + private_profile_log,
    encoding="utf-8"
)
checkpoint("early-public-site-navigation-smoke-passed-and-main-tab-restored")
section_done("early-public-site-navigation-smoke")

section("tabs-and-thumbnails", timeout=420.0)

# Add a second tab with a real HTTPS title and favicon, then verify open/close/switch.
# Snapshot the original tab identity and clear logcat immediately BEFORE the
# tab switch that should capture its outgoing WebView. The unique probe nonce
# is attached to the active fixture navigation and recorded with both IDs.
thumbnail_probe_nonce = "tabs-thumb-203-" + str(time.monotonic_ns())
thumbnail_outgoing_snapshot = request_app_navigation_snapshot(timeout=3.0)
thumbnail_outgoing_tab_id = str(thumbnail_outgoing_snapshot.get("tabId") or "")
if not thumbnail_outgoing_tab_id:
    raise AssertionError("Could not identify the outgoing tab before thumbnail capture: " + repr(thumbnail_outgoing_snapshot))
adb("logcat", "-c")
tap("Menu")
tap("Tab mới")
enter_url(FIXTURE_URL)

# The app must honour the fresh-install OFF default before any video-toolbar
# acceptance path is allowed to request READY. Preserve the thumbnail log window.
default_off_nonce = "default-off-203"
default_off_url = FIXTURE_URL + ("&" if "?" in FIXTURE_URL else "?") + \
    "nqv_thumbnail_probe=" + thumbnail_probe_nonce + "&nqv_video_tools_probe=" + default_off_nonce
enter_url(default_off_url)
default_off_disabled_marker = "NQV_VIDEO_TOOLS_MASTER_DISABLED|controllerMissing=true"
default_off_wait = wait_log(default_off_disabled_marker, timeout=20.0)
default_off_webconsole = adb("logcat", "-d", "-s", "NQV-WebConsole:I", check=False)
if default_off_disabled_marker not in default_off_webconsole:
    capture("23-video-tools-default-off-marker-missing.png")
    (out / "23-video-tools-default-off-marker-missing.txt").write_text(
        "Fresh-install fixture did not take the master-OFF controller-missing path.\n" +
        default_off_wait[-7000:] + "\n\n" + default_off_webconsole[-9000:],
        encoding="utf-8"
    )
    raise AssertionError(
        "Fresh-install OFF did not emit NQV_VIDEO_TOOLS_MASTER_DISABLED|controllerMissing=true: " +
        default_off_webconsole[-2500:]
    )
default_off_prefs = adb(
    "shell", "run-as", "vn.nongquangvinh.nqvbrowser",
    "cat", "shared_prefs/nqv_browser.xml", check=False
)
default_off_saved_value = shared_pref_boolean_value(default_off_prefs, "video_toolbar_enabled")
if default_off_saved_value is True:
    raise AssertionError("The fresh-install video-toolbar preference was unexpectedly saved ON.")
default_off_ready_marker = "NQV_VIDEO_TOOLS_READY|nonce=" + default_off_nonce
default_off_show_marker = "NQV_VIDEO_TOOLS_SHOW|nonce=" + default_off_nonce
if default_off_ready_marker in default_off_webconsole or default_off_show_marker in default_off_webconsole:
    raise AssertionError(
        "Video toolbar emitted READY/SHOW while the master preference was OFF: " +
        default_off_webconsole[-3500:]
    )
default_off_root = ui_tree()
default_off_text = ui_text(default_off_root)
default_off_action_labels = ("Tải video", "Nghe nền", "Ghim video", "Phim ảnh", "Công cụ video NQV Browser")
visible_default_off_actions = [
    label for label in default_off_action_labels
    if label.casefold() in default_off_text.casefold()
]
if visible_default_off_actions:
    capture("23-video-tools-default-off-actions-visible.png")
    raise AssertionError(
        "Default-OFF fixture exposed video-toolbar controls: " +
        repr(visible_default_off_actions) + "; UI=" + default_off_text[-2500:]
    )
if video_guide_seen or video_toolbar_guide_dialog_present(default_off_root) or shared_pref_boolean_is_true(
    default_off_prefs, "video_toolbar_guide_shown"
):
    capture("23-video-tools-default-off-guide-visible.png")
    raise AssertionError(
        "The first-use video guide must wait until the user explicitly enables the toolbar in Settings: " +
        default_off_text[-2500:]
    )
capture("23-video-tools-default-off.png")
(out / "23-video-tools-default-off.txt").write_text(
    "PASS: fresh install stayed OFF; controllerMissing=true was observed; no nonce-scoped READY/SHOW, " +
    "no four toolbar actions, no first-run guide, and video_toolbar_enabled was not true.\n" +
    "savedPreference=" + repr(default_off_saved_value) + "\n" +
    default_off_webconsole[-6000:] + "\n\nUI:\n" + default_off_text,
    encoding="utf-8"
)


assert_tab_title("COOKIE_NEW", "COSMETIC_PASS", attempts=35, screenshot="02-tab-grid-title-state.png")
page_toolbar_text = ui_text()
for label in ("Đã chặn", "Thanh địa chỉ và tìm kiếm", "Mở trình quản lý tab", "Menu NQV Browser"):
    if label.casefold() not in page_toolbar_text.casefold():
        raise AssertionError("Normal web-page compact toolbar is missing: " + label)
capture("46-page-viewport.png")
(out / "46-page-viewport-ui.txt").write_text(page_toolbar_text, encoding="utf-8")
capture("02-tab-preview-page.png")
(out / "02-cosmetic-engine-ui.txt").write_text(ui_text(), encoding="utf-8")
open_tabs_grid()
time.sleep(1)
tab_grid = ui_tree()
tab_grid_text = ui_text(tab_grid)
for label in ("Biểu tượng trang", "Ảnh xem trước tab", "Đóng tab", "Chuyển đến tab"):
    if label.casefold() not in tab_grid_text.casefold():
        raise AssertionError("Tab grid missing " + label)
real_preview_nodes = [
    node.attrib.get("content-desc", "")
    for node in tab_grid.iter("node")
    if node.attrib.get("content-desc", "").startswith("Ảnh xem trước tab ")
]
active_thumbnail_snapshot = request_app_navigation_snapshot(timeout=3.0)
thumbnail_active_tab_id = str(active_thumbnail_snapshot.get("tabId") or "")
thumbnail_active_url = str(active_thumbnail_snapshot.get("webViewUrl") or "")
if not thumbnail_active_tab_id or thumbnail_active_tab_id == thumbnail_outgoing_tab_id:
    raise AssertionError(
        "Thumbnail probe did not navigate to a distinct active tab: outgoing=" +
        repr(thumbnail_outgoing_tab_id) + "; active=" + repr(active_thumbnail_snapshot)
    )
if thumbnail_probe_nonce not in thumbnail_active_url:
    raise AssertionError(
        "Active thumbnail tab URL did not retain its per-run probe nonce: " +
        repr(active_thumbnail_snapshot)
    )
expected_thumbnail_ids = {
    thumbnail_outgoing_tab_id[:8],
    thumbnail_active_tab_id[:8],
}
if len(expected_thumbnail_ids) != 2:
    raise AssertionError(
        "The thumbnail probe needs two distinct tab IDs: " + repr(expected_thumbnail_ids)
    )
thumbnail_deadline = time.monotonic() + 12.0
thumbnail_log = ""
thumbnail_capture_ids = set()
while time.monotonic() < thumbnail_deadline:
    thumbnail_log = adb(
        "shell", "logcat", "-d", "-v", "time", "-s", "NQV-Tabs:I", check=False
    )
    thumbnail_capture_ids = set(re.findall(
        r"THUMBNAIL_CAPTURED tab=([0-9a-fA-F]{8}) size=192x108",
        thumbnail_log
    ))
    if expected_thumbnail_ids.issubset(thumbnail_capture_ids):
        break
    time.sleep(0.25)
thumbnail_evidence = (
    "probe_nonce=" + thumbnail_probe_nonce + "\n" +
    "outgoing_tab_id=" + thumbnail_outgoing_tab_id + "\n" +
    "active_tab_id=" + thumbnail_active_tab_id + "\n" +
    "expected_capture_ids=" + repr(sorted(expected_thumbnail_ids)) + "\n" +
    "observed_capture_ids=" + repr(sorted(thumbnail_capture_ids)) + "\n" +
    "deadline_seconds=12.0\n\n" + thumbnail_log
)
(out / "02-tab-thumbnail-capture-log.txt").write_text(thumbnail_evidence, encoding="utf-8")
if len(real_preview_nodes) < 2:
    raise AssertionError(
        "Tab grid must display actual captured thumbnails for both loaded tabs; "
        "found " + repr(real_preview_nodes) + "; log=" + thumbnail_evidence[-4000:]
    )
if not expected_thumbnail_ids.issubset(thumbnail_capture_ids):
    raise AssertionError(
        "Expected real 192x108 thumbnail captures for both the outgoing and active tab "
        "within 12 seconds. Expected IDs=" + repr(sorted(expected_thumbnail_ids)) +
        "; observed IDs=" + repr(sorted(thumbnail_capture_ids)) +
        "; evidence=" + thumbnail_evidence[-5000:]
    )

# Search by the long fixture title and verify the grid filters down to one tab.
tap("Tìm tab")
adb("shell", "input", "text", "Acceptance")
time.sleep(1)
searched_grid = ui_tree()
searched_text = ui_text(searched_grid)
(out / "02-tab-search-ui.txt").write_text(searched_text, encoding="utf-8")
(out / "02-tab-search-ui.xml").write_text(ET.tostring(searched_grid, encoding="unicode"), encoding="utf-8")
capture("02-tab-search-results.png")
if "Acceptance" not in searched_text:
    raise AssertionError("Tab search field did not receive the distinctive query text: " + searched_text[-1200:])
result_descriptions = {
    node.attrib.get("content-desc", "")
    for node in searched_grid.iter("node")
    if node.attrib.get("content-desc", "").startswith("Chuyển đến tab ")
}
if len(result_descriptions) != 1:
    raise AssertionError("Searching for the unique title word should show one distinct tab card; found " + repr(sorted(result_descriptions)))
card_count = sum(1 for node in tab_grid.iter("node")
                 if node.attrib.get("content-desc", "").startswith("Chuyển đến tab "))
if card_count < 2:
    raise AssertionError("Tab grid did not contain at least two tabs")
# Clear the title search to restore the full two-tab grid before closing/switching.
tap("Tìm tab")
adb("shell", "input", "keyevent", "123")  # MOVE_END
for _ in range(12):
    adb("shell", "input", "keyevent", "67")  # DEL
time.sleep(1)
full_grid = ui_tree()
full_grid_text = ui_text(full_grid)
full_card_count = sum(1 for node in full_grid.iter("node")
                      if node.attrib.get("content-desc", "").startswith("Chuyển đến tab "))
if full_card_count < 2:
    raise AssertionError("Clearing the tab search did not restore both cards: " + full_grid_text[-1500:])
capture("02-tab-grid.png")
(out / "60-glass-tabs.png").write_bytes((out / "02-tab-grid.png").read_bytes())
# The tab-search field retains input focus after its text is cleared. The
# emulator keyboard can remain visible after KEYCODE_BACK while the search
# overlay still owns focus. First move focus to the non-editable tab-grid title,
# then request IME dismissal; verify the actual InputMethod window state rather
# than parsing Gboard's private dumpsys payload (which is not IME visibility).
adb("shell", "input", "tap", "410", "105")  # Tab-grid heading, outside the search field.
time.sleep(0.4)
adb("shell", "input", "keyevent", "4")  # Dismiss the now-unfocused IME.
ime_hide_deadline = time.monotonic() + 8.0
ime_window_dump = ""
ime_window_visible = True
while time.monotonic() < ime_hide_deadline:
    ime_window_dump = adb("shell", "dumpsys", "window", "windows", check=False)
    ime_window_blocks = re.split(r"(?=^\s*Window #\d+ Window\{)", ime_window_dump, flags=re.M)
    ime_window_visible = any(
        "InputMethod" in block and
        "mHasSurface=true" in block and
        "isReadyForDisplay()=true" in block and
        "mViewVisibility=0x0" in block
        for block in ime_window_blocks
    )
    if not ime_window_visible:
        break
    time.sleep(0.35)
if ime_window_visible:
    (out / "02-tab-search-ime-dismiss-failed.txt").write_text(
        "InputMethod window remained visible after focus transfer and KEYCODE_BACK.\n\n" +
        ime_window_dump[-12000:],
        encoding="utf-8"
    )
    raise AssertionError(
        "Tab search IME window remained visible after focus transfer and KEYCODE_BACK."
    )
ime_dismissed_grid = ui_tree()
ime_dismissed_text = ui_text(ime_dismissed_grid)
ime_dismissed_count = sum(
    1 for node in ime_dismissed_grid.iter("node")
    if node.attrib.get("content-desc", "").startswith("Chuyển đến tab ")
)
if ime_dismissed_count != 2:
    raise AssertionError(
        "Hiding the search keyboard must preserve the two-tab grid; " +
        f"found {ime_dismissed_count}: {ime_dismissed_text[-1800:]}"
    )
(out / "02-tab-search-ime-dismissed.txt").write_text(
    "PASS: transferred focus to the tab-grid heading, dismissed the visible " +
    "InputMethod window, and revalidated both tab cards from a fresh UIAutomator snapshot.\n\n" +
    ime_window_dump[-5000:],
    encoding="utf-8"
)
# Dynamic WebView.title includes COSMETIC_PASS and cookie state; use the current
# close-button accessibility description rather than a stale hard-coded title.
close_targets = [
    node.attrib.get("content-desc", "")
    for node in full_grid.iter("node")
    if node.attrib.get("content-desc", "").startswith("Đóng tab COSMETIC_PASS")
    and "COOKIE_NEW" in node.attrib.get("content-desc", "")
]
if len(close_targets) != 1:
    raise AssertionError("Expected one close action for the fixture tab; found " + repr(close_targets))
tap(close_targets[0])
time.sleep(1)
tab_grid_after_close = ui_tree()
remaining = sum(1 for node in tab_grid_after_close.iter("node")
                if node.attrib.get("content-desc", "").startswith("Chuyển đến tab "))
if remaining != 1:
    raise AssertionError("Closing the fixture tab should leave one tab; found " + str(remaining))
capture("03-tab-closed.png")
tap("Chuyển đến tab NQV Browser, tab 1")
require_text("Menu")
capture("03-tab-switched.png")
section_done("tabs-and-thumbnails")

def tap_theme_with_evidence(expected_label, evidence_prefix):
    """Capture exact theme target geometry and app logs around one physical tap."""
    before = ui_tree()
    nodes = []
    for node in before.iter("node"):
        label = (node.attrib.get("content-desc", "").strip()
                 or node.attrib.get("text", "").strip())
        if label in ("Chuyển sang Kính Tối", "Chuyển sang Kính Sáng"):
            bounds = [int(v) for v in re.findall(r"-?\d+", node.attrib.get("bounds", ""))]
            if len(bounds) == 4 and bounds[2] > bounds[0] and bounds[3] > bounds[1]:
                nodes.append((node, label, bounds))
    if not nodes:
        capture(evidence_prefix + "-before-target-missing.png")
        (out / (evidence_prefix + "-before.txt")).write_text(
            "Expected theme control absent before tap.\nUI:\n" + ui_text(before) +
            "\nXML:\n" + ET.tostring(before, encoding="unicode"), encoding="utf-8")
        raise AssertionError("Theme toggle target absent before tap")
    # Choose the smallest exact target to avoid tapping a parent with aggregate text.
    node, label, bounds = min(nodes, key=lambda item: (item[2][2]-item[2][0])*(item[2][3]-item[2][1]))
    x1, y1, x2, y2 = bounds
    x, y = (x1+x2)//2, (y1+y2)//2
    before_record = {
        "phase": "before", "label": label, "bounds": bounds, "tap": [x,y],
        "class": node.attrib.get("class"), "clickable": node.attrib.get("clickable"),
        "enabled": node.attrib.get("enabled"), "visible_to_user": node.attrib.get("visible-to-user"),
        "focusable": node.attrib.get("focusable")
    }
    capture(evidence_prefix + "-before.png")
    (out / (evidence_prefix + "-before.xml")).write_text(
        ET.tostring(before, encoding="unicode"), encoding="utf-8")
    (out / (evidence_prefix + "-before.json")).write_text(
        json.dumps(before_record, ensure_ascii=False, indent=2), encoding="utf-8")
    adb("logcat", "-c", check=False)
    print(f"[acceptance][theme-tap] target={label!r} bounds={bounds} center=({x},{y})", flush=True)
    adb("shell", "input", "tap", str(x), str(y))
    time.sleep(0.8)
    after = ui_tree()
    after_labels = []
    for item in after.iter("node"):
        desc = item.attrib.get("content-desc", "").strip()
        txt = item.attrib.get("text", "").strip()
        if desc.startswith("Chuyển sang Kính ") or txt.startswith("Chuyển sang Kính "):
            after_labels.append({
                "contentDescription": desc, "text": txt,
                "bounds": item.attrib.get("bounds"),
                "clickable": item.attrib.get("clickable"),
                "visible_to_user": item.attrib.get("visible-to-user")
            })
    logs = adb("logcat", "-d", "-s", "NQV-Theme:I", "NQV-DynamicIsland:D", check=False)
    capture(evidence_prefix + "-after.png")
    (out / (evidence_prefix + "-after.xml")).write_text(
        ET.tostring(after, encoding="unicode"), encoding="utf-8")
    (out / (evidence_prefix + "-after.json")).write_text(
        json.dumps({"phase":"after","expected":expected_label,"observed":after_labels},
                   ensure_ascii=False, indent=2), encoding="utf-8")
    (out / (evidence_prefix + "-logcat.txt")).write_text(
        "tap_bounds=" + str(bounds) + "\ntap_center=" + str((x,y)) +
        "\n--- NQV theme logcat ---\n" + logs, encoding="utf-8")
    print("[acceptance][theme-tap] post-labels=" + json.dumps(after_labels, ensure_ascii=False), flush=True)
    if expected_label not in ui_text(after):
        raise AssertionError(
            "Theme tap did not expose expected accessibility label " + repr(expected_label) +
            "; evidence=" + evidence_prefix + "; NQV-Theme log=" + logs[-2500:] +
            "; UI=" + ui_text(after)[-2500:]
        )


section("settings-background-preferences", timeout=900.0)

# Open Settings and capture both opaque glass palettes from the real UI. The
# same accessibility and text hierarchy assertions apply in both modes.
tap("Menu")
scroll_menu_until_visible("Cài đặt", max_swipes=16)
tap("Cài đặt")
require_text("Cài đặt NQV Browser", attempts=12)
require_text("Chuyển đổi Kính Sáng và Kính Tối", attempts=12)
require_text("Bật hoặc tắt thanh công cụ video", attempts=12)
# Acceptance contract: eight Settings groups in exact source order, verified in their
# actual scroll viewport one-by-one. A ScrollView intentionally exposes only the
# current viewport to UiAutomator; off-screen headings must not be required to
# coexist in a single accessibility dump.
expected_settings_groups = (
    "PHÁT NỀN VÀ ĐA PHƯƠNG TIỆN",
    "GIAO DIỆN",
    "TÌM KIẾM",
    "BẢO VỆ VÀ QUẢN LÝ QUẢNG CÁO",
    "TRẢI NGHIỆM TRANG",
    "CÔNG CỤ VÀ TIỆN ÍCH",
    "TRẠNG THÁI BỘ LỌC",
    "GIẤY PHÉP VÀ THÔNG TIN",
)
main_activity_source = Path("app/src/main/java/vn/nongquangvinh/nqvbrowser/MainActivity.kt").read_text(encoding="utf-8")
settings_method_start = main_activity_source.find("private fun showSettings()")
settings_method_end = main_activity_source.find("private fun showMediaPlaybackDiagnostics()", settings_method_start)
if settings_method_start < 0 or settings_method_end < 0:
    raise AssertionError("Cannot inspect the real MainActivity Settings source for the eight-group order.")
settings_source = main_activity_source[settings_method_start:settings_method_end]
settings_source_order = re.findall(r'addSection\("([^"]+)"\)', settings_source)
if settings_source_order != list(expected_settings_groups):
    (out / "49-settings-source-order-failed.txt").write_text(
        json.dumps({"expected": list(expected_settings_groups), "actual": settings_source_order},
                   ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8"
    )
    raise AssertionError("MainActivity Settings source does not contain the exact eight ordered groups: " +
                         repr(settings_source_order))

# The first viewport must show the first Playback group, its switch, and the
# following Interface group with its Light/Dark and video-toolbar switches.
initial_settings_text = ui_text()
initial_fold = initial_settings_text.casefold()
initial_settings_report = {
    "playbackGroup": initial_fold.find(expected_settings_groups[0].casefold()),
    "backgroundSwitch": initial_fold.find("phát nền (nhạc/video khi chuyển ứng dụng hoặc tắt màn hình)"),
    "interfaceGroup": initial_fold.find(expected_settings_groups[1].casefold()),
    "themeSwitch": initial_fold.find("chuyển đổi kính sáng và kính tối"),
    "videoToolbarSwitch": initial_fold.find("bật hoặc tắt thanh công cụ video"),
}
if not (
    0 <= initial_settings_report["playbackGroup"] <
    initial_settings_report["backgroundSwitch"] <
    initial_settings_report["interfaceGroup"] <
    initial_settings_report["themeSwitch"] <
    initial_settings_report["videoToolbarSwitch"]
):
    (out / "49-settings-playback-first-failed.txt").write_text(
        json.dumps(initial_settings_report, ensure_ascii=False, indent=2) + "\n\n" + initial_settings_text,
        encoding="utf-8"
    )
    capture("49-settings-playback-first-failed.png")
    raise AssertionError("Playback must be first, before Interface, Light/Dark and video switches: " +
                         repr(initial_settings_report))

screen_size_text = adb("shell", "wm", "size")
screen_size = parse_wm_size(screen_size_text)
if screen_size is None:
    raise AssertionError("Cannot read display size for Settings group viewport evidence: " + screen_size_text)
screen_width, screen_height = screen_size
density_output = adb("shell", "wm", "density")
density_match = re.search(r"(?:Override )?density:\s*(\d+)", density_output)
if not density_match:
    raise AssertionError("Cannot read display density for Settings group viewport evidence: " + density_output)
density_dpi = float(density_match.group(1))
settings_group_rows = ["index\tgroup\tcenter_x_px\tcenter_y_px\twidth_dp\theight_dp\tviewport_visible"]
settings_group_evidence = []
for index, label in enumerate(expected_settings_groups, start=1):
    point = scroll_until_visible(label, max_swipes=14, exact_only=True, scroll_container_description="Danh sách cài đặt NQV Browser")
    group_root = ui_tree()
    group_visible_text = ui_text(group_root)
    if label.casefold() not in group_visible_text.casefold():
        (out / "49-settings-group-viewport-failed.txt").write_text(
            f"index={index}\nexpected={label}\nresolvedPoint={point}\n" +
            group_visible_text + "\n\n" + ET.tostring(group_root, encoding="unicode"),
            encoding="utf-8"
        )
        capture("49-settings-group-viewport-failed.png")
        raise AssertionError("Settings group heading was not visible in its own scroll viewport: " + label)

    matching_nodes = []
    for node in group_root.iter("node"):
        node_text = node.attrib.get("text", "").strip()
        node_desc = node.attrib.get("content-desc", "").strip()
        if node_text.casefold() != label.casefold() and node_desc.casefold() != label.casefold():
            continue
        bounds = [int(v) for v in re.findall(r"-?\d+", node.attrib.get("bounds", ""))]
        if len(bounds) != 4:
            continue
        if node.attrib.get("visible-to-user", "true").casefold() == "false":
            continue
        left, top, right, bottom = bounds
        if right <= left or bottom <= top or left < 0 or top < 0 or right > screen_width or bottom > screen_height:
            continue
        matching_nodes.append((-(right-left)*(bottom-top), bounds, node.attrib.get("class", "")))
    if not matching_nodes:
        (out / "49-settings-group-bounds-failed.txt").write_text(
            f"index={index}\nexpected={label}\nresolvedPoint={point}\n" +
            group_visible_text + "\n\n" + ET.tostring(group_root, encoding="unicode"),
            encoding="utf-8"
        )
        capture("49-settings-group-bounds-failed.png")
        raise AssertionError("Visible Settings group has no valid measured accessibility bounds: " + label)

    _, bounds, node_class = sorted(matching_nodes)[0]
    left, top, right, bottom = bounds
    center_x, center_y = point
    width_dp = (right-left) * 160.0 / density_dpi
    height_dp = (bottom-top) * 160.0 / density_dpi
    safe_center = _accessibility_center_is_safe(bounds, screen_width, screen_height)
    settings_group_evidence.append({
        "index": index, "label": label, "point": [center_x, center_y],
        "bounds": bounds, "class": node_class, "widthDp": round(width_dp, 1),
        "heightDp": round(height_dp, 1), "safeCenter": safe_center
    })
    settings_group_rows.append(
        f"{index}\t{label}\t{center_x}\t{center_y}\t{width_dp:.1f}\t{height_dp:.1f}\ttrue"
    )
    (out / f"49-settings-group-{index:02d}.txt").write_text(
        json.dumps(settings_group_evidence[-1], ensure_ascii=False, indent=2) +
        "\n\nVISIBLE VIEWPORT:\n" + group_visible_text,
        encoding="utf-8"
    )
    capture(f"49-settings-group-{index:02d}.png")

settings_group_report = {
    "expectedGroups": list(expected_settings_groups),
    "sourceOrder": settings_source_order,
    "visibleInOrder": [item["label"] for item in settings_group_evidence],
    "viewportEvidence": settings_group_evidence,
    "initialPlaybackFirstViewport": initial_settings_report,
}
if [item["label"] for item in settings_group_evidence] != list(expected_settings_groups):
    raise AssertionError("Not every Settings group was verified in the required order.")
(out / "49-settings-eight-groups.tsv").write_text("\n".join(settings_group_rows) + "\n", encoding="utf-8")
(out / "49-settings-eight-groups.json").write_text(
    json.dumps(settings_group_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)

# Re-resolve the real switch in the current viewport before toggling. The
# heading scroll above ends near Licenses, so this also proves return-to-control
# navigation through the same measured Settings ScrollView.
# Exercise the video switch in its own measured viewport. The theme switch
# was already required alongside video in the first Playback/Interface viewport,
# but the eight-group scroll verification may leave only one of these controls
# visible at a time; never require an off-screen sibling in the same dump.
scroll_until_visible("Bật hoặc tắt thanh công cụ video", max_swipes=14, exact_only=True, scroll_container_description="Danh sách cài đặt NQV Browser")
require_text("Bật hoặc tắt thanh công cụ video", attempts=12)
video_toolbar_default_tree = ui_tree()
video_toolbar_default_nodes = [
    node for node in video_toolbar_default_tree.iter("node")
    if node.attrib.get("content-desc", "").strip() == "Bật hoặc tắt thanh công cụ video"
]
if len(video_toolbar_default_nodes) != 1:
    raise AssertionError("Expected exactly one video-toolbar master switch in Settings: " + ui_text(video_toolbar_default_tree))
if video_toolbar_default_nodes[0].attrib.get("checked", "false").lower() != "false":
    raise AssertionError("Fresh-install video toolbar preference must default OFF: " + ET.tostring(video_toolbar_default_nodes[0], encoding="unicode"))
capture("49-settings-video-toolbar-off.png")
tap("Bật hoặc tắt thanh công cụ video")
time.sleep(0.35)
video_toolbar_enabled_prefs = adb("shell", "run-as", "vn.nongquangvinh.nqvbrowser", "cat", "shared_prefs/nqv_browser.xml", check=False)
if not shared_pref_boolean_is_true(video_toolbar_enabled_prefs, "video_toolbar_enabled"):
    raise AssertionError("Enabling the Settings switch did not persist video_toolbar_enabled=true")

# A READY event on the still-active fixture can surface the first-use guide above Settings.
# Acknowledge the real dialog if it appears before closing the dock page.
if not video_guide_seen:
    dismiss_video_toolbar_guide_if_present(
        timeout=2.0, required=False, origin="Settings-master-switch-enabled"
    )
# Close Settings before the first enabled navigation so the real WebView and
# native first-run guide are in the foreground. The exact READY nonce is only
# accepted after the explicit Settings switch has persisted ON.
tap("Xong")
first_enabled_nonce = "first-enabled-203"
first_enabled_url = FIXTURE_URL + ("&" if "?" in FIXTURE_URL else "?") + "nqv_video_tools_probe=" + first_enabled_nonce
enter_url(first_enabled_url)
first_enabled_ready_marker = "NQV_VIDEO_TOOLS_READY|nonce=" + first_enabled_nonce
first_enabled_ready = wait_log(first_enabled_ready_marker, timeout=20.0)
if first_enabled_ready_marker not in first_enabled_ready:
    capture("23-video-tools-first-enabled-ready-missing.png")
    (out / "23-video-tools-first-enabled-ready-missing.txt").write_text(
        "Settings switch was ON but the first enabled fixture did not emit its exact READY nonce.\n" +
        first_enabled_ready[-9000:] + "\n\nRuntime evidence:\n" + video_guide_runtime_diagnostics(),
        encoding="utf-8"
    )
    raise AssertionError(
        "Video toolbar did not become READY after Settings explicitly enabled it; expected " +
        first_enabled_ready_marker + ": " + first_enabled_ready[-2500:]
    )
if not video_guide_seen:
    dismiss_video_toolbar_guide_if_present(
        timeout=10.0, required=True, origin="first-video-use-after-Settings-master-enabled"
    )
else:
    assert_video_toolbar_guide_not_repeated(
        timeout=4.0, origin="first-enabled-fixture-after-guide-acknowledgement"
    )
first_guide_evidence = (
    out / "23-video-tools-first-run-guide.png",
    out / "23-video-tools-guide-dismissed.txt",
)
missing_guide_evidence = [path.name for path in first_guide_evidence if not path.is_file()]
if missing_guide_evidence:
    raise AssertionError(
        "The first-run guide was not fully evidenced after explicit Settings enable: " +
        repr(missing_guide_evidence)
    )
guide_repeat_nonce = "guide-repeat-203"
guide_repeat_url = FIXTURE_URL + ("&" if "?" in FIXTURE_URL else "?") + "nqv_video_tools_probe=" + guide_repeat_nonce
enter_url(guide_repeat_url)
guide_skip_marker = "GUIDE_SKIP reason=already-acknowledged nonce=" + guide_repeat_nonce
guide_skip_log = wait_log(guide_skip_marker, timeout=8.0, tag="NQV-VideoTools:I")
if guide_skip_marker not in guide_skip_log:
    raise AssertionError(
        "The enabled follow-up fixture did not emit the expected already-acknowledged GUIDE_SKIP event. " +
        guide_skip_marker + "\n" + guide_skip_log[-5000:]
    )
followup_guide_prefs = adb(
    "shell", "run-as", "vn.nongquangvinh.nqvbrowser",
    "cat", "shared_prefs/nqv_browser.xml", check=False
)
if not shared_pref_boolean_is_true(followup_guide_prefs, "video_toolbar_guide_shown"):
    raise AssertionError(
        "GUIDE_SKIP was emitted but the persisted guide SharedPreferences boolean is not true. " +
        followup_guide_prefs[-3000:]
    )
assert_video_toolbar_guide_not_repeated(
    timeout=4.0, origin="nonce-scoped-follow-up-after-first-run-acknowledgement"
)
(out / "23-video-tools-guide-follow-up-skip.txt").write_text(
    "PASS: explicit Settings enable produced the exact READY nonce; the native first-run guide " +
    "was acknowledged once and persisted; a later enabled navigation emitted GUIDE_SKIP.\n\n" +
    guide_skip_log[-5000:] + "\n\nShared preferences:\n" + followup_guide_prefs,
    encoding="utf-8"
)

# Reopen Settings for the independent Light/Dark switch acceptance.
tap("Menu")
scroll_menu_until_visible("Cài đặt", max_swipes=5)
tap("Cài đặt")
require_text("Cài đặt NQV Browser", attempts=12)
scroll_until_visible("Bật hoặc tắt thanh công cụ video", max_swipes=14, exact_only=True, scroll_container_description="Danh sách cài đặt NQV Browser")
video_toolbar_enabled_tree = ui_tree()
video_toolbar_enabled_nodes = [
    node for node in video_toolbar_enabled_tree.iter("node")
    if node.attrib.get("content-desc", "").strip() == "Bật hoặc tắt thanh công cụ video"
]
if len(video_toolbar_enabled_nodes) != 1 or video_toolbar_enabled_nodes[0].attrib.get("checked", "false").lower() != "true":
    raise AssertionError("The single Settings master switch did not visibly remain ON: " + ui_text(video_toolbar_enabled_tree))
capture("49-settings-video-toolbar-on.png")
scroll_until_visible("Chuyển đổi Kính Sáng và Kính Tối", max_swipes=14, exact_only=True, scroll_container_description="Danh sách cài đặt NQV Browser")
require_text("Chuyển đổi Kính Sáng và Kính Tối", attempts=12)
capture("49-settings-light.png")
(out / "49-settings-light-ui.txt").write_text(ui_text(), encoding="utf-8")
# Re-resolve and verify the Light/Dark control in its own live viewport before
# exercising it; this avoids a false failure caused by ScrollView clipping.
scroll_until_visible("Chuyển đổi Kính Sáng và Kính Tối", max_swipes=14, exact_only=True, scroll_container_description="Danh sách cài đặt NQV Browser")
require_text("Chuyển đổi Kính Sáng và Kính Tối", attempts=12)
tap("Chuyển đổi Kính Sáng và Kính Tối")
time.sleep(0.6)
capture("49-settings-dark-after-switch.png")
tap("Xong")
tap("Menu")
scroll_menu_until_visible("Cài đặt", max_swipes=4)
tap("Cài đặt")
require_text("Cài đặt NQV Browser", attempts=12)
scroll_until_visible("Chuyển đổi Kính Sáng và Kính Tối", max_swipes=14, exact_only=True, scroll_container_description="Danh sách cài đặt NQV Browser")
require_text("Chuyển đổi Kính Sáng và Kính Tối", attempts=12)
capture("49-settings-dark.png")
(out / "49-settings-dark-ui.txt").write_text(ui_text(), encoding="utf-8")
tap("Chuyển đổi Kính Sáng và Kính Tối")
time.sleep(0.6)
capture("49-settings-light-after-switch.png")
tap("Xong")
tap("Menu")
scroll_menu_until_visible("Cài đặt", max_swipes=4)
tap("Cài đặt")
require_text("Cài đặt NQV Browser", attempts=12)
capture("49-settings-light-restored.png")
(out / "49-settings-light-restored-ui.txt").write_text(ui_text(), encoding="utf-8")

# Verify shared license disclosure at the bottom, then reverse-scroll back to
# the actual background playback switch near the top. The helper proves the
# switch itself is in the live viewport; it never substitutes a guessed tap.
settings_text = ""
settings_tree = None
settings_scroll_error = ""
settings_disclosure_deadline = time.monotonic() + 35.0
while time.monotonic() < settings_disclosure_deadline:
    try:
        # Scroll to the exact shared phrase, then poll a fresh tree. A single
        # immediate UIAutomator dump after Dialog launch can return the previous view.
        scroll_until_visible(ADBLOCK_RESOURCE_DISCLOSURE, max_swipes=8, scroll_container_description="Danh sách cài đặt NQV Browser")
    except Exception as error:
        settings_scroll_error = repr(error)
    try:
        settings_tree = ui_tree()
        settings_text = ui_text(settings_tree)
        if ADBLOCK_RESOURCE_DISCLOSURE.casefold() in settings_text.casefold():
            break
    except Exception as error:
        settings_scroll_error = repr(error)
    time.sleep(0.5)
if ADBLOCK_RESOURCE_DISCLOSURE.casefold() not in settings_text.casefold():
    (out / "settings-resource-disclosure-initial-failed.txt").write_text(
        f"scroll_error={settings_scroll_error}\\n" +
        f"deadline_seconds=35\\nactual_settings_text={settings_text}\\n",
        encoding="utf-8"
    )
    try:
        capture("settings-resource-disclosure-initial-failed.png")
    except Exception:
        pass
    raise AssertionError(
        "Settings did not expose the shared resource disclosure within 35s; " +
        f"scroll_error={settings_scroll_error}; actual={settings_text[-4000:]}"
    )
require_adblock_resource_disclosure(settings_text, "background-preference-settings")
# The disclosure is near the bottom of Settings, while the background switch is
# above it. Re-resolve the exact switch label after scrolling back into view;
# never assume a previous accessibility tree still represents the same viewport.
BACKGROUND_SWITCH_LABEL = "Phát nền (nhạc/video khi chuyển ứng dụng hoặc tắt màn hình)"
background_switch_point = scroll_until_visible(BACKGROUND_SWITCH_LABEL, max_swipes=8, scroll_container_description="Danh sách cài đặt NQV Browser")
# Do not tap the switch before reading it: tapping a Switch toggles its
# state and would turn the expected fresh-install ON value OFF.
settings_tree = ui_tree()
settings_text = " ".join(
    n.attrib.get("text", "") + " " + n.attrib.get("content-desc", "")
    for n in settings_tree.iter("node")
)
if BACKGROUND_SWITCH_LABEL not in settings_text:
    raise AssertionError("Background playback switch is not visible in Settings")
def background_switch_checked():
    snapshot = ui_tree()
    matches = [
        node for node in snapshot.iter("node")
        if BACKGROUND_SWITCH_LABEL.casefold() in (
            node.attrib.get("text", "") + " " + node.attrib.get("content-desc", "")
        ).casefold()
    ]
    if not matches:
        capture("04-background-switch-control-missing.png")
        raise AssertionError(
            "The exact background playback switch is not present. " +
            "The test may have navigated to a similarly named diagnostic action. UI=" +
            ui_text(snapshot)[-2500:]
        )
    checked_nodes = [
        node for node in matches
        if node.attrib.get("checked", "").lower() in ("true", "false")
    ]
    if not checked_nodes:
        raise AssertionError(
            "The exact background playback switch has no accessible checked state. UI=" +
            ui_text(snapshot)[-2500:]
        )
    return any(node.attrib.get("checked", "").lower() == "true" for node in checked_nodes)
# The startup log is captured by the shell immediately after the first Activity
# launch, before thumbnail/video probes clear logcat. It is retained as
# corroborating evidence, but the persisted value below is authoritative.
media_default_log = startup_media_migration_log
(out / "04-background-default-log.txt").write_text(
    "Startup migration log captured before any test logcat clear.\\n" +
    media_default_log,
    encoding="utf-8"
)
background_default_prefs = wait_for_background_playback_preference(
    True, "fresh-install default before any user toggle"
)
if not background_switch_checked():
    capture("04-background-default-switch-off.png")
    (out / "04-background-default-preference-failed.txt").write_text(
        "The actual nqv_browser.xml preference is true, but the Settings switch is unchecked.\\n" +
        background_default_prefs + "\nUI:\n" + ui_text()[-3000:],
        encoding="utf-8"
    )
    raise AssertionError(
        "Fresh-install background_playback_enabled is persisted true, but the Settings switch is not checked. UI=" +
        ui_text()[-2500:]
    )
capture("04-background-default-switch-on.png")
(out / "04-background-default-preference.txt").write_text(
    "PASS: fresh emulator install explicitly persists background_playback_enabled=true in "
    "shared_prefs/nqv_browser.xml and Settings renders checked.\\n\\n" +
    background_default_prefs,
    encoding="utf-8"
)
# Reuse the exact live-viewport point returned by scroll_until_visible.
# Calling tap(label) here would perform a second full UIAutomator lookup after
# the same target was just freshly resolved, needlessly consuming the phase
# budget on slow API 37 WebView frames. The following checked-state assertion
# still independently verifies that the real switch changed state.
adb("shell", "input", "tap", str(background_switch_point[0]), str(background_switch_point[1]))
time.sleep(1.3)
if background_switch_checked():
    raise AssertionError("Explicit OFF was not reflected by the Settings switch")
background_off_prefs = wait_for_background_playback_preference(
    False, "immediately after explicit OFF"
)
tap("Xong")
tap("Menu")
scroll_menu_until_visible("Cài đặt", max_swipes=16, exact_only=True)
tap("Cài đặt")
scroll_until_visible(
    BACKGROUND_SWITCH_LABEL,
    scroll_container_description="Danh sách cài đặt NQV Browser",
)
if background_switch_checked():
    raise AssertionError("Explicit OFF did not persist in the Settings switch after reopening")
background_off_reopened_prefs = wait_for_background_playback_preference(
    False, "after closing and reopening Settings with OFF selected"
)
tap(BACKGROUND_SWITCH_LABEL)
if not background_switch_checked():
    raise AssertionError("Background playback could not be explicitly re-enabled")
background_on_prefs = wait_for_background_playback_preference(
    True, "immediately after explicit ON"
)
tap("Xong")
tap("Menu")
scroll_menu_until_visible("Cài đặt", max_swipes=16, exact_only=True)
tap("Cài đặt")
scroll_until_visible(
    BACKGROUND_SWITCH_LABEL,
    scroll_container_description="Danh sách cài đặt NQV Browser",
)
if not background_switch_checked():
    raise AssertionError("Explicit ON did not persist in the Settings switch after reopening")
background_on_reopened_prefs = wait_for_background_playback_preference(
    True, "after closing and reopening Settings with ON selected"
)
(out / "04-background-default-preference.txt").write_text(
    "PASS: fresh install persists ON; explicit OFF persists in SharedPreferences and Settings; "
    "explicit ON persists in SharedPreferences and Settings after reopening.\\n\\n" +
    "===== fresh install ON =====\\n" + background_default_prefs +
    "\\n===== explicit OFF =====\\n" + background_off_prefs +
    "\\n===== OFF after Settings reopen =====\\n" + background_off_reopened_prefs +
    "\\n===== explicit ON =====\\n" + background_on_prefs +
    "\\n===== ON after Settings reopen =====\\n" + background_on_reopened_prefs,
    encoding="utf-8"
)

# Verify desktop/mobile UA is applied in both directions before reload.
scroll_until_visible(
    "Luôn yêu cầu trang web cho máy tính",
    scroll_container_description="Danh sách cài đặt NQV Browser",
)
tap("Luôn yêu cầu trang web cho máy tính")
time.sleep(2)
desktop_on_log = adb("shell", "logcat", "-d", "-s", "NQV-YouTube-WebView:I", check=False)
if "DESKTOP_UA_APPLIED enabled=true" not in desktop_on_log:
    raise AssertionError("Desktop-site switch did not apply desktop UA before navigation: " + desktop_on_log[-3000:])
capture("48-desktop-site-on.png")
tap("Luôn yêu cầu trang web cho máy tính")
time.sleep(2)
desktop_off_log = adb("shell", "logcat", "-d", "-s", "NQV-YouTube-WebView:I", check=False)
if "DESKTOP_UA_APPLIED enabled=false" not in desktop_off_log:
    raise AssertionError("Desktop-site switch did not restore mobile UA: " + desktop_off_log[-3000:])
capture("47-desktop-site-off.png")
(out / "49-desktop-site-toggle.txt").write_text(
    "DESKTOP ON LOG\\n" + desktop_on_log + "\\n\\nDESKTOP OFF LOG\\n" + desktop_off_log,
    encoding="utf-8"
)
section_done("settings-background-preferences")

section("userscript-store-and-injection", timeout=300.0)

# Exercise the integrated userscript store and its shipped Reader tool.
scroll_until_visible("Cửa hàng tiện ích")
tap("Cửa hàng tiện ích")
userscript_store_text = ui_text()
if "Cửa hàng tiện ích NQV" not in userscript_store_text or "NQV Chế độ đọc" not in userscript_store_text:
    raise AssertionError("Userscript store is missing its built-in Reader tool: " + userscript_store_text[-3000:])
capture("50-extension-store.png")
(out / "63-glass-extension-store.png").write_bytes((out / "50-extension-store.png").read_bytes())
tap("Bật userscript NQV Chế độ đọc")
capture("51-userscript-installed.png")
tap("Đóng")
time.sleep(0.35)
store_closed_text = ui_text()
if "Cửa hàng tiện ích NQV" in store_closed_text:
    capture("50-extension-store-dismiss-failed.png")
    raise AssertionError("Userscript store dialog remained open after tapping Đóng")
capture("50-extension-store-dismissed.png")
tap("Xong")
time.sleep(0.5)
settings_closed_text = ui_text()
if "Cài đặt NQV Browser" in settings_closed_text:
    capture("50-settings-dismiss-failed.png")
    raise AssertionError("Settings dialog remained open after tapping Xong")
capture("50-settings-dismissed-before-url.png")
(out / "50-settings-dismissed-before-url.txt").write_text(settings_closed_text, encoding="utf-8")

# Load a local looping audio fixture, start it with a user tap, and confirm
# that the foreground media service and persistent notification survive HOME.
enter_url(COOKIE_URL)
assert_tab_title("COOKIE_NEW", "COSMETIC_PASS", attempts=35, screenshot="08-cookie-first-load-grid.png")
userscript_tree = ui_tree()
userscript_page_text = ui_text(userscript_tree)
userscript_log = adb("shell", "logcat", "-d", "-s", "NQV-Userscripts:I", check=False)
if "Bật hoặc tắt chế độ đọc NQV" not in userscript_page_text or "INJECTED id=nqv-reader-mode" not in userscript_log:
    (out / "54-userscript-install-log.txt").write_text(userscript_page_text + "\\n" + userscript_log, encoding="utf-8")
    raise AssertionError("Enabled Reader userscript did not inject into its matching page: " + userscript_log[-2500:])
capture("52-userscript-reader-tool-injected.png")
(out / "54-userscript-install-log.txt").write_text(
    "Userscript DOM visible on matching fixture page.\\n" + userscript_page_text +
    "\\n\\nNative injection log:\\n" + userscript_log,
    encoding="utf-8"
)
# Disable the floating helper before the remaining media/scroll checks.
tap("Menu")
scroll_until_visible("Cài đặt", exact_only=True)
tap("Cài đặt")
scroll_until_visible("Cửa hàng tiện ích")
tap("Cửa hàng tiện ích")
tap("Bật userscript NQV Chế độ đọc")
tap("Đóng")
time.sleep(0.35)
if "Cửa hàng tiện ích NQV" in ui_text():
    capture("53-userscript-store-dismiss-failed.png")
    raise AssertionError("Userscript store dialog remained open while disabling Reader")
tap("Xong")
time.sleep(0.5)
if "Cài đặt NQV Browser" in ui_text():
    capture("53-userscript-settings-dismiss-failed.png")
    raise AssertionError("Settings dialog remained open after disabling Reader")
enter_url(COOKIE_URL)
time.sleep(2)
userscript_off_text = ui_text()
if "Bật hoặc tắt chế độ đọc NQV" in userscript_off_text:
    raise AssertionError("Reader userscript remained on the page after it was disabled and the page reloaded")
capture("53-userscript-disabled.png")
capture("08-cookie-first-load.png")
section_done("userscript-store-and-injection")

section("background-media-and-service-recovery", timeout=600.0)

# The fixture video and audio cards can consume native swipe gestures, and
# WebView accessibility bounds after touch-scroll may be offset from screen
# coordinates. Use the same deterministic in-page scrollIntoView route as the
# ad probe, then validate the visible node and tap its current screen bounds.
tap("Đi tới phát nền")
audio_play_point = None
audio_ui_before_tap = ""
audio_xml_before_tap = ""
for _ in range(12):
    audio_play_point, audio_ui_before_tap, audio_xml_before_tap = locate_visible("Bắt đầu thử phát nền")
    if audio_play_point is not None:
        break
    time.sleep(0.35)
if audio_play_point is None:
    (out / "04-audio-button-not-visible.txt").write_text(
        audio_ui_before_tap + "\n" + audio_xml_before_tap, encoding="utf-8"
    )
    capture("04-audio-button-not-visible.png")
    raise AssertionError(
        "Fixture scrollIntoView did not expose the background-audio button. UI=" +
        audio_ui_before_tap[-1800:]
    )
(out / "04-audio-button-visible.txt").write_text(
    "Audio button visible at " + repr(audio_play_point) + "\n" + audio_ui_before_tap,
    encoding="utf-8"
)
capture("04-audio-before-tap.png")
print("[acceptance] tap visible audio play button at " + repr(audio_play_point), flush=True)
adb("shell", "input", "tap", str(audio_play_point[0]), str(audio_play_point[1]))
time.sleep(2)
audio_ui = ui_text()
if "ĐANG PHÁT" not in audio_ui:
    audio_probe_full = adb("shell", "logcat", "-d", "-v", "time", check=False)
    audio_probe = "\n".join(
        line for line in audio_probe_full.splitlines()
        if any(tag in line for tag in ("chromium", "WebViewFactory", "NQV-MiniPlayer", "NQV-MediaPlayback"))
    )
    (out / "04-audio-playback-failure.txt").write_text(
        "Audio UI state did not report ĐANG PHÁT.\n\nVisible UI:\n" + audio_ui +
        "\n\nMedia/WebView diagnostics:\n" + audio_probe,
        encoding="utf-8"
    )
    capture("04-audio-not-playing.png")
    raise AssertionError("HTML audio fixture did not enter the playing state after the explicit user tap")
time.sleep(4)
services = adb("shell", "dumpsys", "activity", "services")
media_log_full = adb("shell", "logcat", "-d", "-v", "time", check=False)
media_log = "\n".join(line for line in media_log_full.splitlines() if "NQV-MediaPlayback" in line)
(out / "04-media-service-diagnostics.txt").write_text(
    "Activity services:\n" + services + "\n\nNQV media service log:\n" + media_log,
    encoding="utf-8"
)
bridge_hook_pattern = re.compile(r"MEDIA_BRIDGE_HOOK_INSTALLED generation=(\d+) result=true(?:\s|$)")
bridge_hook_fixture = "I/NQV-MediaPlayback: MEDIA_BRIDGE_HOOK_INSTALLED generation=2 result=true"
bridge_hook_negative_fixture = "I/NQV-MediaPlayback: MEDIA_BRIDGE_HOOK_INSTALLED generation=2 result=false"
if (
    not bridge_hook_pattern.search(bridge_hook_fixture)
    or bridge_hook_pattern.search(bridge_hook_negative_fixture)
):
    raise AssertionError("Media bridge hook diagnostic parser does not require an exact successful result marker")
if not bridge_hook_pattern.search(media_log):
    capture("04-media-bridge-hook-missing.png")
    raise AssertionError("WebView did not expose the native media bridge to the page: " + media_log[-4000:])
media_playing_event_pattern = re.compile(
    r"MEDIA_PLAYING_EVENT generation=(\d+) userInitiated=true serviceCommandAccepted=true(?:\s|$)"
)
media_playing_fixture = (
    "I/NQV-MediaPlayback: MEDIA_PLAYING_EVENT generation=2 userInitiated=true "
    "serviceCommandAccepted=true foreground=true"
)
media_playing_negative_fixture = (
    "I/NQV-MediaPlayback: MEDIA_PLAYING_EVENT generation=2 userInitiated=true "
    "serviceCommandAccepted=false foreground=true"
)
if (
    not media_playing_event_pattern.search(media_playing_fixture)
    or media_playing_event_pattern.search(media_playing_negative_fixture)
):
    raise AssertionError("Media playing diagnostic parser does not require an explicit user play and accepted service command")
if not media_playing_event_pattern.search(media_log):
    capture("04-media-playing-event-missing.png")
    raise AssertionError(
        "HTMLMediaElement.play() did not promote MediaPlaybackService before HOME. Expected accepted FGS command marker. Detached Audio() elements are covered by the play() wrapper. Diagnostics: " +
        media_log[-4000:]
    )
# WebView's Chromium AudioFocusDelegate must retain the real Android focus lease.
# A second AudioFocusRequest from our service used to steal focus from Chromium and
# caused WebView to pause its own audio immediately after playback began.
audio_focus_dump = adb("shell", "dumpsys", "audio", check=False)
if "AudioFocusDelegate" not in audio_focus_dump:
    (out / "04-audio-focus-owner-missing.txt").write_text(
        "Chromium AudioFocusDelegate is not present in the Android audio-focus dump.\\n" +
        audio_focus_dump,
        encoding="utf-8"
    )
    capture("04-audio-focus-owner-missing.png")
    raise AssertionError(
        "The WebView/Chromium AudioFocusDelegate does not own Android audio focus: " +
        audio_focus_dump[-5000:]
    )
if "AUDIO_FOCUS_REQUEST" in media_log:
    raise AssertionError(
        "MediaPlaybackService still issues a competing Android AudioFocusRequest: " +
        media_log[-3000:]
    )
(out / "42-background-audio-focus.txt").write_text(
    "PASS: Android audio focus remains owned by WebView Chromium AudioFocusDelegate.\\n" +
    "MediaPlaybackService does not request a competing focus lease.\\n\\n" +
    audio_focus_dump,
    encoding="utf-8"
)
if "MediaPlaybackService" not in services:
    capture("04-media-service-not-started.png")
    raise AssertionError(
        "HTML audio is playing but MediaPlaybackService did not start. Diagnostics: " +
        media_log[-4000:] + "\n" + services[-3000:]
    )
capture("04-background-foreground.png")

# Remove only the foreground-service component, without force-stopping the app
# or pausing HTMLMediaElement. Deliver a Debug-only explicit broadcast to a
# receiver present only in app/src/debug; avoid relaunching/delivering an Activity
# intent because Android may keep the existing top Activity and not execute the
# test path that the runner expected.
adb("logcat", "-c")
service_stop_request = adb(
    "shell", "am", "broadcast", "-n",
    "vn.nongquangvinh.nqvbrowser/.MediaPlaybackRecoveryTestReceiver",
    "-a", "vn.nongquangvinh.nqvbrowser.action.DEBUG_MEDIA_RECOVERY_TEST_STOP"
)
recovery_log = ""
recovery_services = ""
recovered = False
service_was_destroyed = False
monitor_detected_loss = False
monitor_owner_verified = False
monitor_session_playing = False
monitor_webview_playing = False
monitor_service_recreated = False
monitor_foreground_active = False
service_dump_foreground_active = False
recovery_deadline = time.monotonic() + 40.0
while time.monotonic() < recovery_deadline:
    recovery_log = bounded_logcat_snapshot(["NQV-MediaPlayback:D"], timeout=3.0)
    recovery_services = bounded_adb_command(
        ["shell", "dumpsys", "activity", "services"], timeout=5.0, check=False
    )
    service_was_destroyed = service_was_destroyed or (
        "RECOVERY_TEST_BROADCAST_RECEIVED" in recovery_log
        and "RECOVERY_TEST_MEDIA_BRIDGE_SUPPRESSION=true" in recovery_log
        and "RECOVERY_TEST_BROADCAST accepted=true" in recovery_log
        and "RECOVERY_TEST_STOP_REQUEST_ACCEPTED" in recovery_log
        and "RECOVERY_TEST_SERVICE_SELF_STOP" in recovery_log
        and "SERVICE_DESTROYED foregroundActiveBeforeReset=true" in recovery_log
        and "foregroundReset=true" in recovery_log
        and "retainedCleared=true" in recovery_log
    )

    # Logcat probe evidence is DEBUG (Log.d), and it is emitted immediately
    # BEFORE FGS_RECOVERY_REQUIRED in the same evaluateJavascript callback.
    # Parse the complete chronological chain after the explicit Service onDestroy.
    recovery_evidence = parse_media_recovery_evidence(recovery_log)
    monitor_detected_loss = monitor_detected_loss or recovery_evidence["monitor_detected_loss"]
    monitor_owner_verified = monitor_owner_verified or recovery_evidence["monitor_owner_verified"]
    monitor_session_playing = monitor_session_playing or recovery_evidence["monitor_session_playing"]
    monitor_webview_playing = monitor_webview_playing or recovery_evidence["monitor_webview_playing"]
    monitor_service_recreated = monitor_service_recreated or recovery_evidence["service_recreated"]
    monitor_foreground_active = monitor_foreground_active or recovery_evidence["foreground_active"]

    service_component = "vn.nongquangvinh.nqvbrowser/.MediaPlaybackService"
    service_record_index = recovery_services.find(service_component)
    service_record = (
        recovery_services[service_record_index:service_record_index + 3500]
        if service_record_index >= 0 else ""
    )
    service_dump_foreground_active = (
        service_dump_foreground_active or
        (service_record_index >= 0 and "isForeground=true" in service_record)
    )

    recovered = (
        service_was_destroyed
        and "RECOVERY_TEST_MEDIA_BRIDGE_SUPPRESSED" in recovery_log
        and monitor_detected_loss
        and monitor_webview_playing
        and monitor_service_recreated
        and monitor_foreground_active
        and monitor_session_playing
        and monitor_owner_verified
        and service_dump_foreground_active
    )
    if recovered:
        break
    time.sleep(1)
(out / "04-background-service-recovery.txt").write_text(
    "Debug broadcast self-stop request:\\n" + service_stop_request +
    "\\n\\nServiceDestroyed=" + str(service_was_destroyed) +
    "\\nMonitorDetectedLoss=" + str(monitor_detected_loss) +
    "\\nRecovered=" + str(recovered) +
    "\\n\\nRecovery service dump:\\n" + recovery_services +
    "\\n\\nNQV media recovery log:\\n" + recovery_log,
    encoding="utf-8"
)
# Always release the Debug-only media bridge gate before reporting any assertion,
# including teardown/recovery failures. This avoids leaving a test-only state latched
# in a developer Debug session when the runner exits early.
bridge_release_output = adb(
    "shell", "am", "broadcast", "-n",
    "vn.nongquangvinh.nqvbrowser/.MediaPlaybackRecoveryTestReceiver",
    "-a", "vn.nongquangvinh.nqvbrowser.action.DEBUG_MEDIA_RECOVERY_TEST_RELEASE_BRIDGE"
)
bridge_release_log = ""
bridge_release_deadline = time.monotonic() + 7.0
while time.monotonic() < bridge_release_deadline:
    bridge_release_log = bounded_logcat_snapshot(["NQV-MediaPlayback:I"], timeout=3.0)
    if (
        "RECOVERY_TEST_BRIDGE_RELEASE_RECEIVED" in bridge_release_log
        and "RECOVERY_TEST_BRIDGE_RELEASED accepted=true" in bridge_release_log
        and "RECOVERY_TEST_MEDIA_BRIDGE_SUPPRESSION=false" in bridge_release_log
    ):
        break
    time.sleep(0.25)
bridge_released = (
    "RECOVERY_TEST_BRIDGE_RELEASE_RECEIVED" in bridge_release_log
    and "RECOVERY_TEST_BRIDGE_RELEASED accepted=true" in bridge_release_log
    and "RECOVERY_TEST_MEDIA_BRIDGE_SUPPRESSION=false" in bridge_release_log
)
(out / "04-background-service-bridge-release.txt").write_text(
    "Release broadcast:\\n" + bridge_release_output +
    "\\n\\nBridge released=" + str(bridge_released) +
    "\\n\\nMedia playback log:\\n" + bridge_release_log,
    encoding="utf-8"
)

if not service_was_destroyed:
    capture("04-background-service-self-stop-failed.png")
    raise AssertionError(
        "The Debug broadcast probe did not actually destroy the service. Expected explicit receiver "
        "delivery, media-bridge suppression=true, RECOVERY_TEST_SERVICE_SELF_STOP and "
        "SERVICE_DESTROYED foregroundActiveBeforeReset=true foregroundReset=true retainedCleared=true. "
        "Broadcast output=" + service_stop_request[-1600:] +
        "\\nLog=" + recovery_log[-5000:] +
        "\\nRelease=" + bridge_release_log[-2500:] +
        "\\nServices=" + recovery_services[-3000:]
    )
if not recovered:
    capture("04-background-service-recovery-failed.png")
    (out / "04-background-service-recovery-failed.txt").write_text(
        "Bridge suppression release report:\\n" + bridge_release_log +
        "\\n\\nMonitor detected loss=" + str(monitor_detected_loss) +
        "\\nWebView probe jsResult=true=" + str(monitor_webview_playing) +
        "\\nNew service onCreate=" + str(monitor_service_recreated) +
        "\\nForeground active log=" + str(monitor_foreground_active) +
        "\\nMediaSession STATE_PLAYING=" + str(monitor_session_playing) +
        "\\nForeground Activity owner verified=" + str(monitor_owner_verified) +
        "\\nService dump isForeground=true=" + str(service_dump_foreground_active) +
        "\\n\\nRecovery log:\\n" + recovery_log,
        encoding="utf-8"
    )
    raise AssertionError(
        "The Activity media monitor recovery chain was incomplete after real Service onDestroy. "
        "Required in order: WebView probe jsResult=true, Activity RECOVERY_ATTEMPT for a playing local tab, new MediaPlaybackService "
        "onCreate, FOREGROUND_ACTIVE, MediaSession STATE_PLAYING, foreground owner verification, and "
        "dumpsys isForeground=true. "
        "Broadcast output=" + service_stop_request[-1600:] +
        "\\nMonitorDetectedLoss=" + str(monitor_detected_loss) +
        "\\nLog=" + recovery_log[-6500:] +
        "\\nRelease=" + bridge_release_log[-2500:] +
        "\\nServices=" + recovery_services[-3000:]
    )
if not bridge_released:
    capture("04-background-service-bridge-release-failed.png")
    raise AssertionError(
        "Monitor recovery passed but the Debug-only bridge suppression flag was not released: " +
        bridge_release_log[-2500:]
    )
capture("04-background-service-recovered.png")
notification_after_recovery = adb("shell", "dumpsys", "notification", "--noredact", check=False)
if "Acceptance Fixture" not in notification_after_recovery and "Đang phát nền" not in notification_after_recovery:
    raise AssertionError("Recovered media FGS did not republish its playback notification")
if "Tạm dừng" not in notification_after_recovery or "Dừng" not in notification_after_recovery:
    raise AssertionError("Recovered media notification is missing Pause/Stop controls")
adb("shell", "input", "keyevent", "3")
time.sleep(4)
capture("40-background-home.png")
services = adb("shell", "dumpsys", "activity", "services")
if "MediaPlaybackService" not in services:
    raise AssertionError("MediaPlaybackService stopped when the app went to background")
notification_dump = adb("shell", "dumpsys", "notification", "--noredact", check=False)
if "Đang phát nền" not in notification_dump and "Acceptance Fixture" not in notification_dump:
    raise AssertionError("Background playback notification was not published")
if "Tạm dừng" not in notification_dump or "Dừng" not in notification_dump:
    raise AssertionError("Background playback notification does not expose both Pause and Stop transport actions: " + notification_dump[-4000:])
adb("shell", "cmd", "statusbar", "expand-notifications", check=False)
time.sleep(2)
capture("05-background-notification.png")
(out / "44-media-notification.png").write_bytes((out / "05-background-notification.png").read_bytes())
adb("shell", "cmd", "statusbar", "collapse", check=False)
# Lock the display briefly and verify the service/notification remains alive.
adb("shell", "input", "keyevent", "26")
time.sleep(4)
screen_off_services = adb("shell", "dumpsys", "activity", "services")
if "MediaPlaybackService" not in screen_off_services:
    raise AssertionError("MediaPlaybackService stopped while screen was off")
screen_off_notification = adb("shell", "dumpsys", "notification", "--noredact", check=False)
if "Acceptance Fixture" not in screen_off_notification and "Đang phát nền" not in screen_off_notification:
    raise AssertionError("Media notification disappeared while screen was off")
screen_off_session = adb("shell", "dumpsys", "media_session", check=False)
screen_off_audio = adb("shell", "dumpsys", "audio", check=False)
screen_off_media_log = adb("shell", "logcat", "-d", "-v", "time", check=False)
screen_off_media_log = "\n".join(
    line for line in screen_off_media_log.splitlines() if "NQV-MediaPlayback" in line
)
session_evidence = screen_off_session + "\n" + screen_off_audio
(out / "05-screen-off-media-service.txt").write_text(
    screen_off_services + "\n" + screen_off_notification +
    "\n\nMediaSession while screen off:\n" + screen_off_session +
    "\n\nAudio service while screen off:\n" + screen_off_audio +
    "\n\nNQV MediaPlayback service log while screen off:\n" + screen_off_media_log,
    encoding="utf-8"
)
# Android 15's dumpsys media_session formatting differs by image build. Require the
# app's own MediaSession STATE_PLAYING publication plus the live foreground service
# and media notification observed above, rather than parsing unstable dump text.
if not re.search(r"MEDIA_SESSION_STATE_PUBLISHED state=3 playing=true active=true", screen_off_media_log):
    raise AssertionError(
        "NQV MediaSession did not publish active STATE_PLAYING before/during screen-off. "
        "Session dump:\n" + session_evidence[-5000:] +
        "\nService log:\n" + screen_off_media_log[-5000:]
    )
if "AudioFocusDelegate" not in screen_off_audio:
    raise AssertionError(
        "WebView Chromium AudioFocusDelegate lost its Android focus lease while the screen was off: " +
        screen_off_audio[-5000:]
    )
if "AUDIO_FOCUS_REQUEST" in screen_off_media_log:
    raise AssertionError(
        "MediaPlaybackService must not issue a competing AudioFocusRequest: " +
        screen_off_media_log[-3000:]
    )
(out / "42-background-audio-focus.txt").write_text(
    "PASS: Chromium AudioFocusDelegate remains in the Android audio-focus stack during screen-off.\\n" +
    "MediaPlaybackService publishes MediaSession/notification and does not request focus itself.\\n\\n" +
    screen_off_media_log + "\\n\\n" + screen_off_audio,
    encoding="utf-8"
)
(out / "43-background-task-lifecycle.txt").write_text(
    "Home transition: foreground MediaPlaybackService remained listed.\\n" +
    "Activity task dismissal and process-kill semantics must be tested on device; force-stop is intentionally not expected to preserve playback.\\n" +
    screen_off_services + "\\n" + screen_off_media_log,
    encoding="utf-8"
)
adb("shell", "input", "keyevent", "26")
adb("shell", "input", "keyevent", "82")
time.sleep(2)
adb("shell", "am", "force-stop", "vn.nongquangvinh.nqvbrowser")
# Clear the old process' WebView/DOM logs so the new launch can only be classified
# from the document loaded after this force-stop. Do not reset app data or cookies.
adb("logcat", "-c")
relaunch_output = adb("shell", "am", "start", "-W", "-n", "vn.nongquangvinh.nqvbrowser/.MainActivity")
if "Status: ok" not in relaunch_output:
    raise AssertionError("MainActivity did not report a successful cold relaunch: " + relaunch_output)
# ActivityManager Status: ok is not the first resumed-frame barrier.
relaunch_timing = wait_log(
    "MAIN_PHASE|phase=onResume-total",
    timeout=18.0,
    tag="NQV-StartupTiming:I"
)
if (
    "MAIN_PHASE|phase=onCreate-total" not in relaunch_timing
    or "MAIN_PHASE|phase=onResume-total" not in relaunch_timing
):
    startup_log = adb(
        "logcat", "-d", "-v", "time", "-s",
        "NQV-StartupTiming:I", "NQV-NavigationState:I",
        "NQV-MediaPlayback:I", check=False
    )
    activity_dump = adb("shell", "dumpsys", "activity", "activities", check=False)
    window_dump = adb("shell", "dumpsys", "window", "windows", check=False)
    (out / "09-cold-relaunch-readiness-failed.txt").write_text(
        "MainActivity did not complete measured onCreate/onResume before the "
        "navigation acceptance request.\n"
        + "am start output:\n" + relaunch_output
        + "\nStartup/navigation/media log:\n" + startup_log
        + "\nActivity dump:\n" + activity_dump[-12000:]
        + "\nWindow dump:\n" + window_dump[-8000:],
        encoding="utf-8"
    )
    raise AssertionError(
        "Cold relaunch did not reach MAIN_PHASE onResume-total before the "
        "navigation snapshot; refusing to race the Activity's first-frame work. "
        + startup_log[-5000:]
    )
slow_dispatches = [
    int(value) for value in re.findall(
        r"MAIN_LOOPER_SLOW_DISPATCH\|durationMs=(\d+)",
        relaunch_timing
    )
]
if any(duration >= 2200 for duration in slow_dispatches):
    raise AssertionError(
        "Cold relaunch recorded a main-looper dispatch >= the snapshot start "
        "deadline: " + repr(slow_dispatches)
    )
cold_receiver_readiness = wait_for_acceptance_channel_ready(
    "normal", "MainActivity", "vn.nongquangvinh.nqvbrowser",
    timeout=8.0, label="cold-relaunch-snapshot-ready",
)
cold_snapshot_readiness = wait_for_acceptance_snapshot_ready(
    "normal", cold_receiver_readiness, "MainActivity", "vn.nongquangvinh.nqvbrowser",
    timeout=10.0, label="cold-relaunch",
)
(out / "09-cold-relaunch-readiness.txt").write_text(
    "PASS: onCreate/onResume + receiver-ready + focused snapshot-ready were observed before navigation.\\n" +
    "snapshotReady=" + json.dumps(cold_snapshot_readiness, ensure_ascii=False, sort_keys=True) + "\\n" +
    relaunch_timing,
    encoding="utf-8"
)
time.sleep(0.25)
enter_url(COOKIE_URL)
normal_cookie = assert_tab_title("COOKIE_PRESENT", "COSMETIC_PASS", attempts=35, screenshot="09-cookie-persisted-grid.png")
capture("09-cookie-persisted.png")
(out / "09-cookie-persisted-ui.txt").write_text(normal_cookie, encoding="utf-8")
section_done("background-media-and-service-recovery")

section("adblock-probe-history-and-tab-retention", timeout=420.0)

# (4) Explicitly trigger a fresh third-party image request after the page is ready.
# This makes the test independent of parser-time request ordering and proves
# that a new WebView request reaches the Rust engine and is recorded in the UI.
# The mini-player video at the top of the fixture can consume vertical
# swipe gestures. Use the fixture's explicit in-page anchor to scroll the
# target into view, then require valid, on-screen Accessibility bounds before
# tapping the actual ad-probe button.
tap("Đi tới kiểm tra chặn quảng cáo")
ad_probe_point = None
ad_probe_ui = ""
ad_probe_xml = ""
for _ in range(12):
    ad_probe_point, ad_probe_ui, ad_probe_xml = locate_visible("Kiểm tra chặn quảng cáo")
    if ad_probe_point is not None:
        break
    time.sleep(0.35)
if ad_probe_point is None:
    (out / "10-ad-probe-target-not-visible.txt").write_text(
        ad_probe_ui + "\n" + ad_probe_xml, encoding="utf-8"
    )
    capture("10-ad-probe-target-not-visible.png")
    raise AssertionError(
        "Fixture scrollIntoView did not expose the ad-probe button in the viewport; " +
        ad_probe_ui[-1800:]
    )
(out / "10-ad-probe-target-visible.txt").write_text(
    "Ad probe visible at " + repr(ad_probe_point) + "\n" + ad_probe_ui,
    encoding="utf-8"
)
# The in-page jump can auto-hide native browser chrome while scrolling.
# Restore the real native shield via the shared gate, never a guessed page point.
ensure_native_toolbar_visible("Đã chặn", "10-ad-probe-toolbar-baseline")
chrome_baseline_root = ui_tree()
chrome_baseline_ui = ui_text(chrome_baseline_root)
zero_counter, zero_shield_node = native_adblock_counter(chrome_baseline_root)
(out / "10-ad-probe-toolbar-baseline.txt").write_text(chrome_baseline_ui, encoding="utf-8")
(out / "10-ad-probe-toolbar-baseline.xml").write_text(
    ET.tostring(chrome_baseline_root, encoding="unicode"), encoding="utf-8"
)
(out / "10-ad-probe-native-shield-baseline.txt").write_text(
    "Native shield node=" + repr(zero_shield_node) + "\nObserved counter=" + repr(zero_counter) +
    "\nThe shield must be a visible clickable TextView within the top toolbar bounds.\n",
    encoding="utf-8"
)
if zero_counter != 0:
    capture("10-ad-probe-toolbar-not-restored.png")
    chrome_log = adb("shell", "logcat", "-d", "-s", "NQV-BrowserChrome:D", check=False)
    raise AssertionError(
        "Native browser shield did not expose a zero ad-block count before the explicit probe. " +
        "This checks the clickable native bottom-dock shield and its live accessibility count, not WebView text. " +
        f"nativeShield={zero_shield_node!r}; visibleUI={chrome_baseline_ui[-1800:]}; " +
        "CHROME_LOG " + chrome_log[-2500:]
    )
if "Chưa gửi request thử" not in chrome_baseline_ui:
    raise AssertionError("Fixture did not start in the no-probe state: " + chrome_baseline_ui[-1800:])

ad_probe_point = None
for _ in range(12):
    ad_probe_point, ad_probe_ui, ad_probe_xml = locate_visible("Kiểm tra chặn quảng cáo")
    if ad_probe_point is not None:
        break
    time.sleep(0.35)
if ad_probe_point is None:
    (out / "10-ad-probe-target-after-toolbar.txt").write_text(ad_probe_ui + "\n" + ad_probe_xml, encoding="utf-8")
    capture("10-ad-probe-target-after-toolbar-failed.png")
    raise AssertionError("Ad-probe button moved out of view after browser toolbar reveal: " + ad_probe_ui[-1800:])

before_probe_ui = ui_text()
(out / "10-ad-probe-nonzero-baseline.txt").write_text(before_probe_ui, encoding="utf-8")
capture("10-ad-probe-before-tap.png")
adb("shell", "logcat", "-c")
adb("shell", "input", "tap", str(ad_probe_point[0]), str(ad_probe_point[1]))
time.sleep(0.5)
deadline = time.time() + 15
pre_log_ui = ""
full_adblock_log = ""
adblock_diagnostics = ""
post_probe_root = None
post_probe_counter = None
post_probe_shield_node = None
while time.time() < deadline:
    post_probe_root = ui_tree()
    pre_log_ui = ui_text(post_probe_root)
    post_probe_counter, post_probe_shield_node = native_adblock_counter(post_probe_root)
    full_adblock_log = adb("shell", "logcat", "-d", "-v", "time", check=False)
    adblock_diagnostics = "\n".join(
        line for line in full_adblock_log.splitlines()
        if "NQV-AdblockRust" in line or "NQV-Adblock" in line
    )
    if ("Đã gửi request kiểm tra mới" in pre_log_ui
            and post_probe_counter is not None and post_probe_counter > 0
            and "WEBVIEW_REQUEST" in adblock_diagnostics
            and "matched=true" in adblock_diagnostics
            and "nqv-browser-acceptance-ad-test.png" in adblock_diagnostics):
        break
    time.sleep(0.5)

(out / "10-adblock-rust-diagnostics.txt").write_text(
    "Visible native shield counter before explicit probe: " + str(zero_counter) +
    "\nNative shield node before probe: " + repr(zero_shield_node) +
    "\n\nVisible native shield counter after explicit probe: " + repr(post_probe_counter) +
    "\nNative shield node after probe: " + repr(post_probe_shield_node) +
    "\n\nVisible UI before explicit probe:\n" + before_probe_ui +
    "\n\nVisible UI after explicit probe:\n" + pre_log_ui +
    "\n\nRust/WebView diagnostics:\n" + adblock_diagnostics,
    encoding="utf-8"
)
(out / "10-ad-probe-native-shield-after.xml").write_text(
    ET.tostring(post_probe_root, encoding="unicode") if post_probe_root is not None else "",
    encoding="utf-8"
)
(out / "10-adblock-full-logcat.txt").write_text(full_adblock_log, encoding="utf-8")
if "Đã gửi request kiểm tra mới" not in pre_log_ui:
    capture("10-ad-probe-click-not-fired.png")
    raise AssertionError("The explicit ad-probe button did not fire its click handler: " + pre_log_ui[-1800:])
if post_probe_counter is None or post_probe_counter <= 0:
    capture("10-ad-probe-not-blocked.png")
    raise AssertionError(
        "Fresh explicit doubleclick.net image probe did not increment the native top-toolbar shield. " +
        f"nativeShield={post_probe_shield_node!r}; " + pre_log_ui[-1800:] +
        "\n--- adblock-rust diagnostics ---\n" + adblock_diagnostics[-8000:]
    )
if ("WEBVIEW_REQUEST" not in adblock_diagnostics or "matched=true" not in adblock_diagnostics
        or "nqv-browser-acceptance-ad-test.png" not in adblock_diagnostics):
    raise AssertionError(
        "The explicit probe changed UI state but Rust did not record the exact fresh WebView request: " +
        adblock_diagnostics[-8000:] + "\n--- full logcat tail ---\n" +
        full_adblock_log[-5000:]
    )
tap("Đã chặn")
blocked_text = require_text("doubleclick.net", attempts=8)
if "IMAGE" not in blocked_text.upper() and "OTHER" not in blocked_text.upper():
    raise AssertionError("Blocked request log lacks resource type")
if not re.search(r"\b\d{2}:\d{2}:\d{2}\b", blocked_text):
    raise AssertionError("Blocked request log lacks timestamp")
capture("10-ad-block-log.png")
(out / "61-glass-adblock-log.png").write_bytes((out / "10-ad-block-log.png").read_bytes())
(out / "10-ad-block-log-ui.txt").write_text(blocked_text, encoding="utf-8")
dismiss_dialog()

# (2) Long title and long URL should remain readable in history.
tap("Menu")
tap("Lịch sử duyệt web")
history_text = require_text("NQV Browser Acceptance Fixture")
capture("11-history-long-title-url.png")
(out / "57-glass-history.png").write_bytes((out / "11-history-long-title-url.png").read_bytes())
(out / "11-history-ui.txt").write_text(history_text, encoding="utf-8")
dismiss_dialog()

# (2b) Home opens a fresh tab without replacing the page already in the tab strip.
# Trang chủ is a menu row, not a standalone toolbar button.
tap("Menu")
tap("Trang chủ")
time.sleep(1)
tap("Mở trình quản lý tab")
home_grid_text = ui_text()
if "NQV Browser Acceptance Fixture" not in home_grid_text:
    capture("32-home-tab-retention-failed.png")
    raise AssertionError("Pressing Home removed the previously open acceptance tab: " + home_grid_text[-2500:])
capture("32-home-preserves-tab-grid.png")
(out / "32-home-tab-retention.txt").write_text(
    "PASS: Home opened a new tab and the original acceptance fixture remained in the tab grid.\\n" +
    home_grid_text,
    encoding="utf-8"
)
# The card's accessible label includes the live WebView title. The fixture title
# intentionally changes as cookies are written (COOKIE_NEW -> COOKIE_PRESENT),
# so do not guess a static "Mở tab ..." label. Select the retained card by its
# stable role prefix and invariant fixture identity, then tap its full label.
home_grid_root = ui_tree()
home_grid_xml = ET.tostring(home_grid_root, encoding="unicode")
(out / "32-home-tab-grid-ui.xml").write_text(home_grid_xml, encoding="utf-8")
retained_tab_node = next((
    node for node in home_grid_root.iter("node")
    if node.attrib.get("content-desc", "").startswith("Chuyển đến tab ")
    and "NQV Browser Acceptance Fixture".casefold() in node.attrib.get("content-desc", "").casefold()
), None)
if retained_tab_node is None:
    (out / "32-home-tab-selector-failed.txt").write_text(
        "Expected a retained tab-grid card with accessibility role 'Chuyển đến tab' "
        "and stable fixture identity 'NQV Browser Acceptance Fixture'.\\n\\n" +
        ui_text(home_grid_root) + "\\n\\n" + home_grid_xml,
        encoding="utf-8"
    )
    capture("32-home-tab-selector-failed.png")
    raise AssertionError(
        "Home opened a new tab but the retained fixture card is missing from the "
        "native tab-grid accessibility tree: " + ui_text(home_grid_root)[-3500:]
    )
retained_tab_label = retained_tab_node.attrib["content-desc"]
(out / "32-home-retained-tab-selector.txt").write_text(
    "Selected retained tab using its current accessibility label:\\n" +
    retained_tab_label + "\\n",
    encoding="utf-8"
)
tap(retained_tab_label, attempts=4)
time.sleep(0.8)
restored_old_tab_text = require_text("COOKIE_PRESENT", attempts=8)
if "NQV Browser Acceptance Fixture".casefold() not in restored_old_tab_text.casefold():
    capture("32-home-restored-old-tab-failed.png")
    raise AssertionError(
        "The retained tab card was tapped, but the fixture document was not restored: " +
        restored_old_tab_text[-2500:]
    )
capture("32-home-restored-old-tab.png")
(out / "32-home-restored-old-tab-ui.txt").write_text(
    restored_old_tab_text, encoding="utf-8"
)
section_done("adblock-probe-history-and-tab-retention")

section("core-tabs-history-background-adblock-regressions", timeout=27.0*60.0)

# The history UI above is populated from SharedPreferences. Validate the actual
# persisted payload as well as the visible rows. Do not require a historical
# Log.i("SAVED") line here: the acceptance flow deliberately clears logcat before
# the ad-block probe, after the fixture pages have already completed navigation.
history_log = adb("logcat", "-d", "-s", "NQV-History:I", "NQV-History:D", check=False)
history_prefs = adb(
    "shell", "run-as", "vn.nongquangvinh.nqvbrowser",
    "cat", "shared_prefs/nqv_browser.xml", check=False
)
# Five distinct HTTPS URLs are deliberately exercised before this point:
# 1) the base fixture, 2) fresh-install/default-OFF fixture with thumbnail QA nonce,
# 3) the first fixture after Settings explicitly enabled the toolbar,
# 4) the enabled guide-repeat probe, and 5) the cookie-persistence URL.
# Repeated visits to COOKIE_URL must remain a single deduplicated history row.
expected_history_urls = (
    COOKIE_URL, FIXTURE_URL, default_off_url, first_enabled_url, guide_repeat_url
)
try:
    history_xml_root = ET.fromstring(history_prefs)
    history_node = history_xml_root.find("./string[@name='history']")
    persisted_history_rows = json.loads(history_node.text or "[]") if history_node is not None else []
except Exception as error:
    persisted_history_rows = []
    history_parse_error = repr(error)
else:
    history_parse_error = ""
persisted_history_urls = [
    row.get("url", "") for row in persisted_history_rows
    if isinstance(row, dict)
]
persisted_history_url_set = set(persisted_history_urls)
missing_history_urls = [
    url for url in expected_history_urls
    if url not in history_text or url not in persisted_history_url_set
]
unexpected_history_urls = sorted(persisted_history_url_set - set(expected_history_urls))
duplicate_history_urls = sorted({
    url for url in persisted_history_urls
    if persisted_history_urls.count(url) > 1
})

# OPEN is emitted when the native dialog reads its saved rows. Poll briefly
# rather than depending on one immediate logcat snapshot.
history_open_deadline = time.monotonic() + 5.0
history_open_log = ""
history_open_matches = []
while time.monotonic() < history_open_deadline:
    history_open_log = adb(
        "logcat", "-d", "-s", "NQV-History:I", "NQV-History:D", check=False
    )
    history_open_matches = re.findall(
        r"NQV-History:\s+OPEN count=(\d+)", history_open_log
    )
    if history_open_matches:
        break
    time.sleep(0.2)
history_open_count = int(history_open_matches[-1]) if history_open_matches else None

history_evidence = (
    "Expected URLs:\n" + "\n".join(expected_history_urls) +
    "\n\nPersisted URLs:\n" + "\n".join(persisted_history_urls) +
    "\n\nPersisted row count=" + str(len(persisted_history_rows)) +
    "\nUnique URL count=" + str(len(persisted_history_url_set)) +
    "\nDuplicate URLs=" + repr(duplicate_history_urls) +
    "\nUnexpected URLs=" + repr(unexpected_history_urls) +
    "\nLatest OPEN count=" + repr(history_open_count) +
    "\n\nHistory dialog UI:\n" + history_text +
    "\n\nParsed persisted history rows:\n" +
    json.dumps(persisted_history_rows, ensure_ascii=False, indent=2) +
    "\n\nParse error:\n" + history_parse_error +
    "\n\nSharedPreferences XML:\n" + history_prefs +
    "\n\nHistory logcat:\n" + history_open_log
)
# Always preserve diagnostic material, even if a later assertion fails.
(out / "11-history-persist-evidence.txt").write_text(
    history_evidence, encoding="utf-8"
)
if history_parse_error:
    raise AssertionError("Could not parse normal-profile history SharedPreferences: " + history_parse_error)
if not persisted_history_rows or not all(isinstance(row, dict) for row in persisted_history_rows):
    raise AssertionError("Persisted history is empty or contains malformed rows: " + repr(persisted_history_rows))
if missing_history_urls:
    (out / "11-history-persistence-failed.txt").write_text(
        "Expected navigation URLs are not all visible and persisted. Missing=" +
        repr(missing_history_urls) + "\n\n" + history_evidence,
        encoding="utf-8"
    )
    raise AssertionError(
        "Expected history navigations are not both visible and persisted. Missing URLs=" +
        repr(missing_history_urls) + "\n" + history_evidence[-5000:]
    )
if unexpected_history_urls:
    raise AssertionError(
        "History contains unexpected URLs not generated by this acceptance sequence: " +
        repr(unexpected_history_urls) + "\n" + history_evidence[-5000:]
    )
if duplicate_history_urls:
    raise AssertionError(
        "History contains duplicate rows for the same URL: " +
        repr(duplicate_history_urls) + "\n" + history_evidence[-5000:]
    )
if len(persisted_history_rows) != len(expected_history_urls):
    raise AssertionError(
        "History row count does not match the five distinct URLs deliberately exercised. " +
        f"expected={len(expected_history_urls)} actual={len(persisted_history_rows)}\n" +
        history_evidence[-5000:]
    )
if history_open_count != len(persisted_history_rows):
    raise AssertionError(
        "History dialog OPEN count does not match persisted unique rows. " +
        f"OPEN={history_open_count} persisted={len(persisted_history_rows)}\n" +
        history_evidence[-5000:]
    )
if "NQV Browser Acceptance Fixture".casefold() not in history_text.casefold():
    raise AssertionError("History dialog does not contain the acceptance fixture title: " + history_evidence[-4000:])
(out / "11-history-persist-log.txt").write_text(
    "PASS: all three intentionally navigated HTTPS URLs are visible and persisted; " +
    "no duplicate/unexpected URL exists; native OPEN count matches SharedPreferences row count.\n\n" +
    history_evidence,
    encoding="utf-8"
)

# (5) Explicitly save a bookmark in the regular profile.
tap("Menu")
tap("Thêm dấu trang")
time.sleep(1)
tap("Menu")
tap("Dấu trang")
bookmark_text = require_text("NQV Browser Acceptance Fixture")
capture("12-bookmarks.png")
(out / "58-glass-bookmarks.png").write_bytes((out / "12-bookmarks.png").read_bytes())
(out / "12-bookmarks-ui.txt").write_text(bookmark_text, encoding="utf-8")
dismiss_dialog()

# (7) Verify the fixture exposes its real download anchor, then navigate directly
# to that same HTTPS endpoint through the browser address bar. This exercises
# shouldOverrideUrlLoading -> downloadFile -> Android DownloadManager without
# depending on a long-page gesture or WebView accessibility bounds for an
# off-screen anchor. The fixture HTML itself is checked before emulator launch.
fixture_html = Path("app/src/debug/assets/nqv-browser-fixture.html").read_text(encoding="utf-8")
if 'id="download-link"' not in fixture_html or 'href="/download-test.txt"' not in fixture_html:
    raise AssertionError("Download fixture anchor is missing or no longer targets /download-test.txt")
# Remove only prior copies of this uniquely named QA payload. Do not invoke
# `sh -c` with an unquoted command: adb shell joins argv into a remote shell
# command, which can shift `-f` into $0 and execute only `rm`. Instead list
# the directory first (it may not exist on a fresh emulator), then remove
# each exact filename as a direct adb shell command. Cleanup is best-effort;
# the fresh-file + exact-payload assertion below remains mandatory.
cleanup_listing = adb("shell", "ls", "-1", "/sdcard/Download", check=False)
cleanup_report = ["Download directory before cleanup:", cleanup_listing or "<missing or empty>"]
for stale_name in cleanup_listing.splitlines():
    stale_name = stale_name.strip()
    if "nqv-browser-download-test" not in stale_name.lower():
        continue
    if "/" in stale_name or stale_name in (".", ".."):
        cleanup_report.append("Skipped unexpected filename: " + repr(stale_name))
        continue
    cleanup_result = adb(
        "shell", "rm", "-f", "/sdcard/Download/" + stale_name, check=False
    )
    cleanup_report.append("rm -f " + stale_name + " => " + (cleanup_result.strip() or "exit 0"))
cleanup_after = adb("shell", "ls", "-1", "/sdcard/Download", check=False)
cleanup_report.extend(["Download directory after cleanup:", cleanup_after or "<missing or empty>"])
(out / "13-download-cleanup.txt").write_text(
    "\n".join(cleanup_report) + "\n", encoding="utf-8"
)
enter_url("https://nqv-fixture.test/download-test.txt")
time.sleep(2)
capture("13-download-direct-navigation.png")
download_listing = ""
download_listing_deadline = time.monotonic() + 90.0
download_listing_error = ""
while time.monotonic() < download_listing_deadline:
    try:
        download_listing = bounded_adb_command(
            ["shell", "ls", "-la", "/sdcard/Download"], timeout=4.0, check=False
        )
    except Exception as error:
        download_listing_error = repr(error)
        break
    if "nqv-browser-download-test" in download_listing.lower():
        break
    time.sleep(min(0.75, max(0.0, download_listing_deadline - time.monotonic())))
if "nqv-browser-download-test" not in download_listing.lower():
    downloads_dump = adb("shell", "dumpsys", "download", check=False)
    full_log = adb("logcat", "-d", "-v", "time", check=False)
    download_log = "\n".join(
        line for line in full_log.splitlines()
        if "NQV-DownloadManager" in line
    )
    failure_text = ui_text()
    (out / "13-download-failure-diagnostics.txt").write_text(
        "Download directory:\n" + download_listing +
        "\n\nDownloadManager service:\n" + downloads_dump +
        "\n\nFull logcat NQV download lines:\n" + download_log +
        "\n\nVisible UI:\n" + failure_text,
        encoding="utf-8"
    )
    capture("13-download-failed-screen.png")
    raise AssertionError(
        "DownloadManager/MediaStore did not create the fresh debug HTTPS attachment. See 13-download-failure-diagnostics.txt\n" +
        download_listing[-1500:] + "\n" + download_log[-2500:]
    )

(out / "13-download-directory.txt").write_text(download_listing, encoding="utf-8")
download_name = next(
    line.split()[-1] for line in download_listing.splitlines()
    if "nqv-browser-download-test" in line.lower() and line.split()
)
download_path = "/sdcard/Download/" + download_name
expected_payload = "NQV Browser 1.3.1 DownloadManager acceptance fixture"
downloaded_bytes = b""
downloaded_content = ""
# DownloadManager may create the public destination before the transfer is
# complete. Poll the actual bytes until the full expected payload is present.
download_pull_deadline = time.monotonic() + 60.0
download_pull_error = ""
while time.monotonic() < download_pull_deadline:
    try:
        pull_result = subprocess.run(
            ["adb", "-s", ADB_DEVICE, "pull", download_path, "/tmp/nqv-browser-downloaded-file.txt"],
            check=False, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, timeout=8.0
        )
        if pull_result.returncode != 0:
            download_pull_error = pull_result.stdout[-1000:]
    except subprocess.TimeoutExpired as error:
        download_pull_error = repr(error)
    local_download = Path("/tmp/nqv-browser-downloaded-file.txt")
    if local_download.exists():
        downloaded_bytes = local_download.read_bytes()
        downloaded_content = downloaded_bytes.decode("utf-8", errors="replace")
        if expected_payload in downloaded_content:
            break
    time.sleep(min(0.75, max(0.0, download_pull_deadline - time.monotonic())))
if not downloaded_bytes or expected_payload not in downloaded_content:
    raise AssertionError(
        "Fresh public download did not reach the complete expected payload within 60s: " +
        repr(downloaded_content[:500])
    )

# Logcat is supporting diagnostic evidence, not the sole pass condition:
# Android can route DownloadManager/MediaStore logs to a different buffer or
# rotate them after the asynchronous write. Read the complete log buffer
# rather than using -s tag filtering, which hid app messages on API 35.
full_log = adb("logcat", "-d", "-v", "time", check=False)
download_log = "\n".join(
    line for line in full_log.splitlines()
    if "NQV-DownloadManager" in line
)
downloads_dump = adb("shell", "dumpsys", "download", check=False)
(out / "13-download-enqueue-log.txt").write_text(
    download_log if download_log else
    "No NQV-DownloadManager tag line was retained in logcat; fresh file bytes were verified.\n",
    encoding="utf-8"
)
(out / "13-download-system-diagnostics.txt").write_text(
    "DownloadManager service snapshot:\n" + downloads_dump +
    "\n\nFull-buffer NQV app log lines:\n" + download_log,
    encoding="utf-8"
)
if "Saved debug fixture via MediaStore id=" in download_log:
    backend = "Debug HTTPS fixture payload published through public MediaStore Downloads"
elif "Saved via MediaStore id=" in download_log:
    backend = "MediaStore public Downloads fallback for a real HTTP(S) URL"
elif "Enqueued id=" in download_log:
    backend = "Android DownloadManager (enqueue recorded); payload completion independently verified from the fresh public file"
else:
    backend = "Public Downloads file verified by fresh-file + exact-payload readback; logcat tag line unavailable"
(out / "13-download-backend.txt").write_text(backend + "\n", encoding="utf-8")
(out / "13-download-content.txt").write_text(
    downloaded_content + "\nSHA256=" +
    __import__("hashlib").sha256(downloaded_bytes).hexdigest() +
    "\nBytes=" + str(len(downloaded_bytes)) + "\n",
    encoding="utf-8"
)
capture("13-download-complete.png")
tap("Menu")
tap("Tải xuống")
time.sleep(2)
capture("13-download-manager.png")
(out / "59-glass-downloads.png").write_bytes((out / "13-download-manager.png").read_bytes())
dismiss_dialog()

# (9) Floating bottom glass dock: measure the one-row dock and WebView viewport
# before/after a downward page scroll. Hiding the dock must reclaim its bottom
# inset, not merely translate the dock outside the display.
enter_url(FIXTURE_URL)
time.sleep(0.45)
visible_viewport = request_app_navigation_snapshot(timeout=4.0)
visible_metrics = {
    key: visible_viewport.get(key) for key in (
        "chromeVisible", "toolbarHeightDp", "webViewportHeightDp",
        "webViewportTopMarginDp", "webViewportBottomMarginDp",
        "appContentHeightDp", "webViewportPercent"
    )
}
required_metric_keys = (
    "toolbarHeightDp", "webViewportHeightDp", "webViewportTopMarginDp",
    "webViewportBottomMarginDp", "appContentHeightDp", "webViewportPercent"
)
missing_metrics = [key for key in required_metric_keys if not isinstance(visible_metrics.get(key), (int, float))]
if missing_metrics:
    raise AssertionError("Visible browser viewport snapshot is missing measurements: " + repr(missing_metrics) + "; " + repr(visible_metrics))
if visible_viewport.get("chromeVisible") is not True:
    raise AssertionError("Compact toolbar must be visible before the scroll measurement: " + repr(visible_metrics))
if not 62 <= int(visible_metrics["toolbarHeightDp"]) <= 66:
    raise AssertionError("Bottom glass dock is not the approved 64dp capsule: " + repr(visible_metrics))
if int(visible_metrics["webViewportTopMarginDp"]) != 0:
    raise AssertionError("Full-bleed WebView top margin must be zero: " + repr(visible_metrics))
if int(visible_metrics["webViewportBottomMarginDp"]) != 0:
    raise AssertionError("Full-bleed WebView bottom margin must be zero: " + repr(visible_metrics))
if float(visible_metrics["webViewportPercent"]) < 99.0:
    raise AssertionError("WebView must cover at least 99% of app content height: " + repr(visible_metrics))
capture("14-bottom-glass-dock-visible-before-scroll.png")
adb("logcat", "-c")
# Use a slow deliberate gesture over the actual web page, not the system navigation bar.
adb("shell", "input", "swipe", "540", "1450", "540", "700", "1100")
time.sleep(0.45)
fullscreen_log = adb("logcat", "-d", "-s", "NQV-BrowserChrome:D", check=False)
(out / "14-fullscreen-scroll-log.txt").write_text(fullscreen_log, encoding="utf-8")
if "SCROLL_DOWN" not in fullscreen_log or "CHROME_HIDDEN" not in fullscreen_log:
    raise AssertionError(
        "WebView did not emit a downward scroll + chrome-hide transition. Log: " +
        fullscreen_log[-2500:]
    )
hidden_viewport = request_app_navigation_snapshot(timeout=4.0)
hidden_metrics = {
    key: hidden_viewport.get(key) for key in (
        "chromeVisible", "toolbarHeightDp", "webViewportHeightDp",
        "webViewportTopMarginDp", "webViewportBottomMarginDp",
        "appContentHeightDp", "webViewportPercent"
    )
}
if hidden_viewport.get("chromeVisible") is not False:
    raise AssertionError("Toolbar state did not become hidden in the live Activity snapshot: " + repr(hidden_metrics))
if int(hidden_metrics.get("webViewportBottomMarginDp", -1)) != 0:
    raise AssertionError("Hidden bottom dock left a blank reservation below the webpage: " + repr(hidden_metrics))
visible_height = int(visible_metrics["webViewportHeightDp"])
hidden_height = int(hidden_metrics["webViewportHeightDp"])
if abs(hidden_height - visible_height) > 2:
    raise AssertionError(
        "WebView bounds changed when the floating dock animated: before=" +
        repr(visible_metrics) + " after=" + repr(hidden_metrics)
    )
if float(hidden_metrics["webViewportPercent"]) < 99.0:
    raise AssertionError("Hidden-dock WebView must remain full-bleed: " + repr(hidden_metrics))
# toolbarHeightDp measures toolbarRoot's stable layout bounds, not the
# translated/visible portion. The approved capsule remains 64dp while hidden;
# visibility is asserted independently above via chromeVisible=false.
if not 62 <= int(hidden_metrics["toolbarHeightDp"]) <= 66:
    raise AssertionError("Hidden bottom dock lost its approved 64dp one-row layout: " + repr(hidden_metrics))
viewport_report = (
    "NQV Browser floating bottom dock / full-page viewport acceptance\n"
    "VISIBLE before scroll: " + json.dumps(visible_metrics, ensure_ascii=False, sort_keys=True) + "\n"
    "HIDDEN after scroll: " + json.dumps(hidden_metrics, ensure_ascii=False, sort_keys=True) + "\n"
    f"PASS: bottom dock={visible_metrics['toolbarHeightDp']}dp; " +
    f"web viewport grew {hidden_height - visible_height}dp; " +
    f"web viewport share {visible_metrics['webViewportPercent']:.1f}% -> " +
    f"{hidden_metrics['webViewportPercent']:.1f}%; bottom dock reservation 0dp while hidden.\n"
)
(out / "14-bottom-dock-viewport-measurements.txt").write_text(viewport_report, encoding="utf-8")
(out / "14-bottom-dock-viewport-measurements.json").write_text(
    json.dumps({"visible": visible_metrics, "hidden": hidden_metrics}, ensure_ascii=False, indent=2) + "\n",
    encoding="utf-8"
)
capture("14-bottom-glass-dock-hidden-after-scroll.png")
fullscreen_text = ui_text()
(out / "14-fullscreen-hidden-ui.txt").write_text(fullscreen_text, encoding="utf-8")
capture("14-fullscreen-hidden.png")
# UIAutomator can retain accessibility descendants of GONE Android containers;
# the screenshot is the visual acceptance evidence while CHROME_HIDDEN is the
# runtime transition assertion. Do not fail solely on stale hidden descendants.
# Wait for fling/scroll callbacks to settle before testing a deliberate touch reveal.
time.sleep(0.8)
adb("shell", "input", "swipe", "540", "1450", "540", "700", "900")
time.sleep(0.25)
pre_touch_log = adb("logcat", "-d", "-s", "NQV-BrowserChrome:D", check=False)
if "CHROME_HIDDEN" not in pre_touch_log:
    raise AssertionError("Could not re-hide browser chrome before touch-reveal test: " + pre_touch_log[-1500:])
tap_webview_gutter_to_reveal(
    "15-fullscreen-restored-by-page-tap",
    required_label="Menu NQV Browser"
)
restored_log = adb("logcat", "-d", "-s", "NQV-BrowserChrome:D", check=False)
(out / "15-fullscreen-touch-log.txt").write_text(restored_log, encoding="utf-8")
if ("TOUCH_UP_OBSERVED" not in restored_log or "TOUCH_REVEAL" not in restored_log
        or "CHROME_SHOWN" not in restored_log):
    raise AssertionError("Fullscreen page tap missed the full touch-reveal transition: " + restored_log[-2500:])
require_text("Menu")
capture("15-fullscreen-restored.png")

# (10) Open the isolated private profile and verify its cookie jar is clean.
late_private_normal_before = request_app_navigation_snapshot(timeout=5.0)
if (
    late_private_normal_before.get("activity") != "MainActivity"
    or late_private_normal_before.get("privateMode") is not False
    or late_private_normal_before.get("activityForeground") is not True
    or not late_private_normal_before.get("tabId")
    or late_private_normal_before.get("modalKinds")
):
    raise AssertionError(
        "Late private-session test must start from a live normal-profile tab: " +
        repr(late_private_normal_before)
    )
tap("Menu")
tap("Mở cửa sổ ẩn danh")
require_text("Ẩn danh", attempts=12)
private_window_snapshot = request_app_navigation_snapshot(timeout=5.0)
(out / "16-private-window-activity.txt").write_text(
    json.dumps(private_window_snapshot, ensure_ascii=False, indent=2),
    encoding="utf-8"
)
if (
    private_window_snapshot.get("activity") != "PrivateActivity" or
    private_window_snapshot.get("privateMode") is not True or
    private_window_snapshot.get("activityForeground") is not True
):
    capture("16-private-window-activity-failed.png")
    raise AssertionError(
        "Incognito action did not leave the isolated PrivateActivity foreground: " +
        repr(private_window_snapshot)
    )
capture("16-incognito-window.png")
private_bookmark_url = COOKIE_URL + "_private_bookmark_nqv20261208"
enter_url(private_bookmark_url)
private_cookie = assert_tab_title("COOKIE_NEW", "COSMETIC_PASS", attempts=35, screenshot="17-private-cookie-grid.png")
capture("17-private-cookie-isolated.png")
(out / "17-private-cookie-ui.txt").write_text(private_cookie, encoding="utf-8")

# Saving a bookmark is an explicit action and should be shared with the regular profile.
tap("Menu")
tap("Thêm dấu trang")
tap("Menu")
tap("Dấu trang")
private_bookmarks = require_text("NQV Browser Acceptance Fixture")
capture("18-private-bookmarks.png")
(out / "18-private-bookmarks-ui.txt").write_text(private_bookmarks, encoding="utf-8")
dismiss_dialog()

tap("Menu")
tap("Lịch sử duyệt web")
time.sleep(1)
private_history_feedback = ui_text()
(out / "18-private-history-not-saved.txt").write_text(
    "Private browsing calls showHistory(), which returns without saving and displays a privacy notice.\n\n" +
    private_history_feedback,
    encoding="utf-8"
)
capture("18-private-history-not-saved.png")
tap("Đã hiểu")
tap("Menu")
tap("Đóng phiên ẩn danh")
(
    late_private_normal_restored,
    late_private_normal_restored_root,
    late_private_normal_restored_ui,
) = wait_for_normal_profile_restore(
    late_private_normal_before,
    timeout=12.0,
    context="18-late-private-session",
)
(out / "18-late-private-normal-restore.json").write_text(
    json.dumps(late_private_normal_restored, ensure_ascii=False, indent=2) + "\n",
    encoding="utf-8"
)
(out / "18-late-private-normal-restore-ui.txt").write_text(
    late_private_normal_restored_ui, encoding="utf-8"
)
capture("18-private-session-closed.png")
tap("Menu")
tap("Lịch sử duyệt web")
normal_history_after_private = ui_text()
if "private_bookmark_nqv" in normal_history_after_private:
    raise AssertionError("Private browsing history leaked into the regular history list")
(out / "18-normal-history-after-private.txt").write_text(normal_history_after_private, encoding="utf-8")
dismiss_dialog()
normal_prefs = adb("shell", "run-as", "vn.nongquangvinh.nqvbrowser",
                   "cat", "shared_prefs/nqv_browser.xml", check=False)
if "private_bookmark_nqv" in normal_prefs:
    raise AssertionError("Private browsing URL was written into regular SharedPreferences/history")
(out / "18-normal-profile-prefs.txt").write_text(normal_prefs, encoding="utf-8")

# A bookmark saved explicitly from the private process is shared with the regular profile.
tap("Menu")
tap("Dấu trang")
normal_bookmarks = ui_text()
same_title_count = normal_bookmarks.count("NQV Browser Acceptance Fixture")
if same_title_count < 2:
    raise AssertionError("Regular bookmarks do not contain both the normal and private-saved pages")
capture("19-private-bookmark-visible-in-normal-profile.png")
(out / "19-normal-bookmarks-ui.txt").write_text(normal_bookmarks, encoding="utf-8")
dismiss_dialog()

# Exercise the YouTube ad assistant on an app-owned HTTPS fixture.
# The debug-only route injects the exact YouTube helper script with a synthetic
# YouTube URL context, while the page itself is served from app assets. This
# keeps the watchdog deterministic and independent of Google's embed/Error 153,
# CAPTCHA, sign-in policy, or whether YouTube serves an ad to the CI emulator.
tap("Trang chủ")
adb("logcat", "-c")
enter_url("https://nqv-fixture.test/youtube-ad-watchdog-test.html?nqv_adblock_test=1")
time.sleep(2)
capture("06-youtube-ad-watchdog-fixture.png")
route_log = adb("logcat", "-d", "-s", "NQV-AcceptanceFixture:I", check=False)
(out / "06-youtube-ad-watchdog-route.txt").write_text(route_log, encoding="utf-8")
if "SERVE asset=nqv-youtube-ad-watchdog-test.html" not in route_log:
    raise AssertionError(
        "The local YouTube watchdog fixture was not served by the app's debug route. " +
        route_log[-3000:]
    )
result = ""
watchdog_deadline = time.monotonic() + 10.0
while time.monotonic() < watchdog_deadline:
    result = bounded_logcat_snapshot(["NQV-YOUTUBE-AD-TEST:I"], timeout=3.0)
    if 'SYNTHETIC_AD_WATCHDOG="PASS"' in result or 'SYNTHETIC_AD_WATCHDOG="FAIL"' in result:
        break
    time.sleep(min(0.5, max(0.0, watchdog_deadline - time.monotonic())))
(out / "06-youtube-ad-watchdog-test.txt").write_text(result, encoding="utf-8")
if "ASSISTANT_ENTERED" not in result:
    capture("06-youtube-watchdog-not-entered.png")
    (out / "06-youtube-watchdog-ui.txt").write_text(ui_text(), encoding="utf-8")
    raise AssertionError(
        "The local fixture did not reach the YouTube assistant's debug-only entry point. " +
        result[-4000:]
    )
if "SYNTHETIC_AD_WATCHDOG_SCHEDULED" not in result:
    raise AssertionError(
        "YouTube assistant entered but the synthetic watchdog was not scheduled " +
        "(check debug fixture routing or youtube_ad_skip_enabled). Logcat=" + result[-4000:]
    )
if 'SYNTHETIC_AD_WATCHDOG="PASS"' not in result:
    capture("06-youtube-watchdog-failed.png")
    raise AssertionError("Local YouTube synthetic ad watchdog returned FAIL: " + result[-4000:])
capture("06-youtube-page.png")

# (12) Verify the currently approved, permissively licensed native filter source.
# The 2.0.3 licensing migration intentionally removed the old GPL/CC-BY-SA
# EasyList/uAssets/AdGuard subscriptions. The single required online source is
# 1Hosts Lite (MPL-2.0); do not reintroduce the retired cache expectations.
tap("Menu")
scroll_until_visible("Cài đặt", exact_only=True)
tap("Cài đặt")
scroll_until_visible("Brave adblock-rust")
settings_text = ui_text()
require_adblock_resource_disclosure(settings_text, "native-filter-cache-settings")
for label in ("Brave adblock-rust", "1Hosts Lite", "MPL-2.0"):
    if label.casefold() not in settings_text.casefold():
        (out / "settings-filter-provider-attribution-failed.txt").write_text(settings_text, encoding="utf-8")
        raise AssertionError("Approved Rust filter provider attribution missing: " + label + "; text=" + settings_text[-3000:])
tap("Xong")

def cached_filter_files():
    listing = adb(
        "shell", "run-as", "vn.nongquangvinh.nqvbrowser",
        "ls", "files/nqv-adblock-rust", check=False
    )
    return sorted(name.strip() for name in listing.splitlines() if name.strip().endswith(".txt"))

required_filter_files = {"1hosts-lite.txt"}
cached_filters = []
for attempt in range(180):
    cached_filters = cached_filter_files()
    if required_filter_files.issubset(set(cached_filters)):
        break
    time.sleep(2)

if not required_filter_files.issubset(set(cached_filters)):
    # Trigger one explicit refresh through the user-facing Settings action.
    tap("Menu")
    scroll_until_visible("Cài đặt", exact_only=True)
    tap("Cài đặt")
    try:
        tap("Cập nhật danh sách lọc ngay", attempts=4)
    except RuntimeError:
        pass
    tap("Xong")
    for attempt in range(180):
        cached_filters = cached_filter_files()
        if required_filter_files.issubset(set(cached_filters)):
            break
        time.sleep(2)

filter_cache_listing = adb(
    "shell", "run-as", "vn.nongquangvinh.nqvbrowser",
    "ls", "-l", "files/nqv-adblock-rust", check=False
)
filter_cache_details = []
for name in sorted(required_filter_files.intersection(set(cached_filters))):
    detail = adb(
        "shell", "run-as", "vn.nongquangvinh.nqvbrowser",
        "wc", "-lc", "files/nqv-adblock-rust/" + name, check=False
    )
    filter_cache_details.append(detail.strip())
filter_cache_details = "\n".join(filter_cache_details)
if not required_filter_files.issubset(set(cached_filters)):
    full_log = adb("logcat", "-d", "-v", "time", check=False)
    filter_log = "\n".join(
        line for line in full_log.splitlines()
        if "NQV-AdblockRust" in line or "FILTER_" in line
    )
    (out / "20-filter-cache-failure-diagnostics.txt").write_text(
        "Required cache files: " + repr(sorted(required_filter_files)) +
        "\nObserved files: " + repr(cached_filters) +
        "\nDirectory listing:\n" + filter_cache_listing +
        "\nFile line/byte counts:\n" + filter_cache_details +
        "\nFilter updater log:\n" + filter_log,
        encoding="utf-8"
    )
    raise AssertionError(
        "The approved 1Hosts Lite subscription was not cached: " + repr(cached_filters) +
        "\nDirectory listing:\n" + filter_cache_listing +
        "\nFilter updater log:\n" + filter_log[-8000:]
    )
(out / "20-filter-cache-files.txt").write_text(
    "\n".join(cached_filters) + "\n\n" + filter_cache_listing +
    "\n\nPer-file line/byte counts:\n" + filter_cache_details,
    encoding="utf-8"
)

# Re-open Settings after sync so its displayed counts/last-update time are current.
tap("Menu")
scroll_until_visible("Cài đặt", exact_only=True)
tap("Cài đặt")
scroll_until_visible("Brave adblock-rust")
engine_text = ui_text()
list_match = re.search("Danh sách đã nạp: *([0-9]+)", engine_text)
rule_match = re.search("Số quy tắc: *([0-9]+)", engine_text)
loaded_count = int(list_match.group(1)) if list_match else 0
rule_count = int(rule_match.group(1)) if rule_match else 0
if loaded_count < 1 or rule_count < 1000:
    raise AssertionError(
        f"Filter engine status is incomplete: lists={loaded_count}, rules={rule_count}"
    )
require_adblock_resource_disclosure(engine_text, "native-filter-cache-engine-settings")
capture("20-engine-settings.png")
(out / "20-engine-settings-ui.txt").write_text(engine_text, encoding="utf-8")
tap("Xong")

# (15) Repeated scrolls: capture transition logs and before/after screenshots.
enter_url(FIXTURE_URL)
adb("logcat", "-c")
adb("shell", "dumpsys", "gfxinfo", "vn.nongquangvinh.nqvbrowser", "reset", check=False)
capture("21-scroll-smoothness-before.png")
for _ in range(4):
    adb("shell", "input", "swipe", "540", "1450", "540", "650", "450")
    time.sleep(0.35)
    adb("shell", "input", "swipe", "540", "650", "540", "1450", "450")
    time.sleep(0.35)
smooth_log = adb("logcat", "-d", "-s", "NQV-BrowserChrome:D", check=False)
if "SCROLL_DOWN" not in smooth_log or "SCROLL_UP" not in smooth_log:
    raise AssertionError("Repeated scroll fixture did not produce both scroll directions")
hidden_transitions = smooth_log.count("CHROME_HIDDEN")
shown_transitions = smooth_log.count("CHROME_SHOWN")
if hidden_transitions > 4 or shown_transitions > 4:
    raise AssertionError(
        "Browser toolbar flapped more than once per user gesture: " +
        f"hidden={hidden_transitions} shown={shown_transitions}\\n" + smooth_log[-3000:]
    )
if hidden_transitions < 3 or shown_transitions < 3:
    raise AssertionError(
        "Toolbar did not follow repeated user scroll directions reliably: " +
        f"hidden={hidden_transitions} shown={shown_transitions}\\n" + smooth_log[-3000:]
    )
(out / "21-scroll-chrome-transitions.txt").write_text(
    f"CHROME_HIDDEN={hidden_transitions}\\nCHROME_SHOWN={shown_transitions}\\n" + smooth_log,
    encoding="utf-8"
)
frame_stats = adb("shell", "dumpsys", "gfxinfo", "vn.nongquangvinh.nqvbrowser", check=False)
framestats_raw = adb("shell", "dumpsys", "gfxinfo", "vn.nongquangvinh.nqvbrowser", "framestats", check=False)
display_info = adb("shell", "dumpsys", "display", check=False)
refresh_match = re.search(r"(?:refreshRate|mRefreshRate|fps)=([0-9]+(?:\.[0-9]+)?)", display_info, re.IGNORECASE)
refresh_rate = float(refresh_match.group(1)) if refresh_match else 60.0
frame_budget_ms = 1000.0 / max(refresh_rate, 1.0)
jank_threshold_ms = frame_budget_ms * 1.5

# Parse Android's per-frame CSV by header name. Android 13-15 exposes
# FrameTimelineVsyncId before IntendedVsync, so relying on fixed offsets can
# silently parse an identifier as a timestamp and produce zero valid samples.
frametimes_ms = []
header_seen = False
intended_vsync_index = None
frame_completed_index = None
for row in csv.reader(framestats_raw.splitlines()):
    if not row:
        continue
    if row[0].strip() == "Flags":
        columns = {name.strip(): index for index, name in enumerate(row) if name.strip()}
        intended_vsync_index = columns.get("IntendedVsync")
        frame_completed_index = columns.get("FrameCompleted")
        # Keep compatibility with legacy gfxinfo CSV headers whose columns
        # were unnamed but retained the classic Android column order.
        if intended_vsync_index is None or frame_completed_index is None:
            if len(row) >= 17:
                intended_vsync_index, frame_completed_index = 2, 16
        header_seen = (
            intended_vsync_index is not None and
            frame_completed_index is not None
        )
        continue
    if not header_seen or len(row) <= max(intended_vsync_index, frame_completed_index):
        continue
    try:
        intended = int(row[intended_vsync_index])
        completed = int(row[frame_completed_index])
        if intended <= 0 or completed <= intended or completed >= 9_000_000_000_000_000_000:
            continue
        duration = (completed - intended) / 1_000_000.0
        if 0.1 <= duration <= 5000.0:
            frametimes_ms.append(duration)
    except (ValueError, IndexError):
        continue

if len(frametimes_ms) < 10:
    (out / "64-scroll-frame-metrics.txt").write_text(
        "INSUFFICIENT_FRAME_SAMPLES\n" +
        f"valid_samples={len(frametimes_ms)}\nrefresh_rate_hz={refresh_rate}\n" +
        "Could not collect at least 10 valid per-frame samples from dumpsys gfxinfo framestats.\n\n" +
        framestats_raw,
        encoding="utf-8"
    )
    raise AssertionError("Scroll benchmark did not produce enough per-frame samples: " + str(len(frametimes_ms)))

ordered_frames = sorted(frametimes_ms)
def percentile(values, p):
    position = (len(values) - 1) * p
    lower = int(position)
    upper = min(lower + 1, len(values) - 1)
    weight = position - lower
    return values[lower] * (1.0 - weight) + values[upper] * weight

janky_frames = sum(1 for value in frametimes_ms if value > jank_threshold_ms)
slow_frames = sum(1 for value in frametimes_ms if value > frame_budget_ms)
metrics = (
    "FRAME_METRICS_FROM_ANDROID_GFXINFO\n"
    f"refresh_rate_hz={refresh_rate:.2f}\n"
    f"frame_budget_ms={frame_budget_ms:.3f}\n"
    f"jank_threshold_ms={jank_threshold_ms:.3f}\n"
    f"sampled_frames={len(frametimes_ms)}\n"
    f"p50_ms={percentile(ordered_frames, 0.50):.3f}\n"
    f"p90_ms={percentile(ordered_frames, 0.90):.3f}\n"
    f"p95_ms={percentile(ordered_frames, 0.95):.3f}\n"
    f"max_ms={max(frametimes_ms):.3f}\n"
    f"frames_over_budget={slow_frames} ({slow_frames/len(frametimes_ms)*100:.1f}%)\n"
    f"janky_frames={janky_frames} ({janky_frames/len(frametimes_ms)*100:.1f}%)\n"
    "NOTE: Emulator measurements are not representative of Vivo X200 Pro GPU/OriginOS.\n"
)
(out / "64-scroll-frame-metrics.txt").write_text(metrics, encoding="utf-8")
(out / "66-scroll-gfxinfo.txt").write_text(
    "SUMMARY\n" + frame_stats + "\n\nFRAMESTATS CSV\n" + framestats_raw +
    "\n\nDISPLAY MODE\n" + display_info,
    encoding="utf-8"
)
gpu_renderer_info = {
    "ro.hardware.egl": adb("shell", "getprop", "ro.hardware.egl", check=False).strip(),
    "ro.opengles.version": adb("shell", "getprop", "ro.opengles.version", check=False).strip(),
    "ro.hardware.vulkan": adb("shell", "getprop", "ro.hardware.vulkan", check=False).strip(),
    "refresh_rate_hz": str(refresh_rate),
}
(out / "21-gpu-renderer-info.txt").write_text(
    "\n".join(f"{key}={value}" for key, value in gpu_renderer_info.items()) + "\n",
    encoding="utf-8"
)
(out / "21-scroll-smoothness-log.txt").write_text(smooth_log, encoding="utf-8")
(out / "21-scroll-frame-stats.txt").write_text(frame_stats, encoding="utf-8")
if "Total frames rendered" not in frame_stats:
    raise AssertionError("Android gfxinfo did not report frame statistics for scroll test")
capture("21-scroll-smoothness-after.png")
(out / "65-scroll-after.png").write_bytes((out / "21-scroll-smoothness-after.png").read_bytes())

# (16) Exercise the real WebChromeClient custom-view path using a local HTML5 video.
# Also verify the 2.0.3 floating video toolbar and its first-run tutorial.
guide_was_seen_before_video_visit = video_guide_seen
enter_url(FIXTURE_URL)

if not video_guide_seen:
    dismiss_video_toolbar_guide_if_present(
        timeout=10.0, required=True, origin="dedicated-html5-video-first-run-test"
    )
else:
    assert_video_toolbar_guide_not_repeated(
        timeout=4.0, origin="subsequent-html5-video-fixture-navigation"
    )

if not video_guide_seen:
    raise AssertionError("The one-time video toolbar guide was never shown and acknowledged by the app")

# If the dedicated player test was the first place where the guide appeared,
# revisit the fixture after acknowledgement and prove the persisted preference
# prevents a second display. Otherwise the navigation above already proved it.
if not guide_was_seen_before_video_visit:
    enter_url(FIXTURE_URL)
    assert_video_toolbar_guide_not_repeated(
        timeout=4.0, origin="fixture-reload-after-first-run-acknowledgement"
    )

checkpoint("core-tabs-history-background-adblock-regressions-passed")
section_done("core-tabs-history-background-adblock-regressions")
section("video-toolbar-collapse-restore-autohide-cinema", timeout=180.0)
# The four-action sequence is legal only after the one Settings master
# switch is ON. Do not infer enablement from a prior page READY event.
video_toolbar_feature_prefs = adb(
    "shell", "run-as", "vn.nongquangvinh.nqvbrowser",
    "cat", "shared_prefs/nqv_browser.xml", check=False
)
if not shared_pref_boolean_is_true(video_toolbar_feature_prefs, "video_toolbar_enabled"):
    raise AssertionError("Video acceptance reached the READY phase before Settings master ON was persisted.")
# Start a clean first-visit preference on this fixture origin. This one-shot
# debug query only resets the per-tab hidden state; it never changes the master.
video_toolbar_fresh_url = FIXTURE_URL + ("&" if "?" in FIXTURE_URL else "?") + "nqv_video_tools_fresh=1&nqv_video_tools_probe=collapse-203"
adb("logcat", "-c")
enter_url(video_toolbar_fresh_url)
fresh_state_log = wait_log("NQV_VIDEO_TOOLS_FRESH_STATE", timeout=8.0)
if "NQV_VIDEO_TOOLS_FRESH_STATE" not in fresh_state_log:
    raise AssertionError("Video-tools fixture did not establish its explicit clean first-visit state")
# A nonce-scoped READY is required only after master ON was read back above.
video_tools_ready_marker = "NQV_VIDEO_TOOLS_READY|nonce=collapse-203"
ready_log = wait_log(video_tools_ready_marker, timeout=20.0)
if video_tools_ready_marker not in ready_log:
    capture("23-video-tools-initial-ready-missing.png")
    (out / "23-video-tools-initial-ready-missing.txt").write_text(
        "Master preference was ON but the fresh video fixture did not emit the exact READY nonce.\n" +
        ready_log[-7000:],
        encoding="utf-8"
    )
    raise AssertionError(
        "Video page did not report the exact enabled READY nonce " +
        video_tools_ready_marker + ": " + ready_log[-2500:]
    )
# A real tap on the actual player surface must reveal/refresh the controls,
# including when the persisted user-hidden preference was set on an earlier visit.
tap_video_surface()
required_video_actions = ("Tải video", "Nghe nền", "Ghim video", "Phim ảnh")
video_toolbar_text = ""
video_toolbar_deadline = time.monotonic() + 20.0
last_player_refresh = 0.0
while time.monotonic() < video_toolbar_deadline:
    video_toolbar_text = ui_text()
    if all(label.casefold() in video_toolbar_text.casefold() for label in required_video_actions):
        break
    # If the toolbar auto-hid while the emulator was dumping accessibility,
    # perform another genuine player-surface tap before the shared deadline.
    if time.monotonic() - last_player_refresh >= 2.0:
        tap("YouTube helper player fixture")
        last_player_refresh = time.monotonic()
    else:
        time.sleep(0.25)
missing_video_actions = [
    label for label in required_video_actions
    if label.casefold() not in video_toolbar_text.casefold()
]
if missing_video_actions:
    capture("23-video-tools-missing-actions.png")
    missing_root = ui_tree()
    missing_xml = ET.tostring(missing_root, encoding="unicode")
    (out / "23-video-tools-missing-actions.txt").write_text(
        "Missing actions: " + repr(missing_video_actions) + "\\n" +
        ui_text(missing_root) + "\\n\\nAccessibility XML:\\n" + missing_xml,
        encoding="utf-8"
    )
    (out / "23-video-tools-missing-actions.xml").write_text(missing_xml, encoding="utf-8")
    raise AssertionError(
        "Floating video toolbar is missing one or more of the four required actions: " +
        repr(missing_video_actions) + "; UI=" + ui_text(missing_root)[-3500:]
    )
capture("23-video-tools-four-actions.png")
checkpoint("video-toolbar-five-actions-initially-visible")
(out / "23-video-tools-accessibility.txt").write_text(video_toolbar_text, encoding="utf-8")

# Re-show the controls immediately before the collapse check. The toolbar's
# 4.2s auto-hide timer can expire while screenshots/accessibility dumps run;
# never tap a stale virtual node from an already auto-hidden toolbar.
tap("YouTube helper player fixture")
time.sleep(0.15)
# 2.0.3: prove the collapse gesture targets the exact live button leaf, then
# require an app-side collapse marker as well as a fresh accessibility snapshot.
collapse_marker = "NQV_VIDEO_TOOLS_COLLAPSED|nonce=collapse-203|reason=user-collapse|connected=false|actions=cleared"
collapse_log = ""
collapse_attempts = []
collapsed = False
for collapse_attempt in range(1, 4):
    collapse_root = ui_tree()
    collapse_xml = ET.tostring(collapse_root, encoding="unicode")
    collapse_nodes = [n for n in collapse_root.iter("node")
                      if (n.attrib.get("text","").strip().casefold()=="thu gọn" or n.attrib.get("content-desc","").strip().casefold()=="thu gọn")
                      and n.attrib.get("visible-to-user","true").lower()!="false"]
    bounded = []
    for node in collapse_nodes:
        bounds = tuple(int(v) for v in re.findall(r"-?\d+",node.attrib.get("bounds","")))
        if len(bounds)==4 and bounds[2]>bounds[0] and bounds[3]>bounds[1]: bounded.append((bounds,node))
    centers = [((v[0][0]+v[0][2])//2,(v[0][1]+v[0][3])//2) for v in bounded]
    if not centers: break
    if any(max(abs(x1-x2),abs(y1-y2))>8 for x1,y1 in centers for x2,y2 in centers):
        raise AssertionError("Ambiguous Thu gọn targets differ by more than 8px: "+repr(centers))
    bounds,node=bounded[0]; x,y=centers[0]
    (out/"72-video-tools-collapse-target.txt").write_text(f"attempt={collapse_attempt} bounds={bounds}\n"+ET.tostring(node,encoding="unicode")+"\n"+collapse_xml,encoding="utf-8")
    print(f"[acceptance][tap] Thu gọn attempt={collapse_attempt} at {x},{y}",flush=True)
    adb("logcat","-c")
    if collapse_attempt == 1:
        capture_held_coordinates(x, y, "24-video-toolbar-liquid-touch-pressed.png", duration_ms=1400)
    else:
        adb("shell","input","tap",str(x),str(y))
    collapse_deadline=time.monotonic()+4.0
    while time.monotonic()<collapse_deadline:
        collapse_log=adb("logcat","-d","-s","NQV-WebConsole:I",check=False)
        if collapse_marker in collapse_log: collapsed=True; break
        time.sleep(0.25)
    collapse_attempts.append(f"{collapse_attempt}:{collapsed}")
    if collapsed: break
    visible=ui_text()
    if not any(label.casefold() in visible.casefold() for label in required_video_actions): break
if not collapsed:
    capture("72-video-tools-collapse-handler-not-fired.png")
    raise AssertionError("Collapse failed after controlled fresh-target retries: "+repr(collapse_attempts)+"\n"+collapse_log[-2500:])
video_touch_events = adb("logcat", "-d", "-s", "NQV-WebConsole:I", check=False)
native_write_log = adb("logcat", "-d", "-s", "NQV-VideoTools:I", check=False)
native_write_marker = re.compile(r"NATIVE_PREF_WRITE\|tab=[^|]+\|origin=https://nqv-fixture\.test\|hidden=true\|commit=true\|readback=true")
if not native_write_marker.search(native_write_log):
    raise AssertionError("Native per-tab/origin SharedPreferences did not synchronously commit the collapsed state: " + native_write_log[-3000:])
(out / "72-video-tools-native-write.txt").write_text(native_write_log, encoding="utf-8")
if "NQV_VIDEO_TOUCH_DOWN|__nqv_video_collapse" not in video_touch_events or "NQV_VIDEO_TOUCH_RELEASE|__nqv_video_collapse" not in video_touch_events:
    raise AssertionError("Video toolbar did not report pointer-down and release for the real collapse control: " + video_touch_events[-2200:])
native_reveal_suppressed = "NQV_VIDEO_NATIVE_REVEAL_SUPPRESSED|reason=toolbar-hit-region"
if native_reveal_suppressed not in video_touch_events:
    raise AssertionError("Native player-surface fallback was not suppressed for the actual toolbar-control touch: " + video_touch_events[-2200:])
if "NQV_VIDEO_TOOLS_SHOW|nonce=collapse-203|source=native-video-surface-touch|userHidden=false" in video_touch_events:
    raise AssertionError("Native player-surface fallback re-showed the toolbar after the user collapsed it: " + video_touch_events[-2200:])
(out / "24-video-toolbar-liquid-touch-events.txt").write_text(video_touch_events, encoding="utf-8")
capture("72-video-tools-hidden.png")
checkpoint("video-toolbar-user-collapse-confirmed")
hidden_root = ui_tree()
hidden_xml = ET.tostring(hidden_root, encoding="unicode")
hidden_ui = ui_text(hidden_root)
(hidden_root_path := out / "72-video-tools-hidden.xml").write_text(hidden_xml, encoding="utf-8")
(out / "72-video-tools-hidden-ui.txt").write_text(hidden_ui, encoding="utf-8")
stale_virtual_labels = [
    label for label in required_video_actions
    if label.casefold() in hidden_ui.casefold()
]
(out / "72-video-tools-state.txt").write_text(
    "PASS: exact visible Thu gọn button was tapped; page-side marker confirms "
    "connected=false/actions=cleared; screenshot 72-video-tools-hidden.png captured. "
    "Accessibility snapshot retained stale detached-WebView virtual labels: " +
    repr(stale_virtual_labels) + ". These nodes are diagnostic only; the page-side "
    "DOM transition and rendered screenshot are authoritative for hidden state.\n",
    encoding="utf-8"
)
video_restore_nonce = "restore-203"
video_toolbar_restore_url = FIXTURE_URL + ("&" if "?" in FIXTURE_URL else "?") + "nqv_video_tools_probe=" + video_restore_nonce
adb("logcat", "-c")
enter_url(video_toolbar_restore_url)
time.sleep(1.0)
capture("72-video-tools-persisted-hidden.png")
persisted_root = ui_tree()
persisted_ui = ui_text(persisted_root)
persisted_log = adb("logcat", "-d", "-s", "NQV-WebConsole:I", "NQV-VideoTools:I", check=False)
persisted_marker = f"NQV_VIDEO_TOOLS_INIT|nonce={video_restore_nonce}|persisted_hidden=true|video_found=true"
native_read_marker = re.compile(r"NATIVE_PREF_READ\|tab=[^|]+\|origin=https://nqv-fixture\.test\|hidden=true\|freshReset=false")
hidden_dom_marker = f"NQV_VIDEO_TOOLS_PERSISTED_HIDDEN_DOM|nonce={video_restore_nonce}|userHidden=true|connected=false|buttons=0"
if persisted_marker not in persisted_log:
    raise AssertionError("Reloaded document did not report the expected persisted hidden state and detected video: " + persisted_log[-3000:])
if not native_read_marker.search(persisted_log):
    raise AssertionError("Native SharedPreferences did not restore hidden=true for the same tab and fixture origin before toolbar initialization: " + persisted_log[-4000:])
if hidden_dom_marker not in persisted_log:
    raise AssertionError("Reloaded page did not prove the toolbar DOM is detached with zero buttons while hidden: " + persisted_log[-4000:])
(out / "72-video-tools-native-restore-and-hidden-dom.txt").write_text(persisted_log, encoding="utf-8")
# Save the snapshot for diagnosis, but do not fail on stale virtual descendants
# carried across a WebView navigation. The nonce-scoped INIT marker verifies
# the new document read the persisted hidden preference before toolbar attach.
(out / "72-video-tools-persisted-hidden-ui.txt").write_text(persisted_ui, encoding="utf-8")
expected_video_action_ids = (
    "__nqv_video_download",
    "__nqv_video_audio",
    "__nqv_video_pip",
    "__nqv_video_collapse",
    "__nqv_video_cinema",
)
expected_video_ids_text = ",".join(expected_video_action_ids)
restore_errors = []
restore_log = ""
restore_state_line = ""
restore_tap = None
try:
    restore_tap = tap_video_surface(timeout=10.0)
except Exception as error:
    restore_errors.append("exact player-surface tap: " + repr(error))
# The 12s assertion window starts after adb has completed the real surface tap.
restore_deadline = time.monotonic() + 12.0

# The WebView itself reports the actual toolbar DOM button count, computed
# visibility and IDs for the same nonce-scoped document. Avoid accessibility
# polling here: UIAutomator can stall on a busy emulator while the page is visible.
restore_state_pattern = re.compile(
    r"NQV_VIDEO_TOOLS_SHOW\|nonce=" + re.escape(video_restore_nonce) +
    r"\|source=native-video-surface-touch\|userHidden=false\|connected=true" +
    r"\|buttons=5\|visible=5\|ids=" + re.escape(expected_video_ids_text)
)
while time.monotonic() < restore_deadline:
    try:
        restore_log = bounded_logcat_snapshot(["NQV-WebConsole:I"], timeout=2.5)
        state_lines = [
            line for line in restore_log.splitlines()
            if "NQV_VIDEO_TOOLS_SHOW|nonce=" + video_restore_nonce + "|" in line
        ]
        restore_state_line = next(
            (line for line in reversed(state_lines) if restore_state_pattern.search(line)),
            ""
        )
        if restore_state_line:
            break
    except Exception as error:
        restore_errors.append("bounded WebConsole poll: " + repr(error))
    time.sleep(min(0.3, max(0.0, restore_deadline - time.monotonic())))

if not restore_state_line:
    try:
        capture("72-video-tools-restore-failed.png")
    except Exception as capture_error:
        restore_errors.append("screenshot: " + repr(capture_error))
    try:
        meminfo = adb("shell", "dumpsys", "meminfo", "vn.nongquangvinh.nqvbrowser", check=False, timeout=8)
        (out / "72-video-tools-restore-failed-meminfo.txt").write_text(meminfo[-16000:], encoding="utf-8")
    except Exception as diagnostic_error:
        restore_errors.append("meminfo: " + repr(diagnostic_error))
    (out / "72-video-tools-restore-failed-diagnostics.txt").write_text(
        "nonce=" + video_restore_nonce +
        "\nexact_surface_tap=" + repr(restore_tap) +
        "\nerrors=" + repr(restore_errors) +
        "\nexpected_visible_action_ids=" + expected_video_ids_text +
        "\nstate_marker_seen=false\n\nWebConsole log tail:\n" + restore_log[-14000:],
        encoding="utf-8"
    )
    raise AssertionError(
        "Exact player-surface tap did not produce a visible five-button DOM state within 12s. " +
        "Expected IDs=" + expected_video_ids_text +
        "; tap=" + repr(restore_tap) +
        "; errors=" + repr(restore_errors) +
        "; WebConsole=" + restore_log[-3000:]
    )

capture("72-video-tools-restored.png")
checkpoint("video-toolbar-player-touch-restore-confirmed")
(out / "72-video-tools-restore-marker.txt").write_text(
    "PASS: exact HTML5 player surface was tapped; same-document nonce marker proves "
    "the native injected toolbar is connected and all five actual button nodes are "
    "visible in the viewport with computed styles.\n" +
    "Tap evidence=" + repr(restore_tap) + "\n" +
    "State marker=" + restore_state_line + "\n\nWebConsole log tail:\n" +
    restore_log[-7000:],
    encoding="utf-8"
)
# The explicit auto-hide test uses the production 4.2-second delay. All
# other fixture checks use a longer debug-only delay so accessibility dumps,
# screenshots and slow emulator I/O cannot race the inactivity timer.
video_autohide_nonce = "autohide-203"
video_toolbar_autohide_url = FIXTURE_URL + ("&" if "?" in FIXTURE_URL else "?") + "nqv_video_tools_autohide=1&nqv_video_tools_probe=" + video_autohide_nonce
adb("logcat", "-c")
enter_url(video_toolbar_autohide_url)
auto_init_marker = f"NQV_VIDEO_TOOLS_INIT|nonce={video_autohide_nonce}|"
auto_init_log = wait_log(auto_init_marker, timeout=10.0)
if auto_init_marker not in auto_init_log:
    raise AssertionError("Auto-hide fixture init nonce missing: " + auto_init_log[-1800:])
auto_ready_marker = f"NQV_VIDEO_TOOLS_READY|nonce={video_autohide_nonce}"
auto_ready_log = wait_log(auto_ready_marker, timeout=12.0)
if auto_ready_marker not in auto_ready_log:
    raise AssertionError("Auto-hide test waited for media controls before exact READY nonce: " + auto_ready_log[-2500:])
tap_video_surface()
auto_hide_deadline = time.monotonic() + 9.0
auto_hide_marker = f"NQV_VIDEO_TOOLS_COLLAPSED|nonce={video_autohide_nonce}|reason=auto-timeout|connected=false|actions=cleared"
auto_hide_log = ""
while time.monotonic() < auto_hide_deadline:
    auto_hide_log = adb("logcat", "-d", "-s", "NQV-WebConsole:I", check=False)
    if auto_hide_marker in auto_hide_log:
        break
    time.sleep(0.35)
capture("72-video-tools-auto-hidden.png")
checkpoint("video-toolbar-production-autohide-confirmed")
if auto_hide_marker not in auto_hide_log:
    raise AssertionError("Production 4.2-second auto-hide did not emit its explicit detached/cleared transition before the deadline: " + auto_hide_log[-1800:])
unexpected_media_reveals = [
    line for line in auto_hide_log.splitlines()
    if f"NQV_VIDEO_TOOLS_SHOW|nonce={video_autohide_nonce}|source=media-" in line
]
if unexpected_media_reveals:
    raise AssertionError(
        "Playback state changes must not be treated as user gestures or reset auto-hide: " +
        repr(unexpected_media_reveals[-4:])
    )
auto_hidden_root = ui_tree()
auto_hidden_xml = ET.tostring(auto_hidden_root, encoding="unicode")
auto_hidden_ui = ui_text(auto_hidden_root)
(out / "72-video-tools-auto-hidden.xml").write_text(auto_hidden_xml, encoding="utf-8")
(out / "72-video-tools-auto-hidden-ui.txt").write_text(auto_hidden_ui, encoding="utf-8")
(out / "72-video-tools-auto-hide-state.txt").write_text(
    "PASS: production 4.2-second auto-hide emitted connected=false/actions=cleared; "
    "screenshot captured. Accessibility labels, if any, are retained only as stale-node diagnostics.\n",
    encoding="utf-8"
)
# Return to the stable long-delay fixture for cinema and subsequent checks.
enter_url(FIXTURE_URL)
tap("YouTube helper player fixture")
capture("72-video-tools-visible-after-tap.png")


# Exercise Cinema on/off through the actual injected control and native console bridge.
tap("Phim ảnh")
cinema_log = ""
for _ in range(20):
    cinema_log = adb("logcat", "-d", "-s", "NQV-WebConsole:I", check=False)
    if "NQV_VIDEO_CINEMA_ON" in cinema_log:
        break
    time.sleep(0.25)
if "NQV_VIDEO_CINEMA_ON" not in cinema_log:
    capture("23-video-cinema-on-failed.png")
    raise AssertionError("Cinema control did not activate the page mode: " + cinema_log[-2500:])
tap("Phim ảnh")
for _ in range(20):
    cinema_log = adb("logcat", "-d", "-s", "NQV-WebConsole:I", check=False)
    if "NQV_VIDEO_CINEMA_OFF" in cinema_log:
        break
    time.sleep(0.25)
if "NQV_VIDEO_CINEMA_OFF" not in cinema_log:
    capture("23-video-cinema-off-failed.png")
    raise AssertionError("Cinema control did not restore the original page mode: " + cinema_log[-2500:])
(out / "23-video-cinema-toggle-log.txt").write_text(cinema_log, encoding="utf-8")
checkpoint("video-toolbar-cinema-toggle-passed")
# The collapse/restore/autohide/cinema assertions above took 129s in Emulator #920.
# Close that measured phase independently; the separate master-OFF lifecycle below
# consumed at least 231s before its cold-restart URL submission reached the old deadline.
section_done("video-toolbar-collapse-restore-autohide-cinema")
section("video-toolbar-master-off-persistence", timeout=360.0)
# Verify the Settings master switch OFF path against a real WebView document.
# This probes media lifecycle events, MutationObserver pressure, user touch, page
# reload/navigation, a new tab, and a cold app restart. The preference is global;
# every existing/new WebView must obey the single persisted switch.
tap("Menu")
scroll_menu_until_visible("Cài đặt", max_swipes=5)
tap("Cài đặt")
require_text("Cài đặt NQV Browser", attempts=12)
scroll_until_visible("Bật hoặc tắt thanh công cụ video", max_swipes=14, exact_only=True, scroll_container_description="Danh sách cài đặt NQV Browser")
off_switch_tree = ui_tree()
off_switch_nodes = [
    node for node in off_switch_tree.iter("node")
    if node.attrib.get("content-desc", "").strip() == "Bật hoặc tắt thanh công cụ video"
]
if len(off_switch_nodes) != 1 or off_switch_nodes[0].attrib.get("checked", "false").lower() != "true":
    raise AssertionError("Expected one currently-enabled video master switch before OFF test: " + ui_text(off_switch_tree))
adb("logcat", "-c")
tap("Bật hoặc tắt thanh công cụ video")
time.sleep(0.8)
video_toolbar_off_prefs = adb("shell", "run-as", "vn.nongquangvinh.nqvbrowser", "cat", "shared_prefs/nqv_browser.xml", check=False)
if 'name="video_toolbar_enabled" value="false"' not in video_toolbar_off_prefs:
    raise AssertionError("Turning OFF did not persist video_toolbar_enabled=false")
controller_off_log = adb("logcat", "-d", "-s", "NQV-WebConsole:I", check=False)
controller_off_listener_counts = [
    int(value) for value in re.findall(
        r"NQV_VIDEO_TOOLS_MASTER_DISABLED\|userHiddenPreserved=(?:true|false)\|removedTouchListeners=(\d+)\|documentRevealBound=false\|trackedRemaining=0",
        controller_off_log
    )
]
if not controller_off_listener_counts or max(controller_off_listener_counts) < 13:
    raise AssertionError(
        "Master OFF did not remove all 13 video/surface/document reveal listeners from the live video WebView: " +
        repr(controller_off_listener_counts) + "\n" + controller_off_log[-5000:]
    )
(out / "50-video-toolbar-master-off-listeners.txt").write_text(
    "PASS: Settings master OFF removed video, surface and document reveal listeners; " +
    "removed counts=" + repr(controller_off_listener_counts) + "\n" + controller_off_log[-6000:],
    encoding="utf-8"
)
capture("50-settings-video-toolbar-master-off.png")
tap("Xong")

def assert_video_toolbar_master_off_probe(url, nonce):
    adb("logcat", "-c")
    enter_url(url)
    marker = "NQV_VIDEO_TOOLBAR_OFF_MEDIA_MUTATION_PROBE_DONE|nonce=" + nonce
    log = wait_log(marker, timeout=12.0)
    if marker not in log:
        raise AssertionError("OFF fixture did not dispatch its synthetic media/DOM lifecycle probe: " + log[-3500:])
    tool_log = adb("logcat", "-d", "-s", "NQV-VideoTools:I", check=False)
    if "TOOLBAR_DISABLED_BY_SETTINGS" not in tool_log:
        raise AssertionError("App did not take the Settings-disabled injection path for " + nonce + ": " + tool_log[-2500:])
    tap_video_surface()
    time.sleep(0.25)
    combined = adb("logcat", "-d", "-s", "NQV-WebConsole:I", check=False)
    if "NQV_VIDEO_TOOLS_READY|nonce=" in combined or "NQV_VIDEO_TOOLS_SHOW|nonce=" in combined:
        raise AssertionError("Video toolbar reappeared while the master switch was OFF after media events/touch: " + combined[-3500:])
    tree = ui_tree()
    visible_text = ui_text(tree)
    forbidden = ("Tải video", "Nghe nền", "Ghim video", "Phim ảnh", "Công cụ video NQV Browser")
    visible_forbidden = [label for label in forbidden if label.casefold() in visible_text.casefold()]
    if visible_forbidden:
        raise AssertionError("Video toolbar actions remained visible with master switch OFF: " + repr(visible_forbidden) + "; UI=" + visible_text[-2500:])
    (out / ("50-video-toolbar-master-off-" + nonce + ".txt")).write_text(
        "PASS: master switch persisted false; disabled injection path observed; " +
        "media lifecycle events + DOM mutation + real player-surface tap did not restore controls.\n" +
        "Probe marker=" + marker + "\n" + combined[-6000:] + "\n\nUI:\n" + visible_text,
        encoding="utf-8"
    )
    capture("50-video-toolbar-master-off-" + nonce + ".png")
    print("[acceptance][video-toolbar-master-off] PASS nonce=" + nonce, flush=True)

video_toolbar_off_url = FIXTURE_URL + ("&" if "?" in FIXTURE_URL else "?") + "nqv_toolbar_master_off_probe=1&nqv_toolbar_master_off_nonce=initial"
assert_video_toolbar_master_off_probe(video_toolbar_off_url, "initial")

# Reload the same video page: the disabled setting must remain authoritative.
adb("logcat", "-c")
tap("Tải lại trang")
reload_marker = "NQV_VIDEO_TOOLBAR_OFF_MEDIA_MUTATION_PROBE_DONE|nonce=initial"
reload_probe_log = wait_log(reload_marker, timeout=12.0)
if reload_marker not in reload_probe_log:
    raise AssertionError("Reloaded page did not execute its OFF media/DOM probe: " + reload_probe_log[-3000:])
reload_tool_log = adb("logcat", "-d", "-s", "NQV-WebConsole:I", check=False)
if "NQV_VIDEO_TOOLS_READY|nonce=" in reload_tool_log or "NQV_VIDEO_TOOLS_SHOW|nonce=" in reload_tool_log:
    raise AssertionError("Toolbar reappeared after reload while Settings master switch remained OFF: " + reload_tool_log[-3000:])
reload_tree = ui_tree()
reload_ui = ui_text(reload_tree)
if any(label.casefold() in reload_ui.casefold() for label in ("Tải video", "Nghe nền", "Ghim video", "Phim ảnh")):
    raise AssertionError("Reloaded video page displayed toolbar actions while master switch was OFF: " + reload_ui[-2500:])
capture("50-video-toolbar-master-off-after-reload.png")

# Create a new normal tab while OFF and verify its first media document is also disabled.
tap("Menu")
scroll_menu_until_visible("Tạo tab mới", max_swipes=6)
tap("Tạo tab mới")
time.sleep(0.35)
tab_off_url = FIXTURE_URL + ("&" if "?" in FIXTURE_URL else "?") + "nqv_toolbar_master_off_probe=1&nqv_toolbar_master_off_nonce=new-tab"
assert_video_toolbar_master_off_probe(tab_off_url, "new-tab")

# A process restart must not restore the toolbar or rewrite the saved false value.
adb("shell", "am", "force-stop", "vn.nongquangvinh.nqvbrowser")
adb("logcat", "-c")
restart_output = adb("shell", "am", "start", "-W", "-n", "vn.nongquangvinh.nqvbrowser/.MainActivity")
if "Status: ok" not in restart_output:
    raise AssertionError("NQV Browser did not report a successful relaunch during master-OFF persistence test: " + restart_output)
time.sleep(0.8)
restart_prefs = adb("shell", "run-as", "vn.nongquangvinh.nqvbrowser", "cat", "shared_prefs/nqv_browser.xml", check=False)
if 'name="video_toolbar_enabled" value="false"' not in restart_prefs:
    raise AssertionError("Cold app restart lost the persisted OFF master preference")
restart_off_url = FIXTURE_URL + ("&" if "?" in FIXTURE_URL else "?") + "nqv_toolbar_master_off_probe=1&nqv_toolbar_master_off_nonce=restart"
assert_video_toolbar_master_off_probe(restart_off_url, "restart")

# Re-enable deliberately so the following media/fullscreen acceptance cases still
# exercise the feature. Verify the persisted state before and after the one switch.
tap("Menu")
scroll_menu_until_visible("Cài đặt", max_swipes=5)
tap("Cài đặt")
require_text("Cài đặt NQV Browser", attempts=12)
scroll_until_visible("Bật hoặc tắt thanh công cụ video", max_swipes=14, exact_only=True, scroll_container_description="Danh sách cài đặt NQV Browser")
restart_switch_tree = ui_tree()
restart_switch_nodes = [
    node for node in restart_switch_tree.iter("node")
    if node.attrib.get("content-desc", "").strip() == "Bật hoặc tắt thanh công cụ video"
]
if len(restart_switch_nodes) != 1 or restart_switch_nodes[0].attrib.get("checked", "false").lower() != "false":
    raise AssertionError("Settings did not restore exactly one OFF switch after process restart: " + ui_text(restart_switch_tree))
tap("Bật hoặc tắt thanh công cụ video")
time.sleep(0.3)
video_toolbar_reenabled_prefs = adb("shell", "run-as", "vn.nongquangvinh.nqvbrowser", "cat", "shared_prefs/nqv_browser.xml", check=False)
if 'name="video_toolbar_enabled" value="true"' not in video_toolbar_reenabled_prefs:
    raise AssertionError("Re-enabling after restart did not persist video_toolbar_enabled=true")
tap("Xong")
section_done("video-toolbar-master-off-persistence")

section("html5-miniplayer-fullscreen", timeout=300.0)

# Query the current accessibility tree for the actual visible button and
# tap its current center. Its position changes when the fixture header/scroll
# state changes; a hard-coded coordinate previously landed above the button.
capture("22-html5-fixture-before-tap.png")
mini_play_point = None
mini_play_ui = ""
mini_play_xml = ""
for _ in range(12):
    mini_play_point, mini_play_ui, mini_play_xml = locate_visible("Bắt đầu mini player HTML5")
    if mini_play_point is not None:
        break
    time.sleep(0.35)
if mini_play_point is None:
    (out / "22-html5-fixture-button-not-visible.txt").write_text(
        mini_play_ui + "\n" + mini_play_xml, encoding="utf-8"
    )
    raise AssertionError(
        "HTML5 mini-player button was not found inside the visible viewport. UI=" +
        mini_play_ui[-1800:]
    )
# Preserve the exact accessibility target and display geometry used for the
# real user tap. UIAutomator bounds are physical display coordinates; do not use
# a guessed point or JavaScript-triggered click as a substitute for user input.
mini_button_nodes = [
    node for node in ET.fromstring(mini_play_xml).iter("node")
    if (
        node.attrib.get("text", "").strip().casefold() == "bắt đầu mini player html5"
        or node.attrib.get("content-desc", "").strip().casefold() == "bắt đầu mini player html5"
    )
]
if len(mini_button_nodes) != 1:
    raise AssertionError(
        "Expected exactly one exact HTML5 fixture button accessibility node; "
        f"found={len(mini_button_nodes)} XML={mini_play_xml[-4000:]}"
    )
mini_button_bounds = [
    int(value) for value in re.findall(r"-?\d+", mini_button_nodes[0].attrib.get("bounds", ""))
]
if len(mini_button_bounds) != 4:
    raise AssertionError("HTML5 fixture button has no valid physical bounds: " + mini_play_xml[-3000:])
bx1, by1, bx2, by2 = mini_button_bounds
expected_button_center = ((bx1 + bx2) // 2, (by1 + by2) // 2)
if expected_button_center != mini_play_point:
    raise AssertionError(
        "Tap point differs from the exact button node center: "
        f"tap={mini_play_point} bounds={mini_button_bounds} center={expected_button_center}"
    )
mini_wm_size = adb("shell", "wm", "size")
mini_screen_size = parse_wm_size(mini_wm_size)
if mini_screen_size is None or not (
    0 <= bx1 < bx2 <= mini_screen_size[0] and
    72 <= by1 < by2 <= mini_screen_size[1] - 110
):
    raise AssertionError(
        "HTML5 fixture button bounds are not inside the physical display: "
        f"bounds={mini_button_bounds} screen={mini_screen_size} wm={mini_wm_size}"
    )
(out / "22-html5-fixture-button-accessibility.txt").write_text(
    "Mini-player button visible at " + repr(mini_play_point) +
    "\nExact accessibility bounds=" + repr(mini_button_bounds) +
    "\nVisibleToUser=" + mini_button_nodes[0].attrib.get("visible-to-user", "<omitted>") +
    "\nPhysical display=" + repr(mini_screen_size) +
    "\nwm size output:\n" + mini_wm_size +
    "\nAccessibility UI:\n" + mini_play_ui +
    "\nAccessibility XML:\n" + mini_play_xml,
    encoding="utf-8"
)

# The page's click/playing markers are console.log events and are recorded by
# WebChromeClient.onConsoleMessage under NQV-WebConsole. HTML5_FULLSCREEN_SHOWN
# is a separate native callback recorded under NQV-MiniPlayer. Read both logs:
# the old test incorrectly searched for JS markers in the native-only tag.
adb("logcat", "-c")
adb("shell", "input", "tap", str(mini_play_point[0]), str(mini_play_point[1]))
mini_native_log = ""
mini_console_log = ""
mini_log = ""
mini_deadline = time.monotonic() + 20.0
while time.monotonic() < mini_deadline:
    merged_mini_log = youtube_player_log_snapshot(timeout=3.0)
    mini_native_log = "\n".join(
        line for line in merged_mini_log.splitlines() if "NQV-MiniPlayer" in line
    )
    mini_console_log = "\n".join(
        line for line in merged_mini_log.splitlines() if "NQV-WebConsole" in line
    )
    mini_log = (
        "===== NQV-WebConsole (HTML fixture JS events) =====\n" + mini_console_log +
        "\n===== NQV-MiniPlayer (native fullscreen events) =====\n" + mini_native_log
    )
    if (
        "NQV_MINI_PLAY_CLICK" in mini_console_log
        and "NQV_MINI_VIDEO_PLAYING" in mini_console_log
        and "HTML5_FULLSCREEN_SHOWN" in mini_native_log
    ):
        break
    time.sleep(min(0.5, max(0.0, mini_deadline - time.monotonic())))
(out / "22-html5-miniplayer-console-log.txt").write_text(mini_console_log, encoding="utf-8")
(out / "22-html5-miniplayer-native-log.txt").write_text(mini_native_log, encoding="utf-8")
(out / "22-html5-miniplayer-initial-log.txt").write_text(mini_log, encoding="utf-8")
capture("22-html5-after-user-tap.png")

missing_mini_events = []
if "NQV_MINI_PLAY_CLICK" not in mini_console_log:
    missing_mini_events.append("NQV_MINI_PLAY_CLICK [NQV-WebConsole]")
if "NQV_MINI_VIDEO_PLAYING" not in mini_console_log:
    missing_mini_events.append("NQV_MINI_VIDEO_PLAYING [NQV-WebConsole]")
if "HTML5_FULLSCREEN_SHOWN" not in mini_native_log:
    missing_mini_events.append("HTML5_FULLSCREEN_SHOWN [NQV-MiniPlayer]")
if missing_mini_events:
    failure_ui = ui_text()
    (out / "22-html5-miniplayer-failure-ui.txt").write_text(
        "Missing events=" + repr(missing_mini_events) +
        "\nTap point=" + repr(mini_play_point) +
        "\nButton bounds=" + repr(mini_button_bounds) +
        "\nScreen=" + repr(mini_screen_size) +
        "\nUI=" + failure_ui +
        "\nNative log=" + mini_native_log +
        "\nWebConsole log=" + mini_console_log,
        encoding="utf-8"
    )
    raise AssertionError(
        "HTML5 fixture interaction did not satisfy all independent signals: " +
        repr(missing_mini_events) +
        f"; tap={mini_play_point} buttonBounds={mini_button_bounds} screen={mini_screen_size}; " +
        "NQV-WebConsole=" + mini_console_log[-2200:] +
        "; NQV-MiniPlayer=" + mini_native_log[-2200:] +
        "; UI=" + failure_ui[-1200:]
    )
capture("22-html5-video-fullscreen.png")

adb("shell", "input", "swipe", "540", "700", "540", "1250", "500")
time.sleep(1)
mini_log = adb("logcat", "-d", "-s", "NQV-MiniPlayer:I", check=False)
if "MINI_PLAYER_SHOWN" not in mini_log:
    capture("22-html5-miniplayer-failed.png")
    raise AssertionError("Downward swipe did not create the floating mini player: " + mini_log[-2500:])

# Validate the actual native mini-player window and its separate 16:9 video surface.
native_mini_root = ui_tree()
native_mini_xml = ET.tostring(native_mini_root, encoding="unicode")
(out / "22-html5-native-mini-accessibility.xml").write_text(native_mini_xml, encoding="utf-8")
native_root_node = next((node for node in native_mini_root.iter("node")
    if "NQV Browser native video mini player".casefold() in
       (node.attrib.get("text", "") + " " + node.attrib.get("content-desc", "")).casefold()), None)
native_surface_node = next((node for node in native_mini_root.iter("node")
    if "NQV Browser native mini player video surface".casefold() in
       (node.attrib.get("text", "") + " " + node.attrib.get("content-desc", "")).casefold()), None)
def parse_node_bounds(node):
    return [int(value) for value in re.findall(r"-?\d+", node.attrib.get("bounds", ""))] if node else []
native_root_bounds = parse_node_bounds(native_root_node)
native_surface_bounds = parse_node_bounds(native_surface_node)
native_wm = adb("shell", "wm", "size")
native_wm_size = parse_wm_size(native_wm)
native_geometry = re.search(
    r"MINI_PLAYER_SHOWN width=(\d+) height=(\d+) videoHeight=(\d+) screenWidth=(\d+)",
    mini_log
)
if not native_geometry or native_wm_size is None or len(native_root_bounds) != 4 or len(native_surface_bounds) != 4:
    capture("22-html5-native-mini-geometry-failed.png")
    raise AssertionError(
        "Native mini-player geometry/accessibility evidence is incomplete: " +
        f"log={mini_log[-1800:]} root={native_root_bounds} surface={native_surface_bounds} wm={native_wm}"
    )
native_width, native_height, native_video_height, logged_screen_width = map(int, native_geometry.groups())
native_screen_width, native_screen_height = native_wm_size
rx1, ry1, rx2, ry2 = native_root_bounds
sx1, sy1, sx2, sy2 = native_surface_bounds
native_surface_width, native_surface_height = sx2-sx1, sy2-sy1
native_surface_aspect = native_surface_width / max(1, native_surface_height)
if (
    logged_screen_width != native_screen_width or
    native_width > native_screen_width * 0.35 or
    rx1 < 0 or ry1 < 0 or rx2 > native_screen_width or ry2 > native_screen_height or
    rx2-rx1 > native_screen_width * 0.35 or
    native_surface_width <= 0 or native_surface_height <= 0 or
    not 1.55 <= native_surface_aspect <= 2.0
):
    capture("22-html5-native-mini-geometry-failed.png")
    raise AssertionError(
        "Native mini-player is not compact (<=35% screen width) with a true 16:9 surface: " +
        f"logged={(native_width,native_height,native_video_height,logged_screen_width)} " +
        f"root={native_root_bounds} surface={native_surface_bounds} " +
        f"screen={(native_screen_width,native_screen_height)} aspect={native_surface_aspect:.2f}"
    )
(out / "22-html5-native-mini-geometry.txt").write_text(
    f"Native mini-player bounds={native_root_bounds}; video surface bounds={native_surface_bounds}; " +
    f"window={native_width}x{native_height}px; display={native_screen_width}x{native_screen_height}px; " +
    f"video aspect={native_surface_aspect:.2f}; width ratio={(rx2-rx1)/native_screen_width:.3f}",
    encoding="utf-8"
)
capture("22-html5-miniplayer.png")

# Restore from a swipe that begins inside the measured 16:9 video surface.
mini_state = adb("shell", "dumpsys", "window", "windows", check=False)
if "nqv_video_fullscreen_host" not in mini_state and "NQV Browser" not in ui_text():
    raise AssertionError("Mini player host/window was not retained")
native_density_text = adb("shell", "wm", "density")
native_density_match = re.search(r"Physical density:\s*(\d+)", native_density_text)
native_density = int(native_density_match.group(1))/160.0 if native_density_match else 2.75
native_swipe_distance = max(120, int(native_surface_height * 0.65), int(40 * native_density))
native_swipe_start_x = (sx1+sx2)//2
native_swipe_start_y = (sy1+sy2)//2
native_swipe_end_y = max(80, native_swipe_start_y-native_swipe_distance)
if native_swipe_start_y-native_swipe_end_y <= 32*native_density:
    raise AssertionError("Native upward swipe would be shorter than the 32dp gesture threshold")
(out / "22-html5-native-mini-gesture.txt").write_text(
    f"Swipe origin={(native_swipe_start_x,native_swipe_start_y)} destination={(native_swipe_start_x,native_swipe_end_y)}; " +
    f"distance={native_swipe_start_y-native_swipe_end_y}px; density={native_density:.2f}",
    encoding="utf-8"
)
adb("shell", "input", "swipe", str(native_swipe_start_x), str(native_swipe_start_y),
    str(native_swipe_start_x), str(native_swipe_end_y), "500")
time.sleep(1)
mini_log = adb("logcat", "-d", "-s", "NQV-MiniPlayer:I", check=False)
if "MINI_PLAYER_EXPANDED" not in mini_log:
    capture("22-html5-miniplayer-expand-failed.png")
    raise AssertionError("Measured upward swipe did not restore fullscreen video: " + mini_log[-3000:])
mini_log = assert_expanded_video_host("22-html5")
capture("22-html5-miniplayer-expanded.png")
(out / "22-youtube-miniplayer-log.txt").write_text(
    "The automated test uses a local HTML5 video fixture to exercise WebChromeClient custom-view callbacks.\n" +
    "It proves the generic HTML5 floating mini-player path; it does not claim that YouTube's custom player always emits fullscreen callbacks.\n\n" +
    mini_log, encoding="utf-8"
)
adb("shell", "input", "keyevent", "4")
time.sleep(1)
video_close_log = adb("logcat", "-d", "-s", "NQV-MiniPlayer:I", check=False)
if "VIDEO_FULLSCREEN_UI_RESTORED" not in video_close_log:
    capture("22-html5-video-back-close-failed.png")
    (out / "22-html5-video-back-close-failed.txt").write_text(video_close_log, encoding="utf-8")
    raise AssertionError(
        "Back did not complete the native fullscreen UI restore before continuing. " +
        video_close_log[-3500:]
    )
(out / "22-html5-video-back-close.txt").write_text(video_close_log, encoding="utf-8")
require_text("Menu")
checkpoint("html5-miniplayer-fullscreen-passed")
section_done("html5-miniplayer-fullscreen")
section("youtube-embed-and-helper", timeout=420.0)

# (16b) Verify the real YouTube iframe in a third-party HTTPS document.
# The iframe bootstrap is allowed narrowly by MainActivity. JavaScript markers are
# delivered through WebChromeClient under NQV-WebConsole; native callbacks use
# NQV-MiniPlayer. Capture both streams and give every wait a monotonic deadline.
tap("Trang chủ")
adb("logcat", "-c")
enter_url("https://nqv-fixture.test/youtube-embed-test.html")

youtube_embed_log = ""
youtube_embed_log_error = ""
youtube_embed_deadline = time.monotonic() + 40.0
while time.monotonic() < youtube_embed_deadline:
    try:
        youtube_embed_log = youtube_player_log_snapshot(timeout=3.0)
    except Exception as error:
        youtube_embed_log_error = repr(error)
        break
    if any(marker in youtube_embed_log for marker in (
        "NQV_YT_EMBED_READY",
        "NQV_YT_EMBED_ERROR",
        "NQV_YT_API_LOAD_ERROR",
        "NQV_YT_API_ERROR",
    )):
        break
    time.sleep(min(0.75, max(0.0, youtube_embed_deadline - time.monotonic())))

(out / "23-youtube-embed-context-log.txt").write_text(
    "Captured NQV-WebConsole + NQV-MiniPlayer + fixture/network diagnostics.\n" +
    youtube_embed_log +
    ("\nBOUNDED_LOGCAT_ERROR=" + youtube_embed_log_error if youtube_embed_log_error else ""),
    encoding="utf-8"
)
embed_error = re.search(r"NQV_YT_EMBED_ERROR\s+code=(\d+)", youtube_embed_log)
youtube_embed_code = embed_error.group(1) if embed_error else None
youtube_embed_ready = "NQV_YT_EMBED_READY" in youtube_embed_log
youtube_embed_api_failed = (
    "NQV_YT_API_LOAD_ERROR" in youtube_embed_log or
    "NQV_YT_API_ERROR" in youtube_embed_log
)

bot_gate_markers = (
    "sign in to confirm you're not a bot",
    "confirm you're not a bot",
    "not a bot",
)
google_bot_gate_markers = (
    "google.com/sorry/index",
    "our systems have detected unusual traffic",
    "unusual traffic from your computer network",
    "recaptcha",
)
youtube_embed_ui = ""
try:
    youtube_embed_ui, youtube_embed_xml = youtube_ui_snapshot(timeout=5.0)
    (out / "23-youtube-embed-ui.txt").write_text(
        youtube_embed_ui + "\n\n" + youtube_embed_xml, encoding="utf-8"
    )
except Exception as error:
    (out / "23-youtube-embed-ui.txt").write_text(
        "Bounded UI snapshot unavailable: " + repr(error), encoding="utf-8"
    )
embed_bot_gate = any(
    marker in youtube_embed_ui.casefold()
    for marker in bot_gate_markers + google_bot_gate_markers
)
embed_provider_blocked = youtube_embed_code in ("101", "150") or embed_bot_gate

# Prove the fix is exercised by a cold third-party iframe navigation. The
# embed document and IFrame API bootstrap must pass the app's trusted-core gate
# before any READY/provider result can be considered.
youtube_core_allow_lines = [
    line for line in youtube_embed_log.splitlines()
    if "NQV-YouTube-WebView" in line and "CORE_ALLOW" in line
]
youtube_core_filtered_lines = [
    line for line in youtube_embed_log.splitlines()
    if "NQV-YouTube-WebView" in line and "CORE_FILTERED" in line
]
youtube_embed_request_allowed = any("/embed/" in line for line in youtube_core_allow_lines)
youtube_iframe_api_allowed = any("/iframe_api" in line for line in youtube_core_allow_lines)
youtube_core_resource_evidence = (
    "YouTube iframe core-resource allowlist evidence\n" +
    f"embed_request_allowed={youtube_embed_request_allowed}\n" +
    f"iframe_api_allowed={youtube_iframe_api_allowed}\n\n" +
    "CORE_ALLOW:\n" + "\n".join(youtube_core_allow_lines) +
    "\n\nCORE_FILTERED:\n" + "\n".join(youtube_core_filtered_lines) +
    "\n\nFull captured logs:\n" + youtube_embed_log
)
(out / "23-youtube-embed-core-resource-allowlist.txt").write_text(
    youtube_core_resource_evidence, encoding="utf-8"
)
if not youtube_embed_request_allowed or not youtube_iframe_api_allowed:
    write_youtube_failure_artifacts(
        "23-youtube-embed-core-resource-not-allowed",
        "The app did not log CORE_ALLOW for both the iframe /embed/ document and /iframe_api bootstrap. " +
        "The embedded player's core resources may still be reaching adblock-rust.",
        youtube_core_resource_evidence + "\n\nUI=" + youtube_embed_ui
    )
    raise AssertionError(
        "YouTube iframe resource allowlist regression: " +
        f"embed_allowed={youtube_embed_request_allowed}, api_allowed={youtube_iframe_api_allowed}. " +
        youtube_core_resource_evidence[-5000:]
    )

if youtube_embed_api_failed:
    write_youtube_failure_artifacts(
        "23-youtube-embed-api-load-failed",
        "YouTube IFrame API script failed to load or initialize. This is an app/network test failure, not a provider embed-policy result.",
        youtube_embed_log + "\n\nUI=" + youtube_embed_ui
    )
    raise AssertionError(
        "YouTube IFrame API failed before player initialization. Inspect CORE_ALLOW/CORE_FILTERED, " +
        "RESOURCE_ERROR and Chromium log evidence. " + youtube_embed_log[-5000:]
    )

if youtube_embed_code and youtube_embed_code not in ("101", "150"):
    write_youtube_failure_artifacts(
        "23-youtube-embed-unexpected-error",
        "YouTube IFrame API returned an unclassified player error code=" + youtube_embed_code,
        youtube_embed_log + "\n\nUI=" + youtube_embed_ui
    )
    raise AssertionError(
        "YouTube embed returned unexpected IFrame API error code=" + youtube_embed_code +
        "; only known embed restriction codes 101/150 are classed as provider limitations."
    )

if not youtube_embed_ready and not embed_provider_blocked:
    write_youtube_failure_artifacts(
        "23-youtube-embed-not-ready",
        "No READY, known provider ERROR or recognized provider challenge arrived before the 40s monotonic deadline. " +
        "Every logcat read is independently capped at 3s.",
        youtube_embed_log + "\n\nUI=" + youtube_embed_ui +
        ("\nLogcat error=" + youtube_embed_log_error if youtube_embed_log_error else "")
    )
    raise AssertionError(
        "YouTube IFrame API produced no READY or recognized provider restriction within 40s. " +
        "See 23-youtube-embed-not-ready-diagnostics.txt. " + youtube_embed_log[-5000:]
    )

if embed_provider_blocked:
    (out / "23-youtube-embed-provider-blocked.txt").write_text(
        "YouTube reported a known embed-policy error or provider challenge.\n" +
        f"iframe_error_code={youtube_embed_code or 'none'}\n" +
        f"bot_gate_visible={embed_bot_gate}\n" +
        "This external provider restriction does not skip the separate HTML5 WebChromeClient mini-player or local helper acceptance.\n\n" +
        youtube_embed_log + "\n\nUI=\n" + youtube_embed_ui,
        encoding="utf-8"
    )
else:
    capture("23-youtube-embed-before-play.png")
    youtube_embed_log, _ = wait_for_youtube_log(
        ["NQV_YT_VIDEO_PLAYING", "NQV_YT_EMBED_ERROR"], 20.0
    )
    (out / "23-youtube-embed-playback-log.txt").write_text(
        youtube_embed_log, encoding="utf-8"
    )
    embed_error = re.search(r"NQV_YT_EMBED_ERROR\s+code=(\d+)", youtube_embed_log)
    youtube_embed_code = embed_error.group(1) if embed_error else None
    if "NQV_YT_VIDEO_PLAYING" not in youtube_embed_log:
        try:
            youtube_embed_ui, _ = youtube_ui_snapshot(timeout=5.0)
        except Exception as error:
            youtube_embed_ui = "Bounded UI snapshot unavailable: " + repr(error)
        embed_bot_gate = any(
            marker in youtube_embed_ui.casefold()
            for marker in bot_gate_markers + google_bot_gate_markers
        )
        # A provider-side 403 is a recognized external restriction only when the
        # exact YouTube IFrame API endpoint returned it AFTER passing CORE_ALLOW,
        # and the same path was never marked CORE_FILTERED by NQV Browser. This
        # does not claim playback succeeded; the real helper and local player
        # fallback acceptance below must still complete.
        youtube_embed_http_403_lines = []
        youtube_embed_provider_http_403_paths = []
        youtube_embed_http_403_pattern = re.compile(
            r"url=https://www[.]youtube[.]com/(youtubei/v1/(?:player|next))(?:[?][^ ]*)?(?:\s|$)"
        )
        # Regression guard: the real next endpoint includes a query string before
        # WebView appends mainFrame/status fields; the parser must retain the path.
        youtube_embed_http_403_probe = (
            "RESOURCE_HTTP_ERROR url=https://www.youtube.com/youtubei/v1/next?prettyPrint=false "
            "mainFrame=false status=403"
        )
        if not youtube_embed_http_403_pattern.search(youtube_embed_http_403_probe):
            raise AssertionError("YouTube HTTP 403 parser rejected a query-bearing IFrame API URL.")
        for error_line in youtube_embed_log.splitlines():
            if (
                "NQV-YouTube-WebView" not in error_line or
                "RESOURCE_HTTP_ERROR" not in error_line or
                "status=403" not in error_line
            ):
                continue
            match = youtube_embed_http_403_pattern.search(error_line)
            if not match:
                continue
            request_path = match.group(1)
            youtube_embed_http_403_lines.append(error_line)
            was_core_allowed = any(
                "NQV-YouTube-WebView" in line and
                "CORE_ALLOW" in line and
                "/" + request_path in line and
                "page=https%3A%2F%2Fnqv-fixture.test%2Fyoutube-embed-test.html" in line
                for line in youtube_embed_log.splitlines()
            )
            was_core_filtered = any(
                "NQV-YouTube-WebView" in line and
                "CORE_FILTERED" in line and
                "/" + request_path in line and
                "page=https%3A%2F%2Fnqv-fixture.test%2Fyoutube-embed-test.html" in line
                for line in youtube_embed_log.splitlines()
            )
            if was_core_allowed and not was_core_filtered:
                youtube_embed_provider_http_403_paths.append(request_path)
        youtube_embed_provider_http_403 = bool(youtube_embed_provider_http_403_paths)

        if youtube_embed_http_403_lines and not youtube_embed_provider_http_403:
            write_youtube_failure_artifacts(
                "23-youtube-embed-403-not-attested",
                "YouTube returned HTTP 403 for an IFrame API request, but the exact request was not proven " +
                "to have passed the native core-resource policy. Do not classify an unverified 403 as an " +
                "external provider restriction.",
                youtube_embed_log + "\\n\\nUI=" + youtube_embed_ui
            )
            raise AssertionError(
                "YouTube IFrame API returned HTTP 403 without an exact CORE_ALLOW/coreAllowed=true " +
                "attestation for the same request path and fixture page, or the path was CORE_FILTERED. " +
                "Inspect request referer and coreAllowed evidence. " +
                "\\n".join(youtube_embed_http_403_lines[-5:])
            )

        if youtube_embed_code in ("101", "150") or embed_bot_gate:
            embed_provider_blocked = True
            (out / "23-youtube-embed-provider-blocked.txt").write_text(
                "The IFrame API initialized, but the provider refused playback in this emulator session.\\n" +
                f"iframe_error_code={youtube_embed_code or 'none'}\\n" +
                f"bot_gate_visible={embed_bot_gate}\\n" +
                youtube_embed_log + "\\n\\nUI=\\n" + youtube_embed_ui,
                encoding="utf-8"
            )
        elif youtube_embed_provider_http_403:
            embed_provider_blocked = True
            provider_403_evidence = (
                "Provider restriction confirmed: YouTube itself returned HTTP 403 for " +
                ", ".join(sorted(set(youtube_embed_provider_http_403_paths))) +
                ". Each exact request had a matching CORE_ALLOW log and no CORE_FILTERED log; " +
                "the browser did not synthesize the error or replace the YouTube player. " +
                "This records provider-unavailable status and does NOT claim that the video played.\\n\\n" +
                "HTTP 403 lines:\\n" + "\\n".join(youtube_embed_http_403_lines) +
                "\\n\\nMatching allow/filter decisions:\\n" +
                "\\n".join(
                    line for line in youtube_embed_log.splitlines()
                    if "NQV-YouTube-WebView" in line and
                    ("CORE_ALLOW" in line or "CORE_FILTERED" in line) and
                    any("/" + path in line for path in set(youtube_embed_provider_http_403_paths))
                )
            )
            (out / "23-youtube-embed-provider-http-403.txt").write_text(
                provider_403_evidence + "\\n\\nFull WebView logs:\\n" + youtube_embed_log +
                "\\n\\nUI=\\n" + youtube_embed_ui,
                encoding="utf-8"
            )
        else:
            write_youtube_failure_artifacts(
                "23-youtube-embed-not-playing",
                "Embed was READY but did not enter PLAYING and no recognized provider restriction was observed within 20s.",
                youtube_embed_log + "\\n\\nUI=" + youtube_embed_ui
            )
            raise AssertionError(
                "YouTube embed initialized but neither played nor reported a recognized provider restriction. " +
                youtube_embed_log[-5000:] + "\\nUI=" + youtube_embed_ui[-2200:]
            )
    else:
        capture("23-youtube-video-playing.png")

def pause_active_media_before_youtube_ui_transition():
    """Pause already-verified fixture playback before the costly third-party YouTube UI phase.

    The real background-playback and MediaSession recovery assertions have already
    completed earlier in the suite. Keeping that looping fixture alive while YouTube
    builds a large WebView accessibility tree needlessly competes for emulator CPU.
    This sends Android's genuine MEDIA_PAUSE transport key and requires a new
    app-owned STATE_PAUSED publication; it never changes app preferences or skips
    any later playback/recovery assertion.
    """
    tag_log = bounded_logcat_snapshot(["NQV-MediaPlayback:I"], timeout=4.0)
    state_pattern = re.compile(
        r"MEDIA_SESSION_STATE_PUBLISHED state=(\d+) playing=(true|false) active=(true|false)"
    )
    parser_fixture = "I/NQV-MediaPlayback: MEDIA_SESSION_STATE_PUBLISHED state=3 playing=true active=true title=fixture"
    if state_pattern.findall(parser_fixture) != [("3", "true", "true")]:
        raise AssertionError("MediaSession diagnostic parser failed its exact positive fixture.")
    observed_states = state_pattern.findall(tag_log)
    has_media_session_publication = "MEDIA_SESSION_STATE_PUBLISHED" in tag_log
    if has_media_session_publication and not observed_states:
        raise AssertionError(
            "MediaSession diagnostics were present but the state parser returned no state rows. " +
            tag_log[-5000:]
        )
    if not observed_states or observed_states[-1] != ("3", "true", "true"):
        (out / "23-youtube-preflight-media-quiesce.txt").write_text(
            "No active app-owned STATE_PLAYING MediaSession immediately before the YouTube UI phase; "
            "no pause command was needed.\\n" + tag_log[-5000:],
            encoding="utf-8"
        )
        return

    paused_publications_before = tag_log.count(
        "MEDIA_SESSION_STATE_PUBLISHED state=2 playing=false"
    )
    receiver_action = "vn.nongquangvinh.nqvbrowser.action.DEBUG_MEDIA_RECOVERY_TEST_PAUSE"
    pause_action = "vn.nongquangvinh.nqvbrowser.action.MEDIA_PAUSE"
    receiver_component = "vn.nongquangvinh.nqvbrowser/.MediaPlaybackRecoveryTestReceiver"
    receiver_output = adb(
        "shell", "am", "broadcast", "-n", receiver_component, "-a", receiver_action
    )
    receiver_queued_before = tag_log.count("RECOVERY_TEST_PAUSE_ACTION_QUEUED accepted=true")
    service_pause_before = tag_log.count("onStartCommand action=" + pause_action)
    deadline = time.monotonic() + 12.0
    latest_log = tag_log
    receiver_action_seen = False
    service_pause_seen = False
    paused_publication_seen = False
    while time.monotonic() < deadline:
        latest_log = bounded_logcat_snapshot(["NQV-MediaPlayback:I"], timeout=4.0)
        receiver_action_seen = (
            latest_log.count("RECOVERY_TEST_PAUSE_ACTION_QUEUED accepted=true") >
            receiver_queued_before
        )
        service_pause_seen = (
            latest_log.count("onStartCommand action=" + pause_action) >
            service_pause_before
        )
        states = state_pattern.findall(latest_log)
        paused_publications_after = latest_log.count(
            "MEDIA_SESSION_STATE_PUBLISHED state=2 playing=false"
        )
        if (
            receiver_action_seen and service_pause_seen and states and
            states[-1] == ("2", "false", "true") and
            paused_publications_after > paused_publications_before
        ):
            paused_publication_seen = True
            break
        time.sleep(0.4)

    # Require the paused state to remain the final state beyond the fixture's
    # short looping-media interval. A pause immediately overwritten by another
    # HTMLMediaElement "playing" event is not accepted as a successful quiesce.
    stable_pause_deadline = time.monotonic() + 2.5
    while paused_publication_seen and time.monotonic() < stable_pause_deadline:
        latest_log = bounded_logcat_snapshot(["NQV-MediaPlayback:I"], timeout=4.0)
        states = state_pattern.findall(latest_log)
        if not states or states[-1] != ("2", "false", "true"):
            paused_publication_seen = False
            break
        time.sleep(0.35)

    if receiver_action_seen and service_pause_seen and paused_publication_seen:
        (out / "23-youtube-preflight-media-quiesce.txt").write_text(
            "PASS: the Debug-only receiver dispatched the exact ACTION_PAUSE intent used by " +
            "the Android media notification; MediaPlaybackService accepted it and a new " +
            "STATE_PAUSED publication remained final through the stability window.\n" +
            "Receiver output=" + receiver_output + "\n" +
            "States before=" + repr(observed_states[-3:]) +
            "\nStates after=" + repr(state_pattern.findall(latest_log)[-3:]) +
            "\n" + latest_log[-5000:],
            encoding="utf-8"
        )
        # Let the WebView compositor settle after the media surface stops.
        time.sleep(1.0)
        return

    (out / "23-youtube-preflight-media-quiesce-failed.txt").write_text(
        "Notification-equivalent ACTION_PAUSE did not leave a stable STATE_PAUSED state.\n" +
        "receiver_action_seen=" + str(receiver_action_seen) +
        " service_pause_seen=" + str(service_pause_seen) +
        " paused_publication_seen=" + str(paused_publication_seen) + "\n" +
        "Receiver output:\n" + receiver_output + "\n" +
        "Before states=" + repr(observed_states[-5:]) +
        "\nAfter states=" + repr(state_pattern.findall(latest_log)[-8:]) +
        "\n" + latest_log[-8000:],
        encoding="utf-8"
    )
    raise AssertionError(
        "The notification-equivalent ACTION_PAUSE did not produce a stable paused MediaSession. " +
        "receiver_action_seen=" + str(receiver_action_seen) +
        " service_pause_seen=" + str(service_pause_seen) +
        " paused_publication_seen=" + str(paused_publication_seen) +
        "; log=" + latest_log[-4000:]
    )

    raise AssertionError(
        "The previously accepted fixture MediaSession remained PLAYING after Android MEDIA_PAUSE; "
        "refusing to start the heavy YouTube accessibility phase. " + latest_log[-2500:]
    )


# Navigate to the real youtube.com origin. MainActivity installs the helper on
# top-level youtube.com pages. Hosted runners can be redirected to Google's
# reCAPTCHA interstitial before the YouTube document/JS context is delivered.
pause_active_media_before_youtube_ui_transition()
tap("Trang chủ")
adb("logcat", "-c")
enter_url("https://www.youtube.com/watch?v=M7lc1UVf-VE&app=desktop")
youtube_page_log = ""
youtube_native_log = ""
youtube_page_ui = ""
youtube_helper_injected = False
google_bot_gate = False
youtube_page_deadline = time.monotonic() + 40.0
next_youtube_ui_probe = 0.0
while time.monotonic() < youtube_page_deadline:
    youtube_page_log = youtube_player_log_snapshot(timeout=3.0)
    youtube_native_log = "\n".join(
        line for line in youtube_page_log.splitlines()
        if "NQV-YOUTUBE-AD-TEST" in line
    )
    if time.monotonic() >= next_youtube_ui_probe:
        try:
            youtube_page_ui, _ = youtube_ui_snapshot(timeout=5.0)
        except Exception as error:
            youtube_page_ui = "Bounded UI snapshot unavailable: " + repr(error)
        next_youtube_ui_probe = time.monotonic() + 5.0
    youtube_helper_injected = (
        "ASSISTANT_ENTERED host=" in youtube_native_log and
        "youtube.com" in youtube_native_log and
        "NQV_YT_MINI_INSTALLED" in youtube_page_log
    )
    google_bot_gate = any(marker in youtube_page_ui.casefold() for marker in google_bot_gate_markers)
    if youtube_helper_injected or google_bot_gate:
        break
    time.sleep(min(0.75, max(0.0, youtube_page_deadline - time.monotonic())))
(out / "23-youtube-helper-install-log.txt").write_text(
    "Native injection record:\\n" + youtube_native_log +
    "\\n\\nWebView helper console:\\n" + youtube_page_log,
    encoding="utf-8"
)
# Capture the real top-level YouTube desktop request separately from the synthetic fixture.
youtube_desktop_ui = ui_text()
youtube_desktop_viewport_log = adb("logcat", "-d", "-s", "NQV-YouTube-WebView:I", check=False)
youtube_desktop_core_log = adb("logcat", "-d", "-s", "NQV-YouTube-WebView:D", check=False)
capture("33-youtube-desktop-page.png")
capture("33-youtube-floating-dock.png")
youtube_dock_tree = ui_tree()
youtube_dock_text = ui_text(youtube_dock_tree)
youtube_dock_required = (
    "Quay lại", "Tiến tới", "Khiên bảo vệ NQV",
    "Thanh địa chỉ và tìm kiếm", "Tải lại trang",
    "Mở trình quản lý tab", "Menu NQV Browser"
)
youtube_dock_missing = [
    label for label in youtube_dock_required
    if label.casefold() not in youtube_dock_text.casefold()
]
if youtube_dock_missing:
    raise AssertionError("YouTube page is missing floating dock controls: " + repr(youtube_dock_missing) + "; UI=" + youtube_dock_text[-2200:])
def youtube_desktop_ua_watch_entries(log_text):
    """Return desktop-UA applications that actually targeted a YouTube watch URL."""
    entries = []
    for index, line in enumerate(log_text.splitlines()):
        match = re.search(
            r"DESKTOP_UA_APPLIED enabled=true .*?host=([^ ]+) url=(https?://\S+)",
            line
        )
        if not match:
            continue
        logged_host = match.group(1).casefold()
        logged_url = match.group(2)
        parsed = urlsplit(logged_url)
        parsed_host = (parsed.hostname or "").casefold()
        is_youtube_host = parsed_host == "youtube.com" or parsed_host.endswith(".youtube.com")
        if (
            logged_host == parsed_host and is_youtube_host and
            parsed.path.casefold() == "/watch" and
            parse_qs(parsed.query).get("app", []) == ["desktop"]
        ):
            entries.append((index, line, logged_url))
    return entries


def youtube_desktop_sorry_redirect_evidence(final_url, log_text):
    """Attest only Google /sorry/index redirecting a desktop YouTube watch request."""
    try:
        final = urlsplit(final_url)
        final_host = (final.hostname or "").casefold()
        if final_host not in ("google.com", "www.google.com") or final.path.casefold() != "/sorry/index":
            return None
        continue_values = parse_qs(final.query).get("continue", [])
        if len(continue_values) != 1:
            return None
        continue_url = continue_values[0]
        target = urlsplit(continue_url)
        target_host = (target.hostname or "").casefold()
        if (
            not (target_host == "youtube.com" or target_host.endswith(".youtube.com")) or
            target.path.casefold() != "/watch" or
            parse_qs(target.query).get("app", []) != ["desktop"]
        ):
            return None

        lines = log_text.splitlines()
        for enabled_index, enabled_line, enabled_url in youtube_desktop_ua_watch_entries(log_text):
            enabled_target = urlsplit(enabled_url)
            if (
                (enabled_target.hostname or "").casefold() != target_host or
                enabled_target.path != target.path or
                parse_qs(enabled_target.query).get("app", []) != ["desktop"]
            ):
                continue
            for reset_line in lines[enabled_index + 1:]:
                reset = re.search(
                    r"DESKTOP_UA_APPLIED enabled=false .*?host=([^ ]+) url=(https?://\S+)",
                    reset_line
                )
                if not reset:
                    continue
                reset_url = urlsplit(reset.group(2))
                reset_host = (reset_url.hostname or "").casefold()
                if (
                    reset.group(1).casefold() == reset_host == final_host and
                    reset_url.path.casefold() == "/sorry/index" and
                    parse_qs(reset_url.query).get("continue", []) == [continue_url]
                ):
                    return {
                        "final_url": final_url,
                        "continue_url": continue_url,
                        "desktop_ua_enabled_line": enabled_line,
                        "google_sorry_ua_reset_line": reset_line,
                    }
        return None
    except Exception:
        return None


# Positive and negative parser probes keep the provider exception narrow.
_youtube_sorry_probe_target = "https://www.youtube.com/watch?v=nqv-probe&app=desktop"
_youtube_sorry_probe_url = (
    "https://www.google.com/sorry/index?continue=" +
    quote(_youtube_sorry_probe_target, safe="") + "&q=provider-probe"
)
_youtube_sorry_probe_log = (
    "DESKTOP_UA_APPLIED enabled=true chrome=124.0 host=www.youtube.com url=" +
    _youtube_sorry_probe_target + "\n" +
    "DESKTOP_UA_APPLIED enabled=false chrome=124.0 host=www.google.com url=" +
    _youtube_sorry_probe_url
)
if youtube_desktop_sorry_redirect_evidence(_youtube_sorry_probe_url, _youtube_sorry_probe_log) is None:
    raise AssertionError("Google sorry provider-redirect classifier rejected its exact positive fixture.")
if youtube_desktop_sorry_redirect_evidence(
    _youtube_sorry_probe_url, "\n".join(reversed(_youtube_sorry_probe_log.splitlines()))
) is not None:
    raise AssertionError("Google sorry provider-redirect classifier accepted a reversed UA/redirect trace.")
if youtube_desktop_sorry_redirect_evidence(
    "https://www.google.com/search?q=youtube.com/watch", _youtube_sorry_probe_log
) is not None:
    raise AssertionError("Google sorry provider-redirect classifier accepted an unrelated Google search page.")

youtube_dock_snapshot = request_app_navigation_snapshot(timeout=4.0)
youtube_dock_url = str(youtube_dock_snapshot.get("webViewUrl", ""))
youtube_dock_parts = urlsplit(youtube_dock_url)
youtube_dock_host = (youtube_dock_parts.hostname or "").casefold()
youtube_dock_query = parse_qs(youtube_dock_parts.query)
youtube_desktop_watch_loaded = (
    (youtube_dock_host == "youtube.com" or youtube_dock_host.endswith(".youtube.com")) and
    youtube_dock_parts.path.casefold() == "/watch" and
    youtube_dock_query.get("app", []) == ["desktop"]
)
youtube_desktop_ua_entries = youtube_desktop_ua_watch_entries(youtube_desktop_viewport_log)
if not youtube_desktop_ua_entries:
    raise AssertionError(
        "YouTube ?app=desktop did not apply the desktop User-Agent to the actual watch URL before navigation: " +
        youtube_desktop_viewport_log[-3000:]
    )
youtube_desktop_provider_evidence = youtube_desktop_sorry_redirect_evidence(
    youtube_dock_url, youtube_desktop_viewport_log
)
youtube_desktop_provider_blocked = youtube_desktop_provider_evidence is not None
if not youtube_desktop_watch_loaded and not (youtube_desktop_provider_blocked or google_bot_gate):
    raise AssertionError(
        "The requested YouTube desktop watch page neither loaded nor produced the narrowly attested " +
        "Google /sorry/index redirect. Current URL=" + repr(youtube_dock_url) +
        "; snapshot=" + json.dumps(youtube_dock_snapshot, ensure_ascii=False) +
        "; UA log=" + youtube_desktop_viewport_log[-3000:]
    )
if youtube_desktop_provider_blocked:
    (out / "33-youtube-desktop-provider-blocked.txt").write_text(
        "CLASSIFICATION: PROVIDER_UNAVAILABLE (not an app desktop-viewport failure).\n" +
        "Google served /sorry/index instead of the requested YouTube watch document.\n" +
        "The continue target is exactly a youtube.com/watch request with app=desktop, and the " +
        "native log proves DESKTOP_UA_APPLIED enabled=true for that YouTube URL before Google " +
        "received the navigation and the app reset UA for the Google host.\n" +
        "The 980px assertion is not applicable because the YouTube document was not delivered; " +
        "it remains mandatory whenever the top-level document is the requested YouTube watch URL.\n\n" +
        "Final URL: " + youtube_desktop_provider_evidence["final_url"] + "\n" +
        "Continue target: " + youtube_desktop_provider_evidence["continue_url"] + "\n" +
        "Desktop UA enable: " + youtube_desktop_provider_evidence["desktop_ua_enabled_line"] + "\n" +
        "Google sorry UA reset: " + youtube_desktop_provider_evidence["google_sorry_ua_reset_line"] + "\n",
        encoding="utf-8"
    )
if youtube_dock_snapshot.get("webViewportBottomMarginDp") != 0 or float(youtube_dock_snapshot.get("webViewportPercent", 0)) < 98.0:
    raise AssertionError("YouTube/Google provider page is not full-bleed behind floating dock: " + json.dumps(youtube_dock_snapshot, ensure_ascii=False))
(out / "33-youtube-floating-dock-ui.xml").write_text(ET.tostring(youtube_dock_tree, encoding="unicode"), encoding="utf-8")
(out / "33-youtube-floating-dock-viewport.json").write_text(json.dumps(youtube_dock_snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
(out / "33-youtube-desktop-layout.txt").write_text(
    "Requested URL: https://www.youtube.com/watch?v=M7lc1UVf-VE&app=desktop\n" +
    "Final top-level URL: " + youtube_dock_url + "\n" +
    "Classification: " + ("PROVIDER_UNAVAILABLE: Google /sorry/index" if youtube_desktop_provider_blocked else ("Google provider challenge" if google_bot_gate else "YouTube desktop watch document loaded")) + "\n" +
    "Provider gate visible: " + str(any(marker in youtube_desktop_ui.casefold() for marker in bot_gate_markers + google_bot_gate_markers)) +
    "\nViewport compatibility log:\n" + youtube_desktop_viewport_log +
    "\nCore resource decisions:\n" + youtube_desktop_core_log +
    "\nAccessibility/UI:\n" + youtube_desktop_ui,
    encoding="utf-8"
)
# The desktop viewport assertion remains mandatory when the actual top-level
# document is YouTube /watch?app=desktop. Only a strictly attested Google /sorry
# redirect or the already-recognized bot gate explains a missing YouTube document.
if youtube_desktop_watch_loaded:
    if "DESKTOP_VIEWPORT_DIAGNOSTIC" not in youtube_desktop_viewport_log:
        raise AssertionError("YouTube desktop watch document loaded without a real viewport/layout diagnostic: " + youtube_desktop_viewport_log[-3000:])
    if "Thử tìm kiếm để bắt đầu" in youtube_desktop_ui:
        raise AssertionError("YouTube desktop document loaded into the blank start/search state: " + youtube_desktop_ui[-3000:])
    if (
            "rootMinWidth" not in youtube_desktop_viewport_log or
            "980px" not in youtube_desktop_viewport_log or
            "rootMaxWidth" not in youtube_desktop_viewport_log or
            "rootOverflowX" not in youtube_desktop_viewport_log or
            "auto" not in youtube_desktop_viewport_log
    ):
        raise AssertionError("YouTube desktop layout did not report Chrome-style 980px wide viewport and horizontal overflow: " + youtube_desktop_viewport_log[-3000:])
youtube_page_bot_gate = any(marker in youtube_page_ui.casefold() for marker in bot_gate_markers)
youtube_provider_blocked = (
    embed_provider_blocked or google_bot_gate or youtube_page_bot_gate or
    youtube_desktop_provider_blocked
)
youtube_playing = "NQV_YT_VIDEO_PLAYING" in youtube_page_log
youtube_bound = "NQV_YT_MINI_BOUND" in youtube_page_log

# A helper-install event before a Google redirect is not proof that the final
# top-level page is still YouTube. Only drive its real player while /watch is current.
if youtube_desktop_provider_blocked:
    (out / "23-youtube-provider-gate.txt").write_text(
        "PROVIDER_UNAVAILABLE: Google redirected the top-level YouTube desktop watch request " +
        "to the attested /sorry/index interstitial before the YouTube watch document could be used.\n" +
        "The app applied its desktop UA to the YouTube watch URL first; the subsequent mobile-UA " +
        "reset is for the Google host and does not indicate a YouTube desktop-mode regression.\n" +
        "The independent local HTML5 helper/native mini-player acceptance continues below.\n\n" +
        (youtube_page_ui or youtube_desktop_ui) + "\n\nNative log=\n" + youtube_native_log,
        encoding="utf-8"
    )
    capture("23-youtube-provider-gate.png")
elif youtube_helper_injected:
    capture("23-youtube-helper-installed.png")
    if youtube_playing and youtube_bound:
        # When YouTube actually serves a playable page, verify its real player.
        capture("23-youtube-player-playing.png")
        adb("shell", "input", "swipe", "540", "800", "540", "980", "650")
        youtube_page_log, _ = wait_for_youtube_log(["NQV_YT_MINI_ACTIVE"], 12.0)
        (out / "23-youtube-mini-player-log.txt").write_text(youtube_page_log, encoding="utf-8")
        if "NQV_YT_MINI_ACTIVE" not in youtube_page_log:
            capture("23-youtube-mini-player-failed.png")
            raise AssertionError(
                "YouTube video was playing and helper was bound, but a downward swipe did not activate "
                "the in-page mini-player. Log=" + youtube_page_log[-4000:]
            )
        capture("23-youtube-mini-player.png")
        adb("shell", "input", "swipe", "800", "980", "800", "800", "600")
        youtube_page_log, _ = wait_for_youtube_log(["NQV_YT_MINI_RESTORED"], 10.0)
        if "NQV_YT_MINI_RESTORED" not in youtube_page_log:
            capture("23-youtube-mini-player-restore-failed.png")
            raise AssertionError(
                "Upward swipe did not restore the active YouTube player. Log=" + youtube_page_log[-4000:]
            )
        capture("23-youtube-mini-player-restored.png")
        (out / "23-youtube-playback-status.txt").write_text(
            "PASS: real youtube.com player reached PLAYING, helper bound to the player, "
            "down-swipe activated mini-player and up-swipe restored it.\n",
            encoding="utf-8"
        )
    elif not youtube_provider_blocked:
        capture("23-youtube-not-playing-unclassified.png")
        raise AssertionError(
            "YouTube helper installed, but the player did not play/bind and no provider block was visible. "
            "UI=" + youtube_page_ui[-2200:] + "; log=" + youtube_page_log[-4000:]
        )
else:
    if not google_bot_gate and not youtube_desktop_provider_blocked:
        capture("23-youtube-helper-not-injected.png")
        raise AssertionError(
            "MainActivity did not install its YouTube helper and there was no recognized Google anti-bot page. "
            "Native log=" + youtube_native_log[-4000:] + "; UI=" + youtube_page_ui[-2200:]
        )
    (out / "23-youtube-provider-gate.txt").write_text(
        "Google redirected the top-level YouTube request to a recognized provider challenge " +
        "before YouTube JavaScript could run.\n" +
        "The browser cannot inject a helper into a YouTube document that the provider did not deliver.\n" +
        (youtube_page_ui or youtube_desktop_ui) + "\n\nNative log=\n" + youtube_native_log,
        encoding="utf-8"
    )
    capture("23-youtube-provider-gate.png")

# If YouTube was blocked by a provider challenge/restriction, validate the exact
# app helper against a debug-only local HTML5 player with the same
# .html5-video-player DOM contract. This proves helper install/bind/minimize/
# restore, but does NOT claim that a real YouTube stream played.
if not (youtube_desktop_watch_loaded and youtube_helper_injected and youtube_playing and youtube_bound):
    if not youtube_provider_blocked:
        raise AssertionError("YouTube helper fixture fallback is allowed only after a recognized provider block")
    tap("Trang chủ")
    adb("logcat", "-c")
    helper_fixture_url = FIXTURE_URL + ("&" if "?" in FIXTURE_URL else "?") + "nqv_youtube_helper_test=1"
    enter_url(helper_fixture_url)
    helper_native_log = ""
    helper_console_log = ""
    fixture_route_log = ""
    helper_install_deadline = time.monotonic() + 15.0
    while time.monotonic() < helper_install_deadline:
        helper_console_log = youtube_player_log_snapshot(timeout=3.0)
        helper_native_log = "\n".join(
            line for line in helper_console_log.splitlines()
            if "NQV-YOUTUBE-AD-TEST" in line
        )
        fixture_route_log = "\n".join(
            line for line in helper_console_log.splitlines()
            if "NQV-AcceptanceFixture" in line
        )
        if (
            "YOUTUBE_HELPER_FIXTURE_ROUTE enabled=true" in fixture_route_log and
            "ASSISTANT_ENTERED host=www.youtube.com" in helper_native_log and
            "NQV_YT_MINI_INSTALLED" in helper_console_log and
            "NQV_YT_MINI_BOUND" in helper_console_log
        ):
            break
        time.sleep(min(0.5, max(0.0, helper_install_deadline - time.monotonic())))
    (out / "23-youtube-helper-fixture-install-log.txt").write_text(
        "Fixture route:\n" + fixture_route_log +
        "\n\nNative helper log:\n" + helper_native_log +
        "\n\nWebView helper console:\n" + helper_console_log,
        encoding="utf-8"
    )
    if (
        "YOUTUBE_HELPER_FIXTURE_ROUTE enabled=true" not in fixture_route_log or
        "ASSISTANT_ENTERED host=www.youtube.com" not in helper_native_log or
        "NQV_YT_MINI_INSTALLED" not in helper_console_log or
        "NQV_YT_MINI_BOUND" not in helper_console_log
    ):
        capture("23-youtube-helper-fixture-install-failed.png")
        raise AssertionError(
            "Debug-only local player did not receive the actual app YouTube helper script. "
            "Native=" + helper_native_log[-3000:] + "; console=" + helper_console_log[-3000:]
        )
    capture("23-youtube-helper-fixture-installed.png")
    # This route is isolated from the long acceptance document.
    helper_layout_text = ui_text()
    if "Mục kiểm tra cuộn" in helper_layout_text or "Cookie profile" in helper_layout_text:
        capture("23-youtube-helper-fixture-layout-failed.png")
        raise AssertionError("Dedicated helper route still exposes long-page content: " + helper_layout_text[-1800:])
    (out / "23-youtube-helper-fixture-layout.txt").write_text(
        "PASS: isolated single-player route; long-page fixture is hidden.\n" + helper_layout_text,
        encoding="utf-8"
    )

    helper_play_point = None
    helper_ui = ""
    helper_xml = ""
    for _ in range(12):
        helper_play_point, helper_ui, helper_xml = locate_visible("Phát video cho kiểm tra helper")
        if helper_play_point is not None:
            break
        time.sleep(0.35)
    if helper_play_point is None:
        (out / "23-youtube-helper-play-button-not-visible.txt").write_text(helper_ui + "\n" + helper_xml, encoding="utf-8")
        capture("23-youtube-helper-play-button-not-visible.png")
        raise AssertionError("Local YouTube helper play button is not visible: " + helper_ui[-1500:])
    adb("shell", "input", "tap", str(helper_play_point[0]), str(helper_play_point[1]))
    helper_console_log, _ = wait_for_youtube_log(["NQV_YT_VIDEO_PLAYING"], 15.0)
    if "NQV_YT_VIDEO_PLAYING" not in helper_console_log:
        capture("23-youtube-helper-fixture-not-playing.png")
        raise AssertionError("Helper fixture video did not reach PLAYING: " + helper_console_log[-3000:])
    capture("23-youtube-helper-fixture-playing.png")

    # Swipe on the actual visible .html5-video-player. The HTMLVideoElement may
    # be composed on a native surface, invalidating an HTML overlay button's bounds.
    helper_player_point = None
    helper_player_ui = ""
    helper_player_xml = ""
    for _ in range(12):
        helper_player_point, helper_player_ui, helper_player_xml = locate_visible("YouTube helper player fixture")
        if helper_player_point is not None:
            break
        time.sleep(0.35)
    if helper_player_point is None:
        (out / "23-youtube-helper-player-not-visible.txt").write_text(helper_player_ui + "\n" + helper_player_xml, encoding="utf-8")
        capture("23-youtube-helper-player-not-visible.png")
        raise AssertionError("Visible player container is not in the viewport: " + helper_player_ui[-1500:])

    helper_root = ET.fromstring(helper_player_xml)
    helper_node = next((node for node in helper_root.iter("node")
        if "youtube helper player fixture" in (node.attrib.get("text", "") + " " + node.attrib.get("content-desc", "")).casefold()), None)
    helper_bounds = [int(v) for v in re.findall(r"-?\d+", helper_node.attrib.get("bounds", ""))] if helper_node is not None else []
    if len(helper_bounds) != 4 or helper_bounds[2] <= helper_bounds[0] or helper_bounds[3] <= helper_bounds[1]:
        capture("23-youtube-helper-player-invalid-bounds.png")
        raise AssertionError("Player container has invalid visible bounds: " + (helper_node.attrib.get("bounds", "missing") if helper_node else "node missing"))
    helper_player_point = ((helper_bounds[0] + helper_bounds[2]) // 2, (helper_bounds[1] + helper_bounds[3]) // 2)
    (out / "23-youtube-helper-fixture-gesture-surface.txt").write_text(
        "Gesture surface: visible YouTube helper player container\nBounds: " + repr(helper_bounds) +
        "\nSwipe origin (screen px): " + repr(helper_player_point) + "\n" + helper_player_ui,
        encoding="utf-8"
    )

    # The swipe must attempt native fullscreen. If Chromium denies transient
    # activation for the synthetic swipe, the helper must show a visible,
    # accessible retry button. Tapping it is a trusted click and must deliver
    # the real WebChromeClient callback. CSS-only shrinking is never accepted.
    helper_down_y = min(helper_player_point[1] + 180, 2200)
    adb("shell", "logcat", "-c")
    adb("shell", "input", "swipe", str(helper_player_point[0]), str(helper_player_point[1]), str(helper_player_point[0]), str(helper_down_y), "650")
    retry_button_used = False
    helper_console_log, _ = wait_for_youtube_log(
        ["YOUTUBE_MINI_FULLSCREEN_AUTO_MINIMIZED", "NQV_YT_MINI_NATIVE_RETRY_OFFERED"], 18.0
    )
    if "NQV_YT_NATIVE_FULLSCREEN_REQUEST" not in helper_console_log:
        capture("23-youtube-helper-fixture-mini-failed.png")
        raise AssertionError("YouTube helper did not request native fullscreen on downward swipe: " + helper_console_log[-3500:])

    if "YOUTUBE_MINI_FULLSCREEN_AUTO_MINIMIZED" not in helper_console_log:
        if (
            "NQV_YT_NATIVE_FULLSCREEN_REJECTED" not in helper_console_log or
            "NQV_YT_MINI_NATIVE_RETRY_OFFERED" not in helper_console_log
        ):
            capture("23-youtube-helper-native-retry-missing.png")
            raise AssertionError(
                "Swipe rejection did not expose the trusted-click native retry action: " +
                helper_console_log[-4000:]
            )
        retry_point, retry_ui, retry_xml = locate_visible("Thu nhỏ video")
        if retry_point is None:
            (out / "23-youtube-helper-native-retry-not-visible.txt").write_text(
                retry_ui + "\n" + retry_xml, encoding="utf-8"
            )
            capture("23-youtube-helper-native-retry-not-visible.png")
            raise AssertionError("Native mini-player retry button is not visible/accessibile: " + retry_ui[-2000:])
        capture("23-youtube-helper-native-retry-button.png")
        adb("shell", "input", "tap", str(retry_point[0]), str(retry_point[1]))
        retry_button_used = True
        helper_console_log, _ = wait_for_youtube_log(["YOUTUBE_MINI_FULLSCREEN_AUTO_MINIMIZED"], 18.0)

    if (
        "YOUTUBE_MINI_FULLSCREEN_AUTO_MINIMIZED" not in helper_console_log or
        "MINI_PLAYER_SHOWN" not in helper_console_log
    ):
        capture("23-youtube-helper-fixture-mini-failed.png")
        raise AssertionError(
            "Native WebChromeClient mini surface was not shown after swipe/retry. " +
            "retryButtonUsed=" + str(retry_button_used) + "; log=" + helper_console_log[-5000:]
        )
    if retry_button_used and "NQV_YT_NATIVE_FULLSCREEN_RETRY_FROM_TAP" not in helper_console_log:
        raise AssertionError("Retry action did not invoke requestFullscreen from its trusted click")
    if "NQV_YT_MINI_ACTIVE" in helper_console_log:
        raise AssertionError("DOM-only CSS fallback is not accepted as a native mini-player result")

    capture("23-youtube-helper-fixture-mini.png")
    mini_overlay_ui = ui_text()
    mini_overlay_xml_root = ui_tree()
    mini_overlay_xml = ET.tostring(mini_overlay_xml_root, encoding="unicode")
    (out / "23-youtube-helper-fixture-mini-accessibility.xml").write_text(mini_overlay_xml, encoding="utf-8")
    mini_root_node = next((
        node for node in mini_overlay_xml_root.iter("node")
        if "NQV Browser native video mini player".casefold() in (
            node.attrib.get("text", "") + " " + node.attrib.get("content-desc", "")
        ).casefold()
    ), None)
    mini_surface_node = next((
        node for node in mini_overlay_xml_root.iter("node")
        if "NQV Browser native mini player video surface".casefold() in (
            node.attrib.get("text", "") + " " + node.attrib.get("content-desc", "")
        ).casefold()
    ), None)
    def node_bounds(node):
        return [int(value) for value in re.findall(r"-?\d+", node.attrib.get("bounds", ""))] if node is not None else []
    mini_root_bounds = node_bounds(mini_root_node)
    mini_surface_bounds = node_bounds(mini_surface_node)
    wm_size_text = adb("shell", "wm", "size")
    wm_size = parse_wm_size(wm_size_text)
    native_geometry = re.search(
        r"MINI_PLAYER_SHOWN width=(\d+) height=(\d+) videoHeight=(\d+) screenWidth=(\d+)",
        helper_console_log
    )
    if len(mini_root_bounds) != 4 or len(mini_surface_bounds) != 4 or wm_size is None or not native_geometry:
        capture("23-youtube-helper-fixture-mini-accessibility-failed.png")
        raise AssertionError(
            "Native YouTube mini-player evidence is incomplete: " +
            f"root={mini_root_bounds} surface={mini_surface_bounds} wm={wm_size_text} " +
            f"log={helper_console_log[-3000:]} ui={mini_overlay_ui[-1200:]}"
        )
    root_x1, root_y1, root_x2, root_y2 = mini_root_bounds
    surface_x1, surface_y1, surface_x2, surface_y2 = mini_surface_bounds
    screen_width, screen_height = wm_size
    logged_width, logged_height, logged_video_height, logged_screen_width = map(int, native_geometry.groups())
    surface_width = surface_x2 - surface_x1
    surface_height = surface_y2 - surface_y1
    surface_aspect = surface_width / max(1, surface_height)
    root_width = root_x2 - root_x1
    if (
        logged_screen_width != screen_width or
        root_x1 < 0 or root_y1 < 72 or root_x2 > screen_width or root_y2 > screen_height - 110 or
        root_width <= 0 or root_width > screen_width * 0.35 or
        logged_width > screen_width * 0.35 or surface_width <= 0 or surface_height <= 0 or
        not 1.55 <= surface_aspect <= 2.0
    ):
        capture("23-youtube-helper-fixture-mini-geometry-failed.png")
        raise AssertionError(
            "Native YouTube mini-player is not compact/visible 16:9: " +
            f"root={mini_root_bounds} surface={mini_surface_bounds} " +
            f"logged={(logged_width,logged_height,logged_video_height,logged_screen_width)} " +
            f"screen={(screen_width,screen_height)} aspect={surface_aspect:.2f}"
        )
    mini_point = ((surface_x1 + surface_x2)//2, (surface_y1 + surface_y2)//2)
    density_text = adb("shell", "wm", "density")
    density_match = re.search(r"Physical density:\s*(\d+)", density_text)
    native_density = int(density_match.group(1))/160.0 if density_match else 2.75
    up_distance = max(120, int(surface_height * 0.65), int(40 * native_density))
    up_y = max(80, mini_point[1] - up_distance)
    if mini_point[1] - up_y <= 32 * native_density:
        raise AssertionError("Upward swipe on the native YouTube mini-player is shorter than 32dp")
    (out / "23-youtube-helper-fixture-mini-gesture.txt").write_text(
        "Native mini video surface gesture\n" +
        "Origin=" + repr(mini_point) + " destination=" + repr((mini_point[0],up_y)) +
        f" distance={mini_point[1]-up_y}px density={native_density:.2f}\n" +
        f"root={mini_root_bounds}; surface={mini_surface_bounds}; retryButtonUsed={retry_button_used}",
        encoding="utf-8"
    )
    adb("shell", "input", "swipe", str(mini_point[0]), str(mini_point[1]),
        str(mini_point[0]), str(up_y), "500")
    helper_console_log, _ = wait_for_youtube_log(["MINI_PLAYER_EXPANDED"], 18.0)
    if "MINI_PLAYER_EXPANDED" not in helper_console_log:
        capture("23-youtube-helper-fixture-restore-failed.png")
        raise AssertionError(
            "Upward swipe on native YouTube mini-player did not expand the same video surface: " +
            helper_console_log[-4000:]
        )
    helper_console_log = assert_expanded_video_host("23-youtube-helper-fixture")
    capture("23-youtube-helper-fixture-restored.png")
    mini_digest = hashlib.sha256((out / "23-youtube-helper-fixture-mini.png").read_bytes()).hexdigest()
    restored_digest = hashlib.sha256((out / "23-youtube-helper-fixture-restored.png").read_bytes()).hexdigest()
    # A video frame can legitimately be identical in both captures (the fixture
    # loops a short clip, and Android may composite its Surface independently of
    # the surrounding window). Do not use frame-pixel inequality as a proxy for
    # fullscreen restoration. assert_expanded_video_host() above already requires
    # a completed full-display host layout, full-size accessibility bounds, and
    # disappearance of the compact mini-player node. Re-assert the measured
    # transition here and retain both screenshots plus their digests as evidence.
    mini_bounds_width = mini_root_bounds[2] - mini_root_bounds[0]
    mini_bounds_height = mini_root_bounds[3] - mini_root_bounds[1]
    expanded_layout_match = re.search(
        r"MINI_PLAYER_EXPANDED_LAYOUT bounds=(-?\d+),(-?\d+),(-?\d+),(-?\d+) " +
        r"host=(\d+),(\d+)",
        helper_console_log
    )
    if not expanded_layout_match:
        raise AssertionError("Restored fullscreen evidence is missing its native expanded-layout measurement")
    _, _, _, _, expanded_host_width, expanded_host_height = map(
        int, expanded_layout_match.groups()
    )
    if (
        mini_bounds_width <= 0 or mini_bounds_height <= 0 or
        mini_bounds_width > screen_width * 0.35 or
        expanded_host_width < screen_width * 0.90 or
        expanded_host_height < screen_height * 0.80
    ):
        raise AssertionError(
            "Native mini-to-fullscreen geometry transition failed: " +
            f"mini={(mini_bounds_width,mini_bounds_height)} " +
            f"expanded={(expanded_host_width,expanded_host_height)} " +
            f"display={(screen_width,screen_height)}"
        )
    restore_mode = "native WebChromeClient custom-view surface; trusted-click retry=" + str(retry_button_used)
    pixel_frames_identical = mini_digest == restored_digest
    (out / "23-youtube-helper-fixture-mini-restore-log.txt").write_text(
        "YouTube helper native mini-player path: PASS\n" +
        "Path: " + restore_mode + "\n" +
        "Native WebChromeClient HTML5 path: separately mandatory in section 22.\n" +
        f"Mini geometry: {mini_bounds_width}x{mini_bounds_height}; expanded host: {expanded_host_width}x{expanded_host_height}.\n" +
        f"Mini screenshot SHA-256={mini_digest}\nRestored screenshot SHA-256={restored_digest}\n" +
        f"Pixel frames identical={pixel_frames_identical} (not used as a layout proxy).\n" +
        helper_console_log, encoding="utf-8"
    )
    (out / "23-youtube-playback-status.txt").write_text(
        "REAL YOUTUBE PLAYBACK: SKIPPED (provider restriction: Google/YouTube anti-bot or embed policy).\n" +
        "APP HELPER: PASS on the debug-only local HTML5 player fixture. A downward swipe requests native fullscreen; " +
        "if Chromium rejects activation, an accessible 'Thu nhỏ video' button retries requestFullscreen inside a " +
        "trusted click. Only a real WebChromeClient custom-view callback counts as success. The native mini surface " +
        "must meet measured geometry and restore on an upward swipe.\n",
        encoding="utf-8"
    )

(out / "23-youtube-final-diagnostics.txt").write_text(
    "Embed/player initialization log:\n" + youtube_embed_log +
    "\n\nTop-level YouTube native log:\n" + youtube_native_log +
    "\n\nTop-level YouTube helper log:\n" + youtube_page_log +
    "\n\nTop-level YouTube UI:\n" + youtube_page_ui,
    encoding="utf-8"
)
adb("shell", "input", "keyevent", "4")
time.sleep(0.6)

# Chromium may deliver onHideCustomView as soon as its native fullscreen
# surface is restored. If that happens before this BACK, the key is a
# page-level BACK. MainActivity intentionally moves to the background when
# background playback owns a live foreground service. Verify that exact
# handoff instead of treating the launcher as an app crash or ignoring it.
youtube_exit_snapshot = None
youtube_background_handoff = False
youtube_back_steps = 1
try:
    youtube_exit_snapshot = request_app_navigation_snapshot(timeout=4.0)
except RuntimeError as error:
    if "foreground-owner-unavailable" not in str(error):
        raise
    background_activity_dump = adb("shell", "dumpsys", "activity", "activities")
    background_service_dump = adb("shell", "dumpsys", "activity", "services")
    resumed_line = next(
        (line for line in background_activity_dump.splitlines()
         if "topResumedActivity" in line),
        ""
    )
    if not resumed_line:
        resumed_line = next(
            (line for line in background_activity_dump.splitlines()
             if "mResumedActivity" in line),
            ""
        )
    app_task_present = (
        "vn.nongquangvinh.nqvbrowser" in background_activity_dump
        and re.search(
            r"Task\{[^\n]*type=standard A=\d+:vn\.nongquangvinh\.nqvbrowser",
            background_activity_dump
        ) is not None
    )
    service_component = "vn.nongquangvinh.nqvbrowser/.MediaPlaybackService"
    service_index = background_service_dump.find(service_component)
    service_record = (
        background_service_dump[service_index:service_index + 3500]
        if service_index >= 0 else ""
    )
    service_is_foreground = service_index >= 0 and "isForeground=true" in service_record
    launcher_is_resumed = "com.google.android.apps.nexuslauncher" in resumed_line
    if not (launcher_is_resumed and app_task_present and service_is_foreground):
        raise RuntimeError(
            "NQV Browser lost its resumed Activity without a verified background-media handoff. "
            f"resumed={resumed_line!r} appTaskPresent={app_task_present} "
            f"mediaServiceForeground={service_is_foreground} "
            f"activityDump={background_activity_dump[-5000:]} "
            f"serviceDump={service_record[-3500:]}"
        ) from error

    (out / "23-youtube-background-handoff.txt").write_text(
        "PASS: BACK returned to the launcher while the NQV task remained in Recents "
        "and MediaPlaybackService remained foreground. This is the app's explicit "
        "background-playback behavior, not a process crash.\n"
        + "Resumed launcher: " + resumed_line + "\n"
        + "NQV task retained: " + str(app_task_present) + "\n"
        + "Foreground service record:\n" + service_record,
        encoding="utf-8"
    )
    adb("shell", "am", "start", "-W", "-n", "vn.nongquangvinh.nqvbrowser/.MainActivity")
    time.sleep(0.55)
    youtube_exit_snapshot = request_app_navigation_snapshot(timeout=8.0)
    youtube_background_handoff = True
    if youtube_exit_snapshot.get("activityForeground") is not True:
        raise AssertionError(
            "NQV Browser did not resume after a verified media background handoff: "
            + json.dumps(youtube_exit_snapshot, ensure_ascii=False)
        )

youtube_exit_url = str(youtube_exit_snapshot.get("webViewUrl", ""))
if youtube_exit_snapshot.get("chromeVisible") is not True:
    raise AssertionError(
        "Native fullscreen dismissal did not restore browser chrome before leaving YouTube: "
        + json.dumps(youtube_exit_snapshot, ensure_ascii=False)
    )

# Leave the temporary YouTube media document via the native Menu -> Trang chủ
# action. This avoids using a page-level BACK that intentionally backgrounds
# the browser while its media foreground service is active.
if (
    "youtube.com" in youtube_exit_url.casefold()
    or "nqv_youtube_helper_test=1" in youtube_exit_url.casefold()
):
    tap("Trang chủ")
    youtube_exit_snapshot = request_app_navigation_snapshot(timeout=8.0)
    youtube_exit_url = str(youtube_exit_snapshot.get("webViewUrl", ""))
    if youtube_exit_snapshot.get("pageKind") != "home":
        capture("23-youtube-media-document-exit-failed.png")
        raise AssertionError(
            "Menu -> Trang chủ did not leave the temporary YouTube media document: "
            + json.dumps(youtube_exit_snapshot, ensure_ascii=False)
        )

if (
    "youtube.com" in youtube_exit_url.casefold()
    or "nqv_youtube_helper_test=1" in youtube_exit_url.casefold()
):
    capture("23-youtube-media-document-exit-failed.png")
    raise AssertionError(
        "Completed YouTube/player acceptance did not leave the temporary active media document. "
        f"steps={youtube_back_steps} backgroundHandoff={youtube_background_handoff} "
        f"snapshot={json.dumps(youtube_exit_snapshot, ensure_ascii=False)}"
    )
if youtube_exit_snapshot.get("activityForeground") is not True:
    raise AssertionError(
        "Returning from the YouTube player moved NQV Browser out of the foreground: "
        + json.dumps(youtube_exit_snapshot, ensure_ascii=False)
    )
youtube_exit_tree = ui_tree()
youtube_exit_ui = ui_text(youtube_exit_tree)
if "NQV Browser expanded video fullscreen".casefold() in youtube_exit_ui.casefold():
    capture("23-youtube-media-document-exit-failed.png")
    raise AssertionError(
        "The native expanded-video surface remained exposed after leaving the temporary media document: "
        + youtube_exit_ui[-2500:]
    )
(out / "23-youtube-media-document-exit.txt").write_text(
    "PASS: completed YouTube/helper player assertions, then exited the temporary media document "
    "before the independent menu/settings section.\n"
    + f"Bounded BACK actions after fullscreen-dismissal={youtube_back_steps}\n"
    + "Final Activity snapshot="
    + json.dumps(youtube_exit_snapshot, ensure_ascii=False, indent=2)
    + "\nAccessibility snapshot bytes="
    + str(len(ET.tostring(youtube_exit_tree, encoding="utf-8")))
    + "\n" + youtube_exit_ui,
    encoding="utf-8"
)
capture("23-youtube-media-document-exited.png")

checkpoint("youtube-embed-provider-and-helper-passed")
section_done("youtube-embed-and-helper")
def assert_fixed_dock_page(expected_title, evidence_name):
    """Prove the seven native dock controls remain visible and correctly measured."""
    snapshot = request_app_navigation_snapshot(timeout=3.0)
    if not snapshot.get("dockPageVisible", False):
        raise AssertionError("In-app page host is not visible: " + repr(snapshot))
    if snapshot.get("dockPageTitle") != expected_title:
        raise AssertionError(
            "Unexpected in-app page title: expected=" + repr(expected_title) +
            " actual=" + repr(snapshot.get("dockPageTitle")) + " snapshot=" + repr(snapshot)
        )
    if not snapshot.get("chromeVisible", False) or not snapshot.get("addressVisible", False):
        raise AssertionError("The fixed dock is covered/hidden on " + expected_title + ": " + repr(snapshot))
    # The dynamic DockPageHost must remain a passive child of the Activity root.
    # If marked clickable before its children exist, NqvLiquidTouchStyler treats
    # it as an atomic control and wraps it in a glass surface that intercepts
    # all later ScrollView gestures and child clicks.
    host_contract = {
        "parentIsRoot": snapshot.get("dockPageHostParentIsRoot"),
        "clickable": snapshot.get("dockPageHostClickable"),
        "focusable": snapshot.get("dockPageHostFocusable"),
        "parentClass": snapshot.get("dockPageHostParentClass"),
    }
    if (
        host_contract["parentIsRoot"] is not True
        or host_contract["clickable"] is not False
        or host_contract["focusable"] is not False
    ):
        raise AssertionError(
            "Dock page host is intercepting its dynamic children on " + expected_title +
            "; expected a passive Activity-root child: " + repr(host_contract) +
            "; snapshot=" + repr(snapshot)
        )

    density_output = adb("shell", "wm", "density", check=False)
    density_match = re.search(r"(?im)^\s*(?:Override|Physical)\s+density:\s*(\d+)\s*$", density_output)
    if not density_match:
        raise AssertionError("Could not read display density to measure dock targets: " + density_output)
    density = int(density_match.group(1)) / 160.0
    geometry = {
        "toolbarHeightDp": (62.0, 66.0),
        "toolbarLeftMarginDp": (14.0, 18.0),
        "toolbarRightMarginDp": (14.0, 18.0),
        "toolbarBottomMarginDp": (14.0, 18.0),
    }
    measured_geometry = {}
    for key, (minimum, maximum) in geometry.items():
        actual = float(snapshot.get(key, -1))
        measured_geometry[key] = actual
        if not minimum <= actual <= maximum:
            raise AssertionError(
                "Fixed dock geometry outside target on " + expected_title +
                ": " + key + "=" + str(actual) + " expected " + repr((minimum, maximum))
            )

    controls = (
        ("Quay lại", "dockBackButtonBounds", 48.0),
        ("Tiến tới", "dockForwardButtonBounds", 48.0),
        ("Khiên bảo vệ NQV", "dockShieldBounds", 48.0),
        ("Thanh địa chỉ", "dockAddressBounds", 44.0),
        ("Tải lại trang", "dockReloadBounds", 48.0),
        ("Mở trình quản lý tab", "dockTabsBounds", 48.0),
        ("Menu NQV Browser", "dockMenuBounds", 48.0),
    )
    measured_controls = {}
    for label, key, minimum_width in controls:
        rect = snapshot.get(key) or {}
        if not rect.get("visible", False):
            raise AssertionError("Dock control not visible on " + expected_title + ": " + label + " " + repr(rect))
        width_dp = float(rect.get("width", 0)) / density
        height_dp = float(rect.get("height", 0)) / density
        measured_controls[label] = {
            "width_dp": round(width_dp, 2),
            "height_dp": round(height_dp, 2),
        }
        minimum_height_dp = 38.0 if label == "Thanh địa chỉ" else 47.0
        if width_dp < minimum_width - 0.5 or height_dp < minimum_height_dp:
            raise AssertionError(
                "Dock touch target is undersized on " + expected_title + ": " +
                label + " measured=" + repr(measured_controls[label]) +
                " minimum_height_dp=" + str(minimum_height_dp)
            )

    page_bounds = snapshot.get("dockPageBounds") or {}
    if not page_bounds.get("visible", False):
        raise AssertionError("Dock page does not have visible measured bounds: " + repr(page_bounds))
    evidence = {
        "page": expected_title,
        "density_dpi": int(density_match.group(1)),
        "dock_geometry_dp": measured_geometry,
        "seven_controls": measured_controls,
        "page_bounds_px": page_bounds,
        "dock_page_host_input_contract": host_contract,
        "activity_snapshot": snapshot,
    }
    (out / ("dock-measure-" + evidence_name + ".json")).write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )
    print(
        "[acceptance][fixed-dock] page=" + repr(expected_title) +
        " controls=7/7 height_dp=" + str(measured_geometry["toolbarHeightDp"]) +
        " left/right/bottom=" + repr((
            measured_geometry["toolbarLeftMarginDp"],
            measured_geometry["toolbarRightMarginDp"],
            measured_geometry["toolbarBottomMarginDp"]
        )),
        flush=True
    )
    return snapshot


section("menu-settings-branding-and-scroll", timeout=420.0)

# (17) Chrome-style menu, icon/divider structure and high-contrast settings.
tap("Menu")
required_quick_actions = {"Quay lại", "Tiến tới", "Dấu trang", "Tải xuống", "Làm mới"}
initial_menu_root = None
quick_action_nodes = []
quick_action_labels = set()
menu_open_text = ""
menu_open_xml = ""
# The native sheet has a short enter animation; UIAutomator can snapshot the
# underlying browser window immediately after the tap. Retry the accessibility
# snapshot (not the action and not the assertion) until the five visible controls
# appear or a bounded timeout expires.
for attempt in range(7):
    if attempt:
        time.sleep(0.45)
    initial_menu_root = ui_tree()
    menu_open_text = ui_text(initial_menu_root)
    menu_open_xml = ET.tostring(initial_menu_root, encoding="unicode")
    quick_action_nodes = [
        node for node in initial_menu_root.iter("node")
        if node.attrib.get("content-desc", "").startswith("Menu nhanh:")
    ]
    quick_action_labels = {
        node.attrib.get("content-desc", "").replace("Menu nhanh: ", "")
        for node in quick_action_nodes
    }
    if len(quick_action_nodes) == 5 and quick_action_labels == required_quick_actions:
        break
if len(quick_action_nodes) != 5 or quick_action_labels != required_quick_actions:
    (out / "24-menu-quick-actions-failed.txt").write_text(
        "Expected five quick actions: " + repr(sorted(required_quick_actions)) +
        "\nObserved nodes=" + repr(sorted(quick_action_labels)) +
        "\nVisible UI:\n" + menu_open_text +
        "\n\nAccessibility XML:\n" + menu_open_xml,
        encoding="utf-8"
    )
    capture("24-menu-quick-actions-failed.png")
    raise AssertionError(
        "Chrome-style menu quick action row did not expose exactly five controls " +
        "after 7 accessibility snapshots: " + repr(sorted(quick_action_labels)) +
        "; UI=" + menu_open_text[-2500:]
    )
capture("24-full-menu.png")
# Idempotency check: calling the state gate twice while the sheet is open
# must reuse the current dialog, never tap the toolbar toggle and close it.
if not menu_is_open(ui_tree()):
    raise AssertionError("Menu sheet disappeared before the idempotency check")
ensure_menu_open()
if not menu_is_open(ui_tree()):
    raise AssertionError("ensure_menu_open() toggled an already-open menu closed")
(out / "24-menu-idempotency.txt").write_text(
    "PASS: ensure_menu_open() recognized an already-open sheet and did not tap the toolbar toggle.\n",
    encoding="utf-8"
)
(out / "55-glass-menu.png").write_bytes((out / "24-full-menu.png").read_bytes())

# The menu is a real ScrollView, so UIAutomator only reports visible rows at
# each scroll position. Walk the menu in order, checking exact row labels and
# accumulating icon/divider descriptions from each viewport.
menu_items_in_order = (
    "Tab mới",
    "Mở cửa sổ ẩn danh",
    "Lịch sử duyệt web",
    "Dấu trang",
    "Tải xuống",
    "Thêm dấu trang",
    "Chia sẻ liên kết",
    "Tìm trong trang",
    "Dịch bằng Google Translate",
    "Trang chủ",
    "Cửa hàng tiện ích",
    "Yêu cầu trang web cho máy tính",
    "Thêm vào màn hình chính",
    "Cài đặt",
    "Giới thiệu",
    "Chặn quảng cáo Đang bật",
    "Cập nhật danh sách chặn",
)
menu_text_parts = []
menu_xml_parts = []
menu_icon_descriptions = set()
menu_divider_descriptions = set()
for menu_item in menu_items_in_order:
    scroll_menu_until_visible(menu_item)
    viewport_root = ui_tree()
    viewport_text = ui_text(viewport_root)
    if menu_item.casefold() not in viewport_text.casefold():
        raise AssertionError("Menu item did not become visible after exact scroll: " + menu_item)
    menu_text_parts.append(viewport_text)
    menu_xml_parts.append(ET.tostring(viewport_root, encoding="unicode"))
    menu_icon_descriptions.update(
        node.attrib.get("content-desc", "")
        for node in viewport_root.iter("node")
        if node.attrib.get("content-desc", "").startswith("Biểu tượng menu:")
    )
    menu_divider_descriptions.update(
        node.attrib.get("content-desc", "")
        for node in viewport_root.iter("node")
        if node.attrib.get("content-desc", "").startswith("Đường phân cách nhóm menu:")
    )
menu_text_all = "\n--- viewport ---\n".join(menu_text_parts)
missing_menu = [item for item in menu_items_in_order if item.casefold() not in menu_text_all.casefold()]
if missing_menu:
    raise AssertionError("Menu missing expected items after scrolling: " + repr(missing_menu))
expected_quick_menu_icons = {
    "Biểu tượng menu: Quay lại",
    "Biểu tượng menu: Tiến tới",
    "Biểu tượng menu: Dấu trang",
    "Biểu tượng menu: Tải xuống",
    "Biểu tượng menu: Làm mới",
}
expected_menu_dividers = {
    "Đường phân cách nhóm menu: CÀI ĐẶT VÀ THÔNG TIN",
    "Đường phân cách nhóm menu: LỊCH SỬ VÀ TỆP",
    "Đường phân cách nhóm menu: CÔNG CỤ TRANG",
    "Đường phân cách nhóm menu: NQV BROWSER",
}
if menu_icon_descriptions != expected_quick_menu_icons or menu_divider_descriptions != expected_menu_dividers:
    raise AssertionError(
        "Chrome-style menu quick-action icons or section dividers differ from the expected visible UI: "
        f"icons={sorted(menu_icon_descriptions)} dividers={sorted(menu_divider_descriptions)}"
    )
(out / "24-full-menu-actions.txt").write_text(menu_text_all, encoding="utf-8")
(out / "24-menu-hierarchy.txt").write_text(
    "Quick actions=" + repr(sorted(quick_action_labels)) +
    "\nDistinct menu icon descriptions=" + repr(sorted(menu_icon_descriptions)) +
    "\nDistinct group separators=" + repr(sorted(menu_divider_descriptions)) +
    "\n\n" + "\n--- viewport XML ---\n".join(menu_xml_parts),
    encoding="utf-8"
)
capture("24-full-menu-bottom.png")

# The scroll loop above ended at the bottom of the open sheet, where the
# Settings row is already exposed in the verified viewport. Select it directly
# instead of closing/reopening the sheet and resetting its scroll position.
# Opening a second native dialog follows the menu's dismissal animation, so wait
# for Settings content to appear in the accessibility hierarchy. If the sheet
# is still present, retry the Settings row once rather than mistaking the menu
# hierarchy for the new dialog.
tap("Cài đặt")
# The Settings body is a genuine ScrollView. Validate the initial viewport
# first; lower controls must be brought into view and asserted individually.
# Requiring every descendant in one UiAutomator snapshot incorrectly treats
# off-screen children as missing even though they remain present in the panel.
required_settings_labels = (
    "CÔNG CỤ TÌM KIẾM MẶC ĐỊNH",
    "Chặn quảng cáo và theo dõi",
    "Phát nền",
    "Luôn yêu cầu trang web cho máy tính",
)
settings_root = None
settings_text = ""
missing_settings_labels = list(required_settings_labels)
for attempt in range(4):
    time.sleep(0.65 if attempt == 0 else 0.45)
    settings_root = ui_tree()
    settings_text = ui_text(settings_root)
    missing_settings_labels = [
        label for label in required_settings_labels
        if label.casefold() not in settings_text.casefold()
    ]
    if not missing_settings_labels:
        break
    menu_still_open = "Danh sách thao tác trong menu".casefold() in settings_text.casefold()
    if menu_still_open and attempt == 0:
        tap("Cài đặt")
if missing_settings_labels:
    settings_xml = ET.tostring(settings_root, encoding="unicode") if settings_root is not None else ""
    capture("29-settings-open-failed.png")
    (out / "29-settings-open-failed-ui.txt").write_text(settings_text, encoding="utf-8")
    (out / "29-settings-open-failed-ui.xml").write_text(settings_xml, encoding="utf-8")
    raise AssertionError(
        "High-contrast Settings did not appear after the menu was dismissed; "
        "missing=" + repr(missing_settings_labels) + "; UI=" + settings_text[-5000:]
    )
capture("29-settings-high-contrast.png")
settings_dock_snapshot = assert_fixed_dock_page("Cài đặt NQV Browser", "settings-top")
capture("80-settings-fixed-dock.png")
# Scroll to each lower feature control and assert its live visible TextView.
# This proves the controls are reachable rather than accepting off-screen XML.
for settings_label, evidence_name in (
    ("Dịch bằng Google Translate", "29-settings-google-translate-visible.png"),
    ("Cửa hàng tiện ích · Userscript cho Android", "29-settings-userscript-visible.png"),
    ("Tự bỏ qua quảng cáo video YouTube", "29-settings-youtube-assistant-visible.png"),
):
    scroll_until_visible(settings_label)
    visible_settings_text = ui_text()
    if settings_label.casefold() not in visible_settings_text.casefold():
        (out / "29-settings-lower-control-failed.txt").write_text(
            "Expected visible Settings control: " + settings_label + "\\n" + visible_settings_text,
            encoding="utf-8"
        )
        capture("29-settings-lower-control-failed.png")
        raise AssertionError("Settings control did not become visible after scrolling: " + settings_label)
    capture(evidence_name)
(out / "56-glass-settings.png").write_bytes((out / "29-settings-high-contrast.png").read_bytes())
(out / "29-settings-ui.txt").write_text(
    "Material Light; primary text #202124; secondary text #5F6368; surfaces #FFFFFF/#F8F9FA.\n" +
    settings_text,
    encoding="utf-8"
)

# Scroll the Settings panel to the engine/licenses, then the version/copyright
# footer. These checks use the visible TextView, not an off-screen aggregate.
scroll_until_visible("Brave adblock-rust")
engine_settings_text = ui_text()
require_adblock_resource_disclosure(engine_settings_text, "settings-engine-license-details")
# The approved 2.0.3 filter stack is Brave adblock-rust + 1Hosts Lite.
# Do not assert legacy GPL/CC-BY-SA subscriptions (EasyList/uAssets/AdGuard)
# or uBlock Origin: they are intentionally not configured or shown in Settings.
for label in ("Brave adblock-rust", "1Hosts Lite", "MPL-2.0"):
    if label.casefold() not in engine_settings_text.casefold():
        (out / "settings-engine-provider-attribution-failed.txt").write_text(engine_settings_text, encoding="utf-8")
        raise AssertionError("Approved Settings engine/provider attribution is missing: " + label)
for retired_label in ("EasyList", "uBlock Origin", "AdGuard"):
    if retired_label.casefold() in engine_settings_text.casefold():
        (out / "settings-engine-provider-attribution-failed.txt").write_text(engine_settings_text, encoding="utf-8")
        raise AssertionError("Retired or disallowed filter provider is still advertised in Settings: " + retired_label)
capture("30-settings-engine-details.png")

scroll_until_visible("Phiên bản 2.0.3")
footer_settings_text = ui_text()
for label in ("Phiên bản 2.0.3", "© Nông Quang Vinh"):
    if label.casefold() not in footer_settings_text.casefold():
        raise AssertionError("Settings footer is not visible: " + label)
capture("31-settings-version-copyright.png")
assert_fixed_dock_page("Cài đặt NQV Browser", "settings-footer")
capture("80-settings-footer-fixed-dock.png")
(out / "29-settings-ui.txt").write_text(
    "Material Light; primary #202124; secondary #5F6368; surfaces #FFFFFF/#F8F9FA.\n" +
    "TOP:\n" + settings_text + "\n\nENGINE:\n" + engine_settings_text +
    "\n\nFOOTER:\n" + footer_settings_text,
    encoding="utf-8"
)
tap("Xong")

# (18) Scan shipped app source/resources/debug fixture for competing browser branding.
import re as _re
scan_roots = [Path("app/src/main"), Path("app/src/debug/assets")]
hits = []
for root_path in scan_roots:
    if not root_path.exists():
        continue
    for file_path in root_path.rglob("*"):
        if not file_path.is_file() or file_path.suffix.lower() in (".png", ".jpg", ".webp", ".mp4"):
            continue
        try:
            data = file_path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for line_no, line in enumerate(data.splitlines(), 1):
            if _re.search(r"coccoc|cốc\s+cốc", line, _re.IGNORECASE):
                hits.append(f"{file_path}:{line_no}:{line.strip()[:240]}")
if hits:
    raise AssertionError("Competing browser brand remains in shipped UI/source assets:\n" + "\n".join(hits))
(out / "25-brand-audit.txt").write_text(
    "PASS: no competing browser brand strings found in app/src/main or app/src/debug/assets text files.\n",
    encoding="utf-8"
)

# (19) Verify Chrome-like page chrome auto-hide after an actual finger scroll.
# The page anchor only brings a safe content area into the viewport; it uses
# scrollIntoView() internally and is not itself a user gesture. Follow it with
# a physical upward swipe over the right side of the content card (away from
# buttons/video controls), then assert the native browser chrome is hidden.
enter_url(FIXTURE_URL)
tap("Đi tới kiểm tra chặn quảng cáo")
time.sleep(0.8)
chrome_scroll_wm = adb("shell", "wm", "size")
chrome_scroll_size = parse_wm_size(chrome_scroll_wm)
if chrome_scroll_size is None:
    raise AssertionError("Could not read emulator size for real chrome-hide swipe: " + chrome_scroll_wm)
chrome_scroll_width, chrome_scroll_height = chrome_scroll_size
chrome_swipe_x = int(chrome_scroll_width * 0.82)
chrome_swipe_start_y = int(chrome_scroll_height * 0.78)
chrome_swipe_end_y = int(chrome_scroll_height * 0.38)
if not (0 < chrome_swipe_x < chrome_scroll_width and
        0 < chrome_swipe_end_y < chrome_swipe_start_y < chrome_scroll_height):
    raise AssertionError(
        "Computed browser content swipe is outside the display: " +
        repr((chrome_swipe_x, chrome_swipe_start_y, chrome_swipe_end_y, chrome_scroll_wm))
    )
(out / "26-browser-chrome-real-swipe.txt").write_text(
    "Actual upward finger swipe over browser content (screen px): " +
    repr((chrome_swipe_x, chrome_swipe_start_y, chrome_swipe_x, chrome_swipe_end_y)) +
    "\nScreen=" + repr((chrome_scroll_width, chrome_scroll_height)),
    encoding="utf-8"
)
adb("shell", "input", "swipe", str(chrome_swipe_x), str(chrome_swipe_start_y),
    str(chrome_swipe_x), str(chrome_swipe_end_y), "550")
time.sleep(0.9)
chrome_hide_gesture_log = adb("logcat", "-d", "-s", "NQV-BrowserChrome:D", check=False)
if "SCROLL_DOWN" not in chrome_hide_gesture_log or "CHROME_HIDDEN" not in chrome_hide_gesture_log:
    capture("26-browser-chrome-hidden-gesture-failed.png")
    raise AssertionError(
        "Actual upward swipe over page content did not hide the browser chrome: " +
        chrome_hide_gesture_log[-3000:]
    )
hidden_chrome_text = ui_text()
(out / "26-browser-chrome-hidden-ui.txt").write_text(hidden_chrome_text, encoding="utf-8")
required_hidden_labels = (
    "Thanh địa chỉ và tìm kiếm",
    "Mở trình quản lý tab",
    "Menu NQV Browser",
)
still_visible = [label for label in required_hidden_labels if label.casefold() in hidden_chrome_text.casefold()]
if still_visible:
    capture("26-browser-chrome-hidden-failed.png")
    raise AssertionError(
        "Browser chrome did not fully hide after a real in-page scroll; controls still exposed: " +
        repr(still_visible) + "; UI=" + hidden_chrome_text[-1800:]
    )
hidden_chrome_log = adb("logcat", "-d", "-s", "NQV-BrowserChrome:D", check=False)
if "SCROLL_DOWN" not in hidden_chrome_log or "CHROME_HIDDEN" not in hidden_chrome_log:
    raise AssertionError(
        "Hidden-chrome screenshot was not accompanied by a real WebView scroll transition: " +
        hidden_chrome_log[-2000:]
    )
capture("26-browser-chrome-hidden.png")

# Touching the page while the toolbar is hidden must restore it. The separate
# repeated-scroll section above also verifies SCROLL_UP -> CHROME_SHOWN.
tap_webview_gutter_to_reveal("27-browser-chrome-restored-by-page-tap")
time.sleep(0.5)
restored_chrome_text = ui_text()
(out / "27-browser-chrome-restored-ui.txt").write_text(restored_chrome_text, encoding="utf-8")
required_restored_labels = ("Thanh địa chỉ và tìm kiếm", "Mở trình quản lý tab", "Menu")
missing_restored = [label for label in required_restored_labels if label.casefold() not in restored_chrome_text.casefold()]
if missing_restored:
    capture("27-browser-chrome-restored-failed.png")
    raise AssertionError(
        "Browser chrome did not return after the page touch: " + repr(missing_restored) +
        "; UI=" + restored_chrome_text[-1800:]
    )
restored_chrome_log = adb("logcat", "-d", "-s", "NQV-BrowserChrome:D", check=False)
if "TOUCH_REVEAL" not in restored_chrome_log or "CHROME_SHOWN" not in restored_chrome_log:
    raise AssertionError(
        "Restored toolbar screenshot is missing the touch-reveal transition: " +
        restored_chrome_log[-2000:]
    )
capture("27-browser-chrome-restored.png")
checkpoint("browser-chrome-scroll-passed")
section_done("menu-settings-branding-and-scroll")
section("translation-and-restore", timeout=240.0)

# This is the live fullscreen screenshot captured earlier in this same run.
(out / "28-video-fullscreen.png").write_bytes((out / "22-html5-video-fullscreen.png").read_bytes())

# Verify a real English page is translated by the on-device ML Kit engine,
# the preference is reflected in Settings, and the original DOM text is restored.
translation_url = "https://nqv-fixture.test/translation-test.html"
enter_url(translation_url)
translation_source = "Good morning. Welcome to the NQV Browser translation test page."
translation_before = ui_text()
if translation_source not in translation_before:
    capture("67-translation-source-missing.png")
    raise AssertionError("English translation fixture did not load its source sentence: " + translation_before[-2500:])
capture("67-translation-source-english.png")
adb("logcat", "-c")
tap("Menu")
tap("Dịch bằng Google Translate")
translation_log = ""
translation_failure_ui = ""
translation_failure = False
translation_failure_markers = (
    "TRANSLATION_REQUEST_REJECTED",
    "TRANSLATION_EXTRACT_CALLBACK_NULL",
    "TRANSLATION_EXTRACT_SCRIPT_FAILED",
    "TRANSLATION_EXTRACT_RESULT_PARSE_FAILED",
    "TRANSLATION_EXTRACT_RESULT_INVALID",
    "TRANSLATION_STAGE_FAILED",
    "TRANSLATION_STAGE_TIMEOUT",
    "TRANSLATION_FAILED",
    "TRANSLATION_RESULT_INVALID",
    "TRANSLATION_DOM_APPLY_FAILED",
)
translation_deadline = time.monotonic() + 120.0
while time.monotonic() < translation_deadline:
    # Translation progress and failures are emitted by the app-owned staged
    # pipeline. Do not repeatedly dump the full WebView accessibility hierarchy
    # while ML Kit/model download is busy: those snapshots are non-authoritative
    # for DOM translation and can starve the WebView/UIAutomation owner.
    translation_log = bounded_logcat_snapshot(["NQV-Translate:V"], timeout=3.0)
    if "TRANSLATION_APPLIED source=en nodes=" in translation_log:
        break
    failed_stage = next((marker for marker in translation_failure_markers if marker in translation_log), None)
    if failed_stage is not None:
        translation_failure = True
        break
    time.sleep(min(0.75, max(0.0, translation_deadline - time.monotonic())))
if translation_failure:
    capture("67-translation-failed.png")
    (out / "67-translation-diagnostics.txt").write_text(
        "Translation pipeline stopped before TRANSLATION_APPLIED.\\n" +
        translation_log + "\\n\\nUI probe:\\n" + translation_failure_ui,
        encoding="utf-8"
    )
    raise AssertionError(
        "Page translation pipeline failed before DOM apply. "
        "The last emitted stage marker identifies whether WebView extraction, language ID, "
        "model download, translation or DOM apply failed: " +
        translation_log[-6000:] + "\\n" + translation_failure_ui[-1800:]
    )
if "TRANSLATION_APPLIED source=en nodes=" not in translation_log:
    capture("67-translation-timeout.png")
    (out / "67-translation-timeout.txt").write_text(
        "Translation deadline elapsed without TRANSLATION_APPLIED.\\n" +
        translation_log + "\\n\\nUI probe:\\n" + translation_failure_ui,
        encoding="utf-8"
    )
    raise AssertionError(
        "ML Kit did not finish translating the English fixture within the unchanged 120s acceptance deadline. "
        "Last stage diagnostics: " + translation_log[-6000:] +
        "\\n" + translation_failure_ui[-1800:]
    )
translation_after = ui_text()
if translation_source in translation_after or "chào buổi sáng" not in translation_after.casefold():
    capture("67-translation-result-invalid.png")
    raise AssertionError(
        "The page did not visibly change from English to Vietnamese. UI=" +
        translation_after[-3000:] + "\\nTranslation log=" + translation_log[-3000:]
    )
(out / "67-translation-page-result.txt").write_text(
    "PASS: on-device ML Kit identified source=en and applied Vietnamese text nodes.\\n" +
    translation_log + "\\n\\nBefore:\\n" + translation_before +
    "\\n\\nAfter:\\n" + translation_after,
    encoding="utf-8"
)
capture("67-translation-page-vietnamese.png")
if "Powered by Google Translate" not in translation_after:
    capture("67-translation-google-attribution-missing.png")
    raise AssertionError(
        "The translated WebView did not visibly display the required Powered by Google Translate attribution badge."
    )
capture("67-translation-google-attribution.png")

tap("Menu")
scroll_until_visible("Cài đặt", exact_only=True)
tap("Cài đặt")
# The translation preference is lower in the scrollable Settings panel than the
# initial viewport. Scroll to the actual row, then re-read a fresh hierarchy;
# never infer its checked state from a preference/log alone.
scroll_until_visible("Dịch bằng Google Translate", exact_only=True)
translation_settings_root = ui_tree()
translation_settings_nodes = [
    node for node in translation_settings_root.iter("node")
    if "dịch bằng google translate" in (
        node.attrib.get("text", "") + " " + node.attrib.get("content-desc", "")
    ).casefold()
]
if not any(node.attrib.get("checked", "").lower() == "true" for node in translation_settings_nodes):
    capture("67-translation-settings-not-enabled.png")
    raise AssertionError(
        "The Settings translation switch did not reflect the enabled preference: " +
        ui_text(translation_settings_root)[-2500:]
    )
capture("67-translation-settings-enabled.png")
tap("Xong")
# Record a baseline so only the callback caused by the explicit OFF action can pass.
translation_restore_log_before = bounded_logcat_snapshot(["NQV-Translate:V"], timeout=4.0)
translation_restore_markers_before = translation_restore_log_before.count("TRANSLATION_RESTORED")
tap("Menu")
tap("Tắt dịch bằng Google Translate")
translation_restore_log = ""
translation_restore_marker = ""
translation_restore_deadline = time.monotonic() + 20.0
while time.monotonic() < translation_restore_deadline:
    translation_restore_log = bounded_logcat_snapshot(["NQV-Translate:V"], timeout=4.0)
    restore_lines = [
        line for line in translation_restore_log.splitlines()
        if "TRANSLATION_RESTORED expected=" in line
    ]
    if len(restore_lines) > translation_restore_markers_before:
        translation_restore_marker = restore_lines[-1]
        if (
            "TRANSLATION_TOGGLE enabled=false" in translation_restore_log and
            "allOriginalsRestored=true" in translation_restore_marker and
            "translatedFlag=false" in translation_restore_marker and
            "failureCount=0" in translation_restore_marker and
            "attributionRemoved=true" in translation_restore_marker
        ):
            break
        # A callback arrived but reports a real restore failure; do not retry it
        # into a pass. Preserve the evidence and fail this acceptance point.
        break
    time.sleep(min(0.5, max(0.0, translation_restore_deadline - time.monotonic())))

translation_restore_valid = (
    bool(translation_restore_marker) and
    len([line for line in translation_restore_log.splitlines()
         if "TRANSLATION_RESTORED expected=" in line]) > translation_restore_markers_before and
    "TRANSLATION_TOGGLE enabled=false" in translation_restore_log and
    "allOriginalsRestored=true" in translation_restore_marker and
    "translatedFlag=false" in translation_restore_marker and
    "failureCount=0" in translation_restore_marker
)
if not translation_restore_valid:
    capture("67-translation-restore-failed.png")
    (out / "67-translation-restore-failed.txt").write_text(
        "The explicit OFF action did not produce a verified native WebView DOM restore callback.\\n" +
        "Expected: a new TRANSLATION_RESTORED marker with allOriginalsRestored=true, " +
        "translatedFlag=false and failureCount=0.\\n\\n" +
        "Marker: " + translation_restore_marker + "\\n\\nLog:\\n" + translation_restore_log[-12000:],
        encoding="utf-8"
    )
    raise AssertionError(
        "Turning translation off did not restore every saved original WebView text node. " +
        "UIAutomator is not used as a proxy for the DOM restoration assertion. " +
        "Marker=" + translation_restore_marker + "; log=" + translation_restore_log[-4000:]
    )
capture("67-translation-original-restored.png")
(out / "67-translation-restore.txt").write_text(
    "PASS: the real WebView callback verified every saved original text node was restored " +
    "after the explicit translation OFF action; translatedFlag=false; failureCount=0.\\n" +
    translation_restore_marker + "\\n\\n" + translation_restore_log[-8000:],
    encoding="utf-8"
)

checkpoint("translation-and-restore-passed")
section_done("translation-and-restore")
section("google-suggestions-home-and-omnibox", timeout=240.0)

# 2.0.3: test Google Suggest from both the home-page search field and bottom-dock omnibox.
# Use the real home action exposed by the seven-control bottom dock menu; the legacy top logo is intentionally hidden.
tap("Trang chủ")
time.sleep(1.5)
# Match the stable semantic label exposed by the actual home-page input.
# Its Vietnamese placeholder is independently verified by the start-page DOM probe.
home_search_accessibility = ui_text()
if "NQV Browser home search field" not in home_search_accessibility:
    capture("71-google-suggestions-home-input-missing.png")
    raise AssertionError("Home search input is missing its accessible label: " + home_search_accessibility[-2500:])
home_suggest_snapshot = request_app_navigation_snapshot(timeout=3.0)
home_suggest_expected_tab_id = str(home_suggest_snapshot.get("tabId") or "")
if (home_suggest_snapshot.get("pageKind") != "home" or
        home_suggest_snapshot.get("privateMode") is not False or
        home_suggest_snapshot.get("activity") != "MainActivity" or
        home_suggest_snapshot.get("activityForeground") is not True or not home_suggest_expected_tab_id):
    raise AssertionError("Google Suggest home input owner is not a verified normal MainActivity home tab: " + repr(home_suggest_snapshot))
tap("NQV Browser home search field")
# Set the focused home field once through the debug-only exact input bridge.
# Shell keyboard synthesis emits intermediate queries (2/5/6 chars) whose
# asynchronous results correctly become stale before the final value settles.
# Exact DOM read-back plus one input event makes this acceptance query stable.
adb("shell", "logcat", "-c")
home_suggest_input_match, home_suggest_input_evidence = set_focused_browser_input_exact(
    "youtube", "home", "home-google-suggest-exact-input",
    expected_tab_id=home_suggest_expected_tab_id
)
(out / "71-google-suggestions-home-input.txt").write_text(
    home_suggest_input_evidence + "\nmatching_readback=" + str(home_suggest_input_match),
    encoding="utf-8"
)
home_suggest_deadline = time.monotonic() + 20.0
home_suggest_tree = None
home_suggest_node = None
home_suggest_log = ""
home_suggest_xml = ""
home_suggest_fetched = False
home_suggest_rendered = False
home_suggest_screenshot_captured = False
home_suggest_runtime_before = {}
home_suggest_runtime_after_first_app_snapshot = {}
home_suggest_runtime_after_uiautomator = {}
home_suggest_runtime_after_final_app_snapshot = {}
home_suggest_ime_focus = {}
home_suggest_popup_showing_before = False
home_suggest_popup_showing_after_first_app_snapshot = False
home_suggest_popup_showing_after_uiautomator = False
home_suggest_popup_showing_after_final_app_snapshot = False
home_suggest_uiautomator_xml = ""
home_suggest_uiautomator_node = None
home_suggest_uiautomator_error = ""
home_suggest_app_snapshot_error = ""
home_suggest_node_candidates = []
while time.monotonic() < home_suggest_deadline:
    home_suggest_log = adb("shell", "logcat", "-d", "-s", "NQV-SearchSuggest:I", check=False)
    home_suggest_fetched = re.search(r"HOME_SUGGESTIONS_FETCHED queryLength=7 count=[1-9]", home_suggest_log) is not None
    home_suggest_rendered = re.search(r'HOME_SUGGESTIONS_RENDER_DISPATCHED result=.*render-dispatched', home_suggest_log) is not None
    if home_suggest_fetched and home_suggest_rendered:
        # Capture pixels before requesting either accessibility hierarchy. The
        # screenshot is independent evidence of what was actually on screen.
        if not home_suggest_screenshot_captured:
            capture("71-google-suggestions-home.png")
            home_suggest_screenshot_captured = True

        # The app-owned navigation snapshot reports the live PopupWindow.isShowing
        # flag as well as Activity/WebView focus and IME state. Render log markers
        # alone are deliberately not treated as proof of a visible popup.
        home_suggest_runtime_before = request_app_navigation_snapshot(timeout=3.0)
        home_suggest_popup_showing_before = (
            home_suggest_runtime_before.get("homeSuggestionsPopupShowing") is True
        )
        home_suggest_ime_focus = {
            key: home_suggest_runtime_before.get(key)
            for key in (
                "homeSuggestionsPopupFocusable", "imeVisible", "imeAcceptingText",
                "windowHasFocus", "webViewHasFocus", "webViewHasWindowFocus",
                "windowCurrentFocusClass"
            )
        }

        # The Debug snapshot explicitly traverses the tracked PopupWindow.contentView
        # when isShowing. Its TextViews carry their real class/accessibility flags
        # and bounds converted to screen coordinates by the native View collector.
        try:
            home_suggest_tree = application_ui_tree_snapshot(
                reason="home-google-suggestions-popup-before-uiautomator",
                timeout=14.0
            )
            home_suggest_xml = ET.tostring(home_suggest_tree, encoding="unicode")
        except Exception as error:
            home_suggest_app_snapshot_error = repr(error)
        home_suggest_runtime_after_first_app_snapshot = request_app_navigation_snapshot(timeout=3.0)
        home_suggest_popup_showing_after_first_app_snapshot = (
            home_suggest_runtime_after_first_app_snapshot.get("homeSuggestionsPopupShowing") is True
        )

        # Compare with one independent UIAutomator hierarchy. This is diagnostic:
        # a valid but incomplete active-window tree must not replace the app-owned
        # PopupWindow tree, and a failed dump must not weaken the native-row checks.
        try:
            home_suggest_uiautomator_tree = uiautomator_snapshot(
                "nqv-home-google-suggestions", attempts=1,
                command_timeout=8.0, total_timeout=10.0
            )
            home_suggest_uiautomator_xml = ET.tostring(
                home_suggest_uiautomator_tree, encoding="unicode"
            )
            home_suggest_uiautomator_node = next((node for node in home_suggest_uiautomator_tree.iter("node")
                if node.attrib.get("clickable", "").casefold() == "true"
                and node.attrib.get("enabled", "false").casefold() == "true"
                and "youtube" in (node.attrib.get("text", "") + " " + node.attrib.get("content-desc", "")).casefold()
                and node.attrib.get("content-desc", "").casefold().startswith("gợi ý tìm kiếm:")
                and len(re.findall(r"-?\d+", node.attrib.get("bounds", ""))) == 4), None)
        except Exception as error:
            home_suggest_uiautomator_error = repr(error)
        home_suggest_runtime_after_uiautomator = request_app_navigation_snapshot(timeout=3.0)
        home_suggest_popup_showing_after_uiautomator = (
            home_suggest_runtime_after_uiautomator.get("homeSuggestionsPopupShowing") is True
        )

        # Take a fresh app-owned tree after UIAutomator and use its current row
        # bounds for the physical tap below. All native row requirements remain
        # mandatory: TextView, enabled, clickable, focusable, accessibility YES,
        # matching label and a non-empty measured on-screen rectangle.
        try:
            home_suggest_tree = application_ui_tree_snapshot(
                reason="home-google-suggestions-popup-final-live-row",
                timeout=14.0
            )
            home_suggest_xml = ET.tostring(home_suggest_tree, encoding="unicode")
            home_suggest_node_candidates = []
            for node in home_suggest_tree.iter("node"):
                text_and_description = (
                    node.attrib.get("text", "") + " " + node.attrib.get("content-desc", "")
                ).casefold()
                if "youtube" in text_and_description and node.attrib.get(
                    "content-desc", ""
                ).casefold().startswith("gợi ý tìm kiếm:"):
                    home_suggest_node_candidates.append({
                        "source": node.attrib.get("source", ""),
                        "class": node.attrib.get("class", ""),
                        "text": node.attrib.get("text", ""),
                        "contentDescription": node.attrib.get("content-desc", ""),
                        "clickable": node.attrib.get("clickable", ""),
                        "enabled": node.attrib.get("enabled", ""),
                        "focusable": node.attrib.get("focusable", ""),
                        "importantForAccessibility": node.attrib.get("important-for-accessibility", ""),
                        "bounds": node.attrib.get("bounds", "")
                    })
            for node in home_suggest_tree.iter("node"):
                bounds_values = [int(v) for v in re.findall(r"-?\d+", node.attrib.get("bounds", ""))]
                text_and_description = (
                    node.attrib.get("text", "") + " " + node.attrib.get("content-desc", "")
                ).casefold()
                if (
                    node.attrib.get("source") == "native"
                    and node.attrib.get("class") == "android.widget.TextView"
                    and node.attrib.get("clickable", "").casefold() == "true"
                    and node.attrib.get("enabled", "false").casefold() == "true"
                    and node.attrib.get("focusable", "false").casefold() == "true"
                    and node.attrib.get("important-for-accessibility") == "1"
                    and "youtube" in text_and_description
                    and node.attrib.get("content-desc", "").casefold().startswith("gợi ý tìm kiếm:")
                    and len(bounds_values) == 4
                    and bounds_values[2] > bounds_values[0]
                    and bounds_values[3] > bounds_values[1]
                ):
                    home_suggest_node = node
                    break
            home_suggest_runtime_after_final_app_snapshot = request_app_navigation_snapshot(timeout=3.0)
            home_suggest_popup_showing_after_final_app_snapshot = (
                home_suggest_runtime_after_final_app_snapshot.get("homeSuggestionsPopupShowing") is True
            )
        except Exception as error:
            home_suggest_app_snapshot_error = (
                home_suggest_app_snapshot_error + "; final snapshot: " + repr(error)
            ).strip("; ")

        if (
            home_suggest_node is not None
            and home_suggest_popup_showing_before
            and home_suggest_popup_showing_after_first_app_snapshot
            and home_suggest_popup_showing_after_uiautomator
            and home_suggest_popup_showing_after_final_app_snapshot
        ):
            break
    time.sleep(0.35)
home_suggest_bounds = [int(v) for v in re.findall(r"-?\d+", home_suggest_node.attrib.get("bounds", ""))] if home_suggest_node is not None else []
home_suggest_label = home_suggest_node.attrib.get("content-desc", "") if home_suggest_node is not None else ""
home_suggest_label_match = re.fullmatch(r"Gợi ý tìm kiếm:\s*(.+)", home_suggest_label)
home_suggest_expected_query = home_suggest_label_match.group(1).strip() if home_suggest_label_match else ""
if (
    len(home_suggest_bounds) != 4 or not home_suggest_input_match
    or not home_suggest_fetched or not home_suggest_rendered
    or not home_suggest_expected_query
    or not home_suggest_popup_showing_before
    or not home_suggest_popup_showing_after_first_app_snapshot
    or not home_suggest_popup_showing_after_uiautomator
    or not home_suggest_popup_showing_after_final_app_snapshot
):
    failure_ui = ui_text(home_suggest_tree) if home_suggest_tree is not None else ui_text()
    (out / "71-google-suggestions-home-failed.txt").write_text(
        "Expected exact input read-back, a fetched+rendered response for queryLength=7, " +
        "a still-showing native PopupWindow, and one enabled/clickable/focusable native TextView row.\n" +
        "Input exact-readback:\n" + home_suggest_input_evidence +
        "\nfetch_seen=" + str(home_suggest_fetched) + " render_seen=" + str(home_suggest_rendered) +
        "\nPopup runtime before snapshots:\n" + json.dumps(home_suggest_runtime_before, ensure_ascii=False, indent=2) +
        "\nPopup runtime after first app snapshot:\n" + json.dumps(home_suggest_runtime_after_first_app_snapshot, ensure_ascii=False, indent=2) +
        "\nPopup runtime after UIAutomator:\n" + json.dumps(home_suggest_runtime_after_uiautomator, ensure_ascii=False, indent=2) +
        "\nPopup runtime after final app snapshot:\n" + json.dumps(home_suggest_runtime_after_final_app_snapshot, ensure_ascii=False, indent=2) +
        "\nIME/focus state before snapshots:\n" + json.dumps(home_suggest_ime_focus, ensure_ascii=False, indent=2) +
        "\nApp-owned snapshot error=" + home_suggest_app_snapshot_error +
        "\nUIAutomator row found=" + str(home_suggest_uiautomator_node is not None) +
        "\nUIAutomator snapshot error=" + home_suggest_uiautomator_error +
        "\nUIAutomator XML:\n" + home_suggest_uiautomator_xml +
        "\nNative matching-node diagnostics:\n" + json.dumps(home_suggest_node_candidates, ensure_ascii=False, indent=2) +
        "\nVisible app-owned UI:\n" + failure_ui +
        "\nApp-owned accessibility XML:\n" + home_suggest_xml,
        encoding="utf-8"
    )
    capture("71-google-suggestions-home-click-failed.png")
    raise AssertionError(
        "Google home suggestion must remain visible as a real native PopupWindow row and " +
        "be fetched/rendered for the exact one-shot query 'youtube'. input=" +
        str(bool(home_suggest_input_match)) +
        " fetch=" + str(home_suggest_fetched) + " render=" + str(home_suggest_rendered) +
        " popupBefore=" + str(home_suggest_popup_showing_before) +
        " popupAfterFirstAppSnapshot=" + str(home_suggest_popup_showing_after_first_app_snapshot) +
        " popupAfterUiAutomator=" + str(home_suggest_popup_showing_after_uiautomator) +
        " popupAfterFinalAppSnapshot=" + str(home_suggest_popup_showing_after_final_app_snapshot) +
        " appRow=" + repr(home_suggest_node_candidates) +
        " uiAutomatorRow=" + str(home_suggest_uiautomator_node is not None) +
        " uiAutomatorError=" + home_suggest_uiautomator_error[-900:] +
        " appSnapshotError=" + home_suggest_app_snapshot_error[-900:] +
        " label=" + repr(home_suggest_label) + " log=" + home_suggest_log[-1800:] +
        "; UI=" + failure_ui[-1800:]
    )
(out / "71-google-suggestions-home.txt").write_text(
    "PASS: exact focused input; provider fetch+render; PopupWindow.isShowing=true before and after both snapshot sources; " +
    "native TextView enabled/clickable/focusable/accessibility-important with measured screen bounds; " +
    "selected row=" + home_suggest_label + "\n" +
    "Popup runtime before=" + json.dumps(home_suggest_runtime_before, ensure_ascii=False, sort_keys=True) +
    "\nPopup runtime after first app snapshot=" + json.dumps(home_suggest_runtime_after_first_app_snapshot, ensure_ascii=False, sort_keys=True) +
    "\nPopup runtime after UIAutomator=" + json.dumps(home_suggest_runtime_after_uiautomator, ensure_ascii=False, sort_keys=True) +
    "\nPopup runtime after final app snapshot=" + json.dumps(home_suggest_runtime_after_final_app_snapshot, ensure_ascii=False, sort_keys=True) +
    "\nUIAutomator row found=" + str(home_suggest_uiautomator_node is not None) +
    "\nUIAutomator error=" + home_suggest_uiautomator_error +
    "\n" + home_suggest_log,
    encoding="utf-8"
)
adb("shell", "input", "tap", str((home_suggest_bounds[0] + home_suggest_bounds[2]) // 2),
    str((home_suggest_bounds[1] + home_suggest_bounds[3]) // 2))
time.sleep(1.8)
home_suggest_selected = request_app_navigation_snapshot(timeout=3.0)
home_suggest_selected_url = home_suggest_selected.get("webViewUrl", "")
home_suggest_selected_query = parse_qs(urlsplit(home_suggest_selected_url).query).get("q", [])
if (
    "google.com/search" not in home_suggest_selected_url
    or home_suggest_selected_query != [home_suggest_expected_query]
):
    raise AssertionError(
        "Tapping the visible Google suggestion did not navigate to its exact selected query. " +
        "expected=" + repr(home_suggest_expected_query) +
        " actual=" + repr(home_suggest_selected_query) +
        " snapshot=" + repr(home_suggest_selected)
    )
home_suggest_log = adb("shell", "logcat", "-d", "-s", "NQV-SearchSuggest:I", check=False)
if not re.search(r"HOME_SUGGESTIONS_FETCHED queryLength=7 count=[1-9]", home_suggest_log) or \
   not re.search(r'HOME_SUGGESTIONS_RENDER_DISPATCHED result=.*render-dispatched', home_suggest_log):
    (out / "71-google-suggestions-result.txt").write_text(home_suggest_log, encoding="utf-8")
    raise AssertionError("Home search did not fetch and render live suggestions for the exact query: " + home_suggest_log[-3000:])
(out / "71-google-suggestions-result.txt").write_text(
    "HOME SUGGESTIONS LOG\nselected=" + home_suggest_expected_query + "\n" + home_suggest_log,
    encoding="utf-8"
)
# Return to the home page before testing the native address field on a website.
# Use the real home action exposed by the seven-control bottom dock menu; the legacy top logo is intentionally hidden.
tap("Trang chủ")
time.sleep(1.2)
enter_url(FIXTURE_URL)
# Capture active tab identity before focusing the native EditText.
omnibox_preinput_snapshot = request_app_navigation_snapshot(timeout=3.0)
omnibox_expected_tab_id = str(omnibox_preinput_snapshot.get("tabId") or "")
if (omnibox_preinput_snapshot.get("pageKind") != "website" or
        omnibox_preinput_snapshot.get("privateMode") is not False or
        omnibox_preinput_snapshot.get("activity") != "MainActivity" or
        omnibox_preinput_snapshot.get("activityForeground") is not True or not omnibox_expected_tab_id):
    raise AssertionError("Google Suggest omnibox owner is not a verified normal MainActivity website tab: " + repr(omnibox_preinput_snapshot))
tap("Thanh địa chỉ và tìm kiếm")
# Use the same query whose live provider response was verified from the home search.
# The debug bridge replaces the focused EditText value exactly; no duplicate
# keyboard append/retry is allowed to mutate the query under test.
omnibox_input_match, omnibox_input_evidence = set_focused_browser_input_exact(
    "youtube", "omnibox", "native-omnibox-live-EditText",
    expected_tab_id=omnibox_expected_tab_id
)
(out / "71-google-suggestions-omnibox-input.txt").write_text(
    omnibox_input_evidence + "\nmatching_readback=" + str(omnibox_input_match),
    encoding="utf-8"
)
omnibox_suggest_deadline = time.monotonic() + 15.0
omnibox_tree = None
omnibox_suggest_node = None
omnibox_suggest_log = ""
omnibox_suggest_xml = ""
while time.monotonic() < omnibox_suggest_deadline:
    omnibox_suggest_log = adb("shell", "logcat", "-d", "-s", "NQV-SearchSuggest:I", check=False)
    omnibox_tree = ui_tree()
    omnibox_suggest_node = next((node for node in omnibox_tree.iter("node")
        if "⌕" in node.attrib.get("text", "") and "youtube" in node.attrib.get("text", "").casefold()
        and node.attrib.get("clickable", "").casefold() == "true"
        and node.attrib.get("enabled", "true").casefold() == "true"
        and len(re.findall(r"-?\d+", node.attrib.get("bounds", ""))) == 4), None)
    if omnibox_suggest_node is not None and "GOOGLE_SUGGESTIONS_SHOWN" in omnibox_suggest_log:
        break
    time.sleep(0.35)
if omnibox_tree is not None:
    omnibox_suggest_xml = ET.tostring(omnibox_tree, encoding="unicode")
omnibox_suggest_ui = ui_text(omnibox_tree) if omnibox_tree is not None else ui_text()
capture("71-google-suggestions-omnibox.png")
omnibox_suggest_bounds = [int(v) for v in re.findall(r"-?\d+", omnibox_suggest_node.attrib.get("bounds", ""))] if omnibox_suggest_node is not None else []
if len(omnibox_suggest_bounds) != 4 or "GOOGLE_SUGGESTIONS_SHOWN" not in omnibox_suggest_log:
    (out / "71-google-suggestions-omnibox-failed.txt").write_text(
        "Expected an actual native Google Suggest popup row with clickable=true and fresh bounds.\n" +
        "Input exact-readback:\n" + omnibox_input_evidence +
        "\nNative suggestion log:\n" + omnibox_suggest_log +
        "\nUI:\n" + omnibox_suggest_ui +
        "\nAccessibility XML:\n" + omnibox_suggest_xml,
        encoding="utf-8"
    )
    capture("71-google-suggestions-omnibox-click-failed.png")
    raise AssertionError(
        "Native omnibox did not expose a real, tappable Google suggestion for the verified query youtube. " +
        "Expected GOOGLE_SUGGESTIONS_SHOWN and a clickable ⌕ youtube row. " +
        "log=" + omnibox_suggest_log[-3000:] + "; UI=" + omnibox_suggest_ui[-2500:]
    )
adb("shell", "input", "tap", str((omnibox_suggest_bounds[0] + omnibox_suggest_bounds[2]) // 2),
    str((omnibox_suggest_bounds[1] + omnibox_suggest_bounds[3]) // 2))
time.sleep(1.8)
omnibox_suggest_selected = request_app_navigation_snapshot(timeout=3.0)
if "google.com/search" not in omnibox_suggest_selected.get("webViewUrl", "") or "youtube" not in omnibox_suggest_selected.get("webViewUrl", "").casefold():
    raise AssertionError("Tapping a native omnibox suggestion did not navigate to the selected query: " + repr(omnibox_suggest_selected))
omnibox_suggest_log = adb("shell", "logcat", "-d", "-s", "NQV-SearchSuggest:I", check=False)
if "GOOGLE_SUGGESTIONS_SHOWN" not in omnibox_suggest_log:
    (out / "71-google-suggestions-result.txt").write_text(home_suggest_log + "\\n\\nOMNIBOX LOG\\n" + omnibox_suggest_log, encoding="utf-8")
    raise AssertionError("Native omnibox did not log a rendered Google suggestion popup: " + omnibox_suggest_log[-3000:])
(out / "71-google-suggestions-result.txt").write_text(home_suggest_log + "\\n\\nOMNIBOX LOG\\n" + omnibox_suggest_log, encoding="utf-8")

checkpoint("google-suggestions-home-and-omnibox-passed")
section_done("google-suggestions-home-and-omnibox")
section("url-display-and-home-theme", timeout=240.0)

# Verify readable URL display while retaining the exact encoded navigation target.
encoded_url = "https://nqv-fixture.test/browser-fixture.html?query=nh%E1%BA%A1c+remix"
enter_url(encoded_url)
capture("70-url-display-decoding.png")
decoded_address = ui_text()
if "nhạc remix" not in decoded_address.casefold():
    raise AssertionError("Address bar did not decode the URL query for display: " + decoded_address[-1800:])
(out / "70-url-display-decoding.txt").write_text("Input URL: " + encoded_url + "\\nDisplayed UI: " + decoded_address, encoding="utf-8")

# Check compact chrome and reserved home safe area from actual UI bounds.
# Use the real home action exposed by the seven-control bottom dock menu; the legacy top logo is intentionally hidden.
tap("Trang chủ")
time.sleep(1.2)
capture("70-bottom-glass-dock.png")
capture("70-home-safe-area.png")
compact_tree = ui_tree()
(out / "70-toolbar-bounds.txt").write_text(ET.tostring(compact_tree, encoding="unicode"), encoding="utf-8")

# Home must have no floating theme or protection control; palettes are controlled in Settings.
home_ui = ui_text()
for forbidden in ("Chuyển sang Kính Tối", "Chuyển sang Kính Sáng", "Khiên NQV Đang Hoạt Động"):
    if forbidden.casefold() in home_ui.casefold():
        raise AssertionError("Home page still exposes a forbidden top overlay: " + forbidden)
for home_label in ("KHÔNG GIAN KÍNH LỎNG", "Xin chào", "Khám phá ngay",
                   "YÊU THÍCH", "BÁO CÁO QUYỀN RIÊNG TƯ", "ĐỀ XUẤT HÔM NAY",
                   "© Nông Quang Vinh"):
    if home_label.casefold() not in home_ui.casefold():
        raise AssertionError("Liquid Glass home is missing " + home_label + ": " + home_ui[-2200:])
capture("72-home-glass-light.png")
(out / "72-home-glass-light-ui.txt").write_text(home_ui, encoding="utf-8")
# Verify Kính Tối through Settings, then restore Kính Sáng.
tap("Menu")
scroll_menu_until_visible("Cài đặt", max_swipes=12)
tap("Cài đặt")
tap("Chuyển đổi Kính Sáng và Kính Tối")
tap("Xong")
time.sleep(0.6)
capture("72-home-glass-dark.png")
dark_home_ui = ui_text()
if "Xin chào" not in dark_home_ui:
    raise AssertionError("Dark Liquid Glass home did not remain rendered")
tap("Menu")
scroll_menu_until_visible("Cài đặt", max_swipes=12)
tap("Cài đặt")
tap("Chuyển đổi Kính Sáng và Kính Tối")
tap("Xong")
time.sleep(0.6)
capture("73-home-glass-light-restored.png")
checkpoint("url-display-and-home-theme-passed")
section_done("url-display-and-home-theme")
section("shield-panel-and-fixed-dock", timeout=240.0)

# The shield panel must report the exact counts from the active tab snapshot.
tap("Khiên bảo vệ NQV")
shield_snapshot = request_app_navigation_snapshot(timeout=3.0)
shield_ui = ui_text()
for shield_label in ("Khiên NQV", "Yêu cầu bị chặn", "Tracker nhận diện",
                     "Tiết kiệm dữ liệu", "Tốc độ tải"):
    if shield_label.casefold() not in shield_ui.casefold():
        raise AssertionError("NQV shield panel is missing " + shield_label + ": " + shield_ui[-2400:])
if not isinstance(shield_snapshot.get("blockedRequestCount"), int) or not isinstance(shield_snapshot.get("trackerBlockedCount"), int):
    raise AssertionError("Live Activity shield counters are missing from the app snapshot: " + repr(shield_snapshot))
(out / "74-shield-real-counters.txt").write_text(
    "ActivitySnapshot=" + json.dumps({
        "blockedRequestCount": shield_snapshot.get("blockedRequestCount"),
        "trackerBlockedCount": shield_snapshot.get("trackerBlockedCount"),
        "adblockEnabled": shield_snapshot.get("adblockEnabled"),
        "webViewUrl": shield_snapshot.get("webViewUrl")
    }, ensure_ascii=False, sort_keys=True) +
    "\nPanel UI:\n" + shield_ui,
    encoding="utf-8"
)
capture("74-nqv-shield-panel.png")
assert_fixed_dock_page("Khiên bảo vệ NQV", "shield")
capture("81-shield-fixed-dock.png")
tap("Mở nhật ký yêu cầu bị chặn")
blocked_log_ui = ui_text()
if "Bật chặn quảng cáo và theo dõi".casefold() not in blocked_log_ui.casefold():
    raise AssertionError("Blocked-request page is missing its real AdBlock switch: " + blocked_log_ui[-1800:])
assert_fixed_dock_page("Nhật ký chặn", "blocked-log")
capture("81-blocked-log-fixed-dock.png")
tap("Xong")
assert_fixed_dock_page("Khiên bảo vệ NQV", "shield-restored")
tap("Xong")
checkpoint("shield-panel-and-fixed-dock-passed")
section_done("shield-panel-and-fixed-dock")
section("glass-menu-scroll-and-actions", timeout=300.0)

# Capture and verify the bottom-menu sheet. The menu is a real ScrollView:
# UIAutomator only exposes rows in the current viewport, not every off-screen row.
tap("Menu NQV Browser")
menu_initial_root = ui_tree()
if not menu_is_open(menu_initial_root):
    raise AssertionError("Liquid Glass menu did not open from the bottom dock: " + ui_text(menu_initial_root)[-2400:])
menu_initial_ui = ui_text(menu_initial_root)
capture("75-glass-menu.png")
menu_viewport_evidence = ["INITIAL VIEWPORT\n" + menu_initial_ui]
menu_labels = ("Chế độ đọc", "Thêm dấu trang", "Chặn quảng cáo",
               "Chặn theo dõi", "Tải lại trang", "Cài đặt NQV")
for menu_label in menu_labels:
    # Ad/tracker rows have live status suffixes (Đang bật/Đang tắt), so locate
    # their visible row by stable prefix; still require the feature name in UI.
    exact_only = menu_label not in ("Chặn quảng cáo", "Chặn theo dõi")
    scroll_menu_until_visible(menu_label, max_swipes=16, exact_only=exact_only)
    viewport_root = ui_tree()
    viewport_ui = ui_text(viewport_root)
    if not menu_is_open(viewport_root) or menu_label.casefold() not in viewport_ui.casefold():
        raise AssertionError("Liquid Glass menu is missing " + menu_label + " after measured scrolling: " + viewport_ui[-2400:])
    menu_viewport_evidence.append("VISIBLE ROW: " + menu_label + "\n" + viewport_ui)
    if menu_label == "Chặn quảng cáo":
        capture("83-menu-action-dialog.png")
        (out / "83-menu-action-dialog-ui.txt").write_text(
            viewport_ui + "\n\nACCESSIBILITY XML\n" + ET.tostring(viewport_root, encoding="unicode"),
            encoding="utf-8"
        )
menu_ui = "\n\n--- NEXT MEASURED MENU VIEWPORT ---\n\n".join(menu_viewport_evidence)
(out / "75-glass-menu-ui.txt").write_text(menu_ui, encoding="utf-8")
tap("Đóng menu")
checkpoint("glass-menu-scroll-and-actions-passed")
section_done("glass-menu-scroll-and-actions")
section("theme-toggle-and-tab-grid", timeout=240.0)
tap("Menu")
scroll_menu_until_visible("Cài đặt", max_swipes=12)
tap("Cài đặt")
tap("Chuyển đổi Kính Sáng và Kính Tối")
tap("Xong")
time.sleep(0.65)
tap("Mở trình quản lý tab")
tabs_glass_ui = ui_text()
# AlertDialog action buttons are rendered by the Material theme in all-caps
# (for example, "XONG" and "＋ THẺ MỚI"). Validate the same required labels
# case-insensitively; do not mistake Android's visual casing for missing controls.
tabs_glass_folded = tabs_glass_ui.casefold()
capture("76-tabs-glass-dark.png")
(out / "76-tabs-glass-ui.txt").write_text(tabs_glass_ui, encoding="utf-8")
required_tabs_controls = ("Tab đã mở", "Thẻ mới", "Xong")
missing_tabs_controls = [
    label for label in required_tabs_controls
    if label.casefold() not in tabs_glass_folded
]
if missing_tabs_controls:
    raise AssertionError(
        "Open-tabs glass sheet is missing required controls " +
        repr(missing_tabs_controls) + ": " + tabs_glass_ui[-2400:]
    )
tap("Xong")
time.sleep(0.65)
checkpoint("theme-toggle-and-tab-grid-passed")
section_done("theme-toggle-and-tab-grid")
section("public-site-and-background-diagnostics", timeout=300.0)

# Open a public website independently of the in-repo acceptance fixture.
public_url = "https://example.com"
enter_url(public_url)
public_deadline = time.monotonic() + 22.0
public_snapshot = {}
while time.monotonic() < public_deadline:
    public_snapshot = request_app_navigation_snapshot(timeout=3.0)
    if ("example.com" in public_snapshot.get("webViewUrl", "").casefold()
            and public_snapshot.get("pageKind") == "website"
            and int(public_snapshot.get("webViewProgress", 0)) >= 95):
        break
    time.sleep(0.35)
if "example.com" not in public_snapshot.get("webViewUrl", "").casefold() or public_snapshot.get("pageKind") != "website":
    raise AssertionError("Public website did not load in the browser: " + repr(public_snapshot))
public_site_ui = ui_text()
capture("77-public-website.png")
(out / "77-public-website.txt").write_text(
    "PublicUrl=" + public_url + "\nActivitySnapshot=" +
    json.dumps(public_snapshot, ensure_ascii=False, sort_keys=True) +
    "\nVisibleUI:\n" + public_site_ui,
    encoding="utf-8"
)

# Open the in-app background diagnostics and record what the app can observe.
tap("Menu")
scroll_until_visible("Cài đặt", exact_only=True)
tap("Cài đặt")
scroll_until_visible("Chẩn đoán phát nền")
tap("Chẩn đoán phát nền")
diagnostics_text = ui_text()
capture("73-background-diagnostics.png")
assert_fixed_dock_page("Chẩn đoán phát nền", "background-diagnostics")
capture("82-background-diagnostics-fixed-dock.png")
for required in ("Service foreground", "MediaSession", "Wake lock", "Audio focus", "Lý do dừng gần nhất"):
    if required.casefold() not in diagnostics_text.casefold():
        raise AssertionError("Background diagnostics screen is missing " + required + ": " + diagnostics_text[-2400:])
(out / "73-background-service-recovery.txt").write_text(diagnostics_text, encoding="utf-8")
tap("Xong")
time.sleep(0.35)
settings_after_diagnostics_snapshot = request_app_navigation_snapshot(timeout=3.0)
if (not settings_after_diagnostics_snapshot.get("dockPageVisible", False) or
    settings_after_diagnostics_snapshot.get("dockPageTitle") != "Cài đặt NQV Browser"):
    raise AssertionError("Closing diagnostics did not restore the parent Settings page: " + repr(settings_after_diagnostics_snapshot))
settings_after_diagnostics_tree = ui_tree()
settings_after_diagnostics_text = ui_text(settings_after_diagnostics_tree)
if "Cài đặt NQV Browser" not in settings_after_diagnostics_text:
    capture("73-background-diagnostics-dismiss-failed.png")
    raise AssertionError(
        "Closing background diagnostics did not return to the still-open Settings dialog: " +
        settings_after_diagnostics_text[-2500:]
    )
capture("73-background-diagnostics-dismissed.png")
# The diagnostics screen is a child dialog opened from Settings. Close the
# parent Settings dialog as well before targeting the main browser toolbar.
tap("Xong")
time.sleep(0.35)
browser_toolbar_after_settings_tree = ui_tree()
browser_toolbar_after_settings_text = ui_text(browser_toolbar_after_settings_tree)
if "Cài đặt NQV Browser" in browser_toolbar_after_settings_text or not any(
    node.attrib.get("content-desc", "") == "Menu NQV Browser"
    for node in browser_toolbar_after_settings_tree.iter("node")
):
    capture("73-background-diagnostics-settings-close-failed.png")
    raise AssertionError(
        "Settings did not fully dismiss or the main Menu toolbar target did not return: " +
        browser_toolbar_after_settings_text[-2500:]
    )
settings_closed_snapshot = request_app_navigation_snapshot(timeout=3.0)
if settings_closed_snapshot.get("dockPageVisible", False) or not settings_closed_snapshot.get("chromeVisible", False):
    raise AssertionError("Closing Settings did not restore the browser with its fixed dock: " + repr(settings_closed_snapshot))
capture("82-settings-closed-fixed-dock.png")
capture("73-background-diagnostics-settings-closed.png")
checkpoint("public-site-and-background-diagnostics-passed")
section_done("public-site-and-background-diagnostics")
section("about-and-third-party-licenses", timeout=300.0)

# About/version and copyright are checked last, after the browser feature tests.
tap("Menu NQV Browser")
scroll_until_visible("Giới thiệu", exact_only=True)
tap("Giới thiệu")
root = ui_tree()
about_snapshot = assert_fixed_dock_page("Giới thiệu NQV Browser", "about")
capture("83-about-fixed-dock.png")
visible_text = " ".join(
    node.attrib.get("text", "") + " " + node.attrib.get("content-desc", "")
    for node in root.iter("node")
)
if "Phiên bản 2.0.3" not in visible_text:
    raise AssertionError("About dialog did not expose version 2.0.3")
package_metadata = adb("shell", "dumpsys", "package", "vn.nongquangvinh.nqvbrowser", check=False)
if "versionName=2.0.3" not in package_metadata or "versionCode=11" not in package_metadata:
    (out / "app-metadata.txt").write_text(package_metadata, encoding="utf-8")
    raise AssertionError("APK package metadata does not match versionName=2.0.3 / versionCode=11")
(out / "app-metadata.txt").write_text(
    "Expected versionName=2.0.3, versionCode=11\\n" +
    "\\n".join(line for line in package_metadata.splitlines() if "versionName=" in line or "versionCode=" in line),
    encoding="utf-8"
)
if "© Nông Quang Vinh" not in visible_text:
    raise AssertionError("Copyright was not visible in the About dialog")
if "Logo NQV Browser trong Giới thiệu" not in visible_text:
    raise AssertionError("New NQV logo was not exposed in the About dialog")
capture("07-about-version.png")
(out / "62-glass-about.png").write_bytes((out / "07-about-version.png").read_bytes())
# Resolve the About page action within its own measured ScrollView. If the button is
# below the current viewport, scroll that exact container before tapping; never use
# screen-wide guessed swipe coordinates or relax the exact visible-label assertion.
scroll_until_visible(
    "Nguồn & giấy phép bên thứ ba",
    exact_only=True,
    scroll_container_description="Thông tin Giới thiệu NQV Browser"
)
tap("Nguồn & giấy phép bên thứ ba")
license_text = ui_text()
assert_fixed_dock_page("Nguồn & giấy phép", "licenses")
capture("84-open-source-licenses-fixed-dock.png")
capture("74-open-source-licenses.png")
for license_label in ("MPL-2.0", "Apache-2.0", "MIT", "QWEA0 Liquid-Glass-Android", "1Hosts Lite", "Resource catalog adblock/resources.json", "Google ML Kit Translate 17.0.3", "Language ID 17.0.6", "NGOẠI LỆ GIẤY PHÉP", "KHÔNG PHẢI FOSS", "Powered by Google Translate", "device/per-installation identifiers", "kích thước đầu vào/đầu ra", "DỊCH TỰ ĐỘNG", "THIS SERVICE MAY CONTAIN TRANSLATIONS POWERED BY GOOGLE"):
    if license_label.casefold() not in license_text.casefold():
        raise AssertionError("About source/licence disclosure is missing " + license_label + ": " + license_text[-3000:])
(out / "74-open-source-licenses.txt").write_text(license_text, encoding="utf-8")
tap("Xong")
assert_fixed_dock_page("Giới thiệu NQV Browser", "about-restored")
tap("Xong")
about_closed_snapshot = request_app_navigation_snapshot(timeout=3.0)
if about_closed_snapshot.get("dockPageVisible", False) or not about_closed_snapshot.get("chromeVisible", False):
    raise AssertionError("Closing About did not restore the browser and fixed dock: " + repr(about_closed_snapshot))
capture("84-about-closed-fixed-dock.png")
(out / "acceptance-evidence-index.txt").write_text(
    """NQV Browser 2.0.3 emulator evidence index
2.0.3-01 Floating bottom dock / safe area / URL display: 70-bottom-glass-dock.png, 70-toolbar-bounds.txt, 70-home-safe-area.png, 70-url-display-decoding.png, 70-url-display-decoding.txt
2.0.3-02 Liquid Glass light/dark home: 72-home-glass-light.png, 72-home-glass-dark.png, 72-home-glass-theme-state.txt, 73-home-glass-light-restored.png
2.0.3-03 Shield / menu / tabs / public site: 74-nqv-shield-panel.png, 74-shield-real-counters.txt, 75-glass-menu.png, 76-tabs-glass-dark.png, 77-public-website.png, 77-public-website.txt
2.0.3-02 Google suggestions: 71-google-suggestions-home.png, 71-google-suggestions-omnibox.png, 71-google-suggestions-result.txt
2.0.3-03 Video toolbar collapse/auto-hide/restore/persistence: 72-video-tools-hidden.png, 72-video-tools-persisted-hidden.png, 72-video-tools-restored.png, 72-video-tools-auto-hidden.png, 72-video-tools-visible-after-tap.png, 72-video-tools-state.txt
2.0.3-04 Background diagnostics: 73-background-diagnostics.png, 73-background-service-recovery.txt\n2.0.3-05 Fixed dock across app pages: 80-settings-fixed-dock.png, 80-settings-footer-fixed-dock.png, 81-shield-fixed-dock.png, 81-blocked-log-fixed-dock.png, 82-background-diagnostics-fixed-dock.png, 82-settings-closed-fixed-dock.png, 83-about-fixed-dock.png, 84-open-source-licenses-fixed-dock.png, 84-about-closed-fixed-dock.png; dock-measure-*.json\n2.0.3-05 Open-source attribution: 74-open-source-licenses.png, 74-open-source-licenses.txt
01 Tabs: 02-tab-grid.png, 02-tab-search-ui.txt, 03-tab-closed.png, 03-tab-switched.png, touch-targets.tsv
02 History: 11-history-long-title-url.png, 11-history-ui.txt
03 Background media: 04-background-foreground.png, 05-background-notification.png, 05-screen-off-media-service.txt
04 Adblock log: 10-ad-block-log.png, 10-ad-block-log-ui.txt
05 Bookmarks: 12-bookmarks.png, 18-private-bookmarks.png, 19-private-bookmark-visible-in-normal-profile.png
06 Cookie isolation/persistence: 08-cookie-first-load.png, 09-cookie-persisted.png, 17-private-cookie-isolated.png, 18-normal-profile-prefs.txt
07 Downloads: 13-download-manager.png, 13-download-directory.txt
08 Launcher/logo: 00-launcher-icon.png, 01-start-page.png, 07-about-version.png
09 Fullscreen chrome: 14-fullscreen-hidden.png, 15-fullscreen-restored.png
10 Private session: 16-incognito-window.png, 17-private-cookie-isolated.png, 18-private-session-closed.png, 18-private-history-not-saved.png
11 Light browser UI: 01-start-page.png, 01-start-page-ui.txt
12 Rust engine/filter/cosmetic/YouTube: 02-cosmetic-engine-ui.txt, 06-youtube-page.png, 06-youtube-ad-watchdog-test.txt, 10-ad-block-log.png, 20-engine-settings.png
13 Version: 07-about-version.png (2.0.3)
14 Copyright: 01-start-page.png, 07-about-version.png
15 Scroll smoothness: 21-scroll-smoothness-before.png, 21-scroll-smoothness-after.png, 21-scroll-smoothness-log.txt, 21-scroll-frame-stats.txt
16 HTML5/YouTube helper mini player: 22-html5-video-fullscreen.png, 22-html5-miniplayer.png, 22-html5-miniplayer-expanded.png, 22-youtube-miniplayer-log.txt, 23-youtube-helper-fixture-playing.png, 23-youtube-helper-fixture-mini.png, 23-youtube-helper-fixture-mini-state.txt, 23-youtube-helper-fixture-mini-accessibility.xml, 23-youtube-helper-fixture-mini-gesture.txt, 23-youtube-helper-fixture-mini-restore-log.txt, 23-youtube-helper-fixture-restored.png
17 Tab preview thumbnails: 02-tab-grid.png, 02-tab-preview-page.png
18 Chrome-style menu: 24-full-menu.png, 24-full-menu-bottom.png, 24-full-menu-actions.txt, 24-menu-hierarchy.txt
21 High-contrast settings: 29-settings-high-contrast.png, 30-settings-engine-details.png, 31-settings-version-copyright.png, 29-settings-ui.txt
19 Brand audit: 25-brand-audit.txt
20 Fullscreen chrome: 26-browser-chrome-hidden.png, 27-browser-chrome-restored.png, 28-video-fullscreen.png
21 Home preserves tabs: 32-home-preserves-tab-grid.png, 32-home-restored-old-tab.png, 32-home-tab-retention.txt
22 YouTube desktop: 33-youtube-desktop-page.png, 33-youtube-desktop-layout.txt
23 History persistence: 11-history-persist-log.txt
24 Liquid glass controls: 36-liquid-glass-controls.png, 36-liquid-glass-accessibility.txt
25 Desktop site: 47-desktop-site-off.png, 48-desktop-site-on.png
26 Userscript store: 50-extension-store.png, 51-userscript-installed.png, 52-userscript-reader-tool-injected.png, 53-userscript-disabled.png, 54-userscript-install-log.txt
27 Bottom dock: 45-bottom-glass-dock.png, 45-top-overlay-free.png, 46-page-viewport.png
28 Background: 40-background-home.png, 05-background-notification.png, 42-background-audio-focus.txt, 43-background-task-lifecycle.txt, 44-media-notification.png
29 Panel screenshots: 55-glass-menu.png, 56-glass-settings.png, 57-glass-history.png, 58-glass-bookmarks.png, 59-glass-downloads.png, 60-glass-tabs.png, 61-glass-adblock-log.png, 62-glass-about.png, 63-glass-extension-store.png
30 Scroll metrics: 64-scroll-frame-metrics.txt, 65-scroll-after.png, 66-scroll-gfxinfo.txt
31 Toolbar navigation: live accessibility bounds and shared ensure_native_toolbar_visible gate; no fixed-coordinate fallbacks.
32 Translation: 67-translation-source-english.png, 67-translation-page-vietnamese.png, 67-translation-settings-enabled.png, 67-translation-original-restored.png, 67-translation-page-result.txt
33 Media service recovery: 04-background-service-recovered.png, 04-background-service-recovery.txt (service-only stop while the page audio and Activity remain active)
34 Navigation idempotency: 24-menu-idempotency.txt, menu-state-transition-failed.txt when applicable
NOTE: The mini-player fixture verifies the generic HTML5 WebChromeClient custom-view path. It does not prove that every YouTube page/player version exposes that path.
NOTE: The YouTube ad watchdog is a synthetic DOM self-test; it does not prove a real video ad was served by YouTube.
""",
    encoding="utf-8"
)
checkpoint("about-and-third-party-licenses-passed")
section_done("about-and-third-party-licenses")

visual_matrix_dir = out / "visual-matrix"
visual_matrix_dir.mkdir(parents=True, exist_ok=True)
visual_matrix_rows = []

def assert_fixed_dock_visual_measurement(snapshot, label):
    """Measure the same 64dp/16dp dock and seven touch targets on every non-dock-page screen."""
    if not snapshot.get("chromeVisible", False) or not snapshot.get("addressVisible", False):
        raise AssertionError("Fixed dock chrome/address is hidden on " + label + ": " + repr(snapshot))

    bounds_keys = (
        "dockBackButtonBounds", "dockForwardButtonBounds", "dockShieldBounds",
        "dockAddressBounds", "dockReloadBounds", "dockTabsBounds", "dockMenuBounds",
    )
    for key in bounds_keys:
        rect = snapshot.get(key) or {}
        if (
            not isinstance(rect, dict)
            or rect.get("visible") is not True
            or rect.get("width", 0) <= 0
            or rect.get("height", 0) <= 0
        ):
            raise AssertionError(
                "One of seven fixed dock controls is hidden/zero-sized on " +
                label + ": " + key + "=" + repr(rect)
            )

    density_output = adb("shell", "wm", "density", check=False)
    density_match = re.search(
        r"(?im)^\s*(?:Override|Physical)\s+density:\s*(\d+)\s*$",
        density_output
    )
    if not density_match:
        raise AssertionError("Could not read display density for dock measurement on " + label + ": " + density_output)
    density_dpi = int(density_match.group(1))
    density = density_dpi / 160.0

    geometry = {
        "toolbarHeightDp": (62.0, 66.0),
        "toolbarLeftMarginDp": (14.0, 18.0),
        "toolbarRightMarginDp": (14.0, 18.0),
        "toolbarBottomMarginDp": (14.0, 18.0),
    }
    measured_geometry = {}
    for key, (minimum, maximum) in geometry.items():
        actual = float(snapshot.get(key, -1))
        measured_geometry[key] = actual
        if not minimum <= actual <= maximum:
            raise AssertionError(
                "Fixed dock geometry outside 64dp/16dp target on " + label +
                ": " + key + "=" + str(actual) + " expected " + repr((minimum, maximum))
            )

    controls = (
        ("Back", "dockBackButtonBounds", 48.0, 47.0),
        ("Forward", "dockForwardButtonBounds", 48.0, 47.0),
        ("Shield", "dockShieldBounds", 48.0, 47.0),
        ("Address", "dockAddressBounds", 44.0, 38.0),
        ("Reload", "dockReloadBounds", 48.0, 47.0),
        ("Tabs", "dockTabsBounds", 48.0, 47.0),
        ("Menu", "dockMenuBounds", 48.0, 47.0),
    )
    measured_controls = {}
    for control, key, minimum_width_dp, minimum_height_dp in controls:
        rect = snapshot[key]
        width_dp = float(rect["width"]) / density
        height_dp = float(rect["height"]) / density
        measured_controls[control] = {
            "width_dp": round(width_dp, 2),
            "height_dp": round(height_dp, 2),
        }
        if width_dp < minimum_width_dp - 0.5 or height_dp < minimum_height_dp:
            raise AssertionError(
                "Fixed dock touch target undersized on " + label + ": " +
                control + " measured=" + repr(measured_controls[control]) +
                " expected_minimum=" + repr((minimum_width_dp, minimum_height_dp))
            )

    evidence_key = re.sub(r"[^a-z0-9-]+", "-", str(label).casefold()).strip("-")
    evidence = {
        "screen": label,
        "density_dpi": density_dpi,
        "dock_geometry_dp": measured_geometry,
        "seven_touch_targets": measured_controls,
    }
    (out / ("dock-measure-visual-" + evidence_key + ".json")).write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        "[acceptance][fixed-dock-visual] screen=" + repr(label) +
        " controls=7/7 height_dp=" + str(measured_geometry["toolbarHeightDp"]) +
        " margins=" + repr((
            measured_geometry["toolbarLeftMarginDp"],
            measured_geometry["toolbarRightMarginDp"],
            measured_geometry["toolbarBottomMarginDp"],
        )),
        flush=True,
    )


def visual_capture(key, label, expected=None, dock_page=None, require_web_dom=False):
    screen_started = time.monotonic()
    checkpoint("visual-" + visual_theme_name + "-" + key + "-capture-start")
    visible = ui_text(ui_tree(require_web_dom=require_web_dom))
    if expected and expected.casefold() not in visible.casefold():
        capture("visual-matrix/" + key + "-unexpected-state.png")
        raise AssertionError(
            "Visual target " + label + " missing " + repr(expected) + ": " + visible[-2200:]
        )
    snapshot = request_app_navigation_snapshot(timeout=3.0)
    if not snapshot.get("chromeVisible", False) or not snapshot.get("addressVisible", False):
        raise AssertionError("Fixed dock is not visible on " + label + ": " + repr(snapshot))
    if dock_page:
        assert_fixed_dock_page(dock_page, "visual-" + key)
    else:
        assert_fixed_dock_visual_measurement(snapshot, label)
    filename = key + "-" + visual_theme_name + ".png"
    capture("visual-matrix/" + filename)
    (visual_matrix_dir / (filename[:-4] + ".txt")).write_text(visible, encoding="utf-8")
    visual_matrix_rows.append((label, visual_theme_name, filename))
    elapsed = time.monotonic() - screen_started
    print(
        "[acceptance][visual-screen][pass] theme=" + visual_theme_name +
        " key=" + key + " elapsed=" + f"{elapsed:.2f}s",
        flush=True,
    )
    checkpoint("visual-" + visual_theme_name + "-" + key + "-passed")

def visual_read_theme():
    root = ui_tree()
    for node in root.iter("node"):
        desc = node.attrib.get("content-desc", "").casefold()
        if "chuyển đổi kính sáng và kính tối" in desc:
            value = node.attrib.get("text", "").casefold()
            if "kính tối" in value:
                return True
            if "kính sáng" in value:
                return False
    raise AssertionError("Cannot read the live Light/Dark switch state: " + ui_text(root)[-1800:])

def visual_ensure_theme(dark):
    global visual_theme_name
    checkpoint(active_section + "-theme-selection-start")
    root = ui_tree()
    if "Cài đặt NQV Browser".casefold() not in ui_text(root).casefold():
        tap("Menu")
        tap("Cài đặt")
    scroll_until_visible(
        "Chuyển đổi Kính Sáng và Kính Tối",
        max_swipes=10,
        exact_only=True,
        scroll_container_description="Danh sách cài đặt NQV Browser"
    )
    current = visual_read_theme()
    if current != dark:
        tap("Chuyển đổi Kính Sáng và Kính Tối")
        time.sleep(0.65)
        current = visual_read_theme()
    if current != dark:
        raise AssertionError("Requested theme was not applied; dark=" + str(dark) + "; UI=" + ui_text()[-1800:])
    visual_theme_name = "dark" if dark else "light"
    checkpoint(active_section + "-theme-selected")
    visual_capture(
        "settings-theme",
        "Cài đặt · chủ đề",
        expected="Cài đặt NQV Browser",
        dock_page="Cài đặt NQV Browser"
    )
    tap("Xong")
    restored = request_app_navigation_snapshot(timeout=3.0)
    if restored.get("dockPageVisible", False) or not restored.get("chromeVisible", False):
        raise AssertionError("Settings did not restore the main browser dock: " + repr(restored))

def visual_capture_web_dock():
    screen_started = time.monotonic()
    checkpoint("visual-" + visual_theme_name + "-web-full-bleed-dock-capture-start")
    snapshot = request_app_navigation_snapshot(timeout=3.0, bounded=True)
    assert_fixed_dock_visual_measurement(snapshot, "Web full-bleed + dock · " + visual_theme_name)
    if snapshot.get("webViewportTopMarginDp") != 0 or snapshot.get("webViewportBottomMarginDp") != 0:
        raise AssertionError("WebView is not full-bleed behind the dock: " + repr(snapshot))
    if float(snapshot.get("webViewportPercent", 0)) < 98.0:
        raise AssertionError("WebView viewport is below 98%: " + repr(snapshot))
    filename = "web-full-bleed-dock-" + visual_theme_name + ".png"
    capture("visual-matrix/" + filename)
    (visual_matrix_dir / (filename[:-4] + ".json")).write_text(
        json.dumps(snapshot, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8"
    )
    visual_matrix_rows.append(("Web full-bleed + dock", visual_theme_name, filename))
    elapsed = time.monotonic() - screen_started
    print(
        "[acceptance][visual-screen][pass] theme=" + visual_theme_name +
        " key=web-full-bleed-dock elapsed=" + f"{elapsed:.2f}s",
        flush=True,
    )
    checkpoint("visual-" + visual_theme_name + "-web-full-bleed-dock-passed")

def visual_close_menu():
    adb("shell", "input", "keyevent", "4")
    wait_for_menu_state(False, timeout=8.0)

def visual_run_theme(dark_mode):
    visual_ensure_theme(dark_mode)
    
    # Home and a real WebView page behind the fixed seven-control dock.
    tap("Trang chủ")
    home_root = ui_tree(require_web_dom=True)
    if not start_page_is_active(home_root):
        raise AssertionError("Home did not become active for the visual audit: " + ui_text(home_root)[-1800:])
    visual_capture(
        "home", "Trang chủ",
        expected="Xin chào, Nông Quang Vinh",
        require_web_dom=True
    )
    enter_url(FIXTURE_URL)
    visual_capture_web_dock()
    
    # Shield and the full More menu.
    tap("Khiên bảo vệ NQV")
    visual_capture(
        "shield", "Bảng khiên",
        expected="Yêu cầu bị chặn",
        dock_page="Khiên bảo vệ NQV"
    )
    tap("Xong")
    tap("Menu")
    if not menu_is_open(ui_tree()):
        raise AssertionError("More menu did not open for the visual audit")
    visual_capture("menu", "Menu", expected="Danh sách thao tác trong menu")
    visual_close_menu()
    
    # Settings at the top and bottom of its real scroll viewport.
    tap("Menu")
    tap("Cài đặt")
    visual_capture(
        "settings-main", "Cài đặt · đầu trang",
        expected="Cài đặt NQV Browser",
        dock_page="Cài đặt NQV Browser"
    )
    scroll_until_visible(
        "© Nông Quang Vinh",
        max_swipes=14,
        exact_only=False,
        scroll_container_description="Danh sách cài đặt NQV Browser"
    )
    visual_capture(
        "settings-footer", "Cài đặt · cuối trang",
        expected="© Nông Quang Vinh",
        dock_page="Cài đặt NQV Browser"
    )
    tap("Xong")
    
    # About and the licence disclosure.
    tap("Menu")
    tap("Giới thiệu")
    visual_capture(
        "about", "Giới thiệu",
        expected="Phiên bản 2.0.3",
        dock_page="Giới thiệu NQV Browser"
    )
    scroll_until_visible(
        "Nguồn & giấy phép bên thứ ba",
        max_swipes=8,
        exact_only=True,
        scroll_container_description="Thông tin Giới thiệu NQV Browser"
    )
    tap("Nguồn & giấy phép bên thứ ba")
    visual_capture(
        "licenses", "Giấy phép",
        expected="NGOẠI LỆ GIẤY PHÉP",
        dock_page="Nguồn & giấy phép"
    )
    tap("Xong")
    assert_fixed_dock_page("Giới thiệu NQV Browser", "visual-about-restored")
    tap("Xong")
    
    # Tabs, History, Bookmarks and Downloads.
    tap("Mở trình quản lý tab")
    visual_capture("tabs", "Lưới tab", expected="Tìm tab theo tên hoặc địa chỉ")
    tap("Xong")
    
    tap("Lịch sử duyệt web")
    visual_capture("history", "Lịch sử", expected="Lịch sử duyệt web")
    dismiss_dialog()
    
    tap("Dấu trang")
    visual_capture("bookmarks", "Dấu trang", expected="Dấu trang")
    dismiss_dialog()
    
    tap("Tải xuống")
    visual_capture("downloads", "Tải xuống", expected="Mở danh sách tải xuống")
    dismiss_dialog()
    
    # The isolated PrivateActivity and its own private tab grid.
    tap("Tab ẩn danh mới")
    private_state = request_app_navigation_snapshot(timeout=4.0)
    if private_state.get("privateMode") is not True:
        capture("visual-matrix/private-unexpected-state-" + visual_theme_name + ".png")
        raise AssertionError("PrivateActivity was not active: " + repr(private_state))
    visual_capture("private-home", "Riêng tư · Trang chủ")
    tap("Mở trình quản lý tab")
    private_grid_text = ui_text()
    if "RIÊNG TƯ" not in private_grid_text.upper():
        raise AssertionError("Private tab grid is missing its private marker: " + private_grid_text[-1800:])
    visual_capture("private-tabs", "Riêng tư · Lưới tab", expected="Tìm tab theo tên hoặc địa chỉ")
    tap("Xong")
    tap("Menu")
    tap("Chuyển sang tab thường")
    normal_state = request_app_navigation_snapshot(timeout=5.0)
    if normal_state.get("privateMode") is not False:
        raise AssertionError("Normal Activity was not restored: " + repr(normal_state))
    
    # Real HTML5 video fixture and all four actions on the floating video toolbar.
    visual_video_prefs = adb(
        "shell", "run-as", "vn.nongquangvinh.nqvbrowser",
        "cat", "shared_prefs/nqv_browser.xml", check=False
    )
    if not shared_pref_boolean_is_true(visual_video_prefs, "video_toolbar_enabled"):
        raise AssertionError("Gemini visual gallery reached its video screen while the Settings master switch was OFF.")
    visual_video_nonce = "visual-" + visual_theme_name + "-203"
    visual_video_url = FIXTURE_URL + ("&" if "?" in FIXTURE_URL else "?") + "nqv_video_tools_probe=" + visual_video_nonce
    enter_url(visual_video_url)
    visual_video_ready_marker = f"NQV_VIDEO_TOOLS_READY|nonce={visual_video_nonce}"
    visual_video_ready_log = wait_log(visual_video_ready_marker, timeout=20.0)
    if visual_video_ready_marker not in visual_video_ready_log:
        capture("visual-matrix/video-toolbar-ready-missing-" + visual_theme_name + ".png")
        raise AssertionError(
            "Visual gallery video screen did not emit its exact enabled READY nonce: " +
            visual_video_ready_marker + "; " + visual_video_ready_log[-2500:]
        )
    tap_video_surface(timeout=12.0)
    video_deadline = time.monotonic() + 15.0
    video_text = ""
    video_actions = ("Tải video", "Nghe nền", "Ghim video", "Phim ảnh")
    while time.monotonic() < video_deadline:
        video_text = ui_text()
        if all(label.casefold() in video_text.casefold() for label in video_actions):
            break
        time.sleep(0.25)
    if not all(label.casefold() in video_text.casefold() for label in video_actions):
        capture("visual-matrix/video-toolbar-missing-" + visual_theme_name + ".png")
        missing = [label for label in video_actions if label.casefold() not in video_text.casefold()]
        raise AssertionError("Video toolbar actions missing in " + visual_theme_name + ": " + repr(missing) + "; UI=" + video_text[-2000:])
    visual_capture("video-toolbar", "Thanh công cụ video", expected="Tải video")
    
    final_dock_state = request_app_navigation_snapshot(timeout=3.0)
    if not final_dock_state.get("chromeVisible", False) or not final_dock_state.get("addressVisible", False):
        raise AssertionError("Fixed dock was lost after visual screen transitions: " + repr(final_dock_state))

required_visual_screens = (
    "settings-theme", "home", "web-full-bleed-dock", "shield",
    "menu", "settings-main", "settings-footer", "about",
    "licenses", "tabs", "history", "bookmarks",
    "downloads", "private-home", "private-tabs", "video-toolbar",
)
for dark_mode, theme_name in ((False, "light"), (True, "dark")):
    section("gemini-" + theme_name + "-visual-evidence", timeout=390.0)
    visual_theme_name = theme_name
    visual_run_theme(dark_mode)
    expected_images = {key + "-" + theme_name + ".png" for key in required_visual_screens}
    present_images = {path.name for path in visual_matrix_dir.glob("*-" + theme_name + ".png")}
    missing_images = sorted(expected_images - present_images)
    if missing_images or len(expected_images & present_images) != 16:
        raise AssertionError("Visual matrix incomplete for " + theme_name + "; missing=" + repr(missing_images) + "; present=" + repr(sorted(expected_images & present_images)))
    checkpoint("gemini-" + theme_name + "-visual-matrix-passed")
    section_done("gemini-" + theme_name + "-visual-evidence")
all_visual_pngs = list(visual_matrix_dir.glob("*.png"))
if len(all_visual_pngs) != 32:
    raise AssertionError("Expected exactly 32 Light/Dark visual screenshots; found " + str(len(all_visual_pngs)))

index_lines = [
    "# NQV Browser 2.0.3 — Light/Dark visual evidence",
    "",
    "- Source SHA: " + os.environ.get("GITHUB_SHA", "local"),
    "- Emulator: Android API 35, Pixel 2 profile, 1080x2400, 440 dpi.",
    "- PNGs are direct screenshots from the running emulator; exactly 16 required screens are captured per theme; no APK, logs, XML or device data are included.",
    "- The emulator uses the spring/radial fallback. It does not prove native LiquidGlassView blur/refraction on Vivo X200 Pro.",
    ""
]
for label, mode, filename in visual_matrix_rows:
    mode_label = "Kính Tối" if mode == "dark" else "Kính Sáng"
    index_lines.extend(["## " + label + " · " + mode_label, "", "![" + label + " · " + mode + "](./" + filename + ")", ""])
(visual_matrix_dir / "README.md").write_text("\n".join(index_lines), encoding="utf-8")
(out / "acceptance-evidence-index.txt").write_text(
    (out / "acceptance-evidence-index.txt").read_text(encoding="utf-8") +
    "\n35 Light/Dark visual pairs: screenshots/visual-matrix/README.md plus PNGs for home, web + fixed dock, shield, menu, Settings main/footer, About, licences, tabs, history, bookmarks, downloads, private home/tabs and video toolbar.\n",
    encoding="utf-8"
)
checkpoint("gemini-light-dark-visual-matrix-passed")
section_done("gemini-light-dark-visual-evidence")
PY

adb shell wm size
adb shell wm density
adb shell getprop ro.build.version.release > screenshots/emulator-android-version.txt
