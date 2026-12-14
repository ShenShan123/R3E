"""Portable v2 experiments using the unchanged course scorer and visible policies.

Run from the repository root with Python 3.11+. Matplotlib is only required for
figures. No simulator, compiler, model call, network, or teacher holdout is used.
"""

import argparse
import copy
import csv
from functools import partial
import hashlib
import importlib.util
import json
from pathlib import Path
import platform
import random
import re
import statistics
import sys


ROOT = Path(__file__).resolve().parents[1]
COURSE = ROOT / "experiments/course_t2"
METRICS = ("accepted", "false_accept", "lost_pass", "verification_requests",
           "repeated_identity_requests", "strategy_errors")
ACTIONS = ("verify", "cache_hit", "scope_skip", "budget_skip", "reserve_skip")
COLORS = {"official_latest": "#666666", "fifo_00": "#777777",
          "scope_only": "#D18F22", "cache_only": "#4389BF", "full": "#208B70",
          "full_fifo": "#4389BF", "full_reserve": "#208B70"}
ABSOLUTE = re.compile(r"(?i)(?:[a-z]:[\\/]|\\\\[^\\\s]+\\|(?:^|[\s=\"'])/[a-z0-9_.~-]+(?:/|$))")


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    sys.path.insert(0, str(ROOT))
    spec.loader.exec_module(module)
    return module


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def portable_ref(path, role):
    path = path.resolve()
    try:
        return {"role": role, "path": path.relative_to(ROOT.resolve()).as_posix(),
                "sha256": sha256(path) if path.is_file() else None}
    except ValueError:
        return {"role": role, "path": None, "external_content_sha256": sha256(path) if path.is_file() else None}


def audit_value(value, location="root"):
    if isinstance(value, dict):
        for key, item in value.items():
            audit_value(str(key), location + ".key")
            audit_value(item, location + "." + str(key))
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            audit_value(item, location + f"[{index}]")
    elif isinstance(value, str) and ABSOLUTE.search(value):
        raise AssertionError(f"absolute machine path in portable data at {location}")


def write_json(path, value):
    audit_value(value)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_csv(path, rows, columns=None):
    audit_value(rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    if columns is None:
        columns = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def signature(rows):
    return [(row["group_id"], row["decision"]["candidate_id"], row["decision"]["status"],
             *(row[key] for key in METRICS if key != "strategy_errors"), row["verification_order"])
            for row in rows]


def options(scope=False, cache=False, cap=None, retry="fifo"):
    return {"scope_filter": scope, "cache_enabled": cache, "cache_failures": False,
            "max_verifications": cap, "retry_policy": retry}


def by_origin(replay, rows):
    return {origin: replay.summarize([row for row in rows if row["origin"] == origin])
            for origin in sorted({row["origin"] for row in rows})}


def run_policy(replay, student, groups, opts, collect_trace=True):
    rows, traces = [], []
    for group in groups:
        events, callback_ids = [], []

        def observed(requests, required, verify):
            # The policy is given only the official visible projections.
            assert all(set(row) == {"candidate_id", *replay.IDENTITY} for row in requests)
            before = copy.deepcopy((requests, required))

            def counted(cid):
                callback_ids.append(cid)
                return verify(cid)

            choice = student.choose_with_options(requests, required, counted,
                                                 **opts, observer=events.append if collect_trace else None)
            assert (requests, required) == before
            return choice

        scored = replay.evaluate(group, observed)
        if scored["decision"]["status"] == "strategy_error":
            raise AssertionError(scored["decision"]["reason"])
        if opts["max_verifications"] is not None:
            assert scored["verification_requests"] <= opts["max_verifications"]
        assert scored["verification_requests"] == len(callback_ids)
        if collect_trace:
            assert len(events) == len(group["candidates"])
            assert [event["candidate_id"] for event in events if event["action"] == "verify"] == callback_ids
            counts = {action: sum(event["action"] == action for event in events) for action in ACTIONS}
            assert sum(counts.values()) == len(events)
            assert counts["verify"] == scored["verification_requests"]
            for event in events:
                if event["action"] in {"scope_skip", "budget_skip", "reserve_skip"}:
                    assert event["status"] is None and event["receipt_source"] is None
                if event["action"] == "cache_hit":
                    assert event["status"] == "pass"
            scored["action_counts"] = counts
            scored["observed_pass_lost"] = bool(
                any(event["action"] == "verify" and event["status"] == "pass" and event["in_scope"]
                    for event in events) and not scored["accepted"])
            traces.append({"group_id": group["group_id"], "events": events,
                           "decision": scored["decision"], "verification_order": callback_ids})
        rows.append(scored)
    return rows, traces


def flatten_rows(dataset, method, rows, opts, cap=None):
    flattened = []
    for row in rows:
        flattened.append({"dataset": dataset, "method": method, "group_id": row["group_id"],
                          "origin": row["origin"], "scope_filter": opts["scope_filter"],
                          "cache_enabled": opts["cache_enabled"], "retry_policy": opts["retry_policy"],
                          "cap_per_group": "unlimited" if cap is None else cap,
                          "selected_id": row["decision"]["candidate_id"],
                          "decision_status": row["decision"]["status"],
                          **{key: row[key] for key in METRICS if key != "strategy_errors"},
                          **{key + "_count": value for key, value in row.get("action_counts", {}).items()},
                          "observed_pass_lost": row.get("observed_pass_lost", False)})
    return flattened


def percentile(values, fraction):
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    left, right = int(position), min(int(position) + 1, len(ordered) - 1)
    return ordered[left] + (ordered[right] - ordered[left]) * (position - left)


def describe(values):
    return {"n": len(values), "p05_ns": percentile(values, .05),
            "p50_ns": statistics.median(values), "p95_ns": percentile(values, .95),
            "mean_ns": statistics.fmean(values)}


def paired_timing(replay, groups, baseline, method, iterations, warmup):
    def measured(policy):
        rows = [replay.evaluate(group, policy) for group in groups]
        assert not any(row["decision"]["status"] == "strategy_error" for row in rows)
        return sum(row["policy_replay_ns"] for row in rows)

    pairs = []
    for index in range(warmup + iterations):
        order = ("baseline", "method") if index % 2 == 0 else ("method", "baseline")
        values = {name: measured(baseline if name == "baseline" else method) for name in order}
        if index >= warmup:
            pairs.append({"pair": index - warmup + 1, "order": "/".join(order),
                          "baseline_ns": values["baseline"], "method_ns": values["method"],
                          "paired_delta_ns": values["method"] - values["baseline"]})
    return {"baseline": describe([row["baseline_ns"] for row in pairs]),
            "method": describe([row["method_ns"] for row in pairs]),
            "paired_delta": describe([row["paired_delta_ns"] for row in pairs]), "pairs": pairs}


def candidate(index, key, scope, status):
    return {"candidate_id": f"c{index:03d}", "rtl_sha256": digest("rtl/" + key),
            "tests_sha256": scope[0], "config_sha256": scope[1], "status": status}


def synthetic_records():
    groups, group_meta = [], []
    rng = random.Random(20261214)
    serial = 0
    for duplication in (0, .25, .5, .75):
        for out_fraction in (0, .25, .5):
            for replicate in range(16):
                serial += 1
                gid = f"g{serial:04d}"
                scope = (digest(gid + "/tests"), digest(gid + "/config"))
                unique = max(1, round(24 * (1 - duplication)))
                key_ids = list(range(unique)) + [rng.randrange(unique) for _ in range(24 - unique)]
                rng.shuffle(key_ids)
                verdicts = {key: rng.choices(["pass", "compile_fail", "functional_fail"], [.25, .2, .55])[0]
                            for key in range(unique)}
                scopes = {key: scope if rng.random() >= out_fraction else
                          (digest(gid + f"/other/{key}"), scope[1]) for key in range(unique)}
                rows = [candidate(i + 1, gid + f"/{key}", scopes[key], verdicts[key])
                        for i, key in enumerate(key_ids)]
                groups.append({"group_id": gid, "origin": "synthetic", "required": {
                    "tests_sha256": scope[0], "config_sha256": scope[1]}, "candidates": rows})
                group_meta.append({"group_id": gid, "scenario": "stable", "seed": 20261214,
                                   "target_duplicate_fraction": duplication,
                                   "target_out_of_scope_fraction": out_fraction, "replicate": replicate})
    transitions = [("unknown_to_pass", unknown, "pass") for unknown in ("timeout", "missing_log", "tool_error")]
    transitions += [("unknown_to_fail", unknown, "functional_fail")
                    for unknown in ("timeout", "missing_log", "tool_error")]
    transitions += [("failure_to_pass", "functional_fail", "pass"),
                    ("conflict_pass_to_fail", "pass", "functional_fail"),
                    ("conflict_pass_to_unknown", "pass", "timeout")]
    for scenario, first, second in transitions:
        for replicate in range(16):
            serial += 1
            gid = f"g{serial:04d}"
            seed = 20261216 if scenario.startswith("conflict") else 20261215
            local = random.Random(seed + serial)
            scope = (digest(gid + "/tests"), digest(gid + "/config"))
            # Random labels do not encode verdicts; the repeated identity is visible.
            first_key = gid + "/" + str(local.getrandbits(64))
            rows = [candidate(1, first_key, scope, first), candidate(2, first_key, scope, second),
                    candidate(3, gid + "/novel", scope, "functional_fail"),
                    candidate(4, first_key, (digest(gid + "/other_tests"), scope[1]), "pass")]
            groups.append({"group_id": gid, "origin": "synthetic", "required": {
                "tests_sha256": scope[0], "config_sha256": scope[1]}, "candidates": rows})
            group_meta.append({"group_id": gid, "scenario": scenario, "seed": seed,
                               "initial_status": first, "later_status": second, "replicate": replicate})
    return {"schema_version": 1, "groups": groups}, group_meta


def reserve_boundary_examples():
    examples = []
    specs = [("reserve_positive", 3, [("a", "functional_fail"), ("a", "functional_fail"),
                                     ("b", "functional_fail"), ("c", "pass")]),
             ("reserve_counterexample", 2, [("a", "functional_fail"), ("a", "pass"),
                                           ("b", "functional_fail")])]
    for index, (label, budget, sequence) in enumerate(specs):
        gid = f"b{index + 1:03d}"
        scope = (digest(gid + "/tests"), digest(gid + "/config"))
        description = ("失败重复项消耗FIFO额度；reserve保留额度探索后来的新身份pass。" if index == 0 else
                       "同身份失败后重试可pass；reserve为新身份预留额度而错过恢复。")
        examples.append({"case_id": label, "label": label, "description": description,
                         "sequence": [{"identity_alias": key, "recorded_status": status}
                                      for key, status in sequence], "cap_per_group": budget,
                         "group": {"group_id": gid, "origin": "synthetic", "required": {
                             "tests_sha256": scope[0], "config_sha256": scope[1]},
                             "candidates": [candidate(i + 1, gid + "/" + key, scope, status)
                                            for i, (key, status) in enumerate(sequence)]}})
    return examples


def make_figures(out, public, budget, timing, synthetic, flattened_public):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
    available_fonts = {item.name for item in font_manager.fontManager.ttflist}
    font = next((name for name in ("Microsoft YaHei", "SimHei") if name in available_fonts), "DejaVu Sans")
    chinese = font != "DejaVu Sans"
    def tr(english, chinese_text):
        return chinese_text if chinese else english
    plt.rcParams.update({"font.family": font, "font.size": 14,
                         "axes.titlesize": 13, "axes.labelsize": 14,
                         "xtick.labelsize": 12, "ytick.labelsize": 12,
                         "axes.unicode_minus": False,
                         "axes.spines.top": False, "axes.spines.right": False,
                         "axes.titleweight": "bold", "savefig.bbox": "tight",
                         "svg.fonttype": "none", "pdf.fonttype": 42})
    figdir = out / "figures"
    figdir.mkdir(parents=True, exist_ok=True)
    saved = []

    def save(fig, stem):
        for suffix in ("png", "svg", "pdf"):
            fig.savefig(figdir / (stem + "." + suffix), dpi=300,
                        metadata={"Creator": "student_analysis_v2"} if suffix != "png" else {})
        saved.append("figures/" + stem + ".png")
        plt.close(fig)

    fig, ax = plt.subplots(figsize=(11, 3.6))
    ax.set(xlim=(0, 12), ylim=(0, 3.4))
    ax.axis("off")
    blocks = [(0.1, "Visible requests\nRTL / tests / config"), (2.45, "Scope filter\nvisible required scope"),
              (4.8, "Pass-receipt cache\ncomplete identity"), (7.15, "Actual-call budget\nFIFO / reserve novel"),
              (9.5, "Counted verify\nstatus returned here")]
    for x, label in blocks:
        ax.add_patch(FancyBboxPatch((x, 1.45), 2.1, .9, boxstyle="round,pad=0.05",
                                   facecolor="#F1F5F7", edgecolor="#45616B"))
        ax.text(x + 1.05, 1.9, label, ha="center", va="center", fontsize=11)
    for x in (2.2, 4.55, 6.9, 9.25):
        ax.add_patch(FancyArrowPatch((x, 1.9), (x + .25, 1.9), arrowstyle="->", mutation_scale=12))
    ax.text(3.5, 2.75, "switch 1", ha="center", color=COLORS["scope_only"])
    ax.text(5.85, 2.75, "switch 2", ha="center", color=COLORS["cache_only"])
    ax.text(8.2, 2.75, "finite cap or unlimited", ha="center", color=COLORS["full"])
    ax.text(6, .55, "Return an actually verified source ID; retain pass evidence.\nUnknown / failed results may be retried.", ha="center", fontsize=12)
    ax.set_title("Visible-evidence policy and verification boundary", loc="left")
    save(fig, "01_architecture")

    methods = ("fifo_00", "scope_only", "cache_only", "full")
    values = [public["results"][name]["verification_requests"] for name in methods]
    fig, ax = plt.subplots(figsize=(7.5, 4))
    bars = ax.bar([tr("No switches", "全部关闭"), tr("Scope", "仅作用域筛选"),
                   tr("Cache", "仅通过缓存"), tr("Scope + cache", "筛选+缓存")], values,
                  color=[COLORS[m] for m in methods], width=.6)
    ax.bar_label(bars, padding=4)
    ax.set(ylim=(0, 29), ylabel=tr("Counted verification requests", "实际发出的验证请求数"))
    ax.set_title(tr("Public replay: independent scope × cache ablation", "公开集回放：作用域筛选与通过缓存的独立消融"), pad=48)
    ax.text(.5, 1.02, tr("All four: accepted 4/7; false accepts 0; lost passes 0\nUnlimited verification; unchanged scorer",
                         "四种策略均保留通过4/7组，误接受0、丢失0\n验证预算无限，评分器未修改"),
            transform=ax.transAxes, ha="center", va="bottom", fontsize=11)
    ax.grid(axis="y", alpha=.2)
    save(fig, "02_ablation")

    groups = [row["group_id"] for row in public["per_group"]["fifo_00"]]
    fig, ax = plt.subplots(figsize=(10, 5.2))
    for offset, method in enumerate(methods):
        xs = [i + (offset - 1.5) * .18 for i in range(len(groups))]
        ax.bar(xs, [row["verification_requests"] for row in public["per_group"][method]], .18,
               label={"fifo_00": tr("FIFO", "全部关闭"), "scope_only": tr("Scope", "仅筛选"),
                      "cache_only": tr("Cache", "仅缓存"), "full": tr("Scope + cache", "筛选+缓存")}[method], color=COLORS[method])
    ax.axvline(2.5, color="#999999", linestyle="--", linewidth=.8)
    ax.set_xticks(range(len(groups)), [g.replace("pass_outside_required_scope", "outside_scope").replace("changed_environment", "changed_env") for g in groups], rotation=25, ha="right")
    ax.set(ylabel=tr("Counted requests", "实际验证请求数"), ylim=(0, 5.4))
    ax.set_title(tr("Public replay: requests by group and module", "公开集回放：逐组请求及模块收益"), pad=18)
    ax.text(1, 4.8, tr("prior tool records", "课程既有工具实跑记录"), ha="center", fontsize=12)
    ax.text(4.5, 4.8, tr("course synthetic boundaries", "课程人工边界记录"), ha="center", fontsize=12)
    ax.legend(ncol=4, loc="upper center", bbox_to_anchor=(.5, 1.27), fontsize=11)
    ax.grid(axis="y", alpha=.2)
    save(fig, "03_per_group_requests")

    fig, axes = plt.subplots(1, 2, figsize=(10, 4.6))
    series = {
        "fifo_00": (tr("FIFO", "直接顺序验证"), "s", 8, "--"),
        "full_fifo": (tr("S+C FIFO", "筛选复用＋顺序"), "o", 6, "-."),
        "full_reserve": (tr("S+C reserve", "筛选复用＋预留"), "D", 4, "-"),
    }
    for method, (label, mark, size, line) in series.items():
        rows = [row for row in budget["rows"] if row["method"] == method]
        axes[0].plot([r["cap_per_group"] for r in rows], [r["summary"]["accepted"] for r in rows],
                     marker=mark, ms=size, ls=line, label=label, color=COLORS[method])
        axes[1].plot([r["summary"]["verification_requests"] for r in rows],
                     [r["summary"]["accepted"] for r in rows], marker=mark, ms=size, ls=line, label=label, color=COLORS[method])
        for row in rows:
            if method == "full_reserve":
                axes[1].annotate(f"b={row['cap_per_group']}",
                                 (row["summary"]["verification_requests"], row["summary"]["accepted"]),
                                 xytext={3: (-26, 6), 4: (4, -17)}.get(row["cap_per_group"], (4, 5)),
                                 textcoords="offset points", fontsize=11)
    axes[0].set(xlabel=tr("Same cap b per group\n(no transfers)", "每组相同验证上限b\n（组间不转移余额）"),
                ylabel=tr("Safely accepted groups / 7", "安全保留通过组数（共7组）"), xticks=range(5), yticks=range(5),
                title=tr("Same-budget comparison", "同预算对照"))
    axes[1].set(xlabel=tr("Actual counted requests\nacross 7 groups", "7组实际发出的\n验证请求总数"),
                ylabel=tr("Safely accepted groups / 7", "安全保留通过组数（共7组）"), yticks=range(5),
                title=tr("Observed request / safety frontier", "实际请求与安全通过前沿"))
    for ax in axes:
        ax.grid(alpha=.2)
        ax.set_ylim(-.2, 4.55)
        ax.legend(fontsize=10, loc="lower right")
    fig.suptitle(tr("Public replay: each method receives the same group cap", "公开集回放：各策略使用相同逐组验证上限"), y=1.05, fontsize=14)
    fig.tight_layout(w_pad=2)
    save(fig, "04_budget_frontier")

    fig, axes = plt.subplots(1, 2, figsize=(10, 4.6))
    compare_names = ("scope_only", "cache_only", "full", "configured_entry")
    for index, method in enumerate(compare_names):
        stat = timing["comparisons"][method]["paired_delta"]
        axes[0].errorbar(index, stat["p50_ns"] / 1000,
                         yerr=[[max(0, stat["p50_ns"] - stat["p05_ns"]) / 1000],
                               [max(0, stat["p95_ns"] - stat["p50_ns"]) / 1000]],
                         marker="o", capsize=4, color=COLORS.get(method, "#8F5AA8"))
    axes[0].axhline(0, color="black", linewidth=.8)
    axes[0].set_xticks(range(4), [tr("scope", "仅筛选"), tr("cache", "仅缓存"),
                                tr("full kernel", "完整内核"), tr("choose + IO", "入口含IO")], rotation=15)
    axes[0].set_yscale("symlog", linthresh=50)
    axes[0].set_yticks([0, 20, 50, 100, 1000, 5000], ["0", "20", "50", "100", "1000", "5000"])
    axes[0].set(ylabel=tr("Paired change (µs, symlog)", "配对耗时差（微秒，对称对数轴）"),
                title=tr("Measured median and p05–p95 spread", "实测中位数与p05—p95散布"))
    avoided = public["results"]["fifo_00"]["verification_requests"] - public["results"]["full"]["verification_requests"]
    costs = [10 ** (-1 + i / 20) for i in range(141)]  # µs, hypothetical
    for name, label, color in (("full", tr("explicit kernel", "策略内核"), COLORS["full"]),
                               ("configured_entry", tr("choose incl. config IO", "入口含配置读取"), "#8F5AA8")):
        stat = timing["comparisons"][name]["paired_delta"]
        axes[1].plot(costs, [avoided * c - stat["p50_ns"] / 1000 for c in costs], color=color, label=label)
        axes[1].fill_between(costs, [avoided * c - stat["p95_ns"] / 1000 for c in costs],
                             [avoided * c - stat["p05_ns"] / 1000 for c in costs], color=color, alpha=.12)
    axes[1].axhline(0, color="black", linewidth=.8)
    axes[1].set(xscale="log", yscale="symlog", xlabel=tr("Hypothetical cost\nper verification (µs)", "假设的单次验证代价（µs）"),
                ylabel=tr("Predicted total time saved (µs)", "模型预测的总节省时间（µs）"),
                title=tr(f"Model boundary: {avoided} requests avoided", f"成本模型：避免{avoided}次请求"))
    axes[1].legend(loc="upper left", fontsize=10)
    for ax in axes:
        ax.grid(alpha=.2)
    fig.suptitle(tr("Replay policy timing only\nNo new simulation or end-to-end speedup measured", "仅测策略与回调的回放耗时\n未新跑仿真，未实测端到端加速"), y=1.12, fontsize=14)
    fig.tight_layout(w_pad=2)
    save(fig, "05_timing_boundary")

    fig, axes = plt.subplots(1, 3, figsize=(11.5, 4.6))
    stable = [row for row in synthetic["strata"] if row["scenario"] == "stable" and row["cap_per_group"] == 4]
    for row in stable:
        axes[0].bar({"fifo_00": "FIFO", "full_fifo": "S+C\nFIFO", "full_reserve": "S+C\nreserve"}[row["method"]], row["summary"]["accepted"] / row["summary"]["groups"],
                    color=COLORS.get(row["method"], "#777777"))
    axes[0].set(title=tr("Independent stable set\n(b=4 per group)", "作者独立合成稳定集\n（每组b=4）"),
                ylabel=tr("Safely accepted fraction", "安全保留通过的组比例"), ylim=(0, 1))
    labels = []
    for index, example in enumerate(synthetic["boundary_examples"]):
        for offset, method in enumerate(("full_fifo", "full_reserve")):
            result = example["results"][method]
            axes[1].bar(index + (offset - .5) * .32, int(result["accepted"]), .32,
                        color=COLORS[method], label={"full_fifo": "FIFO", "full_reserve": "reserve"}[method] if index == 0 else None)
        labels.append(tr("reserve\nbenefit", "预留策略\n收益正例") if index == 0 else tr("retry\ncounterexample", "恢复重试\n失效反例"))
    axes[1].set_xticks(range(2), labels, rotation=18)
    axes[1].set(title=tr("Explicit same-budget\nboundaries", "同预算显式正例与反例"),
                ylabel=tr("Safely accepted (0 / 1)", "是否安全保留通过（0/1）"), ylim=(0, 1.2))
    axes[1].legend(fontsize=11)
    drift = [row for row in synthetic["strata"] if row["scenario"] == "conflict_pass_to_fail" and row["cap_per_group"] == 4]
    for row in drift:
        axes[2].bar({"fifo_00": "FIFO", "full_fifo": "S+C\nFIFO", "full_reserve": "S+C\nreserve"}[row["method"]], row["summary"]["false_accept"] / row["summary"]["groups"],
                    color=COLORS.get(row["method"], "#777777"))
    axes[2].set(title=tr("Pass → fail conflict\n(b=4 per group)", "先通过后失败的同身份冲突\n（每组b=4）"),
                ylabel=tr("Scorer false-accept fraction", "原评分器的误接受组比例"), ylim=(0, 1.15))
    for ax in axes:
        ax.grid(axis="y", alpha=.2)
    fig.suptitle(tr("Author-generated stress sets\nCache skips do not detect hidden environmental drift", "作者合成压力测试（非教师留出集）\n缓存跳过并不能侦测隐藏的环境漂移"), y=1.13, fontsize=14)
    fig.tight_layout(w_pad=2)
    save(fig, "06_synthetic_boundary")
    return saved


def analysis_note(public, budget, timing, synthetic):
    result = public["results"]
    full, baseline = result["full"], result["official_latest"]
    saved = baseline["verification_requests"] - full["verification_requests"]
    lines = ["# v2 可见证据、预算与缓存实验", "",
             f"固定公开集正式基线请求{baseline['verification_requests']}次；scope+仅通过缓存请求{full['verification_requests']}次，减少{saved}次（{saved / baseline['verification_requests']:.0%}）。保留合格通过组数{full['accepted']}/7，误接受{full['false_accept']}、丢失{full['lost_pass']}。本目录实验均为未改动评分器上的记录回放，未新运行编译、仿真或模型。", "",
             "## 独立模块消融", "", "| 方法 | 请求 | 保留通过 | 误接受 | 丢失 |", "|---|---:|---:|---:|---:|"]
    for name in ("fifo_00", "scope_only", "cache_only", "full"):
        row = result[name]
        lines.append(f"| {name} | {row['verification_requests']} | {row['accepted']} | {row['false_accept']} | {row['lost_pass']} |")
    lines += ["", "scope只比较visible tests/config与required，跳过并未读取其status。cache只复用实际得到的pass回执，三项身份必须一致，返回被实际验证过的source ID。失败和未知不缓存，允许重试。缓存关闭且scope关闭的选择和调用序列与原基线一致。", "",
              "## 同预算与实际请求", "", "每组获得相同上限b=0…4，各方法相同逐组上限，不跨组转移余量。横轴b是每组上限，不能将实际调用量不同当成分配了不同额度。allowed_total=sum(min(b,该组记录数))，依次0、7、14、21、25。", "",
              "| 每组b | 方法 | 总允许上限 | 实际请求 | 保留通过 | 误接受 | 丢失 |", "|---:|---|---:|---:|---:|---:|---:|"]
    for row in budget["rows"]:
        s = row["summary"]
        lines.append(f"| {row['cap_per_group']} | {row['method']} | {row['allowed_total']} | {s['verification_requests']} | {s['accepted']} | {s['false_accept']} | {s['lost_pass']} |")
    lines += ["", "原scorer的lost_pass以固定记录里是否存在合格pass为分母，预算未发现pass也算丢失；它不等于覆盖已经观察到的通过回执。observed_pass_lost另作审计，不能替代原指标。reserve_novel只依据未来可见的未验证完整身份数为新身份预留额度，不读取未来状态。", "",
              "## 固定种子独立合成与反例", "",
              "自建合成集与课程公开集分开报告。稳定集按重复比例和范围外比例组合生成，状态变化组用于检验失败或未知后重试的行为。不同随机标签下的同构边界属于重复检查。教师私有留出未参与本次实验。"]
    for example in synthetic["boundary_examples"]:
        a, b = (example["results"][name] for name in ("full_fifo", "full_reserve"))
        lines.append(f"- {example['label']}，每组b={example['cap_per_group']}：FIFO accepted={int(a['accepted'])}、请求{a['verification_requests']}；reserve accepted={int(b['accepted'])}、请求{b['verification_requests']}。")
    lines += ["", synthetic["scorer_conflict_limitation"], "",
              "## 配对计时与收益边界", "",
              f"每个比较在同进程预热{timing['warmup_pairs_excluded']}对，正式{timing['iterations']}对，交替baseline-first/method-first。计时不启用observer，取原scorer的policy_replay_ns；包括策略、内存回调与决策合法性检查。full是显式options纯策略核，不读配置；configured_entry实际调用choose，每组读取并校验配置文件，其文件IO成本已计入。其他结果读写、后续评分和真实编译/仿真均不计入。", "",
              "| 对照 | 配对差中位数ns | p05 | p95 |", "|---|---:|---:|---:|"]
    for name, comparison in timing["comparisons"].items():
        s = comparison["paired_delta"]
        lines.append(f"| {name} | {s['p50_ns']:.0f} | {s['p05_ns']:.0f} | {s['p95_ns']:.0f} |")
    boundary = timing["break_even"]
    kernel_boundary = timing["kernel_break_even"]
    lines += ["", f"full避免{boundary['requests_avoided']}次请求。以单次验证成本相同为假设，净节省=S×c−ΔP。实际choose入口（包含配置IO）中位数盈亏点为{boundary['threshold_ns']:.1f} ns/次；显式options策略核为{kernel_boundary['threshold_ns']:.1f} ns/次。p05/p95是本机运行散布，不能冒称置信区间。此边界是成本模型推算，不是已测仿真加速。", "",
              "消融、预算和合成实验启用了observer及输入deepcopy审计，其原始policy_replay_ns包含审计开销，不能用于策略运行时间比较。正式耗时只取独立timing.json配对实验，未启用observer或deepcopy包装。模块开销由固定工作负载上独立开关的配对增量表示，见module_timing.csv；这是包含模块交互的总策略时间增量，不是插桩测出的某行代码耗时。", "",
              "所有JSON/CSV经递归机器路径检测；输入引用用相对路径和SHA-256。教师私有留出尚未评价。", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", type=Path, default=COURSE / "fixtures/records.json")
    parser.add_argument("--compare", type=Path, default=ROOT / "student_results/v2_compare/per_group.json")
    parser.add_argument("--out", type=Path, default=ROOT / "student_results/v2")
    parser.add_argument("--iterations", type=int, default=500)
    parser.add_argument("--warmup", type=int, default=30)
    parser.add_argument("--packages", type=Path)
    parser.add_argument("--no-figures", action="store_true",
                        help="stdlib-only numeric analysis; skip lazy-loaded matplotlib figures")
    args = parser.parse_args()
    if args.iterations < 1 or args.warmup < 0:
        parser.error("iterations must be positive and warmup nonnegative")
    if args.packages:
        sys.path.insert(0, str(args.packages))
    audit_value({"relative": ["student_results/v2/summary.json", "experiments/course_t2/replay.py"]})
    for prohibited in ("C:/Users/example/data.json", "\\\\host\\share\\data.json", "/etc/data.json"):
        try:
            audit_value({"nested": [{"path": prohibited}]})
        except AssertionError:
            pass
        else:
            raise AssertionError("recursive path audit did not reject an absolute-path test")
    replay = load_module("student_v2_scorer", COURSE / "replay.py")
    student = load_module("student_v2_policy", ROOT / "my_method.py")
    original_hashes = {"records_sha256": sha256(args.records), "scorer_sha256": sha256(COURSE / "replay.py")}
    document = read_json(args.records)
    replay.validate_records(document)
    groups = document["groups"]
    assert len(groups) == 7 and sum(len(g["candidates"]) for g in groups) == 25
    args.out.mkdir(parents=True, exist_ok=True)
    common = {"schema_version": 2, "mode": "counted_record_replay", **original_hashes,
              "method_sha256": sha256(ROOT / "my_method.py"), "analysis_sha256": sha256(Path(__file__)),
              "new_simulator_runs": 0, "new_model_calls": 0,
              "non_timing_report_times": "ablation/budget/synthetic policy_replay_ns includes observer and deepcopy audit overhead; use independent timing.json for runtime comparisons",
              "teacher_private_holdout": "not evaluated"}
    configurations = {"fifo_00": options(), "scope_only": options(scope=True),
                      "cache_only": options(cache=True), "full": options(scope=True, cache=True)}
    per_group, traces, flat_public = {}, {}, []
    for name, opts in configurations.items():
        per_group[name], traces[name] = run_policy(replay, student, groups, opts)
        flat_public += flatten_rows("public", name, per_group[name], opts)
    per_group["official_latest"] = [replay.evaluate(g, replay.latest_verified) for g in groups]
    assert signature(per_group["fifo_00"]) == signature(per_group["official_latest"])
    configured_rows = [replay.evaluate(g, student.choose) for g in groups]
    assert signature(configured_rows) == signature(per_group["full"]), "adjacent default configuration must match unlimited full policy"
    results = {name: replay.summarize(rows) for name, rows in per_group.items()}
    assert all(row["false_accept"] == 0 and row["accepted"] == 4 for row in results.values())
    assert {k: results[k]["verification_requests"] for k in configurations} == {
        "fifo_00": 25, "scope_only": 22, "cache_only": 23, "full": 20}
    public = {"results": results, "by_origin": {name: by_origin(replay, rows) for name, rows in per_group.items()},
              "per_group": per_group, "configurations": configurations,
              "configured_entry_matches_explicit_full": True,
              "official_compare_check": {"source": portable_ref(args.compare, "official_compare"), "present": args.compare.is_file()}}
    if args.compare.is_file():
        saved = read_json(args.compare)
        checks = {name: signature(saved[name]) == signature(per_group[local])
                  for name, local in (("latest_verified", "official_latest"), ("student", "full"))}
        assert all(checks.values())
        public["official_compare_check"]["stable_metrics_and_order_match"] = checks
    write_json(args.out / "ablation.json", {**common, "results": results, "per_group": per_group,
                                           "configuration": configurations, "traces": traces})
    write_csv(args.out / "ablation_per_group.csv", flat_public)
    write_csv(args.out / "ablation_summary.csv", [{"method": name, **s} for name, s in results.items()])
    budget_rows, budget_flat = [], []
    for cap in range(5):
        for name, opts in (("fifo_00", options(cap=cap)),
                           ("full_fifo", options(True, True, cap, "fifo")),
                           ("full_reserve", options(True, True, cap, "reserve_novel"))):
            rows, local_traces = run_policy(replay, student, groups, opts)
            allowed = sum(min(cap, len(g["candidates"])) for g in groups)
            total = replay.summarize(rows)
            assert total["verification_requests"] <= allowed
            budget_rows.append({"method": name, "cap_per_group": cap, "allowed_total": allowed,
                                "summary": total, "by_origin": by_origin(replay, rows),
                                "per_group": rows, "traces": local_traces})
            budget_flat += flatten_rows("public", name, rows, opts, cap)
    budget = {**common, "budget_definition": "same actual-call cap per group; no transfer of unused allowance",
              "rows": budget_rows}
    write_json(args.out / "budget.json", budget)
    write_csv(args.out / "budget_per_group.csv", budget_flat)
    write_csv(args.out / "budget_summary.csv", [{"method": r["method"], "cap_per_group": r["cap_per_group"],
              "allowed_total": r["allowed_total"], **r["summary"]} for r in budget_rows])

    generated, group_meta = synthetic_records()
    replay.validate_records(generated)
    write_json(args.out / "synthetic_records.json", generated)
    write_json(args.out / "synthetic_metadata.json", {**common, "label": "author-generated stress set; not teacher holdout",
               "seeds": [20261214, 20261215, 20261216], "groups": group_meta})
    scenarios = sorted({row["scenario"] for row in group_meta})
    meta_by_id = {row["group_id"]: row for row in group_meta}
    strata, synthetic_flat = [], []
    for scenario in scenarios:
        subset = [g for g in generated["groups"] if meta_by_id[g["group_id"]]["scenario"] == scenario]
        for cap in (2, 3, 4, None):
            for name, opts in (("fifo_00", options(cap=cap)),
                               ("full_fifo", options(True, True, cap, "fifo")),
                               ("full_reserve", options(True, True, cap, "reserve_novel"))):
                rows, _ = run_policy(replay, student, subset, opts)
                total = replay.summarize(rows)
                strata.append({"scenario": scenario, "method": name, "cap_per_group": cap, "summary": total})
                flat = flatten_rows("author_synthetic", name, rows, opts, cap)
                for item in flat:
                    item["scenario"] = scenario
                synthetic_flat += flat
    boundary_examples = []
    for example in reserve_boundary_examples():
        result, local_traces = {}, {}
        for name, retry in (("full_fifo", "fifo"), ("full_reserve", "reserve_novel")):
            rows, local = run_policy(replay, student, [example["group"]], options(True, True, example["cap_per_group"], retry))
            result[name], local_traces[name] = rows[0], local[0]
        boundary_examples.append({**example, "results": result, "traces": local_traces})
    assert boundary_examples[0]["results"]["full_reserve"]["accepted"]
    assert not boundary_examples[0]["results"]["full_fifo"]["accepted"]
    assert boundary_examples[1]["results"]["full_fifo"]["accepted"]
    assert not boundary_examples[1]["results"]["full_reserve"]["accepted"]
    limitation = ("原scorer按完整身份保存最近实际调用的status，后一次已调用失败/未知会覆盖先前pass回执。"
                  "因此先pass后同身份fail时，仍返回旧pass的基线可能被判false_accept；pass缓存若跳过后项则没有观察冲突。"
                  "缓存的accepted不代表检测或消除了隐藏冲突，不能据此宣称非确定性鲁棒；环境漂移要求新验证或更强身份/失效机制。"
                  "reserve_novel可能跳过一个本可由失败重试转为pass的候选，显式反例展示这一代价。")
    synthetic = {**common, "metadata": {"label": "author-generated independent stress set", "not_teacher_holdout": True,
                 "seeds": [20261214, 20261215, 20261216], "groups": len(generated["groups"]),
                 "candidate_records": sum(len(g["candidates"]) for g in generated["groups"]),
                 "stable_design": {"length": 24, "duplication_targets": [0, .25, .5, .75],
                                   "out_of_scope_targets": [0, .25, .5], "groups_per_cell": 16}},
                 "strata": strata, "boundary_examples": boundary_examples,
                 "scorer_conflict_limitation": limitation}
    write_json(args.out / "synthetic.json", synthetic)
    write_csv(args.out / "synthetic_per_group.csv", synthetic_flat)
    write_csv(args.out / "synthetic_summary.csv", [{"scenario": r["scenario"], "method": r["method"],
              "cap_per_group": r["cap_per_group"], **r["summary"]} for r in strata])

    comparisons, timing_csv, module_csv = {}, [], []
    timing_specs = [(name, replay.latest_verified, partial(student.choose_with_options, **opts))
                    for name, opts in configurations.items() if name != "fifo_00"]
    timing_specs += [("configured_entry", replay.latest_verified, student.choose),
                     ("config_io_increment", partial(student.choose_with_options, **options(True, True, None, "reserve_novel")), student.choose),
                     ("cache_increment_with_scope", partial(student.choose_with_options, **configurations["scope_only"]),
                      partial(student.choose_with_options, **configurations["full"])),
                     ("reserve_increment_b3", partial(student.choose_with_options, **options(True, True, 3, "fifo")),
                      partial(student.choose_with_options, **options(True, True, 3, "reserve_novel")))]
    for name, base, method in timing_specs:
        comparison = paired_timing(replay, groups, base, method, args.iterations, args.warmup)
        comparisons[name] = comparison
        timing_csv += [{"dataset": "public", "comparison": name, **row} for row in comparison["pairs"]]
        module_csv.append({"module_switch_comparison": name, "measurement": "paired total replay increment",
                           **comparison["paired_delta"], "observer_enabled": False,
                           "warning": "includes interactions and callback cost; not isolated line-level instrumentation"})
    delta = comparisons["configured_entry"]["paired_delta"]["p50_ns"]
    kernel_delta = comparisons["full"]["paired_delta"]["p50_ns"]
    avoided = results["official_latest"]["verification_requests"] - results["full"]["verification_requests"]
    timing = {**common, "iterations": args.iterations, "warmup_pairs_excluded": args.warmup,
              "timed_region": "unchanged scorer policy_replay_ns: policy + in-memory callback + decision validation; configured_entry includes per-group configuration file IO; explicit kernel excludes configuration IO; no compiler or simulator",
              "observer_enabled": False, "comparisons": comparisons,
              "break_even": {"model": "requests_avoided * hypothetical_verification_ns - median_paired_policy_delta_ns",
                             "comparison": "configured_entry",
                             "requests_avoided": avoided, "median_extra_policy_ns": delta,
                             "threshold_ns": max(delta, 0) / avoided if avoided else None,
                             "measured_end_to_end_acceleration": False},
              "kernel_break_even": {"comparison": "full", "requests_avoided": avoided,
                                    "median_extra_policy_ns": kernel_delta,
                                    "threshold_ns": max(kernel_delta, 0) / avoided if avoided else None}}
    write_json(args.out / "timing.json", timing)
    write_csv(args.out / "timing_pairs.csv", timing_csv)
    write_csv(args.out / "module_timing.csv", module_csv)
    summary = {**common, "public": public, "budget": {"file": "budget.json", "same_group_caps": list(range(5))},
               "synthetic": {"file": "synthetic.json", "metadata": synthetic["metadata"]},
               "timing": {"file": "timing.json", "iterations": args.iterations,
                          "break_even": timing["break_even"]},
               "configuration": student.load_config(),
               "portable_inputs": [portable_ref(args.records, "fixed_public_records"),
                                   portable_ref(ROOT / "my_method.py", "policy"),
                                   portable_ref(ROOT / "student_config.json", "configuration"),
                                   portable_ref(COURSE / "replay.py", "unchanged_official_scorer")],
               "runtime": {"python": ".".join(map(str, sys.version_info[:3])),
                           "implementation": platform.python_implementation(),
                           "system": platform.system(), "architecture": platform.machine()}}
    write_json(args.out / "summary.json", summary)
    figures = [] if args.no_figures else make_figures(args.out, public, budget, timing, synthetic, flat_public)
    note = analysis_note(public, budget, timing, synthetic)
    (args.out / "analysis.md").write_text(note, encoding="utf-8")
    assert original_hashes == {"records_sha256": sha256(args.records), "scorer_sha256": sha256(COURSE / "replay.py")}
    audit_files, strings_checked = [], 0
    for path in sorted(args.out.rglob("*")):
        if path.suffix == ".json":
            content = read_json(path)
            audit_value(content)
            audit_files.append(path.relative_to(args.out).as_posix())
            strings_checked += len(json.dumps(content))
        elif path.suffix == ".csv":
            with path.open(encoding="utf-8-sig", newline="") as stream:
                reader = csv.DictReader(stream)
                table = list(reader)
                assert all(None not in row and None not in row.values() for row in table)
            audit_value(table)
            audit_files.append(path.relative_to(args.out).as_posix())
    checks = ["full public fixture 7 groups / 25 records", "official baseline matched with both switches off",
              "configured choose entry matches explicit unlimited full policy",
              "public 2x2 safety retained", "public request counts independently reproduced",
              "all callback counts match observer events", "all group caps enforced",
              "no mutation of visible policy inputs", "all skipped statuses null",
              "reserve positive example reproduced", "reserve retry counterexample reproduced",
              "fixture and scorer hashes unchanged", "all JSON and CSV recursively audited"]
    manifest = {**common, "figures": figures,
                "figure_generation": "skipped" if args.no_figures else "completed",
                "existing_figures_match_current_run": not args.no_figures,
                "analysis_checks": {"passed": len(checks), "checks": checks},
                "recursive_path_audit": {"passed": True, "files": audit_files,
                                         "serialized_json_characters_checked": strings_checked,
                                         "patterns": "drive-absolute, UNC and root-absolute Unix paths, including nested strings"},
                "files": [{"path": p.relative_to(args.out).as_posix(), "sha256": sha256(p)}
                          for p in sorted(args.out.rglob("*")) if p.is_file() and p.name != "portable_manifest.json"]}
    write_json(args.out / "portable_manifest.json", manifest)
    print(json.dumps({"output": portable_ref(args.out, "analysis_output"),
                      "public_results": results, "synthetic_groups": len(generated["groups"]),
                      "timing_pairs_per_comparison": args.iterations, "figures": figures,
                      "analysis_checks_passed": len(checks)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
