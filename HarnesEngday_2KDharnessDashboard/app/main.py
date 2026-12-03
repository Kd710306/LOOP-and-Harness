"""FastAPI endpoints for the synthetic harness dashboard and controls."""

import asyncio
import json
import os
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles

from app.faults import FAULT_KINDS, TOOL_NAMES
from app.checks import run_all_checks
from app.flow_modes import FLOW_MODES, flow_snapshot
from app.gateway import Gateway
from app.llm import OpenAILLM
from app.metrics import Metrics
from app.scenarios import SCENARIOS
from app.settings import HARNESS_CONFIG
from app.simulator import Simulator
from app.tracer import Tracer


cfg: dict[str, Any] = dict(HARNESS_CONFIG)
tracer = Tracer()
gateway = Gateway(cfg, tracer)
simulator = Simulator(cfg, gateway, tracer)
metrics = Metrics(cfg, tracer, gateway)
_control_options = cfg["control_options"]
_control_keys = {
    "requests_per_minute", "mode", "flow_mode", "model", "guardrail_mode", "context_budget_tokens",
    "approval_threshold_usd", "tool_retries", "circuit_enabled", "idempotency_enabled",
    "window_seconds", "scenario",
    "loop_max_iterations", "loop_budget_usd", "loop_stuck_count", "loop_streak", "loop_repairs", "loop_verify",
}
app = FastAPI(title="Walmart Harness Control Room")
app.state.config = cfg
app.state.tracer = tracer
app.state.gateway = gateway
app.state.simulator = simulator
app.state.metrics = metrics


@app.get("/api/state")
def get_state() -> dict[str, Any]:
    """Return a dashboard snapshot with KPIs, tools, requests, and approvals."""
    snapshot = metrics.snapshot()
    events = tracer.snapshot_events()
    flow = flow_snapshot(cfg.get("flow_mode", FLOW_MODES[0]))
    recent_requests = simulator.requests[-50:]
    latencies = [float(request.get("latency", 0.0)) for request in recent_requests]
    flow["seconds_per_request"] = sum(latencies) / len(latencies) if latencies else flow["seconds_per_request"]
    flow["tool_success"] = snapshot["kpis"]["Tool success rate"]["value"]
    flow["partial_results"] = sum(
        request.get("status") in {"error", "capped", "stuck"} for request in recent_requests
    )
    return {
        "config": _public_config(),
        "kpis": snapshot["kpis"],
        "loop_kpis": snapshot["loop_kpis"],
        "verdict": snapshot["verdict"],
        "tools": snapshot["tools"],
        "gauges": snapshot["gauges"],
        "simulator": simulator.snapshot(),
        "flow": flow,
        "openai": {
            "key_missing": not bool(os.getenv("OPENAI_API_KEY")),
            "calls_used": getattr(simulator._active_llm, "call_count", 0),
            "calls_cap": cfg.get("max_openai_calls", 0),
        },
        "requests": recent_requests,
        "guard_events": [event for event in events if event.get("layer") in {"input", "output"}][-50:],
        "approval_events": [event for event in events if event.get("layer") == "approval"][-50:],
        "pipeline_events": events[-1000:],
        "pending_approvals": [item for item in gateway.pending_approvals if item["status"] == "pending"],
    }


@app.get("/api/stream")
async def stream_state() -> StreamingResponse:
    """Push a fresh JSON dashboard snapshot once per second using SSE."""
    async def events():
        """Yield event-stream frames until the client disconnects."""
        while True:
            yield f"data: {json.dumps(get_state(), ensure_ascii=False)}\n\n"
            await asyncio.sleep(1)

    return StreamingResponse(events(), media_type="text/event-stream")


@app.post("/api/control")
def control(payload: dict[str, Any]) -> dict[str, Any]:
    """Start, pause, reset, or update one validated live control value."""
    if set(payload) == {"action"}:
        action = payload["action"]
        if action == "start":
            result = simulator.start()
            if result["status"] == "error":
                _control_event("start_refused")
                raise HTTPException(status_code=400, detail=result["message"])
        elif action == "pause":
            result = simulator.pause()
        elif action == "reset":
            cfg.clear()
            cfg.update(HARNESS_CONFIG)
            simulator.requests_per_minute = cfg["requests_per_minute"]
            simulator.reset()
            metrics.reset()
            result = {"status": "reset"}
        else:
            raise HTTPException(status_code=400, detail="Unsupported action.")
        _control_event(action)
        return {**result, "config": _public_config()}

    if set(payload) != {"set"} or not isinstance(payload["set"], dict) or len(payload["set"]) != 1:
        raise HTTPException(status_code=400, detail="Provide one action or one setting.")
    key, value = next(iter(payload["set"].items()))
    if key not in _control_keys or not _valid_setting(key, value):
        raise HTTPException(status_code=400, detail="Unknown setting or value is not allowed.")
    if key == "scenario":
        simulator.set_scenario(value)
    else:
        cfg[key] = value
        if key == "loop_max_iterations":
            cfg["max_iterations"] = value
        if key == "mode":
            simulator.pause()
            simulator._active_llm = None
        if key == "model":
            cfg["openai_model"] = value
            if isinstance(simulator._active_llm, OpenAILLM):
                simulator._active_llm.model = value
        if key == "requests_per_minute":
            simulator.requests_per_minute = value
    _control_event("setting_updated", setting=key)
    return {"status": "updated", "config": _public_config()}


@app.post("/api/fault")
def set_tool_fault(payload: dict[str, Any]) -> dict[str, str]:
    """Apply a selected tool fault, or clear its scenario override with none."""
    tool = payload.get("tool")
    kind = payload.get("kind")
    if tool not in TOOL_NAMES or kind not in FAULT_KINDS:
        raise HTTPException(status_code=400, detail="Unknown tool or fault kind.")
    simulator.set_fault(tool, kind)
    _control_event("fault_changed", layer="fault", tool=tool)
    return {"tool": tool, "kind": kind}


@app.post("/api/approve")
def approve(payload: dict[str, Any]) -> dict[str, Any]:
    """Approve and execute one pending approval item."""
    return _resolve_approval(payload, approved=True)


@app.post("/api/reject")
def reject(payload: dict[str, Any]) -> dict[str, Any]:
    """Reject one pending approval item without executing its tool."""
    return _resolve_approval(payload, approved=False)


@app.get("/api/trace/{request_id}")
def get_trace(request_id: str) -> dict[str, Any]:
    """Return every recorded trace event for one request identifier."""
    events = [event for event in tracer.snapshot_events() if event.get("request_id") == request_id]
    return {"request_id": request_id, "events": events}


@app.get("/api/models")
def get_models() -> dict[str, list[str]]:
    """Return model names from the OPENAI_MODELS environment variable."""
    api_key = os.getenv("OPENAI_API_KEY", "")
    models = [
        item.strip()
        for item in os.getenv("OPENAI_MODELS", "").split(",")
        if item.strip() and (not api_key or api_key not in item)
    ]
    return {"models": models}


@app.post("/api/checks")
def run_checks() -> dict[str, Any]:
    """Run the isolated Stage 7 checks suite and return its results."""
    return run_all_checks()


def _resolve_approval(payload: dict[str, Any], approved: bool) -> dict[str, Any]:
    """Resolve an approval by ID and return its result and current queue."""
    approval_id = payload.get("approval_id")
    if not isinstance(approval_id, str) or not approval_id:
        raise HTTPException(status_code=400, detail="approval_id is required.")
    result = gateway.resolve_approval(approval_id, approved, uuid.uuid4().hex)
    if result["status"] == "not_found":
        raise HTTPException(status_code=404, detail="Pending approval was not found.")
    return {
        "result": result,
        "pending_approvals": [item for item in gateway.pending_approvals if item["status"] == "pending"],
    }


def _valid_setting(key: str, value: Any) -> bool:
    """Validate a control value against its configured allowed list."""
    if key == "scenario":
        return isinstance(value, str) and value in SCENARIOS
    allowed = _control_options.get(key)
    if key == "flow_mode":
        allowed = list(FLOW_MODES)
    if key == "model":
        allowed = _model_options()
    if not allowed:
        return False
    if isinstance(allowed[0], bool):
        return isinstance(value, bool) and value in allowed
    if isinstance(allowed[0], (int, float)):
        return isinstance(value, (int, float)) and not isinstance(value, bool) and value in allowed
    return isinstance(value, str) and value in allowed


def _model_options() -> list[str]:
    """Use environment-provided models when present, else configured options."""
    environment_models = get_models()["models"]
    return environment_models or list(cfg.get("openai_models", []))


def _public_config() -> dict[str, Any]:
    """Return a copy of runtime configuration with credential-like keys omitted."""
    return {key: value for key, value in cfg.items() if "key" not in key.casefold()}


def _control_event(action: str, layer: str = "control", tool: str | None = None, **details: Any) -> None:
    """Trace one redacted API control decision."""
    tracer.record(
        action,
        {
            "request_id": uuid.uuid4().hex,
            "layer": layer,
            "tool": tool,
            "action": action,
            "latency": 0.0,
            "cost": 0.0,
            **details,
        },
    )


WEB_DIR = Path(__file__).resolve().parents[1] / "web"
app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
