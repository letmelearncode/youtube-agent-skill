"""Tests for genvideo Phase 3: mocked providers, cache, no-spend, budget caps, QC & rerolls."""
from __future__ import annotations

import base64
import io
import json
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from pipeline.genvideo import GenVideoError, provenance, providers, qc
from tests.genvideo_fixture import SCRIPT


class _Resp:
    def __init__(self, body: bytes):
        self._b = body

    def read(self) -> bytes:
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _png_bytes(w: int = 180, h: int = 320, color=(40, 90, 140)) -> bytes:
    im = Image.new("RGB", (w, h), color)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def _make_valid_portrait_clip(path: Path, dur: float = 2.0, size: str = "180x320") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([
        "ffmpeg", "-v", "error", "-y", "-f", "lavfi",
        "-i", f"testsrc2=size={size}:rate=30:duration={dur}",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an", str(path),
    ], check=True)


# ---------------------------------------------------------------- providers & cache
def test_api_key_reads_env_and_file_without_printing(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(GenVideoError, match="no Gemini key"):
        providers.api_key(tmp_path)
    (tmp_path / "gemini.key").write_text("file-secret-key\n")
    assert providers.api_key(tmp_path) == "file-secret-key"
    monkeypatch.setenv("GEMINI_API_KEY", "env-secret-key")
    assert providers.api_key(tmp_path) == "env-secret-key"


def test_veo_provider_mock_polls_requests_no_audio_and_never_leaks_key(tmp_path):
    calls: list[tuple[str, dict, dict | None]] = []
    tok = "mock-gemini-hdr-999"

    def opener(req):
        body = json.loads(req.data.decode()) if req.data else None
        calls.append((req.full_url, dict(req.headers), body))
        if req.full_url.endswith(":predictLongRunning"):
            return _Resp(json.dumps({"name": "operations/op123"}).encode())
        if req.full_url.endswith("/operations/op123"):
            return _Resp(json.dumps({
                "done": True,
                "response": {"generateVideoResponse": {
                    "generatedSamples": [{"video": {"uri": "https://dl.example/v.mp4"}}]
                }},
            }).encode())
        if req.full_url == "https://dl.example/v.mp4":
            return _Resp(b"FAKE_MP4_BYTES")
        raise AssertionError(f"unexpected url {req.full_url}")

    kf = tmp_path / "kf.png"
    kf.write_bytes(_png_bytes())
    out = tmp_path / "clip.mp4"
    prov = providers.VeoProvider(tok, "veo-3.1-lite", 0.05, opener=opener, sleep=lambda _: None, poll_s=0.1)
    meta = prov.clip("Concrete pier underwater", kf, 8.0, "1080x1920", out)

    assert meta["model"] == "veo-3.1-lite"
    assert out.read_bytes() == b"FAKE_MP4_BYTES"
    assert len(calls) == 3
    init_url, init_hdrs, init_body = calls[0]
    assert "veo-3.1-lite:predictLongRunning" in init_url
    assert init_hdrs.get("X-goog-api-key") == tok
    assert init_body["parameters"]["generateAudio"] is False
    assert init_body["parameters"]["personGeneration"] == "dont_allow"
    assert init_body["parameters"]["aspectRatio"] == "9:16"
    assert "image" in init_body["instances"][0]

    # Failure must never leak the key
    def bad_opener(req):
        raise RuntimeError("network boom")

    bad_prov = providers.VeoProvider(tok, "veo-3.1-lite", 0.05, opener=bad_opener)
    with pytest.raises(GenVideoError) as exc:
        bad_prov.clip("x", None, 8.0, "1080x1920", tmp_path / "fail.mp4")
    assert tok not in str(exc.value)


def test_gemini_still_provider_mock(tmp_path):
    png = _png_bytes()

    def opener(req):
        body = json.loads(req.data.decode())
        assert body["generationConfig"]["responseModalities"] == ["IMAGE"]
        assert body["generationConfig"]["imageConfig"]["aspectRatio"] == "9:16"
        return _Resp(json.dumps({
            "candidates": [{"content": {"parts": [{"inlineData": {"data": base64.b64encode(png).decode()}}]}}]
        }).encode())

    out = tmp_path / "still.png"
    prov = providers.GeminiStillProvider("k", "gemini-image", 0.04, opener=opener)
    assert prov.still("Wide river bridge", "1080x1920", out) == {"model": "gemini-image"}
    assert out.read_bytes() == png


def test_cached_call_enforces_no_spend_cache_hit_and_budget_cap(tmp_path, monkeypatch):
    proj = tmp_path / "film"
    proj.mkdir()
    calls = 0

    def opener(req):
        nonlocal calls
        calls += 1
        return _Resp(json.dumps({
            "candidates": [{"content": {"parts": [{"inlineData": {"data": base64.b64encode(_png_bytes()).decode()}}]}}]
        }).encode())

    prov = providers.GeminiStillProvider("k", "gemini-image", 0.04, opener=opener)

    monkeypatch.setenv("GENVIDEO_NO_SPEND", "1")
    with pytest.raises(providers.SpendRefused, match="GENVIDEO_NO_SPEND=1"):
        providers.cached_call(proj, prov, "still", line=1, prompt="Bridge", size="180x320",
                              out=proj / "a.png", cap_usd=1.0)
    assert calls == 0

    monkeypatch.delenv("GENVIDEO_NO_SPEND")
    r1 = providers.cached_call(proj, prov, "still", line=1, prompt="Bridge", size="180x320",
                               out=proj / "a.png", cap_usd=0.06)
    assert r1["cached"] is False and r1["cost_usd"] == 0.04 and calls == 1
    assert provenance.ledger_total(proj) == 0.04

    # Cache hit skips network and bills $0 even with GENVIDEO_NO_SPEND=1
    monkeypatch.setenv("GENVIDEO_NO_SPEND", "1")
    r2 = providers.cached_call(proj, prov, "still", line=1, prompt="Bridge", size="180x320",
                               out=proj / "b.png", cap_usd=0.06)
    assert r2["cached"] is True and r2["cost_usd"] == 0.0 and calls == 1

    # Different prompt exceeds $0.06 cap ($0.04 + $0.04 = $0.08 > $0.06)
    monkeypatch.delenv("GENVIDEO_NO_SPEND")
    with pytest.raises(providers.SpendRefused, match="over the \\$0.06 cap"):
        providers.cached_call(proj, prov, "still", line=2, prompt="Pier", size="180x320",
                              out=proj / "c.png", cap_usd=0.06)
    assert calls == 1


# ---------------------------------------------------------------- qc & rerolls
def test_qc_check_clip_passes_valid_and_catches_defects(tmp_path):
    good = tmp_path / "good.mp4"
    _make_valid_portrait_clip(good, dur=2.0, size="180x320")
    assert qc.check_clip(good, 2.0, (180, 320)) == []

    wrong_orient = tmp_path / "land.mp4"
    _make_valid_portrait_clip(wrong_orient, dur=2.0, size="320x180")
    assert any("portrait" in p for p in qc.check_clip(wrong_orient, 2.0, (180, 320)))

    too_short = tmp_path / "short.mp4"
    _make_valid_portrait_clip(too_short, dur=1.0, size="180x320")
    assert any("duration" in p for p in qc.check_clip(too_short, 3.0, (180, 320)))

    solid = tmp_path / "black.mp4"
    subprocess.run([
        "ffmpeg", "-v", "error", "-y", "-f", "lavfi",
        "-i", "color=c=black:s=180x320:r=30:d=2.0",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an", str(solid),
    ], check=True)
    probs = qc.check_clip(solid, 2.0, (180, 320))
    assert probs  # caught by dead_band or solid/blank frame


def test_qc_keyframe_gate_and_bounded_rerolls(tmp_path, monkeypatch):
    monkeypatch.delenv("GENVIDEO_NO_SPEND", raising=False)
    proj = tmp_path / "film"
    proj.mkdir()
    dry = providers.DryRunProvider()
    qc.generate_keyframes(proj, SCRIPT, dry, size="180x320", cap_usd=15.0)

    # Unapproved keyframes must block clip generation
    with pytest.raises(GenVideoError, match="keyframes not approved"):
        qc.generate_clips(proj, SCRIPT, i2v_provider=dry, size="180x320", cap_usd=15.0)

    with pytest.raises(GenVideoError, match="owner's own words"):
        qc.approve_keyframes(proj, SCRIPT, owner_words="  ")

    qc.approve_keyframes(proj, SCRIPT, owner_words="keyframes look good, go ahead")
    assert qc.missing_keyframe_approvals(proj, SCRIPT) == []

    # Paid-like stub provider that fails QC on attempt 0 and passes on attempt 1
    class _RerollProvider:
        name = "mock-veo"
        paid = True

        def __init__(self, model: str, fail_until: int = 1):
            self.model = model
            self.fail_until = fail_until
            self.calls = 0

        def cost(self, kind: str, seconds: float = 0.0) -> float:
            return 0.40

        def clip(self, prompt: str, keyframe: Path | None, seconds: float, size: str, out: Path) -> dict:
            self.calls += 1
            if "no camera rigs" not in prompt:
                # Attempt 0: solid black (fails QC)
                subprocess.run([
                    "ffmpeg", "-v", "error", "-y", "-f", "lavfi",
                    "-i", f"color=c=black:s={size}:r=30:d=3.0",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an", str(out),
                ], check=True)
            else:
                _make_valid_portrait_clip(out, dur=3.0, size=size)
            return {"model": self.model}

    p_i2v = _RerollProvider("veo-3.1-lite")
    p_hero = _RerollProvider("veo-3.1-fast")
    out = qc.generate_clips(proj, SCRIPT, i2v_provider=p_i2v, hero_provider=p_hero,
                            size="180x320", cap_usd=15.0, max_rerolls=2, clip_seconds=8.0)
    assert set(out) == {1, 3}
    # Each AI beat ran attempt 0 on i2v (failed black QC) then attempt 1 on hero (passed)
    assert p_i2v.calls == 2 and p_hero.calls == 2
    assert provenance.ledger_total(proj) == pytest.approx(1.60)
    manifest = json.loads((proj / "assets" / "clips" / "manifest.json").read_text())
    assert manifest["1"]["attempts"] == 2 and manifest["1"]["qc_pass"] is True

    # Exhausting max_rerolls=2 stops after 3 total attempts and raises GenVideoError with spend
    proj2 = tmp_path / "film2"
    proj2.mkdir()
    qc.generate_keyframes(proj2, SCRIPT, dry, size="180x320", cap_usd=15.0)
    qc.approve_keyframes(proj2, SCRIPT, owner_words="approved")

    always_bad_calls = 0

    class _BadProvider:
        name = "bad-veo"
        paid = True
        model = "veo-3.1-fast"

        def cost(self, kind: str, seconds: float = 0.0) -> float:
            return 0.50

        def clip(self, prompt: str, keyframe: Path | None, seconds: float, size: str, out: Path) -> dict:
            nonlocal always_bad_calls
            always_bad_calls += 1
            subprocess.run([
                "ffmpeg", "-v", "error", "-y", "-f", "lavfi",
                "-i", f"color=c=black:s={size}:r=30:d=3.0",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-an", str(out),
            ], check=True)
            return {"model": self.model}

    with pytest.raises(GenVideoError, match="failed QC after 3 attempts.*\\$1.50 spent"):
        qc.generate_clips(proj2, SCRIPT, i2v_provider=_BadProvider(), size="180x320",
                          cap_usd=15.0, max_rerolls=2, clip_seconds=8.0)
    assert always_bad_calls == 3


# ---------------------------------------------------------------- attended commands
def _film(tmp_path):
    from tests.genvideo_fixture import make
    film = make(tmp_path / "film", clips=False)
    return film


def test_approval_stores_the_owner_words_and_an_unquoted_file_does_not_count(tmp_path, monkeypatch):
    monkeypatch.delenv("GENVIDEO_NO_SPEND", raising=False)
    proj = tmp_path / "film"
    proj.mkdir()
    qc.generate_keyframes(proj, SCRIPT, providers.DryRunProvider(), size="180x320", cap_usd=15.0)
    out = qc.approve_keyframes(proj, SCRIPT, owner_words="Yes, these keyframes are fine")
    doc = json.loads(out.read_text())
    assert doc["owner_words"] == "Yes, these keyframes are fine"
    assert qc.missing_keyframe_approvals(proj, SCRIPT) == []
    doc.pop("owner_words")
    out.write_text(json.dumps(doc))
    assert qc.missing_keyframe_approvals(proj, SCRIPT)          # hashes alone are not an approval


def test_paid_commands_need_the_confirmed_amount_and_refuse_no_spend(tmp_path, monkeypatch, capsys):
    from pipeline.genvideo.cli import main
    film = _film(tmp_path)
    cfg = tmp_path / "config.toml"
    cfg.write_text(f'config_dir = "{tmp_path}"\n')
    monkeypatch.setenv("GEMINI_API_KEY", "test-not-a-real-key")
    monkeypatch.delenv("GENVIDEO_NO_SPEND", raising=False)
    assert main(["keyframes", "--project", str(film), "--config", str(cfg)]) == 2
    assert "--approved-usd" in capsys.readouterr().err
    monkeypatch.setenv("GENVIDEO_NO_SPEND", "1")
    assert main(["make-clips", "--project", str(film), "--config", str(cfg), "--approved-usd", "5"]) == 2
    assert "GENVIDEO_NO_SPEND" in capsys.readouterr().err


def test_cap_is_the_smaller_of_config_and_confirmed_amount(tmp_path):
    import argparse
    from pipeline.config import load_config
    from pipeline.genvideo.cli import _cap
    cfg = load_config(tmp_path / "none.toml")
    a = argparse.Namespace(provider="gemini", command="keyframes", approved_usd=4.0)
    assert _cap(a, cfg) == 4.0
    a.approved_usd = 40.0
    assert _cap(a, cfg) == cfg.genvideo_cost_cap_usd == 15.0


def test_dryrun_rehearsal_runs_keyframes_approval_and_clips(tmp_path, monkeypatch, capsys):
    from pipeline.genvideo.cli import main
    monkeypatch.delenv("GENVIDEO_NO_SPEND", raising=False)
    film = _film(tmp_path)
    cfg = tmp_path / "config.toml"
    cfg.write_text(f'config_dir = "{tmp_path}"\n')
    common = ["--project", str(film), "--config", str(cfg), "--provider", "dryrun", "--size", "180x320"]
    assert main(["keyframes", *common]) == 0
    assert (film / "out" / "probe" / "keyframes.jpg").is_file()
    assert main(["make-clips", *common]) == 2                       # not approved yet
    assert "not approved" in capsys.readouterr().err
    assert main(["approve-keyframes", "--project", str(film)]) == 2  # no words, no approval
    assert main(["approve-keyframes", "--project", str(film), "--owner-words", "approved, go"]) == 0
    assert main(["make-clips", *common]) == 0
    assert sorted(p.name for p in (film / "assets" / "clips").glob("*.mp4")) == ["1.mp4", "3.mp4"]
    assert not (film / "cost_ledger.jsonl").exists()                # a rehearsal spends nothing
