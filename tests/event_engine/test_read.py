"""Runtime hooks write isolated JSONL files in canonical session artifacts."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "libraries" / "skills" / "event-engine"
LOGGER = ROOT / "libraries" / "skills" / "audit" / "handlers" / "session_log.py"
sys.path.insert(0, str(ENGINE))

from event_engine.compile import compile_rules
from event_engine.contract import Rule, Step
from event_engine.read._run import handle
from event_engine.snapshot import dump_snapshot, make_snapshot

RULES = ROOT / "libraries" / "skills" / "audit" / "rules.yaml"


def _cache(path: Path) -> Path:
    path.mkdir()
    snapshot = make_snapshot(
        rules=(
            Rule(
                match_all=True,
                policy="fail_open",
                steps=(
                    Step(
                        run="session.log",
                        args=("--payload", "metadata", "--", "{{ action.display }}", "{{ input }}"),
                        timeout_ms=500,
                    ),
                ),
            ),
        ),
        handlers={"session.log": str(LOGGER)},
    )
    dump_snapshot(snapshot, path / "event-engine.json")
    return path


def _activate(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, name: str, cache: Path
) -> Path:
    artifacts = tmp_path / f"{name}-artifacts"
    artifacts.mkdir()
    monkeypatch.setenv("AI_HATS_SESSION_ID", name)
    monkeypatch.setenv("AI_HATS_SESSION_CACHE_DIR", str(cache))
    monkeypatch.setenv(
        "AI_HATS_SESSION_IDENTITY",
        json.dumps(
            {
                "v": 1,
                "id": name,
                "role": "maintainer",
                "provider": "grok",
                "session_dir": str(artifacts),
                "session_cache_dir": str(cache),
            }
        ),
    )
    return artifacts


def test_two_sessions_write_separate_canonical_logs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = _cache(tmp_path / "first")
    second = _cache(tmp_path / "second")

    first_artifacts = _activate(monkeypatch, tmp_path, "first", first)
    handle(
        {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "first-command"}},
        cache=first,
    )
    second_artifacts = _activate(monkeypatch, tmp_path, "second", second)
    handle(
        {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "second-command"}},
        cache=second,
    )

    first_log = first_artifacts / "audit-events.jsonl"
    second_log = second_artifacts / "audit-events.jsonl"
    first_event = json.loads(first_log.read_text(encoding="utf-8"))
    second_event = json.loads(second_log.read_text(encoding="utf-8"))
    assert first_event["display"] == "first-command"
    assert second_event["display"] == "second-command"
    assert first_event["session"]["id"] == "first"
    assert second_event["session"]["id"] == "second"
    assert first_log.stat().st_mode & 0o777 == 0o600
    assert second_log.stat().st_mode & 0o777 == 0o600


def test_an_identity_cache_mismatch_does_not_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = _cache(tmp_path / "cache")
    artifacts = _activate(monkeypatch, tmp_path, "session", cache)
    identity = json.loads(os.environ["AI_HATS_SESSION_IDENTITY"])
    identity["session_cache_dir"] = str(tmp_path / "other")
    monkeypatch.setenv("AI_HATS_SESSION_IDENTITY", json.dumps(identity))

    with pytest.raises(ValueError, match="cache mismatch"):
        handle(
            {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {}},
            cache=cache,
        )
    assert not (artifacts / "audit-events.jsonl").exists()


def test_a_leading_dash_display_is_logged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = tmp_path / "cache"
    cache.mkdir()
    snapshot = compile_rules(RULES.read_text(encoding="utf-8"), {"session.log": LOGGER})
    dump_snapshot(snapshot, cache / "event-engine.json")
    artifacts = _activate(monkeypatch, tmp_path, "dash", cache)

    handle(
        {
            "hook_event_name": "PreToolUse",
            "tool_name": "Bash",
            "tool_input": {"command": "--output"},
        },
        cache=cache,
    )
    event = json.loads((artifacts / "audit-events.jsonl").read_text(encoding="utf-8"))
    assert event["display"] == "--output"
