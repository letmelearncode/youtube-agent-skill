import json
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import Mock

import pytest

from pipeline.episode import Episode, EpisodeError
from pipeline.youtube import auth, retention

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
def no_ffprobe(monkeypatch):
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
