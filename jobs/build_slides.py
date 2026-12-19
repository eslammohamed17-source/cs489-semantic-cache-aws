#!/usr/bin/env python3
"""Builds the presentation ON THE EC2 WORKER: collects this run's numbers into slides_data.json, runs the
pptxgenjs generator (jobs/build_slides.js), validates the .pptx and renders PDF + slide previews.
Output: results/<RUN_ID>/deliverables/CS489_Phase2_Presentation.{pptx,pdf} + slides_preview/"""
import json
import subprocess
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from semcache import config, datasets, envinfo  # noqa: E402


def main():
    envinfo.write_run_info("build_slides")
    run = config.run_results_dir()
    out = run / "deliverables"
    out.mkdir(exist_ok=True)

    def j(n):
        return json.loads((run / n).read_text())

    meta = json.loads((config.ROOT / "config" / "report.json").read_text())
    ds, ft, sel, lat, cost = (j("data_stats.json"), j("finetune_stats.json"), j("selected_thresholds.json"),
                              j("latency_summary.json"), j("cost_model.json"))
    aws = j("env_finetune.json")["aws"]
    for name in ["load_test_summary.json", "aws_evidence.json", "eks_hpa_summary.json"]:
        if not (run / name).exists():
            try:
                datasets.fetch_result_json(name)
            except Exception as e:
                print(f"[slides] missing {name}: {e}")
    lsum = j("load_test_summary.json") if (run / "load_test_summary.json").exists() else {}
    evd = j("aws_evidence.json") if (run / "aws_evidence.json").exists() else {}
    hsum = j("eks_hpa_summary.json") if (run / "eks_hpa_summary.json").exists() else {}
    kube = evd.get("kubernetes") or {}
    kng = (kube.get("nodegroups") or [{}])[0]
    try:
        cpu_target = float(evd["scaling"]["policies"][0]["target"])
    except Exception:
        cpu_target = 50.0
    full = pd.read_csv(run / "table_main_full.csv")
    sweep = pd.read_csv(run / "threshold_sweep.csv")
    evic = pd.read_csv(run / "eviction.csv")
    ftlog = pd.read_csv(run / "finetune_log.csv")
    eps = sel["primary_epsilon"]
    eps_name = f"Proposed: error budget {int(round(eps * 100))}%"
    llm = cost["llm_model"]
    cc = f"cost_per_100k_usd[{llm}]"

    def r(model, method):
        x = full[(full.model == model) & (full.method == method)].iloc[0]
        return {"hit": float(x.hit_rate), "err": float(x.error_rate), "prec": float(x.hit_precision)
                if pd.notna(x.hit_precision) else None, "cost": float(x[cc]), "red": float(x.cost_reduction),
                "tau": None if pd.isna(x.threshold) else float(x.threshold)}

    methods = [("No cache", r("minilm", "No cache")), ("Exact match", r("minilm", "Exact-match cache")),
               ("GPTCache-style τ=0.70", r("minilm", "Semantic, GPTCache default")),
               ("Calibration only", r("minilm", eps_name)),
               ("Fine-tune only", r("minilm_ft", "Semantic, GPTCache default")),
               ("Proposed", r("minilm_ft", eps_name))]
    test = sweep[sweep.split == "test"]
    sw = {m: {"t": test[test.model == m].threshold.round(2).tolist(),
              "hit": test[test.model == m].hit_rate.round(4).tolist(),
              "err": test[test.model == m].error_rate.round(4).tolist()} for m in config.MODELS}
    se = evic[evic.cache == "semantic"].copy()
    bounded = se[se.capacity.astype(str) != "unbounded"].copy()
    bounded["cap"] = bounded.capacity.astype(int)
    ev = {p: bounded[bounded.policy == p].sort_values("cap")[["cap", "hit_rate"]].values.tolist()
          for p in ["lru", "lfu", "fifo"]}
    step = max(1, len(ftlog) // 60)
    L = lat["latency_client_ms"]
    data = {
        "meta": meta, "run_id": config.RUN_ID, "aws": aws, "bucket": config.S3_BUCKET, "cpu_target": cpu_target,
        "arch_png": ("architecture_aws.png" if (run / "figures" / "architecture_aws.png").exists()
                     else "fig0_architecture.png"),
        "load": {"instances_start": lsum.get("instances_start", 2), "max_in_service": lsum.get("max_in_service", 2),
                 "azs": lsum.get("availability_zones_seen", []) or ["2 AZs"],
                 "concurrency": lsum.get("concurrency", 48), "minutes": lsum.get("load_seconds", 840) / 60,
                 "requests": lsum.get("ok", 0), "errors": lsum.get("errors", 0),
                 "scale_min": (lsum.get("seconds_to_scale_out_decision") or 0) / 60,
                 "max_cpu": lsum.get("max_asg_cpu") or 0,
                 "throughput_rps": lsum.get("throughput_rps", 0.0), "p50": lsum.get("latency_ms", {}).get("p50", 0.0)},
        "eks": ({"cluster": kube.get("cluster", "semcache-eks"), "version": kube.get("version", ""),
                 "nodes": (kng.get("scaling") or {}).get("desiredSize", 2),
                 "node_type": (kng.get("instance_types") or ["c7i-flex.large"])[0],
                 "pods_start": hsum.get("replicas_start"), "pods_max": hsum.get("replicas_max"),
                 "pods_end": hsum.get("replicas_end"), "rps": hsum.get("throughput_rps"),
                 "errors": hsum.get("errors"), "requests": hsum.get("ok"), "clients": hsum.get("clients"),
                 "minutes": (hsum.get("load_seconds") or 360) / 60, "max_cpu": hsum.get("max_hpa_cpu_pct"),
                 "scale_s": hsum.get("seconds_to_scale_out_decision")}
                if hsum and (run / "figures" / "fig11_eks_hpa.png").exists() else None),
        "live_pairs": lat.get("pairs", 150),
        "alb": config.ALB_URL, "shots": str(run / "screenshots"),
        "refs": json.loads((config.ROOT / "config" / "references.json").read_text(encoding="utf-8")),
        "llm": llm, "eps": eps, "tau": {k: v[f"eps_{eps}"] for k, v in sel["thresholds"].items()},
        "labels": config.MODEL_LABELS, "data": ds, "finetune": ft,
        "ftlog": {"step": ftlog.step.iloc[::step].tolist(), "loss": ftlog.loss.iloc[::step].round(4).tolist()},
        "methods": [{"name": n, **v} for n, v in methods], "sweep": sw, "eviction": ev,
        "oracle": float(evic[evic.cache == "oracle"].hit_rate.iloc[0]),
        "oracle_test": float(full.oracle_hit_rate.iloc[0]),   # share of test requests with an equivalent cached question
        "latency": {k: L[k] for k in L}, "tokens": cost["tokens_per_llm_call"],
        "no_cache_cost": cost["cost_per_call_usd"][llm] * 1e5, "vm_hourly": cost["vm_hourly_usd"],
        "hit_rate_live": lat["query_phase_hit_rate"], "figures": str(run / "figures"),
    }
    data_path = out / "slides_data.json"
    data_path.write_text(json.dumps(data, indent=1, default=float))
    pptx = out / "CS489_Phase2_Presentation.pptx"
    env = {"NODE_PATH": str(config.ROOT / "tools" / "node" / "node_modules"), "PATH": "/usr/bin:/bin"}
    subprocess.run(["node", str(config.ROOT / "jobs" / "build_slides.js"), str(data_path), str(pptx)],
                   check=True, env=env, cwd=str(config.ROOT / "tools" / "node"))
    v = subprocess.run([sys.executable, str(config.ROOT / "tools" / "pptx" / "office" / "validate.py"), str(pptx)],
                       capture_output=True, text=True)
    (out / "slides_validation.txt").write_text(v.stdout + v.stderr)
    print("[slides] validation:", (v.stdout + v.stderr).strip()[-600:], flush=True)
    try:
        subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(out), str(pptx)],
                       check=True, timeout=300, capture_output=True)
        prev = out / "slides_preview"
        prev.mkdir(exist_ok=True)
        for f in prev.glob("*.png"):
            f.unlink()
        subprocess.run(["pdftoppm", "-png", "-r", "75", str(out / "CS489_Phase2_Presentation.pdf"),
                        str(prev / "slide")], check=True, timeout=300)
    except Exception as ex:
        print(f"[slides] PDF rendering skipped: {ex}", flush=True)
    datasets.publish_run_dir()


if __name__ == "__main__":
    main()
