"""Compile the POC ruleset subset into a snapshot."""

from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path

import yaml

from event_engine.contract import Rule, Snapshot, Step
from event_engine.snapshot import make_snapshot


class CompileError(Exception):
    """The YAML is outside the POC subset."""


_TIMEOUT = re.compile(r"^([1-9][0-9]*)(ms|s|m)$")
_DISPLAY = re.compile(r"^\{\{\s*action\.display\s*\}\}$")
_INPUT = re.compile(r"^\{\{\s*input\s*\}\}$")
_UNIT_MS = {"ms": 1, "s": 1000, "m": 60000}
_RULE_KEYS = frozenset({"on", "policy", "steps"})
_STEP_KEYS = frozenset({"run", "args", "timeout"})
_YAML11_BOOL = re.compile(
    r"^(?:yes|Yes|YES|no|No|NO|true|True|TRUE|false|False|FALSE|on|On|ON|off|Off|OFF)$"
)


def compile_rules(yaml_text: str, handlers: Mapping[str, Path]) -> Snapshot:
    """Parse the POC subset. Raise CompileError on anything else."""
    rule = _rule(_load(yaml_text))
    stored = _handlers(handlers, rule.steps[0].run)
    return make_snapshot(rules=(rule,), handlers=stored)


def _load(yaml_text: str) -> object:
    if not isinstance(yaml_text, str):
        raise CompileError("ruleset must be yaml text")
    try:
        _check_key_tokens(yaml_text)
        return yaml.safe_load(yaml_text)
    except yaml.YAMLError as exc:
        raise CompileError("ruleset is not yaml") from exc


def _check_key_tokens(yaml_text: str) -> None:
    """Reject duplicate keys and YAML 1.1 spellings that collapse into `on`."""
    expect_key = False
    seen: set[str] = set()
    for token in yaml.scan(yaml_text, Loader=yaml.SafeLoader):
        if isinstance(token, yaml.KeyToken):
            expect_key = True
            continue
        if not expect_key:
            continue
        expect_key = False
        if not isinstance(token, yaml.ScalarToken) or token.value in seen:
            raise CompileError("unknown field")
        seen.add(token.value)
        plain_bool = token.style is None and token.value != "on"
        if plain_bool and _YAML11_BOOL.fullmatch(token.value):
            raise CompileError("unknown field")


def _rule(document: object) -> Rule:
    raw = _mapping(document, frozenset({"rules"}), "unknown ruleset field")
    rules = raw["rules"]
    if not isinstance(rules, list) or len(rules) != 1:
        raise CompileError("expected one rule")
    item = _mapping(rules[0], _RULE_KEYS, "unknown rule field")
    if item["policy"] != "fail_open":
        raise CompileError("policy must be fail_open")
    _match_all(item["on"])
    return Rule(match_all=True, policy="fail_open", steps=(_step(item["steps"]),))


def _match_all(raw: object) -> None:
    if not isinstance(raw, list) or len(raw) != 1:
        raise CompileError("match must be *")
    item = _mapping(raw[0], frozenset({"match"}), "match must be *")
    if item["match"] != "*":
        raise CompileError("match must be *")


def _step(raw: object) -> Step:
    if not isinstance(raw, list) or len(raw) != 1:
        raise CompileError("expected one step")
    item = _mapping(raw[0], _STEP_KEYS, "unknown step field")
    run = item["run"]
    if not isinstance(run, str) or run == "":
        raise CompileError("missing handler")
    return Step(
        run=run,
        args=_args(item["args"]),
        timeout_ms=_timeout_ms(item["timeout"]),
    )


def _args(raw: object) -> tuple[str, ...]:
    if not isinstance(raw, list) or not all(isinstance(arg, str) for arg in raw):
        raise CompileError("args must be a list of strings")
    for arg in raw:
        if "{{" in arg and _DISPLAY.fullmatch(arg) is None and _INPUT.fullmatch(arg) is None:
            raise CompileError("unsupported placeholder")
    return tuple(raw)


def _timeout_ms(raw: object) -> int:
    if not isinstance(raw, str):
        raise CompileError("timeout must be a positive duration")
    match = _TIMEOUT.fullmatch(raw)
    if match is None:
        raise CompileError("timeout must be a positive duration")
    return int(match.group(1)) * _UNIT_MS[match.group(2)]


def _handlers(handlers: Mapping[str, Path], run: str) -> dict[str, str]:
    if not isinstance(handlers, Mapping):
        raise CompileError("handler path must be a file")
    stored: dict[str, str] = {}
    for name, path in handlers.items():
        if not isinstance(name, str) or not isinstance(path, Path) or not path.is_file():
            raise CompileError("handler path must be a file")
        stored[name] = str(path.resolve())
    if run not in stored:
        raise CompileError("missing handler")
    return stored


def _mapping(raw: object, keys: frozenset[str], message: str) -> dict[str, object]:
    if not isinstance(raw, dict):
        raise CompileError(message)
    normalized: dict[str, object] = {}
    for key, value in raw.items():
        # PyYAML 1.1 loads a bare `on` key as the bool True.
        name = "on" if key is True else key
        if not isinstance(name, str) or name in normalized:
            raise CompileError(message)
        normalized[name] = value
    if set(normalized) != keys:
        raise CompileError(message)
    return normalized
