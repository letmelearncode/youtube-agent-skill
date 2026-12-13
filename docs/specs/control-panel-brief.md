# Control panel, phase A (A1 and A2): a hand-over brief for an outside agent

You are building phase A of the control panel: a local web UI over this YouTube pipeline. Your
work will be reviewed line by line before it is accepted. Follow the rules below exactly, and
say plainly wherever you could not.

Read these first, in this order:
1. `docs/specs/2026-12-08-control-panel-spec.md`, all of it. It is short.
2. `pipeline/episode.py`: its states, gates, `Episode.load`, `approve` and the CLI.
3. `pipeline/profile.py`: `load`, `all_packs`, `Profile.describe`, `checks_off`.
4. `pipeline/doctor.py` and `pipeline/overnight.py` (`--dry-run`).
5. `tests/test_episode.py` and `tests/test_profile.py`: how test episodes and packs are built.

## Where to work

- **Folder:** `/Users/abhishekkumar/work/projects/yt-pipeline/youtube-agent-skill-panel`. It is
  its own git worktree, already on branch `spec/control-panel`.
- **Git:** commit only on `spec/control-panel`. Do not push, merge, rebase, reset, stash or switch
  branches. Do not touch any other folder or worktree.
- **Python for tests:** `~/.venvs/yt-pipeline/bin/python -m pytest`.
- **Packages:**
  - You may install `fastapi`, `jinja2`, `uvicorn` and `httpx` (for `TestClient`) into that venv,
    and nothing else.
  - Add the first three to `pipeline/requirements.txt`.
  - Vendor htmx as a single file in `pipeline/panel/static/`.
- **Never edit:**
  - anything under `~/.claude/plugins`;
  - `config.toml`;
  - any real `episodes/` folder.

## What to build

The full scope is the spec's §8 A1 and A2. In short:

- **Files:** `pipeline/panel/__main__.py`, `app.py`, `read.py`, `run.py`, `templates/`
  and `static/`.
- **Startup:** `python -m pipeline.panel [--port 8765] [--config PATH]` serves on 127.0.0.1 only.
- **A1, read only:**
  - The Board, Episode (all tabs) and Packs screens.
  - The `doctor` strip.
  - The dry-run plan on the Render tab.
- **A2, actions:**
  - The Gate screen with Approve and Send back.
  - New episode, with the profile drop-downs.
  - Change profile while the episode is `proposed`.
  - Record the approval source (`"panel"` or `"cli"`) and an optional note in `state.json`.
    This is the only change to `episode.py` you may make. Keep every existing test passing,
    and older `state.json` files must still load.
- **`run.py`:**
  - It holds an allowlist of the exact commands in the spec's §2. Each entry builds an argument
    list; nothing goes through a shell.
  - Anything else is refused with an error.
  - Each run returns the exit code, stdout and stderr, and the page shows them.

## Rules

- No pipeline logic in the panel. If you need to know whether something is allowed or ready,
  call the CLI or a function the CLI already uses.
- Never render values from `config.toml`, keys or tokens.
- No buttons that upload, publish, spend, delete episodes or edit packs.
- Every new behaviour needs a test (see the spec's §9). Run the full suite before you hand back.
  It currently passes, at about 407 tests.

## Hand-back

When you're done, write `docs/specs/control-panel-handback.md`. It should cover:

- what you built, file by file;
- the test count;
- screenshots of the Board, Episode and Gate screens, saved in `docs/specs/control-panel-shots/`
  and taken against test episodes;
- every rule you could not follow, and why;
- your answers or assumptions for the spec's §11 open questions.

Commit your work on `spec/control-panel`, and stop there.
