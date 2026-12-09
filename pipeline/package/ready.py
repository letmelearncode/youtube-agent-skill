"""Upload-ready check: validate the package and write UPLOAD.md.

Checks every required file, the title (<= 100 characters), the description
(<= 5000 bytes UTF-8, with the chapters and credits blocks inside), the tags
(<= 500 characters in total) and the chapters (first 0:00, at least 3, each at
least 10 s, the same rules as skills/yt-chapters). With no problems it writes
UPLOAD.md and moves final_approved -> ready_to_upload.

A standalone Short (format_mode "standalone_short", genvideo spec §7.2) has no long-form video:
it needs out/shorts/short1.mp4, meta/shorts_upload.json (valid by
upload_shorts.problems), meta/description.md, meta/tags.txt and film/credits.md, with the credits
in both the description and the Short's upload description; no title.txt, chapters or thumbnail.
out/captions.srt is optional for it: the owner may ship a Short with no caption track at all.
A genvideo episode that does not disclose synthetic media is refused (defence in depth).
Every video it ships (out/final.mp4, out/shorts/short*.mp4) must end on the outro, the end slide
with its voice-over, with a current marker (pipeline.outro).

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
REQUIRED_STANDALONE_SHORT = ("out/shorts/short1.mp4", "meta/shorts_upload.json",
                             "meta/description.md", "meta/tags.txt", "film/credits.md")
TEXT_STANDALONE_SHORT = ("meta/description.md", "meta/tags.txt", "film/credits.md")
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


def _common(ep: Episode, required: tuple, text_files: tuple) -> list[str]:
    problems = [f"missing file: {rel}" for rel in required if not (ep.folder / rel).is_file()]
    from pipeline import outro      # every shipped video ends on the end slide with its voice-over
    problems += outro.missing(ep)
    # An experimental pack is never shipped (gate 3 refuses it too; this catches a hand-edited state).
    problems += [f"profile: {p.label()} is experimental and cannot be uploaded"
                 for p in ep.profile().packs() if p.status == "experimental"]
    if ep.profile().style.name == "genvideo" and not ep.uses_synthetic_media():
        problems.append("genvideo episode does not disclose synthetic media")
    for rel in text_files:
        f = ep.folder / rel
        if f.is_file() and not f.read_text().strip():
            problems.append(f"empty file: {rel}")
    return problems


def _credits(ep: Episode) -> str:
    """film/credits.md as it goes in a description: without HTML comment lines such as genvideo's
    <!-- genvideo:begin --> markers, since YouTube refuses a description with < or > in it."""
    path = ep.folder / "film" / "credits.md"
    if not path.is_file():
        return ""
    keep = [ln for ln in path.read_text().splitlines() if not re.fullmatch(r"\s*<!--.*-->\s*", ln)]
    return "\n".join(keep).strip()


def _angle_problems(name: str, text: str) -> list[str]:
    return [f"{name} contains < or >, which YouTube refuses"] if re.search(r"[<>]", text) else []


def _standalone_problems(ep: Episode) -> list[str]:
    from pipeline.youtube import upload_shorts
    problems = _common(ep, REQUIRED_STANDALONE_SHORT, TEXT_STANDALONE_SHORT)
    desc = ep.meta("description.md")
    if len(desc.encode("utf-8")) > MAX_DESC_BYTES:
        problems.append(f"description is {len(desc.encode('utf-8'))} bytes; limit is {MAX_DESC_BYTES}")
    credits = _credits(ep)
    if credits and credits not in desc:
        problems.append("description does not contain the credits block (film/credits.md)")
    problems += _angle_problems("description", desc)
    if (ep.folder / "meta" / "shorts_upload.json").is_file():
        try:
            spec = upload_shorts.load_spec(ep)
        except EpisodeError as e:
            return problems + [str(e)]
        problems += [f"shorts_upload.json: {p}" for p in upload_shorts.problems(ep, spec)]
        first = spec[0].get("description") if isinstance(spec[0], dict) else None
        if credits and isinstance(first, str) and credits not in first:
            problems.append("shorts_upload.json: the Short's description does not contain the credits block")
    tags = ep.meta_lines("tags.txt")
    if len(", ".join(tags)) > MAX_TAG_CHARS:
        problems.append(f"tags total {len(', '.join(tags))} characters; limit is {MAX_TAG_CHARS}")
    return problems


def validate(ep: Episode) -> list[str]:
    if ep.standalone_short:
        return _standalone_problems(ep)
    problems = _common(ep, REQUIRED, ())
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
    credits = _credits(ep)
    if credits and credits not in desc:
        problems.append("description does not contain the credits block (film/credits.md)")
    problems += _angle_problems("description", desc) + _angle_problems("title", title)
    tags = ep.meta_lines("tags.txt")
    if len(", ".join(tags)) > MAX_TAG_CHARS:
        problems.append(f"tags total {len(', '.join(tags))} characters; limit is {MAX_TAG_CHARS}")
    return problems


def _category(ep: Episode) -> str:
    cid = str(ep.profile().category["youtube_category_id"])
    return {"27": "Education (27)", "28": "Science & Technology (28)"}.get(cid, f"category id {cid}")


def write_checklist(ep: Episode) -> Path:
    synthetic = "Yes" if ep.uses_synthetic_media() else "No"
    out = ep.folder / "UPLOAD.md"
    if ep.standalone_short:
        from pipeline.youtube import upload_shorts
        first = upload_shorts.load_spec(ep)[0]
        srt = ep.folder / "out" / "captions.srt"
        out.write_text(
            f"# Upload checklist: {ep.folder.name} (standalone Short)\n\n"
            f"- Video file: {ep.folder / first['file']}\n"
            f"- Captions: {srt if srt.is_file() else 'none (no caption track)'}\n\n"
            f"## Title\n\n{first['title']}\n\n"
            f"## Description (paste as is)\n\n```\n{first['description']}\n```\n\n"
            f"## Tags\n\n{', '.join(first.get('tags') or ep.meta_lines('tags.txt'))}\n\n"
            f"## Settings\n\n"
            f"- Category: {_category(ep)}\n"
            f"- Altered or synthetic content: {synthetic}\n"
            f"- Made for kids: No\n"
            f"- Visibility: Private\n\n"
            f"Upload with `python -m pipeline.youtube.upload_shorts --episode {ep.folder.name}` "
            f"(dry run first), or by hand, then `python -m pipeline.episode link {ep.folder.name} <url>`\n")
        return out
    out.write_text(
        f"# Upload checklist: {ep.folder.name}\n\n"
        f"- Video file: {ep.folder / 'out' / 'final.mp4'}\n"
        f"- Thumbnail: {ep.folder / 'out' / 'thumbnail.jpg'}\n"
        f"- Captions: {ep.folder / 'out' / 'captions.srt'}\n\n"
        f"## Title\n\n{ep.meta('title.txt')}\n\n"
        f"## Description (paste as is)\n\n```\n{ep.meta('description.md')}\n```\n\n"
        f"## Tags\n\n{', '.join(ep.meta_lines('tags.txt'))}\n\n"
        f"## Settings\n\n"
        f"- Category: {_category(ep)}\n"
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
