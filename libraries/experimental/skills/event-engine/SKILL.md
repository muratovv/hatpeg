---
name: event-engine
description: >-
  Log every tool call. The PreToolUse hook records action.display and
  lets the harness run the action.
ai_hats:
  schema_version: 1
  type: skill
license: MIT
---

# Event engine

A PreToolUse hook on every tool loads the session snapshot, appends one display line, and exits without a decision. The harness then runs the tool once.
