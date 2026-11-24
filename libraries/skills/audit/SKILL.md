---
name: audit
description: >-
  The session-log ruleset. event-engine does not contain it: a new flow is a
  new skill with rules.yaml, not an edit of the engine.
ai_hats:
  schema_version: 1
  type: skill
license: MIT
---

# Audit

One fail-open rule. It appends `action.display` to the session log.
