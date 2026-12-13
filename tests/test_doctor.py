from datetime import date
import os

from pipeline import doctor


def by_name(cfg):
    return {c.name: c for c in doctor.checks(cfg)}


def test_check_names(cfg):
    assert [c.name for c in doctor.checks(cfg)] == [
        "ffmpeg", "plugin", "cinematic_python", "pipeline_python", "config_file",
        "oauth_token", "elevenlabs_key", "gemini_key", "genvideo_rates", "disk_space", "episodes", "render_size",
        "api_audit", "packs", "motion2d",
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


def _snapshot(cfg, videos=2):
    from pipeline import analytics
    analytics.save(cfg, {"pulled": "2026-12-13", "channel": {}, "videos": [{"id": str(i)} for i in range(videos)]})


def test_episodes_check_is_quiet_without_a_snapshot_or_with_folders(cfg):
    c = by_name(cfg)["episodes"]
    assert c.ok and not c.warn and c.fix == ""                       # nothing known about the channel
    _snapshot(cfg)
    (cfg.episodes_dir / "2026-W50-x").mkdir(parents=True)
    (cfg.episodes_dir / "2026-W50-x" / "state.json").write_text("{}")
    assert not by_name(cfg)["episodes"].warn


def test_episodes_check_warns_when_the_channel_has_videos_but_no_episodes(cfg):
    _snapshot(cfg, videos=7)
    c = by_name(cfg)["episodes"]
    assert c.ok is True and c.warn is True                          # informational: never fails the run
    assert "7 videos" in c.fix and str(cfg.episodes_dir) in c.fix and "Moved?" in c.fix
    cfg.episodes_dir.mkdir(parents=True)                             # an empty folder is the same
    assert by_name(cfg)["episodes"].warn is True


def test_low_disk_hint_points_at_the_archive_command(cfg, monkeypatch):
    monkeypatch.setattr(doctor.shutil, "disk_usage", lambda p: type("U", (), {"free": 1024**3})())
    assert "pipeline.archive" in by_name(cfg)["disk_space"].fix


def test_gemini_key_and_never_printed(cfg, monkeypatch, capsys):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert doctor.gemini_key(cfg) is None
    assert "Gemini TTS" in by_name(cfg)["gemini_key"].fix
    cfg.config_dir.mkdir(exist_ok=True)
    tok = "mock-gemini-value-001"
    (cfg.config_dir / "gemini.key").write_text(tok + "\n")
    assert doctor.gemini_key(cfg) == tok
    monkeypatch.setattr(doctor, "load_config", lambda path=None: cfg)
    doctor.main([])
    out = capsys.readouterr().out
    assert "gemini_key" in out and tok not in out


def test_genvideo_rates_age_check(tmp_path):
    p = tmp_path / "gv"
    p.mkdir()
    (p / "pack.toml").write_text('[rates]\nrates_checked = "unverified"\n')
    assert doctor._genvideo_rates_check(p).warn is True
    (p / "pack.toml").write_text('[rates]\nrates_checked = "2026-09-01"\n')
    c_old = doctor._genvideo_rates_check(p, today=date(2026, 12, 8))
    assert c_old.warn is True and "60" in c_old.fix
    (p / "pack.toml").write_text('[rates]\nrates_checked = "2026-11-20"\n')
    c_ok = doctor._genvideo_rates_check(p, today=date(2026, 12, 8))
    assert c_ok.warn is False and "2026-11-20" in c_ok.fix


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


def test_render_size_check_is_quiet_at_1080p(cfg):
    c = by_name(cfg)["render_size"]
    assert c.ok and not c.warn and c.fix == ""


def test_render_size_4k_warns_when_the_disk_is_short_and_says_so_when_it_is_not(cfg, monkeypatch):
    cfg.render_size = "3840x2160"

    class Free:
        def __init__(self, gb):
            self.free = gb * 1024**3

    monkeypatch.setattr(doctor.shutil, "disk_usage", lambda p: Free(12))
    c = by_name(cfg)["render_size"]
    assert c.ok is True and c.warn is True                       # informational: never fails the run
    assert "40 GB" in c.fix and "12.0 GB" in c.fix and "pipeline.archive" in c.fix
    monkeypatch.setattr(doctor.shutil, "disk_usage", lambda p: Free(60))
    c = by_name(cfg)["render_size"]
    assert c.ok and not c.warn and "3840x2160" in c.fix
