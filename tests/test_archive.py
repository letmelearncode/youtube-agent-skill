import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from pipeline import archive
from pipeline.episode import Episode, EpisodeError

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)


def put(folder: Path, rel: str, size: int = 100) -> Path:
    p = folder / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x" * size)
    return p


def episode(cfg, state="uploaded_private", video_id="DJh1EnCUo3w", slug="tata-trusts"):
    ep = Episode.create(cfg, slug)
    f = ep.folder
    # scratch
    put(f, "film/out/chunks/c000.mp4", 1000)
    put(f, "film/out/chunks/c001.mp4", 1000)
    put(f, "film/out/draft.mp4", 500)
    put(f, "film/out/probe/t0001.00.png", 50)
    put(f, "film/audio/mix_music.wav", 300)
    put(f, "out/shorts/short1_raw.mp4", 400)
    # kept
    for rel in ("film/scene.py", "film/photos.json", "film/credits.md", "film/audio/narration.m4a",
                "film/audio/mix.m4a", "film/audio/takes/T01_open.wav", "film/assets/prep/cork.png",
                "out/thumbnail.jpg", "out/captions.srt", "out/shorts/short1_hook.png",
                "meta/title.txt", "reports/draft.srt"):
        put(f, rel)
    # the uploaded videos
    put(f, "out/final.mp4", 5000)
    put(f, "out/final.outro.json", 10)
    put(f, "out/shorts/short1.mp4", 2000)
    put(f, "out/shorts/short1.outro.json", 10)
    ep._d.update(state=state, video_id=video_id)
    ep._save()
    return ep


def names(items, ep):
    return sorted(str(i.path.relative_to(ep.folder.resolve())) for i in items)


def test_scratch_plan_lists_only_scratch(cfg):
    ep = episode(cfg)
    items = archive.plan(ep)
    assert names(items, ep) == ["film/audio/mix_music.wav", "film/out/chunks", "film/out/draft.mp4",
                                "film/out/probe", "out/shorts/short1_raw.mp4"]
    assert sum(i.bytes for i in items) == 2000 + 500 + 50 + 300 + 400


def test_final_adds_the_uploaded_videos_only(cfg):
    ep = episode(cfg, state="published")
    extra = set(names(archive.plan(ep, final=True), ep)) - set(names(archive.plan(ep), ep))
    assert extra == {"out/final.mp4", "out/final.outro.json", "out/shorts/short1.mp4",
                     "out/shorts/short1.outro.json"}


@pytest.mark.parametrize("state", ["proposed", "narrated", "packaged", "rendered", "shorts_rendered",
                                   "final_approved", "ready_to_upload"])
def test_refuses_before_the_video_is_uploaded(cfg, state):
    ep = episode(cfg, state=state)
    with pytest.raises(EpisodeError, match="after the video is uploaded"):
        archive.plan(ep)


def test_final_needs_a_published_episode_with_a_video_id(cfg):
    with pytest.raises(EpisodeError, match="--final"):
        archive.plan(episode(cfg, state="uploaded_private"), final=True)       # private: YouTube copy not public
    with pytest.raises(EpisodeError, match="--final"):
        archive.plan(episode(cfg, state="published", video_id=None, slug="no-id"), final=True)


def test_run_deletes_exactly_the_plan_and_logs_it(cfg):
    ep = episode(cfg)
    freed = archive.run(ep, archive.plan(ep), NOW)
    f = ep.folder
    assert freed == 3250
    assert not (f / "film/out/chunks").exists() and not (f / "film/audio/mix_music.wav").exists()
    for kept in ("film/scene.py", "film/audio/mix.m4a", "film/audio/takes/T01_open.wav", "out/final.mp4",
                 "out/shorts/short1.mp4", "out/thumbnail.jpg", "film/assets/prep/cork.png"):
        assert (f / kept).is_file(), kept
    log = json.loads((f / "reports/archive.json").read_text())
    assert log[0]["at"] == "2026-12-13T12:00:00+00:00" and log[0]["freed_bytes"] == 3250
    assert {"path": "film/out/draft.mp4", "bytes": 500} in log[0]["removed"]
    archive.run(ep, archive.plan(ep), NOW)                      # nothing left: a second entry, zero freed
    assert [e["freed_bytes"] for e in json.loads((f / "reports/archive.json").read_text())] == [3250, 0]


def test_symlinks_are_never_followed_or_removed(cfg, tmp_path):
    ep = episode(cfg)
    outside = tmp_path / "precious"
    outside.mkdir()
    (outside / "keep.txt").write_text("do not delete")
    (ep.folder / "film/out/link").symlink_to(outside)           # a symlink inside the scratch dir
    items = archive.plan(ep)
    assert not any(i.path.name == "link" for i in items)
    archive.run(ep, items, NOW)
    assert (outside / "keep.txt").read_text() == "do not delete"
    assert (ep.folder / "film/out/link").is_symlink()


def test_a_scratch_dir_that_is_itself_a_symlink_is_left_alone(cfg, tmp_path):
    ep = episode(cfg)
    other = tmp_path / "elsewhere"
    other.mkdir()
    (other / "big.bin").write_bytes(b"x" * 10)
    import shutil
    shutil.rmtree(ep.folder / "film/out")
    (ep.folder / "film/out").symlink_to(other)
    archive.run(ep, archive.plan(ep), NOW)
    assert (other / "big.bin").is_file()


def _cfgfile(cfg):
    f = cfg.config_dir / "config.toml"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(f'episodes_dir = "{cfg.episodes_dir}"\nplugin_dir = "{cfg.plugin_dir}"\n'
                 f'cinematic_python = "{cfg.cinematic_python}"\nconfig_dir = "{cfg.config_dir}"\n')
    return str(f)


def test_cli_is_a_dry_run_unless_yes(cfg, capsys):
    ep = episode(cfg)
    c = _cfgfile(cfg)
    assert archive.main(["--episode", ep.folder.name, "--config", c]) == 0
    out = capsys.readouterr().out
    assert "would remove film/out/chunks" in out and "DRY RUN" in out and "add --yes" in out
    assert (ep.folder / "film/out/chunks").is_dir()
    assert not (ep.folder / "reports/archive.json").exists()
    assert archive.main(["--episode", ep.folder.name, "--yes", "--config", c]) == 0
    assert "freed" in capsys.readouterr().out
    assert not (ep.folder / "film/out/chunks").exists()


def test_cli_all_skips_episodes_that_do_not_qualify(cfg, capsys):
    done = episode(cfg, slug="done-one")
    young = episode(cfg, state="packaged", slug="young-one")
    assert archive.main(["--all", "--yes", "--config", _cfgfile(cfg)]) == 0
    out = capsys.readouterr().out
    assert f"skip {young.folder.name}" in out
    assert not (done.folder / "film/out/chunks").exists()
    assert (young.folder / "film/out/chunks").is_dir()            # untouched


def test_cli_single_episode_that_does_not_qualify_exits_2(cfg, capsys):
    ep = episode(cfg, state="packaged")
    assert archive.main(["--episode", ep.folder.name, "--config", _cfgfile(cfg)]) == 2
    assert "after the video is uploaded" in capsys.readouterr().out


def test_human_sizes():
    assert [archive.human(n) for n in (0, 999, 2048, 5 * 1024**2, 3 * 1024**3 + 512 * 1024**2)] == [
        "0 B", "999 B", "2 KB", "5 MB", "3.5 GB"]
