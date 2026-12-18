"""Read processed data from / write results to Amazon S3.

Every experiment job downloads its inputs from s3://<bucket>/processed/ and uploads its outputs
to s3://<bucket>/results/<RUN_ID>/, so the jobs only communicate through cloud storage."""
import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import config, storage

PREFIX = "qqp/"


def _local(name: str) -> Path:
    return config.DATA_DIR / "processed" / name


def fetch_table(name: str) -> pd.DataFrame:
    p = storage.download(config.CONTAINER_PROCESSED, f"{PREFIX}{name}.parquet",
                         _local(f"{name}.parquet"))
    return pd.read_parquet(p)


def fetch_embeddings(key: str, n_questions: int):
    """Returns (E, row_of): E[row_of[qid]] is the embedding of question qid (row_of = -1 if absent)."""
    E = np.load(storage.download(config.CONTAINER_PROCESSED, f"{PREFIX}embeddings/{key}.npy",
                                 _local(f"emb_{key}.npy")))
    qids = np.load(storage.download(config.CONTAINER_PROCESSED, f"{PREFIX}embeddings/{key}_qids.npy",
                                    _local(f"emb_{key}_qids.npy")))
    row_of = np.full(n_questions, -1, dtype=np.int64)
    row_of[qids] = np.arange(len(qids))
    return E, row_of


MODEL_BLOB = f"{PREFIX}models/minilm-qqp-ft.tar.gz"


def ensure_finetuned_model() -> Path:
    """Make the fine-tuned model available locally (download it from S3 if needed)."""
    import tarfile

    d = config.FINETUNED_DIR
    if (d / "config.json").exists():
        return d
    tgz = storage.download(config.CONTAINER_PROCESSED, MODEL_BLOB, d.parent / "minilm-qqp-ft.tar.gz")
    with tarfile.open(tgz) as t:
        t.extractall(d.parent)
    return d


def publish(*paths) -> None:
    for p in paths:
        p = Path(p)
        storage.upload(config.CONTAINER_RESULTS, p, f"{config.RUN_ID}/{p.name}")


def publish_run_dir() -> None:
    """Upload everything in results/<RUN_ID>/ (figures and tables included). The console screenshots and their
    captions (screenshots/, screenshots.json) are added to S3 from CloudShell after the run, so S3 is their
    source of truth and a local copy is never uploaded over them."""
    run = config.run_results_dir()
    for p in sorted(run.rglob("*")):
        rel = p.relative_to(run).as_posix()
        if p.is_file() and rel != "screenshots.json" and not rel.startswith("screenshots/"):
            storage.upload(config.CONTAINER_RESULTS, p, f"{config.RUN_ID}/{rel}")


def fetch_result_json(name: str) -> dict:
    p = storage.download(config.CONTAINER_RESULTS, f"{config.RUN_ID}/{name}",
                         config.run_results_dir() / name)
    return json.loads(p.read_text())


def fetch_result_csv(name: str) -> pd.DataFrame:
    p = storage.download(config.CONTAINER_RESULTS, f"{config.RUN_ID}/{name}",
                         config.run_results_dir() / name)
    return pd.read_csv(p)
