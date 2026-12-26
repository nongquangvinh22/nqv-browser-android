"""Fail-closed contracts for the Debug acceptance input bridge.

The keyboard visibility bit is diagnostic only: an emulator can expose a focused,
text-accepting WebView input while the software keyboard is not visible.
"""
from __future__ import annotations

from typing import Any


def home_input_rejection_reasons(state: dict[str, Any], *, expected_activity: str,
                                 expected_private_mode: bool, expected_tab_id: str,
                                 expected_length: int) -> list[str]:
    required = {
        "activity": expected_activity, "privateMode": expected_private_mode,
        "activityForeground": True, "tabId": expected_tab_id, "pageKind": "home",
        "windowHasFocus": True, "webViewHasFocus": True, "webViewHasWindowFocus": True,
        "documentHasFocus": True, "inputFocused": True, "inputValueExact": True,
        "inputValueLength": expected_length, "visibilityState": "visible", "modalCount": 0,
    }
    reasons = [
        f"{key}={state.get(key)!r} expected {expected!r}"
        for key, expected in required.items() if state.get(key) != expected
    ]
    if (state.get("homeSuggestionsPopupShowing") is True
            and state.get("homeSuggestionsPopupFocusable") is not False):
        reasons.append(
            "suggestion popup can steal Enter: "
            f"showing={state.get('homeSuggestionsPopupShowing')!r} "
            f"focusable={state.get('homeSuggestionsPopupFocusable')!r}"
        )
    return reasons


def native_omnibox_rejection_reasons(state: dict[str, Any], *, expected_activity: str,
                                     expected_private_mode: bool, expected_tab_id: str,
                                     expected_length: int) -> list[str]:
    required = {
        "activity": expected_activity, "privateMode": expected_private_mode,
        "activityForeground": True, "tabId": expected_tab_id, "pageKind": "website",
        "windowHasFocus": True, "inputFocused": True, "addressInputShown": True,
        "addressInputEnabled": True, "inputValueExact": True,
        "inputValueLength": expected_length, "modalCount": 0,
    }
    return [
        f"{key}={state.get(key)!r} expected {expected!r}"
        for key, expected in required.items() if state.get(key) != expected
    ]


def run_fixtures() -> int:
    private_home = {
        "activity": "PrivateActivity", "privateMode": True, "activityForeground": True,
        "tabId": "private-tab-1", "pageKind": "home", "windowHasFocus": True,
        "webViewHasFocus": True, "webViewHasWindowFocus": True, "documentHasFocus": True,
        "inputFocused": True, "inputValueExact": True, "inputValueLength": 19,
        "visibilityState": "visible", "modalCount": 0, "homeSuggestionsPopupShowing": False,
        "homeSuggestionsPopupFocusable": False, "imeVisible": False, "imeAcceptingText": True,
    }
    # Hidden IME is valid when Activity, WebView and DOM focus plus exact input
    # content are proven together by the app-owned callback.
    reasons = home_input_rejection_reasons(
        private_home, expected_activity="PrivateActivity", expected_private_mode=True,
        expected_tab_id="private-tab-1", expected_length=19,
    )
    assert not reasons, "imeVisible=false with valid focus/input must pass: " + repr(reasons)

    main_home = dict(private_home, activity="MainActivity", privateMode=False, tabId="main-tab-1")
    assert not home_input_rejection_reasons(
        main_home, expected_activity="MainActivity", expected_private_mode=False,
        expected_tab_id="main-tab-1", expected_length=19,
    ), "MainActivity home search must satisfy the same exact-input contract"

    bad_length = dict(private_home, inputValueLength=0)
    reasons = home_input_rejection_reasons(
        bad_length, expected_activity="PrivateActivity", expected_private_mode=True,
        expected_tab_id="private-tab-1", expected_length=19,
    )
    assert any("inputValueLength=" in item for item in reasons), "DOM exact with mismatched length must fail"

    visible_nonfocusable = dict(
        private_home, homeSuggestionsPopupShowing=True, homeSuggestionsPopupFocusable=False
    )
    assert not home_input_rejection_reasons(
        visible_nonfocusable, expected_activity="PrivateActivity", expected_private_mode=True,
        expected_tab_id="private-tab-1", expected_length=19,
    ), "non-focusable Google Suggest popup must not steal input focus"
    focusable_popup = dict(visible_nonfocusable, homeSuggestionsPopupFocusable=True)
    assert any("suggestion popup can steal Enter" in item for item in home_input_rejection_reasons(
        focusable_popup, expected_activity="PrivateActivity", expected_private_mode=True,
        expected_tab_id="private-tab-1", expected_length=19,
    )), "focusable Suggest popup must fail"

    lost_focus = dict(private_home, webViewHasWindowFocus=False, inputFocused=False)
    reasons = home_input_rejection_reasons(
        lost_focus, expected_activity="PrivateActivity", expected_private_mode=True,
        expected_tab_id="private-tab-1", expected_length=19,
    )
    assert any("webViewHasWindowFocus=" in item for item in reasons)
    assert any("inputFocused=" in item for item in reasons)

    normal_omnibox = {
        "activity": "MainActivity", "privateMode": False, "activityForeground": True,
        "tabId": "main-tab-website", "pageKind": "website", "windowHasFocus": True,
        "inputFocused": True, "addressInputShown": True, "addressInputEnabled": True,
        "inputValueExact": True, "inputValueLength": 19, "modalCount": 0,
        "imeVisible": False, "imeAcceptingText": True,
    }
    assert not native_omnibox_rejection_reasons(
        normal_omnibox, expected_activity="MainActivity", expected_private_mode=False,
        expected_tab_id="main-tab-website", expected_length=19,
    ), "hidden IME must not invalidate a correct native omnibox input"

    print(
        "PASS: hidden IME with valid home/omnibox input; MainActivity/PrivateActivity; "
        "exact/value-length mismatch; focus loss; Google Suggest focusability"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(run_fixtures())
