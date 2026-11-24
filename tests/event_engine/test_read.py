"""Runtime hook logs are durable and isolated between sessions."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "libraries" / "experimental" / "skills" / "event-engine"
LOGGER = ROOT / "libraries" / "experimental" / "skills" / "audit" / "handlers" / "session_log.py"
sys.path.insert(0, str(ENGINE))

from event_engine.contract import Rule, Step
from event_engine.read._run import handle
from event_engine.snapshot import dump_snapshot, make_snapshot


def _cache(path: Path) -> Path:
    path.mkdir()
    snapshot = make_snapshot(
        rules=(
            Rule(
                match_all=True,
                policy="fail_open",
                steps=(Step(run="session.log", args=("{{ action.display }}",), timeout_ms=100),),
            ),
        ),
        handlers={"session.log": str(LOGGER)},
    )
    dump_snapshot(snapshot, path / "event-engine.json")
    return path


def test_two_sessions_write_separate_durable_logs(tmp_path: Path) -> None:
    first = _cache(tmp_path / "first")
    second = _cache(tmp_path / "second")

    handle({"tool_name": "Bash", "tool_input": {"command": "first-command"}}, cache=first)
    handle({"tool_name": "Bash", "tool_input": {"command": "second-command"}}, cache=second)

    first_log = tmp_path / "first-event-engine.log"
    second_log = tmp_path / "second-event-engine.log"
    assert first_log.read_text(encoding="utf-8") == "first-command\n"
    assert second_log.read_text(encoding="utf-8") == "second-command\n"
    assert first_log.stat().st_mode & 0o777 == 0o600
    assert second_log.stat().st_mode & 0o777 == 0o600
