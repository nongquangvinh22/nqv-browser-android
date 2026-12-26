#!/usr/bin/env python3
"""Device-free guard and fixtures for the cold-start navigation cache contract."""
from __future__ import annotations

from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
MAIN_ACTIVITY = ROOT / "app/src/main/java/vn/nongquangvinh/nqvbrowser/MainActivity.kt"
FRESHNESS_POLICY = ROOT / "app/src/main/java/vn/nongquangvinh/nqvbrowser/NavigationSnapshotFreshnessContract.kt"
FRESHNESS_TEST = ROOT / "app/src/test/java/vn/nongquangvinh/nqvbrowser/NavigationSnapshotFreshnessContractTest.kt"


def fail(message: str) -> None:
    raise SystemExit("NAVIGATION CACHE PREFLIGHT FAIL: " + message)


def cache_candidate_is_usable(
    snapshot: dict[str, Any],
    *,
    current_ui_revision: int,
    current_cache_revision: int,
    activity_instance_id: int,
    process_id: int,
) -> bool:
    ui_revision = snapshot.get("uiStateRevision", -1)
    cache_revision = snapshot.get("snapshotCacheRevision", -1)
    return (
        snapshot.get("ready") is True
        and type(ui_revision) is int
        and ui_revision > 0
        and ui_revision == current_ui_revision
        and type(cache_revision) is int
        and cache_revision > 0
        and cache_revision == current_cache_revision
        and snapshot.get("activityInstanceId") == activity_instance_id
        and snapshot.get("processId") == process_id
        and snapshot.get("activityResumed") is True
        and snapshot.get("activityForeground") is True
    )


def run() -> None:
    for path in (MAIN_ACTIVITY, FRESHNESS_POLICY, FRESHNESS_TEST):
        if not path.is_file():
            fail("required source or unit-test file is missing: " + str(path.relative_to(ROOT)))

    source = MAIN_ACTIVITY.read_text(encoding="utf-8")
    method_start = source.find("private fun publishCachedNavigationSnapshot(")
    if method_start < 0:
        fail("publishCachedNavigationSnapshot() boundary is missing")
    usable_start = source.find("isUsable = { candidate ->", method_start)
    write_start = source.find("write = { candidate, attempt ->", usable_start + 1)
    if usable_start < 0 or write_start < 0 or write_start <= usable_start:
        fail("cache isUsable validation block is missing or out of order")
    validation = source[usable_start:write_start]
    required = (
        'parsed.optLong("snapshotCacheRevision", -1L) == candidate.revision',
        'parsed.optLong("uiStateRevision", -1L) > 0L',
        'parsed.optLong("uiStateRevision", -1L) == navigationAcceptanceUiStateRevision',
        'parsed.optBoolean("activityResumed", false)',
        'parsed.optBoolean("activityForeground", false)',
        "acceptanceSnapshotOwnerFailures(parsed, activity, currentOwnerState).isEmpty()",
        "acceptanceSnapshotFocusOwnerFailures(parsed).isEmpty()",
        "acceptanceSnapshotFocusOwnerChanged(parsed, currentOwnerState).isEmpty()",
    )
    missing = [token for token in required if token not in validation]
    if missing:
        fail("app cache validation is missing required invariants: " + repr(missing))

    policy = FRESHNESS_POLICY.read_text(encoding="utf-8")
    unit_tests = FRESHNESS_TEST.read_text(encoding="utf-8")
    if "uiStateRevision != expectedUiStateRevision" not in policy:
        fail("freshness policy no longer rejects a changed UI generation")
    if "changedUiRevisionInvalidatesOtherwiseYoungCache" not in unit_tests:
        fail("adjacent freshness regression test is missing")

    current = {
        "ready": True,
        "uiStateRevision": 42,
        "snapshotCacheRevision": 81,
        "activityInstanceId": 7001,
        "processId": 4502,
        "activityResumed": True,
        "activityForeground": True,
    }
    common = {
        "current_ui_revision": 42,
        "current_cache_revision": 81,
        "activity_instance_id": 7001,
        "process_id": 4502,
    }
    fixtures = (
        ("fresh matching cold-start cache", current, True),
        ("stale UI generation", {**current, "uiStateRevision": 41}, False),
        ("missing UI generation", {k: v for k, v in current.items() if k != "uiStateRevision"}, False),
        ("zero UI generation", {**current, "uiStateRevision": 0}, False),
        ("wrong cache generation", {**current, "snapshotCacheRevision": 80}, False),
        ("wrong Activity instance", {**current, "activityInstanceId": 7002}, False),
        ("background Activity", {**current, "activityForeground": False}, False),
    )
    for label, snapshot, expected in fixtures:
        actual = cache_candidate_is_usable(snapshot, **common)
        if actual is not expected:
            fail(f"fixture {label!r}: expected {expected}, received {actual}")

    print(
        "[navigation-cache-preflight] PASS app isUsable binds positive uiStateRevision "
        "to the live UI generation; cold-start fixtures reject stale/missing/zero UI "
        "revision, wrong cache/Activity owner, and background Activity; freshness "
        "policy/unit regression remains present"
    )


if __name__ == "__main__":
    run()
