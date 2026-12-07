"""Cloned-voice fallback: ElevenLabs narration takes for a week the owner cannot record.

Reads the episode's script.json, sends each take's spoken text (lines joined by a
blank line) to ElevenLabs, converts the audio with ffmpeg to 48 kHz mono WAV at
film/audio/takes/<take>.wav, then sets the episode voice to "clone" (which turns
on the synthetic-media disclosure on upload). All takes succeed or none are
written and the voice is unchanged. Needs state script_approved, config
elevenlabs_voice_id, and the key (env ELEVENLABS_API_KEY or
<config_dir>/elevenlabs.key).

    python -m pipeline.voice.clone --episode SLUG [--dry-run] [--config PATH]

--dry-run prints each take with its character count and makes no request.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import requests

from pipeline.config import Config, load_config
from pipeline.doctor import elevenlabs_key
from pipeline.episode import Episode, EpisodeError

URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
MODEL_ID = "eleven_multilingual_v2"
TIMEOUT = 120  # seconds per request
TAKES_REL = Path("film/audio/takes")


def takes_text(script: dict) -> dict[str, str]:
    """Take name -> its lines' spoken text joined with a blank line."""
    return {t["take"]: "\n\n".join(ln["spoken"] for ln in t["lines"]) for t in script["takes"]}


def _load_script(ep: Episode) -> dict:
    path = ep.folder / "script.json"
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError) as e:
        raise EpisodeError(f"cannot read {path}: {e}") from None


def _to_wav(audio: bytes, dest: Path) -> None:
    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", "pipe:0", "-ar", "48000", "-ac", "1",
         "-c:a", "pcm_s16le", "-f", "wav", str(dest)],
        input=audio, capture_output=True)
    if proc.returncode != 0:
        raise EpisodeError(f"ffmpeg could not convert the audio: "
                           f"{proc.stderr.decode(errors='replace').strip()[:200]}")


def synthesize(ep: Episode, cfg: Config, session=None, dry_run: bool = False) -> list[Path]:
    if ep.state != "script_approved":
        raise EpisodeError(f"clone takes need state script_approved (Gate 1), "
                           f"but {ep.folder.name} is {ep.state}")
    voice_id = cfg.elevenlabs_voice_id
    if not voice_id:
        raise EpisodeError("no ElevenLabs voice id: set elevenlabs_voice_id in config.toml")
    key = elevenlabs_key(cfg)
    if not key:
        raise EpisodeError(f"no ElevenLabs key: set env ELEVENLABS_API_KEY "
                           f"or write it to {cfg.config_dir / 'elevenlabs.key'}")
    texts = takes_text(_load_script(ep))
    if not texts:
        raise EpisodeError(f"{ep.folder / 'script.json'} has no takes")
    outdir = ep.folder / TAKES_REL
    paths = [outdir / f"{name}.wav" for name in texts]
    if dry_run:
        for name, text in texts.items():
            print(f"{name}: {len(text)} characters")
        return paths

    session = session or requests.Session()
    audio: dict[str, bytes] = {}
    for name, text in texts.items():
        try:
            resp = session.post(URL.format(voice_id=voice_id),
                                headers={"xi-api-key": key, "Accept": "audio/mpeg"},
                                json={"text": text, "model_id": MODEL_ID}, timeout=TIMEOUT)
        except requests.RequestException as e:
            raise EpisodeError(f"ElevenLabs request for take {name} failed: "
                               f"{type(e).__name__}") from None
        if not 200 <= resp.status_code < 300:
            raise EpisodeError(f"ElevenLabs returned {resp.status_code} for take {name}: "
                               f"{(resp.text or '')[:120]!r}")
        audio[name] = resp.content

    # Convert everything into a scratch dir first so a failure leaves no partial takes.
    outdir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=outdir, prefix=".clone-") as tmp:
        staged = []
        for name, data in audio.items():
            part = Path(tmp) / f"{name}.wav"
            _to_wav(data, part)
            staged.append(part)
        for part, dest in zip(staged, paths):
            os.replace(part, dest)
    ep.set_voice("clone")
    return paths


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m pipeline.voice.clone",
                                 description=__doc__.split("\n")[0])
    ap.add_argument("--episode", required=True, help="slug or folder name")
    ap.add_argument("--dry-run", action="store_true", help="print take sizes, make no request")
    ap.add_argument("--config", help="path to config.toml")
    args = ap.parse_args(argv)
    cfg = load_config(Path(args.config) if args.config else None)
    try:
        ep = Episode.load(cfg, args.episode)
        paths = synthesize(ep, cfg, dry_run=args.dry_run)
    except EpisodeError as e:
        print(" ".join(str(e).split()))
        return 1
    for p in paths:
        print(p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
