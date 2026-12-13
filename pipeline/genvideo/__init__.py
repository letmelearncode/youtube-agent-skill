"""genvideo: the generative AI video style (docs/specs/2026-12-08-generative-ai-video-spec.md).

Pure Python in the pipeline venv (Pillow and ffmpeg, no skia). The modules:

- schema      script.json v2 checks: archetypes, durations, the prompt blocklists, clip and cost caps
- timeline    the beats (one per narration line) and their windows, the HUD and caption layout
- tts_timing  per-line narration WAVs -> narration.m4a + timing.json, with tight Shorts gaps
- audio_mix   code-made SFX and tension bed, ducking, -13 LUFS two-pass loudnorm -> mix.m4a
- assemble    the NLE render (clips time-fitted, code-drawn HUD plates and cards), probe, strip,
              captions (Pillow PNG overlays: this ffmpeg has no drawtext or subtitles)
- provenance  film/provenance.json, the credits block, cost_ledger.jsonl
- cli         the commands the style engine returns (packs/styles/genvideo/engine.py)

Phase 2 makes no provider calls: an AI beat's clip must already be in film/assets/clips/ (a fixture
or a clip made in an attended step). Phase 3 adds the providers and the reroll loop.
"""
from __future__ import annotations

import json
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PACK_DIR = REPO_ROOT / "packs" / "styles" / "genvideo"
ARCHETYPES = ("waterline_cross_section", "grounded_site_realism", "tabletop_analogy", "failure_physics",
              "scale_comparison", "hud_stat_card", "archival_recreation")
TIERS = ("hero", "i2v", "hud")
FPS = 30


class GenVideoError(RuntimeError):
    pass


def pack(path: Path | None = None) -> dict:
    return tomllib.loads(((path or PACK_DIR) / "pack.toml").read_text())


def load_script(project: Path) -> dict:
    path = Path(project) / "script.json"
    if not path.is_file():
        raise GenVideoError(f"no {path}: write the script first (/yt-script), then link it into film/")
    try:
        return json.loads(path.read_text())
    except ValueError as e:
        raise GenVideoError(f"{path} is not valid JSON: {e}") from None


def lines(script: dict) -> list[dict]:
    """Every line of every take, in order."""
    out = []
    for take in script.get("takes", []):
        out += take.get("lines", [])
    return out


def load_timing(project: Path) -> dict:
    path = Path(project) / "audio" / "timing.json"
    if not path.is_file():
        raise GenVideoError(f"no {path}: build the narration first "
                            "(python -m pipeline.genvideo.cli timing --project film)")
    return json.loads(path.read_text())


def parse_size(size: str) -> tuple[int, int]:
    w, _, h = size.lower().partition("x")
    return int(w), int(h)
