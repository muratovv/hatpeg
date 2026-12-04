#!/usr/bin/env python3
"""read::grok. One hook event in. bin/event-engine is the CLI, not this process."""

from __future__ import annotations

import sys
from pathlib import Path

# The skill tree is not installed. The package is the sibling of hooks/.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from event_engine.read.grok import main

if __name__ == "__main__":
    raise SystemExit(main())
