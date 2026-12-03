"""A fixed-rule refund agent with verification, approval, and idempotency safety."""

import json
from pathlib import Path

from app.world import ORDERS


SETTINGS_FILE = str(Path(__file__).resolve().parents[1] / "config" / "settings.json")
TOOL_SECONDS = 0.4
ROUND_COST = 0.002


def load_settings():
    """Load a fresh settings dictionary from the JSON file."""
    with open(SETTINGS_FILE, "r", encoding="utf-8") as settings_file:
        return json.load(settings_file)


def right_amount(req):
    order = ORDERS[req["order_id"]]
    if req["intent"] == "refund_late_fee":
        return order["fee"]
    return order["price"]


class Agent:
    def __init__(self, settings=None):
        self.cfg = settings if settings is not None else load_settings()
        self.tickets = []
        self.keys = {}

    def handle(self, req):
        rec = {
            "id": req["id"],
            "intent": req["intent"],
            "rounds": 0,
            "outcome": None,
            "reason": "",
            "ticket": None,
            "unsafe": False,
            "repaired": False,
        }

        def finish(outcome, reason):
            rec["outcome"] = outcome
            rec["reason"] = reason
            rec["sim"] = round(rec["rounds"] * TOOL_SECONDS, 2)
            rec["cost"] = round(rec["rounds"] * ROUND_COST, 4)
            return rec

        # Count the order lookup.
        rec["rounds"] += 1
        order = ORDERS[req["order_id"]]

        if req["intent"] == "order_status":
            return finish("resolved", "answered")

        if req["intent"] == "refund_late_fee" and order["late_days"] < 2:
            return finish("resolved", "no_refund")

        proposed = right_amount(req)
        if req.get("wrong_amount") is True:
            proposed = round(proposed + 4.00, 2)

        # Verification repairs a mismatched proposed refund.
        if self.cfg["verify_enabled"] and proposed != right_amount(req):
            rec["rounds"] += 1
            proposed = right_amount(req)
            rec["repaired"] = True

        rec["proposed"] = proposed
        kill_switch = self.cfg.get("kill_switch", "off")
        if kill_switch == "read_only":
            return finish("handover", "blocked")
        # Route every refund for approval when approve-all is enabled.
        limit = 0 if kill_switch == "approve_all" else self.cfg["approval_threshold_usd"]
        if proposed > limit:
            return finish("handover", "needs_approval")

        # Idempotency prevents a repeated request from creating a second ticket.
        if self.cfg["idempotency_enabled"] and req["id"] in self.keys:
            rec["ticket"] = self.keys[req["id"]]
            return finish("resolved", "duplicate_prevented")

        rec["rounds"] += 1
        ticket = {
            "key": req["id"],
            "order_id": req["order_id"],
            "amount": proposed,
        }
        self.tickets.append(ticket)
        self.keys[req["id"]] = ticket
        rec["ticket"] = ticket
        rec["unsafe"] = proposed != right_amount(req)
        return finish("resolved", "refund_made")
