"""A dumped snapshot loads back with the same digest."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "libraries" / "experimental" / "skills" / "event-engine"
sys.path.insert(0, str(ENGINE))

from event_engine.contract import Rule, Snapshot, Step
from event_engine.snapshot import (
    SnapshotError,
    dump_snapshot,
    load_snapshot,
    make_snapshot,
)

_HANDLER = "/usr/bin/true"


def _rule() -> Rule:
    return Rule(
        match_all=True,
        policy="fail_open",
        steps=(Step(run="session.log", args=("{{ action.display }}",), timeout_ms=100),),
    )


def _snapshot() -> Snapshot:
    return make_snapshot(rules=(_rule(),), handlers={"session.log": _HANDLER})


def test_dump_and_load_keep_the_digest(tmp_path: Path) -> None:
    snapshot = _snapshot()
    path = tmp_path / "snapshot.json"
    dump_snapshot(snapshot, path)
    loaded = load_snapshot(path)
    assert loaded.digest == snapshot.digest
    assert loaded == snapshot


def test_a_failed_rewrite_preserves_the_previous_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "snapshot.json"
    path.write_text("previous", encoding="utf-8")

    def fail_replace(source: Path, destination: Path) -> None:
        raise OSError("simulated replace failure")

    monkeypatch.setattr(os, "replace", fail_replace)
    with pytest.raises(OSError, match="simulated"):
        dump_snapshot(_snapshot(), path)
    assert path.read_text(encoding="utf-8") == "previous"
    assert list(tmp_path.glob(".snapshot.json.*")) == []


def test_two_rules_are_rejected() -> None:
    with pytest.raises(SnapshotError):
        make_snapshot(rules=(_rule(), _rule()), handlers={"session.log": _HANDLER})


def test_an_empty_ruleset_roundtrips(tmp_path: Path) -> None:
    snapshot = make_snapshot(rules=(), handlers={})
    path = tmp_path / "snapshot.json"
    dump_snapshot(snapshot, path)
    loaded = load_snapshot(path)
    assert loaded.rules == ()
    assert loaded.digest == snapshot.digest


def test_a_relative_handler_path_is_rejected() -> None:
    with pytest.raises(SnapshotError):
        make_snapshot(rules=(_rule(),), handlers={"session.log": "session_log.py"})


def test_an_unknown_field_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "snapshot.json"
    dump_snapshot(_snapshot(), path)
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["extra"] = True
    path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(SnapshotError, match="unknown"):
        load_snapshot(path)


def test_fail_closed_is_rejected() -> None:
    rule = Rule(match_all=True, policy="fail_closed", steps=_rule().steps)
    with pytest.raises(SnapshotError):
        make_snapshot(rules=(rule,), handlers={"session.log": _HANDLER})


def test_a_missing_handler_is_rejected() -> None:
    with pytest.raises(SnapshotError):
        make_snapshot(rules=(_rule(),), handlers={})


def test_a_flipped_digest_byte_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "snapshot.json"
    dump_snapshot(_snapshot(), path)
    data = bytearray(path.read_bytes())
    marker = b'"digest":"'
    start = data.index(marker) + len(marker)
    data[start] = ord("0") if data[start] != ord("0") else ord("1")
    path.write_bytes(bytes(data))
    with pytest.raises(SnapshotError):
        load_snapshot(path)
