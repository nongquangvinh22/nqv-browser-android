#!/usr/bin/env python3
"""Shared fail-closed preflight for navigation cache revision advancement.

Both Android CI and Emulator UI workflows call this file. Keep revision-advance
semantics here rather than duplicating slightly different inline validators.
"""
from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def read(relative: str) -> str:
    path = ROOT / relative
    if not path.is_file():
        raise SystemExit(f"Navigation revision-advance preflight input is missing: {relative}")
    return path.read_text(encoding="utf-8")


def require(label: str, content: str, markers: tuple[str, ...]) -> None:
    missing = [marker for marker in markers if marker not in content]
    if missing:
        raise SystemExit(f"{label} contract is incomplete: {missing!r}")


def require_order(label: str, content: str, markers: tuple[str, ...]) -> None:
    positions = [content.find(marker) for marker in markers]
    if any(position < 0 for position in positions) or positions != sorted(positions):
        raise SystemExit(f"{label} contract is out of order: {list(zip(markers, positions))!r}")


def main() -> int:
    activity = read("app/src/main/java/vn/nongquangvinh/nqvbrowser/MainActivity.kt")
    publisher = read("app/src/main/java/vn/nongquangvinh/nqvbrowser/NavigationSnapshotRevisionPublisher.kt")
    advance = read("app/src/main/java/vn/nongquangvinh/nqvbrowser/NavigationSnapshotRevisionAdvanceContract.kt")
    owner_rebase = read("app/src/main/java/vn/nongquangvinh/nqvbrowser/NavigationSnapshotCacheOwnerRebaseContract.kt")
    publisher_test = read("app/src/test/java/vn/nongquangvinh/nqvbrowser/NavigationSnapshotRevisionPublisherTest.kt")
    advance_test = read("app/src/test/java/vn/nongquangvinh/nqvbrowser/NavigationSnapshotRevisionAdvanceContractTest.kt")

    publish_start = activity.find("private fun publishCachedNavigationSnapshot(")
    confirm_start = activity.find("confirm = { candidate, attempt ->", publish_start)
    confirm_end = activity.find(
        "discardStale = { revisionBefore, revisionAfter, reason ->", confirm_start
    )
    if publish_start < 0 or confirm_start <= publish_start or confirm_end <= confirm_start:
        raise SystemExit("Live navigation publisher confirmation boundaries are missing")
    confirm = activity[confirm_start:confirm_end]

    require(
        "Live publisher revision confirmation",
        confirm,
        (
            "synchronized(navigationAcceptanceSnapshotCacheLock)",
            "val revisionAfter = navigationAcceptanceSnapshotCacheRevision",
            "val candidateSnapshot = runCatching {",
            "val liveCacheText = navigationAcceptanceSnapshotCache",
            "val liveCacheSnapshot = runCatching {",
            "NavigationSnapshotRevisionAdvanceContract.evaluate(",
            "captured = candidateSnapshot?.let { cacheVersion(it, candidate.revision) }",
            "current = liveCacheSnapshot?.let { cacheVersion(it, revisionAfter) }",
            "expectedCacheRequestId = NAVIGATION_SNAPSHOT_CACHE_REQUEST_ID",
            "cacheTextMatchesCandidate = liveCacheText == candidate.value",
            "if (!revisionDecision.allowed) {",
            "revisionDecision.ownerChanged",
            "ConfirmationState.OWNER_CHANGED",
            "ConfirmationState.SNAPSHOT_INVALID",
            "if (revisionDecision.revisionAdvanced) {",
            "SNAPSHOT_CACHE_REVISION_COALESCED|requestId=",
            "val latest = candidateSnapshot",
            'latest.optLong("snapshotCacheRevision", -1L) == candidate.revision',
            "val payloadStillValid =",
            "acceptanceSnapshotFocusOwnerFailures(latest).isEmpty()",
            "acceptanceSnapshotFocusOwnerChanged(latest, currentOwner).isEmpty()",
            "writeAndReadOwnerRebase(normalizedOwner)",
            "ConfirmationState.STABLE",
        ),
    )
    require_order(
        "Live publisher validation",
        confirm,
        (
            "val revisionAfter = navigationAcceptanceSnapshotCacheRevision",
            "NavigationSnapshotRevisionAdvanceContract.evaluate(",
            "if (!revisionDecision.allowed) {",
            "if (revisionDecision.revisionAdvanced) {",
            "val latest = candidateSnapshot",
            "val payloadStillValid =",
            "ConfirmationState.STABLE",
        ),
    )
    if "ConfirmationState.REVISION_CHANGED" in confirm or "discardStale(" in confirm:
        raise SystemExit("Same-owner cache revision advancement still enters stale-revision discard/retry")

    require(
        "Revision-advance decision",
        advance,
        (
            "expectedCacheRequestId.isBlank()",
            "capturedCache.requestId != expectedCacheRequestId",
            "currentCache.requestId != expectedCacheRequestId",
            "!capturedCache.ready || !currentCache.ready",
            "capturedCache.payloadRevision != capturedCache.revision",
            "currentCache.payloadRevision != currentCache.revision",
            "currentCache.revision < capturedCache.revision",
            "currentCache.revision == capturedCache.revision && !cacheTextMatchesCandidate",
            "capturedCache.privateMode != currentCache.privateMode",
            "capturedCache.owner.uiStateRevision != currentCache.owner.uiStateRevision",
            "capturedCache.owner.uiStateRevision != liveOwner.uiStateRevision",
            "if (!capturedOwnerDecision.allowed)",
            "if (!currentOwnerDecision.allowed)",
            "capturedOwnerDecision.normalizedOwner != currentOwnerDecision.normalizedOwner",
            "same-owner-cache-revision-advanced",
        ),
    )
    if advance.count("NavigationSnapshotCacheOwnerRebaseContract.evaluate(") != 2:
        raise SystemExit("Both captured and current cache generations must be checked against the live owner")

    require(
        "Owner rebase fail-closed policy",
        owner_rebase,
        (
            "cache-request-id-stale",
            "cache-revision-invalid",
            "cache-stale",
            "activity-identity-changed",
            "process-identity-changed",
            "activity-lifecycle-changed",
            "active-tab-identity-changed",
            "webview-instance-changed",
            "page-identity-changed",
            "focus-modal-ime-state-changed",
            "ui-state-revision-regressed",
            "owner-state-sequence-regressed",
            "val normalized = cachedOwner.copy(",
        ),
    )

    require(
        "Navigation revision counters are consistently Long",
        advance,
        (
            "val revision: Long,",
            "val payloadRevision: Long,",
        ),
    )
    require(
        "Navigation publisher revision counters are consistently Long",
        publisher,
        (
            "val revision: Long,",
            "data class Confirmation(val state: ConfirmationState, val observedRevision: Long)",
            "val revisionBefore: Long?",
            "val revisionAfter: Long?",
            "revisionBefore: Long, revisionAfter: Long",
        ),
    )
    require(
        "Activity cache revision storage and JSON parsing stay Long",
        activity,
        (
            "@Volatile private var navigationAcceptanceSnapshotCacheRevision = 0L",
            'optLong("snapshotCacheRevision",',
            '.put("snapshotCacheRevision", candidate.revision)',
        ),
    )
    require(
        "WebView instance identity stays Int and distinct from Long revisions",
        owner_rebase + advance_test,
        (
            "val webViewInstanceId: Int,",
            "webViewInstanceId: Int = 44821,",
            "owner(webViewInstanceId = 991, ownerStateSequence = 71L)",
        ),
    )
    if "owner(webViewInstanceId = 991L" in advance_test:
        raise SystemExit("WebView identity fixture must use Int; do not suffix it as a Long revision")

    require(
        "Immutable snapshot publisher",
        publisher,
        (
            "maxAttempts in 1..4",
            "ConfirmationState.STABLE",
            "ConfirmationState.REVISION_CHANGED",
            "ConfirmationState.OWNER_CHANGED",
            "ConfirmationState.SNAPSHOT_INVALID",
            "atomic-file-write-failed",
            "cache-revision-unstable",
            "discardStale(candidate.revision, confirmation.observedRevision",
        ),
    )
    require(
        "Bounded publisher regression fixtures",
        publisher_test,
        (
            "fun continuouslyChangingRevisionFailsClosedAfterBoundedAttempts()",
            "assertEquals(3, result.attempts)",
            "assertEquals(3, writes)",
            "assertEquals(3, discards)",
            'assertEquals("cache-revision-unstable", result.reason)',
            "fun ownerOrFocusMismatchIsNeverPublished()",
        ),
    )
    require(
        "Exact rev9-to-rev10 and fail-closed fixtures",
        advance_test,
        (
            "fun exactRevisionNineToTenSameOwnerIsCoalesced()",
            "fun exactRevisionNineToTenSameOwnerPublishesInFirstBoundedAttemptWithoutDiscarding()",
            'val publicationRequestId = "2209761072-a1"',
            "val capturedCache = cache(9L)",
            "val currentCache = cache(",
            "10L,",
            "maxAttempts = 3",
            "assertEquals(9L, result.revisionBefore)",
            "assertEquals(10L, result.revisionAfter)",
            "assertEquals(1, result.attempts)",
            "assertEquals(1, writes)",
            "assertEquals(1, confirmations)",
            "assertEquals(0, discards)",
            "assertEquals(publicationRequestId, result.snapshot?.value)",
            "fun activityProcessTabPageAndUiMutationsRemainFailClosed()",
            "fun focusModalImeAndProfileChangesRemainFailClosed()",
            "fun staleUnreadyWrongNonceAndRevisionRegressionRemainFailClosed()",
        ),
    )

    print(
        "PASS: shared navigation revision-advance contract; exact rev9->10 coalesces once, "
        "immutable candidate remains published, owner/tab/page/focus/modal/IME/stale/nonce "
        "mutations fail closed, and bounded publisher retries remain strict."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
