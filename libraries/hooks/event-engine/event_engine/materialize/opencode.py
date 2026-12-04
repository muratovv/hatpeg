"""materialize::opencode. Skills land at <session>/opencode-xdg/opencode/skills."""

from __future__ import annotations

from pathlib import Path

from event_engine.materialize._at import matches as _matches


def matches(session: Path, skill_dir: Path, skill_name: str) -> bool:
    return _matches(session, skill_dir, skill_name, "opencode-xdg", "opencode", "skills")
