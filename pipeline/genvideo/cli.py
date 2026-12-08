"""genvideo commands, run in the pipeline venv: python -m pipeline.genvideo.cli <command> --project film

  validate    script.json against the schema, the blocklists and the caps (exit 1 on a problem)
  tts         one Gemini TTS call per line -> audio/lines/segNN.wav (a paid API call: attended only)
  timing      join the line WAVs -> audio/narration.m4a + audio/timing.json
  clips       check every AI beat has its clip in assets/clips/ (phase 3 makes them)
  mix         SFX cues + ducked bed + -13 LUFS -> sfx_cues.json, audio/mix.m4a
  provenance  provenance.json and the credits block
  render      --size WxH --out FILE [--t0 --t1 --audio]
  captions    --out FILE [--srt-only | --video FILE --audio FILE]
  probe       --times a,b,c --size WxH
  strip       --t0 --t1 --n --size
  items       --times a,b,c --size WxH   (one items_at JSON line per moment)
  fonts       copy the caption and label fonts into fonts/
  glyphs      every string genvideo draws has its glyphs (exit 1 if not)
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from pipeline.genvideo import GenVideoError, load_script, load_timing, pack, parse_size  # noqa: E402

DEFAULT_CAP_USD = 15.0


def _times(s: str) -> list[float]:
    return [float(v) for v in s.split(",") if v.strip()]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="genvideo")
    ap.add_argument("command")
    ap.add_argument("--project", required=True)
    ap.add_argument("--size", default="1080x1920")
    ap.add_argument("--out")
    ap.add_argument("--t0", type=float)
    ap.add_argument("--t1", type=float)
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--times", default="")
    ap.add_argument("--audio")
    ap.add_argument("--video")
    ap.add_argument("--srt-only", action="store_true")
    ap.add_argument("--language", default="en-IN")
    ap.add_argument("--cap-usd", type=float, default=DEFAULT_CAP_USD)
    a = ap.parse_args(argv)
    project = Path(a.project).resolve()
    from pipeline.genvideo import assemble, audio_mix, provenance, schema, tts_timing
    from pipeline.genvideo import timeline as TL
    try:
        if a.command == "validate":
            script = load_script(project)
            probs = schema.problems(script, pack(), a.cap_usd, script.get("language", a.language))
            for p in probs:
                print(f"FAIL {p}")
            if not probs:
                print(f"ok   script.json: estimated ${schema.estimate_cost(script, pack()):.2f} "
                      f"(cap ${a.cap_usd:.2f})")
            return 1 if probs else 0
        if a.command == "tts":
            if os.environ.get("GENVIDEO_NO_SPEND") == "1":
                raise GenVideoError("GENVIDEO_NO_SPEND=1: the TTS step calls a paid API; run it attended")
            script = load_script(project)
            tts_timing.synthesize(project, script, script.get("language", a.language), python=sys.executable)
            return 0
        if a.command == "timing":
            t = tts_timing.build(project, load_script(project))
            print(f"ok   narration {t['total_duration']:.2f}s, {len(t['segments'])} lines")
            return 0
        if a.command == "clips":
            script, timing = load_script(project), load_timing(project)
            missing = [b for b in TL.beats(script, timing, project / "assets" / "clips")
                       if b["tier"] != "hud" and not Path(b["clip"]).is_file()]
            for b in missing:
                print(f"FAIL line {b['id']}: no clip at {b['clip']} (make it in the attended clips step)")
            if not missing:
                print("ok   every AI beat has its clip")
            return 1 if missing else 0
        if a.command == "mix":
            out = audio_mix.mix(project, load_script(project), load_timing(project))
            print(f"ok   {out}")
            return 0
        if a.command == "provenance":
            doc = provenance.write(project, load_script(project))
            print(f"ok   provenance.json: {len(doc['assets'])} assets, ${doc['spent_usd']:.2f} spent")
            return 0
        if a.command == "render":
            if not a.out:
                raise GenVideoError("render needs --out")
            out = assemble.render(project, Path(a.out), parse_size(a.size), a.t0, a.t1, a.audio)
            print(f"ok   {out}")
            return 0
        if a.command == "captions":
            if not a.out:
                raise GenVideoError("captions needs --out")
            if not a.srt_only and (not a.video or not a.audio):
                raise GenVideoError("burning captions needs --video and --audio")
            out = assemble.captions(project, Path(a.out), a.srt_only, a.video, a.audio)
            print(f"ok   {out}")
            return 0
        if a.command == "probe":
            for p in assemble.probe(project, _times(a.times), parse_size(a.size)):
                print(p)
            return 0
        if a.command == "strip":
            if a.t0 is None or a.t1 is None:
                raise GenVideoError("strip needs --t0 and --t1")
            print(assemble.strip(project, a.t0, a.t1, a.n, parse_size(a.size)))
            return 0
        if a.command == "items":
            print(assemble.dumps(assemble.items(project, _times(a.times), parse_size(a.size))))
            return 0
        if a.command == "fonts":
            copied = assemble.ensure_fonts(project)
            print(f"ok   fonts/: {', '.join(copied) or 'already there'}")
            return 0
        if a.command == "glyphs":
            probs = assemble.glyph_problems(project)
            for p in probs:
                print(f"FAIL {p}")
            if not probs:
                print("ok   every string genvideo draws has its glyphs")
            return 1 if probs else 0
        print(f"unknown command {a.command!r}", file=sys.stderr)
        return 2
    except GenVideoError as e:
        print(f"genvideo {a.command}: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
