#!/usr/bin/env python3
"""Final job - turn this run's raw results into report tables (CSV + Markdown) and figures (PNG).

Cost model: cost per request = measured mean prompt/completion tokens per LLM call (Experiment 3,
from the API's usage field) x published price per token (config/prices.json). A cache hit costs no
LLM tokens; the embedding runs on EC2 and is charged at the instance's hourly price.
"""
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from semcache import config, datasets, envinfo, pricing  # noqa: E402

# ---- style (validated reference palette, light mode) ------------------------------------------
SERIES = ["#257de0", "#f47230", "#00b894"]           # categorical slots 1-3, fixed order
MODEL_COLOR = {"minilm": SERIES[0], "mpnet": SERIES[1], "minilm_ft": SERIES[2]}
POLICY_COLOR = {"lru": SERIES[0], "lfu": SERIES[1], "fifo": SERIES[2]}
BASELINE_GRAY, HIGHLIGHT, HIGHLIGHT_LIGHT = "#a3a3a3", "#257de0", "#84b9f3"
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
LABEL = config.MODEL_LABELS
plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10, "axes.edgecolor": AXIS, "axes.labelcolor": INK2,
    "axes.titlesize": 11, "axes.titleweight": "bold", "axes.titlecolor": INK, "axes.titlelocation": "left",
    "xtick.color": INK2, "ytick.color": INK2, "axes.grid": True, "grid.color": GRID,
    "grid.linewidth": 0.8, "axes.axisbelow": True, "axes.spines.top": False,
    "axes.spines.right": False, "legend.frameon": False, "legend.labelcolor": INK,
    "lines.linewidth": 2, "lines.solid_capstyle": "round", "figure.dpi": 100, "savefig.dpi": 200,
})


def ref_line(ax, x=None, y=None, label="", where=1.0, above=True):
    kw = dict(color=INK2, linewidth=1.5, linestyle=(0, (6, 4)), zorder=1)
    if x is not None:
        ax.axvline(x, **kw)
        ax.annotate(label, (x, where), xycoords=("data", "axes fraction"), xytext=(3, -2),
                    textcoords="offset points", va="top", fontsize=8.5, color=INK2)
    else:
        ax.axhline(y, **kw)
        ax.annotate(label, (0, y), xycoords=("axes fraction", "data"), xytext=(3, 2 if above else -2),
                    textcoords="offset points", va="bottom" if above else "top", fontsize=8.5, color=INK2)


def pct_axis(ax, axis="y", decimals=0):
    fmt = matplotlib.ticker.PercentFormatter(1.0, decimals=decimals)
    (ax.yaxis if axis == "y" else ax.xaxis).set_major_formatter(fmt)


def save(fig, out, name):
    fig.tight_layout()
    fig.savefig(out / name, facecolor="white")
    plt.close(fig)
    print(f"[fig] {name}", flush=True)


def md_table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(str(c) for c in cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    lines += ["| " + " | ".join(str(v) for v in row) + " |" for row in df.itertuples(index=False)]
    return "\n".join(lines)


def main():
    envinfo.write_run_info("make_figures")
    out = config.run_results_dir()
    fig_dir = out / "figures"
    fig_dir.mkdir(exist_ok=True)

    sweep = datasets.fetch_result_csv("threshold_sweep.csv")
    pc = datasets.fetch_result_csv("pair_classification.csv")
    summary = datasets.fetch_result_csv("summary_test.csv")
    sel = datasets.fetch_result_json("selected_thresholds.json")
    evic = datasets.fetch_result_csv("eviction.csv")
    lat = datasets.fetch_result_json("latency_summary.json")
    emb = datasets.fetch_result_json("embed_stats.json")
    ft_log = datasets.fetch_result_csv("finetune_log.csv")
    ft = datasets.fetch_result_json("finetune_stats.json")
    eps = sel["primary_epsilon"]
    eps_name = f"Proposed: error budget {int(round(eps * 100))}%"
    tau = {k: sel["thresholds"][k][f"eps_{eps}"] for k in config.MODELS}
    rec = sel["recommended_model"]

    # ---- cost & latency model ------------------------------------------------------------------
    prices = pricing.table()
    tok = lat["tokens_per_llm_call"]
    llm_model = lat["llm_model"]
    cost_models = [llm_model] + [m for m in prices.get("reference_models", []) if m != llm_model]
    call_cost = {m: pricing.call_cost(tok["prompt_mean"], tok["completion_mean"], m) for m in cost_models}
    vm_hourly = prices["vm_hourly_usd"]
    embed_cost = {k: v["single_query_ms_mean"] / 3.6e6 * vm_hourly for k, v in emb.items()}
    L = lat["latency_client_ms"]
    hit_ms, miss_ms, llm_ms = L["semantic_hit"]["mean"], L["semantic_miss"]["mean"], L["no_cache_llm"]["mean"]
    exact_hit_ms = max(hit_ms - lat["server_breakdown_ms_mean"]["embed"], 1.0)  # no embedding needed

    sem = summary.method.str.startswith(("Semantic", "Proposed"))
    for m in cost_models:
        per = (1 - summary.hit_rate) * call_cost[m] + np.where(sem, summary.model.map(embed_cost), 0.0)
        summary[f"cost_per_100k_usd[{m}]"] = per * 1e5
    summary["cost_reduction"] = 1 - summary[f"cost_per_100k_usd[{llm_model}]"] / (call_cost[llm_model] * 1e5)
    summary["expected_latency_ms"] = np.where(
        summary.method == "No cache", llm_ms,
        np.where(sem, summary.hit_rate * hit_ms + (1 - summary.hit_rate) * miss_ms,
                 summary.hit_rate * exact_hit_ms + (1 - summary.hit_rate) * llm_ms))
    summary.to_csv(out / "table_main_full.csv", index=False)

    def row(model, method):
        return summary[(summary.model == model) & (summary.method == method)].iloc[0]

    B = config.BASELINE_MODEL
    ladder = [  # (label, kind, row)
        ("No cache (LLM for every request)", "baseline", row(B, "No cache")),
        ("Exact-match cache", "baseline", row(B, "Exact-match cache")),
        ("GPTCache-style: MiniLM, τ = 0.70", "baseline", row(B, "Semantic, GPTCache default")),
        ("Ours, calibration only: MiniLM, τ*", "ablation", row(B, eps_name)),
        ("Ours, fine-tuning only: MiniLM-FT, τ = 0.70", "ablation", row("minilm_ft", "Semantic, GPTCache default")),
        ("Proposed: MiniLM-FT (trained on EC2) + τ*", "proposed", row("minilm_ft", eps_name)),
        ("Larger model: MPNet, τ*", "comparison", row("mpnet", eps_name)),
    ]
    tmain = pd.DataFrame([{
        "Method": name,
        "Threshold": "-" if pd.isna(r.threshold) else f"{r.threshold:.2f}",
        "Hit rate": f"{r.hit_rate:.1%}",
        "Wrong answers": f"{r.error_rate:.2%}",
        "Hit precision": "-" if pd.isna(r.hit_precision) else f"{r.hit_precision:.1%}",
        f"Cost / 100k req ({llm_model})": f"${r[f'cost_per_100k_usd[{llm_model}]']:,.2f}",
        "Cost reduction": f"{r.cost_reduction:.1%}",
        "Mean latency": f"{r.expected_latency_ms:,.0f} ms"} for name, _, r in ladder])
    tmain.to_csv(out / "table_main.csv", index=False)

    tmodels = summary[summary.method.isin(["Semantic, GPTCache default", "Semantic, best-F1 threshold",
                                           eps_name])].copy()
    tmodels = pd.DataFrame({
        "Model": tmodels.model.map(LABEL), "Method": tmodels.method,
        "Threshold": tmodels.threshold.map(lambda t: f"{t:.2f}"),
        "Hit rate": tmodels.hit_rate.map("{:.1%}".format),
        "Wrong answers": tmodels.error_rate.map("{:.2%}".format),
        "Hit precision": tmodels.hit_precision.map(lambda v: "-" if pd.isna(v) else f"{v:.1%}")})
    tmodels.to_csv(out / "table_models.csv", index=False)

    pct = pc[pc.split == "test"]
    tpc = []
    for m in config.MODELS:
        d = pct[pct.model == m]
        best = d.loc[d.f1.idxmax()]
        at_f1 = d.iloc[(d.threshold - sel["thresholds"][m]["best_f1"]).abs().argmin()]
        tpc.append({"Model": LABEL[m], "τ (best F1 on tune)": f"{at_f1.threshold:.2f}",
                    "Precision": f"{at_f1.precision:.3f}", "Recall": f"{at_f1.recall:.3f}",
                    "F1": f"{at_f1.f1:.3f}", "Accuracy": f"{at_f1.accuracy:.3f}",
                    "Best possible test F1": f"{best.f1:.3f}"})
    tpc = pd.DataFrame(tpc)
    tpc.to_csv(out / "table_pair_classification.csv", index=False)

    evic["capacity"] = evic.capacity.astype(str)
    se = evic[evic.cache == "semantic"].copy()
    se["cap_order"] = pd.to_numeric(se.capacity, errors="coerce").fillna(np.inf)
    se = se.sort_values(["cap_order", "policy"])
    tev = se.pivot_table(index=["cap_order", "capacity"], columns="policy", values="hit_rate",
                         aggfunc="first").droplevel(0)
    tev_err = se.pivot_table(index=["cap_order", "capacity"], columns="policy", values="error_rate",
                             aggfunc="first").droplevel(0)
    tev.to_csv(out / "table_eviction_hit_rate.csv")
    tev_err.to_csv(out / "table_eviction_error_rate.csv")

    tlat = pd.DataFrame([{"Request type": n, "Requests": L[k]["n"],
                          "Mean": f"{L[k]['mean']:,.0f} ms", "p50": f"{L[k]['p50']:,.0f} ms",
                          "p95": f"{L[k]['p95']:,.0f} ms"}
                         for n, k in [("Cache hit (semantic)", "semantic_hit"),
                                      ("Cache miss (embed + search + LLM)", "semantic_miss"),
                                      ("No cache (LLM only)", "no_cache_llm")] if L[k]["n"]])
    tlat.to_csv(out / "table_latency.csv", index=False)

    md = [f"# Results tables - run {config.RUN_ID}",
          f"\nRecommended model (chosen on the tune split): {LABEL[rec]}. LLM: {llm_model}. "
          f"Mean tokens per LLM call: {tok['prompt_mean']:.1f} in / {tok['completion_mean']:.1f} out; "
          f"cost per LLM call: ${call_cost[llm_model]:.6f}. Error budget ε = {eps:.0%}.",
          "\n## Baselines vs proposed (held-out test split, 30,000 requests)\n", md_table(tmain),
          "\n## Embedding models\n", md_table(tmodels),
          "\n## Pair classification (test split)\n", md_table(tpc),
          f"\n## Eviction: semantic-cache hit rate by capacity and policy ({LABEL[evic.model.iloc[0]]})\n",
          md_table(tev.reset_index().round(4)),
          "\n## End-to-end latency through the deployed service\n", md_table(tlat),
          f"\n## Fine-tuning on EC2\n\n{ft['train_pairs']:,} pairs, {ft['epochs']} epoch(s), "
          f"{ft['steps']} steps, {ft['train_seconds'] / 60:.1f} min on the EC2 worker CPU; "
          f"loss {ft['first_logged_loss']:.4f} → {ft['final_logged_loss']:.4f}."]
    (out / "tables.md").write_text("\n".join(md))

    test = sweep[sweep.split == "test"]

    # ---- Figure 1: threshold sweep (two panels, one measure each) ------------------------------
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.8))
    for ax, col, title in [(axes[0], "hit_rate", "Cache hit rate"),
                           (axes[1], "error_rate", "Wrong answers served from cache")]:
        for m in config.MODELS:
            d = test[test.model == m]
            ax.plot(d.threshold, d[col], color=MODEL_COLOR[m], label=LABEL[m])
        ref_line(ax, x=0.70, label="GPTCache default 0.70")
        ax.set_title(title)
        ax.set_xlabel("Similarity threshold τ")
        pct_axis(ax)
        ax.set_ylim(bottom=0)
    axes[0].legend(loc="lower left", fontsize=8.5)
    save(fig, fig_dir, "fig1_threshold_sweep.png")

    # ---- Figure 2: trade-off frontier ------------------------------------------------------------
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.6))
    for m in config.MODELS:
        d = test[test.model == m].sort_values("threshold")
        for ax in axes:
            ax.plot(d.error_rate, d.hit_rate, color=MODEL_COLOR[m], label=f"{LABEL[m]}, τ* = {tau[m]:.2f}")
        for ax, t, mk in [(axes[0], 0.70, "s"), (axes[1], tau[m], "o")]:
            r = d.iloc[(d.threshold - t).abs().argmin()]
            ax.plot(r.error_rate, r.hit_rate, mk, color=MODEL_COLOR[m], markersize=9,
                    markeredgecolor="white", markeredgewidth=2, zorder=3)
    axes[0].set_title("Full range (squares: GPTCache default τ = 0.70)")
    axes[1].set_title("Low-error region (circles: selected τ*)")
    axes[1].set_xlim(0, 0.06)
    axes[1].set_ylim(0, 0.45)
    ref_line(axes[1], x=eps, label=f"error budget {eps:.0%}", where=0.98)
    for ax in axes:
        ax.set_xlabel("Wrong answers (share of all requests)")
        pct_axis(ax, "x")
        pct_axis(ax, "y")
        ax.set_ylim(bottom=0)
    axes[0].set_xlim(left=0)
    axes[0].set_ylabel("Cache hit rate")
    axes[1].legend(loc="lower right", fontsize=8.5)
    save(fig, fig_dir, "fig2_tradeoff_frontier.png")

    # ---- Figure 3: baselines vs proposed (one panel per measure) --------------------------------
    bars = ladder[:6]
    short = ["No\ncache", "Exact\nmatch", "GPTCache\nτ=0.70", "Calibration\nonly", "Fine-tune\nonly", "Proposed"]
    colors = [BASELINE_GRAY] * 3 + [HIGHLIGHT_LIGHT] * 2 + [HIGHLIGHT]
    fig, axes = plt.subplots(1, 3, figsize=(14.5, 4.3))
    panels = [("hit_rate", "Cache hit rate", "{:.1%}"), ("error_rate", "Wrong answers", "{:.2%}"),
              (f"cost_per_100k_usd[{llm_model}]", f"LLM cost per 100k requests ({llm_model})", "${:,.2f}")]
    for ax, (col, title, fmt) in zip(axes, panels):
        vals = [r[col] for _, _, r in bars]
        bs = ax.bar(range(len(vals)), vals, width=0.6, color=colors)
        for b, v in zip(bs, vals):
            ax.annotate(fmt.format(v), (b.get_x() + b.get_width() / 2, v), xytext=(0, 3),
                        textcoords="offset points", ha="center", fontsize=8, color=INK)
        ax.set_xticks(range(len(vals)), short, fontsize=7.8)
        ax.set_title(title, fontsize=10)
        ax.grid(axis="x", visible=False)
        ax.set_ylim(0, max(vals) * 1.18 if max(vals) > 0 else 1)
        if col.startswith("cost"):
            ax.yaxis.set_major_formatter(matplotlib.ticker.StrMethodFormatter("${x:,.0f}"))
        else:
            pct_axis(ax)
    save(fig, fig_dir, "fig3_baselines_vs_proposed.png")

    # ---- Figure 4: cost vs threshold -------------------------------------------------------------
    fig, ax = plt.subplots(figsize=(6.6, 4))
    for m in config.MODELS:
        dd = test[test.model == m]
        cost = ((1 - dd.hit_rate) * call_cost[llm_model] + embed_cost[m]) * 1e5
        ax.plot(dd.threshold, cost, color=MODEL_COLOR[m], label=LABEL[m])
    ref_line(ax, y=call_cost[llm_model] * 1e5, label=f"no cache ${call_cost[llm_model] * 1e5:,.2f}")
    ax.set_title(f"LLM cost per 100k requests ({llm_model} prices)")
    ax.set_xlabel("Similarity threshold τ")
    ax.yaxis.set_major_formatter(matplotlib.ticker.StrMethodFormatter("${x:,.0f}"))
    ax.set_ylim(0, call_cost[llm_model] * 1e5 * 1.12)
    ax.legend(loc="lower right", fontsize=8.5)
    save(fig, fig_dir, "fig4_cost_vs_threshold.png")

    # ---- Figure 5: eviction ----------------------------------------------------------------------
    bounded = se[se.capacity != "unbounded"].copy()
    bounded["cap"] = bounded.cap_order.astype(int)
    caps = sorted(bounded.cap.unique())
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.8))
    for pol in ["lru", "lfu", "fifo"]:
        dd = bounded[bounded.policy == pol].sort_values("cap")
        for ax, col in zip(axes, ["hit_rate", "error_rate"]):
            ax.plot(dd.cap, dd[col], marker="o", markersize=6, markeredgecolor="white",
                    markeredgewidth=1.5, color=POLICY_COLOR[pol], label=pol.upper())
    unb = se[se.capacity == "unbounded"].iloc[0]
    orac = evic[evic.cache == "oracle"].iloc[0]
    exact_unb = evic[(evic.cache == "exact") & (evic.capacity == "unbounded")].iloc[0]
    ref_line(axes[0], y=orac.hit_rate, label=f"oracle (perfect matching) {orac.hit_rate:.1%}")
    ref_line(axes[0], y=unb.hit_rate, label=f"semantic, unbounded {unb.hit_rate:.1%}")
    ref_line(axes[0], y=exact_unb.hit_rate, label=f"exact match, unbounded {exact_unb.hit_rate:.1%}",
             above=False)
    ref_line(axes[1], y=unb.error_rate, label=f"unbounded {unb.error_rate:.2%}")
    axes[0].set_title("Hit rate by cache capacity")
    axes[1].set_title("Wrong answers by cache capacity")
    for ax in axes:
        ax.set_xscale("log")
        ax.set_xticks(caps, [f"{c:,}" for c in caps])
        ax.minorticks_off()
        ax.set_xlabel("Cache capacity (entries, log scale)")
        pct_axis(ax, decimals=2 if ax is axes[1] else 0)
        ax.set_ylim(bottom=0)
    axes[0].set_ylim(0, max(orac.hit_rate, unb.hit_rate) * 1.15)
    axes[1].set_ylim(0, max(bounded.error_rate.max(), unb.error_rate) * 1.3 + 1e-4)
    axes[0].legend(loc="lower right")
    save(fig, fig_dir, "fig5_eviction.png")

    # ---- Figure 6: latency -----------------------------------------------------------------------
    cats = [("Cache hit", "semantic_hit"), ("Cache miss\n(embed+search+LLM)", "semantic_miss"),
            ("No cache\n(LLM only)", "no_cache_llm")]
    cats = [c for c in cats if L[c[1]]["n"]]
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.2), sharey=True)
    for ax, stat in zip(axes, ["p50", "p95"]):
        vals = [L[k][stat] for _, k in cats]
        bs = ax.barh(range(len(cats)), vals, height=0.5,
                     color=[HIGHLIGHT] + [BASELINE_GRAY] * (len(cats) - 1))
        for b, v in zip(bs, vals):
            ax.annotate(f"{v:,.0f} ms", (v, b.get_y() + b.get_height() / 2), xytext=(4, 0),
                        textcoords="offset points", va="center", fontsize=8.5, color=INK)
        ax.set_yticks(range(len(cats)), [c for c, _ in cats])
        if ax is axes[0]:  # the y axis is shared: invert it once
            ax.invert_yaxis()
        ax.set_title(f"{stat} end-to-end latency")
        ax.grid(axis="y", visible=False)
        ax.set_xlim(0, max(vals) * 1.25)
        ax.set_xlabel("milliseconds")
    save(fig, fig_dir, "fig6_latency.png")

    # ---- Figure 7: pair classification -----------------------------------------------------------
    fig, axes = plt.subplots(1, len(config.MODELS), figsize=(13, 3.6), sharey=True)
    for ax, m in zip(axes, config.MODELS):
        dd = pct[pct.model == m]
        for col, c in zip(["precision", "recall", "f1"], SERIES):
            ax.plot(dd.threshold, dd[col], color=c, label="F1" if col == "f1" else col.capitalize())
        ref_line(ax, x=sel["thresholds"][m]["best_f1"], label=f"best-F1 τ={sel['thresholds'][m]['best_f1']:.2f}",
                 where=0.12)
        ax.set_title(LABEL[m], fontsize=10)
        ax.set_xlabel("Similarity threshold τ")
        pct_axis(ax)
        ax.set_ylim(0, 1.05)
    axes[0].legend(loc="lower left")
    save(fig, fig_dir, "fig7_pair_classification.png")

    # ---- Figure 8: fine-tuning loss on EC2 ----------------------------------------------------
    fig, ax = plt.subplots(figsize=(6.6, 3.4))
    ax.plot(ft_log.step, ft_log.loss, color=SERIES[2])
    ax.set_title(f"Fine-tuning loss on the EC2 worker ({ft['train_pairs']:,} pairs, "
                 f"{ft['train_seconds'] / 60:.0f} min)")
    ax.set_xlabel("Training step")
    ax.set_ylabel("OnlineContrastiveLoss")
    ax.set_ylim(bottom=0)
    save(fig, fig_dir, "fig8_finetune_loss.png")

    # ---- Figure 10: the web Auto Scaling group under load (rubric B6) ---------------------------
    try:
        tl = datasets.fetch_result_csv("load_test_timeline.csv")
        rq = datasets.fetch_result_csv("load_test_requests.csv")
        lsum = datasets.fetch_result_json("load_test_summary.json")
    except Exception as e:
        tl = None
        print(f"[fig] no load-test results ({e})", flush=True)
    if tl is not None and len(tl):
        try:
            pol = datasets.fetch_result_json("aws_evidence.json")["scaling"]["policies"][0]
            target = float(pol.get("target") or 50)
        except Exception:
            target = 50.0
        stop_min = lsum["load_seconds"] / 60
        fig, axes = plt.subplots(2, 2, figsize=(11, 6.2), sharex=True)
        ax = axes[0][0]
        ax.step(tl.t / 60, tl.desired, where="post", color=SERIES[1], label="desired capacity")
        ax.step(tl.t / 60, tl.in_service, where="post", color=SERIES[0], label="in service")
        ax.set_title("Instances in the web Auto Scaling group")
        ax.set_ylim(0, max(tl.desired.max(), tl.in_service.max()) + 1)
        ax.yaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))
        ax.legend(loc="lower right")
        ax = axes[0][1]
        cpu = tl.dropna(subset=["asg_cpu_avg"])
        ax.plot(cpu.t / 60, cpu.asg_cpu_avg, color=SERIES[2])
        ref_line(ax, y=target, label=f"target {target:.0f}% (target tracking)")
        ax.set_title("Average CPU of the group (CloudWatch, 1 min)")
        ax.set_ylim(0, 100)
        ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(100))
        ok = rq[rq.status == 200].copy()
        ok["bin"] = (ok.t // 30) * 30
        g = ok.groupby("bin")
        ax = axes[1][0]
        ax.plot(g.size().index / 60, g.size().values / 30, color=SERIES[0])
        ax.set_title("Throughput through the ALB (requests / s)")
        ax.set_xlabel("minutes since the start of the test")
        ax = axes[1][1]
        ax.plot(g.latency_ms.median().index / 60, g.latency_ms.median().values, color=SERIES[1], label="p50")
        ax.plot(g.latency_ms.quantile(0.95).index / 60, g.latency_ms.quantile(0.95).values, color=INK2,
                linewidth=1.5, label="p95")
        ax.set_title("Client latency (ms)")
        ax.set_xlabel("minutes since the start of the test")
        ax.set_ylim(bottom=0)
        ax.legend(loc="upper right")
        for a in axes.flat:
            ref_line(a, x=stop_min, label="load stopped", where=0.98)
        save(fig, fig_dir, "fig10_autoscaling.png")
        rows = [("Concurrent clients", lsum["concurrency"]), ("Load duration", f"{lsum['load_seconds'] / 60:.0f} min"),
                ("Requests answered (HTTP 200)", f"{lsum['ok']:,} of {lsum['requests']:,}"),
                ("Throughput", f"{lsum['throughput_rps']:.0f} req/s"),
                ("Latency p50 / p95", f"{lsum['latency_ms']['p50']:.0f} / {lsum['latency_ms']['p95']:.0f} ms"),
                ("Instances at start → max in service", f"{lsum['instances_start']} → {lsum['max_in_service']}"),
                ("Scale-out decision after", "-" if lsum["seconds_to_scale_out_decision"] is None
                 else f"{lsum['seconds_to_scale_out_decision'] / 60:.1f} min"),
                ("New instance in service after", "-" if lsum["seconds_to_new_instance_in_service"] is None
                 else f"{lsum['seconds_to_new_instance_in_service'] / 60:.1f} min"),
                ("Max average CPU", "-" if lsum["max_asg_cpu"] is None else f"{lsum['max_asg_cpu']:.0f}%"),
                ("Availability Zones that answered", ", ".join(lsum["availability_zones_seen"]))]
        tload = pd.DataFrame(rows, columns=["Measure", "Value"])
        tload.to_csv(out / "table_load_test.csv", index=False)
        with open(out / "tables.md", "a") as f:
            f.write("\n\n## Scalability test (Auto Scaling group behind the ALB)\n\n" + md_table(tload))

    # ---- Figure 11: Kubernetes HorizontalPodAutoscaler on Amazon EKS (jobs/eks_hpa_test.py) ---------
    try:
        ht = datasets.fetch_result_csv("eks_hpa_timeline.csv")
        hr = datasets.fetch_result_csv("eks_hpa_requests.csv")
        hs = datasets.fetch_result_json("eks_hpa_summary.json")
    except Exception as e:
        ht = None
        print(f"[fig] no EKS autoscaling results ({e})", flush=True)
    if ht is not None and len(ht):
        stop_min = hs["load_seconds"] / 60
        fig, axes = plt.subplots(1, 3, figsize=(12, 3.4), sharex=True)
        ax = axes[0]
        ax.step(ht.t / 60, ht.desired_replicas, where="post", color=SERIES[1], label="desired (HPA)")
        ax.step(ht.t / 60, ht.ready_pods, where="post", color=SERIES[0], label="ready pods")
        ax.set_title("Gateway pods on Amazon EKS")
        ax.set_ylim(0, max(ht.desired_replicas.max(), ht.ready_pods.max()) + 1)
        ax.yaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))
        ax.legend(loc="lower right")
        ax = axes[1]
        cpu = ht.dropna(subset=["hpa_cpu_pct"])
        ax.plot(cpu.t / 60, cpu.hpa_cpu_pct, color=SERIES[2])
        ref_line(ax, y=60, label="HPA target 60% of the CPU request")
        ax.set_title("Pod CPU (metrics-server, % of request)")
        ax.set_ylim(bottom=0)
        ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(100))
        ok = hr[hr.status == 200].copy()
        ok["bin"] = (ok.t // 30) * 30
        g = ok.groupby("bin")
        ax = axes[2]
        ax.plot(g.size().index / 60, g.size().values / 30, color=SERIES[0])
        ax.set_title("Throughput through ALB :8081 (req/s)")
        for a in axes:
            a.set_xlabel("minutes since the start of the test")
            ref_line(a, x=stop_min, label="load stopped", where=0.98)
        save(fig, fig_dir, "fig11_eks_hpa.png")
        rows = [("Concurrent clients", hs["clients"]), ("Load duration", f"{hs['load_seconds'] / 60:.0f} min"),
                ("Requests answered (HTTP 200)", f"{hs['ok']:,} of {hs['requests']:,}"),
                ("Throughput", f"{hs['throughput_rps']:.0f} req/s"),
                ("Latency p50 / p95", "-" if hs["latency_ms"]["p50"] is None
                 else f"{hs['latency_ms']['p50']:.0f} / {hs['latency_ms']['p95']:.0f} ms"),
                ("Pods at start → max (HPA)", f"{hs['replicas_start']} → {hs['replicas_max']}"),
                ("HPA scale-out decision after", "-" if hs["seconds_to_scale_out_decision"] is None
                 else f"{hs['seconds_to_scale_out_decision'] / 60:.1f} min"),
                ("Max pod CPU (% of request)", "-" if hs["max_hpa_cpu_pct"] is None else f"{hs['max_hpa_cpu_pct']:.0f}%"),
                ("Pods that answered", hs["pods_that_answered"]),
                ("Pods at the end (after cooldown)", hs["replicas_end"])]
        thpa = pd.DataFrame(rows, columns=["Measure", "Value"])
        thpa.to_csv(out / "table_eks_hpa.csv", index=False)
        with open(out / "tables.md", "a") as f:
            f.write("\n\n## Kubernetes autoscaling on Amazon EKS (HorizontalPodAutoscaler, ALB :8081)\n\n"
                    + md_table(thpa))

    (out / "cost_model.json").write_text(json.dumps({
        "llm_model": llm_model, "tokens_per_llm_call": tok, "cost_per_call_usd": call_cost,
        "embed_cost_per_query_usd": embed_cost, "vm_hourly_usd": vm_hourly,
        "latency_means_ms": {"hit": hit_ms, "miss": miss_ms, "no_cache": llm_ms, "exact_hit": exact_hit_ms},
        "prices_source": prices.get("source"), "prices_retrieved": prices.get("retrieved")}, indent=2))
    datasets.publish_run_dir()
    print((out / "tables.md").read_text())


if __name__ == "__main__":
    main()
