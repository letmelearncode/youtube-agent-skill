"""Retention feedback: pull a published video's audience-retention curve and analyse it.

    python -m pipeline.youtube.retention --episode <slug>

Fetches elapsedVideoTimeRatio vs audienceWatchRatio from the YouTube Analytics
API (published_at date .. today, UTC), runs skills/yt-retention/retention.py on
it and saves reports/retention.csv, .json and .txt in the episode folder, then
moves the episode published -> analysed. Fewer than 8 data points (a video that
is too new) writes nothing and leaves the state alone. A missing token prints
the fix and exits 2.
"""
import argparse
import csv
import json
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from pipeline.config import Config, load_config
from pipeline.episode import Episode, EpisodeError
from pipeline.youtube.auth import AuthError

MIN_POINTS = 8   # retention.py refuses fewer
TOOL = Path(__file__).resolve().parents[2] / "skills" / "yt-retention" / "retention.py"
X_COL, Y_COL = "elapsedVideoTimeRatio", "audienceWatchRatio"


def fetch(video_id: str, start: date, end: date, client) -> list[tuple[float, float]]:
    """(position %, still-watching %) rows; audienceWatchRatio may exceed 100 (rewatches)."""
    from googleapiclient.errors import HttpError
    try:
        resp = client.reports().query(
            ids="channel==MINE", startDate=start.isoformat(), endDate=end.isoformat(),
            metrics=Y_COL, dimensions=X_COL, filters=f"video=={video_id}").execute()
    except HttpError as e:
        raise EpisodeError(f"YouTube Analytics request for {video_id} failed "
                           f"(HTTP {e.resp.status}): {e}") from None
    names = [h.get("name") for h in resp.get("columnHeaders") or []]
    xi, yi = (names.index(X_COL), names.index(Y_COL)) if {X_COL, Y_COL} <= set(names) else (0, 1)
    return [(row[xi] * 100, row[yi] * 100) for row in resp.get("rows") or []]


def write_csv(rows: list[tuple[float, float]], path: Path) -> None:
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["position_percent", "still_watching_percent"])
        w.writerows((round(x, 4), round(y, 4)) for x, y in rows)


def duration(video: Path) -> float | None:
    """Seconds from ffprobe, or None when the file or ffprobe is unavailable."""
    if not video.is_file():
        return None
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format.duration", "-of", "csv=p=0",
             str(video)], capture_output=True, text=True, check=True).stdout
        return float(out.strip())
    except (OSError, subprocess.CalledProcessError, ValueError):
        return None


def _run_tool(csv_path: Path, secs: float, srt: Path | None, as_json: bool) -> str:
    cmd = [sys.executable, str(TOOL), str(csv_path)]    # csv first: the tool takes the first bare arg
    cmd += ["--duration", str(secs)]
    if srt:
        cmd += ["--transcript", str(srt)]
    if as_json:
        cmd.append("--json")
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise EpisodeError(f"retention tool failed (exit {proc.returncode})\n"
                           f"stdout: {proc.stdout}\nstderr: {proc.stderr}")
    return proc.stdout


def report(ep: Episode, cfg: Config, client) -> Path | None:
    if ep.state != "published":
        raise EpisodeError(f"retention needs a published episode; {ep.folder.name} is {ep.state}")
    if not ep.video_id or ep.published_at is None:
        raise EpisodeError(f"{ep.folder.name} has no video_id/published_at; "
                           "python -m pipeline.episode link <slug> <url>")
    today = datetime.now(timezone.utc).date()
    rows = fetch(ep.video_id, ep.published_at.astimezone(timezone.utc).date(), today, client)
    if len(rows) < MIN_POINTS:
        return None
    final = ep.folder / "out" / "final.mp4"
    secs = duration(final)
    if secs is None:
        raise EpisodeError(f"cannot read duration of {final} (missing file or ffprobe failed); "
                           "the report needs it to place cliffs in the transcript")
    reports = ep.folder / "reports"
    reports.mkdir(exist_ok=True)
    csv_path = reports / "retention.csv"
    write_csv(rows, csv_path)
    srt = ep.folder / "out" / "captions.srt"
    srt = srt if srt.is_file() else None
    as_json = _run_tool(csv_path, secs, srt, True)
    as_text = _run_tool(csv_path, secs, srt, False)
    (reports / "retention.json").write_text(as_json)
    (reports / "retention.txt").write_text(as_text)
    ep.advance("analysed")
    return reports / "retention.txt"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m pipeline.youtube.retention",
                                 description=__doc__.split("\n")[0])
    ap.add_argument("--episode", required=True)
    ap.add_argument("--config", help="path to config.toml")
    args = ap.parse_args(argv)
    cfg = load_config(Path(args.config) if args.config else None)
    try:
        from pipeline.youtube import auth
        ep = Episode.load(cfg, args.episode)
        path = report(ep, cfg, auth.analytics(cfg))
    except (EpisodeError, AuthError) as e:
        print(e)
        return 2
    if path is None:
        print(f"{ep.folder.name}: fewer than {MIN_POINTS} retention points yet; try again later")
    else:
        print(f"{ep.folder.name}: retention report in {path.parent} ({ep.state})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
