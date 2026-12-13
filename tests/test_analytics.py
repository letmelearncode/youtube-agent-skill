import json
from datetime import date
from unittest.mock import Mock

import pytest

from pipeline import analytics as store

TODAY = date(2026, 12, 13)


def curve(*pairs):
    """Rows like YouTube's: [ratio, watch ratio], 100 of them, linear between the given points."""
    pts = dict(pairs)
    rows, last = [], 1.0
    for i in range(1, 101):
        last = pts.get(i, last)
        rows.append([i / 100, last])
    return rows


class FakeAnalytics:
    """reports().query(**kw).execute(), answered by the query's dimension."""
    def __init__(self, bulk, curves, traffic, fail_for=(), fail_bulk=False):
        self.bulk, self.curves, self.traffic = bulk, curves, traffic
        self.fail_for, self.fail_bulk, self.calls = set(fail_for), fail_bulk, []

    def reports(self):
        return self

    def query(self, **kw):
        self.kw = kw
        self.calls.append(kw)
        return self

    def execute(self):
        dim, flt = self.kw["dimensions"], self.kw["filters"]
        vid = flt.split("==")[1]
        if dim == "video":
            if self.fail_bulk:
                raise RuntimeError("HTTP 403 forbidden\nfor this query")
            return {"rows": self.bulk}
        if vid in self.fail_for:
            raise RuntimeError("HTTP 400 bad request")
        return {"rows": (self.curves if dim == "elapsedVideoTimeRatio" else self.traffic)[vid]}


def make_yt():
    yt = Mock()
    yt.channels.return_value.list.return_value.execute.return_value = {"items": [{
        "snippet": {"title": "The Business Decode"},
        "statistics": {"subscriberCount": "5", "viewCount": "329", "videoCount": "2"},
        "contentDetails": {"relatedPlaylists": {"uploads": "UUx"}}}]}
    yt.playlistItems.return_value.list.return_value.execute.return_value = {
        "items": [{"contentDetails": {"videoId": "short000001"}}, {"contentDetails": {"videoId": "long0000001"}}]}
    yt.videos.return_value.list.return_value.execute.return_value = {"items": [
        {"id": "long0000001", "snippet": {"title": "Why a Charity Owns 66% of Tata Sons", "publishedAt": "2026-12-10T12:00:00Z"},
         "statistics": {"viewCount": "129", "likeCount": "5", "commentCount": "1"},
         "status": {"privacyStatus": "public"}, "contentDetails": {"duration": "PT5M35S"}},
        {"id": "short000001", "snippet": {"title": "Outvoted 4-1 #Shorts", "publishedAt": "2026-12-11T12:00:00Z"},
         "statistics": {"viewCount": "40", "likeCount": "2"},
         "status": {"privacyStatus": "public"}, "contentDetails": {"duration": "PT57S"}}]}
    return yt


def make_analytics(**kw):
    return FakeAnalytics(
        bulk=[["long0000001", 54, 14, 71, 21.4, 1, 5, 0], ["short000001", 38, 8, 30, 53.5, 0, 2, 0]],
        curves={"long0000001": curve((3, 0.45), (8, 0.18)), "short000001": curve((18, 0.8))},
        traffic={"long0000001": [["SUBSCRIBER", 48], ["RELATED_VIDEO", 2], ["ADVERTISING", 4]],
                 "short000001": [["SHORTS", 30]]}, **kw)


def test_parse_duration():
    assert store.parse_duration("PT5M35S") == 335
    assert store.parse_duration("PT42S") == 42
    assert store.parse_duration("PT1H2M3S") == 3723
    assert store.parse_duration("PT1M") == 60
    assert store.parse_duration("garbage") == 0


def test_retention_at_uses_the_nearest_point_and_skips_short_videos():
    rows = curve((3, 0.45))
    assert store.retention_at(rows, 10, 335) == 45.0      # 10/335 = 3% of the video
    assert store.retention_at(rows, 1, 335) == 100.0
    assert store.retention_at(rows, 60, 42) is None       # the video ends before 1:00
    assert store.retention_at([], 10, 335) is None


def test_pull_builds_the_snapshot():
    snap = store.pull(make_yt(), make_analytics(), TODAY)
    assert snap["pulled"] == "2026-12-13"
    assert snap["channel"] == {"title": "The Business Decode", "subscribers": 5, "views": 329, "videos": 2}
    short, long_ = snap["videos"]                           # newest first
    assert (short["id"], short["kind"]) == ("short000001", "short")
    assert (long_["id"], long_["kind"], long_["duration_s"]) == ("long0000001", "video", 335)
    assert long_["analytics"]["views"] == 54 and long_["analytics"]["avg_view_pct"] == 21.4
    assert long_["retention"] == {"10": 45.0, "30": 18.0, "60": 18.0}
    assert len(long_["curve"]) == 100
    assert long_["traffic"] == {"SUBSCRIBER": 48, "RELATED_VIDEO": 2, "ADVERTISING": 4}
    assert short["retention"]["60"] is None


def test_every_query_starts_at_the_oldest_upload():
    # a short made public a day later must still be asked from the first day, or YouTube may hide
    # its retention curve for lack of views in the range
    an = make_analytics()
    store.pull(make_yt(), an, TODAY)
    assert {c["startDate"] for c in an.calls} == {"2026-12-10"}
    assert all(c["endDate"] == "2026-12-13" for c in an.calls)


def test_one_video_failing_does_not_stop_the_rest():
    snap = store.pull(make_yt(), make_analytics(fail_for=["short000001"]), TODAY)
    short, long_ = snap["videos"]
    assert "400" in short["error"] and short["retention"] == {"10": None, "30": None, "60": None}
    assert "error" not in long_ and long_["retention"]["10"] == 45.0


def test_bulk_failure_keeps_public_stats_and_records_the_error():
    snap = store.pull(make_yt(), make_analytics(fail_bulk=True), TODAY)
    for v in snap["videos"]:
        assert v["analytics"] is None and "403 forbidden for this query" in v["error"]
        assert v["views"] > 0


def test_save_and_latest(cfg):
    assert store.latest(cfg) is None
    snap = store.pull(make_yt(), make_analytics(), TODAY)
    path = store.save(cfg, snap)
    assert path == cfg.config_dir / "analytics" / "2026-12-13.json"
    assert cfg.episodes_dir not in path.parents                # the whole point: not in an episode
    newer = dict(snap, pulled="2026-12-14")
    store.save(cfg, newer)
    store.save(cfg, dict(snap, channel=dict(snap["channel"], subscribers=9)))   # same day: replaced
    assert store.latest(cfg)["pulled"] == "2026-12-14"
    assert json.loads(path.read_text())["channel"]["subscribers"] == 9
    assert len(list(path.parent.glob("*.json"))) == 2


def test_report_flags_a_leak_only_with_enough_views():
    snap = store.pull(make_yt(), make_analytics(), TODAY)
    text = store.render_report(snap)
    assert "The Business Decode: 5 subscribers, 329 views" in text
    long_row = next(r for r in text.splitlines() if r.startswith("Why a Charity"))
    assert "45% at 0:10, target 65%" in long_row
    assert long_row.split()[-1] != "-"
    short_row = next(r for r in text.splitlines() if r.startswith("Outvoted"))
    assert "target" not in short_row                         # 38 views, retention fine
    # 89% of the long film's views came from the subscriber feed
    assert " 89 " in long_row


def test_small_samples_are_never_flagged():
    snap = store.pull(make_yt(), make_analytics(), TODAY)
    snap["videos"][1]["analytics"]["views"] = 11
    assert store.flags(snap["videos"][1]) == []
    row = next(r for r in store.render_report(snap).splitlines() if r.startswith("Why a Charity"))
    assert "n=11" in row and "target" not in row


def _cfgfile(cfg):
    f = cfg.config_dir / "config.toml"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(f'episodes_dir = "{cfg.episodes_dir}"\nplugin_dir = "{cfg.plugin_dir}"\n'
                 f'cinematic_python = "{cfg.cinematic_python}"\nconfig_dir = "{cfg.config_dir}"\n')
    return f


def test_cli_report_without_a_snapshot(cfg, capsys):
    assert store.main(["report", "--config", str(_cfgfile(cfg))]) == 2
    assert "pipeline.analytics pull" in capsys.readouterr().out


def test_cli_pull_writes_and_report_reads(cfg, capsys, monkeypatch):
    from pipeline.youtube import auth
    kwargs = []
    monkeypatch.setattr(auth, "youtube", lambda c, **kw: kwargs.append(kw) or make_yt())
    monkeypatch.setattr(auth, "analytics", lambda c, **kw: kwargs.append(kw) or make_analytics())
    f = str(_cfgfile(cfg))
    assert store.main(["pull", "--config", f]) == 0
    assert "2 videos" in capsys.readouterr().out
    assert store.main(["report", "--config", f]) == 0
    assert "Why a Charity Owns 66% of Tata" in capsys.readouterr().out
    assert store.main(["report", "--json", "--config", f]) == 0
    assert json.loads(capsys.readouterr().out)["channel"]["subscribers"] == 5
    assert kwargs == [{"save_token": True}, {"save_token": True}]


def test_cli_dry_run_writes_nothing_and_keeps_the_token(cfg, capsys, monkeypatch):
    from pipeline.youtube import auth
    kwargs = []
    monkeypatch.setattr(auth, "youtube", lambda c, **kw: kwargs.append(kw) or make_yt())
    monkeypatch.setattr(auth, "analytics", lambda c, **kw: kwargs.append(kw) or make_analytics())
    assert store.main(["pull", "--dry-run", "--config", str(_cfgfile(cfg))]) == 0
    assert capsys.readouterr().out.startswith("DRY RUN: would write")
    assert store.latest(cfg) is None
    assert kwargs == [{"save_token": False}, {"save_token": False}]


def test_cli_pull_auth_failure_exits_2(cfg, capsys, monkeypatch):
    from pipeline.youtube import auth

    def boom(c, **kw):
        raise auth.AuthError("no token; run auth")
    monkeypatch.setattr(auth, "youtube", boom)
    assert store.main(["pull", "--config", str(_cfgfile(cfg))]) == 2
    assert "no token" in capsys.readouterr().out


def test_report_notes_paid_views():
    snap = store.pull(make_yt(), make_analytics(), TODAY)
    snap["videos"][1]["traffic"] = {"ADVERTISING": 36, "SUBSCRIBER": 5, "YT_CHANNEL": 9}
    row = next(r for r in store.render_report(snap).splitlines() if r.startswith("Why a Charity"))
    assert "72% paid views mixed in" in row
    snap["videos"][1]["traffic"] = {"ADVERTISING": 4, "SUBSCRIBER": 48}
    row = next(r for r in store.render_report(snap).splitlines() if r.startswith("Why a Charity"))
    assert "paid" not in row


def test_daily_snapshot_logs_one_line_and_saves(cfg):
    from datetime import datetime, timezone
    from pipeline import daily
    now = datetime(2026, 12, 13, 3, 30, tzinfo=timezone.utc)
    assert daily._snapshot(cfg, make_yt(), make_analytics(), now) == [
        "2026-12-13T03:30:00+00:00 - analytics 2 videos"]
    assert store.latest(cfg)["pulled"] == "2026-12-13"


def test_daily_snapshot_failure_is_one_log_line_not_a_crash(cfg):
    from datetime import datetime, timezone
    from pipeline import daily
    yt = Mock()
    yt.channels.return_value.list.return_value.execute.side_effect = RuntimeError("quota\nexceeded")
    now = datetime(2026, 12, 13, 3, 30, tzinfo=timezone.utc)
    assert daily._snapshot(cfg, yt, make_analytics(), now) == [
        "2026-12-13T03:30:00+00:00 - analytics error quota exceeded"]
    assert store.latest(cfg) is None
