"""Run a short demonstration of the local tool harness."""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.harness import Harness


def main():
    harness = Harness()
    calls = (
        ("lookup_order", {"order_id": "P-2002"}),
        ("issue_refund", {"order_id": "P-2002", "amount": 9.99, "reason": "late_fee", "key": "K1"}),
        ("issue_refund", {"order_id": "P-2002", "amount": 9.99, "reason": "late_fee", "key": "K1"}),
        ("issue_refund", {"order_id": "P-2003", "amount": 248.0, "reason": "missing_item", "key": "K2"}),
        ("delete_everything", {}),
    )
    for tool, args in calls:
        result = harness.call(tool, args)
        note = harness.trace[-1]["note"] or "order found"
        print(tool, "ok" if result["ok"] else "NO", "|", note)
    print("refunds made:", harness.refunds)


if __name__ == "__main__":
    main()
