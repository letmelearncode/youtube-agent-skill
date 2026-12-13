"""motion2d's drawing engine, driven through its CLI in the motion2d interpreter (skia-python).

The interpreter is $MOTION2D_PYTHON, else the cinematic venv's python. These tests skip when it is
missing or has no skia. Each test works on a copy of templates/motion2d in tmp_path.
"""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
TEMPLATE = REPO / "templates" / "motion2d"
PY = Path(os.environ.get("MOTION2D_PYTHON", "~/claude-folder/.venv-cinematic/bin/python")).expanduser()


def _has_skia() -> bool:
    if not PY.is_file():
        return False
    r = subprocess.run([str(PY), "-c", "import skia, numpy, PIL"], capture_output=True)
    return r.returncode == 0


pytestmark = pytest.mark.skipif(not _has_skia(), reason=f"no skia-python interpreter at {PY}")


def cli(*args, project, timeout=300):
    return subprocess.run([str(PY), "-m", "motion2d.cli", *args, "--project", str(project)],
                          cwd=REPO, capture_output=True, text=True, timeout=timeout)


@pytest.fixture
def project(tmp_path):
    p = tmp_path / "film"
    shutil.copytree(TEMPLATE, p, ignore=shutil.ignore_patterns("out", "sfx_cues.json", "__pycache__", "fonts",
                                                             "build.json"))
    r = cli("prepare", project=p)
    assert r.returncode == 0, r.stdout + r.stderr
    return p


def test_selfcheck_bounds_hold_and_frames_do_not_depend_on_order(project):
    r = cli("selfcheck", "--size", "480x270", project=project)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "order-independent" in r.stdout


def test_lint_is_clean_on_the_template(project):
    r = cli("lint", project=project)
    assert r.returncode == 0, r.stdout + r.stderr


def test_probe_and_strip_write_the_plugin_names(project):
    r = cli("probe", "--times", "1,5.1", "--size", "320x180", project=project)
    assert r.returncode == 0, r.stderr
    assert (project / "out" / "probe" / "t0001.00.png").is_file()
    assert (project / "out" / "probe" / "t0005.10.png").is_file()
    r = cli("strip", "--t0", "4.6", "--t1", "5.6", "--n", "8", "--size", "320x180", project=project)
    assert r.returncode == 0, r.stderr
    assert (project / "out" / "probe" / "strip_004.60_005.60.jpg").is_file()


def _items(project, t, size):
    r = cli("items", "--t", str(t), "--size", size, project=project)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_items_at_reports_screen_rectangles(project):
    d = _items(project, 2.6, "1920x1080")
    assert d["layout"] == "landscape"
    founder = next(i for i in d["items"] if i["id"] == "founder")
    l, t, r, b = founder["rect"]
    assert founder["hero"] and founder["world"] == "mill"
    assert 0 < l < r < 1920 and 0 < t < b <= 1080
    title = [i for i in d["items"] if i["world"] == "hud" and i["kind"] == "text"]
    assert title and title[0]["text"].startswith("THE FOUNDER")
    assert all(i["world"] != "growth" for i in d["items"])


def test_items_scale_with_the_render_size(project):
    a = next(i for i in _items(project, 2.6, "1920x1080")["items"] if i["id"] == "founder")["rect"]
    b = next(i for i in _items(project, 2.6, "960x540")["items"] if i["id"] == "founder")["rect"]
    assert b == pytest.approx([v / 2 for v in a], abs=0.6)


def test_items_inside_a_transition_come_from_both_worlds(project):
    d = _items(project, 5.1, "1920x1080")
    assert {i["world"] for i in d["items"]} >= {"mill", "growth"}
    # a transition counts as moving: no finite speed (null keeps the line strict JSON), not settled
    assert d["screen_speed"] is None and d["settled"] is False


def test_items_take_several_moments_one_line_each(project):
    r = cli("items", "--times", "1,2.6", "--size", "1080x1920", project=project)
    assert r.returncode == 0, r.stderr
    lines = [json.loads(x) for x in r.stdout.splitlines()]
    assert [d["t"] for d in lines] == [1.0, 2.6] and lines[0]["view"] == [0, 0, 1080, 1920]
    assert all(isinstance(d["settled"], bool) for d in lines)


def test_portrait_build_uses_the_portrait_layout(project):
    assert _items(project, 7.0, "1080x1920")["layout"] == "portrait"


def test_texts_include_runtime_strings_and_pass_the_glyph_check(project):
    r = cli("texts", "--check", project=project)
    assert r.returncode == 0, r.stdout + r.stderr
    texts = {t["text"] for t in json.loads(r.stdout)["texts"]}
    assert "₹4,200 cr" in texts               # the counter's landing value, built at runtime
    assert "₹3,400" in texts and "₹0" in texts
    assert "THE FOUNDER WHO BUILT A ₹4,200 CR EMPIRE" in texts


def test_a_missing_glyph_fails_loudly(project):
    scene = (project / "scene.py").read_text()
    (project / "scene.py").write_text(scene.replace('"+250% in 4 years"', '"+250% \\u0d05"'))
    r = cli("texts", "--check", project=project)
    assert r.returncode == 1
    assert "U+0D05" in r.stderr
    r = cli("probe", "--times", "9", "--size", "320x180", project=project)
    assert r.returncode == 1 and "U+0D05" in r.stdout


def test_a_font_that_is_not_installed_is_an_error(project):
    scene = (project / "scene.py").read_text()
    (project / "scene.py").write_text(scene.replace("    film = Film(doc, bg=BG)\n",
                                                    "    film = Film(doc, bg=BG)\n"
                                                    "    film.fonts.bind(\"display\", \"system:No Such Font Sans\")\n"))
    r = cli("probe", "--times", "5.5", "--size", "320x180", project=project)
    assert r.returncode == 2 and "No Such Font Sans" in r.stdout


def test_a_role_without_a_font_file_is_an_error(project):
    (project / "fonts" / "display.ttf").unlink()
    r = cli("probe", "--times", "5.5", "--size", "320x180", project=project)
    assert r.returncode == 2 and "no font for role 'display'" in r.stdout


def test_cues_use_the_plugin_format(project):
    r = cli("cues", project=project)
    assert r.returncode == 0, r.stderr
    doc = json.loads((project / "sfx_cues.json").read_text())
    assert set(doc) == {"duration", "cues", "room_tone"}
    kinds = {c["type"] for c in doc["cues"]}
    assert {"pop", "whoosh"} <= kinds
    assert all(set(c) >= {"type", "t", "gain"} for c in doc["cues"])
    assert [c["t"] for c in doc["cues"]] == sorted(c["t"] for c in doc["cues"])


def test_two_worlds_alive_together_is_a_lint_warning(project):
    scene = (project / "scene.py").read_text()
    (project / "scene.py").write_text(scene.replace(
        '    film.transition(4.8, "iris", a, b, dur=0.6, at=(0.68, 0.45), ring=ACC)\n', ""))
    r = cli("lint", project=project)
    assert r.returncode == 1 and "alive together" in r.stdout


def test_chunked_render_has_every_frame(project):
    out = project / "out" / "span.mp4"
    r = cli("render", "--out", str(out), "--size", "320x180", "--t0", "4", "--t1", "6", "--workers", "2",
            project=project)
    assert r.returncode == 0, r.stdout + r.stderr
    probe = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0",
                            "-show_entries", "stream=nb_read_frames,width,height", "-of", "json", str(out)],
                           capture_output=True, text=True)
    s = json.loads(probe.stdout)["streams"][0]
    assert (s["width"], s["height"], int(s["nb_read_frames"])) == (320, 180, 60)


def test_bench_reports_frame_times(project):
    r = cli("bench", "--size", "640x360", "--every", "30", project=project)
    assert r.returncode == 0, r.stderr
    d = json.loads(r.stdout)
    assert d["frames"] == 10 and d["p95_ms"] > 0
