"""A grok HITL plan publishes the rules, and the closed commands stop on the decorator."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path

import yaml
from ai_hats.env import (
    ENV_LIBRARY_DIR,
    ENV_RUN_MODE,
    ENV_RUN_MODE_HITL,
    ENV_SESSION_CACHE_DIR,
)
from ai_hats.processing import Root, compose
from ai_hats.session_artifacts import RunMode, SessionPolicy
from ai_hats.session_plan import plan_session, probe_host
from ai_hats.surfaces.grok.hook_dispatcher import dispatch_hook
from ai_hats.surfaces.grok.provider import GrokSurface
from ai_hats.surfaces.plan import apply
from ai_hats_core.layout import ProjectLayout
from ai_hats_observe.trace import ENV_SESSION_ID

ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "libraries" / "experimental" / "skills" / "consent-engine"
sys.path.insert(0, str(ENGINE))

from consentlib import (
    Operation,
    load_operations,
    load_settings,
    parse_rule_file,
    rules_dir,
)

_GIT_PUSH = Operation(name="git.push", binary="git", args=("push",))
_MAKE_DEPLOY = Operation(name="make.deploy", binary="make", args=("deploy",))


def _expression() -> str:
    document = yaml.safe_load(
        (ROOT / "libraries" / "experimental" / "consent-probe.yaml").read_text(encoding="utf-8")
    )
    return document["expr"]


def _payload(command: str, cwd: Path) -> str:
    return json.dumps(
        {
            "hook_event_name": "PreToolUse",
            "toolName": "run_terminal_command",
            "toolInput": {
                "command": command,
                "description": "Run consent verb once and wait",
            },
            "cwd": str(cwd),
        }
    )


def _dispatch(capsys, command: str, cwd: Path) -> dict | None:
    code = dispatch_hook("PreToolUse", stdin=io.StringIO(_payload(command, cwd)))
    assert code == 0
    spoken = capsys.readouterr().out
    if spoken == "":
        return None
    return json.loads(spoken)["hookSpecificOutput"]


def _run(argv: list[str], env: dict[str, str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        argv,
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_grok_plan_closes_push_and_deploy(tmp_path: Path, monkeypatch, capsys) -> None:
    layout = ProjectLayout(root=ROOT, base=ROOT / ".agent" / "ai-hats")
    library = ROOT / "libraries" / "experimental"
    composition = compose(
        _expression(),
        [Root(library)],
        layout=layout,
        diagnostics=[],
    )
    session = tmp_path / "session"
    surface = GrokSurface()
    plan = plan_session(
        composition,
        surface,
        run_mode=RunMode.HITL,
        policy=SessionPolicy(),
        root=session,
        layout=layout,
        host=probe_host(surface=surface, cwd=ROOT),
    )
    apply(plan)

    catalog = Path(plan.env[ENV_LIBRARY_DIR])
    assert catalog == session / "library"
    assert catalog.is_dir()
    monkeypatch.setenv(ENV_LIBRARY_DIR, str(catalog))
    monkeypatch.delenv("CONSENT_RULES", raising=False)
    loaded = load_operations(rules_dir(load_settings()))
    assert parse_rule_file(catalog / "rules" / "git-push.md") == [_GIT_PUSH]
    assert _GIT_PUSH in loaded
    assert parse_rule_file(catalog / "rules" / "deploy.md") == [_MAKE_DEPLOY]
    assert (catalog / "hooks" / "consent-engine" / "git-push.yaml").is_file()

    parts = plan.env["PATH"].split(os.pathsep)
    decorator_bin = Path(parts[0])
    git = decorator_bin / "git"
    consent = decorator_bin / "consent"
    assert decorator_bin.is_dir()
    assert git.is_file()
    assert consent.is_file()
    # The mirror writes a link out as a regular file. The bytes are the decorator.
    assert git.read_bytes() == consent.read_bytes()
    assert (decorator_bin / "make").read_bytes() == consent.read_bytes()
    mirror = decorator_bin.parent
    manifest = json.loads((session / "hooks.json").read_text(encoding="utf-8"))
    command = Path(manifest["hooks"]["PreToolUse"][0]["command"])
    assert command == mirror / "hooks" / "hook.py"
    assert command.is_file()
    assert all("consent-wrapper" not in part for part in parts)
    assert plan.env[ENV_RUN_MODE] == ENV_RUN_MODE_HITL
    assert plan.env[ENV_SESSION_CACHE_DIR] == str(session)

    store = tmp_path / "store"
    for key, value in plan.env.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv(ENV_SESSION_ID, session.name)
    monkeypatch.delenv("CONSENT_RULES", raising=False)
    monkeypatch.delenv("CONSENT_TICKET", raising=False)
    monkeypatch.setenv("CONSENT_DIR", str(store))

    asked = _dispatch(capsys, "consent git.push 20", tmp_path)
    assert asked is not None
    assert asked["permissionDecision"] == "ask", asked
    updated = asked["updatedInput"]["command"]
    ticket_id, _, rest = updated.partition(" ")
    key, _, value = ticket_id.partition("=")
    assert key == "CONSENT_TICKET"
    assert rest == "consent git.push 20"
    assert _dispatch(capsys, "git status", tmp_path) is None
    assert _dispatch(capsys, "make plain", tmp_path) is None
    assert _dispatch(capsys, "git push", tmp_path) is None
    assert _dispatch(capsys, "make deploy", tmp_path) is None

    real = tmp_path / "real"
    real.mkdir()
    marker = tmp_path / "marker"
    script = "#!/bin/sh\nprintf '%s\\n' \"$1\" > \"$CONSENT_MARKER\"\n"
    for name in ("git", "make"):
        program = real / name
        program.write_text(script, encoding="utf-8")
        program.chmod(0o755)
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join([str(decorator_bin), str(real), *parts[1:]])
    env["CONSENT_MARKER"] = str(marker)
    env.pop("CONSENT_TICKET", None)

    def closed(binary: str, arg: str) -> subprocess.CompletedProcess[str]:
        marker.unlink(missing_ok=True)
        return _run([str(decorator_bin / binary), arg], env, tmp_path)

    push = closed("git", "push")
    assert push.returncode == 2
    assert push.stderr == "consent git.push 20\n"
    assert not marker.exists()
    deploy = closed("make", "deploy")
    assert deploy.returncode == 2
    assert deploy.stderr == "consent make.deploy 20\n"
    assert not marker.exists()
    status = closed("git", "status")
    assert status.returncode == 0
    assert status.stderr == ""
    assert marker.read_text(encoding="utf-8") == "status\n"
    plain = closed("make", "plain")
    assert plain.returncode == 0
    assert plain.stderr == ""
    assert marker.read_text(encoding="utf-8") == "plain\n"

    bare = _run([str(decorator_bin / "consent"), "git.push", "20"], env, tmp_path)
    assert bare.returncode == 1
    assert bare.stderr == "consent: no ticket\n"
    assert not (store / "grants" / "git.push.json").exists()

    env["CONSENT_TICKET"] = value
    granted = _run([str(decorator_bin / "consent"), "git.push", "20"], env, tmp_path)
    assert granted.returncode == 0
    grant = json.loads((store / "grants" / "git.push.json").read_text(encoding="utf-8"))
    assert grant["ticket_id"] == value
    env.pop("CONSENT_TICKET")
    again = closed("git", "push")
    assert again.returncode == 0
    assert again.stderr == ""
    assert marker.read_text(encoding="utf-8") == "push\n"

    deploy_ask = _dispatch(capsys, "consent make.deploy 20", tmp_path)
    assert deploy_ask is not None
    assert deploy_ask["permissionDecision"] == "ask"
    deploy_ticket, _, deploy_rest = deploy_ask["updatedInput"]["command"].partition(" ")
    _, _, deploy_value = deploy_ticket.partition("=")
    assert deploy_rest == "consent make.deploy 20"
    env["CONSENT_TICKET"] = deploy_value
    _run([str(decorator_bin / "consent"), "make.deploy", "20"], env, tmp_path)
    env.pop("CONSENT_TICKET")
    deployed = closed("make", "deploy")
    assert deployed.returncode == 0
    assert deployed.stderr == ""
    assert marker.read_text(encoding="utf-8") == "deploy\n"
