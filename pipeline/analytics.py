"""Analytics store: every upload's numbers, kept outside the episode folders.

The retention report in an episode's reports/ dies with the folder, and the folders get moved to
free disk (they were, on 12 Dec 2026, and the daily job went blind). This store reads the channel
itself, so it never needs an episode: it lists the uploads, then pulls each video's views, average
watch time, retention at 0:10 / 0:30 / 1:00, subscribers gained and where its views came from.

    python -m pipeline.analytics pull [--limit N] [--dry-run]     read YouTube, write a snapshot
    python -m pipeline.analytics report [--json]                  print the latest snapshot

One snapshot per UTC day goes to <config dir>/analytics/YYYY-MM-DD.json (a second pull the same day
replaces it), so the history survives and later pulls can be compared. Reads only: it changes
nothing on YouTube and nothing in any episode. --dry-run makes the same reads, prints what it would
write, writes no file and does not re-save a refreshed token.

How to read the report, from the first films (2026-W50):
  - "@0:10" is the share of viewers still watching ten seconds in. The target is 65%. The Tata film
    had 45% and the kiranas film 73%. The first row of YouTube's curve is at 1% of the video, not 0.
  - "subs%" is the share of views that came from the subscriber feed, "ads%" the share YouTube
    labels advertising. A channel with a handful of subscribers and a high subs% is being watched
    by people who already know it; a high ads% means the watch time is bought, not earned.
  - YouTube Analytics lags about two days, so the newest videos show fewer views here than the
    public count. A video with fewer than 20 analytics views is shown but never flagged.
  - Impressions and click-through rate are not in the API. Read them from Studio.
"""
import argparse
import json
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from pipeline.config import Config, load_config

STORE = "analytics"
SECONDS = (10, 30, 60)
TARGET_AT_10S = 65          # percent still watching at 0:10
MIN_VIEWS_TO_FLAG = 20
PAID_NOTE_PCT = 25          # note a video when this share of its views is advertising
DEFAULT_LIMIT = 30
METRICS = "views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained,likes,shares"
METRIC_KEYS = ("views", "minutes", "avg_view_s", "avg_view_pct", "subs_gained", "likes", "shares")
_ISO = re.compile(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$")


def store_dir(cfg: Config) -> Path:
    return cfg.config_dir / STORE


def parse_duration(iso: str) -> int:
    """Seconds from an ISO 8601 duration like PT5M35S; 0 when it does not parse."""
    m = _ISO.match(iso or "")
    if not m:
        return 0
    h, mi, s = (int(x or 0) for x in m.groups())
    return h * 3600 + mi * 60 + s


def retention_at(rows: list[list[float]], seconds: float, duration: float) -> float | None:
    """Percent still watching at `seconds`, from YouTube's curve [[ratio, watch ratio], ...]; None
    when the video is shorter than that or the curve is empty."""
    if not rows or duration <= seconds:
        return None
    ratio = seconds / duration
    nearest = min(rows, key=lambda r: abs(r[0] - ratio))
    return round(nearest[1] * 100, 1)


def list_videos(yt, limit: int) -> tuple[dict, list[dict]]:
    """(channel stats, the `limit` newest uploads with snippet, statistics, status, duration)."""
    ch = yt.channels().list(part="snippet,statistics,contentDetails", mine=True).execute()["items"][0]
    stats = {"title": ch["snippet"]["title"],
             "subscribers": int(ch["statistics"].get("subscriberCount", 0)),
             "views": int(ch["statistics"].get("viewCount", 0)),
             "videos": int(ch["statistics"].get("videoCount", 0))}
    playlist = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    ids, token = [], None
    while len(ids) < limit:
        page = yt.playlistItems().list(part="contentDetails", playlistId=playlist, maxResults=50,
                                       **({"pageToken": token} if token else {})).execute()
        ids += [i["contentDetails"]["videoId"] for i in page.get("items", [])]
        token = page.get("nextPageToken")
        if not token:
            break
    ids = ids[:limit]
    videos = []
    for i in range(0, len(ids), 50):
        resp = yt.videos().list(part="snippet,statistics,status,contentDetails",
                                id=",".join(ids[i:i + 50])).execute()
        for it in resp.get("items", []):
            sn, st = it["snippet"], it.get("statistics", {})
            title = sn["title"]
            videos.append({
                "id": it["id"], "title": title, "published": sn["publishedAt"][:10],
                "kind": "short" if "#shorts" in title.lower() else "video",
                "duration_s": parse_duration(it["contentDetails"]["duration"]),
                "privacy": it["status"]["privacyStatus"],
                "views": int(st.get("viewCount", 0)), "likes": int(st.get("likeCount", 0)),
                "comments": int(st.get("commentCount", 0))})
    videos.sort(key=lambda v: v["published"], reverse=True)
    return stats, videos


def _query(analytics, start: date, end: date, **kw) -> dict:
    return analytics.reports().query(ids="channel==MINE", startDate=start.isoformat(),
                                     endDate=end.isoformat(), **kw).execute()


def pull(yt, analytics, today: date, limit: int = DEFAULT_LIMIT) -> dict:
    """The snapshot dict: channel totals plus, per video, public stats, analytics metrics, retention
    at 0:10/0:30/1:00 and the full curve, and views by traffic source. A video whose analytics
    cannot be read keeps its public stats and an "error" line; one failure never stops the rest."""
    channel, videos = list_videos(yt, limit)
    first = min((date.fromisoformat(v["published"]) for v in videos), default=today)
    by_id: dict[str, list] = {}
    bulk_error = None
    if videos:
        try:
            resp = _query(analytics, first, today, dimensions="video", metrics=METRICS,
                          filters="video==" + ",".join(v["id"] for v in videos))
            by_id = {row[0]: row[1:] for row in resp.get("rows", [])}
        except Exception as e:  # noqa: BLE001 - recorded on every video below
            bulk_error = " ".join(str(e).split())[:200]
    # Every query starts at the oldest upload, not at the video's own publish date: YouTube hides a
    # retention curve when the range holds too few views, and a video made public after its upload
    # (the owner publishes in Studio) has its first views before "publishedAt".
    for v in videos:
        start = first
        v["analytics"] = dict(zip(METRIC_KEYS, by_id[v["id"]])) if v["id"] in by_id else None
        if bulk_error:
            v["error"] = bulk_error
        try:
            curve = _query(analytics, start, today, dimensions="elapsedVideoTimeRatio",
                           metrics="audienceWatchRatio", filters=f"video=={v['id']}").get("rows", [])
            traffic = _query(analytics, start, today, dimensions="insightTrafficSourceType",
                             metrics="views", filters=f"video=={v['id']}").get("rows", [])
        except Exception as e:  # noqa: BLE001
            v["error"] = " ".join(str(e).split())[:200]
            curve, traffic = [], []
        v["retention"] = {str(s): retention_at(curve, s, v["duration_s"]) for s in SECONDS}
        v["curve"] = [round(r[1] * 100, 1) for r in curve]
        v["traffic"] = {name: int(n) for name, n in traffic}
    return {"pulled": today.isoformat(), "channel": channel, "videos": videos}


def save(cfg: Config, snapshot: dict) -> Path:
    d = store_dir(cfg)
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{snapshot['pulled']}.json"
    path.write_text(json.dumps(snapshot, indent=1, ensure_ascii=False) + "\n")
    return path


def latest(cfg: Config) -> dict | None:
    files = sorted(store_dir(cfg).glob("????-??-??.json")) if store_dir(cfg).is_dir() else []
    return json.loads(files[-1].read_text()) if files else None


def _share(v: dict, source: str) -> int | None:
    total = sum(v.get("traffic", {}).values())
    return round(100 * v["traffic"].get(source, 0) / total) if total else None


def flags(v: dict) -> list[str]:
    """Problems worth acting on; empty while the sample is too small to say."""
    a = v.get("analytics") or {}
    at10 = (v.get("retention") or {}).get("10")
    if (a.get("views") or 0) >= MIN_VIEWS_TO_FLAG and at10 is not None and at10 < TARGET_AT_10S:
        return [f"{at10:g}% at 0:10, target {TARGET_AT_10S}%"]
    return []


def _r(x):
    return None if x is None else round(x)


def render_report(snap: dict) -> str:
    ch = snap["channel"]
    out = [f"{ch['title']}: {ch['subscribers']} subscribers, {ch['views']} views, {ch['videos']} videos "
           f"(pulled {snap['pulled']}; Analytics lags about two days)", ""]
    head = f"{'video':<34}{'kind':<6}{'views':>6}{'avg%':>6}{'@0:10':>7}{'@0:30':>7}{'@1:00':>7}{'subs':>5}" \
           f"{'subs%':>6}{'ads%':>6}  flag"
    out.append(head)
    out.append("-" * len(head))
    fmt = lambda x, p="": "-" if x is None else f"{x:g}{p}"          # noqa: E731
    for v in snap["videos"]:
        a, r = v.get("analytics") or {}, v.get("retention") or {}
        title = v["title"] if len(v["title"]) <= 32 else v["title"][:31] + "…"
        n = a.get("views")
        small = "" if (n or 0) >= MIN_VIEWS_TO_FLAG else f"n={n or 0}"
        ads = _share(v, "ADVERTISING")
        paid = f"{ads}% paid views mixed in" if ads is not None and ads >= PAID_NOTE_PCT else ""
        flag = "; ".join(filter(None, [*flags(v), paid])) or small or v.get("error", "")
        out.append(f"{title:<34}{v['kind']:<6}{v['views']:>6}{fmt(round(a['avg_view_pct']) if a.get('avg_view_pct') is not None else None):>6}"
                   f"{fmt(_r(r.get('10'))):>7}{fmt(_r(r.get('30'))):>7}{fmt(_r(r.get('60'))):>7}"
                   f"{fmt(a.get('subs_gained')):>5}{fmt(_share(v, 'SUBSCRIBER')):>6}"
                   f"{fmt(_share(v, 'ADVERTISING')):>6}  {flag}")
    out += ["", "avg% = average share of the video watched; @ columns = percent still watching;",
            "subs% / ads% = share of that video's views from the subscriber feed / from advertising."]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m pipeline.analytics", description=__doc__.split("\n")[0])
    ap.add_argument("command", choices=["pull", "report"])
    ap.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help="newest uploads to read (pull)")
    ap.add_argument("--dry-run", action="store_true", help="pull: read, print, write nothing")
    ap.add_argument("--json", action="store_true", help="report: print the snapshot as JSON")
    ap.add_argument("--config", help="path to config.toml")
    args = ap.parse_args(argv)
    cfg = load_config(Path(args.config) if args.config else None)
    if args.command == "report":
        snap = latest(cfg)
        if snap is None:
            print(f"no snapshot in {store_dir(cfg)}; run: python -m pipeline.analytics pull")
            return 2
        print(json.dumps(snap, indent=1) if args.json else render_report(snap))
        return 0
    from pipeline.youtube import auth
    try:
        keep = not args.dry_run
        yt, analytics = auth.youtube(cfg, save_token=keep), auth.analytics(cfg, save_token=keep)
        snap = pull(yt, analytics, datetime.now(timezone.utc).date(), args.limit)
    except Exception as e:  # noqa: BLE001 - AuthError, RefreshError, HttpError, offline
        print(f"analytics: {' '.join(str(e).split())}")
        return 2
    if args.dry_run:
        print(f"DRY RUN: would write {store_dir(cfg) / (snap['pulled'] + '.json')} "
              f"({len(snap['videos'])} videos)")
        print(render_report(snap))
        return 0
    print(f"{save(cfg, snap)}: {len(snap['videos'])} videos")
    return 0


if __name__ == "__main__":
    sys.exit(main())
