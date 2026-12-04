#!/usr/bin/env python3
"""Read one normalized hook event from any ai-hats surface."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from event_engine.read._run import main

if __name__ == "__main__":
    raise SystemExit(main())
