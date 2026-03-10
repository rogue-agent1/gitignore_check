#!/usr/bin/env python3
"""gitignore_check - Audit .gitignore and find tracked files that should be ignored.

One file. Zero deps. Clean your repo.

Usage:
  gitignore_check.py scan              → find files that should be gitignored
  gitignore_check.py large             → find large tracked files
  gitignore_check.py secrets           → scan for potential secrets
  gitignore_check.py suggest           → suggest .gitignore additions
  gitignore_check.py stats             → repo file type stats
"""

import argparse
import os
import re
import subprocess
import sys


SHOULD_IGNORE = [
    ("*.pyc", "Python bytecode"),
    ("__pycache__/", "Python cache"),
    (".env", "Environment file (may contain secrets)"),
    (".env.local", "Local env file"),
    ("node_modules/", "Node dependencies"),
    (".DS_Store", "macOS metadata"),
    ("Thumbs.db", "Windows metadata"),
    ("*.egg-info/", "Python egg metadata"),
    ("dist/", "Build output"),
    ("build/", "Build output"),
    (".venv/", "Python virtualenv"),
    ("venv/", "Python virtualenv"),
    ("*.log", "Log files"),
    (".idea/", "JetBrains IDE"),
    (".vscode/", "VS Code settings"),
    ("*.swp", "Vim swap"),
    ("*.swo", "Vim swap"),
    ("coverage/", "Test coverage"),
    (".coverage", "Coverage data"),
    ("*.sqlite3", "SQLite database"),
    ("*.db", "Database file"),
]

SECRET_PATTERNS = [
    (r'(?:api[_-]?key|apikey)\s*[=:]\s*["\']?[a-zA-Z0-9_-]{20,}', "API key"),
    (r'(?:secret|password|passwd|pwd)\s*[=:]\s*["\']?[^\s"\']{8,}', "Password/secret"),
    (r'(?:aws_access_key_id|aws_secret_access_key)\s*=', "AWS credential"),
    (r'-----BEGIN (?:RSA |EC |DSA )?PRIVATE KEY-----', "Private key"),
    (r'ghp_[a-zA-Z0-9]{36}', "GitHub PAT"),
    (r'sk-[a-zA-Z0-9]{32,}', "OpenAI/Stripe key"),
    (r'xox[bpras]-[a-zA-Z0-9-]+', "Slack token"),
]


def run(cmd: str) -> str:
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=15)
        return r.stdout.strip()
    except Exception:
        return ""


def get_tracked_files() -> list[str]:
    out = run("git ls-files")
    return [f for f in out.split("\n") if f.strip()] if out else []


def cmd_scan(args):
    files = get_tracked_files()
    if not files:
        print("Not in a git repo or no tracked files")
        return 1

    issues = []
    for f in files:
        basename = os.path.basename(f)
        for pattern, reason in SHOULD_IGNORE:
            if pattern.endswith("/"):
                if f"/{pattern[:-1]}/" in f"/{f}" or f.startswith(pattern[:-1] + "/"):
                    issues.append((f, reason))
                    break
            elif pattern.startswith("*."):
                if basename.endswith(pattern[1:]):
                    issues.append((f, reason))
                    break
            elif basename == pattern:
                issues.append((f, reason))
                break

    if issues:
        print(f"Found {len(issues)} files that should probably be gitignored:")
        for f, reason in issues[:30]:
            print(f"  ⚠️  {f:50s}  ({reason})")
    else:
        print("✅ No obvious gitignore issues found")


def cmd_large(args):
    threshold = (args.mb or 1) * 1024 * 1024
    files = get_tracked_files()
    large = []
    for f in files:
        try:
            size = os.path.getsize(f)
            if size >= threshold:
                large.append((f, size))
        except OSError:
            pass
    large.sort(key=lambda x: -x[1])
    if large:
        print(f"Tracked files ≥ {args.mb or 1}MB:")
        for f, size in large[:20]:
            print(f"  {size/1024/1024:8.1f}MB  {f}")
    else:
        print(f"✅ No tracked files ≥ {args.mb or 1}MB")


def cmd_secrets(args):
    files = get_tracked_files()
    findings = []
    for f in files:
        if any(f.endswith(ext) for ext in (".png", ".jpg", ".gif", ".ico", ".woff", ".ttf", ".zip", ".gz", ".bin")):
            continue
        try:
            with open(f, errors="ignore") as fh:
                for i, line in enumerate(fh, 1):
                    for pattern, desc in SECRET_PATTERNS:
                        if re.search(pattern, line, re.IGNORECASE):
                            findings.append((f, i, desc, line.strip()[:60]))
                            break
        except (OSError, UnicodeDecodeError):
            pass
    if findings:
        print(f"⚠️  Found {len(findings)} potential secrets:")
        for f, line_no, desc, preview in findings[:20]:
            print(f"  {f}:{line_no} — {desc}")
            print(f"    {preview}")
    else:
        print("✅ No obvious secrets found in tracked files")


def cmd_suggest(args):
    files = get_tracked_files()
    suggestions = set()
    for f in files:
        basename = os.path.basename(f)
        for pattern, _ in SHOULD_IGNORE:
            if pattern.endswith("/"):
                dirname = pattern[:-1]
                if f"/{dirname}/" in f"/{f}" or f.startswith(dirname + "/"):
                    suggestions.add(pattern[:-1])
            elif pattern.startswith("*."):
                if basename.endswith(pattern[1:]):
                    suggestions.add(pattern)
            elif basename == pattern:
                suggestions.add(pattern)

    # Check existing .gitignore
    existing = set()
    if os.path.exists(".gitignore"):
        with open(".gitignore") as f:
            for line in f:
                existing.add(line.strip())

    new = suggestions - existing
    if new:
        print("Suggested additions to .gitignore:\n")
        for s in sorted(new):
            print(s)
        print(f"\n# {len(new)} new entries suggested")
    else:
        print("✅ .gitignore looks complete")


def cmd_stats(args):
    files = get_tracked_files()
    ext_count = {}
    ext_size = {}
    for f in files:
        ext = os.path.splitext(f)[1] or "(none)"
        ext_count[ext] = ext_count.get(ext, 0) + 1
        try:
            ext_size[ext] = ext_size.get(ext, 0) + os.path.getsize(f)
        except OSError:
            pass

    print(f"  {'Extension':12s} {'Files':>7s} {'Size':>10s}")
    print(f"  {'─'*12} {'─'*7} {'─'*10}")
    for ext in sorted(ext_count, key=lambda x: -ext_count[x])[:20]:
        size = ext_size.get(ext, 0)
        size_str = f"{size/1024:.0f}KB" if size < 1024*1024 else f"{size/1024/1024:.1f}MB"
        print(f"  {ext:12s} {ext_count[ext]:>7d} {size_str:>10s}")
    print(f"\n  Total: {len(files)} files")


def main():
    p = argparse.ArgumentParser(description="Audit .gitignore and repo hygiene")
    sub = p.add_subparsers(dest="cmd")

    sub.add_parser("scan").set_defaults(func=cmd_scan)
    sub.add_parser("secrets").set_defaults(func=cmd_secrets)
    sub.add_parser("suggest").set_defaults(func=cmd_suggest)
    sub.add_parser("stats").set_defaults(func=cmd_stats)

    s = sub.add_parser("large")
    s.add_argument("--mb", type=float, default=1)
    s.set_defaults(func=cmd_large)

    args = p.parse_args()
    if not args.cmd:
        p.print_help()
        return 1
    return args.func(args) or 0


if __name__ == "__main__":
    sys.exit(main())
