"""Pipeline configuration.

Reads ~/.config/yt-pipeline/config.toml (override with a path argument).
A missing file yields the defaults below with api_audited=False. Any key may
be set in the file; "~" in path values is expanded.

Overnight time limits, in minutes: render_timeout_minutes (the full-film
render, default 360) and step_timeout_minutes (every other plugin step, each
Short and the thumbnail probe included, default 30). A value that is not a
positive finite number is ignored with a warning on stderr.

    from pipeline.config import load_config
    cfg = load_config()
"""
import math
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

DEFAULT_CONFIG_DIR = Path("~/.config/yt-pipeline")
DEFAULT_PLUGIN_DIR = Path(
    "~/.claude/plugins/cache/cinematic-skill/cinematic-skill/1.0.1/skills/cinematic-film"
)
DEFAULT_CINEMATIC_PYTHON = Path("~/claude-folder/.venv-cinematic/bin/python")
REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RENDER_TIMEOUT_MINUTES = 360.0
DEFAULT_STEP_TIMEOUT_MINUTES = 30.0
DEFAULT_GENVIDEO_CAP_USD = 15.0
DEFAULT_GENVIDEO_REROLLS = 2
DEFAULT_RENDER_SIZE = "1920x1080"
RENDER_SIZES = ("1920x1080", "2560x1440", "3840x2160")     # the long film; Shorts stay 1080x1920


@dataclass
class Config:
    episodes_dir: Path
    plugin_dir: Path
    cinematic_python: Path
    config_dir: Path
    api_audited: bool
    elevenlabs_voice_id: str | None
    channel_credit_line: str
    channel_name: str = ""          # the end card on every genvideo Short: name, YouTube and Instagram handles
    youtube_handle: str = ""
    instagram_handle: str = ""
    render_timeout_minutes: float = DEFAULT_RENDER_TIMEOUT_MINUTES
    step_timeout_minutes: float = DEFAULT_STEP_TIMEOUT_MINUTES
    motion2d_python: Path | None = None    # the motion2d style's interpreter; None means cinematic_python
    genvideo_cost_cap_usd: float = DEFAULT_GENVIDEO_CAP_USD      # per episode, every paid call counted
    genvideo_max_rerolls: int = DEFAULT_GENVIDEO_REROLLS          # per shot, after the first take
    render_size: str = DEFAULT_RENDER_SIZE                        # the long film's frame; 3840x2160 uploads sharper


def _minutes(data: dict, key: str, default: float) -> float:
    """A positive finite number of minutes from the file, else the default (bools and strings too)."""
    value = data.get(key, default)
    if isinstance(value, (int, float)) and not isinstance(value, bool) \
            and math.isfinite(value) and value > 0:
        return float(value)
    print(f"config: {key} = {value!r} is not a positive number of minutes; using {default:g}",
          file=sys.stderr)
    return default


def _render_size(data: dict) -> str:
    """One of RENDER_SIZES from the file, else the default with a warning (a typo must not start a 6 h render
    at a size the pipeline never tested)."""
    value = data.get("render_size", DEFAULT_RENDER_SIZE)
    if value in RENDER_SIZES:
        return value
    print(f"config: render_size = {value!r} is not one of {', '.join(RENDER_SIZES)}; using {DEFAULT_RENDER_SIZE}",
          file=sys.stderr)
    return DEFAULT_RENDER_SIZE


def _handle(value) -> str:
    """'@name' from 'name' or '@name'; '' when unset."""
    v = str(value or "").strip().lstrip("@")
    return f"@{v}" if v else ""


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
        channel_name=str(data.get("channel_name", "")).strip(),
        youtube_handle=_handle(data.get("youtube_handle", "")),
        instagram_handle=_handle(data.get("instagram_handle", "")),
        render_timeout_minutes=_minutes(data, "render_timeout_minutes",
                                        DEFAULT_RENDER_TIMEOUT_MINUTES),
        step_timeout_minutes=_minutes(data, "step_timeout_minutes", DEFAULT_STEP_TIMEOUT_MINUTES),
        motion2d_python=Path(data["motion2d_python"]).expanduser() if "motion2d_python" in data else None,
        genvideo_cost_cap_usd=_positive(data, "genvideo_cost_cap_usd", DEFAULT_GENVIDEO_CAP_USD),
        genvideo_max_rerolls=int(_positive(data, "genvideo_max_rerolls", DEFAULT_GENVIDEO_REROLLS, zero=True)),
        render_size=_render_size(data),
    )


def _positive(data: dict, key: str, default: float, zero: bool = False) -> float:
    """A finite number from the file (positive, or also 0 with zero=True), else the default with a warning."""
    value = data.get(key, default)
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) \
            and (value > 0 or (zero and value == 0)):
        return float(value)
    print(f"config: {key} = {value!r} is not a valid number; using {default:g}", file=sys.stderr)
    return float(default)
