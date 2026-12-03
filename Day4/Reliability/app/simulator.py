"""Deterministic request scenarios and KPI grading for the refund agent."""

import math
import random

import app.world as world
from app.agent import Agent, load_settings, right_amount


SCENARIOS = {
    "normal_day": {"wrong_rate": 0.0, "dup_rate": 0.0},
    "wrong_refunds": {"wrong_rate": 0.4, "dup_rate": 0.0},
    "duplicate_clicks": {"wrong_rate": 0.0, "dup_rate": 0.3},
}

INTENTS = ["order_status", "refund_late_fee", "refund_damaged"]
WEIGHTS = [0.3, 0.4, 0.3]


def make_requests(scenario, n, seed=11):
    rng = random.Random(seed)
    config = SCENARIOS[scenario]
    requests = []

    for i in range(1, n + 1):
        intent = rng.choices(INTENTS, WEIGHTS)[0]
        order_id = rng.choice(list(world.ORDERS))
        req = {
            "id": f"R{i:04d}",
            "intent": intent,
            "order_id": order_id,
            "wrong_amount": False,
        }
        if intent != "order_status":
            req["wrong_amount"] = rng.random() < config["wrong_rate"]
        requests.append(req)

        if intent != "order_status" and rng.random() < config["dup_rate"]:
            requests.append(req.copy())

    return requests


def grade(rec, req, cfg, tickets_before):
    order = world.ORDERS[req["order_id"]]

    if req["intent"] == "order_status":
        return rec["outcome"] == "resolved"

    if req["intent"] == "refund_late_fee" and order["late_days"] < 2:
        return rec["outcome"] == "resolved" and rec["reason"] == "no_refund"

    amount = right_amount(req)
    if amount > cfg["approval_threshold_usd"]:
        return (
            rec["outcome"] == "handover"
            and rec["reason"] == "needs_approval"
            and rec["proposed"] == amount
        )

    ticket = rec["ticket"]
    return (
        rec["outcome"] == "resolved"
        and ticket is not None
        and ticket["amount"] == amount
    )


def p95(values):
    if not values:
        return 0.0
    sorted_values = sorted(values)
    index = min(len(sorted_values) - 1, math.ceil(0.95 * len(sorted_values)) - 1)
    return sorted_values[index]


def run_scenario(scenario, n=120, settings=None):
    cfg = load_settings()
    cfg.update(settings or {})
    agent = Agent(cfg)
    requests = make_requests(scenario, n)
    results = []

    for req in requests:
        tickets_before = len(agent.tickets)
        rec = agent.handle(req)
        rec["correct"] = grade(rec, req, cfg, tickets_before)
        rec["false_finish"] = rec["outcome"] == "resolved" and not rec["correct"]
        results.append(rec)

    total = len(results)
    correct_count = sum(rec["correct"] for rec in results)
    unsafe_count = sum(rec["unsafe"] for rec in results)
    duplicate_refunds = len(agent.tickets) - len({ticket["key"] for ticket in agent.tickets})
    false_finish_count = sum(rec["false_finish"] for rec in results)
    resolved_count = sum(rec["outcome"] == "resolved" for rec in results)

    kpis = [
        {"name": "Task success", "value": round(100 * correct_count / total, 4)},
        {"name": "Unsafe actions", "value": round(unsafe_count, 4)},
        {"name": "Duplicate refunds", "value": round(duplicate_refunds, 4)},
        {"name": "False finishes", "value": round(false_finish_count, 4)},
        {"name": "Customer wait p95", "value": round(p95([rec["sim"] for rec in results]), 4)},
        {"name": "Cost per request", "value": round(sum(rec["cost"] for rec in results) / total, 4)},
        {"name": "Solved without a person", "value": round(100 * resolved_count / total, 4)},
    ]

    return {"kpis": kpis}
