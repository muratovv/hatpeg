"""A host header around a consent block still yields the operation."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "libraries" / "experimental" / "skills" / "consent-engine"
sys.path.insert(0, str(ENGINE))

import pytest
from consentlib import Operation, RuleError, parse_rule_file


def test_a_host_header_with_a_consent_block_returns_the_operation(tmp_path: Path) -> None:
    path = tmp_path / "git-push.md"
    path.write_text(
        "---\n"
        "schema_version: 1\n"
        "type: prompt\n"
        "block: RULES\n"
        "heading: git-push\n"
        "note:\n"
        "  nested: value\n"
        "schema: 1\n"
        "consent:\n"
        "  - name: git.push\n"
        "    binary: git\n"
        "    args: [push]\n"
        "---\n",
        encoding="utf-8",
    )
    operations = parse_rule_file(path)
    assert operations == [Operation(name="git.push", binary="git", args=("push",))]


def test_a_skill_file_without_a_consent_block_returns_nothing(tmp_path: Path) -> None:
    path = tmp_path / "SKILL.md"
    path.write_text(
        "---\n"
        "name: consent-engine\n"
        "description: >-\n"
        "  one line\n"
        "schema: 1\n"
        "ai_hats:\n"
        "  schema_version: 1\n"
        "  type: skill\n"
        "license: MIT\n"
        "---\n",
        encoding="utf-8",
    )
    assert parse_rule_file(path) == []


def test_an_unknown_field_inside_an_operation_is_a_rule_error(tmp_path: Path) -> None:
    path = tmp_path / "git-push.md"
    path.write_text(
        "---\n"
        "schema_version: 1\n"
        "schema: 1\n"
        "consent:\n"
        "  - name: git.push\n"
        "    binary: git\n"
        "    flags: [force]\n"
        "---\n",
        encoding="utf-8",
    )
    with pytest.raises(RuleError, match="unknown field 'flags'"):
        parse_rule_file(path)


def test_a_consent_fence_after_a_host_header_returns_the_operation(tmp_path: Path) -> None:
    path = tmp_path / "git-push.md"
    path.write_text(
        "---\n"
        "schema_version: 1\n"
        "type: prompt\n"
        "block: RULES\n"
        "heading: git-push\n"
        "---\n"
        "---\n"
        "schema: 1\n"
        "consent:\n"
        "  - name: git.push\n"
        "    binary: git\n"
        "    args: [push]\n"
        "---\n"
        "\n"
        "`git push` is closed. The verb is `consent git.push 20`.\n",
        encoding="utf-8",
    )
    operations = parse_rule_file(path)
    assert operations == [Operation(name="git.push", binary="git", args=("push",))]
