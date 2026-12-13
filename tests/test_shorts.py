import json
import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from pipeline.episode import Episode, EpisodeError
from pipeline.shorts import render
from pipeline.shorts.render import render_all, validate_spans, vertical_size

FILM_LEN = 100.0


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv("YTP_TEST_SIZE", raising=False)


def _episode(cfg, spans, film_len=FILM_LEN, slug="jio-400m"):
    (cfg.plugin_dir / "scripts").mkdir(parents=True, exist_ok=True)
    (cfg.plugin_dir / "scripts" / "render.py").write_text("")
    ep = Episode.create(cfg, slug)
    audio = ep.folder / "film" / "audio"
    audio.mkdir(parents=True)
    (audio / "timing.json").write_text(json.dumps({"total_duration": film_len}))
    if spans is not None:
        (ep.folder / "meta" / "shorts.json").write_text(json.dumps(spans))
    return ep


def _span(t0=10, t1=40, hook="Why 400M?"):
    return {"t0": t0, "t1": t1, "hook": hook}


def test_valid_spans_have_no_problems():
    assert validate_spans([_span(0, 15), _span(40, 100), _span(10, 70)], FILM_LEN) == []


def test_exact_limits_survive_float_error():
    # 16.4 - 1.4 == 14.999999999999998 and 60.7 - 0.7 == 60.00000000000001 in floats
    assert validate_spans([_span(1.4, 16.4), _span(0.7, 60.7)], 100.0) == []
    assert validate_spans([_span(0.1, 15.1), _span(0.3, 60.3)], 100.0) == []


def test_span_ending_exactly_at_film_length():
    assert validate_spans([_span(0.7, 60.7)], 60.7) == []
    assert validate_spans([_span(40.1, 55.1)], 55.1) == []
    assert any("past the end" in p for p in validate_spans([_span(0.7, 60.7)], 60.6))


def test_just_outside_limits_still_rejected():
    assert validate_spans([_span(0, 14.99)], 100.0) and validate_spans([_span(0, 180.01)], 300.0)


def test_span_too_short():
    [msg] = validate_spans([_span(10, 24.9)], FILM_LEN)
    assert "short 1" in msg and "at least 15" in msg


def test_span_up_to_180_is_allowed_and_over_it_is_not():
    assert validate_spans([_span(0, 180.0)], 300.0) == []           # YouTube's 3-minute Shorts
    [msg] = validate_spans([_span(0, 180.1)], 300.0)
    assert "short 1" in msg and "at most 180" in msg


def test_span_past_end():
    [msg] = validate_spans([_span(50, 100.5)], FILM_LEN)
    assert "short 1" in msg and "past the end" in msg and "100" in msg


def test_span_negative_start_and_inverted():
    problems = validate_spans([_span(-1, 20), _span(30, 20)], FILM_LEN)
    assert any("short 1" in p and "t0 >= 0" in p for p in problems)
    assert any("short 2" in p and "t0 < t1" in p for p in problems)


def test_all_problems_listed_with_span_numbers():
    problems = validate_spans([_span(0, 5), _span(10, 40), _span(-5, 30), _span(95, 120)], FILM_LEN)
    assert [p.split(":")[0] for p in problems] == ["short 1", "short 3", "short 4"]


def test_bad_types_and_empty_hook():
    problems = validate_spans([{"t0": "a", "t1": 30, "hook": "x"}, _span(hook=" "), {"t0": 1}], FILM_LEN)
    assert len(problems) >= 3 and all(p.startswith("short") for p in problems)


def test_render_all_validates_before_any_render(cfg):
    ep = _episode(cfg, [_span(0, 30), _span(0, 5), _span(90, 150)])
    calls = []
    with pytest.raises(EpisodeError) as e:
        render_all(ep, cfg, runner=calls.append)
    assert calls == []
    assert "short 2" in str(e.value) and "short 3" in str(e.value)


def test_missing_and_invalid_shorts_json(cfg):
    ep = _episode(cfg, None)
    with pytest.raises(EpisodeError, match="shorts.json"):
        render_all(ep, cfg, runner=lambda c: None)
    (ep.folder / "meta" / "shorts.json").write_text("{nope")
    with pytest.raises(EpisodeError, match="not valid JSON"):
        render_all(ep, cfg, runner=lambda c: None)
    (ep.folder / "meta" / "shorts.json").write_text("[]")
    with pytest.raises(EpisodeError, match="non-empty list"):
        render_all(ep, cfg, runner=lambda c: None)


def test_vertical_size(monkeypatch):
    assert vertical_size() == "1080x1920"
    monkeypatch.setenv("YTP_TEST_SIZE", "320x180")
    assert vertical_size() == "180x320"


def test_native_commands(cfg, monkeypatch):
    monkeypatch.setattr(render, "MODE", "native")
    ep = _episode(cfg, [_span(5, 30.5, "Hook"), _span(40, 70)])
    calls = []
    paths = render_all(ep, cfg, runner=calls.append)
    shorts = ep.folder.resolve() / "out" / "shorts"
    assert paths == [shorts / "short1.mp4", shorts / "short2.mp4"]
    assert len(calls) == 4
    r1 = calls[0]
    assert Path(r1[1]).name == "render.py" and r1[2:4] == ["--project", str(ep.folder.resolve() / "film")]
    # built by the style engine's render(): the same arguments as before profiles, in its order
    assert r1[4:] == ["--size", "1080x1920", "--out", str(shorts / "short1_raw.mp4"),
                      "--t0", "5", "--t1", "30.5", "--audio", "audio/mix.m4a"]
    f1 = calls[1]
    assert f1[0] == "ffmpeg" and f1[f1.index("-i") + 1] == str(shorts / "short1_raw.mp4")
    assert f1[-1] == str(shorts / "short1.mp4")
    assert "boxblur" not in " ".join(f1) and "split" not in " ".join(f1)
    assert calls[2][calls[2].index("--t0") + 1] == "40"
    assert ep.progress == ["short1", "short2"]


def test_crop_commands(cfg, monkeypatch):
    monkeypatch.setattr(render, "MODE", "crop")
    ep = _episode(cfg, [_span(5, 30)])
    calls = []
    render_all(ep, cfg, runner=calls.append)
    r, f = calls
    assert r[r.index("--size") + 1] == "1920x1080"
    graph = f[f.index("-filter_complex") + 1]
    for part in ("split", "scale=1080:1920", "boxblur", "overlay=(W-w)/2:(H-h)/2", "[1:v]", "lt(t,2)"):
        assert part in graph
    assert f[f.index("-map") + 1] == "[v]"


def test_hook_card_two_seconds(cfg):
    ep = _episode(cfg, [_span()])
    calls = []
    render_all(ep, cfg, runner=calls.append)
    f = calls[1]
    shorts = ep.folder.resolve() / "out" / "shorts"
    assert [f[i + 1] for i, a in enumerate(f) if a == "-i"] == [str(shorts / "short1_raw.mp4"),
                                                                 str(shorts / "short1_hook.png")]
    graph = f[f.index("-filter_complex") + 1]
    assert graph == "[0:v][1:v]overlay=(W-w)/2:H*0.68-h/2:enable='lt(t,2)'[v]"
    assert f[f.index("-c:a") + 1] == "copy" and "drawtext" not in " ".join(f)


def test_hook_png_has_alpha_and_fits_frame(cfg):
    hook = "It's 100%: why Jio's 400M users don't leave, and what C:\\temp has to do with it"
    ep = _episode(cfg, [_span(hook=hook)])
    render_all(ep, cfg, runner=lambda c: None)
    with Image.open(ep.folder / "out" / "shorts" / "short1_hook.png") as img:
        assert img.mode == "RGBA"
        assert img.width <= 1080 * 0.9 + 2 and img.height > 0
        alpha = img.getchannel("A")
        assert alpha.getextrema()[0] == 0 and alpha.getextrema()[1] == 255  # transparent bg, opaque text


def test_hook_png_scales_with_test_size(cfg, monkeypatch):
    monkeypatch.setenv("YTP_TEST_SIZE", "320x180")
    ep = _episode(cfg, [_span(hook="Short hook: it's here")])
    render_all(ep, cfg, runner=lambda c: None)
    with Image.open(ep.folder / "out" / "shorts" / "short1_hook.png") as img:
        assert img.width <= 180


def test_font_prefers_project_fonts(cfg):
    ep = _episode(cfg, [_span()])
    assert render._font_path(ep) == render.FALLBACK_FONT
    fonts = ep.folder / "film" / "fonts"
    fonts.mkdir()
    (fonts / "title.ttf").write_text("")
    assert render._font_path(ep) == fonts / "title.ttf"


def test_resume_skips_finished_shorts(cfg):
    ep = _episode(cfg, [_span(0, 30), _span(40, 70)])
    shorts = ep.folder / "out" / "shorts"
    shorts.mkdir(parents=True, exist_ok=True)
    (shorts / "short1.mp4").write_text("x")
    ep.mark_progress("short1")
    calls = []
    paths = render_all(ep, cfg, runner=calls.append)
    assert len(calls) == 2 and calls[0][calls[0].index("--t0") + 1] == "40"
    assert [p.name for p in paths] == ["short1.mp4", "short2.mp4"]


def test_runner_failure_keeps_earlier_progress(cfg):
    ep = _episode(cfg, [_span(0, 30), _span(40, 70)])
    n = []

    def runner(cmd):
        n.append(cmd)
        if len(n) == 3:
            raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        render_all(ep, cfg, runner=runner)
    assert Episode.load(cfg, ep.folder.name).progress == ["short1"]


def test_cli_dry_run_prints_commands(cfg, capsys, monkeypatch):
    ep = _episode(cfg, [_span()])
    conf = cfg.config_dir / "c.toml"
    conf.parent.mkdir(parents=True, exist_ok=True)
    conf.write_text(f'episodes_dir = "{cfg.episodes_dir}"\nplugin_dir = "{cfg.plugin_dir}"\n'
                    f'cinematic_python = "{cfg.cinematic_python}"\n')
    monkeypatch.setattr(render, "default_runner", lambda c: pytest.fail("ran"))
    assert render.main(["--episode", ep.folder.name, "--config", str(conf), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "render.py" in out and "lt(t,2)" in out
    assert render.main(["--episode", "nope", "--config", str(conf)]) == 1


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_ffmpeg_overlays_hook_for_two_seconds(cfg):
    ep = _episode(cfg, [_span(hook="It's 100%: don't blink")])
    calls = []
    render_all(ep, cfg, runner=calls.append)
    shorts = ep.folder.resolve() / "out" / "shorts"
    raw, final = shorts / "short1_raw.mp4", shorts / "short1.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=blue:s=1080x1920:d=3:r=10",
                    "-f", "lavfi", "-i", "sine=d=3", "-shortest", "-pix_fmt", "yuv420p", str(raw)], check=True)
    subprocess.run(calls[1], check=True)
    assert final.stat().st_size > 0
    frames = {}
    for t in (1.0, 2.5):
        png = shorts / f"f{t}.png"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", str(t), "-i", str(final), "-frames:v", "1", str(png)],
                       check=True)
        with Image.open(png) as im:
            frames[t] = im.convert("RGB").getcolors(maxcolors=1 << 20)
    assert len(frames[1.0]) > 1 and len(frames[2.5]) < len(frames[1.0])  # card visible at 1 s, gone at 2.5 s
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0",
                            str(final)], capture_output=True, text=True).stdout
    assert "audio" in probe
