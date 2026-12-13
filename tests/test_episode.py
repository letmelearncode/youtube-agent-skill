import json
from datetime import date

import pytest

from pipeline.episode import STATES, Episode, EpisodeError, main, parse_video_id

D = date(2026, 12, 7)


def make(cfg, slug="jio-400m"):
    return Episode.create(cfg, slug, when=D)


def to_state(ep, target):
    """Walk an episode forward to `target`, approving gates on the way."""
    gates = {"script_approved": 1, "look_approved": 2, "final_approved": 3}
    while ep.state != target:
        nxt = STATES[STATES.index(ep.state) + 1]
        if nxt in gates:
            ep.approve(gates[nxt])
        ep.advance(nxt)


def test_create_layout(cfg):
    ep = make(cfg)
    assert ep.folder == cfg.episodes_dir / "2026-W50-jio-400m"
    for sub in ("film", "raw", "out/shorts", "meta", "reports"):
        assert (ep.folder / sub).is_dir()
    for f in ("state.json", "sources.md", "script.json"):
        assert (ep.folder / f).is_file()
    assert json.loads((ep.folder / "script.json").read_text()) == {"takes": []}
    assert ep.state == "proposed"
    assert ep.voice == "owner"
    assert ep.look is None and ep.video_id is None and ep.published_at is None


def test_create_twice_fails(cfg):
    make(cfg)
    with pytest.raises(EpisodeError):
        make(cfg)


def test_advance_only_next(cfg):
    ep = make(cfg)
    with pytest.raises(EpisodeError):
        ep.advance("narrated")
    assert ep.state == "proposed"


def test_gate_requires_approval(cfg):
    ep = make(cfg)
    ep.advance("researched")
    with pytest.raises(EpisodeError):
        ep.advance("script_approved")
    ep.approve(1, note="ok")
    ep.advance("script_approved")
    assert ep.state == "script_approved"


def test_resume_after_reload(cfg):
    ep = make(cfg)
    ep.advance("researched")
    to_state(ep, "script_approved")
    # proposed, researched, script_approved
    again = Episode.load(cfg, "jio-400m")
    assert again.state == "script_approved"
    state = json.loads((again.folder / "state.json").read_text())
    assert len(state["history"]) == 3


def test_load_by_folder_name_and_path(cfg):
    ep = make(cfg)
    assert Episode.load(cfg, "2026-W50-jio-400m").folder == ep.folder
    assert Episode.load(cfg, str(ep.folder)).folder == ep.folder
    with pytest.raises(EpisodeError):
        Episode.load(cfg, "nope")


def test_reset_to_keeps_approvals_before_target(cfg):
    ep = make(cfg)
    to_state(ep, "packaged")
    approvals = json.loads((ep.folder / "state.json").read_text())["approvals"]
    assert set(approvals) == {"1", "2"}
    ep.reset_to("scene_built")
    assert ep.state == "scene_built"
    approvals = json.loads((ep.folder / "state.json").read_text())["approvals"]
    assert set(approvals) == {"1"}
    with pytest.raises(EpisodeError):
        ep.advance("look_approved")  # gate 2 must be re-approved


def test_reset_forward_rejected(cfg):
    ep = make(cfg)
    with pytest.raises(EpisodeError):
        ep.reset_to("narrated")


def test_synthetic_only_for_clone(cfg):
    ep = make(cfg)
    assert ep.uses_synthetic_media() is False
    ep.set_voice("clone")
    assert ep.uses_synthetic_media() is True
    assert Episode.load(cfg, "jio-400m").voice == "clone"
    with pytest.raises(EpisodeError):
        ep.set_voice("robot")


def test_set_look(cfg):
    ep = make(cfg)
    ep.set_look("noir")
    assert Episode.load(cfg, "jio-400m").look == "noir"


def test_link_advances_from_ready(cfg):
    ep = make(cfg)
    to_state(ep, "ready_to_upload")
    vid = ep.link("https://youtu.be/dQw4w9WgXcQ")
    assert vid == "dQw4w9WgXcQ"
    assert ep.video_id == "dQw4w9WgXcQ"
    assert ep.state == "uploaded_private"
    assert Episode.load(cfg, "jio-400m").state == "uploaded_private"


def test_link_in_earlier_state_stores_id_only(cfg):
    ep = make(cfg)
    ep.link("https://youtu.be/dQw4w9WgXcQ")
    assert ep.video_id == "dQw4w9WgXcQ"
    assert ep.state == "proposed"


def test_published_sets_timestamp(cfg):
    ep = make(cfg)
    to_state(ep, "published")
    assert ep.published_at is not None and ep.published_at.tzinfo is not None


def test_fail_records_error(cfg):
    ep = make(cfg)
    ep.fail("render", "boom")
    errors = json.loads((ep.folder / "state.json").read_text())["errors"]
    assert errors[0]["step"] == "render" and errors[0]["error"] == "boom"
    assert ep.state == "proposed"


def test_meta(cfg):
    ep = make(cfg)
    (ep.folder / "meta" / "title.txt").write_text("Hello\n")
    (ep.folder / "meta" / "tags.txt").write_text("a\n\nb\n")
    assert ep.meta("title") == "Hello"
    assert ep.meta_lines("tags") == ["a", "b"]
    assert ep.meta("missing") == ""
    # names with an extension are read as-is
    assert ep.meta("title.txt") == "Hello"
    (ep.folder / "meta" / "description.md").write_text("# Desc\n\nBody\n")
    assert ep.meta("description.md") == "# Desc\n\nBody"
    assert ep.meta_lines("tags.txt") == ["a", "b"]
    assert ep.meta("absent.md") == ""
    assert ep.meta_lines("missing") == []


def test_atomic_write_leaves_no_temp_files(cfg):
    ep = make(cfg)
    ep.advance("researched")
    assert sorted(p.name for p in ep.folder.iterdir() if p.is_file()) == [
        "profile.toml", "script.json", "sources.md", "state.json"]


@pytest.mark.parametrize("url", [
    "https://youtu.be/dQw4w9WgXcQ?si=x",
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=30s",
    "https://youtube.com/shorts/dQw4w9WgXcQ",
    "https://studio.youtube.com/video/dQw4w9WgXcQ/edit",
])
def test_parse_video_id(url):
    assert parse_video_id(url) == "dQw4w9WgXcQ"


def test_parse_video_id_rejects_unknown():
    with pytest.raises(ValueError) as e:
        parse_video_id("https://example.com/x")
    msg = str(e.value)
    for form in ("youtu.be/", "watch?v=", "/shorts/", "studio.youtube.com/video/"):
        assert form in msg


def test_corrupt_state_file(cfg):
    ep = make(cfg)
    path = ep.folder / "state.json"
    path.write_text("{not json")
    with pytest.raises(EpisodeError) as e:
        Episode.load(cfg, "jio-400m")
    assert str(path) in str(e.value)

    path.write_text('{"state":"bogus"}')
    with pytest.raises(EpisodeError) as e:
        Episode.load(cfg, "jio-400m")
    msg = str(e.value)
    assert str(path) in msg
    assert all(s in msg for s in STATES)


def test_cli_flow(cfg, tmp_path, capsys, monkeypatch):
    conf = tmp_path / "c.toml"
    conf.write_text(f'episodes_dir = "{cfg.episodes_dir}"\n')
    base = ["--config", str(conf)]
    assert main(base + ["new", "cli-ep"]) == 0
    assert main(base + ["advance", "cli-ep", "researched"]) == 0
    assert main(base + ["approve", "cli-ep", "1", "--note", "fine"]) == 0
    assert main(base + ["voice", "cli-ep", "clone"]) == 0
    assert main(base + ["look", "cli-ep", "noir"]) == 0
    assert main(base + ["link", "cli-ep", "https://youtu.be/dQw4w9WgXcQ"]) == 0
    capsys.readouterr()
    assert main(base + ["status", "cli-ep"]) == 0
    out = capsys.readouterr().out
    assert "researched" in out and "clone" in out and "noir" in out
    assert main(base + ["list"]) == 0
    assert "cli-ep" in capsys.readouterr().out
    assert main(base + ["reset-to", "cli-ep", "proposed"]) == 0


def test_cli_error_exits_2(cfg, tmp_path, capsys):
    conf = tmp_path / "c.toml"
    conf.write_text(f'episodes_dir = "{cfg.episodes_dir}"\n')
    with pytest.raises(SystemExit) as e:
        main(["--config", str(conf), "status", "ghost"])
    assert e.value.code == 2
    assert "ghost" in capsys.readouterr().out


def test_progress_defaults_empty_and_persists(cfg):
    ep = make(cfg)
    assert ep.progress == []
    ep.mark_progress("cues")
    ep.mark_progress("sfx")
    assert Episode.load(cfg, "jio-400m").progress == ["cues", "sfx"]


def test_transition_clears_progress(cfg):
    ep = make(cfg)
    ep.mark_progress("cues")
    ep.advance("researched")
    assert ep.progress == []
    assert Episode.load(cfg, "jio-400m").progress == []


def test_reset_clears_progress(cfg):
    ep = make(cfg)
    ep.advance("researched")
    ep.mark_progress("cues")
    ep.reset_to("proposed")
    assert Episode.load(cfg, "jio-400m").progress == []


# -- R25: errors belong to the current state ------------------------------------
def test_transition_clears_errors_and_status_shows_none(cfg, tmp_path, capsys):
    ep = make(cfg)
    to_state(ep, "rendered")
    ep.fail("shorts", "meta/shorts.json is missing")
    assert "last error (shorts)" in _status(cfg, tmp_path, capsys)
    ep.advance("shorts_rendered")  # the re-run succeeded
    assert Episode.load(cfg, "jio-400m")._d["errors"] == []
    assert "last error" not in _status(cfg, tmp_path, capsys)


def test_reset_clears_errors(cfg):
    ep = make(cfg)
    ep.advance("researched")
    ep.fail("plan", "boom")
    ep.reset_to("proposed")
    assert Episode.load(cfg, "jio-400m")._d["errors"] == []


def test_failed_transition_keeps_errors(cfg):
    ep = make(cfg)
    ep.advance("researched")
    ep.fail("plan", "boom")
    with pytest.raises(EpisodeError):
        ep.advance("script_approved")  # gate 1 not approved
    assert Episode.load(cfg, "jio-400m")._d["errors"][-1]["error"] == "boom"


def _status(cfg, tmp_path, capsys) -> str:
    conf = tmp_path / "c.toml"
    conf.write_text(f'episodes_dir = "{cfg.episodes_dir}"\n')
    capsys.readouterr()
    assert main(["--config", str(conf), "status", "jio-400m"]) == 0
    return capsys.readouterr().out


# -- R26: a gate is approved only in the state right before it ------------------
@pytest.mark.parametrize("gate,state", [(1, "researched"), (2, "scene_built"), (3, "shorts_rendered")])
def test_approve_allowed_only_in_state_before_gate(cfg, gate, state):
    ep = make(cfg)
    to_state(ep, state)
    ep.approve(gate)
    assert str(gate) in Episode.load(cfg, "jio-400m")._d["approvals"]


@pytest.mark.parametrize("gate,state,needed", [
    (1, "proposed", "researched"),
    (1, "script_approved", "researched"),
    (2, "narrated", "scene_built"),
    (2, "researched", "scene_built"),
    (3, "rendered", "shorts_rendered"),
    (3, "proposed", "shorts_rendered"),
])
def test_approve_refused_in_other_states(cfg, gate, state, needed):
    ep = make(cfg)
    to_state(ep, state)
    before = dict(Episode.load(cfg, "jio-400m")._d["approvals"])
    with pytest.raises(EpisodeError) as e:
        ep.approve(gate)
    assert state in str(e.value) and needed in str(e.value)
    assert Episode.load(cfg, "jio-400m")._d["approvals"] == before


def test_empty_script_cannot_prepay_gate_1(cfg):
    ep = make(cfg)  # script.json is {"takes": []}: the sources check finds nothing
    with pytest.raises(EpisodeError, match="researched"):
        ep.approve(1)
    ep.advance("researched")
    with pytest.raises(EpisodeError, match="gate 1"):
        ep.advance("script_approved")


def test_approve_records_source_and_note(cfg):
    ep = make(cfg)
    ep.advance("researched")
    ep.approve(1, note="looks good", source="panel")
    rec = json.loads((ep.folder / "state.json").read_text())["approvals"]["1"]
    assert rec["source"] == "panel"
    assert rec["note"] == "looks good"
    assert "at" in rec

    ep2 = make(cfg, slug="cli-default")
    ep2.advance("researched")
    ep2.approve(1)
    rec2 = json.loads((ep2.folder / "state.json").read_text())["approvals"]["1"]
    assert rec2["source"] == "cli"
    assert rec2["note"] == ""


def test_approve_rejects_unknown_source(cfg):
    ep = make(cfg)
    ep.advance("researched")
    with pytest.raises(EpisodeError):
        ep.approve(1, source="bot")


def test_cli_approve_source_option(cfg, tmp_path):
    conf = tmp_path / "c.toml"
    conf.write_text(f'episodes_dir = "{cfg.episodes_dir}"\n')
    base = ["--config", str(conf)]
    assert main(base + ["new", "src-ep"]) == 0
    assert main(base + ["advance", "src-ep", "researched"]) == 0
    assert main(base + ["approve", "src-ep", "1", "--note", "via ui", "--source", "panel"]) == 0
    rec = json.loads((Episode.load(cfg, "src-ep").folder / "state.json").read_text())["approvals"]["1"]
    assert rec["source"] == "panel"
    assert rec["note"] == "via ui"

    assert main(base + ["advance", "src-ep", "script_approved"]) == 0
    assert main(base + ["advance", "src-ep", "narrated"]) == 0
    assert main(base + ["advance", "src-ep", "scene_built"]) == 0
    assert main(base + ["approve", "src-ep", "2"]) == 0
    rec2 = json.loads((Episode.load(cfg, "src-ep").folder / "state.json").read_text())["approvals"]["2"]
    assert rec2["source"] == "cli"
    assert rec2["note"] == ""


def test_legacy_state_without_approval_source_loads_cleanly(cfg):
    ep = make(cfg, slug="legacy-ep")
    ep.advance("researched")
    path = ep.folder / "state.json"
    data = json.loads(path.read_text())
    data["approvals"]["1"] = {"at": "2026-12-01T00:00:00+00:00", "note": "legacy"}
    path.write_text(json.dumps(data, indent=2) + "\n")

    loaded = Episode.load(cfg, "legacy-ep")
    loaded.advance("script_approved")
    assert loaded.state == "script_approved"
    assert loaded._d["approvals"]["1"] == {"at": "2026-12-01T00:00:00+00:00", "note": "legacy"}
