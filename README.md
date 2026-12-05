<h1 align="center">hatpeg</h1>

<p align="center">
  <strong>Event-driven rule and hook engine for AI coding agents.</strong>
</p>

<p align="center">
  <em>The peg that catches a hat before it falls.</em><br>
  <sub>Write agent rules once in flat YAML, compile them at session start, and run them across every agent CLI.</sub>
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-green.svg"></a>
  <a href="#project-status--roadmap"><img alt="Status: Alpha" src="https://img.shields.io/badge/status-alpha-orange.svg"></a>
  <a href="https://github.com/muratovv/ai-hats"><img alt="Ecosystem: ai-hats" src="https://img.shields.io/badge/ecosystem-ai--hats-blue.svg"></a>
  <a href="https://github.com/muratovv/hatpeg/commits/master"><img alt="Last commit" src="https://img.shields.io/github/last-commit/muratovv/hatpeg"></a>
</p>

## Why hatpeg?

Prompts are advice, not enforcement. You tell an agent to log every tool call, pause before a destructive command, or preserve state before context compaction — and ten turns later it forgets, wraps the command in a subshell, or runs inside a different CLI.

Writing native hooks directly doesn't scale either. Every agent CLI has its own hook configuration, payload schema, tool names, and call-correlation IDs. Logic ends up trapped in brittle shell scripts copy-pasted across projects.

**hatpeg** turns agent behavior into composable, compiled rules — part of the [ai-hats](https://github.com/muratovv/ai-hats) ecosystem (alongside `hatrack` for backlogs):

- **Rules as flat YAML, not ad-hoc scripts.** Declare *when* a rule fires and *what* runs in a small `rules.yaml`. Handlers are plain executables mapped by logical name in `handlers.map`.
- **Finite, deterministic execution (`Wrap(T, V)`).** Every agent action `T` passes through a finite chain of compiled wrappers `V` ([ADR-0002](docs/adr/0002-action-wrappers.md)). Handlers receive structured data and never hold continuation — no recursion, no mid-flight re-matching.
- **Compile once, run thin.** At session composition time (`hatpeg::materialize`), rules are validated and compiled into an immutable `hatpeg.json` snapshot inside the session directory. Runtime hooks never re-parse YAML or Markdown on every tool call.
- **Engine separated from business logic.** `libraries/core/` ships the reusable `hatpeg` engine; `libraries/usage/` ships plug-and-play rulesets and handlers (such as `event-log`) that you compose onto any role.
- **Multi-harness by construction.** Thin adapters normalize native `PreToolUse` / `PostToolUse` payloads from 7 agent CLIs into a single contract.

## How it works

```mermaid
flowchart LR
  subgraph Build["Session build (once)"]
    R["rules.yaml + handlers.map"] --> M["hatpeg::materialize"]
    M --> S["hatpeg.json\n(immutable snapshot)"]
  end

  subgraph Runtime["Tool call (every event)"]
    CLI["Agent CLI\nPreToolUse / PostToolUse"] --> A["Harness adapter\n(7 CLIs)"]
    A --> E["hatpeg run"]
    S -. read .-> E
    E --> H["Handler\n(audit, gate, feedback)"]
  end
```

1. **Build phase (`hatpeg::materialize`)** discovers the active ruleset, validates syntax and handler bindings, and writes an immutable `hatpeg.json` snapshot into the session directory.
2. **Runtime phase (`hatpeg::pre-tool-use`, `hatpeg::post-tool-use`)** receives each native hook event, normalizes it through the active harness adapter, matches against `hatpeg.json`, and invokes the mapped handler with bounded timeout and explicit failure policy (`fail_open` / `fail_closed`).

## See it in 30 seconds: `event-log`

The first production ruleset built on `hatpeg` is **`event-log`** — structured, privacy-safe JSONL auditing of every tool call across harnesses.

The engine itself is a standalone hook composite ([`libraries/core/hatpeg.yaml`](libraries/core/hatpeg.yaml)):

```yaml
schema_version: 1
type: composite
expr: >-
  hatpeg::materialize
  + hatpeg::pre-tool-use
  + hatpeg::post-tool-use
```

A usage scenario composes the engine with a rules skill ([`libraries/usage/event-log.yaml`](libraries/usage/event-log.yaml)):

```yaml
schema_version: 1
type: composite
expr: >-
  hatpeg
  + skills::audit
```

The entire behavior definition lives in 8 lines of flat YAML ([`libraries/usage/skills/audit/rules.yaml`](libraries/usage/skills/audit/rules.yaml)):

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

And maps the logical handler name to a script ([`libraries/usage/skills/audit/handlers.map`](libraries/usage/skills/audit/handlers.map)):

```ini
session.log=handlers/session_log.py
```

On every tool call, `session_log.py` appends one `audit-events/v1` record to `<session_dir>/audit-events.jsonl` — metadata-only by default (raw `tool_input` and `tool_response` stay redacted unless `--payload full` or `AI_HATS_AUDIT_EVENTS_PAYLOAD=full` is set), with monotonic Pre→Post duration correlated by provider call ID:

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

## Quick start

`hatpeg` is packaged as a standard two-layer [ai-hats](https://github.com/muratovv/ai-hats) library (`libraries/core/` + `libraries/usage/`).

```bash
git clone https://github.com/muratovv/hatpeg.git
cd hatpeg

# Preview how ai-hats composes hatpeg + event-log for a harness
ai-hats --dry-run -p claude -r "dev-python + event-log"
ai-hats --dry-run -p agy    -r "dev-python + event-log"
```

To compose `event-log` (or `hatpeg` with your own rules skill) inside any other `ai-hats` project, mount `hatpeg/libraries` as a library root in your `ai-hats` configuration and add `+ event-log` to your role expression.

### Running tests locally

Tests run against Python 3.11+ with `pytest` and `ruff` (using your `ai-hats` environment):

```bash
pytest
ruff check .
```

## Supported harnesses

`hatpeg` ships materialize and hook-reader adapters for 7 agent CLIs under `libraries/core/hatpeg/hatpeg/`:

| Harness    | Agent CLI            | Adapter modules (`materialize` / `read`) |
| ---------- | -------------------- | ---------------------------------------- |
| `claude`   | Claude Code          | `claude.py`                              |
| `agy`      | Antigravity / Gemini | `agy.py`                                 |
| `grok`     | Grok CLI             | `grok.py`                                |
| `codex`    | Codex                | `codex.py`                               |
| `kimi`     | Kimi                 | `kimi.py`                                |
| `cline`    | Cline                | `cline.py`                               |
| `opencode` | opencode             | `opencode.py`                            |

> **Note:** Adapter code and unit tests cover all 7 harnesses. Live end-to-end verification across every surface is actively tracked in the capability matrix roadmap.

## Repository layout

```text
libraries/
├── core/
│   ├── hatpeg.yaml              # Standalone engine composite
│   └── hatpeg/                  # Hook manifests, CLI (bin/hatpeg), compiler, runtime, 7 adapters
└── usage/
    ├── event-log.yaml           # hatpeg + skills::audit composite
    ├── skills/audit/            # rules.yaml, handlers.map, session_log.py
    └── ...                      # Early consent-gate prototype (origin of the project)
docs/
├── event-dsl.md                 # Full Event DSL specification
├── adr/
│   ├── 0001-consent-overlay.md  # Consent overlay model
│   └── 0002-action-wrappers.md  # Wrap(T, V) core architecture
└── INDEX.md                     # Documentation catalog
tests/
├── hatpeg/                      # Compiler, snapshot, materialize, readers, runtime, audit log
└── consent/                     # Consent prototype tests
```

## Project status & roadmap

**Alpha.** The core architecture and first real-world ruleset (`event-log`) are working and tested; the DSL and enforcement kernel are under active development.

- **Working today**
  - Standalone `hatpeg` hook bundle (`hatpeg::materialize`, `hatpeg::pre-tool-use`, `hatpeg::post-tool-use`) with zero prompt pollution
  - Build-time ruleset validation & compilation to an immutable `hatpeg.json` snapshot
  - `match: "*"` with `fail_open` handler execution and bounded timeouts
  - Materialize + read adapters for 7 agent CLIs
  - `event-log` (`skills::audit`) writing `audit-events/v1` JSONL with metadata redaction and Pre→Post timing
- **Next up**
  - Multi-source / zero-source ruleset compilation (merge rules across multiple skills and roles)
  - Semantic selectors, argument matching, and external matchers
  - `fail_closed` enforcement, multi-step chains (`steps` / `on_ok` / `on_fail`), and non-`argv` payload transport for large tool payloads
  - Bidirectional harness responses (block tool call, inject structured feedback, trigger human approval dialog)
  - Production rule profiles: human consent gates and pre-compaction memory handoff

*History note:* `hatpeg` grew out of research into reliable human consent gates for `ai-hats` (`libraries/usage/skills/consent-engine/`), generalized into the `Wrap(T, V)` wrapper engine described in [ADR-0002](docs/adr/0002-action-wrappers.md).

## Documentation

| Document                                                             | Topic                                                                       |
| -------------------------------------------------------------------- | --------------------------------------------------------------------------- |
| [docs/event-dsl.md](docs/event-dsl.md)                               | Flat YAML DSL: selectors, policies, steps, handlers, dialogs, examples      |
| [docs/adr/0002-action-wrappers.md](docs/adr/0002-action-wrappers.md) | `Wrap(T, V)` execution model, two-phase compilation, termination guarantees |
| [docs/adr/0001-consent-overlay.md](docs/adr/0001-consent-overlay.md) | Consent overlay design (origin of the project)                              |
| [docs/INDEX.md](docs/INDEX.md)                                       | Complete documentation catalog                                              |

<sub>Note: design docs and ADRs under <code>docs/</code> are currently authored in Russian; English summaries and translations are welcome via PR.</sub>

## License

[MIT](LICENSE) © 2026 muratovv
