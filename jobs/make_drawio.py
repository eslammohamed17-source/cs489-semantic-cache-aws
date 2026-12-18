#!/usr/bin/env python3
"""AWS architecture diagram in draw.io format (official AWS 2021+ icon set, mxgraph.aws4), drawn from the
live deployment (aws_evidence.json), in the style of the course example: AWS Cloud > Region > VPC > two
Availability Zones with public and private subnets, security groups and the Auto Scaling group.

Outputs results/<run>/figures/architecture_aws.drawio (open/edit at app.diagrams.net) and, when the
draw.io desktop CLI is installed on the worker (infra/docs_setup.sh), architecture_aws.png."""
import html
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from semcache import config, datasets, envinfo  # noqa: E402

CELLS = []
_n = [0]


def _id():
    _n[0] += 1
    return f"c{_n[0]}"


def esc(s):
    return html.escape(s, quote=True)


GROUP = ("points=[[0,0],[0.25,0],[0.5,0],[0.75,0],[1,0],[1,0.25],[1,0.5],[1,0.75],[1,1],[0.75,1],[0.5,1],"
         "[0.25,1],[0,1],[0,0.75],[0,0.5],[0,0.25]];outlineConnect=0;gradientColor=none;html=1;whiteSpace=wrap;"
         "fontSize=12;fontStyle=1;container=0;pointerEvents=0;collapsible=0;recursiveResize=0;")


def group(label, x, y, w, h, kind, extra=""):
    styles = {
        "cloud": "shape=mxgraph.aws4.group;grIcon=mxgraph.aws4.group_aws_cloud_alt;strokeColor=#232F3E;fillColor=none;"
                 "verticalAlign=top;align=left;spacingLeft=30;fontColor=#232F3E;dashed=0;",
        "region": "shape=mxgraph.aws4.group;grIcon=mxgraph.aws4.group_region;strokeColor=#00A4A6;fillColor=none;"
                  "verticalAlign=top;align=left;spacingLeft=30;fontColor=#147EBA;dashed=1;",
        "vpc": "shape=mxgraph.aws4.group;grIcon=mxgraph.aws4.group_vpc2;strokeColor=#8C4FFF;fillColor=none;"
               "verticalAlign=top;align=left;spacingLeft=30;fontColor=#8C4FFF;dashed=0;",
        "az": "fillColor=none;strokeColor=#147EBA;dashed=1;verticalAlign=top;fontStyle=1;fontColor=#147EBA;"
              "whiteSpace=wrap;html=1;align=center;",
        "public": "shape=mxgraph.aws4.group;grIcon=mxgraph.aws4.group_security_group;grStroke=0;strokeColor=#7AA116;"
                  "fillColor=#F2F6E8;verticalAlign=top;align=left;spacingLeft=30;fontColor=#248814;dashed=0;",
        "private": "shape=mxgraph.aws4.group;grIcon=mxgraph.aws4.group_security_group;grStroke=0;strokeColor=#00A4A6;"
                   "fillColor=#E6F6F7;verticalAlign=top;align=left;spacingLeft=30;fontColor=#147EBA;dashed=0;",
        "sg": "fillColor=none;strokeColor=#DD3522;verticalAlign=top;fontStyle=0;fontColor=#DD3522;whiteSpace=wrap;"
              "html=1;align=left;spacingLeft=6;fontSize=11;",
        "asg": "shape=mxgraph.aws4.groupCenter;grIcon=mxgraph.aws4.group_auto_scaling_group;grStroke=1;"
               "strokeColor=#D86613;fillColor=none;verticalAlign=top;align=center;fontColor=#D86613;dashed=1;"
               "spacingTop=25;labelBackgroundColor=#E6F6F7;",
        "box": "rounded=1;whiteSpace=wrap;html=1;fillColor=#FFFFFF;strokeColor=#545B64;fontColor=#232F3E;fontSize=11;",
        "eks": "rounded=0;fillColor=none;strokeColor=#ED7100;dashed=1;verticalAlign=top;align=center;fontColor=#D05C17;"
               "fontStyle=1;whiteSpace=wrap;html=1;labelBackgroundColor=#E6F6F7;spacingTop=2;fontSize=12;",
    }
    cid = _id()
    CELLS.append(f'<mxCell id="{cid}" value="{esc(label)}" style="{GROUP if kind not in ("az", "sg", "box", "eks") else ""}'
                 f'{styles[kind]}{extra}" vertex="1" parent="1"><mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" '
                 f'as="geometry"/></mxCell>')
    return cid


ICON = ("sketch=0;outlineConnect=0;fontColor=#232F3E;gradientColor=none;strokeColor=#ffffff;dashed=0;"
        "verticalLabelPosition=bottom;verticalAlign=top;align=center;html=1;fontSize=11;fontStyle=0;aspect=fixed;"
        "pointerEvents=1;")
RES = ("sketch=0;outlineConnect=0;fontColor=#232F3E;gradientColor=none;strokeColor=none;dashed=0;"
       "verticalLabelPosition=bottom;verticalAlign=top;align=center;html=1;fontSize=11;fontStyle=0;aspect=fixed;"
       "pointerEvents=1;")
COLORS = {"compute": "#ED7100", "storage": "#7AA116", "ai": "#01A88D", "mgmt": "#E7157B", "security": "#DD344C",
          "network": "#8C4FFF", "integration": "#E7157B", "general": "#232F3E"}


def service(label, x, y, res_icon, cat, size=56):
    """Service icon (square with the AWS service glyph)."""
    cid = _id()
    CELLS.append(f'<mxCell id="{cid}" value="{esc(label)}" style="{ICON}fillColor={COLORS[cat]};'
                 f'shape=mxgraph.aws4.resourceIcon;resIcon=mxgraph.aws4.{res_icon};" vertex="1" parent="1">'
                 f'<mxGeometry x="{x}" y="{y}" width="{size}" height="{size}" as="geometry"/></mxCell>')
    return cid


def resource(label, x, y, shape, cat, size=48, right=False, left=False, bg=False):
    """Resource icon (e.g. an EC2 instance, NAT gateway, ALB) without the square background."""
    cid = _id()
    pos = ("labelPosition=right;verticalLabelPosition=middle;align=left;verticalAlign=middle;spacingLeft=4;"
           if right else "labelPosition=left;verticalLabelPosition=middle;align=right;verticalAlign=middle;spacingRight=4;" if left else "")
    pos += "labelBackgroundColor=#ffffff;" if bg else ""
    CELLS.append(f'<mxCell id="{cid}" value="{esc(label)}" style="{RES}{pos}fillColor={COLORS[cat]};'
                 f'shape=mxgraph.aws4.{shape};" vertex="1" parent="1">'
                 f'<mxGeometry x="{x}" y="{y}" width="{size}" height="{size}" as="geometry"/></mxCell>')
    return cid


def text(label, x, y, w, h, size=11, color="#232F3E", bold=False, align="left"):
    cid = _id()
    CELLS.append(f'<mxCell id="{cid}" value="{esc(label)}" style="text;html=1;whiteSpace=wrap;align={align};'
                 f'verticalAlign=top;fontSize={size};fontColor={color};fontStyle={1 if bold else 0};" vertex="1" '
                 f'parent="1"><mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>')
    return cid


def edge(src, dst, label="", color="#232F3E", dashed=False, both=False, ex=None, ey=None, nx=None, ny=None,
         via=(), lx=None):
    """Arrow from src to dst; ex/ey and nx/ny pin the exit/entry point, `via` lists explicit waypoints,
    lx (-1..1) moves the label along the arrow (0 = middle)."""
    cid = _id()
    pts = ""
    if ex is not None:
        pts += f"exitX={ex};exitY={ey};exitDx=0;exitDy=0;"
    if nx is not None:
        pts += f"entryX={nx};entryY={ny};entryDx=0;entryDy=0;"
    st = (f"edgeStyle=orthogonalEdgeStyle;rounded=1;html=1;strokeWidth=2;strokeColor={color};fontSize=12;"
          f"fontStyle=1;labelBackgroundColor=#ffffff;endArrow=block;endFill=1;{'startArrow=block;startFill=1;' if both else ''}"
          f"{'dashed=1;' if dashed else ''}{pts}")
    way = "".join(f'<mxPoint x="{x}" y="{y}"/>' for x, y in via)
    gx = f' x="{lx}"' if lx is not None else ""
    geo = (f'<mxGeometry{gx} relative="1" as="geometry"><Array as="points">{way}</Array></mxGeometry>' if via
           else f'<mxGeometry{gx} relative="1" as="geometry"/>')
    CELLS.append(f'<mxCell id="{cid}" value="{esc(label)}" style="{st}" edge="1" parent="1" source="{src}" '
                 f'target="{dst}">{geo}</mxCell>')
    return cid


def build(ev: dict) -> str:
    region = ev.get("region") or config.AWS_REGION
    net = ev.get("network") or {}
    subs = {s.get("name", ""): s for s in net.get("subnets", []) if isinstance(s, dict)}

    def sub(k, cidr, az):
        s = next((v for n, v in subs.items() if n.endswith(k)), {})
        return s.get("cidr", cidr), s.get("az", az)

    pa, az_a = sub("public-a", "10.0.0.0/24", f"{region}a")
    pb, az_b = sub("public-b", "10.0.2.0/24", f"{region}b")
    va, _ = sub("private-a", "10.0.1.0/24", az_a)
    vb, _ = sub("private-b", "10.0.3.0/24", az_b)
    inst = [i for i in ev.get("instances", []) if isinstance(i, dict)]
    worker = next((i for i in inst if i.get("role") == "worker"), {})
    sc = ev.get("scaling") or {}
    asg, lt = sc.get("asg", {}), sc.get("launch_template", {})
    pol = (sc.get("policies") or [{}])[0]
    s3 = ev.get("s3") or {}
    wt, web_t = worker.get("type", "m7i-flex.large"), lt.get("instance_type", "c7i-flex.large")

    # outside AWS
    users = resource("Users / team<br>(web browser)", 40, 300, "users", "general", 56)
    hf = group("Public dataset<br>Quora Question Pairs<br>(Hugging Face)", 20, 860, 120, 70, "box")
    # containers
    group("AWS Cloud", 170, 20, 1500, 1190, "cloud")
    group(f"Region {region} (Europe – Stockholm)", 190, 60, 1460, 1130, "region")
    group(f"VPC {net.get('vpc_cidr', '10.0.0.0/16')}", 220, 110, 900, 1050, "vpc")
    group(f"Availability Zone {az_a}", 240, 150, 420, 990, "az")
    group(f"Availability Zone {az_b}", 680, 150, 420, 990, "az")
    group(f"Public subnet {pa}", 260, 190, 380, 190, "public")
    group(f"Public subnet {pb}", 700, 190, 380, 190, "public")
    group(f"Private subnet {va}", 260, 410, 380, 710, "private")
    group(f"Private subnet {vb}", 700, 410, 380, 710, "private")
    # gateways / load balancer
    igw = resource("Internet gateway", 646, 86, "internet_gateway", "network", 48, right=True)
    nat = resource("NAT gateway", 330, 250, "nat_gateway", "network", 52)
    group("Security group: ALB<br>(TCP 80 / 8080 / 8081 in)", 505, 222, 315, 146, "sg", "verticalAlign=bottom;spacingBottom=4;")
    alb = resource("Application Load<br>Balancer (both<br>public subnets)", 646, 255, "application_load_balancer",
                   "network", 52, left=True)
    # Auto Scaling group with one gateway instance per AZ
    group(f"Auto Scaling group<br>min {asg.get('min', 2)} / max {asg.get('max', 4)} · target CPU "
          f"{int(pol.get('target') or 50)} %", 280, 450, 780, 200, "asg")
    group("Security group: web<br>(8000 from ALB only)", 320, 495, 230, 140, "sg")
    group("Security group: web<br>(8000 from ALB only)", 790, 495, 230, 140, "sg")
    web_a = resource(f"EC2 {web_t}<br>gateway (FastAPI + FAISS)", 470, 545, "instance2", "compute", 48)
    web_b = resource(f"EC2 {web_t}<br>gateway (FastAPI + FAISS)", 940, 545, "instance2", "compute", 48)
    # worker and Fargate
    group("Security group: worker<br>(no inbound rules)", 290, 690, 320, 230, "sg")
    wk = resource(f"<b>EC2 worker {wt}</b><br>Ubuntu 24.04 AMI · key pair (no SSH)<br>prepare · fine-tune · embed<br>"
                  f"experiments · load test · report", 330, 745, "instance2", "compute", 52, right=True)
    resource(f"Amazon EBS gp3<br>{(worker.get('volumes') or [{}])[0].get('size_gb', 60)} GB, encrypted", 440, 860,
             "volume", "storage", 34, right=True)
    group("Security group: task<br>(8000 from ALB only)", 730, 690, 320, 230, "sg")
    fg = service("ECS Fargate task<br>gateway container<br>(image from ECR)", 862, 752, "fargate", "compute", 56)
    # Amazon EKS: managed node group in both private subnets running the gateway pods (Kubernetes)
    kube = ev.get("kubernetes") or {}
    ngk = (kube.get("nodegroups") or [{}])[0]
    nt = (ngk.get("instance_types") or ["c7i-flex.large"])[0]
    hpa = kube.get("hpa_test") or {}
    eks_box = group(f"Amazon EKS cluster {kube.get('cluster', 'semcache-eks')} (Kubernetes {kube.get('version', '')}) · "
                    f"managed node group {(ngk.get('scaling') or {}).get('desiredSize', 2)} × {nt}<br>"
                    f"gateway Deployment · NodePort 30080 · HorizontalPodAutoscaler 2–4 pods", 280, 945, 780, 160, "eks")
    group("Security group: EKS cluster<br>(NodePort 30080 from ALB only)", 320, 990, 230, 105, "sg")
    group("Security group: EKS cluster<br>(NodePort 30080 from ALB only)", 790, 990, 230, 105, "sg")
    resource(f"EKS node {nt}<br>gateway pod(s)", 335, 1035, "instance2", "compute", 46, right=True)
    resource(f"EKS node {nt}<br>gateway pod(s)", 805, 1035, "instance2", "compute", 46, right=True)
    # gateway endpoint for S3 on the VPC edge (bottom right)
    gwe = resource("S3 gateway<br>endpoint", 1096, 906, "endpoints", "network", 48, bg=True)

    # regional services, outside the VPC
    xs, ys = [1230, 1370, 1510], [130, 300, 470, 640, 810]
    s3i = service(f"Amazon S3<br>{s3.get('bucket', 'semcache-data')}<br>raw / processed / results", xs[0], ys[0], "s3", "storage")
    cw = service("Amazon CloudWatch<br>logs · metrics ·<br>dashboard · alarms", xs[1], ys[0], "cloudwatch_2", "mgmt")
    sns = service("Amazon SNS<br>alarm topic", xs[2], ys[0], "sns", "integration")
    br = service(f"Amazon Bedrock<br>{config.BEDROCK_MODEL_ID}", xs[0], ys[1], "bedrock", "ai")
    service("Amazon ECR<br>gateway image<br>(pushed by the worker)", xs[1], ys[1], "ecr", "compute")
    service("Amazon ECS<br>cluster + service", xs[2], ys[1], "ecs", "compute")
    service("AWS IAM<br>roles per instance /<br>task / pod / Lambda", xs[0], ys[2], "identity_and_access_management", "security")
    service("AWS Secrets Manager<br>demo API key", xs[1], ys[2], "secrets_manager", "security")
    service("AWS Systems Manager<br>Run Command<br>(no SSH)", xs[2], ys[2], "systems_manager", "mgmt")
    lam = service("AWS Lambda<br>idle-stopper", xs[0], ys[3], "lambda", "compute")
    eb = service("Amazon EventBridge<br>every 15 min", xs[1], ys[3], "eventbridge", "integration")
    cfn = service("AWS CloudFormation<br>stack semcache", xs[2], ys[3], "cloudformation", "mgmt")
    cs = service("AWS CloudShell<br>deploy + control", xs[2], ys[4], "cloudshell", "general")
    eks = service("Amazon EKS<br>control plane<br>(managed Kubernetes)", xs[1], ys[4], "eks", "compute")

    # data flow (explicit waypoints keep every arrow clear of labels)
    edge(users, igw, "1", "#8C4FFF", ex=0.5, ey=0, nx=0.75, ny=0, via=[(68, 48), (682, 48)])
    edge(hf, igw, "", "#545B64", dashed=True, ex=1, ey=0.5, nx=0.25, ny=0, via=[(158, 895), (158, 92), (658, 92)])
    edge(igw, alb, "", "#8C4FFF", ex=0.5, ey=1, nx=0.5, ny=0)
    edge(alb, web_a, "2", "#8C4FFF", ex=0.5, ey=1, nx=0.5, ny=0, via=[(672, 395), (494, 395)])
    edge(alb, web_b, "", "#8C4FFF", ex=0.5, ey=1, nx=0.5, ny=0, via=[(672, 395), (964, 395)])
    edge(alb, fg, ":8080", "#8C4FFF", dashed=True, ex=1, ey=0.5, nx=1, ny=0.5, via=[(1064, 281), (1064, 780)],
         lx=-0.62)
    edge(alb, eks_box, ":8081", "#8C4FFF", dashed=True, ex=1, ey=0.8, nx=1, ny=0.4, via=[(1078, 297), (1078, 1009)],
         lx=-0.85)
    edge(eks, eks_box, "8", "#ED7100", dashed=True, ex=0, ey=0.5, nx=1, ny=0.75, via=[(1200, 838), (1200, 1065)])
    edge(web_b, br, "3", "#01A88D", ex=1, ey=0.5, nx=0, ny=0.5, via=[(1105, 569), (1105, 328)])
    edge(wk, gwe, "4", "#7AA116", both=True, ex=0.5, ey=1, nx=0, ny=0.5, via=[(356, 930)])
    edge(gwe, s3i, "", "#7AA116", both=True, ex=1, ey=0.5, nx=0, ny=0.5, via=[(1180, 930), (1180, 158)])
    edge(wk, nat, "5", "#545B64", dashed=True, ex=0, ey=0.5, nx=0, ny=0.5,
         via=[(250, 771), (250, 276)])
    edge(nat, igw, "", "#545B64", dashed=True, ex=1, ey=0.5, nx=0, ny=0.5, via=[(480, 276), (480, 182), (620, 182), (620, 110)])
    edge(eb, lam, "", "#E7157B", ex=0, ey=0.5, nx=1, ny=0.5)
    edge(lam, wk, "6", "#E7157B", dashed=True, ex=0, ey=0.5, nx=0.5, ny=0,
         via=[(1160, 668), (1160, 728), (356, 728)], lx=0.3)
    edge(cw, sns, "alarm", "#E7157B", ex=1, ey=0.5, nx=0, ny=0.5)
    edge(cs, cfn, "7", "#E7157B", ex=1, ey=0.5, nx=1, ny=0.5, via=[(1600, 838), (1600, 668)])
    text("1 users → Internet gateway → Application Load Balancer (HTTP)   2 ALB → gateway instances of the Auto Scaling "
         "group in both AZs (sticky sessions); :8080 → the same gateway on ECS Fargate; :8081 → the same Docker image as "
         "Kubernetes pods on Amazon EKS   3 cache miss → Amazon Bedrock "
         "(outbound via the NAT gateway)   4 worker ↔ S3 through the S3 gateway endpoint   5 worker downloads the "
         "dataset and packages through the NAT gateway   6 EventBridge → Lambda stops the idle worker   "
         "7 CloudShell → CloudFormation creates every resource   8 the EKS control plane schedules the pods on the "
         "managed node group (HPA scales pods 2–4). The worker builds the Docker image and pushes it to ECR; Fargate and "
         "EKS pull it. All instances, tasks and pods send metrics to CloudWatch (alarms → SNS), use IAM roles or EKS Pod "
         "Identity (no keys), read the API key from Secrets Manager and are managed through Systems Manager (no SSH).",
         220, 1220, 1450, 60, 12, "#232F3E")

    body = "".join(CELLS)
    return ('<mxfile host="semcache" type="device"><diagram name="AWS architecture" id="aws-arch">'
            '<mxGraphModel dx="1700" dy="1300" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" '
            'arrows="1" fold="1" page="1" pageScale="1" pageWidth="1700" pageHeight="1300" math="0" shadow="0">'
            f'<root><mxCell id="0"/><mxCell id="1" parent="0"/>{body}</root></mxGraphModel></diagram></mxfile>')


def main():
    envinfo.write_run_info("make_drawio")
    try:
        ev = datasets.fetch_result_json("aws_evidence.json")
    except Exception as e:
        print(f"[drawio] no evidence ({e}); using defaults", flush=True)
        ev = {}
    out = config.run_results_dir() / "figures"
    out.mkdir(parents=True, exist_ok=True)
    src = out / "architecture_aws.drawio"
    src.write_text(build(ev), encoding="utf-8")
    print(f"[drawio] wrote {src.name} ({len(CELLS)} cells)", flush=True)
    files = [src]
    if not shutil.which("drawio") and os.environ.get("DRAWIO_INSTALL") == "1":  # opt-in only
        setup = config.ROOT / "infra" / "aws" / "drawio_setup.sh"
        r = subprocess.run(["bash", str(setup)], capture_output=True, text=True, timeout=900)
        print(f"[drawio] setup rc={r.returncode}: {(r.stdout + r.stderr)[-400:]}", flush=True)
    exe = shutil.which("drawio")
    if exe:
        png = out / "architecture_aws.png"
        cmd = ["xvfb-run", "-a", exe, "--export", "--format", "png", "--scale", "2", "--border", "12",
               "--output", str(png), str(src), "--no-sandbox", "--disable-gpu"]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        print(f"[drawio] export rc={r.returncode} {r.stderr[-300:]}", flush=True)
        if png.exists():
            files.append(png)
    else:
        print("[drawio] draw.io CLI not installed - only the .drawio file was written", flush=True)
    datasets.publish(*files, config.run_results_dir() / "env_make_drawio.json")


if __name__ == "__main__":
    main()
