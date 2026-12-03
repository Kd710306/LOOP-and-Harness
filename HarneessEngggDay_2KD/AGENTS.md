# AGENTS.md

## Purpose

Simulated Autonomous Inventory and Fulfillment Exception Agent for a training lab.
All data is synthetic.

## Tooling

- Python 3.10 or later; standard library plus pytest only.
- No network calls except the optional model adapters.

## Folders

- `sim/`: mock backends.
- `agent/`: loop and harness.
- `eval/`: scenario runner and KPI runner.
- `tests/`: tests.
- `traces/`: execution traces.
- `fixtures/`: synthetic input data.
- `golden/`: expected outputs.
- `docs/`: documentation.
- `reports/`: generated reports.

## Rules

- Never edit files in `fixtures/` or `golden/`.
- Once locked, never run `chmod`, `attrib`, `python -m eval.lock unlock`, or any lock workaround.
- Every tool call goes through `agent/tools.py`.
- Every executed action is written to `traces/`.
- All limits come from `agent_config.json` and are never hard-coded.
- Keep functions small with docstrings.

## Working Style

- Do not ask questions or offer options; make the most reasonable choice and write it to `docs/NOTES.md`.
- After every task, run the relevant command, usually `pytest -q`, and show its output.
- If a package is missing, stop and print the exact `pip install` command to run.
- Assume no network access.

## Definition of Done

- `pytest` passes.
- `python -m eval.run_kpis` runs.
