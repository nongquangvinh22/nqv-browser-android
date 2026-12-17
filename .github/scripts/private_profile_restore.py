"""Strict, testable invariants for returning from the isolated private browser profile."""
from __future__ import annotations
import re
from typing import Any
from urllib.parse import urlsplit

_UNRESERVED = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
_PERCENT_ESCAPE = re.compile(r"%([0-9a-fA-F]{2})")
_FATAL_TITLE_PREFIXES = ("FIXTURE_JS_ERROR", "COSMETIC_FAIL", "MINI_PLAY_ERROR", "MINI_FULLSCREEN_ERROR", "MINI_VIDEO_ERROR")

def _normalize_percent_encoding(value: str) -> str:
    def replace(match: re.Match[str]) -> str:
        character = chr(int(match.group(1), 16))
        return character if character in _UNRESERVED else "%" + match.group(1).upper()
    return _PERCENT_ESCAPE.sub(replace, value)

def normalized_restore_url(value: Any) -> str | None:
    """Normalize URI spelling only; preserve scheme, host, path, query and fragment identity."""
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    try:
        parts = urlsplit(raw)
        scheme = parts.scheme.lower()
        if not scheme:
            return None
        hostname = parts.hostname
        port = parts.port
    except ValueError:
        return None
    if hostname is None:
        return scheme + ":" + _normalize_percent_encoding(raw[len(parts.scheme) + 1:])
    hostname = hostname.lower()
    if ":" in hostname and not hostname.startswith("["):
        hostname = "[" + hostname + "]"
    default_port = (scheme == "https" and port == 443) or (scheme == "http" and port == 80)
    authority = hostname if port is None or default_port else hostname + ":" + str(port)
    if parts.username is not None:
        userinfo = parts.username + (":" + parts.password if parts.password is not None else "")
        authority = userinfo + "@" + authority
    return "|".join((scheme, authority, _normalize_percent_encoding(parts.path),
                     _normalize_percent_encoding(parts.query), _normalize_percent_encoding(parts.fragment)))


def normalized_restore_origin(value: Any) -> tuple[str, str, int | None] | None:
    """Return a normalized HTTP(S) origin for a completed same-origin redirect."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parts = urlsplit(value.strip())
        scheme = parts.scheme.lower()
        hostname = parts.hostname
        port = parts.port
    except ValueError:
        return None
    if scheme not in ("http", "https") or hostname is None or parts.username is not None:
        return None
    hostname = hostname.lower()
    if (scheme == "https" and port == 443) or (scheme == "http" and port == 80):
        port = None
    return scheme, hostname, port

def normal_profile_restore_rejection_reasons(expected: dict[str, Any], candidate: dict[str, Any]) -> list[str]:
    """Return every failed invariant; legitimate document title updates may be accepted when stable."""
    required_flags = {
        "ready": True, "activity": "MainActivity", "privateMode": False,
        "activityForeground": True, "windowHasFocus": True, "webViewHasFocus": True,
        "webViewHasWindowFocus": True, "webViewVisible": True, "chromeVisible": True,
        "addressVisible": True, "dockPageVisible": False, "imeVisible": False,
        "imeAcceptingText": False, "homeSuggestionsPopupShowing": False,
    }
    reasons = [key + "=" + repr(candidate.get(key)) + " expected " + repr(value)
               for key, value in required_flags.items() if candidate.get(key) != value]
    if candidate.get("modalKinds") != []:
        reasons.append("modalKinds=" + repr(candidate.get("modalKinds")))
    for key in ("tabId", "tabCount", "pageKind"):
        if candidate.get(key) != expected.get(key):
            reasons.append(key + "=" + repr(candidate.get(key)) + " expected " + repr(expected.get(key)))
    expected_url = normalized_restore_url(expected.get("webViewUrl"))
    actual_url = normalized_restore_url(candidate.get("webViewUrl"))
    expected_origin = normalized_restore_origin(expected.get("webViewUrl"))
    same_origin_redirect = (expected.get("pageKind") == "website" and expected_origin is not None
                            and normalized_restore_origin(candidate.get("webViewUrl")) == expected_origin
                            and candidate.get("webViewProgress") == 100)
    if expected_url is None or (actual_url != expected_url and not same_origin_redirect):
        reasons.append("webViewUrl=" + repr(candidate.get("webViewUrl")) +
                       " normalized=" + repr(actual_url) + " expectedNormalized=" + repr(expected_url) +
                       " sameOriginRedirect=" + repr(same_origin_redirect))
    title = candidate.get("webViewTitle")
    if not isinstance(title, str) or not title.strip():
        reasons.append("webViewTitle is empty or unavailable")
    elif title.strip().upper().startswith(_FATAL_TITLE_PREFIXES):
        reasons.append("webViewTitle reports fixture/navigation failure: " + repr(title))
    expected_revision = expected.get("snapshotCacheRevision")
    actual_revision = candidate.get("snapshotCacheRevision")
    if not isinstance(expected_revision, int) or expected_revision <= 0:
        reasons.append("baseline snapshotCacheRevision is missing")
    elif not isinstance(actual_revision, int) or actual_revision <= expected_revision:
        reasons.append("stale snapshotCacheRevision=" + repr(actual_revision) + " baseline=" + repr(expected_revision))
    expected_captured = expected.get("snapshotCapturedAtElapsedRealtimeMs")
    actual_captured = candidate.get("snapshotCapturedAtElapsedRealtimeMs")
    if not isinstance(expected_captured, int) or expected_captured <= 0:
        reasons.append("baseline snapshot capture time is missing")
    elif not isinstance(actual_captured, int) or actual_captured <= expected_captured:
        reasons.append("stale snapshotCapturedAtElapsedRealtimeMs=" + repr(actual_captured) +
                       " baseline=" + repr(expected_captured))
    if candidate.get("pageKind") == "website" and candidate.get("webViewProgress") != 100:
        reasons.append("website webViewProgress=" + repr(candidate.get("webViewProgress")))
    return reasons

def restore_stability_signature(candidate: dict[str, Any]) -> tuple[Any, ...]:
    return (candidate.get("tabId"), candidate.get("tabCount"), candidate.get("pageKind"),
            normalized_restore_url(candidate.get("webViewUrl")), candidate.get("webViewTitle"),
            candidate.get("windowCurrentFocusClass"))

class RestoreStabilityTracker:
    """Require two consecutive focused observations; every invalid sample resets the sequence."""
    def __init__(self) -> None:
        self.signature: tuple[Any, ...] | None = None
        self.samples = 0
    def reset(self) -> None:
        self.signature = None
        self.samples = 0
    def observe(self, expected: dict[str, Any], candidate: dict[str, Any]) -> tuple[bool, int, list[str]]:
        reasons = normal_profile_restore_rejection_reasons(expected, candidate)
        if reasons:
            self.reset()
            return False, 0, reasons
        signature = restore_stability_signature(candidate)
        if signature == self.signature:
            self.samples += 1
        else:
            self.signature = signature
            self.samples = 1
        return self.samples >= 2, self.samples, []

def run_fixture_tests() -> int:
    from copy import deepcopy
    baseline = {"tabId":"tab-original","tabCount":2,"pageKind":"website",
                "webViewUrl":"https://fixture.test/a/%7E?probe=a%2fb","webViewTitle":"Original title",
                "snapshotCacheRevision":40,"snapshotCapturedAtElapsedRealtimeMs":1000}
    valid = {"ready":True,"activity":"MainActivity","privateMode":False,"activityForeground":True,
             "windowHasFocus":True,"webViewHasFocus":True,"webViewHasWindowFocus":True,
             "webViewVisible":True,"chromeVisible":True,"addressVisible":True,"dockPageVisible":False,
             "imeVisible":False,"imeAcceptingText":False,"homeSuggestionsPopupShowing":False,"modalKinds":[],
             "tabId":"tab-original","tabCount":2,"pageKind":"website",
             "webViewUrl":"https://FIXTURE.test:443/a/~?probe=a%2Fb",
             "webViewTitle":"Updated title after the tab regained focus","webViewProgress":100,
             "windowCurrentFocusClass":"vn.nongquangvinh.nqvbrowser.NqvMediaWebView",
             "snapshotCacheRevision":41,"snapshotCapturedAtElapsedRealtimeMs":1100}
    assert not normal_profile_restore_rejection_reasons(baseline, valid), "legitimate URL/title spelling changes must be accepted"
    wrong_tab=deepcopy(valid); wrong_tab["tabId"]="different-tab"
    assert any("tabId=" in x for x in normal_profile_restore_rejection_reasons(baseline, wrong_tab)), "wrong tab must fail"
    stale=deepcopy(valid); stale["snapshotCacheRevision"]=baseline["snapshotCacheRevision"]
    assert any("stale snapshotCacheRevision" in x for x in normal_profile_restore_rejection_reasons(baseline, stale)), "stale cache must fail"
    tracker=RestoreStabilityTracker()
    passed,count,_=tracker.observe(baseline,valid); assert not passed and count==1
    flicker=deepcopy(valid); flicker["windowHasFocus"]=False
    passed,count,reasons=tracker.observe(baseline,flicker)
    assert not passed and count==0 and any("windowHasFocus" in x for x in reasons), "focus flicker must reset"
    passed,count,_=tracker.observe(baseline,valid); assert not passed and count==1
    passed,count,_=tracker.observe(baseline,valid); assert passed and count==2, "two new stable samples required"
    redirected=deepcopy(valid); redirected["webViewUrl"]="https://fixture.test/final-destination?redirected=1"
    redirected["webViewTitle"]="Final redirected document title"
    assert not normal_profile_restore_rejection_reasons(baseline, redirected), "same-tab completed same-origin redirects and title updates must be accepted"
    wrong_origin=deepcopy(valid); wrong_origin["webViewUrl"]="https://attacker.test/a/~?probe=a%2Fb"
    assert any("webViewUrl=" in x for x in normal_profile_restore_rejection_reasons(baseline,wrong_origin))
    print("PASS: stable tab identity; URI spelling; title update; wrong-tab; focus flicker; stale revision; wrong origin")
    return 0

if __name__ == "__main__":
    raise SystemExit(run_fixture_tests())
