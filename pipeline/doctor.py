"""Environment doctor: checks everything the pipeline needs and says how to fix it.

Prints one line per check ("ok", "WARN" or "FAIL" plus a fix hint). Exits 1 if
any required check fails; elevenlabs_key and api_audit are informational and never
fail the run. api_audit says WARN when api_audited = true but there is no
lock-test record (<config_dir>/api-lock-test.md): docs/api-audit/README.md says to
set the flag only after the lock test or an approved audit, and the record is how
a later session (or another agent) can tell that happened. The episodes check WARNs when the latest
analytics snapshot lists uploads but episodes_dir holds no episode folder (they were moved by hand).
packs validates every pack under packs/ (pipeline.profile): a broken pack fails, and experimental
packs and folders that are not packs yet are reported. motion2d (informational: only motion2d
episodes need it) checks that the motion2d interpreter imports skia and that the pack's fonts are in
place.

    python -m pipeline.doctor [--config PATH]
"""
import argparse
import os
import shutil
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from pipeline.config import Config, load_config

MIN_FREE_BYTES = 20 * 1024**3
INFORMATIONAL = {"elevenlabs_key", "gemini_key", "api_audit", "genvideo_rates", "motion2d", "episodes",
                 "render_size"}
SHOW_FIX = {"packs"}          # printed even when ok: which packs exist and which are experimental
PIPELINE_VENV_PYTHON = Path("~/.venvs/yt-pipeline/bin/python")
RATES_MAX_AGE_DAYS = 60


LOCK_TEST_RECORD = "api-lock-test.md"


@dataclass
class Check:
    name: str
    ok: bool
    fix: str
    warn: bool = False


def _api_audit_check(cfg: Config) -> Check:
    if not cfg.api_audited:
        return Check("api_audit", True,
                     "uploads are manual until audited; set api_audited = true once approved")
    record = cfg.config_dir / LOCK_TEST_RECORD
    if record.is_file() and record.read_text().strip():
        return Check("api_audit", True, f"audited (record: {record})")
    return Check("api_audit", True,
                 f"api_audited = true but there is no lock-test record at {record}. Run the lock test "
                 "in docs/api-audit/README.md and write what it showed (date, result) there, or set "
                 "api_audited = false. API uploads may be locked to private until then", warn=True)


def elevenlabs_key(cfg: Config) -> str | None:
    """API key from env ELEVENLABS_API_KEY, else <config_dir>/elevenlabs.key."""
    key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    if key:
        return key
    path = cfg.config_dir / "elevenlabs.key"
    if path.is_file():
        return path.read_text().strip() or None
    return None


def gemini_key(cfg: Config) -> str | None:
    """API key from env GEMINI_API_KEY, else <config_dir>/gemini.key."""
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if key:
        return key
    path = cfg.config_dir / "gemini.key"
    if path.is_file():
        return path.read_text().strip() or None
    return None


def _genvideo_rates_check(pack_dir: Path | None = None, today: date | None = None) -> Check:
    from pipeline.genvideo import pack as load_gv_pack
    try:
        rates = load_gv_pack(pack_dir).get("rates", {})
    except OSError:
        return Check("genvideo_rates", True, "genvideo pack.toml not found", warn=True)
    checked = str(rates.get("rates_checked", "unverified")).strip()
    if not checked or checked.lower() == "unverified":
        return Check("genvideo_rates", True,
                     "genvideo [rates].rates_checked is unverified; verify Gemini API pricing before paid runs",
                     warn=True)
    try:
        checked_date = date.fromisoformat(checked)
    except ValueError:
        return Check("genvideo_rates", True,
                     f"genvideo [rates].rates_checked={checked!r} is not YYYY-MM-DD", warn=True)
    age = ((today or date.today()) - checked_date).days
    if age > RATES_MAX_AGE_DAYS:
        return Check("genvideo_rates", True,
                     f"genvideo rates_checked {checked} is {age} days old (> {RATES_MAX_AGE_DAYS}); re-verify pricing",
                     warn=True)
    return Check("genvideo_rates", True, f"checked {checked}")


def _token_check(cfg: Config) -> Check:
    token = cfg.config_dir / "token.json"
    if not token.is_file():
        return Check("oauth_token", False, "run: python -m pipeline.youtube.auth")
    if token.stat().st_mode & 0o777 != 0o600:
        return Check("oauth_token", False, f"chmod 600 {token}")
    return Check("oauth_token", True, "")


def _disk_check(cfg: Config) -> Check:
    probe = cfg.episodes_dir
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    free = shutil.disk_usage(probe).free
    ok = free >= MIN_FREE_BYTES
    return Check("disk_space", ok, "" if ok else
                 f"{free / 1024**3:.1f} GB free at {probe}; need >= 20 GB. Free space with "
                 "python -m pipeline.archive --all (a dry run; add --yes to delete)")


def _render_size_check(cfg: Config) -> Check:
    """INFO for the default; WARN when a bigger frame is set and the disk is short for it. A 4K film is four
    times the pixels (a 1080p final was about 1 GB) and renders about four times slower, overnight."""
    from pipeline.config import DEFAULT_RENDER_SIZE
    if cfg.render_size == DEFAULT_RENDER_SIZE:
        return Check("render_size", True, "")
    probe = cfg.episodes_dir
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    free = shutil.disk_usage(probe).free
    need = 40 * 1024**3
    if free >= need:
        return Check("render_size", True, f"{cfg.render_size}: sharper upload, about 4x the render time and disk")
    return Check("render_size", True,
                 f"render_size = {cfg.render_size} needs about 40 GB free ({free / 1024**3:.1f} GB at {probe}); "
                 "free space with python -m pipeline.archive --all, or set render_size back to 1920x1080",
                 warn=True)


def _episodes_check(cfg: Config) -> Check:
    """WARN when the channel has uploads but no episode folder is where the config says. The folders
    were moved by hand once (13 Dec 2026) and the daily job and retention reports went blind."""
    from pipeline import analytics
    folders = ([d for d in cfg.episodes_dir.iterdir() if (d / "state.json").is_file()]
               if cfg.episodes_dir.is_dir() else [])
    snap = analytics.latest(cfg)
    uploads = len(snap["videos"]) if snap else 0
    if folders or not uploads:
        return Check("episodes", True, "")
    return Check("episodes", True,
                 f"no episode folders in {cfg.episodes_dir}, but the channel has {uploads} videos "
                 f"(analytics snapshot {snap['pulled']}). Moved? Restore them or point episodes_dir in "
                 "config.toml at them: the daily job, retention reports and re-renders need them",
                 warn=True)


def _packs_check() -> Check:
    from pipeline import profile
    found = profile.all_packs()
    broken = [f"{k} {n}: {why}" for k, n, why in (x for x in found if not isinstance(x, profile.Pack))
              if not why.startswith("no pack.toml")]
    if broken:
        return Check("packs", False, "fix the pack: " + " | ".join(broken))
    packs = [x for x in found if isinstance(x, profile.Pack)]
    stable = [p.label() for p in packs if p.stable]
    notes = [f"{len(stable)} stable ({', '.join(stable)})"]
    experimental = [p.label() for p in packs if not p.stable]
    if experimental:
        notes.append("experimental, refused at gate 3: " + ", ".join(experimental))
    not_packs = [f"{k} {n}" for k, n, _ in (x for x in found if not isinstance(x, profile.Pack))]
    if not_packs:
        notes.append("not packs yet (no pack.toml): " + ", ".join(not_packs))
    missing = [f"{k} {profile.DEFAULTS[k]}" for k in profile.DEFAULTS
               if not any(p.kind == k and p.name == profile.DEFAULTS[k] and p.stable for p in packs)]
    if missing:
        return Check("packs", False, "the default packs must exist and be stable: " + ", ".join(missing))
    return Check("packs", True, "; ".join(notes), warn=bool(experimental))


def _motion2d_check(cfg: Config, run=None) -> Check:
    import subprocess
    from pipeline.config import REPO_ROOT
    py = cfg.motion2d_python or cfg.cinematic_python
    fonts = REPO_ROOT / "packs" / "styles" / "motion2d" / "fonts"
    if not py.is_file():
        return Check("motion2d", True, f"no interpreter at {py}: set motion2d_python in config.toml "
                     "(only motion2d episodes need it)", warn=True)
    run = run or subprocess.run
    r = run([str(py), "-c", "import skia, numpy, PIL"], capture_output=True, text=True)
    if r.returncode != 0:
        return Check("motion2d", True, f"{py} cannot import skia: {py} -m pip install skia-python numpy pillow",
                     warn=True)
    if not fonts.is_dir() or not any(fonts.glob("*.ttf")):
        return Check("motion2d", True, f"the motion2d pack's fonts are missing from {fonts}", warn=True)
    return Check("motion2d", True, "")


def checks(cfg: Config) -> list[Check]:
    config_file = cfg.config_dir / "config.toml"
    pipeline_python_ok = PIPELINE_VENV_PYTHON.expanduser().is_file()
    return [
        Check("ffmpeg", shutil.which("ffmpeg") is not None, "brew install ffmpeg"),
        Check("plugin", (cfg.plugin_dir / "scripts").is_dir(),
              f"cinematic-film plugin not found at {cfg.plugin_dir}; install the "
              "cinematic-skill plugin or set plugin_dir in config.toml"),
        Check("cinematic_python", cfg.cinematic_python.is_file(),
              f"missing {cfg.cinematic_python}; create the cinematic venv or set "
              "cinematic_python in config.toml"),
        Check("pipeline_python", pipeline_python_ok,
              "create it: python3 -m venv ~/.venvs/yt-pipeline && "
              "~/.venvs/yt-pipeline/bin/pip install -r pipeline/requirements.txt"),
        Check("config_file", config_file.is_file(), f"create {config_file}"),
        _token_check(cfg),
        Check("elevenlabs_key", True,
              "" if elevenlabs_key(cfg) else "needed only for clone weeks"),
        Check("gemini_key", True,
              "" if gemini_key(cfg) else "needed for Gemini TTS and genvideo"),
        _genvideo_rates_check(),
        _disk_check(cfg),
        _episodes_check(cfg),
        _render_size_check(cfg),
        _api_audit_check(cfg),
        _packs_check(),
        _motion2d_check(cfg),
    ]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", type=Path, default=None, help="alternate config.toml")
    args = ap.parse_args(argv)
    failed = False
    for c in checks(load_config(args.config)):
        show_fix = c.fix and (not c.ok or c.name in INFORMATIONAL or c.name in SHOW_FIX)
        tag = "FAIL" if not c.ok else ("WARN" if c.warn else "ok  ")
        print(f"{tag} {c.name}" + (f": {c.fix}" if show_fix else ""))
        failed |= not c.ok and c.name not in INFORMATIONAL
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
