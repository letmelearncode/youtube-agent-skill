import json

import pytest

from pipeline.episode import Episode, EpisodeError
from pipeline.hook import check_script, main, timeline

YEAR = 2026

# 24 words = 9.6 s at 150 wpm, so whatever follows starts at 0:09.6, inside the backstory window.
HOOK = ("A charity owns two thirds of Tata Sons, India's biggest group, "
        "and its trustees lost a vote inside their own company, four to one.")


def script(*texts, spoken=None):
    lines = [{"id": i, "text": t, "spoken": (spoken or {}).get(i, t), "hero": "", "typed": ""}
             for i, t in enumerate(texts, 1)]
    return {"takes": [{"take": "T01_open", "lines": lines}]}


def test_empty_script_passes():
    rep = check_script({"takes": []}, YEAR)
    assert rep.problems == [] and rep.notes == []


def test_timeline_is_150_words_per_minute():
    tl = timeline(script("one two three four five", "six"))
    assert [round(start, 1) for _, start, _, _ in tl] == [0.0, 2.0]


def test_backstory_right_after_the_hook_is_blocked():
    rep = check_script(script(HOOK, "In 1868, Jamsetji Tata founds the business that becomes the Tata group."), YEAR)
    assert len(rep.problems) == 1
    assert "line 2 (0:09)" in rep.problems[0] and "year 1868" in rep.problems[0]


def test_history_after_thirty_seconds_is_fine():
    filler = " ".join(["word"] * 76)          # 30.4 s
    rep = check_script(script(HOOK, filler, "In 1868, Jamsetji Tata founds the business."), YEAR)
    assert rep.problems == []


def test_hook_line_may_open_on_a_date():
    rep = check_script(script("In 2016 a phone company gave away the internet.", "Nobody believed it would last."), YEAR)
    assert rep.problems == []


def test_recent_date_is_not_backstory():
    rep = check_script(script(HOOK, "On 17 September 2026 the Tata Sons board voted four to one."), YEAR)
    assert rep.problems == []


@pytest.mark.parametrize("opener", [
    "Years ago, a founder gave it all away.",       # no year, still a flashback
    "But long before the vote, it all began in a mill.",
    "Let's go back to the beginning.",
    "By 1892 the family was already giving money away.",
])
def test_other_flashback_openers_are_blocked(opener):
    pad = "Trustees lost the vote. " + HOOK
    rep = check_script(script(pad, opener), YEAR)
    assert any("backstory" in p for p in rep.problems), opener


def test_channel_intro_is_blocked():
    rep = check_script(script("Welcome back to the channel, today we look at Tata."), YEAR)
    assert len(rep.problems) == 1 and "channel intro" in rep.problems[0] and "line 1 (0:00)" in rep.problems[0]


def test_late_intro_words_are_not_flagged():
    filler = " ".join(["word"] * 40)          # 16 s
    rep = check_script(script(filler, "Subscribe if you want the sources."), YEAR)
    assert rep.problems == []


def test_weak_hook_warns_but_does_not_block():
    rep = check_script(script("This is a video about a company and some things that happened."), YEAR)
    assert rep.problems == []
    assert any("WEAK" in n for n in rep.notes)


def test_strong_hook_is_noted_without_blocking():
    rep = check_script(script(HOOK), YEAR)
    assert rep.problems == [] and len(rep.notes) == 1 and "hook scores" in rep.notes[0]


def test_spoken_form_sets_the_timing():
    # text is short, but spoken is 24 words: the next line still starts at 0:09
    s = script("Trustees lost.", "In 1868, Jamsetji Tata founds the business.", spoken={1: HOOK})
    assert any("line 2 (0:09)" in p for p in check_script(s, YEAR).problems)


def _episode(cfg, lines):
    ep = Episode.create(cfg, "tata-hook")
    (ep.folder / "script.json").write_text(json.dumps(lines))
    ep.advance("researched")
    return ep


def test_gate_1_refuses_a_script_with_early_backstory(cfg):
    ep = _episode(cfg, script(HOOK, "Years ago, a founder gave it all away."))
    with pytest.raises(EpisodeError, match="hook check failed"):
        ep.approve(1)
    assert "1" not in ep._d["approvals"]


def test_gate_1_passes_a_clean_script(cfg):
    ep = _episode(cfg, script(HOOK, "That is the question this film answers."))
    ep.approve(1)
    ep.advance("script_approved")
    assert ep.state == "script_approved"


def test_cli_exit_codes(cfg, capsys):
    cfgfile = cfg.config_dir / "config.toml"
    cfgfile.parent.mkdir(parents=True, exist_ok=True)
    cfgfile.write_text(f'episodes_dir = "{cfg.episodes_dir}"\nplugin_dir = "{cfg.plugin_dir}"\n'
                       f'cinematic_python = "{cfg.cinematic_python}"\n')
    ep = _episode(cfg, script(HOOK, "Years ago, a founder gave it all away."))
    assert main(["--episode", ep.folder.name, "--config", str(cfgfile)]) == 1
    assert "backstory" in capsys.readouterr().out
    (ep.folder / "script.json").write_text(json.dumps(script(HOOK, "That is the question.")))
    assert main(["--episode", ep.folder.name, "--config", str(cfgfile)]) == 0
    assert main(["--episode", "no-such-episode", "--config", str(cfgfile)]) == 2
