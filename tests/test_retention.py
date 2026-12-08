import json
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import Mock

import pytest

from pipeline.episode import Episode, EpisodeError
from pipeline.youtube import auth, retention

_real_duration = retention.duration
FIX = Path(__file__).parent / "fixtures"
TOOL = Path(__file__).resolve().parent.parent / "skills" / "yt-retention" / "retention.py"


def _fixture(name="analytics_retention.json"):
    return json.loads((FIX / name).read_text())


def _client(payload):
    client = Mock()
    client.reports.return_value.query.return_value.execute.return_value = payload
    return client


def _published(cfg):
    ep = Episode.create(cfg, "jio-400m")
    ep._d.update(state="published", video_id="abcdefghijk", published_at="2026-12-01T10:00:00+00:00")
    ep._save()
    return ep


@pytest.fixture(autouse=True)
def fake_duration(monkeypatch):
    monkeypatch.setattr(retention, "duration", lambda p: 600.0)


def test_fixture_column_order():
    assert [h["name"] for h in _fixture()["columnHeaders"]] == [
        "elapsedVideoTimeRatio", "audienceWatchRatio"]


def test_fetch_scales_to_percent():
    client = _client(_fixture())
    rows = retention.fetch("abcdefghijk", date(2026, 12, 1), date(2026, 12, 7), client)
    assert len(rows) == 100
    assert rows[0] == pytest.approx((1.0, 104.3))      # rewatch: above 100
    assert rows[-1][0] == pytest.approx(100.0)
    client.reports.return_value.query.assert_called_once_with(
        ids="channel==MINE", startDate="2026-12-01", endDate="2026-12-07",
        metrics="audienceWatchRatio", dimensions="elapsedVideoTimeRatio",
        filters="video==abcdefghijk")


def test_fetch_follows_column_headers_when_swapped():
    payload = {"columnHeaders": [{"name": "audienceWatchRatio"}, {"name": "elapsedVideoTimeRatio"}],
               "rows": [[0.9, 0.5]]}
    assert retention.fetch("v", date(2026, 1, 1), date(2026, 1, 2), _client(payload)) == [(50.0, 90.0)]


def test_fetch_no_rows_key():
    assert retention.fetch("v", date(2026, 1, 1), date(2026, 1, 2),
                           _client(_fixture("analytics_empty.json"))) == []


def test_csv_readable_by_retention_tool(tmp_path):
    rows = retention.fetch("v", date(2026, 1, 1), date(2026, 1, 2), _client(_fixture()))
    path = tmp_path / "r.csv"
    retention.write_csv(rows, path)
    assert path.read_text().splitlines()[0] == "position_percent,still_watching_percent"
    out = subprocess.run([sys.executable, str(TOOL), str(path), "--duration", "600", "--json"],
                         capture_output=True, text=True, check=True).stdout
    assert json.loads(out)["points"] == len(_fixture()["rows"])


def test_report_writes_files_and_advances(cfg, monkeypatch):
    ep = _published(cfg)
    (ep.folder / "out").mkdir(exist_ok=True)
    (ep.folder / "out" / "captions.srt").write_text(
        "1\n00:04:42,000 --> 00:04:46,000\nand then the pricing changed\n")
    calls = []
    real = subprocess.run
    monkeypatch.setattr(retention.subprocess, "run",
                        lambda cmd, **kw: calls.append(cmd) or real(cmd, **kw))
    out = retention.report(ep, cfg, _client(_fixture()))
    reports = ep.folder / "reports"
    assert out == reports / "retention.txt"
    assert json.loads((reports / "retention.json").read_text())["points"] == 100
    assert "HOOK LEAK" in (reports / "retention.txt").read_text()
    assert (reports / "retention.csv").is_file()
    assert Episode.load(cfg, ep.folder.name).state == "analysed"
    for cmd in calls:
        assert cmd[:2] == [sys.executable, str(TOOL)]
        assert cmd[cmd.index("--duration") + 1] == "600.0"
        assert cmd[cmd.index("--transcript") + 1] == str(ep.folder / "out" / "captions.srt")


def test_report_window_is_published_date_to_today_utc(cfg):
    ep = _published(cfg)
    client = _client(_fixture())
    retention.report(ep, cfg, client)
    kw = client.reports.return_value.query.call_args.kwargs
    assert kw["startDate"] == "2026-12-01"
    assert kw["endDate"] == datetime.now(timezone.utc).date().isoformat()


def test_no_transcript_flag_without_srt(cfg, monkeypatch):
    ep = _published(cfg)
    seen = []
    monkeypatch.setattr(retention, "_run_tool",
                        lambda c, secs, srt, j: seen.append(srt) or "{}")
    retention.report(ep, cfg, _client(_fixture()))
    assert seen == [None, None]


@pytest.mark.parametrize("payload", [_fixture("analytics_empty.json"),
                                     {"rows": _fixture()["rows"][:7]}])
def test_empty_or_short_rows_leaves_state(cfg, payload):
    ep = _published(cfg)
    assert retention.report(ep, cfg, _client(payload)) is None
    assert ep.state == "published"
    assert not any((ep.folder / "reports").iterdir())
    assert Episode.load(cfg, ep.folder.name).state == "published"


def test_eight_rows_is_enough(cfg):
    ep = _published(cfg)
    assert retention.report(ep, cfg, _client({"rows": _fixture()["rows"][:8]})) is not None
    assert ep.state == "analysed"


def test_tool_failure_raises_with_output_and_does_not_advance(cfg, monkeypatch):
    ep = _published(cfg)
    monkeypatch.setattr(retention.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(
        cmd, 3, stdout="OUT-TEXT", stderr="ERR-TEXT"))
    with pytest.raises(EpisodeError, match="OUT-TEXT[\\s\\S]*ERR-TEXT"):
        retention.report(ep, cfg, _client(_fixture()))
    assert ep.state == "published"
    assert not (ep.folder / "reports" / "retention.json").exists()


@pytest.mark.parametrize("state", ["uploaded_private", "analysed"])
def test_refuses_episode_not_published(cfg, state):
    ep = _published(cfg)
    ep._d["state"] = state
    client = Mock()
    with pytest.raises(EpisodeError, match="published"):
        retention.report(ep, cfg, client)
    client.reports.assert_not_called()


def test_cli_auth_error_exits_2(cfg, tmp_path, monkeypatch, capsys):
    ep = _published(cfg)
    monkeypatch.setattr(retention, "load_config", lambda p=None: cfg)
    assert retention.main(["--episode", ep.folder.name]) == 2   # no token.json in tmp config dir
    assert "python -m pipeline.youtube.auth" in capsys.readouterr().out


def test_cli_success(cfg, monkeypatch, capsys):
    ep = _published(cfg)
    monkeypatch.setattr(retention, "load_config", lambda p=None: cfg)
    monkeypatch.setattr(auth, "analytics", lambda c: _client(_fixture()))
    assert retention.main(["--episode", ep.folder.name]) == 0
    assert "analysed" in capsys.readouterr().out


def test_duration_none_for_missing_file(tmp_path):
    assert _real_duration(tmp_path / "nope.mp4") is None


def test_duration_none_when_ffprobe_fails(tmp_path, monkeypatch):
    f = tmp_path / "final.mp4"
    f.write_bytes(b"x")

    def boom(cmd, **kw):
        raise subprocess.CalledProcessError(1, cmd)
    monkeypatch.setattr(retention.subprocess, "run", boom)
    assert _real_duration(f) is None


def test_duration_none_when_output_unparseable(tmp_path, monkeypatch):
    f = tmp_path / "final.mp4"
    f.write_bytes(b"x")
    monkeypatch.setattr(retention.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(
        cmd, 0, stdout="N/A\n", stderr=""))
    assert _real_duration(f) is None


def test_duration_parses_ffprobe_output(tmp_path, monkeypatch):
    f = tmp_path / "final.mp4"
    f.write_bytes(b"x")
    monkeypatch.setattr(retention.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(
        cmd, 0, stdout="612.5\n", stderr=""))
    assert _real_duration(f) == 612.5


def test_unreadable_duration_raises_and_does_not_advance(cfg, monkeypatch):
    monkeypatch.setattr(retention, "duration", lambda p: None)
    ep = _published(cfg)
    with pytest.raises(EpisodeError, match="cannot read duration"):
        retention.report(ep, cfg, _client(_fixture()))
    assert ep.state == "published"
    assert not any((ep.folder / "reports").iterdir())


def _http_error(status):
    from googleapiclient.errors import HttpError
    return HttpError(Mock(status=status, reason="nope"), b'{"error": "nope"}')


def test_api_http_error_becomes_episode_error(cfg):
    ep = _published(cfg)
    client = Mock()
    client.reports.return_value.query.return_value.execute.side_effect = _http_error(404)
    with pytest.raises(EpisodeError, match="HTTP 404"):
        retention.report(ep, cfg, client)
    assert ep.state == "published"


def test_cli_api_error_exits_2(cfg, monkeypatch, capsys):
    ep = _published(cfg)
    client = Mock()
    client.reports.return_value.query.return_value.execute.side_effect = _http_error(403)
    monkeypatch.setattr(retention, "load_config", lambda p=None: cfg)
    monkeypatch.setattr(auth, "analytics", lambda c: client)
    assert retention.main(["--episode", ep.folder.name]) == 2
    assert "HTTP 403" in capsys.readouterr().out


# -- R29: --dry-run reads the API, writes nothing, changes no state ------------
def _files(folder):
    return sorted(p.relative_to(folder) for p in folder.rglob("*") if p.is_file())


def test_cli_dry_run_reads_api_writes_nothing(cfg, monkeypatch, capsys):
    ep = _published(cfg)
    before = _files(ep.folder)
    got = {}
    monkeypatch.setattr(retention, "load_config", lambda p=None: cfg)
    monkeypatch.setattr(auth, "analytics", lambda c, **kw: got.update(kw) or _client(_fixture()))
    monkeypatch.setattr(retention.subprocess, "run", lambda *a, **k: pytest.fail("tool ran"))
    assert retention.main(["--episode", ep.folder.name, "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "DRY RUN" in out and "100 points" in out
    assert "retention.csv" in out and "published -> analysed" in out
    assert got == {"save_token": False}
    assert _files(ep.folder) == before
    assert Episode.load(cfg, ep.folder.name).state == "published"


def test_cli_dry_run_too_few_points(cfg, monkeypatch, capsys):
    ep = _published(cfg)
    monkeypatch.setattr(retention, "load_config", lambda p=None: cfg)
    monkeypatch.setattr(auth, "analytics", lambda c, **kw: _client(_fixture("analytics_empty.json")))
    assert retention.main(["--episode", ep.folder.name, "--dry-run"]) == 0
    assert "fewer than 8" in capsys.readouterr().out
    assert Episode.load(cfg, ep.folder.name).state == "published"


def test_preview_raises_like_report_when_duration_unreadable(cfg, monkeypatch):
    ep = _published(cfg)
    monkeypatch.setattr(retention, "duration", lambda p: None)
    with pytest.raises(EpisodeError, match="duration"):
        retention.preview(ep, cfg, _client(_fixture()))
    assert not any((ep.folder / "reports").iterdir())


def test_credentials_without_save_do_not_write_token(cfg, monkeypatch):
    from google.oauth2.credentials import Credentials
    cfg.config_dir.mkdir(parents=True)
    auth.token_path(cfg).write_text("{}")

    class Expired:
        valid, expired, refresh_token = False, True, "r"
        refreshed = False

        def refresh(self, request):
            Expired.refreshed = True

        def to_json(self):
            return "{}"

    monkeypatch.setattr(Credentials, "from_authorized_user_file", classmethod(lambda cls, *a: Expired()))
    monkeypatch.setattr(auth, "write_token", lambda *a: pytest.fail("token written"))
    auth.credentials(cfg, save_token=False)
    assert Expired.refreshed
