"""The decorator closes probe and lets plain through."""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROGRAM = ROOT / "libraries" / "experimental" / "skills" / "consent-engine" / "bin" / "consent"
RULE = (ROOT / "tests" / "probe" / "rules" / "consent-probe" / "rule.md").read_text(
    encoding="utf-8"
)


def _run(
    tmp_path: Path,
    args: list[str],
    *,
    rule_text: str | None = RULE,
    use_env: bool = True,
) -> tuple[subprocess.CompletedProcess[str], Path]:
    shim = tmp_path / "shim"
    shim.mkdir()
    (shim / "make").symlink_to(PROGRAM)
    real = tmp_path / "real"
    real.mkdir()
    marker = tmp_path / "marker"
    program = real / "make"
    program.write_text(
        "#!/bin/sh\n"
        "printf '%s\\n' called > \"$CONSENT_MARKER\"\n"
        "printf '%s-ok\\n' \"$1\"\n",
        encoding="utf-8",
    )
    program.chmod(0o755)
    env = os.environ.copy()
    env.pop("AI_HATS_LIBRARY_DIR", None)
    env["PATH"] = os.pathsep.join([str(shim), str(real), os.environ.get("PATH", "")])
    env["CONSENT_MARKER"] = str(marker)
    env.pop("CONSENT_TICKET", None)
    if use_env:
        rules = tmp_path / "rules"
        rules.mkdir()
        if rule_text is not None:
            (rules / "consent-probe.md").write_text(rule_text, encoding="utf-8")
        env["CONSENT_DIR"] = str(tmp_path / "store")
        env["CONSENT_RULES"] = str(rules)
    else:
        env.pop("CONSENT_DIR", None)
        env.pop("CONSENT_RULES", None)
    result = subprocess.run(
        [str(shim / "make"), *args],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    return result, marker


def _grant(tmp_path: Path, *, ok_at: float, expires_at: float) -> None:
    directory = tmp_path / "store" / "grants"
    directory.mkdir(parents=True)
    (directory / "make.probe.json").write_text(
        json.dumps(
            {
                "name": "make.probe",
                "minutes": 20,
                "ticket_id": "a" * 32,
                "ok_at": ok_at,
                "expires_at": expires_at,
            }
        )
        + "\n",
        encoding="utf-8",
    )


def test_the_shipped_git_shim_closes_push_and_does_not_run_git(tmp_path: Path) -> None:
    shim = ROOT / "libraries" / "experimental" / "skills" / "consent-engine" / "bin" / "git"
    real = tmp_path / "real"
    real.mkdir()
    marker = tmp_path / "marker"
    program = real / "git"
    program.write_text(
        "#!/bin/sh\nprintf called > \"$CONSENT_MARKER\"\n",
        encoding="utf-8",
    )
    program.chmod(0o755)
    env = os.environ.copy()
    env.pop("AI_HATS_LIBRARY_DIR", None)
    env["PATH"] = os.pathsep.join([str(real), os.environ.get("PATH", "")])
    env["CONSENT_MARKER"] = str(marker)
    env["CONSENT_DIR"] = str(tmp_path / "store")
    env["CONSENT_RULES"] = str(ROOT / "libraries" / "experimental" / "rules")
    env.pop("CONSENT_TICKET", None)
    result = subprocess.run(
        [str(shim), "push"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    assert result.stderr == "consent git.push 20\n"
    assert not marker.exists()


def test_a_flag_distinguishes_push_force_from_push(tmp_path: Path) -> None:
    shim = ROOT / "libraries" / "experimental" / "skills" / "consent-engine" / "bin" / "git"
    real = tmp_path / "real"
    real.mkdir()
    marker = tmp_path / "marker"
    program = real / "git"
    program.write_text(
        "#!/bin/sh\nprintf called > \"$CONSENT_MARKER\"\n",
        encoding="utf-8",
    )
    program.chmod(0o755)
    rules = tmp_path / "rules"
    rules.mkdir()
    (rules / "git-push.md").write_text(
        "---\n"
        "schema: 1\n"
        "consent:\n"
        "  - name: git.push\n"
        "    binary: git\n"
        "    args: [push]\n"
        "  - name: git.push.force\n"
        "    binary: git\n"
        "    args: [push, --force]\n"
        "---\n",
        encoding="utf-8",
    )
    env = os.environ.copy()
    env.pop("AI_HATS_LIBRARY_DIR", None)
    env["PATH"] = os.pathsep.join([str(real), os.environ.get("PATH", "")])
    env["CONSENT_MARKER"] = str(marker)
    env["CONSENT_DIR"] = str(tmp_path / "store")
    env["CONSENT_RULES"] = str(rules)
    env.pop("CONSENT_TICKET", None)

    def run(args: list[str]) -> subprocess.CompletedProcess[str]:
        marker.unlink(missing_ok=True)
        return subprocess.run(
            [str(shim), *args],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    force = run(["push", "--force"])
    assert force.returncode == 2
    assert force.stderr == "consent git.push.force 20\n"
    assert not marker.exists()
    plain = run(["push"])
    assert plain.returncode == 2
    assert plain.stderr == "consent git.push 20\n"
    assert not marker.exists()


def test_probe_without_a_grant_exits_2_and_does_not_run_make(tmp_path: Path) -> None:
    result, marker = _run(tmp_path, ["probe"])
    assert result.returncode == 2
    assert result.stderr == "consent make.probe 20\n"
    assert not marker.exists()


def test_plain_without_a_grant_runs_make(tmp_path: Path) -> None:
    result, marker = _run(tmp_path, ["plain"])
    assert result.returncode == 0
    assert result.stdout == "plain-ok\n"
    assert marker.read_text(encoding="utf-8") == "called\n"
    assert "consent make.probe" not in result.stderr


def test_a_live_grant_runs_probe(tmp_path: Path) -> None:
    now = time.time()
    _grant(tmp_path, ok_at=now - 10, expires_at=now + 600)
    result, marker = _run(tmp_path, ["probe"])
    assert result.returncode == 0
    assert result.stdout == "probe-ok\n"
    assert "consent make.probe" not in result.stderr
    assert marker.is_file()
    assert "make.probe" in (tmp_path / "store" / "uses.jsonl").read_text(encoding="utf-8")


def test_an_expired_grant_does_not_run_make(tmp_path: Path) -> None:
    now = time.time()
    _grant(tmp_path, ok_at=now - 100, expires_at=now - 1)
    result, marker = _run(tmp_path, ["probe"])
    assert result.returncode == 2
    assert result.stderr == "consent make.probe 20\n"
    assert not marker.exists()


def test_an_unknown_field_does_not_run_make(tmp_path: Path) -> None:
    rule = """---
schema: 1
consent:
  - name: make.probe
    binary: make
    args: [probe]
    flags: ["--force"]
---
"""
    result, marker = _run(tmp_path, ["probe"], rule_text=rule)
    assert result.returncode == 1
    assert "unknown field 'flags'" in result.stderr
    assert not marker.exists()


def test_the_default_rules_directory_closes_probe(tmp_path: Path) -> None:
    rules = tmp_path / ".consent" / "rules"
    rules.mkdir(parents=True)
    (rules / "consent-probe.md").write_text(RULE, encoding="utf-8")
    result, marker = _run(tmp_path, ["probe"], use_env=False)
    assert result.returncode == 2
    assert result.stderr == "consent make.probe 20\n"
    assert not marker.exists()


def test_without_a_rule_file_probe_runs_make(tmp_path: Path) -> None:
    result, marker = _run(tmp_path, ["probe"], rule_text=None)
    assert result.returncode == 0
    assert result.stdout == "probe-ok\n"
    assert marker.is_file()


def test_a_foreign_schema_is_not_a_rule(tmp_path: Path) -> None:
    rule = """---
schema: 2
consent:
  - name: make.probe
    binary: make
    args: [probe]
---
"""
    result, marker = _run(tmp_path, ["probe"], rule_text=rule)
    assert result.returncode == 0
    assert result.stdout == "probe-ok\n"
    assert marker.is_file()
