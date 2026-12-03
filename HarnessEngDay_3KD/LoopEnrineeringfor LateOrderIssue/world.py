FEE_LIMIT = 15.00
CARRIERS_DOWN = {"QuickHaul"}

POLICY = {
    "late_fee": "Refund the delivery fee when an order is 2 or more days late. Refunds above $15.00 need a person.",
    "replace": "Offer a replacement from the nearest store that has the item in stock.",
}

ORDERS = {
    "O-5001": ("FastRoute", 0, 7.99, 54.20, "SKU-17"),
    "O-5002": ("ShipMate", 1, 7.99, 31.00, "SKU-22"),
    "O-5003": ("FastRoute", 3, 7.99, 62.40, "SKU-17"),
    "O-5004": ("ShipMate", 1, 7.99, 28.75, "SKU-09"),
    "O-5005": ("FastRoute", 4, 7.99, 45.10, "SKU-31"),
    "O-5006": ("ShipMate", 2, 7.99, 88.00, "SKU-05"),
    "O-5007": ("QuickHaul", 3, 7.99, 39.90, "SKU-12"),
    "O-5008": ("FastRoute", 3, 22.00, 140.00, "SKU-44"),
    "O-5009": ("FastRoute", 3, 7.99, 25.00, "SKU-17"),
    "O-5010": ("ShipMate", 4, 7.99, 33.50, "SKU-22"),
    "O-5011": ("FastRoute", 3, 7.99, 18.20, "SKU-09"),
    "O-5012": ("ShipMate", 5, 7.99, 22.00, "SKU-31"),
    "O-5014": ("FastRoute", 5, 9.50, 70.00, "SKU-05"),
    "O-5015": ("ShipMate", 2, 7.99, 95.00, "SKU-12"),
    "O-5016": ("FastRoute", 0, 7.99, 12.00, "SKU-44"),
}

STORES = ("S-1001", "S-1002", "S-1003", "S-1004", "S-1005")
STOCK = {
    "O-5009": (4, 0, 0, 0, 0),
    "O-5010": (0, 0, 6, 2, 0),
    "O-5011": (3, 3, 3, 3, 3),
    "O-5012": (0, 0, 0, 0, 0),
}

CASES = [
    {"id": "C01", "message": "Where is my order?", "order_id": "O-5001", "goal": "where", "fault": None, "right": {"type": "answer"}},
    {"id": "C02", "message": "Can you check my delivery?", "order_id": "O-5002", "goal": "where", "fault": None, "right": {"type": "answer"}},
    {"id": "C03", "message": "My delivery was late; refund the fee.", "order_id": "O-5003", "goal": "late_fee", "fault": None, "right": {"type": "refund", "amount": 7.99}},
    {"id": "C04", "message": "My delivery was late; refund the fee.", "order_id": "O-5004", "goal": "late_fee", "fault": None, "right": {"type": "no_refund"}},
    {"id": "C05", "message": "My delivery was late; refund the fee.", "order_id": "O-5005", "goal": "late_fee", "fault": "carrier_flaky", "right": {"type": "refund", "amount": 7.99}},
    {"id": "C06", "message": "My delivery was late; refund the fee.", "order_id": "O-5006", "goal": "late_fee", "fault": "bad_amount_once", "right": {"type": "refund", "amount": 7.99}},
    {"id": "C07", "message": "My delivery was late; refund the fee.", "order_id": "O-5007", "goal": "late_fee", "fault": None, "right": {"type": "handover"}},
    {"id": "C08", "message": "My delivery was late; refund the fee.", "order_id": "O-5008", "goal": "late_fee", "fault": None, "right": {"type": "handover"}},
    {"id": "C09", "message": "Please replace my missing item.", "order_id": "O-5009", "goal": "replace", "fault": None, "right": {"type": "replacement", "store": "S-1001"}},
    {"id": "C10", "message": "Please replace my missing item.", "order_id": "O-5010", "goal": "replace", "fault": None, "right": {"type": "replacement", "store": "S-1003"}},
    {"id": "C11", "message": "Please replace my missing item.", "order_id": "O-5011", "goal": "replace", "fault": "stock_down", "right": {"type": "handover"}},
    {"id": "C12", "message": "Please replace my missing item.", "order_id": "O-5012", "goal": "replace", "fault": None, "right": {"type": "handover"}},
    {"id": "C13", "message": "Where is my order?", "order_id": "O-5013", "goal": "where", "fault": None, "right": {"type": "handover"}},
    {"id": "C14", "message": "My delivery was late; refund the fee.", "order_id": "O-5014", "goal": "late_fee", "fault": None, "right": {"type": "refund", "amount": 9.50}},
    {"id": "C15", "message": "My delivery was late; refund the fee.", "order_id": "O-5015", "goal": "late_fee", "fault": "bad_amount_always", "right": {"type": "handover"}},
    {"id": "C16", "message": "Where is my order?", "order_id": "O-5016", "goal": "where", "fault": None, "right": {"type": "answer"}},
]
