"""Hook gate: the first 30 seconds of the script must not leak viewers.

The evidence is the channel's own first films (2026-W50, YouTube Analytics, read 13 Dec). The Tata
film had 91% watching at 0:00, 45% at 0:10, 27% at 0:45 and 18% at 1:00, then flat: half of the
audience was gone in the first ten seconds and most of the rest left right after the film switched
from its opening to the 1868 backstory at 0:20. The kiranas film kept 73% at 0:10, 56% at 0:30 and
39% at 1:00, but it is not a clean comparison: 36 of its 63 views were a 35-rupee promotion, and
48 of Tata's 54 came from the subscriber feed. Both samples are tiny and skewed, so this data does
not prove the rules below. They are blunt and structural, the standard advice (hold the history
until the viewer is committed to the conflict) made enforceable: they catch the mistake, they do
not judge taste.

    python -m pipeline.hook --episode <slug>

Reads the episode's script.json; every line's start time is estimated at 150 words per minute from
its "spoken" words (or "text"). Two rules block, and Gate 1 (`approve 1`) runs them too:

  - NO BACKSTORY IN 0:08-0:30. A line that starts in that window must not open a flashback: a
    date at least ten years back ("In 1868", "By 1892"), "years ago", "long before", "it all
    began", "let's go back". Lines before 0:08 are the hook itself and are exempt, so a hook may
    open on a date. History belongs after 0:30, once the viewer is committed to the conflict.
  - NO CHANNEL INTRO IN THE FIRST 15 SECONDS: "welcome", "subscribe", "in this video", "today we",
    "before we start", "my name is".

One rule only warns, because skills/yt-script/hookscore.py is a heuristic that separates
deliberately bad hooks from real ones and little else: the hook (the words spoken in the first
ten seconds, at most 24) is scored, and a WEAK verdict prints what to fix.

Exits 1 and prints each blocking problem, 0 when there are none (warnings still print), 2 on an
episode error. A script with no lines passes, as it does in the sources check.
"""
import argparse
import importlib.util
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

WPM = 150
HOOK_SECONDS = 10          # the words spoken before this are "the hook"
BACKSTORY_FROM = 8         # lines starting before this are the hook and may open on a date
WINDOW_SECONDS = 30        # backstory must wait until after this
INTRO_SECONDS = 15
HOOK_MAX_WORDS = 24
OLD_YEARS = 10             # a year this far back (or more) is history, not news

_HOOKSCORE = Path(__file__).resolve().parents[1] / "skills" / "yt-script" / "hookscore.py"
_OPENERS = {"in", "by", "back", "since", "until", "during", "around", "from", "on", "before", "after"}
_LEAD = {"but", "and", "so", "then", "now", "yet"}
_FLASHBACK = re.compile(
    r"\b((\d+|several|many|a few|two|three|four|five|ten|twenty|fifty)\s+)?(years|decades|centuries)\s+ago\b"
    r"|\blong before\b|\bonce upon\b|\bit all (started|began)\b|\bthe story (begins|starts)\b"
    r"|\blet'?s go back\b|\bour story (begins|starts)\b", re.I)
_INTRO = re.compile(
    r"\b(welcome|subscribe|hey (guys|everyone|folks)|hi (guys|everyone)|in this video|today we|today i|"
    r"today let|before we (start|begin|get)|my name is|our channel|my channel|don'?t forget to)\b", re.I)


@dataclass
class Report:
    problems: list[str] = field(default_factory=list)   # block Gate 1
    notes: list[str] = field(default_factory=list)      # printed, never block


def _mmss(seconds: float) -> str:
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def timeline(script: dict) -> list[tuple[object, float, str, str]]:
    """(line id, estimated start in seconds, text, spoken) in script order."""
    out, spoken_words = [], 0
    for take in script.get("takes", []):
        for line in take.get("lines", []):
            text = str(line.get("text") or "")
            spoken = str(line.get("spoken") or text)
            out.append((line.get("id"), spoken_words * 60 / WPM, text, spoken))
            spoken_words += len(spoken.split())
    return out


def _backstory(text: str, year: int) -> str | None:
    words = re.findall(r"[\w'%$.-]+", text.lower())
    if words and words[0] in _LEAD:
        words = words[1:]
    head = words[:6]
    if head and head[0] in _OPENERS:
        for w in head[1:]:
            if re.fullmatch(r"\d{4}", w) and int(w) <= year - OLD_YEARS:
                return f"opens on the year {w}"
    m = _FLASHBACK.search(text)
    return f"says {m.group(0)!r}" if m else None


def _load_hookscore():
    spec = importlib.util.spec_from_file_location("hookscore_tool", _HOOKSCORE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def check_script(script: dict, year: int | None = None) -> Report:
    year = year or date.today().year
    rep = Report()
    lines = timeline(script)
    for lid, start, text, spoken in lines:
        if start < INTRO_SECONDS and (m := _INTRO.search(spoken)):
            rep.problems.append(
                f"line {lid} ({_mmss(start)}): channel intro in the first {INTRO_SECONDS} s "
                f"({m.group(0)!r}); open on the hook, no welcome, no subscribe")
        if BACKSTORY_FROM <= start < WINDOW_SECONDS and (why := _backstory(text, year)):
            rep.problems.append(
                f"line {lid} ({_mmss(start)}): backstory starts inside the first {WINDOW_SECONDS} s "
                f"({why}); stay on the conflict and move the history after 0:{WINDOW_SECONDS}")
    hook = " ".join(s for _, start, _, s in lines if start < HOOK_SECONDS).split()[:HOOK_MAX_WORDS]
    if hook:
        hs = _load_hookscore()
        parts, verdict, _name, _hits = hs.score(" ".join(hook))
        if verdict < 55:
            weakest = min(parts, key=parts.get)
            rep.notes.append(f"hook scores {verdict} (WEAK): {' '.join(hook)!r}. "
                             f"Weakest is {weakest}: {hs.FIX[weakest]}")
        else:
            rep.notes.append(f"hook scores {verdict} ({hs.band(verdict)}): {' '.join(hook)!r}")
    return rep


def check_folder(folder: Path, year: int | None = None) -> Report:
    """Report for an episode folder; empty when script.json is absent or unreadable, which the
    sources check already reports."""
    try:
        script = json.loads((Path(folder) / "script.json").read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return Report()
    return check_script(script, year)


def main(argv: list[str] | None = None) -> int:
    from pipeline.config import load_config
    from pipeline.episode import Episode, EpisodeError

    ap = argparse.ArgumentParser(prog="python -m pipeline.hook", description=__doc__.split("\n")[0])
    ap.add_argument("--episode", required=True, help="episode slug or folder name")
    ap.add_argument("--config", help="path to config.toml")
    args = ap.parse_args(argv)
    try:
        cfg = load_config(Path(args.config) if args.config else None)
        rep = check_folder(Episode.load(cfg, args.episode).folder)
    except EpisodeError as e:
        print(e)
        return 2
    for n in rep.notes:
        print(f"note: {n}")
    for p in rep.problems:
        print(p)
    return 1 if rep.problems else 0


if __name__ == "__main__":
    sys.exit(main())
