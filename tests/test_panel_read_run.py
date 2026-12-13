"""Tests for pipeline.panel.read (pure read-only readers) and pipeline.panel.run (allowlisted runner)."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from pipeline import doctor, profile
from pipeline.config import REPO_ROOT, load_config
from pipeline.episode import STATES, Episode, EpisodeError
from pipeline.panel import read, run
from pipeline.panel.run import DisallowedCommandError, RunResult

D = date(2026, 12, 7)

HI_IN = """status = "experimental"
bcp47 = "hi-IN"
script = "Devanagari"
tts_locale = "hi-IN"
tts_style = ""
caption_language = "hi"
caption_name = "Hindi"
youtube_default_language = "hi"
words_per_minute = 0
scorers = []
"""
SCIENCE = """status = "experimental"
youtube_category_id = "28"
factual = false
default_shorts = 2
"""


@pytest.fixture
def packs(tmp_path, monkeypatch):
    """Copy repo packs plus experimental hi-IN and science packs, matching test_profile.py."""
    root = tmp_path / "packs"
    shutil.copytree(REPO_ROOT / "packs", root, ignore=shutil.ignore_patterns("motion2d"))
    (root / "languages" / "hi-IN").mkdir(exist_ok=True)
    (root / "languages" / "hi-IN" / "pack.toml").write_text(HI_IN)
    (root / "categories" / "science").mkdir()
    (root / "categories" / "science" / "pack.toml").write_text(SCIENCE)
    # Also keep an unbuilt folder with no pack.toml to verify broken/unbuilt reporting.
    (root / "styles" / "motion2d").mkdir()
    monkeypatch.setattr(profile, "PACKS_DIR", root)
    return root


def _to_state(ep: Episode, target: str) -> None:
    gates = {"script_approved": 1, "look_approved": 2, "final_approved": 3}
    while ep.state != target:
        nxt = STATES[STATES.index(ep.state) + 1]
        if nxt in gates:
            ep.approve(gates[nxt])
        ep.advance(nxt)


def _write_valid_package(ep: Episode) -> None:
    (ep.folder / "out").mkdir(parents=True, exist_ok=True)
    (ep.folder / "out" / "final.mp4").write_bytes(b"mp4")
    (ep.folder / "out" / "thumbnail.jpg").write_bytes(b"jpg")
    (ep.folder / "out" / "captions.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nhi\n")
    (ep.folder / "meta" / "title.txt").write_text("Jio at 400M\n")
    (ep.folder / "meta" / "chapters.txt").write_text("0:00 Intro\n0:15 Build\n0:30 Close\n")
    (ep.folder / "meta" / "tags.txt").write_text("jio\ntelecom\n")
    (ep.folder / "film" / "credits.md").write_text("Credits: RIL\n")
    (ep.folder / "meta" / "description.md").write_text(
        "Summary.\n\n0:00 Intro\n0:15 Build\n0:30 Close\n\nCredits: RIL\n"
    )
    (ep.folder / "meta" / "thumbnail.json").write_text(json.dumps({"t": 2.0, "text": "FREE DATA"}))


# ---------------------------------------------------------------------------
# read.py tests
# ---------------------------------------------------------------------------


def test_read_packs_lists_loadable_and_unbuilt(packs):
    summary = read.read_packs()
    names = {(p.kind, p.name) for p in summary.packs}
    assert ("category", "business") in names
    assert ("category", "science") in names
    assert ("language", "en-IN") in names
    assert ("language", "hi-IN") in names
    assert ("style", "documentary") in names
    assert any(b.kind == "style" and b.name == "motion2d" and b.is_unbuilt for b in summary.broken)
    # by_kind only offers packs that load.
    assert {p.name for p in summary.by_kind["style"]} == {"documentary", "genvideo"}
    assert {p.name for p in summary.stable_packs} == {"business", "en-IN", "documentary", "genvideo"}
    assert {p.name for p in summary.experimental_packs} == {"science", "hi-IN"}


def test_read_doctor_summarizes_checks(cfg):
    doc = read.read_doctor(cfg)
    assert doc.checks
    by_name = {c.name: c for c in doc.checks}
    assert by_name["config_file"].status == "FAIL"
    assert by_name["elevenlabs_key"].name == "elevenlabs_key"
    assert doc.fail_count >= 1
    assert doc.ok is False


def test_read_board_empty_and_populated(packs, cfg):
    empty = read.read_board(cfg)
    assert empty.episodes == []
    assert empty.states == STATES
    assert len(empty.state_steps) == len(STATES)

    ep1 = Episode.create(cfg, "jio-400m", when=D)
    _to_state(ep1, "researched")
    ep1.fail("sources", "missing S2")

    ep2 = Episode.create(cfg, "hindi-ep", when=D, language="hi-IN")
    # Legacy state.json without approval source still loads cleanly.
    ep2_state_path = ep2.folder / "state.json"
    ep2_data = json.loads(ep2_state_path.read_text())
    ep2_data["approvals"] = {"1": {"at": "2026-12-07T10:00:00+00:00", "note": "legacy"}}
    ep2_state_path.write_text(json.dumps(ep2_data))

    # Corrupt folder should be surfaced as an episode error without crashing the board.
    bad = cfg.episodes_dir / "2026-W50-corrupt"
    bad.mkdir(parents=True)
    (bad / "state.json").write_text("{broken")

    board = read.read_board(cfg)
    by_folder = {e.folder_name: e for e in board.episodes}
    assert set(by_folder) == {"2026-W50-jio-400m", "2026-W50-hindi-ep", "2026-W50-corrupt"}

    jio = by_folder["2026-W50-jio-400m"]
    assert jio.state == "researched"
    assert jio.state_index == 1
    assert jio.last_error == {"step": "sources", "error": "missing S2", "at": jio.last_error["at"]}
    assert "approve 2026-W50-jio-400m 1" in jio.next_step
    assert jio.profile is not None and not jio.profile.has_experimental

    hi = by_folder["2026-W50-hindi-ep"]
    assert hi.profile is not None and hi.profile.has_experimental
    assert hi.approvals["1"]["note"] == "legacy"

    corrupt = by_folder["2026-W50-corrupt"]
    assert corrupt.error is not None
    assert corrupt.state == "unknown"


def test_read_episode_all_tabs_and_gate(packs, cfg):
    ep = Episode.create(cfg, "jio-400m", when=D)
    (ep.folder / "sources.md").write_text((REPO_ROOT / "tests/fixtures/sources.md").read_text())
    (ep.folder / "script.json").write_text(
        (REPO_ROOT / "tests/fixtures/script_claims.json").read_text()
    )
    probe_dir = ep.folder / "film" / "out" / "probe"
    probe_dir.mkdir(parents=True)
    (probe_dir / "t0002.00.png").write_bytes(b"png")
    (probe_dir / "t0010.50.jpg").write_bytes(b"jpg")

    (ep.folder / "film" / "audio").mkdir(parents=True)
    (ep.folder / "film" / "audio" / "timing.json").write_text(
        json.dumps({"total_duration": 90.0, "segments": []})
    )
    (ep.folder / "meta" / "shorts.json").write_text(
        json.dumps([
            {"t0": 0.0, "t1": 20.0, "hook": "Free internet."},
            {"t0": 30.0, "t1": 35.0, "hook": "Too short"},  # invalid (<15s)
        ])
    )
    (ep.folder / "out" / "shorts" / "short1.mp4").write_bytes(b"short1")
    _write_valid_package(ep)
    _to_state(ep, "researched")
    ep.mark_progress("short1")

    detail = read.read_episode(cfg, "jio-400m")
    assert detail.summary.slug == "jio-400m"
    assert detail.can_change_profile is False
    assert detail.earlier_states == ["proposed"]

    # Script tab
    assert len(detail.script.takes) == 1
    lines = detail.script.takes[0].lines
    assert len(lines) == 3
    assert lines[0].sources[0].id == "S1"
    assert lines[0].sources[0].url == "https://www.ril.com/jio-q4-fy17"
    assert detail.script.sources_problems == []
    assert detail.script.word_count > 0
    assert detail.script.words_per_minute == 150
    assert detail.script.estimated_runtime_seconds is not None
    assert detail.script.estimated_runtime_display != "unmeasured"

    # Look tab
    assert [p.rel_path for p in detail.look.probe_stills] == [
        "film/out/probe/t0002.00.png",
        "film/out/probe/t0010.50.jpg",
    ]
    assert detail.look.has_film_dir is True
    assert detail.look.has_shorts_spans is True

    # Render tab
    assert "short1" in detail.render.progress
    assert detail.render.prep_problems  # missing prep textures
    assert "overnight --dry-run --episode 2026-W50-jio-400m" in detail.render.dry_run_command

    # Shorts tab
    assert len(detail.shorts.spans) == 2
    assert detail.shorts.spans[0].rendered_file is not None
    assert detail.shorts.spans[0].done is True
    assert any("too short" in p for p in detail.shorts.validation_problems)

    # Package tab
    assert detail.package.title == "Jio at 400 million" or detail.package.title == "Jio at 400M"
    assert detail.package.ready_valid is True
    assert detail.package.ready_problems == []
    assert detail.package.thumbnail is not None
    assert detail.package.final_video is not None

    # Gate 1
    gate1 = read.read_gate(cfg, "jio-400m", 1)
    assert gate1.is_at_gate is True
    assert gate1.needed_state == "researched"
    assert gate1.target_state == "script_approved"
    assert gate1.earlier_states == ["proposed"]

    gate2 = read.read_gate(cfg, "jio-400m", 2)
    assert gate2.is_at_gate is False
    assert gate2.needed_state == "scene_built"

    with pytest.raises(EpisodeError):
        read.read_gate(cfg, "jio-400m", 4)


def test_read_episode_unmeasured_wpm_and_factual_false_and_no_writes(packs, cfg):
    ep = Episode.create(cfg, "hi-unmeasured", when=D, language="hi-IN")
    assert read.read_episode(cfg, "hi-unmeasured").can_change_profile is True

    (ep.folder / "script.json").write_text(
        json.dumps({"takes": [{"take": "T1", "lines": [{"id": 1, "text": "Ten words here now."}]}]})
    )
    detail = read.read_episode(cfg, "hi-unmeasured")
    assert detail.script.words_per_minute == 0
    assert detail.script.estimated_runtime_seconds is None
    assert detail.script.estimated_runtime_display == "unmeasured"

    sci = Episode.create(cfg, "sci-ep", when=D, category="science")
    (sci.folder / "script.json").write_text(
        json.dumps({"takes": [{"take": "T1", "lines": [{"id": 1, "text": "400 stars"}]}]})
    )
    before = {p.name: p.read_bytes() for p in sci.folder.iterdir() if p.is_file()}
    sci_detail = read.read_episode(cfg, "sci-ep")
    assert sci_detail.script.sources_problems == []
    assert sci_detail.script.sources_skip_reason and "factual = false" in sci_detail.script.sources_skip_reason
    # Zero writes guarantee.
    read.read_board(cfg)
    read.read_gate(cfg, "sci-ep", 1)
    after = {p.name: p.read_bytes() for p in sci.folder.iterdir() if p.is_file()}
    assert before == after


def test_read_never_exposes_config_toml_secrets(packs, tmp_path):
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    conf = cfg_dir / "config.toml"
    fake_el_key = "sk_" + "a" * 44
    fake_voice_id = "voice_secret_XYZ_987654321"
    fake_credit = "SECRET_CREDIT_LINE_VALUE"
    fake_google_key = "AI" + "za" + "B" * 35
    fake_refresh = "1//" + "0" + "x" * 34
    conf.write_text(
        f'episodes_dir = "{tmp_path / "episodes"}"\n'
        f'config_dir = "{cfg_dir}"\n'
        f'elevenlabs_voice_id = "{fake_voice_id}"\n'
        f'channel_credit_line = "{fake_credit}"\n'
        + "api_" + f'key = "{fake_google_key}"\n'
    )
    (cfg_dir / "elevenlabs.key").write_text(fake_el_key)
    (cfg_dir / "token.json").write_text(json.dumps({"refresh_token": fake_refresh}))

    loaded_cfg = load_config(conf)
    Episode.create(loaded_cfg, "sec-ep", when=D)
    board_repr = repr(read.read_board(loaded_cfg))
    ep_repr = repr(read.read_episode(loaded_cfg, "sec-ep"))
    gate_repr = repr(read.read_gate(loaded_cfg, "sec-ep", 1))
    doc_repr = repr(read.read_doctor(loaded_cfg))
    combined = "\n".join([board_repr, ep_repr, gate_repr, doc_repr])

    for secret in (fake_el_key, fake_voice_id, fake_credit, fake_google_key, fake_refresh):
        assert secret not in combined


# ---------------------------------------------------------------------------
# run.py tests
# ---------------------------------------------------------------------------


def test_build_command_exact_argvs():
    py = sys.executable
    assert run.episode_new_cmd(
        "jio-400m", category="business", language="en-IN", style="documentary", config="/tmp/c.toml"
    ) == [
        py, "-m", "pipeline.episode", "--config", "/tmp/c.toml",
        "new", "jio-400m", "--pipeline", "A", "--category", "business",
        "--language", "en-IN", "--style", "documentary",
    ]
    assert run.episode_profile_cmd("jio-400m", language="hi-IN", config="/tmp/c.toml") == [
        py, "-m", "pipeline.episode", "--config", "/tmp/c.toml",
        "profile", "jio-400m", "--language", "hi-IN",
    ]
    assert run.episode_approve_cmd("jio-400m", 1, note="looks good", config="/tmp/c.toml") == [
        py, "-m", "pipeline.episode", "--config", "/tmp/c.toml",
        "approve", "jio-400m", "1", "--note", "looks good", "--source", "panel",
    ]
    assert run.episode_approve_cmd("jio-400m", 2) == [
        py, "-m", "pipeline.episode", "approve", "jio-400m", "2", "--source", "panel",
    ]
    assert run.episode_reset_to_cmd("jio-400m", "proposed") == [
        py, "-m", "pipeline.episode", "reset-to", "jio-400m", "proposed",
    ]
    assert run.episode_status_cmd("jio-400m") == [
        py, "-m", "pipeline.episode", "status", "jio-400m",
    ]
    assert run.episode_list_cmd() == [py, "-m", "pipeline.episode", "list"]
    assert run.filmcheck_cmd("glyphs", "jio-400m") == [
        py, "-m", "pipeline.filmcheck", "glyphs", "--episode", "jio-400m",
    ]
    assert run.filmcheck_cmd("frames", "jio-400m", size="1080x1920") == [
        py, "-m", "pipeline.filmcheck", "frames", "--episode", "jio-400m", "--size", "1080x1920",
    ]
    assert run.filmcheck_cmd("fonts", "jio-400m", config="/tmp/c.toml") == [
        py, "-m", "pipeline.filmcheck", "fonts", "--episode", "jio-400m", "--config", "/tmp/c.toml",
    ]
    assert run.sources_cmd("jio-400m", config="/tmp/c.toml") == [
        py, "-m", "pipeline.sources", "--episode", "jio-400m", "--config", "/tmp/c.toml",
    ]
    assert run.doctor_cmd(config="/tmp/c.toml") == [
        py, "-m", "pipeline.doctor", "--config", "/tmp/c.toml",
    ]
    assert run.overnight_dry_run_cmd(episode="jio-400m", config="/tmp/c.toml") == [
        py, "-m", "pipeline.overnight", "--dry-run", "--episode", "jio-400m", "--config", "/tmp/c.toml",
    ]


@pytest.mark.parametrize("bad_module", [
    "pipeline.youtube.upload",
    "pipeline.youtube.upload_shorts",
    "pipeline.youtube.auth",
    "pipeline.youtube.status",
    "pipeline.youtube.retention",
    "pipeline.voice.clone",
    "pipeline.voice.gemini_tts",
    "pipeline.package.ready",
    "pipeline.package.thumbnail",
    "pipeline.shorts.render",
    "pipeline.daily",
    "pipeline.profile",
    "os",
    "subprocess",
])
def test_build_command_and_validate_argv_reject_disallowed_modules(bad_module):
    with pytest.raises(DisallowedCommandError):
        run.build_command(bad_module)
    with pytest.raises(DisallowedCommandError):
        run.run_argv([sys.executable, "-m", bad_module])


@pytest.mark.parametrize("bad_sub", ["advance", "link", "voice", "look", "delete", ""])
def test_reject_disallowed_episode_subcommands(bad_sub):
    with pytest.raises(DisallowedCommandError):
        run.build_command("pipeline.episode", subcommand=bad_sub, slug="jio-400m")
    with pytest.raises(DisallowedCommandError):
        run.run_argv([sys.executable, "-m", "pipeline.episode", bad_sub, "jio-400m"])


def test_allowlist_rejections_and_safety_guards():
    py = sys.executable
    # overnight without --dry-run must be refused
    with pytest.raises(DisallowedCommandError):
        run.build_command("pipeline.overnight", dry_run=False, slug="jio-400m")
    with pytest.raises(DisallowedCommandError):
        run.run_argv([py, "-m", "pipeline.overnight", "--episode", "jio-400m"])

    # approve without --source panel or with --source cli must be refused
    with pytest.raises(DisallowedCommandError):
        run.run_argv([py, "-m", "pipeline.episode", "approve", "jio-400m", "1"])
    with pytest.raises(DisallowedCommandError):
        run.run_argv([py, "-m", "pipeline.episode", "approve", "jio-400m", "1", "--source", "cli"])
    with pytest.raises(DisallowedCommandError):
        run.episode_approve_cmd("jio-400m", 4)
    with pytest.raises(DisallowedCommandError):
        run.episode_approve_cmd("jio-400m", True)  # type: ignore[arg-type]

    # filmcheck disallowed check or --size on glyphs
    with pytest.raises(DisallowedCommandError):
        run.filmcheck_cmd("audio", "jio-400m")
    with pytest.raises(DisallowedCommandError):
        run.filmcheck_cmd("glyphs", "jio-400m", size="1080x1920")

    # non-sys.executable and shell commands rejected
    with pytest.raises(DisallowedCommandError):
        run.run_argv(["/bin/sh", "-c", "echo pwned"])
    with pytest.raises(DisallowedCommandError):
        run.run_argv(["python3", "-m", "pipeline.doctor"])

    # flag injection / NUL / newline rejected
    with pytest.raises(DisallowedCommandError):
        run.episode_new_cmd("--help")
    with pytest.raises(DisallowedCommandError):
        run.episode_status_cmd("jio\n400m")
    with pytest.raises(DisallowedCommandError):
        run.episode_approve_cmd("jio-400m", 1, note="bad\x00note")


def test_run_argv_uses_shell_false_and_captures_output(monkeypatch):
    seen = {}

    def fake_run(cmd, **kwargs):
        seen["cmd"] = cmd
        seen["kwargs"] = kwargs
        return subprocess.CompletedProcess(cmd, 0, stdout="ok out\n", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    res = run.run_doctor()
    assert res.ok is True
    assert res.exit_code == 0
    assert res.stdout == "ok out\n"
    assert res.stderr == ""
    assert res.cmd == [sys.executable, "-m", "pipeline.doctor"]
    assert seen["kwargs"]["shell"] is False
    assert seen["kwargs"]["capture_output"] is True
    assert seen["kwargs"]["text"] is True


def test_run_end_to_end_cli_with_tmp_config(cfg, tmp_path):
    conf = tmp_path / "config.toml"
    conf.write_text(f'episodes_dir = "{cfg.episodes_dir}"\nconfig_dir = "{cfg.config_dir}"\n')

    # Unknown pack in subprocess is refused by the CLI (exit 2); hi-IN is a real (experimental) pack now
    r_unknown = run.run_episode_new("panel-ep", language="ta-IN", config=conf)
    assert r_unknown.ok is False and r_unknown.exit_code == 2
    assert "ta-IN" in r_unknown.stdout

    # Create episode via run.py using real repo packs
    r_new = run.run_episode_new(
        "panel-ep", category="business", language="en-IN", style="documentary", config=conf
    )
    assert r_new.ok is True
    assert "panel-ep" in r_new.stdout

    # List via run.py
    r_list = run.run_episode_list(config=conf)
    assert r_list.ok is True and "panel-ep" in r_list.stdout

    # Update profile while proposed
    r_prof = run.run_episode_profile("panel-ep", language="en-IN", config=conf)
    assert r_prof.ok is True
    assert "en-IN" in r_prof.stdout

    # Approve at wrong state -> CLI refusal surfaces with exit_code 2
    r_bad = run.run_episode_approve("panel-ep", 1, note="too early", config=conf)
    assert r_bad.ok is False
    assert r_bad.exit_code == 2
    assert "researched" in r_bad.stdout

    # Advance to researched, then approve from panel -> records source == "panel" & note
    ep = Episode.load(cfg, "panel-ep")
    ep.advance("researched")
    r_ok = run.run_episode_approve("panel-ep", 1, note="panel check", config=conf)
    assert r_ok.ok is True
    saved = json.loads((ep.folder / "state.json").read_text())
    assert saved["approvals"]["1"]["source"] == "panel"
    assert saved["approvals"]["1"]["note"] == "panel check"

    # Reset back to proposed via run.py
    r_reset = run.run_episode_reset_to("panel-ep", "proposed", config=conf)
    assert r_reset.ok is True
    assert Episode.load(cfg, "panel-ep").state == "proposed"

    # Sources check via run.py
    r_src = run.run_sources("panel-ep", config=conf)
    assert r_src.ok is True

    # Overnight --dry-run via run.py
    r_dry = run.run_overnight_dry_run(episode="panel-ep", config=conf)
    assert r_dry.ok is True
    assert "skip" in r_dry.stdout
