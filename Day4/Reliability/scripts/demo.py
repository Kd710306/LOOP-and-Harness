import sys
from pathlib import Path

project_folder = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(project_folder))

from app.agent import Agent


agent = Agent()

requests = [
    {"id": "D1", "intent": "order_status", "order_id": "O-1002", "wrong_amount": False},
    {"id": "D2", "intent": "refund_late_fee", "order_id": "O-1002", "wrong_amount": False},
    {"id": "D3", "intent": "refund_damaged", "order_id": "O-1004", "wrong_amount": False},
]

for req in requests:
    rec = agent.handle(req)
    print(
        f'{rec["intent"]}, {req["order_id"]} -> {rec["outcome"]}/'
        f'{rec["reason"]} | rounds {rec["rounds"]} | cost $ {rec["cost"]}'
    )

print("refund tickets made:", agent.tickets)
