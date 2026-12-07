"""Environment doctor: checks everything the pipeline needs and says how to fix it.

Prints one line per check ("ok" or "FAIL" plus a fix hint). Exits 1 if any
required check fails; elevenlabs_key and api_audit are informational and never
fail the run.

    python -m pipeline.doctor [--config PATH]
"""
import argparse
import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from pipeline.config import Config, load_config

MIN_FREE_BYTES = 20 * 1024**3
INFORMATIONAL = {"elevenlabs_key", "api_audit"}
PIPELINE_VENV_PYTHON = Path("~/.venvs/yt-pipeline/bin/python")


@dataclass
class Check:
    name: str
    ok: bool
    fix: str


def elevenlabs_key(cfg: Config) -> str | None:
    """API key from env ELEVENLABS_API_KEY, else <config_dir>/elevenlabs.key."""
    key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    if key:
        return key
    path = cfg.config_dir / "elevenlabs.key"
    if path.is_file():
        return path.read_text().strip() or None
    return None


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
                 f"{free / 1024**3:.1f} GB free at {probe}; need >= 20 GB")


def checks(cfg: Config) -> list[Check]:
    config_file = cfg.config_dir / "config.toml"
    pipeline_python_ok = Path(sys.executable).is_file() or \
        PIPELINE_VENV_PYTHON.expanduser().is_file()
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
        _disk_check(cfg),
        Check("api_audit", True,
              "audited" if cfg.api_audited else
              "uploads are manual until audited; set api_audited = true once approved"),
    ]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", type=Path, default=None, help="alternate config.toml")
    args = ap.parse_args(argv)
    failed = False
    for c in checks(load_config(args.config)):
        show_fix = c.fix and (not c.ok or c.name in INFORMATIONAL)
        print(f"{'ok  ' if c.ok else 'FAIL'} {c.name}" + (f": {c.fix}" if show_fix else ""))
        failed |= not c.ok and c.name not in INFORMATIONAL
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
