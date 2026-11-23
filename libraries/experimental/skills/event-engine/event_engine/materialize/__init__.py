"""materialize::<surface> checks the mirror, then compiles that skill's rules."""

from __future__ import annotations

import importlib
from pathlib import Path
from types import ModuleType

from event_engine.compile import compile_rules
from event_engine.contract import Snapshot
from event_engine.snapshot import make_snapshot, render_snapshot

SURFACES = ("agy", "claude", "cline", "codex", "grok", "kimi", "opencode")


def snapshot_for(surface: str, session: Path, skill_dir: Path, source: Path) -> Snapshot:
    """Compile ``source`` when ``skill_dir`` is where ``surface`` mirrored it."""
    mod = _module(surface)
    if not session.is_absolute() or not skill_dir.is_absolute():
        raise ValueError("session and skill dir must be absolute")
    if not mod.matches(session, skill_dir, skill_dir.name):
        raise ValueError(f"{surface} does not mirror skills at {skill_dir}")
    mapping = _handler_map(source / "handlers.map")
    compiled = compile_rules(
        (source / "rules.yaml").read_text(encoding="utf-8"),
        {name: source / rel for name, rel in mapping.items()},
    )
    stored = {name: str(skill_dir / rel) for name, rel in mapping.items()}
    return make_snapshot(compiled.rules, stored)


def ruleset_for(surface: str, session: Path, skill_dir: Path, source: Path) -> str:
    """Render the ruleset for the standalone materialize CLI."""
    return render_snapshot(snapshot_for(surface, session, skill_dir, source))


def _module(surface: str) -> ModuleType:
    if surface not in SURFACES:
        raise ValueError(f"no materialize for {surface}")
    return importlib.import_module(f"event_engine.materialize.{surface}")


def _handler_map(path: Path) -> dict[str, Path]:
    found: dict[str, Path] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        name, sep, rel = line.partition("=")
        relative = Path(rel)
        if not sep or not name or not rel or relative.is_absolute():
            raise ValueError("handlers.map entries are name=relative/path")
        found[name] = relative
    if not found:
        raise ValueError("handlers.map is empty")
    return found
