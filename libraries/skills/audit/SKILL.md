---
name: audit
description: >-
  Write versioned JSONL tool-hook events to canonical session artifacts.
  YAML sets logger defaults; AI_HATS_TOOL_EVENTS_* launch env can override them.
ai_hats:
  schema_version: 1
  type: skill
license: MIT
---

# Audit

One fail-open rule writes `tool-events/v1` JSONL to `<session_dir>/tool-events.jsonl`. The default record contains metadata and display, not raw tool input or response. `--payload full` or `AI_HATS_TOOL_EVENTS_PAYLOAD=full` opts in to payloads.

`--output` and `AI_HATS_TOOL_EVENTS_LOG_PATH` override the destination; a custom absolute path must contain `{session_id}`. Environment wins over YAML.

PostToolUse records the monotonic pre→post span when a real provider call id correlates the pair. Otherwise `duration_ms` is null and `duration_status` names the reason.
