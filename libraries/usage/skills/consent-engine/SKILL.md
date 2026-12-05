---
name: consent-engine
description: >-
  Grant for a closed command. Use when the decorator printed the line
  `consent <name> <minutes>` or before a target that a rule closes.
schema: 1
store: .consent
covers: name
transfer: false
default_minutes: 20
ai_hats:
  schema_version: 1
  type: skill
license: MIT
---

# Consent engine

The decorator of a closed command exits 2 and prints one line. Run that line as its own command, wait for the person, then run the closed command once more and stop. The verb call contains nothing else, or the grant is refused.

## When to Use

The line came from the decorator's stderr. A command that no rule closes does not use this procedure.

## Procedure

1. Read the line whole. That line is the whole verb call.
2. Run that line as its own command and wait for the person. The verb call contains nothing else, or the grant is refused.
3. Run the closed command once more and stop.
4. The repeat's exit code and stderr are the whole result. A failure of the target is not a reason to inspect status, commit, or change flags.

## Completion

The repeat of the closed command is the last command. There is no second dialog.

## When the verb refuses

This is not a reason to look up how a grant is written.

- `consent: unknown operation` — there is no such operation. Stop.
- `consent: no ticket` or `consent: ticket does not match` — stop. The grant is not written.
- Refusal `bypass of a covered binary` — run the binary by name, without `env`, `command`, or an absolute path.
- Refusal `always-approve answers a consent ask by itself` — stop. This run answers the ask by itself.

## Anti-Patterns

- Running the verb a second time after the first one was approved.
- Writing a grant by hand into the evidence directory.
- Putting another command in the verb call.
- After the one repeat, pushing again or inspecting the repository.
