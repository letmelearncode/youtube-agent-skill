"""motion2d's pure-Python core (no skia): easing, tracks, narration timing, the camera."""
import math

import pytest

from motion2d.core import ease as E
from motion2d.core.camera import Camera
from motion2d.core.timing import Doc, TimingError, layout_of
from motion2d.core.track import Track, lerp, value_at

TIMING = {"total_duration": 10.0, "segments": [
    {"id": 1, "vo": "Meet the founder.", "start": 0.5, "end": 2.0},
    {"id": 2, "vo": "He built a mill, and the mill made money.", "start": 2.0, "end": 6.0},
]}


# ---------------------------------------------------------------- easing
@pytest.mark.parametrize("name", sorted(E.EASES))
def test_every_ease_ends_exactly(name):
    f = E.get(name)
    assert f(0.0) == 0.0 or name == "hold" and f(0.0) == 0.0
    assert f(1.0) == 1.0
    assert f(-5) == f(0.0) and f(7) == f(1.0)


@pytest.mark.parametrize("name", ["linear", "in", "out", "in_out", "out_quint"])
def test_monotone_eases(name):
    f = E.get(name)
    xs = [i / 200 for i in range(201)]
    ys = [f(x) for x in xs]
    assert all(b >= a for a, b in zip(ys, ys[1:]))


def test_back_overshoots_and_unknown_ease_is_an_error():
    assert max(E.out_back(i / 100) for i in range(101)) > 1.0
    with pytest.raises(ValueError, match="unknown ease"):
        E.get("bouncy")


def test_ramp():
    assert E.ramp(1.0, 2.0, 1.0) == 0.0
    assert E.ramp(2.5, 2.0, 1.0) == 0.5
    assert E.ramp(3.5, 2.0, 1.0) == 1.0
    assert E.ramp(2.0, 2.0, 0.0) == 1.0


# ---------------------------------------------------------------- tracks
def test_track_holds_outside_and_hits_keys():
    tr = Track([(1.0, 10.0), (3.0, 30.0, "linear")])
    assert tr.at(0.0) == 10.0
    assert tr.at(1.0) == 10.0
    assert tr.at(2.0) == pytest.approx(20.0)
    assert tr.at(3.0) == 30.0
    assert tr.at(99.0) == 30.0


def test_track_sorts_keys_and_eases_the_segment_into_a_key():
    tr = Track([(2.0, (0.0, 100.0), "in"), (0.0, (0.0, 0.0))])
    assert tr.at(1.0) == pytest.approx((0.0, 100 * E.in_cubic(0.5)))


def test_track_rejects_bad_keys():
    with pytest.raises(ValueError):
        Track([])
    with pytest.raises(ValueError, match="two keys"):
        Track([(1, 0), (1, 2)])
    with pytest.raises(ValueError):
        Track([(1,)])


def test_non_numeric_values_switch_at_the_key():
    tr = Track([(0.0, "idle"), (1.0, "wave", "linear")])
    assert tr.at(0.99) == "idle"
    assert tr.at(1.0) == "wave"
    assert lerp((1, 2), (3, 4, 5), 0.5) == (1, 2)


def test_value_at():
    assert value_at(3, 9.0) == 3
    assert value_at(lambda t: t * 2, 4.0) == 8.0
    assert value_at(Track([(0, 0.0), (1, 1.0, "linear")]), 0.25) == 0.25


# ---------------------------------------------------------------- timing
def test_doc_line_and_word_times(tmp_path):
    doc = Doc(tmp_path, timing=TIMING)
    assert doc.L(2) == 2.0 and doc.E(2) == 6.0
    assert doc.W(2, "he") == pytest.approx(2.04)
    first, second = doc.W(2, "mill"), doc.W(2, "mill", nth=1)
    assert 2.0 < first < second < 6.0
    assert doc.duration == 10.0
    assert doc.speaking(1.0) and not doc.speaking(8.0)


def test_doc_errors_name_the_problem(tmp_path):
    doc = Doc(tmp_path, timing=TIMING)
    with pytest.raises(TimingError, match="'factory'"):
        doc.W(2, "factory")
    with pytest.raises(TimingError, match="no narration line 9"):
        doc.L(9)
    with pytest.raises(TimingError, match="timing.json"):
        Doc(tmp_path)


def test_layout_comes_from_the_size(tmp_path):
    assert layout_of((1920, 1080)) == "landscape"
    assert layout_of((1080, 1920)) == "portrait"
    assert Doc(tmp_path, (540, 960), timing=TIMING).portrait


# ---------------------------------------------------------------- camera
def test_camera_defaults_to_the_design_centre():
    cam = Camera()
    assert cam.state(3.0) == (960.0, 540.0, 1.0, 0.0)
    assert Camera("portrait").state(0) == (540.0, 960.0, 1.0, 0.0)


def test_camera_maps_world_to_screen_at_any_resolution():
    cam = Camera().shot(0, 960, 540, 2.0)
    assert cam.to_screen(0, 1920, 1080, 960, 540) == (960.0, 540.0)
    x, _ = cam.to_screen(0, 3840, 2160, 1060, 540)
    assert x == pytest.approx(1920 + 100 * 2 * 2)
    assert cam.view_rect(0, 1920, 1080) == pytest.approx((480, 270, 1440, 810))


def test_screen_speed_is_zero_when_held_and_positive_in_a_move():
    cam = Camera().shot(0, 960, 540).shot(1.0, 960, 540).shot(2.0, 1960, 540)
    assert cam.screen_speed(0.5) == 0.0
    assert cam.screen_speed(1.5) > 50
    assert cam.screen_speed(5.0) == 0.0


def test_roll_and_zoom_count_in_screen_speed():
    assert Camera().shot(0, 960, 540).shot(1, 960, 540, 1.3).screen_speed(0.5) > 0
    assert Camera().shot(0, 960, 540).shot(1, 960, 540, 1.0, 10).screen_speed(0.5) > 0


def test_hold_keeps_the_framing_until_the_move():
    cam = Camera().shot(0, 0, 0).shot(3.0, 1000, 0, hold=1.0)
    assert cam.state(1.9)[0] == 0.0
    assert 0 < cam.state(2.5)[0] < 1000


def test_camera_rejects_bad_shots_and_lints_rules():
    with pytest.raises(ValueError):
        Camera().shot(0, 0, 0, zoom=0)
    with pytest.raises(ValueError, match="two camera keys"):
        Camera().shot(1, 0, 0).shot(1, 5, 5)
    probs = Camera().shot(0, 0, 0).shot(0.2, 10, 0).shot(1, 0, 0, 2.5).lint(10)
    assert any("apart" in p for p in probs)
    assert any("zoom 2.5" in p for p in probs)
    assert math.isclose(Camera().scale(3840, 1.0), 2.0)
