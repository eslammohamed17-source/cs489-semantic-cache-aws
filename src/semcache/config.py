"""Central configuration. Every value can be overridden with an environment variable
(on EC2 they come from /etc/semcache.env, written by the instance user data from the
CloudFormation stack outputs; on ECS Fargate they are set in the task definition)."""
import os
from pathlib import Path

ROOT = Path(os.environ.get("SEMCACHE_HOME", Path(__file__).resolve().parents[2]))
DATA_DIR = Path(os.environ.get("SEMCACHE_DATA", ROOT / "data"))
RESULTS_DIR = Path(os.environ.get("SEMCACHE_RESULTS", ROOT / "results"))
RUN_ID = os.environ.get("RUN_ID", "dev")

# Amazon S3: one private bucket with the prefixes raw/, processed/, results/ and deploy/.
# Credentials come from the IAM role of the EC2 instance profile (or the ECS task role);
# there are no access keys in code, config files or the repository.
AWS_REGION = os.environ.get("AWS_REGION", os.environ.get("AWS_DEFAULT_REGION", "us-east-1"))
S3_BUCKET = os.environ.get("S3_BUCKET", "")
CONTAINER_RAW = "raw"
CONTAINER_PROCESSED = "processed"
CONTAINER_RESULTS = "results"
CONTAINER_DEPLOY = "deploy"
SERVICE_CONFIG_KEY = "service.json"  # deploy/service.json: model + threshold the gateway serves

SEED = int(os.environ.get("SEED", "42"))

LOGS_DIR = Path(os.environ.get("SEMCACHE_LOGS", ROOT / "logs"))
FINETUNED_DIR = DATA_DIR / "models" / "minilm-qqp-ft"

# Embedding models compared in the experiments. "minilm_ft" is trained by jobs/finetune.py on EC2.
MODELS = {
    "minilm": "sentence-transformers/all-MiniLM-L6-v2",
    "mpnet": "sentence-transformers/all-mpnet-base-v2",
    "minilm_ft": str(FINETUNED_DIR),
}
MODEL_LABELS = {
    "minilm": "MiniLM-L6 (off-the-shelf)",
    "mpnet": "MPNet-base (off-the-shelf)",
    "minilm_ft": "MiniLM-L6 fine-tuned on EC2",
}
BASELINE_MODEL = "minilm"

# LLM backend used behind the cache
LLM_BACKEND = os.environ.get("LLM_BACKEND", "bedrock")  # bedrock | ollama
BEDROCK_MODEL_ID = os.environ.get("BEDROCK_MODEL_ID", "amazon.nova-lite-v1:0")
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen2.5:1.5b")
LLM_MAX_TOKENS = int(os.environ.get("LLM_MAX_TOKENS", "200"))

# Public endpoint of the gateway (Application Load Balancer) and CloudWatch settings
ALB_URL = os.environ.get("ALB_URL", "").rstrip("/")
FARGATE_URL = os.environ.get("FARGATE_URL", "").rstrip("/")
CW_NAMESPACE = os.environ.get("CW_NAMESPACE", "SemCache")
SERVICE_NAME = os.environ.get("SERVICE_NAME", "gateway")  # CloudWatch dimension
ASG_NAME = os.environ.get("ASG_NAME", "")

PRICES_FILE = Path(os.environ.get("PRICES_FILE", ROOT / "config" / "prices.json"))


def run_results_dir() -> Path:
    d = RESULTS_DIR / RUN_ID
    d.mkdir(parents=True, exist_ok=True)
    return d
