"""Seeded, entirely synthetic retail data used by the harness tools."""

import random
from datetime import date, timedelta
from typing import Any

from app.settings import HARNESS_CONFIG


def build_world() -> dict[str, Any]:
    """Build reproducible stores, products, inventory, orders, and tickets."""
    rng = random.Random(7)
    regions = ("West", "Central", "East")
    stores = [
        {"id": f"S-{1001 + index}", "region": regions[index % len(regions)]}
        for index in range(8)
    ]
    catalog = _build_catalog(rng)
    stock = _build_stock(rng, stores, catalog)
    carriers = {
        name: {"eta_offset_days": details["eta_offset_days"]}
        for name, details in HARNESS_CONFIG["carriers"].items()
    }
    orders = _build_orders(rng, stores, catalog, carriers)
    policy_rules = HARNESS_CONFIG["policy_rules"]
    return {
        "stores": stores,
        "skus": catalog,
        "stock": stock,
        "orders": orders,
        "carriers": carriers,
        "policy": "\n".join(policy_rules),
        "policy_rules": list(policy_rules),
        "tickets": [],
    }


def _build_catalog(rng: random.Random) -> list[dict[str, Any]]:
    """Generate the configured synthetic SKU catalog and prices."""
    names = HARNESS_CONFIG["sku_names"]
    categories = HARNESS_CONFIG["sku_categories"]
    price_min, price_max = HARNESS_CONFIG["price_range"]
    return [
        {
            "id": f"SKU-{index + 1:04d}",
            "name": name,
            "price": round(rng.uniform(price_min, price_max), 2),
            "category": categories[index % len(categories)],
        }
        for index, name in enumerate(names)
    ]


def _build_stock(
    rng: random.Random,
    stores: list[dict[str, Any]],
    catalog: list[dict[str, Any]],
) -> dict[tuple[str, str], int]:
    """Generate a stock count for every store and SKU pair."""
    stock_min, stock_max = HARNESS_CONFIG["stock_range"]
    return {
        (store["id"], sku["id"]): rng.randint(stock_min, stock_max)
        for store in stores
        for sku in catalog
    }


def _build_orders(
    rng: random.Random,
    stores: list[dict[str, Any]],
    catalog: list[dict[str, Any]],
    carriers: dict[str, dict[str, int]],
) -> list[dict[str, Any]]:
    """Generate 60 orders with reproducible contents and dates."""
    statuses = ("Pending", "Processing", "Shipped", "Delivered", "Delayed")
    names = list(carriers)
    item_min, item_max = HARNESS_CONFIG["order_item_count_range"]
    date_min, date_max = HARNESS_CONFIG["promised_date_offset_days"]
    sku_by_id = {sku["id"]: sku for sku in catalog}
    base_date = date(2025, 1, 1)
    orders = []
    for index in range(60):
        selected_skus = rng.sample(catalog, rng.randint(item_min, item_max))
        sku_ids = [sku["id"] for sku in selected_skus]
        orders.append(
            {
                "id": f"O-{5001 + index}",
                "customer_id": f"C-{7001 + index}",
                "store_id": rng.choice(stores)["id"],
                "sku_ids": sku_ids,
                "status": rng.choice(statuses),
                "carrier": rng.choice(names),
                "promised_date": (base_date + timedelta(days=rng.randint(date_min, date_max))).isoformat(),
                "total": round(sum(sku_by_id[sku_id]["price"] for sku_id in sku_ids), 2),
            }
        )
    return orders


WORLD = build_world()
