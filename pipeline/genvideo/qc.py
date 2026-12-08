"""genvideo quality control, keyframe approval gate, and bounded reroll loop (spec §8).

Stage A technical checks (ffprobe + Pillow) run locally at $0 cost on every generated clip.
No video clip call runs without an owner-approved keyframe hash in film/keyframes_approved.json,
no reroll loop ever exceeds `max_rerolls` (default 2 -> at most 3 attempts), and every paid call
checks the remaining episode budget against cost_ledger.jsonl via `providers.cached_call`.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import time
from pathlib import Path

from PIL import Image, ImageStat

from pipeline.evals.visuals import dead_band
from pipeline.genvideo import GenVideoError, lines, provenance
from pipeline.genvideo.providers import cached_call

KEYFRAMES_APPROVED = "keyframes_approved.json"
MAX_DEAD_BAND = 0.04
MIN_DURATION_RATIO = 0.85
MIN_LUMA_STD = 3.0
MIN_MOTION_DIFF = 0.5


def keyframe_hash(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_keyframe_approvals(project: Path) -> dict:
    path = Path(project) / KEYFRAMES_APPROVED
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text())
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def approve_keyframes(project: Path, script: dict, *, owner_words: str) -> Path:
    """Record the owner's approval of the current keyframe PNGs in film/keyframes_approved.json.

    owner_words is the owner's own message approving them, quoted exactly: a gate needs the owner's
    words, so an empty or missing quote is refused. Never called by overnight or qc itself.
    """
    if not isinstance(owner_words, str) or not owner_words.strip():
        raise GenVideoError("keyframe approval needs the owner's own words, quoted exactly "
                            "(cli approve-keyframes --owner-words \"...\")")
    project = Path(project)
    approved: dict[str, str] = {}
    for ln in lines(script):
        if ln.get("provider_tier", "i2v") == "hud":
            continue
        lid = int(ln["id"])
        kf = project / "assets" / "keyframes" / f"{lid}.png"
        if not kf.is_file():
            raise GenVideoError(f"cannot approve keyframes: missing {kf}")
        approved[str(lid)] = keyframe_hash(kf)
    out = project / KEYFRAMES_APPROVED
    out.write_text(json.dumps({
        "approved_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "owner_words": owner_words.strip(),
        "keyframes": approved,
    }, indent=1, ensure_ascii=False) + "\n")
    return out


def missing_keyframe_approvals(project: Path, script: dict) -> list[str]:
    """Return problems for every AI beat whose keyframe is missing or unapproved."""
    project = Path(project)
    doc = load_keyframe_approvals(project)
    table = doc.get("keyframes") if isinstance(doc.get("keyframes"), dict) else {}
    if not str(doc.get("owner_words") or "").strip():
        table = {}          # an approval that does not quote the owner does not count
    problems = []
    for ln in lines(script):
        if ln.get("provider_tier", "i2v") == "hud":
            continue
        lid = int(ln["id"])
        kf = project / "assets" / "keyframes" / f"{lid}.png"
        if not kf.is_file():
            problems.append(f"line {lid}: missing keyframe {kf}")
        elif table.get(str(lid)) != keyframe_hash(kf):
            problems.append(f"line {lid}: keyframe {kf.name} is not approved in {KEYFRAMES_APPROVED}")
    return problems


def _probe_video(clip: Path, run=subprocess.run) -> dict:
    r = run(["ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=width,height,nb_read_packets:format=duration",
             "-count_packets", "-of", "json", str(clip)],
            capture_output=True, text=True)
    if r.returncode != 0:
        raise GenVideoError(f"ffprobe failed on {clip}: {r.stderr.strip()[-300:]}")
    try:
        data = json.loads(r.stdout)
        stream = data["streams"][0]
        dur = float(data["format"]["duration"])
        return {
            "width": int(stream["width"]),
            "height": int(stream["height"]),
            "duration": dur,
            "packets": int(stream.get("nb_read_packets") or 1),
        }
    except (KeyError, IndexError, TypeError, ValueError) as e:
        raise GenVideoError(f"corrupt or unreadable video {clip}: {e}") from None


def _sample_frame(clip: Path, t: float, out: Path, run=subprocess.run) -> Image.Image:
    r = run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, t):.3f}", "-i", str(clip),
             "-frames:v", "1", str(out)], capture_output=True, text=True)
    if r.returncode != 0 or not out.is_file():
        raise GenVideoError(f"cannot decode frame at {t:.2f}s from {clip}")
    return Image.open(out).convert("RGB")


def _mean_diff(a: Image.Image, b: Image.Image) -> float:
    ga = a.convert("L").resize((90, 160), Image.BOX).tobytes()
    gb = b.convert("L").resize((90, 160), Image.BOX).tobytes()
    return sum(abs(x - y) for x, y in zip(ga, gb)) / max(1, len(ga))


def check_clip(clip: Path, expected_seconds: float, expected_size: tuple[int, int],
               run=subprocess.run) -> list[str]:
    """Deterministic Stage A checks on a generated clip; [] means pass."""
    clip = Path(clip)
    if not clip.is_file() or clip.stat().st_size == 0:
        return [f"missing or empty clip {clip.name}"]
    try:
        info = _probe_video(clip, run)
    except GenVideoError as e:
        return [str(e)]
    problems = []
    ew, eh = expected_size
    if eh > ew and info["height"] <= info["width"]:
        problems.append(f"wrong orientation {info['width']}x{info['height']} (expected portrait)")
    elif ew > eh and info["width"] <= info["height"]:
        problems.append(f"wrong orientation {info['width']}x{info['height']} (expected landscape)")
    if info["width"] < ew or info["height"] < eh:
        problems.append(f"resolution {info['width']}x{info['height']} below {ew}x{eh}")
    if info["packets"] <= 0:
        problems.append("no video packets")
    if expected_seconds > 0 and info["duration"] < MIN_DURATION_RATIO * expected_seconds:
        problems.append(f"duration {info['duration']:.2f}s < {MIN_DURATION_RATIO * expected_seconds:.2f}s")
    if problems:
        return problems

    tmp_dir = clip.parent / ".qc"
    tmp_dir.mkdir(exist_ok=True)
    dur = info["duration"]
    samples: list[Image.Image] = []
    for idx, frac in enumerate((0.15, 0.50, 0.85)):
        p = tmp_dir / f"{clip.stem}_{idx}.png"
        try:
            im = _sample_frame(clip, dur * frac, p, run)
        except GenVideoError as e:
            return [str(e)]
        finally:
            p.unlink(missing_ok=True)
        if dead_band(im) > MAX_DEAD_BAND:
            problems.append(f"letterbox/dead band {dead_band(im):.2f} > {MAX_DEAD_BAND:.2f}")
            break
        if ImageStat.Stat(im.convert("L")).stddev[0] < MIN_LUMA_STD:
            problems.append(f"solid/blank frame at {dur * frac:.2f}s")
            break
        samples.append(im)
    if not problems and len(samples) >= 2 and dur >= 0.5:
        if _mean_diff(samples[0], samples[-1]) < MIN_MOTION_DIFF:
            problems.append("frozen clip (zero motion between start and end)")
    return problems


def _prompt_for_attempt(prompt: str, attempt: int) -> str:
    if attempt == 0:
        return prompt
    return (f"{prompt}. Keep physical motion grounded and continuous; "
            "no watermarks, no gibberish text, no camera rigs or tripods.")


def generate_keyframes(project: Path, script: dict, still_provider, *,
                       size: str = "1080x1920", cap_usd: float = 15.0) -> dict[int, Path]:
    """Generate keyframe PNGs for all AI beats via cached_call."""
    project = Path(project)
    kf_dir = project / "assets" / "keyframes"
    kf_dir.mkdir(parents=True, exist_ok=True)
    clips_dir = project / "assets" / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = clips_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.is_file() else {}
    out: dict[int, Path] = {}
    for ln in lines(script):
        if ln.get("provider_tier", "i2v") == "hud":
            continue
        lid = int(ln["id"])
        dest = kf_dir / f"{lid}.png"
        res = cached_call(project, still_provider, "still", line=lid,
                          prompt=str(ln["visual_prompt"]), size=size, out=dest, cap_usd=cap_usd)
        entry = manifest.get(str(lid), {})
        entry["keyframe_model"] = res["model"]
        manifest[str(lid)] = entry
        out[lid] = dest
    manifest_path.write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n")
    return out


def generate_clips(project: Path, script: dict, *, i2v_provider, hero_provider=None,
                   size: str = "1080x1920", cap_usd: float = 15.0, max_rerolls: int = 2,
                   clip_seconds: float = 8.0, require_keyframe_approval: bool = True,
                   qc_fn=check_clip) -> dict[int, Path]:
    """Generate and QC-verify all AI clips with bounded rerolls and budget enforcement."""
    project = Path(project)
    if require_keyframe_approval:
        probs = missing_keyframe_approvals(project, script)
        if probs:
            raise GenVideoError("keyframes not approved: " + "; ".join(probs))
    ew, eh = (int(v) for v in size.lower().split("x"))
    clips_dir = project / "assets" / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = clips_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.is_file() else {}
    out: dict[int, Path] = {}
    for ln in lines(script):
        tier = ln.get("provider_tier", "i2v")
        if tier == "hud":
            continue
        lid = int(ln["id"])
        kf = project / "assets" / "keyframes" / f"{lid}.png"
        keyframe = kf if kf.is_file() else None
        dest = clips_dir / f"{lid}.mp4"
        base_prompt = str(ln["visual_prompt"])
        expected_s = float(ln.get("duration_hint_s") or clip_seconds)
        last_probs: list[str] = []
        passed = False
        used_meta: dict = {}
        used_prompt = base_prompt
        attempts_used = 0
        for attempt in range(max_rerolls + 1):
            attempts_used = attempt + 1
            prov = (hero_provider or i2v_provider) if (tier == "hero" or (attempt >= 1 and hero_provider)) else i2v_provider
            used_prompt = _prompt_for_attempt(base_prompt, attempt)
            used_meta = cached_call(project, prov, "clip", line=lid, prompt=used_prompt,
                                    size=size, out=dest, cap_usd=cap_usd, keyframe=keyframe,
                                    seconds=clip_seconds, attempt=attempt)
            last_probs = qc_fn(dest, expected_s, (ew, eh))
            if not last_probs:
                passed = True
                break
        if not passed:
            dest.unlink(missing_ok=True)
            spent = provenance.ledger_total(project)
            raise GenVideoError(
                f"line {lid}: failed QC after {attempts_used} attempts ({'; '.join(last_probs)}); "
                f"${spent:.2f} spent so far"
            )
        entry = manifest.get(str(lid), {})
        entry.update({
            "kind": "ai_video" if used_meta["model"] != "dryrun" else "fixture",
            "model": used_meta["model"],
            "prompt_sha256": hashlib.sha256(used_prompt.encode()).hexdigest(),
            "cost_usd": used_meta["cost_usd"],
            "attempts": attempts_used,
            "qc_pass": True,
        })
        manifest[str(lid)] = entry
        out[lid] = dest
    manifest_path.write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n")
    return out
