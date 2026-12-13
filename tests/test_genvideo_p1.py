"""genvideo phase 1 (docs/specs/2026-12-08-generative-ai-video-spec.md): the standalone_short format
mode, the synthetic-media disclosure, a standalone Short through ready / upload_shorts / retention,
and the Gemini TTS pieces (Devanagari, the tight "short" presentation, recording the voice)."""
import json
from unittest.mock import Mock

import pytest

from pipeline.episode import Episode, EpisodeError, main
from pipeline.package import ready
from pipeline.voice import gemini_tts
from pipeline.youtube import retention
from pipeline.youtube import upload_shorts as us

CREDITS = "Voice: Gemini TTS (synthetic)"


# ---------------------------------------------------------------- format mode and disclosure
def test_format_mode_defaults_to_long_form_and_is_not_written(cfg):
    ep = Episode.create(cfg, "jio-400m")
    assert ep.format_mode == "long_form" and not ep.standalone_short
    assert "format_mode" not in json.loads((ep.folder / "state.json").read_text())


def test_standalone_short_is_stored_and_survives_reload(cfg):
    ep = Episode.create(cfg, "jio-short", format_mode="standalone_short")
    assert json.loads((ep.folder / "state.json").read_text())["format_mode"] == "standalone_short"
    assert Episode.load(cfg, ep.folder.name).standalone_short


def test_unknown_format_mode_refused(cfg):
    with pytest.raises(EpisodeError, match="format mode"):
        Episode.create(cfg, "jio-x", format_mode="reel")


def test_cli_new_takes_mode(cfg, tmp_path, capsys):
    conf = tmp_path / "config.toml"
    conf.write_text(f'episodes_dir = "{cfg.episodes_dir}"\nconfig_dir = "{tmp_path}"\n')
    assert main(["--config", str(conf), "new", "jio-cli", "--mode", "standalone_short"]) == 0
    assert "standalone_short" in capsys.readouterr().out


@pytest.mark.parametrize("voice,expected", [("owner", False), ("clone", True), ("gemini_tts", True)])
def test_synthetic_by_voice(cfg, voice, expected):
    ep = Episode.create(cfg, "jio-400m")
    ep.set_voice(voice)
    assert ep.uses_synthetic_media() is expected


def test_synthetic_by_genvideo_style(cfg, monkeypatch):
    ep = Episode.create(cfg, "jio-400m")
    prof = Mock()
    prof.style.name = "genvideo"
    monkeypatch.setattr(ep, "profile", lambda: prof)
    assert ep.uses_synthetic_media()


@pytest.mark.parametrize("doc,expected", [
    ({"assets": [{"file": "a.jpg", "kind": "commons"}]}, False),
    ({"assets": [{"file": "a.mp4", "kind": "ai_video"}]}, True),
    ([{"file": "b.png", "kind": "ai_image"}], True),
    ({"assets": []}, False),
])
def test_synthetic_by_provenance(cfg, doc, expected):
    ep = Episode.create(cfg, "jio-400m")
    (ep.folder / "film" / "provenance.json").write_text(json.dumps(doc))
    assert ep.uses_synthetic_media() is expected


def test_unreadable_provenance_discloses(cfg):
    ep = Episode.create(cfg, "jio-400m")
    (ep.folder / "film" / "provenance.json").write_text("{not json")
    assert ep.uses_synthetic_media()


# ---------------------------------------------------------------- a standalone Short
def _short(cfg, desc=f"One line.\n\n{CREDITS}", spec_desc=None, captions=True):
    ep = Episode.create(cfg, "jio-short", format_mode="standalone_short")
    ep.set_voice("gemini_tts")
    files = {"out/shorts/short1.mp4": "x", "meta/description.md": desc,
             "meta/tags.txt": "jio\nshorts", "film/credits.md": CREDITS}
    if captions:
        files["out/captions.srt"] = "1\n00:00:00,000 --> 00:00:02,000\nhi\n"
    for rel, text in files.items():
        p = ep.folder / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    spec = [{"file": "out/shorts/short1.mp4", "title": "Jio in 60 s #Shorts",
             "description": spec_desc if spec_desc is not None else desc}]
    (ep.folder / us.SPEC).write_text(json.dumps(spec))
    return ep


def test_standalone_valid_needs_no_long_form_files(cfg):
    assert ready.validate(_short(cfg)) == []


def test_standalone_missing_files_and_credits(cfg):
    ep = _short(cfg, desc="No credits here.", captions=False)
    found = ready.validate(ep)
    assert not any("captions.srt" in p for p in found)  # optional: the owner may ship no caption track
    assert any("credits block" in p and "description" in p for p in found)
    assert any("Short's description" in p for p in found)
    assert not any("title.txt" in p or "thumbnail" in p or "chapters" in p for p in found)


def test_standalone_bad_spec_reported(cfg):
    ep = _short(cfg)
    (ep.folder / us.SPEC).write_text(json.dumps([{"file": "out/shorts/nope.mp4", "title": "", "description": "d"}]))
    found = ready.validate(ep)
    assert any("shorts_upload.json: Short 1: file" in p for p in found)
    assert any("no title" in p for p in found)


def test_standalone_checklist(cfg):
    ep = _short(cfg)
    text = ready.write_checklist(ep).read_text()
    assert "(standalone Short)" in text and "short1.mp4" in text
    assert "Jio in 60 s #Shorts" in text and "Altered or synthetic content: Yes" in text
    assert "Visibility: Private" in text and "final.mp4" not in text


def _client(ids=("s1",)):
    client = Mock()
    client.videos.return_value.insert.return_value.next_chunk.side_effect = [(None, {"id": i}) for i in ids]
    return client


def test_standalone_upload_needs_ready_to_upload(cfg):
    cfg.api_audited = True
    ep = _short(cfg)
    with pytest.raises(EpisodeError, match="uploads from ready_to_upload"):
        us.run(ep, cfg, live=True, client=_client())


def test_standalone_upload_refuses_video_url(cfg):
    cfg.api_audited = True
    ep = _short(cfg, spec_desc=f"Full video: {{video_url}}\n\n{CREDITS}")
    ep._d["state"] = "ready_to_upload"
    ep._save()
    with pytest.raises(EpisodeError, match="no main video"):
        us.run(ep, cfg, live=True, client=_client())


def test_standalone_upload_links_and_adds_captions(cfg):
    cfg.api_audited = True
    ep = _short(cfg)
    ep._d["state"] = "ready_to_upload"
    ep._save()
    client = _client(("SHORTID0001",))
    done = us.run(ep, cfg, live=True, client=client)
    assert done[0]["video_id"] == "SHORTID0001"
    body = client.videos.return_value.insert.call_args.kwargs["body"]
    assert body["status"]["privacyStatus"] == "private" and body["status"]["containsSyntheticMedia"] is True
    ep = Episode.load(cfg, ep.folder.name)
    assert ep.state == "uploaded_private" and ep.video_id == "SHORTID0001"
    snippet = client.captions.return_value.insert.call_args.kwargs["body"]["snippet"]
    assert snippet["videoId"] == "SHORTID0001" and snippet["language"] == "en"


def test_standalone_upload_without_captions_skips_the_track(cfg):
    cfg.api_audited = True
    ep = _short(cfg)
    ep._d["state"] = "ready_to_upload"
    ep._save()
    (ep.folder / "out" / "captions.srt").unlink()
    # captions are optional for a standalone Short: it uploads, and no caption track is added
    client = _client(("SHORTID0001",))
    done = us.run(ep, cfg, live=True, client=client)
    assert done[0]["video_id"] == "SHORTID0001"
    client.captions.return_value.insert.assert_not_called()


def test_retention_reads_the_short_for_duration(cfg, monkeypatch):
    ep = _short(cfg)
    ep._d.update(state="published", video_id="SHORTID0001", published_at="2026-12-01T10:00:00+00:00")
    ep._save()
    seen = []
    monkeypatch.setattr(retention, "duration", lambda p: seen.append(p) or 45.0)
    monkeypatch.setattr(retention, "fetch", lambda *a, **k: [(i, 90.0) for i in range(20)])
    monkeypatch.setattr(retention, "_run_tool", lambda *a, **k: "{}")
    retention.report(ep, cfg, Mock())
    assert seen and seen[0] == ep.folder / "out" / "shorts" / "short1.mp4"


# ---------------------------------------------------------------- Gemini TTS
def test_danda_ends_a_setup_sentence():
    shaped = gemini_tts.shape_text("यह बात है। उस आंकड़े का कोई तरीका नहीं था।", "contrast")
    assert shaped.startswith("यह बात है। <short pause> ")


def test_tight_keeps_only_the_colon_pause():
    pivot = "Here is the thing. That figure published no method."
    assert gemini_tts.shape_text(pivot, "contrast", tight=True) == pivot
    colon = "The number: forty crore."
    assert gemini_tts.shape_text(colon, "numbers", tight=True) == "The number: <short pause> forty crore."


def test_devanagari_digits_count_as_numbers():
    assert gemini_tts._NUMBER_RE.search("कुल ४०० करोड़")


def test_record_voice_marks_the_episode(cfg, tmp_path, capsys):
    conf = tmp_path / "config.toml"
    conf.write_text(f'episodes_dir = "{cfg.episodes_dir}"\nconfig_dir = "{tmp_path}"\n')
    ep = Episode.create(cfg, "jio-400m")
    gemini_tts.record_voice(ep.folder.name, str(conf))
    assert Episode.load(cfg, ep.folder.name).voice == "gemini_tts"
    assert "voice = gemini_tts" in capsys.readouterr().out
    gemini_tts.record_voice(ep.folder.name, str(conf))     # already set: says nothing
    assert capsys.readouterr().out == ""


def test_hi_in_pack_has_a_tts_style():
    from pipeline import profile
    pack = profile.load_pack("language", "hi-IN")
    assert pack.status == "experimental" and pack.data["tts_style"]


def test_standalone_credits_markers_stay_out_of_the_description(cfg):
    """YouTube refuses < and > in a description: the genvideo markers in credits.md are not pasted,
    and a description or Short that still carries them is reported."""
    marked = "<!-- genvideo:begin -->\nVoice: synthetic (Gemini TTS).\n<!-- genvideo:end -->"
    ep = _short(cfg, desc="One line.\n\nVoice: synthetic (Gemini TTS).")
    (ep.folder / "film" / "credits.md").write_text(marked + "\n")
    assert ready.validate(ep) == []
    bad = f"One line.\n\n{marked}"
    (ep.folder / "meta" / "description.md").write_text(bad)
    (ep.folder / us.SPEC).write_text(json.dumps([{"file": "out/shorts/short1.mp4", "title": "Jio #Shorts",
                                                  "description": bad}]))
    found = ready.validate(ep)
    assert any("description contains < or >" in p for p in found)
    assert any("Short 1: description contains < or >" in p for p in found)
