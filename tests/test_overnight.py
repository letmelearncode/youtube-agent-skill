import json
import os
import sys
import time
from pathlib import Path

import pytest

from pipeline import overnight
from pipeline.episode import Episode, EpisodeError
from pipeline.overnight import render_size, run_episode

_REAL_RENDER_ALL = overnight.shorts_render.render_all
SCRIPTS = ("render.py", "build_sfx.py", "mix_soundtrack.py", "burn_captions.py")


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("YTP_CAFFEINATED", "1")
    monkeypatch.delenv("YTP_TEST_SIZE", raising=False)


@pytest.fixture(autouse=True)
def shorts(monkeypatch):
    """Stand-in for shorts.render.render_all: records the episode, marks a Short, renders nothing."""
    calls = []

    def fake(ep, cfg, runner=None):
        calls.append(ep.folder.name)
        ep.mark_progress("short1")
        return [ep.folder / "out" / "shorts" / "short1.mp4"]

    monkeypatch.setattr(overnight.shorts_render, "render_all", fake)
    return calls


@pytest.fixture
def thumbs(monkeypatch):
    calls = []
    monkeypatch.setattr(overnight.thumbnail, "make",
                        lambda ep, cfg, runner=None: calls.append(ep.folder.name) or Path("t.jpg"))
    return calls


def _use_runner(monkeypatch, fn):
    """Every runner main() builds (one per step, with its time limit) becomes fn."""
    monkeypatch.setattr(overnight, "bounded_runner", lambda step, minutes: fn)


def _prep(ep):
    """What prep_assets.py leaves behind: the board textures (and photos/meta.json when photos.json exists)."""
    prep = ep.folder / "film" / "assets" / "prep"
    prep.mkdir(parents=True, exist_ok=True)
    for name in overnight.PREP_TEXTURES:
        (prep / name).write_text("")


def _packaged(cfg, slug="jio-400m", prepped=True):
    scripts = cfg.plugin_dir / "scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    for name in SCRIPTS:
        (scripts / name).write_text("")
    ep = Episode.create(cfg, slug)
    ep._d["state"] = "packaged"
    ep._save()
    if prepped:
        _prep(ep)
    return ep


def _scripts(calls):
    return [Path(c[1]).name for c in calls]


TOOL_STEPS = ("fonts", "glyphs")


def _plugin(calls):
    """The plugin commands only: the first two steps run this repo's tools/film/ checks."""
    return [c for c in calls if Path(c[1]).parent.name != "film"]


def test_command_order(cfg, thumbs):
    ep = _packaged(cfg)
    calls = []
    run_episode(ep, cfg, runner=calls.append)
    assert _scripts(calls[:2]) == ["export_fonts.py", "check_glyphs.py"]
    film = str(ep.folder.resolve() / "film")
    assert all(c[2:4] == ["--project", film] and "--plugin" in c for c in calls[:2])
    calls = _plugin(calls)
    assert _scripts(calls) == ["render.py", "build_sfx.py", "mix_soundtrack.py",
                               "render.py", "burn_captions.py", "burn_captions.py", "outro.py"]
    out = ep.folder.resolve() / "out"
    assert calls[0][-1] == "--cues"
    assert calls[3][-6:] == ["--size", "1920x1080", "--out", "out/film_raw.mp4",
                             "--audio", "audio/mix.m4a"]
    burn, srt = calls[4], calls[5]
    assert burn[-6:] == ["--video", "out/film_raw.mp4", "--audio", "audio/mix.m4a",
                         "--out", "../out/final.mp4"]
    assert srt[-3:] == ["--srt-only", "--out", "../out/captions.srt"]
    assert out.is_dir()
    assert thumbs == [ep.folder.name]
    assert ep.state == "rendered"


def test_the_configured_render_size_reaches_the_render_step_and_the_test_override_wins(cfg, thumbs, monkeypatch):
    monkeypatch.delenv("YTP_TEST_SIZE", raising=False)
    assert render_size() == "1920x1080" and render_size(cfg) == "1920x1080"
    cfg.render_size = "3840x2160"
    assert render_size(cfg) == "3840x2160"
    ep = _packaged(cfg)
    calls = []
    run_episode(ep, cfg, runner=calls.append)
    render = _plugin(calls)[3]
    assert render[render.index("--size") + 1] == "3840x2160"
    monkeypatch.setenv("YTP_TEST_SIZE", "320x180")
    assert render_size(cfg) == "320x180"                          # tests keep their small frame


def test_render_uses_render_size(cfg, thumbs, monkeypatch):
    monkeypatch.setenv("YTP_TEST_SIZE", "320x180")
    assert render_size() == "320x180"
    ep = _packaged(cfg)
    calls = []
    run_episode(ep, cfg, runner=calls.append)
    assert "320x180" in _plugin(calls)[3]


def test_music_flag_only_when_score_exists(cfg, thumbs):
    ep = _packaged(cfg)
    calls = []
    run_episode(ep, cfg, runner=calls.append)
    assert "--music" not in _plugin(calls)[2]

    ep2 = _packaged(cfg, "with-score")
    (ep2.folder / "film" / "audio").mkdir(parents=True, exist_ok=True)
    (ep2.folder / "film" / "audio" / "score.mp3").write_text("")
    calls = []
    run_episode(ep2, cfg, runner=calls.append)
    mix = _plugin(calls)[2]
    assert mix[mix.index("--music") + 1] == "audio/score.mp3"
    assert mix[mix.index("--music-db") + 1] == "-4"
    assert mix[mix.index("--duck-ratio") + 1] == "3"


def test_resume_skips_done_substeps(cfg, thumbs):
    ep = _packaged(cfg)
    for step in (*TOOL_STEPS, "cues", "sfx", "mix"):
        ep.mark_progress(step)
    calls = []
    run_episode(ep, cfg, runner=calls.append)
    assert _scripts(calls) == ["render.py", "burn_captions.py", "burn_captions.py", "outro.py"]
    assert ep.state == "rendered"


def test_progress_recorded_after_each_success(cfg, thumbs):
    ep = _packaged(cfg)
    seen = []

    def runner(cmd):
        seen.append(Episode.load(cfg, ep.folder.name).progress)

    run_episode(ep, cfg, runner=runner)
    assert [len(p) for p in seen] == [0, 1, 2, 3, 4, 5, 6, 7, 8]


def test_rendered_episode_not_rerendered(cfg, thumbs, shorts, monkeypatch):
    ep = _packaged(cfg)
    ep._d["state"] = "rendered"
    ep._save()
    calls = []
    _use_runner(monkeypatch, calls.append)
    assert overnight.main(["--config", _conf(cfg)]) == 0
    assert thumbs == [] and all("outro.py" in c[1] for c in calls)   # only the Shorts' end slide
    assert shorts == [ep.folder.name]
    assert Episode.load(cfg, ep.folder.name).state == "shorts_rendered"


def test_packaged_episode_gets_shorts_after_render(cfg, thumbs, shorts, monkeypatch):
    ep = _packaged(cfg)
    _use_runner(monkeypatch, lambda c: None)
    assert overnight.main(["--config", _conf(cfg)]) == 0
    after = Episode.load(cfg, ep.folder.name)
    assert after.state == "shorts_rendered" and shorts == [ep.folder.name]
    assert [h["state"] for h in after._d["history"]][-2:] == ["rendered", "shorts_rendered"]


def test_shorts_rendered_episode_skipped(cfg, thumbs, shorts):
    ep = _packaged(cfg)
    ep._d["state"] = "shorts_rendered"
    ep._save()
    assert overnight.main(["--config", _conf(cfg)]) == 0
    assert shorts == []


def _rendered_with_shorts(cfg, spans, slug="jio-400m", film_len=100):
    ep = _packaged(cfg, slug)
    ep._d["state"] = "rendered"
    ep._save()
    audio = ep.folder / "film" / "audio"
    audio.mkdir(parents=True, exist_ok=True)
    (audio / "timing.json").write_text(json.dumps({"total_duration": film_len}))
    if spans is not None:
        (ep.folder / "meta" / "shorts.json").write_text(json.dumps(spans))
    return ep


@pytest.fixture
def real_shorts(monkeypatch):
    monkeypatch.setattr(overnight.shorts_render, "render_all", _REAL_RENDER_ALL)


def test_real_shorts_recorded_and_advanced(cfg, thumbs, real_shorts, monkeypatch):
    ep = _rendered_with_shorts(cfg, [{"t0": 0, "t1": 20, "hook": "a"}, {"t0": 30, "t1": 60, "hook": "b"}])
    seen = []
    _use_runner(monkeypatch, lambda cmd: seen.append(Episode.load(cfg, ep.folder.name).progress))
    assert overnight.main(["--config", _conf(cfg)]) == 0
    assert [len(p) for p in seen] == [0, 0, 1, 1, 2]  # render.py + ffmpeg per Short, then the outro
    assert Episode.load(cfg, ep.folder.name).state == "shorts_rendered"


def test_missing_shorts_json_fails_and_stays_rendered(cfg, thumbs, real_shorts, monkeypatch, capsys):
    ep = _rendered_with_shorts(cfg, None)
    _use_runner(monkeypatch, lambda c: pytest.fail("ran"))
    assert overnight.main(["--config", _conf(cfg)]) == 1
    after = Episode.load(cfg, ep.folder.name)
    assert after.state == "rendered"
    err = after._d["errors"][-1]
    assert err["step"] == "shorts" and "shorts.json" in err["error"]
    assert "FAILED" in capsys.readouterr().out


def test_invalid_span_fails_with_every_problem(cfg, thumbs, real_shorts, monkeypatch):
    ep = _rendered_with_shorts(cfg, [{"t0": 0, "t1": 5, "hook": "a"}, {"t0": 90, "t1": 130, "hook": "b"}])
    _use_runner(monkeypatch, lambda c: pytest.fail("ran"))
    assert overnight.main(["--config", _conf(cfg)]) == 1
    after = Episode.load(cfg, ep.folder.name)
    assert after.state == "rendered"
    assert "short 1" in after._d["errors"][-1]["error"] and "short 2" in after._d["errors"][-1]["error"]


def test_killed_shorts_run_resumes(cfg, thumbs, real_shorts, monkeypatch):
    ep = _rendered_with_shorts(cfg, [{"t0": 0, "t1": 20, "hook": "a"}, {"t0": 30, "t1": 60, "hook": "b"}])
    n = []

    def dying(cmd):
        n.append(cmd)
        if len(n) == 3:
            raise RuntimeError("killed")

    _use_runner(monkeypatch, dying)
    assert overnight.main(["--config", _conf(cfg)]) == 1
    mid = Episode.load(cfg, ep.folder.name)
    assert mid.state == "rendered" and mid.progress == ["short1"]
    (ep.folder / "out" / "shorts").mkdir(parents=True, exist_ok=True)
    (ep.folder / "out" / "shorts" / "short1.mp4").write_text("x")
    again = []
    _use_runner(monkeypatch, again.append)
    assert overnight.main(["--config", _conf(cfg)]) == 0
    assert len(again) == 3 and Episode.load(cfg, ep.folder.name).state == "shorts_rendered"


def _conf(cfg, extra=""):
    path = cfg.config_dir / "c.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f'episodes_dir = "{cfg.episodes_dir}"\nplugin_dir = "{cfg.plugin_dir}"\n'
        f'cinematic_python = "{cfg.cinematic_python}"\n' + extra)
    return str(path)


def test_failure_recorded_and_next_episode_runs(cfg, thumbs, monkeypatch):
    bad = _packaged(cfg, "aaa-bad")
    good = _packaged(cfg, "bbb-good")

    def runner(cmd):
        if "aaa-bad" in cmd[3]:
            raise RuntimeError("boom")

    _use_runner(monkeypatch, runner)
    assert overnight.main(["--config", _conf(cfg)]) == 1
    bad = Episode.load(cfg, bad.folder.name)
    good = Episode.load(cfg, good.folder.name)
    assert bad.state == "packaged" and bad._d["errors"][-1]["error"] == "boom"
    assert bad._d["errors"][-1]["step"] == "fonts"
    assert good.state == "shorts_rendered"


def test_dry_run_prints_and_changes_nothing(cfg, thumbs, monkeypatch, capsys):
    ep = _packaged(cfg)
    _use_runner(monkeypatch, lambda c: pytest.fail("ran"))
    assert overnight.main(["--config", _conf(cfg), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "burn_captions.py" in out and "--cues" in out and "1920x1080" in out
    assert thumbs == []
    after = Episode.load(cfg, ep.folder.name)
    assert after.state == "packaged" and after.progress == []
    assert not (ep.folder / "out" / "final.mp4").exists()


def test_reexecs_under_caffeinate(cfg, monkeypatch):
    monkeypatch.delenv("YTP_CAFFEINATED")
    got = {}
    monkeypatch.setattr(overnight.os, "execvpe",
                        lambda f, argv, env: got.update(f=f, argv=argv, env=env))
    overnight.main(["--config", _conf(cfg)])
    assert got["f"] == "caffeinate"
    assert got["argv"][:5] == ["caffeinate", "-i", overnight.sys.executable, "-m", "pipeline.overnight"]
    assert got["env"]["YTP_CAFFEINATED"] == "1"


def test_run_episode_refuses_non_packaged(cfg, thumbs):
    ep = _packaged(cfg)
    ep._d["state"] = "rendered"
    ep._save()
    calls = []
    with pytest.raises(EpisodeError, match="rendered"):
        run_episode(ep, cfg, runner=calls.append)
    assert calls == [] and thumbs == []
    assert Episode.load(cfg, ep.folder.name)._d["errors"] == []


def test_corrupt_folder_does_not_stop_queue(cfg, thumbs, monkeypatch):
    good = _packaged(cfg, "bbb-good")
    bad = cfg.episodes_dir / "2026-W50-aaa-corrupt"
    bad.mkdir(parents=True)
    (bad / "state.json").write_text("{not json")
    _use_runner(monkeypatch, lambda c: None)
    assert overnight.main(["--config", _conf(cfg)]) == 1
    assert Episode.load(cfg, good.folder.name).state == "shorts_rendered"


def test_explicit_corrupt_episode_exits_2(cfg):
    bad = cfg.episodes_dir / "2026-W50-aaa-corrupt"
    bad.mkdir(parents=True)
    (bad / "state.json").write_text("{not json")
    assert overnight.main(["--config", _conf(cfg), "--episode", "aaa-corrupt"]) == 2


# -- R24: bounded steps and the prep pre-flight ---------------------------------
def test_step_limits_default_and_from_config(cfg, thumbs, monkeypatch):
    seen = []
    monkeypatch.setattr(overnight, "bounded_runner",
                        lambda step, minutes: seen.append((step, minutes)) or (lambda cmd: None))
    ep = _packaged(cfg)
    assert overnight.main(["--config", _conf(cfg)]) == 0
    assert seen == [("fonts", 30), ("glyphs", 30), ("cues", 30), ("sfx", 30), ("mix", 30), ("render", 360), ("burn", 30),
                    ("captions", 30), ("outro", 30), ("thumbnail", 30), ("shorts", 30),
                    ("outro", 30)]
    seen.clear()
    _packaged(cfg, "second")
    assert overnight.main(["--config", _conf(cfg, "render_timeout_minutes = 480\n"
                                                  "step_timeout_minutes = 10\n")]) == 0
    assert dict(seen)["render"] == 480 and dict(seen)["cues"] == 10 and dict(seen)["shorts"] == 10


_SLOW_RENDER = """import sys, time
if any("aaa-slow" in a for a in sys.argv):
    time.sleep(60)
"""


def test_hung_step_is_killed_recorded_and_queue_moves_on(cfg, thumbs, monkeypatch):
    cfg.cinematic_python = Path(sys.executable)
    slow = _packaged(cfg, "aaa-slow")
    good = _packaged(cfg, "bbb-good")
    for ep in (slow, good):      # the font tools need skia; this test is about the plugin steps
        for step in TOOL_STEPS:
            ep.mark_progress(step)
    (cfg.plugin_dir / "scripts" / "render.py").write_text(_SLOW_RENDER)
    monkeypatch.setattr(overnight, "outro_cmd", lambda ep, videos: [sys.executable, "-c", "pass"])
    conf = _conf(cfg, "step_timeout_minutes = 0.01\n")      # 0.6 s
    start = time.monotonic()
    assert overnight.main(["--config", conf]) == 1
    assert time.monotonic() - start < 30
    slow = Episode.load(cfg, slow.folder.name)
    err = slow._d["errors"][-1]
    assert slow.state == "packaged"
    assert err["step"] == "cues" and "cues timed out after 0.01 min" in err["error"]
    assert Episode.load(cfg, good.folder.name).state == "shorts_rendered"


def test_preflight_refuses_unprepped_episode(cfg, thumbs, monkeypatch, capsys):
    ep = _packaged(cfg, prepped=False)
    _use_runner(monkeypatch, lambda c: pytest.fail("ran"))
    assert overnight.main(["--config", _conf(cfg)]) == 1
    after = Episode.load(cfg, ep.folder.name)
    assert after.state == "packaged" and after.progress == [] and thumbs == []
    err = after._d["errors"][-1]
    assert err["step"] == "preflight"
    assert "prep_assets.py --project" in err["error"] and "cork.png" in err["error"]
    assert "FAILED" in capsys.readouterr().out


def test_preflight_refuses_photo_not_prepped(cfg, thumbs, monkeypatch):
    ep = _packaged(cfg)
    film_dir = ep.folder / "film"
    (film_dir / "photos.json").write_text(json.dumps(
        {"grade": "bw", "photos": [{"id": "P01", "file": "a.jpg"}, {"id": "P02", "file": "b.jpg"}]}))
    photos = film_dir / "assets" / "prep" / "photos"
    photos.mkdir(parents=True)
    (photos / "P01.jpg").write_text("")
    (photos / "meta.json").write_text(json.dumps({"P01": {"w": 1, "h": 1, "kind": "photo"}}))
    _use_runner(monkeypatch, lambda c: pytest.fail("ran"))
    with pytest.raises(EpisodeError, match="P02"):
        run_episode(ep, cfg)
    assert Episode.load(cfg, ep.folder.name)._d["errors"][-1]["step"] == "preflight"
    (photos / "P02.jpg").write_text("")
    (photos / "meta.json").write_text(json.dumps({"P01": {}, "P02": {}}))
    calls = []
    run_episode(ep, cfg, runner=calls.append)
    assert ep.state == "rendered" and len(calls) == 9


def test_preflight_also_guards_shorts(cfg, thumbs, real_shorts, monkeypatch):
    ep = _rendered_with_shorts(cfg, [{"t0": 0, "t1": 20, "hook": "a"}])
    import shutil
    shutil.rmtree(ep.folder / "film" / "assets" / "prep")
    _use_runner(monkeypatch, lambda c: pytest.fail("ran"))
    assert overnight.main(["--config", _conf(cfg)]) == 1
    after = Episode.load(cfg, ep.folder.name)
    assert after.state == "rendered" and after._d["errors"][-1]["step"] == "preflight"


def test_dry_run_reports_preflight_problem(cfg, thumbs, capsys):
    _packaged(cfg, prepped=False)
    assert overnight.main(["--config", _conf(cfg), "--dry-run"]) == 1
    assert "prep_assets.py" in capsys.readouterr().out
