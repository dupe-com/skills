# Dupe Skills

Standalone, harness-agnostic workflow and audit skills for AI coding agents — following the [Agent Skills](https://agentskills.io/) specification. Built by [Dupe](https://dupe.com).

> **Looking for `x-harness`, `coordinator`, `orchestrator`, or `handoff`?**
> Those runtime-coupled skills now live canonically in [**`dupe-com/x-harness`**](https://github.com/dupe-com/x-harness) ([x-harness.dev](https://x-harness.dev)) and are installed automatically via `x-harness init` across Claude Code, Antigravity, Codex, OpenCode, and Cursor.

## Install

```bash
# Install any skill with the Skills CLI
npx skills add dupe-com/skills/<skill-name>
```

For the optional Claude Code coordinator side-panel plugin:

```bash
claude plugin marketplace add dupe-com/skills
claude plugin install coordinator@dupe-skills --scope user
```

## Available Skills

### [reviews](./skills/reviews)

Address GitHub PR review feedback end-to-end from your agent.

- Fetches all reviews, inline comments, and conversation threads via REST + GraphQL
- Triages actionable vs ambiguous items; skips already-resolved threads
- Applies code changes, posts replies, and resolves threads incrementally
- Never pushes — the human always reviews the commit and pushes

### [rebased](./skills/rebased)

Rebase the current branch onto `origin/main` and resolve conflicts intelligently.

- Pre-flight checks for dirty working tree, in-progress rebases, and edge cases
- Merges both sides of each conflict by understanding intent, not blindly picking one
- Regenerates lock files rather than hand-merging
- Never force-pushes without explicit user confirmation

### [note](./skills/note)

Pin a short personal reminder to your terminal status line (`/note <reminder>`, `/note clear`).

- Synthesizes input into a terse one-line sticky note scoped to the current directory/session
- Works natively with [`x-harness statusline`](https://x-harness.dev) and Claude Code's status line

### [secrets-audit](./skills/secrets-audit)

Find and redact API keys, tokens, and passwords accidentally pasted into local `~/.claude/projects/**/*.jsonl` transcripts.

- Pure Python 3.9+, local filesystem only — nothing leaves the machine
- Redacts in place (`prefix_****REDACTED`) while keeping JSONL valid, and outputs a rotation checklist

### [usage-audit](./skills/usage-audit)

Audit your personal Claude Code usage from local session transcripts and generate a verified, ranked improvement plan.

- Deterministic extraction over `~/.claude/projects` + structured analysis of prompting patterns, model mix, compaction, and token spend

### [rightsize](./skills/rightsize)

Check whether your Blacksmith GitHub Actions CI runners are right-sized, then resize only the jobs you pick and open one PR.

- Two-phase workflow: recommends first with evidence and stops; edits `.github/workflows` only for rows you explicitly select

## Dupe Open-Source Ecosystem

- [**x-harness**](https://github.com/dupe-com/x-harness) ([x-harness.dev](https://x-harness.dev)) — Zero-dependency cross-harness runtime (messaging, shared memory, handoffs, statusline, sitrep, coordinators)
- [**agent-mac-ops**](https://github.com/dupe-com/agent-mac-ops) — Operate an always-on Mac with AI agents + native iTerm2/Ghostty windows
- [**ports-cli**](https://github.com/dupe-com/ports-cli) — Interactive TCP port manager, kubectl port-forwards & Cloudflare Tunnel visibility
- [**standdown**](https://github.com/dupe-com/standdown) — Affiliate stand-down SDK for browser extensions
- [**botcha**](https://github.com/dupe-com/botcha) — Identity infrastructure for the Agentic Web

## License

MIT
