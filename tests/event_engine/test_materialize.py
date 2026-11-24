"""Each surface accepts only the skills directory its planner writes."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "libraries" / "experimental" / "skills" / "event-engine"
sys.path.insert(0, str(ENGINE))

from event_engine.materialize import (
    SURFACES,
    agy,
    claude,
    cline,
    codex,
    grok,
    kimi,
    opencode,
    ruleset_for,
)

_NAME = "event-engine"


def _placed(session: Path, *parts: str) -> Path:
    return session.joinpath(*parts, _NAME)


def test_each_surface_accepts_only_its_own_mirror(tmp_path: Path) -> None:
    session = tmp_path / "session"
    placed = {
        "grok": _placed(session, "skills"),
        "kimi": _placed(session, "skills"),
        "cline": _placed(session, "skills"),
        "agy": _placed(session, "rules", ".agents", "skills"),
        "opencode": _placed(session, "opencode-xdg", "opencode", "skills"),
        "claude": _placed(session, "plugin", "skills"),
        "codex": tmp_path / "codex-home" / "skills" / _NAME,
    }
    modules = {
        "agy": agy,
        "claude": claude,
        "cline": cline,
        "codex": codex,
        "grok": grok,
        "kimi": kimi,
        "opencode": opencode,
    }
    assert set(modules) == set(SURFACES)
    for surface, module in modules.items():
        for other, path in placed.items():
            assert module.matches(session, path, _NAME) is (other == surface or (
                surface in {"grok", "kimi", "cline"} and other in {"grok", "kimi", "cline"}
            ))


def test_agy_refuses_the_grok_mirror(tmp_path: Path) -> None:
    session = tmp_path / "session"
    with pytest.raises(ValueError, match="agy"):
        ruleset_for("agy", session, _placed(session, "skills"), _placed(session, "skills"))


def test_an_unknown_surface_is_refused(tmp_path: Path) -> None:
    session = tmp_path / "session"
    with pytest.raises(ValueError, match="no materialize"):
        ruleset_for("cursor", session, _placed(session, "skills"), _placed(session, "skills"))
