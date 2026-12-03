"""Configurable fault injection for synthetic tools."""

import random
from typing import Any

from app import clock
from app.settings import HARNESS_CONFIG


TOOL_NAMES = (
    "inventory_lookup",
    "order_status",
    "carrier_eta",
    "price_check",
    "policy_search",
    "ticket_create",
)
FAULT_KINDS = ("none", "latency", "error", "timeout", "bad_data")
faults = {tool: "none" for tool in TOOL_NAMES}
_rng = random.Random(17)


class ToolError(Exception):
    """Raised when a simulated tool fails."""


class ToolTimeoutError(ToolError):
    """Raised after a simulated tool exceeds its configured timeout."""


def set_fault(tool: str, kind: str) -> None:
    """Set one supported fault kind for a known tool."""
    if tool not in faults:
        raise ValueError(f"Unknown tool: {tool}")
    if kind not in FAULT_KINDS:
        raise ValueError(f"Unknown fault kind: {kind}")
    faults[tool] = kind


def clear_faults() -> None:
    """Reset all tools to their normal behavior."""
    for tool in faults:
        faults[tool] = "none"


def apply_fault(tool: str) -> dict[str, Any] | None:
    """Apply a configured fault or the normal simulated tool delay."""
    if tool not in faults:
        raise ValueError(f"Unknown tool: {tool}")
    kind = faults[tool]
    if kind == "error":
        raise ToolError(f"Injected error for {tool}")
    if kind == "timeout":
        clock.sleep(
            HARNESS_CONFIG["tool_timeout_s"] + HARNESS_CONFIG["timeout_overrun_s"]
        )
        raise ToolTimeoutError(f"Injected timeout for {tool}")
    if kind == "bad_data":
        return {"unexpected": "injected bad data"}

    normal_min, normal_max = HARNESS_CONFIG["normal_delay_s"]
    clock.sleep(_rng.uniform(normal_min, normal_max))
    if kind == "latency":
        latency_min, latency_max = HARNESS_CONFIG["latency_delay_s"]
        clock.sleep(_rng.uniform(latency_min, latency_max))
    return None
