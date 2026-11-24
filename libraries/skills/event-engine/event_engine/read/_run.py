"""Read one adapted hook payload and run the session snapshot."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from event_engine.contract import Action
from event_engine.runtime import execute
from event_engine.snapshot import Snapshot, SnapshotError, load_snapshot


def _identity(cache: Path) -> dict[str, object]:
    """Read and cross-check the canonical identity without importing ai-hats."""
    raw = os.environ.get("AI_HATS_SESSION_IDENTITY", "")
    if not raw:
        raise ValueError("no session identity")
    data = json.loads(raw)
    if not isinstance(data, dict) or data.get("v") != 1:
        raise ValueError("invalid session identity")
    session_id = data.get("id")
    session_dir = Path(str(data.get("session_dir", "")))
    if not session_id or session_id != os.environ.get("AI_HATS_SESSION_ID"):
        raise ValueError("session identity id mismatch")
    if not session_dir.is_absolute() or not session_dir.is_dir():
        raise ValueError("session artifact dir is not available")
    recorded_cache = Path(str(data.get("session_cache_dir", "")))
    if recorded_cache.resolve() != cache.resolve():
        raise ValueError("session identity cache mismatch")
    return data


def _log_path(identity: dict[str, object]) -> Path:
    return Path(str(identity["session_dir"])) / "audit-events.jsonl"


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
    except (OSError, SnapshotError, TypeError, ValueError) as exc:
        print(f"event-engine: {exc}", file=sys.stderr)
    return 0


def handle(payload: dict, *, cache: Path) -> None:
    """Apply the ruleset to one harness event. The caller still performs the tool."""
    snapshot = _snapshot(cache / "event-engine.json")
    identity = _identity(cache)
    action_input = {
        "hook": payload,
        "session": {
            "id": identity["id"],
            "role": identity.get("role"),
            "provider": identity.get("provider"),
            "cache_dir": str(cache),
        },
    }
    execute(
        snapshot,
        Action(display=_display(payload), argv=(), input=action_input),
        log_path=_log_path(identity),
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
