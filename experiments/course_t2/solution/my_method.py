"""Candidate selection with scope filtering, identity-based reuse, and rollback.

The entry point required by ``replay.py`` is ``choose(requests, required, verify)``.

Default policy
--------------
1. A candidate whose tests/config hashes differ from ``required`` is never
   verified and can never be accepted (it is out of scope).
2. A conclusive verdict (pass / compile_fail / functional_fail) is reused only
   when the full identity (rtl_sha256, tests_sha256, config_sha256) matches an
   earlier verified candidate. Unknown verdicts (timeout, missing_log,
   tool_error) are never accepted and are not cached, because they can be
   transient and should be re-checked on a later request.
3. The latest in-scope candidate with a verified pass is remembered. Later
   failures or unknowns never erase it, so the strategy can always fall back
   to an earlier verified candidate.

Ablation switches (environment variables)
-----------------------------------------
``T2_POLICY=baseline``        restore the course's latest_verified baseline.
``T2_REUSE_CONCLUSIVE=0``     disable identity-based verdict reuse.
``T2_SKIP_OUT_OF_SCOPE=0``    verify out-of-scope candidates as well (their
                              passes are still never accepted).

``choose_with_policy`` exposes the same two switches directly for unit tests
without touching the environment.
"""

import os

# Only deterministic verdicts are cached. Unknown outcomes must stay retryable.
REUSABLE_VERDICTS = frozenset({"pass", "compile_fail", "functional_fail"})
_FALSE_VALUES = frozenset({"0", "false", "no", "off"})


def _env_enabled(name, default=True):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() not in _FALSE_VALUES


def _active_policy():
    """Return (reuse_conclusive, skip_out_of_scope) for the current process."""
    if os.environ.get("T2_POLICY", "").strip().lower() == "baseline":
        return False, False
    return (
        _env_enabled("T2_REUSE_CONCLUSIVE", True),
        _env_enabled("T2_SKIP_OUT_OF_SCOPE", True),
    )


def _decision(candidate_id, status, reason):
    return {"candidate_id": candidate_id, "status": status, "reason": reason}


def _in_required_scope(request, required):
    """Tests and tool configuration define the acceptance scope."""
    return (
        request["tests_sha256"] == required["tests_sha256"]
        and request["config_sha256"] == required["config_sha256"]
    )


def _full_identity(request):
    """A verdict may only be reused for this exact three-hash key."""
    return (
        request["rtl_sha256"],
        request["tests_sha256"],
        request["config_sha256"],
    )


def latest_verified_baseline(requests, required, verify):
    """Course baseline: verify every candidate, keep the latest in-scope pass."""
    best = None
    for request in requests:
        candidate_id = request["candidate_id"]
        status = verify(candidate_id)
        if status == "pass" and _in_required_scope(request, required):
            best = candidate_id
    if best is not None:
        return _decision(
            best,
            "pass",
            "baseline: latest pass under the required tests and configuration",
        )
    return _decision(
        None,
        "no_verified_pass",
        "baseline: no passing candidate under the required conditions",
    )


def choose_with_policy(
    requests,
    required,
    verify,
    *,
    reuse_conclusive=True,
    skip_out_of_scope=True,
):
    """Run the candidate manager with explicit ablation switches.

    ``verify`` is called strictly in request order, which is required by the
    replay runner. ``reuse_conclusive`` only affects conclusive verdicts;
    timeout / missing_log / tool_error verdicts are always re-checked.
    """
    best = None
    conclusive = {}  # full identity -> reusable conclusive verdict
    verify_calls = 0
    reused = 0
    skipped = 0

    for request in requests:
        candidate_id = request["candidate_id"]

        if not _in_required_scope(request, required):
            if skip_out_of_scope:
                skipped += 1
                continue
            # Ablation: pay for the request but never accept an out-of-scope pass.
            verify(candidate_id)
            verify_calls += 1
            continue

        identity = _full_identity(request)
        if reuse_conclusive and identity in conclusive:
            status = conclusive[identity]
            reused += 1
        else:
            status = verify(candidate_id)
            verify_calls += 1
            if status in REUSABLE_VERDICTS:
                conclusive[identity] = status

        # A later pass replaces the remembered candidate; failures/unknowns
        # deliberately do not clear it, which provides rollback.
        if status == "pass":
            best = candidate_id

    evidence = (
        f"verify_calls={verify_calls}, reused={reused}, "
        f"skipped_out_of_scope={skipped}"
    )
    if best is not None:
        return _decision(
            best,
            "pass",
            "latest in-scope pass with verified rollback; " + evidence,
        )
    return _decision(
        None,
        "no_verified_pass",
        "no in-scope verified pass; " + evidence,
    )


def choose(requests, required, verify):
    """Entry point loaded by ``replay.py compare --impl``."""
    reuse, skip = _active_policy()
    if not reuse and not skip:
        return latest_verified_baseline(requests, required, verify)
    return choose_with_policy(
        requests,
        required,
        verify,
        reuse_conclusive=reuse,
        skip_out_of_scope=skip,
    )
