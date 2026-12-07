# The YouTube agent skill

Eleven Claude skills that run a YouTube channel. Free, MIT, no signup, no API key, nothing to
connect.

One of them writes your script off 21 hook formulas and scores the hook before you waste a take on
it. One lints the title and the thumbnail as a single pairing, because writing them separately is
why half of your click surface says the same thing twice. One reads your audience-retention export
and tells you the exact second people left and what you were saying when they did. One turns a
transcript into an edit decision list. One finds the Shorts already hiding inside a long video. One
goes and finds what is working in your niche and ranks it by how far each video beat its own
channel, not by how big the channel is.

**Nothing gets published until you do it.** These skills write. You upload.

## Install

Paste this into Claude:

```
https://github.com/Jakeschincariol/youtube-agent-skill

Install this skill, then confirm /yt-script works.
```

Or do it yourself, in Claude Code:

```bash
git clone https://github.com/Jakeschincariol/youtube-agent-skill.git
cp -r youtube-agent-skill/skills/yt-* ~/.claude/skills/
```

Or as a plugin:

```
/plugin marketplace add Jakeschincariol/youtube-agent-skill
/plugin install youtube-agent
```

Project-local instead of global: copy the same folders into your repo's `.claude/skills/`. No Claude
Code at all? Paste any single `SKILL.md` at the top of a chat and it runs as a mode. You lose the six
Python tools, which is most of the point of `/yt-script`, `/yt-retention` and `/yt-edit`, but the
rest works.

Then spend ten minutes on [`templates/voice.md`](templates/voice.md). Copy it to
`~/.claude/youtube/voice.md` and fill it in, or send Claude three of your own videos and say "write
my voice.md from these". Every skill reads that file. It matters more here than anywhere else,
because you have to say the words out loud.

## The eleven

| command | what it does |
| --- | --- |
| `/yt-script` | One idea into a script. Five hooks off [21 formulas](skills/yt-script/hooks.json), scored, then the spoken script with the retention beats marked. |
| `/yt-package` | Title and thumbnail as one pairing, linted for truncation, duplication and vagueness. |
| `/yt-edit` | A transcript into an edit decision list: dead air, filler cues, retakes, with timecodes. |
| `/yt-comment` | The comment section triaged into four piles, then replies in your voice. Says which one to pin. |
| `/yt-plan` | A week that fits the hours you actually have. One anchor, one cheap one, three Shorts. |
| `/yt-viral` | What is working in your niche, ranked by multiple over each channel's own median. |
| `/yt-retention` | Your retention export read properly: hook leak, the cliffs, the slide, and what to change. |
| `/yt-shorts` | The Shorts already inside a long video, with a new first line written for each. |
| `/yt-seo` | The description, the tags that are worth having, and the three queries this should win. |
| `/yt-chapters` | Chapters from a transcript, validated against YouTube's own rules so they render. |
| `/yt-audit` | The whole channel, ending in ONE fix rather than twenty. |

## The six tools

Every one of these runs on a clean Python 3 with no dependencies. They are the reason the skills are
not just prompts.

```bash
python3 skills/yt-script/hookscore.py --hook "one line"        # 5-property hook panel
python3 skills/yt-package/title.py --title "..." --thumb "..." # title + thumbnail linter
python3 skills/yt-edit/deadair.py transcript.srt               # edit decision list
python3 skills/yt-chapters/chapters.py transcript.srt          # validated chapters
python3 skills/yt-retention/retention.py retention.csv         # where they left, and why
python3 skills/yt-viral/swipe.py collected.json --min 2.0      # outliers by own-channel multiple
```

## Pipeline

On top of the eleven skills sits a weekly production pipeline for a business case-study channel:
two skills (`/yt-week` drives the week, `/yt-research` does sources-first research) and a Python
package, `pipeline/`, that holds each episode's state and renders it. The owner approves at three
gates; **nothing is ever made public by the pipeline**, and uploads are `private`.

### Setup commands

```bash
# one-time setup
python3 -m venv ~/.venvs/yt-pipeline && ~/.venvs/yt-pipeline/bin/pip install -r pipeline/requirements.txt
~/.venvs/yt-pipeline/bin/python -m pipeline.youtube.auth          # browser OAuth, stores token in ~/.config/yt-pipeline/
~/.venvs/yt-pipeline/bin/python -m pipeline.doctor                # checks venvs, ffmpeg, plugin path, token, keys, disk

# per episode (normally driven by /yt-week, all runnable by hand)
python -m pipeline.episode new jio-400m --pipeline A              # creates episodes/2026-W50-jio-400m/
python -m pipeline.episode status jio-400m                        # state, voice, look, video_id, approvals, last error
python -m pipeline.voice.clone --episode jio-400m                 # clone-week fallback narration into film/audio/takes/
python -m pipeline.overnight [--dry-run]                          # render queue for packaged episodes (see below)
python -m pipeline.shorts.render --episode jio-400m               # 9:16 renders of the chosen spans
python -m pipeline.youtube.upload --episode jio-400m              # dry run; --live needs api_audited = true
python -m pipeline.youtube.retention --episode jio-400m           # pulls retention, runs retention.py (--dry-run: read only)

# tests
~/.venvs/yt-pipeline/bin/python -m pytest -q
```

Run `python -m pipeline.<module> --help` for any of them.

The overnight queue refuses an episode whose `film/` has not been through `prep_assets.py`, and
runs every plugin command under a time limit, killing the whole process group when it runs over:
the full render gets `render_timeout_minutes` (default 360), every other step
`step_timeout_minutes` (default 30). Set either in `~/.config/yt-pipeline/config.toml`. A refused
or timed-out episode is recorded in its `status` and the queue moves on to the next one.

### The weekly rhythm

| When | Step | Owner |
| --- | --- | --- |
| Monday | Read last four retention reports and `/yt-viral` output; propose 4 topics with the angle, the one turning point, and why it fits | Picks 2 (5 min) |
| Monday-Tuesday | `/yt-research` then `/yt-script` (5 hooks scored, script with sources) for both | **Gate 1** for both (60 min) |
| Tuesday-Wednesday | Owner records narration (or marks clone week); scene build; probes; 30-s draft | Record (60 min), **Gate 2** (30 min) |
| Overnight | Full render, sound, captions, Shorts | none |
| Thursday | Final watch, choose title from top 3, upload from `UPLOAD.md`, publish and schedule in Studio | **Gate 3** (30 min) |
| +72 h | Retention pulled, report written | none |

### Owner's one-time setup

1. **Venv.** `python3 -m venv ~/.venvs/yt-pipeline`, then install `pipeline/requirements.txt` as above.
   The `cinematic-film` plugin runs in its own venv (`~/claude-folder/.venv-cinematic`).
2. **Google Cloud and OAuth.** Follow [`docs/api-audit/README.md`](docs/api-audit/README.md), Owner
   prerequisites: a Cloud project with the YouTube Data API v3 and YouTube Analytics API enabled, the
   consent screen set to "In production" (so the refresh token does not expire after 7 days), a
   Desktop OAuth client saved as `~/.config/yt-pipeline/client_secret.json`, then
   `python -m pipeline.youtube.auth`.
3. **The lock test.** Upload one short test clip through the API as private, try to make it public in
   Studio, then delete it, as that README describes. Keep `api_audited = false` in
   `~/.config/yt-pipeline/config.toml` until the lock is shown not to apply or an audit is approved.
   Until then uploads are manual from each episode's `UPLOAD.md`.
4. **Install the daily job** (published check, retention pull at +72 h). The job never writes to
   `~/Library` itself:

   ```bash
   python -m pipeline.daily plist > ~/Library/LaunchAgents/com.ytpipeline.daily.plist
   launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.ytpipeline.daily.plist
   ```

   Logs go to `~/.config/yt-pipeline/daily.log`. `python -m pipeline.daily --dry-run` makes the same
   YouTube reads and prints what it would change, without changing or logging anything.
5. **Check the machine.** `python -m pipeline.doctor` prints one line per check, `ok` or `FAIL` with
   the fix: ffmpeg, the plugin path, both venvs, `config.toml`, the OAuth token (mode 0600), and
   **about 20 GB of free disk** (a render queue needs the room). `elevenlabs_key` and `api_audit` are
   informational; the key is only needed for clone weeks.

## The fine print

The part most packs leave out.

**It does not publish.** YouTube's Data API would allow it with your own OAuth, which makes this
pack different from the LinkedIn and Instagram ones, where posting is not available at all. It is
still not built here: every skill ends in a block you copy and a question — ship it, or change it?
Anything that claims to run your channel unattended should be read with that distinction in mind.

**`hookscore.py` is a heuristic, not a predictor.** The panel was built and calibrated against 74
real short-form hooks (the first 15 seconds of auto-captions, top-8 and bottom-8 by views across
five channels). It separates deliberately bad hooks from real ones well. It separates a given
creator's hits from their own misses barely at all. A low score is a reason to look again; a high
score is not a promise.

**The formula classifier is about the words, not the result.** When `/yt-viral` says a title used
The Statistic, that is a judgement about the title you can see, not a claim about why the video got
its views.

**`/yt-viral` reads, it does not scrape.** Public listings only. It never logs in as you and never
touches your credentials.

**Tags barely matter** and this pack says so instead of selling you a tag generator.

**Nothing invents a number.** If a skill wants a figure it does not have, it asks you for it or
writes the line without it.

## Licence

MIT. Use it, change it, ship it.
