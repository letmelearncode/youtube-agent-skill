"""pipeline.outro: the end slide with its voice-over that every video ends on (owner's rule, 2026-12-09)."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from pipeline import outro
from pipeline.episode import Episode
from pipeline.package import ready

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")


def _cfg(cfg):
    cfg.channel_name, cfg.youtube_handle, cfg.instagram_handle = "The Business Decode", "@tbd", "@tbd_ig"
    return cfg


def test_line_asks_to_like_share_subscribe_and_names_the_channel(cfg):
    text = outro.line(_cfg(cfg))
    for word in ("like", "share", "subscribe", "The Business Decode", "Instagram"):
        assert word in text


@pytest.mark.parametrize("size", [(1080, 1920), (1920, 1080)])
def test_slide_draws_at_any_size(cfg, tmp_path, size):
    png = outro.slide_png(_cfg(cfg), size, tmp_path / "s.png")
    im = Image.open(png)
    assert im.size == size
    assert len(set(im.convert("RGB").resize((64, 64)).get_flattened_data())) > 4      # not a blank frame


def test_no_spend_refuses_to_make_the_voice(cfg, tmp_path, monkeypatch):
    monkeypatch.setenv("YT_PIPELINE_CONFIG_DIR", str(tmp_path / "conf"))
    monkeypatch.setenv("GENVIDEO_NO_SPEND", "1")
    called = []
    with pytest.raises(outro.OutroError, match="python -m pipeline.outro voice"):
        outro.make_voice(_cfg(cfg), "en-IN", run=lambda *a, **k: called.append(a))
    assert called == []


def _tone(path: Path, seconds: float, size="320x568"):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=gray:s={size}:r=30:d={seconds}",
                    "-f", "lavfi", "-i", f"sine=f=440:d={seconds}", "-shortest", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", str(path)], check=True)


@needs_ffmpeg
def test_add_appends_the_outro_once_and_marks_the_file(cfg, tmp_path, monkeypatch):
    monkeypatch.setenv("YT_PIPELINE_CONFIG_DIR", str(tmp_path / "conf"))
    cfg = _cfg(cfg)
    voice = outro.voice_path(cfg, "en-IN")
    voice.parent.mkdir(parents=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=220:d=2", "-ar", "24000",
                    "-ac", "1", str(voice)], check=True)
    video = tmp_path / "short1.mp4"
    _tone(video, 3.0)
    assert not outro.has_outro(video)
    outro.add(video, cfg, "en-IN")
    assert outro.has_outro(video)
    mark = json.loads(outro.marker(video).read_text())
    assert mark["outro_seconds"] == pytest.approx(outro.LEAD_S + 2.0 + outro.TAIL_S, abs=0.05)
    assert outro._seconds(video) == pytest.approx(3.0 + mark["outro_seconds"], abs=0.2)
    before = outro.sha256(video)
    outro.add(video, cfg, "en-IN")                          # idempotent
    assert outro.sha256(video) == before
    video.write_bytes(video.read_bytes() + b"x")             # any later edit makes the marker stale
    assert not outro.has_outro(video)


@pytest.mark.outro_check
def test_upload_check_refuses_a_short_without_the_outro(cfg):
    ep = Episode.create(cfg, "no-outro", format_mode="standalone_short")
    short = ep.folder / "out" / "shorts" / "short1.mp4"
    short.parent.mkdir(parents=True, exist_ok=True)
    short.write_bytes(b"video")
    assert any("short1.mp4 has no end slide" in p for p in ready.validate(ep))
    outro.marker(short).write_text(json.dumps({"sha256": outro.sha256(short)}))
    assert not any("end slide" in p for p in ready.validate(ep))


@pytest.mark.outro_check
def test_long_form_needs_it_on_the_final_and_every_short(cfg):
    ep = Episode.create(cfg, "long")
    out = ep.folder / "out"
    (out / "shorts").mkdir(parents=True, exist_ok=True)
    for rel in ("final.mp4", "shorts/short1.mp4", "shorts/short2.mp4"):
        (out / rel).write_bytes(rel.encode())
    found = outro.missing(ep)
    assert len(found) == 3 and any("final.mp4" in p for p in found)
