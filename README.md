# Semantic caching for cloud-hosted LLM applications (CS489 Phase 2, Project 4) — on AWS

Course: CS489 Cloud Computing (MSA University) · Team: Eslam Mohamed (220345), Mazen Ibrahim (222047) ·
Supervisor: Dr. Rabab Nabawy

A semantic-cache gateway in front of Amazon Bedrock. A prompt that means the same as an earlier one is
answered from the cache instead of calling the LLM. The proposed cache combines

1. an embedding model (all-MiniLM-L6-v2) **fine-tuned on Amazon EC2** on Quora Question Pairs, and
2. an **error-budgeted threshold τ\***: the lowest similarity threshold whose wrong-answer rate on held-out
   tune data is ≤ ε (2 %),

and is compared with no cache, an exact-match cache and a GPTCache-style cache (τ = 0.70), plus LRU / LFU / FIFO
eviction, live latency, and an autoscaling load test. The gateway is packaged as a **Docker** image (Amazon ECR)
that runs on ECS Fargate and on **Kubernetes (Amazon EKS)** with a HorizontalPodAutoscaler.

Everything runs on AWS: the team only uses the browser (AWS console + AWS CloudShell). Nothing is processed
on a laptop.

## Architecture (CloudFormation stacks `infra/aws/semcache.yaml` and `infra/aws/eks.yaml`)

| Layer | AWS resources |
|---|---|
| Network | VPC 10.0.0.0/16; public subnets 10.0.0.0/24, 10.0.2.0/24 and private subnets 10.0.1.0/24, 10.0.3.0/24 in two Availability Zones; Internet gateway; NAT gateway; S3 gateway endpoint |
| Compute | EC2 worker (m7i-flex.large, private subnet): preprocessing, fine-tuning, embeddings, experiments, load test, Docker build, report. Web Auto Scaling group (c7i-flex.large, 2–4 instances, both AZs, target tracking on CPU) behind an internet-facing Application Load Balancer. The same gateway as a Docker image (ECR) on ECS Fargate (ALB port 8080) |
| Kubernetes | Amazon EKS cluster `semcache-eks` (stack `semcache-eks`): managed node group (2 × c7i-flex.large) in both private subnets; the Docker image as a Kubernetes Deployment + NodePort Service (ALB port 8081) + HorizontalPodAutoscaler (2–4 pods) + PodDisruptionBudget (`infra/k8s/gateway.yaml`); EKS Pod Identity for AWS access; access entries for the worker and the console role |
| Storage | S3 bucket `semcache-data-<id>`: `raw/`, `processed/`, `results/<run>/`, `deploy/`; Block Public Access, versioning, SSE-S3, TLS-only policy, lifecycle rules. Encrypted gp3 EBS volumes |
| LLM | Amazon Bedrock, `amazon.nova-lite-v1:0` (Converse API) |
| Security | IAM roles only (instance profiles, ECS task role, Lambda role), least-privilege policies, no access keys anywhere; demo API key in Secrets Manager; no SSH (Systems Manager Run Command / Session Manager); IMDSv2 |
| Monitoring | CloudWatch Logs (`/semcache/app`, `/semcache/pipeline`, `/semcache/bootstrap`, `/semcache/fargate`), custom metrics (namespace `SemCache`), dashboard `semcache-dashboard`, 3 alarms → SNS |
| Automation | Lambda `semcache-idle-stopper` (EventBridge, every 15 min) stops the worker when idle |

## Where each rubric item is

| Item | Evidence |
|---|---|
| A1 problem + papers | report Sections I–II (GPTCache, MeanCache, vCache, …) |
| A2 prototype on real data | Quora Question Pairs (404k pairs) → S3 → fine-tuning on EC2 → live gateway behind the ALB (`http://<AlbUrl>/`) |
| A3 results vs baseline | report Section VII, `results/<run>/tables.md`, figures `fig*.png`; every number is rerun by the commands below |
| A4 repository | this README (setup, AWS configuration, rerun commands) |
| B1 diagram | `results/<run>/figures/architecture_aws.drawio` (+ `.png`), drawn from the live deployment (`aws_evidence.json`) |
| B2 EC2 | worker `m7i-flex.large` runs the real workload; AMI, key pair, user data (`semcache.yaml` → `bootstrap.sh`), 60 GB gp3 EBS, `env_<job>.json` + CloudWatch logs; idle-stopper Lambda and `worker.sh stop` |
| B3 S3 | `raw/`, `processed/`, `results/`; Block Public Access, versioning, lifecycle (raw/ → Standard-IA after 30 d); code uses boto3 (`src/semcache/storage.py`) |
| B4 IAM | roles + instance profiles only, no access keys, least-privilege policies in `semcache.yaml`; IAM users are blocked by the free-plan account (explicit deny), see report IV-C |
| B5 network | 2 public + 2 private subnets, route tables, NAT, S3 endpoint; no SSH anywhere, web port 8000 only from the ALB |
| B6 scaling | ASG 2–4 across eu-north-1a/1b with a launch template behind the ALB; `load_test` → `fig10_autoscaling.png` and the ASG activity history (2 → 4) |
| B7 monitoring | CloudWatch dashboard `semcache-dashboard`, log groups `/semcache/*`, 3 alarms → SNS |
| C1 containers | `Dockerfile` → ECR `semcache-gateway` → ECS Fargate service (ALB :8080) **and Kubernetes on Amazon EKS** (ALB :8081, HPA), jobs `build_image` and `deploy_eks` |
| C2 Lambda | `semcache-idle-stopper` (own role, EventBridge every 15 min, logs in `/aws/lambda/semcache-idle-stopper`) |
| C3 CloudFormation | `infra/aws/semcache.yaml` (stack `semcache`, 64 resources) and `infra/aws/eks.yaml` (stack `semcache-eks`) |

Console screenshots of all of the above are in the report appendix (`results/<run>/screenshots/`).

## Repository layout

```
infra/aws/semcache.yaml     CloudFormation template (main stack)
infra/aws/eks.yaml          CloudFormation template (Amazon EKS cluster, node group, Pod Identity, ALB :8081)
infra/k8s/gateway.yaml      Kubernetes manifests (Namespace, ServiceAccount, Deployment, Service, HPA, PDB)
infra/aws/*.sh              CloudShell scripts: deploy, push-code, run-experiments, status, worker, teardown
infra/aws/bootstrap.sh      first-boot setup of an instance (called by the user data)
src/semcache/               library: S3 storage, cache (FAISS, LRU/LFU/FIFO), embedder, Bedrock client, EC2/ECS metadata
service/                    FastAPI gateway + demo page + results dashboard (reads S3)
jobs/                       pipeline jobs (run on the EC2 worker by jobs/run_all.sh)
Dockerfile                  gateway image for ECR → ECS Fargate and Amazon EKS
config/prices.json          Bedrock and EC2 prices (AWS Price List API)
```

## AWS configuration

* Region: `eu-north-1` (Europe – Stockholm). Any region with Amazon Bedrock Nova Lite works; pass `AWS_REGION`.
* Account: an AWS account (free plan works) with permission to create the resources above. The account used for the
  results is an AWS free-plan "project", which denies creating IAM users and groups (explicit deny), so the stack
  only creates IAM **roles** and managed policies; `semcache-team-policy` holds the per-member permissions for an account that allows IAM users (`infra/aws/team.sh`).
* Bedrock: Amazon Nova models are available without a model-access request.
* Quotas: ≥ 10 vCPU of standard on-demand instances (worker 2 + web group up to 4 × 2).

## Reproduce everything (AWS CloudShell, bash)

```bash
git clone https://github.com/eslammohamed17-source/cs489-semantic-cache-aws.git semcache && cd semcache
bash infra/aws/deploy.sh                 # creates/updates the stack, uploads the code archive to S3
bash infra/aws/status.sh                 # wait until the worker log shows "BOOTSTRAP DONE (worker)" (~10 min)
bash infra/aws/run-experiments.sh        # starts all jobs on the EC2 worker through SSM (no SSH)
aws logs tail /semcache/pipeline --follow
```

Each job can be rerun on its own (results go to `s3://<bucket>/results/<run-id>/`):

```bash
bash infra/aws/run-experiments.sh <run-id> "prepare_data"          # dataset → S3 raw/ and processed/
bash infra/aws/run-experiments.sh <run-id> "finetune embed"        # training + embeddings
bash infra/aws/run-experiments.sh <run-id> "exp_threshold select_service_model"   # Experiment 1 + rollout
bash infra/aws/run-experiments.sh <run-id> "exp_eviction"          # Experiment 2
bash infra/aws/run-experiments.sh <run-id> "exp_latency"           # Experiment 3 (live, through the ALB)
bash infra/aws/run-experiments.sh <run-id> "load_test"             # autoscaling test
bash infra/aws/run-experiments.sh <run-id> "build_image"           # Docker → ECR → ECS Fargate
bash infra/aws/eks.sh deploy                                       # Amazon EKS cluster + node group (once, ~15 min)
bash infra/aws/run-experiments.sh <run-id> "deploy_eks"            # kubectl apply on EKS + HPA load test
bash infra/aws/run-experiments.sh <run-id> "collect_evidence make_architecture make_drawio make_figures build_report build_slides"
```

The draw.io diagram (`architecture_aws.drawio` + PNG) is generated from the live deployment (`aws_evidence.json`);
the PNG export needs the draw.io desktop app on the worker, installed once with

```bash
source infra/aws/common.sh && ssm_run "$(worker_id)" "bash /opt/semcache/infra/aws/drawio_setup.sh"
```

Code changes: `bash infra/aws/push-code.sh [--web]` (uploads the archive and updates the worker / web instances; files
are replaced with new inodes, so a pipeline that is running is not disturbed).

Every job writes `env_<job>.json` with the EC2 (or ECS) identity read from the instance metadata service, and
`aws_evidence.json` records the deployed configuration read from the AWS APIs. Seed: 42.

## Demo

* Demo page and API: `http://<AlbUrl>/` (stack output `AlbUrl`); API key: `bash infra/aws/worker.sh apikey`
* Results dashboard: `http://<AlbUrl>/results`
* Fargate copy of the gateway: `http://<AlbUrl>:8080/`
* Kubernetes (EKS) copy of the gateway: `http://<AlbUrl>:8081/` (`/healthz` shows the pod and node); `bash infra/aws/eks.sh status`
* CloudWatch dashboard: stack output `DashboardUrl`

## Cost control

```bash
bash infra/aws/worker.sh stop        # the idle-stopper Lambda also does this after 45 idle minutes
bash infra/aws/worker.sh web-off     # web group and Fargate to 0 (web-on to restore)
bash infra/aws/eks.sh delete         # EKS control plane ($0.10/h) and nodes
bash infra/aws/teardown.sh --yes-delete-everything
```
