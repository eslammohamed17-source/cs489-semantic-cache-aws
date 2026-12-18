#!/usr/bin/env python3
"""Job 3 - Experiment 1: baselines vs semantic cache, threshold sweep and threshold selection.

Protocol (Phase 1, section C): for a split of QQP pairs, the first question of every pair is put
in the cache; the second question is then sent as a new prompt. The nearest cached question is
found with FAISS (cosine similarity). A hit is CORRECT if the matched question is equivalent to
the prompt (same duplicate cluster), otherwise it is a WRONG answer served from the cache.

Methods compared on the held-out TEST split:
  * No cache                         - every prompt goes to the LLM
  * Exact-match cache                - normalized string equality
  * Semantic cache, tau = 0.70       - GPTCache's default threshold (naive semantic baseline)
  * Semantic cache, tau = best-F1    - threshold tuned for pair-classification F1 (papers [1],[3])
  * PROPOSED: error-budgeted tau*    - lowest threshold whose error rate on the TUNE split is
                                       <= epsilon (most savings within an explicit error budget)
"""
import json
import sys
from pathlib import Path

import faiss
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from semcache import config, datasets, envinfo  # noqa: E402
from semcache.textnorm import exact_key  # noqa: E402

THRESHOLDS = np.round(np.arange(0.50, 0.995, 0.01), 2)
EPSILONS = [0.01, 0.02, 0.05]
PRIMARY_EPS = 0.02
GPTCACHE_DEFAULT = 0.70


def nearest_neighbour(pairs, E, row_of, cluster):
    cache_qids = np.unique(pairs.qid1.values)
    query_qids = pairs.qid2.values
    index = faiss.IndexFlatIP(E.shape[1])
    index.add(E[row_of[cache_qids]])
    D, I = index.search(E[row_of[query_qids]], 1)
    matched = cache_qids[I[:, 0]]
    same = cluster[matched] == cluster[query_qids]
    reusable = np.isin(cluster[query_qids], np.unique(cluster[cache_qids]))
    return D[:, 0], matched, same, reusable


def cache_metrics(hit, same, reusable) -> dict:
    n = len(hit)
    hits = int(hit.sum())
    correct = int((hit & same).sum())
    wrong = hits - correct
    return {"n": n, "hits": hits, "correct_hits": correct, "wrong_hits": wrong,
            "hit_rate": hits / n, "correct_hit_rate": correct / n, "error_rate": wrong / n,
            "hit_precision": correct / hits if hits else np.nan,
            "reuse_recall": correct / reusable.sum() if reusable.sum() else np.nan,
            "oracle_hit_rate": reusable.mean()}


def exact_baseline(pairs, texts, cluster, reusable) -> dict:
    keys = {}
    for qid in np.unique(pairs.qid1.values):
        keys.setdefault(exact_key(texts[qid]), qid)
    matched = np.array([keys.get(exact_key(texts[qid]), -1) for qid in pairs.qid2.values])
    hit = matched >= 0
    same = np.zeros(len(hit), dtype=bool)
    same[hit] = cluster[matched[hit]] == cluster[pairs.qid2.values[hit]]
    return cache_metrics(hit, same, reusable)


def pair_classification(pairs, E, row_of) -> pd.DataFrame:
    cos = (E[row_of[pairs.qid1.values]] * E[row_of[pairs.qid2.values]]).sum(1)
    y = pairs.label.values == 1
    rows = []
    for t in THRESHOLDS:
        pred = cos >= t
        tp, fp = int((pred & y).sum()), int((pred & ~y).sum())
        fn, tn = int((~pred & y).sum()), int((~pred & ~y).sum())
        prec = tp / (tp + fp) if tp + fp else np.nan
        rec = tp / (tp + fn)
        f1 = 2 * prec * rec / (prec + rec) if tp else 0.0
        rows.append({"threshold": t, "precision": prec, "recall": rec, "f1": f1,
                     "accuracy": (tp + tn) / len(y)})
    return pd.DataFrame(rows)


def main():
    envinfo.write_run_info("exp_threshold")
    out = config.run_results_dir()
    q = datasets.fetch_table("questions")
    texts, cluster = q.text.values, q.cluster.values
    splits = {"tune": datasets.fetch_table("pairs_tune"), "test": datasets.fetch_table("pairs_test")}

    sweep_rows, pc_rows, exact_rows, summary_rows, selected = [], [], [], [], {}
    for key in config.MODELS:
        E, row_of = datasets.fetch_embeddings(key, len(q))
        nn = {}
        for split, pairs in splits.items():
            sim, matched, same, reusable = nearest_neighbour(pairs, E, row_of, cluster)
            nn[split] = (sim, same, reusable)
            for t in THRESHOLDS:
                sweep_rows.append({"model": key, "split": split, "threshold": t,
                                   **cache_metrics(sim >= t, same, reusable)})
            pc = pair_classification(pairs, E, row_of)
            pc.insert(0, "split", split)
            pc.insert(0, "model", key)
            pc_rows.append(pc)
            if split == "test":
                pd.DataFrame({"pair_id": pairs.pair_id.values, "query_qid": pairs.qid2.values,
                              "matched_qid": matched, "similarity": sim, "correct_if_hit": same,
                              "label": pairs.label.values}).to_parquet(out / f"test_nn_{key}.parquet")

        # ---- threshold selection on TUNE only ---------------------------------------------
        sw = pd.DataFrame([r for r in sweep_rows if r["model"] == key and r["split"] == "tune"])
        sel = {}
        for eps in EPSILONS:
            ok = sw[sw.error_rate <= eps]
            sel[f"eps_{eps}"] = float(ok.threshold.min()) if len(ok) else float(THRESHOLDS[-1])
        pc_tune = pc_rows[-2]
        sel["best_f1"] = float(pc_tune.loc[pc_tune.f1.idxmax(), "threshold"])
        sel["gptcache_default"] = GPTCACHE_DEFAULT
        selected[key] = sel

        # ---- evaluation on TEST -------------------------------------------------------------
        sim, same, reusable = nn["test"]
        test_pairs = splits["test"]
        ex = exact_baseline(test_pairs, texts, cluster, reusable)
        exact_rows.append({"model": key, **ex})
        none = cache_metrics(np.zeros(len(sim), dtype=bool), same, reusable)
        rows = [("No cache", np.nan, none), ("Exact-match cache", np.nan, ex),
                ("Semantic, GPTCache default", GPTCACHE_DEFAULT, None),
                ("Semantic, best-F1 threshold", sel["best_f1"], None)]
        rows += [(f"Proposed: error budget {int(eps * 100)}%", sel[f"eps_{eps}"], None)
                 for eps in EPSILONS]
        for name, t, m in rows:
            m = m or cache_metrics(sim >= t, same, reusable)
            summary_rows.append({"model": key, "method": name, "threshold": t,
                                 "primary": name == f"Proposed: error budget {int(PRIMARY_EPS * 100)}%",
                                 **m})
        print(f"[exp1] {key}: selected thresholds {sel}", flush=True)

    sweep = pd.DataFrame(sweep_rows)
    sweep.to_csv(out / "threshold_sweep.csv", index=False)
    pd.concat(pc_rows).to_csv(out / "pair_classification.csv", index=False)
    pd.DataFrame(exact_rows).to_csv(out / "exact_baseline.csv", index=False)
    summary = pd.DataFrame(summary_rows)
    summary.to_csv(out / "summary_test.csv", index=False)

    # Recommended model = most cache hits on the TUNE split within the error budget (no test peeking)
    tune_hit = {}
    for key in config.MODELS:
        t = selected[key][f"eps_{PRIMARY_EPS}"]
        row = sweep[(sweep.model == key) & (sweep.split == "tune") & np.isclose(sweep.threshold, t)]
        tune_hit[key] = float(row.hit_rate.iloc[0])
    recommended = max(tune_hit, key=tune_hit.get)
    (out / "selected_thresholds.json").write_text(json.dumps(
        {"primary_epsilon": PRIMARY_EPS, "thresholds": selected, "tune_hit_rate_at_budget": tune_hit,
         "recommended_model": recommended}, indent=2))
    print(f"[exp1] recommended model (tune split): {recommended} {tune_hit}", flush=True)
    with pd.option_context("display.width", 200, "display.max_columns", 20):
        print(summary[["model", "method", "threshold", "hit_rate", "error_rate", "hit_precision"]])
    datasets.publish(*(out / n for n in ["threshold_sweep.csv", "pair_classification.csv",
                                          "exact_baseline.csv", "summary_test.csv",
                                          "selected_thresholds.json", "env_exp_threshold.json"]
                       + [f"test_nn_{k}.parquet" for k in config.MODELS]))


if __name__ == "__main__":
    main()
