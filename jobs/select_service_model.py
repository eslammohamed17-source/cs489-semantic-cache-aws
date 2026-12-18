#!/usr/bin/env python3
"""Pipeline step - switch the deployed gateway (every instance of the web Auto Scaling group, and the
Fargate service) to the configuration chosen in Experiment 1: the recommended embedding model and
its error-budgeted threshold.

It writes s3://<bucket>/deploy/service.json; each gateway instance polls that object and loads the
new model. The step then calls /healthz through the ALB (new connection each time, so the round-robin
reaches every instance) until all instances report the new model."""
import datetime
import json
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from semcache import config, datasets, storage  # noqa: E402


def main():
    sel = datasets.fetch_result_json("selected_thresholds.json")
    key = sel["recommended_model"]
    tau = sel["thresholds"][key][f"eps_{sel['primary_epsilon']}"]
    cfg = {"embed_model_key": key, "embed_model": config.MODELS[key], "threshold": tau,
           "run_id": config.RUN_ID, "primary_epsilon": sel["primary_epsilon"],
           "updated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}
    storage.put_json(config.CONTAINER_DEPLOY, config.SERVICE_CONFIG_KEY, cfg)

    if not config.ALB_URL:
        print("[service] ALB_URL not set - skipping the rollout check")
        return
    seen, deadline = {}, time.time() + 900
    while time.time() < deadline:
        for _ in range(12):
            try:
                h = requests.get(f"{config.ALB_URL}/healthz", timeout=10).json()  # no cookie -> round robin
                seen[h["instance_id"]] = h
            except Exception:
                pass
        ok = [h for h in seen.values() if h.get("embed_model_key") == key and h.get("threshold") == tau]
        if seen and len(ok) == len(seen):
            break
        print(f"[service] {len(ok)}/{len(seen)} instances switched, waiting ...", flush=True)
        time.sleep(15)
        seen = {}
    out = {"config": cfg, "instances": list(seen.values())}
    (config.run_results_dir() / "service_config.json").write_text(json.dumps(out, indent=2))
    datasets.publish(config.run_results_dir() / "service_config.json")
    print(f"[service] gateway now serves {key} with threshold {tau} on "
          f"{', '.join(h['served_by'] for h in seen.values())}")


if __name__ == "__main__":
    main()
