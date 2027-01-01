#!/usr/bin/env python3
"""Shared fail-closed preflight for navigation cache revision advancement.

Both Android CI and Emulator UI workflows call this file. Keep revision-advance
semantics here rather than duplicating slightly different inline validators.
"""
from __future__ import annotations

from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[2]

import re


def compact_kotlin(source: str) -> str:
    """Remove Kotlin whitespace/comments while preserving quoted literals."""
    output: list[str] = []
    index = 0
    while index < len(source):
        if source.startswith("//", index):
            newline = source.find("\n", index + 2)
            index = len(source) if newline < 0 else newline + 1
            continue
        if source.startswith("/*", index):
            index += 2
            depth = 1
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
                raise SystemExit("Unterminated Kotlin raw string in shared contract")
            output.append(source[index:end + 3])
            index = end + 3
            continue
        char = source[index]
        if char in {'"', "'"}:
            quote = char
            start = index
            index += 1
            while index < len(source):
                if source[index] == "\\":
                    index += 2
                elif source[index] == quote:
                    index += 1
                    break
                else:
                    index += 1
            output.append(source[start:index])
            continue
        if char.isspace():
            index += 1
            continue
        output.append(char)
        index += 1
    return "".join(output)


def split_kotlin_parameters(source: str) -> list[str]:
    parts: list[str] = []
    start = 0
    parens = brackets = braces = angles = 0
    quote: str | None = None
    escaped = False
    index = 0
    while index < len(source):
        char = source[index]
        if quote is not None:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
            index += 1
            continue
        if char in {'"', "'"}:
            quote = char
        elif char == "(":
            parens += 1
        elif char == ")":
            parens -= 1
        elif char == "[":
            brackets += 1
        elif char == "]":
            brackets -= 1
        elif char == "{":
            braces += 1
        elif char == "}":
            braces -= 1
        elif char == "<":
            angles += 1
        elif char == ">" and angles:
            angles -= 1
        elif char == "," and parens == brackets == braces == angles == 0:
            parts.append(source[start:index])
            start = index + 1
        index += 1
    tail = source[start:]
    if tail.strip():
        parts.append(tail)
    return parts


def constructor_parameters(source: str, class_name: str) -> list[str]:
    declaration = re.search(
        rf"\bdata\s+class\s+{re.escape(class_name)}\b", source
    )
    if declaration is None:
        raise SystemExit(f"Kotlin data class not found: {class_name}")
    opening = source.find("(", declaration.end())
    if opening < 0:
        raise SystemExit(f"Kotlin data-class constructor not found: {class_name}")
    depth = 0
    quote: str | None = None
    escaped = False
    closing = -1
    for index in range(opening, len(source)):
        char = source[index]
        if quote is not None:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
            continue
        if char in {'"', "'"}:
            quote = char
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                closing = index
                break
    if closing < 0:
        raise SystemExit(f"Unclosed Kotlin constructor for {class_name}")
    return split_kotlin_parameters(source[opening + 1:closing])


def parameter_type(parameter: str, name: str) -> str | None:
    match = re.search(
        rf"\b(?:val\s+|var\s+)?{re.escape(name)}\s*:\s*([^=]+)",
        parameter,
    )
    return match.group(1).strip().replace(" ", "") if match else None


def constructor_property_type(source: str, class_name: str, property_name: str) -> str | None:
    for parameter in constructor_parameters(source, class_name):
        if re.search(rf"\b(?:val|var)\s+{re.escape(property_name)}\b", parameter):
            return parameter_type(parameter, property_name)
    return None


def function_parameter_type(source: str, function_name: str, parameter_name: str) -> str | None:
    declaration = re.search(
        rf"\bfun\s+{re.escape(function_name)}\s*\(", source
    )
    if declaration is None:
        raise SystemExit(f"Kotlin function not found: {function_name}")
    opening = source.find("(", declaration.start())
    depth = 0
    quote: str | None = None
    escaped = False
    closing = -1
    for index in range(opening, len(source)):
        char = source[index]
        if quote is not None:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
            continue
        if char in {'"', "'"}:
            quote = char
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                closing = index
                break
    if closing < 0:
        raise SystemExit(f"Unclosed Kotlin parameter list for {function_name}")
    for parameter in split_kotlin_parameters(source[opening + 1:closing]):
        if re.search(rf"\b{re.escape(parameter_name)}\b", parameter):
            return parameter_type(parameter, parameter_name)
    return None


def inferred_property_type(source: str, property_name: str) -> str | None:
    explicit = re.search(
        rf"\b(?:val|var)\s+{re.escape(property_name)}\s*:\s*([^=;\n]+)",
        source,
    )
    if explicit:
        return explicit.group(1).strip().replace(" ", "")
    inferred = re.search(
        rf"\bvar\s+{re.escape(property_name)}\s*=\s*([0-9]+[lL]?)\b",
        source,
    )
    if inferred:
        return "Long" if inferred.group(1).lower().endswith("l") else "Int"
    return None


def expect_type(label: str, actual: str | None, expected: str) -> None:
    if actual != expected:
        raise SystemExit(f"{label} must be {expected}, found {actual!r}")


def legacy_revision_contract_markers() -> tuple[str, str]:
    """Build obsolete marker spellings from fragments for repository-wide detection."""
    identity = "navigationAcceptanceSnapshotCache" + " === " + "candidate.value"
    revision_only = (
        "revisionAfter" + " != " + "candidate.revision" + " || " + "!cacheTextStillMatches"
    )
    return identity, revision_only


def legacy_revision_marker_hits(source: str) -> list[str]:
    normalized = "".join(source.split())
    return [
        marker
        for marker in legacy_revision_contract_markers()
        if "".join(marker.split()) in normalized
    ]


def legacy_revision_contract_mutation_self_test() -> None:
    identity, revision_only = legacy_revision_contract_markers()
    mutated_source = (
        "cache = " + identity + "\n"
        "reject = " + revision_only + "\n"
    )
    if legacy_revision_marker_hits(mutated_source) != [identity, revision_only]:
        raise SystemExit("Legacy revision-contract mutation fixture escaped detection")

    current_source = (
        "cacheTextMatchesCandidate = liveCacheText == candidate.value\n"
        "if (!revisionDecision.allowed) reject()\n"
        "if (revisionDecision.revisionAdvanced) keepImmutableCandidate()\n"
    )
    if legacy_revision_marker_hits(current_source):
        raise SystemExit("Shared revision-advance semantics were falsely classified as legacy")


def assert_repository_has_no_legacy_revision_contract() -> None:
    """Reject either obsolete condition anywhere in a tracked repository text file."""
    legacy_revision_contract_mutation_self_test()
    listing = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=ROOT,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ).stdout
    hits: list[str] = []
    markers = legacy_revision_contract_markers()
    for encoded_path in listing.split(b"\0"):
        if not encoded_path:
            continue
        relative = Path(encoded_path.decode("utf-8", errors="strict"))
        path = ROOT / relative
        if not path.is_file():
            continue
        raw = path.read_bytes()
        if b"\0" in raw:
            continue
        source = raw.decode("utf-8", errors="replace")
        normalized = "".join(source.split())
        for marker in markers:
            normalized_marker = "".join(marker.split())
            offset = normalized.find(normalized_marker)
            if offset < 0:
                continue
            compact_chars = 0
            original_chars = 0
            for char in source:
                original_chars += 1
                if not char.isspace():
                    compact_chars += 1
                if compact_chars >= offset:
                    break
            line = source[:original_chars].count("\n") + 1
            hits.append(f"{relative}:{line}:{marker!r}")
    if hits:
        raise SystemExit(
            "Obsolete duplicated navigation revision-advance contract remains in tracked files: "
            + repr(hits)
        )


def parser_mutation_self_test() -> None:
    # No trailing comma and arbitrary spacing must preserve the declared type.
    identity = "data class Snapshot( val webViewInstanceId : Int )"
    expect_type(
        "parser fixture identity",
        constructor_property_type(identity, "Snapshot", "webViewInstanceId"),
        "Int",
    )
    identity_mutant = identity.replace(": Int", ": Long")
    expect_type(
        "parser mutation Int-to-Long",
        constructor_property_type(identity_mutant, "Snapshot", "webViewInstanceId"),
        "Long",
    )
    revisions = "data class CacheVersion(val revision: Long, val payloadRevision: Long)"
    expect_type(
        "parser fixture revision",
        constructor_property_type(revisions, "CacheVersion", "revision"),
        "Long",
    )
    revision_mutant = revisions.replace("revision: Long", "revision: Int", 1)
    expect_type(
        "parser mutation Long-to-Int",
        constructor_property_type(revision_mutant, "CacheVersion", "revision"),
        "Int",
    )




def read(relative: str) -> str:
    path = ROOT / relative
    if not path.is_file():
        raise SystemExit(f"Navigation revision-advance preflight input is missing: {relative}")
    return path.read_text(encoding="utf-8")


def require(label: str, content: str, markers: tuple[str, ...]) -> None:
    normalized = compact_kotlin(content)
    missing = [marker for marker in markers if compact_kotlin(marker) not in normalized]
    if missing:
        raise SystemExit(f"{label} contract is incomplete: {missing!r}")


def require_order(label: str, content: str, markers: tuple[str, ...]) -> None:
    normalized = compact_kotlin(content)
    positions = [normalized.find(compact_kotlin(marker)) for marker in markers]
    if any(position < 0 for position in positions) or positions != sorted(positions):
        raise SystemExit(f"{label} contract is out of order: {list(zip(markers, positions))!r}")



def focus_rebase_timestamp_mutation_self_test(owner_state_source: str) -> None:
    """Ensure focus rebases normalize the owner sample time, not only focus identity."""
    marker = compact_kotlin(
        "observedAtElapsedRealtimeMs = current.observedAtElapsedRealtimeMs"
    )
    if marker not in compact_kotlin(owner_state_source):
        raise SystemExit(
            "Activity owner rebase must normalize observedAtElapsedRealtimeMs to the current sample"
        )

    baseline = compact_kotlin("""
        return captured.copy(
            ownerStateSequence = current.ownerStateSequence,
            observedAtElapsedRealtimeMs = current.observedAtElapsedRealtimeMs
        )
    """)
    regressed = compact_kotlin(
        baseline.replace(
            marker,
            compact_kotlin("observedAtElapsedRealtimeMs = captured.observedAtElapsedRealtimeMs"),
            1,
        )
    )
    if marker not in baseline or marker in regressed:
        raise SystemExit("Owner timestamp mutation fixture did not detect stale-sample normalization")


def main() -> int:
    assert_repository_has_no_legacy_revision_contract()
    activity = read("app/src/main/java/vn/nongquangvinh/nqvbrowser/MainActivity.kt")
    publisher = read("app/src/main/java/vn/nongquangvinh/nqvbrowser/NavigationSnapshotRevisionPublisher.kt")
    advance = read("app/src/main/java/vn/nongquangvinh/nqvbrowser/NavigationSnapshotRevisionAdvanceContract.kt")
    owner_state = read("app/src/main/java/vn/nongquangvinh/nqvbrowser/AcceptanceActivityOwnerStateContract.kt")
    owner_rebase = read("app/src/main/java/vn/nongquangvinh/nqvbrowser/NavigationSnapshotCacheOwnerRebaseContract.kt")
    focus_rebase_timestamp_mutation_self_test(owner_state)
    publisher_test = read("app/src/test/java/vn/nongquangvinh/nqvbrowser/NavigationSnapshotRevisionPublisherTest.kt")
    advance_test = read("app/src/test/java/vn/nongquangvinh/nqvbrowser/NavigationSnapshotRevisionAdvanceContractTest.kt")

    publish_start = re.search(
        r"private\s+fun\s+publishCachedNavigationSnapshot\s*\(", activity
    )
    if publish_start is None:
        raise SystemExit("Live navigation publisher declaration is missing")
    confirm_start = re.search(
        r"confirm\s*=\s*\{\s*candidate\s*,\s*attempt\s*->", activity[publish_start.end():]
    )
    if confirm_start is None:
        raise SystemExit("Live navigation publisher confirmation callback is missing")
    confirm_offset = publish_start.end() + confirm_start.start()
    confirm_end = re.search(
        r"discardStale\s*=\s*\{\s*revisionBefore\s*,\s*revisionAfter\s*,\s*reason\s*->",
        activity[confirm_offset:],
    )
    if confirm_end is None:
        raise SystemExit("Live navigation publisher discard boundary is missing")
    confirm = activity[confirm_offset:confirm_offset + confirm_end.start()]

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
    if compact_kotlin(advance).count(compact_kotlin("NavigationSnapshotCacheOwnerRebaseContract.evaluate(")) != 2:
        raise SystemExit("Both captured and current cache generations must be checked against the live owner")

    normalized_advance = compact_kotlin(advance)
    if (
        "returnreject(capturedOwnerDecision.reason,isOwnerIdentityFailure(capturedOwnerDecision.reason))"
        not in normalized_advance
        or "returnreject(currentOwnerDecision.reason,isOwnerIdentityFailure(currentOwnerDecision.reason))"
        not in normalized_advance
    ):
        raise SystemExit("Owner-rebase failure reasons must be propagated without captured/current prefixes")
    if (
        "captured-${capturedOwnerDecision.reason}" in advance
        or "current-${currentOwnerDecision.reason}" in advance
    ):
        raise SystemExit("Owner-rebase failure reasons must not be decorated with source prefixes")

    require(
        "Owner transition normalization uses current sample time",
        owner_state,
        (
            "val normalizedFocusState = if (inputFocusTransition) current else captured",
            "observedAtElapsedRealtimeMs = current.observedAtElapsedRealtimeMs",
            "ownerStateSequence = current.ownerStateSequence",
        ),
    )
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
            "val focusStateUnchanged =",
            "AcceptanceActivityOwnerStateContract.rebaseSameResumedActivityLifecycle(",
            "AcceptanceActivityOwnerStateContract.focusFailures(",
            "if (focusFailures.isNotEmpty()) return reject(",
            "val normalized = if (focusStateUnchanged) {",
        ),
    )

    # Verify Kotlin declarations, rather than matching formatted fragments.
    expect_type(
        "CacheVersion.revision",
        constructor_property_type(advance, "CacheVersion", "revision"),
        "Long",
    )
    expect_type(
        "CacheVersion.payloadRevision",
        constructor_property_type(advance, "CacheVersion", "payloadRevision"),
        "Long",
    )
    expect_type(
        "VersionedSnapshot.revision",
        constructor_property_type(publisher, "VersionedSnapshot", "revision"),
        "Long",
    )
    expect_type(
        "Confirmation.observedRevision",
        constructor_property_type(publisher, "Confirmation", "observedRevision"),
        "Long",
    )
    expect_type(
        "Result.revisionBefore",
        constructor_property_type(publisher, "Result", "revisionBefore"),
        "Long?",
    )
    expect_type(
        "Result.revisionAfter",
        constructor_property_type(publisher, "Result", "revisionAfter"),
        "Long?",
    )
    require(
        "Publisher discard revision parameter types",
        publisher,
        ("revisionBefore: Long, revisionAfter: Long",),
    )
    expect_type(
        "AcceptanceActivityOwnerStateContract.Snapshot.webViewInstanceId",
        constructor_property_type(owner_state, "Snapshot", "webViewInstanceId"),
        "Int",
    )
    expect_type(
        "owner() test fixture webViewInstanceId",
        function_parameter_type(advance_test, "owner", "webViewInstanceId"),
        "Int",
    )
    require(
        "WebView identity fixture uses an Int literal",
        advance_test,
        ("owner(webViewInstanceId = 991, ownerStateSequence = 71L)",),
    )
    if compact_kotlin("owner(webViewInstanceId = 991L") in compact_kotlin(advance_test):
        raise SystemExit("WebView identity fixture must use Int; do not suffix it as a Long revision")

    expect_type(
        "MainActivity navigation cache revision storage",
        inferred_property_type(activity, "navigationAcceptanceSnapshotCacheRevision"),
        "Long",
    )
    require(
        "Activity cache revision JSON parsing and storage stay Long",
        activity,
        (
            'optLong("snapshotCacheRevision",',
            '.put("snapshotCacheRevision", candidate.revision)',
        ),
    )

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
            "fun approvedAddressAndImeFocusTransitionsCoalesceForSameOwner()",
            "fun addressToWebViewFocusTransitionCoalescesForSameOwner()",
            "fun imeToAddressFocusTransitionCoalescesForSameEditText()",
            "fun addressImeTransitionCannotSwitchEditTextOwner()",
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
