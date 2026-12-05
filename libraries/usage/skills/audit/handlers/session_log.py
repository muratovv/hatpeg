#!/usr/bin/env python3
"""Append one versioned JSON tool-hook observation per line."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

_ENV_OUTPUT = "AI_HATS_AUDIT_EVENTS_LOG_PATH"
_ENV_PAYLOAD = "AI_HATS_AUDIT_EVENTS_PAYLOAD"
_DEFAULT_LOG_NAME = "audit-events.jsonl"
_BASIS = "pre_post_handler_monotonic"
_CALL_IDS = ("tool_use_id", "toolUseId", "tool_call_id")


def _arguments(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="session_log")
    parser.add_argument("display")
    parser.add_argument("input")
    parser.add_argument("--payload", default="metadata", choices=("metadata", "full"))
    parser.add_argument("--output")
    return parser.parse_args(argv)


def _payload(args: argparse.Namespace) -> tuple[dict, dict, str]:
    data = json.loads(args.input)
    if not isinstance(data, dict):
        raise TypeError("input must be an object")
    hook = data.get("hook")
    session = data.get("session")
    if not isinstance(hook, dict) or not isinstance(session, dict):
        raise TypeError("input must contain hook and session objects")
    mode = os.environ.get(_ENV_PAYLOAD) or args.payload
    if mode not in ("metadata", "full"):
        raise ValueError("payload must be metadata or full")
    return hook, session, mode


def _output(args: argparse.Namespace, session: dict) -> Path:
    configured = os.environ.get(_ENV_OUTPUT) or args.output
    if configured is None:
        session_dir = session.get("dir")
        if not isinstance(session_dir, str) or not session_dir:
            raise ValueError("no session dir")
        base = Path(session_dir)
        if not base.is_absolute() or not base.is_dir():
            raise ValueError("session dir must be an existing absolute directory")
        return base / _DEFAULT_LOG_NAME
    if "{session_id}" not in configured:
        raise ValueError("custom output must contain {session_id}")
    expanded = configured.replace("{session_id}", str(session["id"]))
    if "{" in expanded or "}" in expanded:
        raise ValueError("unknown output placeholder")
    path = Path(expanded)
    if not path.is_absolute() or not path.parent.is_dir():
        raise ValueError("output must be absolute with an existing parent")
    return path


def _call_id(hook: dict) -> str | None:
    native = hook.get("native")
    sources = [hook] + ([native] if isinstance(native, dict) else [])
    for source in sources:
        for key in _CALL_IDS:
            value = source.get(key)
            if isinstance(value, str) and value:
                return value
    return None


def _record(hook: dict, session: dict, display: str, mode: str) -> dict[str, object]:
    event = hook.get("hook_event_name")
    tool = hook.get("tool_name")
    session_id = session.get("id")
    if not isinstance(event, str) or not event:
        raise ValueError("missing hook event")
    if not isinstance(tool, str) or not tool:
        raise ValueError("missing tool name")
    if (
        not isinstance(session_id, str)
        or not session_id
        or session_id in (".", "..")
        or any(ch in session_id for ch in ("/", "\\", "\x00"))
    ):
        raise ValueError("invalid session id")
    session_record: dict[str, object] = {"id": session_id}
    for key in ("role", "provider"):
        value = session.get(key)
        if isinstance(value, str) and value:
            session_record[key] = value
    agent = hook.get("agent")
    if isinstance(agent, str) and agent:
        session_record["agent"] = agent
    record: dict[str, object] = {
        "v": "audit-events/v1",
        "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "session": session_record,
        "event": event,
        "tool": tool,
        "display": display,
        "source": "hatpeg",
    }
    cwd = hook.get("cwd")
    if isinstance(cwd, str) and cwd:
        record["cwd"] = cwd
    native = hook.get("native")
    if isinstance(native, dict):
        native_tool = native.get("toolName") or native.get("tool_name")
        if isinstance(native_tool, str) and native_tool:
            record["native_tool"] = native_tool
    call_id = _call_id(hook)
    if call_id is not None:
        record["call_id"] = call_id
    if mode == "full":
        record["tool_input"] = hook.get("tool_input")
        if "tool_response" in hook:
            record["tool_response"] = hook["tool_response"]
    return record


def _state_path(session: dict, call_id: str) -> Path:
    session_id = str(session["id"])
    cache = Path(str(session["cache_dir"]))
    directory = cache / "audit-events-state"
    directory.mkdir(mode=0o700, exist_ok=True)
    digest = hashlib.sha256(f"{session_id}\0{call_id}".encode()).hexdigest()
    return directory / f"{digest}.json"


def _lock(state: Path) -> int | None:
    descriptor = os.open(
        state.with_suffix(".lock"),
        os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0),
        0o600,
    )
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(descriptor)
        return None
    return descriptor


def _write_state(path: Path, data: dict[str, object]) -> None:
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, prefix=".state.", delete=False
        ) as handle:
            temporary = Path(handle.name)
            os.fchmod(handle.fileno(), 0o600)
            json.dump(data, handle, separators=(",", ":"), sort_keys=True)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _release(descriptor: int) -> None:
    fcntl.flock(descriptor, fcntl.LOCK_UN)
    os.close(descriptor)


def _start(session: dict, call_id: str, started_ns: int, ts: str) -> None:
    state = _state_path(session, call_id)
    descriptor = _lock(state)
    if descriptor is None:
        return
    try:
        status = "ambiguous" if state.exists() else "pending"
        _write_state(
            state,
            {
                "session_id": session["id"],
                "call_id": call_id,
                "monotonic_ns": started_ns,
                "pre_ts": ts,
                "status": status,
            },
        )
    finally:
        _release(descriptor)


def _finish(
    session: dict, call_id: str | None, finished_ns: int
) -> tuple[str | None, int | None, str]:
    if call_id is None:
        return None, None, "missing_call_id"
    try:
        state = _state_path(session, call_id)
        descriptor = _lock(state)
    except OSError:
        return None, None, "contended"
    if descriptor is None:
        return None, None, "contended"
    try:
        if not state.is_file():
            return None, None, "missing_pre"
        try:
            data = json.loads(state.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None, None, "ambiguous"
        if data.get("status") == "ambiguous":
            return None, None, "ambiguous"
        if data.get("status") != "pending":
            return None, None, "duplicate_post"
        if data.get("session_id") != session["id"] or data.get("call_id") != call_id:
            return None, None, "ambiguous"
        started = data.get("monotonic_ns")
        date_start = data.get("pre_ts")
        if type(started) is not int or not isinstance(date_start, str):
            return None, None, "ambiguous"
        duration = max(0, (finished_ns - started) // 1_000_000)
        data["status"] = "done"
        _write_state(state, data)
        return date_start, duration, "ok"
    except OSError:
        return None, None, "contended"
    finally:
        _release(descriptor)


def _append(path: Path, record: dict[str, object]) -> None:
    body = json.dumps(record, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n"
    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags, 0o600)
    with os.fdopen(descriptor, "ab", buffering=0) as handle:
        os.fchmod(handle.fileno(), 0o600)
        written = handle.write(body.encode("utf-8"))
    if written != len(body.encode("utf-8")):
        raise OSError("partial event append")


def main() -> int:
    """Write one hook observation; return nonzero on a logger contract failure."""
    try:
        args = _arguments(sys.argv[1:])
        hook, session, mode = _payload(args)
        record = _record(hook, session, args.display, mode)
        path = _output(args, session)
        call_id = _call_id(hook)
        if record["event"] == "PreToolUse" and call_id is not None:
            try:
                _start(session, call_id, time.monotonic_ns(), str(record["ts"]))
            except OSError as exc:
                print(f"audit-events: cannot record pre state: {exc}", file=sys.stderr)
        if record["event"] == "PostToolUse":
            date_start, duration, status = _finish(session, call_id, time.monotonic_ns())
            timing: dict[str, object] = {
                "date_start": date_start,
                "duration_ms": duration,
                "basis": _BASIS,
            }
            if status != "ok":
                timing["status"] = status
            record["time"] = timing
        _append(path, record)
    except (OSError, TypeError, ValueError, json.JSONDecodeError) as exc:
        print(f"audit-events: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
