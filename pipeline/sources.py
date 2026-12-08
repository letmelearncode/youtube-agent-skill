"""Sources check for gate 1: every factual script line must cite a source.

sources.md holds one source per line:

    - [S3] Reliance Jio Q4 FY17 results | https://... | accessed 2026-12-07

A script line needs sources when its "text", "spoken" or "typed" (the
on-screen words) contains a digit, or it has "claim": true; it cites them as
"sources": ["S3"]. "hero" is a stage direction and is not checked. Malformed sources.md lines
and unknown or missing ids are reported, never skipped.

    python -m pipeline.sources --episode <slug>

The episode's category pack (pipeline.profile) can add to this: a source whose
URL is on its `never` list is a problem, and a category that declares
factual = false skips the check entirely and says so.

Exits 1 and prints each problem when there are any, 0 when clean, 2 on an
episode error. Add `--config PATH` to use another config.toml.
"""
import argparse
import json
import re
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

NUMBER_FIELDS = ("text", "spoken", "typed")
_SOURCE_RE = re.compile(
    r"^- \[(?P<id>[^\]\s]+)\]\s+(?P<title>.+?)\s*\|\s*(?P<url>https?://\S+)\s*\|\s*"
    r"accessed\s+(?P<accessed>\d{4}-\d{2}-\d{2})\s*$")


class SourcesError(ValueError):
    pass


@dataclass(frozen=True)
class Source:
    id: str
    title: str
    url: str
    accessed: date


def parse_sources(text: str) -> dict[str, Source]:
    sources: dict[str, Source] = {}
    problems: list[str] = []
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = _SOURCE_RE.match(line)
        if not m:
            problems.append(f"sources.md line {n}: not '- [S1] title | https://url | accessed YYYY-MM-DD': {raw!r}")
            continue
        try:
            accessed = date.fromisoformat(m["accessed"])
        except ValueError:
            problems.append(f"sources.md line {n}: invalid date {m['accessed']!r}")
            continue
        if m["id"] in sources:
            problems.append(f"sources.md line {n}: duplicate source id {m['id']}")
            continue
        sources[m["id"]] = Source(m["id"], m["title"], m["url"], accessed)
    if problems:
        raise SourcesError("\n".join(problems))
    return sources


def unsourced_lines(script: dict, sources: dict[str, Source]) -> list[tuple[int, str]]:
    problems: list[tuple[int, str]] = []
    for take in script.get("takes", []):
        for line in take.get("lines", []):
            cited = line.get("sources") or []
            if not isinstance(cited, list):
                problems.append((line.get("id"), '"sources" must be a list like ["S1"]'))
                continue
            numbered = [f for f in NUMBER_FIELDS
                        if any(c.isdigit() for c in str(line.get(f) or ""))]
            if (line.get("claim") or numbered) and not cited:
                why = ('marked "claim": true' if line.get("claim")
                       else f"has a number in {', '.join(numbered)}")
                problems.append((line.get("id"), f"{why} but cites no source"))
            unknown = [s for s in cited if s not in sources]
            if unknown:
                problems.append((line.get("id"), f"unknown source id {', '.join(map(str, unknown))}"))
    return problems


def banned_sources(sources: dict[str, Source], never: list[str]) -> list[str]:
    """Sources whose URL is on one of the `never` domains (or a subdomain of one)."""
    out = []
    for s in sources.values():
        host = (urlparse(s.url).hostname or "").lower()
        hit = next((d for d in never if host == d or host.endswith("." + d)), None)
        if hit:
            out.append(f"source {s.id}: {hit} never counts as a source in this category ({s.url})")
    return out


def skip_reason(folder: Path) -> str | None:
    """Why the check does not run for this episode (its category declares factual = false), else None."""
    from pipeline import profile
    prof = profile.load(folder)
    if prof.category["factual"] is False:
        return f"sources check skipped: category {prof.category.name} declares factual = false"
    return None


def check_folder(folder: Path) -> list[str]:
    """All problems for an episode folder, as printable strings; [] when clean or when the
    episode's category declares factual = false (skip_reason says so)."""
    from pipeline import profile
    try:
        prof = profile.load(folder)
    except profile.ProfileError as e:
        return [f"profile: {e}"]
    if prof.category["factual"] is False:
        return []
    try:
        sources = parse_sources((folder / "sources.md").read_text())
    except FileNotFoundError:
        return [f"{folder / 'sources.md'} not found"]
    except SourcesError as e:
        return str(e).splitlines()
    try:
        script = json.loads((folder / "script.json").read_text())
    except FileNotFoundError:
        return [f"{folder / 'script.json'} not found"]
    except json.JSONDecodeError as e:
        return [f"script.json is not valid JSON: {e}"]
    return (banned_sources(sources, prof.never_domains())
            + [f"line {i}: {why}" for i, why in unsourced_lines(script, sources)])


def main(argv: list[str] | None = None) -> int:
    from pipeline.config import load_config
    from pipeline.episode import Episode, EpisodeError

    ap = argparse.ArgumentParser(prog="python -m pipeline.sources", description=__doc__.split("\n")[0])
    ap.add_argument("--episode", required=True, help="episode slug or folder name")
    ap.add_argument("--config", help="path to config.toml")
    args = ap.parse_args(argv)
    try:
        cfg = load_config(Path(args.config) if args.config else None)
        folder = Episode.load(cfg, args.episode).folder
        problems = check_folder(folder)
        reason = None if problems else skip_reason(folder)
    except EpisodeError as e:
        print(e)
        return 2
    if reason:
        print(reason)
    for p in problems:
        print(p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
