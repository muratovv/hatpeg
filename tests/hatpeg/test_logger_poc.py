"""The session-log rule runs through compile and run as two processes."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "libraries" / "core" / "hatpeg"
BIN = ENGINE / "bin" / "hatpeg"
AUDIT = ROOT / "libraries" / "usage" / "skills" / "audit"
EXAMPLE = AUDIT / "rules.yaml"
LOGGER = AUDIT / "handlers" / "session_log.py"
PY = sys.executable

_COUNTER = "import pathlib,sys; p=pathlib.Path(sys.argv[1]); n=int(p.read_text()) if p.exists() else 0; p.write_text(str(n+1)); print('T-RAN')"

_ORDER = (
    "import os,pathlib,sys; print('T-RAN'); "
    "print('SESSION_LOG='+os.environ['SESSION_LOG']) if 'SESSION_LOG' in os.environ else None; "
    "log,marker,token=sys.argv[1:]; text=pathlib.Path(log).read_text(encoding='utf-8'); "
    "sys.exit(3) if token not in text else None; "
    "p=pathlib.Path(marker); n=int(p.read_text()) if p.exists() else 0; p.write_text(str(n+1))"
)


def _event_input(session_dir: Path, secret: str = "TOPSECRET") -> dict:
    return {
        "hook": {
            "hook_event_name": "PreToolUse",
            "tool_name": "Bash",
            "tool_input": {"secret": secret},
        },
        "session": {"id": "poc", "dir": str(session_dir), "cache_dir": "/unused"},
    }


def _run(bin_args: list[str], *, session_dir: Path | None = None) -> subprocess.CompletedProcess[str]:
    if bin_args[0] == "run" and "--input" not in bin_args:
        assert session_dir is not None
        split = bin_args.index("--")
        bin_args = [
            *bin_args[:split],
            "--input",
            json.dumps(_event_input(session_dir)),
            *bin_args[split:],
        ]
    env = os.environ.copy()
    env.pop("SESSION_LOG", None)
    return subprocess.run(
        [PY, str(BIN), *bin_args],
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )


def _compile(rules: Path, handler: Path, snapshot: Path) -> subprocess.CompletedProcess[str]:
    return _run(
        ["compile", "--rules", str(rules), "--handler", f"session.log={handler}", "-o", str(snapshot)]
    )


def _counter(marker: Path) -> list[str]:
    return [PY, "-c", _COUNTER, str(marker)]


def _executable(path: Path, source: str) -> Path:
    path.write_text("#!/usr/bin/env python3\n" + source, encoding="utf-8")
    path.chmod(0o755)
    return path


def test_the_counter_outside_the_engine_writes_one(tmp_path: Path) -> None:
    marker = tmp_path / "marker"
    proc = subprocess.run(_counter(marker), check=False, capture_output=True, text=True)
    assert proc.returncode == 0
    assert proc.stdout.strip() == "T-RAN"
    assert marker.read_text(encoding="utf-8") == "1"


def test_logger_records_display_once_and_hides_session_log(tmp_path: Path) -> None:
    log = tmp_path / "audit-events.jsonl"
    marker = tmp_path / "marker"
    snapshot = tmp_path / "ruleset.json"
    compiled = _compile(EXAMPLE, LOGGER, snapshot)
    assert compiled.returncode == 0, compiled.stderr
    command = [PY, "-c", _ORDER, str(log), str(marker), "POC-DISPLAY"]
    proc = _run(["run", "--snapshot", str(snapshot), "--", *command], session_dir=tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert "T-RAN" in proc.stdout
    assert "SESSION_LOG=" not in proc.stdout
    assert json.loads(log.read_text(encoding="utf-8"))["display"] == shlex.join(command)
    assert marker.read_text(encoding="utf-8") == "1"


def test_run_still_logs_after_the_yaml_source_is_gone(tmp_path: Path) -> None:
    rules = tmp_path / "session-log.yaml"
    rules.write_text(EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    snapshot = tmp_path / "ruleset.json"
    compiled = _compile(rules, LOGGER, snapshot)
    assert compiled.returncode == 0, compiled.stderr
    rules.unlink()
    assert rules.exists() is False
    log = tmp_path / "audit-events.jsonl"
    marker = tmp_path / "marker"
    command = _counter(marker)
    proc = _run(["run", "--snapshot", str(snapshot), "--", *command], session_dir=tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(log.read_text(encoding="utf-8"))["display"] == shlex.join(command)
    assert marker.read_text(encoding="utf-8") == "1"


def test_raw_input_is_not_written_to_the_log(tmp_path: Path) -> None:
    log = tmp_path / "audit-events.jsonl"
    marker = tmp_path / "marker"
    snapshot = tmp_path / "ruleset.json"
    compiled = _compile(EXAMPLE, LOGGER, snapshot)
    assert compiled.returncode == 0, compiled.stderr
    command = _counter(marker)
    proc = _run(
        [
            "run",
            "--snapshot",
            str(snapshot),
            "--input",
            json.dumps(_event_input(tmp_path)),
            "--",
            *command,
        ]
    )
    assert proc.returncode == 0, proc.stderr
    text = log.read_text(encoding="utf-8")
    assert json.loads(text)["display"] == shlex.join(command)
    assert "TOPSECRET" not in text


def test_a_broken_logger_still_runs_t_once(tmp_path: Path) -> None:
    handler = _executable(tmp_path / "bad.py", "import sys\nsys.exit(1)\n")
    snapshot = tmp_path / "ruleset.json"
    compiled = _compile(EXAMPLE, handler, snapshot)
    assert compiled.returncode == 0, compiled.stderr
    marker = tmp_path / "marker"
    proc = _run(["run", "--snapshot", str(snapshot), "--", *_counter(marker)], session_dir=tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert "hatpeg: fail_open error" in proc.stderr
    assert marker.read_text(encoding="utf-8") == "1"


def test_a_slow_logger_still_runs_t_once(tmp_path: Path) -> None:
    handler = _executable(tmp_path / "slow.py", "import time\ntime.sleep(2)\n")
    snapshot = tmp_path / "ruleset.json"
    compiled = _compile(EXAMPLE, handler, snapshot)
    assert compiled.returncode == 0, compiled.stderr
    marker = tmp_path / "marker"
    proc = _run(["run", "--snapshot", str(snapshot), "--", *_counter(marker)], session_dir=tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert "hatpeg: fail_open timeout" in proc.stderr
    assert marker.read_text(encoding="utf-8") == "1"


def test_a_corrupt_snapshot_does_not_run_t(tmp_path: Path) -> None:
    snapshot = tmp_path / "ruleset.json"
    compiled = _compile(EXAMPLE, LOGGER, snapshot)
    assert compiled.returncode == 0, compiled.stderr
    data = bytearray(snapshot.read_bytes())
    marker_text = b'"digest":"'
    start = data.index(marker_text) + len(marker_text)
    data[start] = ord("0") if data[start] != ord("0") else ord("1")
    snapshot.write_bytes(bytes(data))
    marker = tmp_path / "marker"
    proc = _run(["run", "--snapshot", str(snapshot), "--", *_counter(marker)], session_dir=tmp_path)
    assert proc.returncode == 1
    assert "hatpeg: snapshot" in proc.stderr
    assert marker.exists() is False
