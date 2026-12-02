#!/usr/bin/env python3
"""Find and redact API keys/secrets in local Claude Code session transcripts.

Scans ~/.claude/projects (plus any extra --root dirs) for known credential
shapes and replaces each with '<first-5-chars>_****REDACTED' so the provider
stays identifiable but the secret is gone. Line-oriented and JSON-safe: the
replacement charset never needs escaping, so JSONL transcripts stay valid
and sessions still resume.

Dry-run by default (prints masked samples only — never full values).
Use --apply to redact in place.

Files modified in the last --recent-minutes (default 10) are skipped and
reported: they belong to live sessions and editing them mid-write risks
corruption. Re-run after those sessions close.
"""
import argparse
import os
import re
import shutil
import time
from collections import Counter
from pathlib import Path

# (name, compiled regex, group index to redact — 0 = whole match)
PATTERNS = [
    ("anthropic", re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}"), 0),
    ("openai", re.compile(r"sk-(?:proj|svcacct)-[A-Za-z0-9_-]{20,}|sk-[A-Za-z0-9]{32,}"), 0),
    ("github", re.compile(r"(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{30,}"), 0),
    ("notion", re.compile(r"ntn_[A-Za-z0-9]{30,}"), 0),
    ("tinybird_jwt", re.compile(r"p\.eyJ[A-Za-z0-9._=-]{30,}"), 0),
    ("neon", re.compile(r"napi_[a-z0-9]{40,}"), 0),
    ("fly", re.compile(r"FlyV1\s+[A-Za-z0-9+/=_.,;-]{40,}|(?:fo1|fm1|fm2)_[A-Za-z0-9+/=_.,-]{20,}"), 0),
    ("posthog_personal", re.compile(r"phx_[A-Za-z0-9_-]{30,}"), 0),
    ("langfuse", re.compile(r"(?:sk|pk)-lf-[a-f0-9-]{30,}"), 0),
    ("slack", re.compile(r"xox[abposr]-[A-Za-z0-9-]{20,}"), 0),
    ("aws", re.compile(r"AKIA[0-9A-Z]{16}"), 0),
    ("stripe", re.compile(r"(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{20,}"), 0),
    ("nvidia", re.compile(r"nvapi-[A-Za-z0-9_-]{30,}"), 0),
    ("op_service", re.compile(r"ops_eyJ[A-Za-z0-9+/=_.-]{30,}"), 0),
    ("dotenvx_private", re.compile(r'(DOTENV_PRIVATE_KEY[A-Z_]*\s*[=:]\s*["\']?)([0-9a-f]{64})'), 2),
    ("zenrows", re.compile(r"([?&]apikey=)([a-f0-9]{32,})"), 2),
    ("pg_password", re.compile(r"(postgres(?:ql)?://[^:/\s\"']+:)([^@\s\"']{8,})(@)"), 2),
    ("bearer_token", re.compile(
        r"((?i:Bearer)\s+)"
        r"((?:[A-Za-z0-9_-]+\.){2}[A-Za-z0-9_-]{10,}"  # JWT shape
        r"|[a-fA-F0-9]{32,64}"                          # raw hex
        r"|[A-Za-z0-9+/=_-]{30,})"), 2),                # generic long token
    # generic: SOME_API_KEY=value / TOKEN: "value" — prefix optional so bare
    # names (API_KEY=, TOKEN=, SECRET=) match too
    ("env_assign", re.compile(
        r'\b((?:[A-Z][A-Z0-9_]*)?(?:API_KEY|APIKEY|TOKEN|SECRET|PASSWORD|PRIVATE_KEY)\s*[=:]\s*[\"\']?)'
        r'([A-Za-z0-9+/=_.-]{16,})'), 2),
]

# patterns whose values have no provider prefix worth keeping — redact fully
# (keeping 5 chars of a password just leaks password bytes)
FULL_REDACT = re.compile(r"PASSWORD|SECRET", re.I)


def wants_prefix(name: str, m: re.Match) -> bool:
    if name == "pg_password":
        return False
    if name == "env_assign" and FULL_REDACT.search(m.group(1)):
        return False
    return True

# values that are references/placeholders, not secrets.
# Placeholder words are deliberately narrow (anchored, lowercase-only, or long
# runs) so a real secret that merely contains e.g. "Example" isn't skipped.
SKIP_VALUES = re.compile(
    r"^\*+|REDACTED|\$\{|^\$[A-Z_]+$|<[^>]+>$"
    r"|^your[-_]|x{6,}|(?-i:example|placeholder|changeme|dummy)"
    r"|^process\.|^os\.environ|^import\.|^require\(|^getenv|^env\.|^config\.|^settings\."
    r"|^secrets\.|^ctx\.|^this\.|^self\.|^password$|^undefined$|^null$|^true$|^false$",
    re.I)


def redact(val: str, keep_prefix: bool = True) -> str:
    return (val[:5] + "_****REDACTED") if keep_prefix else "****REDACTED"


def scrub_line(line: str, stats: Counter, samples: dict):
    for name, rx, grp in PATTERNS:
        def sub(m):
            val = m.group(grp)
            if SKIP_VALUES.search(val) or "REDACTED" in m.group(0):
                return m.group(0)
            stats[name] += 1
            keep = wants_prefix(name, m)
            samples.setdefault(name, set())
            if len(samples[name]) < 8:
                shown = val[:8] + "…" if keep else "<hidden>"
                samples[name].add(f"{shown}({len(val)})")
            red = redact(val, keep)
            if grp == 0:
                return red
            parts = list(m.groups())
            parts[grp - 1] = red
            return "".join(p for p in parts if p is not None)
        line = rx.sub(sub, line)
    return line


def process(path: Path, apply: bool, stats: Counter, samples: dict,
            touched: list, failed: list):
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        failed.append((str(path), f"read: {e}"))
        return
    before = dict(stats)
    out_lines = [scrub_line(l, stats, samples) for l in text.splitlines(keepends=True)]
    if dict(stats) != before:
        touched.append(str(path))
        if apply:
            tmp = path.with_suffix(path.suffix + ".scrubtmp")
            try:
                tmp.write_text("".join(out_lines), encoding="utf-8")
                shutil.copystat(path, tmp)  # keep original mode/permissions
                os.replace(tmp, path)
            except Exception as e:
                failed.append((str(path), f"write: {e}"))
                tmp.unlink(missing_ok=True)


def self_test() -> int:
    """Regression check: planted fake keys must be caught; placeholders must not.

    Fixture values are built by concatenation so no key-shaped literal ever
    sits in this file (repo secret scanners would flag it).
    """
    import json
    planted = {  # pattern name -> fake secret
        "anthropic": "sk-ant-" + "a1B2" * 10,
        "openai": "sk-proj-" + "Zx9y" * 8,
        "github": "ghp" + "_" + "A" * 36,
        "notion": "ntn" + "_" + "5" * 40,
        "tinybird_jwt": "p.eyJ" + "u.-_" * 12,
        "neon": "napi" + "_" + "k9" * 25,
        "pg_password": "postgres://user:" + "npg" + "_" + "Vv" * 8 + "@host/db",
        "bearer_token": "Bearer " + "b3" * 20,
        "env_assign": "MY_API_KEY=" + "qtF6" * 6,
    }
    bare = "TOKEN=" + "hJ4m" * 6            # bare env name must match too
    pw = "DB_PASSWORD=" + "Wq7p" * 5        # password: no prefix may survive
    skipped = ["API_KEY=process.env.API_KEY", "TOKEN=${MY_TOKEN}",
               "SECRET=your-secret-here", "PASSWORD=xxxxxxxxxxxxxxxx"]
    line = json.dumps({"content": " ".join(list(planted.values()) + [bare, pw] + skipped)}) + "\n"
    stats, samples = Counter(), {}
    out = scrub_line(line, stats, samples)
    json.loads(out)  # must stay valid JSON
    ok = True
    for name in planted:
        if stats.get(name, 0) < 1:
            print(f"FAIL: pattern '{name}' missed its planted secret")
            ok = False
    for frag in ("a1B2", "Zx9y", "qtF6", "npg_Vv", "hJ4m"):
        if frag * 2 in out:
            print(f"FAIL: planted value fragment '{frag}' survived redaction")
            ok = False
    if stats.get("env_assign", 0) < 3:
        print("FAIL: bare env name (TOKEN=) not matched")
        ok = False
    if "Wq7p" in out or "npg_V" in out:
        print("FAIL: password-shaped secret kept a prefix (must fully redact)")
        ok = False
    if "process.env.API_KEY" not in out or "your-secret-here" not in out:
        print("FAIL: placeholder was wrongly redacted")
        ok = False
    print("self-test PASSED" if ok else "self-test FAILED")
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true", help="redact in place (default: dry run)")
    ap.add_argument("--root", action="append", default=[],
                    help="extra directory to scan (repeatable); ~/.claude/projects is always included")
    ap.add_argument("--recent-minutes", type=int, default=10,
                    help="skip files modified within this window (live sessions)")
    ap.add_argument("--self-test", action="store_true",
                    help="run the built-in pattern regression test and exit")
    args = ap.parse_args()

    if args.self_test:
        raise SystemExit(self_test())

    roots = [(Path.home() / ".claude/projects", ["*.jsonl"])]
    for r in args.root:
        roots.append((Path(r).expanduser(), ["*.jsonl", "*.json", "*.md", "*.html", "*.bak"]))

    files = set()
    for root, globs in roots:
        if not root.exists():
            continue
        for g in globs:
            files.update(f for f in root.rglob(g) if f.is_file())

    cutoff = time.time() - args.recent_minutes * 60
    live = sorted(str(f) for f in files if f.stat().st_mtime > cutoff)
    live_set = set(live)
    files = sorted(f for f in files if str(f) not in live_set)

    stats, samples, touched, failed = Counter(), {}, [], []
    for f in files:
        process(f, args.apply, stats, samples, touched, failed)

    mode = "APPLIED" if args.apply else "DRY RUN"
    print(f"=== {mode} — scanned {len(files)} files ===")
    for name, n in stats.most_common():
        print(f"{name}: {n} hits — masked samples: {sorted(samples.get(name, []))[:8]}")
    print(f"\nfiles with hits: {len(touched)}")
    for t in touched[:40]:
        print(" ", t)
    if len(touched) > 40:
        print(f"  … and {len(touched) - 40} more")
    if failed:
        print(f"\nFAILED {len(failed)} files (redaction NOT applied there — fix and re-run):")
        for p, err in failed[:20]:
            print(f"  {p} — {err}")
    if live:
        print(f"\nSKIPPED {len(live)} recently-modified files (live sessions) — re-run after they close:")
        for f in live[:10]:
            print(" ", f)
    if stats and not args.apply:
        print("\nDry run only. Re-run with --apply to redact.")
    if stats:
        print("\nROTATE these providers' keys — redaction removes local copies, "
              "not what already left the machine:")
        print(" ", ", ".join(sorted(set(stats))))


if __name__ == "__main__":
    main()
