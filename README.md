<h1 align="center">Hatpeg — event model for LLMs</h1>

<p align="center">
  <strong>Forge a high-efficiency alloy of deterministic automation and artificial intelligence.</strong>
</p>

<p align="center">
  <em>Let models think freely while fast, predictable events guard your workflow, catch mistakes, and steer the agent back on track.</em>
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-green.svg"></a>
  <a href="#supported-harnesses--status"><img alt="Status: Alpha" src="https://img.shields.io/badge/status-alpha-orange.svg"></a>
  <a href="https://github.com/muratovv/ai-hats"><img alt="Ecosystem: ai-hats" src="https://img.shields.io/badge/ecosystem-ai--hats-blue.svg"></a>
</p>

<p align="center">
  <img src="docs/assets/hero-events.gif" alt="Prompt-only drift vs Hatpeg event layer: quality gate, on_fail reminder, and consent gate" width="900" />
</p>

<p align="center">
  <sub><strong>Act 1:</strong> rules in <code>AGENTS.md</code> fade as context fills and broken code merges unchecked. <strong>Act 2 (Event DSL preview):</strong> Hatpeg intercepts the merge, blocks failing tests, steers the model with an <code>on_fail</code> hint, and asks a human before landing on <code>main</code>.</sub>
</p>

## Prompts are not enough

AI coding agents are brilliant at reasoning and terrible at following long checklists.

Prompts alone do not automate control. Often they create extra work. Telling a model *"please follow every rule in `AGENTS.md`"* inflates your system prompt, drains context on every turn, and still leaves you babysitting the terminal so tests are not skipped and `main` stays intact. Fifteen turns in, attention drifts and the rule vanishes.

Real reliability comes from pairing **AI judgment** with **deterministic automation** that runs outside the LLM. You do not need the model to write bug-free code on attempt one. You need a guarantee that every real action passes your linter, CI check, audit log, or human approval. When a check fails, the automation hands the exact signal straight back to the model so it fixes the bug itself.

## The event layer

Every agent **harness** (Claude Code, Codex, Gemini/AGY, Cline, etc.) already pauses around tool execution (`PreToolUse` / `PostToolUse`). `hatpeg` turns those **hook calls** into one portable, flat YAML event layer across 7 agent CLIs. Whenever the model triggers an action, `hatpeg` intercepts it outside the LLM and runs your compiled rule before the action completes.

Three patterns cover most real workflows:

### 1. Hook calls & zero-noise audit `Shipped today`

Capture every tool call in structured JSONL without spending a single token telling the model *"remember to log your actions"*. See the live [`event-log`](#working-example-today-event-log) walkthrough below.

### 2. Quality gates & consent gates `Planned · Event DSL`

In [`ai-hats`](https://github.com/muratovv/ai-hats), critical moves such as `plan → execute`, `→ done`, and `wt merge` are already protected by [consent-gated command wrappers](https://github.com/muratovv/ai-hats/blob/master/docs/how-to-hatrack.md#a-create-a-task-and-walk-it-to-done). `hatpeg` is designed to take over and generalize those gates into standalone flat YAML rules — combining CI/quality checks and human consent in one place:

```yaml
# Planned · Event DSL — block merge until lint passes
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
# Planned · Event DSL — require approval proof on rack transitions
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

Protected writes (`git.write`, editing `main`, production deploys) follow the same shape with `ask_consent` to raise a human approval dialog.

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
  <img src="docs/assets/demo-event-log.gif" alt="Live terminal demo: syntax-highlighted rules.yaml, hatpeg compile, hatpeg run, and audit-events/v1 JSONL output" width="900" />
</p>

<p align="center">
  <sub>Live run of <code>hatpeg compile</code> + <code>hatpeg run</code> wrapping <code>ruff check .</code> and writing an <code>audit-events/v1</code> record. Prefer reading text? Jump to <a href="#the-8-line-rule-and-output">the YAML rule and JSON output below</a>.</sub>
</p>

### The 8-line rule and output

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

**Alpha.** The compilation pipeline, 7 CLI adapters, and `event-log` work and are covered by unit tests. The full Event DSL (gates, `fail_closed`, `on_fail` reminders, and human consent dialogs) is under active development.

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

## License

[MIT](LICENSE) © 2026 muratovv
