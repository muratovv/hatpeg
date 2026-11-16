"""The engine reads AI_HATS_LIBRARY_DIR and leaves the old directories flat."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "libraries" / "experimental" / "skills" / "consent-engine"
sys.path.insert(0, str(ENGINE))

from consentlib import Operation, RuleError, load_operations, load_settings, rules_dir

_GIT_PUSH = """\
---
schema_version: 1
type: prompt
block: RULES
heading: git-push
schema: 1
consent:
  - name: git.push
    binary: git
    args: [push]
---
"""


def test_the_library_dir_reads_a_nested_rule(tmp_path: Path, monkeypatch) -> None:
    library = tmp_path / "library"
    (library / "rules").mkdir(parents=True)
    (library / "rules" / "git-push.md").write_text(_GIT_PUSH, encoding="utf-8")
    monkeypatch.setenv("AI_HATS_LIBRARY_DIR", str(library))
    monkeypatch.delenv("CONSENT_RULES", raising=False)
    operations = load_operations(rules_dir(load_settings(), root=tmp_path))
    assert operations == [Operation(name="git.push", binary="git", args=("push",))]


def test_a_missing_library_dir_is_an_error_and_skips_the_store(
    tmp_path: Path, monkeypatch
) -> None:
    rules = tmp_path / ".consent" / "rules"
    rules.mkdir(parents=True)
    (rules / "rule.md").write_text(
        "---\n"
        "schema: 1\n"
        "consent:\n"
        "  - name: make.probe\n"
        "    binary: make\n"
        "    args: [probe]\n"
        "---\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("AI_HATS_LIBRARY_DIR", str(tmp_path / "missing-library"))
    monkeypatch.delenv("CONSENT_RULES", raising=False)
    monkeypatch.delenv("CONSENT_DIR", raising=False)
    with pytest.raises(RuleError):
        load_operations(rules_dir(load_settings(), root=tmp_path))


def test_two_catalog_files_with_one_name_are_an_error(tmp_path: Path, monkeypatch) -> None:
    library = tmp_path / "library"
    (library / "rules").mkdir(parents=True)
    (library / "other").mkdir()
    (library / "rules" / "git-push.md").write_text(_GIT_PUSH, encoding="utf-8")
    (library / "other" / "again.md").write_text(_GIT_PUSH, encoding="utf-8")
    monkeypatch.setenv("AI_HATS_LIBRARY_DIR", str(library))
    monkeypatch.delenv("CONSENT_RULES", raising=False)
    with pytest.raises(RuleError, match="git.push"):
        load_operations(rules_dir(load_settings(), root=tmp_path))


def test_a_link_outside_the_catalog_is_skipped(tmp_path: Path, monkeypatch) -> None:
    library = tmp_path / "library"
    (library / "rules").mkdir(parents=True)
    (library / "rules" / "git-push.md").write_text(_GIT_PUSH, encoding="utf-8")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "deploy.md").write_text(
        "---\n"
        "schema: 1\n"
        "consent:\n"
        "  - name: make.deploy\n"
        "    binary: make\n"
        "    args: [deploy]\n"
        "---\n",
        encoding="utf-8",
    )
    (library / "rules" / "deploy.md").symlink_to(outside / "deploy.md")
    monkeypatch.setenv("AI_HATS_LIBRARY_DIR", str(library))
    monkeypatch.delenv("CONSENT_RULES", raising=False)
    operations = load_operations(rules_dir(load_settings(), root=tmp_path))
    assert operations == [Operation(name="git.push", binary="git", args=("push",))]


def test_consent_rules_stays_flat_when_the_library_dir_is_unset(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.delenv("AI_HATS_LIBRARY_DIR", raising=False)
    rules = tmp_path / "rules"
    (rules / "nested").mkdir(parents=True)
    (rules / "git-push.md").write_text(_GIT_PUSH, encoding="utf-8")
    (rules / "nested" / "deploy.md").write_text(
        "---\n"
        "schema: 1\n"
        "consent:\n"
        "  - name: make.deploy\n"
        "    binary: make\n"
        "    args: [deploy]\n"
        "---\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("CONSENT_RULES", str(rules))
    operations = load_operations(rules_dir(load_settings(), root=tmp_path))
    assert operations == [Operation(name="git.push", binary="git", args=("push",))]


def test_a_non_text_file_does_not_abort_the_catalog(tmp_path: Path, monkeypatch) -> None:
    library = tmp_path / "library"
    (library / "rules").mkdir(parents=True)
    (library / "rules" / "git-push.md").write_text(_GIT_PUSH, encoding="utf-8")
    (library / "skills").mkdir()
    (library / "skills" / "blob.pyc").write_bytes(b"\xf3\r\r\nnot text")
    monkeypatch.setenv("AI_HATS_LIBRARY_DIR", str(library))
    monkeypatch.delenv("CONSENT_RULES", raising=False)
    operations = load_operations(rules_dir(load_settings(), root=tmp_path))
    assert operations == [Operation(name="git.push", binary="git", args=("push",))]
