# Live demo guide — AWS (about 10 minutes, 4 presenters)

Everything in the demo runs on AWS (region eu-north-1, Stockholm). The laptop only opens web pages.

## 15 minutes before

1. Sign in to the AWS console and open **CloudShell** (region Europe (Stockholm)).
2. If the project folder is missing in CloudShell: upload the repository archive (Actions → Upload file) or
   `git clone <repository> semcache`, then `cd semcache`.
3. Bring the web tier back if it was scaled down, and get the API key:

   ```bash
   bash infra/aws/worker.sh web-on      # 2 gateway instances + 1 Fargate task (≈3 min)
   bash infra/aws/worker.sh apikey      # key for the demo page
   bash infra/aws/status.sh             # all targets "healthy"
   ```

4. Open the demo page `http://<AlbUrl>/` (stack output **AlbUrl**), paste the API key, press **Empty cache & reset counters**.

## Demo script

| Step | Who | What to show | What to say |
|---|---|---|---|
| 1 | Member 1 | CloudFormation → stack **semcache** → Resources | One template creates the whole system: VPC, subnets, NAT, ALB, Auto Scaling group, EC2 worker, S3, IAM roles, ECR/ECS, Lambda, CloudWatch. |
| 2 | Member 1 | VPC → subnets / route tables | Two Availability Zones, a public and a private subnet in each; public → Internet gateway, private → NAT gateway; S3 through a gateway endpoint. |
| 3 | Member 2 | EC2 → Instances (worker + 2 web), then the worker's details | m7i-flex.large worker in a private subnet: AMI Ubuntu 24.04, key pair, 60 GB encrypted gp3, IAM role, no public IP, no SSH (Systems Manager). |
| 4 | Member 2 | S3 → bucket **semcache-data-…** → raw/, processed/, results/ | Dataset downloaded and processed on EC2; Block Public Access on; versioning on. Open `results/<run>/env_finetune.json`: the instance id and type that trained the model. |
| 5 | Member 3 | Demo page: ask "How can I learn Python quickly?" | Miss → Amazon Bedrock (Nova Lite), ~1 s; "served by" shows the EC2 instance and AZ. |
| 6 | Member 3 | Ask "What is the fastest way to learn Python?" | Hit: similarity above τ*, no Bedrock call, tens of ms, money saved. |
| 7 | Member 3 | Ask two unrelated questions, then set threshold 0.60 and ask a loosely related one | Unrelated → misses; a low threshold creates wrong hits — why τ* uses an error budget. Set it back. |
| 8 | Member 4 | CloudWatch → Dashboards → **semcache-dashboard** | Requests, cache hits vs Bedrock calls, latency, money saved, Auto Scaling instances/CPU, alarms, latest requests from the logs. |
| 9 | Member 4 | EC2 → Auto Scaling groups → **semcache-web-asg** → Activity; results page figure 10 | The load test pushed CPU above the 50 % target; the group added instances in both AZs. |
| 10 | Member 4 | ECS → cluster **semcache-cluster**; Lambda → **semcache-idle-stopper** → Monitor/logs | Same gateway as a Docker image from ECR on Fargate (`http://<AlbUrl>:8080/`); the Lambda stops the idle worker. |

After the demo: `bash infra/aws/worker.sh web-off` and `bash infra/aws/worker.sh stop`.

## Questions you may be asked

- **Where does it run?** EC2 in eu-north-1: the worker for data, training and experiments; an Auto Scaling group behind an ALB for the gateway; a Fargate copy. Data in S3; LLM on Bedrock.
- **Why these instance types?** The account is on the AWS free plan: m7i-flex.large (2 vCPU, 8 GiB) is the largest allowed type and fits the training batch and the embedding matrices; c7i-flex.large is compute-optimised for per-request embedding. No GPU is needed for a 22M-parameter model.
- **How are secrets handled?** No access keys: every instance/task/Lambda has an IAM role; the demo API key is in Secrets Manager.
- **Why private subnets?** Nothing except the ALB and the NAT gateway is reachable from the Internet; instances only make outbound calls via NAT; S3 traffic stays inside AWS via the gateway endpoint.
- **How do you know a cache hit is correct?** QQP duplicate labels joined into clusters; a hit is correct when the cached question is in the same cluster.
- **Why not threshold 0.70?** It returns many wrong answers (report Table "baselines vs proposed"); τ* is the lowest threshold with ≤ 2 % wrong answers on separate tune data.
- **Each instance has its own cache — is that a problem?** The ALB uses sticky sessions; a shared cache (ElastiCache) is listed as future work.
