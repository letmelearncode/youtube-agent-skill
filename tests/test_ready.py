import pytest

from pipeline.episode import Episode
from pipeline.package import ready

CHAPTERS = "0:00 Intro\n0:30 The deal\n1:15 The catch"
CREDITS = "Images: Wikimedia Commons (CC BY 4.0)"


def _full(cfg, voice="owner", **over):
    ep = Episode.create(cfg, "jio-400m")
    if voice != "owner":
        ep.set_voice(voice)
    files = {
        "out/final.mp4": "x", "out/thumbnail.jpg": "x", "out/captions.srt": "x",
        "meta/title.txt": "Jio at 400M",
        "meta/description.md": f"Hook line.\n\n{CHAPTERS}\n\n{CREDITS}\n",
        "meta/chapters.txt": CHAPTERS,
        "meta/tags.txt": "jio\ntelecom",
        "film/credits.md": CREDITS,
    }
    files.update(over)
    for rel, text in files.items():
        p = ep.folder / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    return ep


def test_valid_episode_has_no_problems(cfg):
    assert ready.validate(_full(cfg)) == []


def test_ready_lists_missing_files(cfg):
    ep = Episode.create(cfg, "empty")
    problems = ready.validate(ep)
    for name in ("out/final.mp4", "out/thumbnail.jpg", "out/captions.srt", "meta/title.txt",
                 "meta/description.md", "meta/chapters.txt", "meta/tags.txt", "film/credits.md"):
        assert any(name in p for p in problems), name


def test_title_101_chars_rejected(cfg):
    ep = _full(cfg, **{"meta/title.txt": "a" * 101})
    assert any("title" in p and "101" in p for p in ready.validate(ep))
    ok = _full(cfg.__class__(**{**cfg.__dict__, "episodes_dir": cfg.episodes_dir / "b"}),
               **{"meta/title.txt": "a" * 100})
    assert ready.validate(ok) == []


def test_description_over_5000_bytes_rejected(cfg):
    # 2000 chars but 6000 bytes: a character count would pass.
    desc = f"{CHAPTERS}\n\n{CREDITS}\n" + "é" * 2500
    assert len(desc) < 5000 < len(desc.encode())
    ep = _full(cfg, **{"meta/description.md": desc})
    assert any("description" in p and "bytes" in p for p in ready.validate(ep))


def test_chapters_first_not_zero_rejected(cfg):
    bad = "0:05 Intro\n0:30 The deal\n1:15 The catch"
    ep = _full(cfg, **{"meta/chapters.txt": bad, "meta/description.md": f"{bad}\n\n{CREDITS}"})
    assert any("0:00" in p for p in ready.validate(ep))


def test_chapters_too_few_or_short_rejected(cfg):
    two = "0:00 Intro\n0:30 Deal"
    ep = _full(cfg, **{"meta/chapters.txt": two, "meta/description.md": f"{two}\n\n{CREDITS}"})
    assert any("at least 3" in p for p in ready.validate(ep))
    short = "0:00 Intro\n0:05 Deal\n1:00 End"
    ep2 = _full(cfg.__class__(**{**cfg.__dict__, "episodes_dir": cfg.episodes_dir / "b"}),
                **{"meta/chapters.txt": short, "meta/description.md": f"{short}\n\n{CREDITS}"})
    assert any("10 s" in p for p in ready.validate(ep2))


def test_description_must_contain_chapters_and_credits(cfg):
    ep = _full(cfg, **{"meta/description.md": "Just a hook."})
    problems = ready.validate(ep)
    assert any("chapters block" in p for p in problems)
    assert any("credits block" in p for p in problems)


def test_tags_over_500_chars_rejected(cfg):
    ep = _full(cfg, **{"meta/tags.txt": "\n".join(["t" * 50] * 11)})
    assert any("tags" in p and "500" in p for p in ready.validate(ep))


@pytest.mark.parametrize("voice,expected", [("clone", "Yes"), ("owner", "No")])
def test_checklist_synthetic_line(cfg, voice, expected):
    path = ready.write_checklist(_full(cfg, voice=voice))
    text = path.read_text()
    assert f"Altered or synthetic content: {expected}" in text
    assert "Made for kids: No" in text and "Visibility: Private" in text
    assert f"python -m pipeline.episode link {path.parent.name} <url>" in text
    assert "Category: Education (27)" in text
    assert "Jio at 400M" in text and CHAPTERS in text and "jio, telecom" in text


def test_main_advances_state(cfg, tmp_path, monkeypatch):
    ep = _full(cfg)
    for s in ("researched", "script_approved"):
        if s == "script_approved":
            ep._d["approvals"]["1"] = {}
        ep.advance(s)
    for s in ("narrated", "scene_built", "look_approved", "packaged", "rendered",
              "shorts_rendered", "final_approved"):
        if s == "look_approved":
            ep._d["approvals"]["2"] = {}
        if s == "final_approved":
            ep._d["approvals"]["3"] = {}
        ep.advance(s)
    cfg_file = tmp_path / "c.toml"
    cfg_file.write_text(f'episodes_dir = "{cfg.episodes_dir}"\n')
    assert ready.main(["--config", str(cfg_file), "--episode", "jio-400m"]) == 0
    assert (ep.folder / "UPLOAD.md").is_file()
    assert Episode.load(cfg, "jio-400m").state == "ready_to_upload"


@pytest.mark.parametrize("rel", ["meta/title.txt", "meta/description.md", "meta/chapters.txt",
                                 "meta/tags.txt", "film/credits.md"])
def test_empty_text_file_rejected(cfg, rel):
    ep = _full(cfg, **{rel: ""})
    assert any("empty file" in p and rel in p for p in ready.validate(ep))


def test_empty_chapters_fire_chapter_rules(cfg):
    problems = ready.validate(_full(cfg, **{"meta/chapters.txt": ""}))
    assert any("0:00" in p for p in problems) and any("at least 3" in p for p in problems)
