#!/usr/bin/env python3
"""Fail-closed static contract and mutation fixtures for readiness-marker expiry."""
from __future__ import annotations

import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
HARNESS_PATH = ROOT / ".github/scripts/verify-emulator-ui.sh"
METHOD_SIGNATURE = "private fun scheduleAcceptanceSnapshotReadinessExpiry("
MAY_EXPIRE_CALL = "AcceptanceSnapshotReadinessWriteContract.mayExpire("
EXPECTED_ARGUMENTS = {
    "expectedProcessName": "lockedOwnerState.processName",
    "expectedProcessInstanceId": "lockedOwnerState.processInstanceId",
    "expectedPid": "lockedOwnerState.processId",
    "expectedActivityName": "lockedOwnerState.activityName",
    "expectedActivityInstanceId": "lockedOwnerState.activityInstanceId",
    "expectedWriteSequence": "readyWriteSequence",
    "expectedCacheRevision": "cacheRevision",
    "expectedCapturedAtElapsedRealtimeMs": "capturedAt",
    "expectedUiStateRevision": "uiRevision",
    "expectedLifecycleGeneration": "lockedOwnerState.lifecycleGeneration",
    "expectedOwnerStateSequence": "lockedOwnerState.ownerStateSequence",
}

OWNER_CACHE_ARGUMENTS = (
    ("processName", "optString"),
    ("processInstanceId", "optString"),
    ("processId", "optInt"),
    ("activity", "optString"),
    ("activityInstanceId", "optInt"),
    ("uiStateRevision", "optLong"),
    ("tabId", "optString"),
    ("activeTabNavigationGeneration", "optLong"),
    ("pageKind", "optString"),
    ("activityResumed", "optBoolean"),
    ("activityForeground", "optBoolean"),
    ("ready", "optBoolean"),
)


def _code_mask(source: str) -> list[bool]:
    """Mark Kotlin code while excluding strings, chars, and nested comments."""
    mask = [True] * len(source)
    index = 0
    while index < len(source):
        if source.startswith("//", index):
            end = source.find("\n", index + 2)
            end = len(source) if end < 0 else end
            for offset in range(index, end):
                mask[offset] = False
            index = end
            continue
        if source.startswith("/*", index):
            depth = 1
            start = index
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
            for offset in range(start, index):
                mask[offset] = False
            continue
        if source.startswith('"""', index):
            start = index
            end = source.find('"""', index + 3)
            end = len(source) if end < 0 else end + 3
            for offset in range(start, end):
                mask[offset] = False
            index = end
            continue
        if source[index] in ('"', "'"):
            quote = source[index]
            start = index
            index += 1
            escaped = False
            while index < len(source):
                char = source[index]
                index += 1
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == quote:
                    break
            for offset in range(start, index):
                mask[offset] = False
            continue
        index += 1
    return mask


def _find_code(source: str, token: str, start: int = 0) -> int:
    mask = _code_mask(source)
    cursor = max(start, 0)
    while True:
        position = source.find(token, cursor)
        if position < 0:
            return -1
        end = position + len(token)
        if end <= len(mask) and all(mask[position:end]):
            return position
        cursor = position + 1


def _extract_member(source: str, signature: str) -> str | None:
    start = _find_code(source, signature)
    if start < 0:
        return None
    mask = _code_mask(source)
    opening = next(
        (position for position in range(start + len(signature), len(source))
         if source[position] == "{" and mask[position]),
        -1,
    )
    if opening < 0:
        return None
    depth = 0
    for position in range(opening, len(source)):
        if not mask[position]:
            continue
        if source[position] == "{":
            depth += 1
        elif source[position] == "}":
            depth -= 1
            if depth == 0:
                return source[start:position + 1]
    return None


def _extract_call(source: str, prefix: str) -> str | None:
    start = _find_code(source, prefix)
    if start < 0:
        return None
    opening = start + len(prefix) - 1
    if opening < 0 or opening >= len(source) or source[opening] != "(":
        return None
    mask = _code_mask(source)
    depth = 0
    for position in range(opening, len(source)):
        if not mask[position]:
            continue
        if source[position] == "(":
            depth += 1
        elif source[position] == ")":
            depth -= 1
            if depth == 0:
                return source[start:position + 1]
    return None


def _named_arguments(call_source: str, names: set[str]) -> tuple[dict[str, str], set[str]]:
    """Read complete single-line named arguments; never accept an RHS prefix."""
    mask = _code_mask(call_source)
    values: dict[str, str] = {}
    duplicates: set[str] = set()
    for line_start, line in _iter_lines(call_source):
        before, separator, after = line.partition("=")
        if not separator:
            continue
        name = before.strip()
        if name not in names:
            continue
        value = after.strip()
        if value.endswith(","):
            value = value[:-1].rstrip()
        equals_at = line_start + line.index("=")
        value_start = equals_at + 1
        while value_start < line_start + len(line) and call_source[value_start].isspace():
            value_start += 1
        value_end = line_start + len(line)
        while value_end > value_start and call_source[value_end - 1].isspace():
            value_end -= 1
        if value_end > value_start and call_source[value_end - 1] == ",":
            value_end -= 1
            while value_end > value_start and call_source[value_end - 1].isspace():
                value_end -= 1
        name_start = line_start + len(before) - len(before.lstrip())
        name_end = name_start + len(name)
        if not all(mask[name_start:name_end]) or not all(mask[value_start:value_end]):
            continue
        if name in values:
            duplicates.add(name)
        values[name] = value
    return values, duplicates


def _iter_lines(source: str):
    offset = 0
    for line in source.splitlines(keepends=True):
        yield offset, line.rstrip("\r\n")
        offset += len(line)
    if not source or source.endswith(("\n", "\r")):
        return
    # splitlines(keepends=True) already yields the final unterminated line.


def _string_argument_calls(source: str, prefix: str) -> list[str]:
    """Return exact first string arguments for every executable call with prefix."""
    mask = _code_mask(source)
    values: list[str] = []
    cursor = 0
    while True:
        start = _find_code(source, prefix, cursor)
        if start < 0:
            break
        index = start + len(prefix)
        while index < len(source) and source[index].isspace():
            index += 1
        if index >= len(source) or source[index] != '"' or mask[index]:
            cursor = start + 1
            continue
        index += 1
        value: list[str] = []
        escaped = False
        while index < len(source):
            char = source[index]
            index += 1
            if escaped:
                value.append({"n": "\n", "r": "\r", "t": "\t"}.get(char, char))
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                break
            else:
                value.append(char)
        while index < len(source) and source[index].isspace():
            index += 1
        if index < len(source) and source[index] in (",", ")"):
            values.append("".join(value))
        cursor = start + 1
    return values


def _string_literals(source: str) -> list[str]:
    values: list[str] = []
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
            value: list[str] = []
            escaped = False
            while index < len(source):
                char = source[index]
                index += 1
                if escaped:
                    value.append({"n": "\n", "r": "\r", "t": "\t"}.get(char, char))
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    break
                else:
                    value.append(char)
            values.append("".join(value))
            continue
        if source[index] == "'":
            index += 1
            escaped = False
            while index < len(source):
                char = source[index]
                index += 1
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == "'":
                    break
            continue
        index += 1
    return values


def _occurrences(source: str, token: str) -> int:
    mask = _code_mask(source)
    count = 0
    cursor = 0
    while True:
        position = source.find(token, cursor)
        if position < 0:
            return count
        end = position + len(token)
        if all(mask[position:end]):
            count += 1
        cursor = position + len(token)


def _replace_once_in_member(source: str, signature: str, old: str, new: str) -> str:
    member = _extract_member(source, signature)
    if member is None or member.count(old) != 1:
        raise AssertionError(f"mutation anchor must occur exactly once in {signature}: {old}")
    start = source.find(signature)
    position = source.find(old, start, start + len(member))
    if position < 0:
        raise AssertionError(f"mutation anchor is outside the target member: {old}")
    return source[:position] + new + source[position + len(old):]


def _replace_all_in_member(source: str, signature: str, old: str, new: str) -> tuple[str, int]:
    """Change every executable call-site for one repeated identity key and return its count."""
    member = _extract_member(source, signature)
    if member is None:
        raise AssertionError(f"mutation member is missing: {signature}")
    count = member.count(old)
    if count < 1:
        raise AssertionError(f"repeated mutation anchor is missing in {signature}: {old}")
    start = source.find(signature)
    updated_member = member.replace(old, new)
    return source[:start] + updated_member + source[start + len(member):], count



def _remove_named_argument_from_call(
    source: str, signature: str, call_prefix: str, argument_name: str
) -> str:
    """Remove exactly one named-argument line without consuming adjacent syntax."""
    member = _extract_member(source, signature)
    if member is None:
        raise AssertionError(f"mutation member is missing: {signature}")
    call_start = _find_code(member, call_prefix)
    call = _extract_call(member, call_prefix)
    if call_start < 0 or call is None:
        raise AssertionError(f"mutation call is missing: {call_prefix}")
    mask = _code_mask(call)
    matches: list[tuple[int, int]] = []
    offset = 0
    for raw_line in call.splitlines(keepends=True):
        line = raw_line.rstrip("\r\n")
        before, separator, _ = line.partition("=")
        if separator and before.strip() == argument_name:
            name_start = offset + len(before) - len(before.lstrip())
            name_end = name_start + len(argument_name)
            if all(mask[name_start:name_end]):
                matches.append((offset, offset + len(raw_line)))
        offset += len(raw_line)
    if len(matches) != 1:
        raise AssertionError(
            f"named-argument removal must identify exactly one field {argument_name}: "
            f"matches={len(matches)}"
        )
    line_start, line_end = matches[0]
    updated_call = call[:line_start] + call[line_end:]
    updated_member = member[:call_start] + updated_call + member[call_start + len(call):]
    member_start = source.find(signature)
    if member_start < 0:
        raise AssertionError(f"mutation member is outside source: {signature}")
    return source[:member_start] + updated_member + source[member_start + len(member):]


def _assert_missing_named_argument_mutation(original: str, mutated: str, name: str) -> None:
    before = _extract_current_may_expire_arguments(original)
    after = _extract_current_may_expire_arguments(mutated)
    if name not in before or name in after:
        raise AssertionError(
            f"mutation did not remove exactly {name}: before={before!r} after={after!r}"
        )
    expected_other_arguments = {key: value for key, value in before.items() if key != name}
    if after != expected_other_arguments:
        raise AssertionError(
            f"removing {name} changed an adjacent or unrelated argument: "
            f"expected={expected_other_arguments!r} actual={after!r}"
        )
    expected_failure = "readiness-expiry-identity-argument-value-mismatch:" + name
    failures = _readiness_expiry_failures(mutated)
    if expected_failure not in failures:
        raise AssertionError(
            f"missing {name} did not reject for {expected_failure}: {failures!r}"
        )


def _split_top_level_arguments(call_source: str) -> list[str]:
    """Split call/signature arguments without splitting nested Kotlin expressions."""
    mask = _code_mask(call_source)
    opening = next(
        (i for i, char in enumerate(call_source) if char == "(" and mask[i]),
        -1,
    )
    if opening < 0:
        return []
    pairs = {")": "(", "]": "[", "}": "{"}
    stack: list[str] = []
    start = opening + 1
    values: list[str] = []
    for index in range(opening, len(call_source)):
        if not mask[index]:
            continue
        char = call_source[index]
        if char in "([{":
            stack.append(char)
        elif char in ")]}":
            if stack and stack[-1] == pairs[char]:
                stack.pop()
            if not stack:
                tail = call_source[start:index].strip()
                if tail:
                    values.append(tail)
                return values
        elif char == "," and len(stack) == 1:
            value = call_source[start:index].strip()
            if value:
                values.append(value)
            start = index + 1
    return values


def _top_level_named_value(argument: str) -> tuple[str | None, str]:
    """Return a Kotlin named argument's name/value; positional args stay unnamed."""
    mask = _code_mask(argument)
    stack: list[str] = []
    pairs = {")": "(", "]": "[", "}": "{"}
    for index, char in enumerate(argument):
        if not mask[index]:
            continue
        if char in "([{":
            stack.append(char)
        elif char in ")]}":
            if stack and stack[-1] == pairs[char]:
                stack.pop()
        elif char == "=" and not stack:
            if index + 1 < len(argument) and argument[index + 1] == "=":
                continue
            if index > 0 and argument[index - 1] in "!<>=":
                continue
            name = argument[:index].strip()
            if name.isidentifier():
                return name, argument[index + 1:].strip()
            break
    return None, argument.strip()


def validate_identity_guard_source(
    source: str,
    validation_signature: str,
    helper_signature: str = "private fun identityMatches("
) -> list[str]:
    """
    Validate an identity guard by following helper arguments and helper body.
    A direct three-field guard is also accepted. A present but incorrect helper
    call is never rescued by unrelated direct checks.
    """
    failures: list[str] = []
    validation = _extract_member(source, validation_signature)
    if validation is None:
        return ["identity-validation-method-missing:" + validation_signature]

    helper_call = _extract_call(validation, "identityMatches(")
    if helper_call is not None:
        arguments = _split_top_level_arguments(helper_call)
        named = dict(
            pair for pair in (_top_level_named_value(argument) for argument in arguments)
            if pair[0] is not None
        )
        if named:
            if len(named) != len(arguments) or set(named) != {
                "state", "expectedProcessId", "expectedProcessName", "expectedActivityName"
            }:
                failures.append("identity-helper-call-arguments-missing-or-duplicate")
            else:
                state_expression = named["state"]
                if not all(token in state_expression for token in (
                    "processId = ", "processName = ", "activityName = "
                )) and state_expression.strip() != "state":
                    failures.append("identity-helper-state-does-not-bind-process-and-activity")
                if named["expectedProcessId"] not in ("expectedPid", "expectedProcessId"):
                    failures.append("identity-helper-expectedProcessId-mismatch")
                if named["expectedProcessName"] != "expectedProcessName":
                    failures.append("identity-helper-expectedProcessName-mismatch")
                if named["expectedActivityName"] != "expectedActivityName":
                    failures.append("identity-helper-expectedActivityName-mismatch")
        elif len(arguments) != 4 or arguments[1:] != [
            "expectedProcessId", "expectedProcessName", "expectedActivityName"
        ] or arguments[0] != "state":
            failures.append("identity-helper-positional-arguments-mismatch")

        helper = _extract_member(source, helper_signature)
        if helper is None:
            failures.append("identity-helper-implementation-missing")
        else:
            for token in (
                "state.processId == expectedProcessId",
                "state.processName == expectedProcessName",
                "state.activityName == expectedActivityName",
            ):
                if _find_code(helper, token) < 0:
                    failures.append("identity-helper-implementation-mismatch:" + token)
            signature = _extract_call(source, helper_signature)
            if signature is None:
                failures.append("identity-helper-signature-missing")
            else:
                parameters = [
                    value.split(":", 1)[0].strip()
                    for value in _split_top_level_arguments(signature)
                ]
                required = ["state", "expectedProcessId", "expectedProcessName", "expectedActivityName"]
                if parameters != required:
                    failures.append(
                        "identity-helper-signature-parameters-mismatch:"
                        + repr(parameters)
                    )
        return failures

    # No helper call: accept only complete, direct comparisons against all three
    # expected owner identity inputs in the validating method.
    direct_checks = (
        ("process-id", "state.processId != expectedProcessId"),
        ("process-name", "state.processName != expectedProcessName"),
        ("activity-name", "state.activityName != expectedActivityName"),
    )
    for label, token in direct_checks:
        if _find_code(validation, token) < 0:
            failures.append("identity-direct-guard-missing:" + label)
    return failures


def _identity_guard_semantic_fixtures() -> int:
    valid_helper = r''' 
class DebugReceiverReadinessContract {
    override fun isValid(
        state: ReceiverState,
        expectedProcessId: Int,
        expectedProcessName: String,
        expectedActivityName: String,
        nowElapsedRealtimeMs: Long
    ): Boolean {
        if (state.protocolVersion != PROTOCOL_VERSION) return false
        if (state.expiresAtElapsedRealtimeMs <= nowElapsedRealtimeMs) return false
        return identityMatches(
            state,
            expectedProcessId,
            expectedProcessName,
            expectedActivityName
        )
    }

    private fun identityMatches(
        state: ReceiverState,
        expectedProcessId: Int,
        expectedProcessName: String,
        expectedActivityName: String
    ): Boolean {
        return state.processId == expectedProcessId &&
            state.processName == expectedProcessName &&
            state.activityName == expectedActivityName
    }
}
''' .strip()
    valid_direct = r'''
class DebugReceiverReadinessContract {
    override fun isValid(
        state: ReceiverState,
        expectedProcessId: Int,
        expectedProcessName: String,
        expectedActivityName: String,
        nowElapsedRealtimeMs: Long
    ): Boolean {
        if (state.protocolVersion != PROTOCOL_VERSION) return false
        if (state.expiresAtElapsedRealtimeMs <= nowElapsedRealtimeMs) return false
        if (state.processId != expectedProcessId) return false
        if (state.processName != expectedProcessName) return false
        if (state.activityName != expectedActivityName) return false
        return true
    }
}
''' .strip()
    failures = validate_identity_guard_source(
        valid_helper, "override fun isValid(", "private fun identityMatches("
    )
    if failures:
        raise AssertionError("valid helper delegation was rejected: " + repr(failures))
    failures = validate_identity_guard_source(
        valid_direct, "override fun isValid(", "private fun identityMatches("
    )
    if failures:
        raise AssertionError("valid direct identity guard was rejected: " + repr(failures))

    mutations = (
        (
            valid_helper.replace(
                "            expectedProcessName,",
                '            "wrong.process",',
                1,
            ),
            "identity-helper-positional-arguments-mismatch",
        ),
        (
            valid_helper.replace(
                "            expectedActivityName\n",
                "",
                1,
            ),
            "identity-helper-positional-arguments-mismatch",
        ),
        (
            valid_helper.replace(
                "state.activityName == expectedActivityName",
                "state.activityName == expectedProcessName",
                1,
            ),
            "identity-helper-implementation-mismatch:state.activityName == expectedActivityName",
        ),
        (
            valid_helper.replace(
                "    private fun identityMatches(\n        state: ReceiverState,\n        expectedProcessId: Int,\n        expectedProcessName: String,\n        expectedActivityName: String",
                "    private fun identityMatches(\n        state: ReceiverState,\n        expectedProcessId: Int,\n        expectedProcessName: String",
                1,
            ),
            "identity-helper-signature-parameters-mismatch",
        ),
        (
            valid_helper.replace(
                "            expectedProcessId,\n",
                "            expectedActivityName,\n",
                1,
            ),
            "identity-helper-positional-arguments-mismatch",
        ),
    )
    checked = 2
    for candidate, expected in mutations:
        observed = validate_identity_guard_source(
            candidate, "override fun isValid(", "private fun identityMatches("
        )
        if not any(item == expected or item.startswith(expected + ":") for item in observed):
            raise AssertionError(
                "invalid helper identity fixture was accepted; "
                + expected + " missing from " + repr(observed)
            )
        checked += 1
    return checked


def _embedded_expiry_checker_errors() -> list[str]:
    try:
        harness = HARNESS_PATH.read_text(encoding="utf-8")
    except OSError as error:
        return ["cannot-read-emulator-harness:" + str(error)]
    try:
        lines = harness.splitlines()
        launch = "PYTHONUNBUFFERED=1 python3 -u - <<'PY'"
        if lines.count(launch) != 1:
            return ["emulator-harness-python-entrypoint-missing-or-duplicate"]
        start = lines.index(launch) + 1
        end = next(i for i in range(start, len(lines)) if lines[i].strip() == "PY")
        embedded = "\n".join(lines[start:end])
    except (ValueError, StopIteration) as error:
        return ["emulator-harness-python-payload-boundary-invalid:" + str(error)]
    parsed = ast.parse(embedded, filename=str(HARNESS_PATH))
    matching = [
        node for node in ast.walk(parsed)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == "_readiness_expiry_contract_failures"
    ]
    if len(matching) != 1:
        return ["embedded-readiness-expiry-contract-checker-missing-or-duplicate"]
    function = ast.get_source_segment(embedded, matching[0]) or ""
    fixture_nodes = [
        node for node in ast.walk(parsed)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == "_test_evidence_pipeline_contract_fixtures"
    ]
    if len(fixture_nodes) != 1:
        return ["embedded-readiness-expiry-fixture-function-missing-or-duplicate"]
    fixture_source = ast.get_source_segment(embedded, fixture_nodes[0]) or ""
    required = (
        "val normalizedOwner = AcceptanceActivityOwnerStateContract.rebaseSameResumedActivityLifecycle(",
        "owner.lifecycleGeneration == normalizedOwner.lifecycleGeneration",
        "owner.ownerStateSequence == normalizedOwner.ownerStateSequence",
        "owner.activeTabNavigationGeneration ==",
        '("cache.optLong(", "activeTabNavigationGeneration")',
        "fun rebaseSameResumedActivityLifecycle(",
        "current.activeTabNavigationGeneration != captured.activeTabNavigationGeneration",
    )
    missing = [token for token in required if token not in function]
    if missing:
        return ["embedded-readiness-expiry-checker-does-not-follow-owner-rebase:" + repr(missing)]
    if "stale_owner_epoch_tokens = (" not in function or (
        "_find_kotlin_code_token(owner_matcher, token) >= 0" not in function
    ) or (
        "readiness-expiry-owner-must-not-require-captured-Activity-epoch:" not in function
    ):
        return ["embedded-readiness-expiry-checker-does-not-reject-stale-Activity-epoch-equality"]
    for fixture in (
        "missing same-Activity lifecycle rebase",
        "wrong active tab navigation generation",
        "rebase uses captured owner instead of live owner",
        "reintroduced stale Activity lifecycle equality",
        "reintroduced stale Activity owner sequence equality",
    ):
        if fixture not in fixture_source:
            return ["embedded-readiness-expiry-negative-fixture-missing:" + fixture]
    return []


def _readiness_expiry_failures(main_source: str) -> list[str]:
    failures: list[str] = []
    method = _extract_member(main_source, METHOD_SIGNATURE)
    if method is None:
        return ["readiness-expiry-method-missing"]

    executor = _extract_member(method, "navigationAcceptanceEvidenceExecutor.execute")
    if executor is None:
        return ["readiness-expiry-must-use-evidence-executor"]

    if (
        _find_code(method, "val lockFile = java.io.File(markerFile.parentFile, markerFile.name +") < 0
        or _string_literals(method).count(".lock") != 1
    ):
        failures.append("readiness-expiry-must-use-the-readiness-marker-lock-file")
    if _string_argument_calls(method, "java.io.RandomAccessFile(lockFile,") != ["rw"]:
        failures.append("readiness-expiry-file-lock-open-missing-or-invalid")
    lock_open = _find_code(method, 'java.io.RandomAccessFile(lockFile,')
    lock_acquire = _find_code(method, "lockHandle.channel.lock()")
    if lock_open < 0 or lock_acquire < lock_open:
        failures.append("readiness-expiry-file-lock-order-invalid")
    lock_block = _extract_member(method, "lockHandle.channel.lock()")
    if lock_block is None:
        failures.append("readiness-expiry-marker-write-outside-lock")
        lock_block = ""

    owner_contract_path = ROOT / "app/src/main/java/vn/nongquangvinh/nqvbrowser/AcceptanceActivityOwnerStateContract.kt"
    try:
        owner_contract = owner_contract_path.read_text(encoding="utf-8")
    except OSError as error:
        failures.append("readiness-expiry-owner-contract-unreadable:" + str(error))
        owner_contract = ""
    for token in (
        "fun rebaseSameResumedActivityLifecycle(",
        "current.lifecycleGeneration < captured.lifecycleGeneration",
        "!captured.activityForeground || !current.activityForeground",
        "current.activeTabNavigationGeneration != captured.activeTabNavigationGeneration",
        "current.processInstanceId != captured.processInstanceId",
        "current.activityInstanceId != captured.activityInstanceId",
    ):
        if token not in owner_contract:
            failures.append("readiness-expiry-same-activity-rebase-contract-missing:" + token)

    owner_matcher = _extract_member(method, "fun ownerMatchesCache(")
    if owner_matcher is None:
        failures.append("readiness-expiry-owner-matcher-missing")
        owner_matcher = ""
    owner_code = (
        "val capturedOwner = acceptanceOwnerSnapshotFromJson(cache)",
        "val normalizedOwner = AcceptanceActivityOwnerStateContract.rebaseSameResumedActivityLifecycle(",
        "current = owner",
        "weakReferenceMatches = weakReferenceMatches",
        "owner.activityInstanceId == cache.optInt(",
        "owner.activityInstanceId == System.identityHashCode(activity)",
        "owner.activityName == cache.optString(",
        "owner.processName == cache.optString(",
        "owner.processInstanceId == cache.optString(",
        "owner.processInstanceId == NQVBApplication.processInstanceId",
        "owner.processId == cache.optInt(",
        "owner.processId == android.os.Process.myPid()",
        "owner.lifecycleGeneration == normalizedOwner.lifecycleGeneration",
        "owner.ownerStateSequence == normalizedOwner.ownerStateSequence",
        "owner.uiStateRevision == cache.optLong(",
        "owner.activeTabId == cache.optString(",
        "owner.activeTabNavigationGeneration ==",
        "owner.pageKind == cache.optString(",
        "owner.activityResumed == cache.optBoolean(",
        "owner.activityForeground == cache.optBoolean(",
        "owner.activityResumed && owner.activityForeground",
    )
    owner_codes_missing = [token for token in owner_code if _find_code(owner_matcher, token) < 0]
    for key, getter in OWNER_CACHE_ARGUMENTS:
        if key not in _string_argument_calls(owner_matcher, f"cache.{getter}("):
            owner_codes_missing.append(f'cache.{getter}("{key}"')
    if owner_codes_missing:
        failures.append("readiness-expiry-owner-must-match-cache-and-immutable-owner:" + repr(owner_codes_missing))

    required_flow = (
        "val lockedCacheState = synchronized(navigationAcceptanceSnapshotCacheLock)",
        "lockedCacheState.first == cacheRevision",
        "val lockedOwnerState = navigationAcceptanceOwnerState",
        "val lockedOwnerMatches = ownerMatchesCache(",
        "val lockedFreshness = NavigationSnapshotFreshnessContract.evaluate(",
        "val existing = if (markerFile.isFile)",
        "val existingMarker = acceptanceReadinessMarkerFromJson(existing)",
        MAY_EXPIRE_CALL,
        "navigationAcceptanceEvidenceSequence.updateAndGet {",
        "val atomic = android.util.AtomicFile(markerFile)",
        "val output = atomic.startWrite()",
        "output.write(invalidated.toString().toByteArray(Charsets.UTF_8))",
        "AcceptanceActivityOwnerStateContract.commitFailures(",
        "val cacheAtCommit = synchronized(navigationAcceptanceSnapshotCacheLock)",
        "val cacheStillCurrent =",
        "atomic.finishWrite(output)",
    )
    for token in required_flow:
        if _find_code(lock_block, token) < 0:
            failures.append("readiness-expiry-locked-revalidation-or-commit-stage-missing:" + token)
    for key in ("snapshotCacheRevision", "snapshotCapturedAtElapsedRealtimeMs"):
        if key not in _string_argument_calls(lock_block, "lockedCache.optLong("):
            failures.append("readiness-expiry-locked-revalidation-or-commit-stage-missing:lockedCache." + key)

    may_expire_call = _extract_call(lock_block, MAY_EXPIRE_CALL)
    if may_expire_call is None:
        failures.append("readiness-expiry-mayExpire-call-missing")
        may_expire_call = ""
    actual_arguments, duplicate_arguments = _named_arguments(may_expire_call, set(EXPECTED_ARGUMENTS))
    for name, expected_value in EXPECTED_ARGUMENTS.items():
        if actual_arguments.get(name) != expected_value or name in duplicate_arguments:
            failures.append("readiness-expiry-identity-argument-value-mismatch:" + name)

    commit_gate = _find_code(lock_block, "AcceptanceActivityOwnerStateContract.commitFailures(")
    cache_gate = _find_code(lock_block, "val cacheAtCommit = synchronized(")
    finish = _find_code(lock_block, "atomic.finishWrite(output)")
    if not (0 <= commit_gate < cache_gate < finish):
        failures.append("readiness-expiry-owner-and-cache-must-be-rechecked-before-finishWrite")
    for token in (
        "captured = lockedOwnerState",
        "current = navigationAcceptanceOwnerState",
        "weakReferenceMatches = navigationAcceptanceActivity?.get() === activity",
        "cacheAtCommit.first == lockedCacheState.first",
        "cacheAtCommit.second === lockedCacheState.second",
        "atomic.failWrite(output)",
    ):
        if _find_code(lock_block, token) < 0:
            failures.append("readiness-expiry-commit-barrier-incomplete:" + token)

    counts = {
        "workerAtomic": _occurrences(executor, "android.util.AtomicFile("),
        "lockedAtomic": _occurrences(lock_block, "android.util.AtomicFile("),
        "markerFile": _occurrences(lock_block, "android.util.AtomicFile(markerFile)"),
        "startWrite": _occurrences(lock_block, "atomic.startWrite()"),
        "payloadWrite": _occurrences(lock_block, "output.write(invalidated.toString().toByteArray(Charsets.UTF_8))"),
        "finishWrite": _occurrences(lock_block, "atomic.finishWrite(output)"),
    }
    if counts != {
        "workerAtomic": 1,
        "lockedAtomic": 1,
        "markerFile": 1,
        "startWrite": 1,
        "payloadWrite": 1,
        "finishWrite": 1,
    }:
        failures.append("readiness-expiry-must-have-one-locked-marker-commit:" + repr(counts))
    if _find_code(lock_block, "atomic.failWrite(output)") < 0:
        failures.append("readiness-expiry-commit-barrier-incomplete:atomic.failWrite(output)")
    return failures


def _extract_current_may_expire_arguments(source: str) -> dict[str, str]:
    method = _extract_member(source, METHOD_SIGNATURE) or ""
    lock = _extract_member(method, "lockHandle.channel.lock()") or ""
    call = _extract_call(lock, MAY_EXPIRE_CALL) or ""
    values, _ = _named_arguments(call, set(EXPECTED_ARGUMENTS))
    return values


def _assert_targeted_mutation(
    original: str,
    mutated: str,
    expected_changed_name: str,
    expected_failure: str,
) -> None:
    before = _extract_current_may_expire_arguments(original)
    after = _extract_current_may_expire_arguments(mutated)
    changed = {
        name for name in set(before) | set(after)
        if before.get(name) != after.get(name)
    }
    if changed != {expected_changed_name}:
        raise AssertionError(
            f"mutation did not exclusively change {expected_changed_name}: {sorted(changed)}"
        )
    failures = _readiness_expiry_failures(mutated)
    if expected_failure not in failures:
        raise AssertionError(
            f"mutation {expected_changed_name} did not reject for {expected_failure}: {failures!r}"
        )


def _run_mutation_fixtures(source: str) -> int:
    baseline = _readiness_expiry_failures(source)
    if baseline:
        raise AssertionError("valid expiry implementation was rejected: " + repr(baseline))

    checked = 0
    replacements = {
        "expectedProcessName": '"wrong.process"',
        "expectedProcessInstanceId": '"wrong-process-generation"',
        "expectedPid": "lockedOwnerState.processId + 1",
        "expectedActivityName": '"DifferentActivity"',
        "expectedActivityInstanceId": "lockedOwnerState.activityInstanceId + 1",
        "expectedWriteSequence": "readyWriteSequence - 1L",
        "expectedCacheRevision": "cacheRevision + 1L",
        "expectedCapturedAtElapsedRealtimeMs": "capturedAt + 1L",
        "expectedUiStateRevision": "uiRevision + 1L",
        "expectedLifecycleGeneration": "lockedOwnerState.lifecycleGeneration + 1L",
        "expectedOwnerStateSequence": "lockedOwnerState.ownerStateSequence + 1L",
    }
    for name, replacement in replacements.items():
        old = f"{name} = {EXPECTED_ARGUMENTS[name]}"
        new = f"{name} = {replacement}"
        mutated = _replace_once_in_member(source, METHOD_SIGNATURE, old, new)
        _assert_targeted_mutation(
            source,
            mutated,
            name,
            "readiness-expiry-identity-argument-value-mismatch:" + name,
        )
        checked += 1

    # Cover first, middle, and final named arguments. The final argument has no
    # trailing comma; removing a line must preserve every adjacent argument.
    for name in EXPECTED_ARGUMENTS:
        mutated = _remove_named_argument_from_call(
            source, METHOD_SIGNATURE, MAY_EXPIRE_CALL, name
        )
        _assert_missing_named_argument_mutation(source, mutated, name)
        checked += 1

    owner_mutations = (
        ('val normalizedOwner = AcceptanceActivityOwnerStateContract.rebaseSameResumedActivityLifecycle(', 'val normalizedOwner = AcceptanceActivityOwnerStateContract.rebaseSameResumedActivityLifecycleRemoved(', "lifecycle-rebase-policy"),
        ('owner.processName == cache.optString("processName")', 'owner.processName == cache.optString("wrongProcessName")', "processName"),
        ('owner.processInstanceId == cache.optString("processInstanceId")', 'owner.processInstanceId == cache.optString("wrongProcessInstanceId")', "processInstanceId"),
        ('owner.processId == cache.optInt("processId", 0)', 'owner.processId == cache.optInt("wrongProcessId", 0)', "processId"),
        ('owner.activityName == cache.optString("activity")', 'owner.activityName == cache.optString("wrongActivity")', "activity"),
        ('owner.activityInstanceId == cache.optInt("activityInstanceId", 0)', 'owner.activityInstanceId == cache.optInt("wrongActivityInstanceId", 0)', "activityInstanceId"),
        ('owner.uiStateRevision == cache.optLong("uiStateRevision", -1L)', 'owner.uiStateRevision == cache.optLong("wrongUiStateRevision", -1L)', "uiStateRevision"),
        ('owner.activeTabNavigationGeneration ==\n                        cache.optLong("activeTabNavigationGeneration", -1L)', 'owner.activeTabNavigationGeneration ==\n                        cache.optLong("wrongActiveTabNavigationGeneration", -1L)', "activeTabNavigationGeneration"),
        ('owner.activeTabId == cache.optString("tabId")', 'owner.activeTabId == cache.optString("wrongTabId")', "tabId"),
        ('owner.pageKind == cache.optString("pageKind")', 'owner.pageKind == cache.optString("wrongPageKind")', "pageKind"),
        ('owner.activityResumed == cache.optBoolean("activityResumed", false)', 'owner.activityResumed == cache.optBoolean("wrongActivityResumed", false)', "activityResumed"),
        ('owner.activityForeground == cache.optBoolean("activityForeground", false)', 'owner.activityForeground == cache.optBoolean("wrongActivityForeground", false)', "activityForeground"),
        ('cache.optBoolean("ready", false)', 'cache.optBoolean("wrongReady", false)', "ready"),
    )
    for old, new, field in owner_mutations:
        mutated = _replace_once_in_member(source, METHOD_SIGNATURE, old, new)
        failures = _readiness_expiry_failures(mutated)
        prefix = "readiness-expiry-owner-must-match-cache-and-immutable-owner:"
        if field == "lifecycle-rebase-policy":
            if not any(item.startswith(prefix) and "rebaseSameResumedActivityLifecycle" in item for item in failures):
                raise AssertionError("removing same-Activity lifecycle rebase was not rejected: " + repr(failures))
        elif not any(item.startswith(prefix) and field in item for item in failures):
            raise AssertionError(f"owner/cache mutation did not reject the exact {field} field: {failures!r}")
        checked += 1

    structural_mutations = (
        (
            'markerFile.name + ".lock"',
            'markerFile.name + ".different-lock"',
            "readiness-expiry-must-use-the-readiness-marker-lock-file",
        ),
        (
            'java.io.RandomAccessFile(lockFile, "rw")',
            'java.io.RandomAccessFile(lockFile, "r")',
            "readiness-expiry-file-lock-open-missing-or-invalid",
        ),
        (
            "lockHandle.channel.lock()",
            "lockHandle.channel.tryLock()",
            "readiness-expiry-file-lock-order-invalid",
        ),
        (
            'val atomic = android.util.AtomicFile(markerFile)',
            'val atomic = android.util.AtomicFile(otherFile)',
            "readiness-expiry-locked-revalidation-or-commit-stage-missing:val atomic = android.util.AtomicFile(markerFile)",
        ),
        (
            "atomic.finishWrite(output)",
            "",
            "readiness-expiry-must-have-one-locked-marker-commit:",
        ),
        (
            "atomic.finishWrite(output)",
            "atomic.finishWrite(output); atomic.finishWrite(output)",
            "readiness-expiry-must-have-one-locked-marker-commit:",
        ),
        (
            "val output = atomic.startWrite()",
            "",
            "readiness-expiry-locked-revalidation-or-commit-stage-missing:val output = atomic.startWrite()",
        ),
        (
            "output.write(invalidated.toString().toByteArray(Charsets.UTF_8))",
            "",
            "readiness-expiry-locked-revalidation-or-commit-stage-missing:output.write(invalidated.toString().toByteArray(Charsets.UTF_8))",
        ),
        (
            "AcceptanceActivityOwnerStateContract.commitFailures(",
            "AcceptanceActivityOwnerStateContract.commitFailuresRemoved(",
            "readiness-expiry-locked-revalidation-or-commit-stage-missing:AcceptanceActivityOwnerStateContract.commitFailures(",
        ),
        (
            "val cacheAtCommit = synchronized(navigationAcceptanceSnapshotCacheLock)",
            "val cacheAtCommit = lockedCacheState",
            "readiness-expiry-locked-revalidation-or-commit-stage-missing:val cacheAtCommit = synchronized(navigationAcceptanceSnapshotCacheLock)",
        ),
    )
    for old, new, expected in structural_mutations:
        mutated = _replace_once_in_member(source, METHOD_SIGNATURE, old, new)
        failures = _readiness_expiry_failures(mutated)
        if expected.endswith(":"):
            valid = any(item.startswith(expected) for item in failures)
        else:
            valid = expected in failures
        if not valid:
            raise AssertionError(f"structural mutation did not reject for {expected}: {failures!r}")
        checked += 1

    for cache_key in ("snapshotCacheRevision", "snapshotCapturedAtElapsedRealtimeMs"):
        old = f'lockedCache.optLong("{cache_key}"'
        new = f'lockedCache.optLong("wrong-{cache_key}"'
        mutated, changed_call_sites = _replace_all_in_member(source, METHOD_SIGNATURE, old, new)
        before_method = _extract_member(source, METHOD_SIGNATURE) or ""
        after_method = _extract_member(mutated, METHOD_SIGNATURE) or ""
        before_calls = _string_argument_calls(before_method, "lockedCache.optLong(")
        after_calls = _string_argument_calls(after_method, "lockedCache.optLong(")
        other_keys = (set(before_calls) | set(after_calls)) - {cache_key, "wrong-" + cache_key}
        other_key_changes = {
            key for key in other_keys
            if before_calls.count(key) != after_calls.count(key)
        }
        if (
            before_calls.count(cache_key) != changed_call_sites
            or after_calls.count(cache_key) != 0
            or after_calls.count("wrong-" + cache_key) != changed_call_sites
            or other_key_changes
        ):
            raise AssertionError(
                f"cache generation mutation did not exclusively change {cache_key}: "
                f"original={before_calls!r} mutated={after_calls!r} "
                f"callSites={changed_call_sites} otherChanges={sorted(other_key_changes)}"
            )
        expected = "readiness-expiry-locked-revalidation-or-commit-stage-missing:lockedCache." + cache_key
        failures = _readiness_expiry_failures(mutated)
        if expected not in failures:
            raise AssertionError(f"cache generation mutation did not reject for {cache_key}: {failures!r}")
        checked += 1

    outside_lock = _replace_once_in_member(source, METHOD_SIGNATURE, "val existing = if (markerFile.isFile)", "")
    outside_lock = _replace_once_in_member(
        outside_lock,
        METHOD_SIGNATURE,
        'java.io.RandomAccessFile(lockFile, "rw").use { lockHandle ->',
        'val existing = if (markerFile.isFile); java.io.RandomAccessFile(lockFile, "rw").use { lockHandle ->',
    )
    failures = _readiness_expiry_failures(outside_lock)
    if not any(
        item.startswith("readiness-expiry-locked-revalidation-or-commit-stage-missing:val existing")
        for item in failures
    ):
        raise AssertionError("marker reread moved outside the lock was not rejected at the marker-read gate")
    checked += 1

    zero_atomic = _replace_once_in_member(source, METHOD_SIGNATURE, "val atomic = android.util.AtomicFile(markerFile)", "")
    if not any(item.startswith("readiness-expiry-must-have-one-locked-marker-commit:") for item in _readiness_expiry_failures(zero_atomic)):
        raise AssertionError("zero AtomicFile constructor mutation was accepted")
    checked += 1

    duplicate_atomic = _replace_once_in_member(
        source,
        METHOD_SIGNATURE,
        "val atomic = android.util.AtomicFile(markerFile)",
        "val atomic = android.util.AtomicFile(markerFile); val duplicateAtomic = android.util.AtomicFile(markerFile)",
    )
    if not any(item.startswith("readiness-expiry-must-have-one-locked-marker-commit:") for item in _readiness_expiry_failures(duplicate_atomic)):
        raise AssertionError("duplicate AtomicFile constructor mutation was accepted")
    checked += 1

    atomic_outside_lock = _replace_once_in_member(source, METHOD_SIGNATURE, "val atomic = android.util.AtomicFile(markerFile)", "")
    atomic_outside_lock = _replace_once_in_member(
        atomic_outside_lock,
        METHOD_SIGNATURE,
        'java.io.RandomAccessFile(lockFile, "rw").use { lockHandle ->',
        'val atomic = android.util.AtomicFile(markerFile); java.io.RandomAccessFile(lockFile, "rw").use { lockHandle ->',
    )
    failures = _readiness_expiry_failures(atomic_outside_lock)
    if not any(
        item.startswith("readiness-expiry-locked-revalidation-or-commit-stage-missing:val atomic =")
        for item in failures
    ):
        raise AssertionError("AtomicFile construction moved outside the marker lock was not rejected")
    checked += 1
    return checked


def readiness_expiry_preflight_errors(source_path: Path) -> list[str]:
    try:
        source = source_path.read_text(encoding="utf-8")
    except OSError as error:
        return [f"{source_path}: unable to read MainActivity expiry source: {error}"]
    try:
        checked = _run_mutation_fixtures(source)
        identity_checked = _identity_guard_semantic_fixtures()
    except AssertionError as error:
        return [f"FAIL_HARNESS_ASSERT readiness-expiry/identity preflight fixture failure: {error}"]
    embedded_errors = _embedded_expiry_checker_errors()
    if embedded_errors:
        return ["FAIL_HARNESS_ASSERT embedded startup expiry checker: " + repr(embedded_errors)]
    readiness_path = ROOT / "app/src/main/java/vn/nongquangvinh/nqvbrowser/AcceptanceSnapshotReadinessContract.kt"
    try:
        readiness_source = readiness_path.read_text(encoding="utf-8")
    except OSError as error:
        return [f"FAIL_HARNESS_ASSERT readiness identity source unreadable: {error}"]
    identity_errors = validate_identity_guard_source(
        readiness_source,
        "fun validate(",
        "private fun identityMatches("
    )
    if identity_errors:
        return ["FAIL_HARNESS_ASSERT readiness identity guard: " + repr(identity_errors)]
    print(
        "[preflight][readiness-expiry] PASS "
        f"valid implementation + {checked} expiry mutations + {identity_checked} identity-helper fixtures; "
        "embedded startup expiry checker follows Activity/tab rebase and rejects stale owner guards."
    )
    return []


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--source",
        default="app/src/main/java/vn/nongquangvinh/nqvbrowser/MainActivity.kt",
    )
    arguments = parser.parse_args()
    errors = readiness_expiry_preflight_errors(Path(arguments.source))
    if errors:
        for error in errors:
            print(error)
        raise SystemExit(1)
