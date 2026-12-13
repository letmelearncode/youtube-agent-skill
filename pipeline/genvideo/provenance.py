"""Provenance for genvideo (spec §9): what is synthetic, where it came from, and what it cost.

- film/assets/clips/manifest.json: one entry per clip, written by whoever made it (the provider
  step in phase 3, or by hand for a fixture): {"<id>": {"kind": "ai_video" | "fixture" | "stock",
  "model", "prompt_sha256", "cost_usd", "source"}}. A clip with no entry is recorded as ai_video:
  unknown origin discloses rather than guesses.
- film/audio/tts.json (tts_timing.synthesize): the narration is ai_tts.
- film/cost_ledger.jsonl: one JSON line per paid call (append_ledger), never rewritten.

`write` regenerates film/provenance.json ({"assets": [...]}, the file Episode.uses_synthetic_media
reads) and the genvideo block of film/credits.md, between marker lines.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from pipeline.genvideo import lines

BEGIN, END = "<!-- genvideo:begin -->", "<!-- genvideo:end -->"


def append_ledger(project: Path, entry: dict) -> None:
    rec = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), **entry}
    with (Path(project) / "cost_ledger.jsonl").open("a") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def ledger_total(project: Path) -> float:
    path = Path(project) / "cost_ledger.jsonl"
    if not path.is_file():
        return 0.0
    return round(sum(float(json.loads(ln).get("cost_usd", 0.0)) for ln in path.read_text().splitlines() if ln.strip()), 4)


def assets(project: Path, script: dict) -> list[dict]:
    project = Path(project)
    clips = project / "assets" / "clips"
    manifest = {}
    if (clips / "manifest.json").is_file():
        manifest = json.loads((clips / "manifest.json").read_text())
    out = []
    for ln in lines(script):
        tier = ln.get("provider_tier", "i2v")
        lid = ln.get("id")
        if tier == "hud":
            out.append({"line": lid, "file": None, "kind": "code", "what": "hud plate drawn in code"})
            continue
        m = manifest.get(str(lid), {})
        out.append({"line": lid, "file": f"assets/clips/{lid}.mp4", "kind": m.get("kind", "ai_video"),
                    "model": m.get("model"), "prompt_sha256": m.get("prompt_sha256"),
                    "cost_usd": m.get("cost_usd"), "source": m.get("source")})
        if m.get("keyframe_model"):
            out.append({"line": lid, "file": f"assets/keyframes/{lid}.png", "kind": "ai_image",
                        "model": m["keyframe_model"]})
    tts = project / "audio" / "tts.json"
    if tts.is_file():
        t = json.loads(tts.read_text())
        out.append({"line": None, "file": "audio/narration.m4a", "kind": "ai_tts", "model": t.get("engine"),
                    "language": t.get("language")})
    out.append({"line": None, "file": "audio/sfx/", "kind": "code", "what": "sound effects and bed made in code"})
    return out


def credits_block(recs: list[dict]) -> str:
    models = sorted({r["model"] for r in recs if r["kind"] == "ai_video" and r.get("model")})
    lines_ = [BEGIN]
    if any(r["kind"] == "ai_video" for r in recs):
        lines_.append("Video: AI-generated" + (f" ({', '.join(models)})" if models else "") +
                      ". Scenes are illustrations, not real footage.")
    if any(r["kind"] == "ai_tts" for r in recs):
        lines_.append("Voice: synthetic (Gemini TTS).")
    if any(r["kind"] == "fixture" for r in recs):
        lines_.append("Test footage: made in code for the pipeline's tests.")
    lines_.append("Sound effects and music bed: made in code.")
    lines_.append(END)
    return "\n".join(lines_)


def write(project: Path, script: dict) -> dict:
    project = Path(project)
    recs = assets(project, script)
    doc = {"style": "genvideo", "assets": recs, "spent_usd": ledger_total(project)}
    (project / "provenance.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n")
    path = project / "credits.md"
    text = path.read_text() if path.is_file() else ""
    block = credits_block(recs)
    if BEGIN in text and END in text:
        head, rest = text.split(BEGIN, 1)
        text = head + block + rest.split(END, 1)[1]
    else:
        text = (text.rstrip() + "\n\n" if text.strip() else "") + block + "\n"
    path.write_text(text)
    return doc
