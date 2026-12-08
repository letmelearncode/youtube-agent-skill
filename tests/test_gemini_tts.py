import base64
import io
import json
import urllib.error
import wave
from pathlib import Path

import pytest

from pipeline.voice import gemini_tts


def _wav_bytes(frames: bytes = b"\x01\x00" * 240, rate: int = 24000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(frames)
    return buf.getvalue()


def _api_response(wav_or_pcm: bytes) -> bytes:
    payload = {
        "steps": [
            {
                "type": "model_output",
                "content": [
                    {"type": "audio", "data": base64.b64encode(wav_or_pcm).decode()}
                ],
            }
        ]
    }
    return json.dumps(payload).encode()


class _FakeHTTPResp:
    def __init__(self, body: bytes):
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class _FakeOpener:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def __call__(self, req, timeout=120):
        self.requests.append(
            {
                "url": req.full_url,
                "headers": dict(req.header_items()),
                "body": json.loads(req.data.decode()),
                "timeout": timeout,
            }
        )
        nxt = self.responses.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return _FakeHTTPResp(nxt)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch, tmp_path):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("YT_PIPELINE_CONFIG_DIR", str(tmp_path / "cfg"))


def test_api_key_reads_env_or_file_without_hardcoded_secret(monkeypatch, tmp_path):
    with pytest.raises(SystemExit, match="no Gemini key"):
        gemini_tts.api_key()

    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "gemini.key").write_text("file-key-123\n")
    assert gemini_tts.api_key() == "file-key-123"

    monkeypatch.setenv("GEMINI_API_KEY", "env-key-456")
    assert gemini_tts.api_key() == "env-key-456"


def test_classify_beat_varies_across_narrative_functions():
    assert gemini_tts.classify_beat("How long before they lose it?", "T01_hook", 2, 3) == "hook"
    assert gemini_tts.classify_beat("Is this a fight with one winner?", "T02_turn", 1, 2) == "turn"
    assert gemini_tts.classify_beat(
        "Here is the thing. That figure published no method.", "T03_scare", 4, 7
    ) == "contrast"
    assert gemini_tts.classify_beat(
        "Blinkit ended September with two thousand seven hundred and fifty-one stores.",
        "T04_machine",
        1,
        6,
    ) == "numbers"
    assert gemini_tts.classify_beat(
        "In October twenty twenty-four, two hundred thousand kiranas shut.", "T03_scare", 1, 7
    ) == "tension"
    assert gemini_tts.classify_beat(
        "Blinkit, notice, charged six hundred and twenty-five. More than the kirana paid.",
        "T08_fight",
        5,
        8,
    ) == "contrast"
    assert gemini_tts.classify_beat(
        "Zepto sold it for five hundred and fourteen.", "T08_fight", 4, 8
    ) == "numbers"
    assert gemini_tts.classify_beat(
        "That is the answer. Not a death, and not a truce. A split.", "T10_payoff", 4, 5
    ) == "insight"
    assert gemini_tts.classify_beat(
        "On the small, daily, on-credit bill, the kirana co-exists.", "T10_payoff", 1, 5
    ) == "narration"
    assert gemini_tts.classify_beat(
        "What do you still buy at your kirana? Tell us in the comments.", "T11_close", 0, 1
    ) == "close"


def test_parse_paragraph_supports_beat_and_style_directives():
    assert gemini_tts.parse_paragraph("[beat: tension] Watch closely.") == (
        "tension",
        None,
        "Watch closely.",
    )
    assert gemini_tts.parse_paragraph("[style: whispered, urgent] Lean in.") == (
        None,
        "whispered, urgent",
        "Lean in.",
    )
    assert gemini_tts.parse_paragraph("Plain line.") == (None, None, "Plain line.")


def test_shape_text_adds_subtle_vocal_cues_without_changing_words():
    raw = "And it was profitable on adjusted EBITDA: one hundred and eighty-four crore rupees."
    shaped = gemini_tts.shape_text(raw, "numbers")
    assert "<short pause>" in shaped
    assert shaped.replace("<short pause> ", "") == raw

    pivot = "Here is the thing. That figure published no method."
    shaped_pivot = gemini_tts.shape_text(pivot, "contrast")
    assert "<short pause>" in shaped_pivot
    assert gemini_tts.shape_text(raw, "numbers", use_tags=False) == raw


def test_build_segments_assigns_distinct_styles_and_honors_overrides():
    paragraphs = [
        "You've heard ten-minute delivery is killing your kirana.",
        "But kiranas still hold ninety-one percent of what India spends on groceries.",
        "How long before they lose it?",
        "[style: whispered, tense] Hold that thought.",
    ]
    segs = gemini_tts.build_segments(paragraphs, take_name="T01_hook")
    assert len(segs) == 4
    styles = [s["style"] for s in segs]
    assert len(set(styles)) >= 3
    assert styles[3] == "whispered, tense"
    assert segs[3]["text"] == "Hold that thought."

    forced = gemini_tts.build_segments(paragraphs, take_name="T01_hook", style_override="flat override")
    assert all(s["style"] == "flat override" for s in forced[:3])
    assert forced[3]["style"] == "whispered, tense"


def test_take_mode_sends_single_request_with_per_segment_styles_and_no_long_pause(
    monkeypatch, tmp_path
):
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "gemini.key").write_text("test-secret\n")

    txt = tmp_path / "T01_hook.txt"
    txt.write_text(
        "You've heard ten-minute delivery is killing your kirana.\n\n"
        "But kiranas still hold ninety-one percent of groceries.\n\n"
        "How long before they lose it?\n"
    )
    out = tmp_path / "T01_hook_raw.wav"

    opener = _FakeOpener([_api_response(_wav_bytes(b"\x02\x00" * 480))])
    monkeypatch.setattr(gemini_tts.urllib.request, "urlopen", opener)

    rc = gemini_tts.main(["--voice", "Sadaltager", str(txt), str(out)])
    assert rc == 0
    assert len(opener.requests) == 1

    req = opener.requests[0]
    content = req["body"]["input"][0]["content"]
    assert len(content) == 3
    assert req["body"]["generation_config"]["speech_config"] == [
        {"voice": "Sadaltager", "language": "en-IN"}
    ]
    assert all("<long pause>" not in c["text"] for c in content)
    styles = [c["annotations"][0]["style"] for c in content]
    assert len(set(styles)) >= 2

    with wave.open(str(out), "rb") as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (24000, 1, 2)
        assert w.getnframes() == 480


def test_line_mode_sends_one_request_per_line_with_silence_gaps(monkeypatch, tmp_path):
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "gemini.key").write_text("test-secret\n")

    txt = tmp_path / "T02_turn.txt"
    txt.write_text(
        "To answer that, we read the filings.\n\n"
        "Is this a fight with one winner?\n"
    )
    out = tmp_path / "T02_turn_raw.wav"

    opener = _FakeOpener(
        [
            _api_response(_wav_bytes(b"\x01\x00" * 100)),
            _api_response(b"\x03\x00" * 100),  # raw PCM path also supported
        ]
    )
    monkeypatch.setattr(gemini_tts.urllib.request, "urlopen", opener)

    rc = gemini_tts.main(
        ["--mode", "line", "--gap-ms", "500", "--voice", "Sadaltager", str(txt), str(out)]
    )
    assert rc == 0
    assert len(opener.requests) == 2

    s0 = opener.requests[0]["body"]["input"][0]["content"][0]["annotations"][0]["style"]
    s1 = opener.requests[1]["body"]["input"][0]["content"][0]["annotations"][0]["style"]
    assert s0 != s1

    expected_frames = 100 + (24000 * 500 // 1000) + 100
    with wave.open(str(out), "rb") as w:
        assert w.getnframes() == expected_frames


def test_dry_run_prints_modulation_plan_without_network(monkeypatch, tmp_path, capsys):
    txt = tmp_path / "T03_scare.txt"
    txt.write_text(
        "Start with the number that made the headlines.\n\n"
        "Here is the thing. That figure published no method.\n"
    )
    out = tmp_path / "T03_scare_raw.wav"

    def _boom(*args, **kwargs):
        raise AssertionError("network must not be called during --dry-run")

    monkeypatch.setattr(gemini_tts.urllib.request, "urlopen", _boom)
    rc = gemini_tts.main(["--dry-run", "--voice", "Sadaltager", str(txt), str(out)])
    assert rc == 0
    assert not out.exists()
    printed = capsys.readouterr().out
    assert "T03_scare" in printed
    assert "contrast" in printed


def test_http_error_retries_and_redacts_key(monkeypatch, tmp_path):
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "gemini.key").write_text("super-secret-xyz\n")

    txt = tmp_path / "T01_hook.txt"
    txt.write_text("How long before they lose it?\n")
    out = tmp_path / "T01_hook_raw.wav"

    err = urllib.error.HTTPError(
        gemini_tts.URL,
        429,
        "Too Many Requests",
        hdrs=None,
        fp=io.BytesIO(b"quota exceeded"),
    )
    opener = _FakeOpener([err, err, err, err])
    monkeypatch.setattr(gemini_tts.urllib.request, "urlopen", opener)
    monkeypatch.setattr(gemini_tts.time, "sleep", lambda _: None)

    with pytest.raises(SystemExit) as exc:
        gemini_tts.main([str(txt), str(out)])
    assert "429" in str(exc.value)
    assert "super-secret-xyz" not in str(exc.value)
    assert len(opener.requests) == 4


def test_default_voice_reads_config_file_and_language_can_be_omitted(tmp_path):
    assert gemini_tts.default_voice() == "Charon"
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    (cfg_dir / "gemini.voice").write_text("voice_custom123\n")
    assert gemini_tts.default_voice() == "voice_custom123"

    body = gemini_tts.build_request_body(
        [{"beat": "narration", "style": "warm", "text": "Hello."}],
        voice="voice_custom123",
        language="",
    )
    assert body["generation_config"]["speech_config"] == [{"voice": "voice_custom123"}]


def test_design_voice_posts_prompted_en_in_voice(monkeypatch):
    payload = json.dumps({"id": "voice_abc999"}).encode()
    opener = _FakeOpener([payload])
    monkeypatch.setattr(gemini_tts.urllib.request, "urlopen", opener)

    vid = gemini_tts.design_voice("Warm Indian narrator.", key="k123", language="en-IN")
    assert vid == "voice_abc999"
    req = opener.requests[0]
    assert req["url"] == gemini_tts.VOICES_URL
    assert req["body"]["voice"]["language_code"] == "en-IN"
    assert req["body"]["voice"]["prompted"]["input"] == "Warm Indian narrator."


def test_beat_styles_lock_pace_and_en_in_accent():
    segs = gemini_tts.build_segments(
        [
            "You've heard ten-minute delivery is killing your kirana.",
            "But kiranas still hold ninety-one percent of groceries.",
            "How long before they lose it?",
        ],
        take_name="T01_hook",
        language="en-IN",
    )
    for seg in segs:
        s_low = seg["style"].lower()
        assert "indian english" in s_low
        assert "consistent documentary pace" in s_low
        assert "upbeat" not in s_low
        assert "rapid" not in s_low


def test_tempo_factor_clamps_outliers_safely():
    assert gemini_tts.compute_tempo_factor(13.5, target_lps=13.5) == 1.0
    assert gemini_tts.compute_tempo_factor(14.0, target_lps=13.5) == 1.0  # within +-8% band
    assert gemini_tts.compute_tempo_factor(18.2, target_lps=13.5) == pytest.approx(0.90)  # slow down, clamped
    assert gemini_tts.compute_tempo_factor(9.6, target_lps=13.5) == pytest.approx(1.12)   # speed up, clamped
    fast = gemini_tts.compute_tempo_factor(16.0, target_lps=13.5)
    assert 0.90 <= fast < 0.96


def test_presentations_produce_distinct_styles_and_custom_presentation_works():
    paragraphs = ["Here is why your battery drains overnight."]
    doc = gemini_tts.build_segments(
        paragraphs, take_name="T01_intro", presentation="documentary", language="en-US"
    )
    short = gemini_tts.build_segments(
        paragraphs, take_name="T01_intro", presentation="short", language="en-US"
    )
    tutorial = gemini_tts.build_segments(
        paragraphs, take_name="T01_intro", presentation="tutorial", language="en-US"
    )
    custom = gemini_tts.build_segments(
        paragraphs,
        take_name="T01_intro",
        presentation="playful late-night satire with dry wit",
        language="en-US",
    )

    assert "documentary" in doc[0]["style"].lower()
    assert "documentary" not in short[0]["style"].lower()
    assert "documentary" not in tutorial[0]["style"].lower()
    assert short[0]["style"] != tutorial[0]["style"]
    assert "playful late-night satire with dry wit" in custom[0]["style"].lower()


def test_classify_beat_generalizes_to_arbitrary_topics_and_visual_cues():
    # Tech tutorial & benchmark script (no kirana vocabulary)
    assert (
        gemini_tts.classify_beat(
            "Wait, is WebAssembly really faster here?", take_name="T01_intro", index=0, total=3
        )
        == "hook"
    )
    assert (
        gemini_tts.classify_beat(
            "However, memory usage doubled under load.", take_name="T03_benchmarks", index=1, total=4
        )
        == "contrast"
    )
    assert (
        gemini_tts.classify_beat(
            "Latency dropped to 14 milliseconds across 8 cores.",
            take_name="T03_benchmarks",
            index=2,
            total=4,
            has_hero=True,
        )
        == "numbers"
    )
    assert (
        gemini_tts.classify_beat(
            "The server crashes silently under concurrent writes.",
            take_name="T02_problem",
            index=0,
            total=2,
            on_screen="Red warning badge flashes over error log.",
        )
        == "tension"
    )
    assert (
        gemini_tts.classify_beat(
            "That is why async queues win for burst traffic.",
            take_name="T05_conclusion",
            index=1,
            total=2,
        )
        == "insight"
    )


def test_script_json_context_resolves_presentation_take_and_line_expression(
    monkeypatch, tmp_path
):
    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "gemini.key").write_text("test-secret\n")

    script_file = tmp_path / "script.json"
    script_file.write_text(
        json.dumps(
            {
                "title": "How Transformers Work",
                "presentation": "explainer",
                "tone": "curious and crisp",
                "language": "en-US",
                "takes": [
                    {
                        "take": "T02_attention",
                        "tone": "building wonder",
                        "on_screen": "Matrix glows as arrows connect words.",
                        "lines": [
                            {
                                "id": 1,
                                "spoken": "Every word looks at every other word.",
                                "tone": "warm and clear",
                                "beat": "narration",
                            },
                            {
                                "id": 2,
                                "spoken": "And that step costs quadratic memory.",
                                "emotion": "cautionary",
                                "hero": "O(N^2)",
                            },
                            {
                                "id": 3,
                                "spoken": "Here is the trick that fixes it.",
                                "style": "whispered excited reveal, lean in close",
                            },
                            {
                                "id": 4,
                                "spoken": "[style: deadpan comedic timing] Mostly magic.",
                                "tone": "serious",
                            },
                        ],
                    }
                ],
            }
        )
    )

    txt = tmp_path / "T02_attention.txt"
    txt.write_text(
        "Every word looks at every other word.\n\n"
        "And that step costs quadratic memory.\n\n"
        "Here is the trick that fixes it.\n\n"
        "[style: deadpan comedic timing] Mostly magic.\n"
    )
    out = tmp_path / "T02_attention_raw.wav"

    opener = _FakeOpener([_api_response(_wav_bytes(b"\x02\x00" * 240))])
    monkeypatch.setattr(gemini_tts.urllib.request, "urlopen", opener)

    rc = gemini_tts.main(
        ["--script", str(script_file), "--voice", "Charon", str(txt), str(out)]
    )
    assert rc == 0
    req = opener.requests[0]["body"]
    assert req["generation_config"]["speech_config"] == [{"voice": "Charon", "language": "en-US"}]
    content = req["input"][0]["content"]
    assert len(content) == 4

    s0 = content[0]["annotations"][0]["style"]
    s1 = content[1]["annotations"][0]["style"]
    s2 = content[2]["annotations"][0]["style"]
    s3 = content[3]["annotations"][0]["style"]

    assert "warm and clear" in s0
    assert "curious and crisp" in s0
    assert "explainer" in s0.lower()
    assert "cautionary" in s1
    assert s2 == "whispered excited reveal, lean in close"  # line style overrides preset/tone
    assert s3 == "deadpan comedic timing"  # inline [style:] wins highest precedence

