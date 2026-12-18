#!/usr/bin/env python3
"""Job - scalability test (rubric B6): load the gateway through the Application Load Balancer and
record how the web Auto Scaling group reacts.

* C concurrent clients send /v1/ask (semantic mode) for LOAD_MINUTES. Clients keep no cookies, so the
  ALB spreads the requests over all instances in both Availability Zones. A fixed set of 24 prompts is
  used: after the first miss per instance everything is a cache hit, so the load costs almost no
  Bedrock money but every request still runs the embedding model (CPU work on the instance).
* Every 15 s: Auto Scaling group desired / in-service capacity and the group's average CPU (CloudWatch,
  1-minute detailed monitoring).
* Then COOLDOWN_MINUTES without load, to see the CPU fall (scale-in needs ~15 min and is not waited for).
Outputs: load_test_requests.csv, load_test_timeline.csv, load_test_summary.json
"""
import concurrent.futures as cf
import datetime
import json
import os
import sys
import threading
import time
from pathlib import Path

import boto3
import numpy as np
import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from semcache import config, datasets, envinfo  # noqa: E402

PROMPTS = [
    "How can I learn Python quickly?", "What is the fastest way to learn Python?",
    "What are the health benefits of green tea?", "Is green tea good for your health?",
    "How do I improve my English speaking skills?", "How can I speak English more fluently?",
    "What is machine learning?", "Can you explain machine learning in simple words?",
    "How do I lose weight fast?", "What is the quickest way to lose weight?",
    "What is the best way to save money?", "How can I save more money each month?",
    "How does a solar panel work?", "How do solar panels produce electricity?",
    "What causes earthquakes?", "Why do earthquakes happen?",
    "How can I sleep better at night?", "What should I do to improve my sleep?",
    "What is cloud computing?", "Can you explain what cloud computing is?",
    "How do vaccines work?", "How does a vaccine protect the body?",
    "What is the capital of Australia?", "Which city is the capital of Australia?",
]


def now():
    return datetime.datetime.now(datetime.timezone.utc)


def main():
    conc = int(os.environ.get("LOAD_CONCURRENCY", "48"))
    load_min = float(os.environ.get("LOAD_MINUTES", "14"))
    cool_min = float(os.environ.get("COOLDOWN_MINUTES", "6"))
    base = config.ALB_URL
    envinfo.write_run_info("load_test", {"args": {"concurrency": conc, "load_minutes": load_min,
                                                  "cooldown_minutes": cool_min, "target": base}})
    key = os.environ.get("SEMCACHE_API_KEY", "")
    asg = boto3.client("autoscaling", region_name=config.AWS_REGION)
    cw = boto3.client("cloudwatch", region_name=config.AWS_REGION)

    def group():
        g = asg.describe_auto_scaling_groups(AutoScalingGroupNames=[config.ASG_NAME])["AutoScalingGroups"][0]
        ins = [i for i in g["Instances"] if i["LifecycleState"] == "InService"]
        return g, ins

    def asg_cpu():
        end = now()
        r = cw.get_metric_statistics(Namespace="AWS/EC2", MetricName="CPUUtilization",
                                     Dimensions=[{"Name": "AutoScalingGroupName", "Value": config.ASG_NAME}],
                                     StartTime=end - datetime.timedelta(minutes=4), EndTime=end,
                                     Period=60, Statistics=["Average"])["Datapoints"]
        return sorted(r, key=lambda d: d["Timestamp"])[-1]["Average"] if r else None

    g0, ins0 = group()
    print(f"[load] target {base}  ASG {config.ASG_NAME}: desired={g0['DesiredCapacity']} "
          f"in-service={len(ins0)} min={g0['MinSize']} max={g0['MaxSize']}", flush=True)

    records, timeline = [], []
    rec_lock = threading.Lock()
    stop_load = threading.Event()
    stop_all = threading.Event()
    t_start = time.time()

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
                ok = r.status_code == 200
                j = r.json() if ok else {}
                status, served, source = r.status_code, j.get("served_by"), j.get("source")
            except Exception as e:
                status, served, source = 0, None, f"error: {type(e).__name__}"
            ms = (time.perf_counter() - t) * 1e3
            with rec_lock:
                records.append({"t": time.time() - t_start, "status": status, "latency_ms": ms,
                                "served_by": served, "source": source})

    def monitor():
        while not stop_all.is_set():
            try:
                g, ins = group()
                timeline.append({"t": time.time() - t_start, "utc": now().isoformat(timespec="seconds"),
                                 "phase": "load" if not stop_load.is_set() else "cooldown",
                                 "desired": g["DesiredCapacity"], "in_service": len(ins),
                                 "instances": ",".join(sorted(i["InstanceId"] for i in ins)),
                                 "azs": ",".join(sorted(i["AvailabilityZone"] for i in ins)),
                                 "asg_cpu_avg": asg_cpu()})
                last = timeline[-1]
                print(f"[load] t={last['t']:5.0f}s {last['phase']:8s} desired={last['desired']} "
                      f"in-service={last['in_service']} cpu={last['asg_cpu_avg']} requests={len(records)}",
                      flush=True)
            except Exception as e:
                print(f"[load] monitor error {e}", flush=True)
            stop_all.wait(15)

    mon = threading.Thread(target=monitor, daemon=True)
    mon.start()
    with cf.ThreadPoolExecutor(conc) as ex:
        futs = [ex.submit(client, i) for i in range(conc)]
        stop_load.wait(load_min * 60)
        stop_load.set()
        cf.wait(futs)
    load_end = time.time() - t_start
    stop_all.wait(cool_min * 60)
    stop_all.set()
    mon.join(timeout=30)

    out = config.run_results_dir()
    df = pd.DataFrame(records)
    tl = pd.DataFrame(timeline)
    df.to_csv(out / "load_test_requests.csv", index=False)
    tl.to_csv(out / "load_test_timeline.csv", index=False)
    acts = asg.describe_scaling_activities(AutoScalingGroupName=config.ASG_NAME, MaxRecords=20)["Activities"]
    since = now() - datetime.timedelta(seconds=time.time() - t_start + 60)
    acts = [{"start": a["StartTime"].isoformat(timespec="seconds"), "status": a["StatusCode"],
             "description": a["Description"], "cause": a["Cause"][:300]}
            for a in acts if a["StartTime"] >= since]
    ok = df[df.status == 200]
    per_inst = ok.served_by.value_counts().to_dict()
    first_scale = next((r["t"] for r in timeline if r["desired"] > g0["DesiredCapacity"]), None)
    first_new = next((r["t"] for r in timeline if r["in_service"] > len(ins0)), None)
    summary = {
        "target": base, "asg": config.ASG_NAME, "concurrency": conc, "load_seconds": round(load_end),
        "requests": int(len(df)), "ok": int(len(ok)), "errors": int((df.status != 200).sum()),
        "throughput_rps": round(len(ok) / load_end, 1),
        "latency_ms": {"p50": float(np.percentile(ok.latency_ms, 50)), "p95": float(np.percentile(ok.latency_ms, 95))},
        "hit_share": float((ok.source == "cache").mean()),
        "instances_start": len(ins0), "desired_start": g0["DesiredCapacity"],
        "max_in_service": int(tl.in_service.max()), "max_desired": int(tl.desired.max()),
        "seconds_to_scale_out_decision": first_scale, "seconds_to_new_instance_in_service": first_new,
        "max_asg_cpu": float(tl.asg_cpu_avg.dropna().max()) if tl.asg_cpu_avg.notna().any() else None,
        "requests_per_instance": per_inst,
        "availability_zones_seen": sorted({str(s).split("(")[-1].rstrip(")") for s in per_inst}),
        "scaling_activities": acts,
    }
    (out / "load_test_summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps({k: v for k, v in summary.items() if k != "scaling_activities"}, indent=2))
    datasets.publish(*(out / f for f in ["load_test_requests.csv", "load_test_timeline.csv",
                                          "load_test_summary.json", "env_load_test.json"]))


if __name__ == "__main__":
    main()
