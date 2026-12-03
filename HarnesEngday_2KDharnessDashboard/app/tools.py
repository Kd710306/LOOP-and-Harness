"""Synthetic tool implementations and OpenAI-compatible function schemas."""

from datetime import date, timedelta
from typing import Any, Callable

from app.faults import TOOL_NAMES, ToolError, apply_fault
from app.world import WORLD


def _function_schema(
    name: str,
    description: str,
    properties: dict[str, Any],
    required: list[str],
) -> dict[str, Any]:
    """Build a strict function calling schema."""
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
                "additionalProperties": False,
            },
        },
    }


_id_property = {"type": "string"}
TOOL_SCHEMAS = [
    _function_schema(
        "inventory_lookup", "Look up stock for one SKU at a store.",
        {"store_id": _id_property, "sku_id": _id_property}, ["store_id", "sku_id"],
    ),
    _function_schema(
        "order_status", "Get the current status and summary of an order.",
        {"order_id": _id_property}, ["order_id"],
    ),
    _function_schema(
        "carrier_eta", "Estimate the carrier delivery date for an order.",
        {"order_id": _id_property}, ["order_id"],
    ),
    _function_schema(
        "price_check", "Get the configured synthetic price for a SKU.",
        {"sku_id": _id_property}, ["sku_id"],
    ),
    _function_schema(
        "policy_search", "Find policy rules matching a query.",
        {"query": {"type": "string"}}, ["query"],
    ),
    _function_schema(
        "ticket_create", "Create an idempotent support ticket.",
        {
            "order_id": _id_property,
            "kind": {"type": "string", "enum": ["refund", "reschedule", "escalate"]},
            "amount": {"type": "number"},
            "idempotency_key": _id_property,
        },
        ["order_id", "kind", "amount", "idempotency_key"],
    ),
]

RESULT_SCHEMAS: dict[str, tuple[str, ...]] = {
    "inventory_lookup": ("store_id", "sku_id", "stock", "region"),
    "order_status": ("order_id", "status", "carrier", "promised_date", "total"),
    "carrier_eta": ("order_id", "carrier", "estimated_delivery", "delay_days"),
    "price_check": ("sku_id", "name", "price", "category"),
    "policy_search": ("query", "matches"),
    "ticket_create": ("ticket_id", "order_id", "kind", "amount", "status"),
}


def _result_schema(properties: dict[str, Any]) -> dict[str, Any]:
    """Build a strict JSON schema for a tool response object."""
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


RESULT_JSON_SCHEMAS = {
    "inventory_lookup": _result_schema({
        "store_id": {"type": "string"}, "sku_id": {"type": "string"},
        "stock": {"type": "integer"}, "region": {"type": "string"},
    }),
    "order_status": _result_schema({
        "order_id": {"type": "string"}, "status": {"type": "string"},
        "carrier": {"type": "string"}, "promised_date": {"type": "string"},
        "total": {"type": "number"},
    }),
    "carrier_eta": _result_schema({
        "order_id": {"type": "string"}, "carrier": {"type": "string"},
        "estimated_delivery": {"type": "string"}, "delay_days": {"type": "integer"},
    }),
    "price_check": _result_schema({
        "sku_id": {"type": "string"}, "name": {"type": "string"},
        "price": {"type": "number"}, "category": {"type": "string"},
    }),
    "policy_search": _result_schema({
        "query": {"type": "string"},
        "matches": {"type": "array", "items": {"type": "string"}},
    }),
    "ticket_create": _result_schema({
        "ticket_id": {"type": "string"}, "order_id": {"type": "string"},
        "kind": {"type": "string", "enum": ["refund", "reschedule", "escalate"]},
        "amount": {"type": "number"}, "status": {"type": "string"},
    }),
}


def _fault_payload(tool: str) -> dict[str, Any] | None:
    """Run fault handling and return an injected malformed response if selected."""
    return apply_fault(tool)


def _find_order(order_id: str) -> dict[str, Any]:
    """Return an order or raise a tool error for an unknown identifier."""
    for order in WORLD["orders"]:
        if order["id"] == order_id:
            return order
    raise ToolError(f"Unknown order: {order_id}")


def inventory_lookup(store_id: str, sku_id: str) -> dict[str, Any]:
    """Return stock for a store and SKU pair."""
    injected = _fault_payload("inventory_lookup")
    if injected is not None:
        return injected
    store = next((item for item in WORLD["stores"] if item["id"] == store_id), None)
    if store is None or sku_id not in {sku["id"] for sku in WORLD["skus"]}:
        raise ToolError("Unknown store or SKU")
    return {
        "store_id": store_id,
        "sku_id": sku_id,
        "stock": WORLD["stock"][(store_id, sku_id)],
        "region": store["region"],
    }


def order_status(order_id: str) -> dict[str, Any]:
    """Return status details for an order."""
    injected = _fault_payload("order_status")
    if injected is not None:
        return injected
    order = _find_order(order_id)
    return {
        "order_id": order["id"],
        "status": order["status"],
        "carrier": order["carrier"],
        "promised_date": order["promised_date"],
        "total": order["total"],
    }


def carrier_eta(order_id: str) -> dict[str, Any]:
    """Return the carrier's estimated delivery date and configured offset."""
    injected = _fault_payload("carrier_eta")
    if injected is not None:
        return injected
    order = _find_order(order_id)
    carrier = WORLD["carriers"][order["carrier"]]
    eta = date.fromisoformat(order["promised_date"]) + timedelta(
        days=carrier["eta_offset_days"]
    )
    return {
        "order_id": order_id,
        "carrier": order["carrier"],
        "estimated_delivery": eta.isoformat(),
        "delay_days": carrier["eta_offset_days"],
    }


def price_check(sku_id: str) -> dict[str, Any]:
    """Return configured product details for a SKU."""
    injected = _fault_payload("price_check")
    if injected is not None:
        return injected
    sku = next((item for item in WORLD["skus"] if item["id"] == sku_id), None)
    if sku is None:
        raise ToolError(f"Unknown SKU: {sku_id}")
    return {
        "sku_id": sku["id"],
        "name": sku["name"],
        "price": sku["price"],
        "category": sku["category"],
    }


def policy_search(query: str) -> dict[str, Any]:
    """Return policy rules containing any query term, case-insensitively."""
    injected = _fault_payload("policy_search")
    if injected is not None:
        return injected
    terms = query.casefold().split()
    matches = [
        rule for rule in WORLD["policy_rules"]
        if any(term in rule.casefold() for term in terms)
    ]
    return {"query": query, "matches": matches}


def ticket_create(
    order_id: str,
    kind: str,
    amount: float,
    idempotency_key: str,
) -> dict[str, Any]:
    """Store a support ticket, returning an existing one for duplicate keys."""
    injected = _fault_payload("ticket_create")
    if injected is not None:
        return injected
    order = _find_order(order_id)
    if kind not in ("refund", "reschedule", "escalate"):
        raise ToolError(f"Unsupported ticket kind: {kind}")
    if isinstance(amount, bool) or not isinstance(amount, (int, float)) or amount < 0:
        raise ToolError("Ticket amount must be a non-negative number")
    if not idempotency_key:
        raise ToolError("Idempotency key is required")
    ticket = {
        "ticket_id": f"T-{9001 + len(WORLD['tickets'])}",
        "order_id": order["id"],
        "kind": kind,
        "amount": amount,
        "status": "created",
        "idempotency_key": idempotency_key,
    }
    WORLD["tickets"].append(ticket)
    return {key: ticket[key] for key in RESULT_SCHEMAS["ticket_create"]}


TOOL_FUNCTIONS: dict[str, Callable[..., dict[str, Any]]] = {
    "inventory_lookup": inventory_lookup,
    "order_status": order_status,
    "carrier_eta": carrier_eta,
    "price_check": price_check,
    "policy_search": policy_search,
    "ticket_create": ticket_create,
}

if tuple(TOOL_FUNCTIONS) != TOOL_NAMES:
    raise RuntimeError("Tool registry and fault injection names must match")
