#!/usr/bin/env python3
"""Job 4 - Experiment 2: eviction policies (LRU / LFU / FIFO) under a limited cache size.

Replays the 50,000-request workload (built in prepare_data) through the SAME SemanticCache and
ExactMatchCache classes the live service uses, at several capacities. Uses the error-budgeted
threshold tau* selected on the tune split in Experiment 1. Runs the configurations in parallel
worker processes on the VM's vCPUs.
"""
import argparse
import multiprocessing as mp
import sys
import time
from pathlib import Path

import faiss
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from semcache import config, datasets, envinfo  # noqa: E402
from semcache.cache import ExactMatchCache, SemanticCache  # noqa: E402
from semcache.textnorm import exact_key  # noqa: E402

G = {}  # data shared with forked workers
CHECKPOINT = 1000


def run(task):
    kind, policy, cap = task
    faiss.omp_set_num_threads(1)
    V, clusters, keys, tau = G["V"], G["clusters"], G["keys"], G["tau"]
    cache = (SemanticCache(V.shape[1], tau, cap or None, policy) if kind == "semantic"
             else ExactMatchCache(cap or None, policy))
    hits = correct = 0
    curve = []
    t0 = time.perf_counter()
    for i in range(len(clusters)):
        r = cache.lookup(V[i]) if kind == "semantic" else cache.lookup(keys[i])
        if r.hit:
            hits += 1
            correct += int(r.entry.meta["c"] == clusters[i])
        elif kind == "semantic":
            cache.insert("", V[i], "", {"c": clusters[i]})
        else:
            cache.insert(keys[i], "", {"c": clusters[i]})
        if (i + 1) % CHECKPOINT == 0:
            curve.append({"kind": kind, "policy": policy, "capacity": cap, "requests": i + 1,
                          "cum_hit_rate": hits / (i + 1), "cum_error_rate": (hits - correct) / (i + 1)})
    secs = time.perf_counter() - t0
    n = len(clusters)
    return ({"cache": kind, "policy": policy, "capacity": cap if cap else "unbounded",
             "threshold": tau if kind == "semantic" else np.nan, "requests": n, "hits": hits,
             "hit_rate": hits / n, "correct_hit_rate": correct / n,
             "error_rate": (hits - correct) / n, "hit_precision": correct / hits if hits else np.nan,
             "evictions": cache.evictions, "final_size": len(cache),
             "mean_op_ms": secs / n * 1e3}, curve)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=None, choices=list(config.MODELS),
                    help="default: the model recommended by Experiment 1")
    ap.add_argument("--capacities", type=int, nargs="+", default=[250, 500, 1000, 2000, 4000, 0],
                    help="0 = unbounded")
    ap.add_argument("--policies", nargs="+", default=["lru", "lfu", "fifo"])
    ap.add_argument("--workers", type=int, default=max(1, mp.cpu_count()))
    args = ap.parse_args()
    envinfo.write_run_info("exp_eviction", {"args": vars(args)})

    sel = datasets.fetch_result_json("selected_thresholds.json")
    args.model = args.model or sel["recommended_model"]
    tau = sel["thresholds"][args.model][f"eps_{sel['primary_epsilon']}"]
    q = datasets.fetch_table("questions")
    stream = datasets.fetch_table("stream")
    E, row_of = datasets.fetch_embeddings(args.model, len(q))
    G.update(V=np.ascontiguousarray(E[row_of[stream.qid.values]]),
             clusters=stream.cluster.values,
             keys=[exact_key(t) for t in q.text.values[stream.qid.values]], tau=tau)
    print(f"[exp2] model={args.model} tau={tau} requests={len(stream):,}", flush=True)

    tasks = []
    for cap in args.capacities:
        for pol in (args.policies if cap else ["lru"]):  # policy is irrelevant when unbounded
            tasks += [("semantic", pol, cap), ("exact", pol, cap)]
    with mp.get_context("fork").Pool(args.workers) as pool:
        results = pool.map(run, tasks, chunksize=1)

    # Oracle: perfect equivalence detection, unbounded cache (upper bound on reuse)
    seen, reuse = set(), 0
    for c in stream.cluster.values:
        reuse += c in seen
        seen.add(c)
    rows = [r for r, _ in results] + [{"cache": "oracle", "policy": "-", "capacity": "unbounded",
                                       "requests": len(stream), "hit_rate": reuse / len(stream),
                                       "correct_hit_rate": reuse / len(stream), "error_rate": 0.0}]
    curves = [c for _, cs in results for c in cs]
    out = config.run_results_dir()
    df = pd.DataFrame(rows)
    df.insert(0, "model", args.model)
    df.to_csv(out / "eviction.csv", index=False)
    pd.DataFrame(curves).to_csv(out / "eviction_curves.csv", index=False)
    with pd.option_context("display.width", 200, "display.max_columns", 20):
        print(df[["cache", "policy", "capacity", "hit_rate", "error_rate", "evictions", "mean_op_ms"]])
    datasets.publish(out / "eviction.csv", out / "eviction_curves.csv", out / "env_exp_eviction.json")


if __name__ == "__main__":
    main()
