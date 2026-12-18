# Gateway image (bonus C1): built on the EC2 worker by jobs/build_image.sh, pushed to Amazon ECR and run
# on ECS Fargate behind the ALB. Same code as the EC2 Auto Scaling group; credentials come from the ECS
# task role, the API key from AWS Secrets Manager (injected by ECS), the config from S3.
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
