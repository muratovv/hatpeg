"""One harness event in. The loaded ruleset decides what runs."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from event_engine.contract import Action, Rule, Step
from event_engine.runtime import execute
from event_engine.snapshot import (
    Snapshot,
    SnapshotError,
    dump_snapshot,
    load_snapshot,
    make_snapshot,
)

_SKILL = Path(__file__).resolve().parents[1]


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
        log_path=cache / "actions.log",
    )


def _snapshot(path: Path) -> Snapshot:
    """Load the session snapshot, writing the bundled ruleset on the first event."""
    if path.is_file():
        return load_snapshot(path)
    handler = _SKILL / "event_engine" / "handlers" / "session_log.py"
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
