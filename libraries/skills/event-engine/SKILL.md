---
name: event-engine
description: >-
  Compile a rules skill and read harness events. The ruleset is not in this
  skill: audit is one such skill, and a new flow is another skill.
ai_hats:
  schema_version: 1
  type: skill
license: MIT
---

# Event engine

The build hook runs after `apply(plan)`: it finds the one composed skill carrying `rules.yaml` and `handlers.map`, compiles that skill against its mirror, and writes `session_root/event-engine.json`.

The harness calls the surface-neutral `hooks/tool.py` entrypoint on normalized PreToolUse and PostToolUse payloads. Runtime only reads the snapshot; it never compiles on the first event. The session ruleset decides which handlers run. Silence from the engine lets the harness perform the tool once.
