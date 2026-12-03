"""Token-aware construction and oldest-turn trimming for model messages."""

import json
import math
from typing import Any


class ContextBudgetError(ValueError):
    """Raised when fixed context cannot fit in the configured input budget."""


def count_tokens(text: str) -> int:
    """Estimate tokens as characters divided by four, rounded up."""
    return math.ceil(len(text) / 4)


def build_context(
    request: str,
    cfg: dict[str, Any],
    history: list[dict[str, Any]] | None = None,
    system_prompt: str | None = None,
    policy_snippet: str | None = None,
) -> dict[str, Any]:
    """Build model messages and trim oldest history turns to fit the input budget."""
    total_budget = int(cfg["context_budget_tokens"])
    reserve = int(cfg["reserve_output_tokens"])
    budget = total_budget - reserve
    if budget <= 0:
        raise ContextBudgetError("Context budget must exceed reserved output tokens.")
    if cfg.get("history_policy", "drop_oldest") != "drop_oldest":
        raise ValueError("Unsupported history policy")

    system_text = system_prompt if system_prompt is not None else cfg.get("system_prompt", "")
    policy_text = policy_snippet if policy_snippet is not None else cfg.get("policy_snippet", "")
    fixed_messages = []
    if system_text:
        fixed_messages.append({"role": "system", "content": system_text})
    if policy_text:
        fixed_messages.append({"role": "system", "content": f"Policy snippet:\n{policy_text}"})

    turns = _history_turns(history or [])
    if not turns or not _last_user_is_request(turns, request):
        turns.append([{"role": "user", "content": request}])

    while True:
        messages = fixed_messages + [message for turn in turns for message in turn]
        tokens_used = _messages_tokens(messages)
        if tokens_used < budget:
            break
        if len(turns) <= 1:
            raise ContextBudgetError("System prompt, policy, and request exceed the context budget.")
        turns.pop(0)

    headroom = (budget - tokens_used) / budget * 100
    return {
        "messages": messages,
        "tokens_used": tokens_used,
        "budget_tokens": budget,
        "headroom_percent": headroom,
    }


def _history_turns(history: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Group flat message history into user-started turns."""
    turns: list[list[dict[str, Any]]] = []
    for message in history:
        if message.get("role") == "user":
            turns.append([message])
        elif turns:
            turns[-1].append(message)
        else:
            turns.append([message])
    return turns


def _last_user_is_request(turns: list[list[dict[str, Any]]], request: str) -> bool:
    """Check whether history already ends with the current request."""
    for turn in reversed(turns):
        for message in reversed(turn):
            if message.get("role") == "user":
                return message.get("content") == request
    return False


def _messages_tokens(messages: list[dict[str, Any]]) -> int:
    """Estimate prompt tokens from message content characters."""
    character_count = sum(
        len(str(message.get("content") or ""))
        + len(json.dumps(message.get("tool_calls", []), ensure_ascii=False, default=str))
        for message in messages
    )
    return math.ceil(character_count / 4)
