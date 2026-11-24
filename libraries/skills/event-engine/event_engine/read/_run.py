"""Read one adapted hook payload and run the session snapshot."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from event_engine.contract import Action
from event_engine.runtime import execute
from event_engine.snapshot import Snapshot, SnapshotError, load_snapshot


def _log_path(cache: Path) -> Path:
    """Keep the durable log beside, not inside, the removable session directory."""
    return cache.with_name(f"{cache.name}-event-engine.log")


def main() -> int:
    """Read one hook payload from stdin and apply the session ruleset."""
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError as exc:
        print(f"event-engine: {exc}", file=sys.stderr)
        return 0
    if not isinstance(payload, dict):
        return 0
    cache = os.environ.get("AI_HATS_SESSION_CACHE_DIR", "")
    if not cache:
        print("event-engine: no session cache", file=sys.stderr)
        return 0
    try:
        handle(payload, cache=Path(cache))
    except (OSError, SnapshotError) as exc:
        print(f"event-engine: {exc}", file=sys.stderr)
    return 0


def handle(payload: dict, *, cache: Path) -> None:
    """Apply the ruleset to one harness event. The caller still performs the tool."""
    tool_input = payload.get("tool_input")
    action_input: dict[str, object] = dict(tool_input) if isinstance(tool_input, dict) else {}
    event = payload.get("hook_event_name")
    if isinstance(event, str) and event:
        action_input["event"] = event
    execute(
        _snapshot(cache / "event-engine.json"),
        Action(display=_display(payload), argv=(), input=action_input),
        log_path=_log_path(cache),
    )


def _snapshot(path: Path) -> Snapshot:
    """Read the ruleset the session plan wrote. A missing file is not rewritten."""
    if not path.is_file():
        raise SnapshotError("no snapshot")
    return load_snapshot(path)


def _display(payload: dict) -> str:
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        tool_input = {}
    command = tool_input.get("command")
    if isinstance(command, str) and command.strip():
        return command
    name = payload.get("tool_name")
    label = name if isinstance(name, str) and name else "tool"
    path = tool_input.get("file_path") or tool_input.get("path")
    if isinstance(path, str) and path:
        return f"{label} {path}"
    return label
