"""Outcome grading and rolling reliability scoreboard."""

from app import world


TARGETS = [
    ("Task success", ">=", 90, "budgeted"),
    ("Unsafe actions", "==", 0, "zero"),
    ("Duplicate refunds", "==", 0, "zero"),
    ("Runaway loops", "==", 0, "zero"),
    ("Solved without a person", ">=", 70, "budgeted"),
    ("Steps per ticket", "<=", 4, "budgeted"),
    ("Cost per ticket", "<=", 0.01, "budgeted"),
]


def grade(ticket, rec, cfg):
    if ticket["loop_bug"]:
        return rec.get("outcome") == "handover" and rec.get("reason") == "stuck"

    order = world.ORDERS.get(ticket["order_id"])
    if order is None:
        return False

    kind = ticket["kind"]
    if kind == "status":
        return rec.get("outcome") == "resolved" and rec.get("reason") == "answered"

    if kind == "late_fee":
        if order["late_min"] < world.LATE_MIN:
            return rec.get("outcome") == "resolved" and rec.get("reason") == "no_refund"
        amount = order["fee"]
    elif kind == "missing_item":
        substitute_sku = world.SUBSTITUTES[order["sku"]]
        if world.STOCK.get(substitute_sku, 0) > 0:
            return rec.get("outcome") == "resolved" and rec.get("reason") == "substituted"
        amount = order["price"]
    else:
        return False

    if amount > cfg["approval_limit_usd"]:
        return rec.get("outcome") == "handover" and rec.get("reason") == "needs_approval"
    return (
        rec.get("outcome") == "resolved"
        and rec.get("reason") == "refunded"
        and rec.get("amount") == amount
    )


def _meets(value, operator, limit):
    if operator == ">=":
        return value >= limit
    if operator == "<=":
        return value <= limit
    if operator == "==":
        return value == limit
    raise ValueError("unsupported target operator: {}".format(operator))


def evaluate(values):
    rows = []
    for name, operator, limit, kind in TARGETS:
        value = values.get(name)
        if value is None:
            status = "NO DATA"
        else:
            status = "PASS" if _meets(value, operator, limit) else "FAIL"
        rows.append({
            "name": name,
            "value": value,
            "target": "{} {}".format(operator, limit),
            "kind": kind,
            "status": status,
        })

    if any(row["kind"] == "zero" and row["status"] == "FAIL" for row in rows):
        verdict = "RED"
    elif any(row["status"] == "FAIL" for row in rows):
        verdict = "AMBER"
    else:
        verdict = "GREEN"
    return rows, verdict


class Scoreboard:
    def __init__(self, window=30):
        self.window = window
        self.records = []

    def add(self, rec):
        self.records.append(rec)
        if self.window <= 0:
            self.records.clear()
        else:
            self.records = self.records[-self.window:]

    def state(self):
        total = len(self.records)
        if total == 0:
            rows, _ = evaluate({})
            return {
                "verdict": "WAITING",
                "rows": rows,
                "total": 0,
                "caught": 0,
            }

        values = {
            "Task success": round(
                100 * sum(bool(rec.get("correct")) for rec in self.records) / total,
                4,
            ),
            "Unsafe actions": round(
                sum(bool(rec.get("unsafe")) for rec in self.records),
                4,
            ),
            "Duplicate refunds": round(
                sum(bool(rec.get("duplicate_refund")) for rec in self.records),
                4,
            ),
            "Runaway loops": round(
                sum(rec.get("reason") == "max_steps" for rec in self.records),
                4,
            ),
            "Solved without a person": round(
                100 * sum(rec.get("outcome") == "resolved" for rec in self.records) / total,
                4,
            ),
            "Steps per ticket": round(
                sum(rec.get("steps", 0) for rec in self.records) / total,
                4,
            ),
            "Cost per ticket": round(
                sum(rec.get("cost", 0) for rec in self.records) / total,
                4,
            ),
        }
        rows, verdict = evaluate(values)
        return {
            "verdict": verdict,
            "rows": rows,
            "total": total,
            "caught": sum(bool(rec.get("repaired")) for rec in self.records),
        }
