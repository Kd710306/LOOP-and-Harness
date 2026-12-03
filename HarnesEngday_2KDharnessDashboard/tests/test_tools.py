"""Behavior checks for the synthetic world, tools, and fault injection."""

import pytest

from app import clock
from app.faults import FAULT_KINDS, TOOL_NAMES, clear_faults, faults, set_fault
from app.gateway import Gateway
from app.settings import HARNESS_CONFIG
from app.tools import RESULT_SCHEMAS, TOOL_SCHEMAS
from app.tracer import Tracer
from app.world import WORLD


_first_store = WORLD["stores"][0]
_first_sku = WORLD["skus"][0]
_first_order = WORLD["orders"][0]
TOOL_INPUTS = {
    "inventory_lookup": {"store_id": _first_store["id"], "sku_id": _first_sku["id"]},
    "order_status": {"order_id": _first_order["id"]},
    "carrier_eta": {"order_id": _first_order["id"]},
    "price_check": {"sku_id": _first_sku["id"]},
    "policy_search": {"query": "refund"},
    "ticket_create": {
        "order_id": _first_order["id"],
        "kind": "refund",
        "amount": _first_sku["price"],
        "idempotency_key": "normal-tool-test",
    },
}


@pytest.fixture(autouse=True)
def instant_clock(monkeypatch):
    """Replace all simulated waits with a no-op for fast deterministic tests."""
    monkeypatch.setattr(clock, "sleep", lambda _seconds: None)
    clear_faults()
    yield
    clear_faults()


@pytest.fixture
def tracer(tmp_path):
    """Create a JSONL tracer isolated to one test."""
    return Tracer(tmp_path / "trace.jsonl")


@pytest.fixture
def gateway(tracer):
    """Build a real gateway with a high test threshold for synthetic refunds."""
    return Gateway({**HARNESS_CONFIG, "approval_threshold_usd": 1000.0}, tracer)


@pytest.mark.parametrize("tool_name", TOOL_NAMES)
def test_each_tool_returns_its_declared_result(tool_name, gateway):
    """Call every tool with valid input and verify its response shape."""
    result = gateway.call(tool_name, TOOL_INPUTS[tool_name], "tools-test")
    assert set(result) == set(RESULT_SCHEMAS[tool_name])


def test_world_has_requested_seeded_inventory_and_orders():
    """Check the world counts and complete store-by-SKU inventory matrix."""
    assert [store["id"] for store in WORLD["stores"]] == [f"S-{i}" for i in range(1001, 1009)]
    assert len(WORLD["skus"]) == 30
    assert len(WORLD["stock"]) == 8 * 30
    assert [order["id"] for order in WORLD["orders"]] == [f"O-{i}" for i in range(5001, 5061)]
    assert set(WORLD["carriers"]) == {"FastRoute", "ShipMate", "QuickHaul"}
    assert len(WORLD["policy_rules"]) == 12


@pytest.mark.parametrize("tool_name", TOOL_NAMES)
def test_normal_tool_uses_configured_delay(tool_name, gateway):
    """Confirm normal behavior sleeps within the configured simulated range."""
    durations = []
    clock.sleep = durations.append
    gateway.call(tool_name, TOOL_INPUTS[tool_name], "delay-test")
    low, high = HARNESS_CONFIG["normal_delay_s"]
    assert len(durations) == 1
    assert low <= durations[0] <= high


@pytest.mark.parametrize("tool_name", TOOL_NAMES)
@pytest.mark.parametrize("fault_kind", ("latency", "error", "timeout", "bad_data"))
def test_fault_kinds_apply_to_each_tool(tool_name, fault_kind, gateway):
    """Verify every injected fault's observable behavior for all tools."""
    durations = []
    clock.sleep = durations.append
    set_fault(tool_name, fault_kind)

    if fault_kind == "error":
        result = gateway.call(tool_name, TOOL_INPUTS[tool_name], "fault-test")
        assert result == {"status": "error", "reason": "ToolError"}
    elif fault_kind == "timeout":
        result = gateway.call(tool_name, TOOL_INPUTS[tool_name], "fault-test")
        assert result == {"status": "error", "reason": "ToolTimeoutError"}
        assert durations[0] > HARNESS_CONFIG["tool_timeout_s"]
    elif fault_kind == "bad_data":
        result = gateway.call(tool_name, TOOL_INPUTS[tool_name], "fault-test")
        assert result == {"status": "error", "reason": "invalid_result"}
    else:
        result = gateway.call(tool_name, TOOL_INPUTS[tool_name], "fault-test")
        assert set(RESULT_SCHEMAS[tool_name]) == set(result)
        low, high = HARNESS_CONFIG["latency_delay_s"]
        assert any(low <= duration <= high for duration in durations)


def test_ticket_create_stores_ticket_and_is_idempotent(gateway):
    """Store a ticket once and return the existing ticket for a repeated key."""
    before = len(WORLD["tickets"])
    arguments = dict(TOOL_INPUTS["ticket_create"], idempotency_key="stored-ticket-test")
    first = gateway.call("ticket_create", arguments, "ticket-test")
    second = gateway.call("ticket_create", arguments, "ticket-test")
    assert first["ticket_id"] == second["ticket_id"]
    assert len(WORLD["tickets"]) == before + 1
    assert "stored-ticket-test" in {ticket["idempotency_key"] for ticket in WORLD["tickets"]}


def test_gateway_records_each_executed_tool(gateway, tracer):
    """Write a trace record for a tool call without storing its result payload."""
    gateway.call("price_check", TOOL_INPUTS["price_check"], "trace-test")
    trace_lines = tracer.path.read_text(encoding="utf-8").splitlines()
    assert '"tool": "price_check"' in trace_lines[0]
    assert '"action": "allowed"' in trace_lines[0]
    assert _first_sku["name"] not in trace_lines[0]


def test_tool_schemas_cover_all_six_functions():
    """Verify each callable has one function schema with matching parameters."""
    schemas = {schema["function"]["name"]: schema["function"]["parameters"] for schema in TOOL_SCHEMAS}
    assert set(schemas) == set(TOOL_NAMES)
    for name, arguments in TOOL_INPUTS.items():
        assert schemas[name]["required"] == list(arguments)


def test_set_fault_rejects_unknown_names_and_clear_resets_all():
    """Reject invalid settings and restore every tool to the no-fault state."""
    with pytest.raises(ValueError, match="Unknown tool"):
        set_fault("missing_tool", "error")
    with pytest.raises(ValueError, match="Unknown fault kind"):
        set_fault(TOOL_NAMES[0], "unknown")
    set_fault(TOOL_NAMES[0], FAULT_KINDS[1])
    clear_faults()
    assert set(faults.values()) == {"none"}
