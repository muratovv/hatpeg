"""compile takes the caller's rules. materialize compiles one rules skill for a surface."""

from __future__ import annotations

import argparse
import json
import shlex
import sys
from pathlib import Path

from event_engine.compile import CompileError, compile_rules
from event_engine.contract import Action
from event_engine.materialize import ruleset_for
from event_engine.runtime import execute
from event_engine.snapshot import SnapshotError, dump_snapshot, load_snapshot


def main(argv: list[str] | None = None) -> int:
    """Dispatch a CLI verb. Return the process exit code."""
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] not in {"compile", "materialize", "run"}:
        print("event-engine: use compile, materialize, or run", file=sys.stderr)
        return 1
    if args[0] == "compile":
        return _compile(args[1:])
    if args[0] == "materialize":
        return _materialize(args[1:])
    return _run(args[1:])


def _compile(argv: list[str]) -> int:
    """Write a snapshot from the given rules file. No session and no surface."""
    parser = argparse.ArgumentParser(prog="event-engine compile")
    parser.add_argument("--rules", type=Path, required=True)
    parser.add_argument("--handler", action="append", required=True)
    parser.add_argument("-o", dest="output", type=Path, required=True)
    try:
        namespace = parser.parse_args(argv)
        handlers = _handlers(namespace.handler)
        text = namespace.rules.read_text(encoding="utf-8")
        snapshot = compile_rules(text, handlers)
        dump_snapshot(snapshot, namespace.output)
    except (CompileError, OSError, ValueError) as exc:
        print(f"event-engine: {exc}", file=sys.stderr)
        return 1
    print(snapshot.digest)
    return 0


def _materialize(argv: list[str]) -> int:
    """Compile one rules skill after materialize::<surface> accepts its mirror."""
    parser = argparse.ArgumentParser(prog="event-engine materialize")
    parser.add_argument("--surface", required=True)
    parser.add_argument("--session", type=Path, required=True)
    parser.add_argument("--skill-dir", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    try:
        namespace = parser.parse_args(argv)
        sys.stdout.write(
            ruleset_for(
                namespace.surface,
                namespace.session,
                namespace.skill_dir,
                namespace.source,
            )
        )
    except (CompileError, OSError, ValueError) as exc:
        print(f"event-engine: {exc}", file=sys.stderr)
        return 1
    return 0


def _run(argv: list[str]) -> int:
    if "--" not in argv:
        print("event-engine: missing action", file=sys.stderr)
        return 1
    split = argv.index("--")
    parser = argparse.ArgumentParser(prog="event-engine run")
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("--input", default=None)
    try:
        namespace = parser.parse_args(argv[:split])
        command = argv[split + 1 :]
        if not command:
            raise ValueError("missing action")
        payload = _payload(namespace.input, command)
        snapshot = load_snapshot(namespace.snapshot)
    except SnapshotError as exc:
        print(f"event-engine: snapshot {exc}", file=sys.stderr)
        return 1
    except (OSError, TypeError, ValueError, json.JSONDecodeError) as exc:
        print(f"event-engine: {exc}", file=sys.stderr)
        return 1
    action = Action(display=shlex.join(command), argv=tuple(command), input=payload)
    return execute(snapshot, action, log_path=namespace.log)


def _handlers(items: list[str]) -> dict[str, Path]:
    handlers: dict[str, Path] = {}
    for item in items:
        name, sep, raw_path = item.partition("=")
        if not sep or not name or not raw_path:
            raise ValueError("handler must be NAME=PATH")
        handlers[name] = Path(raw_path)
    return handlers


def _payload(raw: str | None, command: list[str]) -> dict[str, object]:
    if raw is None:
        return {"argv": list(command)}
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise TypeError("input must be an object")
    return parsed
