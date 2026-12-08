"""Gemini TTS for one take: the --cmd backend for the cinematic plugin's tts_say.py.

    tts_say.py --project <ep>/film \
      --cmd '<py> -m pipeline.voice.gemini_tts --voice Sadaltager {txt} {out}'

{txt} holds the take's spoken lines, one per paragraph (blank line between). {out} is the WAV to
write. By default (--mode take), all lines of a take are sent in a single Interactions API call
with per-line speech_metadata.style annotations (derived from each line's narrative beat) so
pitch and pacing flow naturally across the take. Pass --mode line for one API call per line
joined by fixed silence if split_takes.py needs harder boundaries.

Optional per-paragraph overrides inside {txt}:
  [beat: tension] ...    select a preset beat (hook/turn/tension/numbers/contrast/insight/close/narration)
  [style: ...] ...       pass an explicit speech_metadata.style for that paragraph

Pass --presentation (documentary, explainer, storytelling, short, tutorial, news, or any custom
style string) and optional --script <script.json> to resolve episode/take/line mood, tone,
language, and visual cues without embedding control text inside spoken dialogue.

The key comes from env GEMINI_API_KEY or <config_dir>/gemini.key and is never printed.
A Gemini voice is synthetic: after every take succeeds, set the episode's voice to "clone"
(`python -m pipeline.episode voice <slug> clone`) so the upload declares synthetic content.
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
VOICES_URL = "https://generativelanguage.googleapis.com/v1beta/voices"
MODEL = "gemini-3.8-flash-tts"
# The default language pack's name (pipeline.profile); its locale and accent come from the pack.
DEFAULT_LANGUAGE = "en-IN"
RATE = 24000  # unary responses are 24 kHz mono 16-bit WAV

DEFAULT_PRESENTATION = "documentary"

# Functional contour per beat used when composing custom presentation strings dynamically.
BEAT_ROLES: dict[str, str] = {
    "hook": "engaged opening energy with subtle rising pitch inflection on questions",
    "turn": "inquisitive lean-in energy with rising inflection into the central question",
    "tension": "lower, serious pitch register with subtle gravity on stakes",
    "numbers": "crisp articulation with slight lift before key figures",
    "contrast": "expressive pitch contrast between opposing facts without abrupt stops",
    "insight": "grounded realization with confident downward cadence on the takeaway",
    "close": "open conversational warmth with inviting inflection on the closing call",
    "narration": "smooth connected phrasing with natural clause-to-clause pitch movement",
}

# Built-in presentation profiles; documentary preserves strict steady documentary pacing.
PRESENTATIONS: dict[str, dict[str, str]] = {
    "documentary": {
        "hook": (
            "smooth, engaged storytelling tone at a consistent documentary pace, "
            "warm mid-high energy with gentle rising pitch inflection on questions"
        ),
        "turn": (
            "smooth, conversational and inquisitive at a consistent documentary pace, "
            "slight lean-in energy with rising pitch inflection into the central question"
        ),
        "tension": (
            "smooth lower pitch register at a consistent documentary pace, "
            "serious lean-in investigative tone with subtle gravity"
        ),
        "numbers": (
            "smooth, clear articulation at a consistent documentary pace, "
            "subtle pitch lift before key figures so numbers land cleanly"
        ),
        "contrast": (
            "smooth, slightly skeptical inflection at a consistent documentary pace, "
            "expressive pitch contrast between opposing facts without abrupt stops"
        ),
        "insight": (
            "smooth, warm, confident realization at a consistent documentary pace, "
            "grounded downward cadence on the takeaway"
        ),
        "close": (
            "smooth, warm, open conversational tone at a consistent documentary pace, "
            "inviting rising inflection on the final question"
        ),
        "narration": (
            "smooth, warm documentary storyteller at a consistent documentary pace, "
            "natural pitch variation across clauses and connected flow"
        ),
    },
    "explainer": {
        "hook": "bright, curious presenter tone at a brisk, clear explainer pace with inviting lift on questions",
        "turn": "engaged, conversational pivot at a crisp explainer pace with clear rising inflection",
        "tension": "focused, earnest tone at a crisp explainer pace highlighting why the problem matters",
        "numbers": "crisp, upbeat articulation at a clean explainer pace emphasizing key metrics",
        "contrast": "lively, eyebrow-raised contrast at a crisp explainer pace separating opposing points",
        "insight": "warm, rewarding aha-moment tone at a crisp explainer pace landing the takeaway",
        "close": "friendly, encouraging conversational tone at a crisp explainer pace",
        "narration": "clear, engaging educational tone at a crisp explainer pace with smooth flow",
    },
    "storytelling": {
        "hook": "intimate, evocative storyteller voice drawing the listener in with rich dynamic warmth",
        "turn": "reflective, curious narrative shift opening the central mystery",
        "tension": "hushed, dramatic storytelling register holding suspense across clauses",
        "numbers": "measured, grounded storytelling clarity letting concrete scale sink in",
        "contrast": "expressive dramatic turn contrasting expectation against reality",
        "insight": "resonant, reflective storytelling cadence settling into emotional truth",
        "close": "lingering, personal closing warmth leaving room for reflection",
        "narration": "warm, cinematic storytelling flow with expressive contour and unhurried breathing",
    },
    "short": {
        "hook": "punchy, high-energy opening delivery with immediate urgency and tight rhythm",
        "turn": "snappy pattern-interrupt inflection pulling attention to the pivot",
        "tension": "urgent, tightly focused intensity with sharp vocal edge",
        "numbers": "crisp, fast-landing emphasis so headline stats hit immediately",
        "contrast": "sharp, expressive emphasis snapping cleanly onto the reversal",
        "insight": "decisive, punchy mic-drop cadence sealing the payoff",
        "close": "energetic, direct callout inviting quick response",
        "narration": "tight, high-retention modern pace with crisp forward momentum",
    },
    "tutorial": {
        "hook": "friendly, approachable instructor tone setting a clear goal at a relaxed pace",
        "turn": "helpful, guiding question tone framing the next step clearly",
        "tension": "calm, reassuring caution highlighting common pitfalls without alarm",
        "numbers": "steady, deliberate articulation so specs and values are easy to follow",
        "contrast": "patient side-by-side comparison at an unhurried instructional pace",
        "insight": "encouraging confirmation summarizing what worked and why",
        "close": "warm, supportive wrap-up inviting hands-on practice",
        "narration": "calm, patient step-by-step instructional delivery with clear phrasing",
    },
    "news": {
        "hook": "crisp, authoritative broadcast anchor tone opening with clear urgency",
        "turn": "composed, analytical broadcast shift framing the core issue",
        "tension": "sober, steady newsroom register reporting risk and disruption objectively",
        "numbers": "precise, neutral broadcast diction giving figures clean weight",
        "contrast": "measured, balanced counterpoint noting competing claims calmly",
        "insight": "authoritative, matter-of-fact summary anchoring the conclusion",
        "close": "composed, direct broadcast sign-off",
        "narration": "steady, objective broadcast journalism pace with clean articulation",
    },
}
BEAT_STYLES: dict[str, str] = PRESENTATIONS[DEFAULT_PRESENTATION]
STYLE = BEAT_STYLES["narration"]

SMOOTH_STUDIO_FILTER = (
    "highpass=f=65,"
    "lowpass=f=10500,"
    "equalizer=f=130:t=q:w=1.0:g=2.5,"
    "equalizer=f=290:t=q:w=1.3:g=-2.0,"
    "equalizer=f=3200:t=q:w=1.4:g=-1.5,"
    "acompressor=threshold=-20dB:ratio=2.2:attack=25:release=250:knee=6:makeup=1.5"
)

_DIRECTIVE_RE = re.compile(r"^\s*\[(beat|style)\s*:\s*([^\]]+)\]\s*(.+)$", re.DOTALL | re.IGNORECASE)
_CONTRAST_OPENERS = (
    "but ",
    "however",
    "yet ",
    "instead",
    "on the other hand",
    "here is the thing",
    "the catch",
    "the problem",
    "look at ",
    "compare ",
    "unlike ",
    "despite ",
    "actually",
    "in reality",
    "except ",
    "only ",
)
_CONTRAST_RE = re.compile(
    r"\b(?:more|less|higher|lower|faster|slower|worse|better)\s+than\b"
    r"|\brather\s+than\b|\bas\s+opposed\s+to\b|,\s*notice,",
    re.IGNORECASE,
)
_INSIGHT_OPENERS = (
    "that is the answer",
    "so here is the answer",
    "that is why",
    "the takeaway",
    "the lesson",
    "the bottom line",
    "bottom line",
    "in short",
    "this proves",
    "the real test",
    "so hold that",
)
_TENSION_RE = re.compile(
    r"\b(?:crisis|crash(?:es|ed|ing)?|collapse[ds]?|danger|threat|warning|risk[sy]?|"
    r"trap|failure|fail(?:ed|ing|s)?|shut(?:ting)?|kill(?:ed|ing|s)?|"
    r"plummet(?:ed|s|ing)?|urgent|critical|alarm|alleged)\b",
    re.IGNORECASE,
)
_VISUAL_TENSION_RE = re.compile(
    r"\b(?:warning|alarm|red|alert|danger|crash|error|dark|flashes|storm)\b",
    re.IGNORECASE,
)
_NUMBER_RE = re.compile(
    r"(?:[\u0966-\u096F]+|\b(?:\d+|percent|crore|lakh|rupees?|dollars?|euros?|thousand|million|billion|trillion|"
    r"hundred|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|double|triple)\b|[$%€£₹])",
    re.IGNORECASE,
)


def _config_dir() -> Path:
    return Path(os.environ.get("YT_PIPELINE_CONFIG_DIR", "~/.config/yt-pipeline")).expanduser()


def api_key() -> str:
    """Resolve Gemini API key from env GEMINI_API_KEY or <config_dir>/gemini.key."""
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        f = _config_dir() / "gemini.key"
        key = f.read_text().strip() if f.is_file() else ""
    if not key:
        sys.exit("no Gemini key: set GEMINI_API_KEY or write it to ~/.config/yt-pipeline/gemini.key")
    return key


def default_voice() -> str:
    """Resolve default voice from <config_dir>/gemini.voice, else Charon."""
    f = _config_dir() / "gemini.voice"
    if f.is_file():
        v = f.read_text().strip()
        if v:
            return v
    return "Charon"


def design_voice(
    prompt: str,
    key: str,
    language: str = DEFAULT_LANGUAGE,
    display_name: str = "YT Pipeline Narrator",
    model: str = MODEL,
) -> str:
    """Create and persist a prompted Voice Design voice via /v1beta/voices -> voice_... ID."""
    body = {
        "store": True,
        "voice": {
            "model": model,
            "type": "prompted",
            "display_name": display_name,
            "language_code": language,
            "prompted": {"input": prompt},
        },
    }
    req = urllib.request.Request(
        VOICES_URL,
        data=json.dumps(body).encode(),
        method="POST",
        headers={"x-goog-api-key": key, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        data = json.load(r)
    vid = data.get("id", "")
    if not vid:
        sys.exit(f"Gemini Voice Design returned no id: {json.dumps(data)[:300]}")
    return vid


def parse_paragraph(raw: str) -> tuple[str | None, str | None, str]:
    """Extract optional leading [beat: ...] or [style: ...] directive from a paragraph."""
    cleaned = raw.strip().replace("\n", " ")
    m = _DIRECTIVE_RE.match(cleaned)
    if not m:
        return None, None, cleaned
    kind, val, body = m.group(1).lower(), m.group(2).strip(), m.group(3).strip()
    if kind == "beat":
        return val.lower(), None, body
    return None, val, body


def _take_baseline(take_name: str) -> str:
    name = take_name.lower()
    if any(k in name for k in ("close", "outro", "ending", "cta")):
        return "close"
    if any(k in name for k in ("hook", "intro", "cold_open", "teaser")):
        return "hook"
    if any(k in name for k in ("payoff", "verdict", "answer", "takeaway", "conclusion", "summary")):
        return "insight"
    if any(
        k in name
        for k in ("scare", "fight", "trap", "risk", "crisis", "warning", "problem", "conflict", "danger", "stakes")
    ):
        return "tension"
    return "narration"


def classify_beat(
    text: str,
    take_name: str = "",
    index: int = 0,
    total: int = 1,
    *,
    on_screen: str = "",
    has_hero: bool = False,
) -> str:
    """Pick a domain-agnostic narrative beat from text structure, take role, and visual cues."""
    base = _take_baseline(take_name)
    low = text.strip().lower()

    if base == "close":
        return "close"
    if "?" in text:
        return "hook" if base == "hook" else "turn"
    if any(low.startswith(p) for p in _INSIGHT_OPENERS):
        return "insight"
    if any(low.startswith(p) for p in _CONTRAST_OPENERS) or _CONTRAST_RE.search(text):
        return "contrast"
    if base == "hook" and index == 0:
        return "hook"
    if has_hero and base != "tension":
        return "numbers"
    if _TENSION_RE.search(text) or (on_screen and _VISUAL_TENSION_RE.search(on_screen)):
        return "tension"
    if base == "tension" and index == 0:
        return "tension"
    if has_hero or _NUMBER_RE.search(text):
        return "numbers"
    if base == "insight":
        return "insight" if index >= max(0, total - 1) else "narration"
    return base


def shape_text(text: str, beat: str, use_tags: bool = True, tight: bool = False) -> str:
    """Insert subtle Gemini-supported pause/breath cues without altering spoken words.

    tight (the "short" presentation): a Short keeps zero drag, so only a colon reveal gets a
    pause; no setup-sentence pause and no breath. The Devanagari danda (। ॥) ends a sentence too."""
    if not use_tags:
        return text
    out = text
    # 1. Pause slightly after a colon reveal so numbers or verdicts land.
    if ": " in out and "<short pause>" not in out:
        out = re.sub(r":\s+", ": <short pause> ", out, count=1)

    if tight:
        return out

    # 2. Pause after a short punchy setup sentence (e.g. "Here is the thing. ...").
    if "<short pause>" not in out:
        m = re.match(r"^([^.!?।॥]{4,32}[.!?।॥])\s+(\S.*)$", out)
        if m:
            out = f"{m.group(1)} <short pause> {m.group(2)}"

    # 3. On long multi-clause lines, add a natural mid-line breath at punctuation.
    words = out.split()
    if len(words) >= 18 and "<breath>" not in out and "<short pause>" not in out:
        mid = len(out) // 2
        best_pos = -1
        for sep in ("; ", " — ", ", "):
            idx = out.find(sep, max(0, mid - 25), min(len(out), mid + 25))
            if idx != -1:
                best_pos = idx + len(sep)
                break
        if best_pos != -1:
            out = out[:best_pos] + "<breath> " + out[best_pos:]

    return out


def _resolve_presentation_beat(presentation: str, beat: str) -> str:
    """Resolve a beat style from built-in PRESENTATIONS or compose one for a custom style string."""
    key = (presentation or DEFAULT_PRESENTATION).strip().lower()
    if key in PRESENTATIONS:
        table = PRESENTATIONS[key]
        return table.get(beat, table["narration"])
    role = BEAT_ROLES.get(beat, BEAT_ROLES["narration"])
    return f"{presentation.strip()}, {role}"


def _find_script_path(
    explicit: Path | None = None,
    txt_path: Path | None = None,
    out_path: Path | None = None,
) -> Path | None:
    """Locate script.json from explicit --script, YT_PIPELINE_SCRIPT env, or nearby directories."""
    if explicit is not None:
        return explicit if explicit.is_file() else sys.exit(f"missing script file: {explicit}")
    env_path = os.environ.get("YT_PIPELINE_SCRIPT", "").strip()
    if env_path:
        p = Path(env_path).expanduser()
        if p.is_file():
            return p
    for base in (txt_path, out_path):
        if base is None:
            continue
        for parent in (base.parent, base.parent.parent, base.parent.parent.parent):
            candidate = parent / "script.json"
            if candidate.is_file():
                return candidate
    return None


def load_script_context(script_path: Path | None, take_name: str = "") -> dict:
    """Load optional presentation, tone, language, on_screen, and line metadata from script.json."""
    if script_path is None or not script_path.is_file():
        return {}
    data = json.loads(script_path.read_text())
    ctx: dict = {
        "presentation": (data.get("presentation") or data.get("format") or "").strip(),
        "tone": (data.get("tone") or data.get("voice_direction") or data.get("mood") or "").strip(),
        "language": (data.get("language") or "").strip(),
        "on_screen": "",
        "take_tone": "",
        "take_beat": "",
        "take_style": "",
        "lines": [],
    }
    for take in data.get("takes", []):
        if take.get("take") == take_name:
            ctx["on_screen"] = (take.get("on_screen") or "").strip()
            ctx["take_tone"] = (take.get("tone") or take.get("mood") or take.get("emotion") or "").strip()
            ctx["take_beat"] = (take.get("beat") or "").strip().lower()
            ctx["take_style"] = (take.get("style") or "").strip()
            ctx["lines"] = list(take.get("lines", []))
            break
    return ctx


def _match_line_meta(clean_text: str, idx: int, lines_meta: list[dict]) -> dict:
    """Match a parsed paragraph to its script.json line metadata by text or positional index."""
    if not lines_meta:
        return {}
    norm = " ".join(clean_text.split()).lower()
    for row in lines_meta:
        for field in ("spoken", "text"):
            val = " ".join(str(row.get(field, "")).split()).lower()
            if val and val == norm:
                return row
    return lines_meta[idx] if idx < len(lines_meta) else {}


def _compose_style(parts: list[str]) -> str:
    """Join non-empty style descriptors once while preserving order."""
    seen: set[str] = set()
    kept: list[str] = []
    for raw in parts:
        p = raw.strip().rstrip(",")
        if not p:
            continue
        low = p.lower()
        if low in seen:
            continue
        seen.add(low)
        kept.append(p)
    return ", ".join(kept)


def tts_style(language: str) -> str:
    """The style prefix the language pack whose locale is `language` declares; "" with no such pack.

    The accent is the pack's to say (profiles spec §4.2): an unknown locale gets no prefix rather than
    another language's."""
    from pipeline import profile
    want = (language or "").lower()
    for pack in profile.all_packs():
        if isinstance(pack, profile.Pack) and pack.kind == "language" \
                and want in (pack["tts_locale"].lower(), pack["bcp47"].lower()):
            return pack["tts_style"]
    return ""


def episode_locale(episode: str, config: str | None = None) -> str:
    """The TTS locale of an episode's language pack."""
    from pipeline.config import load_config
    from pipeline.episode import Episode
    ep = Episode.load(load_config(Path(config) if config else None), episode)
    return ep.profile().language["tts_locale"]


def build_segments(
    paragraphs: list[str],
    take_name: str = "",
    style_override: str | None = None,
    use_tags: bool = True,
    language: str = DEFAULT_LANGUAGE,
    presentation: str = DEFAULT_PRESENTATION,
    script_context: dict | None = None,
) -> list[dict[str, str]]:
    """Convert raw paragraphs into beat-annotated, prosody-shaped synthesis segments."""
    parsed = [parse_paragraph(p) for p in paragraphs if p.strip()]
    total = len(parsed)
    ctx = script_context or {}
    lines_meta = ctx.get("lines", [])
    global_tone = ctx.get("tone", "")
    take_tone = ctx.get("take_tone", "")
    take_beat = ctx.get("take_beat", "")
    take_style = ctx.get("take_style", "")
    on_screen = ctx.get("on_screen", "")
    accent_prefix = tts_style(language)

    segments: list[dict[str, str]] = []
    for idx, (beat_dir, style_dir, clean) in enumerate(parsed):
        meta = _match_line_meta(clean, idx, lines_meta)
        line_beat = str(meta.get("beat", "")).strip().lower()
        line_style = str(meta.get("style", "")).strip()
        line_tone = str(
            meta.get("tone") or meta.get("mood") or meta.get("emotion") or meta.get("delivery") or ""
        ).strip()
        has_hero = bool(str(meta.get("hero", "")).strip())

        if beat_dir in BEAT_ROLES:
            beat = beat_dir
        elif line_beat in BEAT_ROLES:
            beat = line_beat
        elif take_beat in BEAT_ROLES:
            beat = take_beat
        else:
            beat = classify_beat(clean, take_name, idx, total, on_screen=on_screen, has_hero=has_hero)

        if style_dir or line_style or style_override or take_style:
            style = style_dir or line_style or style_override or take_style
        else:
            base_beat_style = _resolve_presentation_beat(presentation, beat)
            style = _compose_style([accent_prefix, line_tone, take_tone, global_tone, base_beat_style])

        segments.append({
            "beat": beat,
            "style": style,
            "text": shape_text(clean, beat, use_tags=use_tags, tight=presentation == "short"),
        })
    return segments


def compute_tempo_factor(
    lps: float,
    target_lps: float,
    band: float = 0.08,
    min_tempo: float = 0.90,
    max_tempo: float = 1.12,
) -> float:
    """Return a gentle ffmpeg atempo multiplier to pull outlier line speeds toward target_lps."""
    if lps <= 0 or target_lps <= 0:
        return 1.0
    if abs(lps / target_lps - 1.0) <= band:
        return 1.0
    return max(min_tempo, min(max_tempo, target_lps / lps))


def polish_lines(film_dir: Path, smooth_eq: bool = True) -> int:
    """Even out outlier line tempos (via split_report.json) and apply smooth studio EQ."""
    lines_dir = film_dir / "audio" / "lines"
    report_path = lines_dir / "split_report.json"
    if not report_path.is_file():
        sys.exit(f"missing {report_path} (run split_takes.py first)")
    report = json.loads(report_path.read_text())
    rates = sorted(r["lps"] for r in report if r.get("lps", 0) > 0)
    if not rates:
        sys.exit(f"no valid lps measurements in {report_path}")
    target_lps = rates[len(rates) // 2]

    adjusted = 0
    for row in report:
        wav = lines_dir / f"seg{row['id']:02d}.wav"
        if not wav.is_file():
            continue
        tempo = compute_tempo_factor(row["lps"], target_lps)
        filters = []
        if smooth_eq:
            filters.append(SMOOTH_STUDIO_FILTER)
        if abs(tempo - 1.0) >= 0.01:
            filters.append(f"atempo={tempo:.4f}")
            adjusted += 1
        if not filters:
            continue
        tmp_wav = wav.with_name(wav.stem + ".tmp.wav")
        proc = subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(wav), "-af", ",".join(filters),
             "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", str(tmp_wav)],
            capture_output=True, text=True,
        )
        if proc.returncode != 0:
            tmp_wav.unlink(missing_ok=True)
            sys.exit(f"ffmpeg polish failed on {wav.name}: {proc.stderr[-500:]}")
        os.replace(tmp_wav, wav)
    print(f"polished {len(report)} clips (target {target_lps:.2f} l/s, tempo-adjusted {adjusted})")
    return adjusted


def build_request_body(
    segments: list[dict[str, str]],
    voice: str,
    model: str = MODEL,
    language: str = DEFAULT_LANGUAGE,
) -> dict:
    """Build a v1beta/interactions payload with per-segment speech_metadata.style."""
    content = [
        {
            "type": "text",
            "text": seg["text"],
            "annotations": [{"type": "speech_metadata", "style": seg["style"]}],
        }
        for seg in segments
    ]
    speech_cfg: dict[str, str] = {"voice": voice}
    if language:
        speech_cfg["language"] = language
    return {
        "model": model,
        "input": [{"type": "user_input", "content": content}],
        "response_format": {"type": "audio"},
        "generation_config": {"speech_config": [speech_cfg]},
    }


def _decode_audio_chunk(b64_data: str) -> bytes:
    raw = base64.b64decode(b64_data)
    if raw[:4] == b"RIFF":
        with wave.open(io.BytesIO(raw)) as w:
            if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (RATE, 1, 2):
                sys.exit(f"unexpected audio format {w.getparams()}")
            return w.readframes(w.getnframes())
    return raw  # already raw l16 at 24 kHz


def synth_segments(
    segments: list[dict[str, str]],
    voice: str,
    key: str,
    model: str = MODEL,
    tries: int = 4,
    language: str = DEFAULT_LANGUAGE,
) -> bytes:
    """Synthesize one or more beat-annotated segments -> raw 16-bit mono PCM frames at 24 kHz."""
    body = build_request_body(
        segments,
        voice=voice,
        model=model,
        language=language,
    )
    req = urllib.request.Request(
        URL,
        data=json.dumps(body).encode(),
        method="POST",
        headers={"x-goog-api-key": key, "Content-Type": "application/json"},
    )
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                data = json.load(r)
            break
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")[:300]
            if e.code in (429, 500, 503) and attempt < tries - 1:
                time.sleep(2 ** attempt * 3)
                continue
            sys.exit(f"Gemini TTS HTTP {e.code}: {msg}")
        except urllib.error.URLError as e:
            if attempt < tries - 1:
                time.sleep(2 ** attempt * 3)
                continue
            sys.exit(f"Gemini TTS unreachable: {e.reason}")
    audio = [
        c["data"]
        for s in data.get("steps", [])
        if s.get("type") == "model_output"
        for c in s.get("content", [])
        if c.get("type") == "audio" and c.get("data")
    ]
    if not audio:
        sys.exit(f"Gemini TTS returned no audio: {json.dumps(data)[:300]}")
    return b"".join(_decode_audio_chunk(chunk) for chunk in audio)


def synth(
    text: str,
    voice: str,
    style: str,
    key: str,
    model: str = MODEL,
    tries: int = 4,
    language: str = DEFAULT_LANGUAGE,
) -> bytes:
    """One line -> raw 16-bit mono PCM frames at 24 kHz."""
    return synth_segments(
        [{"beat": "narration", "style": style, "text": text}],
        voice=voice,
        key=key,
        model=model,
        tries=tries,
        language=language,
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("txt", nargs="?", type=Path)
    ap.add_argument("out", nargs="?", type=Path)
    ap.add_argument("--voice", default=None, help="prebuilt name or Voice Design ID (default: gemini.voice or Charon)")
    ap.add_argument("--language", default=None,
                    help="BCP-47 locale tag (default: script.json, else the --episode profile's language "
                         "pack, else en-IN)")
    ap.add_argument("--episode", default=None, help="episode slug: take the locale from its profile, and "
                    "record voice = gemini_tts on it after a real synthesis")
    ap.add_argument("--config", default=None, help="config.toml, with --episode")
    ap.add_argument("--presentation", default=None,
                    help="presentation profile (documentary, explainer, storytelling, short, tutorial, news, or custom)")
    ap.add_argument("--script", type=Path, default=None,
                    help="optional script.json path for presentation, tone, on_screen, and line metadata")
    ap.add_argument("--style", default=None, help="override dynamic per-beat style with a single style")
    ap.add_argument("--model", default=MODEL)
    ap.add_argument("--mode", choices=("take", "line"), default="take",
                    help="take = 1 API call per take with per-line styles (default); line = 1 call per line")
    ap.add_argument("--gap-ms", type=int, default=700, help="silence between lines in --mode line")
    ap.add_argument("--no-tags", action="store_true", help="disable automatic <short pause>/<breath> tags")
    ap.add_argument("--dry-run", action="store_true", help="print beat/style modulation plan without API calls")
    ap.add_argument("--polish-film", type=Path, default=None,
                    help="balance outlier line tempos & apply smooth studio EQ in <film>/audio/lines/")
    a = ap.parse_args(argv)

    if a.polish_film is not None:
        polish_lines(a.polish_film)
        return 0
    if a.txt is None or a.out is None:
        ap.error("txt and out are required unless --polish-film is given")

    voice = a.voice or default_voice()
    paragraphs = [p for p in a.txt.read_text().split("\n\n") if p.strip()]
    take_name = a.txt.stem
    script_path = _find_script_path(a.script, a.txt, a.out)
    script_ctx = load_script_context(script_path, take_name=take_name)
    language = a.language if a.language is not None else (
        script_ctx.get("language")
        or (episode_locale(a.episode, a.config) if a.episode else DEFAULT_LANGUAGE))
    presentation = a.presentation or script_ctx.get("presentation") or DEFAULT_PRESENTATION

    segments = build_segments(
        paragraphs,
        take_name=take_name,
        style_override=a.style,
        use_tags=not a.no_tags,
        language=language,
        presentation=presentation,
        script_context=script_ctx,
    )
    if a.dry_run:
        print(
            f"{take_name} ({voice}, lang={language or 'auto'}, pres={presentation}, "
            f"mode={a.mode}, {len(segments)} segments):"
        )
        for idx, seg in enumerate(segments, 1):
            print(f"  {idx:02d}. [{seg['beat']}] {seg['style']}")
            print(f"      {seg['text']}")
        return 0

    key = api_key()
    if a.mode == "take":
        pcm = synth_segments(segments, voice, key, a.model, language=language)
    else:
        gap = b"\x00\x00" * (RATE * a.gap_ms // 1000)
        frames = []
        for i, seg in enumerate(segments):
            if i:
                frames.append(gap)
            frames.append(synth_segments([seg], voice, key, a.model, language=language))
        pcm = b"".join(frames)

    with wave.open(str(a.out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm)
    if a.episode:
        record_voice(a.episode, a.config)
    return 0


def record_voice(episode: str, config: str | None = None) -> None:
    """Mark the episode's voice as gemini_tts, so its uploads disclose synthetic media (genvideo spec §6.1)."""
    from pipeline.config import load_config
    from pipeline.episode import Episode
    ep = Episode.load(load_config(Path(config) if config else None), episode)
    if ep.voice != "gemini_tts":
        ep.set_voice("gemini_tts")
        print(f"{ep.folder.name}: voice = gemini_tts (uploads say it is synthetic)")


if __name__ == "__main__":
    sys.exit(main())
