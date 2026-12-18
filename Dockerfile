# Gateway image (bonus C1): built on the EC2 worker by jobs/build_image.sh and pushed to Amazon ECR.
# The same image runs on ECS Fargate (ALB :8080) and on Amazon EKS / Kubernetes (ALB :8081,
# infra/k8s/gateway.yaml). Credentials come from the ECS task role / EKS Pod Identity, the API key from
# AWS Secrets Manager, the serving configuration from S3.
FROM python:3.12-slim
ENV PIP_NO_CACHE_DIR=1 PYTHONUNBUFFERED=1 \
    SEMCACHE_HOME=/opt/semcache HF_HOME=/opt/semcache/.hf \
    PYTHONPATH=/opt/semcache/src:/opt/semcache SEMCACHE_SERVICE_LOGS=/tmp/semcache-logs
WORKDIR /opt/semcache
COPY requirements-serve.txt .
RUN pip install torch --index-url https://download.pytorch.org/whl/cpu \
 && pip install -r requirements-serve.txt
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2')"
COPY src ./src
COPY service ./service
COPY config ./config
RUN useradd --system --uid 10001 app && mkdir -p data /tmp/semcache-logs \
 && chown -R app /opt/semcache /tmp/semcache-logs
USER app
EXPOSE 8000
CMD ["uvicorn", "service.app:app", "--host", "0.0.0.0", "--port", "8000", "--app-dir", "/opt/semcache", "--no-access-log"]
