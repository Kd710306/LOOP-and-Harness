"""Minimal KPI runner for the training lab."""

from __future__ import annotations

import json


def collect_kpis() -> dict[str, int]:
    return {"scenarios_run": 0, "exceptions_resolved": 0}


def main() -> int:
    print(json.dumps(collect_kpis(), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
