"""genvideo providers (spec §2, §4 step 3-4, §8.2): keyframe stills and video clips.

Every paid call goes through `cached_call`, which:
- keys the result by SHA-256 of (provider, model, prompt, keyframe bytes, seconds, size, attempt), so an
  unchanged beat never bills twice (film/assets/cache/<key>.<ext>);
- refuses any cache miss when GENVIDEO_NO_SPEND=1 (overnight and every dry run set it);
- refuses a call that would take the episode's spend (cost_ledger.jsonl) past the cap;
- appends every paid call to cost_ledger.jsonl.

Providers:
- DryRunProvider     ffmpeg test pattern / Pillow still, $0: tests and rehearsals.
- VeoProvider        Gemini API predictLongRunning (Veo 3.1), image-to-video or text-to-video.
- GeminiStillProvider Gemini API generateContent with an IMAGE response (the keyframes).

The two live providers take `opener` (urllib's urlopen by default) so tests replace the network.
The API key is read by `api_key` from GEMINI_API_KEY or <config_dir>/gemini.key; it is sent only in
the x-goog-api-key header and never printed or written anywhere. Model IDs and request fields follow
the Gemini API docs as of 2026-12; confirm them before the first paid run (pack.toml [models]).
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path

from pipeline.genvideo import GenVideoError, provenance

API = "https://generativelanguage.googleapis.com/v1beta"


class SpendRefused(GenVideoError):
    """A paid call that the no-spend flag or the budget cap does not allow."""


def no_spend() -> bool:
    return os.environ.get("GENVIDEO_NO_SPEND") == "1"


def api_key(config_dir: Path) -> str:
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        f = Path(config_dir).expanduser() / "gemini.key"
        key = f.read_text().strip() if f.is_file() else ""
    if not key:
        raise GenVideoError("no Gemini key: set GEMINI_API_KEY or write it to <config_dir>/gemini.key")
    return key


def cache_key(provider: str, model: str, prompt: str, keyframe: Path | None, seconds: float,
              size: str, attempt: int = 0) -> str:
    h = hashlib.sha256()
    for part in (provider, model, prompt, f"{float(seconds):g}", size, str(attempt)):
        h.update(part.encode() + b"\0")
    h.update(Path(keyframe).read_bytes() if keyframe else b"")
    return h.hexdigest()


# ---------------------------------------------------------------- providers
class DryRunProvider:
    name = "dryrun"
    paid = False

    def __init__(self, model: str = "dryrun", run=subprocess.run):
        self.model, self.run = model, run

    def cost(self, kind: str, seconds: float = 0.0) -> float:
        return 0.0

    def clip(self, prompt: str, keyframe: Path | None, seconds: float, size: str, out: Path) -> dict:
        w, h = size.split("x")
        r = self.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                      f"testsrc2=size={w}x{h}:rate=30:duration={float(seconds):g}",
                      "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an", str(out)], capture_output=True, text=True)
        if r.returncode != 0:
            raise GenVideoError(f"dry-run clip failed: {r.stderr[-300:]}")
        return {"model": self.model}

    def still(self, prompt: str, size: str, out: Path) -> dict:
        from PIL import Image, ImageDraw
        w, h = (int(v) for v in size.split("x"))
        im = Image.new("RGB", (w, h), (40, 60, 90))
        ImageDraw.Draw(im).text((10, 10), prompt[:60], fill=(240, 240, 240))
        im.save(out)
        return {"model": self.model}


class _Gemini:
    paid = True

    def __init__(self, key: str, model: str, rate: float, opener=urllib.request.urlopen, sleep=time.sleep,
                 poll_s: float = 10.0, timeout_s: float = 600.0):
        self._key, self.model, self.rate = key, model, float(rate)
        self.opener, self.sleep, self.poll_s, self.timeout_s = opener, sleep, poll_s, timeout_s

    def _call(self, url: str, body: dict | None = None) -> dict:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method="POST" if data else "GET",
                                     headers={"x-goog-api-key": self._key, "Content-Type": "application/json"})
        try:
            with self.opener(req) as resp:
                return json.loads(resp.read().decode())
        except GenVideoError:
            raise
        except Exception as e:   # never echo the request: it carries the key header
            raise GenVideoError(f"{self.name} {self.model}: request failed: {type(e).__name__}: {e}") from None

    def _download(self, url: str, out: Path) -> None:
        req = urllib.request.Request(url, headers={"x-goog-api-key": self._key})
        try:
            with self.opener(req) as resp:
                out.write_bytes(resp.read())
        except GenVideoError:
            raise
        except Exception as e:   # never echo the request: it carries the key header
            raise GenVideoError(f"{self.name} {self.model}: download failed: {type(e).__name__}: {e}") from None


class VeoProvider(_Gemini):
    name = "veo"

    def cost(self, kind: str, seconds: float = 0.0) -> float:
        return round(self.rate * float(seconds), 4)

    def clip(self, prompt: str, keyframe: Path | None, seconds: float, size: str, out: Path) -> dict:
        w, h = (int(v) for v in size.split("x"))
        instance: dict = {"prompt": prompt}
        if keyframe:
            instance["image"] = {"bytesBase64Encoded": base64.b64encode(Path(keyframe).read_bytes()).decode(),
                                 "mimeType": "image/png"}
        params = {"aspectRatio": "9:16" if h > w else "16:9", "durationSeconds": int(round(seconds)),
                  "generateAudio": False, "personGeneration": "dont_allow", "sampleCount": 1}
        op = self._call(f"{API}/models/{self.model}:predictLongRunning",
                        {"instances": [instance], "parameters": params})
        name = op.get("name")
        waited = 0.0
        while not op.get("done"):
            if not name or waited >= self.timeout_s:
                raise GenVideoError(f"veo {self.model}: no result after {waited:.0f}s")
            self.sleep(self.poll_s)
            waited += self.poll_s
            op = self._call(f"{API}/{name}")
        if op.get("error"):
            raise GenVideoError(f"veo {self.model}: {op['error'].get('message', op['error'])}")
        resp = op.get("response", {})
        samples = (resp.get("generateVideoResponse") or resp).get("generatedSamples") or []
        if not samples:
            raise GenVideoError(f"veo {self.model}: the response has no video (filtered?)")
        video = samples[0].get("video", {})
        if video.get("bytesBase64Encoded"):
            out.write_bytes(base64.b64decode(video["bytesBase64Encoded"]))
        elif video.get("uri"):
            self._download(video["uri"], out)
        else:
            raise GenVideoError(f"veo {self.model}: the video has neither bytes nor a uri")
        return {"model": self.model}


class GeminiStillProvider(_Gemini):
    name = "gemini-still"

    def cost(self, kind: str, seconds: float = 0.0) -> float:
        return round(self.rate, 4)

    def still(self, prompt: str, size: str, out: Path) -> dict:
        w, h = (int(v) for v in size.split("x"))
        body = {"contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseModalities": ["IMAGE"],
                                     "imageConfig": {"aspectRatio": "9:16" if h > w else "16:9"}}}
        r = self._call(f"{API}/models/{self.model}:generateContent", body)
        for cand in r.get("candidates", []):
            for part in cand.get("content", {}).get("parts", []):
                data = part.get("inlineData") or part.get("inline_data")
                if data and data.get("data"):
                    out.write_bytes(base64.b64decode(data["data"]))
                    return {"model": self.model}
        raise GenVideoError(f"gemini still {self.model}: the response has no image (filtered?)")


# ---------------------------------------------------------------- the one door to a paid call
def cached_call(project: Path, provider, kind: str, *, line: int, prompt: str, size: str, out: Path,
                cap_usd: float, keyframe: Path | None = None, seconds: float = 0.0, attempt: int = 0) -> dict:
    """Make (or reuse) one still ("still") or clip ("clip") at `out`; returns {cached, cost_usd, key, model}."""
    project = Path(project)
    ext = ".png" if kind == "still" else ".mp4"
    key = cache_key(provider.name, provider.model, prompt, keyframe, seconds, size, attempt)
    cache = project / "assets" / "cache" / f"{key}{ext}"
    out.parent.mkdir(parents=True, exist_ok=True)
    if cache.is_file():
        shutil.copyfile(cache, out)
        return {"cached": True, "cost_usd": 0.0, "key": key, "model": provider.model}
    if provider.paid:
        if no_spend():
            raise SpendRefused(f"line {line}: no cached {kind} and GENVIDEO_NO_SPEND=1 (overnight or a dry "
                               "run): make it in an attended step")
        cost = provider.cost(kind, seconds)
        spent = provenance.ledger_total(project)
        if spent + cost > cap_usd + 1e-9:
            raise SpendRefused(f"line {line}: this {kind} (${cost:.2f}) would take the episode to "
                               f"${spent + cost:.2f}, over the ${cap_usd:.2f} cap")
    else:
        cost = 0.0
    tmp = cache.with_suffix(".part" + ext)
    tmp.parent.mkdir(parents=True, exist_ok=True)
    try:
        if kind == "still":
            meta = provider.still(prompt, size, tmp)
        else:
            meta = provider.clip(prompt, keyframe, seconds, size, tmp)
    except Exception:
        tmp.unlink(missing_ok=True)
        if provider.paid:   # a failed request may still be billed: record it at its price, to stay safe
            provenance.append_ledger(project, {"line": line, "kind": kind, "provider": provider.name,
                                               "model": provider.model, "cost_usd": cost, "attempt": attempt,
                                               "failed": True})
        raise
    tmp.replace(cache)
    shutil.copyfile(cache, out)
    if provider.paid:
        provenance.append_ledger(project, {"line": line, "kind": kind, "provider": provider.name,
                                           "model": meta.get("model", provider.model), "cost_usd": cost,
                                           "seconds": seconds, "attempt": attempt, "key": key})
    return {"cached": False, "cost_usd": cost, "key": key, "model": meta.get("model", provider.model)}
