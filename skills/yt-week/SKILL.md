---
name: yt-week
description: >-
  Run the owner's weekly session for the business case-study channel: check
  the environment, move every episode one gate forward, propose Monday's
  topics, and drive research, script, narration, scene, packaging, overnight
  render and upload hand-off. Use for "run my week", "what's next on the
  episodes", "start a new episode", or at the start of any pipeline session.
---

# yt-week

The orchestrator. One session, one state machine, three gates. It does the work between gates and
stops at each one; the owner decides at the gate. A new session resumes from `state.json`, so
nothing already approved is redone.

```bash
PY=~/.venvs/yt-pipeline/bin/python                     # pipeline venv; run everything from the repo root
CPY=~/claude-folder/.venv-cinematic/bin/python         # cinematic-film venv (config.toml cinematic_python)
PLUGIN=~/.claude/plugins/cache/cinematic-skill/cinematic-skill/1.0.1/skills/cinematic-film
```

Read the plugin, never write inside it. `<slug>` is the bare slug or the full folder name; `<ep>` below
means `episodes/<folder>`.

## Hard rules

- **Never make anything public, scheduled or unlisted.** Uploads are `private`. The owner publishes.
- **Never skip a gate.** A gate is passed only when the owner says so in their own words in this chat
  ("approved", "ship it", "go"). Silence, "looks fine so far" or your own judgement is not approval.
  Do not run `episode approve` without it. A gate can only be approved in the state right before
  it (gate 1 at `researched`, gate 2 at `scene_built`, gate 3 at `shorts_rendered`); `approve`
  refuses anywhere else.
- **Stop at a gate by asking and ending the turn.** Do not start the next step in the same turn.
- **You must be able to look at images.** Scene quality is judged by rendering stills and looking at
  every one; no check in code replaces that. If you cannot open and inspect PNG/JPG files, stop
  before step 7 (the scene) and tell the owner this session cannot build the scene.
- Nothing invented: every number and claim has a source (`/yt-research`); every image has a source
  and licence in `<ep>/film/credits.md` (generated from `film/photos.json`).
- No AI images in v1 (`documentary` and `motion2d`, spec 6d). Allowed there: Wikimedia Commons via `fetch_commons.py`, logos from Commons
  or a wordmark set in code, filings, reports, headlines and charts recreated in code and labelled
  "recreation" with numbers from `sources.md`, and press-kit images only when the kit's terms allow
  editorial reuse (put the terms URL in that image's `photos.json` entry). Never news-agency photos, paywalled
  screenshots or other channels' footage.
- **Exception for `style = "genvideo"` (v2):** AI stills and clips are allowed *only* for `genvideo`
  episodes, never depicting real identifiable people, never masquerading as real archival footage,
  always disclosing synthetic media (`containsSyntheticMedia`), and always generated in an attended
  step (never overnight: `GENVIDEO_NO_SPEND=1`) after owner keyframe approval (`film/keyframes_approved.json`).
- Anything the check does not catch is still on you: after a failed command, name the error and
  the fix, then fix it. Do not paper over a state error.

## 1. Environment check

```bash
$PY -m pipeline.doctor
```

One line per check: `ok` or `FAIL <fix>`. Any `FAIL` stops the session: say what failed and the
fix it printed (ffmpeg, plugin path, venvs, `config.toml`, OAuth token, free disk of at least 20 GB).
`elevenlabs_key`, `gemini_key`, `genvideo_rates`, and `api_audit` lines are informational. Tell the owner if `api_audit` says uploads
are manual or `genvideo_rates` warns that pricing is unverified/stale before a paid `genvideo` run.

## 2. Where every episode is

```bash
$PY -m pipeline.episode list              # folder name <TAB> state
$PY -m pipeline.episode status <slug>     # state, voice, look, video_id, approvals, last error
```

If `status` shows a last error, read it first and fix its cause before acting. Errors belong to the
current state: every successful transition and every `reset-to` clears them, so a last error is
always still unresolved. Then, per episode,
by state. Never skip a state; `advance` only moves one step.

| state | what to do |
| --- | --- |
| `proposed` | `/yt-research` (section 4), then `/yt-script`; advance to `researched` |
| `researched` | Gate 1 (section 5) |
| `script_approved` | narration (section 6) |
| `narrated` | scene, images, probes, look (section 7) |
| `scene_built` | Gate 2 (section 7) |
| `look_approved` | packaging, then `/yt-shorts`, then `packaged` (section 8) |
| `packaged` | the overnight run is due or running (section 8) |
| `rendered` | the Shorts step failed or has not run: read the last error in `status`, fix it, re-run `$PY -m pipeline.overnight` (it resumes); Gate 3 never starts here |
| `shorts_rendered` | Gate 3 (section 9) |
| `final_approved` | `pipeline.package.ready` (section 9) |
| `ready_to_upload` | waiting for the owner to upload and paste the link |
| `uploaded_private` | the owner publishes in Studio; the daily job notices |
| `published`, `analysed` | nothing to do; `reports/retention.txt` exists once analysed |

## 3. Monday mode: pick the topics

Run this when the owner starts the week with no open `proposed` episodes.

1. Read the channel's numbers: `$PY -m pipeline.analytics pull` then `$PY -m pipeline.analytics
   report` (the daily job also pulls a snapshot each night, into `~/.config/yt-pipeline/analytics/`,
   which survives when episode folders are moved). Read, per video: views, average share watched,
   percent still watching at 0:10 / 0:30 / 1:00 (target 65% at 0:10), and how much came from the
   subscriber feed and from paid promotion. A video with paid views mixed in, or fewer than 20
   views, says little about its hook. Then read the last four `reports/retention.txt` across
   `episodes/*/reports/` if they exist. Pull out the pattern: where people left, which hooks held.
   Impressions and click-through rate are not in the API; ask the owner for them from Studio.
2. Run `/yt-viral` for the niche: business case studies, India and Asia angle, global audience.
3. Propose **four topics**. For each: the angle, **the one turning point** of the story, and why it
   fits this channel and what the retention reports said. No invented numbers.
4. The owner picks two. Create them:

```bash
$PY -m pipeline.episode new <slug> --pipeline A     # creates episodes/<ISO-year>-W<week>-<slug>/
```

With no flags the episode gets the default profile: `business`, `en-IN`, `documentary`. For
another category, language or style add `--category`, `--language` or `--style` (one pack that is
not stable at most; see "Profiles" in AGENTS.md). The topic framing above is the business
category's `packs/categories/business/brief.md`: for another category, read its brief instead.

Slugs are lowercase words joined by hyphens (`jio-400m`). Then go to section 4 for both.

## 4. Research and script (`proposed`)

1. Run `/yt-research` for the episode: fact sheet, `sources.md`, and a `script.json` where every
   line with a number or a factual claim cites a source. It ends with
   `$PY -m pipeline.sources --episode <slug>` exiting 0.
2. Run `/yt-script` for the hook: five hooks off the 21 formulas, scored by `hookscore.py`, the top
   two kept, then the spoken script written into `<ep>/script.json` (the **root** file, canonical:
   the sources check and Gate 1 read it) in the cinematic-film format. It ends with
   `$PY -m pipeline.hook --episode <slug>` exiting 0: open on the conflict and keep the backstory
   until after 0:30 (the first film lost half its viewers in 10 s, then the rest at its 0:20
   backstory).
3. Back in `/yt-research`: mark every line's `sources` and `claim`, and run
   `$PY -m pipeline.sources --episode <slug>` until it exits 0. The order is sources, then script,
   then marking, then the check.
4. Only here, never inside `/yt-research`: `$PY -m pipeline.episode advance <slug> researched`.

## 5. Gate 1: script and facts

Show the owner, in this order: the script (beat by beat, with the runtime at the language pack's `words_per_minute`, 150 for
en-IN; a pack with 0 shows the runtime as unmeasured),
the hook panel with the two best hooks and their scores, and the output of
`$PY -m pipeline.sources --episode <slug>` and `$PY -m pipeline.hook --episode <slug>` (both must be
clean; show them either way, with the hook check's note on the hook's score), and the facts line of
`$PY -m pipeline.evals --episode <slug> --only facts`: every number it lists as not on the cited
page, or as unverified because the site refused the fetch, is one to read and fix or explain before
asking. Then ask, and end the turn: **Gate 1: approve the script and the facts?**

On an explicit yes:

```bash
$PY -m pipeline.episode approve <slug> 1 --note "<what the owner said>"
$PY -m pipeline.episode advance <slug> script_approved
```

`approve 1` re-runs the sources check itself and refuses on any problem. If the owner asks for a
change after approval, edit the script, and **if any line's text or numbers changed** (not only
punctuation or the `spoken` form), the approval no longer covers it:

```bash
$PY -m pipeline.episode reset-to <slug> researched    # clears gates 1, 2 and 3
$PY -m pipeline.sources --episode <slug>              # fix until it exits 0
$PY -m pipeline.hook --episode <slug>                 # an edited opening can break the 30-second rule
```

Then show Gate 1 again and get a fresh yes. The code does not catch script edits; this step does.

A changed line also changes the audio: the take that holds it must be re-recorded (or re-synthesised
on a clone week), then `split_takes.py` and `build_narration.py` re-run (section 6) and the affected
probes re-checked. Never patch one line into an existing take.

## 6. Narration (`script_approved`)

**Scaffold the film project once** (skip if `<ep>/film/scene.py` exists). `episode new` leaves
`film/` empty; the plugin's `new_project.py` fills it with the template (`photos.json`, `scene.py`,
`audio/takes/`, `assets/`, `out/`) and refuses a non-empty folder. Its `script.json` is then replaced
by a symlink to the canonical root script, so the film can never drift from what Gate 1 approved:

```bash
$CPY $PLUGIN/scripts/new_project.py <ep>/film --title "<working title>"
ln -sf ../script.json <ep>/film/script.json       # relative to film/, so it points at <ep>/script.json
```

**A `motion2d` episode** (style `motion2d` in `episode status`) scaffolds from the repo instead:
`cp -R templates/motion2d/ <ep>/film` (what its engine's `scaffold` runs), then the same
`script.json` symlink. The narration steps below are the same for both styles (the plugin's
`tts_say.py`, `split_takes.py`, `build_narration.py` write `audio/timing.json`, which motion2d
reads). Read `motion2d/README.md` before section 7; there, `motion2d/cli.py prepare`,
`probe` and `strip` take the place of `prep_assets.py` and `render.py --probe/--strip`, and the
look is the scene's `Film(doc, theme=...)` (`ledger`, `monsoon`, `steel`). Before Gate 2 also run
`$PY -m pipeline.filmcheck idle --episode <slug>` and `safe --episode <slug> --size 1920x1080`.

All plugin scripts take `--project <ep>/film` and resolve **relative** paths (`--out`, `--audio`)
against that folder; give anything outside `film/` relative to `film/` (e.g. `../out/x`), never absolute:
`burn_captions.py` crashes on an absolute `--out` (R20).

Ask the owner for their takes. The owner records the approved script, one take per script `take`,
and drops the files into `<ep>/raw/`. Wait for them, or for "clone week".

**Owner recorded.** Copy each take to `<ep>/film/audio/takes/<take>.wav` using the take's name from
`script.json` (`T01_open.wav`); ffmpeg reads any format, so convert with `ffmpeg -i` if it is not
wav. Then:

```bash
$CPY $PLUGIN/scripts/split_takes.py --project <ep>/film       # times every line; flags lines that run together
$CPY $PLUGIN/scripts/build_narration.py --project <ep>/film   # writes audio/narration.m4a and audio/timing.json
```

Listen to every flagged line, fix with `audio/overrides.json` or ask for a re-record of the whole
take (see `$PLUGIN/references/voice.md`). Never patch a single line from another take.

**Clone week.** The owner says "clone week" when they cannot record. Generate the takes; the command
sets the voice to clone only once every take succeeds, which is what turns on the synthetic-content
disclosure at upload:

```bash
$PY -m pipeline.voice.clone --episode <slug>
```

`pipeline.voice.clone` needs the ElevenLabs key; `doctor` reports it. Then run
`split_takes.py` and `build_narration.py` as above. After the clone takes, `split_takes.py` may flag
too few pauses: re-run the clone or use `audio/overrides.json`, and never mix in an owner take.
If the owner records after all:
`$PY -m pipeline.episode voice <slug> owner`.

**A `genvideo` standalone Short** (`--style genvideo --mode standalone_short`, see `packs/styles/genvideo/STYLE.md`):
- Scaffold via `packs/styles/genvideo/engine.py` (`scaffold`), symlink `../script.json`, and run
  `python -m pipeline.genvideo.cli validate --project <ep>/film`.
- **Narration (`script_approved -> narrated`):** run `python -m pipeline.genvideo.cli tts --project <ep>/film`
  (attended `gemini-3.8-flash-tts`, `--presentation short`) then `timing` to write `narration.m4a` and `timing.json`.
- **Keyframes & clips (`narrated -> scene_built`), attended only, and they spend money:**
  1. Rehearse for free first: `python -m pipeline.genvideo.cli keyframes --project <ep>/film --provider dryrun`,
     then `approve-keyframes` and `make-clips` the same way, to see the flow work.
  2. Tell the owner the estimate (`cli validate` prints it) and ask for the exact amount. Only with
     their figure: `python -m pipeline.genvideo.cli keyframes --project <ep>/film --approved-usd <amount>`.
     The cap is the smaller of that and `genvideo_cost_cap_usd`.
  3. Look at `film/out/probe/keyframes.jpg` yourself, show it to the owner, and record their approval
     with their message quoted exactly: `cli approve-keyframes --project <ep>/film --owner-words "<their words>"`.
     Never write their words for them; a changed keyframe needs a new approval.
  4. `cli make-clips --project <ep>/film --approved-usd <amount>`: each clip is QC-checked, with at most
     `genvideo_max_rerolls` rerolls; every paid call lands in `film/cost_ledger.jsonl`.
  5. Then probe/strip (`cli.py probe/strip`), `filmcheck fonts/glyphs/safe`, and a 30 s draft before Gate 2.
- **Overnight & upload:** `overnight.py` enforces `GENVIDEO_NO_SPEND=1`, renders `out/shorts/short1.mp4`
  (15–180 s, 9:16, `-13 LUFS`, no `final.mp4` or `thumbnail.jpg`), and `upload_shorts.py` uploads
  with `containsSyntheticMedia = True`.

When `audio/timing.json` exists: `$PY -m pipeline.episode advance <slug> narrated`.

## 7. Scene, images, probes, look (`narrated`) and Gate 2

0. **Look and variety, first, before any scene code** (a look change later forces a rebuild). Pick
   the look (`wall`, `slate`, `charcoal`, `paper`, `studio`, `blueprint`, `night`), the board layout
   and the opening structure against the previous episode, record the name, and use that same name in
   `Film(look=...)` when you write `scene.py`:

```bash
$PY -m pipeline.episode look <slug> <look-name>
$PY -m pipeline.episode list                      # then `status <other-slug>` for the previous episode's look
```

   **No two consecutive episodes reuse the same look, board layout and opening structure** (spec
   success criterion 8). Compare `status`'s `look:` with the previous episode's; if the board layout
   (cluster arrangement, camera path) or the opening (first five seconds: what appears, in what
   order) would match, change those too. `episode look` only records the name; the real look is the
   `Film(look=...)` argument. Tell the owner what you compared and what differs.
1. **Images** (only the sources in the hard rules). The image list is `<ep>/film/photos.json`: one
   entry per image with `id`, `kind`, `what`, and for non-Commons images `url`, `credit`, `license`,
   `source` (a press kit's terms URL goes in `source`). Archive images:
   `$CPY $PLUGIN/scripts/fetch_commons.py search "<query>"` or `category "<name>"` to find them, add
   the chosen ones to `photos.json`, then `fetch_commons.py get --project <ep>/film` downloads them
   (free licences only; it refuses the rest). Recreations drawn in code go in the `recreations` list
   of `photos.json`, labelled as recreations. Then write the credits:

```bash
$CPY $PLUGIN/scripts/fetch_commons.py credits --project <ep>/film     # regenerates film/credits.md from photos.json
```

   `credits` rewrites the whole file, so never hand-edit `credits.md`: change `photos.json` and re-run.
   Every image has a row there: source, licence, credit.
2. `make_map.py` if the story travels, then `prep_assets.py --project <ep>/film`.
3. **Scene, one take at a time**, with the look from step 0 as `Film(look=...)`. Write `film/scene.py` as one board with a cluster per take (read
   `$PLUGIN/references/film.md`; patterns in `$PLUGIN/assets/template/scene.py`). After each take:

```bash
$CPY $PLUGIN/scripts/render.py --project <ep>/film --probe 1.0,6.2,11.5 --size 1280x720   # stills in film/out/probe/
$CPY $PLUGIN/scripts/render.py --project <ep>/film --strip 17.9:21.6:12 --size 1280x720    # contact sheet of a big camera move
```

   Probe one still per line of that take, look at all of them, fix, then start the next take.
   Check the self-review list in the plugin SKILL.md (dark ink on a dark board is invisible), and
   these, each of which reached the owner once:
   - **Is every frame full?** Cards on a bare board read as "low quality". Layer each cluster over a
     dimmed photo backdrop, with real document rows, receipts, charts and paper cards, not slide panels.
   - **Is every number legible at phone size**, and every symbol drawn (no boxes for the rupee sign)?
   - **Does anything overlap** (a stamp over a caption, a card over a receipt's total, a label over
     its card)? **Does anything run off the frame** while the camera is still?
   - Does the hook open on a settled camera, not mid-move?
   Then run the glyph check; fix every FAIL (usually: export the scene's fonts for the captions):

```bash
$PY -m pipeline.filmcheck fonts --episode <slug>     # copies scene.py's caption fonts into film/fonts/
$PY -m pipeline.filmcheck glyphs --episode <slug>    # exit 0: every caption character has a glyph
```

   Then score the probe stills, and look again at the lowest five it names (sparse, small text, low
   contrast, a glyph box, a dead band). It is a score, not a pass: it narrows where to look.

```bash
$PY -m pipeline.evals --episode <slug> --only visuals --stills film/out/probe
```

4. **The 30-second draft.**

```bash
$CPY $PLUGIN/scripts/render.py --project <ep>/film --t0 0 --t1 30 --size 1280x720 \
  --out out/draft.mp4 --audio audio/narration.m4a        # writes <ep>/film/out/draft.mp4
```

5. `$PY -m pipeline.episode advance <slug> scene_built`.

**Gate 2.** Show the opening still, a few look stills and the path to `draft.mp4`, plus the
variety comparison. Ask and end the turn: **Gate 2: approve the look and the 30-second draft?** On
an explicit yes:

```bash
$PY -m pipeline.episode approve <slug> 2 --note "<what the owner said>"
$PY -m pipeline.episode advance <slug> look_approved
```

## 8. Package, shorts, overnight (`look_approved`)

Everything that needs Claude happens now, before the overnight run. Make a draft SRT for the
transcript tools (the real captions are built overnight). Give `--out` as a path relative to
`film/`: `burn_captions.py` crashes on an absolute `--out`:

```bash
$CPY $PLUGIN/scripts/burn_captions.py --project <ep>/film --srt-only --out ../reports/draft.srt
```

| skill | writes |
| --- | --- |
| `/yt-package` | `meta/title.txt` (the winner: one line, <= 100 characters), `meta/thumbnail.json`, and `reports/titles.txt` (the top three titles with their `title.py` scores, one per line) |
| `/yt-seo` | `meta/description.md` and `meta/tags.txt` (tags total <= 500 characters, one per line) |
| `/yt-chapters` | `meta/chapters.txt` from `reports/draft.srt` |
| `/yt-shorts` | `meta/shorts.json` |

Formats the code reads:

- `meta/thumbnail.json`: `{"text": "<1 to 3 words>", "t": <seconds into the film>}`. The text must
  not repeat the title. `t` is a frame with the subject clear of the bottom bar where the text sits.
- `meta/description.md` is at most 5000 bytes UTF-8 and **must contain the chapters block
  (`meta/chapters.txt`) and the credits block (`film/credits.md`) verbatim**; the package check
  fails without them. Paste both in, then re-count the bytes. If it is over, trim prose, never the
  credits.
- `meta/chapters.txt`: lines like `0:00 Title`; first at `0:00`, at least three, each at least 10 s.
- `meta/shorts.json`: `[{"t0": 41.0, "t1": 72.5, "hook": "three-word card"}, ...]`, three Shorts,
  each 15 to 180 s (cut-downs of a long video: aim for 20-55 s, as /yt-shorts says), inside `0` and the film's total length (`film/audio/timing.json`
  `total_duration`). `hook` is the on-screen card for the first 2 seconds, not narration.

**/yt-shorts here (R13):** pick spans that open on a complete thought and end on a line. Shorts
render natively at 1080x1920, which shows the same world width as the 16:9 film plus three times
the height: a cluster laid out side by side sits small in the middle and its wide cards run off the
edges. So give every cluster a Short covers a **portrait layout** in `scene.py` (one centred column,
cards stacked, a 9:16 camera; the pattern and the reasons are in `templates/film/portrait.py`), keep
the 16:9 branch unchanged, then check it until clean and look at vertical probes:

```bash
$PY -m pipeline.filmcheck frames --episode <slug>     # exit 0: nothing clipped in any Short span
$CPY $PLUGIN/scripts/render.py --project <ep>/film --probe <t,...> --size 540x960
```

`MODE = "crop"` in `pipeline/shorts/render.py` (the 16:9 film letterboxed over a blurred copy) is
a last resort: the owner rejected it as not mobile-friendly, because the content fills only a third
of the screen. Also write `meta/shorts_upload.json` (title with #Shorts, a short description with
its sources and `{video_url}` for the main video's link, tags) for the Shorts upload.

**Run `/yt-shorts` before advancing.** The overnight run needs `meta/shorts.json`; a rendered
episode without it fails at the Shorts step.

When all five meta files and `film/credits.md` exist, advance and start the render:

```bash
$PY -m pipeline.episode advance <slug> packaged
$PY -m pipeline.overnight --dry-run          # optional: print the commands, run nothing
$PY -m pipeline.overnight                    # run in the background; it re-executes itself under caffeinate -i
```

Start `$PY -m pipeline.overnight` as a background task so the session can end. It renders, mixes,
burns captions, makes `out/thumbnail.jpg`, advances each episode to `rendered`, then renders its
Shorts and advances to `shorts_rendered`. A failure is recorded in the episode's `status`; re-running
resumes at the failed step. It first checks that `prep_assets.py` has prepared `film/` (fails at
`preflight` otherwise: run the command it prints, after any change to `photos.json`), and it kills
any step that runs past its limit (render 6 h, other steps 30 min; `render_timeout_minutes` and
`step_timeout_minutes` in config.toml). A timeout is almost always a missing image: probe the scene. Tell the owner: render takes about an hour per ten minutes of film.

## 9. Gate 3 and hand-off (next session: `shorts_rendered`)

Confirm `status` shows `shorts_rendered` and no last error. Run `$PY -m pipeline.evals --episode
<slug>` (facts, a frame per line of the final film and of each Short, loudness and pacing) and
include its summary, `reports/evals.txt`, in what you show. Show the owner: `out/final.mp4`, the top
three titles with their scores (read `<ep>/reports/titles.txt`), `out/thumbnail.jpg`, the Shorts in `out/shorts/`,
and `film/credits.md`. Ask and end the turn: **Gate 3: approve the final cut, the title and the
thumbnail?** If they change the title, edit `meta/title.txt`; if they want a different thumbnail
frame, edit `meta/thumbnail.json` and re-run `python -m pipeline.package.thumbnail --episode <slug>`.

On an explicit yes:

```bash
$PY -m pipeline.episode approve <slug> 3 --note "<what the owner said>"
$PY -m pipeline.episode advance <slug> final_approved
$PY -m pipeline.package.ready --episode <slug>     # validates every file and limit, writes UPLOAD.md, advances to ready_to_upload
```

`ready` prints each problem and exits 2 on any (missing file, title over 100 characters, description
over 5000 bytes, bad chapters, credits or chapters missing from the description, tags over 500
characters); fix and re-run. It changes only an episode that passes.

**Upload follows `docs/api-audit/README.md`.** Until `api_audited = true` in
`~/.config/yt-pipeline/config.toml`, the owner uploads by hand: follow `<ep>/UPLOAD.md` in YouTube Studio as
**private** (title, description pasted as is, tags, thumbnail, captions file, the altered or synthetic
content answer, made for kids: No), then paste the video URL back to you:

```bash
$PY -m pipeline.episode link <slug> <youtube-url>     # records the id; moves ready_to_upload -> uploaded_private
```

Only once `api_audited` is true (after the lock test or the audit in that README), you may offer
`$PY -m pipeline.youtube.upload --episode <slug>` first as a dry run (prints the body and files),
and `--live` only if the owner asks; it uploads private and records the link itself. Never
change `api_audited` yourself. If `doctor` says `WARN api_audit` (the flag is true but there is no
`~/.config/yt-pipeline/api-lock-test.md` record of the lock test), tell the owner before any API
upload: an unaudited project's uploads may be locked to private for good.

The Shorts go up the same way, after the main video (their descriptions link to it):

```bash
$PY -m pipeline.youtube.upload_shorts --episode <slug>          # dry run
$PY -m pipeline.youtube.upload_shorts --episode <slug> --live   # only if the owner asks; private; resumes
```

Without the API, the owner uploads `out/shorts/short*.mp4` in Studio with the text from
`meta/shorts_upload.json`. Either way, the owner sets each Short's related video in Studio.

Disk: each episode takes 2 to 3 GB. After the upload, `$PY -m pipeline.archive --episode <slug>`
lists the render scratch it would remove (a dry run; `--yes` deletes) and keeps everything a re-render
needs. `--final` also removes the uploaded videos, only once the episode is published. Do not move
episode folders by hand: the daily job and retention reports read them where `episodes_dir` says.

Publishing is the owner's step in Studio, after Gate 3, Thursday by the rhythm. The daily job
(`python -m pipeline.daily`) notices it and pulls retention 72 hours later.

## The weekly rhythm

| When | Step | Owner |
| --- | --- | --- |
| Monday | read the last four retention reports and `/yt-viral`; propose four topics | picks two (5 min) |
| Monday-Tuesday | `/yt-research` then `/yt-script` for both | **Gate 1** (60 min) |
| Tuesday-Wednesday | takes (or clone week); scene; probes; 30-s draft | records (60 min), **Gate 2** (30 min) |
| Overnight | render, sound, captions, Shorts | none |
| Thursday | final watch, upload from `UPLOAD.md`, publish in Studio | **Gate 3** (30 min) |
| +72 h | retention pulled, report written | none |

## What to hand back each session

- the doctor result, and every episode's state before and after
- the gate you stopped at and what the owner needs to look at
- any error and its fix

Nothing here publishes. The owner uploads and publishes. The last line of every run is the
question: **ship it, or change it?**
