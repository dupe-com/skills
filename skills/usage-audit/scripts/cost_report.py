#!/usr/bin/env python3
"""Print an API-rate-equivalent cost table from an extraction's _aggregate.json.

Usage: python3 cost_report.py <output_dir_from_extract_sessions>

Covers BOTH main-session and subagent-transcript usage (reported separately).
Usage is deduplicated per API call by the extractor.

Rates below are $/MTok as of 2026-07 (cache write = 1.25x input for the
5-minute ephemeral TTL Claude Code uses; cache read = 0.1x input). Verify
against current pricing (the claude-api skill or platform.claude.com/docs/en/pricing)
before quoting numbers — and note these are API-rate EQUIVALENTS: on a
Team/Max plan, usage draws from weekly plan limits first (except Fable 5,
which is usage-credits-only after 2026-07-07).
"""
import json
import sys
from pathlib import Path

# (input, output, cache_read, cache_write_5m) $/MTok — matched by longest prefix,
# so date-suffixed ids like claude-haiku-4-5-20251001 resolve to their base rate.
RATES = {
    "claude-fable-5": (10.0, 50.0, 1.00, 12.50),
    "claude-mythos-5": (10.0, 50.0, 1.00, 12.50),
    "claude-opus-4-8": (5.0, 25.0, 0.50, 6.25),
    "claude-opus-4-7": (5.0, 25.0, 0.50, 6.25),
    "claude-opus-4-6": (5.0, 25.0, 0.50, 6.25),
    "claude-opus-4-5": (5.0, 25.0, 0.50, 6.25),
    "claude-sonnet-5": (3.0, 15.0, 0.30, 3.75),
    "claude-sonnet-4-6": (3.0, 15.0, 0.30, 3.75),
    "claude-sonnet-4-5": (3.0, 15.0, 0.30, 3.75),
    "claude-haiku-4-5": (1.0, 5.0, 0.10, 1.25),
}


def rate_for(model):
    key = max(
        (k for k in RATES if model == k or model.startswith(k + "-")),
        key=len, default=None,
    )
    return RATES.get(key)


def section(title, per_model_usage):
    print(f"\n== {title} ==")
    print(f"{'model':<28} {'input':>12} {'output':>12} {'cache_read':>14} {'cache_write':>13} {'$ cost':>10}")
    total = 0.0
    unknown = []
    for model, u in sorted(per_model_usage.items()):
        i = u.get("input_tokens", 0)
        o = u.get("output_tokens", 0)
        cr = u.get("cache_read_input_tokens", 0)
        cw = u.get("cache_creation_input_tokens", 0)
        r = rate_for(model)
        if r is None:
            if any((i, o, cr, cw)):
                unknown.append(model)
            continue
        cost = (i * r[0] + o * r[1] + cr * r[2] + cw * r[3]) / 1e6
        total += cost
        print(f"{model:<28} {i:>12,} {o:>12,} {cr:>14,} {cw:>13,} {cost:>10,.2f}")
    print(f"{'subtotal':<28} {'':>12} {'':>12} {'':>14} {'':>13} {total:>10,.2f}")
    if unknown:
        print(f"WARNING: no rate for {unknown} — add to RATES after checking current pricing.")
    return total


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    agg_path = Path(sys.argv[1]) / "sessions" / "_aggregate.json"
    if not agg_path.is_file():
        sys.exit(f"No aggregate at {agg_path} — run extract_sessions.py first.")
    agg = json.loads(agg_path.read_text())
    main_total = section("Main sessions", agg.get("per_model_usage", {}))
    sub_total = section(f"Subagent transcripts ({agg.get('n_subagent_transcripts', '?')} files)",
                        agg.get("subagent_per_model_usage", {}))
    print(f"\nTOTAL (API-rate equivalent, deduped per API call): ${main_total + sub_total:,.2f}")


if __name__ == "__main__":
    main()
