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

The harness calls this engine on every PreToolUse and PostToolUse. The session ruleset decides which handlers run. Silence from the engine lets the harness perform the tool once.
