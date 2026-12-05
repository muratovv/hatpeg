"""materialize::codex. The skills mirror is outside the session cache."""

from __future__ import annotations

from pathlib import Path


def matches(session: Path, skill_dir: Path, skill_name: str) -> bool:
    try:
        inside = skill_dir.resolve().is_relative_to(session.resolve())
    except ValueError:
        inside = False
    return skill_dir.name == skill_name and skill_dir.parent.name == "skills" and not inside
