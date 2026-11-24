"""Run one snapshot step, then the wrapped command."""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
from pathlib import Path

from event_engine.contract import Action, Snapshot, Step

_DISPLAY = re.compile(r"^\{\{\s*action\.display\s*\}\}$")
_INPUT = re.compile(r"^\{\{\s*input\s*\}\}$")


def execute(snapshot: Snapshot, action: Action, *, log_path: Path) -> int:
    """Match at most one rule, run its step, then run T once. Return T's exit code."""
    if snapshot.rules and snapshot.rules[0].match_all:
        _run_step(snapshot, action, log_path)
    return _run_t(action)


def _run_t(action: Action) -> int:
    """Run T. Empty argv means the caller performs T after this returns."""
    if not action.argv:
        return 0
    try:
        completed = subprocess.run(action.argv, check=False)
    except OSError as exc:
        print(f"event-engine: cannot run {action.display}: {exc}", file=sys.stderr)
        return 127 if isinstance(exc, FileNotFoundError) else 126
    return completed.returncode


def _run_step(snapshot: Snapshot, action: Action, log_path: Path) -> None:
    """Spawn the one handler. On failure, record fail-open and return."""
    step = snapshot.rules[0].steps[0]
    argv = _argv(step, snapshot, action)
    if argv is None:
        _audit("error")
        return
    env = os.environ.copy()
    env["SESSION_LOG"] = str(log_path)
    try:
        proc = subprocess.Popen(
            argv,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,  # session leader so SIGKILL hits this group only
            env=env,
        )
    except OSError:
        _audit("error")
        return
    try:
        code = proc.wait(timeout=step.timeout_ms / 1000)
    except subprocess.TimeoutExpired:
        _kill_group(proc)
        _audit("timeout")
        return
    if code != 0:
        _audit("error")


def _argv(step: Step, snapshot: Snapshot, action: Action) -> list[str] | None:
    """Substitute handler args. None means the wrapper must fail open."""
    args: list[str] = []
    for arg in step.args:
        if _DISPLAY.fullmatch(arg):
            args.append(action.display)
        elif _INPUT.fullmatch(arg):
            args.append(
                json.dumps(action.input, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
            )
        elif "{{" in arg:
            return None
        else:
            args.append(arg)
    try:
        executable = snapshot.handlers[step.run]
    except KeyError:
        return None
    return [executable, *args]


def _kill_group(proc: subprocess.Popen[bytes]) -> None:
    """SIGKILL the handler session and reap it."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        return
    finally:
        proc.wait()


def _audit(kind: str) -> None:
    """Write one fail-open line to stderr."""
    print(f"event-engine: fail_open {kind}", file=sys.stderr, flush=True)
