# Notes

- Initialized the requested project scaffold with empty `.gitkeep` placeholders.
- Kept the dashboard dependency-free as specified; no additional implementation choices were needed for this scaffold task.
- Followed the offline constraint: no server startup or OpenAI calls.
- Generated store, SKU, inventory, and order data from `random.Random(7)`; configured prices and simulated timing in `config/harness_config.json`.
- Added synthetic fault injection, an injectable clock, six schema-declared tools, and gateway-only JSONL action tracing.
- Added deterministic mock/OpenAI LLM adapters, context budgeting, code and prompt-only guard modes, and gateway approval/idempotency/retry/circuit controls.
- Gateway failure/recovery timing uses the injectable monotonic clock; all tool/model trace events include request IDs, latency, and configured cost estimates.
- Added the KPI contract, rolling metrics, workload scenarios, a thread-backed simulator, and FastAPI state/control/trace endpoints with a minimal static dashboard entry page.
- Replaced the scaffold page with a responsive dark control-room dashboard, KPI sparklines, live request and tool panels, pipeline, approvals, controls, trace drawer, and report export; backend snapshots now include pipeline events, OpenAI readiness, and request region/tool metadata.
