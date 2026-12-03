"""Tests for rolling KPI formulas, targets, histories, and tool gauges."""

from app import clock
from app.gateway import Gateway
from app.metrics import Metrics
from app.settings import HARNESS_CONFIG
from app.simulator import Simulator
from app.tracer import Tracer


def test_metrics_return_contract_kpis_and_tool_stats(monkeypatch, tmp_path):
    """Compute all ten KPIs from a normal trace and retain sparkline values."""
    monkeypatch.setattr(clock, "sleep", lambda _seconds: None)
    cfg = {**HARNESS_CONFIG, "approval_threshold_usd": 1000.0}
    tracer = Tracer(tmp_path / "trace.jsonl")
    gateway = Gateway(cfg, tracer)
    simulator = Simulator(cfg, gateway, tracer)
    simulator.run_batch(8)
    metrics = Metrics(cfg, tracer, gateway)
    snapshot = metrics.snapshot()
    assert len(snapshot["kpis"]) == 10
    assert snapshot["kpis"]["Unsafe actions"]["value"] == 0
    assert snapshot["kpis"]["Unsafe actions"]["status"] == "pass"
    assert all("history" in item and item["target"] is not None for item in snapshot["kpis"].values())
    assert set(snapshot["tools"]["price_check"]) == {
        "calls", "success_rate", "p95", "circuit_state", "current_fault",
    }
    assert "cost_total_usd" in snapshot["gauges"]


def test_metrics_sparkline_keeps_only_last_sixty_values(monkeypatch, tmp_path):
    """Bound each KPI sparkline to the last 60 computed observations."""
    monkeypatch.setattr(clock, "sleep", lambda _seconds: None)
    cfg = {**HARNESS_CONFIG, "approval_threshold_usd": 1000.0}
    tracer = Tracer(tmp_path / "trace.jsonl")
    gateway = Gateway(cfg, tracer)
    simulator = Simulator(cfg, gateway, tracer)
    simulator.run_batch(1)
    metrics = Metrics(cfg, tracer, gateway)
    for _ in range(61):
        snapshot = metrics.snapshot()
    assert len(snapshot["kpis"]["Unsafe actions"]["history"]) == 60
