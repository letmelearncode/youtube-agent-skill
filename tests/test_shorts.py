import json
import shutil
import subprocess
from pathlib import Path

import pytest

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


def test_span_too_short():
    [msg] = validate_spans([_span(10, 24.9)], FILM_LEN)
    assert "short 1" in msg and "at least 15" in msg


def test_span_over_60():
    [msg] = validate_spans([_span(0, 60.5)], FILM_LEN)
    assert "short 1" in msg and "at most 60" in msg


def test_span_past_end():
    [msg] = validate_spans([_span(50, 100.5)], FILM_LEN)
    assert "short 1" in msg and "past the end" in msg and "100" in msg


def test_span_negative_start_and_inverted():
    problems = validate_spans([_span(-1, 20), _span(30, 20)], FILM_LEN)
    assert any("short 1" in p and "t0 >= 0" in p for p in problems)
    assert any("short 2" in p and "t0 < t1" in p for p in problems)


def test_all_problems_listed_with_span_numbers():
    problems = validate_spans([_span(0, 5), _span(10, 40), _span(0, 90), _span(95, 120)], FILM_LEN)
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
    assert r1[4:] == ["--t0", "5", "--t1", "30.5", "--size", "1080x1920",
                      "--out", str(shorts / "short1_raw.mp4"), "--audio", "audio/mix.m4a"]
    f1 = calls[1]
    assert f1[0] == "ffmpeg" and f1[f1.index("-i") + 1] == str(shorts / "short1_raw.mp4")
    assert f1[-1] == str(shorts / "short1.mp4")
    assert "-filter_complex" not in f1 and "boxblur" not in " ".join(f1)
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
    for part in ("split", "scale=1080:1920", "boxblur", "overlay=(W-w)/2:(H-h)/2", "drawtext", "lt(t,2)"):
        assert part in graph
    assert f[f.index("-map") + 1] == "[v]"


def test_hook_card_two_seconds(cfg):
    ep = _episode(cfg, [_span()])
    calls = []
    render_all(ep, cfg, runner=calls.append)
    vf = calls[1][calls[1].index("-vf") + 1]
    assert "enable='lt(t,2)'" in vf
    assert "x=(w-text_w)/2" in vf and "y=(h-text_h)/2" in vf


def test_hook_text_is_passed_by_file_unescaped(cfg):
    hook = "It's 100%: C:\\temp isn't free"
    ep = _episode(cfg, [_span(hook=hook)])
    calls = []
    render_all(ep, cfg, runner=calls.append)
    vf = calls[1][calls[1].index("-vf") + 1]
    assert "expansion=none" in vf and hook not in vf
    textfile = ep.folder.resolve() / "out" / "shorts" / "short1_hook.txt"
    assert "".join(textfile.read_text().split()) == "".join(hook.split())
    assert f"textfile='{textfile}'" in vf


def test_font_prefers_project_fonts(cfg):
    ep = _episode(cfg, [_span()])
    calls = []
    render_all(ep, cfg, runner=calls.append)
    assert str(render.FALLBACK_FONT) in calls[1][calls[1].index("-vf") + 1]
    fonts = ep.folder / "film" / "fonts"
    fonts.mkdir()
    (fonts / "title.ttf").write_text("")
    calls.clear()
    render_all(ep, cfg, runner=calls.append)
    assert str(fonts.resolve() / "title.ttf") in calls[1][calls[1].index("-vf") + 1]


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


def _has_drawtext() -> bool:
    if not shutil.which("ffmpeg"):
        return False
    out = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True).stdout
    return " drawtext " in out


@pytest.mark.skipif(not _has_drawtext(), reason="ffmpeg has no drawtext filter (needs freetype)")
def test_ffmpeg_burns_hook_with_colon_and_quote(cfg, tmp_path):
    hook = "It's 100%: don't blink"
    ep = _episode(cfg, [_span(hook=hook)])
    calls = []
    render_all(ep, cfg, runner=calls.append)
    shorts = ep.folder.resolve() / "out" / "shorts"
    raw = shorts / "short1_raw.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=blue:s=360x640:d=3:r=10",
                    "-pix_fmt", "yuv420p", str(raw)], check=True)
    subprocess.run(calls[1], check=True)
    assert (shorts / "short1.mp4").stat().st_size > 0
