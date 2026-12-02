# orchestrator

Cross-harness multi-workstream Orchestrator skill powered by [`dupe-com/x-harness`](https://github.com/dupe-com/x-harness). Oversees multiple workstream Coordinators using a deterministic zero-token CLI gate (`x-harness orch check`), transactional rate limits (`orch_record`), and concise <=40-line rollups (`orch_digest`).

## Use when

- Overseeing several active workstream coordinators simultaneously
- Running scheduled zero-token checks (`x-harness orch check --json`) that only wake an LLM on actionable exceptions (30m unalerted asks, 60m stuck lanes, queued work, dead coordinators)
- Enforcing hard transactional caps (<=3 active lanes/workstream, <=10 new lanes/day, <=1 restart/workstream/day)
- Generating crisp <=40-line cross-workstream digests (`orch_digest`)

## Setup

Installed automatically by `x-harness init`, or individually via `skills.sh`:

```bash
npx skills add dupe-com/skills/orchestrator
```
