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


# -- the triptych layout: two to four portraits, each under one big number -------------------------


def _triptych_episode(cfg, panels=None, colours=((200, 30, 30), (30, 160, 60), (240, 200, 40))):
    ep = Episode.create(cfg, "richest")
    photos = ep.folder / "film" / "assets" / "photos"
    photos.mkdir(parents=True, exist_ok=True)
    spec = []
    for i, (rgb, bg, text) in enumerate(zip(colours, ("#1f5fa8", "#b3202a", "#111111"), ("$1T", "$236B", "$90B"))):
        Image.new("RGB", (600, 900), rgb).save(photos / f"P0{i + 1}.jpg")
        spec.append({"image": f"film/assets/photos/P0{i + 1}.jpg", "text": text, "bg": bg})
    (ep.folder / "meta" / "thumbnail.json").write_text(json.dumps(
        {"layout": "triptych", "panels": spec if panels is None else panels}))
    return ep, spec


def test_triptych_draws_three_panels_with_white_gaps_and_never_renders_a_still(cfg):
    ep, _ = _triptych_episode(cfg)
    calls = []
    out = thumbnail.make(ep, cfg, runner=calls.append)
    assert calls == []                                            # no probe render: the photos are the picture
    with Image.open(out) as im:
        assert im.format == "JPEG" and im.size == (1280, 720)
        px = im.convert("RGB").getpixel
        pw = (1280 - 2 * thumbnail.GAP) // 3
        near = lambda a, b: all(abs(x - y) < 24 for x, y in zip(a, b))          # noqa: E731  (JPEG noise)
        assert near(px((8, 8)), (0x1f, 0x5f, 0xa8))                            # panel 1: its own colour at the top
        assert near(px((pw + thumbnail.GAP + 8, 8)), (0xb3, 0x20, 0x2a))
        assert near(px((2 * (pw + thumbnail.GAP) + 8, 8)), (0x11, 0x11, 0x11))
        assert near(px((pw + thumbnail.GAP // 2, 400)), (255, 255, 255))       # the white gap
        assert near(px((pw // 2, 600)), (200, 30, 30))                         # the photo below the number
        assert near(px((pw + thumbnail.GAP + pw // 2, 600)), (30, 160, 60))
        band = [px((x, y)) for x in range(0, pw) for y in range(10, thumbnail.BAND)]
        assert sum(1 for p in band if min(p) > 235) > 300                      # white number
        assert sum(1 for p in band if max(p) < 40) > 300                       # with a black outline
    assert out.stat().st_size < 2 * 1024 * 1024


def test_two_and_four_panels_are_allowed_and_one_and_five_are_not(cfg):
    ep, spec = _triptych_episode(cfg)
    for n, ok in ((1, False), (2, True), (4, True), (5, False)):
        panels = (spec * 2)[:n]
        (ep.folder / "meta" / "thumbnail.json").write_text(json.dumps({"layout": "triptych", "panels": panels}))
        if ok:
            thumbnail.make(ep, cfg, runner=lambda c: None)
        else:
            with pytest.raises(ValueError, match="2 to 4 panels"):
                thumbnail.make(ep, cfg, runner=lambda c: None)


@pytest.mark.parametrize("change, message", [
    ({"text": "$1,000,000T"}, "1 to 8 characters"),
    ({"text": ""}, "1 to 8 characters"),
    ({"bg": "blue"}, "#rrggbb"),
    ({"image": "film/assets/photos/missing.jpg"}, "not found"),
    ({"image": "../../outside.jpg"}, "inside the episode folder"),
    ({"image": "/etc/hosts"}, "inside the episode folder"),
    ({"focus": [2, 0.5]}, "focus"),
])
def test_a_bad_panel_is_refused_with_its_number(cfg, change, message):
    ep, spec = _triptych_episode(cfg)
    spec[1] = {**spec[1], **change}
    (ep.folder / "meta" / "thumbnail.json").write_text(json.dumps({"layout": "triptych", "panels": spec}))
    with pytest.raises(ValueError, match=f"panel 2: .*{message}"):
        thumbnail.make(ep, cfg, runner=lambda c: None)
    assert not (ep.folder / "out" / "thumbnail.jpg").exists()


def test_an_unknown_layout_is_refused_and_the_default_layout_is_unchanged(cfg):
    ep = _episode(cfg)
    (ep.folder / "meta" / "thumbnail.json").write_text(json.dumps({"layout": "collage", "t": 1, "text": "HI"}))
    with pytest.raises(ValueError, match="unknown thumbnail layout"):
        thumbnail.make(ep, cfg, runner=lambda c: None)


def test_every_number_in_a_triptych_is_drawn_at_one_size(cfg):
    ep, spec = _triptych_episode(cfg)
    spec[1]["text"] = "$236B"                                       # the longest sets the size for all three
    (ep.folder / "meta" / "thumbnail.json").write_text(json.dumps({"layout": "triptych", "panels": spec}))
    with Image.open(thumbnail.make(ep, cfg, runner=lambda c: None)) as im:
        px = im.convert("RGB").getpixel
        pw = (1280 - 2 * thumbnail.GAP) // 3

        def text_rows(i):
            x0 = i * (pw + thumbnail.GAP)
            rows = [y for y in range(0, thumbnail.BAND) if any(min(px((x, y))) > 235 for x in range(x0, x0 + pw))]
            return max(rows) - min(rows)

        heights = [text_rows(i) for i in range(3)]
        assert max(heights) - min(heights) <= 8, heights               # the same glyph height ($ and digits)
