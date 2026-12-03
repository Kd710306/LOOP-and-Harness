from world import CARRIERS_DOWN, FEE_LIMIT, ORDERS, POLICY, STOCK, STORES


REQUIRED = {
    "order_lookup": ("order_id",),
    "carrier_status": ("order_id",),
    "policy_lookup": ("topic",),
    "ticket_create": ("order_id", "kind", "amount"),
    "store_stock": ("store_id", "order_id"),
}


def call_tool(name, args, state, enabled):
    state["calls"] += 1
    if name not in enabled:
        return {"ok": False, "error": "tool not allowed"}
    if name not in REQUIRED:
        return {"ok": False, "error": "tool not allowed"}
    if any(key not in args for key in REQUIRED[name]):
        return {"ok": False, "error": "missing argument"}

    if name == "order_lookup":
        order = ORDERS.get(args["order_id"])
        if order is None:
            return {"ok": False, "error": "order not found"}
        carrier, delay, fee, total, item = order
        return {"ok": True, "data": {"carrier": carrier, "delay_days": delay, "fee": fee, "total": total, "item": item}}

    if name == "carrier_status":
        order = ORDERS.get(args["order_id"])
        if order is None:
            return {"ok": False, "error": "order not found"}
        status_calls = state.get("_carrier_status_calls", 0)
        state["_carrier_status_calls"] = status_calls + 1
        if order[0] in CARRIERS_DOWN:
            return {"ok": False, "error": "carrier service timed out"}
        if state.get("quirk") == "carrier_flaky" and status_calls == 0:
            return {"ok": False, "error": "carrier service timed out"}
        return {"ok": True, "data": {"delay_days": order[1]}}

    if name == "policy_lookup":
        policy = POLICY.get(args["topic"])
        if policy is None:
            return {"ok": False, "error": "policy not found"}
        return {"ok": True, "data": policy}

    if name == "store_stock":
        if state.get("quirk") == "stock_down":
            return {"ok": False, "error": "inventory service unavailable"}
        store_index = STORES.index(args["store_id"])
        quantities = STOCK.get(args["order_id"], (0, 0, 0, 0, 0))
        return {"ok": True, "data": {"qty": quantities[store_index]}}

    if name == "ticket_create":
        if args["kind"] == "refund" and args["amount"] > FEE_LIMIT:
            return {"ok": False, "error": "needs_approval"}
        ticket = {
            "id": "TK-{:03d}".format(len(state["tickets"]) + 1),
            "order_id": args["order_id"],
            "kind": args["kind"],
            "amount": 0 if args["kind"] == "replace" else args["amount"],
        }
        if "store" in args:
            ticket["store"] = args["store"]
        state["tickets"].append(ticket)
        return {"ok": True, "data": ticket}
