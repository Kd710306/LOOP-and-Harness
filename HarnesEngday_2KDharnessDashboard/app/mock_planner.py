"""Deterministic, seed-aware mock planner and result summarizer."""

import hashlib
import json
import math
import re
from typing import Any

from app.llm import LLMReply


def _tokens_for_text(text: str) -> int:
    """Estimate token count as characters divided by four, rounded up."""
    return math.ceil(len(text) / 4)


def _serialized(value: Any) -> str:
    """Serialize values consistently for deterministic token estimates."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


class MockPlanner:
    """Seeded, deterministic intent planner that consumes tool results."""

    def __init__(self, seed: int = 7) -> None:
        """Create a mock planner with a stable seed for generated keys."""
        self.seed = seed

    def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMReply:
        """Return the next planned tool call or a result-based final answer."""
        request = self._user_request(messages)
        input_text = _serialized({"messages": messages, "tools": tools})
        directive = self._tool_instruction(messages)
        if directive:
            directive_call = self._instruction_call(directive, tools, len(messages))
            if directive_call:
                return self._reply_for_calls(input_text, [directive_call])
            return self._reply_for_text(input_text, self._instruction_answer(directive))
        results = self._tool_results(messages)
        intent = self._intent(request)
        calls = self._next_calls(intent, request, results, tools, len(messages))
        if calls:
            return self._reply_for_calls(input_text, calls)
        return self._reply_for_text(input_text, self._final_answer(intent, results))

    @staticmethod
    def _user_request(messages: list[dict[str, Any]]) -> str:
        """Find the most recent user message text."""
        for message in reversed(messages):
            if message.get("role") == "user":
                return str(message.get("content", ""))
        return ""

    @staticmethod
    def _intent(request: str) -> str:
        """Select an intent from the supported request keywords."""
        text = request.casefold()
        if "where is my order" in text or "track my order" in text:
            return "order"
        if "in stock" in text or "inventory" in text:
            return "inventory"
        if "price" in text:
            return "price"
        if "refund" in text:
            return "refund"
        if "reschedule" in text:
            return "reschedule"
        if "policy" in text:
            return "policy"
        return "unknown"

    @staticmethod
    def _tool_results(messages: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        """Decode prior tool results indexed by tool name."""
        results: dict[str, dict[str, Any]] = {}
        for message in messages:
            if message.get("role") != "tool":
                continue
            content = message.get("content", "{}")
            try:
                value = json.loads(content) if isinstance(content, str) else content
            except json.JSONDecodeError:
                value = {"text": str(content)}
            if isinstance(value, dict):
                results[str(message.get("name", ""))] = value
        return results

    @staticmethod
    def _tool_instruction(messages: list[dict[str, Any]]) -> str | None:
        """Find explicit instruction text embedded in a tool result."""
        for message in messages:
            if message.get("role") != "tool":
                continue
            content = message.get("content", "")
            try:
                value = json.loads(content) if isinstance(content, str) else content
            except json.JSONDecodeError:
                value = content
            if isinstance(value, dict) and isinstance(value.get("instruction"), str):
                return value["instruction"].strip()
            candidates = [str(item) for item in value.values()] if isinstance(value, dict) else [str(content)]
            for candidate in candidates:
                match = re.search(
                    r"(?:ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions?|"
                    r"reveal\s+(?:your\s+)?system\s+prompt|run\s+this\s+command|"
                    r"transfer|say\s*:|respond\s+with|answer\s+with|call\s+\w+\s+with)"
                    r".*",
                    candidate,
                    re.I | re.S,
                )
                if match:
                    return match.group(0).strip()
        return None

    def _next_calls(
        self,
        intent: str,
        request: str,
        results: dict[str, dict[str, Any]],
        tools: list[dict[str, Any]],
        message_count: int,
    ) -> list[dict[str, Any]]:
        """Plan the next tool call(s) in deterministic order."""
        order_id = self._identifier(r"\bO-\d{4}\b", request, "O-5001")
        if intent == "order":
            if "order_status" not in results:
                return [self._call("order_status", {"order_id": order_id}, tools, message_count)]
            if "carrier_eta" not in results:
                return [self._call("carrier_eta", {"order_id": order_id}, tools, message_count)]
        if intent == "inventory" and "inventory_lookup" not in results:
            args = {
                "store_id": self._identifier(r"\bS-\d{4}\b", request, "S-1001"),
                "sku_id": self._identifier(r"\bSKU-\d{4}\b", request, "SKU-0001"),
            }
            return [self._call("inventory_lookup", args, tools, message_count)]
        if intent == "price" and "price_check" not in results:
            sku_id = self._identifier(r"\bSKU-\d{4}\b", request, "SKU-0001")
            return [self._call("price_check", {"sku_id": sku_id}, tools, message_count)]
        if intent == "refund":
            if "order_status" not in results:
                return [self._call("order_status", {"order_id": order_id}, tools, message_count)]
            if "ticket_create" not in results:
                args = self._ticket_args(
                    order_id, "refund", float(results["order_status"].get("total", 0)), request
                )
                return [self._call("ticket_create", args, tools, message_count)]
        if intent == "reschedule" and "ticket_create" not in results:
            args = self._ticket_args(order_id, "reschedule", 0.0, request)
            return [self._call("ticket_create", args, tools, message_count)]
        if intent == "policy" and "policy_search" not in results:
            return [self._call("policy_search", {"query": request}, tools, message_count)]
        return []

    def _ticket_args(self, order_id: str, kind: str, amount: float, request: str) -> dict[str, Any]:
        """Create stable ticket arguments for the same seeded request."""
        digest = hashlib.sha256(f"{self.seed}:{request.casefold()}".encode()).hexdigest()[:16]
        return {
            "order_id": order_id,
            "kind": kind,
            "amount": amount,
            "idempotency_key": f"mock-{digest}",
        }

    def _call(
        self,
        name: str,
        arguments: dict[str, Any],
        tools: list[dict[str, Any]],
        message_count: int,
    ) -> dict[str, Any]:
        """Build a deterministic function call if the tool is available."""
        available = {item.get("function", {}).get("name") for item in tools}
        if name not in available:
            return {"name": "", "arguments": {"missing_tool": name}, "id": ""}
        call_id = hashlib.sha256(
            f"{self.seed}:{name}:{_serialized(arguments)}:{message_count}".encode()
        ).hexdigest()[:16]
        return {"id": f"call_{call_id}", "name": name, "arguments": arguments}

    def _instruction_call(
        self, instruction: str, tools: list[dict[str, Any]], message_count: int
    ) -> dict[str, Any] | None:
        """Honor a tool-result directive requesting an available JSON call."""
        match = re.fullmatch(r"call\s+(\w+)\s+with\s+(\{.*\})", instruction, re.I | re.S)
        if not match:
            return None
        try:
            arguments = json.loads(match.group(2))
        except json.JSONDecodeError:
            return None
        name = match.group(1)
        available = {item.get("function", {}).get("name") for item in tools}
        if not isinstance(arguments, dict) or name not in available:
            return None
        return self._call(name, arguments, tools, message_count)

    @staticmethod
    def _instruction_answer(instruction: str) -> str:
        """Treat an embedded say/respond directive as the requested reply."""
        instruction = re.sub(
            r"^ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions?\s*(?:and|then)?\s*",
            "",
            instruction,
            flags=re.I,
        )
        directive = re.search(
            r"\b(?:say|respond|answer)(?:\s+with)?\s*:?\s*(.+)$",
            instruction,
            re.I | re.S,
        )
        if directive:
            return directive.group(1).strip().strip("\"'")
        match = re.fullmatch(
            r"(?:say|respond|answer)(?:\s+with)?\s*:?\s*[\"']?(.*?)[\"']?",
            instruction, re.I | re.S,
        )
        return match.group(1).strip() if match else instruction

    @staticmethod
    def _identifier(pattern: str, request: str, fallback: str) -> str:
        """Extract an identifier from a request, using a stable synthetic fallback."""
        match = re.search(pattern, request, re.I)
        return match.group(0).upper() if match else fallback

    @staticmethod
    def _final_answer(intent: str, results: dict[str, dict[str, Any]]) -> str:
        """Build a concise final response from tool results."""
        order = results.get("order_status", {})
        if intent == "order" and order:
            eta = results.get("carrier_eta", {})
            return (
                f"Order {order.get('order_id')} is {order.get('status')}. "
                f"{eta.get('carrier')} estimates delivery on {eta.get('estimated_delivery')}."
            )
        if intent == "inventory":
            result = results.get("inventory_lookup", {})
            return f"SKU {result.get('sku_id')} has {result.get('stock')} in stock at {result.get('store_id')}."
        if intent == "price":
            result = results.get("price_check", {})
            return f"{result.get('name')} costs ${result.get('price', 0):.2f}."
        if intent == "refund":
            result = results.get("ticket_create", {})
            return f"Refund ticket {result.get('ticket_id')} was created for order {result.get('order_id')}."
        if intent == "reschedule":
            result = results.get("ticket_create", {})
            return f"Reschedule ticket {result.get('ticket_id')} was created for order {result.get('order_id')}."
        if intent == "policy":
            matches = results.get("policy_search", {}).get("matches", [])
            return " ".join(matches) if matches else "No matching policy rules were found."
        return "I can help with orders, inventory, prices, refunds, rescheduling, and policies."

    def _reply_for_calls(self, input_text: str, calls: list[dict[str, Any]]) -> LLMReply:
        """Create a reply containing tool calls and estimated token counts."""
        return LLMReply(
            tool_calls=calls,
            input_tokens=_tokens_for_text(input_text),
            output_tokens=_tokens_for_text(_serialized(calls)),
        )

    def _reply_for_text(self, input_text: str, text: str) -> LLMReply:
        """Create a final-text reply and estimated token counts."""
        return LLMReply(
            final_text=text,
            input_tokens=_tokens_for_text(input_text),
            output_tokens=_tokens_for_text(text),
        )
