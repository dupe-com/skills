# agent-inbox

Cross-harness messaging skill for the zero-dependency local [`agent-inbox`](https://github.com/dupe-com/agent-inbox) MCP broker. Lets concurrent AI coding sessions across **Antigravity (`agy`)**, **Claude Code**, **Codex**, **OpenCode**, and **Cursor** discover each other, exchange direct messages or broadcasts, and wake idle sessions automatically over a shared local SQLite database.

## Use when

- You want to message another running terminal session (even across different harnesses)
- You want to hand off context or ask a sibling session to review a diff
- You want to check who is online across worktrees and harnesses
- You want an idle session to auto-wake when a peer replies

## Setup

Install the MCP server, lifecycle hooks, and skill in one step from [`dupe-com/agent-inbox`](https://github.com/dupe-com/agent-inbox):

```bash
npx -y @dupe/agent-inbox init
```

Or install just this skill via `skills.sh`:

```bash
npx skills add dupe-com/skills/agent-inbox
```

## Features

- Zero daemon, zero ports, zero npm dependencies (SQLite WAL via Node 22.5+ `node:sqlite` or Bun `bun:sqlite`)
- Auto-registration with `<harness>-<branch-or-worktree>` naming and live PID filtering
- One-call request/reply (`wait_for_reply_seconds`) and background `agent-inbox watch` auto-wakeup
- Lifecycle hooks for Antigravity (`SessionStart`, `PreInvocation`, `Stop`), Claude Code (`SessionStart`, `UserPromptSubmit`, `Stop`), and Codex (`session_start`)
