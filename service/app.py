"""Semantic-cache gateway in front of a cloud LLM (FastAPI, port 8000).

Runs on every EC2 instance of the web Auto Scaling group (behind the Application Load Balancer)
and, as a Docker image from ECR, on ECS Fargate.

POST /v1/ask            {"prompt": "...", "mode": "semantic|exact|none" (optional)}
GET  /v1/stats          request counters, hit rate, money spent / saved, latency
GET  /v1/cache          most recent cache entries
POST /v1/admin/config   {"mode", "threshold", "capacity", "policy"}   (this instance only)
POST /v1/admin/reset    empty the cache and reset counters             (this instance only)
POST /v1/admin/flush    upload the request log to s3://<bucket>/results/service_logs/
GET  /healthz           liveness + model + which instance / Availability Zone answered (no key)
GET  /                  demo web page
GET  /results           read-only dashboard of experiment runs stored in S3 (no key)
All /v1 endpoints require the X-API-Key header (the key lives in AWS Secrets Manager).

Shared configuration: the pipeline writes s3://<bucket>/deploy/service.json (embedding model +
error-budgeted threshold chosen in Experiment 1); every instance polls it and switches over.
Metrics: request / hit / LLM-call counts, latency and money are pushed to CloudWatch (namespace
SemCache) every minute; request logs go to CloudWatch Logs through the CloudWatch agent.
"""
import datetime
import html
import json
import os
import re
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, Response
from pydantic import BaseModel, Field

from semcache import config, datasets, envinfo, storage
from semcache.cache import POLICIES, ExactMatchCache, SemanticCache
from semcache.embedder import Embedder
from semcache.llm import ContentFiltered, make_llm
from semcache.pricing import call_cost

API_KEY = os.environ.get("SEMCACHE_API_KEY", "")
DEFAULT_MODEL_KEY = os.environ.get("EMBED_MODEL_KEY", "minilm")
MODES = ("semantic", "exact", "none")
LOG_DIR = Path(os.environ.get("SEMCACHE_SERVICE_LOGS", config.RESULTS_DIR / "service_logs"))
STATIC = Path(__file__).resolve().parent / "static"
POLL_S = int(os.environ.get("CONFIG_POLL_SECONDS", "30"))
METRICS_S = int(os.environ.get("METRICS_SECONDS", "60"))


def utcnow() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


class State:
    def __init__(self):
        self.mode = os.environ.get("CACHE_MODE", "semantic")
        self.threshold = float(os.environ.get("CACHE_THRESHOLD", "0.85"))
        self.capacity = int(os.environ.get("CACHE_CAPACITY", "0"))
        self.policy = os.environ.get("CACHE_POLICY", "lfu")
        self.model_key = DEFAULT_MODEL_KEY
        self.embed_model = config.MODELS[self.model_key]
        self.config_etag = None
        self.config_run = None
        self.embedder = self.llm = self.sem = self.exact = None
        self.host = {}
        self.lock = threading.Lock()
        self.log_lock = threading.Lock()
        self.window = self.new_window()
        self.reset_stats()

    @staticmethod
    def new_window():
        return {"requests": 0, "hits": 0, "llm": 0, "lat_sum": 0.0, "hit_lat_sum": 0.0,
                "llm_lat_sum": 0.0, "spent": 0.0, "saved": 0.0, "errors": 0}

    def build_caches(self):
        self.sem = SemanticCache(self.embedder.dim, self.threshold, self.capacity or None, self.policy)
        self.exact = ExactMatchCache(self.capacity or None, self.policy)

    def reset_stats(self):
        self.stats = {"requests": 0, "cache_hits": 0, "llm_calls": 0, "cost_spent_usd": 0.0,
                      "cost_saved_usd": 0.0, "latency_ms_sum": 0.0, "hit_latency_ms_sum": 0.0,
                      "llm_latency_ms_sum": 0.0, "since_utc": utcnow()}

    def config_dict(self):
        return {"mode": self.mode, "threshold": self.threshold,
                "capacity": self.capacity or None, "policy": self.policy}


S = State()


def load_embedder(key: str) -> Embedder:
    if key == "minilm_ft":
        datasets.ensure_finetuned_model()
    e = Embedder(config.MODELS[key])
    e.encode_one("warm up")
    return e


def apply_shared_config(force: bool = False) -> bool:
    """Read s3://<bucket>/deploy/service.json and switch model / threshold if it changed."""
    if not config.S3_BUCKET:
        return False
    h = storage.head(config.CONTAINER_DEPLOY, config.SERVICE_CONFIG_KEY)
    if h is None or (h["ETag"] == S.config_etag and not force):
        return False
    cfg = storage.get_json(config.CONTAINER_DEPLOY, config.SERVICE_CONFIG_KEY)
    key, tau = cfg["embed_model_key"], float(cfg["threshold"])
    new_embedder = load_embedder(key) if (key != S.model_key or S.embedder is None) else None
    with S.lock:
        if new_embedder is not None:
            S.embedder, S.model_key, S.embed_model = new_embedder, key, config.MODELS[key]
        S.threshold = tau
        S.build_caches()
        S.config_etag, S.config_run = h["ETag"], cfg.get("run_id")
    print(f"[config] serving {key} with threshold {tau} (from {cfg.get('run_id')})", flush=True)
    return True


def config_watcher():
    while True:
        time.sleep(POLL_S)
        try:
            apply_shared_config()
        except Exception as e:  # keep serving with the current config
            print(f"[config] poll failed: {e}", flush=True)


def metrics_publisher():
    """Push the last minute's counters to CloudWatch (namespace SemCache, dimension Service)."""
    import boto3

    cw = boto3.client("cloudwatch", region_name=config.AWS_REGION)
    dims = [{"Name": "Service", "Value": config.SERVICE_NAME}]
    while True:
        time.sleep(METRICS_S)
        with S.lock:
            w, S.window = S.window, S.new_window()
        if not w["requests"] and not w["errors"]:
            continue
        now = datetime.datetime.now(datetime.timezone.utc)
        data = [("Requests", w["requests"], "Count"), ("CacheHits", w["hits"], "Count"),
                ("LLMCalls", w["llm"], "Count"), ("Errors", w["errors"], "Count"),
                ("CostSpentUSD", w["spent"], "None"), ("CostSavedUSD", w["saved"], "None")]
        if w["requests"]:
            data += [("HitRate", 100.0 * w["hits"] / w["requests"], "Percent"),
                     ("LatencyMs", w["lat_sum"] / w["requests"], "Milliseconds")]
        if w["hits"]:
            data.append(("HitLatencyMs", w["hit_lat_sum"] / w["hits"], "Milliseconds"))
        if w["llm"]:
            data.append(("LLMLatencyMs", w["llm_lat_sum"] / w["llm"], "Milliseconds"))
        try:
            cw.put_metric_data(Namespace=config.CW_NAMESPACE, MetricData=[
                {"MetricName": n, "Dimensions": dims, "Timestamp": now, "Value": float(v), "Unit": u}
                for n, v, u in data])
        except Exception as e:
            print(f"[metrics] put_metric_data failed: {e}", flush=True)


@asynccontextmanager
async def lifespan(_app):
    S.host = envinfo.host_info()
    S.llm = make_llm()
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    try:
        applied = apply_shared_config(force=True)
    except Exception as e:
        print(f"[config] could not read shared config, using defaults: {e}", flush=True)
        applied = False
    if not applied:
        S.embedder = load_embedder(S.model_key)
        S.build_caches()
    if config.S3_BUCKET:
        threading.Thread(target=config_watcher, daemon=True).start()
    if os.environ.get("CW_METRICS", "1") == "1" and "AWS" in S.host.get("provider", ""):
        threading.Thread(target=metrics_publisher, daemon=True).start()
    yield


app = FastAPI(title="Semantic Cache for Cloud-Hosted LLMs", version="2.0", lifespan=lifespan)


def check_key(x_api_key: str | None = Header(default=None)):
    if API_KEY and x_api_key != API_KEY:
        raise HTTPException(401, "missing or invalid X-API-Key header")


class AskIn(BaseModel):
    prompt: str = Field(min_length=1, max_length=4000)
    mode: str | None = None


class ConfigIn(BaseModel):
    mode: str | None = None
    threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    capacity: int | None = Field(default=None, ge=0)
    policy: str | None = None


def log_path() -> Path:
    return LOG_DIR / f"requests-{datetime.date.today().isoformat()}.jsonl"


def host_fields() -> dict:
    h = S.host
    out = {"provider": h.get("provider"), "instance_id": h.get("instance_id") or h.get("task_id") or h.get("pod"),
           "instance_type": h.get("instance_type"), "availability_zone": h.get("availability_zone"),
           "region": h.get("region"), "served_by": envinfo.served_by()}
    if h.get("pod"):  # Amazon EKS
        out["kubernetes"] = {k: h.get(k) for k in ("cluster", "namespace", "pod", "node", "node_instance_id")}
    return out


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/healthz")
def healthz():
    return {"status": "ok", "embed_model": S.embed_model, "embed_model_key": S.model_key,
            "embed_model_label": config.MODEL_LABELS.get(S.model_key, S.embed_model),
            "llm_backend": config.LLM_BACKEND, "llm_model": getattr(S.llm, "model", None),
            "config_from_run": S.config_run, **host_fields(), **S.config_dict()}


def _log(rec: dict):
    with S.log_lock, open(log_path(), "a", encoding="utf-8") as f:
        f.write(json.dumps(rec) + "\n")


@app.post("/v1/ask", dependencies=[Depends(check_key)])
def ask(body: AskIn):
    mode = body.mode or S.mode
    if mode not in MODES:
        raise HTTPException(400, f"mode must be one of {MODES}")
    prompt = body.prompt.strip()
    t0 = time.perf_counter()
    embed_ms = search_ms = llm_ms = 0.0
    vec, lookup = None, None
    sem, exact, embedder = S.sem, S.exact, S.embedder  # consistent snapshot during a config switch
    if mode == "semantic":
        t = time.perf_counter()
        vec = embedder.encode_one(prompt)
        embed_ms = (time.perf_counter() - t) * 1e3
        lookup = sem.lookup(vec)
        search_ms = lookup.search_ms
    elif mode == "exact":
        lookup = exact.lookup(prompt)
        search_ms = lookup.search_ms

    if lookup is not None and lookup.hit:
        e = lookup.entry
        source, answer, pt, ct, cost = "cache", e.response, 0, 0, 0.0
        saved = e.meta.get("cost_usd", 0.0)
    else:
        try:
            r = S.llm.complete(prompt)
        except Exception as ex:
            filtered = isinstance(ex, ContentFiltered)
            with S.lock:
                S.window["errors"] += 1
            _log({"utc": utcnow(), "prompt": prompt, "source": "error", "served_by": envinfo.served_by(),
                  "error": "content_filter" if filtered else str(ex)[:300]})
            if filtered:
                raise HTTPException(422, "prompt blocked by the model provider's safety filter") from ex
            raise HTTPException(502, f"LLM call failed: {ex}") from ex
        llm_ms = r.latency_ms
        source, answer, pt, ct = "llm", r.text, r.prompt_tokens, r.completion_tokens
        cost, saved = call_cost(pt, ct, r.model), 0.0
        meta = {"cost_usd": cost, "prompt_tokens": pt, "completion_tokens": ct, "created_utc": utcnow()}
        if mode == "semantic":
            sem.insert(prompt, vec, answer, meta)
        elif mode == "exact":
            exact.insert(prompt, answer, meta)
    total_ms = (time.perf_counter() - t0) * 1e3

    with S.lock:
        st, w = S.stats, S.window
        st["requests"] += 1
        w["requests"] += 1
        st["latency_ms_sum"] += total_ms
        w["lat_sum"] += total_ms
        st["cost_spent_usd"] += cost
        w["spent"] += cost
        st["cost_saved_usd"] += saved
        w["saved"] += saved
        if source == "cache":
            st["cache_hits"] += 1
            st["hit_latency_ms_sum"] += total_ms
            w["hits"] += 1
            w["hit_lat_sum"] += total_ms
        else:
            st["llm_calls"] += 1
            st["llm_latency_ms_sum"] += total_ms
            w["llm"] += 1
            w["llm_lat_sum"] += total_ms

    nearest = lookup.entry if lookup is not None else None
    rec = {
        "answer": answer, "source": source, "mode": mode,
        "similarity": None if lookup is None or lookup.similarity is None else round(lookup.similarity, 4),
        "matched_prompt": nearest.prompt if (nearest is not None and source == "cache") else None,
        "nearest_prompt": nearest.prompt if nearest is not None else None,
        "threshold": S.threshold if mode == "semantic" else None,
        "latency_ms": {"embed": round(embed_ms, 2), "search": round(search_ms, 3),
                       "llm": round(llm_ms, 1), "total": round(total_ms, 1)},
        "tokens": {"prompt": pt, "completion": ct},
        "cost_usd": cost, "saved_usd": saved, "llm_model": getattr(S.llm, "model", None),
        "served_by": envinfo.served_by(),
    }
    _log({"utc": utcnow(), "prompt": prompt, **rec})
    return rec


@app.get("/v1/stats", dependencies=[Depends(check_key)])
def stats():
    st = dict(S.stats)
    n, h, m = st["requests"], st["cache_hits"], st["llm_calls"]
    st.update({
        "hit_rate": h / n if n else 0.0,
        "avg_latency_ms": st["latency_ms_sum"] / n if n else None,
        "avg_hit_latency_ms": st["hit_latency_ms_sum"] / h if h else None,
        "avg_llm_latency_ms": st["llm_latency_ms_sum"] / m if m else None,
        "cost_reduction": (st["cost_saved_usd"] / (st["cost_saved_usd"] + st["cost_spent_usd"])
                           if st["cost_spent_usd"] + st["cost_saved_usd"] else 0.0),
        "semantic_cache_size": len(S.sem), "exact_cache_size": len(S.exact),
        "evictions": S.sem.evictions + S.exact.evictions,
        "config": S.config_dict(), "embed_model": S.embed_model,
        "llm_model": getattr(S.llm, "model", None), **host_fields(),
    })
    return st


@app.get("/v1/cache", dependencies=[Depends(check_key)])
def cache_entries(limit: int = 20):
    with S.sem._lock:
        entries = sorted(S.sem.entries.values(), key=lambda e: e.created, reverse=True)[:limit]
        return [{"prompt": e.prompt, "hits": e.hits, "cost_usd": e.meta.get("cost_usd"),
                 "created_utc": e.meta.get("created_utc")} for e in entries]


@app.post("/v1/admin/config", dependencies=[Depends(check_key)])
def set_config(body: ConfigIn):
    rebuild = False
    if body.mode is not None:
        if body.mode not in MODES:
            raise HTTPException(400, f"mode must be one of {MODES}")
        S.mode = body.mode
    if body.policy is not None:
        if body.policy not in POLICIES:
            raise HTTPException(400, f"policy must be one of {POLICIES}")
        rebuild |= body.policy != S.policy
        S.policy = body.policy
    if body.capacity is not None:
        rebuild |= body.capacity != S.capacity
        S.capacity = body.capacity
    if body.threshold is not None:
        S.threshold = body.threshold
        S.sem.threshold = body.threshold
    if rebuild:
        S.build_caches()
    return {"config": S.config_dict(), "cache_rebuilt": rebuild, "served_by": envinfo.served_by()}


@app.post("/v1/admin/reset", dependencies=[Depends(check_key)])
def reset():
    S.build_caches()
    S.reset_stats()
    return {"status": "cache emptied, counters reset", "config": S.config_dict(),
            "served_by": envinfo.served_by()}


@app.post("/v1/admin/flush", dependencies=[Depends(check_key)])
def flush():
    p = log_path()
    if not p.exists() or not config.S3_BUCKET:
        return {"uploaded": None}
    who = (S.host.get("instance_id") or S.host.get("task_id") or "local")
    with S.log_lock:
        k = storage.upload(config.CONTAINER_RESULTS, p, f"service_logs/{who}-{p.name}")
    return {"uploaded": k}


# ---- read-only results dashboard, served from S3 (aggregated metrics on a public dataset) -------
RUN_RE = re.compile(r"^[A-Za-z0-9._-]+$")
PAGE = ("<!DOCTYPE html><html><head><meta charset='utf-8'><title>{title}</title><style>"
        "body{{font:14px/1.5 system-ui,Segoe UI,sans-serif;max-width:1100px;margin:24px auto;padding:0 20px;color:#1d2433}}"
        "pre{{background:#f6f7f9;padding:12px;overflow:auto;font-size:12px}}img{{max-width:100%;border:1px solid #e7e7e7;margin:8px 0}}"
        "a{{color:#2f5fd0}}.muted{{color:#666}}</style></head><body>{body}</body></html>")
CTYPES = {".png": "image/png", ".pdf": "application/pdf", ".csv": "text/plain; charset=utf-8",
          ".md": "text/plain; charset=utf-8", ".json": "text/plain; charset=utf-8",
          ".txt": "text/plain; charset=utf-8", ".log": "text/plain; charset=utf-8",
          ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
          ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
          ".yaml": "text/plain; charset=utf-8", ".jsonl": "text/plain; charset=utf-8"}


def _check_run(run: str):
    if not RUN_RE.match(run):
        raise HTTPException(404)


def _pipeline_log(run: str) -> str | None:
    try:
        return storage.get_bytes(config.CONTAINER_RESULTS, f"{run}/pipeline.log").decode(errors="replace")
    except Exception:
        return None


def _job_status(run: str) -> str:
    text = _pipeline_log(run)
    if text is None:
        return "no pipeline log"
    lines = text.splitlines()
    if any(line.startswith("=== ALL DONE") for line in lines):
        return "finished"
    starts = [line for line in lines if " START " in line]
    ends = [line for line in lines if " END " in line]
    if any("Traceback" in line for line in lines[-60:]) and len(starts) > len(ends):
        return f"FAILED in {starts[-1].split(' START ')[-1]}"
    return f"running: {starts[-1].split(' START ')[-1]}" if len(starts) > len(ends) else "idle"


@app.get("/results", response_class=HTMLResponse)
def results_index():
    runs = sorted((r for r in storage.list_dirs(config.CONTAINER_RESULTS) if r.startswith("run-")),
                  reverse=True)
    items = "".join(f"<li><a href='/results/{r}/'>{r}</a> <span class='muted'>({html.escape(_job_status(r))})</span></li>"
                    for r in runs) or "<li>no runs yet</li>"
    body = (f"<h1>Experiment runs on AWS</h1><p class='muted'>Read from "
            f"<code>s3://{config.S3_BUCKET}/results/</code> · this page served by "
            f"{html.escape(envinfo.served_by())}</p><ul>{items}</ul><p><a href='/'>live cache demo</a></p>")
    return PAGE.format(title="Runs", body=body)


@app.get("/results/{run}/", response_class=HTMLResponse)
def results_run(run: str):
    _check_run(run)
    files = sorted(f[len(run) + 1:] for f in storage.list_objects(config.CONTAINER_RESULTS, f"{run}/"))
    if not files:
        raise HTTPException(404, "unknown run")
    parts = [f"<h1>{run}</h1><p>Status: <b>{html.escape(_job_status(run))}</b> · "
             f"<a href='/results/{run}/log'>pipeline log</a></p>"]
    if "tables.md" in files:
        t = storage.get_bytes(config.CONTAINER_RESULTS, f"{run}/tables.md").decode()
        parts.append(f"<h2>Tables</h2><pre>{html.escape(t)}</pre>")
    figs = [f for f in files if f.startswith("figures/") and f.endswith(".png")]
    parts += [f"<h3>{f.split('/')[-1]}</h3><img src='/results/{run}/files/{f}'>" for f in figs]
    parts.append("<h2>All files</h2><ul>" + "".join(
        f"<li><a href='/results/{run}/files/{f}'>{f}</a></li>" for f in files) + "</ul>")
    return PAGE.format(title=run, body="".join(parts))


@app.get("/results/{run}/log", response_class=PlainTextResponse)
def results_log(run: str, lines: int = 300):
    _check_run(run)
    text = _pipeline_log(run)
    if text is None:
        raise HTTPException(404, "no log for this run")
    return "\n".join(text.splitlines()[-max(1, min(lines, 5000)):])


@app.get("/results/{run}/files/{path:path}")
def results_file(run: str, path: str):
    _check_run(run)
    if ".." in path.split("/"):
        raise HTTPException(404)
    try:
        data = storage.get_bytes(config.CONTAINER_RESULTS, f"{run}/{path}")
    except Exception:
        raise HTTPException(404)
    return Response(data, media_type=CTYPES.get(Path(path).suffix, "application/octet-stream"))
