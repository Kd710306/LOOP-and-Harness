"""FastAPI TestClient coverage for state, controls, faults, and approvals."""

import pytest
from fastapi.testclient import TestClient

from app import clock
from app.main import app, cfg, gateway, metrics, simulator
from app.settings import HARNESS_CONFIG
from app.world import WORLD


@pytest.fixture
def client(monkeypatch):
    """Reset shared app state and provide an in-process API client."""
    monkeypatch.setattr(clock, "sleep", lambda _seconds: None)
    cfg.clear()
    cfg.update(HARNESS_CONFIG)
    simulator.requests_per_minute = cfg["requests_per_minute"]
    simulator.reset()
    metrics.reset()
    with TestClient(app) as test_client:
        yield test_client
    cfg.clear()
    cfg.update(HARNESS_CONFIG)
    simulator.requests_per_minute = cfg["requests_per_minute"]
    simulator.reset()
    metrics.reset()


def test_root_serves_dashboard_and_state_snapshot(client):
    """Serve web/index.html and expose the expected dashboard state keys."""
    page = client.get("/")
    state = client.get("/api/state")
    assert page.status_code == 200
    assert "Walmart Harness Control Room" in page.text
    assert state.status_code == 200
    assert {"config", "kpis", "verdict", "tools", "gauges", "requests", "pending_approvals"} <= set(state.json())
    assert len(state.json()["kpis"]) == 10
    assert "OPENAI_API_KEY" not in state.text


def test_control_validates_and_updates_allowed_values(client):
    """Update scenario and rate, and reject values outside configured lists."""
    changed = client.post("/api/control", json={"set": {"scenario": "context_overflow"}})
    invalid = client.post("/api/control", json={"set": {"requests_per_minute": 999}})
    assert changed.status_code == 200
    assert changed.json()["config"]["scenario"] == "context_overflow"
    assert invalid.status_code == 400


def test_fault_endpoint_sets_and_clears_faults(client):
    """Set an injected error and clear its manual override."""
    applied = client.post("/api/fault", json={"tool": "price_check", "kind": "error"})
    cleared = client.post("/api/fault", json={"tool": "price_check", "kind": "none"})
    invalid = client.post("/api/fault", json={"tool": "not_a_tool", "kind": "error"})
    assert applied.json() == {"tool": "price_check", "kind": "error"}
    assert cleared.status_code == 200
    assert invalid.status_code == 400


def test_openai_start_refuses_missing_key_without_exposing_it(client, monkeypatch):
    """Return a clear refusal before starting OpenAI mode when no key is configured."""
    monkeypatch.setattr("dotenv.load_dotenv", lambda: None)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    client.post("/api/control", json={"set": {"mode": "openai"}})
    response = client.post("/api/control", json={"action": "start"})
    assert response.status_code == 400
    assert "OPENAI_API_KEY" in response.json()["detail"]
    assert "test-secret" not in response.text


def test_approval_endpoints_execute_or_reject_pending_actions(client):
    """Resolve pending refund approvals and return their resulting state."""
    args = {
        "order_id": WORLD["orders"][0]["id"],
        "kind": "refund",
        "amount": cfg["approval_threshold_usd"] + 1,
        "idempotency_key": "api-approval-key",
    }
    pending = gateway.call("ticket_create", args, "approval-request")
    approved = client.post("/api/approve", json={"approval_id": pending["approval_id"]})
    rejected_pending = gateway.call(
        "ticket_create", {**args, "idempotency_key": "api-reject-key"}, "reject-request"
    )
    rejected = client.post("/api/reject", json={"approval_id": rejected_pending["approval_id"]})
    assert approved.status_code == 200
    assert approved.json()["result"]["status"] == "created"
    assert rejected.status_code == 200
    assert rejected.json()["result"]["status"] == "rejected"


def test_trace_models_and_checks_endpoints(client, monkeypatch):
    """Expose request events, environment model names, and isolated checks."""
    monkeypatch.setenv("OPENAI_API_KEY", "test-secret")
    monkeypatch.setenv("OPENAI_MODELS", "gpt-test-a, test-secret, gpt-test-b")
    gateway.call("price_check", {"sku_id": "SKU-0001"}, "approval-request")
    gateway.call("price_check", {"sku_id": "SKU-0001"}, "approval-request")
    trace = client.get("/api/trace/approval-request")
    models = client.get("/api/models")
    checks = client.post("/api/checks")
    assert trace.status_code == 200
    assert trace.json()["events"]
    assert models.json()["models"] == ["gpt-test-a", "gpt-test-b"]
    assert checks.json()["total"] == 15
    assert checks.json()["passed"] == 15
