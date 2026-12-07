"""Daily job: check which private uploads were published, pull retention after 72 h.

For each episode in `uploaded_private`, asks YouTube whether the video is now
public (state -> published). For each `published` episode at least 72 h past
published_at, pulls the retention report (state -> analysed). One log line per
episode goes to <config dir>/daily.log:

    <UTC ISO time> <slug> <published|waiting|analysed|no-data|error> [message]

One episode failing never stops the others. If YouTube auth fails, one
"auth error: <fix>" line is logged. Always exits 0 (launchd must not retry-loop).

    python -m pipeline.daily [--config PATH]
    python -m pipeline.daily plist      print the launchd plist, filled in (--plist also works)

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


def _handle(ep: Episode, cfg: Config, yt, analytics, now: datetime) -> str | None:
    if ep.state == "uploaded_private":
        return "published" if status.check(ep, yt) else "waiting"
    if ep.state == "published":
        if now - ep.published_at < RETENTION_DELAY:
            return "waiting"
        return "no-data" if retention.report(ep, cfg, analytics) is None else "analysed"
    return None


def run_logged(cfg: Config, yt, analytics, now: datetime) -> list[tuple[str, str, str]]:
    """(slug, outcome, message) per listed episode."""
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    results: list[tuple[str, str, str]] = []
    for ep in _episodes(cfg):
        if isinstance(ep, tuple):
            results.append((ep[0], "error", str(ep[1])))
            continue
        try:
            outcome = _handle(ep, cfg, yt, analytics, now)
        except Exception as e:  # one bad episode must not stop the rest
            results.append((ep.folder.name, "error", _one_line(e)))
            continue
        if outcome:
            results.append((ep.folder.name, outcome, ""))
    return results


def run(cfg: Config, yt_client, analytics_client, now: datetime) -> dict[str, str]:
    """slug -> outcome word, for episodes in uploaded_private or published."""
    return {slug: outcome for slug, outcome, _ in run_logged(cfg, yt_client, analytics_client, now)}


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
    args = ap.parse_args(argv)
    if args.plist or args.command == "plist":
        sys.stdout.write(render_plist())
        return 0
    cfg = load_config(Path(args.config) if args.config else None)
    now = datetime.now(timezone.utc)
    try:
        yt, analytics = auth.youtube(cfg), auth.analytics(cfg)
    except Exception as e:  # AuthError, RefreshError, offline, corrupt token: never crash
        _log(cfg, [f"{_stamp(now)} auth error: {_one_line(e)}"])
        return 0
    try:
        lines = [" ".join(filter(None, (_stamp(now), slug, outcome, msg)))
                 for slug, outcome, msg in run_logged(cfg, yt, analytics, now)]
        _log(cfg, lines)
    except Exception as e:
        try:
            _log(cfg, [f"{_stamp(now)} - error {_one_line(e)}"])
        except Exception:
            pass  # nowhere left to report; launchd.log has stderr
    return 0


if __name__ == "__main__":
    sys.exit(main())
