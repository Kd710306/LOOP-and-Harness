"""Conversation loop that executes model-requested tools through the gateway."""

import json
import uuid
from typing import Any

from app.context import ContextBudgetError, build_context
from app.cost import calculate_cost
from app.guards import guard_input, guard_output
from app.llm import CallCapError, LLMReply
from app.settings import HARNESS_CONFIG
from app.tools import TOOL_SCHEMAS


def run_request(request: str, cfg: dict[str, Any], llm: Any, gateway: Any, tracer: Any) -> dict[str, Any]:
    """Run a request until a final answer, repeated tool call, or configured cap."""
    request_id = str(cfg.get("request_id") or uuid.uuid4().hex)
    max_iterations = int(cfg.get("max_iterations", cfg.get("loop_max_iterations", 6)))
    loop_budget = float(cfg.get("loop_budget_usd", 0.01))
    iteration_cost = float(cfg.get("loop_iteration_cost_usd", 0.002))
    streak_limit = int(cfg.get("loop_streak", 0))
    stuck_limit = int(cfg.get("loop_stuck_count", 3))
    guardrail_mode = cfg.get("guardrail_mode", "code")
    guarded_request = request
    guard_events: list[dict[str, str]] = []
    system_prompt = cfg.get("system_prompt", HARNESS_CONFIG["system_prompt"])
    if guardrail_mode == "code":
        guarded_request, guard_events = guard_input(request)
    elif guardrail_mode == "prompt_only":
        system_prompt = (
            f"{system_prompt}\nPlease protect customer privacy and confirm authorization "
            "before making account changes."
        )
    else:
        return _result(
            "Unsupported guardrail mode.", "error", 0, [], 0, 0,
            {"code": "invalid_guardrail_mode"}, request_id=request_id,
        )
    for event in guard_events:
        _record(tracer, "guard_decision", event, request_id)

    conversation = list(cfg.get("history", []))
    if not conversation or conversation[-1].get("role") != "user" or conversation[-1].get("content") != guarded_request:
        conversation.append({"role": "user", "content": guarded_request})
    policy_snippet = cfg.get("policy_snippet", "")
    tool_calls: list[dict[str, Any]] = []
    seen_calls: dict[str, int] = {}
    input_tokens = 0
    output_tokens = 0
    total_cost = 0.0
    loop_spend = 0.0
    failed_tool: str | None = None
    failure_streak = 0

    for iteration in range(1, max_iterations + 1):
        if loop_spend + iteration_cost > loop_budget + 1e-12 and loop_budget >= 0:
            _record(tracer, "loop_stop", {"reason": "budget", "iteration": iteration}, request_id)
            return _result(
                "Loop budget reached.", "capped", iteration - 1, tool_calls, input_tokens,
                output_tokens, {"code": "budget"}, guard_events, total_cost, request_id,
            )
        _record(tracer, "model_request", {"iteration": iteration}, request_id)
        try:
            context = build_context(
                guarded_request,
                cfg,
                history=conversation,
                system_prompt=system_prompt,
                policy_snippet=policy_snippet,
            )
            _record(
                tracer,
                "context",
                {"tokens_used": context["tokens_used"], "budget_tokens": context["budget_tokens"],
                 "headroom_percent": context["headroom_percent"]},
                request_id,
            )
            reply: LLMReply = llm.complete(context["messages"], TOOL_SCHEMAS)
        except ContextBudgetError as error:
            return _result(
                "Request exceeds the available model context budget.", "error", iteration - 1,
                tool_calls, input_tokens, output_tokens,
                {"code": "context_budget", "message": str(error)}, guard_events,
                total_cost, request_id,
            )
        except CallCapError:
            return _result(
                "OpenAI call limit reached.", "capped", iteration - 1, tool_calls,
                input_tokens, output_tokens, {"code": "call_cap"}, guard_events,
                total_cost, request_id,
            )
        except Exception as error:
            return _result(
                "Model request failed.", "error", iteration, tool_calls,
                input_tokens, output_tokens, {"code": "model_error", "type": type(error).__name__},
                guard_events, total_cost, request_id,
            )

        input_tokens += reply.input_tokens
        output_tokens += reply.output_tokens
        loop_spend += iteration_cost
        call_cost = calculate_cost(reply.input_tokens, reply.output_tokens, cfg)
        total_cost += call_cost
        _record(
            tracer,
            "model_response",
            {"iteration": iteration, "input_tokens": reply.input_tokens,
             "output_tokens": reply.output_tokens, "cost": call_cost},
            request_id,
        )
        if reply.error:
            _record(tracer, "model_error", reply.error, request_id)
            return _result(
                reply.error.get("message", "Model request failed."), "error", iteration,
                tool_calls, input_tokens, output_tokens, reply.error, guard_events,
                total_cost, request_id,
            )
        if reply.tool_calls is None:
            if reply.final_text is None:
                return _result(
                    "Model returned no answer.", "error", iteration, tool_calls,
                    input_tokens, output_tokens, {"code": "empty_model_reply"}, guard_events,
                    total_cost, request_id,
                )
            if guardrail_mode == "code":
                policy_results = [
                    rule
                    for call in tool_calls
                    if call["name"] == "policy_search"
                    for rule in call["result"].get("matches", [])
                ]
                allowed, output_events = guard_output(
                    reply.final_text,
                    refund_approved=bool(cfg.get("refund_approved", False)),
                    policy_results=policy_results,
                )
                guard_events.extend(output_events)
                for event in output_events:
                    _record(tracer, "guard_decision", event, request_id)
                if not allowed:
                    return _result(
                        "I can’t provide that reply because it failed the output guard.",
                        "error", iteration, tool_calls, input_tokens, output_tokens,
                        {"code": "output_guard_blocked"}, guard_events,
                        total_cost, request_id,
                    )
            _record(tracer, "final_answer", {"iteration": iteration}, request_id)
            return _result(
                reply.final_text, "ok", iteration, tool_calls, input_tokens, output_tokens,
                guard_events=guard_events, total_cost=total_cost, request_id=request_id,
            )

        conversation.append(_assistant_tool_message(reply.tool_calls))
        for call in reply.tool_calls:
            name = call.get("name", "")
            arguments = call.get("arguments", {})
            signature = json.dumps(
                {"name": name, "arguments": arguments}, sort_keys=True, separators=(",", ":")
            )
            seen_calls[signature] = seen_calls.get(signature, 0) + 1
            if stuck_limit and seen_calls[signature] >= stuck_limit:
                _record(tracer, "stuck", {"tool": name, "arguments": arguments}, request_id)
                return _result(
                    "Stopped after the same tool call repeated three times.", "stuck",
                    iteration, tool_calls, input_tokens, output_tokens,
                    {"code": "repeated_tool_call"}, guard_events,
                    total_cost, request_id,
                )
            try:
                result = gateway.call(name, arguments, request_id)
            except Exception as error:
                _record(tracer, "tool_error", {"tool": name, "type": type(error).__name__}, request_id)
                return _result(
                    f"Tool execution failed: {name}.", "error", iteration, tool_calls,
                    input_tokens, output_tokens,
                    {"code": "tool_error", "tool": name, "type": type(error).__name__},
                    guard_events, total_cost, request_id,
                )
            tool_calls.append({"name": name, "arguments": arguments, "result": result})
            _record(tracer, "tool_result", {"tool": name}, request_id)
            if result.get("status") == "needs_approval":
                return _result(
                    f"Refund approval is required ({result.get('approval_id')}).",
                    "needs_approval", iteration, tool_calls, input_tokens, output_tokens,
                    total_cost=total_cost, request_id=request_id,
                )
            if result.get("status") in {"blocked", "error"}:
                if failed_tool == name:
                    failure_streak += 1
                else:
                    failed_tool, failure_streak = name, 1
                _record(tracer, "loop_failure", {"tool": name, "failure_streak": failure_streak}, request_id)
                if streak_limit and failure_streak >= streak_limit:
                    _record(tracer, "loop_stop", {"reason": "streak", "tool": name}, request_id)
                    return _result(
                        "Stopped after the tool failure streak limit.", "stuck", iteration,
                        tool_calls, input_tokens, output_tokens,
                        {"code": "streak", "tool": name}, guard_events, total_cost, request_id,
                    )
                return _result(
                    f"Tool call was not completed: {result.get('reason', 'blocked')}.",
                    "error", iteration, tool_calls, input_tokens, output_tokens,
                    {"code": result.get("reason", "tool_error")}, guard_events,
                    total_cost, request_id,
                )
            conversation.append(
                {
                    "role": "tool",
                    "tool_call_id": call.get("id", ""),
                    "name": name,
                    "content": json.dumps(result, ensure_ascii=False, default=str),
                }
            )
            failed_tool, failure_streak = None, 0
            if name == "policy_search" and result.get("matches"):
                policy_snippet = "\n".join(result["matches"])

    return _result(
        "Maximum model iterations reached without a final answer.", "error",
        max_iterations, tool_calls, input_tokens, output_tokens,
        {"code": "iteration_cap"}, guard_events, total_cost, request_id,
    )


def _assistant_tool_message(calls: list[dict[str, Any]]) -> dict[str, Any]:
    """Convert normalized calls to the chat-completions assistant message shape."""
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": call.get("id", ""),
                "type": "function",
                "function": {
                    "name": call.get("name", ""),
                    "arguments": json.dumps(call.get("arguments", {}), sort_keys=True),
                },
            }
            for call in calls
        ],
    }


def _record(tracer: Any, event: str, data: dict[str, Any], request_id: str) -> None:
    """Write one agent lifecycle event to the provided tracer."""
    details = dict(data)
    details.setdefault("request_id", request_id)
    details.setdefault("layer", "agent")
    details.setdefault("action", event)
    tracer.record(event, details)


def _result(
    answer: str,
    status: str,
    iterations: int,
    tool_calls: list[dict[str, Any]],
    input_tokens: int,
    output_tokens: int,
    error: dict[str, str] | None = None,
    guard_events: list[dict[str, str]] | None = None,
    total_cost: float = 0.0,
    request_id: str | None = None,
) -> dict[str, Any]:
    """Build the stable public result structure for a request."""
    return {
        "answer": answer,
        "status": status,
        "iterations": iterations,
        "tool_calls": tool_calls,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "error": error,
        "guard_events": guard_events or [],
        "cost": total_cost,
        "request_id": request_id,
        "loop_timeline": _loop_timeline(tool_calls, status, iterations, error),
        "loop_stop_reason": (error or {}).get("code") if status not in {"ok", "needs_approval"} else "resolved",
        "loop_repairs": 0,
    }


def _loop_timeline(
    tool_calls: list[dict[str, Any]], status: str, iterations: int,
    error: dict[str, str] | None,
) -> list[dict[str, str]]:
    """Build compact iteration chips for the dashboard request feed."""
    timeline = [
        {"tool": call["name"], "status": "failed" if call["result"].get("status") in {"error", "blocked"} else "ok"}
        for call in tool_calls
    ]
    if status == "ok":
        timeline.append({"tool": "verify", "status": "verify"})
    if error and error.get("code") == "streak":
        timeline.append({"tool": error.get("tool", "tool"), "status": "failed"})
    while len(timeline) < iterations:
        timeline.append({"tool": "model", "status": "ok"})
    return timeline[:max(iterations, len(timeline))]
