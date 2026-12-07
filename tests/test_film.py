import pytest

from pipeline.film import film_cmd


def test_film_cmd_shape(cfg, tmp_path):
    scripts = cfg.plugin_dir / "scripts"
    scripts.mkdir(parents=True)
    (scripts / "render.py").write_text("")
    project = tmp_path / "proj"
    cmd = film_cmd(cfg, "render.py", project, "--fps", "30")
    assert cmd == [
        str(cfg.cinematic_python),
        str(scripts / "render.py"),
        "--project",
        str(project),
        "--fps",
        "30",
    ]


def test_film_cmd_missing_script_raises(cfg, tmp_path):
    with pytest.raises(FileNotFoundError):
        film_cmd(cfg, "render.py", tmp_path / "proj")
