"""Shared path check for a skills root that lives under the session."""

from __future__ import annotations

from pathlib import Path


def skill_dir(session: Path, skill_name: str, *parts: str) -> Path:
    return session.joinpath(*parts, skill_name)


def matches(session: Path, placed: Path, skill_name: str, *parts: str) -> bool:
    return placed.resolve() == skill_dir(session, skill_name, *parts).resolve()
