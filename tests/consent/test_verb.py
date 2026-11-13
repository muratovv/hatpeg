"""The verb writes a grant only for a matching one-time ticket."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / "libraries" / "experimental" / "skills" / "consent-engine" / "bin"
RULE = (ROOT / "tests" / "probe" / "rules" / "consent-probe" / "rule.md").read_text(
    encoding="utf-8"
)
TICKET = "ab" * 16


def _layout(tmp_path: Path) -> tuple[dict[str, str], Path]:
    shim = tmp_path / "shim"
    shim.mkdir()
    (shim / "make").symlink_to(SKILL / "consent")
    real = tmp_path / "real"
    real.mkdir()
    program = real / "make"
    program.write_text(
        "#!/bin/sh\nprintf '%s-ok\\n' \"$1\"\n",
        encoding="utf-8",
    )
    program.chmod(0o755)
    rules = tmp_path / "rules"
    rules.mkdir()
    (rules / "consent-probe.md").write_text(RULE, encoding="utf-8")
    env = os.environ.copy()
    env.pop("AI_HATS_LIBRARY_DIR", None)
    env["PATH"] = os.pathsep.join([str(SKILL), str(shim), str(real), os.environ.get("PATH", "")])
    env["CONSENT_DIR"] = str(tmp_path / "store")
    env["CONSENT_RULES"] = str(rules)
    env.pop("CONSENT_TICKET", None)
    return env, shim


def _ticket(tmp_path: Path, *, name: str = "make.probe", minutes: int = 20) -> None:
    path = tmp_path / "store" / "tickets" / TICKET
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"name": name, "minutes": minutes}) + "\n", encoding="utf-8")


def _verb(
    tmp_path: Path, env: dict[str, str], args: list[str]
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(SKILL / "consent"), *args],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_a_matching_ticket_writes_a_grant_and_probe_runs(tmp_path: Path) -> None:
    env, shim = _layout(tmp_path)
    _ticket(tmp_path)
    env["CONSENT_TICKET"] = TICKET
    result = _verb(tmp_path, env, ["make.probe", "20"])
    assert result.returncode == 0
    assert not (tmp_path / "store" / "tickets" / TICKET).exists()
    grant = json.loads(
        (tmp_path / "store" / "grants" / "make.probe.json").read_text(encoding="utf-8")
    )
    assert grant["ticket_id"] == TICKET
    assert grant["name"] == "make.probe"
    assert grant["minutes"] == 20
    env.pop("CONSENT_TICKET")
    probe = subprocess.run(
        [str(shim / "make"), "probe"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert probe.returncode == 0
    assert probe.stdout == "probe-ok\n"
    assert "consent make.probe" not in probe.stderr


def test_without_a_ticket_the_verb_writes_no_grant(tmp_path: Path) -> None:
    env, _shim = _layout(tmp_path)
    result = _verb(tmp_path, env, ["make.probe", "20"])
    assert result.returncode == 1
    assert not (tmp_path / "store" / "grants").exists()


def test_a_spent_ticket_does_not_write_again(tmp_path: Path) -> None:
    env, _shim = _layout(tmp_path)
    _ticket(tmp_path)
    env["CONSENT_TICKET"] = TICKET
    assert _verb(tmp_path, env, ["make.probe", "20"]).returncode == 0
    grant_path = tmp_path / "store" / "grants" / "make.probe.json"
    written = grant_path.read_bytes()
    again = _verb(tmp_path, env, ["make.probe", "20"])
    assert again.returncode == 1
    assert grant_path.read_bytes() == written


def test_a_different_minute_count_does_not_spend_the_ticket(tmp_path: Path) -> None:
    env, _shim = _layout(tmp_path)
    _ticket(tmp_path, minutes=20)
    env["CONSENT_TICKET"] = TICKET
    result = _verb(tmp_path, env, ["make.probe", "5"])
    assert result.returncode == 1
    assert not (tmp_path / "store" / "grants").exists()
    assert (tmp_path / "store" / "tickets" / TICKET).is_file()


def test_an_unknown_operation_writes_no_grant(tmp_path: Path) -> None:
    env, _shim = _layout(tmp_path)
    _ticket(tmp_path, name="make.plain")
    env["CONSENT_TICKET"] = TICKET
    result = _verb(tmp_path, env, ["make.plain", "20"])
    assert result.returncode == 1
    assert not (tmp_path / "store" / "grants").exists()
