# Documentation index

Catalog of the documents in this repo. The pre-commit hook blocks a commit
that adds or removes a top-level file under `docs/` without staging this file.

## Companion docs catalog

| File                                         | Topic                                                               | When to read                                     |
| -------------------------------------------- | ------------------------------------------------------------------- | ------------------------------------------------ |
| [grok-consent-flow.md](grok-consent-flow.md) | One HITL session on grok: from role start to a granted `make probe` | Tracing the probe, or where the dialog is raised |
| [event-dsl.md](event-dsl.md)                 | Flat YAML rules: matching, variables, handlers, dialogs and examples | Writing or reviewing event-based rules         |

## Other docs

- [`adr/`](adr/) — architecture decision records. [0001](adr/0001-consent-overlay.md) is the consent overlay: one engine, rules as data. [0002](adr/0002-action-wrappers.md) generalises the model to actions and composable wrappers.
