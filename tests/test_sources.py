import copy
import json
from datetime import date
from pathlib import Path

import pytest

from pipeline.episode import Episode, EpisodeError
from pipeline.sources import SourcesError, parse_sources, unsourced_lines

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture
def sources():
    return parse_sources((FIX / "sources.md").read_text())


@pytest.fixture
def script():
    return json.loads((FIX / "script_claims.json").read_text())


def lines_of(script):
    return [ln for t in script["takes"] for ln in t["lines"]]


def test_parse_sources_format(sources):
    assert sorted(sources) == ["S1", "S2", "S3"]
    s = sources["S1"]
    assert s.title == "Reliance Jio Q4 FY17 results"
    assert s.url == "https://www.ril.com/jio-q4-fy17"
    assert s.accessed == date(2026, 12, 7)
    assert sources["S2"].accessed == date(2026, 12, 6)


def test_malformed_sources_lines_reported():
    text = "# Sources\n- [S1] ok | https://a.example | accessed 2026-12-07\n- [S2] no url here\n- [S3] t | u | accessed 2026-13-45\nstray note\n"
    with pytest.raises(SourcesError) as e:
        parse_sources(text)
    msg = str(e.value)
    assert "line 3" in msg and "line 4" in msg and "line 5" in msg
    assert "line 2" not in msg


def test_duplicate_source_id_reported():
    line = "- [S1] t | https://a.example | accessed 2026-12-07\n"
    with pytest.raises(SourcesError, match="S1"):
        parse_sources(line + line)


def test_digit_line_without_source_flagged(script, sources):
    lines_of(script)[0].pop("sources")
    assert [i for i, _ in unsourced_lines(script, sources)] == [1]


def test_claim_flag_without_source_flagged(script, sources):
    lines_of(script)[2].pop("sources")
    problems = unsourced_lines(script, sources)
    assert [i for i, _ in problems] == [3]
    assert "claim" in problems[0][1]


def test_unknown_source_id_flagged(script, sources):
    lines_of(script)[0]["sources"] = ["S9"]
    problems = unsourced_lines(script, sources)
    assert [i for i, _ in problems] == [1]
    assert "S9" in problems[0][1]


def test_clean_script_passes(script, sources):
    assert unsourced_lines(script, sources) == []
    assert unsourced_lines({"takes": []}, {}) == []


def test_plain_line_needs_no_source(script, sources):
    s = copy.deepcopy(script)
    assert "sources" not in lines_of(s)[1]
    assert unsourced_lines(s, sources) == []


def test_gate1_blocked_by_unsourced(cfg, script):
    ep = Episode.create(cfg, "jio-400m", when=date(2026, 12, 7))
    ep.advance("researched")
    lines_of(script)[0].pop("sources")
    (ep.folder / "script.json").write_text(json.dumps(script))
    (ep.folder / "sources.md").write_text((FIX / "sources.md").read_text())
    with pytest.raises(EpisodeError, match="line 1"):
        ep.approve(1)
    assert "1" not in Episode.load(cfg, ep.folder.name)._d["approvals"]
    lines_of(script)[0]["sources"] = ["S1"]
    (ep.folder / "script.json").write_text(json.dumps(script))
    ep.approve(1)
    assert "1" in Episode.load(cfg, ep.folder.name)._d["approvals"]


def test_gate1_blocked_by_malformed_sources(cfg):
    ep = Episode.create(cfg, "jio-400m", when=date(2026, 12, 7))
    ep.advance("researched")
    (ep.folder / "sources.md").write_text("- [S1] broken\n")
    with pytest.raises(EpisodeError, match="line 1"):
        ep.approve(1)


def test_cli_exit_codes(cfg, script, capsys):
    from pipeline.sources import main
    ep = Episode.create(cfg, "jio-400m", when=date(2026, 12, 7))
    cfgfile = cfg.config_dir / "config.toml"
    cfgfile.parent.mkdir(parents=True)
    cfgfile.write_text(f'episodes_dir = "{cfg.episodes_dir}"\n')
    (ep.folder / "sources.md").write_text((FIX / "sources.md").read_text())
    lines_of(script)[0].pop("sources")
    (ep.folder / "script.json").write_text(json.dumps(script))
    assert main(["--episode", "jio-400m", "--config", str(cfgfile)]) == 1
    assert "line 1" in capsys.readouterr().out
    lines_of(script)[0]["sources"] = ["S1"]
    (ep.folder / "script.json").write_text(json.dumps(script))
    assert main(["--episode", "jio-400m", "--config", str(cfgfile)]) == 0


# -- R27: on-screen (typed) and spoken numbers need a source too ---------------
@pytest.mark.parametrize("field,value", [("typed", "$2.1B RAISED"), ("spoken", "It raised 2.1 billion.")])
def test_number_in_typed_or_spoken_needs_source(script, sources, field, value):
    line = lines_of(script)[1]          # "Nobody believed it would last.": no digit, no claim
    line[field] = value
    problems = unsourced_lines(script, sources)
    assert [i for i, _ in problems] == [2]
    assert field in problems[0][1]
    line["sources"] = ["S1"]
    assert unsourced_lines(script, sources) == []


def test_number_in_hero_is_not_checked(script, sources):
    lines_of(script)[1]["hero"] = "2016"
    assert unsourced_lines(script, sources) == []


def test_typed_number_blocks_gate1(cfg, script):
    ep = Episode.create(cfg, "jio-400m", when=date(2026, 12, 7))
    ep.advance("researched")
    lines_of(script)[1].update(text="Money poured in.", typed="$2.1B RAISED")
    (ep.folder / "script.json").write_text(json.dumps(script))
    (ep.folder / "sources.md").write_text((FIX / "sources.md").read_text())
    with pytest.raises(EpisodeError, match="line 2"):
        ep.approve(1)
    assert "1" not in Episode.load(cfg, ep.folder.name)._d["approvals"]
