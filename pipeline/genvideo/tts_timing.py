"""Narration for genvideo (spec §6.1 item 5): one WAV per line -> narration.m4a + timing.json.

The cinematic plugin's split_takes.py and build_narration.py keep documentary gaps; a Short needs
tight ones. Here each line's WAV is film/audio/lines/seg<id>.wav (made by `synthesize`, which runs
pipeline.voice.gemini_tts per line, or put there by hand), the lines are joined with 0.15 s of
silence inside a scene and 0.40 s at a scene change, and film/audio/timing.json gets
{total_duration, segments: [{id, scene, vo, caption, start, end}]} in the documentary format, so
every reader of timing.json works unchanged.

`synthesize` is the only step that calls the TTS API; it is never run by overnight or by tests.
"""
from __future__ import annotations

import json
import subprocess
import wave
from pathlib import Path

from pipeline.genvideo import REPO_ROOT, GenVideoError, lines

GAP = 0.15
GAP_SCENE = 0.40
LEAD_IN = 0.10
TAIL = 0.40
RATE = 48000


def line_wav(project: Path, lid: int) -> Path:
    return Path(project) / "audio" / "lines" / f"seg{int(lid):02d}.wav"


def wav_seconds(path: Path) -> float:
    with wave.open(str(path)) as w:
        return w.getnframes() / float(w.getframerate())


def synthesize(project: Path, script: dict, language: str, run=subprocess.run, python: str = "python") -> list[Path]:
    """Run gemini_tts once per line (presentation short): a live API call per line."""
    out = []
    for ln in lines(script):
        text = str(ln.get("spoken") or ln.get("text") or "").strip()
        dest = line_wav(project, ln["id"])
        dest.parent.mkdir(parents=True, exist_ok=True)
        txt = dest.with_suffix(".txt")
        txt.write_text(text + "\n")
        cmd = [python, "-m", "pipeline.voice.gemini_tts", str(txt), str(dest), "--language", language,
               "--presentation", "short", "--mode", "take"]
        if ln.get("style"):
            cmd += ["--style", str(ln["style"])]
        r = run(cmd, cwd=str(REPO_ROOT))
        if getattr(r, "returncode", 0) != 0:
            raise GenVideoError(f"gemini_tts failed on line {ln['id']}")
        out.append(dest)
    (Path(project) / "audio" / "tts.json").write_text(json.dumps(
        {"engine": "gemini_tts", "language": language, "lines": [p.name for p in out]}, indent=1) + "\n")
    return out


def build(project: Path, script: dict, run=subprocess.run) -> dict:
    """Join the line WAVs with tight gaps into narration.m4a and write timing.json."""
    project = Path(project)
    audio = project / "audio"
    ls = lines(script)
    missing = [str(line_wav(project, ln["id"])) for ln in ls if not line_wav(project, ln["id"]).is_file()]
    if missing:
        raise GenVideoError("no narration WAV for: " + ", ".join(missing)
                            + " (run: python -m pipeline.genvideo.cli tts --project film, or place them by hand)")
    segs, inputs, filters = [], [], []
    t = LEAD_IN
    prev_scene = None
    for i, ln in enumerate(ls):
        scene = ln.get("scene") or ln.get("shot_archetype")
        if i:
            t += GAP_SCENE if scene != prev_scene else GAP
        path = line_wav(project, ln["id"])
        d = wav_seconds(path)
        vo = str(ln.get("spoken") or ln.get("text") or "")
        segs.append({"id": int(ln["id"]), "scene": scene, "vo": vo, "caption": str(ln.get("text") or vo),
                     "start": round(t, 3), "end": round(t + d, 3), "duration": round(d, 3)})
        inputs += ["-i", str(path)]
        filters.append(f"[{i}:a]aresample={RATE},aformat=channel_layouts=mono,"
                       f"adelay={int(round(t * 1000))}|{int(round(t * 1000))}[a{i}]")
        t += d
        prev_scene = scene
    total = round(t + TAIL, 3)
    mix = "".join(f"[a{i}]" for i in range(len(ls)))
    graph = ";".join(filters) + f";{mix}amix=inputs={len(ls)}:normalize=0,apad,atrim=0:{total}[out]"
    out = audio / "narration.m4a"
    r = run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", graph, "-map", "[out]",
             "-ac", "1", "-ar", str(RATE), "-c:a", "aac", "-b:a", "192k", str(out)], capture_output=True, text=True)
    if r.returncode != 0:
        raise GenVideoError(f"ffmpeg could not join the narration: {r.stderr.strip()[-400:]}")
    timing = {"total_duration": total, "lead_in": LEAD_IN, "tail_out": TAIL, "segments": segs}
    (audio / "timing.json").write_text(json.dumps(timing, indent=1, ensure_ascii=False) + "\n")
    return timing
