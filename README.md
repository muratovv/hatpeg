<h1 align="center">hatpeg</h1>

<p align="center">
  <strong>Event model for LLMs.</strong>
</p>

<p align="center">
  <em>Put hard constraints outside the prompt: intercept agent actions, enforce checks, and steer the model when it slips.</em>
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-green.svg"></a>
  <a href="#supported-harnesses--status"><img alt="Status: Alpha" src="https://img.shields.io/badge/status-alpha-orange.svg"></a>
  <a href="https://github.com/muratovv/ai-hats"><img alt="Ecosystem: ai-hats" src="https://img.shields.io/badge/ecosystem-ai--hats-blue.svg"></a>
  <a href="https://github.com/muratovv/hatpeg/commits/master"><img alt="Last commit" src="https://img.shields.io/github/last-commit/muratovv/hatpeg"></a>
</p>

<p align="center">
  <img src="docs/assets/hero-events.gif" alt="Prompt-only drift vs hatpeg event layer: quality gate, on_fail reminder, and consent gate" width="900" />
</p>

## Prompts are not enough

Prompts do not automate control. Often they add more work. Telling a model *"please follow every rule in `AGENTS.md`"* grows your system prompt, burns context on every turn, and still leaves you watching the terminal so the agent does not skip tests or touch `main`. Fifteen turns later, attention drifts and the rule disappears.

To tame nondeterminism, you need a mechanism outside the LLM that runs predictably every time. Whether the model remembered your checklist or not, the same event fires and the same check runs.

Combine **LLM reasoning** with **hard constraints**. You do not need the model to write bug-free code on attempt one. You need proof that broken code cannot bypass your linter, CI check, or human approval. When a check fails, the model gets a clear signal and fixes the bug itself.

## The event layer

A **harness** (Claude Code, Codex, Gemini/AGY, Cline, etc.) already pauses around tool execution (`PreToolUse` / `PostToolUse`). `hatpeg` turns those **hook calls** into one flat YAML rule layer across 7 agent CLIs. When the model tries an action, `hatpeg` intercepts it outside the LLM and runs your rule before the action executes (for the formal `Wrap(T, V)` model, see [ADR-0002](docs/adr/0002-action-wrappers.md)).

Three patterns cover most real workflows:

### 1. Hook calls & zero-noise audit `Shipped today`

Capture every tool call in structured JSONL without spending a single token telling the model *"remember to log your actions"*. See the working [`event-log`](#working-example-today-event-log) walkthrough below.

### 2. Quality gates & consent gates `Planned · Event DSL`

Block actions that must never slip through unchecked. Put a linter gate in front of `wt.merge`, and require explicit approval proof before a task card jumps into `execute` or `done` in `rack`:

```yaml
# Planned · Event DSL (docs/event-dsl.md) — block merge until lint passes
rules:
  - on:
      - action: wt.merge
    policy: fail_closed
    steps:
      - run: quality.lint
        args: ["{{ input.change.tree }}"]
        timeout: 2m
    on_fail:
      run: ../hint.sh
      args: ["{{ input }}", "{{ error.message }}"]
      timeout: 30s
```

```yaml
# Planned · Event DSL (docs/event-dsl.md) — require approval proof on rack transitions
rules:
  - on:
      - matcher: ../rack_matcher.py
        match: { from: plan, to: execute }
        timeout: 30s
      - matcher: ../rack_matcher.py
        match: { to: done }
        timeout: 30s
    policy: fail_closed
    steps:
      - run: ../consent.sh
        args: [check_proof, "{{ input }}"]
        timeout: 30s
    on_fail:
      run: ../hint.sh
      args: ["{{ input }}"]
      timeout: 30s
```

Protected actions (`git.write`, writing to `main`, production deploy) follow the same shape with `ask_consent` to raise a human approval dialog.

### 3. `on_fail` reminders: steer the model just-in-time `Planned · Event DSL`

This is the least obvious, and most useful, part of an event model.

Normally, you stuff every workflow rule into `AGENTS.md` just in case the model needs it later. With `on_fail`, you leave those procedures out of the base prompt. When the model tries a blocked action, `hatpeg` rejects it and feeds a short instruction straight back into the tool output:

```text
Agent   →  wt merge task/auth-fix
hatpeg  →  quality.lint failed (test_auth.py:42 AssertionError)
on_fail →  "Blocked: fix test_auth.py:42, re-run pytest, then retry wt merge."
Agent   →  edits auth.py, re-runs pytest, retries wt merge  →  passes
```

The prompt stays lean. The rule arrives at the exact moment the model crosses the line, and the model self-corrects on the next turn.

## Plugging into `ai-hats`

[ai-hats](https://github.com/muratovv/ai-hats) is a role-based multi-harness framework that composes prompts, skills, and hooks for AI coding agents.

`hatpeg` plugs into its flat composable role model through the `+` operator. Instead of editing prompts or copying hook scripts between projects, attach the engine and any ruleset onto an existing role:

```yaml
# libraries/core/hatpeg.yaml — standalone hook engine (zero prompt lines)
schema_version: 1
type: composite
expr: >-
  hatpeg::materialize
  + hatpeg::pre-tool-use
  + hatpeg::post-tool-use
```

```yaml
# libraries/usage/event-log.yaml — engine + audit ruleset
schema_version: 1
type: composite
expr: >-
  hatpeg
  + skills::audit
```

Then compose it onto any role from the command line, e.g. `dev-python + event-log`.

At session start, `hatpeg::materialize` validates your YAML and handler bindings once and writes an immutable `hatpeg.json` snapshot into the session directory. Runtime hooks read only that snapshot, with no YAML re-parsing on every tool call.

## Working example today: `event-log`

The first working ruleset shipped in this repo is **`event-log`** (`libraries/usage/event-log.yaml`). It audits every tool call across harnesses with metadata-only redaction by default and monotonic Pre→Post timing.

<p align="center">
  <img src="docs/assets/demo-event-log.gif" alt="Live terminal demo: hatpeg compile, hatpeg run, and audit-events/v1 JSONL output" width="900" />
</p>

The entire rule is 8 lines of flat YAML ([`libraries/usage/skills/audit/rules.yaml`](libraries/usage/skills/audit/rules.yaml)):

```yaml
rules:
  - on:
      - match: "*"
    policy: fail_open
    steps:
      - run: session.log
        args: [--payload, metadata, --, "{{ action.display }}", "{{ input }}"]
        timeout: 500ms
```

Mapped to a plain executable in [`libraries/usage/skills/audit/handlers.map`](libraries/usage/skills/audit/handlers.map):

```ini
session.log=handlers/session_log.py
```

Each tool call appends one `audit-events/v1` line to `<session_dir>/audit-events.jsonl`. Raw `tool_input` and `tool_response` stay omitted unless you opt in with `--payload full` or `AI_HATS_AUDIT_EVENTS_PAYLOAD=full`:

```json
{
  "v": "audit-events/v1",
  "ts": "2026-12-05T11:12:04.218Z",
  "session": {
    "id": "20261205-111000-1-42001",
    "role": "dev-python",
    "provider": "claude",
    "agent": "claude"
  },
  "event": "PostToolUse",
  "tool": "Bash",
  "display": "Bash: pytest -q",
  "source": "hatpeg",
  "call_id": "toolu_01ABC",
  "time": {
    "date_start": "2026-12-05T11:12:03.904Z",
    "duration_ms": 314,
    "basis": "pre_post_handler_monotonic"
  }
}
```

### Quick start

`hatpeg` is packaged as a two-layer `ai-hats` library (`libraries/core/` for the engine, `libraries/usage/` for rulesets). Mount `hatpeg/libraries` as a library root in your `ai-hats` config, or clone and preview composition locally:

```bash
git clone https://github.com/muratovv/hatpeg.git
cd hatpeg

# Preview how ai-hats composes hatpeg + event-log
ai-hats --dry-run -p claude -r "dev-python + event-log"
ai-hats --dry-run -p agy    -r "dev-python + event-log"

# Run the local test and lint suite (Python 3.11+)
pytest
ruff check .
```

## Supported harnesses & status

**Alpha.** The compilation pipeline, 7 CLI adapters, and `event-log` work and are covered by unit tests. The full Event DSL (gates, `fail_closed`, `on_fail` reminders, and human consent dialogs) is specified in [`docs/event-dsl.md`](docs/event-dsl.md) and under active development.

| Harness    | Agent CLI            | Adapter module (`libraries/core/hatpeg/hatpeg/{materialize,read}/`) |
| ---------- | -------------------- | ------------------------------------------------------------------- |
| `claude`   | Claude Code          | `claude.py`                                                         |
| `agy`      | Antigravity / Gemini | `agy.py`                                                            |
| `grok`     | Grok CLI             | `grok.py`                                                           |
| `codex`    | Codex                | `codex.py`                                                          |
| `kimi`     | Kimi                 | `kimi.py`                                                           |
| `cline`    | Cline                | `cline.py`                                                          |
| `opencode` | opencode             | `opencode.py`                                                       |

- **Working today:** `hatpeg` hook composite (`materialize`, `pre-tool-use`, `post-tool-use`), build-time compile to immutable `hatpeg.json`, `match: "*"` with `fail_open` and bounded timeouts, 7 CLI adapters, and `event-log` (`audit-events/v1` JSONL).
- **Next up:** multi-source ruleset merging, semantic & argument matchers, `fail_closed` enforcement, `on_fail` feedback injection, `ask_consent` dialogs, and production quality/consent profiles.

**Design docs:** [`docs/event-dsl.md`](docs/event-dsl.md) (Event DSL spec) · [`docs/adr/0002-action-wrappers.md`](docs/adr/0002-action-wrappers.md) (`Wrap(T, V)` model) · [`docs/adr/0001-consent-overlay.md`](docs/adr/0001-consent-overlay.md) (consent origin) · [`docs/INDEX.md`](docs/INDEX.md) *(currently authored in Russian; English summaries welcome via PR)*.

## License

[MIT](LICENSE) © 2026 muratovv
