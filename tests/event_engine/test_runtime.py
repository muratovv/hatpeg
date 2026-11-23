"""The runtime runs at most one handler, then T, and fails open."""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "libraries" / "experimental" / "skills" / "event-engine"
sys.path.insert(0, str(ENGINE))

from event_engine.contract import Action, Rule, Step
from event_engine.runtime import execute
from event_engine.snapshot import make_snapshot

_COUNTER = """\
import pathlib
import sys

path = pathlib.Path(sys.argv[1])
current = int(path.read_text(encoding="utf-8")) if path.exists() else 0
path.write_text(str(current + 1), encoding="utf-8")
"""


def _counter_argv(path: Path) -> tuple[str, ...]:
    """Return the counter program execute runs as T."""
    return (sys.executable, "-c", _COUNTER, str(path))


def _action(counter: Path) -> Action:
    return Action(display="git push", argv=_counter_argv(counter), input={})


def _write_handler(directory: Path, body: str) -> Path:
    """Write a shebang handler and mark it executable."""
    path = directory / "handler.py"
    path.write_text(f"#!/usr/bin/env python3\n{body}", encoding="utf-8")
    path.chmod(0o755)
    return path


def _rule(timeout_ms: int, args: tuple[str, ...] = ("{{ action.display }}",)) -> Rule:
    return Rule(
        match_all=True,
        policy="fail_open",
        steps=(Step(run="session.log", args=args, timeout_ms=timeout_ms),),
    )


def test_counter_writes_one_when_run_once(tmp_path: Path) -> None:
    counter = tmp_path / "count"
    subprocess.run(_counter_argv(counter), check=False)
    assert counter.read_text(encoding="utf-8") == "1"


def test_successful_handler_runs_t_once(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    counter = tmp_path / "count"
    seen = tmp_path / "seen"
    handler = _write_handler(
        tmp_path,
        """\
import os
import pathlib
import sys

pathlib.Path(sys.argv[2]).write_text(
    sys.argv[1] + "\\n" + os.environ["SESSION_LOG"],
    encoding="utf-8",
)
""",
    )
    log_path = tmp_path / "session.log"
    action = _action(counter)
    snapshot = make_snapshot(
        rules=(_rule(5000, ("{{ action.display }}", str(seen))),),
        handlers={"session.log": str(handler)},
    )
    code = execute(snapshot, action, log_path=log_path)
    captured = capfd.readouterr()
    assert code == 0
    assert counter.read_text(encoding="utf-8") == "1"
    assert "fail_open" not in captured.err
    assert seen.read_text(encoding="utf-8") == f"{action.display}\n{log_path}"


def test_handler_exit_writes_fail_open_error(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    counter = tmp_path / "count"
    ran = tmp_path / "ran"
    handler = _write_handler(
        tmp_path,
        f"""\
import pathlib
import sys

pathlib.Path({str(ran)!r}).write_text("ran", encoding="utf-8")
sys.stdout.write("handler-out\\n")
sys.stderr.write("handler-noise\\n")
raise SystemExit(2)
""",
    )
    snapshot = make_snapshot(
        rules=(_rule(5000),),
        handlers={"session.log": str(handler)},
    )
    code = execute(snapshot, _action(counter), log_path=tmp_path / "session.log")
    captured = capfd.readouterr()
    assert code == 0
    assert counter.read_text(encoding="utf-8") == "1"
    assert captured.err == "event-engine: fail_open error\n"
    assert captured.out == ""
    assert ran.is_file()


def test_handler_timeout_kills_the_group_and_runs_t(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    counter = tmp_path / "count"
    handler = _write_handler(
        tmp_path,
        """\
import signal
import time

signal.signal(signal.SIGTERM, signal.SIG_IGN)
time.sleep(2)
""",
    )
    snapshot = make_snapshot(
        rules=(_rule(100),),
        handlers={"session.log": str(handler)},
    )
    started = time.monotonic()
    code = execute(snapshot, _action(counter), log_path=tmp_path / "session.log")
    elapsed = time.monotonic() - started
    captured = capfd.readouterr()
    assert code == 0
    assert counter.read_text(encoding="utf-8") == "1"
    assert "event-engine: fail_open timeout" in captured.err
    assert elapsed < 1.5


def test_a_missing_t_returns_127_without_a_traceback(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "missing"
    snapshot = make_snapshot(rules=(), handlers={})
    action = Action(display="missing", argv=(str(missing),), input={})

    assert execute(snapshot, action, log_path=tmp_path / "session.log") == 127
    captured = capfd.readouterr()
    assert "cannot run missing" in captured.err
    assert "Traceback" not in captured.err


def test_a_non_executable_t_returns_126_without_a_traceback(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    command = tmp_path / "command"
    command.write_text("not executable", encoding="utf-8")
    snapshot = make_snapshot(rules=(), handlers={})
    action = Action(display="command", argv=(str(command),), input={})

    assert execute(snapshot, action, log_path=tmp_path / "session.log") == 126
    captured = capfd.readouterr()
    assert "cannot run command" in captured.err
    assert "Traceback" not in captured.err


def test_empty_argv_does_not_spawn_t(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    counter = tmp_path / "count"
    handler = _write_handler(tmp_path, "raise SystemExit(0)\n")
    action = Action(display="echo hi", argv=(), input={})
    snapshot = make_snapshot(
        rules=(_rule(5000),),
        handlers={"session.log": str(handler)},
    )
    code = execute(snapshot, action, log_path=tmp_path / "session.log")
    captured = capfd.readouterr()
    assert code == 0
    assert not counter.exists()
    assert "fail_open" not in captured.err


def test_empty_rules_skip_the_handler(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    counter = tmp_path / "count"
    spawned = tmp_path / "spawned"
    handler = _write_handler(
        tmp_path,
        f"""\
import pathlib
import sys

pathlib.Path({str(spawned)!r}).write_text("x", encoding="utf-8")
raise SystemExit(3)
""",
    )
    snapshot = make_snapshot(rules=(), handlers={"session.log": str(handler)})
    code = execute(snapshot, _action(counter), log_path=tmp_path / "session.log")
    captured = capfd.readouterr()
    assert code == 0
    assert counter.read_text(encoding="utf-8") == "1"
    assert captured.err == ""
    assert not spawned.exists()
