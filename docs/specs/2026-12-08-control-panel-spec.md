# Spec: the control panel, a local web UI over the pipeline

Status: DRAFT for owner review · 2026-12-08 · sits on top of `2026-12-07-content-pipeline-spec.md`
and `2026-12-08-profiles-spec.md`; changes neither

## 1. Objective

Each episode now has a profile (category, language and style) and moves through 14 states and
3 gates. It also has overnight progress, Shorts, check results and, once genvideo lands, a spend
budget and keyframe approvals. All of that is managed headless today, from the terminal or
through the agent. The control panel shows it all in one place and lets the owner act on it.

The panel is a **view and a remote control**. It holds no pipeline logic.

- Every fact it shows is read from the files the pipeline already writes.
- Every action it offers runs an existing CLI command and shows that command's output.
- When the panel and the CLI disagree, the CLI is right and the panel has a bug.

## 2. What already exists (the panel's only inputs)

| Source | What the panel reads from it |
| --- | --- |
| `episodes/<folder>/state.json` | state, `progress`, the last failure, gate approvals |
| `episodes/<folder>/profile.toml`, via `pipeline.profile.load` | the profile, experimental packs, checks that are switched off |
| `packs/*/*/pack.toml`, via `pipeline.profile.all_packs` | the pack list and each pack's status |
| `episodes/<folder>/meta/*.json`, `sources.md`, `film/script.json` | the script, sources, Shorts spans, thumbnail text |
| `film/out/probe/*.jpg`, `out/*.mp4`, `out/thumbnail.jpg` | stills, renders, the thumbnail |
| `python -m pipeline.doctor` | environment checks |
| `python -m pipeline.overnight --dry-run --episode X` | the render plan |

Commands the panel may run (§5), and only these:

- `pipeline.episode`: `new`, `profile`, `approve`, `reset-to`, `status`, `list`
- `pipeline.filmcheck` (`glyphs`, `frames`, `fonts`)
- `pipeline.sources`
- `pipeline.doctor`
- `pipeline.overnight --dry-run`

## 3. Screens

1. **Board** (`/`)
   - One row per episode, showing:
     - the slug;
     - the state, as a 14-step bar with the 3 gates marked;
     - the profile, with an experimental pack shown in amber;
     - the last failure, if any;
     - the next step, as a command line that can be copied.
   - A strip along the top shows the `doctor` summary and the stable and experimental packs.
2. **Episode** (`/e/<slug>`), in tabs:
   - **Overview:** the state history, the profile, and the checks that are switched off.
   - **Script:** the `script.json` lines with each claim's source link, and the `sources.py` result.
   - **Look:** the probe stills in a grid, and the result of `filmcheck frames` and `glyphs`.
   - **Render:** overnight `progress` per step, the dry-run plan, and links to the files.
   - **Shorts:** the spans, the hook text, and the rendered Shorts.
   - **Package:** the title, description, thumbnail, and the `ready.validate` result.
3. **Gate** (`/e/<slug>/gate/<n>`)
   - The evidence that gate needs, all on one page:
     - Gate 1: the script, its sources and its runtime at the pack's `words_per_minute`.
     - Gate 2: the stills and the frame checks.
     - Gate 3: the final film, the Shorts and the package.
   - Below the evidence: **Approve**, **Send back** (runs `reset-to` with a state chosen from a list) and a note field.
   - Approve runs `python -m pipeline.episode approve <slug> <n>`. The note is saved next to the approval, with the time.
4. **New episode** (`/new`)
   - Fields: the slug and three drop-downs for the category, language and style.
   - The drop-downs offer only packs that load.
   - The form refuses a second non-stable pack before submitting. The CLI's own check still runs and has the final say.
5. **Packs** (`/packs`): each pack's `pack.toml`, its status and reference episode, and the reason any folder is not a pack.

Phase B adds the genvideo screens: spend against the cap, the keyframe approval grid
(`keyframes_approved.json`) and the bake-off results. They follow that spec's §12 decisions.

## 4. Approvals and who may click

Gates need the owner's own words. In the panel, a click on Approve **is** those words, so:

- Approve and Send back are the only buttons that change a gate. Nothing approves anything
  automatically, in bulk or on page load.
- Each approval is recorded in `state.json`. The record holds the source (`"panel"`), the time
  and the note. The CLI records `"cli"` as the source the same way.
- The panel shows exactly what it is about to run before it runs it.

## 5. Actions

- **How commands run.** Each action is a subprocess of the pipeline's Python with a fixed list
  of arguments. User text is passed only as separate arguments, never through a shell.
- **Output.** stdout and stderr appear on the page. Exit code 0 shows green. Anything else shows
  red, together with the command.
- **Long commands.** These are the overnight render and the filmchecks on real films.
  - Phase A runs nothing long: it shows the command to copy.
  - Phase B may start the overnight queue as a background job that has its own log and a Stop
    button.
- **Never from the panel:**
  - uploading, or changing a video's privacy;
  - spending on genvideo, except later behind that spec's budget gate;
  - editing packs;
  - deleting episodes;
  - editing the cinematic-film plugin.

## 6. Where it runs (local now, remote later)

**Phase A: local.**
- `python -m pipeline.panel` serves on `127.0.0.1:8765` only.
- It needs no login, because the browser is on the same Mac that holds the episodes, the keys,
  the cinematic venv and the plugin.
- To use it from a phone or another laptop, reach the Mac over **Tailscale**. The panel itself
  stays bound to localhost, and a `tailscale serve` in front of it makes the port reachable on
  your tailnet only.

**Hosting on a server: possible later, not in v1.** The panel is cheap to host. The pipeline
under it is what makes hosting hard:

- **The renders are tied to this Mac.**
  - `say` is macOS only, and `caffeinate` and launchd run the overnight queue.
  - The cinematic plugin, its venv and skia all live on this Mac.
  - A long film takes hours of CPU.

  A server would need Linux replacements for all of this, plus paid CPU.
- **Keys and the YouTube OAuth token** would have to live on that server.
  - That needs real authentication on the panel (a password or SSO at the least).
  - The token would need storing as a secret on the server.
  - The "never public" upload rule would have to hold on a machine the owner doesn't sit at.
- **The episodes would have to move off the Mac.** Today they are the files on this Mac's disk.
  A hosted panel needs either a sync of those folders or storage on the server.

**The route, if it's ever wanted:**
1. Phase A as specified.
2. Tailscale for remote access.
3. Move the renders to a cloud runner only when this Mac becomes the bottleneck, and give that
   move its own spec. The panel then reads the same files from wherever they live.

## 7. Stack

- **Server:** FastAPI with Jinja2 templates, run under uvicorn. These are the only new
  dependencies, added to `pipeline/requirements.txt`.
- **Page updates:** htmx, as one vendored file in `pipeline/panel/static/`. There is no build
  step and no npm.
- **Code layout:** `pipeline/panel/`, with `app.py` (routes), `read.py` (file readers, no
  writes), `run.py` (the command runner and its list of allowed commands) and `templates/`.
- **Keys:** they never reach the page. Values from `config.toml` are never rendered, and the
  panel's HTML is covered by a `secrets_scan` test.

## 8. Phases

- **A1, read only.** The Board, Episode and Packs screens; `doctor` and the `--dry-run` plan.
  - Exit: they show the right data for a set of test episodes in tmp, and no action runs.
- **A2, gates and new episode.** The Gate screen, New episode, and the approval source
  and note in `state.json`.
  - Exit: these work end to end on test episodes, and every refusal the CLI gives appears on
    the page.
- **B, later.** The genvideo screens, the overnight background job, and a write-up of the
  Tailscale setup.

## 9. Testing

- `read.py` is tested against episode folders built in `tmp_path`. Reuse the fixtures in
  `tests/test_episode.py` and `tests/test_profile.py`.
- Routes are tested with FastAPI's `TestClient`. Each action test checks that the exact argument
  list was sent to a stubbed runner. A test also checks that an action outside the allowed list
  is refused.
- One test renders every page for an episode whose `config.toml` holds fake keys and runs
  `secrets_scan` on the HTML.
- Board, Episode and Gate screenshots are attached to the hand-back.

## 10. Boundaries

- **Always:**
  - The panel reads files and runs commands from the allowed list.
  - The CLI is the source of truth.
  - The panel binds to localhost only.
- **Ask the owner first:**
  - any new dependency beyond §7;
  - any action not in §2's list;
  - any change to `state.json`'s format beyond the approval source and note.
- **Never:**
  - uploading, making a video public, or spending money;
  - showing keys;
  - binding to `0.0.0.0`;
  - logic that decides state or readiness;
  - editing the cinematic-film plugin.

## 11. Open questions for the owner

1. Is the approval note optional, or required on Send back only? Proposed: optional on Approve,
   required on Send back.
2. Should Phase A include the overnight Start button, or keep it for Phase B? Proposed: Phase B.
