# Toy dry run

Proves the orchestrator team works end to end.

1. Set up a scratch project (Git Bash):
   ```bash
   rm -rf "$TEMP/orch-toy" && cp -r examples/toy "$TEMP/orch-toy" && cd "$TEMP/orch-toy"
   echo old > old.txt && git init -q -b main && git add . && git commit -qm init
   ```
2. In a **new** Claude Code session on Opus, opened in that folder: `/orchestrate plan.md`.
   Right after `init`, have it set `max_testers` to 2 in `.orchestra/config.json` (or tell it to up front).
3. Answer the single approval question for T5 (deleting `old.txt`).

Pass if all of these are true:
- T1, T2 and T3 start together. T4 starts only after T3 has passed and T1 is done.
- Up to 2 testers run at once.
- T5 asks exactly once before `old.txt` is deleted.
- `python ~/.claude/skills/orchestrate/orch.py show .orchestra` lists all 5 tasks as `passed`.
- `git log --oneline` shows 5 task commits.
- The orchestrator never shows a tool result longer than about 25 lines.
