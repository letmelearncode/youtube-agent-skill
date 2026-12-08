import json
import stat
from unittest.mock import Mock

import pytest

from pipeline.episode import Episode, EpisodeError
from pipeline.youtube import auth, upload

CHAPTERS = "0:00 Intro\n0:30 The deal\n1:15 The catch"
CREDITS = "Images: Wikimedia Commons (CC BY 4.0)"


def _ready(cfg, voice="owner"):
    ep = Episode.create(cfg, "jio-400m")
    if voice != "owner":
        ep.set_voice(voice)
    files = {
        "out/final.mp4": "video", "out/thumbnail.jpg": "jpg", "out/captions.srt": "srt",
        "meta/title.txt": "Jio at 400M",
        "meta/description.md": f"Hook line.\n\n{CHAPTERS}\n\n{CREDITS}\n",
        "meta/chapters.txt": CHAPTERS, "meta/tags.txt": "jio\ntelecom",
        "film/credits.md": CREDITS,
    }
    for rel, text in files.items():
        p = ep.folder / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    ep._d["state"] = "ready_to_upload"
    ep._save()
    return ep


def _client():
    client = Mock()
    client.videos.return_value.insert.return_value.next_chunk.return_value = (
        None, {"id": "abcdefghijk"})
    return client


def _no_publish_at(obj):
    if isinstance(obj, dict):
        assert "publishAt" not in obj
        for v in obj.values():
            _no_publish_at(v)


def test_body_always_private(cfg):
    ep = _ready(cfg)
    b = upload.body(ep)
    assert b["status"]["privacyStatus"] == "private"
    assert b["status"]["selfDeclaredMadeForKids"] is False
    assert b["snippet"] == {"title": "Jio at 400M", "description": ep.meta("description.md"),
                            "tags": ["jio", "telecom"], "categoryId": "27",
                            # the one change profiles make to the default body (profiles spec §1, §5.5)
                            "defaultLanguage": "en", "defaultAudioLanguage": "en"}
    assert CREDITS in b["snippet"]["description"]
    _no_publish_at(b)


def test_body_synthetic_follows_voice(cfg):
    assert upload.body(_ready(cfg))["status"]["containsSyntheticMedia"] is False
    clone_cfg = cfg.__class__(**{**cfg.__dict__, "episodes_dir": cfg.episodes_dir / "b"})
    assert upload.body(_ready(clone_cfg, "clone"))["status"]["containsSyntheticMedia"] is True


def test_live_refused_until_audited(cfg):
    ep = _ready(cfg)
    client = _client()
    with pytest.raises(EpisodeError, match="upload by hand from UPLOAD.md until the audit is approved"):
        upload.run(ep, cfg, live=True, client=client)
    assert client.mock_calls == []
    assert ep.state == "ready_to_upload"


def test_live_refused_when_audited_is_string_false(cfg):
    ep = _ready(cfg)
    cfg.api_audited = "false"  # config.py's bool() would coerce this to True upstream
    client = _client()
    with pytest.raises(EpisodeError, match="until the audit is approved"):
        upload.run(ep, cfg, live=True, client=client)
    assert client.mock_calls == []


def test_dry_run_makes_no_client_calls(cfg, capsys):
    ep = _ready(cfg)
    client = Mock()
    assert upload.run(ep, cfg, client=client) is None
    assert client.mock_calls == []
    out = capsys.readouterr().out
    assert '"privacyStatus": "private"' in out
    for name in ("final.mp4", "thumbnail.jpg", "captions.srt"):
        assert name in out
    assert ep.state == "ready_to_upload"


def test_live_uploads_links_and_advances(cfg):
    cfg.api_audited = True
    ep = _ready(cfg)
    client = _client()
    assert upload.run(ep, cfg, live=True, client=client) == "abcdefghijk"
    assert ep.state == "uploaded_private"
    assert ep.video_id == "abcdefghijk"
    insert = client.videos.return_value.insert.call_args.kwargs
    assert insert["part"] == "snippet,status"
    assert insert["body"] == upload.body(ep)
    assert insert["media_body"].resumable()
    assert client.thumbnails.return_value.set.call_args.kwargs["videoId"] == "abcdefghijk"
    cap = client.captions.return_value.insert.call_args.kwargs
    assert cap["body"] == {"snippet": {"videoId": "abcdefghijk", "language": "en",
                                       "name": "English"}}


def test_live_refuses_wrong_state_and_lists_problems(cfg):
    cfg.api_audited = True
    ep = _ready(cfg)
    (ep.folder / "out" / "captions.srt").unlink()
    client = _client()
    with pytest.raises(EpisodeError, match="captions.srt"):
        upload.run(ep, cfg, live=True, client=client)
    ep2 = Episode.create(cfg, "early")
    with pytest.raises(EpisodeError, match="ready_to_upload"):
        upload.run(ep2, cfg, live=True, client=client)
    assert client.mock_calls == []


def test_live_keeps_link_if_thumbnail_fails(cfg):
    cfg.api_audited = True
    ep = _ready(cfg)
    client = _client()
    client.thumbnails.return_value.set.return_value.execute.side_effect = RuntimeError("boom")
    with pytest.raises(RuntimeError):
        upload.run(ep, cfg, live=True, client=client)
    assert ep.video_id == "abcdefghijk" and ep.state == "uploaded_private"


def test_token_written_0600_from_creation(cfg):
    auth.write_token(cfg, '{"token": "t"}')
    path = cfg.config_dir / "token.json"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert json.loads(path.read_text()) == {"token": "t"}
    auth.write_token(cfg, '{"token": "u"}')
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert not list(cfg.config_dir.glob("*.tmp"))


def test_credentials_without_token_names_the_fix(cfg):
    with pytest.raises(auth.AuthError, match="python -m pipeline.youtube.auth"):
        auth.credentials(cfg)


def test_scopes_verbatim():
    assert auth.SCOPES == [
        "https://www.googleapis.com/auth/youtube.upload",
        "https://www.googleapis.com/auth/youtube.readonly",
        "https://www.googleapis.com/auth/yt-analytics.readonly",
        "https://www.googleapis.com/auth/youtube.force-ssl"]


def test_live_refused_end_to_end_with_string_false_in_config_file(cfg, tmp_path):
    from pipeline.config import load_config
    conf = tmp_path / "config.toml"
    conf.write_text('api_audited = "false"\n')
    loaded = load_config(conf)
    loaded.episodes_dir, loaded.config_dir = cfg.episodes_dir, cfg.config_dir
    ep = _ready(loaded)
    client = _client()
    with pytest.raises(EpisodeError, match="until the audit is approved"):
        upload.run(ep, loaded, live=True, client=client)
    assert client.mock_calls == []
