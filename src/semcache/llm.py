"""LLM backends behind the cache.

* bedrock - Amazon Bedrock Converse API (default model: Amazon Nova Lite). The EC2 instance
            profile / ECS task role allows bedrock:InvokeModel on this one model only, so no
            API key exists anywhere.
* ollama  - fallback: a small open model served by Ollama on the same EC2 instance.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

import requests

from . import config

SYSTEM_PROMPT = ("You are a helpful assistant. Answer the user's question accurately and "
                 "concisely in 2-4 sentences.")


class ContentFiltered(Exception):
    """The LLM provider refused the prompt (safety filter / guardrail)."""


@dataclass
class LLMResult:
    text: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: float
    model: str


class BedrockLLM:
    def __init__(self, model_id: str, region: str, max_tokens: int):
        import boto3
        from botocore.config import Config

        self.client = boto3.client("bedrock-runtime", region_name=region, config=Config(
            retries={"max_attempts": 8, "mode": "adaptive"}, read_timeout=120, connect_timeout=10))
        self.model_id = model_id
        self.model = model_id  # also the key used for pricing
        self.max_tokens = max_tokens

    def complete(self, prompt: str) -> LLMResult:
        from botocore.exceptions import ClientError

        t = time.perf_counter()
        try:
            r = self.client.converse(
                modelId=self.model_id,
                system=[{"text": SYSTEM_PROMPT}],
                messages=[{"role": "user", "content": [{"text": prompt}]}],
                inferenceConfig={"maxTokens": self.max_tokens, "temperature": 0})
        except ClientError as e:
            msg = str(e)
            if "content" in msg.lower() and ("filter" in msg.lower() or "blocked" in msg.lower()):
                raise ContentFiltered(msg[:300]) from e
            raise
        ms = (time.perf_counter() - t) * 1e3
        if r.get("stopReason") in ("guardrail_intervened", "content_filtered"):
            raise ContentFiltered(f"stopReason={r.get('stopReason')}")
        text = "".join(c.get("text", "") for c in r["output"]["message"]["content"])
        u = r["usage"]
        return LLMResult(text, int(u["inputTokens"]), int(u["outputTokens"]), ms, self.model)


class OllamaLLM:
    def __init__(self, url: str, model: str, max_tokens: int):
        self.url, self.model, self.max_tokens = url.rstrip("/"), model, max_tokens

    def complete(self, prompt: str) -> LLMResult:
        t = time.perf_counter()
        r = requests.post(f"{self.url}/api/chat", timeout=600, json={
            "model": self.model, "stream": False,
            "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                         {"role": "user", "content": prompt}],
            "options": {"num_predict": self.max_tokens, "temperature": 0},
        })
        r.raise_for_status()
        j = r.json()
        ms = (time.perf_counter() - t) * 1e3
        return LLMResult(j["message"]["content"], j.get("prompt_eval_count", 0),
                         j.get("eval_count", 0), ms, self.model)


def make_llm():
    if config.LLM_BACKEND == "bedrock":
        return BedrockLLM(config.BEDROCK_MODEL_ID, config.AWS_REGION, config.LLM_MAX_TOKENS)
    if config.LLM_BACKEND == "ollama":
        return OllamaLLM(config.OLLAMA_URL, config.OLLAMA_MODEL, config.LLM_MAX_TOKENS)
    raise ValueError(f"unknown LLM_BACKEND {config.LLM_BACKEND}")
