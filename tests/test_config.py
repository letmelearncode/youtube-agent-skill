from pathlib import Path

import pytest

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


def _audited(tmp_path, literal):
    p = tmp_path / "config.toml"
    p.write_text(f"api_audited = {literal}\n")
    return load_config(p).api_audited


def test_api_audited_string_false_is_false(tmp_path):
    assert _audited(tmp_path, '"false"') is False


def test_api_audited_true_is_true(tmp_path):
    assert _audited(tmp_path, "true") is True


def test_api_audited_integer_one_is_false(tmp_path):
    assert _audited(tmp_path, "1") is False


def _conf(tmp_path, text):
    p = tmp_path / "config.toml"
    p.write_text(text)
    return load_config(p)


def test_timeout_defaults(tmp_path):
    cfg = _conf(tmp_path, "")
    assert cfg.render_timeout_minutes == 360 and cfg.step_timeout_minutes == 30


def test_timeouts_read_from_toml(tmp_path):
    cfg = _conf(tmp_path, "render_timeout_minutes = 600\nstep_timeout_minutes = 12.5\n")
    assert cfg.render_timeout_minutes == 600 and cfg.step_timeout_minutes == 12.5


@pytest.mark.parametrize("literal", ['"6h"', "0", "-5", "true", "nan", "inf"])
def test_bad_timeout_falls_back_to_default(tmp_path, capsys, literal):
    cfg = _conf(tmp_path, f"render_timeout_minutes = {literal}\nstep_timeout_minutes = {literal}\n")
    assert cfg.render_timeout_minutes == 360 and cfg.step_timeout_minutes == 30
    assert "render_timeout_minutes" in capsys.readouterr().err


def test_render_size_defaults_to_1080p_and_reads_the_three_allowed_sizes(tmp_path):
    assert load_config(tmp_path / "missing.toml").render_size == "1920x1080"
    for size in ("1920x1080", "2560x1440", "3840x2160"):
        f = tmp_path / "config.toml"
        f.write_text(f'render_size = "{size}"\n')
        assert load_config(f).render_size == size


@pytest.mark.parametrize("literal", ['"4096x2160"', '"1280x720"', '"4k"', "2160", "true", '"3840X2160"'])
def test_a_bad_render_size_falls_back_with_a_warning(tmp_path, capsys, literal):
    f = tmp_path / "config.toml"
    f.write_text(f"render_size = {literal}\n")
    assert load_config(f).render_size == "1920x1080"
    assert "render_size" in capsys.readouterr().err
