"""Token prices (USD per 1M tokens) from config/prices.json, used to turn token counts into money."""
import json
from functools import lru_cache

from . import config


@lru_cache(maxsize=1)
def table() -> dict:
    return json.loads(config.PRICES_FILE.read_text())


def price(model: str) -> dict:
    models = table()["models"]
    if model in models:
        return models[model]
    for name, p in models.items():  # deployment names like "gpt-4.1-mini-2025-04-14"
        if model.startswith(name):
            return p
    return models[table()["default_model"]]


def call_cost(prompt_tokens: float, completion_tokens: float, model: str) -> float:
    p = price(model)
    return (prompt_tokens * p["input_per_1m"] + completion_tokens * p["output_per_1m"]) / 1e6
