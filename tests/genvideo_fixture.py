"""A tiny genvideo project for tests: three lines, sine-wave narration and ffmpeg test-pattern clips.

No provider is called: the clips are made by ffmpeg and marked "fixture" in assets/clips/manifest.json.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

SCRIPT = {
    "format_mode": "standalone_short",
    "aspect_ratio": "9:16",
    "language": "en-IN",
    "audio_bed": {"bed_id": "tension_pulse_01", "duck_db": -16.0},
    "takes": [{"lines": [
        {"id": 1, "scene": "open", "spoken": "The bridge was built to last a century.",
         "shot_archetype": "grounded_site_realism", "provider_tier": "i2v", "duration_hint_s": 3.0,
         "visual_prompt": "A long concrete bridge over a wide river at dawn, wide shot",
         "sfx_cue": {"cue": "whoosh", "at": "start", "gain_db": -8}},
        {"id": 2, "scene": "numbers", "spoken": "It cost eighteen thousand crore.", "typed": "Rs 18,000 crore", "sources": ["S1"],
         "shot_archetype": "hud_stat_card", "provider_tier": "hud", "duration_hint_s": 2.5, "beat": "numbers",
         "sfx_cue": {"cue": "impact_boom", "at": "word:eighteen", "gain_db": -6}},
        {"id": 3, "scene": "numbers", "spoken": "Then one pier began to sink.",
         "shot_archetype": "archival_recreation", "provider_tier": "i2v", "duration_hint_s": 3.0,
         "visual_prompt": "A concrete pier tilting into muddy water, overcast light"},
    ]}],
}
LINE_SECONDS = {1: 2.4, 2: 1.8, 3: 2.0}
CLIP_SECONDS = {1: 2.6, 3: 1.2}        # line 1 slightly long (sped up), line 3 short (held)


def _ff(*args: str) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


def make(film: Path, *, clips: bool = True) -> Path:
    film.mkdir(parents=True, exist_ok=True)
    (film / "script.json").write_text(json.dumps(SCRIPT, indent=1, ensure_ascii=False))
    lines = film / "audio" / "lines"
    lines.mkdir(parents=True, exist_ok=True)
    for lid, secs in LINE_SECONDS.items():
        _ff("-f", "lavfi", "-i", f"sine=frequency={200 + 60 * lid}:sample_rate=48000:duration={secs}",
            "-af", "volume=0.3", str(lines / f"seg{lid:02d}.wav"))
    if clips:
        cdir = film / "assets" / "clips"
        cdir.mkdir(parents=True, exist_ok=True)
        for lid, secs in CLIP_SECONDS.items():
            _ff("-f", "lavfi", "-i", f"testsrc2=size=320x180:rate=30:duration={secs}",
                "-f", "lavfi", "-i", f"sine=frequency=1000:duration={secs}",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(cdir / f"{lid}.mp4"))
        (cdir / "manifest.json").write_text(json.dumps(
            {str(lid): {"kind": "fixture", "source": "ffmpeg testsrc2"} for lid in CLIP_SECONDS}))
    return film
