#!/usr/bin/env python3
"""Job 3 - embed every question used by the experiments with each embedding model (EC2 CPU).

Reads processed tables from S3, writes processed/qqp/embeddings/<model>.npy (+ qid order) to
S3 and results/<RUN_ID>/embed_stats.json (throughput and single-query latency per model)."""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from semcache import config, datasets, envinfo, storage  # noqa: E402
from semcache.embedder import Embedder  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", default=list(config.MODELS))
    ap.add_argument("--batch", type=int, default=128)
    ap.add_argument("--latency-samples", type=int, default=300)
    args = ap.parse_args()
    envinfo.write_run_info("embed", {"args": vars(args)})

    q = datasets.fetch_table("questions")
    tune, test = datasets.fetch_table("pairs_tune"), datasets.fetch_table("pairs_test")
    stream = datasets.fetch_table("stream")
    needed = np.unique(np.concatenate([tune.qid1, tune.qid2, test.qid1, test.qid2, stream.qid]))
    texts = q.text.values[needed]
    print(f"[embed] {len(needed):,} questions to embed", flush=True)

    rng = np.random.default_rng(config.SEED)
    lat_sample = texts[rng.choice(len(texts), size=args.latency_samples, replace=False)]
    out_dir = config.DATA_DIR / "processed"
    stats = {}
    for key in args.models:
        if key == "minilm_ft":
            datasets.ensure_finetuned_model()
        emb = Embedder(config.MODELS[key])
        t = time.perf_counter()
        E = emb.encode(texts, batch_size=args.batch, show_progress=False)
        secs = time.perf_counter() - t

        for s in lat_sample[:10]:  # warm-up
            emb.encode_one(s)
        lat = []
        for s in lat_sample:
            t1 = time.perf_counter()
            emb.encode_one(s)
            lat.append((time.perf_counter() - t1) * 1e3)
        lat = np.array(lat)

        np.save(out_dir / f"emb_{key}.npy", E)
        np.save(out_dir / f"emb_{key}_qids.npy", needed)
        storage.upload(config.CONTAINER_PROCESSED, out_dir / f"emb_{key}.npy",
                       f"{datasets.PREFIX}embeddings/{key}.npy")
        storage.upload(config.CONTAINER_PROCESSED, out_dir / f"emb_{key}_qids.npy",
                       f"{datasets.PREFIX}embeddings/{key}_qids.npy")
        stats[key] = {
            "model": config.MODELS[key], "dim": int(emb.dim), "questions": int(len(texts)),
            "load_seconds": round(emb.load_s, 2), "batch_seconds": round(secs, 1),
            "batch_throughput_per_s": round(len(texts) / secs, 1),
            "single_query_ms_mean": round(float(lat.mean()), 2),
            "single_query_ms_p50": round(float(np.percentile(lat, 50)), 2),
            "single_query_ms_p95": round(float(np.percentile(lat, 95)), 2),
        }
        print(f"[embed] {key}: {json.dumps(stats[key])}", flush=True)

    p = config.run_results_dir() / "embed_stats.json"
    p.write_text(json.dumps(stats, indent=2))
    datasets.publish(p, config.run_results_dir() / "env_embed.json")


if __name__ == "__main__":
    main()
