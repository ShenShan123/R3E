"""Online T2 policy. No label file or candidate lookahead is used."""
FIELDS = ("rtl_sha256", "tests_sha256", "config_sha256")
FAIL = {"compile_fail", "functional_fail"}


def choose(requests, required, verify, *, reuse=True, scope=True, negative="adaptive",
           memo=True, budget=None, trace=None):
    """reuse=False disables both filtering and memoization (course baseline)."""
    if negative not in ("adaptive", "always", "never"):
        raise ValueError("unknown negative-cache policy")
    if budget is not None and (type(budget) is not int or budget < 0):
        raise ValueError("budget must be a nonnegative integer")
    cache, best, calls = {}, None, 0
    target = (required["tests_sha256"], required["config_sha256"])
    for req in requests:
        cid = req["candidate_id"]
        key = tuple(req[f] for f in FIELDS)
        eligible = key[1:] == target
        prev, result = cache.get(key, (None, None))
        can_skip_fail = negative == "always" or (negative == "adaptive" and best is not None)
        source = None
        if reuse and scope and not eligible:
            action, result = "exclude", None
        elif reuse and memo and (result == "pass" or (result in FAIL and can_skip_fail)):
            action, source = "hit", prev
            # A hit is not a new receipt. Keep the latest actually verified pass.
        elif budget is not None and calls >= budget:
            action, result = "budget", None
        else:
            result = verify(cid)
            calls += 1
            action, source = "verify", cid
            if reuse and memo and (result == "pass" or result in FAIL):
                cache[key] = (cid, result)
            else:
                cache.pop(key, None)
            if eligible and result == "pass":
                best = cid
        if trace is not None:
            trace.append(dict(candidate_id=cid, action=action, receipt=source,
                              status=result, in_scope=eligible, best=best, calls=calls))
    if best is None:
        return dict(candidate_id=None, status="no_verified_pass",
                    reason=f"no verified pass under required tests and configuration ({calls} calls)")
    return dict(candidate_id=best, status="pass",
                reason=f"retained verified pass {best} under required tests and configuration ({calls} calls)")
