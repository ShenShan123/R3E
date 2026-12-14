"""Scope-aware, budgeted candidate selection backed by verification receipts.

Only the callback supplies verdicts. A passing decision names its actually
verified source, and each invocation owns its evidence ledger. Failures and
unknown outcomes remain retryable by default. reserve_novel is a batch policy:
with a finite budget it examines future visible identities, never verdicts,
to reserve opportunities for previously untried identities. fifo is the
streaming comparison. No finite-budget policy guarantees future pass discovery.

The course entry point reads only the adjacent student_config.json. An absent
file enables standalone defaults; malformed configuration fails explicitly.
Use choose_with_options for experiments independent of configuration files.
"""

from collections import Counter
import json
from pathlib import Path
from typing import Callable, Mapping, Sequence


DEFAULT_CONFIG_PATH = Path(__file__).resolve().with_name("student_config.json")
IDENTITY_FIELDS = ("rtl_sha256", "tests_sha256", "config_sha256")
STATUSES = frozenset({"pass", "compile_fail", "functional_fail", "timeout", "missing_log", "tool_error"})
REUSABLE_STATUSES = frozenset({"pass", "compile_fail", "functional_fail"})
DEFAULT_CACHE_ENABLED = True
DEFAULT_CACHE_FAILURES = False
DEFAULT_CONFIG = {
    "schema_version": 2,
    "scope_filter": True,
    "cache_enabled": DEFAULT_CACHE_ENABLED,
    "cache_failures": DEFAULT_CACHE_FAILURES,
    "max_verifications": None,
    "retry_policy": "reserve_novel",
}


def _validated_config(values):
    if not isinstance(values, dict):
        raise ValueError("configuration must be a JSON object")
    unknown = set(values) - set(DEFAULT_CONFIG)
    if unknown:
        raise ValueError(f"unknown configuration keys: {sorted(unknown)}")
    if type(values.get("schema_version")) is not int or values["schema_version"] != 2:
        raise ValueError("schema_version must be the integer 2")
    result = dict(DEFAULT_CONFIG)
    result.update(values)
    for key in ("scope_filter", "cache_enabled", "cache_failures"):
        if type(result[key]) is not bool:
            raise ValueError(f"{key} must be a boolean")
    budget = result["max_verifications"]
    if budget is not None and (type(budget) is not int or budget < 0):
        raise ValueError("max_verifications must be null or a nonnegative integer")
    if type(result["retry_policy"]) is not str or result["retry_policy"] not in {"fifo", "reserve_novel"}:
        raise ValueError("retry_policy must be 'fifo' or 'reserve_novel'")
    return result


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate configuration key: {key}")
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError(f"invalid JSON constant: {value}")


def load_config(path=None):
    """Read strict schema v2 options, with the default file beside this module.

    A present file requires schema_version=2; omitted known options use defaults.
    Only a missing file falls back. Invalid JSON, duplicate/unknown keys, invalid
    types and unreadable files are never silently ignored.
    """
    config_path = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    try:
        content = config_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return dict(DEFAULT_CONFIG)
    values = json.loads(content, object_pairs_hook=_unique_object, parse_constant=_reject_constant)
    return _validated_config(values)


def choose_with_options(
    requests: Sequence[Mapping[str, str]],
    required: Mapping[str, str],
    verify: Callable[[str], str],
    *,
    scope_filter: bool = True,
    cache_enabled: bool = DEFAULT_CACHE_ENABLED,
    cache_failures: bool = DEFAULT_CACHE_FAILURES,
    max_verifications: int | None = None,
    retry_policy: str = "reserve_novel",
    observer: Callable[[dict], None] | None = None,
) -> dict[str, str | None]:
    """Select using explicit options; this function never reads configuration.

    Calls follow input order and never exceed max_verifications. Cache lookup
    precedes budget checks, retaining pass evidence after budget exhaustion.
    By default only passes are reused; other outcomes remain retryable when
    budget permits. Failure caching is an explicit experiment requiring stable
    conclusive results per full identity.

    With a finite budget, reserve_novel defers a retry iff remaining budget is
    no larger than the number of future unattempted distinct identities. It
    uses an O(n) metadata prepass and O(u) ledger/counter storage. FIFO does no
    prepass. Reservation can miss a recovering duplicate that FIFO discovers.
    An optional observer receives one JSON-serializable event per candidate.
    """
    _validated_config({
        "schema_version": 2,
        "scope_filter": scope_filter,
        "cache_enabled": cache_enabled,
        "cache_failures": cache_failures,
        "max_verifications": max_verifications,
        "retry_policy": retry_policy,
    })
    if observer is not None and not callable(observer):
        raise ValueError("observer must be callable or None")

    required_scope = (required["tests_sha256"], required["config_sha256"])
    reserve = max_verifications is not None and retry_policy == "reserve_novel"
    remaining = Counter()
    if reserve:
        for request in requests:
            key = tuple(request[field] for field in IDENTITY_FIELDS)
            if not scope_filter or key[1:] == required_scope:
                remaining[key] += 1
    future_unattempted = set(remaining)

    # Absence means unseen. A nonreusable receipt is retryable, not proof of
    # permanent failure. Reusable receipts carry their actual verified source.
    ledger: dict[tuple[str, ...], tuple[str, str]] = {}
    best: tuple[str, str, bool] | None = None
    spent = cache_hits = scope_skips = budget_skips = reserve_skips = 0

    def emit(action, candidate_id, key, in_scope, status=None, receipt_source=None):
        if observer is not None:
            observer({
                "action": action,
                "candidate_id": candidate_id,
                "receipt_source": receipt_source,
                "status": status,
                "spent": spent,
                "identity": list(key),
                "in_scope": in_scope,
                "future_novel": len(future_unattempted) if reserve else None,
            })

    for request in requests:
        candidate_id = request["candidate_id"]
        key = tuple(request[field] for field in IDENTITY_FIELDS)
        in_scope = key[1:] == required_scope
        if scope_filter and not in_scope:
            scope_skips += 1
            emit("scope_skip", candidate_id, key, in_scope)
            continue

        # Count strictly later opportunities. Future copies of the current key
        # cease to be novel as soon as that key has actually been attempted.
        if reserve:
            remaining[key] -= 1
            if remaining[key] == 0:
                del remaining[key]
                future_unattempted.discard(key)

        previous = ledger.get(key)
        reused = bool(cache_enabled and previous is not None and (
            previous[0] == "pass" or (cache_failures and previous[0] in REUSABLE_STATUSES)))
        if reused:
            status, receipt_source = previous
            cache_hits += 1
            emit("cache_hit", candidate_id, key, in_scope, status, receipt_source)
        else:
            if max_verifications is not None and spent >= max_verifications:
                budget_skips += 1
                emit("budget_skip", candidate_id, key, in_scope)
                continue
            if reserve and previous is not None and max_verifications - spent <= len(future_unattempted):
                reserve_skips += 1
                emit("reserve_skip", candidate_id, key, in_scope)
                continue
            spent += 1
            status = verify(candidate_id)
            if status not in STATUSES:
                raise ValueError(f"unsupported verification status: {status!r}")
            receipt_source = candidate_id
            ledger[key] = (status, receipt_source)
            future_unattempted.discard(key)
            emit("verify", candidate_id, key, in_scope, status, receipt_source)

        if status == "pass" and in_scope:
            best = (receipt_source, candidate_id, reused)

    counts = (
        f"verification requests={spent}; complete-identity cache hits={cache_hits}; "
        f"scope skips={scope_skips}; budget skips={budget_skips}; "
        f"reserved retries={reserve_skips}; max_verifications={max_verifications}; retry_policy={retry_policy}"
    )
    if best is None:
        return {
            "candidate_id": None,
            "status": "no_verified_pass",
            "reason": f"no verified passing candidate under the required tests/configuration; {counts}",
        }

    receipt_source, latest_identity_candidate, reused = best
    evidence = (
        f"reused pass receipt from {receipt_source} for {latest_identity_candidate} with identical RTL/tests/configuration"
        if reused else f"pass receipt obtained by verifying {receipt_source}"
    )
    return {
        "candidate_id": receipt_source,
        "status": "pass",
        "reason": f"verified source {receipt_source} for the latest encountered identity with pass evidence; {evidence}; {counts}",
    }


def choose(requests, required, verify):
    """Course entry point: read adjacent validated options for this invocation."""
    options = load_config()
    options.pop("schema_version")
    return choose_with_options(requests, required, verify, **options)


def choose_conclusive(requests, required, verify):
    """Legacy experiment: cache stable failures, without scope filtering.

    A failure followed by a pass with identical hashes violates this stability
    assumption and can lose a passing result. This is never enabled by default.
    """
    return choose_with_options(requests, required, verify, scope_filter=False,
                               cache_enabled=True, cache_failures=True,
                               max_verifications=None, retry_policy="fifo")


def choose_uncached(requests, required, verify):
    """Official latest-pass comparison: verify every candidate without a cap."""
    return choose_with_options(requests, required, verify, scope_filter=False,
                               cache_enabled=False, cache_failures=False,
                               max_verifications=None, retry_policy="fifo")
