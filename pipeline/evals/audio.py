"""Audio eval: loudness of the mix and the final film, and the pacing of the narration.

- Integrated loudness (EBU R128 / LUFS) and true peak of film/audio/mix.m4a and out/final.mp4,
  measured by ffmpeg's ebur128 filter. YouTube plays everything at about -14 LUFS: louder is
  turned down (and loses punch), quieter is left quiet. True peak above -1 dBTP can clip after
  YouTube's encode.
- Gaps between narration lines in film/audio/timing.json: an overlap (the next line starts before
  this one ends) talks over itself; a long gap is dead air. Gaps at a scene change may be longer.
- Silences inside narration.m4a (ffmpeg silencedetect) that fall within a line's span: a TTS
  dropout or a trimmed take.

score() is 0-100. The targets are the platform's, not calibrated on owner rejections: no
episode has had its audio rejected yet.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

TARGET_LUFS = -14.0
LUFS_OK = 1.0          # within 1 LU of target scores full
LUFS_BAD = 5.0         # 5 LU or more off scores zero
PEAK_MAX = -1.0        # dBTP
OVERLAP = -0.02        # seconds: a gap below this is an overlap
LONG_GAP = 1.5         # seconds, inside a scene
LONG_GAP_SCENE = 2.5   # seconds, at a scene change
# genvideo Shorts (genvideo spec §6.3): louder master, tight gaps
SHORT_TARGETS = {"target_lufs": -13.0, "long_gap": 0.45, "long_gap_scene": 0.80}
DOC_TARGETS = {"target_lufs": TARGET_LUFS, "long_gap": LONG_GAP, "long_gap_scene": LONG_GAP_SCENE}


def targets_for(folder: Path) -> dict:
    """The genvideo targets for a genvideo episode (its profile.toml style), else the documentary ones."""
    try:
        from pipeline.profile import read_choice
        style = read_choice(folder)[0].get("style")
    except Exception:          # an unreadable profile is the profile check's problem, not this eval's
        style = None
    return dict(SHORT_TARGETS) if style == "genvideo" else dict(DOC_TARGETS)
SILENCE_DB = -45       # silencedetect noise floor
SILENCE_MIN = 0.8      # seconds of silence inside a line that counts as a dropout


def ebur128(path: Path, run=subprocess.run) -> dict:
    """{'lufs': integrated, 'lra': range, 'true_peak': dBTP} of a file's audio."""
    r = run(["ffmpeg", "-nostats", "-hide_banner", "-i", str(path), "-vn",
             "-af", "ebur128=peak=true", "-f", "null", "-"],
            capture_output=True, text=True, timeout=1800)
    return parse_ebur128(r.stderr)


def parse_ebur128(log: str) -> dict:
    summary = log[log.rfind("Summary:"):] if "Summary:" in log else log
    def grab(label):
        m = re.search(label + r":\s+(-?[\d.]+|-inf)", summary)
        if not m:
            return None
        return float("-inf") if m.group(1) == "-inf" else float(m.group(1))
    return {"lufs": grab(r"\bI"), "lra": grab("LRA"), "true_peak": grab("Peak")}


def silences(path: Path, run=subprocess.run) -> list[tuple[float, float]]:
    r = run(["ffmpeg", "-nostats", "-hide_banner", "-i", str(path), "-vn",
             "-af", f"silencedetect=noise={SILENCE_DB}dB:d={SILENCE_MIN}", "-f", "null", "-"],
            capture_output=True, text=True, timeout=1800)
    return parse_silences(r.stderr)


def parse_silences(log: str) -> list[tuple[float, float]]:
    starts = [float(x) for x in re.findall(r"silence_start:\s*(-?[\d.]+)", log)]
    ends = [float(x) for x in re.findall(r"silence_end:\s*(-?[\d.]+)", log)]
    return list(zip(starts, ends))


def gap_problems(timing: dict, long_gap: float = LONG_GAP,
                 long_gap_scene: float = LONG_GAP_SCENE) -> tuple[list[dict], int]:
    """(problems, gaps checked) between consecutive narration segments."""
    segs = sorted(timing.get("segments", []), key=lambda s: s["start"])
    out = []
    for a, b in zip(segs, segs[1:]):
        gap = round(b["start"] - a["end"], 3)
        change = a.get("scene") != b.get("scene")
        limit = long_gap_scene if change else long_gap
        if gap < OVERLAP:
            out.append({"after_line": a["id"], "kind": "overlap", "seconds": gap})
        elif gap > limit:
            out.append({"after_line": a["id"], "kind": "long gap", "seconds": gap,
                        "scene_change": change})
    return out, max(0, len(segs) - 1)


def dropouts(timing: dict, quiet: list[tuple[float, float]]) -> list[dict]:
    """Silences that sit inside a line's span (not in the gaps between lines)."""
    out = []
    for s in timing.get("segments", []):
        for a, b in quiet:
            lo, hi = max(a, s["start"]), min(b, s["end"])
            if hi - lo >= SILENCE_MIN:
                out.append({"line": s["id"], "from": round(lo, 2), "seconds": round(hi - lo, 2)})
    return out


def loudness_score(m: dict | None, target: float = TARGET_LUFS) -> float | None:
    if not m or m.get("lufs") is None:
        return None
    off = abs(m["lufs"] - target)
    loud = 1.0 if off <= LUFS_OK else max(0.0, 1 - (off - LUFS_OK) / (LUFS_BAD - LUFS_OK))
    if m.get("true_peak") is not None and m["true_peak"] > PEAK_MAX:
        loud *= 0.7
    return round(loud, 3)


def score(final: dict | None, mix: dict | None, gaps: list, n_gaps: int, drops: list,
          target: float = TARGET_LUFS) -> float | None:
    parts = []   # (weight, value)
    for w, m in ((0.4, final), (0.2, mix)):
        s = loudness_score(m, target)
        if s is not None:
            parts.append((w, s))
    if n_gaps:
        bad = len(gaps) + len(drops)
        parts.append((0.4, max(0.0, 1 - 4 * bad / n_gaps)))
    if not parts:
        return None
    return round(100 * sum(w * v for w, v in parts) / sum(w for w, _ in parts), 1)


def run(folder: Path, measure=ebur128, quiet=silences) -> dict:
    """The audio eval for an episode folder, as a JSON-ready dict."""
    audio = folder / "film" / "audio"
    tg = targets_for(folder)
    final = folder / "out" / "final.mp4"
    short = folder / "out" / "shorts" / "short1.mp4"
    if not final.is_file() and short.is_file():      # a standalone Short has no long-form film
        final = short
    files = {"mix": audio / "mix.m4a", "final": final}
    loud = {k: measure(p) if p.is_file() else None for k, p in files.items()}
    timing_path = audio / "timing.json"
    timing = json.loads(timing_path.read_text()) if timing_path.is_file() else {}
    gaps, n_gaps = gap_problems(timing, tg["long_gap"], tg["long_gap_scene"])
    narration = audio / "narration.m4a"
    drops = dropouts(timing, quiet(narration)) if narration.is_file() and timing else []
    return {
        "score": score(loud["final"], loud["mix"], gaps, n_gaps, drops, tg["target_lufs"]),
        "target_lufs": tg["target_lufs"],
        "loudness": {k: v for k, v in loud.items()},
        "missing": [str(p) for k, p in files.items() if loud[k] is None],
        "gaps_checked": n_gaps,
        "gap_problems": gaps,
        "dropouts": drops,
    }
