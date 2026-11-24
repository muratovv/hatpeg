"""A rules skill compiles onto the mirror path of the surface that hosts it."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "libraries" / "experimental" / "skills" / "event-engine"
AUDIT = ROOT / "libraries" / "experimental" / "skills" / "audit"
sys.path.insert(0, str(ENGINE))

from event_engine.materialize import ruleset_for
from event_engine.snapshot import load_snapshot


def test_ruleset_binds_the_session_handler(tmp_path: Path) -> None:
    session = tmp_path / "session"
    skill_dir = session / "skills" / "audit"
    path = tmp_path / "event-engine.json"
    path.write_text(ruleset_for("grok", session, skill_dir, AUDIT), encoding="utf-8")
    loaded = load_snapshot(path)
    assert loaded.handlers["session.log"] == str(skill_dir / "handlers" / "session_log.py")
    assert loaded.rules[0].match_all is True


def test_a_relative_session_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="absolute"):
        ruleset_for("grok", Path("session"), tmp_path / "skills" / "audit", AUDIT)
