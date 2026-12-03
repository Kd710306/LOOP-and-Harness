"""Small synthetic harness, concurrency, and federation demonstration."""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from dataclasses import dataclass
from typing import Any


TIMEOUT = 1.5
TOOL_LATENCIES = {"order": 0.4, "inventory": 0.6, "carrier": 0.9}
REGION_LATENCIES = {"West": 0.5, "Central": 0.7, "East": 0.9}


def _trace(name: str, status: str, elapsed: float) -> None:
    print(f"trace: {name:<9} {status:<11} {elapsed:.3f}s")


def _tool_result(name: str) -> dict[str, str]:
    return {"tool": name, "status": "available"}


def run_sync(slow: str | None = None, emit_trace: bool = True) -> float:
    """Run all three tools sequentially and return elapsed seconds."""
    started = time.perf_counter()
    for name, latency in TOOL_LATENCIES.items():
        call_started = time.perf_counter()
        time.sleep(3.0 if name == slow else latency)
        if emit_trace:
            _trace(name, "available", time.perf_counter() - call_started)
    return time.perf_counter() - started


async def _async_tool(name: str, slow: str | None, emit_trace: bool) -> dict[str, str]:
    call_started = time.perf_counter()
    try:
        await asyncio.wait_for(
            asyncio.sleep(3.0 if name == slow else TOOL_LATENCIES[name]), TIMEOUT
        )
    except asyncio.TimeoutError:
        if emit_trace:
            _trace(name, "unavailable", time.perf_counter() - call_started)
        return {"tool": name, "status": "unavailable"}
    if emit_trace:
        _trace(name, "available", time.perf_counter() - call_started)
    return _tool_result(name)


async def run_async(slow: str | None = None, emit_trace: bool = True) -> dict[str, Any]:
    """Run all tools concurrently, returning available and unavailable results."""
    started = time.perf_counter()
    results = await asyncio.gather(
        *(_async_tool(name, slow, emit_trace) for name in TOOL_LATENCIES)
    )
    unavailable = [result["tool"] for result in results if result["status"] != "available"]
    return {
        "seconds": time.perf_counter() - started,
        "results": results,
        "unavailable": unavailable,
        "complete": not unavailable,
    }


@dataclass
class RegionNode:
    name: str
    orders: list[int]
    latency: float
    down: bool = False

    async def summarize(self) -> dict[str, Any]:
        if self.down:
            await asyncio.sleep(TIMEOUT + 0.1)
        else:
            await asyncio.sleep(self.latency)
        late = [days for days in self.orders if days > 0]
        return {
            "region": self.name,
            "late_count": len(late),
            "avg_days_late": (sum(late) / len(late)) if late else 0.0,
            "rows_shared": 0,
        }


def _regions(down: str | None = None) -> list[RegionNode]:
    return [
        RegionNode("West", [0, 2, 4, 0], REGION_LATENCIES["West"], down == "West"),
        RegionNode("Central", [1, 0, 3], REGION_LATENCIES["Central"], down == "Central"),
        RegionNode("East", [0, 5, 2, 0, 1], REGION_LATENCIES["East"], down == "East"),
    ]


async def _ask_region(node: RegionNode, emit_trace: bool) -> dict[str, Any] | None:
    started = time.perf_counter()
    try:
        summary = await asyncio.wait_for(node.summarize(), TIMEOUT)
    except asyncio.TimeoutError:
        if emit_trace:
            _trace(node.name, "missing", time.perf_counter() - started)
        return None
    if emit_trace:
        _trace(node.name, "available", time.perf_counter() - started)
    return summary


async def run_federated(
    down: str | None = None, emit_trace: bool = True
) -> dict[str, Any]:
    """Ask regions concurrently and merge summaries without sharing raw rows."""
    started = time.perf_counter()
    answers = await asyncio.gather(*(_ask_region(node, emit_trace) for node in _regions(down)))
    summaries = [answer for answer in answers if answer is not None]
    missing = [node.name for node, answer in zip(_regions(down), answers) if answer is None]
    return {
        "seconds": time.perf_counter() - started,
        "summaries": summaries,
        "missing": missing,
        "rows_moved": 0,
        "complete": not missing,
    }


def _print_table(flow: str, seconds: float, calls: int, rows: int, complete: bool) -> None:
    print("\nflow        seconds  calls  rows moved  complete")
    print(f"{flow:<11} {seconds:>7.3f}  {calls:>5}  {rows:>10}  {'yes' if complete else 'no'}")
    print(f"copy-everything raw rows moved: {sum(len(node.orders) for node in _regions())}")


def _run_named(flow: str, slow: str | None, down: str | None) -> dict[str, Any]:
    if flow == "sync":
        seconds = run_sync(slow)
        _print_table(flow, seconds, 3, 0, slow is None)
        return {"seconds": seconds, "complete": slow is None}
    if flow == "async":
        result = asyncio.run(run_async(slow))
        _print_table(flow, result["seconds"], 3, 0, result["complete"])
        return result
    result = asyncio.run(run_federated(down))
    _print_table(flow, result["seconds"], 3, result["rows_moved"], result["complete"])
    return result


def _check(slow: str | None = None, down: str | None = None) -> int:
    sync_seconds = run_sync(emit_trace=False)
    async_result = asyncio.run(run_async(emit_trace=False))
    checks = [
        ("async is at least 40% faster than sync", async_result["seconds"] <= sync_seconds * 0.6),
        ("federated moves 0 raw rows and is complete", (
            lambda result: result["rows_moved"] == 0 and result["complete"]
        )(asyncio.run(run_federated(emit_trace=False)))),
        ("slow tool is cut off and returns partial result", (
            lambda result: "inventory" in result["unavailable"] and not result["complete"]
        )(asyncio.run(run_async("inventory", emit_trace=False)))),
        ("down region is reported as missing", "East" in asyncio.run(run_federated("East", False))["missing"]),
    ]
    failures = 0
    for description, passed in checks:
        print(f"{'PASS' if passed else 'FAIL'}: {description}")
        failures += not passed
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("flow", choices=("sync", "async", "federated", "all", "check"))
    parser.add_argument("--slow", choices=tuple(TOOL_LATENCIES), help="make a tool take 3 seconds")
    parser.add_argument("--down", choices=tuple(REGION_LATENCIES), help="make a region unreachable")
    args = parser.parse_args(argv)
    if args.flow == "check":
        return _check(args.slow, args.down)
    flows = ("sync", "async", "federated") if args.flow == "all" else (args.flow,)
    for flow in flows:
        _run_named(flow, args.slow, args.down)
    return 0


if __name__ == "__main__":
    sys.exit(main())
