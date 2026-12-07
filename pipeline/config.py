"""Pipeline configuration.

Reads ~/.config/yt-pipeline/config.toml (override with a path argument).
A missing file yields the defaults below with api_audited=False. Any key may
be set in the file; "~" in path values is expanded.

    from pipeline.config import load_config
    cfg = load_config()
"""
import tomllib
from dataclasses import dataclass
from pathlib import Path

DEFAULT_CONFIG_DIR = Path("~/.config/yt-pipeline")
DEFAULT_PLUGIN_DIR = Path(
    "~/.claude/plugins/cache/cinematic-skill/cinematic-skill/1.0.1/skills/cinematic-film"
)
DEFAULT_CINEMATIC_PYTHON = Path("~/claude-folder/.venv-cinematic/bin/python")
REPO_ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Config:
    episodes_dir: Path
    plugin_dir: Path
    cinematic_python: Path
    config_dir: Path
    api_audited: bool
    elevenlabs_voice_id: str | None
    channel_credit_line: str


def load_config(path: Path | None = None) -> Config:
    if path is None:
        path = DEFAULT_CONFIG_DIR.expanduser() / "config.toml"
    data = tomllib.loads(path.read_text()) if path.is_file() else {}

    def p(key: str, default: Path) -> Path:
        return Path(data.get(key, default)).expanduser()

    return Config(
        episodes_dir=p("episodes_dir", REPO_ROOT / "episodes"),
        plugin_dir=p("plugin_dir", DEFAULT_PLUGIN_DIR),
        cinematic_python=p("cinematic_python", DEFAULT_CINEMATIC_PYTHON),
        config_dir=p("config_dir", DEFAULT_CONFIG_DIR),
        api_audited=data.get("api_audited") is True,  # only a real TOML true enables live upload
        elevenlabs_voice_id=data.get("elevenlabs_voice_id"),
        channel_credit_line=str(data.get("channel_credit_line", "")),
    )
