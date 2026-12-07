import json
import os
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


def _packaged(cfg, slug="jio-400m"):
    scripts = cfg.plugin_dir / "scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    for name in SCRIPTS:
        (scripts / name).write_text("")
    ep = Episode.create(cfg, slug)
    ep._d["state"] = "packaged"
    ep._save()
    return ep


def _scripts(calls):
    return [Path(c[1]).name for c in calls]


def test_command_order(cfg, thumbs):
    ep = _packaged(cfg)
    calls = []
    run_episode(ep, cfg, runner=calls.append)
    assert _scripts(calls) == ["render.py", "build_sfx.py", "mix_soundtrack.py",
                               "render.py", "burn_captions.py", "burn_captions.py"]
    out = ep.folder.resolve() / "out"
    assert calls[0][-1] == "--cues"
    assert calls[3][-6:] == ["--size", "1920x1080", "--out", "out/film_raw.mp4",
                             "--audio", "audio/mix.m4a"]
    burn, srt = calls[4], calls[5]
    assert burn[-6:] == ["--video", "out/film_raw.mp4", "--audio", "audio/mix.m4a",
                         "--out", str(out / "final.mp4")]
    assert srt[-3:] == ["--srt-only", "--out", str(out / "captions.srt")]
    assert out.is_dir()
    assert thumbs == [ep.folder.name]
    assert ep.state == "rendered"


def test_render_uses_render_size(cfg, thumbs, monkeypatch):
    monkeypatch.setenv("YTP_TEST_SIZE", "320x180")
    assert render_size() == "320x180"
    ep = _packaged(cfg)
    calls = []
    run_episode(ep, cfg, runner=calls.append)
    assert "320x180" in calls[3]


def test_music_flag_only_when_score_exists(cfg, thumbs):
    ep = _packaged(cfg)
    calls = []
    run_episode(ep, cfg, runner=calls.append)
    assert "--music" not in calls[2]

    ep2 = _packaged(cfg, "with-score")
    (ep2.folder / "film" / "audio").mkdir(parents=True, exist_ok=True)
    (ep2.folder / "film" / "audio" / "score.mp3").write_text("")
    calls = []
    run_episode(ep2, cfg, runner=calls.append)
    mix = calls[2]
    assert mix[mix.index("--music") + 1] == "audio/score.mp3"


def test_resume_skips_done_substeps(cfg, thumbs):
    ep = _packaged(cfg)
    for step in ("cues", "sfx", "mix"):
        ep.mark_progress(step)
    calls = []
    run_episode(ep, cfg, runner=calls.append)
    assert _scripts(calls) == ["render.py", "burn_captions.py", "burn_captions.py"]
    assert ep.state == "rendered"


def test_progress_recorded_after_each_success(cfg, thumbs):
    ep = _packaged(cfg)
    seen = []

    def runner(cmd):
        seen.append(Episode.load(cfg, ep.folder.name).progress)

    run_episode(ep, cfg, runner=runner)
    assert [len(p) for p in seen] == [0, 1, 2, 3, 4, 5]


def test_rendered_episode_not_rerendered(cfg, thumbs, shorts, monkeypatch):
    ep = _packaged(cfg)
    ep._d["state"] = "rendered"
    ep._save()
    calls = []
    monkeypatch.setattr(overnight, "default_runner", calls.append)
    assert overnight.main(["--config", _conf(cfg)]) == 0
    assert calls == [] and thumbs == []
    assert shorts == [ep.folder.name]
    assert Episode.load(cfg, ep.folder.name).state == "shorts_rendered"


def test_packaged_episode_gets_shorts_after_render(cfg, thumbs, shorts, monkeypatch):
    ep = _packaged(cfg)
    monkeypatch.setattr(overnight, "default_runner", lambda c: None)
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
    monkeypatch.setattr(overnight, "default_runner",
                        lambda cmd: seen.append(Episode.load(cfg, ep.folder.name).progress))
    assert overnight.main(["--config", _conf(cfg)]) == 0
    assert [len(p) for p in seen] == [0, 0, 1, 1]  # render.py + ffmpeg per Short
    assert Episode.load(cfg, ep.folder.name).state == "shorts_rendered"


def test_missing_shorts_json_fails_and_stays_rendered(cfg, thumbs, real_shorts, monkeypatch, capsys):
    ep = _rendered_with_shorts(cfg, None)
    monkeypatch.setattr(overnight, "default_runner", lambda c: pytest.fail("ran"))
    assert overnight.main(["--config", _conf(cfg)]) == 1
    after = Episode.load(cfg, ep.folder.name)
    assert after.state == "rendered"
    err = after._d["errors"][-1]
    assert err["step"] == "shorts" and "shorts.json" in err["error"]
    assert "FAILED" in capsys.readouterr().out


def test_invalid_span_fails_with_every_problem(cfg, thumbs, real_shorts, monkeypatch):
    ep = _rendered_with_shorts(cfg, [{"t0": 0, "t1": 5, "hook": "a"}, {"t0": 90, "t1": 130, "hook": "b"}])
    monkeypatch.setattr(overnight, "default_runner", lambda c: pytest.fail("ran"))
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

    monkeypatch.setattr(overnight, "default_runner", dying)
    assert overnight.main(["--config", _conf(cfg)]) == 1
    mid = Episode.load(cfg, ep.folder.name)
    assert mid.state == "rendered" and mid.progress == ["short1"]
    (ep.folder / "out" / "shorts").mkdir(parents=True, exist_ok=True)
    (ep.folder / "out" / "shorts" / "short1.mp4").write_text("x")
    again = []
    monkeypatch.setattr(overnight, "default_runner", again.append)
    assert overnight.main(["--config", _conf(cfg)]) == 0
    assert len(again) == 2 and Episode.load(cfg, ep.folder.name).state == "shorts_rendered"


def _conf(cfg):
    path = cfg.config_dir / "c.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f'episodes_dir = "{cfg.episodes_dir}"\nplugin_dir = "{cfg.plugin_dir}"\n'
        f'cinematic_python = "{cfg.cinematic_python}"\n')
    return str(path)


def test_failure_recorded_and_next_episode_runs(cfg, thumbs, monkeypatch):
    bad = _packaged(cfg, "aaa-bad")
    good = _packaged(cfg, "bbb-good")

    def runner(cmd):
        if "aaa-bad" in cmd[3]:
            raise RuntimeError("boom")

    monkeypatch.setattr(overnight, "default_runner", runner)
    assert overnight.main(["--config", _conf(cfg)]) == 1
    bad = Episode.load(cfg, bad.folder.name)
    good = Episode.load(cfg, good.folder.name)
    assert bad.state == "packaged" and bad._d["errors"][-1]["error"] == "boom"
    assert bad._d["errors"][-1]["step"] == "cues"
    assert good.state == "shorts_rendered"


def test_dry_run_prints_and_changes_nothing(cfg, thumbs, monkeypatch, capsys):
    ep = _packaged(cfg)
    monkeypatch.setattr(overnight, "default_runner", lambda c: pytest.fail("ran"))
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
    monkeypatch.setattr(overnight, "default_runner", lambda c: None)
    assert overnight.main(["--config", _conf(cfg)]) == 1
    assert Episode.load(cfg, good.folder.name).state == "shorts_rendered"


def test_explicit_corrupt_episode_exits_2(cfg):
    bad = cfg.episodes_dir / "2026-W50-aaa-corrupt"
    bad.mkdir(parents=True)
    (bad / "state.json").write_text("{not json")
    assert overnight.main(["--config", _conf(cfg), "--episode", "aaa-corrupt"]) == 2
