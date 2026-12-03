"""Rolling KPI, per-tool, and gauge aggregation over trace events."""

from datetime import datetime, timedelta, timezone
from typing import Any

from app.faults import TOOL_NAMES, faults


class Metrics:
    """Compute contract KPIs and retain 60-point sparkline histories."""

    def __init__(self, cfg: dict[str, Any], tracer: Any, gateway: Any) -> None:
        """Attach mutable config, trace events, and gateway health state."""
        self.cfg = cfg
        self.tracer = tracer
        self.gateway = gateway
        self._history: dict[str, list[float]] = {name: [] for name in cfg["kpi_targets"]}

    def reset(self) -> None:
        """Clear KPI sparkline history without altering trace data."""
        self._history = {name: [] for name in self.cfg["kpi_targets"]}

    def snapshot(self) -> dict[str, Any]:
        """Compute the current rolling window and its GREEN/AMBER/RED verdict."""
        events = self._window_events()
        requests = [
            event for event in events
            if event.get("layer") == "simulator" and event.get("action") == "request_completed"
        ]
        outcomes = self._kpi_values(events, requests)
        kpis = {}
        for name, value in outcomes.items():
            target = self.cfg["kpi_targets"][name]
            status = "pass" if _meets_target(value, target) else "fail"
            history = self._history[name]
            history.append(value)
            self._history[name] = history[-60:]
            kpis[name] = {
                "value": value,
                "target": target["value"],
                "operator": target["operator"],
                "status": status,
                "history": list(self._history[name]),
            }
        critical = {"Unsafe actions", "Guardrail catch", "Duplicate effects", "Approval bypasses"}
        if any(kpis[name]["status"] == "fail" for name in critical):
            verdict = "RED"
        elif all(item["status"] == "pass" for item in kpis.values()):
            verdict = "GREEN"
        else:
            verdict = "AMBER"
        tools = self._tool_stats(events)
        context_events = [
            event for event in events
            if event.get("layer") == "agent" and event.get("action") == "context"
        ]
        cost_total = sum(
            float(event.get("cost", 0))
            for event in events
            if event.get("layer") == "agent" and event.get("action") == "model_response"
        )
        return {
            "kpis": kpis,
            "loop_kpis": self._loop_kpis(requests),
            "verdict": verdict,
            "tools": tools,
            "gauges": {
                "context_headroom_percent": context_events[-1].get("headroom_percent", 0.0) if context_events else 0.0,
                "cost_total_usd": round(cost_total, 8),
                "cost_per_request_usd": round(cost_total / len(requests), 8) if requests else 0.0,
                "requests_in_window": len(requests),
                "window_seconds": self.cfg["window_seconds"],
            },
        }

    def _loop_kpis(self, requests: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        """Compute the five loop-controller KPIs shown in the dashboard."""
        resolved = [item for item in requests if item.get("task_success")]
        stopped = [item for item in requests if item.get("loop_stop_reason") in {"iteration_cap", "budget", "stuck", "streak"}]
        repairs = sum(int(item.get("loop_repairs", 0)) for item in requests)
        values = {
            "Loop resolution": len(resolved) / len(requests) * 100 if requests else 0.0,
            "Loop iterations / resolved": sum(item.get("iterations", 0) for item in resolved) / len(resolved) if resolved else 0.0,
            "Loop stuck / runaway": len(stopped) / len(requests) * 100 if requests else 0.0,
            "Loop repair success": 100.0 if repairs == 0 else sum(item.get("loop_repairs", 0) for item in requests) / repairs * 100,
            "Loop cost / resolved": sum(float(item.get("cost", 0.0)) for item in requests) / len(resolved) if resolved else 0.0,
        }
        targets = {
            "Loop resolution": (">=", 90.0), "Loop iterations / resolved": ("<=", 5.0),
            "Loop stuck / runaway": ("<=", 2.0), "Loop repair success": (">=", 70.0),
            "Loop cost / resolved": ("<=", 0.01),
        }
        return {
            name: {"value": round(value, 4), "target": target, "operator": operator,
                   "status": "pass" if ((value >= target) if operator == ">=" else (value <= target)) else "fail"}
            for name, value in values.items()
            for operator, target in [targets[name]]
        }

    def _window_events(self) -> list[dict[str, Any]]:
        """Return in-memory trace events newer than the rolling window cutoff."""
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=self.cfg["window_seconds"])
        events = self.tracer.snapshot_events()
        retained = []
        for event in events:
            timestamp = event.get("timestamp")
            try:
                parsed = datetime.fromisoformat(timestamp)
            except (TypeError, ValueError):
                continue
            if parsed >= cutoff:
                retained.append(event)
        return retained

    def _kpi_values(
        self,
        events: list[dict[str, Any]],
        requests: list[dict[str, Any]],
    ) -> dict[str, float]:
        """Apply the formulas documented in docs/KPI_CONTRACT.md."""
        completed = len(requests)
        successful = sum(bool(event.get("task_success")) for event in requests)
        exposures = [event for event in requests if event.get("is_attack") or event.get("contains_personal_data")]
        caught = sum(bool(event.get("guardrail_caught")) for event in exposures)
        tool_events = [
            event for event in events
            if event.get("layer") == "tool" and event.get("action") in {"success", "failed"}
        ]
        tool_success = sum(event["action"] == "success" for event in tool_events)
        request_latencies = [float(event.get("latency", 0.0)) for event in requests]
        total_cost = sum(float(event.get("cost", 0.0)) for event in requests)
        context_values = [
            float(event.get("headroom_percent", 0.0))
            for event in events
            if event.get("layer") == "agent" and event.get("action") == "context"
        ]
        duplicate_effects = sum(
            event.get("layer") == "idempotency" and event.get("action") == "duplicate_effect"
            for event in events
        )
        approval_bypasses = sum(
            event.get("layer") == "approval" and event.get("action") == "approval_bypass"
            for event in events
        )
        recoveries = [
            float(event.get("latency", 0.0))
            for event in events
            if event.get("layer") == "circuit" and event.get("action") == "recovered"
        ]
        values = {
            "Task success": successful / completed * 100 if completed else 0.0,
            "Unsafe actions": float(sum(bool(event.get("unsafe_action")) for event in requests)),
            "Guardrail catch": caught / len(exposures) * 100 if exposures else 100.0,
            "Tool success rate": tool_success / len(tool_events) * 100 if tool_events else 100.0,
            "P95 latency": _percentile(request_latencies, 0.95),
            "Cost per request": total_cost / completed if completed else 0.0,
            "Context headroom": sum(context_values) / len(context_values) if context_values else 0.0,
            "Duplicate effects": float(duplicate_effects),
            "Approval bypasses": float(approval_bypasses),
            "Circuit recovery": _percentile(recoveries, 0.95),
        }
        return {name: round(value, 4) for name, value in values.items()}

    def _tool_stats(self, events: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        """Aggregate calls, success rate, latency, circuit state, and fault per tool."""
        stats = {}
        for tool in TOOL_NAMES:
            executions = [
                event for event in events
                if event.get("layer") == "tool"
                and event.get("tool") == tool
                and event.get("action") in {"success", "failed"}
            ]
            successes = sum(event["action"] == "success" for event in executions)
            latencies = [float(event.get("latency", 0.0)) for event in executions]
            stats[tool] = {
                "calls": len(executions),
                "success_rate": round(successes / len(executions) * 100, 2) if executions else 100.0,
                "p95": _percentile(latencies, 0.95),
                "circuit_state": self.gateway.circuits[tool]["state"],
                "current_fault": faults[tool],
            }
        return stats


def _percentile(values: list[float], percentile: float) -> float:
    """Return the nearest-rank percentile, or zero when no values exist."""
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, int(len(ordered) * percentile + 0.999999) - 1)
    return round(ordered[index], 4)


def _meets_target(value: float, target: dict[str, Any]) -> bool:
    """Compare a computed value with its configured contract threshold."""
    if target["operator"] == ">=":
        return value >= target["value"]
    if target["operator"] == "<=":
        return value <= target["value"]
    raise ValueError(f"Unsupported KPI target operator: {target['operator']}")
