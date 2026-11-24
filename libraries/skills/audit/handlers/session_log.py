#!/usr/bin/env python3
"""Append one sanitized action display line to SESSION_LOG."""

from __future__ import annotations

import os
import sys


def main() -> int:
    """Append argv display to SESSION_LOG and return the process status."""
    if len(sys.argv) < 2:
        return 1
    raw = os.environ.get("SESSION_LOG")
    if not raw:
        return 1
    display = sys.argv[1].replace("\n", " ").replace("\r", " ")
    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(raw, flags, 0o600)
        with os.fdopen(descriptor, "a", encoding="utf-8") as handle:
            os.fchmod(handle.fileno(), 0o600)
            handle.write(display + "\n")
    except OSError:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
