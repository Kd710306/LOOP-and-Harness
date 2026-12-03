"""Made-up Walmart pickup orders and stock.
• Nothing here is real data."""

LATE_MIN = 30

ORDERS = {
    "P-2001": {"customer": "Asha", "item": "Strawberries 1-lb", "sku": "S-STRAW", "price": 4.48, "fee": 3.00, "late_min": 0},
    "P-2002": {"customer": "Ben", "item": "Bluetooth speaker", "sku": "S-SPEAK", "price": 39.88, "fee": 5.99, "late_min": 45},
    "P-2003": {"customer": "Carla", "item": "55-inch TV", "sku": "S-TV55", "price": 248.00, "fee": 9.99, "late_min": 75},
    "P-2004": {"customer": "Dev", "item": "Whole milk 1-gal", "sku": "S-MILK", "price": 3.58, "fee": 3.00, "late_min": 10},
    "P-2005": {"customer": "Emma", "item": "Rotisserie chicken", "sku": "S-CHICK", "price": 4.98, "fee": 3.00, "late_min": 50},
    "P-2006": {"customer": "Farid", "item": "Cordless vacuum", "sku": "S-VAC", "price": 129.99, "fee": 7.99, "late_min": 20},
    "P-2007": {"customer": "Gina", "item": "Paper towels 6-pack", "sku": "S-PTOW", "price": 9.48, "fee": 3.00, "late_min": 35},
    "P-2008": {"customer": "Hari", "item": "Bananas 3-lb bag", "sku": "S-BANA", "price": 2.12, "fee": 3.00, "late_min": 0},
    "P-2009": {"customer": "Iris", "item": "Office chair", "sku": "S-CHAIR", "price": 119.00, "fee": 9.99, "late_min": 90},
    "P-2010": {"customer": "Jon", "item": "Dog food 30-lb", "sku": "S-DOGF", "price": 22.47, "fee": 4.99, "late_min": 60},
}

SUBSTITUTES = {
    "S-STRAW": "S-BLUEB",
    "S-SPEAK": "S-SPEAK2",
    "S-TV55": "S-TV50",
    "S-MILK": "S-MILK2",
    "S-CHICK": "S-CHICK2",
    "S-VAC": "S-VAC2",
    "S-PTOW": "S-PTOW2",
    "S-BANA": "S-BANA2",
    "S-CHAIR": "S-CHAIR2",
    "S-DOGF": "S-DOGF2",
}

STOCK = {
    "S-BLUEB": 12,
    "S-SPEAK2": 0,
    "S-TV50": 0,
    "S-MILK2": 20,
    "S-CHICK2": 0,
    "S-VAC2": 4,
    "S-PTOW2": 15,
    "S-BANA2": 0,
    "S-CHAIR2": 0,
    "S-DOGF2": 6,
}
