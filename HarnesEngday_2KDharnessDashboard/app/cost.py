"""Synthetic model cost estimates from the configured per-token prices."""

from typing import Any

from app.settings import HARNESS_CONFIG


def calculate_cost(
    input_tokens: int,
    output_tokens: int,
    cfg: dict[str, Any] | None = None,
) -> float:
    """Compute a dollar estimate from configured prices per 1,000 tokens."""
    config = {**HARNESS_CONFIG, **(cfg or {})}
    input_cost = input_tokens / 1000 * config["price_in_per_1k"]
    output_cost = output_tokens / 1000 * config["price_out_per_1k"]
    return round(input_cost + output_cost, 8)
