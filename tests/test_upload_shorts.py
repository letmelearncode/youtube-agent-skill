import json
from unittest.mock import Mock

import pytest

from pipeline.episode import Episode, EpisodeError
from pipeline.youtube import upload_shorts as us


def _ep(cfg, voice="clone", video_id="MAINVIDEO01", n=2):
    ep = Episode.create(cfg, "jio-400m")
    ep.set_voice(voice)
    if video_id:
        ep._d["video_id"] = video_id
        ep._save()
    spec = []
    for i in range(1, n + 1):
        f = ep.folder / "out" / "shorts" / f"short{i}.mp4"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("video")
        spec.append({"file": f"out/shorts/short{i}.mp4", "title": f"Short {i} #Shorts",
                     "description": "Two lines.\n\nFull video: {video_url}"})
    (ep.folder / "meta").mkdir(parents=True, exist_ok=True)
    (ep.folder / us.SPEC).write_text(json.dumps(spec))
    return ep


def _client(ids=("s1", "s2", "s3")):
    client = Mock()
    client.videos.return_value.insert.return_value.next_chunk.side_effect = [(None, {"id": i}) for i in ids]
    return client


def test_body_private_and_links_main_video(cfg):
    ep = _ep(cfg)
    b = us.body(ep, us.load_spec(ep)[0])
    assert b["status"] == {"privacyStatus": "private", "selfDeclaredMadeForKids": False,
                           "containsSyntheticMedia": True}
    assert "https://youtu.be/MAINVIDEO01" in b["snippet"]["description"]
    assert b["snippet"]["tags"] == ["Shorts"] and b["snippet"]["categoryId"] == "27"


def test_dry_run_calls_nothing(cfg, capsys):
    ep = _ep(cfg)
    client = _client()
    assert us.run(ep, cfg, live=False, client=client) == []
    assert client.mock_calls == []
    assert "would upload" in capsys.readouterr().out


def test_live_refused_until_audited(cfg):
    ep = _ep(cfg)
    client = _client()
    with pytest.raises(EpisodeError, match="until the audit is approved"):
        us.run(ep, cfg, live=True, client=client)
    assert client.mock_calls == []


def test_live_needs_main_video_first(cfg):
    cfg.api_audited = True
    ep = _ep(cfg, video_id=None)
    with pytest.raises(EpisodeError, match="main video first"):
        us.run(ep, cfg, live=True, client=_client())


def test_live_uploads_records_and_resumes(cfg):
    cfg.api_audited = True
    ep = _ep(cfg)
    done = us.run(ep, cfg, live=True, client=_client(("s1", "s2")))
    assert [d["video_id"] for d in done] == ["s1", "s2"]
    assert json.loads((ep.folder / us.DONE).read_text()) == done
    again = _client(("never",))
    assert us.run(ep, cfg, live=True, client=again) == done
    again.videos.return_value.insert.assert_not_called()


def test_failure_part_way_keeps_the_first(cfg):
    cfg.api_audited = True
    ep = _ep(cfg)
    client = Mock()
    client.videos.return_value.insert.return_value.next_chunk.side_effect = [(None, {"id": "s1"}), RuntimeError("net")]
    with pytest.raises(RuntimeError):
        us.run(ep, cfg, live=True, client=client)
    assert [d["video_id"] for d in json.loads((ep.folder / us.DONE).read_text())] == ["s1"]


def test_problems_reported(cfg):
    ep = _ep(cfg)
    bad = [{"file": "out/shorts/missing.mp4", "title": "x" * 101, "description": "d"},
           {"file": "out/shorts/short1.mp4", "title": "", "description": "é" * 3000, "tags": "no"}]
    (ep.folder / us.SPEC).write_text(json.dumps(bad))
    with pytest.raises(EpisodeError) as e:
        us.run(ep, cfg)
    msg = str(e.value)
    for part in ("not found", "101 characters", "no title", "6000 bytes", "tags must be a list"):
        assert part in msg


def test_missing_spec(cfg):
    ep = Episode.create(cfg, "jio-400m")
    with pytest.raises(EpisodeError, match="yt-shorts writes it"):
        us.run(ep, cfg)
