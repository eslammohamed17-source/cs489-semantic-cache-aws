"""Records where and how a job ran. The EC2 Instance Metadata Service (IMDSv2) is only
reachable from inside an EC2 instance, and the ECS task-metadata endpoint only from inside an
ECS task, so their answers are evidence that a run executed on AWS compute."""
import datetime
import importlib.metadata as md
import json
import os
import platform
import socket
import sys
import urllib.request
from functools import lru_cache

from . import config

PACKAGES = ["numpy", "pandas", "scipy", "faiss-cpu", "sentence-transformers", "torch",
            "transformers", "boto3", "fastapi", "matplotlib"]
IMDS = "http://169.254.169.254/latest"


def _ec2() -> dict:
    tok = urllib.request.urlopen(urllib.request.Request(
        f"{IMDS}/api/token", method="PUT",
        headers={"X-aws-ec2-metadata-token-ttl-seconds": "300"}), timeout=2).read().decode()

    def get(path):
        req = urllib.request.Request(f"{IMDS}/{path}", headers={"X-aws-ec2-metadata-token": tok})
        return urllib.request.urlopen(req, timeout=2).read().decode()

    doc = json.loads(get("dynamic/instance-identity/document"))
    return {"provider": "AWS EC2", "instance_id": doc["instanceId"],
            "instance_type": doc["instanceType"], "region": doc["region"],
            "availability_zone": doc["availabilityZone"], "ami_id": doc["imageId"],
            "architecture": doc.get("architecture"), "private_ip": doc.get("privateIp")}


def _ecs() -> dict:
    base = os.environ["ECS_CONTAINER_METADATA_URI_V4"]
    task = json.load(urllib.request.urlopen(f"{base}/task", timeout=2))
    return {"provider": "AWS ECS Fargate", "task_id": task["TaskARN"].rsplit("/", 1)[-1],
            "instance_type": f"Fargate {task.get('Limits', {}).get('CPU', '?')} vCPU / "
                             f"{task.get('Limits', {}).get('Memory', '?')} MiB",
            "region": config.AWS_REGION, "availability_zone": task.get("AvailabilityZone"),
            "cluster": task.get("Cluster", "").rsplit("/", 1)[-1], "launch_type": task.get("LaunchType")}


def _eks() -> dict:
    """A pod on Amazon EKS: pod and node names come from the Kubernetes downward API (env vars set in
    infra/k8s/gateway.yaml); the node's EC2 identity from IMDSv2 (hop limit 2 in the node launch template)."""
    try:
        node = _ec2()
    except Exception as e:
        node = {"region": config.AWS_REGION, "imds_error": str(e)}
    node_iid = node.pop("instance_id", None)
    node.update({"provider": "Amazon EKS (Kubernetes)", "pod": os.environ.get("POD_NAME", socket.gethostname()),
                 "namespace": os.environ.get("POD_NAMESPACE"), "node": os.environ.get("NODE_NAME"),
                 "node_instance_id": node_iid, "cluster": os.environ.get("EKS_CLUSTER")})
    return node


@lru_cache(maxsize=1)
def host_info() -> dict:
    """Identity of the AWS compute this process runs on (cached; the host does not change)."""
    try:
        if os.environ.get("ECS_CONTAINER_METADATA_URI_V4"):
            return _ecs()
        if os.environ.get("KUBERNETES_SERVICE_HOST"):
            return _eks()
        return _ec2()
    except Exception as e:  # not on AWS compute
        return {"provider": "unknown (EC2/ECS metadata unreachable)", "error": str(e)}


def served_by() -> str:
    h = host_info()
    if h.get("pod"):
        return f"pod {h['pod']} on {h.get('node_instance_id') or h.get('node')} ({h.get('availability_zone', '?')})"
    who = h.get("instance_id") or h.get("task_id") or socket.gethostname()
    return f"{who} ({h.get('availability_zone', '?')})"


def run_info(job: str) -> dict:
    pkgs = {}
    for p in PACKAGES:
        try:
            pkgs[p] = md.version(p)
        except md.PackageNotFoundError:
            pass
    return {
        "job": job,
        "run_id": config.RUN_ID,
        "utc_start": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "host": socket.gethostname(),
        "cpu_count": os.cpu_count(),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "aws": host_info(),
        "seed": config.SEED,
        "packages": pkgs,
    }


def write_run_info(job: str, extra: dict | None = None) -> dict:
    info = run_info(job)
    if extra:
        info.update(extra)
    out = config.run_results_dir() / f"env_{job}.json"
    out.write_text(json.dumps(info, indent=2))
    a = info["aws"]
    print(f"[env] job={job} run={config.RUN_ID} provider={a.get('provider')} "
          f"instance={a.get('instance_id')} type={a.get('instance_type')} "
          f"az={a.get('availability_zone')} cpus={info['cpu_count']}", flush=True)
    return info
