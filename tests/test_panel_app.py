"""FastAPI TestClient, action, media security, and secrets_scan tests for pipeline.panel."""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pipeline import profile, secrets_scan
from pipeline.config import REPO_ROOT, load_config
from pipeline.episode import STATES, Episode
from pipeline.panel import __main__ as panel_main
from pipeline.panel.app import create_app
from pipeline.panel.run import RunResult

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
    root = tmp_path / "packs"
    shutil.copytree(REPO_ROOT / "packs", root, ignore=shutil.ignore_patterns("motion2d"))
    (root / "languages" / "hi-IN").mkdir(exist_ok=True)
    (root / "languages" / "hi-IN" / "pack.toml").write_text(HI_IN)
    (root / "categories" / "science").mkdir()
    (root / "categories" / "science" / "pack.toml").write_text(SCIENCE)
    # Unbuilt folder (no pack.toml) + broken pack.toml
    (root / "styles" / "motion2d").mkdir()
    (root / "styles" / "broken_style").mkdir()
    (root / "styles" / "broken_style" / "pack.toml").write_text("status = 'stable'\n")
    monkeypatch.setattr(profile, "PACKS_DIR", root)
    return root


def _to_state(ep: Episode, target: str) -> None:
    gates = {"script_approved": 1, "look_approved": 2, "final_approved": 3}
    while ep.state != target:
        nxt = STATES[STATES.index(ep.state) + 1]
        if nxt in gates:
            ep.approve(gates[nxt])
        ep.advance(nxt)


def _populate_rich_episode(ep: Episode) -> None:
    (ep.folder / "sources.md").write_text((REPO_ROOT / "tests/fixtures/sources.md").read_text())
    (ep.folder / "script.json").write_text(
        (REPO_ROOT / "tests/fixtures/script_claims.json").read_text()
    )
    probe_dir = ep.folder / "film" / "out" / "probe"
    probe_dir.mkdir(parents=True, exist_ok=True)
    (probe_dir / "t0002.00.png").write_bytes(b"\x89PNG\r\n\x1a\nfake-png")
    (probe_dir / "t0010.50.jpg").write_bytes(b"\xff\xd8\xff\xe0fake-jpg")

    (ep.folder / "film" / "audio").mkdir(parents=True, exist_ok=True)
    (ep.folder / "film" / "audio" / "timing.json").write_text(
        json.dumps({"total_duration": 90.0, "segments": []})
    )
    (ep.folder / "meta" / "shorts.json").write_text(
        json.dumps([{"t0": 0.0, "t1": 22.0, "hook": "Free internet."}])
    )
    (ep.folder / "out" / "shorts").mkdir(parents=True, exist_ok=True)
    (ep.folder / "out" / "shorts" / "short1.mp4").write_bytes(b"short1-mp4")
    (ep.folder / "out" / "shorts" / "short1_hook.png").write_bytes(b"hook-png")
    (ep.folder / "out" / "final.mp4").write_bytes(b"final-mp4")
    (ep.folder / "out" / "thumbnail.jpg").write_bytes(b"thumb-jpg")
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
# Screens: Board, Episode (all 6 tabs), Gate (1/2/3), New, Packs
# ---------------------------------------------------------------------------


def test_board_screen_empty_and_populated(packs, cfg):
    app = create_app(cfg=cfg, packs_dir=packs)
    client = TestClient(app)

    empty = client.get("/")
    assert empty.status_code == 200
    assert "No episodes found yet" in empty.text
    assert "/static/htmx.min.js" in empty.text
    assert not re.search(r"<script[^>]+src=[\"']https?://", empty.text)
    assert not re.search(r"<link[^>]+href=[\"']https?://", empty.text)

    ep1 = Episode.create(cfg, "jio-400m", when=D)
    _to_state(ep1, "researched")
    ep1.fail("sources", "missing S2")

    ep2 = Episode.create(cfg, "hindi-ep", when=D, language="hi-IN")
    bad = cfg.episodes_dir / "2026-W50-corrupt"
    bad.mkdir(parents=True)
    (bad / "state.json").write_text("{broken")

    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.text
    assert "jio-400m" in html
    assert "hindi-ep" in html
    assert "2026-W50-corrupt" in html
    assert "missing S2" in html
    assert "python -m pipeline.episode approve 2026-W50-jio-400m 1" in html
    assert "pack-experimental" in html
    assert "G1" in html and "G2" in html and "G3" in html
    assert "/new" in html and "/packs" in html
    assert "Environment Doctor" in html


def test_episode_all_tabs_and_gate_screens(packs, cfg):
    ep = Episode.create(cfg, "jio-400m", when=D)
    _populate_rich_episode(ep)
    _to_state(ep, "researched")
    ep.mark_progress("cues")

    app = create_app(cfg=cfg, packs_dir=packs)
    client = TestClient(app)

    # Overview (not proposed -> profile locked)
    ov = client.get("/e/jio-400m?tab=overview")
    assert ov.status_code == 200
    assert "State History" in ov.text
    assert "Profile is locked" in ov.text
    assert 'id="profile-form"' not in ov.text

    # Script tab
    sc = client.get("/e/jio-400m?tab=script")
    assert sc.status_code == 200
    assert "https://www.ril.com/jio-q4-fy17" in sc.text
    assert "150 wpm" in sc.text
    assert "pipeline.sources" in sc.text

    # Look tab
    lk = client.get("/e/jio-400m?tab=look")
    assert lk.status_code == 200
    assert "/e/2026-W50-jio-400m/media/film/out/probe/t0002.00.png" in lk.text
    assert "Run filmcheck frames" in lk.text
    assert "Run filmcheck glyphs" in lk.text

    # Render tab
    rd = client.get("/e/jio-400m?tab=render")
    assert rd.status_code == 200
    assert "cues" in rd.text
    assert "pipeline.overnight --dry-run --episode 2026-W50-jio-400m" in rd.text
    assert "/e/2026-W50-jio-400m/media/out/final.mp4" in rd.text

    # Shorts tab
    sh = client.get("/e/jio-400m?tab=shorts")
    assert sh.status_code == 200
    assert "Free internet." in sh.text
    assert "short1.mp4" in sh.text

    # Package tab
    pk = client.get("/e/jio-400m?tab=package")
    assert pk.status_code == 200
    assert "Jio at 400M" in pk.text
    assert "ready.validate: PASS" in pk.text

    # Gate 1, 2, 3
    g1 = client.get("/e/jio-400m/gate/1")
    assert g1.status_code == 200
    assert "150 wpm" in g1.text
    assert "--source panel" in g1.text
    assert "reset-to 2026-W50-jio-400m proposed" in g1.text

    g2 = client.get("/e/jio-400m/gate/2")
    assert g2.status_code == 200
    assert "t0002.00.png" in g2.text

    g3 = client.get("/e/jio-400m/gate/3")
    assert g3.status_code == 200
    assert "final.mp4" in g3.text
    assert "Free internet." in g3.text
    assert "ready.validate: PASS" in g3.text

    # Unknown episode and gate 4 return 404 cleanly
    assert client.get("/e/does-not-exist").status_code == 404
    assert client.get("/e/jio-400m/gate/4").status_code == 404


def test_episode_overview_shows_profile_form_when_proposed(packs, cfg):
    Episode.create(cfg, "prop-ep", when=D)
    app = create_app(cfg=cfg, packs_dir=packs)
    client = TestClient(app)

    resp = client.get("/e/prop-ep?tab=overview")
    assert resp.status_code == 200
    assert 'id="profile-form"' in resp.text
    assert "hi-IN" in resp.text
    # Broken/unbuilt packs must not appear in dropdowns
    assert "motion2d" not in resp.text
    assert "broken_style" not in resp.text


def test_new_and_packs_screens(packs, cfg):
    app = create_app(cfg=cfg, packs_dir=packs)
    client = TestClient(app)

    new_resp = client.get("/new")
    assert new_resp.status_code == 200
    assert "business" in new_resp.text
    assert "science" in new_resp.text
    assert "hi-IN" in new_resp.text
    assert "motion2d" not in new_resp.text
    assert "broken_style" not in new_resp.text
    assert "One new axis per episode" in new_resp.text

    packs_resp = client.get("/packs")
    assert packs_resp.status_code == 200
    assert "business" in packs_resp.text
    assert "hi-IN" in packs_resp.text
    assert "motion2d" in packs_resp.text
    assert "broken_style" in packs_resp.text
    assert "Broken or unbuilt pack folders" in packs_resp.text


# ---------------------------------------------------------------------------
# Media security
# ---------------------------------------------------------------------------


def test_media_route_serves_valid_and_rejects_traversal_and_sensitive_files(packs, cfg, tmp_path):
    ep = Episode.create(cfg, "media-ep", when=D)
    _populate_rich_episode(ep)
    secret_key = ep.folder / "elevenlabs.key"
    secret_key.write_text("sk_" + "a" * 44)
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"outside-secret")
    symlink_png = ep.folder / "film" / "out" / "probe" / "escape.png"
    os.symlink(outside, symlink_png)

    app = create_app(cfg=cfg, packs_dir=packs)
    client = TestClient(app)

    ok = client.get("/e/media-ep/media/film/out/probe/t0002.00.png")
    assert ok.status_code == 200
    assert ok.content.startswith(b"\x89PNG")

    # Reject non-media files inside episode folder
    assert client.get("/e/media-ep/media/state.json").status_code == 403
    assert client.get("/e/media-ep/media/profile.toml").status_code == 403
    assert client.get("/e/media-ep/media/elevenlabs.key").status_code == 403

    # Reject traversal and symlink escape
    assert client.get("/e/media-ep/media/..%2F..%2Fconfig.toml").status_code == 403
    assert client.get("/e/media-ep/media/film/out/probe/escape.png").status_code == 403

    # Missing allowed extension inside folder -> 404
    assert client.get("/e/media-ep/media/film/out/probe/missing.png").status_code == 404


# ---------------------------------------------------------------------------
# Actions with stubbed runner + exact argv assertions
# ---------------------------------------------------------------------------


def test_all_actions_call_allowlisted_argvs_via_stubbed_runner(packs, cfg):
    ep = Episode.create(cfg, "act-ep", when=D)
    _populate_rich_episode(ep)
    _to_state(ep, "researched")

    calls: list[list[str]] = []

    def stub_runner(cmd: list[str]) -> RunResult:
        calls.append(cmd)
        return RunResult(
            cmd=cmd,
            cmd_display=" ".join(cmd),
            exit_code=0,
            stdout="stub ok output\n",
            stderr="",
        )

    app = create_app(cfg=cfg, runner=stub_runner, packs_dir=packs)
    client = TestClient(app)
    py = sys.executable

    # 1. Doctor
    r_doc = client.post("/actions/doctor")
    assert r_doc.status_code == 200
    assert calls[-1] == [py, "-m", "pipeline.doctor"]
    assert "stub ok output" in r_doc.text
    assert "Exit 0" in r_doc.text

    # 2. New episode
    r_new = client.post(
        "/new",
        data={"slug": "fresh-ep", "category": "business", "language": "en-IN", "style": "documentary"},
    )
    assert r_new.status_code == 200
    assert calls[-1] == [
        py, "-m", "pipeline.episode", "new", "fresh-ep",
        "--pipeline", "A", "--category", "business", "--language", "en-IN", "--style", "documentary",
    ]

    # 3. Change profile
    r_prof = client.post(
        "/e/act-ep/profile",
        data={"category": "business", "language": "hi-IN", "style": "documentary"},
    )
    assert r_prof.status_code == 200
    assert calls[-1] == [
        py, "-m", "pipeline.episode", "profile", "2026-W50-act-ep",
        "--category", "business", "--language", "hi-IN", "--style", "documentary",
    ]

    # 4. Sources (htmx partial)
    r_src = client.post(
        "/e/act-ep/actions/sources",
        headers={"HX-Request": "true", "HX-Target": "action-result"},
    )
    assert r_src.status_code == 200
    assert "<!DOCTYPE html>" not in r_src.text
    assert calls[-1] == [py, "-m", "pipeline.sources", "--episode", "2026-W50-act-ep"]

    # 5. Filmcheck frames & glyphs
    r_fr = client.post("/e/act-ep/actions/filmcheck", data={"check": "frames"})
    assert r_fr.status_code == 200
    assert calls[-1] == [py, "-m", "pipeline.filmcheck", "frames", "--episode", "2026-W50-act-ep"]

    r_gl = client.post("/e/act-ep/actions/filmcheck", data={"check": "glyphs"})
    assert r_gl.status_code == 200
    assert calls[-1] == [py, "-m", "pipeline.filmcheck", "glyphs", "--episode", "2026-W50-act-ep"]

    # 6. Overnight dry-run
    r_dry = client.post("/e/act-ep/actions/dry-run")
    assert r_dry.status_code == 200
    assert calls[-1] == [
        py, "-m", "pipeline.overnight", "--dry-run", "--episode", "2026-W50-act-ep"
    ]

    # 7. Gate approve (with note & without note; always --source panel)
    r_app_note = client.post("/e/act-ep/gate/1/approve", data={"note": "looks sharp"})
    assert r_app_note.status_code == 200
    assert calls[-1] == [
        py, "-m", "pipeline.episode", "approve", "2026-W50-act-ep", "1",
        "--note", "looks sharp", "--source", "panel",
    ]

    r_app_empty = client.post("/e/act-ep/gate/1/approve", data={"note": ""})
    assert r_app_empty.status_code == 200
    assert calls[-1] == [
        py, "-m", "pipeline.episode", "approve", "2026-W50-act-ep", "1", "--source", "panel",
    ]

    # 8. Gate send back (note required; calls reset-to)
    r_reset = client.post(
        "/e/act-ep/gate/1/reset-to",
        data={"state": "proposed", "note": "fix S2 citation"},
    )
    assert r_reset.status_code == 200
    assert calls[-1] == [
        py, "-m", "pipeline.episode", "reset-to", "2026-W50-act-ep", "proposed",
    ]
    assert "fix S2 citation" in r_reset.text


def test_send_back_requires_note_and_non_allowlist_commands_refused(packs, cfg):
    ep = Episode.create(cfg, "guard-ep", when=D)
    _to_state(ep, "researched")

    calls: list[list[str]] = []

    def stub_runner(cmd: list[str]) -> RunResult:
        calls.append(cmd)
        return RunResult(cmd=cmd, cmd_display=" ".join(cmd), exit_code=0, stdout="", stderr="")

    app = create_app(cfg=cfg, runner=stub_runner, packs_dir=packs)
    client = TestClient(app)

    # Empty note on Send back refused cleanly without invoking runner
    r_no_note = client.post(
        "/e/guard-ep/gate/1/reset-to",
        data={"state": "proposed", "note": "   "},
    )
    assert r_no_note.status_code == 400
    assert "requires a note" in r_no_note.text
    assert calls == []

    # Invalid/non-earlier state refused cleanly
    r_bad_state = client.post(
        "/e/guard-ep/gate/1/reset-to",
        data={"state": "published", "note": "nope"},
    )
    assert r_bad_state.status_code == 400
    assert calls == []

    # Non-allowlist filmcheck check refused cleanly
    r_bad_check = client.post("/e/guard-ep/actions/filmcheck", data={"check": "audio"})
    assert r_bad_check.status_code == 400
    assert "disallowed" in r_bad_check.text
    assert calls == []

    # Unknown / disallowed action route refused cleanly
    r_upload = client.post("/e/guard-ep/actions/upload")
    assert r_upload.status_code == 400
    assert "disallowed" in r_upload.text
    assert calls == []

    # Flag injection on slug refused cleanly
    r_flag = client.post("/new", data={"slug": "--help"})
    assert r_flag.status_code == 400
    assert "must not start with" in r_flag.text
    assert calls == []

    # Unmeasured WPM (hi-IN) & Gate 3 experimental pack warning
    hi_ep = Episode.create(cfg, "hi-gate-ep", when=D, language="hi-IN")
    assert "unmeasured" in client.get("/e/hi-gate-ep/gate/1").text
    assert "Gate 3 refuses experimental packs" in client.get("/e/hi-gate-ep/gate/3").text
    assert hi_ep.folder.name == "2026-W50-hi-gate-ep"


def test_end_to_end_cli_refusals_and_panel_approval_persistence(cfg, tmp_path):
    conf = tmp_path / "config.toml"
    conf.write_text(f'episodes_dir = "{cfg.episodes_dir}"\nconfig_dir = "{cfg.config_dir}"\n')

    app = create_app(cfg=load_config(conf), config_path=conf)
    client = TestClient(app)

    # Create valid episode via /new
    r_new = client.post(
        "/new",
        data={"slug": "e2e-ep", "category": "business", "language": "en-IN", "style": "documentary"},
    )
    assert r_new.status_code == 200
    assert "Exit 0" in r_new.text

    # Approve at proposed -> CLI exits 2 and refusal is surfaced in red
    r_early = client.post("/e/e2e-ep/gate/1/approve", data={"note": "too soon"})
    assert r_early.status_code == 200
    assert "Exit 2" in r_early.text
    assert "exit-nonzero" in r_early.text
    assert "researched" in r_early.text

    # Advance to researched, then approve -> records source == "panel"
    ep = Episode.load(cfg, "e2e-ep")
    ep.advance("researched")
    r_ok = client.post("/e/e2e-ep/gate/1/approve", data={"note": "verified in panel"})
    assert r_ok.status_code == 200
    assert "Exit 0" in r_ok.text
    saved = json.loads((ep.folder / "state.json").read_text())
    assert saved["approvals"]["1"]["source"] == "panel"
    assert saved["approvals"]["1"]["note"] == "verified in panel"

    # Send back to proposed -> CLI resets state
    r_back = client.post(
        "/e/e2e-ep/gate/1/reset-to",
        data={"state": "proposed", "note": "re-check script"},
    )
    assert r_back.status_code == 200
    assert "Exit 0" in r_back.text
    assert Episode.load(cfg, "e2e-ep").state == "proposed"


# ---------------------------------------------------------------------------
# secrets_scan across EVERY page
# ---------------------------------------------------------------------------


def test_every_rendered_page_passes_secrets_scan(packs, tmp_path):
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    conf = cfg_dir / "config.toml"
    fake_el_key = "sk_" + "a" * 44
    fake_anthropic = "sk-ant-" + "Z" * 24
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
        + "anthropic_" + f'key = "{fake_anthropic}"\n'
    )
    (cfg_dir / "elevenlabs.key").write_text(fake_el_key)
    (cfg_dir / "token.json").write_text(json.dumps({"refresh_token": fake_refresh}))

    loaded_cfg = load_config(conf)
    ep = Episode.create(loaded_cfg, "sec-ep", when=D)
    _populate_rich_episode(ep)
    _to_state(ep, "researched")

    app = create_app(cfg=loaded_cfg, packs_dir=packs, config_path=conf)
    client = TestClient(app)

    urls = [
        "/",
        "/new",
        "/packs",
        "/e/sec-ep?tab=overview",
        "/e/sec-ep?tab=script",
        "/e/sec-ep?tab=look",
        "/e/sec-ep?tab=render",
        "/e/sec-ep?tab=shorts",
        "/e/sec-ep?tab=package",
        "/e/sec-ep/gate/1",
        "/e/sec-ep/gate/2",
        "/e/sec-ep/gate/3",
    ]
    secrets = (fake_el_key, fake_anthropic, fake_voice_id, fake_credit, fake_google_key, fake_refresh)
    for url in urls:
        resp = client.get(url)
        assert resp.status_code == 200, f"{url} returned {resp.status_code}"
        for sec in secrets:
            assert sec not in resp.text, f"secret leaked in {url}"
        for lineno, line in enumerate(resp.text.splitlines(), 1):
            findings = secrets_scan.scan_line(line)
            assert findings == [], f"secrets_scan hit on {url}:{lineno}: {findings}"


# ---------------------------------------------------------------------------
# __main__.py launcher
# ---------------------------------------------------------------------------


def test_main_binds_localhost_only(monkeypatch, tmp_path):
    called: dict[str, object] = {}

    def fake_uvicorn_run(app_obj, *, host: str, port: int) -> None:
        called["app"] = app_obj
        called["host"] = host
        called["port"] = port

    monkeypatch.setattr(panel_main.uvicorn, "run", fake_uvicorn_run)
    conf = tmp_path / "config.toml"
    conf.write_text(f'episodes_dir = "{tmp_path / "episodes"}"\nconfig_dir = "{tmp_path / "cfg"}"\n')

    rc = panel_main.main(["--port", "8899", "--config", str(conf)])
    assert rc == 0
    assert called["host"] == "127.0.0.1"
    assert called["port"] == 8899
    assert panel_main.LOCALHOST_ONLY == "127.0.0.1"

    # Verify default port is 8765 and host is still 127.0.0.1
    rc2 = panel_main.main([])
    assert rc2 == 0
    assert called["host"] == "127.0.0.1"
    assert called["port"] == 8765
