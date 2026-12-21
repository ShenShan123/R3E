"""Independent course T2 selector. Only verify() supplies candidate outcomes."""


def choose(requests, required, verify):
    """Preserve one proven candidate using the shortest safe verification prefix."""
    return _select(requests, required, verify, stop_at_pass=True)


def choose_latest(requests, required, verify):
    """Optional comparison: keep testing new versions and fall back to a real pass."""
    return _select(requests, required, verify, stop_at_pass=False)


def _select(requests, required, verify, *, stop_at_pass):
    scope = required["tests_sha256"], required["config_sha256"]
    # Group-local mapping from complete identity to the last *direct* receipt.
    receipts = {}
    unchecked = {}
    kept = None
    trace = []
    checked_after_pass = 0
    for row in requests:
        cid = row["candidate_id"]
        tests, config = row["tests_sha256"], row["config_sha256"]
        if (tests, config) != scope:
            mismatch = "、".join(field for field, a, b in
                                (("测试", tests, scope[0]), ("配置", config, scope[1])) if a != b)
            trace.append(f"{cid} {mismatch}不符，未请求")
            continue

        key = row["rtl_sha256"], tests, config
        previous = receipts.get(key)
        if previous is not None and previous[1] == "pass":
            # Never stamp a new ID as passed based on another ID's receipt.
            trace.append(f"{cid} 与 {previous[0]} 三项身份相同，保留原通过回执，未请求")
            continue
        if kept is not None and stop_at_pass:
            # Read only metadata after stopping. Never infer unobserved outcomes.
            if previous is not None:
                trace.append(f"{cid} 与 {previous[0]} 三项身份相同，已停止验证，未请求")
            elif key in unchecked:
                trace.append(f"{cid} 与 {unchecked[key]} 三项身份相同，两者均未请求")
            else:
                unchecked[key] = cid
                trace.append(f"{cid} 已停止验证，未请求")
            continue

        # A repeated negative or inconclusive observation can be followed by
        # the only pass in this sequence. It cannot safely rule out this ID.
        status = verify(cid)
        receipts[key] = cid, status
        if previous is None:
            trace.append(f"{cid} {status}")
        else:
            trace.append(f"{cid} 与 {previous[0]} 三项身份相同，前次 {previous[1]}，复查 {status}")
        if status == "pass":
            kept = cid
            checked_after_pass = 0
        elif kept is not None:
            checked_after_pass += 1

    if kept is None:
        conclusion = "无已验证通过候选"
    elif stop_at_pass:
        conclusion = f"保留首个符合条件且直接验证通过的 {kept}，停止后续验证"
    elif checked_after_pass:
        conclusion = f"后续验证未通过或无结论，回退到直接验证通过的 {kept}"
    else:
        conclusion = f"保留最近直接验证通过的 {kept}"
    return {"candidate_id": kept, "status": "pass" if kept is not None else "no_verified_pass",
            "reason": "。".join([conclusion, *trace])}
