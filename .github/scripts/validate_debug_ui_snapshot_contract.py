#!/usr/bin/env python3
"""Validate Debug UI snapshot, navigation dispatch/receipt/progress and owner contracts."""
from __future__ import annotations

from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parents[2]
MAIN_RECEIVER = Path("app/src/debug/java/vn/nongquangvinh/nqvbrowser/NavigationAcceptanceTestReceiver.kt")
PRIVATE_RECEIVER = Path("app/src/debug/java/vn/nongquangvinh/nqvbrowser/PrivateNavigationAcceptanceTestReceiver.kt")
MAIN_ACTIVITY = Path("app/src/main/java/vn/nongquangvinh/nqvbrowser/MainActivity.kt")
TERMINAL_CONTRACT = Path("app/src/main/java/vn/nongquangvinh/nqvbrowser/NavigationSnapshotTerminalPublicationContract.kt")


def _fail(message: str) -> None:
    raise SystemExit("DEBUG UI SNAPSHOT CONTRACT FAILED: " + message)


def _read(root: Path, relative: Path) -> str:
    try:
        return (root / relative).read_text(encoding="utf-8")
    except OSError as error:
        _fail("cannot read " + str(relative) + ": " + str(error))


def _slice(source: str, start: str, end: str, label: str) -> str:
    count = source.count(start)
    if count != 1:
        _fail(label + " start anchor must occur exactly once; found=" + str(count))
    begin = source.index(start)
    finish = source.find(end, begin + len(start))
    if finish < 0:
        _fail(label + " end anchor is missing after its unique start anchor")
    return source[begin:finish]

def _slice_unique(source: str, start: str, end: str, label: str) -> str:
    start_count = source.count(start)
    end_count = source.count(end)
    if start_count != 1:
        _fail(label + " start anchor must occur exactly once; found=" + str(start_count))
    if end_count != 1:
        _fail(label + " end anchor must occur exactly once; found=" + str(end_count))
    begin = source.index(start)
    finish = source.index(end, begin + len(start))
    if finish <= begin:
        _fail(label + " end anchor must follow its unique start anchor")
    return source[begin:finish]


def _missing(block: str, tokens: Iterable[str]) -> list[str]:
    return [token for token in tokens if token not in block]


def _receiver_parts(source: str, label: str) -> dict[str, str]:
    return {
        "onReceive": _slice(
            source,
            "    override fun onReceive(context: Context, intent: Intent) {",
            "    /**",
            label + " onReceive",
        ),
        "ingress": _slice(
            source,
            "    private fun beginDispatch(context: Context, requestId: String, kind: String, action: String): Boolean {",
            "    private fun publishDispatchReceipt(",
            label + " beginDispatch",
        ),
        "receipt": _slice(
            source,
            "    private fun publishDispatchReceipt(",
            "    companion object {",
            label + " publishDispatchReceipt",
        ),
    }


def _receiver_issues(source: str, label: str) -> list[str]:
    parts = _receiver_parts(source, label)
    on_receive, ingress, receipt = parts["onReceive"], parts["ingress"], parts["receipt"]
    issues: list[str] = []

    def require(block: str, tokens: Iterable[str], code: str) -> None:
        if _missing(block, tokens):
            issues.append(code)

    require(
        on_receive,
        (
            "ApplicationInfo.FLAG_DEBUGGABLE",
            "val requestId = intent.getStringExtra(EXTRA_REQUEST_ID).orEmpty()",
            "if (requestId.isBlank() || requestId.length > 80 ||",
            "requestId.any { !it.isLetterOrDigit() && it != '-' && it != '_' }",
            'if (!beginDispatch(context, requestId, "navigation", intent.action.orEmpty())) return',
            'if (!beginDispatch(context, requestId, "ui-tree", intent.action.orEmpty())) return',
            "MainActivity.requestNavigationAcceptanceSnapshot(context, requestId)",
            "MainActivity.requestAcceptanceUiTreeSnapshot(context, requestId)",
            'publishDispatchReceipt(context, requestId, "navigation", outcome)',
            'publishDispatchReceipt(context, requestId, "ui-tree", outcome)',
        ),
        "receiver-request-and-dispatch-validation",
    )
    require(
        ingress,
        (
            '"nqv-$kind-ingress-$requestId.json"',
            '"nqv-$kind-dispatch-$requestId.json"',
            'cachedReceipt.optString("requestId") == requestId',
            'cachedReceipt.optString("kind") == kind',
            '"duplicate-request-incomplete|requestId=$requestId|kind=$kind|"',
            '.put("requestId", requestId)',
            '.put("kind", kind)',
            '.put("state", "receiver-entered")',
            '.put("action", action)',
            '.put("receiverPid", pid)',
            '.put("processInstanceId", NQVBApplication.processInstanceId)',
            '.put("receiverThread", Thread.currentThread().name)',
            '.put("receiverInstanceId", System.identityHashCode(this))',
            '.put("receiverElapsedRealtimeMs", android.os.SystemClock.elapsedRealtime())',
            "android.util.AtomicFile(ingressFile)",
            "atomicFile.finishWrite(output)",
            "atomicFile.failWrite(output)",
        ),
        "ingress-nonce-kind-process-instance-contract",
    )
    require(
        receipt,
        (
            "val outcomeStatus = outcome.substringBefore('|').substringBefore(';')",
            'val queued = outcomeStatus == "queued"',
            'val terminalProofRequired = kind == "navigation" && outcomeStatus == "published"',
            "NavigationSnapshotTerminalPublicationContract.read(",
            "val proofValid = terminalProof?.valid == true",
            'val published = outcomeStatus == "published" && (!terminalProofRequired || proofValid)',
            "val accepted = queued || published",
            'val persistedOutcomeStatus = if (terminalProofRequired && !proofValid) "publish-invalid" else outcomeStatus',
            'val persistedDetail = if (terminalProofRequired && !proofValid) {',
            '.put("terminalProofStatus", when {',
            '.put("terminalProofFailure", terminalProof?.reason.orEmpty())',
            "terminalProof?.takeIf { it.valid }?.receiptFields()?.forEach { (key, value) ->",
            "android.util.AtomicFile(file)",
            "atomicFile.finishWrite(output)",
            "atomicFile.failWrite(output)",
            "setResultCode(if (accepted && receiptError.isBlank()) 100 else 400)",
        ),
        "receipt-terminal-proof-and-atomic-write-contract",
    )
    require(receipt, ('.put("requestId", requestId)',), "receipt-request-id-binding")
    require(receipt, ('.put("kind", kind)',), "receipt-kind-binding")
    require(receipt, ('.put("outcome", persistedOutcomeStatus)',), "receipt-outcome-binding")
    require(receipt, ('.put("detail", persistedDetail)',), "receipt-detail-binding")
    require(receipt, ('.put("processInstanceId", receiverProcessInstanceId)',), "receipt-process-instance-binding")
    require(receipt, ('.put("receiverInstanceId", System.identityHashCode(this))',), "receipt-instance-binding")
    require(
        receipt,
        (
            'val resultDetail = persistedDetail + "|requestId=" + requestId + "|kind=" + kind +',
            '"|receiverProcess=" + processName',
            '"|receiverPid=" + android.os.Process.myPid()',
            '"|processInstanceId=" + NQVBApplication.processInstanceId',
            '"|receiverThread=" + Thread.currentThread().name',
            '"|receiverInstanceId=" + System.identityHashCode(this)',
            "setResultData(",
        ),
        "ordered-result-nonce-and-owner-binding",
    )
    return issues


def _terminal_parts(source: str) -> dict[str, str]:
    return {
        "fields": _slice_unique(
            source,
            "        fun receiptFields(): Map<String, Any> = linkedMapOf(",
            "\n    }\n\n    fun verify(",
            "terminal receipt fields",
        ),
        "verify": _slice(source, "    fun verify(", "    fun read(", "terminal proof verify"),
    }


def _terminal_issues(parts: dict[str, str]) -> list[str]:
    fields, verify = parts["fields"], parts["verify"]
    issues: list[str] = []
    if _missing(
        fields,
        (
            '"snapshotCacheRevision" to snapshotRevision,',
            '"revisionBefore" to revisionBefore,',
            '"revisionAfter" to revisionAfter,',
            '"latestCacheRevision" to revisionAfter,',
            '"publishedRevision" to snapshotRevision,',
        ),
    ):
        issues.append("terminal-revision-binding")
    if _missing(
        fields,
        (
            '"activityLifecycleGeneration" to lifecycleGeneration,',
            '"activityOwnerStateSequence" to ownerStateSequence,',
            '"uiStateRevision" to uiStateRevision,',
        ),
    ):
        issues.append("terminal-owner-binding")
    if _missing(fields, ('"activityInstanceId" to activityInstanceId,',)):
        issues.append("terminal-instance-binding")
    if _missing(
        fields,
        (
            '"processId" to processId,',
            '"processName" to processName,',
            '"processInstanceId" to processInstanceId,',
            '"tabId" to tabId,',
            '"pageKind" to pageKind,',
            '"privateMode" to privateMode,',
        ),
    ):
        issues.append("terminal-process-tab-binding")
    if _missing(
        verify,
        (
            'if (request.outcome.substringBefore(\'|\').substringBefore(\';\') != "published")',
            'if (s.requestId != request.requestId) return reject("snapshot-request-id-mismatch")',
            'if (s.processInstanceId != request.processInstanceId) return reject("snapshot-process-instance-mismatch")',
            'if (s.activityInstanceId <= 0) return reject("snapshot-activity-instance-invalid")',
            'if (s.cacheRevision != revisionBefore) return reject("snapshot-candidate-revision-mismatch")',
            'if (p.requestId != request.requestId) return reject("progress-request-id-mismatch")',
            'if (p.kind != "navigation" || p.state != "published")',
            'if (p.processName != request.processName || p.processId != request.processId ||',
            'if (p.lifecycleGeneration != s.lifecycleGeneration || p.ownerStateSequence != s.ownerStateSequence ||',
        ),
    ):
        issues.append("terminal-snapshot-progress-cross-binding")
    return issues


def _owner_rebase_block(publisher: str) -> tuple[str, str | None]:
    start = "                                fun ownerRebasedPayload(owner: AcceptanceActivityOwnerStateContract.Snapshot): JSONObject {"
    end = "                                fun writeAndReadOwnerRebase("
    start_count = publisher.count(start)
    end_count = publisher.count(end)
    if start_count != 1:
        return "", "owner-rebase-start-anchor"
    if end_count != 1:
        return "", "owner-rebase-end-anchor"
    begin = publisher.index(start)
    finish = publisher.index(end, begin + len(start))
    if finish <= begin:
        return "", "owner-rebase-anchor-order"
    return publisher[begin:finish], ""


def _activity_parts(source: str) -> dict[str, str]:
    progress = _slice(
        source,
        "        private fun writeAcceptanceSnapshotProgress(",
        "        private const val ACCEPTANCE_MAIN_LOOPER_START_TIMEOUT_MS",
        "MainActivity progress writer",
    )
    dispatcher = _slice(
        source,
        "        private fun dispatchAcceptanceSnapshotToMain(",
        "        private fun publishCachedNavigationSnapshot(",
        "MainActivity Main-Looper dispatcher",
    )
    publisher = _slice(
        source,
        "        private fun publishCachedNavigationSnapshot(",
        "        fun requestNavigationAcceptanceSnapshot(",
        "MainActivity immutable-cache publisher",
    )
    owner_rebase, owner_rebase_anchor_issue = _owner_rebase_block(publisher)
    return {
        "progress": progress,
        "dispatcher": dispatcher,
        "publisher": publisher,
        "owner_rebase": owner_rebase,
        "owner_rebase_anchor_issue": owner_rebase_anchor_issue,
    }


def _activity_issues(parts: dict[str, str]) -> list[str]:
    progress = parts["progress"]
    dispatcher = parts["dispatcher"]
    publisher = parts["publisher"]
    owner_rebase = parts["owner_rebase"]
    issues: list[str] = []

    if _missing(
        progress,
        (
            '.put("requestId", requestId)',
            '.put("kind", kind)',
            '.put("state", state)',
            '.put("activityInstanceId", ownerState?.activityInstanceId ?: System.identityHashCode(activity))',
            '.put("activityLifecycleGeneration", ownerState?.lifecycleGeneration ?: 0L)',
            '.put("activityOwnerStateSequence", ownerState?.ownerStateSequence ?: 0L)',
            '.put("uiStateRevision", ownerState?.uiStateRevision ?: -1L)',
            '.put("activeTabId", ownerState?.activeTabId.orEmpty())',
            '.put("pageKind", ownerState?.pageKind.orEmpty())',
            '.put("processId", ownerState?.processId ?: android.os.Process.myPid())',
            '.put("processName", ownerState?.processName ?: processName)',
            '.put("processInstanceId", ownerState?.processInstanceId ?: NQVBApplication.processInstanceId)',
            '.put("writerThread", Thread.currentThread().name)',
            '.put("queuedThread", queuedThread)',
            '.put("startedThread", startedThread)',
            '.put("callbackEvent", callbackEvent)',
            "android.util.AtomicFile(progressFile)",
            "atomicFile.finishWrite(output)",
            "atomicFile.failWrite(output)",
        ),
    ):
        issues.append("progress-request-owner-atomicfile-contract")
    if _missing(
        dispatcher,
        (
            "AcceptanceSnapshotDispatchGate(",
            "dispatchGate.claimStart()",
            "activity.uiHandler.postAtFrontOfQueue(mainTask)",
            'activity, kind, requestId, "queued", queueDetail',
            'callbackEvent = "started"',
            "dispatchGate.cancel()",
        ),
    ):
        issues.append("dispatcher-one-shot-main-looper-contract")
    if _missing(
        publisher,
        (
            "NavigationSnapshotRevisionPublisher.publishStable(",
            "NavigationSnapshotCacheOwnerRebaseContract.evaluate(",
            "NavigationSnapshotRevisionAdvanceContract.evaluate(",
            'parsed.optLong("snapshotCacheRevision", -1L) == candidate.revision',
            "SNAPSHOT_OWNER_CONFIRM_LINEARIZED",
            "terminalRequiresMainLooperCallback=false",
        ),
    ):
        issues.append("publisher-owner-revision-contract")
    write_revision_anchor = (
        'val snapshot = JSONObject(candidate.publicationValue)\n'
        '                        .put("requestId", requestId)\n'
        '                        .put("snapshotSource", "immutable-main-thread-cache")\n'
        '                        .put("snapshotCacheRevision", candidate.revision)'
    )
    rebase_revision_anchor = (
        'return JSONObject(publishedSnapshot.toString())\n'
        '                                        .put("requestId", requestId)\n'
        '                                        .put("snapshotSource", "immutable-main-thread-cache")\n'
        '                                        .put("snapshotCacheRevision", candidate.revision)'
    )
    if publisher.count(write_revision_anchor) != 1:
        issues.append("publisher-write-cache-revision-binding")
    if publisher.count(rebase_revision_anchor) != 1:
        issues.append("publisher-rebase-cache-revision-binding")

    anchor_issue = parts["owner_rebase_anchor_issue"]
    if anchor_issue:
        issues.append(anchor_issue)
    else:
        owner_rebase_contracts = (
            ("owner-rebase-request-nonce-binding", ('.put("requestId", requestId)',)),
            ("owner-rebase-source-binding", ('.put("snapshotSource", "immutable-main-thread-cache")',)),
            ("owner-rebase-cache-revision-binding", ('.put("snapshotCacheRevision", candidate.revision)',)),
            ("owner-rebase-activity-binding", ('.put("activity", owner.activityName)',)),
            ("owner-rebase-activity-instance-binding", ('.put("activityInstanceId", owner.activityInstanceId)',)),
            ("owner-rebase-process-binding", (
                '.put("processId", owner.processId)',
                '.put("processName", owner.processName)',
                '.put("processInstanceId", owner.processInstanceId)',
            )),
            ("owner-rebase-lifecycle-generation-binding", ('.put("activityLifecycleGeneration", owner.lifecycleGeneration)',)),
            ("owner-rebase-owner-sequence-binding", ('.put("activityOwnerStateSequence", owner.ownerStateSequence)',)),
            ("owner-rebase-ui-revision-binding", ('.put("uiStateRevision", owner.uiStateRevision)',)),
            ("owner-rebase-tab-page-binding", (
                '.put("tabId", owner.activeTabId)',
                '.put("pageKind", owner.pageKind)',
            )),
            ("owner-rebase-page-payload-binding", (
                '.put("webViewUrl", owner.pageUrl)',
                '.put("webViewTitle", owner.pageTitle)',
            )),
            ("owner-rebase-navigation-generation-binding", (
                '.put("activeTabNavigationGeneration", owner.activeTabNavigationGeneration)',
            )),
            ("owner-rebase-focus-ime-binding", (
                '.put("focusOwnerKind", owner.focusOwnerKind)',
                '.put("focusOwnerInstanceId", owner.focusOwnerInstanceId)',
                '.put("focusOwnerHasFocus", owner.focusOwnerHasFocus)',
                '.put("focusOwnerHasWindowFocus", owner.focusOwnerHasWindowFocus)',
                '.put("imeVisible", owner.imeVisible)',
                '.put("modalKinds", JSONArray(owner.modalKinds))',
                '.put("modalInstanceIds", JSONArray(owner.modalInstanceIds))',
            )),
        )
        for diagnostic, required in owner_rebase_contracts:
            if _missing(owner_rebase, required):
                issues.append(diagnostic)
    return issues


def _replace_in_span(
    source: str, start: str, end: str, anchor: str, replacement: str, label: str
) -> str:
    block = _slice(source, start, end, label)
    count = block.count(anchor)
    if count != 1:
        _fail(label + " mutation anchor must occur exactly once; found=" + str(count))
    mutated = block.replace(anchor, replacement, 1)
    begin = source.index(start)
    finish = source.index(end, begin + len(start))
    return source[:begin] + mutated + source[finish:]


def _assert_single_reason(label: str, actual: list[str], expected: str) -> None:
    if actual != [expected]:
        _fail(
            "negative mutation " + label + " must fail for exactly " + expected
            + "; got=" + repr(actual)
        )


def validate_contract(root: Path = ROOT) -> None:
    main_receiver = _read(root, MAIN_RECEIVER)
    private_receiver = _read(root, PRIVATE_RECEIVER)
    main_activity = _read(root, MAIN_ACTIVITY)
    terminal_source = _read(root, TERMINAL_CONTRACT)

    main_parts = _receiver_parts(main_receiver, "Main receiver")
    private_parts = _receiver_parts(private_receiver, "Private receiver")
    for key in ("ingress", "receipt"):
        if " ".join(main_parts[key].split()) != " ".join(private_parts[key].split()):
            _fail("Main/Private " + key + " dispatch-receipt implementation diverged")

    receiver_issues = sorted(set(
        _receiver_issues(main_receiver, "Main receiver")
        + _receiver_issues(private_receiver, "Private receiver")
    ))
    if receiver_issues:
        _fail("live receiver dispatch/receipt contract mismatch: " + repr(receiver_issues))

    terminal_parts = _terminal_parts(terminal_source)
    terminal_issues = _terminal_issues(terminal_parts)
    if terminal_issues:
        _fail("terminal snapshot/progress proof contract mismatch: " + repr(terminal_issues))

    activity_parts = _activity_parts(main_activity)
    activity_issues = _activity_issues(activity_parts)
    if activity_issues:
        _fail("MainActivity snapshot/progress/owner contract mismatch: " + repr(activity_issues))

    receipt_start = "    private fun publishDispatchReceipt("
    receipt_end = "    companion object {"
    receipt_mutations = (
        ("wrong requestId", '.put("requestId", requestId)', '.put("requestId", "wrong-request")', "receipt-request-id-binding"),
        ("wrong kind", '.put("kind", kind)', '.put("kind", "ui-tree")', "receipt-kind-binding"),
        ("wrong outcome", '.put("outcome", persistedOutcomeStatus)', '.put("outcome", outcomeStatus)', "receipt-outcome-binding"),
        ("wrong process instance", '.put("processInstanceId", receiverProcessInstanceId)', '.put("processInstanceId", "stale-process-instance")', "receipt-process-instance-binding"),
        ("wrong receiver instance", '.put("receiverInstanceId", System.identityHashCode(this))', '.put("receiverInstanceId", 0)', "receipt-instance-binding"),
    )
    for label, anchor, replacement, expected in receipt_mutations:
        changed_main = _replace_in_span(main_receiver, receipt_start, receipt_end, anchor, replacement, "Main receipt")
        changed_private = _replace_in_span(private_receiver, receipt_start, receipt_end, anchor, replacement, "Private receipt")
        actual = sorted(set(
            _receiver_issues(changed_main, "Main receiver")
            + _receiver_issues(changed_private, "Private receiver")
        ))
        _assert_single_reason(label, actual, expected)

    fields_start = "        fun receiptFields(): Map<String, Any> = linkedMapOf("
    fields_end = "\n    }\n    data class Progress"
    terminal_mutations = (
        ("wrong cache revision", '"snapshotCacheRevision" to snapshotRevision,', '"snapshotCacheRevision" to revisionAfter,', "terminal-revision-binding"),
        ("wrong owner sequence", '"activityOwnerStateSequence" to ownerStateSequence,', '"activityOwnerStateSequence" to 0L,', "terminal-owner-binding"),
        ("wrong Activity instance", '"activityInstanceId" to activityInstanceId,', '"activityInstanceId" to 0,', "terminal-instance-binding"),
    )
    for label, anchor, replacement, expected in terminal_mutations:
        changed = _replace_in_span(terminal_source, fields_start, fields_end, anchor, replacement, "terminal receipt fields")
        _assert_single_reason(label, _terminal_issues(_terminal_parts(changed)), expected)

    publisher_start = "        private fun publishCachedNavigationSnapshot("
    publisher_end = "        fun requestNavigationAcceptanceSnapshot("
    write_revision_anchor = (
        'val snapshot = JSONObject(candidate.publicationValue)\n'
        '                        .put("requestId", requestId)\n'
        '                        .put("snapshotSource", "immutable-main-thread-cache")\n'
        '                        .put("snapshotCacheRevision", candidate.revision)'
    )
    changed_activity = _replace_in_span(
        main_activity,
        publisher_start,
        publisher_end,
        write_revision_anchor,
        write_revision_anchor.replace(
            '.put("snapshotCacheRevision", candidate.revision)',
            '.put("snapshotCacheRevision", revisionAfter)',
        ),
        "immutable-cache publisher write payload",
    )
    _assert_single_reason(
        "wrong publisher write candidate revision",
        _activity_issues(_activity_parts(changed_activity)),
        "publisher-write-cache-revision-binding",
    )

    rebase_revision_anchor = (
        'return JSONObject(publishedSnapshot.toString())\n'
        '                                        .put("requestId", requestId)\n'
        '                                        .put("snapshotSource", "immutable-main-thread-cache")\n'
        '                                        .put("snapshotCacheRevision", candidate.revision)'
    )
    changed_activity = _replace_in_span(
        main_activity,
        publisher_start,
        publisher_end,
        rebase_revision_anchor,
        rebase_revision_anchor.replace(
            '.put("snapshotCacheRevision", candidate.revision)',
            '.put("snapshotCacheRevision", revisionAfter)',
        ),
        "immutable-cache publisher owner-rebased payload",
    )
    _assert_single_reason(
        "wrong publisher rebased candidate revision",
        _activity_issues(_activity_parts(changed_activity)),
        "publisher-rebase-cache-revision-binding",
    )

    owner_rebase_start = "                                fun ownerRebasedPayload(owner: AcceptanceActivityOwnerStateContract.Snapshot): JSONObject {"
    owner_rebase_end = "                                fun writeAndReadOwnerRebase("
    owner_rebase_mutations = (
        ("missing owner-rebase start anchor", owner_rebase_start, "                                fun ownerRebasedPayloadMissing(owner: AcceptanceActivityOwnerStateContract.Snapshot): JSONObject {", "owner-rebase-start-anchor"),
        ("duplicate owner-rebase start anchor", owner_rebase_start, owner_rebase_start + "\n" + owner_rebase_start, "owner-rebase-start-anchor"),
        ("missing owner-rebase end anchor", owner_rebase_end, "                                fun writeAndReadOwnerRebaseMissing(", "owner-rebase-end-anchor"),
        ("duplicate owner-rebase end anchor", owner_rebase_end, owner_rebase_end + "\n" + owner_rebase_end, "owner-rebase-end-anchor"),
    )
    for label, anchor, replacement, expected in owner_rebase_mutations:
        changed_activity = _replace_in_span(
            main_activity,
            publisher_start,
            publisher_end,
            anchor,
            replacement,
            "immutable-cache publisher owner-rebase boundary",
        )
        _assert_single_reason(
            label,
            _activity_issues(_activity_parts(changed_activity)),
            expected,
        )

    owner_payload_mutations = (
        ("wrong owner-rebase nonce", '.put("requestId", requestId)', '.put("requestId", NAVIGATION_SNAPSHOT_CACHE_REQUEST_ID)', "owner-rebase-request-nonce-binding"),
        ("wrong owner-rebase source", '.put("snapshotSource", "immutable-main-thread-cache")', '.put("snapshotSource", "mutable-live-view")', "owner-rebase-source-binding"),
        ("wrong owner-rebase cache revision", '.put("snapshotCacheRevision", candidate.revision)', '.put("snapshotCacheRevision", revisionAfter)', "owner-rebase-cache-revision-binding"),
        ("wrong owner-rebase Activity", '.put("activity", owner.activityName)', '.put("activity", "PrivateActivity")', "owner-rebase-activity-binding"),
        ("wrong owner-rebase Activity instance", '.put("activityInstanceId", owner.activityInstanceId)', '.put("activityInstanceId", 0)', "owner-rebase-activity-instance-binding"),
        ("wrong owner-rebase process instance", '.put("processInstanceId", owner.processInstanceId)', '.put("processInstanceId", "stale-process-instance")', "owner-rebase-process-binding"),
        ("wrong owner-rebase lifecycle generation", '.put("activityLifecycleGeneration", owner.lifecycleGeneration)', '.put("activityLifecycleGeneration", 0L)', "owner-rebase-lifecycle-generation-binding"),
        ("wrong owner-rebase owner sequence", '.put("activityOwnerStateSequence", owner.ownerStateSequence)', '.put("activityOwnerStateSequence", 0L)', "owner-rebase-owner-sequence-binding"),
        ("wrong owner-rebase UI revision", '.put("uiStateRevision", owner.uiStateRevision)', '.put("uiStateRevision", -1L)', "owner-rebase-ui-revision-binding"),
        ("wrong owner-rebase tab", '.put("tabId", owner.activeTabId)', '.put("tabId", "other-tab")', "owner-rebase-tab-page-binding"),
        ("wrong owner-rebase page kind", '.put("pageKind", owner.pageKind)', '.put("pageKind", "home")', "owner-rebase-tab-page-binding"),
        ("wrong owner-rebase URL", '.put("webViewUrl", owner.pageUrl)', '.put("webViewUrl", "")', "owner-rebase-page-payload-binding"),
        ("wrong owner-rebase navigation generation", '.put("activeTabNavigationGeneration", owner.activeTabNavigationGeneration)', '.put("activeTabNavigationGeneration", -1L)', "owner-rebase-navigation-generation-binding"),
        ("wrong owner-rebase focus/IME", '.put("imeVisible", owner.imeVisible)', '.put("imeVisible", false)', "owner-rebase-focus-ime-binding"),
    )
    for label, anchor, replacement, expected in owner_payload_mutations:
        changed_activity = _replace_in_span(
            main_activity,
            owner_rebase_start,
            owner_rebase_end,
            anchor,
            replacement,
            "live owner-rebase payload",
        )
        _assert_single_reason(
            label,
            _activity_issues(_activity_parts(changed_activity)),
            expected,
        )

    print(
        "[debug-ui-snapshot-contract] PASS Main/Private receiver parity; nonce/kind/outcome/"
        "process-instance/receiver-instance receipt; terminal cache-revision/owner/Activity "
        "instance; MainActivity progress/owner publication; 28 exact-reason negative mutations",
        flush=True,
    )


if __name__ == "__main__":
    validate_contract()
