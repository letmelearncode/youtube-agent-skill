"""Refuse to commit API keys, tokens and credential files.

    python -m pipeline.secrets_scan --staged          # what the pre-commit hook runs
    python -m pipeline.secrets_scan FILE [FILE ...]   # scan files as they are on disk

Looks at added lines only (--staged) for known key shapes (Google, Anthropic, OpenAI,
ElevenLabs, GitHub, Slack, AWS, OAuth client secrets and refresh tokens, private keys)
and for a quoted value of 16+ characters assigned to something named key, secret, token
or password. Also refuses credential files by name (client_secret.json, token.json,
*.key, .env). Prints the file, line and kind with the value masked, never the value.
Exit 1 when anything is found. A line that must stay can end with "secrets-scan: ignore".

Install once per clone:  git config core.hooksPath scripts/git-hooks
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

PATTERNS = [
    ("Google API key", re.compile(r"AIza[0-9A-Za-z_\-]{35}")),
    ("Anthropic API key", re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}")),
    ("OpenAI API key", re.compile(r"sk-(?:proj-)?[A-Za-z0-9]{20,}")),
    ("ElevenLabs API key", re.compile(r"\bsk_[a-f0-9]{40,}")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Google OAuth client secret", re.compile(r"GOCSPX-[A-Za-z0-9_\-]{20,}")),
    ("Google OAuth refresh token", re.compile(r"\b1//0[A-Za-z0-9_\-]{30,}")),
    ("Meta access token", re.compile(r"\bEAA[A-Za-z0-9]{40,}")),
    ("private key", re.compile(r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----")),
    ("assigned secret", re.compile(
        r"(?i)(?:api[_-]?key|secret|token|password|passwd)[\"']?\s*[:=]\s*[\"']([^\"'\s]{16,})[\"']")),
]
BAD_NAMES = re.compile(r"(?:^|/)(?:client_secret[^/]*\.json|token\.json|instagram\.json|\.env(?:\.[^/]*)?"
                       r"|[^/]+\.key|[^/]+\.secret)$")
IGNORE = "secrets-scan: ignore"


def mask(value: str) -> str:
    return value[:4] + "…" if len(value) > 8 else "…"


def scan_line(line: str) -> list[tuple[str, str]]:
    """(kind, masked value) for every secret-shaped thing in one line."""
    if IGNORE in line:
        return []
    found = []
    for kind, rx in PATTERNS:
        for m in rx.finditer(line):
            value = m.group(1) if m.groups() else m.group(0)
            found.append((kind, mask(value)))
    return found


def bad_name(path: str) -> bool:
    return bool(BAD_NAMES.search(path))


def staged_added_lines(diff: str):
    """(path, line number, text) of every added line in a `git diff --cached -U0` output."""
    path, n = None, 0
    for raw in diff.splitlines():
        if raw.startswith("+++ "):
            path = raw[6:] if raw.startswith("+++ b/") else None
        elif raw.startswith("@@"):
            m = re.search(r"\+(\d+)", raw)
            n = int(m.group(1)) if m else 0
        elif raw.startswith("+") and path:
            yield path, n, raw[1:]
            n += 1


def report(problems: list[str]) -> int:
    for p in problems:
        print(p)
    if problems:
        print("secrets-scan: commit refused. Move the value to ~/.config/yt-pipeline/ or an env var "
              "(never into the repo), unstage the file, and rotate any key that was ever committed.")
        return 1
    return 0


def scan_staged() -> list[str]:
    names = subprocess.run(["git", "diff", "--cached", "--name-only", "--diff-filter=AM"],
                           capture_output=True, text=True, check=True).stdout.split()
    problems = [f"{p}: credential file name; keep it out of the repo" for p in names if bad_name(p)]
    diff = subprocess.run(["git", "diff", "--cached", "-U0", "--no-color", "--diff-filter=AM"],
                          capture_output=True, text=True, check=True).stdout
    for path, n, text in staged_added_lines(diff):
        for kind, masked in scan_line(text):
            problems.append(f"{path}:{n}: {kind} ({masked})")
    return problems


def scan_files(paths: list[str]) -> list[str]:
    problems = []
    for p in paths:
        if bad_name(p):
            problems.append(f"{p}: credential file name; keep it out of the repo")
        try:
            lines = Path(p).read_text(errors="replace").splitlines()
        except OSError as e:
            problems.append(f"{p}: unreadable ({e.strerror})")
            continue
        for n, text in enumerate(lines, 1):
            for kind, masked in scan_line(text):
                problems.append(f"{p}:{n}: {kind} ({masked})")
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m pipeline.secrets_scan", description=__doc__.split("\n")[0])
    ap.add_argument("--staged", action="store_true", help="scan the lines staged for commit")
    ap.add_argument("files", nargs="*")
    args = ap.parse_args(argv)
    if not args.staged and not args.files:
        ap.error("give --staged or files")
    return report(scan_staged() if args.staged else scan_files(args.files))


if __name__ == "__main__":
    sys.exit(main())
