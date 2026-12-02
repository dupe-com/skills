---
name: rightsize
description: Check whether our Blacksmith CI runners (the cloud machines GitHub Actions jobs run on) are the right size, then resize only the jobs the user picks and open one PR. Use when the user types /rightsize, or asks to right-size, resize, downsize or upsize CI runners, which CI jobs sit on too big or too small a machine, or how to cut Blacksmith spend. Recommends first and stops; edits workflows only for rows the user explicitly selects.
argument-hint: "[OWNER/REPO] | apply <row numbers or job names>"
disable-model-invocation: true
metadata:
  author: dupe.com
  version: "1.0"
---

# Rightsize

Every CI job in `.github/workflows` names the machine it runs on in its `runs-on:` line — for
example `blacksmith-4vcpu-ubuntu-2404`, a Blacksmith cloud machine with 4 CPU cores. Bigger
machines cost more per minute. A job that barely uses its cores is wasting money; a job pinned at
100% CPU may finish sooner on a bigger one. This skill asks Blacksmith which jobs look mis-sized,
shows the evidence, and — only for the rows the user approves — changes those labels and opens
one PR.

Two phases, never collapsed into one turn:

1. **Recommend** — read-only. Ends by asking which rows to apply.
2. **Apply** — only once the user has named the rows.

Request: $ARGUMENTS

No request (or a literal `$ARGUMENTS`, in a host that doesn't fill it in) means "recommend for the
current repo". A request that names rows or jobs to change goes straight to Apply. Row numbers
(`apply 1 3`) only mean something against a Recommend table already in this conversation — a
fresh run may number rows differently — so without one, ask for workflow and job names.

`disable-model-invocation` keeps Claude Code from starting this skill on its own; Codex ignores
that key and may start it from the description. Either way, Recommend never edits anything.

## Setup

Check before anything else; stop and tell the user what's missing.

- `command -v blacksmith` — not installed → ask the user to install it themselves:
  `curl -fsSL https://get.blacksmith.sh | sh` (in Claude Code they can type it after `!` in the
  prompt). The script downloads one checksum-verified binary, into `~/.local/bin` when that
  folder exists. Don't install it for them.
- `blacksmith auth status` — not logged in → the user runs `blacksmith auth login`, which opens a
  browser. (Headless: `blacksmith auth login --api-token - --non-interactive --organization
  <org>`, token piped on stdin.) Every other command picks the org with `--org` or
  `BLACKSMITH_ORG`.
- The CLI updates itself on every run, so flags can change under you. The commands below match
  the CLI when this skill was written; if one errors, its `--help` has the current flags.
  `BLACKSMITH_DISABLE_AUTO_UPDATE=1` skips the update check.
- Apply also needs `gh auth status` to pass and `actionlint` installed (`brew install actionlint`).

## Recommend

1. **Repo**: the argument if given, else `gh repo view --json nameWithOwner -q .nameWithOwner`.
2. **Ask Blacksmith** (glance at `blacksmith jobs diagnose rightsize --help` first in case flags
   moved):

   ```bash
   blacksmith jobs diagnose rightsize --repo OWNER/REPO --since 7d --top 5 --format json
   ```

   `--top` caps each direction (down / up); `0` means no cap. Narrow with `--workflow "<name>"`,
   `--job-name`, `--runner-label`, `--min-confidence 0.5`, `--min-runs`. The default tiers are
   `auto,suggest,up`; `--tiers all` adds `keep`, `at_smallest`, `unknown_sku` and the rest.

   The output is `{window, installation, recommendations: [...]}`. Each recommendation has
   `workflow_name`, `job_name`, `current_label`, `target_label`, `verdict`
   (`scale_down_auto`, `scale_down_suggest`, `scale_up`, …), `tier`, `certainty` (0–1),
   `wall_growth_pct`, `estimated_monthly_delta_usd` (negative = savings), `sample_job_url`, and
   `evidence` — `run_count`, `cpu_avg_pct_p95`, `cpu_busy_frac_80_p95` (share of a run spent
   above 80% CPU), `mem_peak_pct_p95`, `busy_cores_p95`, `oom_run_count`, `total_billable_minutes`
   and `flags` (e.g. `saturating_all_cores`).

   Job names for reusable workflows read `<caller job> / <called job>` (`Fallback suite
   (Blacksmith) / suite`); matrix legs carry their values (`Deploy (cf-workers, …)`). For more
   evidence on one job, `blacksmith jobs aggregate --repo OWNER/REPO --workflow "<name>"
   --job-name "<job>" --since 14d` gives CPU, memory, out-of-memory and duration percentiles.
3. **Check each row against its own job** before presenting it — never against the whole file,
   which often holds several sizes (`unit-tests.yml` has 4-core `route`/`unit-tests` jobs next to
   the 8-core suite).
   - Find the file: `rg -l '^name: <workflow_name>$' .github/workflows`.
   - Find the job: the one whose `name:` matches `job_name` (or whose key does, when it has no
     `name:`). For `<caller> / <called>` names, the caller job is in this file and its `uses:`
     points at the file holding `<called>`. Matrix legs read `<job name> (<matrix values>)` —
     `Deploy (cf-workers, apps/cf-workers, true)` is the `name: Deploy` job in `cf-workers.yml` —
     so drop the bracketed values to find the job.
   - Read that job's label: its own `runs-on`, or for the Unit Tests suites the three places
     described in [Where labels live](#where-labels-live-in-this-repo).

   Then compare that one label:
   - **It is already `target_label`** → already applied. The 7-day window still holds runs from
     before the change, so Blacksmith keeps suggesting it; runs on the new size show up as a
     separate row under the new label. List these as "already done", not as choices.
   - **It is neither `current_label` nor `target_label`** → changed since; say so and leave it
     out.
   - **You can't pin the row to one job** → say so and leave it out rather than guess.
   - **It hits a special case** from [Where labels live](#where-labels-live-in-this-repo) → put it
     under "Needs care" with the reason.
4. **Present one numbered table** of the live rows, grouped by why you'd apply them:
   - **Savings** — `scale_down_*` verdicts.
   - **Speed** — `scale_up`. These cost more per minute; they are trials, not sure things.
   - **Reliability** — any row with `oom_run_count` above 0 or a memory flag.
   - **Needs care** — rows that hit a special case.

   Per row: workflow / job, current → target, certainty, runs, CPU and memory evidence, monthly
   delta, wall-time growth, and the `sample_job_url`. Call certainty below 0.5 low confidence.
5. **Be honest about the numbers.**
   - Never fill a gap. A metric the output lacks is "not reported".
   - More cores is not a promised speedup. Install, network and single-threaded steps don't get
     faster; only the parallel part does.
   - A bigger machine can cost *less* per run if it finishes sooner. As observed (not documented),
     Blacksmith's `billable_minutes` are core-minutes with each job rounded up to a whole minute —
     a 30-second job on 8 cores shows 8 — so cost is `billable_minutes` × the per-core price (catalog price ÷
     cores; $0.002 on x64). Say which way it goes when you can work it out.
   - `estimated_monthly_delta_usd` is the runner-price difference, not adjusted for the job
     finishing sooner or later. Say so.
   - When it has spare capacity Blacksmith may quietly run a job one size up for free, so a job's
     CPU figures can come from a bigger machine than its label. Low-run rows are low confidence.
   - Downsizing shrinks more than cores: memory and local disk drop too (see
     [Labels and prices](#labels-and-prices)). Check peak memory and disk-heavy steps (Docker
     builds, big artifacts) before calling a downsize safe.
6. **Stop.** Ask which row numbers to apply. Edit nothing.

## Apply

1. **The selection must be explicit** — row numbers, job names, or "all the savings rows".
   Anything ambiguous: ask.
2. **Evidence**: use the Recommend output already in this conversation; don't rerun diagnostics.
   A fresh session with no output to go on is the exception: run one read-only diagnose (or
   `jobs aggregate`) call covering just the selected jobs, and say in the PR that you did.
3. **Get off `main`.** In Claude Code, call `EnterWorktree` (the repo's `AGENTS.md` authorizes
   it). In Codex, create a feature branch or worktree per `AGENTS.md`. Never edit the main
   worktree.
4. **Baseline the linter** on the files you're about to touch:

   ```bash
   actionlint -shellcheck= -ignore 'label "blacksmith-[^"]+" is unknown' <files>
   ```

   Count the findings. Plain `actionlint` flags every Blacksmith label as unknown, and these
   workflows carry older findings; neither is yours. The count after editing must match.
5. **Edit only the selected labels**, following the rules below. Keep everything else in the
   label (OS version, any `-arm` suffix) and touch nothing else: triggers, permissions, job
   names, check names, timeouts, routing, comments. One exception: when the user overrides a
   row whose comment states its size (`# 8vcpu (more RAM) — …`), update that number too and add
   a line saying why it changed, so the comment doesn't go stale.
6. **Verify the diff.**
   - `git diff -U0` — every changed line is a runner-label change, or the comment update from
     step 5. Revert anything else.
   - The actionlint count matches the baseline.
   - `git diff --check` is clean.
   - Every new label is one already used in `.github/workflows` or listed in
     [Labels and prices](#labels-and-prices). Never invent one.
7. **Commit, push, open a normal (non-draft) PR** — the repo's default. Title:
   `ci: right-size N runners`. Write the body to a file with a quoted heredoc
   (`<< 'EOF'`, so backticks stay literal) and pass it with plain `gh pr create --body-file`;
   `gh-axi pr create` rejects `--body-file`.
8. **PR body**:
   - Open with a short plain-language paragraph: what changes, the expected cost effect, and
     anything a reviewer should watch.
   - Then only the sections that have rows: **Apply for savings**, **Apply for speed**,
     **Apply for reliability**, **Test before applying**, **Skipped** (every selected row you
     didn't change, and why).
   - Per row: `Workflow / job: N → M vCPU`, confidence, runs, CPU and memory evidence, monthly
     estimate, sample-metrics link.
   - The body must describe the final diff. After any follow-up commit, re-read it — #6058's body
     still said the unit-test cloud label was unchanged after a later commit changed it.
9. **Never merge.** Report the branch and PR URL.

## Speed trials: measure before keeping

An upsize is a bet until it's timed. One PR CI run is a single data point; compare medians.

- Baseline: the job's recent runs on the current size —
  `blacksmith jobs list --repo OWNER/REPO --workflow "<workflow name>" --job-name "<job>"
  --runner-label <current label> --conclusion success --since 7d --limit 50`. Each row has
  `duration_seconds` and `billable_minutes`. Without the Blacksmith CLI: `gh run list --workflow <file> --branch main --status success
  --limit 10 --json databaseId`, then for each run
  `gh api repos/OWNER/REPO/actions/runs/<id>/jobs --jq '.jobs[] | [.name, (.labels | join(",")), .started_at, .completed_at] | @tsv'`.
  Keep only jobs whose label is the Blacksmith size you're comparing — most Unit Tests runs on
  `main` go to the Mac Studio, and their times say nothing about Blacksmith.
- Trial: the same job on the PR branch. The only extra run you may start on your own is Unit
  Tests: `gh workflow run unit-tests.yml --ref <branch> -f target=cloud` (`cloud` makes it run
  on Blacksmith, not the Mac Studio). Any other dispatch needs the user's OK first — `e2e.yml`,
  for one, takes a target URL that can point at production. Never dispatch a deploy, publish,
  migration or cleanup.
- Post the medians and the per-run cost (billed minutes × per-core price, before vs after) as a
  PR comment, and let the user decide whether to keep the upsize.

## Where labels live in this repo

- **A plain label** (`runs-on: blacksmith-4vcpu-ubuntu-2404`) — most jobs. Change that one line.
- **Unit Tests (`unit-tests.yml`) — one label in three places that must always match.** The suite
  runs on the self-hosted Mac Studio when one is free and on Blacksmith otherwise. The Blacksmith
  label appears in: the `cloud=` line of the `route` step's script, the `||` default in the
  primary suite caller's `runs-on`, and the fallback suite caller's literal `runs-on`. All three
  are JSON strings (`'"blacksmith-…"'`) because `unit-tests-suite.yml` reads them with
  `fromJSON`. A row for either suite job changes all three together. Blacksmith's own tooling
  calls this "dynamic" and skips it; it isn't — it's one label written three times. Never touch
  the `studio=` array or the route logic. The `route` and `unit-tests` jobs have their own plain
  labels and are ordinary rows; never rename them (`unit-tests` is a required check).
- **Reusable workflows** (a job that is just `uses: ./.github/workflows/<file>.yml`) — Blacksmith
  files the row under the *caller's* workflow name, but the label usually lives in the called
  file: `e2e.yml`, `cloudflare-cache-purge.yml` and `seo-sitemap-smoke.yml` (called from
  `vercel-deploy.yml`), and `pr-review-autofix-run.yml` (called from two workflows). Follow the
  `uses:` into that file and change its literal `runs-on`. That resizes the job for every caller
  and every manual run of it — say so in the PR. Only `unit-tests-suite.yml` takes its label from
  the caller, and the Unit Tests rule above covers it.
- **Matrix jobs** (`e2e.yml` shards, `cf-workers.yml` apps) — all legs share one label, so a row
  for any leg resizes every leg. Say so in the table. Never add a matrix key to size legs apart.
- **A comment next to `runs-on` explaining the choice** — for example `deploy-storybook` in
  `vercel-deploy.yml`, on 8 cores because its build ran out of memory on 4. A downsize there
  would bring the crash back. Skip the row and quote the comment; change it only if the user
  overrides after reading it, and then update the comment as Apply step 5 says.
- **Self-hosted / `mac-studio` runners — never.** They run as a real user account, so agent-written
  workflows must stay off them. This skill only changes sizes *within* Blacksmith. It never moves
  a job between Blacksmith, GitHub-hosted and self-hosted runners.
- **The label in the file no longer matches what Blacksmith reported** (someone changed it since)
  — skip and report.

## Labels and prices

The live list — every label with its cores, memory, CPU type and price per minute — comes from
`blacksmith runners catalog --format table` (no login needed). Read it before suggesting a label;
it wins over this table.

What the catalog said when this skill was written, for the Linux runners this repo uses (memory
and price from the catalog, disk from Blacksmith's docs):

| Cores | x64 label | x64 memory / disk | x64 $/min | ARM (`…-arm`) memory / disk | ARM $/min |
|---|---|---|---|---|---|
| 2 | `blacksmith-2vcpu-ubuntu-2404` | 7.6 GB / 80 GB | $0.004 | 6 GB / 75 GB | $0.0025 |
| 4 | `blacksmith-4vcpu-ubuntu-2404` | 15.2 GB / 80 GB | $0.008 | 12 GB / 75 GB | $0.005 |
| 8 | `blacksmith-8vcpu-ubuntu-2404` | 30.4 GB / 160 GB | $0.016 | 24 GB / 160 GB | $0.010 |
| 16 | `blacksmith-16vcpu-ubuntu-2404` | 60.8 GB / 750 GB | $0.032 | 48 GB / 750 GB | $0.020 |
| 32 | `blacksmith-32vcpu-ubuntu-2404` | 121.6 GB / 1.5 TB | $0.064 | 96 GB / 1.5 TB | $0.040 |

`ubuntu-2204` versions of each label exist too; keep whichever OS version the job already uses.

- Price scales with cores: 10 minutes on 8 cores costs the same as 40 minutes on 2. ARM is
  cheaper per core, but switching CPU type is not a resize: Blacksmith keeps sticky disks
  (its persistent caches) per CPU type, so the job starts cold, and native dependencies can
  break. This skill never changes it.
- Windows and macOS Blacksmith runners exist but this repo doesn't use them; the catalog has
  their labels if that changes.
