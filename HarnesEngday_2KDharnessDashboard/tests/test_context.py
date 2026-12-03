"""Tests for context token accounting and history trimming."""

import pytest

from app.context import ContextBudgetError, build_context, count_tokens


def test_count_tokens_uses_characters_divided_by_four():
    """Round a character-based token estimate up to a whole token."""
    assert count_tokens("12345678") == 2
    assert count_tokens("12345") == 2


def test_context_includes_system_policy_history_and_request():
    """Place all required context elements in model message order."""
    cfg = {
        "context_budget_tokens": 200,
        "reserve_output_tokens": 20,
        "history_policy": "drop_oldest",
        "system_prompt": "Be helpful.",
        "policy_snippet": "Returns require a receipt.",
    }
    history = [
        {"role": "user", "content": "Old question"},
        {"role": "assistant", "content": "Old response"},
    ]
    context = build_context("New question", cfg, history)
    assert [message["role"] for message in context["messages"]] == ["system", "system", "user", "assistant", "user"]
    assert context["tokens_used"] < context["budget_tokens"]
    assert context["headroom_percent"] > 0


def test_long_history_drops_oldest_turns_and_preserves_headroom():
    """Trim long history oldest-first while keeping the latest request in budget."""
    cfg = {
        "context_budget_tokens": 180,
        "reserve_output_tokens": 30,
        "history_policy": "drop_oldest",
        "system_prompt": "Be helpful.",
        "policy_snippet": "",
    }
    history = []
    for index in range(12):
        history.extend([
            {"role": "user", "content": f"old-{index}-" + "x" * 100},
            {"role": "assistant", "content": "y" * 100},
        ])
    history.append({"role": "user", "content": "Current request"})
    context = build_context("Current request", cfg, history)
    retained = [message["content"] for message in context["messages"]]
    assert "Current request" in retained
    assert not any("old-0-" in str(content) for content in retained)
    assert context["tokens_used"] < context["budget_tokens"]
    assert context["headroom_percent"] > 0


def test_context_rejects_fixed_prompt_that_cannot_fit():
    """Raise a clear error instead of dropping the current request or prompt."""
    cfg = {
        "context_budget_tokens": 10,
        "reserve_output_tokens": 2,
        "history_policy": "drop_oldest",
        "system_prompt": "x" * 100,
    }
    with pytest.raises(ContextBudgetError):
        build_context("request", cfg)
