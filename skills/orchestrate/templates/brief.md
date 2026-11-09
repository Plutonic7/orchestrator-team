# Brief <ID>: <title>

Project: <absolute project path>
Learn: off

## Goal

<1–3 sentences: what must be true when this task is done.>

## Files

<Absolute paths to read or change, one per line. Only what this task needs.>

## Gotchas

<Lines from `orch.py gotchas` that apply, or None.>

## Guardrails

Stop and return NEEDS-APPROVAL before any of these:
<Lines from config.json `ask_first` that this task could hit.>

## Check

`<the task's check command>` (run from the project root). It must pass before you return DONE.

## Report

Write `<absolute report path>` from the report template (at most 15 lines), then return one line:
`<ID> DONE|BLOCKED|NEEDS-APPROVAL <absolute report path>`
