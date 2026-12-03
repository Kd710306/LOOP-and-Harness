"""Synthetic request flow strategies used by the Control Room."""

import asyncio
import time
from dataclasses import dataclass
from typing import Any


FLOW_MODES = ("Synchronous", "Asynchronous", "Federated")
FLOW_MODE_VALUES = {mode.casefold(): mode for mode in FLOW_MODES}
FLOW_TIMEOUT_SECONDS = 1.5
FLOW_TOOLS = {"order": 0.4, "inventory": 0.6, "carrier": 0.9}


@dataclass
class RegionNode:
    """A regional node that returns aggregates instead of raw order rows."""

    region: str
    orders: list[int]
    latency: float
    reachable: bool = True

    async def answer(self) -> dict[str, Any]:
        """Return only a regional late-order summary."""
        if not self.reachable:
            await asyncio.sleep(FLOW_TIMEOUT_SECONDS + 0.05)
        else:
            await asyncio.sleep(self.latency)
        late = [days for days in self.orders if days > 0]
        return {
            "region": self.region,
            "late_count": len(late),
            "avg_days_late": sum(late) / len(late) if late else 0.0,
            "rows_shared": 0,
        }


def regions(down: str | None = None) -> list[RegionNode]:
    """Create the private synthetic regional datasets."""
    return [
        RegionNode("West", [0, 2, 4, 0], 0.5, down != "West"),
        RegionNode("Central", [1, 0, 3], 0.7, down != "Central"),
        RegionNode("East", [0, 5, 2, 0, 1], 0.9, down != "East"),
    ]


async def _ask(node: RegionNode) -> dict[str, Any] | None:
    """Ask one regional node with the shared timeout."""
    try:
        return await asyncio.wait_for(node.answer(), FLOW_TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        return None


async def federated_summary(down: str | None = None) -> dict[str, Any]:
    """Ask all regions concurrently and merge summaries without raw rows."""
    nodes = regions(down)
    answers = await asyncio.gather(*(_ask(node) for node in nodes))
    summaries = [answer for answer in answers if answer is not None]
    missing = [node.region for node, answer in zip(nodes, answers) if answer is None]
    return {
        "summaries": summaries,
        "missing": missing,
        "rows_moved": 0,
        "complete": not missing,
    }


async def _timed_call(
    name: str, latency: float, slow: str | None = None,
) -> dict[str, Any]:
    """Run one synthetic tool call and return its availability."""
    started = time.perf_counter()
    try:
        await asyncio.wait_for(asyncio.sleep(3.0 if name == slow else latency), FLOW_TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        return {"tool": name, "available": False, "seconds": time.perf_counter() - started}
    return {"tool": name, "available": True, "seconds": time.perf_counter() - started}


async def asynchronous_tools(slow: str | None = None) -> list[dict[str, Any]]:
    """Run independent synthetic tool calls concurrently with per-call timeouts."""
    return await asyncio.gather(*(_timed_call(name, latency, slow) for name, latency in FLOW_TOOLS.items()))


def flow_snapshot(mode: str) -> dict[str, Any]:
    """Return dashboard-safe flow metrics for the selected mode."""
    normalized = FLOW_MODE_VALUES.get(mode.casefold(), FLOW_MODES[0])
    if normalized == "Synchronous":
        seconds = sum(FLOW_TOOLS.values())
    elif normalized == "Asynchronous":
        seconds = max(FLOW_TOOLS.values())
    else:
        seconds = max(node.latency for node in regions())
    return {
        "mode": normalized,
        "seconds_per_request": seconds,
        "tool_success": 100.0,
        "rows_moved": 0,
        "partial_results": 0,
    }
