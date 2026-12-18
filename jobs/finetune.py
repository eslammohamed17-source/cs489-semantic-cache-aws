#!/usr/bin/env python3
"""Job 2 - fine-tune the all-MiniLM-L6-v2 embedding model for semantic caching, ON THE EC2 WORKER.

Training data: Quora Question Pairs from the cluster-disjoint training pool built by prepare_data
(no question cluster shared with the tune/test splits or the eviction workload, so there is no
leakage). Loss: OnlineContrastiveLoss on cosine distance (as in Phase 1 paper [2]): duplicate pairs
are pulled together, hard non-duplicates pushed apart. One epoch, as recommended by [2] to avoid
catastrophic forgetting.

Outputs: the trained model (s3://<bucket>/processed/qqp/models/minilm-qqp-ft.tar.gz), training loss log and
finetune_stats.json in results/<RUN_ID>/.
"""
import argparse
import json
import os
import sys
import tarfile
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from semcache import config, datasets, envinfo, storage  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pairs", type=int, default=int(os.environ.get("FT_PAIRS", "100000")))
    ap.add_argument("--epochs", type=float, default=1.0)
    ap.add_argument("--batch", type=int, default=64)
    ap.add_argument("--lr", type=float, default=2e-5)
    ap.add_argument("--warmup", type=float, default=0.1)
    args = ap.parse_args()
    envinfo.write_run_info("finetune", {"args": vars(args)})

    import torch
    from datasets import Dataset
    from sentence_transformers import (SentenceTransformer, SentenceTransformerTrainer,
                                       SentenceTransformerTrainingArguments, losses)

    torch.set_num_threads(os.cpu_count() or 1)
    torch.manual_seed(config.SEED)
    q = datasets.fetch_table("questions")
    train = datasets.fetch_table("pairs_train")
    train = train.sample(n=min(args.pairs, len(train)), random_state=config.SEED)
    texts = q.text.values
    ds = Dataset.from_dict({
        "sentence1": texts[train.qid1.values].tolist(),
        "sentence2": texts[train.qid2.values].tolist(),
        "label": train.label.astype(int).tolist(),
    })
    print(f"[finetune] {len(ds):,} training pairs ({train.label.mean():.1%} duplicates)", flush=True)

    model = SentenceTransformer(config.MODELS["minilm"], device="cpu")
    # QQP questions are short; without a cap one long question pads the whole batch to 256 tokens, which
    # costs time and memory (the free-plan worker has 8 GiB). 64 tokens cover almost every question.
    model.max_seq_length = int(os.environ.get("FT_MAX_SEQ", "64"))
    loss = losses.OnlineContrastiveLoss(model)
    work = config.DATA_DIR / "finetune_work"
    targs = SentenceTransformerTrainingArguments(
        output_dir=str(work), num_train_epochs=args.epochs, per_device_train_batch_size=args.batch,
        learning_rate=args.lr, warmup_ratio=args.warmup, logging_steps=25, save_strategy="no",
        report_to="none", seed=config.SEED, dataloader_num_workers=0)
    trainer = SentenceTransformerTrainer(model=model, args=targs, train_dataset=ds, loss=loss)
    t0 = time.perf_counter()
    result = trainer.train()
    secs = time.perf_counter() - t0
    print(f"[finetune] trained in {secs / 60:.1f} min", flush=True)

    out_dir = config.FINETUNED_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    model.save(str(out_dir))
    tgz = out_dir.parent / "minilm-qqp-ft.tar.gz"
    with tarfile.open(tgz, "w:gz") as t:
        t.add(out_dir, arcname=out_dir.name)
    storage.upload(config.CONTAINER_PROCESSED, tgz, datasets.MODEL_BLOB)

    res = config.run_results_dir()
    hist = pd.DataFrame([h for h in trainer.state.log_history if "loss" in h])
    hist.to_csv(res / "finetune_log.csv", index=False)
    stats = {
        "base_model": config.MODELS["minilm"], "loss": "OnlineContrastiveLoss (cosine, margin 0.5)",
        "train_pairs": int(len(ds)), "duplicate_share": round(float(train.label.mean()), 4),
        "epochs": args.epochs, "batch_size": args.batch, "learning_rate": args.lr,
        "warmup_ratio": args.warmup, "steps": int(trainer.state.global_step),
        "train_seconds": round(secs, 1), "pairs_per_second": round(len(ds) * args.epochs / secs, 1),
        "first_logged_loss": float(hist.loss.iloc[0]) if len(hist) else None,
        "final_logged_loss": float(hist.loss.iloc[-1]) if len(hist) else None,
        "trainer_train_loss": float(result.training_loss),
        "device": "cpu", "torch_threads": torch.get_num_threads(), "max_seq_length": model.max_seq_length,
        "model_blob": f"{config.CONTAINER_PROCESSED}/{datasets.MODEL_BLOB}",
    }
    (res / "finetune_stats.json").write_text(json.dumps(stats, indent=2))
    datasets.publish(res / "finetune_stats.json", res / "finetune_log.csv", res / "env_finetune.json")
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
