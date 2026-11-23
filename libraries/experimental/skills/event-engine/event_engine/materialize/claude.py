"""materialize::claude. Skills land at <session>/plugin/skills."""

from __future__ import annotations

from pathlib import Path

from event_engine.materialize._at import matches as _matches


def matches(session: Path, skill_dir: Path, skill_name: str) -> bool:
    return _matches(session, skill_dir, skill_name, "plugin", "skills")
