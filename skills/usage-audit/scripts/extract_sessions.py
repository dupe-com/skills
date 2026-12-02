#!/usr/bin/env python3
"""Extract compact per-session summaries from local Claude Code transcripts.

Reads every top-level session transcript under <claude-config>/projects/*/<uuid>.jsonl
(CLAUDE_CONFIG_DIR respected, default ~/.claude) and writes, into the output dir:

  sessions/<project>__<session>.json   one compact summary per session
  sessions/_aggregate.json             corpus-wide aggregate + session index
                                       (incl. subagent_per_model_usage from
                                       subagent transcripts, usage only)
  batches.json                         session summaries bin-packed into
                                       batches for workflow agents

Token usage is deduplicated per API call: Claude Code writes one JSONL record
per content block of the same API response, each repeating the identical
message.id and usage object — summing per record inflates usage ~3x. Usage,
model counts, and assistant-turn counts here count each message.id once.

Prints a compact aggregate summary to stdout for building the profile capsule.

Usage: python3 extract_sessions.py <output_dir>
         [--prompt-chars N] [--max-prompts N] [--batch-cap-kb N]
"""
import argparse
import json
import os
import re
import shutil
from collections import Counter
from pathlib import Path

PROJECTS = Path(os.environ.get("CLAUDE_CONFIG_DIR", str(Path.home() / ".claude"))) / "projects"


def is_real_prompt(text):
    if not text or not text.strip():
        return False
    t = text.strip()
    for prefix in ("<local-command", "<command-", "Caveat:", "<system-reminder>", "<task-notification>"):
        if t.startswith(prefix):
            return False
    return True


def classify_prompt(text):
    # re.search, not re.match: skill/plugin invocations put <command-message>
    # BEFORE <command-name>, and anchoring at position 0 drops them entirely.
    m = re.search(r"<command-name>(/[\w:-]+)</command-name>", text)
    if m:
        return ("slash", m.group(1))
    return ("prompt", None)


def iter_records(path):
    with open(path, "r", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(rec, dict):
                yield rec


def usage_of(msg):
    u = msg.get("usage")
    return u if isinstance(u, dict) else {}


USAGE_KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def extract_session(path, prompt_trunc, max_prompts):
    proj = path.parent.name
    sid = path.stem
    models, tools, subagent_types, slash_cmds = Counter(), Counter(), Counter(), Counter()
    usage = Counter()
    per_model_usage = {}
    seen_msg_ids = set()
    prompts = []
    n_user_real = n_assistant = n_tool_results = 0
    interruptions = compactions = sidechain_msgs = 0
    first_ts = last_ts = None
    versions, branches, cwds, perm_modes = set(), set(), set(), set()
    title = None
    pr_links = []

    for rec in iter_records(path):
        rt = rec.get("type")
        ts = rec.get("timestamp")
        if ts:
            first_ts = first_ts or ts
            last_ts = ts
        if rec.get("version"):
            versions.add(rec["version"])
        if rec.get("gitBranch"):
            branches.add(rec["gitBranch"])
        if rec.get("cwd"):
            cwds.add(rec["cwd"])
        if rt == "permission-mode":
            perm_modes.add(rec.get("permissionMode", "?"))
        elif rt == "ai-title":
            title = rec.get("title") or title
        elif rt == "pr-link":
            url = rec.get("url") or rec.get("prUrl")
            if url:
                pr_links.append(url)
        elif rt == "summary":
            compactions += 1
        elif rt == "user":
            if rec.get("isSidechain"):
                sidechain_msgs += 1
                continue
            msg = rec.get("message")
            msg = msg if isinstance(msg, dict) else {}
            content = msg.get("content")
            texts = []
            if isinstance(content, str):
                texts = [content]
            elif isinstance(content, list):
                for item in content:
                    if isinstance(item, dict):
                        if item.get("type") == "text":
                            texts.append(item.get("text", ""))
                        elif item.get("type") == "tool_result":
                            n_tool_results += 1
            full = "\n".join(texts)
            if "[Request interrupted by user" in full:
                interruptions += 1
            if rec.get("isMeta"):
                continue
            if rec.get("isCompactSummary"):
                compactions += 1
                continue
            kind, slash = classify_prompt(full) if full else (None, None)
            if kind == "slash":
                slash_cmds[slash] += 1
                n_user_real += 1
                if len(prompts) < max_prompts:
                    args_m = re.search(r"<command-args>(.*?)</command-args>", full, re.S)
                    args = (args_m.group(1).strip() if args_m else "")[:300]
                    prompts.append({"t": ts, "kind": "slash", "text": f"{slash} {args}".strip()})
            elif is_real_prompt(full):
                n_user_real += 1
                if len(prompts) < max_prompts:
                    truncated = full[:prompt_trunc] + ("…[truncated]" if len(full) > prompt_trunc else "")
                    prompts.append({"t": ts, "kind": "prompt", "text": truncated})
        elif rt == "assistant":
            if rec.get("isSidechain"):
                sidechain_msgs += 1
                continue
            msg = rec.get("message")
            msg = msg if isinstance(msg, dict) else {}
            model = msg.get("model")
            # tool_use blocks are spread across the duplicate records of one
            # API response — count them on every record.
            content = msg.get("content")
            if isinstance(content, list):
                for item in content:
                    if isinstance(item, dict) and item.get("type") == "tool_use":
                        name = item.get("name", "?")
                        tools[name] += 1
                        if name in ("Task", "Agent"):
                            st = (item.get("input") or {}).get("subagent_type") or "general-purpose"
                            subagent_types[st] += 1
            # usage / model / turn counts: once per API call (message.id).
            mid = msg.get("id")
            if mid is not None and mid in seen_msg_ids:
                continue
            seen_msg_ids.add(mid)
            n_assistant += 1
            if model:
                models[model] += 1
            u = usage_of(msg)
            mu = per_model_usage.setdefault(model or "?", Counter())
            for k in USAGE_KEYS:
                v = u.get(k) or 0
                usage[k] += v
                mu[k] += v

    if n_user_real == 0 and n_assistant == 0:
        return None
    return {
        "session_id": sid,
        "project": proj,
        "title": title,
        "file_size_mb": round(path.stat().st_size / 1024 / 1024, 2),
        "first_ts": first_ts,
        "last_ts": last_ts,
        "versions": sorted(versions),
        "branches": sorted(branches)[:5],
        "cwd": sorted(cwds)[:2],
        "permission_modes": sorted(perm_modes),
        "n_user_prompts": n_user_real,
        "n_assistant_msgs": n_assistant,
        "n_tool_results": n_tool_results,
        "interruptions": interruptions,
        "compactions": compactions,
        "sidechain_msgs": sidechain_msgs,
        "models": dict(models.most_common()),
        "tools": dict(tools.most_common()),
        "subagent_types": dict(subagent_types.most_common()),
        "slash_commands": dict(slash_cmds.most_common()),
        "usage": dict(usage),
        "per_model_usage": {k: dict(v) for k, v in per_model_usage.items()},
        "pr_links": pr_links[:10],
        "prompts": prompts,
    }


def collect_subagent_usage():
    """Deduplicated per-model usage from subagent transcripts (usage only —
    subagent prompts/tools are not analyzed, but their spend counts)."""
    pmu = {}
    n_files = 0
    for f in PROJECTS.glob("*/*/subagents/**/*.jsonl"):
        if f.name == "journal.jsonl":
            continue
        n_files += 1
        seen = set()
        for rec in iter_records(f):
            if rec.get("type") != "assistant":
                continue
            msg = rec.get("message")
            msg = msg if isinstance(msg, dict) else {}
            mid = msg.get("id")
            if mid is not None and mid in seen:
                continue
            seen.add(mid)
            u = usage_of(msg)
            if not u:
                continue
            c = pmu.setdefault(msg.get("model") or "?", Counter())
            for k in USAGE_KEYS:
                c[k] += u.get(k) or 0
    return {k: dict(v) for k, v in pmu.items()}, n_files


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("output_dir")
    ap.add_argument("--prompt-chars", type=int, default=2000)
    ap.add_argument("--max-prompts", type=int, default=80)
    ap.add_argument("--batch-cap-kb", type=int, default=120)
    args = ap.parse_args()

    out_root = Path(args.output_dir)
    out_dir = out_root / "sessions"
    if out_dir.exists():
        if not (out_dir / "_aggregate.json").exists():
            raise SystemExit(
                f"{out_dir} already exists but doesn't look like a prior extractor "
                "output (no _aggregate.json) — refusing to delete it. Pass a fresh "
                "or empty workdir."
            )
        shutil.rmtree(out_dir)  # stale summaries from a prior run must not leak into batches
    out_dir.mkdir(parents=True)

    # Top-level session files only: <projects>/<proj>/<uuid>.jsonl.
    # Subagent transcripts live deeper and are aggregated separately below.
    files = sorted(PROJECTS.glob("*/*.jsonl"))
    if not files:
        raise SystemExit(f"No transcripts found under {PROJECTS} — "
                         "is CLAUDE_CONFIG_DIR set correctly, and has Claude Code been used on this machine?")
    sessions = []
    written_paths = []
    for f in files:
        if "/memory/" in str(f):
            continue
        s = extract_session(f, args.prompt_chars, args.max_prompts)
        if s is None:
            continue
        sessions.append(s)
        p = out_dir / f"{s['project']}__{s['session_id']}.json"
        with open(p, "w") as fh:
            json.dump(s, fh, indent=1)
        written_paths.append(p)

    agg = {
        "n_sessions": len(sessions),
        "date_range": [
            min((s["first_ts"] for s in sessions if s["first_ts"]), default=None),
            max((s["last_ts"] for s in sessions if s["last_ts"]), default=None),
        ],
        "total_user_prompts": sum(s["n_user_prompts"] for s in sessions),
        "total_assistant_msgs": sum(s["n_assistant_msgs"] for s in sessions),
        "total_interruptions": sum(s["interruptions"] for s in sessions),
        "total_compactions": sum(s["compactions"] for s in sessions),
    }
    for key in ("models", "tools", "subagent_types", "slash_commands"):
        c = Counter()
        for s in sessions:
            c.update(s[key])
        agg[key] = dict(c.most_common())
    uc, pmu = Counter(), {}
    for s in sessions:
        uc.update(s["usage"])
        for m, mu in s["per_model_usage"].items():
            pmu.setdefault(m, Counter()).update(mu)
    agg["usage"] = dict(uc)
    agg["per_model_usage"] = {k: dict(v) for k, v in pmu.items()}
    agg["subagent_per_model_usage"], n_sub_files = collect_subagent_usage()
    agg["n_subagent_transcripts"] = n_sub_files
    agg["sessions_index"] = [
        {"file": f"{s['project']}__{s['session_id']}.json", "title": s["title"],
         "project": s["project"], "first_ts": s["first_ts"],
         "n_user_prompts": s["n_user_prompts"], "size_mb": s["file_size_mb"],
         "models": list(s["models"].keys())}
        for s in sorted(sessions, key=lambda x: x["first_ts"] or "")
    ]
    with open(out_dir / "_aggregate.json", "w") as fh:
        json.dump(agg, fh, indent=1)

    # Bin-pack the summaries written THIS run into batches for the analysts.
    cap = args.batch_cap_kb * 1024
    batches = []
    for p in sorted(written_paths, key=lambda p: p.name):
        size = p.stat().st_size
        for b in batches:
            if b["size"] + size <= cap:
                b["files"].append(str(p.resolve()))
                b["size"] += size
                break
        else:
            batches.append({"files": [str(p.resolve())], "size": size})
    with open(out_root / "batches.json", "w") as fh:
        json.dump([b["files"] for b in batches], fh, indent=1)

    print(f"Wrote {len(sessions)} session summaries to {out_dir}")
    print(f"Wrote {len(batches)} batches to {out_root / 'batches.json'} "
          f"(sizes KB: {[round(b['size'] / 1024) for b in batches]})")
    print(f"Subagent transcripts aggregated (usage only): {n_sub_files}")
    print("\n=== AGGREGATE (for the profile capsule; usage deduped per API call) ===")
    compact = {k: agg[k] for k in ("n_sessions", "date_range", "total_user_prompts",
                                   "total_assistant_msgs", "total_interruptions",
                                   "total_compactions", "models", "subagent_types")}
    compact["slash_commands_top"] = dict(Counter(agg["slash_commands"]).most_common(15))
    compact["tools_top"] = dict(Counter(agg["tools"]).most_common(25))
    compact["per_model_usage"] = agg["per_model_usage"]
    compact["subagent_per_model_usage"] = agg["subagent_per_model_usage"]
    print(json.dumps(compact, indent=1))


if __name__ == "__main__":
    main()
