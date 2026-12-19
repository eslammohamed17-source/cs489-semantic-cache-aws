# Live demo guide — AWS (about 10 minutes, 2 presenters: Eslam Mohamed and Mazen Ibrahim)

Everything in the demo runs on AWS (region eu-north-1, Stockholm). The laptop only opens web pages.

## 15 minutes before

1. Sign in to the AWS console and open **CloudShell** (region Europe (Stockholm)).
2. If the project folder is missing in CloudShell: upload the repository archive (Actions → Upload file) or
   `git clone https://github.com/eslammohamed17-source/cs489-semantic-cache-aws.git semcache`, then `cd semcache`.
3. Bring the web tier back if it was scaled down, and get the API key:

   ```bash
   bash infra/aws/worker.sh web-on      # 2 gateway instances + 1 Fargate task (≈3 min)
   bash infra/aws/worker.sh apikey      # key for the demo page
   bash infra/aws/status.sh             # all targets "healthy"
   ```

4. Open the demo page `http://<AlbUrl>/` (stack output **AlbUrl**), paste the API key, press **Empty cache & reset counters**.
5. If the EKS stack was deleted to save cost, recreate it about 20 minutes before: `bash infra/aws/eks.sh deploy`, then
   `bash infra/aws/run-experiments.sh run-20261218-122747 "deploy_eks"`.

## Presentation plan (10 minutes + 5 minutes of questions, 20 slides)

The slides follow the required outline; each slide shows its section number above the title.

| Slides | Required section | Who | Time |
|---|---|---|---|
| 1 | 1 Project title and team members | Eslam | 0:20 |
| 2 | 2 Problem statement, objectives, motivation | Mazen | 0:40 |
| 3 | 3 Related work and research gap | Mazen | 0:40 |
| 4 | 4 Dataset description and source | Mazen | 0:30 |
| 5–6 | 5 Methodology and implementation details | Mazen | 1:00 |
| 7–8 | 6 Cloud platform and services (why chosen, IaaS / PaaS / SaaS / Serverless) | Eslam | 1:00 |
| 9 | 7 Cloud architecture diagram | Eslam | 0:40 |
| 10 | 8 Deployment (Infrastructure as Code) and **live demo** | Eslam | 1:40 |
| 11 | 9 Security | Eslam | 0:40 |
| 12–13 | 10 Scalability, reliability and monitoring | Eslam | 0:50 |
| 14–16 | 11 Experimental setup, metrics, results, baseline comparison | Mazen | 1:00 |
| 17 | 12 Discussion, limitations, future work | Mazen | 0:30 |
| 18 | 13 Team roles and individual contributions | both | 0:15 |
| 19–20 | 14 Conclusion · 15 References | Eslam | 0:15 |

Speaker notes in the .pptx repeat what to say on each slide. During slide 10 run the live demo below (steps 5–6 and
the `:8081/healthz` check); the console steps can be shown during questions.

## Demo script

| Step | Who | What to show | What to say |
|---|---|---|---|
| 1 | Eslam | CloudFormation → stack **semcache** → Resources | One template creates the whole system: VPC, subnets, NAT, ALB, Auto Scaling group, EC2 worker, S3, IAM roles, ECR/ECS, Lambda, CloudWatch. |
| 2 | Eslam | VPC → subnets / route tables | Two Availability Zones, a public and a private subnet in each; public → Internet gateway, private → NAT gateway; S3 through a gateway endpoint. |
| 3 | Eslam | EC2 → Instances (worker + 2 web), then the worker's details | m7i-flex.large worker in a private subnet: AMI Ubuntu 24.04, key pair, 60 GB encrypted gp3, IAM role, no public IP, no SSH (Systems Manager). |
| 4 | Eslam | S3 → bucket **semcache-data-…** → raw/, processed/, results/ | Dataset downloaded and processed on EC2; Block Public Access on; versioning on. Open `results/<run>/env_finetune.json`: the instance id and type that trained the model. |
| 5 | Mazen | Demo page: ask "How can I learn Python quickly?" | Miss → Amazon Bedrock (Nova Lite), ~1 s; "served by" shows the EC2 instance and AZ. |
| 6 | Mazen | Ask "What is the fastest way to learn Python?" | Hit: similarity above τ*, no Bedrock call, tens of ms, money saved. |
| 7 | Mazen | Ask two unrelated questions, then set threshold 0.60 and ask a loosely related one | Unrelated → misses; a low threshold creates wrong hits — why τ* uses an error budget. Set it back. |
| 8 | Eslam | CloudWatch → Dashboards → **semcache-dashboard** | Requests, cache hits vs Bedrock calls, latency, money saved, Auto Scaling instances/CPU, alarms, latest requests from the logs. |
| 9 | Mazen | EC2 → Auto Scaling groups → **semcache-web-asg** → Activity; results page figure 10 | The load test pushed CPU above the 50 % target; the group added instances in both AZs. |
| 10 | Mazen | ECS → cluster **semcache-cluster**; Lambda → **semcache-idle-stopper** → Monitor/logs | Same gateway as a Docker image from ECR on Fargate (`http://<AlbUrl>:8080/`); the Lambda stops the idle worker. |
| 11 | Mazen | EKS → cluster **semcache-eks** → Resources → Workloads / Pods; open `http://<AlbUrl>:8081/healthz`; terminal: `bash infra/aws/eks.sh status` | Docker + Kubernetes: the same Docker image from ECR runs as a Kubernetes Deployment on Amazon EKS (2 nodes in both private subnets); `/healthz` shows provider *Amazon EKS*, the pod and the node; the HorizontalPodAutoscaler added pods under load (report Fig. 11). |

After the demo: `bash infra/aws/worker.sh web-off`, `bash infra/aws/worker.sh stop` and `bash infra/aws/eks.sh delete` (the EKS control plane costs $0.10/h).

## Questions you may be asked

- **Where does it run?** EC2 in eu-north-1: the worker for data, training and experiments; an Auto Scaling group behind an ALB for the gateway; a Fargate copy. Data in S3; LLM on Bedrock.
- **Why these instance types?** The worker (m7i-flex.large, 2 vCPU, 8 GiB) runs CPU-bound batch jobs; memory set the size (fine-tuning with the default 256-token length used over 7.5 GB and was killed, so it runs with 64 tokens at about 2.8 GB). A burstable t3 would run out of CPU credits in the 1.8-hour training, and a GPU instance is not available on the free plan and is not needed for a 22M-parameter model. The gateways (c7i-flex.large, 2 vCPU, 4 GiB) are compute-optimised: each request embeds one short prompt and searches a small FAISS index; capacity grows horizontally with the Auto Scaling group.
- **How are secrets handled?** No access keys: every instance/task/Lambda has an IAM role; the demo API key is in Secrets Manager.
- **Why private subnets?** Nothing except the ALB and the NAT gateway is reachable from the Internet; instances only make outbound calls via NAT; S3 traffic stays inside AWS via the gateway endpoint.
- **How do you know a cache hit is correct?** QQP duplicate labels joined into clusters; a hit is correct when the cached question is in the same cluster.
- **Why not threshold 0.70?** It returns many wrong answers (report Table "baselines vs proposed"); τ* is the lowest threshold with ≤ 2 % wrong answers on separate tune data.
- **Do you use Docker and Kubernetes?** Yes. One Dockerfile builds the gateway image on the EC2 worker; it is pushed to Amazon ECR and runs on ECS Fargate (port 8080) and on Kubernetes — an Amazon EKS cluster with a managed node group, a Deployment, a NodePort Service, a HorizontalPodAutoscaler (2–4 pods) and Pod Identity instead of keys (port 8081). Manifests: `infra/k8s/gateway.yaml`; cluster: `infra/aws/eks.yaml`.
- **Each instance has its own cache — is that a problem?** The ALB uses sticky sessions; a shared cache (ElastiCache) is listed as future work.
