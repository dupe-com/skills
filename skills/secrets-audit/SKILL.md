---
name: secrets-audit
description: Find and redact API keys, tokens, and passwords accidentally pasted into your local Claude Code session transcripts. Use when someone asks "did I ever paste secrets/API keys into Claude", "scrub my sessions", "redact keys from my transcripts", "clean secrets out of ~/.claude", or after /usage-audit flags pasted secrets. Scans ~/.claude/projects (main + subagent transcripts), replaces each hit with a prefix_****REDACTED value that keeps transcripts valid JSONL, and produces a rotation checklist.
compatibility: Python 3.9+. Local filesystem only — nothing leaves the machine.
metadata:
  author: dupe.com
  version: "1.0"
---

# Secrets Audit — scrub pasted keys from session transcripts

Everything you paste into a Claude Code prompt is stored forever in plaintext at `~/.claude/projects/**/*.jsonl` — including API keys. This skill finds them, redacts them in place (`ntn_5_****REDACTED`-style, first 5 chars kept so the provider stays identifiable), and tells you what to rotate.

**Two truths to state up front to the user:**
1. **Redaction ≠ rotation.** The secret already left the machine when it was sent in a prompt. Scrubbing prevents future local re-exposure (greps, audits, shared reports) — the keys still must be rotated.
2. Backups (Time Machine, dotfile syncs) may retain pre-scrub copies.

## Step 1 — Dry run

```bash
python3 {SKILL_DIR}/scripts/scrub_secrets.py --self-test   # pattern regression check
python3 {SKILL_DIR}/scripts/scrub_secrets.py
```

Add `--root <dir>` for any extra directories holding transcript-derived text (e.g. `/usage-audit` extraction output, report directories). The tool prints **masked samples only** — never echo a full secret value into the conversation, even if the user asks what was found; identify keys by provider + first characters + length.

## Step 2 — Review the dry run with the user

- Per-provider hit counts with masked samples — sanity-check for false positives (the `env_assign` generic pattern is the one to eyeball; code references like `process.env.X` are already filtered).
- If a pattern looks wrong for their data, adjust `PATTERNS`/`SKIP_VALUES` in the script copy before applying.

## Step 3 — Apply

```bash
python3 {SKILL_DIR}/scripts/scrub_secrets.py --apply   # plus the same --root flags
```

Files modified in the last 10 minutes are **skipped automatically** — they belong to live sessions (including the current one) and editing them mid-write risks corruption. The report lists them; the user re-runs after closing those sessions.

## Step 4 — Verify

1. Re-run the dry run → expect `files with hits: 0` (except skipped-live).
2. JSON-validity spot check — parse every line of a random sample of scrubbed transcripts and confirm zero parse errors, e.g.:

```python
import json, random
from pathlib import Path
# rglob: transcripts nest deeper than one level (subagents/, workflows/)
files = list((Path.home() / ".claude/projects").rglob("*.jsonl"))
bad = 0
for f in random.sample(files, min(50, len(files))):
    for line in f.read_text(errors="replace").splitlines():
        if line.strip():
            try:
                json.loads(line)
            except Exception:
                bad += 1
print(f"bad lines: {bad}")  # zero is the bar
```

## Step 5 — Rotation checklist

End with the providers found, ordered by hit count, and where each key is configured for this repo (encrypted `.env` via `bun run env new`/`promote`, prod via `bun run set-prod-env`, workers via `wrangler secret put`). Offer to walk the rotation. Never mark the audit complete on redaction alone — rotation is the fix.

## Prevention (mention when relevant)

- Reference secrets by env-var name (`$TINYBIRD_TOKEN`), never by value, when prompting.
- `op read`/`op run` (1Password CLI) or `dotenvx get` pipe values into commands without them transiting the conversation.
- The biggest sources in practice: pasting connection strings, `curl -H "Authorization: Bearer …"` reproductions, and `.env` file contents shared for debugging.
