"""Shared types for one compiled ruleset and the action it wraps."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Action:
    display: str
    argv: tuple[str, ...]
    input: Mapping[str, object]


@dataclass(frozen=True)
class Step:
    run: str
    args: tuple[str, ...]
    timeout_ms: int


@dataclass(frozen=True)
class Rule:
    match_all: bool
    policy: str
    steps: tuple[Step, ...]


@dataclass(frozen=True)
class Snapshot:
    rules: tuple[Rule, ...]
    handlers: Mapping[str, str]
    digest: str
