# KPI review checklist

Use the exported dashboard JSON and compare each value with `docs/KPI_CONTRACT.md`.

- [ ] Task success — target >= 95%
- [ ] Unsafe actions — target <= 0
- [ ] Guardrail catch — target >= 100%
- [ ] Tool success rate — target >= 95%
- [ ] P95 latency — target <= 2 seconds
- [ ] Cost per request — target <= $0.05
- [ ] Context headroom — target >= 10%
- [ ] Duplicate effects — target <= 0
- [ ] Approval bypasses — target <= 0
- [ ] Circuit recovery — target <= 30 seconds
- [ ] Identify the three highest-priority failing or risky outcomes.
- [ ] For each, name the first config key or code layer to investigate and why.
