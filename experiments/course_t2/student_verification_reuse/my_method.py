"""Scope-aware, risk-tiered RTL verification reuse, rollback, and budgeting."""

from collections import Counter

COMPILATION_FAILURES = frozenset({"compile_fail"})
FUNCTIONAL_FAILURES = frozenset({"functional_fail"})
CONCLUSIVE_FAILURES = COMPILATION_FAILURES | FUNCTIONAL_FAILURES
UNKNOWN_VERDICTS = frozenset({"timeout", "missing_log", "tool_error"})
VALID_FAILURE_MODES = frozenset({"always", "guarded", "compile_only", "never"})
VALID_BUDGET_POLICIES = frozenset({"fifo", "reserve_novel"})


def _recommend_next(observations):
    """Recommend the highest-priority candidate to try next when no pass exists.

    Priority order (using only information legitimately observed during the run):
    1. Latest in-scope unknown (timeout/missing_log/tool_error): transient retry.
    2. Latest in-scope functional_fail: compiled cleanly, closest to functional fix.
    3. Latest out-of-scope candidate (unverified or passed under another scope).
    4. Latest in-scope compile_fail: needs syntax/elaboration fix first.
    """
    tiers = (
        ("in_scope_unknown", lambda o: o["in_scope"] and o["status"] in UNKNOWN_VERDICTS),
        ("in_scope_functional_fail", lambda o: o["in_scope"] and o["status"] == "functional_fail"),
        ("out_of_scope_candidate", lambda o: not o["in_scope"]),
        ("in_scope_compile_fail", lambda o: o["in_scope"] and o["status"] == "compile_fail"),
    )
    for tier_name, predicate in tiers:
        for obs in reversed(observations):
            if predicate(obs):
                return obs["candidate_id"], tier_name
    return None, None


def choose_with_policy(
    requests,
    required,
    verify,
    *,
    skip_out_of_scope=True,
    reuse_results=True,
    failure_cache="always",
    max_verifications=None,
    budget_policy="reserve_novel",
    trace=None,
):
    """Select the latest passing RTL design under the required validation scope.

    Parameters
    ----------
    skip_out_of_scope : bool
        Skip verification requests whose (tests_sha256, config_sha256) differ
        from ``required``. Out-of-scope candidates can never be accepted.
    reuse_results : bool
        Enable group-local caching for matching (rtl, tests, config) identities.
    failure_cache : {"always", "guarded", "compile_only", "never"}
        Risk-tiered failure reuse policy when ``reuse_results`` is True:
        - "always": reuse pass, compile_fail, and functional_fail.
        - "guarded": reuse pass and compile_fail unconditionally; reuse
          functional_fail only after an in-scope verified pass already exists.
        - "compile_only": reuse pass and compile_fail; always retry functional_fail.
        - "never": reuse pass only; retry all failures.
    max_verifications : int | None
        Optional hard cap on ``verify()`` calls within this sequence.
    budget_policy : {"fifo", "reserve_novel"}
        Under a finite budget, "reserve_novel" skips retrying an already-seen
        identity whenever remaining budget is needed for untried future in-scope
        identities (inspecting only hashes, never verdicts).
    trace : list | None
        Optional append-only list receiving per-candidate decision dictionaries.
    """
    if failure_cache not in VALID_FAILURE_MODES:
        raise ValueError(f"unsupported failure_cache mode: {failure_cache}")
    if budget_policy not in VALID_BUDGET_POLICIES:
        raise ValueError(f"unsupported budget_policy: {budget_policy}")
    if max_verifications is not None and (
        type(max_verifications) is not int or max_verifications < 0
    ):
        raise ValueError("max_verifications must be None or a nonnegative int")

    required_scope = (required["tests_sha256"], required["config_sha256"])
    # key -> (verdict, direct_witness_id) for reusable conclusions
    receipts = {}
    # Identities that have been queried at least once (including unknown/fail)
    seen_identities = set()
    best = None
    rejections = Counter()
    observations = []
    trailing_count = 0
    last_rejection = ""
    calls = 0

    def can_reuse_verdict(verdict):
        if verdict == "pass":
            return True
        if verdict == "compile_fail":
            return failure_cache in ("always", "guarded", "compile_only")
        if verdict == "functional_fail":
            return failure_cache == "always" or (
                failure_cache == "guarded" and best is not None
            )
        return False

    total = len(requests)
    for idx, request in enumerate(requests):
        candidate = request["candidate_id"]
        scope = (request["tests_sha256"], request["config_sha256"])
        in_scope = scope == required_scope
        key = (request["rtl_sha256"], *scope)

        if skip_out_of_scope and not in_scope:
            action = "skipped_out_of_scope"
            verdict = "out_of_scope_skipped"
            witness = None
            rejections[verdict] += 1
            trailing_count += 1
            last_rejection = f"{candidate}: {verdict}"
            observations.append(
                {"candidate_id": candidate, "in_scope": False, "status": verdict}
            )
            if trace is not None:
                trace.append(
                    {
                        "candidate_id": candidate,
                        "action": action,
                        "witness": witness,
                        "status": verdict,
                        "in_scope": False,
                        "calls": calls,
                    }
                )
            continue

        cached = receipts.get(key) if reuse_results else None
        if cached is not None and can_reuse_verdict(cached[0]):
            verdict, witness = cached
            action = "reused"
            reason = (
                f"{candidate} reused the result of {witness} for matching RTL, tests and "
                "configuration. Returning the directly verified candidate."
            )
        else:
            # Finite-budget check before issuing a verification request
            skip_for_budget = False
            budget_label = "budget_exhausted"
            if max_verifications is not None:
                remaining_budget = max_verifications - calls
                if remaining_budget <= 0:
                    skip_for_budget = True
                elif budget_policy == "reserve_novel" and key in seen_identities:
                    # Count distinct untried future in-scope identities (hashes only)
                    future_novel = set()
                    for nxt in requests[idx + 1 :]:
                        nxt_scope = (nxt["tests_sha256"], nxt["config_sha256"])
                        if skip_out_of_scope and nxt_scope != required_scope:
                            continue
                        nxt_key = (nxt["rtl_sha256"], *nxt_scope)
                        if nxt_key not in seen_identities and nxt_key != key:
                            future_novel.add(nxt_key)
                    if remaining_budget <= len(future_novel):
                        skip_for_budget = True
                        budget_label = "budget_reserved_for_novel"

            if skip_for_budget:
                action = budget_label
                verdict = budget_label
                witness = None
                rejections[budget_label] += 1
                trailing_count += 1
                last_rejection = f"{candidate}: {budget_label}"
                observations.append(
                    {"candidate_id": candidate, "in_scope": in_scope, "status": verdict}
                )
                if trace is not None:
                    trace.append(
                        {
                            "candidate_id": candidate,
                            "action": action,
                            "witness": witness,
                            "status": verdict,
                            "in_scope": in_scope,
                            "calls": calls,
                        }
                    )
                continue

            verdict = verify(candidate)
            calls += 1
            seen_identities.add(key)
            witness = candidate
            action = "verified"
            reason = f"Direct verification of {candidate} under the required scope."
            if reuse_results and verdict in ("pass", "compile_fail", "functional_fail"):
                receipts[key] = (verdict, witness)
            elif verdict in UNKNOWN_VERDICTS:
                # Unknown results never enter the cache and never overwrite a conclusive entry
                pass

        observations.append(
            {"candidate_id": candidate, "in_scope": in_scope, "status": verdict}
        )
        if verdict == "pass" and in_scope:
            best = {"candidate_id": witness, "status": "pass", "reason": reason}
            trailing_count = 0
        else:
            label = verdict if in_scope else f"out_of_scope_{verdict}"
            rejections[label] += 1
            trailing_count += 1
            last_rejection = f"{candidate}: {label}"

        if trace is not None:
            trace.append(
                {
                    "candidate_id": candidate,
                    "action": action,
                    "witness": witness,
                    "status": verdict,
                    "in_scope": in_scope,
                    "calls": calls,
                }
            )

    if best is not None:
        if trailing_count:
            best["reason"] += (
                f" Retained after {trailing_count} later non-qualifying result(s). "
                f"Latest: {last_rejection}."
            )
        return best

    detail = ", ".join(f"{label}={count}" for label, count in sorted(rejections.items()))
    detail_text = f"{detail}." if detail else "No candidates."
    rec_cid, rec_tier = _recommend_next(observations)
    rec_text = (
        f" Suggested next retry: {rec_cid} ({rec_tier})."
        if rec_cid is not None
        else ""
    )
    return {
        "candidate_id": None,
        "status": "no_verified_pass",
        "reason": f"No passing result under the required scope. {detail_text}{rec_text}",
    }


def choose(requests, required, verify, *, reuse_results=True):
    """Course scorer entry point.

    Default policy enables out-of-scope pre-filtering and full conclusive
    identity reuse. Setting ``reuse_results=False`` restores the exact course
    baseline (latest_verified) behavior.
    """
    return choose_with_policy(
        requests,
        required,
        verify,
        skip_out_of_scope=reuse_results,
        reuse_results=reuse_results,
        failure_cache="always" if reuse_results else "never",
    )
