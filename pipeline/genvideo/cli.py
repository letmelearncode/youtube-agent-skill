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
  keyframes          one still per AI beat -> assets/keyframes/, contact sheet out/probe/keyframes.jpg
  approve-keyframes  --owner-words "<the owner's message, quoted exactly>" -> keyframes_approved.json
  make-clips         animate the approved keyframes, QC each clip, bounded rerolls -> assets/clips/
                     keyframes and make-clips are paid: they need --approved-usd <the amount the owner
                     confirmed>, or --provider dryrun for a free rehearsal. Never under GENVIDEO_NO_SPEND=1.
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
from pipeline.genvideo import schema  # noqa: E402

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
    ap.add_argument("--approved-usd", type=float, help="paid steps: the amount the owner confirmed")
    ap.add_argument("--provider", choices=("gemini", "dryrun"), default="gemini")
    ap.add_argument("--owner-words", help="approve-keyframes: the owner's own words, quoted exactly")
    ap.add_argument("--config", help="path to config.toml")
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
        if a.command in ("keyframes", "make-clips"):
            return _paid(a, project)
        if a.command == "approve-keyframes":
            from pipeline.genvideo import qc
            out = qc.approve_keyframes(project, load_script(project), owner_words=a.owner_words or "")
            print(f"ok   {out}")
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


def _cap(a, cfg) -> float:
    """The spend cap for a paid step: the smaller of the config cap and the amount the owner confirmed."""
    if a.provider == "dryrun":
        return cfg.genvideo_cost_cap_usd
    if os.environ.get("GENVIDEO_NO_SPEND") == "1":
        raise GenVideoError(f"GENVIDEO_NO_SPEND=1: {a.command} calls a paid API; run it attended")
    if a.approved_usd is None or a.approved_usd <= 0:
        raise GenVideoError(f"{a.command} spends money: pass --approved-usd <the amount the owner confirmed>, "
                            "or --provider dryrun to rehearse for free")
    return min(cfg.genvideo_cost_cap_usd, a.approved_usd)


def _providers(a, cfg) -> dict:
    """{"still", "i2v", "hero"} providers from the pack's [models] and [rates]."""
    from pipeline.genvideo import providers as P
    if a.provider == "dryrun":
        d = P.DryRunProvider()
        return {"still": d, "i2v": d, "hero": d}
    pk = pack()
    models, rates = pk.get("models", {}), pk.get("rates", {})
    key = P.api_key(cfg.config_dir)
    return {"still": P.GeminiStillProvider(key, models["still"], rates.get("still", 0.0)),
            "i2v": P.VeoProvider(key, models["i2v"], rates.get(models["i2v"], 0.0)),
            "hero": P.VeoProvider(key, models["hero"], rates.get(models["hero"], 0.0))}


def _contact_sheet(paths: list[Path], out: Path) -> Path:
    from PIL import Image
    ims = [Image.open(p).convert("RGB") for p in paths]
    w = 270
    ims = [im.resize((w, int(im.height * w / im.width))) for im in ims]
    h = max(im.height for im in ims)
    cols = 4
    rows = (len(ims) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * w, rows * h), (0, 0, 0))
    for i, im in enumerate(ims):
        sheet.paste(im, ((i % cols) * w, (i // cols) * h))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, quality=88)
    return out


def _paid(a, project: Path) -> int:
    from pipeline.config import load_config
    from pipeline.genvideo import provenance, qc
    cfg = load_config(Path(a.config) if a.config else None)
    cap = _cap(a, cfg)
    script = load_script(project)
    probs = schema.problems(script, pack(), cap, script.get("language", a.language)) \
        if a.provider != "dryrun" else []
    if probs:
        for p in probs:
            print(f"FAIL {p}")
        return 1
    prov = _providers(a, cfg)
    if a.command == "keyframes":
        made = qc.generate_keyframes(project, script, prov["still"], size=a.size, cap_usd=cap)
        sheet = _contact_sheet([made[k] for k in sorted(made)], project / "out" / "probe" / "keyframes.jpg")
        print(f"ok   {len(made)} keyframes; review {sheet}, then record the owner's approval "
              "with approve-keyframes --owner-words")
    else:
        pk = pack()
        made = qc.generate_clips(project, script, i2v_provider=prov["i2v"], hero_provider=prov["hero"],
                                 size=a.size, cap_usd=cap, max_rerolls=cfg.genvideo_max_rerolls,
                                 clip_seconds=float(pk.get("clip_seconds", 8.0)))
        print(f"ok   {len(made)} clips passed QC")
    provenance.write(project, script)
    print(f"     spent so far: ${provenance.ledger_total(project):.2f} (cap ${cap:.2f})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
