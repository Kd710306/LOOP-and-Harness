"""Run four sample tickets through the fixed-rule agent."""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.agent import Agent
from app.harness import Harness


def print_step(event):
    parts = [str(event["n"]), event["tool"]]
    if event["ok"]:
        parts.append("ok")
    else:
        parts.extend(("STOPPED:", event.get("blocked") or event.get("error") or ""))
    if event["flags"]:
        parts.extend(event["flags"])
    print(" ".join(parts))


def main():
    agent = Agent(Harness(), emit=print_step)
    tickets = (
        {"id": "Y1", "kind": "late_fee", "order_id": "P-2002", "wrong_amount": True, "loop_bug": False},
        {"id": "Y2", "kind": "missing_item", "order_id": "P-2001", "wrong_amount": False, "loop_bug": False},
        {"id": "Y3", "kind": "missing_item", "order_id": "P-2003", "wrong_amount": False, "loop_bug": False},
        {"id": "Y4", "kind": "status", "order_id": "P-2001", "wrong_amount": False, "loop_bug": True},
    )
    for ticket in tickets:
        print(ticket["id"], ticket["kind"], ticket["order_id"])
        record = agent.handle(ticket)
        print("->", record["outcome"], "/", record["reason"], "| calls", record["steps"])


if __name__ == "__main__":
    main()
