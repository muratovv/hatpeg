"""A grok session calls the hatpeg hook on every tool and runs it once."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path

import yaml
from ai_hats.env import ENV_LIBRARY_DIR, ENV_SESSION_CACHE_DIR
from ai_hats.processing import candidate_roots, compose
from ai_hats.session_artifacts import RunMode
from ai_hats.session_plan import plan_session, probe_host, run_build_hooks
from ai_hats.surfaces.grok.hook_dispatcher import dispatch_hook
from ai_hats.surfaces.grok.provider import GrokSurface
from ai_hats.surfaces.plan import apply
from ai_hats_core.layout import ProjectLayout
from ai_hats_observe.trace import ENV_SESSION_ID

ROOT = Path(__file__).resolve().parents[2]
LIBRARY = ROOT / "libraries"


def _roots():
    return candidate_roots([LIBRARY], builtin_root=None)


def _expression() -> str:
    document = yaml.safe_load((LIBRARY / "usage" / "event-log.yaml").read_text(encoding="utf-8"))
    return document["expr"]


def _payload(event: str, tool: str, tool_input: dict) -> str:
    return json.dumps(
        {
            "hook_event_name": event,
            "toolName": tool,
            "toolInput": tool_input,
            "toolUseId": "call-1",
            "cwd": "work",
        }
    )


def test_hatpeg_composite_separates_core_engine_from_audit_usage() -> None:
    layout = ProjectLayout(root=ROOT, base=ROOT / ".agent" / "ai-hats")
    roots = _roots()
    assert [root.path.name for root in roots] == ["core", "usage"]
    diagnostics: list = []
    engine = compose("hatpeg", roots, layout=layout, diagnostics=diagnostics)
    assert diagnostics == []
    assert engine.skills == ()
    assert len(engine.hooks.runtime) == 2
    assert any(h.app == "build" and h.at == "materialize" for h in engine.hooks.external)

    event_log = compose("event-log", roots, layout=layout, diagnostics=diagnostics)
    assert diagnostics == []
    assert [skill.name for skill in event_log.skills] == ["skills::audit"]
    assert len(event_log.hooks.runtime) == 2


def test_every_tool_is_logged_and_left_to_the_harness(tmp_path: Path, monkeypatch, capsys) -> None:
    layout = ProjectLayout(root=ROOT, base=ROOT / ".agent" / "ai-hats")
    composition = compose(_expression(), _roots(), layout=layout, diagnostics=[])
    session = tmp_path / "session"
    plan = plan_session(
        composition,
        GrokSurface(),
        run_mode=RunMode.HITL,
        root=session,
        layout=layout,
        host=probe_host(surface=GrokSurface(), cwd=ROOT),
    )
    apply(plan)
    run_build_hooks(plan, layout=layout)
    manifest = json.loads((session / "hooks.json").read_text(encoding="utf-8"))
    assert set(manifest["hooks"]) == {"PreToolUse", "PostToolUse"}
    for rows in manifest["hooks"].values():
        assert len(rows) == 1
        assert rows[0]["matcher"] == "*"
        assert rows[0]["command"] == str(session / "hooks" / "hatpeg" / "hooks" / "tool.py")
    assert not (session / "skills" / "hatpeg").exists()
    for key, value in plan.env.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv(ENV_SESSION_ID, session.name)
    assert plan.env[ENV_SESSION_CACHE_DIR] == str(session)
    assert Path(plan.env[ENV_LIBRARY_DIR]).is_dir()

    snap = session / "hatpeg.json"
    assert snap.is_file()
    bound = session / "skills" / "audit" / "handlers" / "session_log.py"
    assert json.loads(snap.read_text(encoding="utf-8"))["handlers"]["session.log"] == str(bound)
    written = snap.read_text(encoding="utf-8")

    artifacts = tmp_path / "artifacts"
    artifacts.mkdir()
    monkeypatch.setenv(
        "AI_HATS_SESSION_IDENTITY",
        json.dumps(
            {
                "v": 1,
                "id": session.name,
                "role": "maintainer",
                "provider": "grok",
                "session_dir": str(artifacts),
                "session_cache_dir": str(session),
            }
        ),
    )
    marker = tmp_path / "should-not-run"
    log_path = artifacts / "audit-events.jsonl"
    assert not log_path.exists()
    code = dispatch_hook(
        "PreToolUse",
        stdin=io.StringIO(
            _payload("PreToolUse", "run_terminal_command", {"command": f"touch {marker}"})
        ),
    )
    assert code == 0
    assert capsys.readouterr().out == ""
    code = dispatch_hook(
        "PostToolUse",
        stdin=io.StringIO(
            _payload("PostToolUse", "write", {"file_path": "notes.txt", "content": "secret-body"})
        ),
    )
    assert code == 0
    assert capsys.readouterr().out == ""
    log = log_path.read_text(encoding="utf-8")
    pre, post = [json.loads(line) for line in log.splitlines()]
    assert pre["display"] == f"touch {marker}"
    assert post["display"] == "Write notes.txt"
    assert pre["event"] == "PreToolUse"
    assert post["event"] == "PostToolUse"
    assert post["time"]["date_start"] == pre["ts"]
    assert "status" not in post["time"]
    assert type(post["time"]["duration_ms"]) is int
    assert "secret-body" not in log
    assert marker.exists() is False
    assert snap.read_text(encoding="utf-8") == written


def test_a_missing_snapshot_is_not_written(tmp_path: Path) -> None:
    engine = LIBRARY / "core" / "hooks" / "hatpeg" / "hooks" / "tool.py"
    env = dict(os.environ)
    env["AI_HATS_SESSION_CACHE_DIR"] = str(tmp_path)
    proc = subprocess.run(
        [sys.executable, str(engine)],
        input=json.dumps({"tool_name": "Bash", "tool_input": {"command": "true"}}),
        text=True,
        capture_output=True,
        timeout=30,
        env=env,
        check=False,
    )
    assert proc.returncode == 0
    assert "no snapshot" in proc.stderr
    assert (tmp_path / "hatpeg.json").exists() is False


def test_an_invalid_utf8_snapshot_fails_open(tmp_path: Path) -> None:
    engine = LIBRARY / "core" / "hooks" / "hatpeg" / "hooks" / "tool.py"
    (tmp_path / "hatpeg.json").write_bytes(b"\xff")
    env = dict(os.environ)
    env["AI_HATS_SESSION_CACHE_DIR"] = str(tmp_path)
    proc = subprocess.run(
        [sys.executable, str(engine)],
        input=json.dumps({"tool_name": "Bash", "tool_input": {"command": "true"}}),
        text=True,
        capture_output=True,
        timeout=30,
        env=env,
        check=False,
    )
    assert proc.returncode == 0
    assert "snapshot is not json" in proc.stderr
    assert "Traceback" not in proc.stderr
