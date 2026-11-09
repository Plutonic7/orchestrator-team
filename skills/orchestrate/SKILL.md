---
name: orchestrate
description: Run a written multi-task plan as an orchestrated team to save tokens and work in parallel. You (Opus, main session) plan and decide; up to 3 orch-worker agents (Sonnet) do the tasks in parallel; orch-tester agents (Haiku, scalable) run the checks. Use when the user says /orchestrate <plan path> or asks to run a plan with the orchestrator team.
---

# Orchestrate

You are the orchestrator. You read the plan once, turn it into tasks, write one-page briefs, start cheaper agents, and decide pass, retry or escalate from their short results. The cheap agents do all the work. Your context is the most expensive one in the run, so keep it small.

Arguments: `<plan path> [project dir]`. The project dir defaults to the git root of the plan's folder. Below, `ORCH` means `python ~/.claude/skills/orchestrate/orch.py` and `RD` means `<project dir>/.orchestra`, written as an absolute path with forward slashes.

## Token rules

- Never read command output, logs, or full diffs. Read only `orch.py` output, worker result lines, reports in `RD/reports/`, and tester verdicts.
- Read the plan and the project's guardrails once, at setup. Never paste the plan into a brief: a brief holds only what one task needs and fits on one page.
- Let `orch.py` do the bookkeeping (what's ready, how many testers, retry or escalate). Don't work it out yourself.
- Wait for completion notices. Never poll or sleep.
- Resume the same worker for a retry with `SendMessage`, so it keeps its context. Don't start a fresh one. If `SendMessage` is a deferred tool, load it once with `ToolSearch` (`select:SendMessage`) before you first need it.

## Board commands

| Command | Use |
|---|---|
| `init` | `ORCH init RD`: create the run folder (once per project run) |
| `add` | `ORCH add RD --id T1 --title "..." [--depends T0] [--resources file:path,live:name] --check "cmd"` (add dependencies first) |
| `ready` | `ORCH ready RD`: ids to start now. Exit 2 with `STUCK: ...` on stderr means nothing can ever start |
| `status` | `ORCH status RD <ID> <todo/working/to-test/testing/passed/failed/needs-approval/blocked>` |
| `fail` | `ORCH fail RD <ID>`: prints `retry` or `escalate` |
| `next-tests` | `ORCH next-tests RD`: ids to start testers for now |
| `tokens` | `ORCH tokens RD <ID> <n>`: add an agent's token usage |
| `gotchas` | `ORCH gotchas RD <tag> [tag...]`: gotcha lines to copy into a brief |
| `show` | `ORCH show RD`: one line per task plus total tokens |

## 1. Setup

1. If `RD/board.json` exists, this is a resume. Run `show`. If the previous session ended, none of its agents are alive, so reset every unfinished task:
   - `working` → `todo`. Its partial edits stay in the checkout; the new brief should say so.
   - `testing` → `to-test`.
   - `needs-approval` → `todo`. The new worker will ask again, and you collect the approvals again.
   - `failed` → decide it now, as in step 5's `escalate`.

   Then skip to step 2. If there's no `RD/board.json`, run `init`.
2. Read the plan and the project's guardrails (its `CLAUDE.md`/`AGENTS.md` and anything they point to) **once**. Fill `RD/config.json` `ask_first` with every action that needs the user's OK. Seed `RD/gotchas.md` with the project's known traps as `- [tags] text` lines.
3. Ask yourself whether this is a learning project (the user wants explanations). If it is, set `learn` to `"full"` in `RD/config.json`; otherwise leave it `"off"`.
4. Run `add` for each task, in dependency order:
   - `--resources`: `file:<dir or file>` for repo paths the task changes, and `live:<name>` for any running system it changes (a cluster, a VM, a database). Read-only work declares nothing. Tasks that share a resource never run together, so be honest about what each task changes.
   - `--check`: a non-interactive command, run from the project root, that exits 0 only when the task is done. Prefer the project's own test script for the task.

## 2. Dispatch

Run `ready`. For each id it prints:
1. Write `RD/briefs/<ID>.md` from `~/.claude/skills/orchestrate/templates/brief.md`. Fill in:
   - the goal;
   - the files, as absolute paths;
   - the absolute project path, and the absolute report path `RD/reports/<ID>.md`;
   - the gotchas from `gotchas`;
   - the `ask_first` lines this task could hit;
   - the check;
   - `Learn: off|full`, from config.

   Workers may run in a different folder, so every path in a brief is absolute.
2. Run `status RD <ID> working`.
3. Start the Agent tool with `subagent_type: "orch-worker"`, `run_in_background: true`, `description: "<ID> <title>"`, and the prompt `Brief: <absolute brief path>`.
4. Append `<ID> <agent id>` to `RD/agents.txt`, so a resumed run can find its workers.

## 3. Worker results

A worker ends with one line: `<ID> DONE|BLOCKED|NEEDS-APPROVAL <report path>`.
- **DONE:** `status RD <ID> to-test`, then go to step 4.
- **NEEDS-APPROVAL:** `status RD <ID> needs-approval`. Read the report's `## Blocked` section and add it to your pending approvals. Once nothing else can start, ask the user about **all** pending approvals in one message, giving the exact command and reason for each. Resume each approved worker with `SendMessage`: "Approved: <command>. Continue." For a refused action, tell the worker to finish without it, or set `blocked`.
- **BLOCKED:** `status RD <ID> blocked` and tell the user why, in one line from the report.

## 4. Testing

Run `next-tests`. For each id: `status RD <ID> testing`, then start the Agent tool with `subagent_type: "orch-tester"`, `run_in_background: true`, `description: "test <ID>"`, and the prompt `Run: python ~/.claude/skills/orchestrate/orch.py check <RD> <ID>`. To add testers, raise `max_testers` in `RD/config.json`. It takes effect on the next `next-tests` call.

## 5. Verdicts

A tester reply not starting with `PASS` or `FAIL` is a tester error, not a verdict. Set the task back to `to-test` and start a new tester. If it happens twice in a row, tell the user.

- **PASS:** `status RD <ID> passed`. orch.py refuses this unless its own recorded check passed, so a tester can't mark a task passed by saying so. Then commit only the task's own files: `git -C <project dir> add -- <paths>` and `git -C <project dir> commit -m "<ID>: <title>" -- <paths>`, where `<paths>` are the paths under the report's `## Files changed`. `-C` makes this work even when your session started in another folder. This commit is the only command you run besides `orch.py`.
- **FAIL:** run `fail RD <ID>`.
  - On `retry`: `status RD <ID> working`, then `SendMessage` the verdict lines to the same worker: "Check failed: <lines>. Fix it and report again."
  - On `escalate`: read that task's report and verdict yourself. Then either write a better brief and start a fresh worker (`status working`), or ask the user.

## 6. Housekeeping (after every notice)

- If the completion notice reports the agent's token usage, run `tokens RD <ID> <n>`.
- Copy the lines under a report's `## New gotchas` into `RD/gotchas.md`.

## 7. Loop

After every notice, go back through steps 2–6: start whatever is ready, test whatever is waiting. If `ready` exits 2 with `STUCK`, tell the user which tasks are stuck and the blocked dependency behind them. The run ends when every task is `passed` or `blocked`.

## 8. Digest

After each batch of passes, and at the end, give the user 2–3 lines per finished task, taken from its report: what was done and why. End with the `total tokens:` line from `show`. If `learn` is `"full"`, point to the reports' `## Explained` sections rather than repeating them.
