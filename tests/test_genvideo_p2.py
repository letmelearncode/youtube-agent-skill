"""Tests for genvideo Phase 2: schema, timeline, tts_timing, audio_mix, assemble, provenance, pack & pipeline."""
from __future__ import annotations

import json
import subprocess
from datetime import date
from pathlib import Path

import pytest

from pipeline import filmcheck as fc
from pipeline import overnight
from pipeline.config import load_config
from pipeline.episode import Episode
from pipeline.evals import __main__ as evals_main
from pipeline.evals import audio as evals_audio
from pipeline.genvideo import GenVideoError, assemble, audio_mix, pack, provenance, schema, tts_timing
from pipeline.genvideo import timeline as TL
from pipeline.genvideo.cli import main as gv_cli
from pipeline.profile import load as load_profile
from tests.genvideo_fixture import SCRIPT, make


# ---------------------------------------------------------------- schema
def test_schema_accepts_fixture_and_bills_clip_seconds():
    pk = pack()
    assert schema.problems(SCRIPT, pk, cap_usd=15.0) == []
    # 2 i2v clips * 8s * $0.08 (1080p Lite) + 2 stills * $0.0336 = $1.35 (duration_hint_s=3.0 does not reduce billing)
    assert schema.estimate_cost(SCRIPT, pk) == 1.35


def test_schema_rejects_bad_prompts_caps_and_hindi_without_beat():
    pk = pack()
    bad = {
        "language": "hi-IN",
        "takes": [{"lines": [
            {"id": 1, "spoken": "Line one", "shot_archetype": "bad_arch", "duration_hint_s": 1.0,
             "provider_tier": "i2v", "visual_prompt": "Portrait of Narendra Modi with a tripod and watermark"},
            {"id": 1, "spoken": "", "shot_archetype": "hud_stat_card", "duration_hint_s": 9.0,
             "provider_tier": "bad_tier"},
        ]}],
    }
    probs = "\n".join(schema.problems(bad, pk, cap_usd=0.10, language="hi-IN"))
    for needle in (
        "id used twice",
        "no spoken text",
        "shot_archetype",
        "duration_hint_s",
        "provider_tier",
        "camera-rig word 'tripod'",
        "watermark or stock word 'watermark'",
        "likeness phrasing 'Portrait of'",
        "real person 'narendra modi'",
        "explicit beat",
        "over the $0.10 cap",
    ):
        assert needle in probs

    too_many = {"takes": [{"lines": [
        {"id": i, "spoken": "x", "shot_archetype": "tabletop_analogy", "duration_hint_s": 4.0,
         "provider_tier": "i2v", "visual_prompt": "A brass weight on a wooden desk"}
        for i in range(1, 14)
    ]}]}
    assert any("allows 12" in p for p in schema.problems(too_many, pk, cap_usd=100.0))


# ---------------------------------------------------------------- timeline
def test_timeline_beats_phrases_and_items_at():
    timing = {
        "total_duration": 7.25,
        "segments": [
            {"id": 1, "start": 0.1, "end": 2.5, "vo": "One two three four five six seven eight."},
            {"id": 2, "start": 2.9, "end": 4.7, "vo": "Short line."},
            {"id": 3, "start": 4.85, "end": 6.85, "vo": "End."},
        ],
    }
    bs = TL.beats(SCRIPT, timing, Path("/tmp/clips"))
    assert bs[0]["t0"] == 0.0 and bs[0]["t1"] == 2.9
    assert bs[1]["tier"] == "hud" and bs[1]["clip"] is None
    assert bs[2]["t0"] == 4.85 and bs[2]["t1"] == 7.25

    caps = TL.phrases(timing)
    # 8 words at CAPTION_WORDS=6 split evenly (4 + 4) rather than leaving an orphan or one long phrase
    assert [c["text"] for c in caps[:2]] == ["One two three four", "five six seven eight."]
    assert caps[0]["t1"] == caps[1]["t0"] and caps[1]["line"] == 1

    m_cut = TL.items_at(bs, caps, 2.9, (1080, 1920))
    assert m_cut["settled"] is False
    m_mid = TL.items_at(bs, caps, 3.5, (1080, 1920))
    assert m_mid["settled"] is True
    roles = {it["role"] for it in m_mid["items"]}
    assert roles == {"backdrop", "stat", "caption"}
    m_rec = TL.items_at(bs, caps, 5.5, (1080, 1920))
    assert any(it["role"] == "tag" and it["text"] == "RECREATION" for it in m_rec["items"])


# ---------------------------------------------------------------- tts_timing
def test_tts_timing_build_and_synthesize_mock(tmp_path):
    film = make(tmp_path / "film", clips=False)
    timing = tts_timing.build(film, SCRIPT)
    assert (film / "audio" / "narration.m4a").is_file()
    assert len(timing["segments"]) == 3
    # line 1 -> 2 changes scene (0.40s gap); line 2 -> 3 keeps scene "numbers" (0.15s gap)
    s1, s2, s3 = timing["segments"]
    assert s2["start"] - s1["end"] == pytest.approx(0.40, abs=0.02)
    assert s3["start"] - s2["end"] == pytest.approx(0.15, abs=0.02)

    cmds = []

    def fake_run(cmd, cwd=None):
        cmds.append(cmd)
        Path(cmd[cmd.index("--language") - 1]).write_bytes(b"RIFF")

        class R:
            returncode = 0
        return R()

    tts_timing.synthesize(film, SCRIPT, "hi-IN", run=fake_run, python="/py")
    assert len(cmds) == 3
    assert all("--presentation" in c and "short" in c and "--language" in c and "hi-IN" in c for c in cmds)
    assert json.loads((film / "audio" / "tts.json").read_text())["engine"] == "gemini_tts"


def test_cli_tts_refuses_when_no_spend_env(tmp_path, monkeypatch):
    film = make(tmp_path / "film", clips=False)
    monkeypatch.setenv("GENVIDEO_NO_SPEND", "1")
    assert gv_cli(["tts", "--project", str(film)]) == 2


# ---------------------------------------------------------------- audio_mix & provenance
def test_audio_mix_cues_lufs_and_cache(tmp_path):
    film = make(tmp_path / "film", clips=False)
    timing = tts_timing.build(film, SCRIPT)
    cues = audio_mix.resolve_cues(SCRIPT, timing)
    assert [c["type"] for c in cues["cues"]] == ["whoosh", "impact_boom"]
    assert cues["cues"][0]["t"] == timing["segments"][0]["start"]

    out = audio_mix.mix(film, SCRIPT, timing)
    assert out.is_file()
    m = evals_audio.ebur128(out)
    assert abs(m["lufs"] - (-13.0)) <= 1.0
    assert m["true_peak"] <= -1.0

    mtime = out.stat().st_mtime_ns
    assert audio_mix.mix(film, SCRIPT, timing) == out
    assert out.stat().st_mtime_ns == mtime


def test_provenance_tracks_fixture_unknown_and_ledger(tmp_path):
    film = make(tmp_path / "film")
    provenance.append_ledger(film, {"line_id": 1, "cost_usd": 0.44})
    assert provenance.ledger_total(film) == 0.44
    # Remove manifest entry for line 3 -> defaults to ai_video (safe disclosure)
    man = film / "assets" / "clips" / "manifest.json"
    data = json.loads(man.read_text())
    del data["3"]
    man.write_text(json.dumps(data))

    doc = provenance.write(film, SCRIPT)
    by_line = {a["line"]: a for a in doc["assets"]}
    assert by_line[1]["kind"] == "fixture"
    assert by_line[2]["kind"] == "code"
    assert by_line[3]["kind"] == "ai_video"
    credits = (film / "credits.md").read_text()
    assert provenance.BEGIN in credits and "AI-generated" in credits


# ---------------------------------------------------------------- assemble, filmcheck, overnight, evals
def test_assemble_glyph_check_fit_plan_and_180x320_smoke(tmp_path):
    film = make(tmp_path / "film")
    timing = tts_timing.build(film, SCRIPT)
    audio_mix.mix(film, SCRIPT, timing)
    assemble.ensure_fonts(film)
    assert assemble.glyph_problems(film) == []
    assert assemble.missing_glyphs(assemble.font(film, "caption", 48), "अ") == ["अ"]

    p_fast = assemble.fit_plan(3.0, 2.0)
    assert p_fast["speed"] == 1.15 and p_fast["hold"] == 0.0
    p_hold = assemble.fit_plan(1.0, 2.0)
    assert p_hold["speed"] == 0.85 and p_hold["hold"] > 0.0

    assert gv_cli(["validate", "--project", str(film)]) == 0
    assert gv_cli(["glyphs", "--project", str(film)]) == 0
    probes = assemble.probe(film, [1.0, 3.5], (180, 320))
    assert all(p.is_file() for p in probes)
    strip_p = assemble.strip(film, 0.5, 6.5, 4, (180, 320))
    assert strip_p.is_file()

    raw = tmp_path / "out" / "shorts" / "short1_raw.mp4"
    final = tmp_path / "out" / "shorts" / "short1.mp4"
    srt = tmp_path / "out" / "captions.srt"
    assemble.render(film, raw, (180, 320))
    assemble.captions(film, final, video=raw, audio=film / "audio" / "mix.m4a")
    assemble.captions(film, srt, srt_only=True)
    assert final.is_file() and "It cost eighteen\nthousand crore." in "\n".join(l for l in srt.read_text().splitlines() if l and not l[0].isdigit())


def test_config_caps_and_filmcheck_caption_role(cfg, tmp_path):
    p = tmp_path / "c.toml"
    p.write_text("genvideo_cost_cap_usd = 22.5\ngenvideo_max_rerolls = 0\n")
    c = load_config(p)
    assert c.genvideo_cost_cap_usd == 22.5 and c.genvideo_max_rerolls == 0

    cap_with_digit = {"kind": "caption", "role": "caption", "text": "18,000 crore", "rect": [10, 80, 90, 95]}
    zones = fc.PORTRAIT_ZONES
    # Without "caption" in checked_roles, caption is ignored even with digits
    assert fc.safe_problems([{"t": 1.0, "view": [0, 0, 100, 100], "settled": True, "items": [cap_with_digit]}],
                            zones, roles=("hero", "stat")) == []
    # With "caption" in checked_roles, violation is flagged
    assert len(fc.safe_problems([{"t": 1.0, "view": [0, 0, 100, 100], "settled": True, "items": [cap_with_digit]}],
                                zones, roles=("hero", "stat", "caption"))) == 1


def test_overnight_standalone_plan_and_evals_targets(cfg, tmp_path, monkeypatch):
    ep = Episode.create(cfg, "gv-short", style="genvideo", format_mode="standalone_short", when=date(2026, 12, 8))
    assert overnight.prep_problems(ep) != []
    make(ep.folder / "film")
    tts_timing.build(ep.folder / "film", SCRIPT)
    assert overnight.prep_problems(ep) == []

    plan = overnight._plan(ep, cfg)
    names = [name for name, _ in plan]
    assert names == ["fonts", "glyphs", "validate", "mix", "provenance", "render", "burn", "captions", "outro"]
    assert "thumbnail" not in names

    assert evals_audio.targets_for(ep.folder)["target_lufs"] == -13.0
    doc = Episode.create(cfg, "doc-long", when=date(2026, 12, 8))
    assert evals_audio.targets_for(doc.folder)["target_lufs"] == -14.0
    assert load_profile(ep).style.name == "genvideo"

    # GENVIDEO_NO_SPEND=1 is forced by overnight.main
    monkeypatch.setenv("GENVIDEO_NO_SPEND", "0")
    monkeypatch.setenv("YTP_CAFFEINATED", "1")
    conf = tmp_path / "conf.toml"
    conf.write_text(f'episodes_dir = "{cfg.episodes_dir}"\nconfig_dir = "{cfg.config_dir}"\n')
    assert overnight.main(["--dry-run", "--config", str(conf)]) == 0
    assert __import__("os").environ.get("GENVIDEO_NO_SPEND") == "1"


# ---------------------------------------------------------------- the end card
def test_end_card_from_config_window_and_items(tmp_path):
    from pipeline.config import load_config
    cfg_file = tmp_path / "config.toml"
    cfg_file.write_text('channel_name = "Decode"\nyoutube_handle = "decode-yt"\ninstagram_handle = "@decode_ig"\n')
    card = assemble.end_card(load_config(cfg_file))
    assert card == {"name": "Decode", "youtube": "@decode-yt", "instagram": "@decode_ig"}
    (tmp_path / "empty.toml").write_text("")
    assert assemble.end_card(load_config(tmp_path / "empty.toml")) is None

    bs = [{"id": 1, "t0": 0.0, "t1": 5.0, "tier": "i2v", "typed": "", "archetype": "x"},
          {"id": 2, "t0": 5.0, "t1": 7.0, "tier": "hud", "typed": "", "archetype": "x"}]
    assert TL.end_card_window(bs) == (5.0, 7.0)          # a short last beat: the whole beat
    bs[1]["t1"] = 12.0
    assert TL.end_card_window(bs) == (9.0, 12.0)         # else its last END_CARD_SECONDS
    roles = lambda t: {it["role"] for it in TL.items_at(bs, [], t, (1080, 1920), end_card=card)["items"]}
    assert "endcard" not in roles(8.0) and "endcard" in roles(10.0)
    assert "endcard" not in {it["role"] for it in TL.items_at(bs, [], 10.0, (1080, 1920))["items"]}

    film = make(tmp_path / "film", clips=False)
    assemble.ensure_fonts(film)
    png = assemble.endcard_png(film, card, TL.px(TL.layout((1080, 1920))["endcard"], (1080, 1920)),
                               tmp_path / "endcard.png")
    from PIL import Image
    w, h = Image.open(png).size
    assert w == 842 and 440 <= h <= 443
