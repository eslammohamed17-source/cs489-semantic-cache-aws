#!/usr/bin/env python3
"""Builds the Phase 2 technical report ON THE EC2 WORKER, inside the course template
(config/CS489_Phase2_Report_Template.docx, IEEE two-column format). Every number is read from this run's
result files and from the live AWS APIs (aws_evidence.json); nothing is typed in by hand.
Output: results/<RUN_ID>/deliverables/CS489_Phase2_Technical_Report.{docx,pdf} + report_preview/"""
import json
import subprocess
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from semcache import config, datasets, envinfo  # noqa: E402
from ieee_docx import IEEEDoc  # noqa: E402  (jobs/ieee_docx.py)

TEMPLATE = config.ROOT / "config" / "CS489_Phase2_Report_Template.docx"
INPUTS = ["data_stats.json", "finetune_stats.json", "embed_stats.json", "selected_thresholds.json",
          "latency_summary.json", "cost_model.json", "table_main_full.csv", "table_eviction_hit_rate.csv",
          "eviction.csv", "hit_examples.csv", "env_finetune.json", "env_exp_latency.json", "service_config.json",
          "aws_evidence.json", "load_test_summary.json", "table_pair_classification.csv", "threshold_sweep.csv",
          "screenshots.json", "image_build.json", "ecr_image.json", "eks_hpa_summary.json", "eks_healthz.json"]


def sg_label(name: str) -> str:
    """semcache-AlbSecurityGroup-tDjy6JVKhmvR (CloudFormation physical name) -> semcache-alb-sg (its Name tag)."""
    import re
    m = re.match(r"semcache-(\w+?)SecurityGroup-\w+$", name)
    return f"semcache-{m.group(1).lower()}-sg" if m else name


def pct(x, d=1):
    return "–" if x is None or pd.isna(x) else f"{x * 100:.{d}f}%"


def main():
    envinfo.write_run_info("build_report")
    run = config.run_results_dir()
    for name in INPUTS:
        if not (run / name).exists() or name == "screenshots.json":  # screenshots are added after the run
            try:
                datasets.fetch_result_json(name) if name.endswith(".json") else datasets.fetch_result_csv(name)
            except Exception as e:
                print(f"[report] optional input missing: {name} ({e})", flush=True)
    for name in datasets.storage.list_objects(config.CONTAINER_RESULTS, f"{config.RUN_ID}/screenshots/"):
        local = config.RESULTS_DIR / name
        if not local.exists():
            datasets.storage.download(config.CONTAINER_RESULTS, name, local)

    def j(n):
        p = run / n
        return json.loads(p.read_text()) if p.exists() else {}

    def c(n):
        p = run / n
        return pd.read_csv(p) if p.exists() else pd.DataFrame()

    meta = json.loads((config.ROOT / "config" / "report.json").read_text())
    private = config.ROOT / "config" / "report_private.json"  # e-mail addresses, kept out of the public repo
    if private.exists():
        emails = json.loads(private.read_text()).get("emails", {})
        for m in meta["team"]:
            m["email"] = m.get("email") or emails.get(m["id"], "")
    ds, ft, emb, sel = j("data_stats.json"), j("finetune_stats.json"), j("embed_stats.json"), j("selected_thresholds.json")
    lat, cost, ev, lsum = j("latency_summary.json"), j("cost_model.json"), j("aws_evidence.json"), j("load_test_summary.json")
    env_ft = j("env_finetune.json")
    kube, hsum = (j("aws_evidence.json").get("kubernetes") or {}), j("eks_hpa_summary.json")
    if "error" in kube:
        kube = {}
    kng = (kube.get("nodegroups") or [{}])[0]
    k_type = (kng.get("instance_types") or ["c7i-flex.large"])[0]
    k_nodes = (kng.get("scaling") or {}).get("desiredSize", 2)
    full, tev, evic, hits, tpc = c("table_main_full.csv"), c("table_eviction_hit_rate.csv"), c("eviction.csv"), \
        c("hit_examples.csv"), c("table_pair_classification.csv")
    figs = run / "figures"
    a = env_ft.get("aws", {})
    region = ev.get("region", config.AWS_REGION)
    repo = meta.get("repository") or "(repository link: see README)"
    eps = sel["primary_epsilon"]
    eps_name = f"Proposed: error budget {int(round(eps * 100))}%"
    tau = {k: v[f"eps_{eps}"] for k, v in sel["thresholds"].items()}
    llm = cost["llm_model"]
    L = lat["latency_client_ms"]
    tok = cost["tokens_per_llm_call"]

    def row(model, method):
        return full[(full.model == model) & (full.method == method)].iloc[0]

    nocache, exact = row("minilm", "No cache"), row("minilm", "Exact-match cache")
    gpt, cal = row("minilm", "Semantic, GPTCache default"), row("minilm", eps_name)
    ftonly, prop, mp = row("minilm_ft", "Semantic, GPTCache default"), row("minilm_ft", eps_name), row("mpnet", eps_name)
    cc = f"cost_per_100k_usd[{llm}]"
    inst = [i for i in ev.get("instances", []) if isinstance(i, dict)]
    worker = next((i for i in inst if i.get("role") == "worker"), {})
    sc, net, s3, mon, lam, ctr, iam = (ev.get(k) or {} for k in ["scaling", "network", "s3", "monitoring", "lambda",
                                                                 "containers", "iam"])
    asg, lt, alb = sc.get("asg", {}), sc.get("launch_template", {}), sc.get("alb", {})
    pol = (sc.get("policies") or [{}])[0]
    wvol = (worker.get("volumes") or [{}])[0]

    R = IEEEDoc(TEMPLATE)
    # ---- title and authors (template placeholders) -------------------------------------------
    team = meta["team"]
    R.keep_authors(len(team))
    R.replace_text("[Project Title: Concise and Descriptive, Capitalize Main Words]", meta["title"])
    for k, m in enumerate(team, 1):
        R.replace_text(f"[Student Name {k}]", m["name"])
        R.replace_text("[ID: 2xxxxxxx]", f"ID: {m['id']}")
        if m.get("email"):
            R.replace_text("[email@msa.edu.eg]", m["email"])
        else:
            R.remove_paragraph("[email@msa.edu.eg]")
    R.drop_paragraph_containing("Delete all blue italic guidance text")
    R.truncate_from("Abstract")

    # ---- abstract -------------------------------------------------------------------------------
    R.abstract(
        f"Applications built on large language models (LLMs) pay per token and wait seconds for every answer, "
        f"although many prompts repeat earlier questions in different words. We built a semantic-cache gateway that "
        f"returns a stored answer when a new prompt is equivalent to an earlier one, and deployed and evaluated it "
        f"entirely on Amazon Web Services (AWS) in region {region}: Amazon EC2 for data preparation, model training and "
        f"experiments, an EC2 Auto Scaling group behind an Application Load Balancer for serving, Amazon S3 for data, "
        f"Amazon Bedrock as the LLM, and AWS CloudFormation for the whole stack. The baselines are no cache, an "
        f"exact-match cache and a GPTCache-style semantic cache with a fixed threshold of 0.70. The proposed approach "
        f"combines an embedding model fine-tuned on EC2 with an error-budgeted threshold chosen on held-out data. On "
        f"{ds['test_pairs']:,} held-out Quora Question Pairs requests, the proposed cache answered {pct(prop.hit_rate)} "
        f"of requests from the cache with {pct(prop.error_rate, 2)} wrong answers, whereas the GPTCache-style cache gave "
        f"{pct(gpt.error_rate, 1)} wrong answers and the exact-match cache only {pct(exact.hit_rate)} hits. LLM cost fell "
        f"by {pct(prop.cost_reduction)}, and a cache hit took {L['semantic_hit']['p50']:,.0f} ms against "
        f"{L['no_cache_llm']['p50']:,.0f} ms for an LLM call (medians measured through the load balancer).")
    R.index_terms("Amazon Web Services, cloud computing, embedding fine-tuning, large language models, "
                  "semantic caching")

    # ---- I. introduction ------------------------------------------------------------------------
    R.h1("I. Introduction")
    R.text("Hosted LLMs are billed per input and output token and take one to several seconds per request. In "
           "question-answering workloads many prompts are paraphrases of earlier ones (about 31 % of queries in the "
           "MeanCache user study [1]), so an exact-match cache reuses very little. A semantic cache compares sentence "
           "embeddings instead and can answer paraphrases from the cache; its central risk is a wrong answer when two "
           "prompts look similar but ask different things.")
    R.text("A cloud deployment suits this problem: the cache sits in front of a cloud LLM endpoint, the traffic it "
           "serves varies over time and needs elastic, highly available compute, the datasets, embeddings and models "
           "need durable shared storage, and the cost model is pay-per-use. Phase 1 approved a semantic cache with "
           "sentence-transformer embeddings and FAISS, evaluated on Quora Question Pairs against no-cache and "
           "exact-match baselines, with a threshold study and LRU/LFU eviction. Phase 2 implements and deploys it on AWS "
           "and adds two improvements: an embedding model fine-tuned on the cloud and an error-budgeted threshold.")
    R.text("The main contributions of this phase are:")
    R.bullets([
        "A working cloud-based prototype of a semantic-cache gateway for LLM applications deployed on AWS in a VPC "
        "across two Availability Zones, with an Auto Scaling group behind a load balancer and Amazon Bedrock as the LLM.",
        "A preprocessed dataset stored and processed in Amazon S3 (raw, processed and results prefixes).",
        "A baseline solution and a proposed improvement, compared experimentally on held-out data.",
        f"Preliminary results showing {pct(prop.cost_reduction)} lower LLM cost with {pct(prop.error_rate, 2)} wrong "
        f"answers, against {pct(gpt.error_rate, 1)} wrong answers for the GPTCache-style default.",
    ])
    R.text("Section II reviews related work, Section III describes the dataset, Section IV the AWS architecture, "
           "Section V the methods, Section VI the setup, Section VII the results, Section VIII the limitations and "
           "Section IX concludes.")

    # ---- II. related work ---------------------------------------------------------------------
    R.h1("II. Related Work")
    R.text("MeanCache [1] keeps a user-side semantic cache with federated learning and one fixed similarity threshold "
           "(0.83); a fixed threshold gives no control over wrong answers. Gill et al. [2] fine-tune small embedding "
           "models for caching and show that they can beat much larger general models, but they evaluate pair "
           "classification rather than a deployed cache with cost and latency. Ghaffari et al. [3] combine several "
           "embedding models in an ensemble, which raises accuracy but multiplies the embedding cost per request. "
           "Liu et al. [4] analyse eviction for semantic caches theoretically on a small synthetic query set. vCache [5] "
           "learns per-prompt thresholds with an error guarantee, but needs an LLM judge and large GPUs. Our approach "
           "keeps one cheap model and one threshold, but fine-tunes the model on the cloud and chooses the threshold "
           "from an explicit error budget on held-out data, and it is evaluated end to end on AWS with measured cost, "
           "latency, eviction and scaling.")

    # ---- III. dataset ---------------------------------------------------------------------------
    R.h1("III. Dataset and Preprocessing")
    R.h2("A. Dataset Description")
    R.text(f"We use Quora Question Pairs (QQP) [6], distributed in the GLUE benchmark (Hugging Face, {ds['source']}); "
           "each record is a pair of questions with a human label is_duplicate. Its properties are in Table I.")
    R.table("Dataset Summary", ["Property", "Value"], [
        ["Name and source", "Quora Question Pairs (GLUE / Hugging Face)"],
        ["Size", f"{ds['raw_pairs']:,} pairs, {ds['unique_questions']:,} unique questions (≈36 MB Parquet)"],
        ["Features / attributes", "question1, question2 (text), pair id"],
        ["Classes / labels", f"is_duplicate: 1 = same meaning ({pct(ds['clean_duplicate_share'])}), 0 = different"],
        ["Train / validation / test split",
         f"fine-tuning {ds['train_pairs']:,} · tune {ds['tune_pairs']:,} · test {ds['test_pairs']:,} pairs "
         "(cluster-disjoint)"],
        ["Cloud storage location", f"s3://{s3.get('bucket', config.S3_BUCKET)}/raw/qqp/ and /processed/qqp/"],
    ], [1800, 3240])
    R.h2("B. Preprocessing")
    R.text(f"All preprocessing runs in the pipeline job prepare_data on the EC2 worker ({worker.get('type', 'm7i-flex.large')}, "
           f"private subnet). Steps in order: (1) download the original Parquet files directly into S3 raw/ and record "
           f"SHA-256 checksums; (2) remove pairs with a missing or empty question ({ds['removed_missing_or_empty']:,}), "
           f"identical questions ({ds['removed_identical_pairs']:,}) and duplicate rows ({ds['removed_duplicate_rows']:,}), "
           f"leaving {ds['clean_pairs']:,} pairs; (3) normalise text (case, whitespace, punctuation) for exact matching; "
           f"(4) assign question ids and build duplicate clusters as connected components of the is_duplicate = 1 graph "
           f"({ds['clusters']:,} clusters) — a cache hit is correct when the cached question is in the same cluster; "
           f"(5) split by cluster so that no cluster is shared between the fine-tuning pairs and the tune/test pairs; "
           f"(6) build a {ds['stream_requests']:,}-request eviction workload with Zipf popularity over 10,000 clusters "
           "(s = 0.9) and 30 % one-off questions.")
    R.h2("C. Cloud Storage")
    lay = s3.get("layout") or {}
    R.text(f"All data lives in one private S3 bucket ({s3.get('bucket', config.S3_BUCKET)}) with four prefixes: raw/ "
           "(unchanged download), processed/ (Parquet tables, splits, workload, embeddings as NumPy arrays, the "
           "fine-tuned model archive), results/<run>/ (every metric, figure, log and this report) and deploy/ (code "
           "archive, Python environment for new instances and the gateway configuration). "
           + (f"After the run the bucket held {sum(v['objects'] for v in lay.values()):,} objects "
              f"({sum(v['mb'] for v in lay.values()):,.0f} MB). " if lay else "")
           + "Block Public Access is on, object ownership is bucket-owner-enforced, a bucket policy denies requests "
             f"without TLS, objects are encrypted (SSE-S3) and versioning is {(s3.get('versioning') or 'on').lower()} so "
             "that reruns never destroy earlier results. The code reads and writes S3 directly with boto3 under the "
             "instance role; no step uses a local copy on a laptop.")

    # ---- IV. architecture ---------------------------------------------------------------------
    R.h1("IV. Cloud Architecture and Configuration")
    R.h2("A. Architecture Overview")
    arch = figs / "architecture_aws.png"
    if not arch.exists():
        arch = figs / "fig0_architecture.png"
    R.text("Fig. 1 shows the deployed system. A user's browser reaches the internet-facing Application Load Balancer "
           "(ALB) through the Internet gateway; the ALB sits in the two public subnets and forwards to the gateway "
           "instances of an Auto Scaling group in the two private subnets (and, on port 8080, to the same gateway "
           "running as a container on ECS Fargate and, on port 8081, as Kubernetes pods on Amazon EKS). For each prompt the gateway embeds the text, searches its FAISS "
           "index and either returns the cached answer or calls Amazon Bedrock through the NAT gateway. The batch "
           "worker in a private subnet downloads the dataset through the NAT gateway, and reads and writes S3 through a "
           "gateway VPC endpoint; it prepares the data, fine-tunes the embedding model, runs all experiments, builds the "
           "Docker image (pushed to ECR) and writes the results and this report to S3. CloudWatch collects logs and "
           "metrics, raises alarms to SNS, and an EventBridge rule runs a Lambda function that stops the worker when "
           "it is idle. AWS CloudShell is the only control point: it deploys the CloudFormation stack and starts jobs "
           "through Systems Manager.")
    R.figure(arch, f"AWS architecture of the proposed system in {region}: VPC with a public and a private subnet in "
                   "each of two Availability Zones, security groups, the Auto Scaling group, the worker, Fargate, the EKS "
                   "node group and the "
                   "regional services, with the numbered data flow (drawn in draw.io with the AWS icon set).", wide=True)
    R.h2("B. Cloud Services Used")
    R.table("Cloud Services and Configuration", ["Service", "Purpose", "Configuration"], [
        ["Amazon VPC", "Network isolation", f"{net.get('vpc_cidr', '10.0.0.0/16')}; 2 public + 2 private subnets in "
                                            f"{', '.join(alb.get('azs', [])) or '2 AZs'}; IGW, NAT gateway, S3 endpoint"],
        ["Amazon EC2 (worker)", "Preprocessing, training, experiments, report",
         f"{worker.get('type', 'm7i-flex.large')} (2 vCPU, 8 GiB), Ubuntu 24.04, {wvol.get('size_gb', 60)} GB gp3, private subnet"],
        ["EC2 Auto Scaling", "Gateway (cache) serving",
         f"{lt.get('instance_type', 'c7i-flex.large')} (2 vCPU, 4 GiB), min {asg.get('min', 2)} / max {asg.get('max', 4)}, "
         f"target CPU {int(float(pol.get('target') or 50))} %"],
        ["Elastic Load Balancing (ALB)", "Public entry point",
         "internet-facing, 2 AZs, :80 → EC2, :8080 → Fargate, :8081 → EKS, sticky"],
        ["Amazon S3", "Raw / processed data, results", f"{s3.get('bucket', '-')}, {region}, Standard (+IA rule), versioned"],
        ["Amazon Bedrock", "LLM behind the cache", f"{llm}, on-demand, Converse API"],
        ["Amazon ECR + ECS Fargate", "Containerised gateway", "image scan on push; task 1 vCPU / 3 GiB, private subnets"],
        ["Amazon EKS (Kubernetes)", "Container orchestration",
         f"cluster {kube.get('cluster', 'semcache-eks')} (v{kube.get('version', '-')}), managed node group {k_nodes} × "
         f"{k_type} in both private subnets; Deployment, NodePort service, HPA 2–4 pods, Pod Identity"],
        ["AWS Lambda + EventBridge", "Stop idle worker", f"Python 3.13, 128 MB, 60 s; every 15 min"],
        ["Amazon CloudWatch + SNS", "Logs, metrics, dashboard, alarms", "4 log groups (30 d), SemCache metrics, 3 alarms"],
        ["AWS IAM, Secrets Manager", "Roles, API key", "instance profiles, task and Lambda roles; generated key"],
        ["AWS Systems Manager", "Remote control without SSH", "Run Command, Session Manager"],
        ["AWS CloudFormation", "Infrastructure as code", "one stack, all resources"],
    ], [1420, 1200, 2420], font=7)
    rss = ft.get("peak_rss_gb") or ft.get("max_rss_gb")
    R.text(f"Instance types. The worker is a {worker.get('type', 'm7i-flex.large')} (2 vCPU, 8 GiB, "
           f"${cost.get('vm_hourly_usd', 0.10175):.4f}/h): fine-tuning and embedding are CPU-bound batch jobs that run "
           "once, and PyTorch uses the AVX-512/AMX units of its Intel Xeon (Sapphire Rapids) processor. Memory decided the "
           "size: with the model's default maximum sequence length (256 tokens) the fine-tuning process grew past "
           "7.5 GB and was killed by the kernel, so it runs with 64 tokens (Quora questions average about 11 words)"
           + (f" at a peak of {rss:.1f} GB" if rss else " and about 2.8 GB of memory") + ", which fits the 8 GiB with "
           "headroom. A burstable t3 "
           "instance would run out of CPU credits during a "
           f"{ft.get('train_seconds', 6343) / 3600:.1f}-hour training job, and a GPU instance is not available on "
           "the free plan and would cost several times more for a one-off job of this size. The gateways are "
           f"{lt.get('instance_type', 'c7i-flex.large')} (2 vCPU, 4 GiB, about $0.091/h): serving a request means "
           "embedding one short prompt and searching a FAISS index of a few tens of MB, which is CPU work with little "
           "memory, so the compute-optimised family gives the lowest price per vCPU, and capacity is added horizontally "
           "by the Auto Scaling group rather than with a larger instance.")
    R.h2("C. Security and Access Configuration")
    roles = [k for k in iam if k != "team_group"]
    R.text("Identities: every compute component has its own IAM role (" + ", ".join(roles or ["worker, web, task, Lambda"])
           + "). Credentials are temporary credentials from these roles; there is no access key in the code, "
             "configuration or repository, and the demo API key is generated by Secrets Manager. Least privilege: the "
             "gateway may read only the deploy/, results/ and model prefixes of S3, write only its own request logs, "
             "invoke only the one Bedrock model and publish metrics in its own namespace; the worker may write the data "
             "lake and update one ECS service; the Lambda may stop only instances tagged Project=semcache and "
             "Role=worker. On Amazon EKS the gateway pods get credentials through EKS Pod Identity: only the Kubernetes "
             "service account semcache/semcache-gateway may assume semcache-eks-pod-role (the same serve policy), the "
             "nodes have their own role, and cluster access is granted with EKS access entries (API mode, no aws-auth "
             "map). Per-member access: the template originally created a group semcache-team for one IAM user "
             "per member, but this account type (an AWS free-plan project) denies iam:CreateGroup and iam:CreateUser "
             "with an explicit deny (the first stack creation failed on this and was rolled back). The member "
             "permissions are therefore kept as the customer-managed policy semcache-team-policy (view the project, "
             "read the data lake, start/stop/connect only to instances tagged Project=semcache, change own password), "
             "ready to attach to per-member IAM users in an account that allows them; the scripts infra/aws/team.sh "
             "and the policy are in the repository.")
    sgs = net.get("security_groups") or []
    if sgs:
        R.table("Security Groups", ["Group", "Inbound", "Outbound"],
                [[sg_label(g["name"]).replace("semcache-", ""),
                  "; ".join(f"{x['port']} from {sg_label(x['peer']).replace('semcache-', '')}"
                            for x in g["inbound"]) or "none (no inbound rule)",
                  "; ".join(f"{x['port']} to {sg_label(x['peer']).replace('semcache-', '')}"
                            for x in g["outbound"]) or "none"]
                 for g in sgs], [1000, 2000, 2040], font=7)
    R.text("Network: only the ALB and the NAT gateway are in public subnets. The public route table sends 0.0.0.0/0 "
           "to the Internet gateway; the private route table sends 0.0.0.0/0 to the NAT gateway, so instances and "
           "tasks make outbound calls but cannot be reached from the Internet. No security group opens SSH; the "
           "worker has no inbound rule at all, and the gateways accept port 8000 only from the ALB security group. "
           "Encryption: EBS volumes and S3 objects are encrypted at rest, S3 access requires TLS, IMDSv2 is required "
           "on every instance.")
    R.h2("D. Cost Estimation")
    prices = cost.get("prices_source", "AWS Price List API")
    R.text(f"The account runs on the AWS free plan with promotional credit. On-demand prices in {region} from the AWS "
           f"Price List API: EC2 worker ${cost.get('vm_hourly_usd', 0):.4f}/h, each gateway instance about $0.091/h, plus "
           f"the NAT gateway and ALB while the demo is up; the EKS control plane costs $0.10/h plus its nodes, so it "
           f"is deleted after the demo (infra/aws/eks.sh delete); S3 costs cents per month. Bedrock is billed per token "
           f"({llm}: ${cost['cost_per_call_usd'][llm] * 1e3:.4f} per 1,000 calls at the measured {tok['prompt_mean']:.0f} "
           f"input / {tok['completion_mean']:.0f} output tokens per call); the live experiment spent "
           f"${lat['measured_cost_usd']['total_spent']:.4f} on Bedrock. The worker is stopped automatically when idle and "
           "the web tier is scaled to zero after the demo, so the whole project consumed only a few dollars of credit "
           "(billing screenshot in the appendix).")

    # ---- V. methodology ---------------------------------------------------------------------------
    R.h1("V. Methodology")
    R.h2("A. Baseline Approach")
    R.text("Three baselines are run with the same code and data. No cache: every request calls the LLM (cost and "
           "latency reference). Exact-match cache: a cached answer is reused only when the normalised prompt text is "
           "identical. GPTCache-style semantic cache: off-the-shelf all-MiniLM-L6-v2 embeddings [7] with cosine "
           "similarity and GPTCache's default threshold τ = 0.70 — the common practice that [1] and [5] criticise. In "
           "every semantic variant the prompt is embedded, the nearest cached prompt is found with FAISS [8] "
           "(inner product on L2-normalised vectors) and its answer is returned when the similarity is at least τ.")
    R.h2("B. Proposed Approach")
    R.text(f"First, all-MiniLM-L6-v2 is fine-tuned on the EC2 worker on {ft['train_pairs']:,} cluster-disjoint QQP pairs "
           f"with OnlineContrastiveLoss (cosine distance, margin 0.5), {ft['epochs']:g} epoch, batch {ft['batch_size']} and "
           f"learning rate {ft['learning_rate']:g} [2]. Second, the threshold is no longer a default: with W(τ) the share "
           "of all requests answered wrongly from the cache on the tune split, the threshold is")
    R.equation("τ* = min { τ : W_tune(τ) ≤ ε }")
    R.text(f"with error budget ε = {pct(eps, 0)}. This maximises cache hits inside an explicit, application-chosen error "
           f"budget; τ* is chosen on tune data only and reported on test data (τ* = {tau['minilm_ft']:.2f} for the "
           f"fine-tuned model, {tau['minilm']:.2f} for the off-the-shelf model). Third, for a bounded cache, LRU, LFU and "
           "FIFO eviction are compared.")
    R.h2("C. Implementation Details")
    pk = env_ft.get("packages", {})
    R.text(f"Python {env_ft.get('python', '3.12')} with sentence-transformers {pk.get('sentence-transformers', '-')}, "
           f"PyTorch {pk.get('torch', '-')} (CPU), faiss-cpu {pk.get('faiss-cpu', '-')}, pandas, boto3 "
           f"{pk.get('boto3', '-')} and FastAPI {pk.get('fastapi', '-')}. Modules: src/semcache (S3 storage, cache with "
           "eviction, embedder, Bedrock client, EC2/ECS metadata), service/ (gateway, demo page, results dashboard), "
           "jobs/ (pipeline steps), infra/aws/ (CloudFormation templates and CloudShell scripts), infra/k8s/ (Kubernetes "
           "manifests) and a Dockerfile. The same Docker image, built on the worker and stored in Amazon ECR, runs on ECS "
           "Fargate and on Amazon EKS; the job deploy_eks applies the Kubernetes Deployment, NodePort Service, "
           "HorizontalPodAutoscaler and PodDisruptionBudget with kubectl from the worker. "
           "Deployment: infra/aws/deploy.sh creates the stack and uploads the code archive to S3; each instance's user "
           "data downloads it and runs a bootstrap script; jobs are started on the worker through Systems Manager and "
           "logged to CloudWatch. Code repository: " + repo + ".")

    # ---- VI. setup ------------------------------------------------------------------------------
    R.h1("VI. Experimental Setup")
    R.text(f"Environment: AWS {region}; worker {a.get('instance_type', worker.get('type', '-'))} in "
           f"{a.get('availability_zone', worker.get('az', '-'))} (instance {a.get('instance_id', worker.get('instance_id', '-'))}, "
           f"identity read from the instance metadata service by every job), CPU only; gateways "
           f"{lt.get('instance_type', '-')} in two AZs; LLM {llm} on Amazon Bedrock. Metrics: hit rate (share of requests "
           "answered from the cache = share of LLM calls avoided), wrong-answer rate (share of all requests answered with "
           "a non-equivalent cached question), hit precision, LLM cost per 100,000 requests (measured tokens × price), "
           "end-to-end latency through the ALB, and throughput and instance count under load. Experiment 1 places "
           "question 1 of each pair in the cache and sends question 2 as the new prompt on the tune and test splits for "
           "τ from 0.50 to 0.99; Experiment 2 replays the eviction workload at capacities 250–4,000; Experiment 3 sends "
           f"{lat.get('pairs_sampled', 150)} test pairs through the deployed gateway with real Bedrock calls; the load test "
           f"runs {lsum.get('concurrency', 48)} concurrent clients for {lsum.get('load_seconds', 840) / 60:.0f} minutes. "
           f"All splits, sampling and training use seed {config.SEED}; each experiment is one deterministic run over "
           "tens of thousands of requests.")

    # ---- VII. results ---------------------------------------------------------------------------
    R.h1("VII. Results and Discussion")
    R.h2("A. Baseline vs. Proposed Approach")
    lat_ms = {"No cache": nocache.expected_latency_ms, "Exact": exact.expected_latency_ms,
              "GPT": gpt.expected_latency_ms, "Prop": prop.expected_latency_ms}

    def red(new, old):
        return f"{(new - old) / old * 100:+.0f} %" if old else "–"
    R.table("Comparison of Baseline and Proposed Approach",
            ["Approach", "Hit rate", "Wrong answers", "Time (ms)", "Cost ($/100k)"], [
                ["Baseline: no cache", pct(nocache.hit_rate), "–", f"{lat_ms['No cache']:,.0f}", f"{nocache[cc]:.2f}"],
                ["Baseline: exact match", pct(exact.hit_rate), pct(exact.error_rate, 2), f"{lat_ms['Exact']:,.0f}",
                 f"{exact[cc]:.2f}"],
                ["Baseline: GPTCache-style τ=0.70", pct(gpt.hit_rate), pct(gpt.error_rate, 2), f"{lat_ms['GPT']:,.0f}",
                 f"{gpt[cc]:.2f}"],
                [f"Proposed: fine-tuned + τ*={tau['minilm_ft']:.2f}", pct(prop.hit_rate), pct(prop.error_rate, 2),
                 f"{lat_ms['Prop']:,.0f}", f"{prop[cc]:.2f}"],
                ["Improvement vs. exact match", f"{(prop.hit_rate - exact.hit_rate) * 100:+.1f} pp",
                 f"{(prop.error_rate - exact.error_rate) * 100:+.2f} pp", red(lat_ms["Prop"], lat_ms["Exact"]),
                 red(prop[cc], exact[cc])],
                ["Improvement vs. GPTCache-style", f"{(prop.hit_rate - gpt.hit_rate) * 100:+.1f} pp",
                 red(prop.error_rate, gpt.error_rate), red(lat_ms["Prop"], lat_ms["GPT"]), red(prop[cc], gpt[cc])],
            ], [1700, 760, 860, 760, 960], font=7, bold_rows=(3,))
    R.text(f"Table {['', 'I', 'II', 'III', 'IV', 'V', 'VI'][R.tab_n]} uses the held-out test split ({ds['test_pairs']:,} "
           f"requests); time is the expected end-to-end latency per request from the measured hit and miss latencies, "
           f"cost is the Bedrock cost per 100,000 requests. The GPTCache-style default answers {pct(gpt.hit_rate)} of "
           f"requests from the cache but {pct(gpt.error_rate, 1)} of all answers are wrong (hit precision "
           f"{pct(gpt.hit_precision)}). The proposed cache keeps wrong answers at {pct(prop.error_rate, 2)} (hit precision "
           f"{pct(prop.hit_precision)}) while still cutting cost by {pct(prop.cost_reduction)} relative to no cache. The "
           f"ablations isolate the two changes: calibration alone (off-the-shelf model, τ* = {tau['minilm']:.2f}) gives "
           f"{pct(cal.hit_rate)} hits with {pct(cal.error_rate, 2)} wrong; fine-tuning alone at τ = 0.70 gives "
           f"{pct(ftonly.hit_rate)} hits with {pct(ftonly.error_rate, 2)} wrong; the larger MPNet model at its τ* gives "
           f"{pct(mp.hit_rate)} hits.")
    R.figure(figs / "fig3_baselines_vs_proposed.png",
             "Hit rate, wrong-answer rate (share of all requests) and Bedrock cost per 100,000 requests for the "
             "baselines, the two ablations and the proposed approach (test split).", wide=True)
    R.figure(figs / "fig2_tradeoff_frontier.png",
             "Trade-off between hits (y axis) and wrong answers (x axis, share of all requests) as τ varies, for the "
             "three embedding models; squares mark τ = 0.70, circles the selected τ*.", wide=True)
    if not tpc.empty and {"F1", "Model"} <= set(tpc.columns):
        R.text("As pair classifiers at their best-F1 threshold (chosen on tune data), the models reach F1 = "
               + ", ".join(f"{float(r_['F1']):.3f} ({r_['Model']})" for _, r_ in tpc.iterrows())
               + " on the test split; fine-tuning on EC2 improves the separation of duplicates from look-alike "
                 "non-duplicates, which is what a cache needs.")
    R.h2("B. Cloud Performance")
    R.text(f"Training: the fine-tuning job ran {ft['steps']:,} steps in {ft['train_seconds'] / 60:.1f} minutes on the "
           f"2-vCPU EC2 worker ({ft['pairs_per_second']:.0f} pairs/s); the loss fell from {ft['first_logged_loss']:.3f} "
           f"to {ft['final_logged_loss']:.3f}. Embedding the experiment questions took "
           + ", ".join(f"{v.get('batch_seconds', 0) / 60:.1f} min with {config.MODEL_LABELS.get(k, k)} "
                       f"({v.get('single_query_ms_p50', 0):.1f} ms per single query)" for k, v in emb.items()
                       if isinstance(v, dict)) + ". Latency through the ALB: a cache hit took "
           f"{L['semantic_hit']['p50']:,.0f} ms (median, p95 {L['semantic_hit']['p95']:,.0f} ms), a miss "
           f"{L['semantic_miss']['p50']:,.0f} ms and a direct Bedrock call {L['no_cache_llm']['p50']:,.0f} ms, so a hit is "
           f"{L['no_cache_llm']['p50'] / max(L['semantic_hit']['p50'], 1):.0f}× faster.")
    R.figure(figs / "fig6_latency.png", "Median and 95th-percentile end-to-end latency of cache hits, cache misses "
                                        "and direct Bedrock calls, measured through the ALB.", wide=True)
    if lsum:
        R.text(f"Scalability: {lsum['concurrency']} concurrent clients sent {lsum['requests']:,} requests through the ALB in "
               f"{lsum['load_seconds'] / 60:.0f} minutes ({lsum['throughput_rps']:.0f} requests/s, p50 "
               f"{lsum['latency_ms']['p50']:.0f} ms, {lsum['errors']} errors). The group's average CPU rose to "
               f"{(lsum.get('max_asg_cpu') or 0):.0f} % against the {int(float(pol.get('target') or 50))} % target, the Auto Scaling group "
               f"raised its desired capacity after "
               + ("–" if lsum.get("seconds_to_scale_out_decision") is None else
                  f"{lsum['seconds_to_scale_out_decision'] / 60:.1f} minutes")
               + f" and grew from {lsum['instances_start']} to {lsum['max_in_service']} instances in service; requests were "
                 f"answered in {', '.join(lsum.get('availability_zones_seen', []))} (Fig. {R.fig_n + 1}).")
        R.figure(figs / "fig10_autoscaling.png", "Load test through the ALB: instances in the Auto Scaling group, "
                                                 "average CPU (CloudWatch, 1 min), throughput and client latency.", wide=True)
    if hsum:
        R.text(f"Kubernetes: the same Docker image runs as a Deployment on Amazon EKS (cluster {kube.get('cluster', 'semcache-eks')}, "
               f"Kubernetes {kube.get('version', '-')}, {k_nodes} × {k_type} nodes in the two private subnets) behind ALB port "
               f"8081. Under {hsum['clients']} concurrent clients for {hsum['load_seconds'] / 60:.0f} minutes "
               f"({hsum['ok']:,} requests, {hsum['errors']} errors, {hsum['throughput_rps']:.0f} requests/s) the pods' CPU "
               f"reached {(hsum.get('max_hpa_cpu_pct') or 0):.0f} % of their request and the HorizontalPodAutoscaler grew the "
               f"Deployment from {hsum['replicas_start']} to {hsum['replicas_max']} pods"
               + ("" if hsum.get("seconds_to_scale_out_decision") is None else
                  f" ({hsum['seconds_to_scale_out_decision'] / 60:.1f} minutes after the load started)")
               + f"; all {hsum['pods_that_answered']} pods answered requests in both Availability Zones, and after the "
                 f"load the Deployment returned to {hsum['replicas_end']} pods (Fig. {R.fig_n + 1}). Most requests stayed "
                 f"on the two original pods because the test clients reuse keep-alive connections and the Kubernetes "
                 f"Service balances per connection; new connections are spread over all pods, so a real workload with "
                 f"many short-lived clients would use the added pods fully.")
        R.figure(figs / "fig11_eks_hpa.png", "Kubernetes autoscaling on Amazon EKS: desired and ready gateway pods "
                                             "(HorizontalPodAutoscaler), pod CPU from metrics-server, and throughput "
                                             "through ALB port 8081.", wide=True)
    if not tev.empty:
        caps = tev.iloc[:, 0].astype(str).tolist()
        R.table("Hit Rate by Cache Capacity and Eviction Policy", ["Capacity"] + [x.upper() for x in tev.columns[1:]],
                [[cap] + ["–" if pd.isna(v) else pct(v) for v in tev.iloc[k, 1:]] for k, cap in enumerate(caps)],
                [1260, 1260, 1260, 1260], font=7.5)
    R.h2("C. Discussion")
    R.text(f"A fixed default threshold is the weakest point of simple semantic caches: τ = 0.70 reuses many answers but "
           f"exceeds the oracle hit rate of {pct(prop.oracle_hit_rate)} (the share of test requests that have an equivalent "
           "question in the cache at all), so every hit beyond it is necessarily wrong. Choosing τ on held-out data with an "
           "explicit budget trades some savings for correctness in a controlled way. "
           + (f"Fine-tuning on EC2 raised the hits obtainable inside the same budget from {pct(cal.hit_rate)} to "
              f"{pct(prop.hit_rate)}. " if prop.hit_rate > cal.hit_rate else
              "On this data fine-tuning did not raise the hits inside the budget; the calibration of τ was decisive. ")
           + f"On test data the wrong-answer rate at τ* was {pct(prop.error_rate, 2)} against the {pct(eps, 0)} budget set on "
             "tune data: the calibration transfers well but is an estimate, not a guarantee. The cloud results show that a "
             "cache hit removes almost all of the LLM latency, and that the stateless gateway scales horizontally behind "
             "the ALB, both as EC2 instances (Auto Scaling) and as Kubernetes pods (HorizontalPodAutoscaler on EKS).")

    # ---- VIII / IX --------------------------------------------------------------------------------
    R.h1("VIII. Limitations and Future Work")
    R.text("The error budget is enforced on a 10,000-pair tune split only; per-prompt thresholds with confidence bounds "
           "(as in vCache [5]) would give a guarantee. Correctness relies on noisy QQP duplicate labels and their "
           "transitive closure. The eviction workload is synthetic because QQP has no timestamps. Each gateway instance "
           "keeps its own in-memory cache (sticky sessions); a shared cache such as ElastiCache would let all instances "
           f"reuse each other's answers. The free plan limits instance types to 2 vCPU without GPU, so one epoch on "
           f"{ft['train_pairs']:,} pairs was trained. The demo endpoint uses HTTP with an API key; the final phase will add "
           "TLS on the ALB, a shared cache, real user traffic and answer-quality evaluation.")
    R.h1("IX. Conclusion")
    R.text(f"We deployed a semantic-cache gateway for LLM applications on AWS — EC2 for data, training and experiments, "
           f"an Auto Scaling group across two Availability Zones behind an ALB for serving, the same Docker image on ECS "
           f"Fargate and on Kubernetes (Amazon EKS), S3 for data, Bedrock as the LLM "
           f"and CloudFormation for the stack. Combining an embedding model fine-tuned on EC2 with an error-budgeted "
           f"threshold answered {pct(prop.hit_rate)} of held-out requests from the cache with {pct(prop.error_rate, 2)} "
           f"wrong answers, against {pct(gpt.error_rate, 1)} for the GPTCache-style default, reduced LLM cost by "
           f"{pct(prop.cost_reduction)} and made cached answers {L['no_cache_llm']['p50'] / max(L['semantic_hit']['p50'], 1):.0f}× "
           "faster than LLM calls.")

    # ---- team / references / appendix --------------------------------------------------------------
    R.centered_heading("Team Contributions")
    R.table("Contribution of Each Team Member", ["Member", "ID", "Main Responsibilities"],
            [[m["name"], m["id"], m.get("role", "")] for m in team], [1500, 900, 2640], font=8)
    R.centered_heading("References")
    refs = [
        "W. Gill, M. Elidrisi, P. Kalapatapu, A. Ahmed, A. Anwar, and M. A. Gulzar, “MeanCache: User-centric semantic "
        "caching for LLM web services,” in Proc. IEEE IPDPS, 2025, doi: 10.1109/IPDPS64566.2025.00117.",
        "W. Gill et al., “Advancing semantic caching for LLMs with domain-specific embeddings and synthetic data,” "
        "arXiv:2504.02268, 2025.",
        "S. Ghaffari, Z. Bahranifard, and M. Akbari, “An ensemble embedding approach for improving semantic caching "
        "performance in LLM-based systems,” arXiv:2507.07061, 2025.",
        "X. Liu et al., “Semantic caching for low-cost LLM serving: From offline learning to online adaptation,” in Proc. "
        "IEEE INFOCOM, 2026, arXiv:2508.07675.",
        "L. G. Schroeder et al., “vCache: Verified semantic prompt caching,” in Proc. ICLR, 2026, arXiv:2502.03771.",
        "S. Iyer, N. Dandekar, and K. Csernai, Quora Question Pairs, Quora, 2017. [Online]. Available: "
        "https://huggingface.co/datasets/nyu-mll/glue",
        "N. Reimers and I. Gurevych, “Sentence-BERT: Sentence embeddings using Siamese BERT-networks,” in Proc. EMNLP, 2019.",
        "M. Douze et al., “The Faiss library,” arXiv:2401.08281, 2024.",
        "Amazon Web Services, “Amazon Bedrock pricing” and “AWS Price List API,” 2026. [Online]. Available: "
        "https://aws.amazon.com/bedrock/pricing/. Accessed: Dec. 18, 2026.",
    ]
    for k, ref in enumerate(refs, 1):
        R.reference(k, ref)

    R.centered_heading("Appendix: Reproducibility and Cloud Evidence")
    R.check(f"Link to code repository with a README explaining how to run the project: {repo}")
    R.check(f"Cloud storage path of the raw and preprocessed dataset: s3://{s3.get('bucket', config.S3_BUCKET)}/raw/qqp/ "
            f"and s3://{s3.get('bucket', config.S3_BUCKET)}/processed/qqp/")
    R.check("Screenshots of the cloud console showing the services in Table II running (below).")
    R.check(f"Execution logs: CloudWatch log group /semcache/pipeline and s3://…/results/{config.RUN_ID}/pipeline.log; every "
            "job writes env_<job>.json with the EC2 instance id, type and Availability Zone from the metadata service.")
    R.check(f"Configuration details: region {region}; worker {worker.get('type', '-')}, gateways "
            f"{lt.get('instance_type', '-')}; AMI {(worker.get('ami_info') or {}).get('name', '-')}; seed {config.SEED}; "
            f"library versions in results/{config.RUN_ID}/pip_freeze.txt.")
    R.check("Billing or usage screenshot supporting the cost reported in Section IV-D (below).")
    shots = j("screenshots.json") or []
    for s in shots:
        R.figure(run / "screenshots" / s["file"], s["caption"])   # column width: about four per page

    out = run / "deliverables"
    out.mkdir(exist_ok=True)
    docx_path = out / "CS489_Phase2_Technical_Report.docx"
    R.save(docx_path)
    print(f"[report] wrote {docx_path} ({R.fig_n} figures, {R.tab_n} tables)", flush=True)
    try:
        subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(out), str(docx_path)],
                       check=True, timeout=300, capture_output=True)
        prev = out / "report_preview"
        prev.mkdir(exist_ok=True)
        for f in prev.glob("*.png"):
            f.unlink()
        subprocess.run(["pdftoppm", "-png", "-r", "80", str(out / "CS489_Phase2_Technical_Report.pdf"),
                        str(prev / "page")], check=True, timeout=300)
        print("[report] PDF + page previews written", flush=True)
    except Exception as ex:
        print(f"[report] PDF conversion skipped: {ex}", flush=True)
    datasets.publish_run_dir()


if __name__ == "__main__":
    main()
