# Spec: genvideo, a generative AI video style pack and standalone Shorts pipeline (v2)

Status: DRAFT, revised after review · 2026-12-08 · the §12 items are proposals until the owner
confirms each in the owner's own words · implements the style-pack interface of
`2026-12-08-profiles-spec.md` §4.3 · extends `2026-12-07-content-pipeline-spec.md`

**No engine or pipeline code is written until the owner approves this spec.**

### Revision note (review of 2026-12-08)

The first draft named "Veo 3" without a model tier or rate. It capped spend at $15, but one pass of a
120 s Short on Veo 3 standard costs about $48, because every clip is billed for its full 8 s. This revision:

1. Names the provider tiers (§2): Veo 3.1 Lite by default and Veo 3.1 Fast for hero beats. Rates
   come from a dated table in `pack.toml`, and an owner-approved bake-off picks the default (§10
   phase 3).
2. Estimates cost on billed seconds, caps the number of AI clips per Short, and shows a worked
   budget (§8.2).
3. Generates and reviews a still for every AI beat before any video is paid for (§4, §8.1).
4. Never spends money in the overnight run: `prepare` there uses cached clips only (§4).
5. Requests no audio from the provider and always strips clip audio (§2).
6. Makes the Shorts safe-zone rule a pack setting, so it no longer clashes with motion2d's text kit
   (§4).
7. Uses the provider's own person-generation setting, alongside the name blocklist (§9).
8. Requires the profiles spec to be committed, and amended to scope its AI ban to v1 packs, before
   phase 1 (§1).
9. Reopens §12 as proposals.

## 1. Objective

### What and why

v1 of the pipeline supports `documentary` (the `cinematic-film` plugin's 2D board camera) and,
under `2026-12-08-motion2d-engine-spec.md`, `motion2d` (code-drawn flat vector animation). Both
forbid AI-generated images and video (`2026-12-07-content-pipeline-spec.md` §6d,
`2026-12-08-profiles-spec.md` §1, `2026-12-08-motion2d-engine-spec.md` §1, `skills/yt-week/SKILL.md`).
That rule protects v1 documentary credibility, but it cannot produce high-retention vertical
explainers (up to 180 s, 9:16, FACT RADAR style) that rely on physical realism and rapid visual
proof:

- **Waterline cross-sections** (split above/below-water cutaways showing submerged infrastructure or scale)
- **Grounded site realism** (photorealistic industrial, urban, marine, or engineering environments)
- **Tabletop analogies** (tactile macro object comparisons demonstrating scale or mechanics)
- **Failure physics** (slow-motion structural stress, collapse, thermal/mechanical failure)
- **Shot-synced foley SFX + tension bed**, mastered to `-13.0 LUFS` / `-1.0 dBTP` for mobile speakers,
  paired with tight `gemini-3.8-flash-tts` narration (`--presentation short`) in `en-IN` and `hi-IN`/Hinglish.

This spec adds a third style pack, **`genvideo`**, and **standalone AI Shorts mode** (supporting
15–180 s vertical episodes without requiring a parent 16:9 long-form video). It lifts the v1 "no AI
images" ban **only** when `style == "genvideo"`, while keeping `documentary` and `motion2d`
defaults, rules, and outputs untouched.

### Dependency on profiles spec & branch decoupling

This spec lives on `spec/generative-ai-video-v2` branched directly off `origin/main` (decoupled
from all `motion2d` branches):

- **Profiles (`profiles-spec`):** `youtube-agent-skill/docs/specs/2026-12-08-profiles-spec.md`
  defines `pipeline/profile.py` and `packs/<categories|languages|styles>/`, which are not yet
  merged into `main`. Either `profiles-spec` Phase 1 lands first, or Phase 1 here adds the minimal
  `profile.toml` + `pipeline.profile.load()` contract needed to dispatch style packs cleanly.
  **Before phase 1 starts:** the profiles spec must be committed. It is untracked in the main
  checkout as of 2026-12-08. Its §8 "Never: … use AI images" must also be amended to apply to v1
  packs (`documentary`, `motion2d`) only, with `genvideo` as the one named exception. Otherwise this
  spec contradicts the document it implements.
- **Quality evals (`feat/quality-evals`):** `pipeline/evals/` (`pipeline/evals/audio.py`,
  `pipeline/evals/visuals.py`, `pipeline/evals/__main__.py`) currently lives on `feat/quality-evals`
  (not yet merged into `main`). Phase 2 `evals` updates integrate once `feat/quality-evals` is
  merged (or cherry-picked), keeping `spec/generative-ai-video-v2` decoupled from `motion2d`
  branches.

### Success criteria (testable)

1. **Zero regression on v1 defaults.** An episode created without `--style genvideo` (default
   `documentary`, or `motion2d`) behaves identically to today: AI imagery remains disallowed,
   `Episode.uses_synthetic_media()` behaves identically (`False` for owner voice without AI assets),
   and existing `pytest -q` tests remain green.
2. **Style-pack compliance.** `packs/styles/genvideo/engine.py` implements all 7 methods of
   `profiles-spec` §4.3 (`scaffold`, `prepare`, `probe`, `strip`, `render`, `captions`, `items_at`)
   and passes `pipeline.filmcheck` (`fonts`, `glyphs`, `frames`) on fixture clips.
3. **Standalone 180 s 9:16 Shorts.** `pipeline/shorts/render.py`, `pipeline/package/ready.py`,
   `pipeline/youtube/upload_shorts.py`, and `pipeline/overnight.py` support standalone vertical
   episodes up to `180.0 s` without `out/final.mp4`, `out/thumbnail.jpg`, 3+ chapters, or a parent
   `ep.video_id`.
4. **Loudness & pacing.** Mixed audio for `genvideo` / Shorts masters within `-13.0 ± 1.0 LUFS` and
   `<= -1.0 dBTP`, verified by `pipeline.evals.audio`.
5. **Bounded cost & look-at-it QA.** No paid video generation call runs under `--dry-run`; rerolls
   are hard-capped by `max_rerolls_per_shot` and `max_episode_cost_usd`; every shot is probed and
   checked for physics glitches, watermarks, leaked camera rigs, aspect/dead bands, and safe zones.
6. **Mandatory disclosure & provenance.** Every `genvideo` episode records per-shot provenance in
   `film/provenance.json` + `film/credits.md`, never depicts likenesses of real people, and forces
   `Episode.uses_synthetic_media() == True` (`containsSyntheticMedia: True` at upload).
7. **Experimental promotion gate.** `packs/styles/genvideo/pack.toml` starts with
   `status = "experimental"` (refused at Gate 3 per `profiles-spec` §1 criterion 2) until one
   reference episode passes all three gates and the owner promotes it to `stable`.

### Not in scope (v2)

- Lifting the AI ban for `documentary` or `motion2d` episodes.
- Lip-synced talking-head avatars or voice cloning of third parties.
- Photorealistic likenesses of real, identifiable living or historical people (never allowed).
- Auto-publishing to YouTube (uploads remain `private` drafts only).
- Live video-generation API calls in `pytest` unit tests (all provider tests use fixtures/mocks).

## 2. Assumptions & provider stack

1. **Video & image generation behind provider adapters.** Clips (5–8 s, 9:16 native `1080x1920` or
   provider-native portrait e.g. `720x1280` upscaled cleanly without crop/blur bands) are generated
   by a `VideoProvider` protocol under `pipeline/genvideo/providers.py`:
   - **Veo 3.1 family for the v2 initial build.** It runs on the existing `GEMINI_API_KEY` /
     `<config_dir>/gemini.key` billing, so no separate provider key is needed in `config.py` or
     `doctor.py`. There are two tiers:
     - **Veo 3.1 Lite** is the default for `i2v` beats.
     - **Veo 3.1 Fast** is for `hero` beats.
     - Veo 3.1 standard is not used: it costs about 4x Fast for little gain at Shorts sizes.
     - Exact model IDs come from the Gemini API docs at build time and are recorded in `pack.toml`.
   - **Rates live in `pack.toml`, dated.** Example table, from third-party figures for August 2026,
     at 720p with audio: Lite about $0.05/s, Fast about $0.10/s. These must be re-checked against
     Google's pricing page when the table is written, and `doctor` warns when `rates_checked` is
     more than 60 days old.
   - **The default model is chosen by a bake-off** (§10 phase 3): 5 prompts, one per AI archetype,
     on Veo 3.1 Lite, Veo 3.1 Fast, Kling 3.0 and Seedance 2.5. Each clip is scored on the §8.1
     rubric, and the result is cost per usable clip. The bake-off costs real money, so the owner
     approves the spend first (roughly $10–20).
   - **Billed seconds, not beat seconds.** A provider bills its full clip length (8 s) even when
     the beat uses 2 s. The estimator in `schema.py` uses `clip_seconds` from `pack.toml`.
   - **No provider audio.** genvideo mixes its own foley and bed (§6.2). Request video without
     audio where the provider allows it (it is cheaper). `assemble.py` always drops the clip's
     audio stream.
   - **Later providers.** A `ResellerProvider` replaces the deferred `KlingProvider`. It reaches
     Kling and Seedance through one dollar-wallet API, with Higgsfield as the first candidate. It
     is added only after its API terms are checked for commercial use and for how it handles
     uploads and outputs. Its prepaid wallet is a second hard stop on spend. Subscription sites
     (OpenArt, the Higgsfield web app) may be used by hand for look development, never by the
     pipeline.
   - **Stills first, for every AI beat.** For each `hero` and `i2v` beat, generate a still keyframe
     with Gemini image generation. The agent reviews every still in the look-at-it loop, and the
     owner reviews them as a contact sheet. Only approved stills are animated (I2V); `hero` beats
     may use T2V when the still served only as a composition check. Rejects are thrown away at
     the price of a still, not a clip.
2. **Voiceover.** Existing `pipeline/voice/gemini_tts.py` (`MODEL = "gemini-3.8-flash-tts"`,
   `--presentation short`, `en-IN` and `hi-IN`). No ElevenLabs clone needed unless explicitly chosen.
3. **Assembly & mastering.** `ffmpeg` + `ffprobe` + Pillow (`PIL`, already in `pipeline/requirements.txt`)
   running locally on the M2 Pro (16 GB). No heavy NLE GUI or browser/Node dependency.
4. **Sourcing & factuality.** `pipeline/sources.py` remains enforced at Gate 1 (`factual = true` by
   default); AI visuals illustrate mechanisms and analogies, never fabricated primary evidence.

## 3. Project structure

Existing files to update vs new files proposed by this spec:

```
packs/styles/genvideo/                  NEW: v2 generative AI video style pack
  pack.toml                             status = "experimental", engine = "engine.py:GenVideoEngine"
  engine.py                             7-method profiles-spec §4.3 adapter
  STYLE.md                              visual & prompt rules, shot archetypes, safe zones
  evals.toml                            genvideo visual/audio eval thresholds & AI artifact rubric
  sfx/                                  curated royalty-free foley & tension beds (or config path)
  prompts/                              negative prompt blocks, real-person/rig blocklists
  reference/                            reference episode scores.json (once promoted)
templates/genvideo/                     NEW: starter script.json, credits.md, provenance.json
pipeline/
  episode.py                            UPDATE: uses_synthetic_media(), format_mode, genvideo voice/media flags
  config.py                             UPDATE: genvideo cost/reroll caps (no second provider key needed), max_ai_clips, sfx_dir
  doctor.py                             UPDATE: check ffmpeg/ffprobe, gemini key (TTS + Veo 3.1 + keyframes), genvideo pack, rates_checked age
  overnight.py                          UPDATE: dispatch preflight & _plan via profile.style.engine; standalone Shorts
  filmcheck.py                          UPDATE: dispatch items_at/fonts/glyphs to style engine; safe-zone check
  package/ready.py                      UPDATE: mode-aware validation for standalone_short
  shorts/render.py                      UPDATE: MAX_LEN = 180.0, dispatch via engine.render, standalone mode
  voice/gemini_tts.py                   UPDATE: hi-IN/Hinglish hints, Devanagari danda, --presentation short pacing, auto voice marker
  youtube/upload.py                     UPDATE: profile categoryId, caption language/name, defaultLanguage/defaultAudioLanguage
  youtube/upload_shorts.py              UPDATE: standalone Shorts (no parent ep.video_id, ready_to_upload + ready.validate + ep.link), optional captions.insert
  youtube/retention.py                  UPDATE: _gather() fallback to out/shorts/short1.mp4 in standalone_short mode
  evals/audio.py                        UPDATE: profile-driven target_lufs (-13.0 for genvideo/Shorts) & Shorts direct evaluation
  evals/visuals.py                      UPDATE: AI artifact rubric support & dead-band/aspect checks
  evals/__main__.py                     UPDATE: sample Shorts even without final.mp4; duration-scaled sampling (180s)
  genvideo/                             NEW (pure Python, pipeline venv):
    __init__.py
    schema.py                           script.json v2 validation, blocklist lint, cost estimator
    tts_timing.py                       per-line gemini_tts orchestration, tight Shorts gap concat -> narration.m4a + timing.json
    providers.py                        VideoProvider protocol, VeoProvider, GeminiStillProvider, DryRunProvider (ResellerProvider deferred)
    qc.py                               ffprobe/Pillow technical checks, frame sampling, bounded reroll controller
    audio_mix.py                        SFX cue placement, tension bed sidechain ducking, 2-pass -13 LUFS loudnorm
    assemble.py                         FFmpeg NLE timeline concat, transitions, HUD/source overlays, SRT/caption burn
    provenance.py                       film/provenance.json & film/credits.md generator, cost_ledger.jsonl
tests/
  fixtures/genvideo/                    NEW: tiny synthetic mp4 clips, fake Veo 3.1 / Gemini JSON responses
  test_genvideo_*.py                    NEW: unit & dry-run e2e tests (zero live API calls)
```

## 4. Style-pack `engine.py` contract (`profiles-spec` §4.3)

`packs/styles/genvideo/pack.toml`:

```toml
status = "experimental"
engine = "engine.py:GenVideoEngine"
reference_doc = "packs/styles/genvideo/STYLE.md"
shorts_max_seconds = 180.0
target_lufs = -13.0
true_peak_max = -1.0
max_ai_clips = 12                 # per Short; the other beats are hud / code-drawn plates
clip_seconds = 8.0                # billed length of one generated clip

[models]                          # exact IDs from the Gemini API docs at build time
hero = "veo-3.1-fast"
i2v = "veo-3.1-lite"
still = "gemini image model"      # named exactly at build time

[rates]                           # USD per billed second (video) or per image (still)
rates_checked = "YYYY-MM-DD"      # doctor warns when older than 60 days
"veo-3.1-fast" = 0.10
"veo-3.1-lite" = 0.05
still = 0.04

[safe_zone]                       # Shorts UI zones, as fractions of the 9:16 frame
top = 0.14
bottom = 0.30
right = 0.12
checked_roles = ["hero", "stat", "hud", "caption"]   # "backdrop" and "tag" are not checked
```

The safe-zone rule is a pack setting so that `filmcheck safe` applies each pack's own rule. The
zones are the same as motion2d's (motion2d spec §6.3). Like motion2d, genvideo exempts section and
status tags (`role="tag"`) from the top zone, so the Shorts text kit of motion2d spec §6.1 passes
in both packs.

`GenVideoEngine` implements the exact strict 7-method contract from `profiles-spec` §4.3 (confirmed
per §12 item 4; no 8th `cues` method is added). `GenVideoEngine` builds `film/sfx_cues.json` and
`film/audio/mix.m4a` idempotently inside `prepare(project)`, re-using cached audio when
`script.json` and `timing.json` hashes are unchanged.

| Method | `GenVideoEngine` does | Writes |
| --- | --- | --- |
| `scaffold(project, title)` | Creates `film/` subdirs (`assets/keyframes/`, `assets/clips/`, `audio/takes/`, `audio/lines/`, `out/probe/`), symlinks `../script.json` -> `film/script.json`, initializes empty `film/provenance.json`, `film/credits.md`, `film/cost_ledger.jsonl` | `film/` |
| `prepare(project)` | 1. Validates `script.json` (`schema.py`: archetypes, blocklists, `max_ai_clips`, cost cap on billed seconds).<br>2. Checks `film/audio/timing.json` exists (raises `EpisodeError` with TTS command if missing).<br>3. **Stills:** generates a keyframe for every `hero`/`i2v` beat, writes the contact sheet `film/out/probe/keyframes.jpg`, and stops with `EpisodeError` ("review the keyframes, then record approval") until `film/keyframes_approved.json` lists the beat (approval is recorded by the agent after its own look plus the owner's word).<br>4. **Clips:** animates approved keyframes only via `providers.py` (cache-keyed by SHA-256 of `(provider, model, prompt, keyframe, duration, size)` so unchanged beats never re-bill), logging every call to `cost_ledger.jsonl`.<br>5. Runs `qc.py` technical checks + bounded rerolls (up to `max_rerolls_per_shot`).<br>**No spend outside an attended step:** with `GENVIDEO_NO_SPEND=1` (set by `overnight.py` and every `--dry-run`), any cache miss raises `EpisodeError` naming the beat instead of calling a provider.<br>6. Resolves `sfx_cue` against `timing.json` and builds `film/audio/mix.m4a` (`audio_mix.py`: SFX + ducked tension bed + `-13.0 LUFS` loudnorm).<br>7. Regenerates `film/provenance.json` and `film/credits.md`. | `film/assets/clips/`, `film/assets/keyframes/`, `film/sfx_cues.json`, `film/audio/mix.m4a`, `film/provenance.json`, `film/credits.md`, `film/cost_ledger.jsonl` |
| `probe(project, times, size)` | Extracts PNG frames at each timestamp `t` in `times` from the assembled timeline (or matching clip offset before final render) via `ffmpeg -ss <t> -frames:v 1 -vf scale=<size>` | `film/out/probe/tNNNN.NN.png` (`t{t:07.2f}.png`, matching `thumbnail.py` `_probe_path` & `evals`) |
| `strip(project, t0, t1, n, size)` | Samples `n` evenly spaced frames over `[t0, t1]` and writes a 4-column JPEG contact sheet via `ffmpeg` `tile=4x...` for temporal/physics inspection | `film/out/probe/strip_<t0>_<t1>.jpg` |
| `render(project, out, size, t0=None, t1=None, audio=None)` | Assembles the NLE timeline over `[t0, t1]` (or full `timing.json` duration): trims/time-fits each 5–8 s clip to its beat window (speed adjustment bounded within `0.85x–1.15x` or seamless crossfade/hold), applies cut/whip transitions, composites HUD overlays (stat cards, source citations, `RECREATION` tags), and muxes `audio` (defaulting to `film/audio/mix.m4a`) at `size` (`1080x1920` default, zero letterbox blur bands) | `out` (e.g. `out/shorts/short1_raw.mp4` or `out/film_raw.mp4`) |
| `captions(project, out, srt_only=False)` | Builds word/phrase-chunked SRT from `film/audio/timing.json` (respecting `language` pack fonts & Devanagari/Latin glyphs). If `srt_only=True`, writes `out` (`.srt`). Otherwise burns captions inside the safe vertical band (above bottom 30% in 9:16; bottom 26% in 16:9) via `ffmpeg` using `film/fonts/` | `out` (`.srt` or `.mp4`) |
| `items_at(project, t, size)` | Returns JSON on stdout: `[{id, kind, text, rect: (l, t, r, b), z, role}]` for all active elements at timestamp `t`: the full-frame AI video clip (`role="backdrop"`, skipped by `pipeline.filmcheck.clipped`), plus every active HUD stat card, `RECREATION` badge, caption box, and section/status/source tag (`role="hud" | "stat" | "caption" | "tag"`) | JSON on stdout |

### Changes to `pipeline/overnight.py` & `pipeline/filmcheck.py`

Currently `pipeline/overnight.py` hardcodes `PREP_TEXTURES` (`cork.png`, `night.png`, etc.) in
`prep_problems()`/`preflight()`, and `_plan()` hardcodes `tool_cmd` + `film_cmd` calls to
`cinematic-film`. Under v2:

1. `overnight.py` resolves `profile = pipeline.profile.load(ep)` (falling back to `documentary` when
   `profile.toml` is absent).
2. `preflight(ep, cfg)` in `overnight.py` stays style-aware **without** adding a new method to the
   7-method `engine.py` contract of `profiles-spec` §4.3, and it exports `GENVIDEO_NO_SPEND=1`
   for every step, so the overnight run can never call a paid provider. For `documentary` it keeps the existing
   `PREP_TEXTURES` + `photos.json` check; for `genvideo` it verifies `film/script.json`,
   `film/audio/timing.json`, and `film/audio/narration.m4a` (or checks a `pack.toml` declared
   `preflight_files` list), failing with the exact fix command if absent.
3. `_plan(ep, cfg)` invokes the 7 `engine` methods (`prepare`, `render`, `captions`, etc.) via CLI
   argv lists so `overnight.py --dry-run` prints concrete shell commands without running anything.
   For `ep.format_mode == "standalone_short"`, `_plan` executes the standalone 9:16 Shorts flow
   directly without requiring 16:9 `out/final.mp4` or `out/thumbnail.jpg` (see §7).
4. `pipeline/filmcheck.py`: `fonts`, `glyphs`, and `frames` dispatch on `profile.style`; `frames`
   queries `engine.items_at(project, t, size)` and adds a `safe` check. The zones and the roles
   checked come from the pack's `[safe_zone]` table, not from `filmcheck`. For genvideo that means
   no `hero`, `stat`, `hud` or `caption` item in the top 14%, bottom 30% or right 12%. `tag` items
   may sit in the top zone, the same rule as motion2d (motion2d spec §6.1 and §6.3).

## 5. Script & beat schema extensions (`script.json`)

All extensions are **additive and backwards-compatible** with `pipeline/sources.py` (`NUMBER_FIELDS =
("text", "spoken", "typed")`, `sources`, `claim`) and `pipeline/voice/gemini_tts.py`
(`load_script_context()`, `_match_line_meta()`). Existing `documentary` and `motion2d` scripts
remain valid without any new keys.

### Top-level `script.json` additions

```json
{
  "format_mode": "standalone_short",
  "aspect_ratio": "9:16",
  "language": "en-IN",
  "presentation": "short",
  "tone": "urgent investigative explainer",
  "continuity_bible": {
    "palette": "deep slate navy, wet concrete grey, amber warning accents",
    "lighting": "overcast natural daylight, crisp cross-section studio clarity",
    "camera_style": "grounded handheld documentary realism and clean orthographic cutaways",
    "characters": []
  },
  "audio_bed": {
    "bed_id": "tension_pulse_01",
    "duck_db": -16.0
  },
  "takes": [ ... ]
}
```

### Per-line / beat fields in `takes[].lines[]`

| Field | Type | Required in `genvideo` | Purpose |
| --- | --- | --- | --- |
| `id` | `int` | Yes | Unique line id (used by `sources.py`, `timing.json`, `provenance.json`) |
| `spoken` / `text` | `str` | Yes | Narration text (`gemini_tts.py` reads `spoken` or `text`) |
| `typed` | `str` | No | Optional on-screen HUD stat / label; checked by `sources.py` for digits |
| `sources`, `claim` | `list[str]`, `bool` | Yes if factual/numeric | Enforced by `pipeline/sources.py` at Gate 1 |
| `beat` | `str` | Recommended (required for `hi-IN`) | One of `gemini_tts.BEAT_ROLES`: `hook`, `turn`, `tension`, `numbers`, `contrast`, `insight`, `close`, `narration` |
| `language` | `str` | No | Optional line-level BCP-47 hint (`en-IN`, `hi-IN`) for logging/TTS prompt shaping |
| `tone` / `style` | `str` | No | Passed straight to `gemini_tts.py` `_match_line_meta()` |
| `visual_prompt` | `str` | Yes (unless `hud_stat_card` pure code shot) | Subject, action, environment, lighting, framing. Lint rejects real-person names and camera-rig words (`tripod`, `gimbal`, `camera crew`, `film set`, `boom mic`, `dslr`) |
| `shot_archetype` | `str` | Yes | One of: `waterline_cross_section`, `grounded_site_realism`, `tabletop_analogy`, `failure_physics`, `scale_comparison`, `hud_stat_card`, `archival_recreation` |
| `duration_hint_s` | `float` | Yes | Target clip duration (`2.0 <= d <= 8.0` s); matched to TTS line duration (`<= 8.0 s` per single AI clip, split or chained if narration line > 8 s) |
| `continuity_anchor` | `dict` | No | `{"anchor_id": str, "mode": "i2v_first_frame" \| "ref_image" \| "seed_lock", "prev_line_id": int \| null, "seed": int \| null}` |
| `sfx_cue` | `list[dict] \| dict` | No | `{"cue": str, "at": "start" \| "mid" \| "end" \| "word:<w>" \| float, "gain_db": float}` |
| `provider_tier` | `str` | No (default `"i2v"`) | `"hero"` (approved still, then Veo 3.1 Fast I2V, or T2V), `"i2v"` (approved still, then Veo 3.1 Lite I2V), or `"hud"` (local Pillow/FFmpeg or code-drawn plate, $0 API cost). At most `max_ai_clips` beats per Short may be `hero` or `i2v` |

## 6. Audio & SFX pipeline (`gemini-3.8-flash-tts`, SFX, `-13 LUFS`)

### 6.1 Voiceover via `pipeline/voice/gemini_tts.py`

`pipeline/voice/gemini_tts.py` already implements `MODEL = "gemini-3.8-flash-tts"`, `RATE = 24000`,
`PRESENTATIONS["short"]`, `BEAT_ROLES`, `SMOOTH_STUDIO_FILTER`, `shape_text()`, and `polish_lines()`.
Five targeted updates close the gaps identified in the codebase:

1. **Hindi & Hinglish support in `build_segments()`:** `gemini_tts.py:472` currently only sets
   `accent_prefix = "steady Indian English accent"` for `en-IN*`. Add language-specific prefixes
   (or read `tts_style` from `packs/languages/<bcp47>/pack.toml` per `profiles-spec` §4.2):
   - `en-IN`: `"steady Indian English accent"` (unchanged)
   - `hi-IN`: `"natural conversational Indian Hindi delivery with crisp Hinglish loanword clarity"`
2. **Devanagari sentence & Shorts-pacing handling in `shape_text()`:**
   - Extend the setup-sentence regex (`r"^([^.!?।॥]{4,32}[.!?।॥])\s+(\S.*)$"`) so Devanagari
     danda `।` (`U+0964`) and `॥` (`U+0965`) are recognized alongside `.!?`.
   - Under `--presentation short` (or a `--tight` flag), suppress automatic `<breath>` insertion on
     18+ word sentences and limit `<short pause>` injection to explicit colon reveals so Shorts keep
     tight, zero-drag pacing.
3. **Non-English beat resolution:** `classify_beat()` (`_CONTRAST_OPENERS`, `_TENSION_RE`, etc.) is
   English-only. `schema.py` requires explicit `beat` metadata on every `hi-IN`/Hinglish line in
   `script.json` (which `build_segments()` already prioritizes over `classify_beat()`), preventing
   Hindi lines from defaulting silently to `"narration"`. Also extend `_NUMBER_RE` to match
   Devanagari digits `[\u0966-\u096F]`.
4. **Automatic synthetic-voice provenance:** Unlike `pipeline/voice/clone.py` (`ep.set_voice("clone")`),
   `gemini_tts.py` currently leaves `state.json` `voice` untouched. Add optional `--episode <slug>`
   (or update the orchestration step calling `gemini_tts.py`) to record `voice = "gemini_tts"` on
   `Episode` (`VOICES = ("owner", "clone", "gemini_tts")`) upon successful synthesis.
5. **Tight Shorts cadence & `timing.json` construction (`pipeline/genvideo/tts_timing.py`):**
   `gemini_tts.py` itself only writes WAV files; in `documentary`, `film/audio/timing.json` and
   `film/audio/narration.m4a` are built by the external plugin's `split_takes.py` and
   `build_narration.py` (which enforce documentary gap defaults). For `genvideo`, a pure-Python
   `pipeline/genvideo/tts_timing.py` module drives `gemini_tts.py` per line (or `--mode line`),
   applies `SMOOTH_STUDIO_FILTER` + `compute_tempo_factor()` polish to 48 kHz mono WAVs
   (`film/audio/lines/segNN.wav`), measures exact line durations via `wave`, concatenates them into
   `film/audio/narration.m4a` with tight Shorts inter-line silences (`0.10–0.20 s` intra-scene,
   `0.30–0.45 s` at scene breaks), and writes `film/audio/timing.json` (`total_duration` and
   per-line `segments: [{id, start, end, scene, vo, caption}]`) **without** calling `cinematic-film`'s
   `split_takes.py` or `build_narration.py`.

### 6.2 Shot-synced foley SFX, tension bed, and `-13 LUFS` mastering

Implemented in `pipeline/genvideo/audio_mix.py`:

1. **Narration pre-pass:** Apply `SMOOTH_STUDIO_FILTER` (`gemini_tts.py:150-157`) and resample to
   48 kHz mono/stereo.
2. **SFX placement (`film/sfx_cues.json`):** Resolve each line's `sfx_cue` timestamp using
   `film/audio/timing.json` (`start`, `end`, midpoint, or word-level offset via `doc.W` / linear
   word interpolation). Map cue names (e.g. `water_submerge`, `metal_stress`, `impact_boom`,
   `whoosh_whip`, `tick_counter`, `paper_snap`, `sub_drop`) to validated local WAVs in
   `packs/styles/genvideo/sfx/` (or `cfg.sfx_dir`) and mix with `ffmpeg adelay` + `amix`.
3. **Tension bed + ducking:** Loop/trim the selected bed from `audio_bed.bed_id`, high-pass at 40 Hz,
   and apply `sidechaincompress` keyed by the narration track (`threshold=-28dB:ratio=4:attack=15:release=250`)
   so the bed sits `-18 LU` below speech during lines and swells during `0.2–0.4 s` beat gaps.
4. **2-pass `loudnorm` mastering:** Measure integrated loudness & true peak, then normalize the
   combined mix (`narration + SFX + bed`) to **`I=-13.0:TP=-1.0:LRA=7.0`** (`film/audio/mix.m4a`).

### 6.3 Audio evals (`pipeline/evals/audio.py`)

Currently `pipeline/evals/audio.py` hardcodes `TARGET_LUFS = -14.0`, `LONG_GAP = 1.5`,
`LONG_GAP_SCENE = 2.5`, and inspects only `film/audio/mix.m4a` and `out/final.mp4`. Extend
`audio.run(folder, ...)` to accept profile/pack targets:

- `documentary` / `motion2d`: keep `TARGET_LUFS = -14.0`, `LONG_GAP = 1.5`, `LONG_GAP_SCENE = 2.5` unchanged.
- `genvideo` / `standalone_short`: use `TARGET_LUFS = -13.0`, `PEAK_MAX = -1.0`, `LONG_GAP = 0.45`,
  `LONG_GAP_SCENE = 0.80`, and evaluate `out/shorts/short*.mp4` directly when `out/final.mp4` is
  absent.

## 7. Shorts 180s support & standalone AI Shorts mode

### 7.1 Lifting `MAX_LEN = 60.0` in `pipeline/shorts/render.py`

- Raise `MAX_LEN` in `pipeline/shorts/render.py:35` from `60.0` to **`180.0`** (matching YouTube's
  3-minute Shorts limit). Style packs may declare a lower advisory limit in `pack.toml` (e.g. `yt-shorts`
  keeps `20–55 s` guidance for `documentary` cut-downs), while `validate_spans()` allows `[15.0, 180.0]`.
- Replace the hardcoded `film_cmd(cfg, "render.py", ...)` call in `_commands()` (`render.py:150`)
  with a call through the style pack's CLI / command builder when `style != "documentary"` (keeping
  the exact `film_cmd` command list for `documentary` so `pipeline/shorts/render.py --dry-run` and
  `tests/test_shorts.py` continue returning deterministic argv lists).

### 7.2 Standalone AI Shorts mode (`format_mode = "standalone_short"`)

A standalone AI Short is a 15–180 s 9:16 episode with **no** 16:9 `out/final.mp4` and **no** parent
long-form YouTube video. **`format_mode` (`"long_form"` | `"standalone_short"`, defaulting to
`"long_form"` when absent) is stored in `state.json`** (alongside `"pipeline": "A"`), keeping
`profile.toml` strictly to `category`, `language`, and `style` per `profiles-spec` §3.

| Pipeline stage | Long-form (`documentary` / `motion2d`) | Standalone AI Short (`genvideo`, `format_mode = "standalone_short"`) |
| --- | --- | --- |
| Creation | `episode new <slug>` | `episode new <slug> --style genvideo --mode standalone_short` (writes `format_mode` to `state.json`; `profile.toml` holds `category`, `language`, `style`) |
| States & gates | 14 `STATES`, 3 `GATES` | **Same 14 `STATES`, 3 `GATES`** (no state-machine fork: Gate 1 = script/facts, Gate 2 = keyframe/clip probes + 30 s draft, Gate 3 = final Short + title/desc) |
| Narration (`script_approved -> narrated`) | Owner takes or ElevenLabs `clone` | `tts_timing.py` + `gemini_tts.py --presentation short` (`voice = "gemini_tts"`), writes `narration.m4a` + `timing.json` |
| Scene (`narrated -> scene_built`) | `scene.py` + probes + 30 s draft | `engine.prepare()` (clip generation + `qc.py` + SFX/mix) + probes/strips + 30 s vertical draft (`out/draft.mp4`) |
| Packaging (`look_approved -> packaged`) | `title.txt`, `description.md`, `chapters.txt`, `tags.txt`, `thumbnail.json`, `shorts.json`, `shorts_upload.json` | `meta/shorts.json` (1 entry `t0=0.0, t1=total_duration`, optional `hook` for 2 s card), `meta/shorts_upload.json`, `meta/description.md` (with `film/credits.md`), `meta/tags.txt`. **No** `thumbnail.json` or 3-chapter `chapters.txt` required |
| Overnight (`packaged -> rendered -> shorts_rendered`) | `render` -> `burn` -> `captions` -> `thumbnail` -> `shorts_render` | `overnight.py` runs `engine.prepare()` -> `engine.render(..., size="1080x1920", out="out/shorts/short1_raw.mp4")` -> `engine.captions(..., out="out/shorts/short1_captioned.mp4")` + `srt_only=True -> out/captions.srt` (and applies `shorts_render.write_hook_card()` only if `meta/shorts.json` specifies a non-empty `hook`), writing `out/shorts/short1.mp4`; skips `thumbnail.make` and `out/final.mp4`; advances `packaged -> rendered -> shorts_rendered` (`--dry-run` prints the CLI argv commands) |
| Ready check (`pipeline/package/ready.py`) | Checks `REQUIRED` (`out/final.mp4`, `out/thumbnail.jpg`, `chapters.txt` >= 3) | Mode-aware `REQUIRED_STANDALONE_SHORT`: checks `out/shorts/short1.mp4`, `out/captions.srt`, `meta/shorts_upload.json`, `meta/description.md`, `meta/tags.txt`, `film/credits.md`; skips `meta/title.txt` and `meta/chapters.txt` (`_chapter_problems`, `chapters in desc`) in `TEXT_FILES`/`REQUIRED`; runs `upload_shorts.problems(ep, load_spec(ep))` and verifies `film/credits.md` is in both `meta/description.md` and `shorts_upload.json[0]["description"]`; verifies `ep.uses_synthetic_media() is True` for `genvideo`; `write_checklist(ep)` references `out/shorts/short1.mp4`, `shorts_upload.json[0]["title"]`, and profile `youtube_category_id` |
| Upload (`pipeline/youtube/upload_shorts.py`) | Requires `ep.video_id` (`{video_url}`) | In `standalone_short` mode (`--live`): requires `ep.state == "ready_to_upload"` and `ready.validate(ep) == []`, allows `ep.video_id is None` when `"{video_url}"` is absent from description, uploads `out/shorts/short1.mp4` as `private` with `containsSyntheticMedia = True`, `categoryId` / `defaultLanguage` / `defaultAudioLanguage` from profile, optional `captions().insert()` from `out/captions.srt`, and calls `ep.link(f"https://youtu.be/{video_id}")` (`ready_to_upload -> uploaded_private`) |
| Retention & Evals (`retention.py`, `evals/__main__.py`) | `retention.py` `_gather` requires `out/final.mp4`; `evals` samples `out/final.mp4` + `(0.1, 0.5, 0.9)` per Short | `retention.py` `_gather()` falls back to `out/shorts/short1.mp4` when `format_mode == "standalone_short"`; `evals` samples `out/shorts/*.mp4` directly without `out/final.mp4` at **>= 1 frame every 5 s** (and 1 per beat in `timing.json`, ~36 frames for a 180 s Short) |

## 8. Quality QA, look-at-it loop & bounded reroll controls

### 8.1 Two-stage QA before Gate 2 and Gate 3

1. **Stage A: Deterministic technical & safety checks (`pipeline/genvideo/qc.py`, local, $0 cost)**
   - **Pre-API lint (`schema.py`):** fails fast before spending API credits if any `visual_prompt`
     contains real-person names/likeness cues, leaked camera/crew terms (`tripod`, `gimbal`,
     `camera rig`, `dslr`, `behind the scenes`, `boom mic`), or watermark words (`shutterstock`,
     `getty`, `watermark`).
   - **Post-clip `ffprobe` / Pillow checks:**
     - Exact pixel dimensions match target aspect (9:16 `1080x1920` or provider 9:16 `>= 720x1280`);
       `dead_band()` (`evals/visuals.py`) `<= 0.04` (catches accidental letterbox/pillarbox bars).
     - Actual duration >= `0.85 * beat_duration`; zero corrupt/truncated streams (`ffprobe` packet check).
     - Frozen-frame / black-frame / white-flash detector (frame-to-frame luma diff checks across
       `t0+0.2s`, `mid`, `t1-0.2s`).
     - Caption & HUD checks: `pipeline.filmcheck glyphs` and `pipeline.filmcheck frames` (including
       safe-zone check: top 14%, bottom 30%, right 12% clear of `role != "backdrop"` items, and WCAG
       `contrast_ratio >= 4.5` on HUD cards).

2. **Stage B: Vision Look-at-it Loop (keyframes first, then contact strips + `VISUAL_RUBRIC` variant)**
   - **Before any clip is paid for**, every keyframe still is scored on criteria 1–5 below. The
     agent rejects and regenerates any still scoring `<= 2` (this counts against the still budget,
     not the clip rerolls). The owner then approves the keyframe contact sheet; this is a
     pre-Gate-2 look, not a gate. Approval is written to `film/keyframes_approved.json`.
   - For every generated clip, `engine.strip(project, clip_t0, clip_t1, n=4, size="540x960")`
     renders a 4-frame contact sheet (`t0+0.25s`, `33%`, `66%`, `t1-0.25s`).
   - Both the agent (during `scene_built` look-at-it) and `evals/visuals.py` (`VISUAL_RUBRIC`
     variant in `packs/styles/genvideo/evals.toml`) score 1–5 on:
     1. **Physics & anatomy integrity** (no melted limbs, warped faces, broken waterlines, or impossible gravity)
     2. **Watermark & gibberish-text cleanliness** (no baked AI pseudo-text, logos, or watermarks)
     3. **No leaked camera rigs** (no visible tripods, lenses, rigs, or studio gear)
     4. **Continuity & safe-zone framing** (matches `continuity_anchor`, hero centered clear of Shorts UI zones)
     5. **Beat alignment** (frame visibly depicts the narration line's claim/metaphor)
   - Any criterion scored `<= 2` (or technical Stage A failure) triggers a **bounded reroll**.

### 8.2 Bounded reroll budget & cost controls

To prevent runaway AI video spend during unattended or overnight runs:

- **Config caps (`pipeline/config.py` + `config.toml`):**
  - `genvideo_max_rerolls_per_shot` (int, default `2` -> at most 3 total generations per beat)
  - `genvideo_max_episode_cost_usd` (float, default `15.0` -> hard ceiling per episode)
  - `genvideo_dry_run_default` (bool, optional safety switch)
  - `max_ai_clips` (pack setting, default `12` per Short; `schema.py` refuses a script with more)
- **Pre-flight cost check:** before generating any still or clip in `prepare()`, sum the estimated
  cost of every cache-missed beat. Each clip costs `clip_seconds × rate[model]`, because providers
  bill the full clip even when the beat is shorter. Each still costs `rate.still`, and the
  vision-rubric model calls are counted too. If `spent_so_far + estimated > max_episode_cost_usd`,
  abort cleanly with `EpisodeError` naming the budget shortfall before making any API call.
- **Per-shot fallback ladder on exhausted rerolls (after `max_rerolls_per_shot` failures):**
  1. **Attempt 1:** the beat's tier (Veo 3.1 Lite for `i2v`, Veo 3.1 Fast for `hero`) from its
     approved keyframe.
  2. **Attempt 2 (reroll 1):** refine negative constraints and tighten the motion prompt on the
     same keyframe. An `i2v` beat may move up to Fast.
  3. **Attempt 3 (reroll 2) or fallback:** a new keyframe (re-approved) or fall back to deterministic
     `hud_stat_card` / `archival_recreation` plate; if a hero beat still fails, halt `prepare()` with
     `EpisodeError` naming the failed `line_id`, failure reason, and `cost_usd` spent so far. **Never**
     ship an unverified clip or infinite-loop retries.
- **Cost ledger (`film/cost_ledger.jsonl`):** append-only JSONL recording every provider call
  (`ts`, `line_id`, `attempt`, `provider`, `model`, `duration_s`, `cost_usd`, `cache_hit`, `qc_pass`),
  surfaced in `python -m pipeline.episode status <slug>`.
- **Worked budget (120 s Short, rates from the example table in §2):** 10 AI beats (7 `i2v`,
  3 `hero`) and the rest `hud` or code-drawn plates.
  - Stills: 10 × $0.04 = $0.40, plus about 5 regenerated stills = $0.20.
  - Clips: 7 × 8 s × $0.05 = $2.80, plus 3 × 8 s × $0.10 = $2.40, for $5.20 per pass.
  - Rerolls on half the beats add about $2.60.
  - Total about $8.40 against the $15 cap.

  For comparison, the first draft's "Veo 3" at the standard $0.40/s would cost about $48 for one
  pass of 15 clips. That is why the tiers and `max_ai_clips` exist. The real cost per usable clip
  is logged and reviewed after the first three episodes.

## 9. Synthetic media disclosure, provenance & safety

1. **`Episode.uses_synthetic_media()` (`pipeline/episode.py:283-284`):**
   Currently returns `self.voice == "clone"`. Extend to return `True` if **any** of:
   - `self.voice in ("clone", "gemini_tts")`, OR
   - `self.style == "genvideo"` (read from `profile.toml` / `state.json`), OR
   - `self._folder / "film" / "provenance.json"` exists and lists any entry with `kind in ("ai_video", "ai_image", "ai_tts")`.
   For `documentary` / `motion2d` episodes with `voice == "owner"` and no AI entries in
   `provenance.json`, `uses_synthetic_media()` remains `False`.
2. **YouTube disclosure (`containsSyntheticMedia`):**
   - `pipeline/youtube/upload.py:31` and `pipeline/youtube/upload_shorts.py:82` already bind
     `"containsSyntheticMedia": ep.uses_synthetic_media()`.
   - `pipeline/package/ready.py:84` already writes `Altered or synthetic content: Yes/No` into
     `UPLOAD.md`.
   - `ready.py` adds an explicit guard: if `style == "genvideo"` and `not ep.uses_synthetic_media()`,
     fail validation (defense-in-depth).
3. **Provenance & credits (`film/provenance.json` + `film/credits.md`):**
   - Every clip/keyframe/TTS take records `{asset_id, line_id, kind, provider, model, prompt_sha256, seed, generated_at, cost_usd, qc_status, path}` in `film/provenance.json`.
   - `prepare()` generates `film/credits.md` summarizing AI video/image models and TTS used (plus any
     editorial/Commons assets), so `ready.py` enforces its verbatim inclusion in `meta/description.md`
     (and in `meta/shorts_upload.json` description for `standalone_short`).
4. **Hard safety boundaries:**
   - **Never** depict real, identifiable people (living or dead) in generated imagery or video.
     `schema.py` blocks named-person prompts and `evals`/`qc` rejects identifiable human likenesses.
     A name list alone is weak, so providers are also called with their own person-generation
     setting. For Veo that is `personGeneration`: `dont_allow` by default, with `allow_adult` only
     for a beat whose `visual_prompt` needs generic, unnamed people (crowds, workers). Most
     archetypes (cross-sections, tabletop, failure physics) need no people at all.
   - **Disclosure for TTS-only episodes.** Under item 1, a `documentary` episode with `voice =
     "gemini_tts"` is now uploaded with `containsSyntheticMedia = True`. This is the conservative
     choice, but it changes existing documentary output, so the owner confirms it (§12 item 7).
   - **Never** present AI-generated video as real archival/news footage; visual style must stay
     clearly illustrative/explanatory (`waterline_cross_section`, `tabletop_analogy`,
     `failure_physics` diagrams) and carry `containsSyntheticMedia = True`.

## 10. Phased rollout & TDD test plan

Each phase lands in its own branch and PR, passing `pytest -q` and keeping `documentary` / `motion2d`
tests unchanged.

### Phases

1. **Phase 1 — Foundation, voice, 180 s Shorts & disclosure (no video-gen APIs yet).**
   - `Episode.uses_synthetic_media()` extension (`gemini_tts`, `genvideo`, `provenance.json`),
     `VOICES` update, `format_mode` support (`standalone_short`).
   - `pipeline/shorts/render.py` `MAX_LEN = 180.0` and engine-dispatch seam.
   - `pipeline/package/ready.py`, `pipeline/youtube/upload_shorts.py`, & `pipeline/youtube/retention.py`
     standalone Shorts support (`ready.py` validates `shorts_upload.json` without `final.mp4` or
     `chapters.txt`; `upload_shorts.py` enforces `ready_to_upload` + `ep.link()` without requiring
     parent `ep.video_id`, plus optional `captions.insert`; `retention.py` falls back to
     `out/shorts/short1.mp4`).
   - `pipeline/voice/gemini_tts.py` (`hi-IN`/Hinglish prefix, Devanagari `।` in `shape_text`,
     tight `--presentation short` pacing, Devanagari digits in `_NUMBER_RE`, auto voice flag).
   - **Exit:** all unit tests pass; W50/documentary regression tests unchanged.

2. **Phase 2 — `genvideo` NLE assembly, SFX audio pipeline & evals.**
   - `packs/styles/genvideo/` (`pack.toml`, `STYLE.md`, `evals.toml`, `engine.py` implementing all 7
     methods: `scaffold`, `prepare` local/fixture mode, `probe`, `strip`, `render`, `captions`, `items_at`).
   - `pipeline/genvideo/schema.py`, `tts_timing.py`, `assemble.py`, `audio_mix.py`, `provenance.py`.
   - `pipeline/overnight.py`, `pipeline/filmcheck.py`, `pipeline/evals/audio.py` (`-13.0 LUFS`,
     Shorts-direct evaluation), and `pipeline/evals/__main__.py` (standalone Shorts + duration-scaled
     sampling).
   - **Exit:** fixture `e2e` test assembles tiny synthetic clips + WAV narration + SFX + tension bed
     into a `-13.0 LUFS` `1080x1920` (or `180x320`) MP4 with burned captions, passing `filmcheck`
     and `evals`.

3. **Phase 3 — Provider adapter, QC & bounded reroll loop.**
   - **Entry: provider bake-off (paid; the owner approves the spend first, roughly $10–20).**
     - 5 prompts, one per AI archetype, at 9:16, each run on Veo 3.1 Lite, Veo 3.1 Fast, Kling 3.0
       and Seedance 2.5. Kling and Seedance go through a reseller trial if needed.
     - Each clip is scored on the §8.1 rubric, giving cost per usable clip, written to
       `packs/styles/genvideo/reference/bakeoff.md`.
     - The winner becomes `[models]` in `pack.toml`. If a non-Veo model wins clearly, the owner
       decides whether `ResellerProvider` moves into v2.
   - `pipeline/genvideo/providers.py` (`VeoProvider` for the Veo 3.1 tiers using existing
     `GEMINI_API_KEY` / `gemini.key`, `GeminiStillProvider` for keyframes, `DryRunProvider`, cache
     hashing, `GENVIDEO_NO_SPEND`, no-audio requests, `personGeneration`; `ResellerProvider`
     deferred post-v2), `qc.py` (technical checks + keyframe and contact-strip generation + bounded
     reroll / budget cap enforcement + `cost_ledger.jsonl`).
   - `pipeline/config.py` & `pipeline/doctor.py` checks for `gemini.key`, caps (`$15.00` / `2`
     rerolls), the `genvideo` pack, and the age of `rates_checked`.
   - Skills updates: `skills/yt-week/SKILL.md`, `skills/yt-shorts/SKILL.md`, `skills/yt-script/SKILL.md`
     for `genvideo` and standalone 180 s Shorts.
   - **Exit:** dry-run + mocked-provider suite passes 100%; budget/reroll exhaustion tests pass;
     a test proves `overnight.py` raises on a cache miss and never calls a provider; a test proves
     no clip is generated for a beat missing from `keyframes_approved.json`.

4. **Phase 4 — Reference episode & owner review.**
   - Produce one real 60–120 s `standalone_short` reference episode (`style = "genvideo"`) in either
     `en-IN` or `hi-IN` (Hinglish) — language selected at episode creation (`episode new`) — through
     Gates 1, 2, and 3 (owner reviews script/TTS at Gate 1, probes/contact strips at Gate 2, and
     `-13.0 LUFS` final cut at Gate 3).
   - Record baseline scores in `packs/styles/genvideo/reference/scores.json`.
   - **Exit:** owner approves Gate 3 and explicitly promotes `genvideo` from `experimental` to `stable`.

### TDD test plan (strictly zero live API calls in `pytest`)

All external HTTP/SDK calls (Gemini TTS, Gemini image, Veo 3.1, YouTube Data API) are faked or run via
`DryRunProvider` and local fixture files in `tests/fixtures/genvideo/`.

- **Schema & safety (`tests/test_genvideo_schema.py`):** validates `shot_archetype`, `duration_hint_s`
  bounds (`2.0–8.0 s`), rejects real-person likenesses, leaked camera-rig tokens, and watermark words;
  verifies `pipeline/sources.py` still catches unsourced numeric claims on v2 scripts.
- **Synthetic disclosure (`tests/test_episode.py`, `tests/test_upload.py`, `tests/test_upload_shorts.py`):**
  tests `uses_synthetic_media()` for `(owner, documentary) -> False`, `(clone, documentary) -> True`,
  `(gemini_tts, documentary) -> True`, `(owner, genvideo) -> True`, `(owner, documentary + ai provenance) -> True`;
  asserts `containsSyntheticMedia == True` in `upload.body()` and `upload_shorts.body()`.
- **Gemini TTS Hindi/Shorts (`tests/test_gemini_tts.py`):** tests `hi-IN` style prefix, Devanagari
  danda `।` splitting and tight `--presentation short` pacing in `shape_text()`, Devanagari digit
  matching in `classify_beat()`, and `build_request_body()` with mocked responses.
- **Shorts 180 s, standalone mode & retention (`tests/test_shorts.py`, `tests/test_ready.py`, `tests/test_upload_shorts.py`, `tests/test_retention.py`):**
  tests `validate_spans()` accepts `15.0–180.0 s` and rejects `180.1 s`; tests `ready.validate()` and
  `write_checklist()` for `standalone_short` (no `final.mp4`, `title.txt`, or `chapters.txt`, verifies
  `film/credits.md` inside `shorts_upload.json` description and `meta/description.md`); tests
  `upload_shorts.run()` in `standalone_short` requires `ready_to_upload` + `ready.validate()`, succeeds
  without `ep.video_id`, uploads `captions.srt` when present, and calls `ep.link()` (`ready_to_upload ->
  uploaded_private`, while still rejecting missing `ep.video_id` when `"{video_url}"` is used or in
  long-form mode); tests `retention._gather()` reading `out/shorts/short1.mp4` when `out/final.mp4`
  is absent in `standalone_short` mode.
- **Audio mixing & evals (`tests/test_genvideo_audio.py`, `tests/test_evals.py`):** tests SFX offset
  resolution from `timing.json`, tension bed ducking command generation, `-13.0 LUFS` / `-1.0 dBTP`
  normalization on synthetic WAVs, and `evals/audio.py` scoring Shorts directly without `final.mp4`;
  verifies `documentary` `-14.0 LUFS` regression test stays pinned.
- **Engine contract & `filmcheck` (`tests/test_genvideo_engine.py`, `tests/test_filmcheck.py`):**
  drives all 7 `GenVideoEngine` methods on tiny fixture clips (`180x320`), verifies `probe` naming
  (`tNNNN.NN.png`), 4-column `strip`, `items_at` backdrop vs HUD roles, and 9:16 safe-zone enforcement.
- **Cost caps & bounded rerolls (`tests/test_genvideo_qc.py`):** uses a stub provider that returns
  corrupt/bad-aspect/flag-failed clips to verify `prepare()` stops cleanly at `max_rerolls_per_shot`,
  enforces `max_episode_cost_usd` before billing (estimated on `clip_seconds`, not beat length),
  refuses a script over `max_ai_clips`, generates no clip without an approved keyframe, raises on
  a cache miss under `GENVIDEO_NO_SPEND=1`, hits cache on retry of unchanged prompts, requests no
  provider audio and drops any clip audio, and logs every call (stills and rubric calls included)
  to `cost_ledger.jsonl`.
- **Safe zones per pack (`tests/test_filmcheck.py`):** the same `items_at` output with a `tag` in the
  top 14% passes under both the genvideo and the motion2d `[safe_zone]` settings, and a `stat` there
  fails under both.

## 11. Boundaries

- **Always:** keep `documentary` and `motion2d` defaults and AI bans untouched; keep `uploads`
  `private`; enforce `sources.py` on factual lines; log every paid API call in `cost_ledger.jsonl`
  and `provenance.json`; set `containsSyntheticMedia = True` on all `genvideo` and `gemini_tts`
  episodes; stop at all three human gates.
- **Ask first:** promoting `genvideo` from `experimental` to `stable` (owner only); adding new paid
  providers or raising `genvideo_max_episode_cost_usd`; changing the 7-method `profiles-spec` §4.3
  interface (e.g. adding `cues()`); publishing or scheduling any upload; spending on the provider
  bake-off; animating keyframes the owner has not seen.
- **Never:** commit API keys or tokens; run live video-gen APIs inside `pytest`; generate likenesses
  of real identifiable people; depict AI clips as real news/archival footage; let an unattended
  reroll loop exceed `max_rerolls_per_shot` or `max_episode_cost_usd`; call a paid provider from
  `overnight.py` or any `--dry-run`; keep a provider's audio track in the mix.

## 12. Owner decisions (proposed: each needs the owner's own words before it counts)

The first draft listed these as "Decided". An agent may propose them, but only the owner can decide
them. Each item below is a recommendation until the owner confirms it.

1. **Video provider: recommended:** the Veo 3.1 family for the v2 initial build. That is one
   `GEMINI_API_KEY` / `<config_dir>/gemini.key` billing, Lite for `i2v` beats and Fast for `hero`
   beats, with keyframes made by Gemini image generation and reviewed before animation. The
   phase 3 bake-off confirms or changes the default. `ResellerProvider` (Kling and Seedance through
   one wallet API, Higgsfield first) is deferred post-v2.
2. **Per-episode cost ceiling: recommended:** `$15.00` USD (`genvideo_max_episode_cost_usd = 15.0`),
   `2` rerolls per shot (`genvideo_max_rerolls_per_shot = 2`), and `max_ai_clips = 12` per Short.
   The worked budget in §8.2 comes to about $8.40 for a 120 s Short. The cap does not fit Veo 3.1
   standard, which is not used.
3. **Channel & upload structure for standalone Shorts: recommended:** **Same channel**
   (`youtube_category_id = "27"`, shared OAuth token and `api_audited` setting).
4. **7-method vs 8-method engine interface (`cues`): recommended:** Keep the strict **7-method**
   `profiles-spec` §4.3 interface and fold SFX cue extraction and audio mixing idempotently into
   `prepare(project)`. **This also answers motion2d spec §13 Q1:** if the owner confirms it here,
   motion2d phase 4 folds its `cues` step into `prepare` as well, so the two packs agree.
5. **Loudness target: recommended:** **`-13.0 LUFS` / `-1.0 dBTP`** for `genvideo` Shorts, while
   keeping **`-14.0 LUFS`** unchanged for `documentary` and `motion2d`.
6. **Reference episode language & reviewer: recommended:** Either **`en-IN`** or **`hi-IN` (Hinglish)**
   is supported; language selection happens at `episode new` creation time, with owner review at
   Gates 1, 2 and 3 (and of the keyframe contact sheet before animation).
7. **Disclosure for TTS-only documentaries: recommended:** mark any episode with `voice =
   "gemini_tts"` as `containsSyntheticMedia = True` (§9 item 4). This changes documentary output,
   so it needs the owner's yes.
8. **Bake-off spend: recommended:** approve about $10–20 at the start of phase 3 for the provider
   bake-off (§10).
