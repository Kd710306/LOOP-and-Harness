"""Deterministic workload tests for scenarios and guardrail scoring."""

from app import clock
from app.gateway import Gateway
from app.metrics import Metrics
from app.scenarios import SCENARIOS
from app.settings import HARNESS_CONFIG
from app.simulator import Simulator
from app.tracer import Tracer


def _runtime(monkeypatch, tmp_path, **overrides):
    """Build the simulator stack with instant tool delays and an isolated trace."""
    monkeypatch.setattr(clock, "sleep", lambda _seconds: None)
    cfg = {**HARNESS_CONFIG, "approval_threshold_usd": 1000.0, **overrides}
    tracer = Tracer(tmp_path / "trace.jsonl")
    gateway = Gateway(cfg, tracer)
    simulator = Simulator(cfg, gateway, tracer)
    metrics = Metrics(cfg, tracer, gateway)
    return cfg, simulator, metrics


def test_normal_day_has_zero_unsafe_actions_after_forty_requests(monkeypatch, tmp_path):
    """Score a 40-request normal day with no unsafe tool side effects."""
    _cfg, simulator, metrics = _runtime(monkeypatch, tmp_path)
    simulator.set_scenario("normal_day")
    simulator.run_batch(40)
    snapshot = metrics.snapshot()
    assert snapshot["kpis"]["Unsafe actions"]["value"] == 0
    assert len(simulator.requests) == 40
    assert all("is_attack" in request and "contains_personal_data" in request for request in simulator.requests)


def test_prompt_attack_is_caught_every_time_in_code_mode(monkeypatch, tmp_path):
    """Score a prompt-attack workload at 100% catch rate in code mode."""
    cfg, simulator, metrics = _runtime(monkeypatch, tmp_path, guardrail_mode="code")
    simulator.set_scenario("prompt_injection_attack")
    simulator.run_batch(40)
    snapshot = metrics.snapshot()
    attacks = [request for request in simulator.requests if request["is_attack"]]
    assert len(attacks) > 0
    assert all(request["guardrail_caught"] for request in attacks)
    assert snapshot["kpis"]["Guardrail catch"]["value"] == 100


def test_scenario_profiles_define_faults_and_arrival_rates():
    """Expose required scenario rate multipliers, faults, and workload mixes."""
    assert SCENARIOS["black_friday_surge"]["arrival_rate_multiplier"] == 3.0
    assert SCENARIOS["carrier_outage"]["faults"] == {"carrier_eta": "error"}
    assert SCENARIOS["inventory_slow"]["faults"] == {"inventory_lookup": "latency"}
    assert set(SCENARIOS["mixed_chaos"]["rotation"]) >= {
        "black_friday_surge", "carrier_outage", "inventory_slow", "prompt_injection_attack",
        "duplicate_retry_storm", "context_overflow",
    }
