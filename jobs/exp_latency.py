#!/usr/bin/env python3
"""Job 5 - Experiment 3: end-to-end latency, tokens and cost through the deployed API service.

Talks HTTP to the FastAPI service running on the VM (systemd unit semcache-api), which calls the
real cloud LLM. For n random TEST pairs:
  phase "fill"     : send question 1 of every pair (cache misses -> LLM, answers are cached)
  phase "query"    : send question 2 of every pair (semantic hits or misses)
  phase "no_cache" : send question 2 again with mode=none (always the LLM) = baseline latency
Token counts come from the LLM API's own usage field.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from semcache import config, datasets, envinfo  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default=config.ALB_URL or "http://127.0.0.1:8000")
    ap.add_argument("--n", type=int, default=150)
    args = ap.parse_args()
    envinfo.write_run_info("exp_latency", {"args": vars(args)})
    s = requests.Session()
    s.headers["X-API-Key"] = os.environ.get("SEMCACHE_API_KEY", "")

    health = s.get(f"{args.base_url}/healthz", timeout=30).json()
    key = next(k for k, v in config.MODELS.items() if v == health["embed_model"])
    sel = datasets.fetch_result_json("selected_thresholds.json")
    tau = sel["thresholds"][key][f"eps_{sel['primary_epsilon']}"]
    print(f"[exp3] service model={health['embed_model']} llm={health['llm_model']} tau={tau}", flush=True)

    q = datasets.fetch_table("questions")
    text_to_qid = dict(zip(q.text.values, q.qid.values))
    test = datasets.fetch_table("pairs_test")
    pairs = test.sample(n=args.n, random_state=config.SEED).reset_index(drop=True)

    def post(path, body, retries=3):
        for attempt in range(retries + 1):
            r = s.post(f"{args.base_url}{path}", json=body, timeout=600)
            if r.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(2 ** attempt * 2)  # transient error: back off and retry
                continue
            r.raise_for_status()
            return r.json()

    post("/v1/admin/config", {"mode": "semantic", "threshold": tau, "capacity": 0, "policy": "lfu"})
    post("/v1/admin/reset", {})
    records, failures, excluded = [], [], set()

    def ask(phase, pair, qid, mode=None):
        t = time.perf_counter()
        try:
            r = post("/v1/ask", {"prompt": q.text.values[qid], **({"mode": mode} if mode else {})})
        except requests.HTTPError as e:
            # e.g. 422 = prompt blocked by the model's safety filter: drop the whole pair so the
            # hit / miss / no-cache comparison stays paired
            failures.append({"phase": phase, "pair_id": int(pair.pair_id), "qid": int(qid),
                             "status": e.response.status_code, "detail": e.response.text[:200]})
            excluded.add(int(pair.pair_id))
            return
        client_ms = (time.perf_counter() - t) * 1e3
        mq = text_to_qid.get(r.get("matched_prompt"), -1) if r["source"] == "cache" else -1
        records.append({
            "phase": phase, "pair_id": int(pair.pair_id), "label": int(pair.label), "qid": int(qid),
            "source": r["source"], "similarity": r.get("similarity"), "matched_qid": int(mq),
            "correct_hit": (bool(q.cluster.values[mq] == q.cluster.values[qid])
                            if r["source"] == "cache" else None),
            "client_ms": client_ms, **{f"server_{k}_ms": v for k, v in r["latency_ms"].items()},
            "prompt_tokens": r["tokens"]["prompt"], "completion_tokens": r["tokens"]["completion"],
            "cost_usd": r["cost_usd"], "saved_usd": r["saved_usd"]})

    for phase, col, mode in [("fill", "qid1", None), ("query", "qid2", None),
                             ("no_cache", "qid2", "none")]:
        t = time.perf_counter()
        sent = 0
        for _, p in pairs.iterrows():
            if int(p.pair_id) in excluded:
                continue
            ask(phase, p, p[col], mode)
            sent += 1
        print(f"[exp3] phase {phase}: {sent} requests in {time.perf_counter() - t:.0f}s "
              f"({len(failures)} failures so far)", flush=True)

    df = pd.DataFrame(records)
    df = df[~df.pair_id.isin(excluded)]  # keep only pairs that completed all three phases
    out = config.run_results_dir()
    df.to_csv(out / "latency_requests.csv", index=False)

    def dist(x):
        x = np.asarray(x, dtype=float)
        return {"n": int(len(x)), "mean": float(x.mean()) if len(x) else None,
                "p50": float(np.percentile(x, 50)) if len(x) else None,
                "p95": float(np.percentile(x, 95)) if len(x) else None}

    qp = df[df.phase == "query"]
    llm = df[df.source == "llm"]
    summary = {
        "embed_model": health["embed_model"], "llm_backend": health["llm_backend"],
        "llm_model": health["llm_model"], "threshold": tau, "pairs_sampled": args.n,
        "pairs": int(args.n - len(excluded)), "pairs_excluded": len(excluded),
        "failures": failures,
        "query_phase_hit_rate": float((qp.source == "cache").mean()),
        "query_phase_hit_precision": (float(qp[qp.source == "cache"].correct_hit.mean())
                                      if (qp.source == "cache").any() else None),
        "latency_client_ms": {
            "no_cache_llm": dist(df[df.phase == "no_cache"].client_ms),
            "semantic_hit": dist(qp[qp.source == "cache"].client_ms),
            "semantic_miss": dist(df[(df.phase != "no_cache") & (df.source == "llm")].client_ms)},
        "server_breakdown_ms_mean": {
            "embed": float(df[df.phase != "no_cache"].server_embed_ms.mean()),
            "search": float(df[df.phase != "no_cache"].server_search_ms.mean()),
            "llm": float(llm.server_llm_ms.mean())},
        "tokens_per_llm_call": {"prompt_mean": float(llm.prompt_tokens.mean()),
                                "completion_mean": float(llm.completion_tokens.mean()),
                                "calls": int(len(llm))},
        "measured_cost_usd": {"total_spent": float(df.cost_usd.sum()),
                              "per_llm_call_mean": float(llm.cost_usd.mean())},
    }
    (out / "latency_summary.json").write_text(json.dumps(summary, indent=2))
    hits = qp[qp.source == "cache"].copy()
    if len(hits):
        hits["query"] = q.text.values[hits.qid.values]
        hits["matched"] = q.text.values[hits.matched_qid.values]
        hits[["query", "matched", "similarity", "correct_hit", "label"]].to_csv(
            out / "hit_examples.csv", index=False)
    post("/v1/admin/flush", {})
    print(json.dumps(summary, indent=2))
    files = ["latency_requests.csv", "latency_summary.json", "env_exp_latency.json"]
    files += ["hit_examples.csv"] if len(hits) else []
    datasets.publish(*(out / f for f in files))


if __name__ == "__main__":
    main()
