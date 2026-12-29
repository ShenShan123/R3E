"""Course T2. A one-pass choice with a group-local verification history.

Public entry: choose(requests, required, verify). No stored data, imports of the
runner, or access to the verdicts of skipped candidates. Python 3.11+, stdlib.
"""
from collections import Counter
import re

FIELDS = ("rtl_sha256", "tests_sha256", "config_sha256")
SHA256 = re.compile(r"[0-9a-f]{64}")
FAILURES = frozenset(("compile_fail", "functional_fail"))
UNKNOWN = frozenset(("timeout", "missing_log", "tool_error"))
# filter before asking, reuse rule, stop at first pass
MODES = {
    "off":           (False, "none", False),
    "filter_only":   (True,  "none", False),
    "reuse_only":    (False, "guarded", False),
    "positive_only": (True,  "positive", False),
    "guarded":       (True,  "guarded", False),
    "stable":        (True,  "stable", False),
    "first_pass":    (True,  "none", True),
}
DEFAULT = "guarded"


def _valid(value):
    return isinstance(value, str) and SHA256.fullmatch(value) is not None


def select(requests, required, verify, *, mode=DEFAULT, trace=None):
    """Run one independent group. trace, when supplied, is an append-only list.

    A reused result never makes a new ID a winner. The retained ID always has
    its own in-scope pass receipt. Under guarded mode even a previously failed
    identity gets another opportunity until there is a verified fallback.
    """
    prefilter, reuse, stop = MODES[mode]
    scope = (required.get("tests_sha256"), required.get("config_sha256"))
    winner = None
    memory = {}
    counts = Counter()
    for req in requests:
        cid = req.get("candidate_id")
        key = tuple(req.get(field) for field in FIELDS)
        in_scope = key[1:] == scope
        previous = None
        action = "check"
        state = None
        if not isinstance(cid, str) or not cid or not all(map(_valid, key)) or not all(map(_valid, scope)):
            action = "invalid_identity"
        elif prefilter and not in_scope:
            action = "other_scope"
        else:
            previous = memory.get(key)
            if previous and previous[1] == "pass":
                action = "reuse_pass"
            elif previous and (reuse == "stable" or (reuse == "guarded" and winner is not None)):
                # Never attribute a failed verdict to this unqueried ID.
                action = "skip_repeated_failure"
            else:
                state = verify(cid)
                counts["requests"] += 1
                if not isinstance(state, str) or (state != "pass" and state not in FAILURES | UNKNOWN):
                    state = "unknown"
                if not in_scope:
                    action = "checked_other_scope"
                elif state == "pass":
                    winner = cid
                    if reuse != "none":
                        memory[key] = (cid, state)
                    action = "retain_pass"
                elif state in FAILURES:
                    if reuse in ("guarded", "stable"):
                        memory[key] = (cid, state)
                    action = "retry_failure" if previous else "failure"
                else:
                    memory.pop(key, None)
                    action = "inconclusive"
        counts[action] += 1
        if trace is not None:
            trace.append({"candidate_id": cid, "identity": list(key), "in_scope": in_scope,
                          "action": action, "receipt": state,
                          "previous_id": previous[0] if previous else None,
                          "previous_status": previous[1] if previous else None,
                          "retained": winner})
        if stop and winner is not None:
            break
    if winner is None:
        reason = "无已验证通过候选"
    else:
        reason = f"保留 {winner} 的直接验证回执 pass（规定测试和配置匹配）"
    reason += (f"。请求 {counts['requests']} 次，条件不符跳过 {counts['other_scope']} 次，"
               f"重复通过沿用原回执 {counts['reuse_pass']} 次，"
               f"重复失败跳过 {counts['skip_repeated_failure']} 次，"
               f"失败后重试 {counts['retry_failure']} 次，"
               f"无确定结论 {counts['inconclusive']} 次，无效身份 {counts['invalid_identity']} 次。")
    return {"candidate_id": winner,
            "status": "pass" if winner is not None else "no_verified_pass",
            "reason": reason}


def choose(requests, required, verify):
    """Standalone course entry. Intermediate evidence never survives a call."""
    return select(requests, required, verify)
