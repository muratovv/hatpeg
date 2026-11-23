"""Immutable ruleset file and its digest."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType

from event_engine.contract import Rule, Snapshot, Step


class SnapshotError(Exception):
    """The snapshot file is the wrong shape or its digest does not match."""


def make_snapshot(rules: tuple[Rule, ...], handlers: Mapping[str, str]) -> Snapshot:
    """Build a snapshot whose digest is the sha256 of the canonical body."""
    _check(rules, handlers)
    stored = MappingProxyType(dict(handlers))
    digest = hashlib.sha256(_canonical(_body(rules, stored))).hexdigest()
    return Snapshot(rules=rules, handlers=stored, digest=digest)


def render_snapshot(snapshot: Snapshot) -> str:
    """The snapshot file's bytes. The digest field is not part of the hashed body."""
    payload = _body(snapshot.rules, snapshot.handlers)
    payload["digest"] = snapshot.digest
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def dump_snapshot(snapshot: Snapshot, path: Path) -> None:
    """Replace the snapshot atomically, preserving any previous file on failure."""
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            delete=False,
        ) as handle:
            temporary = Path(handle.name)
            handle.write(render_snapshot(snapshot))
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def load_snapshot(path: Path) -> Snapshot:
    """Read a snapshot file. A body that does not hash to ``digest`` is refused."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise SnapshotError("snapshot is not json") from exc
    if not isinstance(raw, dict) or set(raw) != {"digest", "handlers", "rules"}:
        raise SnapshotError("unknown snapshot field")
    digest = raw["digest"]
    if not isinstance(digest, str):
        raise SnapshotError("digest mismatch")
    rules_raw = raw["rules"]
    handlers_raw = raw["handlers"]
    if not isinstance(rules_raw, list) or not isinstance(handlers_raw, dict):
        raise SnapshotError("unknown snapshot field")
    rules = tuple(_rule(item) for item in rules_raw)
    handlers = _handlers(handlers_raw)
    snapshot = make_snapshot(rules, handlers)
    if snapshot.digest != digest:
        raise SnapshotError("digest mismatch")
    return snapshot


def _body(rules: tuple[Rule, ...], handlers: Mapping[str, str]) -> dict[str, object]:
    return {
        "handlers": dict(handlers),
        "rules": [_rule_json(rule) for rule in rules],
    }


def _canonical(body: Mapping[str, object]) -> bytes:
    return json.dumps(
        body, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def _rule_json(rule: Rule) -> dict[str, object]:
    return {
        "match": "*" if rule.match_all else "",
        "policy": rule.policy,
        "steps": [
            {"args": list(step.args), "run": step.run, "timeout_ms": step.timeout_ms}
            for step in rule.steps
        ],
    }


def _check(rules: tuple[Rule, ...], handlers: Mapping[str, str]) -> None:
    if len(rules) > 1:
        raise SnapshotError("expected one rule or none")
    for name, path in handlers.items():
        if not isinstance(name, str) or not isinstance(path, str) or not Path(path).is_absolute():
            raise SnapshotError("handler path must be absolute")
    if not rules:
        return
    rule = rules[0]
    if rule.match_all is not True:
        raise SnapshotError("match must be *")
    if rule.policy != "fail_open":
        raise SnapshotError("policy must be fail_open")
    if len(rule.steps) != 1:
        raise SnapshotError("expected one step")
    step = rule.steps[0]
    if not step.run or step.run not in handlers:
        raise SnapshotError("missing handler")
    if type(step.timeout_ms) is not int or step.timeout_ms < 1:
        raise SnapshotError("timeout_ms must be a positive integer")


def _handlers(raw: dict[object, object]) -> dict[str, str]:
    handlers: dict[str, str] = {}
    for name, path in raw.items():
        if not isinstance(name, str) or not isinstance(path, str):
            raise SnapshotError("handler path must be absolute")
        handlers[name] = path
    return handlers


def _rule(raw: object) -> Rule:
    if not isinstance(raw, dict) or set(raw) != {"match", "policy", "steps"}:
        raise SnapshotError("unknown rule field")
    steps_raw = raw["steps"]
    if not isinstance(steps_raw, list):
        raise SnapshotError("expected one step")
    steps = tuple(_step(item) for item in steps_raw)
    if raw["match"] != "*":
        raise SnapshotError("match must be *")
    policy = raw["policy"]
    if not isinstance(policy, str):
        raise SnapshotError("policy must be fail_open")
    return Rule(match_all=True, policy=policy, steps=steps)


def _step(raw: object) -> Step:
    if not isinstance(raw, dict) or set(raw) != {"args", "run", "timeout_ms"}:
        raise SnapshotError("unknown step field")
    args = raw["args"]
    if not isinstance(args, list) or not all(isinstance(arg, str) for arg in args):
        raise SnapshotError("args must be a list of strings")
    timeout = raw["timeout_ms"]
    if type(timeout) is not int:
        raise SnapshotError("timeout_ms must be a positive integer")
    run = raw["run"]
    if not isinstance(run, str):
        raise SnapshotError("missing handler")
    return Step(run=run, args=tuple(args), timeout_ms=timeout)
