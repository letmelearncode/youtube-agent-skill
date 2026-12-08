"""Tests for pipeline.evals: synthetic stills, fake pages and fake ffmpeg logs; no network."""
import json
import random
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from pipeline.episode import Episode
from pipeline.evals import __main__ as runner
from pipeline.evals import audio, calibrate, facts, visuals

SLATE = (28, 32, 39)


def _font(px):
    return ImageFont.load_default(size=px)


def _busy(size=(1280, 720), seed=1):
    """A dimmed 'photo' (random blocks, blurred a little) under a card of text rows."""
    rnd = random.Random(seed)
    im = Image.new("RGB", size, SLATE)
    d = ImageDraw.Draw(im)
    for _ in range(1500):
        x, y = rnd.randrange(size[0]), rnd.randrange(size[1])
        c = tuple(rnd.randrange(20, 120) for _ in range(3))
        d.rectangle((x, y, x + rnd.randrange(6, 30), y + rnd.randrange(6, 30)), fill=c)
    im = im.filter(ImageFilter.GaussianBlur(1))
    d = ImageDraw.Draw(im)
    d.rectangle((300, 150, 980, 560), fill=(240, 240, 235))
    for k, row in enumerate(("Kirana buys it at 622", "Zepto sold it for 514",
                             "Instamart sold it for 577", "Blinkit charged 625")):
        d.text((330, 180 + 90 * k), row, fill=(20, 20, 20), font=_font(44))
    return im


def _sparse(size=(1280, 720)):
    """A lone headline on an empty slate board."""
    im = Image.new("RGB", size, SLATE)
    ImageDraw.Draw(im).text((450, 330), "WHY IS IT STANDING", fill=(230, 230, 230), font=_font(40))
    return im


def _caption(missing: bool, size=(1280, 720)):
    """A dark caption plate with 'FOR 577' and, when missing, a hollow box before the digits."""
    im = _busy(size)
    d = ImageDraw.Draw(im)
    d.rectangle((420, 600, 860, 680), fill=(15, 15, 15))
    f = _font(52)
    d.text((440, 610), "FOR", fill=(250, 250, 250), font=f)
    x = 560
    if missing:
        d.rectangle((x, 614, x + 30, 662), outline=(250, 250, 250), width=4)
        x += 44
    d.text((x, 610), "577", fill=(250, 250, 250), font=f)
    return im


# ---------------------------------------------------------------- visuals
def test_ramp_and_contrast_ratio():
    assert visuals.ramp(5, 0, 10) == 0.5
    assert visuals.ramp(0.9, 0.8, 0.3) == 0.0 and visuals.ramp(0.2, 0.8, 0.3) == 1.0
    assert visuals.contrast_ratio(255, 0) == pytest.approx(21.0)
    assert visuals.contrast_ratio(120, 120) == pytest.approx(1.0)


def test_sparse_board_scores_below_busy_frame():
    sparse, busy = visuals.measure(_sparse()), visuals.measure(_busy())
    assert sparse.emptiness > 0.8 and busy.emptiness < 0.5
    assert sparse.detail < busy.detail
    assert sparse.score < busy.score


def test_text_height_is_reported_at_1080p():
    m = visuals.measure(_busy())
    assert m.text_lines >= 3
    assert 20 <= m.text_px <= 60          # 44 px font at 720p: x-height to cap height, scaled 1.5x
    assert m.contrast > 4.5               # near-black on near-white


def test_low_contrast_text_is_measured():
    im = Image.new("RGB", (1280, 720), (90, 90, 90))
    ImageDraw.Draw(im).text((200, 300), "LOW CONTRAST LINE", fill=(150, 150, 150), font=_font(60))
    m = visuals.measure(im)
    assert m.contrast is not None and m.contrast < 3


def test_missing_glyph_box_is_found_and_costs_score():
    bad, good = visuals.measure(_caption(True)), visuals.measure(_caption(False))
    assert bad.glyph_boxes >= 1 and good.glyph_boxes == 0
    assert bad.score < good.score


def test_word_highlight_is_not_a_glyph_box():
    im = _busy()
    d = ImageDraw.Draw(im)
    d.rectangle((420, 600, 860, 680), fill=(15, 15, 15))
    d.text((440, 610), "IT", fill=(250, 250, 250), font=_font(52))
    d.rectangle((520, 606, 580, 670), fill=(240, 200, 40))      # yellow highlight ...
    d.text((528, 610), "IS", fill=(20, 20, 20), font=_font(52))   # ... with the word in it
    d.text((600, 610), "LONG", fill=(250, 250, 250), font=_font(52))
    assert visuals.measure(im).glyph_boxes == 0


def test_blurred_bands_of_a_crop_short_count_as_dead():
    land = _busy((540, 304))
    frame = land.resize((540, 960)).filter(ImageFilter.GaussianBlur(30))
    frame.paste(land, (0, 328))
    portrait = _busy((540, 960), seed=3)
    crop, native = visuals.measure(frame), visuals.measure(portrait)
    assert crop.dead_band > 0.4 and native.dead_band < 0.05
    assert crop.score < native.score


def test_model_score_maps_rubric_to_0_100():
    reply = {"density": 5, "story": 5, "legibility": 5, "integrity": 5, "craft": 5}
    assert visuals.model_score(reply) == 100.0
    assert visuals.model_score({k: 1 for k in reply}) == 0.0
    assert visuals.model_score({"density": 3}) is None
    assert visuals.model_score({**reply, "craft": 9}) is None
    assert "{line}" not in visuals.VISUAL_RUBRIC.format(line="x")


# ---------------------------------------------------------------- facts
def _vals(text):
    return [(n.value, n.scale, n.approx) for n in facts.numbers_in(text)]


def test_numbers_in_reads_commas_scales_and_approximations():
    assert _vals("₹20,940 crore, up 79.3%") == [(20940, 1e7, False), (79.3, 1, False)]
    assert _vals("about 200,000 kiranas") == [(200000, 1, True)]
    assert _vals("10M+ KIRANAS") == [(10, 1e6, True)]
    assert _vals("Q2 FY27 and S1 are labels") == []
    assert _vals("2,00,000 in Indian grouping") == [(200000, 1, False)]


def test_number_found_rules():
    page = facts.numbers_in("Order value grew 79.3% to Rs 20,940 crore; 1.3 crore kiranas; 2,751 stores")
    found = lambda s: facts.number_found(facts.numbers_in(s)[0], page)  # noqa: E731
    assert found("2,751 stores")
    assert found("up 79% in a year")            # rounded
    assert not found("up 80% in a year")         # 79.3 does not round to 80
    assert found("about 13 million kiranas")     # 1.3 crore
    assert not found("2,715 stores")             # transposed digits
    assert found("about 2,700 stores")           # approximate, within 10%
    assert not found("about 2,000 stores")


def test_check_lines_reports_mismatch_and_unverified():
    script = {"takes": [{"lines": [
        {"id": 1, "text": "Blinkit had 2,751 stores.", "sources": ["S1"]},
        {"id": 2, "text": "Instamart had 1,171 stores.", "typed": "1,117 STORES", "sources": ["S1"]},
        {"id": 3, "text": "200,000 closed, says a federation.", "sources": ["S5"]},
        {"id": 4, "text": "No numbers here.", "sources": ["S1"]},
        {"id": 5, "text": "Unsourced 42.", "sources": []},
    ]}]}
    res = {r.id: r for r in facts.check_lines(script, {"S1": "2,751 and 1,171", "S5": None})}
    assert set(res) == {1, 2, 3}
    assert res[1].status == "ok" and res[1].score == 1.0
    assert res[2].status == "mismatch" and res[2].missing == ["1,117"] and res[2].score == 0.5
    assert res[3].status == "unverified" and res[3].unverified == ["S5"] and res[3].score is None


def test_html_to_text_drops_scripts():
    assert facts.html_to_text("<html><head><title>t</title></head><body><script>var x=99</script>"
                              "<p>Stores: 2,751&nbsp;now</p></body></html>") == "Stores: 2,751 now"


def _source(sid="S1", url="https://example.com/a"):
    from datetime import date
    return facts.Source(sid, "t", url, date(2026, 12, 8))


def test_fetch_text_caches_and_honours_manual_and_offline(tmp_path):
    body = ("<p>" + "filler words " * 30 + "2,751 stores</p>").encode()
    calls = []
    get = lambda url: calls.append(url) or (body, "text/html")  # noqa: E731
    text, status = facts.fetch_text(_source(), tmp_path, get=get)
    assert status == "fetched" and "2,751" in text
    assert facts.fetch_text(_source(), tmp_path, get=get)[1] == "cached" and len(calls) == 1
    # a new URL for the same id is fetched again
    assert facts.fetch_text(_source(url="https://example.com/b"), tmp_path, offline=True)[1] \
        == "not cached (offline)"
    (tmp_path / "S1.txt").write_text("saved by hand: 1,171")
    assert facts.fetch_text(_source(), tmp_path, get=get) == ("saved by hand: 1,171", "manual")


def test_fetch_text_reports_failures():
    def boom(url):
        raise RuntimeError("403 Client Error: Forbidden")
    text, status = facts.fetch_text(_source(), Path("/nonexistent-cache"), get=boom)
    assert text is None and "403" in status
    text, status = facts.fetch_text(_source(), Path("/nonexistent-cache"),
                                    get=lambda u: (b"<p>Access denied</p>", "text/html"))
    assert text is None and "no text" in status


def _episode(cfg, script, sources_md):
    ep = Episode.create(cfg, "jio-400m")
    (ep.folder / "script.json").write_text(json.dumps(script))
    (ep.folder / "sources.md").write_text(sources_md)
    return ep


def test_facts_run_scores_an_episode(cfg):
    ep = _episode(cfg, {"takes": [{"lines": [
        {"id": 1, "text": "Jio had 108.9 million users.", "sources": ["S1"]},
        {"id": 2, "text": "It added 16 million in a month.", "sources": ["S1"]},
    ]}]}, "- [S1] Results | https://example.com/r | accessed 2026-12-07\n")
    page = ("<p>" + "context " * 40 + "subscribers 108.9 million, added 15 million</p>").encode()
    r = facts.run(ep.folder, get=lambda u: (page, "text/html"))
    assert r["numbers_checked"] == 2 and r["numbers_found"] == 1 and r["score"] == 50.0
    assert r["mismatches"] == [{"line": 2, "missing": ["16"], "sources": ["S1"]}]
    assert r["sources"] == {"S1": "fetched"}


# ---------------------------------------------------------------- audio
EBUR = """[Parsed_ebur128_0 @ 0x1] t: 1.0 M: -20 S: -20 I: -22.0 LUFS
[Parsed_ebur128_0 @ 0x1] Summary:

  Integrated loudness:
    I:         -15.0 LUFS
    Threshold: -25.5 LUFS

  Loudness range:
    LRA:         4.1 LU
    LRA low:   -17.8 LUFS

  True peak:
    Peak:       -1.3 dBFS
"""


def test_parse_ebur128_reads_the_summary_not_the_running_values():
    assert audio.parse_ebur128(EBUR) == {"lufs": -15.0, "lra": 4.1, "true_peak": -1.3}
    assert audio.parse_ebur128("no audio") == {"lufs": None, "lra": None, "true_peak": None}


def test_parse_silences():
    log = "[silencedetect] silence_start: 3.5\n[silencedetect] silence_end: 4.6 | silence_duration: 1.1\n"
    assert audio.parse_silences(log) == [(3.5, 4.6)]


def _timing():
    return {"segments": [
        {"id": 1, "scene": "A", "start": 0.9, "end": 4.0},
        {"id": 2, "scene": "A", "start": 4.45, "end": 8.0},
        {"id": 3, "scene": "A", "start": 7.5, "end": 10.0},      # overlaps line 2
        {"id": 4, "scene": "A", "start": 12.0, "end": 14.0},     # 2 s of dead air
        {"id": 5, "scene": "B", "start": 16.0, "end": 20.0},     # 2 s at a scene change: fine
    ]}


def test_gap_problems_and_dropouts():
    gaps, n = audio.gap_problems(_timing())
    assert n == 4
    assert [(g["after_line"], g["kind"]) for g in gaps] == [(2, "overlap"), (3, "long gap")]
    drops = audio.dropouts(_timing(), [(10.2, 11.8), (17.0, 18.2), (1.0, 1.3)])
    assert drops == [{"line": 5, "from": 17.0, "seconds": 1.2}]


def test_loudness_score():
    assert audio.loudness_score({"lufs": -14.5, "true_peak": -1.5}) == 1.0
    assert audio.loudness_score({"lufs": -19.0, "true_peak": -1.5}) == 0.0
    assert audio.loudness_score({"lufs": -14.0, "true_peak": 0.2}) == 0.7
    assert audio.loudness_score(None) is None


def test_audio_run_with_fake_measurements(tmp_path):
    a = tmp_path / "film" / "audio"
    a.mkdir(parents=True)
    (a / "mix.m4a").write_bytes(b"x")
    (a / "narration.m4a").write_bytes(b"x")
    (a / "timing.json").write_text(json.dumps(_timing()))
    r = audio.run(tmp_path, measure=lambda p: {"lufs": -14.2, "lra": 4, "true_peak": -1.5},
                  quiet=lambda p: [])
    assert r["loudness"]["final"] is None and r["missing"][0].endswith("final.mp4")
    assert len(r["gap_problems"]) == 2
    assert 0 < r["score"] < 100


# ---------------------------------------------------------------- calibration
def test_auc():
    assert calibrate.auc([1, 2], [3, 4]) == 1.0
    assert calibrate.auc([3, 4], [1, 2]) == 0.0
    assert calibrate.auc([1], [1]) == 0.5
    assert calibrate.auc([], [1]) is None


def test_check_separates_a_labelled_set(tmp_path):
    (tmp_path / "s").mkdir()
    items = []
    for k, (label, img) in enumerate([("rejected", _sparse()), ("rejected", _caption(True)),
                                      ("approved", _busy(seed=4)), ("approved", _caption(False))]):
        p = f"s/{k}.png"
        img.save(tmp_path / p)
        items.append({"group": "g", "label": label, "path": p})
    (tmp_path / "labels.json").write_text(json.dumps({"items": items}))
    g = calibrate.check(tmp_path)["g"]
    assert g["separates"] and g["auc"] >= 0.75 and g["rejected_mean"] < g["approved_mean"]


def test_check_says_when_a_group_does_not_separate(tmp_path):
    _busy(seed=5).save(tmp_path / "r.png")
    _sparse().save(tmp_path / "a.png")
    (tmp_path / "labels.json").write_text(json.dumps({"items": [
        {"group": "g", "label": "rejected", "path": "r.png"},
        {"group": "g", "label": "approved", "path": "a.png"}]}))
    assert calibrate.check(tmp_path)["g"]["separates"] is False


def test_perturb_facts_drops_the_score():
    script = {"takes": [{"lines": [{"id": 1, "text": "2,751 stores, 79% growth", "sources": ["S1"]}]}]}
    r = calibrate.perturb_facts(script, {"S1": "2,751 stores and 79.3% growth"})
    assert r == {"synthetic": True, "original": 100.0, "perturbed": 0.0, "separates": True}
    assert calibrate._shift("2,751 and 79") == "2,944 and 85"


# ---------------------------------------------------------------- runner
def _conf(cfg):
    path = cfg.config_dir / "c.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'episodes_dir = "{cfg.episodes_dir}"\nplugin_dir = "{cfg.plugin_dir}"\n'
                    f'cinematic_python = "{cfg.cinematic_python}"\n')
    return str(path)


def test_runner_writes_report_and_summary(cfg, capsys):
    ep = _episode(cfg, {"takes": [{"lines": [
        {"id": 1, "text": "Blinkit had 2,751 stores.", "sources": ["S1"]}]}]},
        "- [S1] Letter | https://example.com/l | accessed 2026-12-07\n")
    cache = ep.folder / "reports" / "evals" / "sources"
    cache.mkdir(parents=True)
    (cache / "S1.txt").write_text("stores at quarter end: 2,751")
    probe = ep.folder / "film" / "out" / "probe"
    probe.mkdir(parents=True)
    _busy().save(probe / "t0001.00.png")
    _sparse().save(probe / "t0002.00.png")
    rc = runner.main(["--episode", "jio-400m", "--only", "facts,visuals", "--offline",
                      "--config", _conf(cfg)])
    assert rc == 0
    report = json.loads((ep.folder / "reports" / "evals.json").read_text())
    assert report["facts"]["score"] == 100.0 and report["facts"]["sources"] == {"S1": "manual"}
    assert report["visuals"]["stills"] == 2 and report["visuals"]["by_kind"].keys() == {"probe"}
    assert report["calibration"]["facts"]["separates"]
    assert "audio" not in report
    text = (ep.folder / "reports" / "evals.txt").read_text()
    assert text.startswith("Evals for ") and "facts    100.0" in text
    assert text.strip() in capsys.readouterr().out
    rubric = json.loads((ep.folder / "reports" / "evals" / "model_rubric.json").read_text())
    assert set(rubric) == {"t0001.00.png", "t0002.00.png"}


def test_runner_folds_in_model_scores(cfg):
    ep = Episode.create(cfg, "jio-400m")
    d = ep.folder / "stills"
    d.mkdir()
    _busy().save(d / "a.png")
    (ep.folder / "reports" / "evals").mkdir(parents=True)
    (ep.folder / "reports" / "evals" / "model_scores.json").write_text(json.dumps(
        {"a.png": {"density": 5, "story": 4, "legibility": 4, "integrity": 5, "craft": 3}}))
    assert runner.main(["--episode", "jio-400m", "--only", "visuals", "--stills", "stills",
                        "--config", _conf(cfg)]) == 0
    v = json.loads((ep.folder / "reports" / "evals.json").read_text())["visuals"]
    assert v["model_scored"] == 1 and v["model_score"] == 80.0


def test_runner_rejects_unknown_section_and_episode(cfg):
    Episode.create(cfg, "jio-400m")
    assert runner.main(["--episode", "jio-400m", "--only", "vibes", "--config", _conf(cfg)]) == 2
    assert runner.main(["--episode", "nope", "--config", _conf(cfg)]) == 2


def test_collect_stills_extracts_one_frame_per_line(tmp_path):
    (tmp_path / "out" / "shorts").mkdir(parents=True)
    (tmp_path / "out" / "final.mp4").write_bytes(b"x")
    (tmp_path / "out" / "shorts" / "short1.mp4").write_bytes(b"x")
    (tmp_path / "film" / "audio").mkdir(parents=True)
    (tmp_path / "film" / "audio" / "timing.json").write_text(json.dumps(_timing()))
    cmds = []

    class R:
        returncode = 0
        stdout = "30.0\n"

    def run(cmd, **kw):
        cmds.append(cmd)
        if cmd[0] == "ffmpeg":
            Path(cmd[-1]).write_bytes(b"png")
        return R()
    stills = runner.collect_stills(tmp_path, run=run)
    assert [s["line"] for s in stills if s["kind"] == "film"] == [1, 2, 3, 4, 5]
    assert [s["t"] for s in stills if s["kind"] == "short"] == [3.0, 15.0, 27.0]
    assert stills[0]["t"] == pytest.approx(2.45)
    film_cmd = cmds[0]
    assert film_cmd[film_cmd.index("-ss") + 1] == "2.450" and "scale=960:540" in film_cmd
    # a second run reuses the extracted frames
    cmds.clear()
    runner.collect_stills(tmp_path, run=run)
    assert all(c[0] == "ffprobe" for c in cmds)


W50_LABELLED = (Path.home() / "work/projects/yt-pipeline/episodes/2026-W50-quick-commerce-kiranas"
                / "reports/evals/labelled")


@pytest.mark.skipif(not (W50_LABELLED / "labels.json").is_file(),
                    reason="2026-W50's labelled set is not on this machine")
def test_w50_rejected_outputs_score_below_approved():
    """The owner's rejected 2026-W50 outputs must score below the approved ones."""
    groups = calibrate.check(W50_LABELLED)
    assert set(groups) == {"scene", "shorts", "captions"}
    for name, g in groups.items():
        assert g["separates"], (name, g["rejected_mean"], g["approved_mean"], g["auc"])
    # the single-frame pairs separate outright, not just on average
    assert groups["shorts"]["worst_rejected"]["score"] < groups["shorts"]["worst_approved"]["score"]
    assert groups["captions"]["worst_rejected"]["score"] < groups["captions"]["worst_approved"]["score"]
