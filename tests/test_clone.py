import json
import subprocess
import wave
from pathlib import Path

import pytest

from pipeline.episode import Episode, EpisodeError
from pipeline.voice import clone
from pipeline.youtube import upload

SCRIPT = {"takes": [
    {"take": "T01_open", "lines": [{"id": "L1", "text": "Hi", "spoken": "Hello there."},
                                   {"id": "L2", "text": "Yo", "spoken": "Second line."}]},
    {"take": "T02_close", "lines": [{"id": "L3", "text": "Bye", "spoken": "Goodbye."}]},
]}


@pytest.fixture(scope="module")
def mp3_bytes(tmp_path_factory):
    out = tmp_path_factory.mktemp("mp3") / "tone.mp3"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=0.5",
                    "-ac", "1", "-ar", "22050", "-c:a", "libmp3lame", str(out)], check=True)
    return out.read_bytes()


class FakeResponse:
    def __init__(self, status=200, content=b"", text=""):
        self.status_code, self.content, self.text = status, content, text


class FakeSession:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), []

    def post(self, url, **kw):
        self.calls.append((url, kw))
        return self.responses.pop(0)


@pytest.fixture
def ep(cfg):
    cfg.elevenlabs_voice_id = "voice123"
    cfg.config_dir.mkdir(parents=True)
    (cfg.config_dir / "elevenlabs.key").write_text("sekret-key\n")
    e = Episode.create(cfg, "clone-ep")
    (e.folder / "script.json").write_text(json.dumps(SCRIPT))
    e.advance("researched")
    e.approve(1)
    e.advance("script_approved")
    return e


@pytest.fixture(autouse=True)
def _no_env_key(monkeypatch):
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)


def test_takes_text_joins_spoken():
    assert clone.takes_text(SCRIPT) == {"T01_open": "Hello there.\n\nSecond line.",
                                        "T02_close": "Goodbye."}


def test_refuses_without_voice_id(ep, cfg):
    cfg.elevenlabs_voice_id = None
    session = FakeSession([])
    with pytest.raises(EpisodeError, match="elevenlabs_voice_id"):
        clone.synthesize(ep, cfg, session=session)
    assert session.calls == [] and ep.voice == "owner"


def test_refuses_without_key(ep, cfg):
    (cfg.config_dir / "elevenlabs.key").unlink()
    with pytest.raises(EpisodeError, match="ELEVENLABS_API_KEY"):
        clone.synthesize(ep, cfg, session=FakeSession([]))


def test_refuses_wrong_state(cfg):
    cfg.elevenlabs_voice_id = "v"
    e = Episode.create(cfg, "early")
    with pytest.raises(EpisodeError, match="script_approved"):
        clone.synthesize(e, cfg, session=FakeSession([]))


def test_dry_run_no_http(ep, cfg, capsys):
    session = FakeSession([])
    paths = clone.synthesize(ep, cfg, session=session, dry_run=True)
    out = capsys.readouterr().out
    assert session.calls == []
    assert "T01_open" in out and str(len("Hello there.\n\nSecond line.")) in out
    assert paths == [ep.folder / "film/audio/takes/T01_open.wav",
                     ep.folder / "film/audio/takes/T02_close.wav"]
    assert not (ep.folder / "film").exists() or not any((ep.folder / "film").rglob("*.wav"))
    assert ep.voice == "owner"


def test_sets_voice_clone_after_success(ep, cfg, mp3_bytes):
    session = FakeSession([FakeResponse(content=mp3_bytes), FakeResponse(content=mp3_bytes)])
    paths = clone.synthesize(ep, cfg, session=session)
    assert [p.name for p in paths] == ["T01_open.wav", "T02_close.wav"]
    url, kw = session.calls[0]
    assert url == "https://api.elevenlabs.io/v1/text-to-speech/voice123"
    assert kw["headers"]["xi-api-key"] == "sekret-key"
    assert kw["json"] == {"text": "Hello there.\n\nSecond line.", "model_id": "eleven_multilingual_v2"}
    assert kw["timeout"] > 0
    for p in paths:
        with wave.open(str(p)) as w:
            assert (w.getframerate(), w.getnchannels()) == (48000, 1)
    assert ep.voice == "clone"
    assert Episode.load(cfg, ep.folder.name).voice == "clone"


def test_http_error_is_all_or_nothing(ep, cfg, mp3_bytes):
    session = FakeSession([FakeResponse(content=mp3_bytes),
                           FakeResponse(status=401, text="invalid api key " * 50)])
    with pytest.raises(EpisodeError, match="401") as exc:
        clone.synthesize(ep, cfg, session=session)
    assert "sekret-key" not in str(exc.value) and len(str(exc.value)) < 400
    assert ep.voice == "owner"
    assert not list((ep.folder / "film/audio/takes").glob("*.wav"))


def test_synthetic_flag_after_clone(ep, cfg, mp3_bytes):
    assert upload.body(ep)["status"]["containsSyntheticMedia"] is False
    clone.synthesize(ep, cfg, session=FakeSession([FakeResponse(content=mp3_bytes)] * 2))
    assert upload.body(ep)["status"]["containsSyntheticMedia"] is True


def test_cli_exits_nonzero_one_line(ep, cfg, tmp_path, capsys):
    conf = tmp_path / "c.toml"
    conf.write_text(f'episodes_dir = "{cfg.episodes_dir}"\nconfig_dir = "{cfg.config_dir}"\n')
    assert clone.main(["--config", str(conf), "--episode", "clone-ep"]) == 1
    out = capsys.readouterr().out.strip().splitlines()
    assert len(out) == 1 and "elevenlabs_voice_id" in out[0]
