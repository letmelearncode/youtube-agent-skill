# Handoff: motion2d phase 4b, genvideo phases 2 and 3

This note is for whichever agent continues this work (Claude Code or Antigravity). The repo's
AGENTS.md and the runbook from commit 454b5d0 still apply. Update the **Status** section whenever
a step lands.

## Where the work lives

- Worktree: `/Users/abhishekkumar/work/projects/yt-pipeline/youtube-agent-skill-next`
- Pipeline Python: `~/.venvs/yt-pipeline/bin/python` (Pillow; no numpy, no skia)
- motion2d Python (skia): `~/claude-folder/.venv-cinematic/bin/python`
- Tests: `~/.venvs/yt-pipeline/bin/python -m pytest -q` (e2e: add `-m e2e`). The full suite takes about 3 min.
- This ffmpeg has no drawtext and no subtitles filter: all text is drawn as Pillow PNGs and laid over.

## Branches

| Branch | Base | State |
| --- | --- | --- |
| `feat/build-iter1` | main | pushed, PR #6 |
| `feat/genvideo-p1` | feat/build-iter1 | pushed, PR #7 |
| `feat/motion2d-p4b` | feat/build-iter1 | motion2d phase 4b (see Status) |
| `feat/genvideo-p2` | feat/genvideo-p1 | committed Phase 2 (`23513f9`) and Phase 3 (`56eafdd`) |

## Rules that bind every agent

- Never print or commit keys. Run `python -m pipeline.secrets_scan --staged` before each commit.
- Never make uploads public. Gates need the owner's own words.
- Never edit the cinematic-film plugin (read-only).
- Never spend money: no Veo or Gemini image calls, no bake-off. The approved bake-off (up to $20)
  runs only in an attended step after the owner confirms the exact amount. No reseller accounts.
- Branch before committing; do not push or open PRs without the owner's say.
- Commit only files you changed; never stash, reset or switch branches in a shared checkout.
- Only commit phase 4b files on `feat/motion2d-p4b`. `pipeline/genvideo/` belongs on `feat/genvideo-p2`.

## Status

1. motion2d phase 4b: committed on `feat/motion2d-p4b` (`29717b6`).
2. genvideo phase 2: committed on `feat/genvideo-p2` (`23513f9`) with `pipeline/genvideo/*`, `packs/styles/genvideo/*`, `templates/genvideo/*`, `pipeline/{config,filmcheck,overnight,evals}`, `tests/test_genvideo_p2.py`, and `tests/test_genvideo_e2e.py` (`-m e2e` at 180x320, -13 LUFS, burned captions, filmcheck & evals passing).
3. genvideo phase 3: committed on `feat/genvideo-p2` (`56eafdd`) with `pipeline/genvideo/{providers,qc}.py`, `pipeline/doctor.py`, `skills/yt-{week,shorts,script}/SKILL.md`, `tests/test_genvideo_p3.py`, and `tests/test_doctor.py` (mocked HTTP opener only, zero spend). Full suite: 465 passed, 3 deselected; `tests/test_genvideo_e2e.py`: 1 passed.

4. After the first Short (2026-12-08): `7915675` loudness (gain + 4x-oversampled limiter to -13 LUFS /
   -1 dBTP) and even caption splits; `90fa351` the end card (channel name, SUBSCRIBE, YouTube and
   Instagram handles from config.toml); `667a765` genvideo promoted to stable (reference episode
   chenab-bridge) and credits pasted into descriptions without their `<!-- -->` markers. Full suite:
   471 passed; e2e: 3 passed. Nothing pushed.

## Remaining steps, in order (all done; kept for the record)

1. Commit phase 4b on `feat/motion2d-p4b`: stage `motion2d/` (README, cli, core/film, core/loader,
   core/render, lib/theme, lib/kit, lib/layout, fx/, commons.py, prepare.py),
   `packs/styles/motion2d/engine.py`, `pipeline/doctor.py`, `tests/test_doctor.py`,
   `templates/motion2d_kit/`, `tests/motion2d/test_phase4b.py`. Message:
   `feat(motion2d): phase 4b - whip/paper/zoom_through/morph, portrait reframe/stack/settle, blueprint theme, Shorts text kit, Commons photos, kit template`.
2. `git checkout -b feat/genvideo-p2 feat/genvideo-p1` (the untracked genvideo files carry over).
3. Finish genvideo phase 2:
   - `pipeline/genvideo/cli.py`: subcommands validate, tts, timing, clips, mix, provenance, render,
     probe, strip, captions, items, fonts, glyphs (each a thin wrapper over the modules).
   - `packs/styles/genvideo/`: `pack.toml` (experimental; `engine.py:GenVideoEngine`; `[models]`,
     `[rates]`, `[safe_zone]` top 0.14 / bottom 0.30 / right 0.12 with
     `checked_roles = ["hero","stat","hud","caption"]`), `engine.py` (the 7-method contract:
     scaffold, prepare, probe, strip, render, captions, items_at, each returning `[(step, argv)]`;
     model it on `packs/styles/motion2d/engine.py`), `STYLE.md`, `evals.toml`, `prompts/real_people.txt`.
   - `pipeline/filmcheck.py`: `CHECK_TOOLS["genvideo"]`; in `_counts_for_safe` a `caption` role counts
     only if it is in the pack's `checked_roles`.
   - `pipeline/overnight.py`: genvideo preflight (film/script.json, audio/timing.json,
     audio/narration.m4a); set `GENVIDEO_NO_SPEND=1` on every step; for `standalone_short` render
     `out/shorts/short1.mp4` at 1080x1920 with burned captions and the SRT, no final or thumbnail.
   - `pipeline/config.py`: caps (`$15` per episode, 2 rerolls per shot, `max_ai_clips` 12, `clip_seconds` 8).
   - `pipeline/evals/audio.py` and `evals/__main__.py`: -13 LUFS / -1 dBTP / LRA 7 and gaps 0.45/0.80
     for genvideo; use the Short when there is no `final.mp4`.
   - Tests `tests/test_genvideo_*.py`, plus a fixture e2e: tiny synthetic clips (ffmpeg testsrc),
     sine WAVs per line, SFX and bed, rendered at 180x320, -13 LUFS, burned captions, filmcheck and evals pass.
   - Commit: `feat(genvideo): phase 2 - NLE, tight narration timing, SFX mix, provenance, pack and overnight`.
4. genvideo phase 3, mocks only:
   - `pipeline/genvideo/providers.py`: `VeoProvider`, `GeminiStillProvider`, `DryRunProvider`; a cache
     keyed by a hash of (model, prompt, keyframe, seconds); refuse any call when `GENVIDEO_NO_SPEND=1`;
     request no audio; the key read from the config file and never printed.
   - `pipeline/genvideo/qc.py`: bounded rerolls (2 per shot), the per-episode budget cap checked
     before each call against `cost_ledger.jsonl`, and the keyframe approval gate
     (`film/keyframes_approved.json`, written only on the owner's words).
   - doctor: a `gemini.key` presence check (never print it) and a `rates_checked` age check.
   - Skills: yt-week, yt-shorts, yt-script notes for genvideo.
   - Tests with a fake HTTP opener only. Commit: `feat(genvideo): phase 3 - providers, QC and reroll loop (mocked, no spend)`.
5. Run the full suite, then report to the owner: branches and commits, nothing pushed (ask first),
   the classifier blocked recording owner approvals in the spec status lines, and the known gaps
   (no Devanagari font for hi-IN; the motion2d glyphs check covers scene text only).

Commit trailer: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` (another agent: use its own).

---

# Handoff 2: the first genvideo Short, `chenab-bridge` (2026-12-08)

Episode `episodes/2026-W50-chenab-bridge` (outside the repo: `/Users/abhishekkumar/work/projects/yt-pipeline/episodes/`).
Profile business / en-IN / genvideo, format `standalone_short`, state `proposed`. Run every command
from this worktree (`youtube-agent-skill-next`, branch `feat/genvideo-p2`): the genvideo code is only here.

## Done

- Topic picked by the owner: the Chenab rail bridge. Angle: why one gorge took about two decades;
  turning point: work stopped in 2008 over alignment and safety, resumed in 2010, and the bridge was
  built for blasts, Zone-V earthquakes and extreme wind.
- Research: `reports/fact-sheet.md` (numbers with confidence, dates, companies, what is contested,
  what could not be verified) and `sources.md` (S1-S4, S1 is the primary PIB backgrounder).
  `python -m pipeline.sources --episode chenab-bridge` exits 0.
- yt-dlp is not installed, so /yt-viral did not run (installing it is a download: ask the owner).

## Status (end of 2026-12-08)

Uploaded **private** to The Business Decode: https://youtu.be/xj8IaDIhibg. State `uploaded_private`,
Gates 1, 2 and 3 approved in the owner's own words. Clips came from Google Flow (Veo 3.1 Lite,
720p, small Veo watermark), 10 credits each, 20 for the remade lines 2 and 7; Gemini spend $0.34.
The owner still has to: check "altered or synthetic content" in Studio (the API does not echo it),
optionally upload `out/captions.srt`, and make the video public. The upload token is now for
The Business Decode (`UC4c5XCLCelIZq1uWGkiZXHA`), not the personal channel.

Lessons for the next Short:
- The Gemini API key lists no Veo model even with billing on; Flow (the owner's AI Pro plan) worked.
- Mark Flow clips `"kind": "ai_video"` in `assets/clips/manifest.json` (with `made_by`), or the
  credits miss the AI-video disclosure.
- A hud line's `plate_text` must not repeat its `typed` card.

## Next, in order (the yt-week skill, section 4 onward; done for chenab-bridge)

1. `/yt-script`: five hooks off the 21 formulas, scored with `hookscore.py`, top two kept. Then write
   `episodes/2026-W50-chenab-bridge/script.json` (the root file) for a 60-90 s Short, 8-12 lines, in
   the genvideo schema (`packs/styles/genvideo/STYLE.md`; fixture example `tests/genvideo_fixture.py`):
   top level `format_mode`, `aspect_ratio` "9:16", `language` "en-IN", `audio_bed`; per line `id`,
   `scene`, `text`, `spoken`, `shot_archetype`, `provider_tier` (hero/i2v/hud), `duration_hint_s` 2-8,
   `visual_prompt` for AI beats, optional `typed` (stat card), `sfx_cue`, `beat`.
   - Use only the "high" rows of the fact sheet for numbers; never the TNT figure, steel tonnage or the
     arch span; wind as "over 250 km/h" or S1's 260.
   - No real person in any `visual_prompt` (schema refuses names in `prompts/real_people.txt`;
     add any other real names the script mentions). No camera rigs, logos, watermarks.
   - Keep AI beats (hero + i2v) at or under 12, and the estimate (`cli validate`) well under $15.
2. Mark every line: `sources` on any line with a digit in text/spoken/typed, `"claim": true` plus
   `sources` on factual lines without digits. Run `python -m pipeline.sources --episode chenab-bridge`
   until exit 0, and `python pipeline/genvideo/cli.py validate --project <ep>/film` once film/script.json
   is linked (`ln -sf ../script.json <ep>/film/script.json`).
3. `python -m pipeline.episode advance chenab-bridge researched`.
4. **Gate 1: stop and ask the owner.** Show the script beat by beat with runtime, the two best hooks
   with scores, the sources check output and the cost estimate. Approve only on the owner's own words:
   `python -m pipeline.episode approve chenab-bridge 1 --note "<their words>"`.

## Money and limits (read before anything paid)

- The owner approved **$15** ("--approved-usd 15") for keyframes and clips. Their Gemini key lists **no
  Veo model** (models.list, 2026-12-08), so clips cannot be made until the owner enables Veo; keyframe
  stills (`gemini-nano-banana-2.1`, ~$0.034 each) work. Re-run the free models.list check before paying.
- Narration (`cli tts`) is also a paid Gemini TTS call: confirm with the owner before running it.
- Order after Gate 1: tts -> timing -> keyframes (paid, `--approved-usd 15`) -> owner reviews
  `film/out/probe/keyframes.jpg` -> `approve-keyframes --owner-words "<their exact words>"` ->
  make-clips (paid) -> probe/strip/filmcheck -> Gate 2.
- Disk: doctor fails at 7.4 GB free (wants 20 GB). The owner said "Go ahead anyway" for this Short.

---

# Handoff 3: Instagram for every Short (for Antigravity, 2026-12-08)

Read `docs/specs/2026-12-08-instagram-spec.md` first; it is the whole brief. Rules from Handoff 1
still bind, plus the spec's §7 (Instagram posts are public: no `--live` without the owner's own
words in `meta/insta_approved.json`).

## Where to work

- Worktree: `/Users/abhishekkumar/work/projects/yt-pipeline/youtube-agent-skill-next`
- `git checkout -b feat/instagram feat/genvideo-p2` (genvideo-p2 is at the commit that adds this note).
- Pipeline Python: `~/.venvs/yt-pipeline/bin/python`. Tests: `-m pytest -q` (471 pass today), e2e `-m e2e` (3 pass).
- Reference episode: `episodes/2026-W50-chenab-bridge` (outside the repo). Render with `GENVIDEO_NO_SPEND=1`.

## Order

1. Phase 1 (spec §5.1), no network. Commit `feat(instagram): phase 1 - Reel cut, cover, carousel, story and caption checks`.
   Show the owner `out/insta/carousel/` and the Instagram end card frame before phase 2.
2. Phase 2 (spec §5.2), fake opener only. Commit `feat(instagram): phase 2 - auth, publisher, owner gate (mocked)`.
3. **Stop.** Phase 3 needs the owner: the Meta app set-up (spec §6), decision D1 (resumable upload
   via a Facebook Page, or a temporary public link), `auth login`, then their own words before any
   `--live`. Ask; never accept terms, create accounts or type the token for them.
4. Phase 4 after the first live post works.

## Where things stand

- Instagram `@the_business_decode_976` is a professional account. The owner has created the Meta app and
  chose D1 (a), "Link a fb page". The Page link and the token are not done yet: phase 3.
- The chenab-bridge YouTube video is private (`xj8IaDIhibg`); D3 means nothing goes to Instagram
  until the owner makes it public.
- Handles already in `~/.config/yt-pipeline/config.toml`: `channel_name`, `youtube_handle`,
  `instagram_handle` (read by `pipeline/genvideo/assemble.end_card`).

Commit trailer: use your own agent's, not Claude's.
