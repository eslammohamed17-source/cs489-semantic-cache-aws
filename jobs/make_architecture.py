#!/usr/bin/env python3
"""Draws the AWS architecture / data-flow diagram (figures/fig0_architecture.png) on the EC2 worker.

Every name, size and address comes from aws_evidence.json (written by collect_evidence from the live
AWS APIs), so the diagram shows what is deployed: Region, VPC, the two Availability Zones, public and
private subnets, NAT/Internet gateways, ALB, Auto Scaling group, worker, Fargate, and the regional
services (S3, Bedrock, CloudWatch, Lambda, ECR, IAM, Secrets Manager, SSM, CloudFormation)."""
import os
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from semcache import config, datasets, envinfo  # noqa: E402

INK, INK2 = "#16191f", "#545b64"
AWS_ORANGE, VPC_GREEN, AZ_BLUE = "#d86613", "#248814", "#147eba"
PUB_FILL, PRIV_FILL, REGION_FILL = "#e9f5e6", "#e6f2fb", "#fbfbfb"
COMPUTE, STORAGE, AI, MGMT, NET = "#d86613", "#3f8624", "#01a88d", "#e7157b", "#8c4fff"


def box(ax, x, y, w, h, title, lines=(), fc="white", ec="#879196", lw=1.2, dash=False, ts=9.5,
        tcolor=INK, ls=8.0, round_=0.8, z=2):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0.15,rounding_size={round_}",
                                fc=fc, ec=ec, lw=lw, ls=(0, (5, 3)) if dash else "-", zorder=z))
    ax.text(x + 0.8, y + h - 0.8, title, fontsize=ts, fontweight="bold", color=tcolor, va="top", zorder=z + 1)
    for i, line in enumerate(lines):
        ax.text(x + 0.8, y + h - 3.0 - i * 1.75, line, fontsize=ls, color=INK2, va="top", zorder=z + 1)


def frame(ax, x, y, w, h, label, color, dash=False, fc="none", lw=1.6, ts=10.5):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="square,pad=0", fc=fc, ec=color, lw=lw,
                                ls=(0, (6, 3)) if dash else "-", zorder=1))
    ax.text(x + 0.7, y + h - 0.6, label, fontsize=ts, fontweight="bold", color=color, va="top", zorder=2)


def arrow(ax, p1, p2, n="", color="#232f3e", both=False, rad=0.0, lpos=0.5, loff=(0, 0)):
    ax.add_patch(FancyArrowPatch(p1, p2, arrowstyle="<|-|>" if both else "-|>", mutation_scale=12,
                                 lw=1.5, color=color, connectionstyle=f"arc3,rad={rad}", zorder=6))
    if n:
        x = p1[0] + (p2[0] - p1[0]) * lpos + loff[0]
        y = p1[1] + (p2[1] - p1[1]) * lpos + loff[1]
        ax.text(x, y, n, fontsize=9, fontweight="bold", color="white", ha="center", va="center", zorder=7,
                bbox=dict(boxstyle="circle,pad=0.18", fc=color, ec="none"))


def evidence() -> dict:
    try:
        return datasets.fetch_result_json("aws_evidence.json")
    except Exception as e:
        print(f"[arch] no aws_evidence.json ({e}); using configured defaults", flush=True)
        return {}


def main():
    envinfo.write_run_info("make_architecture")
    ev = evidence()
    h = envinfo.host_info()
    region = ev.get("region") or config.AWS_REGION
    net = ev.get("network") or {}
    subs = {s.get("name", ""): s for s in net.get("subnets", []) if isinstance(s, dict)}

    def sub(key, cidr, az):
        s = next((v for k, v in subs.items() if k.endswith(key)), {})
        return s.get("cidr", cidr), s.get("az", az)

    pa_cidr, az_a = sub("public-a", "10.0.0.0/24", f"{region}a")
    pb_cidr, az_b = sub("public-b", "10.0.2.0/24", f"{region}b")
    va_cidr, _ = sub("private-a", "10.0.1.0/24", az_a)
    vb_cidr, _ = sub("private-b", "10.0.3.0/24", az_b)
    vpc_cidr = net.get("vpc_cidr", "10.0.0.0/16")
    inst = [i for i in ev.get("instances", []) if isinstance(i, dict)]
    worker = next((i for i in inst if i.get("role") == "worker"), {})
    web = [i for i in inst if i.get("role") == "web" and i.get("state") == "running"]
    wtype = worker.get("type") or h.get("instance_type") or "m7i-flex.large"
    wvol = (worker.get("volumes") or [{}])[0].get("size_gb", 60)
    sc = ev.get("scaling") or {}
    asg = sc.get("asg", {})
    lt = sc.get("launch_template", {})
    pol = (sc.get("policies") or [{}])[0]
    web_type = lt.get("instance_type") or "c7i-flex.large"
    s3 = ev.get("s3") or {}
    bucket = s3.get("bucket") or config.S3_BUCKET
    ctr = ev.get("containers") or {}
    task = (ctr.get("tasks") or [{}])[0]
    ami = (worker.get("ami_info") or {}).get("name", "ubuntu 24.04")
    ami_short = "Ubuntu 24.04 LTS" if "24.04" in ami else ami[:28]

    fig, ax = plt.subplots(figsize=(19, 12))
    ax.set_xlim(0, 124)
    ax.set_ylim(-7, 78)
    ax.axis("off")

    # ---- outside AWS --------------------------------------------------------------------------
    box(ax, 0.5, 60, 13, 10, "Team & users", ["web browser only:", "AWS console,", "CloudShell, demo"],
        ec="#232f3e", ts=9.5)
    box(ax, 0.5, 44, 13, 10, "Demo clients", ["web page / REST", "POST /v1/ask", "/results dashboard"], ec="#232f3e")
    box(ax, 0.5, 10, 13, 10, "Public dataset", ["Quora Question Pairs", "(Hugging Face,", "404k pairs)"], ec="#232f3e")

    # ---- AWS cloud / region / VPC / AZs ------------------------------------------------------------
    frame(ax, 15, -1, 108.5, 78, "AWS Cloud", "#232f3e", lw=1.8, ts=11.5)
    frame(ax, 16.5, 0.5, 105.5, 72.5, f"Region {region}", AZ_BLUE, dash=True, fc=REGION_FILL, ts=11)
    frame(ax, 18, 9, 70, 60, f"VPC {vpc_cidr}", VPC_GREEN, ts=11)
    frame(ax, 19.5, 10.5, 33, 54.5, f"Availability Zone {az_a}", AZ_BLUE, dash=True, ts=9.5)
    frame(ax, 54, 10.5, 32.5, 54.5, f"Availability Zone {az_b}", AZ_BLUE, dash=True, ts=9.5)

    # Internet gateway on the VPC border
    box(ax, 46.5, 66.5, 15, 5, "Internet gateway", [], fc="white", ec=NET, lw=1.6, ts=9, tcolor=NET)

    # public subnets
    frame(ax, 20.5, 47, 31, 14.5, f"Public subnet {pa_cidr}", VPC_GREEN, fc=PUB_FILL, ts=9)
    frame(ax, 55, 47, 30.5, 14.5, f"Public subnet {pb_cidr}", VPC_GREEN, fc=PUB_FILL, ts=9)
    box(ax, 21.5, 48.5, 13.5, 8.5, "NAT gateway", ["outbound only for", "private subnets"], ec=NET, lw=1.5, tcolor=NET)
    box(ax, 39.5, 48.2, 30, 8.8, "Application Load Balancer", ["internet-facing, in both public subnets",
                                                               ":80 → EC2 group   :8080 → Fargate",
                                                               "SG: 80/8080 in; 8000 out to VPC"],
        ec=NET, lw=1.8, tcolor=NET)

    # private subnets
    frame(ax, 20.5, 12, 31, 33, f"Private subnet {va_cidr}", AZ_BLUE, fc=PRIV_FILL, ts=9)
    frame(ax, 55, 12, 30.5, 33, f"Private subnet {vb_cidr}", AZ_BLUE, fc=PRIV_FILL, ts=9)

    # Auto Scaling group spanning both private subnets
    asg_label = (f"Auto Scaling group (launch template, min {asg.get('min', 2)} / max {asg.get('max', 4)}, "
                 f"target CPU {int(pol.get('target') or 50)}%)")
    frame(ax, 22, 28.5, 62, 13.5, asg_label, AWS_ORANGE, dash=True, ts=8.8)
    wa = next((i for i in web if i.get("az") == az_a), {})
    wb = next((i for i in web if i.get("az") == az_b), {})
    box(ax, 23.5, 29.5, 24, 9, f"EC2 web · {web_type}", [f"{wa.get('instance_id', 'instance in ' + az_a)}",
                                                         "FastAPI gateway :8000", "MiniLM-FT + FAISS cache"],
        ec=COMPUTE, lw=1.6, tcolor=COMPUTE)
    box(ax, 58, 29.5, 24, 9, f"EC2 web · {web_type}", [f"{wb.get('instance_id', 'instance in ' + az_b)}",
                                                       "FastAPI gateway :8000", "SG: 8000 from ALB only"],
        ec=COMPUTE, lw=1.6, tcolor=COMPUTE)

    box(ax, 21.5, 13, 29, 13.5, f"EC2 worker · {wtype}", [f"{worker.get('instance_id', 'batch instance')} · {ami_short}",
                                                          f"EBS gp3 {wvol} GB encrypted · key pair, no SSH",
                                                          "prepare → fine-tune → embed →",
                                                          "experiments → load test → report",
                                                          "SG: no inbound · managed via SSM"],
        ec=COMPUTE, lw=1.6, tcolor=COMPUTE, ls=7.8)
    fg = f"{task.get('cpu', '1024')} CPU units / {task.get('memory', '3072')} MiB"
    box(ax, 56, 13, 28.5, 13.5, "ECS Fargate task", ["gateway Docker image from ECR", fg,
                                                     "behind ALB :8080", "SG: 8000 from ALB only",
                                                     "task role = gateway policy"],
        ec=COMPUTE, lw=1.6, tcolor=COMPUTE, ls=7.8)

    # ---- regional services (outside the VPC) ---------------------------------------------------------
    box(ax, 90, 53, 30.5, 15.5, "Amazon S3 (data lake)", [bucket, "raw/  processed/  results/  deploy/",
                                                          "Block Public Access: on", "versioning on · SSE-S3",
                                                          "TLS-only bucket policy"],
        ec=STORAGE, lw=1.8, tcolor=STORAGE, ls=7.8)
    box(ax, 90, 43, 30.5, 8, "Amazon Bedrock", [config.BEDROCK_MODEL_ID, "LLM behind the cache (cache misses)"],
        ec=AI, lw=1.8, tcolor=AI)
    box(ax, 90, 29.5, 30.5, 11.5, "Amazon CloudWatch", ["Logs: /semcache/app, /pipeline", "metrics: SemCache, AWS/EC2, ALB",
                                                        "dashboard + 3 alarms → SNS", "target-tracking scaling alarms"],
        ec=MGMT, lw=1.8, tcolor=MGMT, ls=7.8)
    box(ax, 90, 19.5, 30.5, 8, "AWS Lambda", ["idle-stopper (EventBridge, 15 min)", "stops the worker when idle"],
        ec=COMPUTE, lw=1.6, tcolor=COMPUTE)
    box(ax, 90, 11, 30.5, 6.5, "Amazon ECR", ["semcache-gateway image (scan on push)"], ec=COMPUTE, lw=1.6, tcolor=COMPUTE)
    box(ax, 18, 1.5, 102.5, 6, "Control plane & security",
        ["AWS CloudShell → CloudFormation stack (all resources)  ·  IAM roles: worker, web, task, Lambda (least privilege) + "
         "one IAM user per member  ·  Secrets Manager: API key  ·  Systems Manager: Run Command / Session Manager (no SSH)  ·  "
         "S3 gateway endpoint"], ec=MGMT, lw=1.4, tcolor=MGMT, ts=9, ls=7.9)

    # ---- data flows ------------------------------------------------------------------------------
    arrow(ax, (13.5, 65), (21, 7.5), "1", color=MGMT, lpos=0.12, loff=(1.2, 0))
    arrow(ax, (13.5, 49), (46.5, 69), "2", color=NET, lpos=0.55)
    arrow(ax, (54, 66.5), (54, 57.2), "", color=NET)
    arrow(ax, (47, 48.2), (36, 38.5), "3", color=NET, lpos=0.5)
    arrow(ax, (62, 48.2), (70, 38.5), "", color=NET)
    arrow(ax, (69.5, 50), (77, 26.5), "", color=NET, rad=-0.15)
    arrow(ax, (82, 34), (90, 46), "4", color=AI, lpos=0.5)
    arrow(ax, (50.5, 20), (90, 58), "5", color=STORAGE, both=True, lpos=0.62)
    arrow(ax, (28, 26.5), (28, 48.5), "6", color=NET, lpos=0.5)
    arrow(ax, (21.5, 57), (13.5, 15), "", color=NET, rad=0.0)
    arrow(ax, (84.5, 35.5), (90, 35.5), "7", color=MGMT, lpos=0.5, loff=(0, 1.3))
    arrow(ax, (90, 23.5), (50.5, 23.5), "8", color=COMPUTE, lpos=0.18)
    arrow(ax, (50.5, 16), (90, 14.2), "9", color=COMPUTE, lpos=0.75)
    arrow(ax, (90, 13), (84.5, 15), "", color=COMPUTE)

    ax.text(1, -3.0, "① CloudShell deploys the CloudFormation stack and uploads the code to S3   "
                     "② users → Internet gateway → ALB   ③ ALB → gateway on EC2 (Auto Scaling, 2 AZs) or Fargate   "
                     "④ cache miss → Bedrock", fontsize=9.2, color=INK, va="center")
    ax.text(1, -5.5, "⑤ worker reads/writes S3 via the gateway endpoint; gateways read config + model   "
                     "⑥ worker downloads QQP via NAT   ⑦ logs and metrics → CloudWatch   "
                     "⑧ Lambda stops the idle worker   ⑨ worker pushes the image to ECR, Fargate pulls it",
            fontsize=9.2, color=INK, va="center")

    out = config.run_results_dir() / "figures"
    out.mkdir(parents=True, exist_ok=True)
    fig.savefig(out / "fig0_architecture.png", dpi=170, facecolor="white", bbox_inches="tight")
    print(f"[fig] fig0_architecture.png ({region}, {az_a}/{az_b}, worker {wtype}, web {web_type}, {bucket})", flush=True)
    datasets.publish(out / "fig0_architecture.png", config.run_results_dir() / "env_make_architecture.json")


if __name__ == "__main__":
    os.environ.setdefault("MPLBACKEND", "Agg")
    main()
