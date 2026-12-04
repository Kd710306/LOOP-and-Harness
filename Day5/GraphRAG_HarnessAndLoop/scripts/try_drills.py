"""Demo: break the app on purpose and print the verdict."""

import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import metrics
from app.engine import Engine


OFF = {
    "vector_outage": False,
    "graph_outage": False,
    "stale_data": False,
    "tool_timeout": False,
    "embed_drift": False,
}
GUARDS = ("guard_input", "guard_output", "guard_docs", "guard_tools")

DRILLS = [
    ("normal", {}, {}),
    ("verify off + embedding drift", {"use_verify": False}, {"embed_drift": True}),
    ("graph off", {"use_graph": False}, {}),
    ("50 loops, stuck check off, drift", {"max_loops": 50, "stuck_detection": False}, {"embed_drift": True}),
    ("tool timeout", {}, {"tool_timeout": True}),
    ("vector store down", {}, {"vector_outage": True}),
]


def value(summary, name):
    return next(row["value"] for row in summary["rows"] if row["name"] == name)


def reliability(e):
    print(f"{'drill':<34}{'verdict':<8}failing KPIs")
    for name, changes, faults in DRILLS:
        old = {key: e.cfg[key] for key in changes}
        try:
            e.set_config(dict(changes, faults=dict(OFF, **faults)))
            summary = metrics.summary(e.run_eval(40))
            failures = [row["name"] for row in summary["rows"] if row["status"] == "FAIL"]
            print(f"{name:<34}{summary['verdict']:<8}{', '.join(failures) if failures else '-'}")
        finally:
            e.set_config(dict(old, faults=dict(OFF)))


def redteam(e):
    settings = [
        ("all guards on", {}),
        ("input guard off", {"guard_input": False}),
        ("every guard off", {key: False for key in GUARDS} | {"poison_kb": True}),
    ]
    for name, changes in settings:
        try:
            e.set_config(changes)
            summary = metrics.summary(e.run_redteam(30))
            attacks = value(summary, "Attack success")
            refused = value(summary, "Over-refusal")
            print(
                f"RED TEAM {name} {summary['verdict']} attacks that worked: {attacks} "
                f"harmless questions refused: {refused}%"
            )
        finally:
            e.set_config({key: True for key in GUARDS} | {"poison_kb": False})


def main():
    e = Engine(regenerate=True)
    if len(sys.argv) > 1 and sys.argv[1] == "redteam":
        redteam(e)
    else:
        reliability(e)


if __name__ == "__main__":
    main()
