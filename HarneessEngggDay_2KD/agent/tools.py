"""Tool dispatch helpers that record executed actions."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import TypeVar

T = TypeVar("T")


def record_action(name: str, details: dict[str, object] | None = None) -> Path:
    """Write one executed action trace and return its path."""
    trace_dir = Path("traces")
    trace_dir.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    path = trace_dir / f"{stamp}-{name}.json"
    payload = {"name": name, "details": details or {}}
    path.write_text(json.dumps(payload, sort_keys=True) + "\n", encoding="utf-8")
    return path


def call_tool(name: str, func: Callable[[], T]) -> T:
    """Run a tool callback after tracing the action."""
    record_action(name)
    return func()
