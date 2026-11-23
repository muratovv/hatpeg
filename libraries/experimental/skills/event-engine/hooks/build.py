#!/usr/bin/env python3
"""Build one session ruleset from the materialized role manifest."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from event_engine.compile import CompileError
from event_engine.materialize import snapshot_for
from event_engine.snapshot import SnapshotError, dump_snapshot


def _rules_skill(manifest: dict[str, object]) -> tuple[Path, Path]:
    skills = manifest.get("skills")
    if not isinstance(skills, dict):
        raise TypeError("manifest skills must be an object")
    found: list[tuple[Path, Path]] = []
    for entry in skills.values():
        if not isinstance(entry, dict):
            raise TypeError("manifest skill entry must be an object")
        raw_source = entry.get("source")
        raw_mirror = entry.get("mirror")
        if not isinstance(raw_source, str) or not isinstance(raw_mirror, str):
            raise TypeError("manifest skill paths must be strings")
        source = Path(raw_source)
        if (source / "rules.yaml").exists() or (source / "handlers.map").exists():
            found.append((source, Path(raw_mirror)))
    if len(found) != 1:
        raise ValueError(f"expected one rules skill, found {len(found)}")
    return found[0]


def main() -> int:
    """Compile the role's one rules skill into the session snapshot."""
    try:
        manifest = json.load(sys.stdin)
        if not isinstance(manifest, dict):
            raise TypeError("manifest must be an object")
        source, mirror = _rules_skill(manifest)
        session = Path(str(manifest["session_root"]))
        snapshot = snapshot_for(str(manifest["surface"]), session, mirror, source)
        dump_snapshot(snapshot, session / "event-engine.json")
    except (CompileError, KeyError, OSError, SnapshotError, TypeError, ValueError) as exc:
        print(f"event-engine build: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
