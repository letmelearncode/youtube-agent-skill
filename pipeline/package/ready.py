"""Upload-ready check: validate the package and write UPLOAD.md.

Checks every required file, the title (<= 100 characters), the description
(<= 5000 bytes UTF-8, with the chapters and credits blocks inside), the tags
(<= 500 characters in total) and the chapters (first 0:00, at least 3, each at
least 10 s, the same rules as skills/yt-chapters). With no problems it writes
UPLOAD.md and moves final_approved -> ready_to_upload.

    python -m pipeline.package.ready --episode <slug> [--config PATH]
"""
import argparse
import re
import sys
from pathlib import Path

from pipeline.config import load_config
from pipeline.episode import Episode, EpisodeError

REQUIRED = ("out/final.mp4", "out/thumbnail.jpg", "out/captions.srt", "meta/title.txt",
            "meta/description.md", "meta/chapters.txt", "meta/tags.txt", "film/credits.md")
TEXT_FILES = ("meta/title.txt", "meta/description.md", "meta/chapters.txt",
              "meta/tags.txt", "film/credits.md")
MAX_TITLE = 100
MAX_DESC_BYTES = 5000
MAX_TAG_CHARS = 500
MIN_CHAPTERS = 3
MIN_CHAPTER_S = 10
_CHAPTER_RE = re.compile(r"^(?:(\d+):)?(\d{1,2}):(\d{2})\s+\S")


def _chapter_seconds(line: str) -> int | None:
    m = _CHAPTER_RE.match(line)
    if not m:
        return None
    h, mi, s = int(m.group(1) or 0), int(m.group(2)), int(m.group(3))
    return h * 3600 + mi * 60 + s


def _chapter_problems(lines: list[str]) -> list[str]:
    starts = [_chapter_seconds(ln) for ln in lines]
    bad = [ln for ln, s in zip(lines, starts) if s is None]
    if bad:
        return [f"chapters: line not in 'M:SS title' form: {bad[0]!r}"]
    problems = []
    if not starts or starts[0] != 0:
        problems.append("chapters: first chapter must start at 0:00")
    if len(starts) < MIN_CHAPTERS:
        problems.append(f"chapters: need at least {MIN_CHAPTERS}, found {len(starts)}")
    for a, b in zip(starts, starts[1:]):
        if b - a < MIN_CHAPTER_S:
            problems.append(f"chapters: a chapter is shorter than {MIN_CHAPTER_S} s ({a}s to {b}s)")
            break
    return problems


def validate(ep: Episode) -> list[str]:
    problems = [f"missing file: {rel}" for rel in REQUIRED if not (ep.folder / rel).is_file()]
    # An experimental pack is never shipped (gate 3 refuses it too; this catches a hand-edited state).
    problems += [f"profile: {p.label()} is experimental and cannot be uploaded"
                 for p in ep.profile().packs() if p.status == "experimental"]
    for rel in TEXT_FILES:
        f = ep.folder / rel
        if f.is_file() and not f.read_text().strip():
            problems.append(f"empty file: {rel}")
    title = ep.meta("title.txt")
    if len(title) > MAX_TITLE:
        problems.append(f"title is {len(title)} characters; limit is {MAX_TITLE}")
    desc = ep.meta("description.md")
    size = len(desc.encode("utf-8"))
    if size > MAX_DESC_BYTES:
        problems.append(f"description is {size} bytes; limit is {MAX_DESC_BYTES}")
    chapters = ep.meta("chapters.txt")
    problems += _chapter_problems(chapters.splitlines())
    if chapters and chapters not in desc:
        problems.append("description does not contain the chapters block (meta/chapters.txt)")
    credits_path = ep.folder / "film" / "credits.md"
    credits = credits_path.read_text().strip() if credits_path.is_file() else ""
    if credits and credits not in desc:
        problems.append("description does not contain the credits block (film/credits.md)")
    tags = ep.meta_lines("tags.txt")
    if len(", ".join(tags)) > MAX_TAG_CHARS:
        problems.append(f"tags total {len(', '.join(tags))} characters; limit is {MAX_TAG_CHARS}")
    return problems


def write_checklist(ep: Episode) -> Path:
    synthetic = "Yes" if ep.uses_synthetic_media() else "No"
    out = ep.folder / "UPLOAD.md"
    out.write_text(
        f"# Upload checklist: {ep.folder.name}\n\n"
        f"- Video file: {ep.folder / 'out' / 'final.mp4'}\n"
        f"- Thumbnail: {ep.folder / 'out' / 'thumbnail.jpg'}\n"
        f"- Captions: {ep.folder / 'out' / 'captions.srt'}\n\n"
        f"## Title\n\n{ep.meta('title.txt')}\n\n"
        f"## Description (paste as is)\n\n```\n{ep.meta('description.md')}\n```\n\n"
        f"## Tags\n\n{', '.join(ep.meta_lines('tags.txt'))}\n\n"
        f"## Settings\n\n"
        f"- Category: Education (27)\n"
        f"- Altered or synthetic content: {synthetic}\n"
        f"- Made for kids: No\n"
        f"- Visibility: Private\n\n"
        f"After upload: `python -m pipeline.episode link {ep.folder.name} <url>`\n")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m pipeline.package.ready",
                                 description=__doc__.split("\n")[0])
    ap.add_argument("--episode", required=True)
    ap.add_argument("--config")
    args = ap.parse_args(argv)
    cfg = load_config(Path(args.config) if args.config else None)
    try:
        ep = Episode.load(cfg, args.episode)
        problems = validate(ep)
        if problems:
            print("\n".join(problems))
            return 2
        path = write_checklist(ep)
        ep.advance("ready_to_upload")
    except EpisodeError as e:
        print(e)
        return 2
    print(f"{path}\n{ep.folder.name}: {ep.state}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
