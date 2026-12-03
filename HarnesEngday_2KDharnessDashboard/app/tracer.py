"""JSONL and in-memory event tracing for agent and tool activity."""

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


TRACE_PATH = Path(__file__).resolve().parents[1] / "traces" / "trace.jsonl"


class Tracer:
    """Append structured events to memory and a JSONL trace file."""

    def __init__(self, path: Path | str | None = None) -> None:
        """Create a tracer with an optional alternate trace file path."""
        self.path = Path(path) if path is not None else TRACE_PATH
        self.events: list[dict[str, Any]] = []
        self._lock = threading.Lock()

    def record(self, event_type: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
        """Record one event with the required correlation and cost metadata."""
        details = data or {}
        event = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "request_id": details.get("request_id"),
            "layer": details.get("layer", "agent"),
            "tool": details.get("tool"),
            "action": details.get("action", event_type),
            "latency": float(details.get("latency", 0.0)),
            "cost": float(details.get("cost", 0.0)),
            "type": details.get("type", event_type),
        }
        for key, value in details.items():
            if key not in event:
                event[key] = value
        with self._lock:
            self.events.append(event)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as trace_file:
                trace_file.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")
        return event

    def snapshot_events(self) -> list[dict[str, Any]]:
        """Return a thread-safe copy of recorded events."""
        with self._lock:
            return list(self.events)

    def reset(self) -> None:
        """Clear in-memory events and truncate this tracer's JSONL file."""
        with self._lock:
            self.events.clear()
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text("", encoding="utf-8")
