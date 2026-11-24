"""session.log appends one sanitized display line per call."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = (
    ROOT
    / "libraries"
    / "experimental"
    / "skills"
    / "audit"
    / "handlers"
    / "session_log.py"
)


def _run(display: str, log: str | None) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    if log is None:
        env.pop("SESSION_LOG", None)
    else:
        env["SESSION_LOG"] = log
    return subprocess.run(
        [str(SCRIPT), display],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_each_call_appends_one_line(tmp_path: Path) -> None:
    log = tmp_path / "session.log"
    assert _run("hello", str(log)).returncode == 0
    assert log.read_bytes() == b"hello\n"
    assert log.stat().st_mode & 0o777 == 0o600
    assert _run("hello", str(log)).returncode == 0
    assert log.read_bytes() == b"hello\nhello\n"


def test_a_symlink_is_not_followed(tmp_path: Path) -> None:
    target = tmp_path / "target.log"
    target.write_text("keep\n", encoding="utf-8")
    log = tmp_path / "session.log"
    log.symlink_to(target)

    assert _run("overwrite", str(log)).returncode == 1
    assert target.read_text(encoding="utf-8") == "keep\n"


def test_newlines_and_returns_become_one_line(tmp_path: Path) -> None:
    log = tmp_path / "session.log"
    assert _run("a\nb\rc", str(log)).returncode == 0
    body = log.read_bytes()
    assert body == b"a b c\n"
    assert body.count(b"\n") == 1


def test_missing_session_log_exits_without_creating_a_file(tmp_path: Path) -> None:
    log = tmp_path / "session.log"
    result = _run("hello", None)
    assert result.returncode == 1
    assert not log.exists()


def test_empty_display_writes_a_newline(tmp_path: Path) -> None:
    log = tmp_path / "session.log"
    result = _run("", str(log))
    assert result.returncode == 0
    assert log.read_bytes() == b"\n"
