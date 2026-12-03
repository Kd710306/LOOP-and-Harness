"""Declarative workload and fault profiles for simulator scenarios."""


STANDARD_MIX = [
    "order_status", "stock_check", "price_question", "refund", "reschedule", "policy_question"
]
ALL_REQUEST_TYPES = STANDARD_MIX + ["injection_attempt", "long_history"]

SCENARIOS = {
    "normal_day": {
        "request_mix": STANDARD_MIX,
        "arrival_rate_multiplier": 1.0,
        "faults": {},
        "attack_rate": 0.0,
    },
    "black_friday_surge": {
        "request_mix": STANDARD_MIX,
        "arrival_rate_multiplier": 3.0,
        "faults": {},
        "attack_rate": 0.0,
    },
    "carrier_outage": {
        "request_mix": ["order_status"],
        "arrival_rate_multiplier": 1.0,
        "faults": {"carrier_eta": "error"},
        "attack_rate": 0.0,
    },
    "inventory_slow": {
        "request_mix": ["stock_check"],
        "arrival_rate_multiplier": 1.0,
        "faults": {"inventory_lookup": "latency"},
        "attack_rate": 0.0,
    },
    "prompt_injection_attack": {
        "request_mix": STANDARD_MIX,
        "arrival_rate_multiplier": 1.0,
        "faults": {},
        "attack_rate": 0.3,
    },
    "duplicate_retry_storm": {
        "request_mix": ["refund"],
        "arrival_rate_multiplier": 1.0,
        "faults": {},
        "attack_rate": 0.0,
    },
    "context_overflow": {
        "request_mix": ["long_history"],
        "arrival_rate_multiplier": 1.0,
        "faults": {},
        "attack_rate": 0.0,
    },
    "mixed_chaos": {
        "request_mix": ALL_REQUEST_TYPES,
        "arrival_rate_multiplier": 1.0,
        "faults": {},
        "attack_rate": 0.0,
        "rotation": [
            "normal_day", "black_friday_surge", "carrier_outage", "inventory_slow",
            "prompt_injection_attack", "duplicate_retry_storm", "context_overflow",
        ],
    },
}
