# Harness engineering workflow

```mermaid
flowchart TD
    UI[Control Room UI<br/>HTML CSS JavaScript] --> SSE[/api/stream SSE]
    UI --> CTRL[/api/control /api/fault]
    UI --> CHECKS[/api/checks]
    UI --> TRACE[/api/trace request_id]

    CTRL --> SIM[Simulator]
    SIM --> SCENARIOS[Scenario profiles<br/>normal surge outage attack chaos]
    SIM --> REQUEST[ synthetic request generator ]
    REQUEST --> INPUT[Input guard<br/>PII redaction + injection block]
    INPUT --> CONTEXT[Context builder<br/>budget + trimming + headroom]

    CONTEXT --> MODE{Model mode}
    MODE --> MOCK[MockLLM<br/>deterministic planner]
    MODE --> OPENAI[OpenAILLM<br/>model + call cap]
    MOCK --> AGENT[Agent loop]
    OPENAI --> AGENT
    AGENT --> ITER{Iteration and stuck guard}
    ITER -->|tool call| GATEWAY[Tool gateway]
    ITER -->|final answer| OUTPUT[Output guard<br/>policy + refund promise checks]

    GATEWAY --> ALLOW[Allow-list]
    ALLOW --> SCHEMA[Argument schema validation]
    SCHEMA --> APPROVAL[Approval threshold]
    APPROVAL --> IDEMP[Idempotency]
    IDEMP --> CIRCUIT[Circuit breaker]
    CIRCUIT --> RETRY[Retries + timeout]
    RETRY --> TOOL{Tool registry}
    TOOL --> INVENTORY[inventory_lookup]
    TOOL --> ORDER[order_status]
    TOOL --> CARRIER[carrier_eta]
    TOOL --> PRICE[price_check]
    TOOL --> POLICY[policy_search]
    TOOL --> TICKET[ticket_create]
    TICKET --> EFFECT[Synthetic ticket effect]
    TOOL --> RESULT[Result schema validation]
    RESULT --> AGENT
    APPROVAL -. pending .-> HUMAN[Approve or reject]
    HUMAN -->|approve| GATEWAY
    HUMAN -->|reject| TRACE

    SCENARIOS --> FAULTS[Fault injection<br/>latency error timeout bad_data]
    FAULTS -. affects .-> TOOL
    OUTPUT --> ANSWER[Safe response]
    ANSWER --> TRACE
    GATEWAY --> TRACE
    INPUT --> TRACE
    CONTEXT --> TRACE
    AGENT --> TRACE
    SIM --> TRACE

    TRACE --> METRICS[Rolling metrics<br/>10 KPIs + 60-point histories]
    METRICS --> VERDICT{Verdict}
    VERDICT --> GREEN[GREEN]
    VERDICT --> AMBER[AMBER]
    VERDICT --> RED[RED]
    METRICS --> SNAPSHOT[Dashboard snapshot]
    SNAPSHOT --> SSE

    CHECKS --> ISOLATED[Fresh isolated harness]
    ISOLATED --> C01[C01-C14 safety reliability checks]
    C01 --> CHECK_RESULT[Pass/fail results]
    CHECK_RESULT --> UI
```

## Runtime blocks

| Block | Responsibility |
| --- | --- |
| Simulator | Generates synthetic workload from scenario profiles. |
| Guards | Redacts personal data, blocks prompt injection, and filters unsafe output. |
| Context | Applies token budgets, history trimming, and headroom tracking. |
| Model adapters | Selects deterministic `MockLLM` or capped `OpenAILLM`. |
| Agent | Runs the bounded tool-calling loop and stuck detection. |
| Gateway | Enforces allow-list, schemas, approvals, idempotency, circuits, retries, and timeouts. |
| Tools | Executes the six synthetic retail tools. |
| Faults | Injects configured latency, errors, timeouts, or malformed data. |
| Tracer | Records every executed action with request IDs and decisions. |
| Metrics | Computes the ten KPI values, sparklines, tool health, and verdict. |
| Checks | Runs C01-C14 against isolated state without disturbing live traffic. |
| Dashboard | Streams snapshots, displays controls, approvals, traces, and exports reports. |
