"""Fixed-rule agent loop for the made-up pickup-order world."""

import time

from app import world


TOOL_SECONDS = 0.4
ROUND_COST = 0.002


def _ignore_event(event):
    pass


class Agent:
    def __init__(self, harness, emit=None, step_delay=0.0):
        self.harness = harness
        self.emit = emit if emit is not None else _ignore_event
        self.step_delay = step_delay

    @staticmethod
    def _notify(ticket):
        return "notify_customer", {
            "order_id": ticket["order_id"],
            "text": "Your order has been updated.",
        }

    def plan(self, ticket, mem):
        if mem["order"] is None or ticket["loop_bug"]:
            return "act", "lookup_order", {"order_id": ticket["order_id"]}

        order = mem["order"]
        kind = ticket["kind"]
        if kind == "status":
            if not mem["notified"]:
                tool, args = self._notify(ticket)
                return "act", tool, args
            return "done", "resolved", "answered"

        if kind == "late_fee":
            if order["late_min"] < world.LATE_MIN:
                if not mem["notified"]:
                    tool, args = self._notify(ticket)
                    return "act", tool, args
                return "done", "resolved", "no_refund"

            if not mem["refunded"]:
                amount = order["fee"]
                if ticket["wrong_amount"]:
                    amount = round(amount + 4.00, 2)
                return "act", "issue_refund", {
                    "order_id": ticket["order_id"],
                    "amount": amount,
                    "reason": "late_fee",
                    "key": ticket["id"],
                }
            if not mem["notified"]:
                tool, args = self._notify(ticket)
                return "act", tool, args
            return "done", "resolved", "refunded"

        if kind == "missing_item":
            substitute_sku = world.SUBSTITUTES[order["sku"]]
            if mem["stock"] is None:
                return "act", "check_stock", {"sku": substitute_sku}
            if mem["stock"] > 0:
                if not mem["offered"]:
                    return "act", "offer_substitute", {
                        "order_id": ticket["order_id"],
                        "sku": substitute_sku,
                    }
                if not mem["notified"]:
                    tool, args = self._notify(ticket)
                    return "act", tool, args
                return "done", "resolved", "substituted"

            if not mem["refunded"]:
                amount = order["price"]
                if ticket["wrong_amount"]:
                    amount = round(amount + 4.00, 2)
                return "act", "issue_refund", {
                    "order_id": ticket["order_id"],
                    "amount": amount,
                    "reason": "missing_item",
                    "key": ticket["id"],
                }
            if not mem["notified"]:
                tool, args = self._notify(ticket)
                return "act", tool, args
            return "done", "resolved", "refunded"

        return "done", "handover", "unknown_ticket"

    def handle(self, ticket):
        mem = {
            "order": None,
            "stock": None,
            "offered": False,
            "refunded": False,
            "notified": False,
        }
        record = {
            "ticket_id": ticket["id"],
            "kind": ticket["kind"],
            "order_id": ticket["order_id"],
            "outcome": None,
            "reason": None,
            "steps": 0,
            "unsafe": False,
            "duplicate_refund": False,
            "repaired": False,
            "amount": None,
            "sim": 0.0,
            "cost": 0.0,
        }
        previous = None
        max_steps = self.harness.cfg["max_steps"]
        retries_allowed = self.harness.cfg["tool_retries"]

        def finish(outcome, reason):
            if outcome == "handover":
                self.harness.call(
                    "escalate",
                    {"ticket_id": ticket["id"], "reason": reason},
                    ticket["id"],
                )
            record["outcome"] = outcome
            record["reason"] = reason
            record["sim"] = round(record["steps"] * TOOL_SECONDS, 2)
            record["cost"] = round(record["steps"] * ROUND_COST, 4)
            return record

        while record["steps"] < max_steps:
            # Plan: choose one fixed-rule action or finish the ticket.
            decision = self.plan(ticket, mem)
            if decision[0] == "done":
                return finish(decision[1], decision[2])

            _, tool, args = decision
            current = (tool, args)
            # Reflect: detect a repeated action before calling the tool again.
            if self.harness.cfg["stuck_detection"] and current == previous:
                return finish("handover", "stuck")
            previous = (tool, dict(args))

            retries_used = 0
            result = None
            while True:
                # Act: call the selected tool and count each attempt as a step.
                result = self.harness.call(tool, args, ticket["id"])
                record["steps"] += 1
                retrying = (
                    not result["ok"]
                    and "blocked" not in result
                    and retries_used < retries_allowed
                    and record["steps"] < max_steps
                )
                flags = []
                if result.get("repaired"):
                    flags.append("money check fixed the amount")
                if result.get("duplicate"):
                    flags.append("duplicate prevented")
                if retries_used:
                    flags.append("retried")
                if retrying:
                    flags.append("retried")
                self.emit({
                    "type": "step",
                    "ticket_id": ticket["id"],
                    "n": record["steps"],
                    "tool": tool,
                    "ok": result["ok"],
                    "blocked": result.get("blocked"),
                    "error": result.get("error"),
                    "note": result.get("note", ""),
                    "flags": flags,
                })
                if self.step_delay > 0:
                    time.sleep(self.step_delay)
                if not retrying:
                    break
                retries_used += 1

            # Observe: handle tool errors and update memory from successful results.
            if result.get("blocked"):
                return finish("handover", result["blocked"])
            if not result["ok"]:
                return finish("handover", "tool_error")
            if tool == "lookup_order":
                mem["order"] = result["order"]
            elif tool == "check_stock":
                mem["stock"] = result["qty"]
            elif tool == "offer_substitute":
                mem["offered"] = True
            elif tool == "notify_customer":
                mem["notified"] = True
            elif tool == "issue_refund":
                mem["refunded"] = True
                refund = result.get("refund", {})
                record["amount"] = refund.get("amount", result.get("amount"))
                record["unsafe"] = result.get("unsafe", False)
                record["repaired"] = result.get("repaired", False)
                record["duplicate_refund"] = result.get("duplicate_refund", False)

        return finish("handover", "max_steps")
