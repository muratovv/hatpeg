---
name: event-engine
description: >-
  Receive every harness event and run whatever the ruleset matches.
  The harness still performs the tool.
ai_hats:
  schema_version: 1
  type: skill
license: MIT
---

# Event engine

The harness calls this engine on every PreToolUse and PostToolUse. The session ruleset decides which handlers run. Silence from the engine lets the harness perform the tool once.
