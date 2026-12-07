# Spec: Business case-study channel pipeline

Status: APPROVED for phases 1-2 (Pipeline B, phase 3, pending open question 2) · 2026-12-07 · branch `spec/content-pipeline`

## 1. Objective

### What and why

A weekly production pipeline for a new English YouTube channel of **business case studies with an
India/Asia angle, for a global audience** (example topics: how Jio reached 400M users, why Byju's
collapsed, how TSMC came to dominate chips). The goal is to reach the YouTube Partner Program
faster and earn at Tier-1 (US/UK) ad rates, by shipping **two main videos a week plus Shorts** at a
quality and originality level that stays clear of YouTube's July 2026 inauthentic-content rules.

The owner is one person on an M2 Pro MacBook (16 GB). Claude does the research, writing, scene
building, rendering and packaging; the owner approves at fixed gates and publishes.

### Two front ends, one back end

| | Pipeline A: AI-made film | Pipeline B: recorded and edit-heavy |
|---|---|---|
| Visuals | `cinematic-film` skill: one code-drawn world (cards, maps, counters, recreated documents, Commons photos; no AI stills in v1) | Owner's own recorded footage, cut heavily |
| Voice | Owner records the approved script. Cloned owner voice (ElevenLabs) is the fallback for weeks without recording time | Owner's own recording |
| Editing | None needed: rendered from code, no dead air | Transcript-driven cuts: silences, filler words, retakes |
| Shorts | Rendered natively as 9:16 from the same scene, for chosen time ranges | Cut from the edited video with face-tracked 9:16 reframing |
| Shared | Research, script, packaging (title, thumbnail brief, description, chapters), private-draft upload, retention feedback loop |

### Success criteria (testable)

1. **Throughput:** from an approved topic, the pipeline produces a finished 8-12 min 1080p video, 3
   Shorts, title, thumbnail, description and chapters in an upload-ready folder within 24 hours of
   the last owner approval, unattended except at the gates. Upload itself follows section 6a.
2. **Owner time:** Pipeline A costs the owner at most about 1.5 h per video including recording
   (topic 10 min, script and facts 30 min, recording 30 min, look and 30-s draft 15 min, final 15 min).
3. **Accuracy:** every factual claim in a published script maps to an entry in that episode's
   `sources.md` with a URL. A script with an unsourced claim cannot pass the script gate.
4. **Rules:** nothing is ever made public by the pipeline. Uploads are `private`. Realistic AI
   imagery or the cloned voice sets the altered/synthetic-content disclosure on upload. No AI image
   depicts a real, identifiable person.
5. **Rights:** every image has a recorded source and licence in `credits.md`; uploads include the
   credits in the description.
6. **Feedback loop:** 72 hours after publication, retention data is pulled automatically and a
   `/yt-retention` report is written into the episode folder; the next `/yt-week` run reads the last
   four reports before proposing topics.
7. **Resumable:** any step can fail and be re-run from the episode's saved state without redoing
   approved steps.
8. **Variety:** no two consecutive episodes reuse the same look, board layout and opening structure
   (checked at the look gate), to avoid the template pattern the July 2026 policy targets.

## 2. Assumptions

Marked **(mine)** where I made the call; correct any of them.

1. Both pipelines publish to **one channel** and share one weekly plan of two main videos. **(mine, B unconfirmed)**
2. Pipeline A is built first; B follows once A has shipped two real episodes. **(mine)**
3. Orchestration is **Claude Code skills + plain Python scripts**, run on the owner's Mac. No hosted
   service, no Claude API bill. Approvals happen in the Claude app (desktop or phone). **(mine; owner did not object)**
4. Code lives in the owner's fork `letmelearncode/youtube-agent-skill`, next to the existing `yt-*` skills. **(mine)**
5. The `cinematic-film` plugin is used as installed and **never edited**; the pipeline calls its
   scripts. **(mine)**
6. The narration fallback is **ElevenLabs voice cloning** of the owner's voice. The owner sets up the
   clone and holds the API key. **(owner chose "clone as backup"; provider is mine)**
7. Episodes are produced in English; captions in English only for v1. **(mine)**
8. Pipeline B footage is the owner talking to camera with B-roll and screen inserts. **(open: see section 11)**

## 3. Tech stack

| Part | Choice |
|---|---|
| Orchestration | Claude Code skills (`SKILL.md`), same format as the existing `yt-*` skills |
| Scripts | Python 3.11+ in a dedicated venv `~/.venvs/yt-pipeline` (Homebrew Python blocks global pip) |
| Film engine (A) | `cinematic-film` plugin 1.0.1: `skia-python`, `numpy`, `pillow`, `ffmpeg` (its own venv `~/claude-folder/.venv-cinematic`) |
| YouTube | `google-api-python-client`, `google-auth-oauthlib`: Data API v3 (upload, thumbnails, captions), Analytics API v2 (retention) |
| Voice fallback | ElevenLabs HTTP API via `requests` |
| Transcripts (B) | `faster-whisper`, model `large-v3`, CPU int8 |
| Cutting (B) | `skills/yt-edit/deadair.py` for the decision list, `auto-editor` to apply silence cuts, `ffmpeg` for the rest |
| Shorts (B) | OpenShorts self-hosted (Docker), Gemini key for moment picking |
| Tests | `pytest`, plus the existing tools' own CLI behaviour |

New dependencies beyond this list need owner approval (see Boundaries).

## 4. Commands

```bash
# one-time setup
python3 -m venv ~/.venvs/yt-pipeline && ~/.venvs/yt-pipeline/bin/pip install -r pipeline/requirements.txt
~/.venvs/yt-pipeline/bin/python -m pipeline.youtube.auth          # browser OAuth, stores token in ~/.config/yt-pipeline/
~/.venvs/yt-pipeline/bin/python -m pipeline.doctor                # checks venvs, ffmpeg, plugin path, token, keys, disk

# per episode (normally driven by /yt-week, all runnable by hand; synced to the real positional CLI)
python -m pipeline.episode new jio-400m --pipeline A              # creates episodes/2026-W50-jio-400m/
python -m pipeline.episode status jio-400m                        # state, voice, look, video_id, approvals, last error
python -m pipeline.voice.clone --episode jio-400m                 # fallback narration into film/audio/takes/
python -m pipeline.shorts.render --episode jio-400m               # 9:16 renders of the chosen spans
python -m pipeline.youtube.upload --episode jio-400m              # dry run; --live (private draft + thumbnail + captions) needs api_audited = true
python -m pipeline.youtube.retention --episode jio-400m           # pulls retention CSV, runs retention.py

# tests
~/.venvs/yt-pipeline/bin/python -m pytest -q
```

Claude-side entry points: `/yt-week` (plan and drive the week), `/yt-research` (sources and fact
sheet for one topic). Existing skills are called by the orchestrator, not changed.

## 5. Project structure

Synced to the code (R28): file names below are the ones the code reads and writes.

```
skills/
  yt-*/                       existing eleven skills and six tools, unchanged except voice.md path note
  yt-week/SKILL.md            NEW orchestrator: plan the week, move each episode through its states, stop at gates
  yt-research/SKILL.md        NEW sources-first research: fact sheet, sources.md, claims list
pipeline/
  requirements.txt
  doctor.py                   environment check
  episode.py                  state machine + CLI (new / status / list / approve / advance / reset-to / link <video-url> / voice / look)
  config.py                   paths, channel defaults, time limits, read from ~/.config/yt-pipeline/config.toml
  sources.py                  gate 1 sources check (script.json lines -> sources.md ids)
  film.py                     runs cinematic-film plugin scripts, each bounded by a time limit
  overnight.py                render queue for every episode in `packaged` (pure Python, see 6b); never uploads
  daily.py                    published check + retention pull, run by launchd (see 6b)
  package/thumbnail.py        out/thumbnail.jpg from a probe still + meta/thumbnail.json
  package/ready.py            package check, writes UPLOAD.md, final_approved -> ready_to_upload
  launchd/com.ytpipeline.daily.plist
  voice/clone.py              ElevenLabs fallback narration per take
  shorts/render.py            A: 9:16 renders via cinematic-film render.py --t0/--t1 --size 1080x1920
  recorded/transcribe.py      B (phase 3): faster-whisper -> SRT + word JSON
  recorded/cut.py             B (phase 3): apply deadair decision list + auto-editor
  youtube/auth.py             OAuth installed-app flow
  youtube/upload.py           separate command, dry run by default; --live: videos.insert (always private), thumbnails.set, captions.insert
  youtube/status.py           published check (reads the video's privacy status)
  youtube/retention.py        Analytics API -> retention CSV -> skills/yt-retention/retention.py
tests/
  fixtures/                   tiny SRT, retention CSV, script.json, fake API responses
  test_episode.py, test_upload.py, test_retention.py, test_shorts.py, ...
episodes/                     NOT in git (gitignored); one folder per episode
  2026-W50-jio-400m/
    state.json                current state, history, gate approvals with timestamps, pipeline A or B,
                              voice, look, video_id, published_at, errors and progress of the current state
    UPLOAD.md                 the manual upload checklist (written by package/ready.py)
    sources.md                every claim -> URL, accessed date
    script.json               cinematic-film script (A) or teleprompter script (B)
    film/                     cinematic-film project (A)
    raw/                      owner recordings (A narration takes or B footage)
    out/                      final.mp4, shorts/short1.mp4.., thumbnail.jpg, captions.srt
    meta/                     title.txt, description.md, chapters.txt, tags.txt, thumbnail.json, shorts.json
                              (the video id lives in state.json, not in meta/)
    reports/                  retention.csv/.json/.txt, titles.txt, draft.srt, hookscore and title lint output
docs/specs/                   this spec
```

## 6. Episode states and gates

Synced to the code (R28): the states are `pipeline/episode.py` `STATES`, including the three
approved states a gate leads into.

```
proposed -> researched -> [GATE 1: script + facts] -> script_approved -> narrated -> scene_built
  -> [GATE 2: look stills + 30-s draft] -> look_approved -> packaged -> rendered -> shorts_rendered
  -> [GATE 3: final watch + title/thumbnail] -> final_approved -> ready_to_upload
  -> uploaded_private -> published* -> analysed
```

A gate is approved only in the state right before it (gate 1 at `researched`, gate 2 at
`scene_built`, gate 3 at `shorts_rendered`), and its approved state cannot be entered without it.
`reset-to` an earlier state drops every later approval.

### 6a. Upload route (decided: apply for the audit now)

YouTube locks videos uploaded through `videos.insert` from **unaudited API projects created after
28 July 2020** as private, with no appeal (reported in secondary sources; confirm against YouTube's
own help page at setup). **The owner applies for the API audit in phase 1**, as soon as the Google
Cloud project and a working `upload.py --dry-run` exist. Claude drafts the form answers and the
compliance notes (`docs/api-audit/`); the owner submits the form from their own Google account.
Until the audit is approved:

- The pipeline stops at `ready_to_upload`: `out/` and `meta/` hold everything, plus an
  `UPLOAD.md` checklist (file, title, description, chapters, tags, thumbnail, captions file, the
  altered/synthetic-content answer, made-for-kids = no). The owner uploads in Studio as private
  (about 5 min) and pastes the video URL back; `episode.py link` records the id.
- From `uploaded_private` on, everything uses the API, which the audit does not restrict:
  published detection, and the Analytics API retention pull.
- `upload.py` is still built and tested in dry-run, behind a `--live` flag that `upload.py` itself
  refuses until `config.toml` has `api_audited = true` (`doctor` only reports the setting).
- **The overnight queue never uploads.** Upload is a separate command
  (`python -m pipeline.youtube.upload`), run on Thursday after Gate 3 and `ready`; it is a dry run
  unless `--live` is given, and `privacyStatus` is always `private`.

**OAuth (builder note):** an OAuth app left in "Testing" status loses its refresh token after 7 days,
which would break the weekly jobs. The Google Cloud consent screen is set to "In production" (it
stays unverified, used only by the owner's own account).

**Quota (builder note):** `videos.insert` has its own daily bucket (default 100 calls). Google's
pages disagree on its unit cost (100 or 1,600), so `doctor` reads the project's Quotas page values
from config rather than hard-coding them.

### 6b. What runs when (my call)

- **Claude steps happen in interactive sessions**, started by the owner with `/yt-week` (desktop,
  or phone via Remote Control). Every step that needs Claude (research, script, scene writing,
  probes, Short span picking, `/yt-package`, `/yt-seo`, `/yt-chapters`) runs **before** the
  overnight queue, right after the gate that unblocks it. Gates block by the session asking and
  ending its turn; `state.json` holds where it stopped, so a new session resumes.
- **The overnight queue is pure Python:** `python -m pipeline.overnight` renders, mixes, burns
  captions, makes `out/thumbnail.jpg` and renders Shorts for every episode in `packaged`. It does
  not upload. The session starts it in the
  background under `caffeinate -i` so the Mac stays awake. No `claude -p`, no API bill.
- **Timed checks are a launchd job** (`pipeline/launchd/com.ytpipeline.daily.plist`), once a day:
  `python -m pipeline.daily` checks privacy status of `uploaded_private` episodes and pulls retention
  for episodes published 72 h or more ago, retrying daily until rows exist. Pure Python, no Claude.

- `published*` is set by the owner publishing in YouTube Studio; the pipeline detects it by polling
  the video's privacy status, it never changes it.
- **Narration:** at `narrated`, the step waits for owner takes in `raw/`. If the owner marks the week
  as "no recording", `voice/clone.py` generates the takes instead and `state.json` records
  `voice: clone` so the upload step sets the synthetic-content disclosure.
- Pipeline B replaces `narrated -> scene_built -> GATE 2 -> rendered` with
  `recorded -> transcribed -> cut -> [GATE 2: rough cut] -> finished`.
- Each state transition writes `state.json` before and after the step, so a crash resumes at the
  last completed state.

### 6c. Pipeline A Shorts (my call)

A Pipeline A Short is a **15-60 s time span of the finished film, rendered as 9:16 with the film's
own narration**. `/yt-shorts` picks spans that already open on a complete thought (its rule 1). The
new first line it writes becomes a **2-second on-screen hook card**, not new narration, so Shorts
add no recording time and never need the clone voice. If the owner wants spoken hooks, they read
the three lines at the end of their recording session (about 3 min) and the pipeline uses them.

### 6d. Images (decided: free sources only, no AI stills in v1)

Allowed in v1, each recorded in `credits.md` with source and licence:

1. Wikimedia Commons via `fetch_commons.py` (free licences only; it already refuses the rest).
2. Logos: Commons files tagged public-domain text logo, or the company name set as a wordmark in code.
3. Filings, annual reports, headlines and charts: **recreated in code**, labelled "recreation",
   quoting only words that were really written (cinematic-film rule 7), numbers from `sources.md`.
4. Company press-kit images only when the kit's terms allow editorial reuse; the terms URL goes in
   `credits.md`.

Never: news-agency photos, screenshots of paywalled articles, other channels' footage.

## 7. Weekly rhythm (what `/yt-week` does)

Synced to the code (R28): overnight never uploads; the private upload is Thursday's step.

| When | Step | Owner |
|---|---|---|
| Monday | Read last four retention reports and `/yt-viral` output; propose 4 topics with the angle, the one turning point, and why it fits | Picks 2 (5 min) |
| Monday-Tuesday | `/yt-research` then `/yt-script` (5 hooks scored, script with sources) for both | **Gate 1** for both (60 min) |
| Tuesday-Wednesday | Owner records narration (or marks clone week); scene build; probes; 30-s draft | Record (60 min), **Gate 2** (30 min) |
| Overnight | Full render, sound, captions, thumbnail, Shorts | none |
| Thursday | Final watch, choose title from top 3; after Gate 3, upload as private (by hand from `UPLOAD.md` until `api_audited`, then `pipeline.youtube.upload --live`), publish and schedule in Studio | **Gate 3** (30 min) |
| +72 h | Retention pulled, report written | none |

## 8. Code style

Match the existing tools: single-file, standard-library-first, a module docstring that is also the
`--help` text, honest about limits, no invented numbers.

```python
#!/usr/bin/env python3
"""upload.py - upload an episode as a PRIVATE draft. Never publishes.

    python -m pipeline.youtube.upload --episode jio-400m
    python -m pipeline.youtube.upload --episode jio-400m --dry-run   # print the request body only
"""
from pipeline.episode import Episode

def body(ep: Episode) -> dict:
    return {
        "snippet": {"title": ep.meta("title.txt"), "description": ep.meta("description.md"),
                    "tags": ep.meta_lines("tags.txt"), "categoryId": "27"},   # Education
        "status": {"privacyStatus": "private",                              # hard-coded, never a parameter
                   "selfDeclaredMadeForKids": False,
                   "containsSyntheticMedia": ep.uses_synthetic_media()},
    }
```

Conventions: snake_case modules, one CLI per module via `python -m`, `--dry-run` on every step that
calls an external API, `--json` where output is read by another step, errors name the fix.

## 9. Testing strategy

- **Unit (pytest):** state machine transitions and resume; `body()` always private; synthetic flag
  set when `voice: clone` or AI stills present; retention CSV conversion matches what
  `retention.py` reads; Shorts span selection stays within 15-60 s and inside video length.
- **Contract tests with recorded fixtures** for YouTube and ElevenLabs responses; no live API calls in
  the test suite.
- **Dry-run end to end:** `pytest -m e2e` runs one fixture episode (the `cinematic-film` 25-s
  template) through every state with external calls in dry-run, producing real MP4s at 640x360.
- **Live smoke test, owner-run once:** upload a 10-s test clip as private to the real channel, then
  delete it by hand.
- Target: every module in `pipeline/` has tests; `pytest -q` passes before any commit.

## 10. Boundaries

- **Always:** upload as `private`; record sources and credits; set the synthetic-content flag when the
  clone voice or realistic AI imagery is used; run `pipeline.doctor` and `pytest` before declaring a
  step done; stop at the three gates.
- **Ask first:** new dependencies; any paid API not listed here; changing the existing `yt-*` skills'
  behaviour; anything touching the cinematic-film plugin; committing or pushing.
- **Never:** make a video public or scheduled-public; store OAuth tokens or API keys in the repo
  (`~/.config/yt-pipeline/` only, gitignored); scrape logged-in pages; use AI likenesses of real
  people; use copyrighted news photos or footage; give investment advice on the channel.

## 11. Open questions

1. ~~Upload route~~ **Decided:** apply for the audit now; upload by hand until it is approved (6a).
2. **Pipeline B footage:** what is on screen (talking head, screen recording, B-roll, a mix), and is
   it the same channel? Decides face tracking, cut style and whether B shares the weekly plan.
3. ~~AI stills in v1~~ **Decided:** no. v1 uses only the free sources in 6d; no paid image API.
   The synthetic-content flag is then driven only by the clone voice. Revisit after the format is proven.

Not blocking the build, needed before the first episode:

- Channel name and the look rotation for A (assumed: `night`, `charcoal`, `paper`).
- The owner creates the ElevenLabs voice clone and pays for the plan that allows it (phase 2).
- Thumbnails (my call): v1 renders a still from the scene with the 3-word text from `/yt-package`;
  the owner can replace it at Gate 3.

## 12. Risks

| Risk | Mitigation |
|---|---|
| 9:16 render of a 16:9 scene frames badly | Spike in phase 1: render one span at 1080x1920. Fallback: 16:9 render, centre crop over a blurred copy via ffmpeg |
| 10-min scene files are slow for Claude to write and review | Build per section (one cluster per take), probe each section before the next |
| Render time: about 1 h per 10 min at 1080p | Renders run overnight; two per night fits |
| YouTube API quota and upload cost | Two uploads a week plus captions is far below the default daily quota; check the current per-call cost at setup |
| Custom thumbnails need a verified channel | `doctor` checks; owner verifies the channel by phone once |
| Retention data lags 2-3 days | Pull at +72 h, retry daily until rows exist |
| Factual error in a published video | Gate 1 requires a source per claim; corrections go in the pinned comment via `/yt-comment` |

## 13. Phases

1. **Shared core + Pipeline A, narrated by the owner:** episode state, research skill, orchestrator,
   upload-ready folder, retention loop, Shorts spike, **API audit application drafted and submitted
   by the owner**. Done when two real episodes are published and their retention reports exist.
   When the audit is approved: set `api_audited = true`, run the live smoke test, switch to API upload.
2. **Clone fallback:** `voice/clone.py` and the disclosure flag.
3. **Pipeline B:** after open question 1 is answered.
