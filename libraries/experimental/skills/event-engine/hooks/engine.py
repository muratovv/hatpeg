#!/usr/bin/env python3
"""Give one harness event to the event engine."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from event_engine.harness import main

raise SystemExit(main())
