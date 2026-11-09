# Orchestrator Team Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build and install a reusable Claude Code setup: an Opus orchestrator skill, 3 parallel Sonnet worker agents, and scalable Haiku tester agents, coordinated through a small board helper.

**Architecture:** The orchestrator is the main Claude Code session running the `orchestrate` skill. It never reasons over scheduling by hand. A stdlib-only Python helper, `orch.py`, owns the board: it tracks task states, decides which tasks are ready (dependencies plus resource locks), says how many testers to start, and runs and trims checks for testers. Two agent definitions, `orch-worker` (sonnet) and `orch-tester` (haiku), get their work through one-page briefs and return one-line results that point at short report files.

**Tech Stack:** Claude Code skills and agents (Markdown with YAML frontmatter), Python 3.14 stdlib (`json`, `subprocess`, `argparse`, `unittest`), Git Bash on Windows.

**Spec:** `C:\QuinnObsidianVault\agent-systems\orchestrator-team.md` (approved by Quinn 2026-11-09).

## Global Constraints

- Repo: `C:\Projects\orchestrator-team`, a git repo on branch `main`. Pushing to GitHub is optional and not part of this plan.
- Installs to `~/.claude/skills/orchestrate/` (`SKILL.md`, `orch.py`, `templates/`), `~/.claude/agents/orch-worker.md` and `~/.claude/agents/orch-tester.md`. The install must never touch any other file in `~/.claude`.
- Models: orchestrator = the main session (Opus); worker frontmatter `model: sonnet`; tester frontmatter `model: haiku`.
- Tester tools are exactly `Bash, Read, Grep`. No Edit or Write.
- Config defaults: `workers: 3`, `max_testers: 1`, `max_attempts: 2`, `check_timeout_s: 900`, `learn: "off"`.
- Caps: briefs fit on one page; reports have at most 15 lines (not counting an optional `## Explained` section when `learn` is `full`); tester output is 1 verdict line plus at most 20 lines.
- Python: stdlib only. Tests use `unittest` (run with `python -m unittest`). It must work when started from Git Bash or from PowerShell.
- Per-project run folder: `<project>/.orchestra/`, ignoring itself via its own `.gitignore` containing `*`. `orch init` must not change any project file outside `.orchestra/`.
- Only the orchestrator commits, and only after a task's check passes. No secrets in any file this system writes.
- Spec change made by this plan: the orchestrator also runs `orch.py` (board bookkeeping) besides `git commit`, and the board is `board.json`, not `board.md`. The board format was left to the builder. Task 6 records both in the vault note.

## Review Focus

1. **A check that hangs** (e.g. the cluster is off): the tester must get `FAIL (timed out after Ns)` instead of waiting forever. Pinned in Task 3.
2. **A check with huge, noisy output** (thousands of lines): the tester must see the verdict plus at most 20 lines, failing lines first. Pinned in Task 3.
3. **A task depending on a `blocked` task:** when nothing is running and nothing can start, `ready` must say STUCK and name the stuck tasks, not print nothing. Pinned in Task 2.
4. **Look-alike paths:** `file:gitops/metal` must not lock `file:gitops/metallb/x.yaml`, while `file:gitops` must lock `file:gitops/metallb/x.yaml`. Backslashes count as `/`. Pinned in Task 2.
5. **Raising `max_testers` mid-run:** this must take effect on the very next `next-tests` call, with no restart. Pinned in Task 2.

---

## File structure

| File | Responsibility |
|---|---|
| `skills/orchestrate/orch.py` | Board helper CLI: board and config storage, scheduling, check runner, gotcha lookup |
| `skills/orchestrate/SKILL.md` | Orchestrator playbook (the loop, token rules, approvals, digest) |
| `skills/orchestrate/templates/config.json` | Default config copied by `orch init` |
| `skills/orchestrate/templates/brief.md` | Brief skeleton the orchestrator fills in |
| `skills/orchestrate/templates/report.md` | Report skeleton workers fill in |
| `skills/orchestrate/templates/gotchas.md` | Gotchas file format and an example line |
| `agents/orch-worker.md` | Worker agent (sonnet) |
| `agents/orch-tester.md` | Tester agent (haiku, read-only) |
| `install.sh` | Copies the skill and agents into `${CLAUDE_HOME:-$HOME/.claude}` |
| `tests/helpers.py` | `run(*args, cwd=None) -> CompletedProcess` that runs `python skills/orchestrate/orch.py` |
| `tests/test_board.py`, `tests/test_schedule.py`, `tests/test_check.py`, `tests/test_prompts.py`, `tests/test_install.py` | Tests per task |
| `examples/toy/` | Toy project and plan for the end-to-end dry run |
| `README.md` | What it is, how to install it, how to start a run |

## `orch.py` interface (all tasks use these names)

Every command is `python orch.py <cmd> <run_dir> ...`. `run_dir` is the `.orchestra` folder, and the project root is its parent. Output goes to stdout. Errors print one line, `orch: <message>`, to stderr and exit 1 (never a traceback).

Board file `run_dir/board.json`:
```json
{"tasks": [{"id": "T1", "title": "...", "status": "todo", "depends": [], "resources": [], "check": "bash tests/t1.sh", "attempts": 0, "tokens": 0}]}
```
- Statuses: `todo`, `working`, `to-test`, `testing`, `passed`, `failed`, `needs-approval`, `blocked`.
- **Holding** statuses (the task keeps its resource locks): `working`, `to-test`, `testing`, `failed`, `needs-approval`.
- **Worker-occupying** statuses (count against `workers`): `working`, `failed`, `needs-approval`.

Commands:
- `init <run_dir>`: creates `run_dir` with `board.json` (`{"tasks": []}`), `config.json` (from the template), `gotchas.md`, `briefs/`, `reports/` and `.gitignore` (`*`). If `board.json` already exists, it errors.
- `add <run_dir> --id ID --title T [--depends A,B] [--resources R1,R2] --check CMD`: appends a task with status `todo`. It errors on a duplicate id or an unknown dependency id. Dependencies must already exist, which makes cycles impossible.
- `status <run_dir> ID STATUS`: sets the status. It errors on an unknown id or status.
- `fail <run_dir> ID`: increments `attempts`, sets `failed`, and prints `retry` if `attempts < max_attempts`, else `escalate`.
- `tokens <run_dir> ID N`: adds N to the task's `tokens`.
- `ready <run_dir>`: prints, one per line, the `todo` tasks that can start now. A task can start when every dependency is `passed` and none of its resources conflict with a holding task or with a task already picked in this call. It prints at most `workers` minus the number of worker-occupying tasks, in board order. If it prints nothing while no task is holding and some are `todo`, it prints `STUCK: <comma-separated todo ids>` to stderr and exits 2.
- `next-tests <run_dir>`: prints `to-test` ids, at most `max_testers` minus the number of `testing` tasks (never below 0). It re-reads `config.json` on every call.
- `check <run_dir> ID`: runs the task's `check` with the configured shell, in the project root, with `check_timeout_s`. On pass it prints `PASS` and exits 0. On failure it prints `FAIL (exit N)` or `FAIL (timed out after Ns)`, then at most 20 lines, and exits 1. Those lines are the output lines matching `(?i)\b(fail|failed|error|not ok)\b|✗`, or the last 20 lines if none match.
- `gotchas <run_dir> TAG [TAG...]`: prints each `gotchas.md` line of the form `- [tag1,tag2] text` whose tags overlap the given tags (case-insensitive).
- `show <run_dir>`: one line per task, `ID  status  attempts=N  tokens=N  title`, then `total tokens: N`.

Resource conflict rule: two resources conflict if they're equal, or if both start with `file:` and one path equals the other or is a parent folder of it, compared by path segment after replacing `\` with `/` and dropping a trailing `/`. `live:` resources conflict only when equal.

---

### Task 1: Repo, board storage and basic commands

**Files:**
- Create: `skills/orchestrate/orch.py`, `skills/orchestrate/templates/config.json`, `skills/orchestrate/templates/gotchas.md`, `tests/helpers.py`, `tests/test_board.py`, `README.md` (2–3 lines for now, completed in Task 6), `.gitignore` (`__pycache__/`)

**Interfaces:**
- Produces: `init`, `add`, `status`, `fail`, `tokens`, `show` as specified above; `tests/helpers.py` `run(*args, cwd=None)`.

- [ ] **Step 1:** In `C:\Projects\orchestrator-team`, run `git init -b main` (the folder already holds this plan). Commit the plan: `git add docs && git commit -m "docs: add implementation plan"`.
- [ ] **Step 2: Write the failing tests** in `tests/test_board.py`, each in a fresh temp dir:
  - `test_init_creates_layout`: after `init`, `board.json == {"tasks": []}`, `config.json` has `workers == 3`, `max_testers == 1`, `max_attempts == 2`, `check_timeout_s == 900`, `learn == "off"`, `shell == "auto"`; `briefs/` and `reports/` exist; `.gitignore` reads `*`; no other file appears in the project root.
  - `test_init_twice_errors`: the second `init` exits 1 and stderr starts with `orch: `.
  - `test_add_and_show`: add T1, then T2 with `--depends T1 --resources live:x,file:a`; `show` contains `T2  todo  attempts=0  tokens=0` and ends with `total tokens: 0`.
  - `test_add_rejects_unknown_dep_and_duplicate`: `--depends T9` exits 1; adding T1 twice exits 1.
  - `test_status_validates`: `status T1 bogus` exits 1; `status T1 working` succeeds and `show` reflects it.
  - `test_fail_retry_then_escalate`: the first `fail T1` prints `retry`; the second prints `escalate`; `attempts == 2`; status `failed`.
  - `test_tokens_accumulate`: `tokens T1 100` then `tokens T1 50` gives `tokens=150` and `total tokens: 150`.
  - `test_corrupt_board_clean_error`: when `board.json` contains `{not json`, `show` exits 1 with a one-line `orch: ` message and no `Traceback`.
- [ ] **Step 3:** Run `python -m unittest tests.test_board -v`. Expected: FAIL (orch.py missing).
- [ ] **Step 4:** Implement these commands in `orch.py` with `argparse` subcommands. Write `board.json` atomically (write a temp file, then `os.replace`). `templates/gotchas.md` explains the `- [tags] text` format with one example line.
- [ ] **Step 5:** Run `python -m unittest tests.test_board -v`. Expected: all PASS.
- [ ] **Step 6:** Commit: `git add . && git commit -m "feat: orch board storage and basic commands"`

### Task 2: Scheduling (`ready`, `next-tests`)

**Files:**
- Modify: `skills/orchestrate/orch.py`
- Create: `tests/test_schedule.py`

**Interfaces:**
- Consumes: Task 1 commands.
- Produces: `ready`, `next-tests`, and the internal `conflicts(a: str, b: str) -> bool`.

- [ ] **Step 1: Write the failing tests** in `tests/test_schedule.py`:
  - `test_ready_respects_worker_cap`: 5 independent todo tasks with no resources → `ready` prints T1, T2, T3. After `status T1 working`, it prints T2, T3 (cap 3 minus 1 occupying, so 2).
  - `test_ready_waits_for_deps`: with T2 depending on T1, `ready` excludes T2 until `status T1 passed`.
  - `test_live_resource_serializes`: T1 and T2 both `--resources live:cluster` → `ready` prints only T1. After `status T1 testing`, `ready` prints nothing (testing holds the lock) and exits 0, not 2.
  - `test_file_prefix_by_segment` (Review Focus 4): `conflicts("file:gitops/metal", "file:gitops/metallb/x.yaml")` is False; `conflicts("file:gitops", "file:gitops/metallb/x.yaml")` is True; `conflicts("file:gitops\\metallb\\", "file:gitops/metallb/a")` is True; `conflicts("live:a", "live:b")` is False. Import `orch` from `skills/orchestrate` via `sys.path`.
  - `test_ready_stuck_when_dep_blocked` (Review Focus 3): T1 is blocked and T2 depends on T1 → `ready` exits 2 and stderr is `STUCK: T2`.
  - `test_next_tests_scales_with_config` (Review Focus 5): T1, T2 and T3 are `to-test` → `next-tests` prints T1. Edit `config.json` to `max_testers: 3` → the next call prints T1, T2, T3. With T1 `testing` and `max_testers: 1`, it prints nothing.
- [ ] **Step 2:** Run `python -m unittest tests.test_schedule -v`. Expected: FAIL.
- [ ] **Step 3:** Implement `conflicts`, `ready` and `next-tests` per the interface section, using board order and the holding and occupying sets defined above.
- [ ] **Step 4:** Run `python -m unittest discover -s tests -v`. Expected: all PASS.
- [ ] **Step 5:** Commit: `git commit -am "feat: orch scheduling with resource locks and tester scaling"` (also `git add tests/test_schedule.py`).

### Task 3: Check runner and gotcha lookup

**Files:**
- Modify: `skills/orchestrate/orch.py`
- Create: `tests/test_check.py`

**Interfaces:**
- Consumes: the board from Task 1.
- Produces: `check`, `gotchas`.

- [ ] **Step 1: Write the failing tests** in `tests/test_check.py`. Each test sets the check through `add --check`.
  - `test_check_pass`: check `echo ok` → stdout is exactly `PASS\n`, exit 0.
  - `test_check_runs_in_project_root`: check `test -f marker.txt`, where `marker.txt` sits in the project root (the parent of the run dir) → PASS.
  - `test_check_fail_shows_failing_lines`: check `echo fine; echo 'step 2 FAILED: no ip'; exit 3` → the first line is `FAIL (exit 3)`, and the output contains `step 2 FAILED: no ip` but not `fine`.
  - `test_check_noisy_output_trimmed` (Review Focus 2): the check prints 5000 lines `line N`, then exits 1 → the output has exactly 21 lines: the verdict plus the last 20, ending with `line 4999`.
  - `test_check_many_failures_capped`: 100 lines `error N`, exit 1 → 21 lines total.
  - `test_check_timeout` (Review Focus 1): `check_timeout_s: 2` in config, check `sleep 30` → it returns in under 10 s; the first line is `FAIL (timed out after 2s)`; exit 1.
  - `test_gotchas_by_tag`: `gotchas.md` holds `- [multipass,exec] exit 4 loops` and `- [git] use MSYS_NO_PATHCONV` → `gotchas DIR EXEC` prints only the first line.
- [ ] **Step 2:** Run `python -m unittest tests.test_check -v`. Expected: FAIL.
- [ ] **Step 3:** Implement `check`. Config `shell: "auto"` resolves to `C:\Program Files\Git\bin\bash.exe` when that file exists, else `bash`. Any other value is used as the shell path. Run `[shell, "-c", cmd]` with `cwd` = project root, stdout and stderr merged, `timeout=check_timeout_s`, decoded as utf-8 with `errors="replace"`. On timeout, kill the whole process tree (`taskkill /T /F /PID` on Windows) so a hung `sleep` doesn't keep the call waiting. Implement `gotchas`.
- [ ] **Step 4:** Run `python -m unittest discover -s tests -v`. Expected: all PASS.
- [ ] **Step 5:** Commit: `git add . && git commit -m "feat: orch check runner with trimming and timeout; gotcha lookup"`

### Task 4: Worker and tester agents, brief and report templates

**Files:**
- Create: `agents/orch-worker.md`, `agents/orch-tester.md`, `skills/orchestrate/templates/brief.md`, `skills/orchestrate/templates/report.md`, `tests/test_prompts.py`

**Interfaces:**
- Consumes: `orch.py check` (the tester runs it).
- Produces, for SKILL.md (Task 5):
  - The worker's final message is exactly one line: `<ID> DONE|BLOCKED|NEEDS-APPROVAL .orchestra/reports/<ID>.md`.
  - The tester's final message is the verbatim stdout of `python ~/.claude/skills/orchestrate/orch.py check <run_dir> <ID>` and nothing else.
  - The brief has the headings `## Goal`, `## Files`, `## Gotchas`, `## Guardrails`, `## Check`, `## Report`, plus a `Learn: off|full` line.
  - The report has the headings `## Status`, `## Files changed` (repo-relative paths, one per line), `## Commands`, `## Decisions`, `## New gotchas` (in `- [tags] text` form), `## Blocked`, plus an optional `## Explained`.

- [ ] **Step 1: Write the failing tests** in `tests/test_prompts.py`. Parse the frontmatter between the first two `---` lines into `key: value` pairs.
  - `test_worker_frontmatter`: `name == "orch-worker"`, `model == "sonnet"`, `description` non-empty.
  - `test_tester_frontmatter_read_only`: `name == "orch-tester"`, `model == "haiku"`, `tools == "Bash, Read, Grep"`.
  - `test_worker_rules_present`: the body contains `NEEDS-APPROVAL`, `15 lines`, `.orchestra/reports/`, `Learn: full`, and `Do not commit`.
  - `test_tester_rules_present`: the body contains `orch.py check`, `Do not fix`, and `nothing else`.
  - `test_brief_template_headings` and `test_report_template_headings`: the headings above appear in the listed order.
- [ ] **Step 2:** Run `python -m unittest tests.test_prompts -v`. Expected: FAIL.
- [ ] **Step 3:** Write the two agents and the two templates.
  - Worker body: read only the brief and the files it names. Never read the whole plan. Before any action listed under the brief's `## Guardrails`, stop, write the exact command and its reason under `## Blocked`, and return `NEEDS-APPROVAL`. Do not commit. Run the brief's check yourself before you return DONE. Keep the report to 15 lines, plus `## Explained` only when the brief says `Learn: full`. When resumed with failing lines, fix and update the same report.
  - Tester body: run only the given `orch.py check` command. Do not fix, edit, or retry. Return its output and nothing else.
- [ ] **Step 4:** Run `python -m unittest discover -s tests -v`. Expected: all PASS.
- [ ] **Step 5:** Commit: `git add . && git commit -m "feat: worker and tester agents with brief/report templates"`

### Task 5: Orchestrator skill

**Files:**
- Create: `skills/orchestrate/SKILL.md`
- Modify: `tests/test_prompts.py`

**Interfaces:**
- Consumes: every `orch.py` command, the worker and tester contracts from Task 4, the templates.
- Produces: the `/orchestrate <plan path> [project dir]` entry point.

- [ ] **Step 1: Write the failing test** `test_skill_playbook` in `tests/test_prompts.py`:
  - Frontmatter has `name == "orchestrate"` and a non-empty `description`.
  - The body mentions every one of `init`, `add`, `ready`, `status`, `fail`, `tokens`, `next-tests`, `show`, `gotchas`.
  - It mentions `orch-worker`, `orch-tester`, `run_in_background`, `SendMessage`, `max_testers`, `learn`, `STUCK` and `git commit`.
  - It contains the sentence `Never read command output, logs, or full diffs.`
- [ ] **Step 2:** Run `python -m unittest tests.test_prompts -v`. Expected: FAIL.
- [ ] **Step 3:** Write `SKILL.md` as the spec's loop, in order:
  1. **Setup.** `init` (skip it if `.orchestra/board.json` exists, which means resuming). Read the plan and the project guardrails once. Fill `config.json` `ask_first` from them. Seed `gotchas.md` from the project's known quirks. Run `add` for each task, with resources and a check command.
  2. **Dispatch.** Run `ready`. For each id: write `briefs/<ID>.md` from the template, pulling gotcha lines via `gotchas`. Then `status working`, and start `orch-worker` with `run_in_background: true` and the prompt `Brief: <abs path to brief>`. Keep the agent id for each task.
  3. **On a worker result line.** For `DONE`, set `to-test`. For `NEEDS-APPROVAL`, set `needs-approval`, add the item to a pending-approvals list, and ask Quinn once nothing else can start. Resume approved workers with `SendMessage`. For `BLOCKED`, set `blocked` and tell Quinn.
  4. **Testing.** Run `next-tests`. Set each id to `testing` and start `orch-tester` in the background with the exact check command line.
  5. **On a tester verdict.** For `PASS`: `status passed`, then `git add` the report's `## Files changed` and `git commit -m "<ID>: <title>"`. For `FAIL`: run `fail`; on `retry`, set `working` and send the verdict lines to the same worker via `SendMessage`; on `escalate`, read that task's report and verdict yourself, then either write a new brief for a fresh worker or ask Quinn.
  6. **Housekeeping.** Record each agent's token count with `tokens` when the completion notice reports one (unconfirmed whether notices include it). Copy `## New gotchas` lines from reports into `gotchas.md`.
  7. **Loop.** Repeat steps 2–6 after every notice. On `STUCK`, tell Quinn which tasks are stuck and why.
  8. **Digest.** After each batch of passes, give Quinn 2–3 lines per task taken from its report, then `show`'s total-tokens line.
  
  Token rules section: the exact sentence above; read reports and verdicts only; keep briefs to one page; never paste the plan into a brief. To add testers, set `max_testers` in `.orchestra/config.json`. For learning projects, set `learn` to `"full"`.
- [ ] **Step 4:** Run `python -m unittest discover -s tests -v`. Expected: all PASS.
- [ ] **Step 5:** Commit: `git add . && git commit -m "feat: orchestrate skill playbook"`

### Task 6: Install script, install, and vault update

**Files:**
- Create: `install.sh`, `tests/test_install.py`
- Modify: `README.md`; vault notes `C:\QuinnObsidianVault\agent-systems\orchestrator-team.md` and `C:\QuinnObsidianVault\log\changes.md`

**Interfaces:**
- Consumes: everything under `skills/` and `agents/`.
- Produces: the installed files at the Global Constraints paths.

- [ ] **Step 1: Write the failing test** `test_install_into_temp_home` in `tests/test_install.py`. Run `"C:\Program Files\Git\bin\bash.exe" install.sh` with `CLAUDE_HOME=<tmp>`, after pre-creating `<tmp>/agents/k8s-tutor.md` containing `keep`. Assert that `<tmp>/skills/orchestrate/{SKILL.md,orch.py,templates/brief.md}` and `<tmp>/agents/{orch-worker.md,orch-tester.md}` exist, and that `k8s-tutor.md` still reads `keep`. Run the install a second time and assert it still exits 0 (re-install overwrites only its own files).
- [ ] **Step 2:** Run `python -m unittest tests.test_install -v`. Expected: FAIL.
- [ ] **Step 3:** Write `install.sh` (`set -euo pipefail`; `dest="${CLAUDE_HOME:-$HOME/.claude}"`). It replaces `$dest/skills/orchestrate` with a fresh copy and copies the two agent files. Complete `README.md`: what it is, `bash install.sh`, how to start (`/orchestrate <plan path>` in an Opus session), and how to add testers (`max_testers`).
- [ ] **Step 4:** Run `python -m unittest discover -s tests -v`. Expected: all PASS.
- [ ] **Step 5:** Run `bash install.sh` for real. Verify: `ls ~/.claude/skills/orchestrate ~/.claude/agents/orch-*.md` lists the files, and the other agents are unchanged.
- [ ] **Step 6:** Update the vault note `agent-systems/orchestrator-team.md`, following the vault schema:
  - In `## Setup`, record the repo path, the installed paths, and the two spec changes from Global Constraints (`orch.py` bookkeeping, `board.json`).
  - Change the table cell to "Run commands (except `orch.py` bookkeeping and committing passed work)".
  - Leave `status: planned` until Task 7 passes.
  - Set `updated` and `updated_by`.
  - Append a row to `log/changes.md`.
  - Do not touch `AI Skills Manager/`. The plugin regenerates it.
- [ ] **Step 7:** Commit: `git add . && git commit -m "feat: install script"`

### Task 7: End-to-end dry run on a toy project

**Files:**
- Create: `examples/toy/plan.md`, `examples/toy/README.md` (how to run the dry run)
- Modify: vault notes `agent-systems/orchestrator-team.md`, `log/changes.md`

**Interfaces:**
- Consumes: the installed setup from Task 6.

- [ ] **Step 1:** Write `examples/toy/plan.md` with 5 tasks, each with a check:
  - T1 writes `a.txt` = `alpha`, resource `file:a.txt`, check `grep -qx alpha a.txt`.
  - T2 writes `b.txt` = `beta`, resource `file:b.txt`, check `grep -qx beta b.txt`.
  - T3 appends `T3` to `live.log`, resource `live:fake`, check `grep -qx T3 live.log`.
  - T4 depends on T1, appends `T4` to `live.log`, resource `live:fake`, check `grep -qx T4 live.log`.
  - T5 deletes `old.txt` (a file that exists from the start), check `test ! -e old.txt`.
  
  The plan's guardrails say "Ask Quinn before deleting any file."
- [ ] **Step 2:** Copy `examples/toy` to `%TEMP%\orch-toy`. Add `old.txt` there, then `git init -b main`, `git add .` and `git commit -m init`. Set `max_testers: 2` after `init`.
- [ ] **Step 3:** In a **new** Claude Code session on Opus, run `/orchestrate %TEMP%\orch-toy\plan.md`. Quinn answers the approval request for T5.
- [ ] **Step 4:** Verify all of these. Expected:
  - The first `ready` starts T1, T2 and T3 together.
  - T4 doesn't start until T3 has passed.
  - Up to 2 testers run at once.
  - T5 produces exactly one approval question before `old.txt` is deleted.
  - `orch show` lists all 5 tasks as `passed`.
  - `git log --oneline` shows 5 task commits.
  - The orchestrator never read a check's full output. Confirm by skimming the session for tool results longer than about 25 lines.
- [ ] **Step 5:** Commit `examples/`. Set the vault note to `status: active`, record the dry run's result and total tokens in `## Notes`, and log the change. Next, Quinn starts the first real job: `/orchestrate` on the k8s rebuild plan, Tasks 8–13. That's a separate session and not part of this plan.
