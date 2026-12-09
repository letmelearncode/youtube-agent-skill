"""Episode profiles (docs/specs/2026-12-08-profiles-spec.md): packs, the profile of an episode, and the
places it reaches (episode, gates, upload, sources, TTS, scorers, doctor, the documentary engine)."""
import importlib.util
import json
import shutil
from datetime import date
from pathlib import Path

import pytest

from pipeline import doctor, profile, sources
from pipeline.config import REPO_ROOT
from pipeline.episode import Episode, EpisodeError, main
from pipeline.voice import gemini_tts
from pipeline.youtube import upload, upload_shorts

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
    """A copy of the repo's packs (motion2d without its fonts and map data) plus two experimental
    ones (hi-IN, science), used by every reader."""
    root = tmp_path / "packs"
    shutil.copytree(REPO_ROOT / "packs", root, ignore=shutil.ignore_patterns("data", "fonts"))
    (root / "languages" / "hi-IN").mkdir(exist_ok=True)
    (root / "languages" / "hi-IN" / "pack.toml").write_text(HI_IN)
    (root / "categories" / "science").mkdir()
    (root / "categories" / "science" / "pack.toml").write_text(SCIENCE)
    monkeypatch.setattr(profile, "PACKS_DIR", root)
    return root


def to_state(ep, target):
    gates = {"script_approved": 1, "look_approved": 2, "final_approved": 3}
    from pipeline.episode import STATES
    while ep.state != target:
        nxt = STATES[STATES.index(ep.state) + 1]
        if nxt in gates:
            ep.approve(gates[nxt])
        ep.advance(nxt)


# ---------------------------------------------------------------- the packs in the repo
def test_the_default_packs_are_valid_and_stable():
    found = profile.all_packs()
    packs = {(p.kind, p.name): p for p in found if isinstance(p, profile.Pack)}
    for kind, name in profile.DEFAULTS.items():
        assert packs[(kind, name)].stable
        assert packs[(kind, name)]["reference_episode"]
    # motion2d is a pack now, and experimental until its reference episode (motion2d spec §11)
    assert packs[("style", "motion2d")].status == "experimental"


def test_the_default_packs_hold_todays_values():
    prof = profile.resolve(dict(profile.DEFAULTS))
    assert prof.category["youtube_category_id"] == "27" and prof.category["factual"] is True
    lang = prof.language
    assert (lang["tts_locale"], lang["tts_style"]) == ("en-IN", "steady Indian English accent")
    assert (lang["caption_language"], lang["caption_name"]) == ("en", "English")
    assert lang["scorers"] == ["en"] and lang["words_per_minute"] == 150
    assert prof.checks_off() == []


# ---------------------------------------------------------------- validation
@pytest.mark.parametrize("text, message", [
    ('status = "beta"\nengine = "engine.py:E"\n', "status must be one of"),
    ('status = "stable"\nengine = "engine.py:E"\n', "a stable pack needs reference_episode"),
    ('status = "experimental"\n', "missing engine"),
    ('status = "experimental"\nengine = "nope.py:E"\n', "engine must be"),
    ('status = "experimental"\nengine = "engine.py"\n', "engine must be"),
    ("status = [\n", "not valid TOML"),
])
def test_a_broken_style_pack_fails_loudly(tmp_path, text, message):
    folder = tmp_path / "styles" / "bad"
    folder.mkdir(parents=True)
    (folder / "engine.py").write_text("class E: pass\n")
    (folder / "pack.toml").write_text(text)
    with pytest.raises(profile.ProfileError, match=message):
        profile.load_pack("style", "bad", tmp_path)


def test_a_count_must_be_a_number_not_a_bool(packs):
    path = packs / "languages" / "hi-IN" / "pack.toml"
    path.write_text(HI_IN.replace("words_per_minute = 0", "words_per_minute = true"))
    with pytest.raises(profile.ProfileError, match="words_per_minute must be int"):
        profile.load_pack("language", "hi-IN")


def test_an_unknown_pack_names_the_known_ones(packs):
    with pytest.raises(profile.ProfileError, match="known: en-IN, hi-IN"):
        profile.load_pack("language", "fr-FR")


def test_doctor_fails_on_a_broken_pack_and_reports_experimental_ones(packs, cfg):
    check = doctor._packs_check()
    assert check.ok and check.warn and "experimental, refused at gate 3" in check.fix
    (packs / "categories" / "science" / "pack.toml").write_text('status = "stable"\n')
    check = doctor._packs_check()
    assert not check.ok and "science" in check.fix


# ---------------------------------------------------------------- the episode's profile
def test_an_episode_without_profile_toml_loads_the_defaults(packs, cfg):
    ep = Episode.create(cfg, "w50", when=D)
    (ep.folder / "profile.toml").unlink()           # an episode made before profiles
    prof = ep.profile()
    assert not prof.explicit
    assert [p.name for p in prof.packs()] == ["business", "en-IN", "documentary"]


def test_new_writes_the_profile(packs, cfg):
    ep = Episode.create(cfg, "hindi-one", when=D, language="hi-IN")
    assert (ep.folder / "profile.toml").read_text() == (
        'category = "business"\nlanguage = "hi-IN"\nstyle = "documentary"\n')
    prof = ep.profile()
    assert prof.explicit and [p.label() for p in prof.non_stable()] == ["language hi-IN"]
    assert "hooks and titles unscored: no scoring rules for hi-IN" in prof.checks_off()
    assert "runtime unmeasured: no words_per_minute for hi-IN yet" in prof.checks_off()


def test_new_refuses_two_new_axes_and_leaves_nothing_behind(packs, cfg):
    with pytest.raises(EpisodeError, match="one new axis per episode"):
        Episode.create(cfg, "two-axes", when=D, language="hi-IN", category="science")
    assert not (cfg.episodes_dir / "2026-W50-two-axes").exists()


def test_new_refuses_an_unknown_pack(packs, cfg):
    with pytest.raises(EpisodeError, match="no style pack 'sketch'"):
        Episode.create(cfg, "sketchy", when=D, style="sketch")
    assert not (cfg.episodes_dir / "2026-W50-sketchy").exists()


def test_the_profile_is_fixed_after_proposed_until_reset(packs, cfg):
    ep = Episode.create(cfg, "switch", when=D)
    ep.set_profile(language="hi-IN")
    assert ep.profile().language.name == "hi-IN"
    ep.set_profile(language="en-IN")
    to_state(ep, "researched")
    with pytest.raises(EpisodeError, match="reset-to proposed"):
        ep.set_profile(language="hi-IN")
    ep.reset_to("proposed")
    assert ep.set_profile(language="hi-IN").language.name == "hi-IN"


def test_gate_3_refuses_an_experimental_pack(packs, cfg):
    ep = Episode.create(cfg, "hindi-gate", when=D, language="hi-IN")
    to_state(ep, "shorts_rendered")                 # it can be built and judged
    with pytest.raises(EpisodeError, match="experimental pack is never shipped.*language hi-IN"):
        ep.approve(3)


def test_cli_new_status_and_profile(packs, cfg, tmp_path, capsys):
    conf = tmp_path / "config.toml"
    conf.write_text(f'episodes_dir = "{cfg.episodes_dir}"\n')
    assert main(["--config", str(conf), "new", "cli-ep", "--language", "hi-IN"]) == 0
    out = capsys.readouterr().out
    assert "profile: business / hi-IN / documentary  [language hi-IN is experimental]" in out
    assert main(["--config", str(conf), "status", "cli-ep"]) == 0
    out = capsys.readouterr().out
    assert "check off: hooks and titles unscored" in out
    assert main(["--config", str(conf), "profile", "cli-ep", "--language", "en-IN"]) == 0
    assert "profile business / en-IN / documentary" in capsys.readouterr().out
    with pytest.raises(SystemExit) as e:
        main(["--config", str(conf), "profile", "cli-ep", "--category", "science", "--language", "hi-IN"])
    assert e.value.code == 2 and "one new axis" in capsys.readouterr().out


# ---------------------------------------------------------------- what the profile reaches
def test_upload_bodies_follow_the_profile(packs, cfg):
    ep = Episode.create(cfg, "hindi-up", when=D, language="hi-IN")
    snippet = upload.body(ep)["snippet"]
    assert (snippet["categoryId"], snippet["defaultLanguage"], snippet["defaultAudioLanguage"]) == (
        "27", "hi", "hi")
    s = {"title": "t", "description": "d", "file": "out/shorts/short1.mp4"}
    assert upload_shorts.body(ep, s)["snippet"]["defaultLanguage"] == "hi"
    science = Episode.create(cfg, "sci-up", when=D, category="science")
    assert upload.body(science)["snippet"]["categoryId"] == "28"


def test_sources_skip_only_when_the_category_says_factual_false(packs, cfg):
    script = {"takes": [{"lines": [{"id": 1, "text": "It cost 400 crore."}]}]}
    biz = Episode.create(cfg, "biz-src", when=D)
    (biz.folder / "script.json").write_text(json.dumps(script))
    assert sources.check_folder(biz.folder) == ["line 1: has a number in text but cites no source"]
    assert sources.skip_reason(biz.folder) is None
    sci = Episode.create(cfg, "sci-src", when=D, category="science")
    (sci.folder / "script.json").write_text(json.dumps(script))
    assert sources.check_folder(sci.folder) == []
    assert "factual = false" in sources.skip_reason(sci.folder)


def test_sources_from_never_domains_do_not_count(packs, cfg):
    ep = Episode.create(cfg, "never-src", when=D)
    (ep.folder / "sources.md").write_text(
        "# Sources\n- [S1] Jio results | https://www.ril.com/q4.pdf | accessed 2026-12-01\n"
        "- [S2] A video | https://m.youtube.com/watch?v=abc | accessed 2026-12-01\n")
    assert sources.check_folder(ep.folder) == [
        "source S2: youtube.com never counts as a source in this category "
        "(https://m.youtube.com/watch?v=abc)"]


def test_tts_accent_comes_from_the_language_pack(packs):
    assert gemini_tts.tts_style("en-IN") == "steady Indian English accent"
    assert gemini_tts.tts_style("hi-IN") == ""      # the hi-IN pack declares no accent prefix
    assert gemini_tts.tts_style("fr-FR") == ""      # no pack: no other language's prefix
    segs = gemini_tts.build_segments(["Kiranas still hold most of the market."], language="hi-IN")
    assert "indian english" not in segs[0]["style"].lower()


def _load_script(rel: str):
    spec = importlib.util.spec_from_file_location(Path(rel).stem, REPO_ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("rel", ["skills/yt-script/hookscore.py", "skills/yt-package/title.py"])
def test_scorers_never_use_another_languages_rules(packs, rel, capsys):
    mod = _load_script(rel)
    assert mod._language(["--language", "en-IN", "--hook", "x"]) == ["--hook", "x"]
    with pytest.raises(SystemExit) as e:
        mod._language(["--language", "hi-IN", "--hook", "x"])
    assert e.value.code == 0 and capsys.readouterr().out.strip() == "no scoring rules for hi-IN"
    with pytest.raises(SystemExit) as e:
        mod._language(["--language", "fr-FR", "--hook", "x"])
    assert e.value.code == 2


# ---------------------------------------------------------------- speaking rate
def test_spoken_rate_is_measured_from_timing():
    timing = {"segments": [{"start": 0.0, "end": 6.0, "vo": "one two three four five six seven eight"},
                           {"start": 7.0, "end": 13.0, "vo": "nine ten eleven twelve"},
                           {"start": 13.0, "end": 14.0, "vo": ""}]}
    assert profile.spoken_rate(timing) == pytest.approx(12 / 12 * 60)
    with pytest.raises(profile.ProfileError):
        profile.spoken_rate({"segments": []})


def test_record_wpm_rewrites_only_that_line(packs):
    pack = profile.load_pack("language", "hi-IN")
    profile.record_wpm(pack, 141)
    again = profile.load_pack("language", "hi-IN")
    assert again["words_per_minute"] == 141 and again["bcp47"] == "hi-IN"


# ---------------------------------------------------------------- the documentary engine
def test_the_documentary_engine_wraps_the_plugin(packs, cfg):
    scripts = cfg.plugin_dir / "scripts"
    scripts.mkdir(parents=True)
    for s in ("new_project.py", "prep_assets.py", "render.py", "build_sfx.py", "mix_soundtrack.py",
              "burn_captions.py"):
        (scripts / s).write_text("")
    eng = profile.resolve(dict(profile.DEFAULTS)).engine(cfg)
    film = Path("/ep/film")
    py = str(cfg.cinematic_python)

    def argv(script, *args):
        return [py, str(scripts / script), "--project", str(film), *args]

    assert [s for s, _ in eng.prepare(film)] == ["prep", "cues", "sfx", "mix"]
    assert [s for s, _ in eng.prepare(film, assets=False)] == ["cues", "sfx", "mix"]
    assert eng.probe(film, [2, 10.5], "960x540") == [("probe", argv("render.py", "--probe", "2,10.5",
                                                                     "--size", "960x540"))]
    assert eng.strip(film, 1, 3, 8, "960x540") == [("strip", argv("render.py", "--strip", "1:3:8",
                                                                  "--size", "960x540"))]
    assert eng.render(film, "out/x.mp4", "1080x1920", t0=2, t1=30) == [
        ("render", argv("render.py", "--size", "1080x1920", "--out", "out/x.mp4", "--t0", "2", "--t1", "30"))]
    assert eng.scaffold(film, "Jio")[0][1] == [py, str(scripts / "new_project.py"), str(film), "--title", "Jio"]
    with pytest.raises(ValueError):
        eng.captions(film, "../out/final.mp4")
    assert eng.items_at(film, 4, "1080x1920")[0][0] == "items"


def test_an_engine_missing_a_method_is_refused(packs, cfg):
    folder = packs / "styles" / "half"
    folder.mkdir()
    (folder / "engine.py").write_text("class Half:\n    def __init__(self, cfg): pass\n"
                                      "    def scaffold(self, project, title): return []\n")
    (folder / "pack.toml").write_text('status = "experimental"\nengine = "engine.py:Half"\n')
    prof = profile.resolve({"category": "business", "language": "en-IN", "style": "half"})
    with pytest.raises(profile.ProfileError, match="missing engine methods: prepare, probe"):
        prof.engine(cfg)


def test_the_motion2d_engine_runs_the_motion2d_cli(packs, cfg):
    scripts = cfg.plugin_dir / "scripts"
    scripts.mkdir(parents=True)
    for s in ("build_sfx.py", "mix_soundtrack.py", "burn_captions.py"):
        (scripts / s).write_text("")
    eng = profile.resolve({"category": "business", "language": "en-IN", "style": "motion2d"}).engine(cfg)
    film = Path("/ep/film")
    py, cli = str(cfg.cinematic_python), str(REPO_ROOT / "motion2d" / "cli.py")

    def m2d(command, *args):
        return [py, cli, command, "--project", str(film), *args]

    steps = eng.prepare(film)
    assert [s for s, _ in steps] == ["prep", "cues", "sfx", "mix"]
    assert steps[0][1] == m2d("prepare") and steps[1][1] == m2d("cues")
    assert steps[2][1] == [py, str(scripts / "build_sfx.py"), "--project", str(film)]   # the plugin's, unchanged
    assert [s for s, _ in eng.prepare(film, assets=False)] == ["cues", "sfx", "mix"]
    assert eng.probe(film, [2, 10.5], "960x540") == [("probe", m2d("probe", "--times", "2,10.5", "--size", "960x540"))]
    assert eng.strip(film, 1, 3, 8, "960x540") == [
        ("strip", m2d("strip", "--t0", "1", "--t1", "3", "--n", "8", "--size", "960x540"))]
    assert eng.render(film, "out/x.mp4", "1080x1920", t0=2, t1=30, audio="audio/mix.m4a") == [
        ("render", m2d("render", "--size", "1080x1920", "--out", "out/x.mp4", "--t0", "2", "--t1", "30",
                       "--audio", "audio/mix.m4a"))]
    assert eng.items_at(film, [1, 1.5], "1080x1920") == [
        ("items", m2d("items", "--times", "1,1.5", "--size", "1080x1920"))]
    assert eng.captions(film, "../out/c.srt", srt_only=True)[0][1][1] == str(scripts / "burn_captions.py")
    assert eng.scaffold(film, "Jio")[0][1] == ["cp", "-R", f"{REPO_ROOT / 'templates' / 'motion2d'}/", str(film)]
    cfg.motion2d_python = Path("/opt/m2d/python")
    assert eng.probe(film, [1], "960x540")[0][1][0] == "/opt/m2d/python"


def test_overnight_plans_a_motion2d_episode_through_its_engine(packs, cfg):
    from pipeline import overnight
    scripts = cfg.plugin_dir / "scripts"
    scripts.mkdir(parents=True)
    for s in ("build_sfx.py", "mix_soundtrack.py", "burn_captions.py"):
        (scripts / s).write_text("")
    ep = Episode.create(cfg, "flat", style="motion2d")
    plan = overnight._plan(ep, cfg)
    assert [s for s, _ in plan] == ["fonts", "glyphs", "cues", "sfx", "mix", "render", "burn", "captions",
                                    "outro", "thumbnail"]
    cmds = dict(plan)
    cli = str(REPO_ROOT / "motion2d" / "cli.py")
    assert cmds["fonts"][1:3] == [cli, "fonts"] and cmds["glyphs"][1:3] == [cli, "texts"]
    assert cmds["glyphs"][-1] == "--check" and cmds["render"][1:3] == [cli, "render"]
    film = ep.folder / "film"
    with pytest.raises(EpisodeError, match="motion2d/cli.py prepare"):
        overnight.preflight(ep, cfg)                      # not prepared: no fonts.json, no build.json
    (film / "fonts").mkdir(parents=True)
    (film / "fonts" / "fonts.json").write_text("{}")
    (film / "build.json").write_text(json.dumps({"problems": ["number '₹5' has no source"]}))
    with pytest.raises(EpisodeError, match="has no source"):
        overnight.preflight(ep, cfg)
    (film / "build.json").write_text(json.dumps({"problems": []}))
    overnight.preflight(ep, cfg)
