import json
from pathlib import Path
from unittest.mock import Mock

from pipeline.episode import Episode
from pipeline.youtube import status

FIX = Path(__file__).parent / "fixtures"


def _client(payload):
    client = Mock()
    client.videos.return_value.list.return_value.execute.return_value = payload
    return client


def _uploaded(cfg):
    ep = Episode.create(cfg, "jio-400m")
    ep._d["state"] = "uploaded_private"
    ep._d["video_id"] = "abcdefghijk"
    ep._save()
    return ep


def test_status_public_advances_and_sets_published_at(cfg):
    ep = _uploaded(cfg)
    client = _client(json.loads((FIX / "videos_list_public.json").read_text()))
    assert status.check(ep, client) is True
    assert ep.state == "published"
    assert ep.published_at is not None
    assert Episode.load(cfg, ep.folder.name).state == "published"
    client.videos.return_value.list.assert_called_once_with(part="status", id="abcdefghijk")


def test_status_private_does_not_advance(cfg):
    ep = _uploaded(cfg)
    client = _client(json.loads((FIX / "videos_list_private.json").read_text()))
    assert status.check(ep, client) is False
    assert ep.state == "uploaded_private"
    assert ep.published_at is None


def test_status_missing_video_returns_false(cfg):
    ep = _uploaded(cfg)
    client = _client({"items": []})
    assert status.privacy("abcdefghijk", client) is None
    assert status.check(ep, client) is False
    assert ep.state == "uploaded_private"


def test_status_ignores_episode_not_awaiting_publication(cfg):
    ep = Episode.create(cfg, "other")
    client = Mock()
    assert status.check(ep, client) is False
    client.videos.assert_not_called()
