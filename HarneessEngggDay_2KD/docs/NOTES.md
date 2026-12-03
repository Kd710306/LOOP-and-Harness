# Notes

- Chose a minimal runnable KPI module so `python -m eval.run_kpis` succeeds before scenario logic exists.
- Added `agent/tools.py` as the single tool-call shim and trace writer.
- Replaced `agent_config.json` with the exact architecture configuration requested.
- Chose `correct`, `iters`, `cost`, and `seconds` as model KPI outputs because the supplied rules define correctness, iterations, cost per iteration, and seconds per iteration.
- Added `architecture/predict.js` as a dependency-free CLI that loads the root config and prints predicted KPIs.
