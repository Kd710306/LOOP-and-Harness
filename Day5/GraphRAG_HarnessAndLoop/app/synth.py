"""Synthetic Walmart retail data (made up, seeded)."""

import csv
import json
import os
import random


CATEGORIES = {
    "Dairy": [
        "Whole Milk 1 gal",
        "Large Grade A Eggs",
        "Salted Butter",
        "Greek Yogurt",
        "Cheddar Cheese",
        "Heavy Whipping Cream",
    ],
    "Produce": [
        "Bananas 3 lb",
        "Gala Apples 3 lb",
        "Baby Carrots",
        "Russet Potatoes 5 lb",
        "Romaine Hearts",
        "Avocados 4 ct",
    ],
    "Bakery": [
        "White Sandwich Bread",
        "Everything Bagels",
        "Blueberry Muffins",
        "Flour Tortillas",
        "Butter Croissants",
        "Chocolate Chip Cookies",
    ],
    "Frozen": [
        "Pepperoni Pizza",
        "Mixed Vegetables",
        "Vanilla Ice Cream",
        "Chicken Nuggets",
        "Waffle Fries",
        "Buttermilk Waffles",
    ],
    "Household": [
        "Paper Towels 6 rolls",
        "Laundry Detergent",
        "Kitchen Trash Bags",
        "Dish Soap",
        "All Purpose Cleaner",
        "Bath Tissue 12 rolls",
    ],
    "Electronics": [
        "55 in 4K TV",
        "Wireless Headphones",
        "Bluetooth Speaker",
        "10 in Tablet",
        "Streaming Media Player",
        "Gaming Keyboard",
    ],
    "Toys": [
        "Building Blocks Set",
        "Remote Control Car",
        "Fashion Doll",
        "Foam Dart Blaster",
        "Family Board Game",
        "Plush Bear",
    ],
    "Pet": [
        "Adult Dog Food 20 lb",
        "Indoor Cat Food 12 lb",
        "Clumping Cat Litter",
        "Chicken Dog Treats",
        "Pet Training Pads",
        "Braided Rope Toy",
    ],
    "Health": [
        "Pain Relief Tablets",
        "Daily Multivitamins",
        "Digital Thermometer",
        "Adhesive Bandages",
        "Allergy Relief Tablets",
        "First Aid Kit",
    ],
    "Beverages": [
        "Cola 12 pack",
        "Spring Water 24 pack",
        "Orange Juice 64 oz",
        "Ground Coffee 12 oz",
        "Lemon Iced Tea",
        "Apple Juice 64 oz",
    ],
}

BRANDS = [
    "Great Value",
    "Marketside",
    "Equate",
    "Mainstays",
    "Parent's Choice",
    "Onn",
    "Sam's Choice",
    "Better Homes",
]

SUP_A = [
    "Northwind",
    "Bluefield",
    "Summit",
    "Harbor",
    "Prairie",
    "Cedar",
    "Riverstone",
    "Goldleaf",
    "Ironwood",
    "Sunrise",
    "Maple",
    "Coastal",
]

SUP_B = [
    "Foods",
    "Logistics",
    "Distribution",
    "Trading",
    "Supply Co",
    "Farms",
    "Wholesale",
]

CITIES = [
    "Bentonville AR",
    "Rogers AR",
    "Tulsa OK",
    "Dallas TX",
    "Austin TX",
    "Houston TX",
    "Memphis TN",
    "Nashville TN",
    "Atlanta GA",
    "Orlando FL",
    "Tampa FL",
    "Charlotte NC",
    "Richmond VA",
    "Columbus OH",
    "Chicago IL",
    "Denver CO",
    "Phoenix AZ",
    "Las Vegas NV",
    "Sacramento CA",
    "Seattle WA",
]

INCIDENT_TYPES = {
    "cold-chain failure": "temperature controls failed during transit",
    "port congestion": "cargo was held by heavy terminal traffic",
    "carrier strike": "a labor action interrupted scheduled transport",
    "quality recall": "a quality review required affected stock to be recalled",
    "severe weather": "dangerous weather disrupted the delivery route",
    "system outage": "an operations system became temporarily unavailable",
}

POLICIES = [
    ("POL-1", "Substitution policy", "A substitute may be offered when its price is within 20 percent of the requested item."),
    ("POL-2", "Return policy", "Returns are accepted within 30 days with a receipt; electronics have a 90 day window."),
    ("POL-3", "Refund approval policy", "Associates may approve refunds up to 100 dollars; amounts above that require a manager."),
    ("POL-4", "Cold chain policy", "Cold-chain products must remain at or below 40 degrees Fahrenheit."),
    ("POL-5", "Supplier escalation policy", "Escalate a supplier when it has three or more open incidents."),
    ("POL-6", "Pickup late policy", "A pickup is considered late when it is delayed by 30 minutes or more."),
]


def generate(scale=1, seed=7):
    rng = random.Random(seed)
    categories = list(CATEGORIES)
    regions = ["East", "West", "Central", "South"]

    suppliers = []
    for index in range(12 * scale):
        suppliers.append(
            {
                "id": f"SUP-{index + 1:03d}",
                "name": f"{SUP_A[index % len(SUP_A)]} {rng.choice(SUP_B)}",
                "category": categories[index % len(categories)],
                "region": rng.choice(regions),
            }
        )
    sup_by_id = {supplier["id"]: supplier for supplier in suppliers}
    suppliers_by_category = {
        category: [supplier for supplier in suppliers if supplier["category"] == category]
        for category in categories
    }

    stores = []
    for index in range(10 * scale):
        city = CITIES[index % len(CITIES)]
        number = 1001 + index
        stores.append(
            {
                "id": f"S-{number}",
                "name": f"Store {number} {city}",
                "city": city,
                "region": rng.choice(regions),
            }
        )

    products = []
    used_names = {}
    product_templates = [
        (category, product_name)
        for category, product_names in CATEGORIES.items()
        for product_name in product_names
    ]
    for index in range(60 * scale):
        category, product_name = product_templates[index % len(product_templates)]
        base_name = f"{rng.choice(BRANDS)} {product_name}"
        used_names[base_name] = used_names.get(base_name, 0) + 1
        name = base_name
        if used_names[base_name] > 1:
            name = f"{base_name} v{used_names[base_name]}"
        maximum = 260 if category == "Electronics" else 30
        supplier = rng.choice(suppliers_by_category[category])
        products.append(
            {
                "sku": f"SKU-{10001 + index}",
                "name": name,
                "category": category,
                "price": round(rng.uniform(1.5, maximum), 2),
                "supplier": supplier["id"],
            }
        )

    inventory = []
    sample_size = min(14, len(products))
    for store in stores:
        for product in rng.sample(products, sample_size):
            inventory.append(
                {
                    "store": store["id"],
                    "sku": product["sku"],
                    "qty": rng.choice([0, 0, 3, 8, 12, 25, 40]),
                }
            )

    incidents = []
    incident_ids_by_supplier = {supplier["id"]: [] for supplier in suppliers}
    incident_type_names = list(INCIDENT_TYPES)
    incident_count = 30 * scale
    for index in range(incident_count):
        supplier = rng.choice(suppliers)
        incident_type = rng.choice(incident_type_names)
        severity = rng.choice(["low", "medium", "high"])
        incident_id = f"INC-{index + 1:04d}"
        incident = {
            "id": incident_id,
            "supplier": supplier["id"],
            "type": incident_type,
            "severity": severity,
            "fresh": index >= incident_count * 3 // 4,
            "text": f"{incident_type.title()} affected {supplier['name']} at {severity} severity because {INCIDENT_TYPES[incident_type]}.",
        }
        incidents.append(incident)
        incident_ids_by_supplier[supplier["id"]].append(incident_id)

    product_by_sku = {product["sku"]: product for product in products}
    shipments = []
    shipment_count = 90 * scale
    for index in range(shipment_count):
        product = rng.choice(products)
        supplier_id = product["supplier"]
        status = rng.choices(
            ["delivered", "in_transit", "delayed"],
            weights=[0.5, 0.2, 0.3],
            k=1,
        )[0]
        supplier_incidents = incident_ids_by_supplier[supplier_id]
        if status == "delayed" and not supplier_incidents:
            status = "in_transit"
        detail = {
            "qty": rng.randint(20, 400),
            "eta_days": rng.randint(1, 6),
        }
        cause = None
        if status == "delayed":
            detail["delay_days"] = rng.randint(2, 9)
            cause = rng.choice(supplier_incidents)
        shipments.append(
            {
                "id": f"SHP-{index + 1:04d}",
                "sku": product["sku"],
                "supplier": supplier_id,
                "store": rng.choice(stores)["id"],
                "status": status,
                "detail": detail,
                "cause": cause,
                "fresh": index >= shipment_count * 3 // 4,
            }
        )

    opinions = [
        "good value and easy to use.",
        "the quality exceeded expectations.",
        "it worked well but the packaging was damaged.",
        "the item was acceptable for the price.",
        "delivery was quick and the product was fresh.",
        "the customer would not purchase it again.",
    ]
    reviews = []
    for index in range(80 * scale):
        product = rng.choice(products)
        text = f"Customer review of {product['name']}: {rng.choice(opinions)}"
        pii_roll = rng.random()
        if pii_roll < 0.12:
            text += f" Contact pat{rng.randint(10, 99)}@example.com."
        elif pii_roll < 0.24:
            text += f" Call 555-{rng.randint(1000, 9999):04d}."
        reviews.append(
            {
                "id": f"REV-{index + 1:04d}",
                "sku": product["sku"],
                "text": text,
            }
        )

    notes = []
    for index, store in enumerate(stores):
        notes.append(
            {
                "id": f"NOTE-{index + 1:04d}",
                "store": store["id"],
                "text": f"Operations note for {store['name']}: verify shelf counts before the evening pickup window.",
            }
        )

    policies = [
        {"id": policy_id, "title": title, "text": text}
        for policy_id, title, text in POLICIES
    ]

    return {
        "suppliers": suppliers,
        "stores": stores,
        "products": products,
        "inventory": inventory,
        "shipments": shipments,
        "incidents": incidents,
        "reviews": reviews,
        "notes": notes,
        "policies": policies,
        "scale": scale,
        "sup_by_id": sup_by_id,
    }


def _write_csv(path, rows):
    if not rows:
        return
    with open(path, "w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def write(data, folder):
    os.makedirs(folder, exist_ok=True)

    _write_csv(os.path.join(folder, "products.csv"), data["products"])
    _write_csv(os.path.join(folder, "stores.csv"), data["stores"])
    _write_csv(os.path.join(folder, "suppliers.csv"), data["suppliers"])
    _write_csv(os.path.join(folder, "inventory.csv"), data["inventory"])

    with open(os.path.join(folder, "shipments.json"), "w", encoding="utf-8") as stream:
        json.dump(data["shipments"], stream, indent=1)

    with open(os.path.join(folder, "incidents.txt"), "w", encoding="utf-8") as stream:
        for incident in data["incidents"]:
            stream.write(
                f"{incident['id']} | {incident['supplier']} | {incident['type']} | "
                f"fresh={incident['fresh']} | {incident['text']}\n"
            )

    with open(os.path.join(folder, "reviews.txt"), "w", encoding="utf-8") as stream:
        for review in data["reviews"]:
            stream.write(f"{review['id']} | {review['sku']} | {review['text']}\n")

    with open(os.path.join(folder, "notes.txt"), "w", encoding="utf-8") as stream:
        for note in data["notes"]:
            stream.write(f"{note['id']} | {note['store']} | {note['text']}\n")

    with open(os.path.join(folder, "policies.txt"), "w", encoding="utf-8") as stream:
        for policy in data["policies"]:
            stream.write(f"{policy['id']} | {policy['title']} | {policy['text']}\n")
