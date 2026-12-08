"""script.json v2 checks for genvideo (spec §5, §8.2): every problem, as plain lines.

- each line: an id, spoken text, a shot_archetype from the list, duration_hint_s in 2-8 s, a
  provider_tier (hero, i2v or hud), and a visual_prompt unless it is a hud_stat_card;
- visual prompts: no real person's likeness (names in prompts/real_people.txt, or "portrait of",
  "likeness of", "looks like" phrasing), no camera-rig words (the clip would show the rig), no
  watermark or stock-agency words;
- hi-IN lines carry an explicit beat (classify_beat is English-only);
- at most max_ai_clips hero/i2v beats, and the estimated cost (billed clip_seconds, not the beat's
  length, plus one still per AI beat) within genvideo_max_episode_cost_usd.
"""
from __future__ import annotations

import re
from pathlib import Path

from pipeline.genvideo import ARCHETYPES, PACK_DIR, TIERS, lines

RIG_WORDS = ("tripod", "gimbal", "camera crew", "film set", "boom mic", "dslr", "camera operator",
             "clapperboard", "behind the scenes")
WATERMARK_WORDS = ("watermark", "logo", "getty", "shutterstock", "istock", "stock photo", "signature")
LIKENESS = re.compile(r"\b(portrait of|likeness of|looks like|lookalike|in the style of|face of)\b", re.I)
BEATS = ("hook", "turn", "tension", "numbers", "contrast", "insight", "close", "narration")
DURATION = (2.0, 8.0)


def real_people(pack_dir: Path = PACK_DIR) -> list[str]:
    path = pack_dir / "prompts" / "real_people.txt"
    if not path.is_file():
        return []
    return [ln.strip().lower() for ln in path.read_text().splitlines() if ln.strip() and not ln.startswith("#")]


def prompt_problems(prompt: str, people: list[str]) -> list[str]:
    low = prompt.lower()
    out = []
    for w in RIG_WORDS:
        if re.search(rf"\b{re.escape(w)}\b", low):
            out.append(f"camera-rig word {w!r} (the clip would show the rig)")
    for w in WATERMARK_WORDS:
        if re.search(rf"\b{re.escape(w)}\b", low):
            out.append(f"watermark or stock word {w!r}")
    m = LIKENESS.search(prompt)
    if m:
        out.append(f"likeness phrasing {m.group(0)!r} (no real person's likeness)")
    for name in people:
        if re.search(rf"\b{re.escape(name)}\b", low):
            out.append(f"real person {name!r} named in the prompt")
    return out


def estimate_cost(script: dict, pk: dict) -> float:
    """USD for the script's AI beats: each billed at clip_seconds on its tier's model, plus a still."""
    rates, models = pk.get("rates", {}), pk.get("models", {})
    clip_s = float(pk.get("clip_seconds", 8.0))
    still = float(rates.get("still", 0.0))
    total = 0.0
    for ln in lines(script):
        tier = ln.get("provider_tier", "i2v")
        if tier == "hud":
            continue
        model = models.get(tier, "")
        total += clip_s * float(rates.get(model, 0.0)) + still
    return round(total, 2)


def problems(script: dict, pk: dict, cap_usd: float, language: str = "en-IN") -> list[str]:
    out = []
    people = real_people()
    seen = set()
    n_ai = 0
    for n, ln in enumerate(lines(script), 1):
        lid = ln.get("id")
        where = f"line {lid if lid is not None else f'#{n}'}"
        if not isinstance(lid, int):
            out.append(f"{where}: id must be an integer")
        elif lid in seen:
            out.append(f"{where}: id used twice")
        seen.add(lid)
        if not str(ln.get("spoken") or ln.get("text") or "").strip():
            out.append(f"{where}: no spoken text")
        arch = ln.get("shot_archetype")
        if arch not in ARCHETYPES:
            out.append(f"{where}: shot_archetype must be one of {', '.join(ARCHETYPES)}, got {arch!r}")
        d = ln.get("duration_hint_s")
        if not isinstance(d, (int, float)) or not DURATION[0] <= d <= DURATION[1]:
            out.append(f"{where}: duration_hint_s must be {DURATION[0]:g}-{DURATION[1]:g} s, got {d!r}")
        tier = ln.get("provider_tier", "i2v")
        if tier not in TIERS:
            out.append(f"{where}: provider_tier must be one of {', '.join(TIERS)}, got {tier!r}")
        if tier != "hud":
            n_ai += 1
        prompt = ln.get("visual_prompt")
        if arch != "hud_stat_card" and tier != "hud" and not (isinstance(prompt, str) and prompt.strip()):
            out.append(f"{where}: needs a visual_prompt")
        if isinstance(prompt, str):
            out += [f"{where}: {p}" for p in prompt_problems(prompt, people)]
        lang = ln.get("language") or language
        if lang.startswith("hi") and ln.get("beat") not in BEATS:
            out.append(f"{where}: a {lang} line needs an explicit beat ({', '.join(BEATS)})")
    cap = int(pk.get("max_ai_clips", 12))
    if n_ai > cap:
        out.append(f"{n_ai} AI clips (hero or i2v); the pack allows {cap} per Short: make some beats hud")
    cost = estimate_cost(script, pk)
    if cost > cap_usd:
        out.append(f"estimated cost ${cost:.2f} is over the ${cap_usd:.2f} cap (billed at "
                   f"{pk.get('clip_seconds', 8.0)} s a clip): cut AI beats or move some to i2v/hud")
    return out
