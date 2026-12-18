#!/usr/bin/env python3
"""Kubernetes autoscaling test on Amazon EKS (run by jobs/deploy_eks.sh on the EC2 worker).

C concurrent clients send /v1/ask through the ALB listener :8081 (-> NodePort -> gateway pods) for HPA_LOAD_MIN
minutes, then the test keeps watching for HPA_COOL_MIN minutes. Every 15 s it records the HorizontalPodAutoscaler
(current CPU utilisation, desired and current replicas) and the running pods per node, read with kubectl.
Outputs: eks_hpa_timeline.csv, eks_hpa_requests.csv, eks_hpa_summary.json (results/<run>/ and S3)."""
import json
import os
import subprocess
import sys
import threading
import time
from collections import Counter
from pathlib import Path

import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from semcache import config, datasets, envinfo  # noqa: E402

PROMPTS = ["How can I learn Python quickly?", "What is the best way to lose weight?",
           "How do I improve my English speaking?", "What is machine learning?",
           "How can I make money online?", "What are the benefits of meditation?",
           "How do I get a job at Google?", "Which is the best programming language to learn first?"]
NS = os.environ.get("PROJECT", "semcache")
DEPLOY = f"{NS}-gateway"


def kubectl_json(*args):
    out = subprocess.run(["kubectl", *args, "-o", "json"], capture_output=True, text=True, timeout=30)
    return json.loads(out.stdout) if out.returncode == 0 and out.stdout else {}


def main():
    conc = int(os.environ.get("HPA_CLIENTS", "32"))
    load_min = float(os.environ.get("HPA_LOAD_MIN", "6"))
    cool_min = float(os.environ.get("HPA_COOL_MIN", "4"))
    base = os.environ.get("EKS_URL") or f"{config.ALB_URL}:8081"
    key = os.environ.get("SEMCACHE_API_KEY", "")
    envinfo.write_run_info("eks_hpa_test", {"args": {"clients": conc, "load_minutes": load_min,
                                                     "cooldown_minutes": cool_min, "target": base}})
    out = config.run_results_dir()
    stop_load, stop_all = threading.Event(), threading.Event()
    recs, timeline, lock = [], [], threading.Lock()
    t0 = time.time()

    def client(i):
        s = requests.Session()
        s.cookies.set_policy(__import__("http.cookiejar").cookiejar.DefaultCookiePolicy(allowed_domains=[]))
        s.headers["X-API-Key"] = key
        n = i
        while not stop_load.is_set():
            prompt = PROMPTS[n % len(PROMPTS)]
            n += conc
            t = time.perf_counter()
            try:
                r = s.post(f"{base}/v1/ask", json={"prompt": prompt, "mode": "semantic"}, timeout=60)
                j = r.json() if r.status_code == 200 else {}
                status, served = r.status_code, j.get("served_by")
            except Exception as e:  # noqa: BLE001
                status, served = 0, f"error: {type(e).__name__}"
            with lock:
                recs.append({"t": round(time.time() - t0, 2), "status": status,
                             "latency_ms": round((time.perf_counter() - t) * 1000, 1), "served_by": served})

    def watch():
        while not stop_all.is_set():
            hpa = kubectl_json("-n", NS, "get", "hpa", DEPLOY)
            pods = kubectl_json("-n", NS, "get", "pods", "-l", f"app={DEPLOY}")
            st, sp = hpa.get("status", {}), hpa.get("spec", {})
            cpu = next((m.get("resource", {}).get("current", {}).get("averageUtilization")
                        for m in st.get("currentMetrics") or [] if m.get("type") == "Resource"), None)
            running = [p for p in pods.get("items", []) if p.get("status", {}).get("phase") == "Running"]
            ready = [p for p in running if all(c.get("ready") for c in p["status"].get("containerStatuses", []))]
            with lock:
                n_req = len(recs)
            timeline.append({"t": round(time.time() - t0, 1), "phase": "load" if not stop_load.is_set() else "cooldown",
                             "hpa_cpu_pct": cpu, "desired_replicas": st.get("desiredReplicas"),
                             "current_replicas": st.get("currentReplicas"), "running_pods": len(running),
                             "ready_pods": len(ready), "min": sp.get("minReplicas"), "max": sp.get("maxReplicas"),
                             "requests_so_far": n_req,
                             "pods_per_node": json.dumps(Counter(p["spec"].get("nodeName") for p in running))})
            print(f"[hpa] t={timeline[-1]['t']:6.0f}s cpu={cpu}% desired={st.get('desiredReplicas')} "
                  f"ready={len(ready)} requests={n_req}", flush=True)
            stop_all.wait(15)

    w = threading.Thread(target=watch, daemon=True)
    w.start()
    threads = [threading.Thread(target=client, args=(i,), daemon=True) for i in range(conc)]
    for th in threads:
        th.start()
    time.sleep(load_min * 60)
    stop_load.set()
    for th in threads:
        th.join(timeout=70)
    t_load_end = time.time() - t0
    time.sleep(cool_min * 60)
    stop_all.set()
    w.join(timeout=40)

    df, tl = pd.DataFrame(recs), pd.DataFrame(timeline)
    df.to_csv(out / "eks_hpa_requests.csv", index=False)
    tl.to_csv(out / "eks_hpa_timeline.csv", index=False)
    ok = df[df.status == 200] if len(df) else df
    first_up = tl[(tl.desired_replicas.fillna(0) > tl["min"].fillna(2))]
    summary = {
        "target": base, "clients": conc, "load_seconds": round(t_load_end), "requests": int(len(df)),
        "ok": int(len(ok)), "errors": int(len(df) - len(ok)),
        "throughput_rps": round(len(ok) / max(t_load_end, 1), 1),
        "latency_ms": {"p50": float(ok.latency_ms.quantile(0.5)) if len(ok) else None,
                       "p95": float(ok.latency_ms.quantile(0.95)) if len(ok) else None},
        "replicas_start": int(tl.current_replicas.dropna().iloc[0]) if tl.current_replicas.notna().any() else None,
        "replicas_max": int(tl.current_replicas.max()) if tl.current_replicas.notna().any() else None,
        "ready_pods_max": int(tl.ready_pods.max()) if len(tl) else None,
        "replicas_end": int(tl.current_replicas.dropna().iloc[-1]) if tl.current_replicas.notna().any() else None,
        "max_hpa_cpu_pct": float(tl.hpa_cpu_pct.max()) if tl.hpa_cpu_pct.notna().any() else None,
        "seconds_to_scale_out_decision": float(first_up.t.iloc[0]) if len(first_up) else None,
        "pods_that_answered": int(ok.served_by.nunique()) if len(ok) else 0,
        "requests_per_pod": {str(k): int(v) for k, v in ok.served_by.value_counts().items()} if len(ok) else {},
    }
    (out / "eks_hpa_summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2), flush=True)
    datasets.publish(out / "eks_hpa_requests.csv", out / "eks_hpa_timeline.csv", out / "eks_hpa_summary.json",
                     out / "env_eks_hpa_test.json")


if __name__ == "__main__":
    main()
