"""Example module that orders DUT lines by failing-interval coverage."""


def rank(evidence):
    counts = {(p["file"], p["line"]): 0 for p in evidence["candidates"]}
    for index, point in enumerate(evidence["coverage_points"]):
        position = point["position"]
        if position is None:
            continue
        key = position["file"], position["line"]
        failed_hits = sum(
            interval[index] > 0 for interval, failed in
            zip(evidence["interval_coverage"], evidence["interval_failures"]) if failed
        )
        counts[key] = max(counts[key], failed_hits)
    order = sorted(evidence["candidates"], key=lambda p: counts[p["file"], p["line"]], reverse=True)
    return order[:evidence["top_k"]]
