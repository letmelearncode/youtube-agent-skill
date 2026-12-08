import json

import pytest
from PIL import Image

from pipeline.episode import Episode
from pipeline.package import thumbnail


def _episode(cfg, text="JIO 400M", t=12.5):
    cfg.plugin_dir.joinpath("scripts").mkdir(parents=True)
    cfg.plugin_dir.joinpath("scripts", "render.py").write_text("")
    ep = Episode.create(cfg, "jio-400m")
    (ep.folder / "meta" / "thumbnail.json").write_text(json.dumps({"t": t, "text": text}))
    return ep


def test_thumbnail_rejects_four_words(cfg):
    ep = _episode(cfg, text="ONE TWO THREE FOUR")
    calls = []
    with pytest.raises(ValueError, match="3 words"):
        thumbnail.make(ep, cfg, runner=calls.append)
    assert calls == []


def test_thumbnail_size_and_bytes(cfg):
    ep = _episode(cfg)
    seen = []

    def fake_runner(cmd):
        seen.append(cmd)
        probe = ep.folder / "film" / "out" / "probe"
        probe.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (1280, 720), (30, 90, 160)).save(probe / "t0012.50.png")

    out = thumbnail.make(ep, cfg, runner=fake_runner)
    assert out == ep.folder / "out" / "thumbnail.jpg"
    assert "--probe" in seen[0] and "12.5" in seen[0]
    assert seen[0][seen[0].index("--size") + 1] == "1280x720"
    with Image.open(out) as im:
        assert im.format == "JPEG" and im.size == (1280, 720)
    assert out.stat().st_size < 2 * 1024 * 1024
