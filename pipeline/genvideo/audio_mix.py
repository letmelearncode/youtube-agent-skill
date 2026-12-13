"""Sound for genvideo (spec §6.2): shot-synced SFX, a ducked tension bed, -13 LUFS master.

Every sound is made in code with ffmpeg's generators (no sample library, no licence to track):
each cue name in SFX below is an ffmpeg source graph, rendered once into film/audio/sfx/<name>.wav.
A line's `sfx_cue` ({"cue", "at": start | mid | end | word:<w> | seconds into the line,
"gain_db"}) is resolved against timing.json into film/sfx_cues.json (the plugin's format:
{duration, cues: [{type, t, gain}]}). The bed (script `audio_bed.bed_id`) is high-passed at 40 Hz
and ducked under the voice by a sidechain compressor keyed on the narration. The sum is brought
to I=-13 LUFS under TP=-1 dBTP by gain and a limiter in measured passes, LRA=7 (genvideo's target; documentary and motion2d keep
-14). A re-run with the same script, timing and cues keeps the mix it made (audio/mix.json).
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path

from pipeline.genvideo import GenVideoError, lines

TARGET_LUFS = -13.0
TRUE_PEAK = -1.0
LRA = 7.0
RATE = 48000
SFX = {
    "whoosh": "anoisesrc=d=0.6:c=pink:a=0.6,highpass=f=300,lowpass=f=5000,afade=t=in:d=0.3,afade=t=out:st=0.3:d=0.3",
    "whoosh_whip": "anoisesrc=d=0.35:c=pink:a=0.7,highpass=f=600,afade=t=in:d=0.15,afade=t=out:st=0.15:d=0.2",
    "impact_boom": "aevalsrc=0.9*sin(2*PI*55*t)*exp(-5*t)+0.3*sin(2*PI*110*t)*exp(-9*t):d=1.2",
    "sub_drop": "aevalsrc=0.8*sin(2*PI*(70-35*t)*t)*exp(-1.8*t):d=1.6",
    "tick_counter": "aevalsrc=0.6*sin(2*PI*2200*t)*exp(-90*t):d=0.08",
    "metal_stress": "aevalsrc=0.35*sin(2*PI*180*t+3*sin(2*PI*7*t))*exp(-1.4*t)+0.2*sin(2*PI*271*t)*exp(-2*t):d=1.6",
    "water_submerge": "anoisesrc=d=1.2:c=brown:a=0.8,lowpass=f=500,afade=t=in:d=0.2,afade=t=out:st=0.6:d=0.6",
    "paper_snap": "anoisesrc=d=0.07:c=white:a=0.8,highpass=f=2000,afade=t=out:st=0.02:d=0.05",
}
BEDS = {
    "tension_pulse_01": "aevalsrc=0.22*sin(2*PI*48*t)*(0.6+0.4*sin(2*PI*2*t))+0.08*sin(2*PI*96*t):d={d}",
    "drone_01": "aevalsrc=0.15*sin(2*PI*65*t)+0.1*sin(2*PI*97.5*t)+0.05*sin(2*PI*130*t):d={d}",
}


def _run(cmd, run=subprocess.run):
    r = run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise GenVideoError(f"ffmpeg failed: {' '.join(cmd[:6])} ... {r.stderr.strip()[-400:]}")
    return r


def sfx_file(project: Path, name: str, run=subprocess.run) -> Path:
    if name not in SFX:
        raise GenVideoError(f"unknown sfx cue {name!r}; one of {', '.join(sorted(SFX))}")
    out = Path(project) / "audio" / "sfx" / f"{name}.wav"
    if not out.is_file():
        out.parent.mkdir(parents=True, exist_ok=True)
        _run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", SFX[name], "-ar", str(RATE), "-ac", "1", str(out)], run)
    return out


def word_time(seg: dict, word: str) -> float:
    """When a word is spoken in a segment, by its share of the line's letters (as motion2d's doc.W)."""
    vo = str(seg.get("vo") or "").lower()
    i = vo.find(word.lower())
    if i < 0:
        raise GenVideoError(f"sfx cue word {word!r} is not in line {seg['id']}: {seg.get('vo')!r}")
    letters = len(re.sub(r"[^\w]", "", vo)) or 1
    before = len(re.sub(r"[^\w]", "", vo[:i]))
    return float(seg["start"]) + (float(seg["end"]) - float(seg["start"])) * before / letters


def resolve_cues(script: dict, timing: dict) -> dict:
    segs = {int(s["id"]): s for s in timing["segments"]}
    cues = []
    for ln in lines(script):
        raw = ln.get("sfx_cue")
        for c in ([raw] if isinstance(raw, dict) else raw or []):
            seg = segs.get(int(ln["id"]))
            if seg is None:
                raise GenVideoError(f"line {ln['id']} has an sfx_cue but no narration segment")
            at = c.get("at", "start")
            if isinstance(at, (int, float)):
                t = float(seg["start"]) + float(at)
            elif at == "start":
                t = float(seg["start"])
            elif at == "mid":
                t = (float(seg["start"]) + float(seg["end"])) / 2
            elif at == "end":
                t = float(seg["end"])
            elif isinstance(at, str) and at.startswith("word:"):
                t = word_time(seg, at[5:])
            else:
                raise GenVideoError(f"line {ln['id']}: sfx_cue at must be start, mid, end, word:<w> or seconds")
            if c.get("cue") not in SFX:
                raise GenVideoError(f"line {ln['id']}: unknown sfx cue {c.get('cue')!r}; one of {', '.join(sorted(SFX))}")
            gain = 10 ** (float(c.get("gain_db", -6.0)) / 20)
            cues.append({"type": c["cue"], "t": round(max(0.0, t), 3), "gain": round(gain, 3)})
    return {"duration": float(timing["total_duration"]), "cues": sorted(cues, key=lambda c: c["t"]), "room_tone": []}


def _loudnorm_measure(path: Path, run=subprocess.run) -> dict:
    r = _run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af",
              f"loudnorm=I={TARGET_LUFS}:TP={TRUE_PEAK}:LRA={LRA}:print_format=json", "-f", "null", "-"], run)
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr, re.S)
    if not m:
        raise GenVideoError("loudnorm printed no measurement")
    return json.loads(m.group(0))


# the limiter runs at 4x the rate, so its sample peaks track true peaks (the first Short's SFX had
# 2 dB of inter-sample overshoot over a 0 dBFS sample peak); half a dB of margin covers the AAC encode
LIMIT_DB = TRUE_PEAK - 0.5


def _gain_chain(gain_db: float) -> str:
    return (f"volume={gain_db:.2f}dB,aresample={RATE * 4},alimiter=limit={10 ** (LIMIT_DB / 20):.4f}:"
            f"attack=5:release=60:level=false,aresample={RATE}")


def _normalise(raw: Path, out: Path, run=subprocess.run) -> None:
    """raw -> out at TARGET_LUFS with peaks under TRUE_PEAK.

    loudnorm's linear mode cannot raise a mix whose peaks are already near 0 dBFS, so it fell short
    (-14 LUFS, -0.2 dBTP on the first Short). Here a gain plus a limiter does the lifting; the
    limiter takes a little loudness back, so up to four measured passes correct the gain until it is within 0.2 LU.
    """
    tmp = raw.with_name(raw.stem + "_lim.wav")
    gain = TARGET_LUFS - float(_loudnorm_measure(raw, run)["input_i"])
    for _ in range(4):
        _run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-af", _gain_chain(gain), str(tmp)], run)
        miss = TARGET_LUFS - float(_loudnorm_measure(tmp, run)["input_i"])
        if abs(miss) <= 0.2:
            break
        gain += miss
    _run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-af", _gain_chain(gain), "-c:a", "aac",
          "-b:a", "256k", str(out)], run)
    tmp.unlink(missing_ok=True)


def mix(project: Path, script: dict, timing: dict, run=subprocess.run) -> Path:
    project = Path(project)
    audio = project / "audio"
    narration = audio / "narration.m4a"
    if not narration.is_file():
        raise GenVideoError(f"no {narration}: build the narration first (cli timing)")
    cue_doc = resolve_cues(script, timing)
    (project / "sfx_cues.json").write_text(json.dumps(cue_doc, indent=1) + "\n")
    bed = (script.get("audio_bed") or {}).get("bed_id")
    duck = float((script.get("audio_bed") or {}).get("duck_db", -16.0))
    if bed is not None and bed not in BEDS:
        raise GenVideoError(f"unknown audio_bed {bed!r}; one of {', '.join(sorted(BEDS))}")
    key = hashlib.sha256(json.dumps([cue_doc, bed, duck, timing, narration.stat().st_size],
                                    sort_keys=True).encode()).hexdigest()[:16]
    out, stamp = audio / "mix.m4a", audio / "mix.json"
    if out.is_file() and stamp.is_file() and json.loads(stamp.read_text()).get("key") == key:
        return out
    total = float(timing["total_duration"])
    inputs = ["-i", str(narration)]
    parts = ["[0:a]aresample=48000,aformat=channel_layouts=mono,asplit=2[voice][key]"]
    mixes = ["[voice]"]
    n = 1
    if bed:
        inputs += ["-f", "lavfi", "-i", BEDS[bed].format(d=total)]
        parts.append(f"[{n}:a]highpass=f=40,volume={10 ** (duck / 20):.4f}[bedq];"
                     f"[bedq][key]sidechaincompress=threshold=0.04:ratio=4:attack=15:release=250[bed]")
        mixes.append("[bed]")
        n += 1
    else:
        parts.append("[key]anullsink")
    for i, c in enumerate(cue_doc["cues"]):
        inputs += ["-i", str(sfx_file(project, c["type"], run))]
        ms = int(round(c["t"] * 1000))
        parts.append(f"[{n}:a]volume={c['gain']},adelay={ms}|{ms}[s{i}]")
        mixes.append(f"[s{i}]")
        n += 1
    parts.append("".join(mixes) + f"amix=inputs={len(mixes)}:normalize=0:duration=first,atrim=0:{total}[sum]")
    raw = audio / "mix_raw.wav"
    _run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", ";".join(parts), "-map", "[sum]",
          "-ar", str(RATE), str(raw)], run)
    _normalise(raw, out, run)
    raw.unlink(missing_ok=True)
    stamp.write_text(json.dumps({"key": key, "target_lufs": TARGET_LUFS, "true_peak": TRUE_PEAK}) + "\n")
    return out
