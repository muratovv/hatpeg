"""Grok's dispatcher keeps a ticketed ask in HITL and drops it otherwise."""

from __future__ import annotations

import io
import json
import shutil
from pathlib import Path

from ai_hats.env import ENV_RUN_MODE, ENV_RUN_MODE_HITL
from ai_hats.surfaces.grok.hook_dispatcher import dispatch_hook

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / "libraries" / "experimental" / "skills" / "consent-engine"
RULE = (ROOT / "tests" / "probe" / "rules" / "consent-probe" / "rule.md").read_text(
    encoding="utf-8"
)


def _mirror(cache: Path) -> Path:
    mirrored = cache / "skills" / "consent-engine"
    shutil.copytree(SKILL, mirrored)
    hook = mirrored / "hooks" / "hook.py"
    hook.chmod(0o755)
    (cache / "hooks.json").write_text(
        json.dumps(
            {
                "version": 1,
                "session": {"id": "sid-grok", "ai_hats_dir": "/project/.agent/ai-hats"},
                "hooks": {
                    "PreToolUse": [
                        {
                            "matcher": "Bash",
                            "command": str(hook),
                            "tag": "ai-hats:consent-engine:PreToolUse:Bash:hook",
                        }
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    return hook


def _env(monkeypatch, cache: Path, store: Path, rules: Path) -> None:
    monkeypatch.setenv("AI_HATS_SESSION_ID", "sid-grok")
    monkeypatch.setenv("AI_HATS_DIR", "/project/.agent/ai-hats")
    monkeypatch.setenv("AI_HATS_SESSION_CACHE_DIR", str(cache))
    monkeypatch.setenv("CONSENT_DIR", str(store))
    monkeypatch.setenv("CONSENT_RULES", str(rules))
    monkeypatch.delenv("AI_HATS_LIBRARY_DIR", raising=False)
    monkeypatch.delenv("CONSENT_TICKET", raising=False)
    monkeypatch.delenv(ENV_RUN_MODE, raising=False)


def _rules(tmp_path: Path) -> Path:
    rules = tmp_path / "rules"
    rules.mkdir()
    (rules / "consent-probe.md").write_text(RULE, encoding="utf-8")
    return rules


def _payload(command: str) -> str:
    return json.dumps(
        {
            "hook_event_name": "PreToolUse",
            "toolName": "run_terminal_command",
            "toolInput": {"command": command, "description": "Run consent verb once and wait"},
            "cwd": "work",
        }
    )


def _said(capsys) -> dict:
    return json.loads(capsys.readouterr().out)["hookSpecificOutput"]


def test_hitl_carries_the_ask_and_the_ticket(tmp_path: Path, monkeypatch, capsys) -> None:
    cache = tmp_path / "cache"
    _mirror(cache)
    _env(monkeypatch, cache, tmp_path / "store", _rules(tmp_path))
    monkeypatch.setenv(ENV_RUN_MODE, ENV_RUN_MODE_HITL)
    code = dispatch_hook("PreToolUse", stdin=io.StringIO(_payload("consent make.probe 20")))
    assert code == 0
    spoken = _said(capsys)
    assert spoken["permissionDecision"] == "ask"
    assert "make.probe needs your consent." in spoken["permissionDecisionReason"]
    assert "CONSENT_TICKET=" in spoken["updatedInput"]["command"]
    assert spoken["updatedInput"]["description"] == "Run consent verb once and wait"


def test_without_hitl_a_ticketed_ask_becomes_a_deny(tmp_path: Path, monkeypatch, capsys) -> None:
    cache = tmp_path / "cache"
    _mirror(cache)
    _env(monkeypatch, cache, tmp_path / "store", _rules(tmp_path))
    code = dispatch_hook("PreToolUse", stdin=io.StringIO(_payload("consent make.probe 20")))
    assert code == 0
    spoken = _said(capsys)
    assert spoken["permissionDecision"] == "deny"
    assert "updatedInput" not in spoken


def test_make_probe_is_not_an_ask(tmp_path: Path, monkeypatch, capsys) -> None:
    cache = tmp_path / "cache"
    _mirror(cache)
    _env(monkeypatch, cache, tmp_path / "store", _rules(tmp_path))
    monkeypatch.setenv(ENV_RUN_MODE, ENV_RUN_MODE_HITL)
    code = dispatch_hook("PreToolUse", stdin=io.StringIO(_payload("make probe")))
    assert code == 0
    assert capsys.readouterr().out == ""


def test_env_make_probe_stays_a_deny_in_hitl(tmp_path: Path, monkeypatch, capsys) -> None:
    cache = tmp_path / "cache"
    _mirror(cache)
    _env(monkeypatch, cache, tmp_path / "store", _rules(tmp_path))
    monkeypatch.setenv(ENV_RUN_MODE, ENV_RUN_MODE_HITL)
    code = dispatch_hook("PreToolUse", stdin=io.StringIO(_payload("env make probe")))
    assert code == 0
    spoken = _said(capsys)
    assert spoken["permissionDecision"] == "deny"
    assert "updatedInput" not in spoken
