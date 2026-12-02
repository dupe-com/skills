export const meta = {
  name: 'cc-usage-audit',
  description: 'Analyze all local Claude Code sessions for workflow, prompting, model-routing, and automation opportunities',
  whenToUse: 'Invoked by the usage-audit skill after extract_sessions.py has produced session summaries and batches.json',
  phases: [
    { title: 'Analyze', detail: 'per-batch session deep reads + config/setup audit' },
    { title: 'Research', detail: '5 web-research lenses on Claude Code best practices' },
    { title: 'Dedup', detail: 'merge repeated-task candidates across batches' },
    { title: 'Verify', detail: 'adversarial verification of each automation candidate' },
    { title: 'Synthesize', detail: 'merge everything into ranked recommendations' },
  ],
}

// ---- args contract (all required unless noted) ----
// scratch:      absolute dir containing sessions/ and batches.json (extract_sessions.py output)
// batchCount:   number of batches in batches.json
// profile:      the user-profile capsule string (see SKILL.md template)
// tier:         'plan' (default; Opus/Sonnet — plan-limit funded) | 'max' (inherit session model;
//               on Fable 5 this bills usage credits — no longer plan-included after 2026-07-07)
let parsedArgs = args
if (typeof parsedArgs === 'string') {
  try {
    parsedArgs = JSON.parse(parsedArgs)
  } catch {
    throw new Error('usage-audit workflow args was a string but not valid JSON')
  }
}
const BATCH_COUNT = Number(parsedArgs && parsedArgs.batchCount)
if (!parsedArgs || !parsedArgs.scratch || !Number.isInteger(BATCH_COUNT) || BATCH_COUNT <= 0 || !parsedArgs.profile) {
  throw new Error('usage-audit workflow needs args: {scratch, batchCount, profile, tier?}')
}
const SCRATCH = parsedArgs.scratch
const SESS_DIR = SCRATCH + '/sessions'
const PROFILE = '\nUSER PROFILE (from deterministic pre-extraction of the local Claude Code transcripts):\n' + parsedArgs.profile + '\n'
const TIER = parsedArgs.tier === 'max' ? 'max' : 'plan'
// 'plan' pins every agent to a plan-included model; 'max' inherits the session model.
const MODELS = TIER === 'plan'
  ? { analyst: 'opus', config: 'opus', research: 'sonnet', dedup: 'opus', verify: 'sonnet', synth: 'opus' }
  : { analyst: null, config: null, research: null, dedup: null, verify: null, synth: null }

function opts(label, phase, schema, effort, model) {
  const o = { label, phase, schema, effort }
  if (model) o.model = model
  return o
}

const BATCH_SCHEMA = {
  type: 'object',
  required: ['prompting_strengths', 'prompting_weaknesses', 'friction', 'repeated_tasks', 'model_routing_observations', 'delegation_observations', 'team_share_candidates', 'notable'],
  properties: {
    prompting_strengths: { type: 'array', items: { type: 'string' } },
    prompting_weaknesses: {
      type: 'array',
      items: {
        type: 'object', required: ['pattern', 'example', 'suggestion'],
        properties: {
          pattern: { type: 'string' }, example: { type: 'string' },
          session: { type: 'string' }, suggestion: { type: 'string' },
          frequency: { type: 'string' },
        },
      },
    },
    friction: {
      type: 'array',
      items: {
        type: 'object', required: ['type', 'description', 'fix_idea'],
        properties: {
          type: { type: 'string' }, description: { type: 'string' },
          sessions: { type: 'array', items: { type: 'string' } }, fix_idea: { type: 'string' },
        },
      },
    },
    repeated_tasks: {
      type: 'array',
      items: {
        type: 'object', required: ['name', 'description', 'kind', 'occurrence_sessions', 'automation_idea'],
        properties: {
          name: { type: 'string' }, description: { type: 'string' },
          kind: { type: 'string', enum: ['skill', 'slash-command', 'subagent', 'hook', 'workflow', 'cron', 'mcp-tool', 'claude-md-note', 'memory'] },
          occurrence_sessions: { type: 'array', items: { type: 'string' } },
          automation_idea: { type: 'string' },
        },
      },
    },
    model_routing_observations: { type: 'array', items: { type: 'object', required: ['observation', 'suggestion'], properties: { observation: { type: 'string' }, suggestion: { type: 'string' } } } },
    delegation_observations: { type: 'array', items: { type: 'object', required: ['observation', 'suggestion'], properties: { observation: { type: 'string' }, suggestion: { type: 'string' } } } },
    team_share_candidates: { type: 'array', items: { type: 'object', required: ['finding', 'why_valuable'], properties: { finding: { type: 'string' }, why_valuable: { type: 'string' } } } },
    notable: { type: 'array', items: { type: 'string' } },
  },
}

const RESEARCH_SCHEMA = {
  type: 'object', required: ['findings', 'summary'],
  properties: {
    findings: {
      type: 'array',
      items: {
        type: 'object', required: ['tip', 'source', 'applies_because', 'priority'],
        properties: {
          tip: { type: 'string' }, source: { type: 'string' },
          applies_because: { type: 'string' },
          priority: { type: 'string', enum: ['high', 'medium', 'low'] },
        },
      },
    },
    summary: { type: 'string' },
  },
}

const CONFIG_SCHEMA = {
  type: 'object', required: ['inventory_summary', 'findings'],
  properties: {
    inventory_summary: { type: 'string' },
    findings: {
      type: 'array',
      items: {
        type: 'object', required: ['area', 'issue', 'recommendation', 'priority'],
        properties: {
          area: { type: 'string' }, issue: { type: 'string' },
          recommendation: { type: 'string' },
          priority: { type: 'string', enum: ['high', 'medium', 'low'] },
        },
      },
    },
  },
}

const DEDUP_SCHEMA = {
  type: 'object', required: ['candidates'],
  properties: {
    candidates: {
      type: 'array',
      items: {
        type: 'object', required: ['name', 'description', 'kind', 'session_count', 'sessions', 'automation_idea'],
        properties: {
          name: { type: 'string' }, description: { type: 'string' },
          kind: { type: 'string' }, session_count: { type: 'number' },
          sessions: { type: 'array', items: { type: 'string' } },
          automation_idea: { type: 'string' },
        },
      },
    },
  },
}

const VERIFY_SCHEMA = {
  type: 'object', required: ['verdict', 'evidence', 'real_session_count', 'worth_building', 'already_covered_by', 'refined_proposal'],
  properties: {
    verdict: { type: 'string', enum: ['confirmed', 'plausible', 'refuted'] },
    evidence: { type: 'string' },
    real_session_count: { type: 'number' },
    worth_building: { type: 'boolean' },
    already_covered_by: { type: 'string' },
    refined_proposal: { type: 'string' },
  },
}

const SYNTH_SCHEMA = {
  type: 'object', required: ['top_recommendations', 'report_path'],
  properties: {
    top_recommendations: {
      type: 'array',
      items: {
        type: 'object', required: ['title', 'category', 'impact', 'details'],
        properties: {
          title: { type: 'string' },
          category: { type: 'string', enum: ['prompting', 'context', 'models', 'delegation', 'automation', 'config', 'team-sharing'] },
          impact: { type: 'string', enum: ['high', 'medium', 'low'] },
          details: { type: 'string' },
        },
      },
    },
    report_path: { type: 'string' },
  },
}

const COMMON_BATCH_INSTRUCTIONS = `
${PROFILE}

YOUR TASK: You are one of ${BATCH_COUNT} analysts each deep-reading a disjoint batch of Claude Code session summaries. Read EVERY session JSON file assigned to you. Each file contains: session metadata (project, title, dates, models, permission modes), counts (prompts, interruptions, compactions), tool-usage counts, slash commands, token usage, and the user's actual prompts (field "prompts", truncated).

If you need more context on a specific session (e.g. what the assistant did right before a user interruption or correction), the RAW transcript is at ~/.claude/projects/<project>/<session_id>.jsonl — sample it ONLY with targeted grep/jq (e.g. jq -r 'select(.type=="user")' | grep -B2 -A2 ...), never read whole raw files (some are >10MB).

Analyze for:
1. PROMPTING QUALITY — what does this user do well (be specific), and what patterns hurt them: under-specified asks that led to interruptions/corrections, missing acceptance criteria, burying multiple asks in one prompt, re-explaining context that a skill/memory/CLAUDE.md should carry, vague pronouns, secrets pasted into prompts, etc. Quote real examples with session file names — EXCEPT if a prompt contains what looks like a live secret (API key, token, connection string, password): never reproduce the secret value itself, even truncated; instead describe the pattern (e.g. "pasted a Stripe key") and cite the session file name.
2. FRICTION — interruptions (what triggered them), repeated /compact patterns (sessions run too long? tool-heavy work in main context?), /login or plugin-reload churn, permission friction, retry loops, abandoned sessions.
3. REPEATED TASKS — concrete task shapes appearing 2+ times in YOUR batch that could become a skill / slash-command / subagent / hook / scheduled cron / workflow. Be precise about the trigger and the repeated steps. Check the existing skills/commands listed in the profile — only propose NEW automations or upgrades to existing ones.
4. MODEL ROUTING — sessions where the model choice looks wrong for the task (top-tier models for trivial config edits; small models for deep architecture or prod debugging), signs of effort misrouting, mid-session model/effort switches (each one invalidates the prompt cache).
5. DELEGATION — sessions where the main context did tool-heavy grinding (100s of Bash/DB calls) instead of delegating to subagents; unused specialist agents.
6. TEAM SHARE — findings/workflows in these sessions that the user's teammates would benefit from (a debugging technique, a skill worth publishing, a config pattern).
7. NOTABLE — anything else striking: usage rhythms, session-length pathologies, tool anti-patterns, things the user should keep doing.

Quality bar: cite session file names for every claim. Prefer 5 precise findings over 20 vague ones. Do NOT pad. Your final output must be ONLY the structured object.
`

// ---- Phase 1+2: batch analyses + config audit + research, all concurrent ----
log(`Tier=${TIER}. Launching ${BATCH_COUNT} batch analysts, 1 config auditor, 5 researchers`)

phase('Research')

const RESEARCH_LENSES = [
  {
    key: 'anthropic-official',
    prompt: `Research OFFICIAL Anthropic guidance on using Claude Code well. Load WebSearch and WebFetch via ToolSearch ("select:WebSearch,WebFetch") first. Read: the Claude Code docs (code.claude.com/docs) on best practices, memory/CLAUDE.md, skills, subagents, hooks, headless mode "claude -p", plan mode, /goal, /btw; and Anthropic engineering blog posts ("Claude Code best practices", "writing effective tools/skills", "how Anthropic teams use Claude Code"). Extract concrete, actionable tips RELEVANT to this user profile and score each by how much it would change this user's workflow.`,
  },
  {
    key: 'community-workflows',
    prompt: `Research COMMUNITY power-user workflows for Claude Code (current state). Load WebSearch and WebFetch via ToolSearch ("select:WebSearch,WebFetch") first. Look at recent HN threads, engineering blogs, X/Twitter threads, GitHub repos (awesome-claude-code etc.) about: parallel sessions + git worktrees, custom slash-commands/skills people find highest-leverage, hooks recipes (auto-format, lint-on-stop, notification), verification loops, TDD with agents, long-session vs fresh-session discipline. Extract tips relevant to the profile.`,
  },
  {
    key: 'model-effort-routing',
    prompt: `Research guidance on MODEL AND EFFORT ROUTING for Claude Code / Claude models: which model tiers for which task types, effort parameter tradeoffs, subagent model overrides, cost/latency vs quality, prompt-caching implications of session habits (the cache is keyed per model+effort), plan-mode-on-big-model + execute-on-cheaper patterns, and current plan-inclusion rules (which models draw from plan limits vs bill usage credits). Load WebSearch/WebFetch via ToolSearch first. Use the model mix and token totals in the profile as the baseline to critique. Extract concrete routing rules this user should adopt.`,
  },
  {
    key: 'context-management',
    prompt: `Research CONTEXT MANAGEMENT best practices for Claude Code: /compact vs /clear vs fresh sessions, context-rot research, CLAUDE.md size discipline, memory features, handoff patterns between sessions, subagent isolation to protect the main context, auto-compaction behavior and compaction-steering instructions. Load WebSearch/WebFetch via ToolSearch first. Use the compaction/interruption counts in the profile as the datapoints to diagnose. Extract what this user should change.`,
  },
  {
    key: 'team-sharing',
    prompt: `Research how TEAMS share and standardize Claude Code setups: checked-in .claude/ directories (skills, commands, agents, hooks) in monorepos, plugin marketplaces, internal enablement patterns, how teams at AI-forward companies spread agent workflows, measuring AI-coding productivity. Load WebSearch/WebFetch via ToolSearch first. Extract concrete sharing mechanisms and what makes shared skills actually get adopted, tailored to the team context in the profile.`,
  },
]

const researchP = parallel(RESEARCH_LENSES.map((lens) => () =>
  agent(`${PROFILE}\n\n${lens.prompt}\n\nReturn 6-12 findings, each with a real source URL, why it applies to THIS user, and priority. No generic filler ("write clear prompts") — every tip must be something this user is NOT already doing or is doing wrong.`,
    opts(`research:${lens.key}`, 'Research', RESEARCH_SCHEMA, 'high', MODELS.research))
))

phase('Analyze')

const configP = agent(`${PROFILE}

YOUR TASK: Audit this user's Claude Code CONFIGURATION against their actual usage. Inspect (read-only):
- ~/.claude/settings.json and ~/.claude/settings.local.json (permissions allowlist, hooks, statusline, model defaults, env — including CLAUDE_SUBAGENT_MODEL, which silently reroutes ALL subagents)
- ~/.claude/CLAUDE.md (global instructions) and the project CLAUDE.md files
- ~/.claude/commands/, ~/.claude/agents/, ~/.claude/skills/ (ls + spot-read; compare which exist vs which were actually used per the profile). IMPORTANT: if entries are symlinks, verify each one actually resolves — iterate with a shell loop using [ -e "$link" ] per entry; "find dir -type l ! -exec test -e {} ; -print" does NOT follow a top-level symlinked directory (and without -print it prints nothing at all), so it can report zero broken links when many are broken.
- ~/.claude/plugins/ (installed plugins + marketplaces)
- the current repo's .claude/ (project-level settings, skills, commands — what is checked in for the team vs personal)
- statusline script and hooks: are there ANY hooks configured (PreToolUse/PostToolUse/Stop)?
- any plaintext secrets in settings files (tokens in MCP server headers etc.) + file permissions (644 vs 600) — if you find one, describe the pattern and cite the file/line; never reproduce the secret value itself, even truncated

Evaluate: (1) permission allowlist gaps vs the Bash-call volume in the profile; (2) dead weight — skills/agents/commands never used (candidates to prune or make discoverable); (3) missing hooks that would remove friction (auto-format on edit, guard rules currently enforced only as prose); (4) CLAUDE.md quality — size, staleness, contradictions with observed behavior AND with settings (env vars vs written routing rules); (5) memory/auto-loaded payload size vs load caps; (6) model/effort defaults vs the routing rules in their CLAUDE.md. Cite file paths. Findings must be specific and actionable.`,
  opts('config-audit', 'Analyze', CONFIG_SCHEMA, 'high', MODELS.config))
  .catch(() => null) // a config-audit failure must not kill the run (only parallel() maps errors to null)

const batchIndices = Array.from({ length: BATCH_COUNT }, (_, i) => i)
const batchResults = await parallel(batchIndices.map((i) => () =>
  agent(`${COMMON_BATCH_INSTRUCTIONS}

YOUR BATCH: index ${i}. Read the JSON array at ${SCRATCH}/batches.json; element ${i} is the list of absolute paths of YOUR session files (in ${SESS_DIR}). Read every one of them fully before concluding anything.`,
    opts(`batch:${i}`, 'Analyze', BATCH_SCHEMA, 'high', MODELS.analyst))
))

const goodBatches = batchResults.filter(Boolean)
log(`Batch analyses done: ${goodBatches.length}/${BATCH_COUNT} succeeded`)

// ---- Phase 3: dedup repeated tasks across ALL batches (needs cross-batch view) ----
phase('Dedup')
const allTasks = goodBatches.flatMap((b) => b.repeated_tasks || [])
log(`Deduping ${allTasks.length} raw repeated-task candidates`)

const deduped = await agent(`${PROFILE}

Below are repeated-task/automation candidates independently proposed by ${goodBatches.length} analysts who each read a disjoint slice of the user's Claude Code sessions. Merge duplicates/overlaps into canonical candidates (union their sessions; keep the sharpest description and automation idea). Drop candidates that are clearly one-offs (1 session) UNLESS the task is high-stakes/recurring by nature (e.g. incident response). Also drop anything squarely covered by an existing skill from the profile list unless the proposal is a concrete UPGRADE. Rank by (session_count x time-saved-per-occurrence). Return at most 14 candidates.

RAW CANDIDATES:
${JSON.stringify(allTasks, null, 1)}`,
  opts('dedup-candidates', 'Dedup', DEDUP_SCHEMA, 'high', MODELS.dedup))
  .catch(() => null) // null degrades to zero candidates; the batch findings still reach synthesis

const candidates = (deduped && deduped.candidates) || []
log(`${candidates.length} canonical automation candidates -> adversarial verification`)

// ---- Phase 4: adversarially verify each candidate ----
phase('Verify')
const verified = await parallel(candidates.map((c) => () =>
  agent(`${PROFILE}

ADVERSARIAL VERIFICATION. A proposed automation candidate from analysis of the user's Claude Code sessions:

${JSON.stringify(c, null, 1)}

Your job is to try to REFUTE it. Check:
1. Evidence: grep the session summaries in ${SESS_DIR} (jq/grep over the "prompts" fields) to independently count how many DISTINCT sessions actually contain this task shape. The claimed sessions list may be inflated or misread.
2. Already covered: list ~/.claude/skills, ~/.claude/commands, and the current repo's .claude/skills, and check the profile's existing-skill list — is this already covered by an existing skill/command/MCP tool? Name it if so.
3. Worth it: would a skill/command/hook actually save meaningful time vs just prompting? Consider setup+maintenance cost. Default skeptical: if evidence is <2 real sessions and the task isn't intrinsically recurring, mark worth_building=false.
If it survives, sharpen it: refined_proposal = exact automation (kind, name, trigger, inputs, steps, where it should live: personal ~/.claude vs checked-in repo .claude for the team). If it does NOT survive (refuted or already covered), set refined_proposal to an empty string; set already_covered_by to the covering skill's name or an empty string.`,
    opts(`verify:${(c.name || 'candidate').slice(0, 30)}`, 'Verify', VERIFY_SCHEMA, 'medium', MODELS.verify))
    .then((v) => (v ? { ...c, verification: v } : null))
))

const survivingCandidates = verified.filter(Boolean)
const research = (await researchP).filter(Boolean)
const config = await configP
log(`Verification done (${survivingCandidates.filter((c) => c.verification.worth_building).length} candidates worth building). Research lenses: ${research.length}/5. Synthesizing.`)

// ---- Phase 5: synthesis ----
phase('Synthesize')
const synthesis = await agent(`${PROFILE}

You are the SYNTHESIS agent for a comprehensive audit of this user's Claude Code usage. Below is all structured evidence: ${goodBatches.length} independent batch analyses of all sessions, a configuration audit, ${research.length} web-research lenses (with sources), and adversarially-verified automation candidates.

Produce:
1. Write a COMPLETE, detailed markdown report to ${SCRATCH}/synthesis/full-report.md covering: (a) usage profile snapshot (numbers from the profile above); (b) what the user does well (keep doing); (c) prompting improvements with real examples; (d) friction & context-management findings — give the single most-skewed behavioral signal its own section; (e) model & effort routing recommendations (include plan-limit vs usage-credit funding implications); (f) delegation gap analysis; (g) automation candidates table — ONLY verified worth_building=true ones first, then "considered and rejected" with reasons; (h) config fixes; (i) external best-practice tips actually worth adopting (cite source URLs); (j) team-sharing opportunities — what to package/publish for teammates and via what mechanism. Use concrete session citations everywhere. Be selective: prefer the 20 highest-leverage items over exhaustive lists. Where analysts disagreed, resolve with the evidence.
2. Also write ${SCRATCH}/synthesis/evidence.json — the merged raw inputs (so nothing is lost).
3. Return via structured output: the ranked top recommendations (max 15, each with category = one of prompting|context|models|delegation|automation|config|team-sharing, impact, and a 2-4 sentence details field with the WHY), plus report_path.

EVIDENCE:
=== BATCH ANALYSES ===
${JSON.stringify(goodBatches, null, 1)}
=== CONFIG AUDIT ===
${JSON.stringify(config, null, 1)}
=== VERIFIED AUTOMATION CANDIDATES ===
${JSON.stringify(survivingCandidates, null, 1)}
=== WEB RESEARCH ===
${JSON.stringify(research, null, 1)}`,
  opts('synthesis', 'Synthesize', SYNTH_SCHEMA, 'xhigh', MODELS.synth))

return {
  synthesis,
  survivingCandidates: survivingCandidates.map((c) => ({
    name: c.name, kind: c.kind,
    verdict: c.verification.verdict, worth_building: c.verification.worth_building,
    real_session_count: c.verification.real_session_count,
    already_covered_by: c.verification.already_covered_by,
    refined_proposal: c.verification.refined_proposal,
  })),
  config,
  researchSummaries: research.map((r) => r.summary),
  batchNotable: goodBatches.flatMap((b) => b.notable || []),
}
