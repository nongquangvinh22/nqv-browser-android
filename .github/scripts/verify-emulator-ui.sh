#!/usr/bin/env bash
set -euo pipefail
mkdir -p screenshots
: "${NQV_TEST_COMMIT:?The workflow must identify the tested source commit}"
FIXTURE_BASE="https://cdn.jsdelivr.net/gh/nongquangvinh22/nqv-browser-android@${NQV_TEST_COMMIT}/test-fixtures"
FIXTURE_URL="${FIXTURE_BASE}/browser-fixture.html?acceptance_id=nqv20261208nqvbrowserlonghistorytitleandurlverification"
curl -fsSL "$FIXTURE_URL" -o /tmp/nqv-browser-fixture-preflight.html
grep -q "COOKIE_NEW" /tmp/nqv-browser-fixture-preflight.html
curl -fsSL "${FIXTURE_BASE}/download-test.txt" -o /tmp/nqv-download-fixture-preflight.txt
grep -q "NQV Browser 1.3.0 DownloadManager acceptance fixture" /tmp/nqv-download-fixture-preflight.txt
printf '%s' "$FIXTURE_URL" > /tmp/nqv-browser-fixture-url.txt

test -c /dev/kvm
if [ -x "$ANDROID_HOME/emulator/emulator" ]; then "$ANDROID_HOME/emulator/emulator" -accel-check; fi
adb shell wm size 1080x2400
adb shell wm density 440
adb shell settings put system screen_off_timeout 1800000
adb install -r app/build/outputs/apk/debug/app-debug.apk
adb shell pm grant vn.nongquangvinh.nqvbrowser android.permission.POST_NOTIFICATIONS || true
adb shell am force-stop vn.nongquangvinh.nqvbrowser
adb logcat -c
adb shell am start -W -n vn.nongquangvinh.nqvbrowser/.MainActivity
sleep 7
adb exec-out screencap -p > screenshots/01-start-page.png

python3 - <<'PY'
import re
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path

out = Path("screenshots")

def adb(*args, check=True):
    return subprocess.run(
        ["adb", *args], check=check, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True
    ).stdout

def ui_tree():
    adb("shell", "uiautomator", "dump", "/sdcard/nqv-window.xml")
    adb("pull", "/sdcard/nqv-window.xml", "/tmp/nqv-window.xml")
    return ET.parse("/tmp/nqv-window.xml").getroot()

def locate(needle, attempts=8):
    for _ in range(attempts):
        root = ui_tree()
        for node in root.iter("node"):
            haystack = " ".join(
                node.attrib.get(k, "") for k in ("content-desc", "text")
            )
            if needle.casefold() in haystack.casefold():
                values = [int(v) for v in re.findall(
                    r"-?\d+", node.attrib.get("bounds", "")
                )]
                if len(values) == 4:
                    return (values[0] + values[2]) // 2, (values[1] + values[3]) // 2
        time.sleep(0.6)
    raise RuntimeError("UI element not found: " + needle)

def tap(needle, attempts=8):
    x, y = locate(needle, attempts)
    adb("shell", "input", "tap", str(x), str(y))
    time.sleep(1.3)

def enter_url(url):
    x, y = locate("Thanh địa chỉ và tìm kiếm")
    adb("shell", "input", "tap", str(x), str(y))
    adb("shell", "input", "text", url)
    adb("shell", "input", "keyevent", "66")
    time.sleep(6)

# Check the precise browser chrome requested: shield/counter, omnibox,
# and all five bottom controls must be exposed to Android accessibility.
tree = ui_tree()
visible = " ".join(
    node.attrib.get("text", "") + " " + node.attrib.get("content-desc", "")
    for node in tree.iter("node")
)
for label in ("Đã chặn", "Quay lại", "Tiến tới", "Trang chủ", "Menu"):
    if label.casefold() not in visible.casefold():
        raise AssertionError("Missing Cốc Cốc-style browser control: " + label)
with open(out / "01-start-page-ui.txt", "w", encoding="utf-8") as f:
    f.write(visible)

# Create tab 2 from Menu -> Tab mới, then verify the tab grid and switching.
tap("Menu")
tap("Tab mới")
tap("Mở trình quản lý tab")
time.sleep(1)
subprocess.run(["adb", "exec-out", "screencap", "-p"],
               check=True, stdout=open(out / "02-tab-grid.png", "wb"))
tap("Chuyển đến tab NQV Browser, tab 1")
subprocess.run(["adb", "exec-out", "screencap", "-p"],
               check=True, stdout=open(out / "03-tab-switched.png", "wb"))

# Enable the app's background media feature from Settings.
tap("Menu")
tap("Cài đặt")
tap("Phát nền")
settings_tree = ui_tree()
settings_text = " ".join(
    n.attrib.get("text", "") + " " + n.attrib.get("content-desc", "")
    for n in settings_tree.iter("node")
)
if "Phát nền" not in settings_text:
    raise AssertionError("Background playback switch is not visible in Settings")
tap("Xong")

# Load a local looping audio fixture, start it with a user tap, and confirm
# that the foreground media service and persistent notification survive HOME.
fixture_url = Path("/tmp/nqv-browser-fixture-url.txt").read_text(encoding="utf-8").strip()
enter_url(fixture_url)
try:
    tap("Bắt đầu thử phát nền", attempts=3)
except RuntimeError:
    adb("shell", "input", "tap", "540", "1120")
time.sleep(5)
services = adb("shell", "dumpsys", "activity", "services")
if "MediaPlaybackService" not in services:
    raise AssertionError("MediaPlaybackService did not start after audio playback")
subprocess.run(["adb", "exec-out", "screencap", "-p"],
               check=True, stdout=open(out / "04-background-foreground.png", "wb"))
adb("shell", "input", "keyevent", "3")
time.sleep(4)
services = adb("shell", "dumpsys", "activity", "services")
if "MediaPlaybackService" not in services:
    raise AssertionError("MediaPlaybackService stopped when the app went to background")
notification_dump = adb("shell", "dumpsys", "notification", "--noredact", check=False)
if "Đang phát nền" not in notification_dump and "Acceptance Fixture" not in notification_dump:
    raise AssertionError("Background playback notification was not published")
adb("shell", "cmd", "statusbar", "expand-notifications", check=False)
time.sleep(2)
subprocess.run(["adb", "exec-out", "screencap", "-p"],
               check=True, stdout=open(out / "05-background-notification.png", "wb"))
adb("shell", "cmd", "statusbar", "collapse", check=False)
adb("shell", "am", "start", "-W", "-n", "vn.nongquangvinh.nqvbrowser/.MainActivity")
time.sleep(2)

# Verify the YouTube skip watchdog on youtube.com. The explicit query only
# enables a synthetic ad-DOM self-test in debuggable builds; it does not claim
# a real ad was served by Google to this emulator.
tap("Trang chủ")
adb("logcat", "-c")
enter_url("https://www.youtube.com/?nqv_adblock_test=1")
result = ""
for _ in range(30):
    result = adb("logcat", "-d", "-s", "NQV-YOUTUBE-AD-TEST:I", check=False)
    if "SYNTHETIC_AD_WATCHDOG=\"PASS\"" in result:
        break
    time.sleep(1)
if "SYNTHETIC_AD_WATCHDOG=\"PASS\"" not in result:
    raise AssertionError("YouTube synthetic ad watchdog test did not pass. Logcat: " + result[-2000:])
with open(out / "06-youtube-ad-watchdog-test.txt", "w", encoding="utf-8") as f:
    f.write(result)
subprocess.run(["adb", "exec-out", "screencap", "-p"],
               check=True, stdout=open(out / "06-youtube-page.png", "wb"))

# About/version and copyright are checked last, after the browser feature tests.
tap("Menu")
tap("Giới thiệu")
root = ui_tree()
visible_text = " ".join(
    node.attrib.get("text", "") + " " + node.attrib.get("content-desc", "")
    for node in root.iter("node")
)
if "Phiên bản 1.3.0" not in visible_text:
    raise AssertionError("About dialog did not expose version 1.3.0")
if "© Nông Quang Vinh" not in visible_text:
    raise AssertionError("Copyright was not visible in the About dialog")
subprocess.run(["adb", "exec-out", "screencap", "-p"],
               check=True, stdout=open(out / "07-about-version.png", "wb"))
PY

adb shell wm size
adb shell wm density
adb shell getprop ro.build.version.release > screenshots/emulator-android-version.txt
