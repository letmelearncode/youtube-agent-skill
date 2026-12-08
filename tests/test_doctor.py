import os

from pipeline import doctor


def by_name(cfg):
    return {c.name: c for c in doctor.checks(cfg)}


def test_check_names(cfg):
    assert [c.name for c in doctor.checks(cfg)] == [
        "ffmpeg", "plugin", "cinematic_python", "pipeline_python", "config_file",
        "oauth_token", "elevenlabs_key", "disk_space", "api_audit", "packs", "motion2d",
    ]


def test_doctor_reports_missing_plugin(cfg):
    plugin = by_name(cfg)["plugin"]
    assert plugin.ok is False
    assert str(cfg.plugin_dir) in plugin.fix


def test_doctor_token_permissions(cfg):
    cfg.config_dir.mkdir()
    token = cfg.config_dir / "token.json"
    token.write_text("{}")
    token.chmod(0o644)
    check = by_name(cfg)["oauth_token"]
    assert check.ok is False
    assert "chmod 600" in check.fix
    token.chmod(0o600)
    assert by_name(cfg)["oauth_token"].ok is True


def test_doctor_token_missing(cfg):
    assert by_name(cfg)["oauth_token"].ok is False


def test_elevenlabs_key_sources(cfg, monkeypatch):
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    assert doctor.elevenlabs_key(cfg) is None
    check = by_name(cfg)["elevenlabs_key"]
    assert check.ok is True and "clone weeks" in check.fix
    cfg.config_dir.mkdir()
    (cfg.config_dir / "elevenlabs.key").write_text("filekey\n")
    assert doctor.elevenlabs_key(cfg) == "filekey"
    monkeypatch.setenv("ELEVENLABS_API_KEY", "envkey")
    assert doctor.elevenlabs_key(cfg) == "envkey"


def test_api_audit_informational(cfg):
    assert by_name(cfg)["api_audit"].ok is True
    assert "manual" in by_name(cfg)["api_audit"].fix


def test_disk_space_low(cfg, monkeypatch):
    class U:
        free = 1 * 1024**3
    monkeypatch.setattr(doctor.shutil, "disk_usage", lambda p: U)
    assert by_name(cfg)["disk_space"].ok is False


def test_main_exit_code(cfg, monkeypatch, capsys):
    monkeypatch.setattr(doctor, "load_config", lambda path=None: cfg)
    assert doctor.main([]) == 1  # plugin etc. missing in tmp cfg
    out = capsys.readouterr().out
    assert "plugin" in out and "FAIL" in out


def test_pipeline_python_missing_venv(cfg, monkeypatch, tmp_path):
    monkeypatch.setattr(doctor, "PIPELINE_VENV_PYTHON", tmp_path / "nope" / "python")
    assert by_name(cfg)["pipeline_python"].ok is False


def test_pipeline_python_present_venv(cfg, monkeypatch, tmp_path):
    py = tmp_path / "venv" / "python"
    py.parent.mkdir()
    py.write_text("")
    monkeypatch.setattr(doctor, "PIPELINE_VENV_PYTHON", py)
    assert by_name(cfg)["pipeline_python"].ok is True


def test_api_audit_true_without_lock_record_warns(cfg, capsys):
    cfg.api_audited = True
    c = by_name(cfg)["api_audit"]
    assert c.ok is True and c.warn is True and "api-lock-test.md" in c.fix
    record = cfg.config_dir / "api-lock-test.md"
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text("2026-12-09: test clip made public in Studio; no lock\n")
    c = by_name(cfg)["api_audit"]
    assert c.ok is True and c.warn is False and "audited" in c.fix


def test_api_audit_false_is_plain_info(cfg):
    c = by_name(cfg)["api_audit"]
    assert c.warn is False and "manual" in c.fix


def test_motion2d_check_is_informational(cfg, tmp_path):
    from types import SimpleNamespace
    c = doctor._motion2d_check(cfg)                      # no interpreter at the tmp path
    assert c.ok and c.warn and "motion2d_python" in c.fix
    py = tmp_path / "py"
    py.write_text("")
    cfg.motion2d_python = py
    c = doctor._motion2d_check(cfg, run=lambda *a, **k: SimpleNamespace(returncode=1))
    assert c.ok and c.warn and "skia" in c.fix
    c = doctor._motion2d_check(cfg, run=lambda *a, **k: SimpleNamespace(returncode=0))
    assert c.ok and not c.warn
