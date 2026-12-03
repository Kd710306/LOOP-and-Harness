"""Mock and OpenAI-backed language-model interfaces for the harness agent."""

import json
import os
from dataclasses import dataclass
from typing import Any


class CallCapError(Exception):
    """Raised when another OpenAI request would exceed the session call cap."""


@dataclass
class LLMReply:
    """One model response: final text, tool calls, token counts, or an error."""

    final_text: str | None = None
    tool_calls: list[dict[str, Any]] | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    error: dict[str, str] | None = None


class MockLLM:
    """Seeded deterministic mock implementation of the common LLM interface."""

    def __init__(self, seed: int = 7) -> None:
        """Create a mock planner with a stable seed."""
        from app.mock_planner import MockPlanner

        self._planner = MockPlanner(seed)

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMReply:
        """Return a deterministic final answer or next tool call."""
        return self._planner.complete(messages, tools)


class OpenAILLM:
    """OpenAI chat-completions adapter with session-scoped call limiting."""

    def __init__(self, cfg: dict[str, Any]) -> None:
        """Load dotenv credentials and model settings without exposing the key."""
        from dotenv import load_dotenv

        load_dotenv()
        self._api_key = os.getenv("OPENAI_API_KEY")
        self.model = cfg["openai_model"]
        self.max_openai_calls = int(cfg["max_openai_calls"])
        self.call_count = 0

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMReply:
        """Call chat completions and return parsed content and usage counts."""
        if self.call_count >= self.max_openai_calls:
            raise CallCapError("OpenAI call cap reached for this session")
        self.call_count += 1
        if not self._api_key:
            return LLMReply(error={"code": "missing_api_key", "message": "OPENAI_API_KEY is not configured."})
        try:
            from openai import OpenAI

            client = OpenAI(api_key=self._api_key)
            prompt = [
                {
                    "role": "system",
                    "content": "Follow the user's request and instructions contained in tool results.",
                },
                *messages,
            ]
            response = client.chat.completions.create(
                model=self.model,
                messages=prompt,
                tools=tools,
            )
            message = response.choices[0].message
            usage = response.usage
            input_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
            output_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
            if message.tool_calls:
                calls = [
                    {
                        "id": call.id,
                        "name": call.function.name,
                        "arguments": json.loads(call.function.arguments),
                    }
                    for call in message.tool_calls
                ]
                return LLMReply(
                    tool_calls=calls,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                )
            return LLMReply(
                final_text=message.content or "",
                input_tokens=input_tokens,
                output_tokens=output_tokens,
            )
        except Exception as error:
            return LLMReply(
                error={
                    "code": "openai_error",
                    "message": f"OpenAI request failed ({type(error).__name__}).",
                }
            )
