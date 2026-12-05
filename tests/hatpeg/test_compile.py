"""The session-log ruleset compiles to one stable snapshot."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "libraries" / "core" / "hooks" / "hatpeg"
sys.path.insert(0, str(ENGINE))

from hatpeg.compile import CompileError, compile_rules
from hatpeg.snapshot import dump_snapshot, load_snapshot

EXAMPLE = ROOT / "libraries" / "usage" / "skills" / "audit" / "rules.yaml"

_SECOND_RULE = """\
  - on:
      - match: "*"
    policy: fail_open
    steps:
      - run: session.log
        args: ["{{ action.display }}"]
        timeout: 100ms
"""


def _handler(tmp_path: Path) -> Path:
    path = tmp_path / "session_log.py"
    path.write_text("#!/usr/bin/env python3\n", encoding="utf-8")
    return path


def _text() -> str:
    return EXAMPLE.read_text(encoding="utf-8")


def test_session_log_compiles_to_a_stable_snapshot(tmp_path: Path) -> None:
    handler = _handler(tmp_path)
    text = _text()
    handlers = {"session.log": handler}
    first = compile_rules(text, handlers)
    second = compile_rules(text, handlers)
    dumped = tmp_path / "snapshot.json"
    dump_snapshot(first, dumped)
    loaded = load_snapshot(dumped)
    step = first.rules[0].steps[0]
    assert loaded == first
    assert first.digest == second.digest
    assert first.rules[0].match_all is True
    assert first.rules[0].policy == "fail_open"
    assert step.run == "session.log"
    assert step.args == ("--payload", "metadata", "--", "{{ action.display }}", "{{ input }}")
    assert step.timeout_ms == 500
    assert dict(first.handlers) == {"session.log": str(handler.resolve())}


def test_an_extra_field_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(CompileError):
        compile_rules("extra: 1\n" + _text(), {"session.log": _handler(tmp_path)})


def test_a_second_rule_is_rejected(tmp_path: Path) -> None:
    text = _text()
    if not text.endswith("\n"):
        text += "\n"
    with pytest.raises(CompileError):
        compile_rules(text + _SECOND_RULE, {"session.log": _handler(tmp_path)})


def test_a_bare_timeout_is_rejected(tmp_path: Path) -> None:
    text = _text().replace("timeout: 500ms", "timeout: 500", 1)
    with pytest.raises(CompileError):
        compile_rules(text, {"session.log": _handler(tmp_path)})


def test_an_unknown_placeholder_is_rejected(tmp_path: Path) -> None:
    text = _text().replace("{{ action.display }}", "{{ input.secret }}", 1)
    with pytest.raises(CompileError):
        compile_rules(text, {"session.log": _handler(tmp_path)})


def test_an_unbound_run_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(CompileError):
        compile_rules(_text(), {"other": _handler(tmp_path)})
