# Toy plan: orchestrator dry run

A tiny plan for proving the orchestrator team works end to end. Every task runs from the project root.

## Guardrails

- Ask Quinn before deleting any file.

## Tasks

### T1: Write a.txt
Create `a.txt` containing exactly one line: `alpha`.
- Changes: `file:a.txt`
- Check: `grep -qx alpha a.txt`

### T2: Write b.txt
Create `b.txt` containing exactly one line: `beta`.
- Changes: `file:b.txt`
- Check: `grep -qx beta b.txt`

### T3: Record T3 in the fake live system
Append a line `T3` to `live.log` (create it if missing). Treat `live.log` as a running system: only one task may change it at a time.
- Changes: `live:fake`
- Check: `grep -qx T3 live.log`

### T4: Record T4 in the fake live system
Depends on T1. Append a line `T4` to `live.log`.
- Changes: `live:fake`
- Check: `grep -qx T4 live.log`

### T5: Remove old.txt
Delete `old.txt`, which exists from the start.
- Changes: `file:old.txt`
- Check: `test ! -e old.txt`
