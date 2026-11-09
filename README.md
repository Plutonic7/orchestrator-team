# orchestrator-team

A reusable Claude Code setup that runs a written plan as a team:

- **Orchestrator:** your main Claude Code session on Opus, running the `orchestrate` skill. It plans, writes one-page briefs, starts agents, reads only short results, and commits passed work.
- **Workers:** up to 3 `orch-worker` agents on Sonnet, doing tasks in parallel.
- **Testers:** `orch-tester` agents on Haiku (read-only). They run each task's check and return PASS/FAIL plus at most 20 lines.

`orch.py` (stdlib Python) keeps the board in `<project>/.orchestra/`. It handles dependencies, resource locks (`file:` paths, `live:` systems that only one task may change at a time), tester scaling, retries, and trimming of check output.

Design: `C:\QuinnObsidianVault\agent-systems\orchestrator-team.md`.

## Install

```bash
bash install.sh            # into ~/.claude (set CLAUDE_HOME to install elsewhere)
```

## Use

In a Claude Code session on Opus:

```
/orchestrate <path to plan.md> [project dir]
```

- **More testers:** raise `max_testers` in `<project>/.orchestra/config.json`. It applies right away.
- **Explanations for learning projects:** set `learn` to `"full"`.
- **Approvals:** actions listed in `ask_first` are batched into one question to you.

## Test

```bash
python -m unittest discover -s . -p "test_*.py"
```
