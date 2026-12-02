---
name: usage-audit
description: >-
  Audit your personal Claude Code usage from local session transcripts and get
  a verified, ranked improvement plan. Use when someone asks to "analyze my
  Claude Code usage/sessions", "audit how I use Claude Code", "review my
  prompting", "what skills should I build from my repeated tasks", "am I using
  the right models", "why do I compact so much", "where am I wasting
  tokens/context", or "how much have my sessions cost". Runs a deterministic
  extraction over ~/.claude/projects, then a multi-agent Workflow (batch
  deep-reads of every prompt, config audit, web research, adversarial
  verification, synthesis).
compatibility: >-
  Needs python3, local transcripts in ~/.claude/projects (CLAUDE_CONFIG_DIR
  respected), and the Workflow tool. Research agents need WebSearch. Expect
  30-60 min end to end.
---

# Claude Code Usage Audit

Analyzes every local Claude Code session for: prompting quality, friction
(compaction/interruption patterns), model & effort routing, delegation gaps,
repeated tasks worth automating (verified against existing skills before
proposing), config problems, and team-sharing opportunities.

## Cost & funding — read before launching

Two tiers, chosen at Step 4 (default **plan**). Estimates are for a
~150-session corpus, measured with usage deduplicated per API call:

| Tier | Models | Funding | Typical cost |
|---|---|---|---|
| `plan` (default) | Opus 4.8 analysts/synthesis, Sonnet research/verify | Draws weekly **plan limits** — no marginal dollars | ~$30–50 API-equivalent of quota |
| `max` | Inherits the session model | On **Fable 5 this bills usage credits** (Fable is not plan-included after 2026-07-07); on a plan-included session model it draws quota like `plan` | ~$70–100 of credits when the session model is Fable 5 |

Only offer `max` if the user explicitly wants maximum depth AND acknowledges
the usage-credit billing. Either tier runs ~25–35 agents for ~30–60 minutes.

## Privacy — the report AND the workdir are sensitive

Transcripts contain the user's raw prompts, and in practice often contain
**pasted secrets** (API keys, connection strings). The report quotes prompts,
and the extraction workdir (`sessions/*.json`, `synthesis/evidence.json`)
contains raw prompt text — treat those files like the transcripts themselves.

- Keep the report local; if publishing an artifact, keep it private/unlisted.
- Put the workdir in the session scratchpad (ephemeral); if you copy anything
  durable, keep it out of synced/shared folders and delete `sessions/` +
  `evidence.json` once the report is delivered.
- If the analysts find secrets in prompts, the report must say so and tell the
  user to rotate them — transcripts are plaintext JSONL on disk. Offer the
  `/secrets-audit` skill to scrub them in place (rotation still required).
- The profile capsule (Step 4) is sent verbatim to every research-lens agent,
  which issues live WebSearch/WebFetch calls — keep it to aggregate stats and
  role/team context, not raw prompt text or anything you wouldn't want in an
  outbound search query.

## Steps

Skill scripts live in this skill's base directory — the path given as
"Base directory for this skill:" when this skill loads; substitute it for
`{SKILL_DIR}` below.

### 1. Preflight

- Confirm the **Workflow tool** is available in this session (it drives the
  whole pipeline). If it is absent, tell the user the audit needs a Claude
  Code version/config with the Workflow tool enabled, and offer the fallback:
  run steps 2–3 anyway and do a single-context lite analysis of
  `_aggregate.json` plus a sample of session summaries (much shallower, no
  adversarial verification — label it as such).
- Count session transcripts (not project dirs):
  `find ~/.claude/projects -maxdepth 2 -name '*.jsonl' | wc -l`
  If under ~10, tell the user there isn't enough history yet and stop.
- Pick a working dir in your scratchpad, e.g. `<scratchpad>/usage-audit`.

### 2. Extract (deterministic, no agents)

```bash
python3 {SKILL_DIR}/scripts/extract_sessions.py <workdir>
```

Writes `<workdir>/sessions/*.json` (one compact summary per session, with the
user's actual prompts), `sessions/_aggregate.json` (including subagent
usage), and `<workdir>/batches.json`. Token usage is deduplicated per API
call (Claude Code writes one transcript record per content block, repeating
the same usage — naive per-record summing inflates ~3x). Stdout prints the
aggregate — note the **batch count** and the aggregate numbers for step 4.

### 3. Optional cost snapshot

```bash
python3 {SKILL_DIR}/scripts/cost_report.py <workdir>
```

API-rate-equivalent $ per model, main sessions and subagent transcripts
reported separately. The RATES table inside is dated (header says when) —
verify against current pricing before quoting, and always present these as
*API-rate equivalents*, not necessarily real spend (plan-included models
consume quota, not dollars).

### 4. Build the profile capsule and pick the tier

Compose a ~400–600 word profile string from: the aggregate stats (sessions,
date range, prompts, interruptions, compactions, models with turn counts and
token totals, top tools, top slash commands, subagent types), who the user is
(role/team/repo context — from memory or ask), and an inventory of their
existing automation (`ls ~/.claude/skills ~/.claude/commands` + the repo's
`.claude/skills` + plugins). The capsule is every agent's only picture of the
user — numbers you omit here are invisible to the whole workflow.

Ask the user (or default): tier `plan` unless they explicitly opted into `max`.

### 5. Launch the workflow

```
Workflow({
  scriptPath: "{SKILL_DIR}/scripts/audit-workflow.js",
  args: {
    scratch: "<workdir absolute path>",
    batchCount: <N from step 2>,
    profile: "<capsule from step 4>",
    tier: "<'plan' or 'max' — whichever was picked in step 4>"
  }
})
```

It runs in the background; you'll be notified on completion. If it fails
partway, fix and relaunch with `resumeFromRunId` — completed agents replay
from cache.

### 6. Verify load-bearing claims before reporting — do not skip

The synthesis writes `<workdir>/synthesis/full-report.md`. Before presenting,
hand-verify every HIGH-priority config/security claim with your own tool
calls:

- **Broken-symlink claims:** `find <dir> -type l ! -exec test -e {} \; -print`
  silently reports zero when `<dir>` is itself a symlink (and prints nothing
  without `-print`) — loop with `[ -e "$link" ]` per entry instead. (This
  exact false-negative occurred in the first run of this audit.)
- **Env/settings claims:** grep the actual file; check file permissions
  yourself before recommending rotation/chmod.
- **Cited features/flags:** confirm against official docs (code.claude.com)
  that a recommended command or feature actually exists.

Present unverified claims as "reported, not yet verified" — never as fact.

### 7. Deliver

- Copy `full-report.md` to a durable location (`~/Work/cc-usage-audit/<date>/`
  or similar) — the scratchpad is ephemeral. Apply the privacy rules above to
  `sessions/` and `evidence.json`.
- Lead the summary with the 2–3 structural findings, not a list of 20 items.
- End with a single **next recommended action** (usually the top config fix
  or the highest-frequency skill candidate).
- Offer a rendered artifact only after restating the privacy note.

## Tuning

- Prompt truncation / count per session: `--prompt-chars`, `--max-prompts`
  flags on the extractor (bigger = deeper reads, costlier batches).
- Very large corpora (>400 sessions): raise `--batch-cap-kb` (default 120) or
  accept more batch agents — the workflow takes `batchCount` from you either way.
- The workflow's model routing lives in one `MODELS` map at the top of
  `audit-workflow.js`.
