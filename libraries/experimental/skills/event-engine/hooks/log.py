#!/usr/bin/env python3
"""Log one tool call. The harness still performs the action."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL))

from event_engine.contract import Action, Rule, Step
from event_engine.runtime import execute
from event_engine.snapshot import (
    SnapshotError,
    dump_snapshot,
    load_snapshot,
    make_snapshot,
)


def main() -> int:
    """Append the tool display and return allow."""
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
    root = Path(cache)
    try:
        snapshot = _snapshot(root / "event-engine.json")
        tool_input = payload.get("tool_input")
        action_input = tool_input if isinstance(tool_input, dict) else {}
        execute(
            snapshot,
            Action(display=_display(payload), argv=(), input=action_input),
            log_path=root / "actions.log",
        )
    except (OSError, SnapshotError) as exc:
        print(f"event-engine: {exc}", file=sys.stderr)
    return 0


def _snapshot(path: Path):
    """Load the snapshot. The first PreToolUse writes it: nothing runs earlier."""
    if path.is_file():
        return load_snapshot(path)
    # Shebang python has no PyYAML, so the bundled example is built here.
    handler = SKILL / "event_engine" / "handlers" / "session_log.py"
    rule = Rule(
        match_all=True,
        policy="fail_open",
        steps=(Step(run="session.log", args=("{{ action.display }}",), timeout_ms=100),),
    )
    snapshot = make_snapshot(rules=(rule,), handlers={"session.log": str(handler.resolve())})
    path.parent.mkdir(parents=True, exist_ok=True)
    dump_snapshot(snapshot, path)
    return snapshot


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


if __name__ == "__main__":
    raise SystemExit(main())
