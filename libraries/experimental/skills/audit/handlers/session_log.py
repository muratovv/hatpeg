#!/usr/bin/env python3
"""Append one sanitized action display line to SESSION_LOG."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def main() -> int:
    """Append argv display to SESSION_LOG and return the process status."""
    if len(sys.argv) < 2:
        return 1
    raw = os.environ.get("SESSION_LOG")
    if not raw:
        return 1
    display = sys.argv[1].replace("\n", " ").replace("\r", " ")
    try:
        with Path(raw).open("a", encoding="utf-8") as handle:
            handle.write(display + "\n")
    except OSError:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
