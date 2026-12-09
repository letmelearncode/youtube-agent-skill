"""Shared fixtures: every path points into tmp_path, nothing touches the real home."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.config import Config  # noqa: E402


@pytest.fixture
def cfg(tmp_path) -> Config:
    return Config(
        episodes_dir=tmp_path / "episodes",
        plugin_dir=tmp_path / "plugin",
        cinematic_python=tmp_path / "cinematic" / "bin" / "python",
        config_dir=tmp_path / "config",
        api_audited=False,
        elevenlabs_voice_id=None,
        channel_credit_line="",
    )


@pytest.fixture(autouse=True)
def _outro_check_off(request, monkeypatch):
    """The upload check's end-slide rule (pipeline.outro) needs real rendered files; tests that build
    packages from stand-in files skip it. A test marked `outro_check` keeps it on."""
    if "outro_check" not in request.keywords:
        from pipeline import outro
        monkeypatch.setattr(outro, "missing", lambda ep: [])
