# coordinator

Cross-harness workstream Coordinator skill powered by [`dupe-com/x-harness`](https://github.com/dupe-com/x-harness). Complements the Claude-Code-specific [`plugins/coordinator`](../../plugins/coordinator) plugin so a Coordinator can run in **Antigravity (`agy`)**, **Claude Code**, **Codex**, **OpenCode**, or **Cursor** and manage builders across any mix of harnesses.

## Use when

- Running one coordinator session to manage multiple parallel builder worktrees in a workstream
- Maintaining atomic structured workstream status (`waiting`, `broken`, `in_flight`, `queued`, `done`) in SQLite with optional one-way markdown mirrors
- Logging append-only workstream decisions (`coord_board`) and acting on instant human answers from `x-harness triage`
- Enforcing hard safety invariants (never relaying human approvals, `!` commands, or merge consent between sessions)

## Setup

Installed automatically by `x-harness init`, or individually via `skills.sh`:

```bash
npx skills add dupe-com/skills/coordinator
```
