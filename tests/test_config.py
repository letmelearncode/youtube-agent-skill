from pathlib import Path

from pipeline.config import load_config


def test_defaults_when_no_file(tmp_path):
    cfg = load_config(tmp_path / "missing.toml")
    assert cfg.api_audited is False
    assert cfg.episodes_dir.name == "episodes"


def test_reads_toml(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text('api_audited = true\nelevenlabs_voice_id = "abc"\n')
    cfg = load_config(p)
    assert cfg.api_audited is True
    assert cfg.elevenlabs_voice_id == "abc"


def test_expands_user(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text('episodes_dir = "~/eps"\ncinematic_python = "~/py"\n')
    cfg = load_config(p)
    assert cfg.episodes_dir == Path.home() / "eps"
    assert cfg.cinematic_python.is_absolute()
    assert cfg.plugin_dir.is_absolute() and cfg.config_dir.is_absolute()
