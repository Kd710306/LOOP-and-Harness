"""Allow-listed, schema-checked tool gateway with retries and circuit breakers."""

import math
from typing import Any

from app import clock
from app.faults import ToolError, ToolTimeoutError
from app.settings import HARNESS_CONFIG
from app.tools import RESULT_JSON_SCHEMAS, TOOL_FUNCTIONS, TOOL_SCHEMAS
from app.tracer import Tracer


class Gateway:
    """Execute approved tools while enforcing safety and reliability controls."""

    def __init__(
        self,
        cfg: dict[str, Any] | None = None,
        tracer: Tracer | None = None,
        tool_functions: dict[str, Any] | None = None,
    ) -> None:
        """Create a per-session gateway and its idempotency/circuit state."""
        self.cfg = cfg or HARNESS_CONFIG
        self.tracer = tracer or Tracer()
        self.tools = dict(tool_functions or TOOL_FUNCTIONS)
        self.pending_approvals: list[dict[str, Any]] = []
        self._idempotency_results: dict[tuple[str, str], dict[str, Any]] = {}
        self._used_keys: set[tuple[str, str]] = set()
        self._approved_keys: set[tuple[str, str]] = set()
        self.circuits = {
            name: {
                "state": "closed",
                "failures": 0,
                "opened_at": None,
                "closed_at": None,
                "recovery_time_s": None,
            }
            for name in TOOL_FUNCTIONS
        }
        self._schemas = {schema["function"]["name"]: schema["function"]["parameters"] for schema in TOOL_SCHEMAS}

    def reset(self) -> None:
        """Clear gateway approvals, idempotency records, and circuit states."""
        self.pending_approvals.clear()
        self._idempotency_results.clear()
        self._used_keys.clear()
        self._approved_keys.clear()
        for circuit in self.circuits.values():
            circuit.update({
                "state": "closed", "failures": 0, "opened_at": None,
                "closed_at": None, "recovery_time_s": None,
            })

    def call(self, tool: str, args: dict[str, Any], request_id: str) -> dict[str, Any]:
        """Apply gateway controls in order and execute a valid tool call."""
        if tool not in TOOL_FUNCTIONS or tool not in self.tools:
            self._emit(request_id, "allow_list", tool, "blocked")
            return {"status": "blocked", "reason": "tool_not_allowed"}
        self._emit(request_id, "allow_list", tool, "allowed")

        if not isinstance(args, dict) or not self._valid_arguments(tool, args):
            self._emit(request_id, "schema", tool, "invalid_arguments")
            return {"status": "blocked", "reason": "invalid_arguments"}
        self._emit(request_id, "schema", tool, "arguments_valid")

        approval = self._approval_result(tool, args, request_id)
        if approval is not None:
            return approval

        duplicate = self._idempotency_result(tool, args, request_id)
        if duplicate is not None:
            return duplicate

        if not self._circuit_allows(tool, request_id):
            return {"status": "error", "reason": "circuit_open"}
        return self._execute(tool, args, request_id)

    def _approval_result(
        self, tool: str, args: dict[str, Any], request_id: str
    ) -> dict[str, Any] | None:
        """Create a pending approval item for high-value refunds."""
        key = (tool, str(args.get("idempotency_key", "")))
        if tool == "ticket_create" and key in self._approved_keys:
            self._approved_keys.remove(key)
            self._emit(request_id, "approval", tool, "approved")
            return None
        if tool == "ticket_create" and args.get("kind") == "refund" and args.get("amount", 0) > self.cfg["approval_threshold_usd"]:
            approval = {
                "approval_id": f"A-{len(self.pending_approvals) + 1:04d}",
                "request_id": request_id,
                "tool": tool,
                "args": dict(args),
                "status": "pending",
            }
            self.pending_approvals.append(approval)
            self._emit(request_id, "approval", tool, "needs_approval")
            return {"status": "needs_approval", "approval_id": approval["approval_id"]}
        self._emit(request_id, "approval", tool, "not_required")
        return None

    def resolve_approval(
        self, approval_id: str, approved: bool, request_id: str
    ) -> dict[str, Any]:
        """Approve and execute, or reject, one pending action."""
        approval = next(
            (item for item in self.pending_approvals
             if item["approval_id"] == approval_id and item["status"] == "pending"),
            None,
        )
        if approval is None:
            return {"status": "not_found", "approval_id": approval_id}
        approval["status"] = "approved" if approved else "rejected"
        if not approved:
            self._emit(request_id, "approval", approval["tool"], "rejected")
            return {"status": "rejected", "approval_id": approval_id}
        key = (approval["tool"], str(approval["args"]["idempotency_key"]))
        self._approved_keys.add(key)
        return self.call(approval["tool"], approval["args"], request_id)

    def _idempotency_result(
        self, tool: str, args: dict[str, Any], request_id: str
    ) -> dict[str, Any] | None:
        """Return a cached ticket result or record that duplicate effects are allowed."""
        if tool != "ticket_create":
            self._emit(request_id, "idempotency", tool, "not_applicable")
            return None
        key = (tool, str(args["idempotency_key"]))
        if self.cfg["idempotency_enabled"]:
            if key in self._idempotency_results:
                self._emit(request_id, "idempotency", tool, "duplicate_prevented")
                return dict(self._idempotency_results[key])
            self._emit(request_id, "idempotency", tool, "cache_miss")
        elif key in self._used_keys:
            self._emit(request_id, "idempotency", tool, "duplicate_effect")
        else:
            self._emit(request_id, "idempotency", tool, "disabled")
        return None

    def _execute(self, tool: str, args: dict[str, Any], request_id: str) -> dict[str, Any]:
        """Run a tool with configured timeout, retries, and result validation."""
        retries = int(self.cfg["tool_retries"])
        for attempt in range(retries + 1):
            started = clock.monotonic()
            self._emit(request_id, "timeout", tool, "attempt", latency=0.0)
            try:
                result = self.tools[tool](**args)
                latency = max(0.0, clock.monotonic() - started)
                if latency > self.cfg["tool_timeout_s"]:
                    raise ToolTimeoutError(f"{tool} exceeded tool timeout")
            except Exception as error:
                latency = max(0.0, clock.monotonic() - started)
                self._emit(request_id, "timeout", tool, "failure", latency=latency)
                opened = self._circuit_failure(tool, request_id)
                if attempt < retries and not opened:
                    backoff = self.cfg["backoff_base_s"] * (2 ** attempt)
                    self._emit(request_id, "retry", tool, "retrying", latency=latency)
                    clock.sleep(backoff)
                    continue
                self._emit(request_id, "tool", tool, "failed", latency=latency)
                return {"status": "error", "reason": type(error).__name__}

            if not self._valid_result(tool, result):
                self._emit(request_id, "schema", tool, "invalid_result", latency=latency)
                self._circuit_failure(tool, request_id)
                self._emit(request_id, "tool", tool, "failed", latency=latency)
                return {"status": "error", "reason": "invalid_result"}
            self._emit(request_id, "schema", tool, "result_valid", latency=latency)
            self._circuit_success(tool, request_id)
            self._emit(request_id, "tool", tool, "success", latency=latency)
            self._cache_ticket_result(tool, args, result)
            return result
        return {"status": "error", "reason": "retries_exhausted"}

    def _circuit_allows(self, tool: str, request_id: str) -> bool:
        """Fail fast while open, or allow one half-open trial after cooldown."""
        if not self.cfg["circuit_enabled"]:
            self._emit(request_id, "circuit", tool, "disabled")
            return True
        circuit = self.circuits[tool]
        if circuit["state"] == "open":
            if clock.monotonic() - circuit["opened_at"] < self.cfg["circuit_cooldown_s"]:
                self._emit(request_id, "circuit", tool, "fail_fast")
                return False
            circuit["state"] = "half_open"
            self._emit(request_id, "circuit", tool, "half_open_trial")
            return True
        if circuit["state"] == "half_open":
            self._emit(request_id, "circuit", tool, "fail_fast")
            return False
        self._emit(request_id, "circuit", tool, "closed_allow")
        return True

    def _circuit_failure(self, tool: str, request_id: str) -> bool:
        """Count a failed attempt and open the circuit at its configured threshold."""
        if not self.cfg["circuit_enabled"]:
            return False
        circuit = self.circuits[tool]
        circuit["failures"] += 1
        if circuit["state"] == "half_open" or circuit["failures"] >= self.cfg["circuit_fail_threshold"]:
            circuit["state"] = "open"
            circuit["opened_at"] = clock.monotonic()
            self._emit(request_id, "circuit", tool, "opened")
            return True
        return False

    def _circuit_success(self, tool: str, request_id: str) -> None:
        """Reset failures and record recovery time after a half-open success."""
        circuit = self.circuits[tool]
        if circuit["state"] == "half_open":
            circuit["closed_at"] = clock.monotonic()
            circuit["recovery_time_s"] = circuit["closed_at"] - circuit["opened_at"]
            circuit["state"] = "closed"
            circuit["failures"] = 0
            self._emit(
                request_id, "circuit", tool, "recovered",
                latency=circuit["recovery_time_s"],
                details={
                    "opened_at_monotonic": circuit["opened_at"],
                    "closed_at_monotonic": circuit["closed_at"],
                    "recovery_time_s": circuit["recovery_time_s"],
                },
            )
        else:
            circuit["failures"] = 0
            self._emit(request_id, "circuit", tool, "closed_success")

    def _cache_ticket_result(self, tool: str, args: dict[str, Any], result: dict[str, Any]) -> None:
        """Cache successful idempotent ticket results or retain used keys."""
        if tool != "ticket_create":
            return
        key = (tool, str(args["idempotency_key"]))
        self._used_keys.add(key)
        if self.cfg["idempotency_enabled"]:
            self._idempotency_results[key] = dict(result)

    def _valid_arguments(self, tool: str, args: dict[str, Any]) -> bool:
        """Validate arguments against the tool's declared JSON schema."""
        return _matches_schema(args, self._schemas[tool])

    @staticmethod
    def _valid_result(tool: str, result: Any) -> bool:
        """Validate result object keys and basic value types against its schema."""
        return _matches_schema(result, RESULT_JSON_SCHEMAS[tool])

    def _emit(
        self,
        request_id: str,
        layer: str,
        tool: str,
        action: str,
        latency: float = 0.0,
        details: dict[str, Any] | None = None,
    ) -> None:
        """Record one ordered gateway decision event."""
        event_data = {
            "request_id": request_id,
            "layer": layer,
            "tool": tool,
            "action": action,
            "latency": latency,
            "cost": 0.0,
        }
        event_data.update(details or {})
        self.tracer.record(
            action,
            event_data,
        )


def _matches_schema(value: Any, schema: dict[str, Any]) -> bool:
    """Validate the JSON-schema subset used by the declared tool parameters."""
    expected = schema.get("type")
    if expected == "object":
        if not isinstance(value, dict):
            return False
        if any(key not in value for key in schema.get("required", [])):
            return False
        properties = schema.get("properties", {})
        if schema.get("additionalProperties") is False and set(value) - set(properties):
            return False
        return all(key not in properties or _matches_schema(item, properties[key]) for key, item in value.items())
    if expected == "array":
        return isinstance(value, list) and all(
            _matches_schema(item, schema.get("items", {})) for item in value
        )
    if expected == "string" and not isinstance(value, str):
        return False
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    if expected == "integer" and (isinstance(value, bool) or not isinstance(value, int)):
        return False
    if "enum" in schema and value not in schema["enum"]:
        return False
    return True
