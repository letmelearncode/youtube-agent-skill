# Content Pipeline (Phases 1-2) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the shared core and Pipeline A (AI-made film, owner narration, cloned-voice fallback) so an approved topic becomes an upload-ready episode, uploads stay private, and retention flows back automatically.

**Architecture:** A small Python package `pipeline/` holds every deterministic step (episode state, overnight render queue, Shorts, packaging checks, YouTube API, voice clone, daily checks). Two new Claude skills (`yt-research`, `yt-week`) drive the creative steps and stop at the three gates. The `cinematic-film` plugin is called as an external tool through one bridge module and never edited.

**Tech Stack:** Python 3.11+, pytest, google-api-python-client, google-auth-oauthlib, requests, pillow, ffmpeg, cinematic-film 1.0.1 (its own venv), launchd.

**Spec:** `docs/specs/2026-12-07-content-pipeline-spec.md` (read sections 1, 5, 6, 6a-6d, 8, 9, 10 before any task).

## Global Constraints

- Python >= 3.11. Pipeline venv `~/.venvs/yt-pipeline`; cinematic-film runs under `~/claude-folder/.venv-cinematic/bin/python`.
- Plugin root: `~/.claude/plugins/cache/cinematic-skill/cinematic-skill/1.0.1/skills/cinematic-film/`. Read and execute only; never write inside it.
- Dependencies allowed: `google-api-python-client`, `google-auth-oauthlib`, `requests`, `pillow`, `pytest`. Anything else: ask the owner first.
- `privacyStatus` is always `"private"`. No code path sets `public`, `unlisted` or `publishAt`.
- Secrets and tokens live only in `~/.config/yt-pipeline/` (token file mode `0600`); `config.toml` there too. Never in the repo.
- `episodes/` is gitignored. Episode folder name: `<ISO-year>-W<2-digit week>-<slug>`, e.g. `2026-W50-jio-400m`.
- Main render 1920x1080. Shorts 1080x1920, 15-60 s each, 2-second on-screen hook card.
- Upload body: `categoryId "27"`, `selfDeclaredMadeForKids false`, `containsSyntheticMedia` true only when `state.voice == "clone"` (no AI stills in v1).
- Title <= 100 characters; description <= 5000 bytes UTF-8, credits block included; tags total <= 500 characters.
- Chapters valid only if first is `0:00`, at least 3, each >= 10 s.
- Retention pulled only for episodes `published` at least 72 h earlier; retry daily until rows exist.
- Every external-call CLI has `--dry-run`; tests make no live network calls.
- Commits go to branch `spec/content-pipeline` locally. Never push without the owner's say-so.

## Review Focus

1. **Owner pastes a messy video link** (`youtu.be/ID?si=..`, `youtube.com/shorts/ID`, `watch?v=ID&t=30s`, Studio URL `studio.youtube.com/video/ID/edit`) into `episode.py link`: the right 11-character id is stored, anything else is rejected with the accepted forms listed. Test in Task 2.
2. **Retention API returns no rows yet** (data lag) or the video was deleted: `daily.py` logs it, leaves the episode in `published`, exits 0, tries again tomorrow. Test in Task 11.
3. **The Mac sleeps or the overnight run is killed mid-render:** re-running `overnight.py` redoes only the unfinished step for that episode and never re-renders an episode already in `rendered`. Test in Task 6.
4. **A Short span runs past the end of the film or under 15 s** after the owner edits `meta/shorts.json` by hand: rejected before any render with the span number and the limit. Test in Task 7.
5. **`state.json` hand-edited into an unknown state or invalid JSON:** every CLI fails with the file path and the list of valid states instead of a traceback. Test in Task 2.

---

### Task 1: Package scaffold and config

**Files:**
- Create: `pipeline/__init__.py`, `pipeline/config.py`, `pipeline/requirements.txt`, `pytest.ini`, `tests/conftest.py`, `tests/test_config.py`
- Modify: `.gitignore` (add `episodes/`, `.venv*/`)

**Interfaces:**
- Produces: `Config` dataclass with fields `episodes_dir: Path`, `plugin_dir: Path`, `cinematic_python: Path`, `config_dir: Path`, `api_audited: bool`, `elevenlabs_voice_id: str | None`, `channel_credit_line: str`; `load_config(path: Path | None = None) -> Config` (default path `~/.config/yt-pipeline/config.toml`, read with `tomllib`; missing file -> defaults from Global Constraints with `api_audited=False`). `tests/conftest.py` fixture `cfg(tmp_path) -> Config` pointing every dir into `tmp_path`.

- [ ] **Step 1: Write failing tests** `test_defaults_when_no_file` (returns `api_audited is False`, `episodes_dir.name == "episodes"`), `test_reads_toml` (a toml with `api_audited = true` and `elevenlabs_voice_id = "abc"` round-trips), `test_expands_user` (`~` in paths becomes absolute).
- [ ] **Step 2: Run** `~/.venvs/yt-pipeline/bin/python -m pytest tests/test_config.py -v` -> FAIL (module missing).
- [ ] **Step 3: Implement** `load_config`. `requirements.txt` lists exactly the five allowed dependencies. `pytest.ini` registers marker `e2e`.
- [ ] **Step 4: Run tests** -> PASS.
- [ ] **Step 5: Commit** `feat(pipeline): package scaffold and config`.

### Task 2: Episode state machine and CLI

**Files:**
- Create: `pipeline/episode.py`, `tests/test_episode.py`

**Interfaces:**
- Consumes: `load_config`, `Config`.
- Produces:
  - `STATES: tuple[str, ...] = ("proposed","researched","script_approved","narrated","scene_built","look_approved","packaged","rendered","shorts_rendered","final_approved","ready_to_upload","uploaded_private","published","analysed")`
  - `GATES = {"script_approved": 1, "look_approved": 2, "final_approved": 3}`
  - `class Episode`: `create(cfg, slug: str, pipeline: str = "A", when: date | None = None) -> Episode`; `load(cfg, slug_or_folder: str) -> Episode`; properties `folder: Path`, `state: str`, `voice: str` (`"owner"|"clone"`, default `"owner"`), `look: str | None` (cinematic-film look name, for the variety check), `video_id: str | None`, `published_at: datetime | None`; methods `advance(to: str) -> None`, `approve(gate: int, note: str = "") -> None`, `set_voice(mode: str) -> None`, `set_look(name: str) -> None`, `link(url: str) -> str` (stores the id; when state is `ready_to_upload` also advances to `uploaded_private`), `fail(step: str, error: str) -> None`, `reset_to(state: str) -> None`, `meta(name: str) -> str`, `meta_lines(name: str) -> list[str]`, `uses_synthetic_media() -> bool`.
  - `parse_video_id(url: str) -> str` (raises `ValueError`).
  - `EpisodeError(Exception)`.
  - CLI `python -m pipeline.episode {new,status,list,approve,advance,reset-to,link,voice}`.
- `create` makes `state.json, sources.md, script.json(empty takes), film/, raw/, out/shorts/, meta/, reports/`.
- `advance(to)` allows only the next state in `STATES`; entering a key of `GATES` requires `approve(gate)` first. Every write is atomic (write temp file, `os.replace`). `state.json` keeps `history: [{state, at}]`, `approvals: {gate: {at, note}}`, `errors: [...]`.

- [ ] **Step 1: Write failing tests**
  - `test_create_layout`: folder `2026-W50-jio-400m` for `date(2026,12,7)`, all subfolders exist, `state == "proposed"`.
  - `test_advance_only_next`: `advance("narrated")` from `proposed` raises `EpisodeError`.
  - `test_gate_requires_approval`: `researched -> script_approved` raises until `approve(1)`.
  - `test_resume_after_reload`: advance twice, `Episode.load` returns same state and history length 3.
  - `test_reset_to_keeps_approvals_before_target`: reset from `packaged` to `scene_built` drops gate 2 approval, keeps gate 1.
  - `test_synthetic_only_for_clone`: `uses_synthetic_media()` False by default, True after `set_voice("clone")`.
  - `test_link_advances_from_ready`: in `ready_to_upload`, `link(url)` sets `video_id` and state `uploaded_private`; in any earlier state it stores the id only.
  - `test_parse_video_id` (parametrised, Review Focus 1): `https://youtu.be/dQw4w9WgXcQ?si=x`, `https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=30s`, `https://youtube.com/shorts/dQw4w9WgXcQ`, `https://studio.youtube.com/video/dQw4w9WgXcQ/edit` all -> `"dQw4w9WgXcQ"`; `"https://example.com/x"` raises `ValueError` whose message lists the four accepted forms.
  - `test_corrupt_state_file` (Review Focus 5): invalid JSON, and `{"state":"bogus"}`, each raise `EpisodeError` naming the file path and, for the second, all of `STATES`.
- [ ] **Step 2: Run** `pytest tests/test_episode.py -v` -> FAIL.
- [ ] **Step 3: Implement** `pipeline/episode.py` per Interfaces. CLI `main()` catches `EpisodeError`, prints it, exits 2.
- [ ] **Step 4: Run tests** -> PASS.
- [ ] **Step 5: Commit** `feat(pipeline): episode state machine`.

### Task 3: Sources check for Gate 1

**Files:**
- Create: `pipeline/sources.py`, `tests/test_sources.py`, `tests/fixtures/sources.md`, `tests/fixtures/script_claims.json`
- Modify: `pipeline/episode.py` (`approve(1)` raises `EpisodeError` listing the problems when `unsourced_lines` is non-empty; spec success criterion 3)

**Interfaces:**
- Produces: `parse_sources(text: str) -> dict[str, Source]` where `Source(id: str, title: str, url: str, accessed: date)`; `unsourced_lines(script: dict, sources: dict[str, Source]) -> list[tuple[int, str]]` returning `(line id, reason)`; CLI `python -m pipeline.sources --episode <slug>` exits 1 and prints each problem when any.
- `sources.md` line format, one per source: `- [S3] Reliance Jio Q4 FY17 results | https://... | accessed 2026-12-07`.
- A script line needs sources when its `text` contains a digit or it has `"claim": true`. It lists them as `"sources": ["S3"]`.

- [ ] **Step 1: Write failing tests** `test_parse_sources_format` (3 entries, accessed date parsed), `test_digit_line_without_source_flagged`, `test_claim_flag_without_source_flagged`, `test_unknown_source_id_flagged` (reason contains `S9`), `test_clean_script_passes` (empty list), `test_gate1_blocked_by_unsourced` (`Episode.approve(1)` raises while a digit line has no source).
- [ ] **Step 2: Run** -> FAIL.
- [ ] **Step 3: Implement.** Malformed `sources.md` lines are reported, not skipped silently.
- [ ] **Step 4: Run** -> PASS.
- [ ] **Step 5: Commit** `feat(pipeline): sources check for gate 1`.

### Task 4: Cinematic-film bridge and doctor

**Files:**
- Create: `pipeline/film.py`, `pipeline/doctor.py`, `tests/test_film.py`, `tests/test_doctor.py`

**Interfaces:**
- Consumes: `Config`, `Episode`.
- Produces:
  - `Runner = Callable[[list[str]], None]`; `default_runner(cmd) -> None` (`subprocess.run(check=True)`).
  - `film_cmd(cfg, script: str, project: Path, *args: str) -> list[str]` -> `[cfg.cinematic_python, cfg.plugin_dir/"scripts"/script, "--project", str(project), *args]`; raises `FileNotFoundError` if the script is missing.
  - `doctor.checks(cfg) -> list[Check]` with `Check(name: str, ok: bool, fix: str)`; names exactly: `ffmpeg`, `plugin`, `cinematic_python`, `pipeline_python`, `config_file`, `oauth_token`, `elevenlabs_key`, `disk_space`, `api_audit`. `elevenlabs_key` reads env `ELEVENLABS_API_KEY` or `~/.config/yt-pipeline/elevenlabs.key`; it is `ok` (with fix text "needed only for clone weeks") when absent. `disk_space` needs >= 20 GB free on `episodes_dir`. `api_audit` is informational: ok either way, fix text says uploads are manual until audited.
  - CLI `python -m pipeline.doctor` prints one line per check, exits 1 if any non-informational check fails.

- [ ] **Step 1: Write failing tests** `test_film_cmd_shape`, `test_film_cmd_missing_script_raises`, `test_doctor_reports_missing_plugin` (fake `plugin_dir` -> `plugin.ok is False`, fix mentions the path), `test_doctor_token_permissions` (token file mode 0644 -> not ok, fix says `chmod 600`).
- [ ] **Step 2: Run** -> FAIL.
- [ ] **Step 3: Implement.** `ffmpeg` check via `shutil.which`.
- [ ] **Step 4: Run** -> PASS. Then run `python -m pipeline.doctor` on the real Mac and paste the output into the task report.
- [ ] **Step 5: Commit** `feat(pipeline): film bridge and doctor`.

### Task 5: Thumbnail and upload-ready package

**Files:**
- Create: `pipeline/package/__init__.py`, `pipeline/package/thumbnail.py`, `pipeline/package/ready.py`, `tests/test_thumbnail.py`, `tests/test_ready.py`

**Interfaces:**
- Consumes: `Episode`, `film_cmd`, `Runner`.
- Produces:
  - `meta/thumbnail.json`: `{"t": float, "text": "MAX THREE WORDS"}` (written by `/yt-package` in the session).
  - `thumbnail.make(ep, cfg, runner=default_runner) -> Path`: runs `render.py --probe <t> --size 1280x720` into `film/out/probe/`, overlays `text` in white condensed caps with a dark bar (Pillow, font `Bebas Neue` from the plugin's fonts if present, else default), saves `out/thumbnail.jpg` <= 2 MB, 1280x720. Raises `ValueError` if `text` has more than 3 words.
  - `ready.validate(ep) -> list[str]` problems; `ready.write_checklist(ep) -> Path` (`UPLOAD.md`). Required: `out/final.mp4`, `out/thumbnail.jpg`, `out/captions.srt`, `meta/title.txt`, `meta/description.md`, `meta/chapters.txt`, `meta/tags.txt`, `film/credits.md`. Description must contain the chapters block and the credits block; limits from Global Constraints; chapters rules from Global Constraints (reuse `skills/yt-chapters` rules, do not import its CLI).
  - `UPLOAD.md` lists: file path, title, description (pasteable), tags, thumbnail path, captions path, "Altered or synthetic content: Yes" iff `ep.uses_synthetic_media()`, "Made for kids: No", "Visibility: Private", then "After upload: `python -m pipeline.episode link <url>`".
  - CLI `python -m pipeline.package.ready --episode <slug>`: on no problems writes `UPLOAD.md` and advances `final_approved -> ready_to_upload`.

- [ ] **Step 1: Write failing tests** `test_thumbnail_rejects_four_words`, `test_thumbnail_size_and_bytes` (fake runner writes a 1280x720 PNG where the probe would go; output is 1280x720 JPEG < 2 MB), `test_ready_lists_missing_files`, `test_title_101_chars_rejected`, `test_description_over_5000_bytes_rejected` (use multibyte characters so bytes != chars), `test_chapters_first_not_zero_rejected`, `test_checklist_synthetic_line` (Yes for clone, No for owner).
- [ ] **Step 2: Run** -> FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** -> PASS.
- [ ] **Step 5: Commit** `feat(pipeline): thumbnail and upload-ready checklist`.

### Task 6: Overnight queue (main film)

**Files:**
- Create: `pipeline/overnight.py`, `tests/test_overnight.py`

**Interfaces:**
- Consumes: `Episode`, `film_cmd`, `Runner`, `thumbnail.make`.
- Produces: `run_episode(ep, cfg, runner=default_runner) -> None` and `main()` (`python -m pipeline.overnight [--episode slug] [--dry-run]`).
- For an episode in `packaged`, in order: `render.py --cues`; `build_sfx.py`; `mix_soundtrack.py` (adds `--music film/audio/score.*` only if that file exists); `render.py --size 1920x1080 --out out/film_raw.mp4 --audio audio/mix.m4a`; `burn_captions.py --video <raw> --audio audio/mix.m4a --out <episode>/out/final.mp4`; copy the SRT to `out/captions.srt`; `thumbnail.make`; then `advance("rendered")`. Shorts are Task 7's step and run after this in the same `main()`.
- Each sub-step records `progress: [<step name>...]` in `state.json` after it succeeds; on re-run, completed sub-steps are skipped. On exception: `ep.fail(step, str(e))`, move to the next episode, exit code 1 at the end.
- `main()` wraps itself in `caffeinate -i` when not already under it (env flag `YTP_CAFFEINATED=1`).
- Render size comes from `render_size() -> str`: env `YTP_TEST_SIZE` if set, else `"1920x1080"` (Task 13 uses it).

- [ ] **Step 1: Write failing tests** with a recording fake runner: `test_command_order` (exact script order above), `test_music_flag_only_when_score_exists`, `test_resume_skips_done_substeps` (Review Focus 3: progress has first three steps -> runner sees only the remaining ones), `test_rendered_episode_not_rerendered` (Review Focus 3), `test_failure_recorded_and_next_episode_runs`.
- [ ] **Step 2: Run** -> FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** -> PASS.
- [ ] **Step 5: Commit** `feat(pipeline): overnight render queue`.

### Task 7: Pipeline A Shorts (spike first)

**Files:**
- Create: `pipeline/shorts/__init__.py`, `pipeline/shorts/render.py`, `tests/test_shorts.py`, `docs/specs/notes/shorts-spike.md`

**Interfaces:**
- Consumes: `Episode`, `film_cmd`, `Runner`; `film/audio/timing.json` for the film length.
- Produces: `meta/shorts.json`: `[{"t0": float, "t1": float, "hook": str}]` (written by `/yt-shorts` in the session); `validate_spans(spans: list[dict], film_len: float) -> list[str]`; `render_all(ep, cfg, runner=default_runner) -> list[Path]` writing `out/shorts/short1.mp4..shortN.mp4`; called by `overnight.main()` after `run_episode`, then `advance("shorts_rendered")`.
- Per span: `render.py --t0 --t1 --size 1080x1920 --out out/shorts/shortN_raw.mp4 --audio audio/mix.m4a` (render.py trims the audio to the span itself), then one ffmpeg pass that burns the `hook` text centred for the first 2.0 s (`drawtext ... enable='lt(t,2)'`).
- Vertical size: `"1080x1920"`, or under `YTP_TEST_SIZE=WxH` the same size with width and height swapped.
- Fallback if the spike fails: render 1920x1080 for the span, then ffmpeg `split` + `scale` + `boxblur` background + centred overlay to 1080x1920. Which path is used is a module constant `MODE = "native" | "crop"` set from the spike result.

- [ ] **Step 1: Spike (manual, throwaway).** Make a scratch copy of the plugin template (`new_project.py spike` in a temp folder), give it the scratch voice, render `--t0 5 --t1 20 --size 1080x1920`. Look at three probe stills. Write the verdict (native framing OK or not, with the stills' paths) to `docs/specs/notes/shorts-spike.md` and set `MODE`.
- [ ] **Step 2: Write failing tests** `test_span_too_short`, `test_span_past_end` (Review Focus 4: message names span number and the limit), `test_span_over_60`, `test_native_commands` / `test_crop_commands` (fake runner; exact args), `test_hook_card_two_seconds` (ffmpeg arg contains `lt(t,2)`).
- [ ] **Step 3: Run** -> FAIL.
- [ ] **Step 4: Implement.**
- [ ] **Step 5: Run** -> PASS.
- [ ] **Step 6: Commit** `feat(pipeline): pipeline A shorts`.

### Task 8: YouTube auth, private upload, published check

**Files:**
- Create: `pipeline/youtube/__init__.py`, `pipeline/youtube/auth.py`, `pipeline/youtube/upload.py`, `pipeline/youtube/status.py`, `tests/test_upload.py`, `tests/test_status.py`, `tests/fixtures/videos_list_public.json`, `tests/fixtures/videos_list_private.json`

**Interfaces:**
- Consumes: `Config`, `Episode`, `ready.validate`.
- Produces:
  - `auth.SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.readonly", "https://www.googleapis.com/auth/yt-analytics.readonly", "https://www.googleapis.com/auth/youtube.force-ssl"]`; `auth.credentials(cfg) -> Credentials` (token at `cfg.config_dir/"token.json"`, chmod 600 on write; client secret at `cfg.config_dir/"client_secret.json"`); `auth.youtube(cfg)`, `auth.analytics(cfg)` service builders; `python -m pipeline.youtube.auth` runs the browser flow once.
  - `upload.body(ep) -> dict` exactly as spec section 8; `upload.run(ep, cfg, live: bool = False, client=None) -> str | None`: refuses `live=True` unless `cfg.api_audited` (raises `EpisodeError` saying "upload by hand from UPLOAD.md until the audit is approved"); dry-run prints the body JSON; live does `videos.insert` (resumable), `thumbnails.set`, `captions.insert` (language `en`, name `English`), then `ep.link(...)` and `advance("uploaded_private")`.
  - `status.privacy(video_id, client) -> str | None` (None when the video is not found); `status.check(ep, client) -> bool` advances `uploaded_private -> published` and stores `published_at` when privacy is `public`.

- [ ] **Step 1: Write failing tests** `test_body_always_private` (also assert no `publishAt` key anywhere in the body), `test_body_synthetic_follows_voice`, `test_live_refused_until_audited`, `test_dry_run_makes_no_client_calls` (client is a `Mock` with no calls), `test_status_public_advances_and_sets_published_at`, `test_status_missing_video_returns_false` (fixture with `items: []`).
- [ ] **Step 2: Run** -> FAIL.
- [ ] **Step 3: Implement.** Client objects are injected; only `auth` builds real ones.
- [ ] **Step 4: Run** -> PASS.
- [ ] **Step 5: Owner step, not automated:** owner creates the Google Cloud project, enables YouTube Data API v3 and YouTube Analytics API, creates a Desktop OAuth client, sets the consent screen to "In production", saves `client_secret.json` to `~/.config/yt-pipeline/`, runs `python -m pipeline.youtube.auth`. Verify: `python -m pipeline.doctor` shows `oauth_token` ok.
- [ ] **Step 6: Commit** `feat(pipeline): youtube auth, private upload, published check`.

### Task 9: API audit application draft

**Files:**
- Create: `docs/api-audit/README.md`, `docs/api-audit/form-answers.md`, `docs/api-audit/privacy-and-data.md`

**Interfaces:**
- Consumes: Task 8 scopes and behaviour.

- [ ] **Step 1: Read** Google's "Quota and Compliance Audits" guide and the YouTube API Services Developer Policies (current versions, at writing time). Record both URLs and the date read in `README.md`.
- [ ] **Step 2: Write** `form-answers.md`: one section per form field as the form shows it at writing time, answers describing a single-channel, owner-only uploader: what it uploads, that it never publishes, which scopes and why (one line each, matching `auth.SCOPES`), data stored (token only, local), no third-party users.
- [ ] **Step 3: Write** `privacy-and-data.md`: what data is read (own channel analytics), where it is kept (local disk), retention, deletion (delete `~/.config/yt-pipeline/` and revoke at myaccount.google.com/permissions).
- [ ] **Step 4: Verify** every scope in `auth.SCOPES` is justified in `form-answers.md` (grep each URL).
- [ ] **Step 5: Commit** `docs: youtube api audit application draft`. The owner submits the form from their account.

### Task 10: Retention pull and report

**Files:**
- Create: `pipeline/youtube/retention.py`, `tests/test_retention.py`, `tests/fixtures/analytics_retention.json`, `tests/fixtures/analytics_empty.json`

**Interfaces:**
- Consumes: `Episode`, `auth.analytics`, `skills/yt-retention/retention.py` (called as a subprocess with `--json`, `--duration`, `--transcript`).
- Produces:
  - `fetch(video_id, start: date, end: date, client) -> list[tuple[float, float]]`: `reports.query(ids="channel==MINE", startDate, endDate, metrics="audienceWatchRatio", dimensions="elapsedVideoTimeRatio", filters=f"video=={video_id}")`, rows returned as `(ratio*100, watch_ratio*100)`.
  - `write_csv(rows, path: Path) -> None` two columns `position_percent,still_watching_percent`, no header row needed by `retention.py` but include one (it skips non-numeric rows).
  - `report(ep, cfg, client) -> Path | None`: writes `reports/retention.csv`, `reports/retention.json` (the tool's JSON), `reports/retention.txt` (the tool's text); returns None and changes nothing when `fetch` returns no rows; on success `advance("analysed")`.
  - Duration comes from `ffprobe` on `out/final.mp4`.

- [ ] **Step 1: Write failing tests** `test_fetch_scales_to_percent`, `test_csv_readable_by_retention_tool` (run the real `skills/yt-retention/retention.py --json` on the written CSV; assert `points` equals fixture row count), `test_empty_rows_leaves_state` (Review Focus 2: state stays `published`, no files written).
- [ ] **Step 2: Run** -> FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** -> PASS.
- [ ] **Step 5: Commit** `feat(pipeline): retention pull and report`.

### Task 11: Daily job and launchd

**Files:**
- Create: `pipeline/daily.py`, `pipeline/launchd/com.ytpipeline.daily.plist`, `tests/test_daily.py`

**Interfaces:**
- Consumes: `Episode`, `status.check`, `retention.report`, `auth`.
- Produces: `run(cfg, yt_client, analytics_client, now: datetime) -> dict[str, str]` (slug -> outcome word: `published`, `waiting`, `analysed`, `no-data`, `error`); `python -m pipeline.daily` writes one line per episode to `~/.config/yt-pipeline/daily.log` and always exits 0.
- Plist: `StartCalendarInterval` 09:00 local daily, `ProgramArguments` = pipeline venv python `-m pipeline.daily`, `WorkingDirectory` = repo root, stdout/stderr to `~/.config/yt-pipeline/launchd.log`. README lines in the plist comment: `launchctl bootstrap gui/$(id -u) <path>`.

- [ ] **Step 1: Write failing tests** `test_uploaded_private_becomes_published`, `test_retention_waits_72h` (published 71 h ago -> `waiting`), `test_no_data_is_not_error` (Review Focus 2), `test_one_episode_error_does_not_stop_others`, `test_exit_zero_on_errors`.
- [ ] **Step 2: Run** -> FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** -> PASS. Then `plutil -lint pipeline/launchd/com.ytpipeline.daily.plist` -> `OK`.
- [ ] **Step 5: Commit** `feat(pipeline): daily published check and retention job`.

### Task 12: `/yt-research` and `/yt-week` skills

**Files:**
- Create: `skills/yt-research/SKILL.md`, `skills/yt-week/SKILL.md`
- Modify: `README.md` (add a "Pipeline" section: setup commands from spec section 4, the weekly rhythm table from spec section 7)

**Interfaces:**
- Consumes: every CLI above; existing skills `/yt-viral`, `/yt-plan`, `/yt-script`, `/yt-package`, `/yt-seo`, `/yt-chapters`, `/yt-shorts`, `/yt-retention`; `cinematic-film` skill.
- `yt-research` writes `sources.md` in the Task 3 format and marks every script line's `sources`; ends by running `python -m pipeline.sources --episode <slug>` and fixing until it exits 0.
- `yt-week` content, in this order: (1) run `pipeline.doctor`; (2) `episode list`; for each episode act on its state per spec section 6, never skipping a gate; (3) Monday mode: read the last four `reports/retention.txt`, run `/yt-viral`, propose four topics (angle, turning point, why it fits), create the two the owner picks; (4) Gate 1: show script, hook panel, and `pipeline.sources` output, wait; (5) narration: ask owner for takes in `raw/`, copy to `film/audio/takes/<take>.wav`, or on "clone week" run `pipeline.voice.clone`; (6) images only from the spec 6d sources (no AI stills), scene per take, `render.py --probe` per section, `episode` `set_look` and a look-variety check against the previous episode's `look` (spec success criterion 8), Gate 2 with stills and 30-s draft; (7) after Gate 2: `/yt-package` -> `meta/title.txt`, `meta/thumbnail.json`; `/yt-seo` -> `meta/description.md`, `meta/tags.txt` with the credits block; `/yt-chapters` -> `meta/chapters.txt`; `/yt-shorts` -> `meta/shorts.json`; advance to `packaged`; start `python -m pipeline.overnight` in the background; (8) next session: Gate 3 with `out/final.mp4`, top-3 titles, thumbnail; then `pipeline.package.ready`, tell the owner to upload from `UPLOAD.md` (or `upload --live` once audited) and paste the link.
- Both skills end with the gate line used by the existing skills: **ship it, or change it?**

- [ ] **Step 1: Write** both `SKILL.md` files with front matter `name` and `description` in the style of `skills/yt-script/SKILL.md`.
- [ ] **Step 2: Verify** every CLI and file name mentioned in them exists: `grep -oE 'pipeline\.[a-z_.]+' skills/yt-week/SKILL.md | sort -u` and check each module path exists.
- [ ] **Step 3: Commit** `feat(skills): yt-research and yt-week`.

### Task 13: End-to-end dry run on the plugin template

**Files:**
- Create: `tests/test_e2e.py`

**Interfaces:**
- Consumes: everything above.
- Marker `e2e`; skipped with a reason when the plugin dir or cinematic venv is missing.
- Flow: `Episode.create("e2e-template")`; copy the plugin's `assets/template/` into `film/`; scratch voice via `tts_say.py`, `split_takes.py`, `build_narration.py`; write minimal `sources.md` and meta files (title, description with chapters and credits, tags, thumbnail.json, shorts.json with one 15-s span); approve gates 1-3 programmatically; run `overnight.main` with size overridden to 640x360 (env `YTP_TEST_SIZE=640x360`, honoured by Tasks 6 and 7) ; run `ready`; run `upload.run(live=False)`.
- Asserts: `out/final.mp4` and `out/shorts/short1.mp4` exist and `ffprobe` durations match the film and the span within 0.5 s; state is `ready_to_upload`; `UPLOAD.md` contains "Visibility: Private".

- [ ] **Step 1: Write the test.**
- [ ] **Step 2: Run** `pytest -m e2e -v` -> PASS (expect several minutes).
- [ ] **Step 3: Run the full suite** `pytest -q` -> all PASS.
- [ ] **Step 4: Commit** `test: end-to-end dry run on the cinematic template`.

### Task 14: Cloned-voice fallback (phase 2)

**Files:**
- Create: `pipeline/voice/__init__.py`, `pipeline/voice/clone.py`, `tests/test_clone.py`

**Interfaces:**
- Consumes: `Episode`, `Config.elevenlabs_voice_id`, the key lookup from `doctor`.
- Produces: `takes_text(script: dict) -> dict[str, str]` (take name -> its lines' `spoken` joined with `"\n\n"`); `synthesize(ep, cfg, session=None, dry_run=False) -> list[Path]`: POST `https://api.elevenlabs.io/v1/text-to-speech/{voice_id}` with header `xi-api-key`, JSON `{"text": ..., "model_id": "eleven_multilingual_v2"}`, response audio converted with ffmpeg to `film/audio/takes/<take>.wav` (48 kHz mono), then `ep.set_voice("clone")`. Refuses when `voice_id` or key is missing, naming which. CLI `python -m pipeline.voice.clone --episode <slug> [--dry-run]`.

- [ ] **Step 1: Write failing tests** `test_takes_text_joins_spoken`, `test_refuses_without_voice_id`, `test_dry_run_no_http` (session mock unused), `test_sets_voice_clone_after_success` (fake session returns a tiny MP3 fixture; ffmpeg runs for real), `test_synthetic_flag_after_clone` (`upload.body(ep)["status"]["containsSyntheticMedia"] is True`).
- [ ] **Step 2: Run** -> FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** -> PASS.
- [ ] **Step 5: Commit** `feat(pipeline): cloned-voice fallback`.
