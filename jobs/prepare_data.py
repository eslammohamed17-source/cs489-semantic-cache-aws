#!/usr/bin/env python3
"""Job 1 - dataset preparation (runs on the EC2 worker).

Data flow:  public source --> s3://<bucket>/raw/qqp/ (unchanged copy)
            S3 raw/ --> EC2: clean, de-duplicate, build duplicate clusters,
                        tune/test splits, eviction workload
            --> s3://<bucket>/processed/qqp/*.parquet  +  results/<RUN_ID>/data_stats.json

Ground truth for cache correctness: two questions are "equivalent" when they are connected by a
chain of is_duplicate=1 pairs (connected components of the duplicate graph). A cache hit is
correct when the matched cached question is in the same component as the new question.
"""
import argparse
import hashlib
import json
import shutil
import sys
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from semcache import config, datasets, envinfo, storage  # noqa: E402
from semcache.textnorm import clean, exact_key  # noqa: E402

SOURCES = [
    {"name": "quora_original_tsv",
     "files": [("quora_duplicate_questions.tsv",
                "http://qim.fs.quoracdn.net/quora_duplicate_questions.tsv")]},
    {"name": "glue_qqp_parquet",
     "files": [("glue_qqp_train.parquet",
                "https://huggingface.co/datasets/nyu-mll/glue/resolve/main/qqp/train-00000-of-00001.parquet"),
               ("glue_qqp_validation.parquet",
                "https://huggingface.co/datasets/nyu-mll/glue/resolve/main/qqp/validation-00000-of-00001.parquet")]},
]


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(url: str, dest: Path) -> None:
    print(f"[data] downloading {url}", flush=True)
    with urllib.request.urlopen(url, timeout=120) as r, open(dest, "wb") as f:
        shutil.copyfileobj(r, f)
    if dest.stat().st_size < 1_000_000:
        raise RuntimeError(f"{dest.name} is only {dest.stat().st_size} bytes")


def ensure_raw_in_blob(raw_dir: Path) -> dict:
    """Make sure an unmodified copy of QQP is in S3 raw/qqp/. Returns the source used."""
    for src in SOURCES:
        if all(storage.exists(config.CONTAINER_RAW, f"qqp/{fn}") for fn, _ in src["files"]):
            print(f"[data] raw dataset already in S3 ({src['name']})", flush=True)
            return src
    for src in SOURCES:
        try:
            for fn, url in src["files"]:
                download(url, raw_dir / fn)
        except Exception as e:  # try the next mirror
            print(f"[data] source {src['name']} failed: {e}", flush=True)
            continue
        for fn, _ in src["files"]:
            storage.upload(config.CONTAINER_RAW, raw_dir / fn, f"qqp/{fn}")
        return src
    raise SystemExit("could not download Quora Question Pairs from any source")


def load_raw_from_blob(src: dict, raw_dir: Path) -> tuple[pd.DataFrame, dict]:
    files, digests = [], {}
    for fn, _ in src["files"]:
        p = storage.download(config.CONTAINER_RAW, f"qqp/{fn}", raw_dir / "from_blob" / fn)
        files.append(p)
        digests[fn] = sha256(p)
    if src["name"] == "quora_original_tsv":
        df = pd.read_csv(files[0], sep="\t")
        df = df.rename(columns={"question1": "q1", "question2": "q2", "is_duplicate": "label"})
    else:
        df = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
        df = df.rename(columns={"question1": "q1", "question2": "q2"})
    return df[["q1", "q2", "label"]], digests


def stratified_splits(labels: np.ndarray, n_tune: int, n_test: int, rng) -> tuple:
    perm = rng.permutation(len(labels))
    pos, neg = perm[labels[perm] == 1], perm[labels[perm] == 0]
    share = len(pos) / len(labels)
    tp, sp = round(n_tune * share), round(n_test * share)
    tn, sn = n_tune - tp, n_test - sp
    tune = np.concatenate([pos[:tp], neg[:tn]])
    test = np.concatenate([pos[tp:tp + sp], neg[tn:tn + sn]])
    return rng.permutation(tune), rng.permutation(test)


def build_stream(q: pd.DataFrame, rng, n_requests: int, n_topics: int, one_off_frac: float,
                 zipf_s: float) -> pd.DataFrame:
    """Request stream for the eviction experiment.

    QQP has no timestamps, so popularity is simulated: `n_topics` multi-question clusters get a
    Zipf(s) popularity; each topic request is a random paraphrase from that cluster. A fraction of
    requests are one-off questions (singleton clusters) that never repeat - the long tail.
    """
    sizes = q.groupby("cluster").size()
    multi = sizes.index[sizes.values >= 2].values
    single = sizes.index[sizes.values == 1].values
    topics = rng.choice(multi, size=min(n_topics, len(multi)), replace=False)
    w = 1.0 / np.arange(1, len(topics) + 1) ** zipf_s
    w /= w.sum()
    n_one = int(round(n_requests * one_off_frac))
    n_top = n_requests - n_one
    draws = rng.choice(len(topics), size=n_top, p=w)
    members = q[q.cluster.isin(topics)].groupby("cluster").qid.apply(np.array).to_dict()
    topic_qids = np.array([rng.choice(members[topics[t]]) for t in draws], dtype=np.int64)
    first_qid = q.groupby("cluster").qid.first()
    one_qids = first_qid.loc[rng.choice(single, size=n_one, replace=False)].values
    qids = np.concatenate([topic_qids, one_qids])
    kind = np.array(["topic"] * n_top + ["one_off"] * n_one)
    rank = np.concatenate([draws + 1, np.zeros(n_one, dtype=np.int64)])
    order = rng.permutation(n_requests)
    s = pd.DataFrame({"pos": np.arange(n_requests), "qid": qids[order], "kind": kind[order],
                      "topic_rank": rank[order]})
    s["cluster"] = q.cluster.values[s.qid.values]
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tune", type=int, default=10_000, help="pairs used to choose the threshold")
    ap.add_argument("--test", type=int, default=30_000, help="held-out pairs for reporting")
    ap.add_argument("--stream", type=int, default=50_000, help="requests in eviction workload")
    ap.add_argument("--topics", type=int, default=10_000)
    ap.add_argument("--one-off", type=float, default=0.30)
    ap.add_argument("--zipf", type=float, default=0.9)
    ap.add_argument("--train", type=int, default=100_000, help="pairs used to fine-tune the embedder")
    args = ap.parse_args()

    envinfo.write_run_info("prepare_data", {"args": vars(args)})
    rng = np.random.default_rng(config.SEED)
    raw_dir = config.DATA_DIR / "raw"
    out_dir = config.DATA_DIR / "processed"
    raw_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    src = ensure_raw_in_blob(raw_dir)
    df, digests = load_raw_from_blob(src, raw_dir)
    st = {"source": src["name"], "source_urls": [u for _, u in src["files"]],
          "raw_sha256": digests, "raw_pairs": int(len(df))}

    # ---- cleaning ---------------------------------------------------------------------------
    df = df.dropna(subset=["q1", "q2"]).copy()
    df["q1"], df["q2"] = df.q1.map(clean), df.q2.map(clean)
    df = df[(df.q1 != "") & (df.q2 != "")]
    st["removed_missing_or_empty"] = st["raw_pairs"] - int(len(df))
    same_text = df.q1.map(exact_key).values == df.q2.map(exact_key).values
    st["removed_identical_pairs"] = int(same_text.sum())
    df = df[~same_text]
    lo = np.where(df.q1.values < df.q2.values, df.q1.values, df.q2.values)
    hi = np.where(df.q1.values < df.q2.values, df.q2.values, df.q1.values)
    dup_rows = pd.Series(lo + "\x1f" + hi).duplicated().values
    st["removed_duplicate_rows"] = int(dup_rows.sum())
    df = df[~dup_rows].reset_index(drop=True)
    df["label"] = df.label.astype(int)
    st["clean_pairs"] = int(len(df))
    st["clean_duplicate_share"] = round(float(df.label.mean()), 4)

    # ---- question table and duplicate clusters ----------------------------------------------
    texts = pd.Index(pd.unique(np.concatenate([df.q1.values, df.q2.values])))
    q = pd.DataFrame({"qid": np.arange(len(texts), dtype=np.int64), "text": texts.values})
    df["qid1"] = texts.get_indexer(df.q1.values)
    df["qid2"] = texts.get_indexer(df.q2.values)
    d = df[df.label == 1]
    g = coo_matrix((np.ones(len(d)), (d.qid1.values, d.qid2.values)), shape=(len(q), len(q)))
    n_comp, comp = connected_components(g, directed=False)
    q["cluster"] = comp.astype(np.int64)
    sizes = q.groupby("cluster").size()
    neg = df[df.label == 0]
    st.update({
        "unique_questions": int(len(q)),
        "clusters": int(n_comp),
        "clusters_size_1": int((sizes == 1).sum()),
        "clusters_size_2": int((sizes == 2).sum()),
        "clusters_size_3_5": int(((sizes >= 3) & (sizes <= 5)).sum()),
        "clusters_size_6_plus": int((sizes >= 6).sum()),
        "largest_cluster": int(sizes.max()),
        "negative_pairs_inside_one_cluster": int(
            (q.cluster.values[neg.qid1.values] == q.cluster.values[neg.qid2.values]).sum()),
    })

    # ---- splits -----------------------------------------------------------------------------
    tune_idx, test_idx = stratified_splits(df.label.values, args.tune, args.test, rng)
    pairs = df[["qid1", "qid2", "label"]].copy()
    pairs.insert(0, "pair_id", np.arange(len(pairs), dtype=np.int64))
    tune, test = pairs.iloc[tune_idx].reset_index(drop=True), pairs.iloc[test_idx].reset_index(drop=True)
    st["tune_pairs"], st["test_pairs"] = int(len(tune)), int(len(test))
    st["tune_duplicate_share"] = round(float(tune.label.mean()), 4)
    st["test_duplicate_share"] = round(float(test.label.mean()), 4)

    # ---- eviction workload ------------------------------------------------------------------
    stream = build_stream(q, rng, args.stream, args.topics, args.one_off, args.zipf)

    # ---- training pairs for fine-tuning: no question cluster shared with tune/test/stream ----
    held = np.unique(q.cluster.values[np.concatenate(
        [tune.qid1, tune.qid2, test.qid1, test.qid2, stream.qid])])
    c1, c2 = q.cluster.values[pairs.qid1.values], q.cluster.values[pairs.qid2.values]
    pool = pairs[~(np.isin(c1, held) | np.isin(c2, held))]
    train = pool.sample(n=min(len(pool), args.train), random_state=config.SEED).reset_index(drop=True)
    st.update({"train_pool_pairs_cluster_disjoint": int(len(pool)), "train_pairs": int(len(train)),
               "train_duplicate_share": round(float(train.label.mean()), 4)})
    seen_c, seen_q, reuse, exact_rep = set(), set(), 0, 0
    for c, qid in zip(stream.cluster.values, stream.qid.values):
        reuse += c in seen_c
        exact_rep += qid in seen_q
        seen_c.add(c)
        seen_q.add(qid)
    st.update({
        "stream_requests": int(len(stream)),
        "stream_unique_questions": int(stream.qid.nunique()),
        "stream_unique_clusters": int(stream.cluster.nunique()),
        "stream_oracle_reuse_rate": round(reuse / len(stream), 4),
        "stream_exact_repeat_rate": round(exact_rep / len(stream), 4),
        "stream_params": {"topics": args.topics, "one_off_frac": args.one_off, "zipf_s": args.zipf},
    })

    # ---- write + upload ---------------------------------------------------------------------
    outputs = {"questions": q, "pairs_clean": pairs, "pairs_tune": tune, "pairs_test": test,
               "pairs_train": train, "stream": stream}
    for name, frame in outputs.items():
        p = out_dir / f"{name}.parquet"
        frame.to_parquet(p, index=False)
        storage.upload(config.CONTAINER_PROCESSED, p, f"{datasets.PREFIX}{name}.parquet")

    stats_path = config.run_results_dir() / "data_stats.json"
    stats_path.write_text(json.dumps(st, indent=2))
    datasets.publish(stats_path, config.run_results_dir() / "env_prepare_data.json")
    print(json.dumps(st, indent=2))


if __name__ == "__main__":
    main()
