import json
from pathlib import Path

from tools import call_tool


config = json.loads(Path(__file__).with_name("config.json").read_text())
state = {"quirk": None, "calls": 0, "tickets": []}
tests = [
    ("order_lookup", {"order_id": "O-5003"}),
    ("order_lookup", {}),
    ("store_stock", {"store_id": "S-1001", "order_id": "O-5003"}),
    ("ticket_create", {"order_id": "O-5008", "kind": "refund", "amount": 22.00}),
    ("carrier_status", {"order_id": "O-5007"}),
]

for name, args in tests:
    result = call_tool(name, args, state, config["tools"])
    print(name, args, "->", result)
