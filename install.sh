#!/usr/bin/env bash
# Install the orchestrator team into Claude Code's config folder.
# Touches only skills/orchestrate/ and agents/orch-*.md under the destination.
set -euo pipefail
src="$(cd "$(dirname "$0")" && pwd)"
dest="${CLAUDE_HOME:-$HOME/.claude}"

mkdir -p "$dest/skills" "$dest/agents"
rm -rf "$dest/skills/orchestrate"
cp -r "$src/skills/orchestrate" "$dest/skills/orchestrate"
rm -rf "$dest/skills/orchestrate/__pycache__"
cp "$src/agents/orch-worker.md" "$src/agents/orch-tester.md" "$dest/agents/"
echo "installed to $dest: skills/orchestrate, agents/orch-worker.md, agents/orch-tester.md"
