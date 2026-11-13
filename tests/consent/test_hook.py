"""The hook asks on the verb and denies a bypass. It does not ask on make."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOOK = ROOT / "libraries" / "experimental" / "skills" / "consent-engine" / "hooks" / "hook.py"
RULE = (ROOT / "tests" / "probe" / "rules" / "consent-probe" / "rule.md").read_text(
    encoding="utf-8"
)


def test_the_hook_launcher_is_the_consent_program() -> None:
    assert HOOK.is_file()
    assert not HOOK.is_symlink()
    assert "hook_main" in HOOK.read_text(encoding="utf-8")


def _hook(
    tmp_path: Path,
    command: str,
    *,
    rule_text: str | None = RULE,
    tool_input: dict | None = None,
    extra: dict | None = None,
) -> tuple[subprocess.CompletedProcess[str], Path]:
    rules = tmp_path / "rules"
    rules.mkdir()
    if rule_text is not None:
        (rules / "consent-probe.md").write_text(rule_text, encoding="utf-8")
    store = tmp_path / "store"
    env = os.environ.copy()
    env.pop("AI_HATS_LIBRARY_DIR", None)
    env["CONSENT_DIR"] = str(store)
    env["CONSENT_RULES"] = str(rules)
    env.pop("CONSENT_TICKET", None)
    payload = {"command": command}
    if tool_input is not None:
        payload.update(tool_input)
    event = {"tool_input": payload}
    if extra is not None:
        event.update(extra)
    result = subprocess.run(
        [str(HOOK)],
        cwd=tmp_path,
        env=env,
        input=json.dumps(event),
        capture_output=True,
        text=True,
        check=False,
    )
    return result, store


def _spoken(result: subprocess.CompletedProcess[str]) -> dict:
    return json.loads(result.stdout)["hookSpecificOutput"]


def test_the_verb_is_asked_and_the_ticket_names_the_operation(tmp_path: Path) -> None:
    result, store = _hook(tmp_path, "consent make.probe 20")
    assert result.returncode == 0
    spoken = _spoken(result)
    assert spoken["permissionDecision"] == "ask"
    assert spoken["permissionDecisionReason"] == "make.probe needs your consent."
    command = spoken["updatedInput"]["command"]
    ticket_id, _, rest = command.partition(" ")
    key, _, value = ticket_id.partition("=")
    assert key == "CONSENT_TICKET"
    assert rest == "consent make.probe 20"
    body = json.loads((store / "tickets" / value).read_text(encoding="utf-8"))
    assert body == {"name": "make.probe", "minutes": 20}


def test_the_ask_keeps_the_description(tmp_path: Path) -> None:
    result, _store = _hook(
        tmp_path,
        "consent make.probe 20",
        tool_input={"description": "Run consent verb once and wait"},
    )
    updated = _spoken(result)["updatedInput"]
    assert updated["description"] == "Run consent verb once and wait"
    assert updated["command"].startswith("CONSENT_TICKET=")
    assert updated["command"].endswith("consent make.probe 20")


def test_always_approve_is_denied_and_writes_no_ticket(tmp_path: Path) -> None:
    result, store = _hook(
        tmp_path,
        "consent make.probe 20",
        extra={"native": {"permissionMode": "bypassPermissions"}},
    )
    assert result.returncode == 0
    spoken = _spoken(result)
    assert spoken["permissionDecision"] == "deny"
    assert "updatedInput" not in spoken
    assert not (store / "tickets").exists()


def test_always_approve_lets_a_plain_command_through(tmp_path: Path) -> None:
    result, _store = _hook(
        tmp_path,
        "make build",
        extra={"native": {"permissionMode": "bypassPermissions"}},
    )
    assert result.returncode == 0
    assert result.stdout.strip() == ""


def test_the_ask_lands_in_the_command_directory(tmp_path: Path) -> None:
    process_cwd = tmp_path / "process"
    process_cwd.mkdir()
    command_dir = tmp_path / "command"
    rules = command_dir / ".consent" / "rules"
    rules.mkdir(parents=True)
    (rules / "consent-probe.md").write_text(RULE, encoding="utf-8")
    env = os.environ.copy()
    env.pop("AI_HATS_LIBRARY_DIR", None)
    env.pop("CONSENT_DIR", None)
    env.pop("CONSENT_RULES", None)
    env.pop("CONSENT_TICKET", None)
    payload = {
        "tool_input": {
            "command": "consent make.probe 20",
            "description": "Run consent verb once and wait",
        },
        "cwd": str(command_dir),
    }
    result = subprocess.run(
        [str(HOOK)],
        cwd=process_cwd,
        env=env,
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    spoken = json.loads(result.stdout)["hookSpecificOutput"] if result.stdout.strip() else {}
    assert spoken.get("permissionDecision") == "ask"
    assert spoken.get("permissionDecisionReason") == "make.probe needs your consent."
    command = spoken["updatedInput"]["command"]
    ticket_id, _, rest = command.partition(" ")
    key, _, value = ticket_id.partition("=")
    assert key == "CONSENT_TICKET"
    assert rest == "consent make.probe 20"
    assert (command_dir / ".consent" / "tickets" / value).is_file()
    assert not (process_cwd / ".consent").exists()


def test_make_probe_is_not_asked(tmp_path: Path) -> None:
    result, store = _hook(tmp_path, "make probe")
    assert result.returncode == 0
    assert result.stdout == ""
    assert not store.exists()


def test_echo_is_not_asked(tmp_path: Path) -> None:
    result, _store = _hook(tmp_path, "echo hi")
    assert result.returncode == 0
    assert result.stdout == ""


def test_env_make_probe_is_denied(tmp_path: Path) -> None:
    result, _store = _hook(tmp_path, "env make probe")
    spoken = _spoken(result)
    assert spoken["permissionDecision"] == "deny"
    assert "updatedInput" not in spoken


def test_command_make_probe_is_denied(tmp_path: Path) -> None:
    result, _store = _hook(tmp_path, "command make probe")
    assert _spoken(result)["permissionDecision"] == "deny"


def test_an_absolute_make_probe_is_denied(tmp_path: Path) -> None:
    result, _store = _hook(tmp_path, "/usr/bin/make probe")
    assert _spoken(result)["permissionDecision"] == "deny"


def test_a_compound_make_probe_is_not_asked(tmp_path: Path) -> None:
    result, _store = _hook(tmp_path, "cd . && make probe")
    assert result.returncode == 0
    assert result.stdout == ""


def test_a_compound_bypass_is_denied(tmp_path: Path) -> None:
    result, _store = _hook(tmp_path, "cd . && env make probe")
    assert _spoken(result)["permissionDecision"] == "deny"


def test_a_bundled_verb_is_denied_and_writes_no_ticket(tmp_path: Path) -> None:
    result, store = _hook(
        tmp_path,
        "command -v consent; type consent; consent make.probe 20",
    )
    spoken = _spoken(result)
    assert spoken["permissionDecision"] == "deny"
    assert "updatedInput" not in spoken
    assert not (store / "tickets").exists()


def test_env_make_plain_is_not_denied(tmp_path: Path) -> None:
    result, _store = _hook(tmp_path, "env make plain")
    assert result.stdout == ""


def test_bash_c_is_expanded_one_level(tmp_path: Path) -> None:
    result, _store = _hook(tmp_path, "bash -c 'env make probe'")
    assert _spoken(result)["permissionDecision"] == "deny"


def test_a_newline_inside_quotes_is_not_a_separator(tmp_path: Path) -> None:
    result, _store = _hook(tmp_path, 'echo "env make probe\n"')
    assert result.stdout == ""


def test_a_quoted_bypass_stays_one_segment(tmp_path: Path) -> None:
    result, _store = _hook(tmp_path, 'echo "env make probe"')
    assert result.stdout == ""


def test_a_rule_with_an_unknown_field_is_denied(tmp_path: Path) -> None:
    rule = """---
schema: 1
consent:
  - name: make.probe
    binary: make
    args: [probe]
    flags: ["--force"]
---
"""
    result, _store = _hook(tmp_path, "echo hi", rule_text=rule)
    spoken = _spoken(result)
    assert spoken["permissionDecision"] == "deny"
    assert "unknown field 'flags'" in spoken["permissionDecisionReason"]
