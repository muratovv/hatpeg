---
name: audit
description: >-
  Write versioned JSONL tool-hook events to canonical session artifacts.
  YAML sets logger defaults; AI_HATS_AUDIT_EVENTS_* launch env can override them.
ai_hats:
  schema_version: 1
  type: skill
license: MIT
---

# Audit

One fail-open rule writes `audit-events/v1` JSONL to `<session_dir>/audit-events.jsonl`. The default record contains metadata and display, not raw tool input or response. `--payload full` or `AI_HATS_AUDIT_EVENTS_PAYLOAD=full` opts in to payloads.

`--output` and `AI_HATS_AUDIT_EVENTS_LOG_PATH` override the destination; a custom absolute path must contain `{session_id}`. Environment wins over YAML.

Launch identity is nested under `session`. PostToolUse records the observed Pre UTC `time.date_start` and monotonic pre→post `time.duration_ms` when a real provider call id correlates the pair. Otherwise both are null and `time.status` names the reason; successful records omit that status.
