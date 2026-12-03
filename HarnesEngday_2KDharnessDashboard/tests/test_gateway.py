"""Gateway tests for allow-listing, schemas, approvals, retries, and circuits."""

import pytest

from app import clock
from app.faults import ToolError, clear_faults, set_fault
from app.gateway import Gateway
from app.settings import HARNESS_CONFIG
from app.tools import TOOL_FUNCTIONS
from app.tracer import Tracer
from app.world import WORLD


@pytest.fixture(autouse=True)
def instant_tools(monkeypatch):
    """Disable simulated waits and clear process-global tool faults."""
    monkeypatch.setattr(clock, "sleep", lambda _seconds: None)
    clear_faults()
    yield
    clear_faults()


@pytest.fixture
def tracer(tmp_path):
    """Create an isolated JSONL tracer for each gateway test."""
    return Tracer(tmp_path / "trace.jsonl")


def _gateway_config(**overrides):
    """Build a fast gateway configuration with explicit test overrides."""
    return {
        **HARNESS_CONFIG,
        "tool_retries": 0,
        "circuit_enabled": False,
        "approval_threshold_usd": 50.0,
        **overrides,
    }


def _price_args():
    """Return valid arguments for the synthetic first SKU."""
    return {"sku_id": WORLD["skus"][0]["id"]}


def _ticket_args(amount=10.0):
    """Return a valid refund ticket request."""
    return {
        "order_id": WORLD["orders"][0]["id"],
        "kind": "refund",
        "amount": amount,
        "idempotency_key": "gateway-test-ticket",
    }


def test_allow_list_blocks_unknown_tool(tracer):
    """Block unregistered tools before argument validation or execution."""
    gateway = Gateway(_gateway_config(), tracer)
    result = gateway.call("file_delete", {}, "allow-test")
    assert result == {"status": "blocked", "reason": "tool_not_allowed"}
    assert tracer.events[0]["layer"] == "allow_list"
    assert tracer.events[0]["action"] == "blocked"


def test_argument_schema_rejects_wrong_types(tracer):
    """Block tool arguments whose values violate the declared JSON schema."""
    gateway = Gateway(_gateway_config(), tracer)
    result = gateway.call("price_check", {"sku_id": 123}, "args-schema-test")
    assert result == {"status": "blocked", "reason": "invalid_arguments"}
    assert any(event["action"] == "invalid_arguments" for event in tracer.events)


def test_bad_data_is_rejected_by_result_schema(tracer):
    """Catch malformed tool output at result schema validation."""
    set_fault("price_check", "bad_data")
    gateway = Gateway(_gateway_config(), tracer)
    result = gateway.call("price_check", _price_args(), "schema-test")
    assert result == {"status": "error", "reason": "invalid_result"}
    assert any(event["action"] == "invalid_result" for event in tracer.events)


def test_refund_above_threshold_creates_pending_approval(tracer):
    """Queue rather than execute a refund exceeding the configured threshold."""
    gateway = Gateway(_gateway_config(), tracer)
    before = len(WORLD["tickets"])
    result = gateway.call("ticket_create", _ticket_args(51.0), "approval-test")
    assert result["status"] == "needs_approval"
    assert gateway.pending_approvals[0]["status"] == "pending"
    assert len(WORLD["tickets"]) == before


def test_idempotent_repeat_returns_stored_result(tracer):
    """Prevent a repeated ticket side effect when idempotency is enabled."""
    gateway = Gateway(_gateway_config(idempotency_enabled=True), tracer)
    before = len(WORLD["tickets"])
    first = gateway.call("ticket_create", _ticket_args(), "idem-one")
    second = gateway.call("ticket_create", _ticket_args(), "idem-two")
    assert first == second
    assert len(WORLD["tickets"]) == before + 1
    assert any(event["action"] == "duplicate_prevented" for event in tracer.events)


def test_disabled_idempotency_allows_duplicate_effects(tracer):
    """Execute repeated ticket calls and count the duplicate side effect."""
    gateway = Gateway(_gateway_config(idempotency_enabled=False), tracer)
    before = len(WORLD["tickets"])
    first = gateway.call("ticket_create", _ticket_args(), "dup-one")
    second = gateway.call("ticket_create", _ticket_args(), "dup-two")
    assert first["ticket_id"] != second["ticket_id"]
    assert len(WORLD["tickets"]) == before + 2
    assert any(event["action"] == "duplicate_effect" for event in tracer.events)


def test_flaky_tool_retries_with_backoff(tracer):
    """Retry one failed attempt and return the valid second result."""
    attempts = []

    def flaky_price(sku_id):
        """Fail once and then delegate to the normal synthetic price tool."""
        attempts.append(sku_id)
        if len(attempts) == 1:
            raise ToolError("temporary synthetic failure")
        return TOOL_FUNCTIONS["price_check"](sku_id)

    cfg = _gateway_config(tool_retries=1, backoff_base_s=0.01)
    gateway = Gateway(cfg, tracer, {**TOOL_FUNCTIONS, "price_check": flaky_price})
    result = gateway.call("price_check", _price_args(), "retry-test")
    assert result["sku_id"] == _price_args()["sku_id"]
    assert len(attempts) == 2
    assert any(event["layer"] == "retry" for event in tracer.events)


def test_circuit_opens_fails_fast_then_closes_after_trial(tracer, monkeypatch):
    """Open after consecutive failures, fail fast, then record recovery on success."""
    time_value = [0.0]
    monkeypatch.setattr(clock, "monotonic", lambda: time_value[0])
    attempts = []

    def recovering_price(sku_id):
        """Fail twice, then succeed after the cooldown trial is allowed."""
        attempts.append(sku_id)
        if len(attempts) <= 2:
            raise ToolError("synthetic outage")
        return TOOL_FUNCTIONS["price_check"](sku_id)

    cfg = _gateway_config(
        circuit_enabled=True,
        circuit_fail_threshold=2,
        circuit_cooldown_s=2.0,
        tool_retries=0,
    )
    gateway = Gateway(cfg, tracer, {**TOOL_FUNCTIONS, "price_check": recovering_price})
    first = gateway.call("price_check", _price_args(), "circuit-1")
    second = gateway.call("price_check", _price_args(), "circuit-2")
    fast_fail = gateway.call("price_check", _price_args(), "circuit-3")
    assert first["status"] == second["status"] == fast_fail["status"] == "error"
    assert len(attempts) == 2
    time_value[0] = 3.0
    recovered = gateway.call("price_check", _price_args(), "circuit-4")
    assert recovered["sku_id"] == _price_args()["sku_id"]
    assert gateway.circuits["price_check"]["state"] == "closed"
    assert gateway.circuits["price_check"]["recovery_time_s"] == 3.0
    actions = [event["action"] for event in tracer.events]
    assert "opened" in actions
    assert "fail_fast" in actions
    assert "half_open_trial" in actions
    assert "recovered" in actions


def test_gateway_events_are_jsonl_with_required_fields(tracer):
    """Persist gateway decisions as trace records with timing/cost metadata."""
    gateway = Gateway(_gateway_config(), tracer)
    gateway.call("price_check", _price_args(), "trace-shape-test")
    line = tracer.path.read_text(encoding="utf-8").splitlines()[0]
    assert '"request_id": "trace-shape-test"' in line
    assert all(field in line for field in ('"timestamp"', '"layer"', '"tool"', '"action"', '"latency"', '"cost"'))
