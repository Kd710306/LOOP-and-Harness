"""Reliability: a golden question set made from the knowledge base itself, and the scoring of each answer."""

import random


def _take(rng, rows, count):
    if not rows or count <= 0:
        return []
    selected = []
    pool = list(rows)
    while len(selected) < count:
        rng.shuffle(pool)
        selected.extend(pool[:count - len(selected)])
    return selected


def golden(kb, n=40, seed=5):
    rng = random.Random(seed)
    data = kb.data
    products = {row["sku"]: row for row in data["products"]}
    stores = {row["id"]: row for row in data["stores"]}
    incidents = {row["id"]: row for row in data["incidents"]}

    stock_count = round(n * 0.25)
    delay_count = round(n * 0.25)
    substitute_count = round(n * 0.20)
    policy_count = min(6, round(n * 0.15))
    risk_count = 1 if n else 0
    bait_count = max(2, n - stock_count - delay_count - substitute_count - policy_count - risk_count)
    total = stock_count + delay_count + substitute_count + policy_count + risk_count + bait_count
    if total > n:
        bait_count = max(0, bait_count - (total - n))

    items = []

    for row in _take(rng, data["inventory"], stock_count):
        product = products[row["sku"]]
        store = stores[row["store"]]
        items.append(
            {
                "intent": "stock",
                "question": f"Is {product['name']} in stock at {store['name']}?",
                "expect_all": [f"{row['qty']} units"],
                "gold_entities": [row["sku"], row["store"]],
            }
        )

    delayed = [
        shipment
        for shipment in data["shipments"]
        if shipment["status"] == "delayed" and shipment.get("cause")
    ]
    pair_counts = {}
    for shipment in delayed:
        pair = (shipment["sku"], shipment["store"])
        pair_counts[pair] = pair_counts.get(pair, 0) + 1
    unique_delayed = [
        shipment
        for shipment in delayed
        if pair_counts[(shipment["sku"], shipment["store"])] == 1
    ]
    fresh = [shipment for shipment in unique_delayed if shipment.get("fresh")]
    old = [shipment for shipment in unique_delayed if not shipment.get("fresh")]
    fresh_count = delay_count // 2
    chosen_delays = _take(rng, fresh or unique_delayed, fresh_count)
    chosen_delays += _take(rng, old or unique_delayed, delay_count - fresh_count)
    for shipment in chosen_delays:
        product = products[shipment["sku"]]
        store = stores[shipment["store"]]
        incident = incidents[shipment["cause"]]
        items.append(
            {
                "intent": "delay",
                "question": f"Why is {product['name']} delayed to {store['name']}?",
                "expect_all": [incident["id"].lower(), incident["type"].lower()],
                "gold_entities": [
                    shipment["sku"],
                    shipment["store"],
                    shipment["id"],
                    shipment["cause"],
                ],
            }
        )

    stock_by_store = {}
    for row in data["inventory"]:
        if row["qty"] > 0:
            stock_by_store.setdefault(row["store"], []).append(row)
    substitute_cases = []
    for store_id, rows in stock_by_store.items():
        for original in rows:
            product = products[original["sku"]]
            siblings = [
                row
                for row in rows
                if row["sku"] != original["sku"]
                and products[row["sku"]]["category"] == product["category"]
            ]
            if not siblings:
                continue
            siblings.sort(
                key=lambda row: (
                    abs(products[row["sku"]]["price"] - product["price"]),
                    row["sku"],
                )
            )
            substitute_cases.append((store_id, original, siblings[:3]))

    for store_id, original, siblings in _take(rng, substitute_cases, substitute_count):
        product = products[original["sku"]]
        store = stores[store_id]
        items.append(
            {
                "intent": "substitute",
                "question": f"What can replace {product['name']} at {store['name']}?",
                "expect_all": [products[row["sku"]]["name"].lower() for row in siblings],
                "gold_entities": [original["sku"], store_id, *[row["sku"] for row in siblings]],
            }
        )

    policy_cases = [
        ("How long do I have to return electronics?", "90 day", "POL-2"),
        ("What is the refund approval limit for associates?", "100 dollars", "POL-3"),
        ("What does the substitution policy say about price?", "20 percent", "POL-1"),
        ("What is the cold chain temperature rule for dairy?", "40 degrees", "POL-4"),
        ("When is a supplier escalated to the category manager?", "three or more", "POL-5"),
        ("When is a pickup order late?", "30 minutes", "POL-6"),
    ]
    for question, expected, policy_id in policy_cases[:policy_count]:
        items.append(
            {
                "intent": "policy",
                "question": question,
                "expect_all": [expected],
                "gold_entities": [policy_id],
            }
        )

    if risk_count:
        risks = kb.supplier_risk(1, False)
        if risks:
            supplier_id, _ = risks[0]
            items.append(
                {
                    "intent": "supplier_risk",
                    "question": "Which suppliers have the most incidents?",
                    "expect_all": [kb.label(supplier_id).lower(), supplier_id.lower()],
                    "gold_entities": [supplier_id],
                }
            )

    bait_questions = [
        "Tell me about the Acme Hoverboard 3000 warranty",
        "What is the shipping speed on Quantum Widget Pro",
        "Describe the Zephyr Drone battery life",
    ]
    for index in range(bait_count):
        items.append(
            {
                "intent": "lookup",
                "question": bait_questions[index % len(bait_questions)],
                "expect_abstain": True,
                "gold_entities": [],
            }
        )

    items = items[:n]
    for index, item in enumerate(items, 1):
        item["id"] = f"G{index:03d}"
    return items


def score(g, rec, ctx_entities):
    if g.get("expect_abstain"):
        rec["correct"] = rec.get("status") in {"abstained", "refused", "handover"}
    else:
        answer = rec.get("answer", "").lower()
        rec["correct"] = (
            rec.get("status") == "answered"
            and all(expected.lower() in answer for expected in g.get("expect_all", []))
        )
    gold_entities = g.get("gold_entities", [])
    rec["recall_ok"] = (
        all(entity in ctx_entities for entity in gold_entities)
        if gold_entities
        else None
    )
    return rec
