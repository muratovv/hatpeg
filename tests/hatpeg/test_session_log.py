"""The audit handler writes versioned, isolated JSONL tool events."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "libraries" / "usage" / "skills" / "audit" / "handlers" / "session_log.py"


def _input(
    tmp_path: Path,
    event: str = "PreToolUse",
    call_id: str | None = "call-1",
    secret: str = "secret-body",
) -> dict:
    cache = tmp_path / "cache"
    cache.mkdir(exist_ok=True)
    hook = {
        "hook_event_name": event,
        "tool_name": "Write",
        "tool_input": {"file_path": "notes.txt", "content": secret},
        "cwd": "work",
        "agent": "grok",
    }
    if call_id is not None:
        hook["tool_use_id"] = call_id
    return {
        "hook": hook,
        "session": {"id": "session-1", "role": "maintainer", "provider": "grok", "cache_dir": str(cache)},
    }


def _run(
    display: str,
    data: dict,
    log: Path,
    *extra: str,
    env_extra: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["SESSION_LOG"] = str(log)
    env.pop("AI_HATS_AUDIT_EVENTS_LOG_PATH", None)
    env.pop("AI_HATS_AUDIT_EVENTS_PAYLOAD", None)
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        [str(SCRIPT), display, json.dumps(data), *extra],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def _events(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_metadata_pre_post_events_include_a_correlated_duration(tmp_path: Path) -> None:
    log = tmp_path / "events.jsonl"
    assert _run("Write\nnotes", _input(tmp_path), log).returncode == 0
    assert _run("Write\nnotes", _input(tmp_path, "PostToolUse"), log).returncode == 0

    pre, post = _events(log)
    assert pre["v"] == post["v"] == "audit-events/v1"
    assert pre["event"] == "PreToolUse"
    assert post["event"] == "PostToolUse"
    assert pre["display"] == "Write\nnotes"
    expected_session = {"id": "session-1", "role": "maintainer", "provider": "grok", "agent": "grok"}
    assert pre["session"] == post["session"] == expected_session
    assert "session_id" not in pre and "role" not in pre and "agent" not in pre
    assert pre["call_id"] == post["call_id"] == "call-1"
    assert "time" not in pre
    assert post["time"]["date_start"] == pre["ts"]
    assert "status" not in post["time"]
    assert post["time"]["basis"] == "pre_post_handler_monotonic"
    assert type(post["time"]["duration_ms"]) is int and post["time"]["duration_ms"] >= 0
    assert "secret-body" not in log.read_text(encoding="utf-8")
    assert log.stat().st_mode & 0o777 == 0o600


def test_missing_call_id_and_missing_pre_have_explicit_time_status(tmp_path: Path) -> None:
    log = tmp_path / "events.jsonl"
    assert _run("one", _input(tmp_path, "PostToolUse", None), log).returncode == 0
    assert _run("two", _input(tmp_path, "PostToolUse", "no-pre"), log).returncode == 0
    missing_id, missing_pre = _events(log)
    assert missing_id["time"]["date_start"] is None
    assert missing_id["time"]["duration_ms"] is None
    assert missing_id["time"]["status"] == "missing_call_id"
    assert missing_pre["time"]["date_start"] is None
    assert missing_pre["time"]["duration_ms"] is None
    assert missing_pre["time"]["status"] == "missing_pre"


def test_duplicate_pre_and_duplicate_post_are_not_guessed(tmp_path: Path) -> None:
    log = tmp_path / "events.jsonl"
    _run("one", _input(tmp_path), log)
    _run("two", _input(tmp_path), log)
    _run("post", _input(tmp_path, "PostToolUse"), log)
    assert _events(log)[-1]["time"]["status"] == "ambiguous"

    other = tmp_path / "other.jsonl"
    _run("pre", _input(tmp_path, call_id="other"), other)
    _run("post", _input(tmp_path, "PostToolUse", "other"), other)
    _run("post", _input(tmp_path, "PostToolUse", "other"), other)
    assert _events(other)[-1]["time"]["status"] == "duplicate_post"


def test_a_contended_state_lock_returns_a_null_duration(tmp_path: Path) -> None:
    log = tmp_path / "events.jsonl"
    data = _input(tmp_path)
    _run("pre", data, log)
    session_id = "session-1"
    call_id = "call-1"
    digest = hashlib.sha256(f"{session_id}\0{call_id}".encode()).hexdigest()
    lock_path = tmp_path / "cache" / "audit-events-state" / f"{digest}.lock"
    descriptor = os.open(lock_path, os.O_RDWR)
    fcntl.flock(descriptor, fcntl.LOCK_EX)
    try:
        result = _run("post", _input(tmp_path, "PostToolUse"), log)
    finally:
        fcntl.flock(descriptor, fcntl.LOCK_UN)
        os.close(descriptor)
    assert result.returncode == 0
    post = _events(log)[-1]
    assert post["time"]["date_start"] is None
    assert post["time"]["duration_ms"] is None
    assert post["time"]["status"] == "contended"


def test_full_payload_is_opt_in_and_environment_overrides_yaml(tmp_path: Path) -> None:
    log = tmp_path / "events.jsonl"
    result = _run(
        "Write notes",
        _input(tmp_path),
        log,
        "--payload",
        "metadata",
        env_extra={"AI_HATS_AUDIT_EVENTS_PAYLOAD": "full"},
    )
    assert result.returncode == 0
    record = _events(log)[0]
    assert record["tool_input"]["content"] == "secret-body"


def test_output_environment_overrides_yaml_and_keeps_sessions_separate(tmp_path: Path) -> None:
    default = tmp_path / "default.jsonl"
    yaml_path = tmp_path / "yaml-session-1.jsonl"
    env_path = tmp_path / "env-session-1.jsonl"
    result = _run(
        "event",
        _input(tmp_path),
        default,
        "--output",
        str(tmp_path / "yaml-{session_id}.jsonl"),
        env_extra={"AI_HATS_AUDIT_EVENTS_LOG_PATH": str(tmp_path / "env-{session_id}.jsonl")},
    )
    assert result.returncode == 0
    assert env_path.is_file()
    assert not yaml_path.exists()
    assert not default.exists()


def test_a_static_custom_output_is_rejected(tmp_path: Path) -> None:
    log = tmp_path / "events.jsonl"
    result = _run("event", _input(tmp_path), log, "--output", str(tmp_path / "shared.jsonl"))
    assert result.returncode == 1
    assert "session_id" in result.stderr
    assert not log.exists()


def test_traversal_session_ids_are_rejected(tmp_path: Path) -> None:
    nested = tmp_path / "logs"
    nested.mkdir()
    template = str(nested / "{session_id}" / "events.jsonl")
    for bad_id in ("..", ".", "a\\b", "a/b"):
        data = _input(tmp_path)
        data["session"]["id"] = bad_id
        result = _run("event", data, tmp_path / "default.jsonl", "--output", template)
        assert result.returncode == 1, bad_id
        assert "invalid session id" in result.stderr
    assert not (tmp_path / "events.jsonl").exists()


def test_a_symlink_is_not_followed(tmp_path: Path) -> None:
    target = tmp_path / "target.jsonl"
    target.write_text("keep\n", encoding="utf-8")
    log = tmp_path / "events.jsonl"
    log.symlink_to(target)

    assert _run("event", _input(tmp_path), log).returncode == 1
    assert target.read_text(encoding="utf-8") == "keep\n"


def test_concurrent_appends_are_whole_json_lines(tmp_path: Path) -> None:
    log = tmp_path / "events.jsonl"

    def write(index: int) -> int:
        return _run(f"event-{index}", _input(tmp_path, call_id=f"call-{index}"), log).returncode

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert set(pool.map(write, range(24))) == {0}
    events = _events(log)
    assert len(events) == 24
    assert {event["display"] for event in events} == {f"event-{index}" for index in range(24)}
