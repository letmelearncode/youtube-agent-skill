import plistlib
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from pipeline import daily
from pipeline.episode import Episode, EpisodeError
from pipeline.youtube.auth import AuthError


@pytest.fixture(autouse=True)
def no_snapshot(monkeypatch):
    """The analytics snapshot has its own tests (test_analytics.py); these count log lines."""
    monkeypatch.setattr(daily, "_snapshot", lambda *a, **k: [])

NOW = datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)
TEMPLATE = Path(daily.__file__).parent / "launchd" / "com.ytpipeline.daily.plist"


def _ep(cfg, slug, state, hours_ago=None):
    ep = Episode.create(cfg, slug)
    ep._d["state"] = state
    ep._d["video_id"] = "abcdefghijk"
    if hours_ago is not None:
        ep._d["published_at"] = (NOW - timedelta(hours=hours_ago)).isoformat()
    ep._save()
    return ep


def test_uploaded_private_becomes_published(cfg):
    a = _ep(cfg, "a", "uploaded_private")
    b = _ep(cfg, "b", "uploaded_private")
    with patch("pipeline.daily.status.check", side_effect=[True, False]) as check, \
            patch("pipeline.daily.retention.report") as report:
        assert daily.run(cfg, Mock(), Mock(), NOW) == {a.folder.name: "published", b.folder.name: "waiting"}
    assert check.call_count == 2
    report.assert_not_called()


def test_retention_waits_72h(cfg):
    a = _ep(cfg, "a", "published", hours_ago=71)
    with patch("pipeline.daily.retention.report") as report:
        assert daily.run(cfg, Mock(), Mock(), NOW) == {a.folder.name: "waiting"}
    report.assert_not_called()


def test_retention_runs_at_72h_and_analyses(cfg):
    a = _ep(cfg, "a", "published", hours_ago=72)
    analytics = Mock()
    with patch("pipeline.daily.retention.report", return_value=Path("r.md")) as report:
        assert daily.run(cfg, Mock(), analytics, NOW) == {a.folder.name: "analysed"}
    assert report.call_args.args[2] is analytics


def test_no_data_is_not_error(cfg):
    a = _ep(cfg, "a", "published", hours_ago=100)
    with patch("pipeline.daily.retention.report", return_value=None):
        assert daily.run(cfg, Mock(), Mock(), NOW) == {a.folder.name: "no-data"}


def test_other_states_not_listed(cfg):
    a = _ep(cfg, "a", "analysed")
    b = _ep(cfg, "b", "packaged")
    assert daily.run(cfg, Mock(), Mock(), NOW) == {}


def test_one_episode_error_does_not_stop_others(cfg):
    a = _ep(cfg, "a", "published", hours_ago=100)
    b = _ep(cfg, "b", "published", hours_ago=100)
    with patch("pipeline.daily.retention.report",
               side_effect=[EpisodeError("API down"), Path("r.md")]):
        assert daily.run(cfg, Mock(), Mock(), NOW) == {a.folder.name: "error", b.folder.name: "analysed"}


def test_unreadable_episode_is_error_and_others_continue(cfg):
    b = _ep(cfg, "b", "uploaded_private")
    bad = cfg.episodes_dir / "a-bad"
    bad.mkdir()
    (bad / "state.json").write_text("{not json")
    with patch("pipeline.daily.status.check", return_value=False):
        assert daily.run(cfg, Mock(), Mock(), NOW) == {"a-bad": "error", b.folder.name: "waiting"}


def test_exit_zero_on_errors(cfg, monkeypatch):
    a = _ep(cfg, "a", "published", hours_ago=100)
    monkeypatch.setattr(daily, "load_config", lambda p=None: cfg)
    monkeypatch.setattr(daily.auth, "youtube", lambda c: Mock())
    monkeypatch.setattr(daily.auth, "analytics", lambda c: Mock())
    with patch("pipeline.daily.retention.report", side_effect=EpisodeError("boom\nline2")):
        assert daily.main([]) == 0
    (line,) = (cfg.config_dir / "daily.log").read_text().splitlines()
    ts, slug, outcome, msg = line.split(" ", 3)
    assert datetime.fromisoformat(ts).utcoffset() == timedelta(0)
    assert (slug, outcome, msg) == (a.folder.name, "error", "boom line2")


def test_auth_error_logs_one_line_and_exits_zero(cfg, monkeypatch):
    a = _ep(cfg, "a", "uploaded_private")
    monkeypatch.setattr(daily, "load_config", lambda p=None: cfg)

    def fail(c):
        raise AuthError("no token; run: python -m pipeline.youtube.auth")
    monkeypatch.setattr(daily.auth, "youtube", fail)
    assert daily.main([]) == 0
    (line,) = (cfg.config_dir / "daily.log").read_text().splitlines()
    assert line.split(" ", 1)[1] == "auth error: no token; run: python -m pipeline.youtube.auth"


def test_template_parses_with_placeholders():
    data = plistlib.loads(TEMPLATE.read_bytes())
    assert data["ProgramArguments"] == ["__PYTHON__", "-m", "pipeline.daily"]
    assert data["WorkingDirectory"] == "__REPO__"


def test_non_auth_error_logs_and_exits_zero(cfg, monkeypatch):
    class RefreshError(Exception):
        pass
    monkeypatch.setattr(daily, "load_config", lambda p=None: cfg)

    def fail(c):
        raise RefreshError("token revoked\nby user")
    monkeypatch.setattr(daily.auth, "youtube", fail)
    assert daily.main([]) == 0
    (line,) = (cfg.config_dir / "daily.log").read_text().splitlines()
    assert line.split(" ", 1)[1] == "auth error: token revoked by user"


def test_non_utf8_state_is_error_and_others_continue(cfg):
    b = _ep(cfg, "b", "uploaded_private")
    bad = cfg.episodes_dir / "a-bad"
    bad.mkdir()
    (bad / "state.json").write_bytes(b"\xff\xfe\x00bad")
    with patch("pipeline.daily.status.check", return_value=False):
        assert daily.run(cfg, Mock(), Mock(), NOW) == {"a-bad": "error", b.folder.name: "waiting"}


def test_naive_now_is_treated_as_utc(cfg):
    a = _ep(cfg, "a", "published", hours_ago=100)
    with patch("pipeline.daily.retention.report", return_value=Path("r.md")):
        assert daily.run(cfg, Mock(), Mock(), NOW.replace(tzinfo=None)) == {a.folder.name: "analysed"}


def test_filled_plist_parses_with_right_arguments(tmp_path):
    repo = tmp_path / "My Repo & Co"
    home = tmp_path / "home"
    text = daily.render_plist(Path("/v/bin/python"), repo, home)
    out = tmp_path / "com.ytpipeline.daily.plist"
    out.write_text(text)
    data = plistlib.loads(out.read_bytes())
    assert data["ProgramArguments"] == ["/v/bin/python", "-m", "pipeline.daily"]
    assert data["WorkingDirectory"] == str(repo)
    assert data["StartCalendarInterval"] == {"Hour": 9, "Minute": 0}
    log = f"{home}/.config/yt-pipeline/launchd.log"
    assert data["StandardOutPath"] == data["StandardErrorPath"] == log
    assert "__" not in text


def test_plist_word_matches_flag_and_does_not_run_job(cfg, monkeypatch, capsys):
    def boom(*a, **k):
        raise AssertionError("job must not run")
    monkeypatch.setattr(daily, "load_config", boom)
    monkeypatch.setattr(daily.auth, "youtube", boom)
    monkeypatch.setattr(daily, "_log", boom)
    assert daily.main(["plist"]) == 0
    word = capsys.readouterr().out
    assert daily.main(["--plist"]) == 0
    assert capsys.readouterr().out == word
    assert plistlib.loads(word.encode())["ProgramArguments"][1:] == ["-m", "pipeline.daily"]
    assert not cfg.config_dir.exists()


def test_template_comment_names_unambiguous_command():
    text = TEMPLATE.read_text()
    assert "python -m pipeline.daily plist > ~/Library/LaunchAgents/com.ytpipeline.daily.plist" in text
    assert "launchctl bootstrap gui/$(id -u)" in text


def test_plist_flag_prints_filled_plist(capsys):
    assert daily.main(["--plist"]) == 0
    data = plistlib.loads(capsys.readouterr().out.encode())
    assert data["ProgramArguments"][1:] == ["-m", "pipeline.daily"]
    assert data["WorkingDirectory"] == str(Path(daily.__file__).resolve().parents[1])


@pytest.mark.skipif(not Path("/usr/bin/plutil").exists(), reason="plutil is macOS only")
def test_plutil_lints_template_and_filled_copy(tmp_path):
    filled = tmp_path / "filled.plist"
    filled.write_text(daily.render_plist(Path("/v/bin/python"), tmp_path / "a & b", tmp_path))
    for p in (TEMPLATE, filled):
        r = subprocess.run(["/usr/bin/plutil", "-lint", str(p)], capture_output=True, text=True)
        assert r.returncode == 0, r.stdout + r.stderr


# -- R29: --dry-run --------------------------------------------------------------
FIXTURES = Path(__file__).parent / "fixtures"


def _files(folder):
    return sorted(p.relative_to(folder) for p in folder.rglob("*") if p.is_file())


def test_dry_run_reads_api_and_changes_nothing(cfg, monkeypatch, capsys):
    import json
    a = _ep(cfg, "a", "uploaded_private")
    b = _ep(cfg, "b", "published", hours_ago=100)
    c = _ep(cfg, "c", "published", hours_ago=10)
    d = _ep(cfg, "d", "uploaded_private")
    before = _files(cfg.episodes_dir)
    yt = Mock()
    yt.videos.return_value.list.return_value.execute.side_effect = [
        json.loads((FIXTURES / "videos_list_public.json").read_text()),
        json.loads((FIXTURES / "videos_list_private.json").read_text())]
    analytics = Mock()
    analytics.reports.return_value.query.return_value.execute.return_value = json.loads(
        (FIXTURES / "analytics_retention.json").read_text())
    kwargs = []
    monkeypatch.setattr(daily, "load_config", lambda p=None: cfg)
    monkeypatch.setattr(daily.auth, "youtube", lambda c, **kw: kwargs.append(kw) or yt)
    monkeypatch.setattr(daily.auth, "analytics", lambda c, **kw: kwargs.append(kw) or analytics)
    monkeypatch.setattr(daily.retention, "duration", lambda p: 600.0)
    monkeypatch.setattr(daily, "_log", lambda *a: pytest.fail("daily.log written"))
    # main() reads the real clock, but the episodes' published_at are NOW minus 10 h and 100 h:
    # freeze the clock, or "published 10 h ago" is more than 72 h old once the real date moves on
    monkeypatch.setattr(daily, "datetime", type("Frozen", (datetime,), {"now": classmethod(lambda cls, tz=None: NOW)}))
    assert daily.main(["--dry-run"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert all(line.startswith("DRY RUN ") for line in out)
    by_slug = {line.split()[3]: line for line in out}
    assert "would-publish" in by_slug[a.folder.name] and "uploaded_private -> published" in by_slug[a.folder.name]
    assert "would-analyse" in by_slug[b.folder.name] and "published -> analysed" in by_slug[b.folder.name]
    assert " waiting" in by_slug[c.folder.name] and " waiting" in by_slug[d.folder.name]
    assert kwargs == [{"save_token": False}, {"save_token": False}]
    assert _files(cfg.episodes_dir) == before
    assert [Episode.load(cfg, e.folder.name).state for e in (a, b, c, d)] == [
        "uploaded_private", "published", "published", "uploaded_private"]
    assert not cfg.config_dir.exists()


def test_dry_run_auth_error_prints_and_logs_nothing(cfg, monkeypatch, capsys):
    _ep(cfg, "a", "uploaded_private")
    monkeypatch.setattr(daily, "load_config", lambda p=None: cfg)

    def fail(c, **kw):
        raise AuthError("no token; run: python -m pipeline.youtube.auth")
    monkeypatch.setattr(daily.auth, "youtube", fail)
    monkeypatch.setattr(daily, "_log", lambda *a: pytest.fail("daily.log written"))
    assert daily.main(["--dry-run"]) == 0
    assert "auth error: no token" in capsys.readouterr().out


def test_dry_run_episode_error_is_printed(cfg, monkeypatch, capsys):
    a = _ep(cfg, "a", "published", hours_ago=100)
    monkeypatch.setattr(daily, "load_config", lambda p=None: cfg)
    monkeypatch.setattr(daily.auth, "youtube", lambda c, **kw: Mock())
    monkeypatch.setattr(daily.auth, "analytics", lambda c, **kw: Mock())
    monkeypatch.setattr(daily, "_log", lambda *a: pytest.fail("daily.log written"))
    with patch("pipeline.daily.retention.preview", side_effect=EpisodeError("API down")):
        assert daily.main(["--dry-run"]) == 0
    assert f"{a.folder.name} error API down" in capsys.readouterr().out


def test_plist_still_works_with_dry_run_flag(capsys):
    assert daily.main(["plist", "--dry-run"]) == 0
    assert plistlib.loads(capsys.readouterr().out.encode())["ProgramArguments"][1:] == [
        "-m", "pipeline.daily"]
