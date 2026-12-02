# x-harness

Cross-harness runtime skill for [`dupe-com/x-harness`](https://github.com/dupe-com/x-harness) (successor to `agent-inbox`). Lets concurrent AI coding sessions across **Antigravity (`agy`)**, **Claude Code**, **Codex**, **OpenCode**, and **Cursor** message each other, share repo-keyed memory and unified handoffs, report builder status, and wake idle sessions automatically over one zero-dependency local SQLite WAL store.

## Use when

- You want to message another running terminal session (even across different harnesses)
- You want to report builder status (`working`, `idle`, `stuck`, `needs_input`, `done`) to a workstream coordinator
- You want shared cross-harness memory (`~/.agents/memory/<repo-id>/`) with automatic `MEMORY.md` budget enforcement
- You want unified once-only handoff pickup across harnesses (`~/.agents/handoffs/` and `~/.claude/handoffs/`)
- You want an idle session to auto-wake when a peer replies (`x-harness watch`)

## Setup

Install the MCP server, lifecycle hooks, and bundled skills (`x-harness`, `coordinator`, `orchestrator`) in one step from [`dupe-com/x-harness`](https://github.com/dupe-com/x-harness):

```bash
git clone https://github.com/dupe-com/x-harness.git && node x-harness/bin/x-harness.mjs init
```

Or install just this skill via `skills.sh`:

```bash
npx skills add dupe-com/skills/x-harness
```

## Features

- Zero daemon, zero ports, zero npm dependencies (SQLite WAL via Node 22.5+ `node:sqlite` or Bun `bun:sqlite`)
- Auto-registration with `<harness>-<branch-or-worktree>` naming, workstream/role inference, and live PID filtering
- Direct messages, `"*"` broadcasts, one-call request/reply (`wait_for_reply_seconds`), and `x-harness watch` auto-wakeup
- Shared `~/.agents/memory/<repo-id>/` with non-destructive Claude symlink migration (`x-harness memory link`) and dual `PreToolUse` `MEMORY.md` budget guards
- Unified once-only `SessionStart` handoff pickup sharing `.picked-up` mtime markers with `skills/handoff`
