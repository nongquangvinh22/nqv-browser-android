#!/usr/bin/env bash
set -euo pipefail
mkdir -p screenshots
: "${NQV_TEST_COMMIT:?The workflow must identify the tested source commit}"
FIXTURE_BASE="https://cdn.jsdelivr.net/gh/nongquangvinh22/nqv-browser-android@${NQV_TEST_COMMIT}/test-fixtures"
FIXTURE_URL="${FIXTURE_BASE}/browser-fixture.html?acceptance_id=nqv20261208nqvbrowserlonghistorytitleandurlverification"
COOKIE_URL="${FIXTURE_BASE}/browser-fixture.html?write_cookie_nqv20261208longhistoryurlacceptance"
curl -fsSL "$FIXTURE_URL" -o /tmp/nqv-browser-fixture-preflight.html
grep -q "COOKIE_NEW" /tmp/nqv-browser-fixture-preflight.html
curl -fsSL "$COOKIE_URL" -o /tmp/nqv-browser-cookie-fixture-preflight.html
grep -q "write_cookie" /tmp/nqv-browser-cookie-fixture-preflight.html
curl -fsSL "${FIXTURE_BASE}/download-test.txt" -o /tmp/nqv-download-fixture-preflight.txt
grep -q "NQV Browser 1.3.0 DownloadManager acceptance fixture" /tmp/nqv-download-fixture-preflight.txt
printf '%s' "$FIXTURE_URL" > /tmp/nqv-browser-fixture-url.txt
printf '%s' "$COOKIE_URL" > /tmp/nqv-browser-cookie-url.txt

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
FIXTURE_URL = Path("/tmp/nqv-browser-fixture-url.txt").read_text(encoding="utf-8").strip()
COOKIE_URL = Path("/tmp/nqv-browser-cookie-url.txt").read_text(encoding="utf-8").strip()

def ui_text(root=None):
    root = root if root is not None else ui_tree()
    return " ".join(
        node.attrib.get("text", "") + " " + node.attrib.get("content-desc", "")
        for node in root.iter("node")
    )

def require_text(needle, attempts=8):
    for _ in range(attempts):
        visible = ui_text()
        if needle.casefold() in visible.casefold():
            return visible
        time.sleep(0.8)
    raise AssertionError("Expected UI text not found: " + needle)

def capture(name):
    target = out / name
    with target.open("wb") as stream:
        subprocess.run(["adb", "exec-out", "screencap", "-p"], check=True, stdout=stream)
    if target.stat().st_size < 10000:
        raise AssertionError("Screenshot unexpectedly small: " + name)

def dismiss_dialog():
    try:
        tap("Đóng", attempts=4)
    except RuntimeError:
        adb("shell", "input", "keyevent", "4")
        time.sleep(0.7)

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
# Measure browser touch targets in density-independent pixels.
density_text = adb("shell", "wm", "density")
density_match = re.search(r"(?:Override )?density:\s*(\d+)", density_text)
if not density_match:
    raise AssertionError("Could not read display density: " + density_text)
density = float(density_match.group(1))
touch_rows = ["control\twidth_dp\theight_dp"]
for label in ("Quay lại", "Tiến tới", "Trang chủ", "Mở trình quản lý tab", "Menu", "Đã chặn"):
    node = None
    for item in tree.iter("node"):
        value = " ".join(item.attrib.get(k, "") for k in ("content-desc", "text"))
        if label.casefold() in value.casefold():
            node = item
            break
    if node is None:
        raise AssertionError("Missing accessible touch target: " + label)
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

# Add a second tab with a real HTTPS title and favicon, then verify open/close/switch.
tap("Menu")
tap("Tab mới")
enter_url(FIXTURE_URL)
require_text("COOKIE_NEW")
capture("02-tab-preview-page.png")
tap("Mở trình quản lý tab")
time.sleep(1)
tab_grid = ui_tree()
tab_grid_text = ui_text(tab_grid)
for label in ("Biểu tượng trang", "Đóng tab", "Chuyển đến tab"):
    if label.casefold() not in tab_grid_text.casefold():
        raise AssertionError("Tab grid missing " + label)
card_count = sum(1 for node in tab_grid.iter("node")
                 if node.attrib.get("content-desc", "").startswith("Chuyển đến tab "))
if card_count < 2:
    raise AssertionError("Tab grid did not contain at least two tabs")
capture("02-tab-grid.png")
tap("Đóng tab NQV Browser Acceptance Fixture")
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

# Enable the app's background media feature from Settings.
tap("Menu")
tap("Cài đặt")
settings_text = ui_text()
if "adblock-rust" not in settings_text.lower():
    raise AssertionError("Settings do not identify Brave adblock-rust")
if "GPL-3.0" not in settings_text or "MPL-2.0" not in settings_text:
    raise AssertionError("Settings do not show both Rust wrapper/resource licences")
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
enter_url(COOKIE_URL)
require_text("COOKIE_NEW")
capture("08-cookie-first-load.png")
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
capture("05-background-notification.png")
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
(out / "05-screen-off-media-service.txt").write_text(screen_off_services + "\n" + screen_off_notification, encoding="utf-8")
adb("shell", "input", "keyevent", "26")
adb("shell", "input", "keyevent", "82")
time.sleep(1)
adb("shell", "am", "force-stop", "vn.nongquangvinh.nqvbrowser")
adb("shell", "am", "start", "-W", "-n", "vn.nongquangvinh.nqvbrowser/.MainActivity")
time.sleep(3)
enter_url(COOKIE_URL)
normal_cookie = require_text("COOKIE_PRESENT")
capture("09-cookie-persisted.png")
(out / "09-cookie-persisted-ui.txt").write_text(normal_cookie, encoding="utf-8")

# (4) A real image request to doubleclick.net should appear in Rust's per-tab log.
tap("Đã chặn")
blocked_text = require_text("doubleclick.net", attempts=3)
if "IMAGE" not in blocked_text.upper() and "OTHER" not in blocked_text.upper():
    raise AssertionError("Blocked request log lacks resource type")
if not re.search(r"\b\d{2}:\d{2}:\d{2}\b", blocked_text):
    raise AssertionError("Blocked request log lacks timestamp")
capture("10-ad-block-log.png")
(out / "10-ad-block-log-ui.txt").write_text(blocked_text, encoding="utf-8")
dismiss_dialog()

# (2) Long title and long URL should remain readable in history.
tap("Menu")
tap("Lịch sử duyệt web")
history_text = require_text("NQV Browser Acceptance Fixture")
capture("11-history-long-title-url.png")
(out / "11-history-ui.txt").write_text(history_text, encoding="utf-8")
dismiss_dialog()

# (5) Explicitly save a bookmark in the regular profile.
tap("Menu")
tap("Lưu hoặc bỏ dấu trang")
time.sleep(1)
tap("Menu")
tap("Dấu trang")
bookmark_text = require_text("NQV Browser Acceptance Fixture")
capture("12-bookmarks.png")
(out / "12-bookmarks-ui.txt").write_text(bookmark_text, encoding="utf-8")
dismiss_dialog()

# (7) Download a harmless HTTPS fixture via Android DownloadManager.
enter_url(FIXTURE_URL)
tap("Tải xuống tệp thử nghiệm")
download_listing = ""
for _ in range(25):
    download_listing = adb("shell", "ls", "/sdcard/Download", check=False)
    if "download-test" in download_listing.lower():
        break
    time.sleep(1)
if "download-test" not in download_listing.lower():
    raise AssertionError("DownloadManager did not save the fixture: " + download_listing)
(out / "13-download-directory.txt").write_text(download_listing, encoding="utf-8")
tap("Menu")
tap("Tải xuống")
require_text("Tệp được lưu")
capture("13-download-manager.png")
dismiss_dialog()

# (9) Scroll down hides the browser chrome; touching the page brings it back.
enter_url(FIXTURE_URL)
adb("shell", "input", "swipe", "540", "2050", "540", "420", "650")
time.sleep(2)
fullscreen_text = ui_text()
if "Menu" in fullscreen_text or "Quay lại" in fullscreen_text:
    raise AssertionError("Browser chrome did not hide when scrolling down")
capture("14-fullscreen-hidden.png")
adb("shell", "input", "tap", "540", "1000")
time.sleep(1)
require_text("Menu")
capture("15-fullscreen-restored.png")

# (10) Open the isolated private profile and verify its cookie jar is clean.
tap("Menu")
tap("Mở cửa sổ ẩn danh")
require_text("Ẩn danh", attempts=12)
capture("16-incognito-window.png")
private_bookmark_url = COOKIE_URL + "&private_bookmark_nqv=1"
enter_url(private_bookmark_url)
private_cookie = require_text("COOKIE_NEW")
capture("17-private-cookie-isolated.png")
(out / "17-private-cookie-ui.txt").write_text(private_cookie, encoding="utf-8")

# Saving a bookmark is an explicit action and should be shared with the regular profile.
tap("Menu")
tap("Lưu hoặc bỏ dấu trang")
tap("Menu")
tap("Dấu trang")
private_bookmarks = require_text("NQV Browser Acceptance Fixture")
capture("18-private-bookmarks.png")
(out / "18-private-bookmarks-ui.txt").write_text(private_bookmarks, encoding="utf-8")
dismiss_dialog()

tap("Menu")
tap("Lịch sử duyệt web")
time.sleep(1)
(out / "18-private-history-not-saved.txt").write_text(ui_text(), encoding="utf-8")
dismiss_dialog()
tap("Menu")
tap("Đóng phiên ẩn danh")
time.sleep(3)
require_text("Thường", attempts=12)
capture("18-private-session-closed.png")
tap("Menu")
tap("Lịch sử duyệt web")
normal_history_after_private = ui_text()
if "private_bookmark_nqv" in normal_history_after_private:
    raise AssertionError("Private browsing history leaked into the regular history list")
(out / "18-normal-history-after-private.txt").write_text(normal_history_after_private, encoding="utf-8")
dismiss_dialog()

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
