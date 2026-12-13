"""Daily job: check which private uploads were published, pull retention after 72 h.

For each episode in `uploaded_private`, asks YouTube whether the video is now
public (state -> published). For each `published` episode at least 72 h past
published_at, pulls the retention report (state -> analysed). One log line per
episode goes to <config dir>/daily.log:

    <UTC ISO time> <slug> <published|waiting|analysed|no-data|error> [message]

One episode failing never stops the others. If YouTube auth fails, one
"auth error: <fix>" line is logged. Always exits 0 (launchd must not retry-loop). After the episodes it also writes today's snapshot to
<config dir>/analytics/ (python -m pipeline.analytics), logged as "- analytics N videos".

    python -m pipeline.daily [--dry-run] [--config PATH]
    python -m pipeline.daily plist      print the launchd plist, filled in (--plist also works)

--dry-run makes the same YouTube reads, then prints one "DRY RUN" line per
episode to stdout (would-publish, would-analyse, waiting, no-data, error) with
the state change it would make. It changes no state, writes no report, does not
append to daily.log and does not re-save a refreshed token.

Install the schedule (this job never writes ~/Library or runs launchctl):

    python -m pipeline.daily plist > ~/Library/LaunchAgents/com.ytpipeline.daily.plist
    launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.ytpipeline.daily.plist
"""
import argparse
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from xml.sax.saxutils import escape

from pipeline.config import Config, load_config
from pipeline.episode import Episode, EpisodeError
from pipeline import analytics as analytics_store
from pipeline.youtube import auth, retention, status

RETENTION_DELAY = timedelta(hours=72)
PLIST_TEMPLATE = Path(__file__).parent / "launchd" / "com.ytpipeline.daily.plist"
DEFAULT_PYTHON = Path("~/.venvs/yt-pipeline/bin/python")


def _episodes(cfg: Config) -> list[Episode | tuple[str, Exception]]:
    """Every episode folder; an unreadable one is (folder name, error)."""
    if not cfg.episodes_dir.is_dir():
        return []
    found: list[Episode | tuple[str, Exception]] = []
    for f in sorted(cfg.episodes_dir.iterdir()):
        if (f / "state.json").exists():
            try:
                found.append(Episode.load(cfg, str(f)))
            except (EpisodeError, OSError, ValueError) as e:  # ValueError covers UnicodeDecodeError
                found.append((f.name, e))
    return found


def _handle(ep: Episode, cfg: Config, yt, analytics, now: datetime,
            dry_run: bool = False) -> tuple[str, str] | None:
    """(outcome, message) for an episode in uploaded_private or published, else None."""
    if ep.state == "uploaded_private":
        if dry_run:
            if status.is_public(ep, yt):
                return "would-publish", "uploaded_private -> published"
            return "waiting", ""
        return ("published" if status.check(ep, yt) else "waiting"), ""
    if ep.state == "published":
        if now - ep.published_at < RETENTION_DELAY:
            return "waiting", ""
        if dry_run:
            plan = retention.preview(ep, cfg, analytics)
            return ("no-data", "") if plan is None else ("would-analyse", plan)
        return ("no-data" if retention.report(ep, cfg, analytics) is None else "analysed"), ""
    return None


def run_logged(cfg: Config, yt, analytics, now: datetime,
               dry_run: bool = False) -> list[tuple[str, str, str]]:
    """(slug, outcome, message) per listed episode; dry_run reads only."""
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    results: list[tuple[str, str, str]] = []
    for ep in _episodes(cfg):
        if isinstance(ep, tuple):
            results.append((ep[0], "error", str(ep[1])))
            continue
        try:
            handled = _handle(ep, cfg, yt, analytics, now, dry_run)
        except Exception as e:  # one bad episode must not stop the rest
            results.append((ep.folder.name, "error", _one_line(e)))
            continue
        if handled:
            results.append((ep.folder.name, *handled))
    return results


def run(cfg: Config, yt_client, analytics_client, now: datetime) -> dict[str, str]:
    """slug -> outcome word, for episodes in uploaded_private or published."""
    return {slug: outcome for slug, outcome, _ in run_logged(cfg, yt_client, analytics_client, now)}


def _snapshot(cfg: Config, yt, analytics, now: datetime) -> list[str]:
    """Write today's analytics snapshot (pipeline.analytics); its one log line. Never raises: the
    store reads the channel, not the episode folders, so it works when they are missing."""
    try:
        snap = analytics_store.pull(yt, analytics, now.astimezone(timezone.utc).date())
        analytics_store.save(cfg, snap)
        return [f"{_stamp(now)} - analytics {len(snap['videos'])} videos"]
    except Exception as e:  # noqa: BLE001 - one bad pull must not hide the episode lines
        return [f"{_stamp(now)} - analytics error {_one_line(e)}"]


def _log(cfg: Config, lines: list[str]) -> None:
    cfg.config_dir.mkdir(parents=True, exist_ok=True)
    with open(cfg.config_dir / "daily.log", "a") as f:
        f.writelines(line + "\n" for line in lines)


def _one_line(e: Exception) -> str:
    return " ".join(str(e).split()) or type(e).__name__


def _stamp(now: datetime) -> str:
    return now.astimezone(timezone.utc).isoformat(timespec="seconds")


def render_plist(python: Path | None = None, repo: Path | None = None,
                 home: Path | None = None) -> str:
    """The template with placeholders filled (XML-escaped)."""
    values = {
        "__PYTHON__": python or DEFAULT_PYTHON.expanduser(),
        "__REPO__": repo or Path(__file__).resolve().parents[1],
        "__HOME__": home or Path.home(),
    }
    text = PLIST_TEMPLATE.read_text()
    for key, value in values.items():
        text = text.replace(key, escape(str(value)))
    return text


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m pipeline.daily",
                                 description=__doc__.split("\n")[0])
    ap.add_argument("--config", help="path to config.toml")
    ap.add_argument("command", nargs="?", choices=["plist"],
                    help="plist: print the filled launchd plist and exit")
    ap.add_argument("--plist", action="store_true", help="print the filled launchd plist and exit")
    ap.add_argument("--dry-run", action="store_true",
                    help="read YouTube, print what would change; change nothing, log nothing")
    args = ap.parse_args(argv)
    if args.plist or args.command == "plist":
        sys.stdout.write(render_plist())
        return 0
    cfg = load_config(Path(args.config) if args.config else None)
    now = datetime.now(timezone.utc)
    if args.dry_run:
        return _dry_run(cfg, now)
    try:
        yt, analytics = auth.youtube(cfg), auth.analytics(cfg)
    except Exception as e:  # AuthError, RefreshError, offline, corrupt token: never crash
        _log(cfg, [f"{_stamp(now)} auth error: {_one_line(e)}"])
        return 0
    try:
        lines = [" ".join(filter(None, (_stamp(now), slug, outcome, msg)))
                 for slug, outcome, msg in run_logged(cfg, yt, analytics, now)]
        _log(cfg, lines + _snapshot(cfg, yt, analytics, now))
    except Exception as e:
        try:
            _log(cfg, [f"{_stamp(now)} - error {_one_line(e)}"])
        except Exception:
            pass  # nowhere left to report; launchd.log has stderr
    return 0


def _dry_run(cfg: Config, now: datetime) -> int:
    """The job's reads with every write left out; one "DRY RUN" line per episode on stdout."""
    try:
        yt, analytics = auth.youtube(cfg, save_token=False), auth.analytics(cfg, save_token=False)
    except Exception as e:
        print(f"DRY RUN {_stamp(now)} auth error: {_one_line(e)}")
        return 0
    for slug, outcome, msg in run_logged(cfg, yt, analytics, now, dry_run=True):
        print(" ".join(filter(None, ("DRY RUN", _stamp(now), slug, outcome, msg))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
