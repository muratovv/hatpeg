# ai-hats consent

A place to work out consent delivery for ai-hats. Point fixes in the main
repository do not hold: the next session hits the wrapper refusal again, the
agent stops, and the person types `consent` in a shell escape.

The card is CONS-001, moved out of the ai-hats backlog (HATS-2150 is cancelled there):

    /Users/fedor/dev/ai-hats-consent/.agent/ai-hats/tracker/backlog/tasks/CONS-001/task.yaml

## What has to become true

The role declares an operation. The person sees one question. On approval the
command runs. The same on grok, codex, claude and kimi. The same when the agent
runs the command and when the person types it. A newline in the command does
not hide the operation from the question.

## What was measured

Closing HAI-381, ai-hats session `20261107-161032-1-65823`, grok session
`3489281f-2521-4f1f-9073-36ca26ea05f8`, role `dev-python`, hitl,
`permission_mode = auto`.

A one-line `rack transition HAI-381 --state execute` asked. The trace says
`HAI-381: → execute needs your consent`. The dialog waited 34s and the
transition ran.

This two-line command did not ask:

```
cd /Users/fedor/dev/Doable/hai
rack transition HAI-381 --state done --log "Reviewer closed the card. ..."
```

The hook lexer treats a newline as whitespace, so the whole string is one `cd`.
`anchored_calls` for `rack` is empty. No consent row in `catches.jsonl`. Grok
allowed the tool in 0ms (`2026-11-08T13:32:40.449Z`). The shell still ran
`rack`, and the wrapper printed `no live grant` and exited 2.

The same command as one line from a shell escape also does not ask. PreToolUse
does not fire there. `consent rack.transition 240` opened the window, and
`review → done` then ran and merged the worktree.

A control in session `20261108-140457-1-68451`: a one-line
`rack transition HATS-2149 --state done` from `review` asked (50s) and the
card moved to `done`.

HATS-2147 reports the HAI-381 session and names a missing Codex form as the
cause. The log does not show that.
