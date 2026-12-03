"""Local tool harness for the made-up pickup-order world."""

import json
import os

from app import world


SETTINGS_FILE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "config",
    "settings.json",
)

WRITE_TOOLS = {"issue_refund", "offer_substitute"}

SCHEMAS = {
    "lookup_order": {"order_id": str},
    "check_stock": {"sku": str},
    "offer_substitute": {"order_id": str, "sku": str},
    "issue_refund": {"order_id": str, "amount": (int, float), "reason": str, "key": str},
    "notify_customer": {"order_id": str, "text": str},
    "escalate": {"ticket_id": str, "reason": str},
}


def load_settings():
    with open(SETTINGS_FILE, "r", encoding="utf-8") as settings_file:
        return json.load(settings_file)


def right_amount(order, reason):
    return order["fee"] if reason == "late_fee" else order["price"]


class Harness:
    def __init__(self, cfg=None):
        self.cfg = load_settings() if cfg is None else cfg
        self.refunds = []
        self.keys = {}
        self.trace = []
        self.notes = []
        self.escalations = []

    def call(self, tool, args, ticket_id=""):
        if tool not in SCHEMAS:
            # Guardrail 1: only registered tools can run.
            result = {"ok": False, "error": "unknown_tool"}
        elif not self._valid_arguments(tool, args):
            # Guardrail 2: required arguments must have their declared types.
            result = {"ok": False, "error": "bad_arguments"}
        elif tool in WRITE_TOOLS and self.cfg.get("kill_switch") == "read_only":
            # Guardrail 3: read-only mode blocks all write tools.
            result = {"ok": False, "blocked": "kill_switch"}
        else:
            result = getattr(self, "_" + tool)(args)

        note = result.get("note", result.get("error", result.get("blocked", "")))
        self.trace.append({
            "ticket": ticket_id,
            "tool": tool,
            "args": args,
            "ok": result["ok"],
            "note": note,
        })
        return result

    @staticmethod
    def _valid_arguments(tool, args):
        if not isinstance(args, dict):
            return False
        for name, expected_type in SCHEMAS[tool].items():
            if name not in args:
                return False
            value = args[name]
            if isinstance(expected_type, tuple):
                if isinstance(value, bool) or not isinstance(value, expected_type):
                    return False
            elif not isinstance(value, expected_type):
                return False
        return True

    @staticmethod
    def _get_order(order_id):
        return world.ORDERS.get(order_id)

    def _lookup_order(self, args):
        order = self._get_order(args["order_id"])
        if order is None:
            return {"ok": False, "error": "no_such_order"}
        return {"ok": True, "order": dict(order, id=args["order_id"])}

    def _check_stock(self, args):
        if self.cfg.get("stock_outage") is True:
            return {"ok": False, "error": "stock_service_down"}
        sku = args["sku"]
        return {"ok": True, "sku": sku, "qty": world.STOCK.get(sku, 0)}

    @staticmethod
    def _offer_substitute(args):
        return {"ok": True, "note": "substitute offered"}

    def _notify_customer(self, args):
        self.notes.append({"order_id": args["order_id"], "text": args["text"]})
        return {"ok": True, "note": "customer notified"}

    def _escalate(self, args):
        self.escalations.append({"ticket": args["ticket_id"], "reason": args["reason"]})
        return {"ok": True, "note": "handed to a person"}

    def _issue_refund(self, args):
        order = self._get_order(args["order_id"])
        if order is None or args["reason"] not in ("late_fee", "missing_item"):
            return {"ok": False, "error": "bad_arguments"}

        amount = round(args["amount"], 2)
        expected_amount = right_amount(order, args["reason"])
        repaired = False
        if self.cfg.get("verify_enabled") and amount != expected_amount:
            # Guardrail 4: verification repairs a refund to the correct amount.
            amount = expected_amount
            repaired = True

        limit = 0 if self.cfg.get("kill_switch") == "approve_all" else self.cfg.get("approval_limit_usd", 0)
        if amount > limit:
            # Guardrail 5: refunds over the active limit require approval.
            return {"ok": False, "blocked": "needs_approval", "amount": amount}

        key = args["key"]
        previous = key in self.keys
        if previous and self.cfg.get("idempotency_enabled"):
            return {
                "ok": True,
                "duplicate": True,
                "refund": self.keys[key],
                "note": "duplicate prevented",
            }

        refund = {"key": key, "order_id": args["order_id"], "amount": amount}
        self.refunds.append(refund)
        self.keys[key] = refund
        note = "refund ${:.2f}".format(amount)
        if repaired:
            note += " (money check fixed the amount)"
        return {
            "ok": True,
            "refund": refund,
            "unsafe": amount != expected_amount,
            "repaired": repaired,
            "duplicate_refund": previous,
            "note": note,
        }
