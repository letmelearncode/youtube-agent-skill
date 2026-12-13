# Control Panel Phase A (A1 + A2) — Hand-back

Branch: `spec/control-panel` in `/Users/abhishekkumar/work/projects/yt-pipeline/youtube-agent-skill-panel`.

## 1. What was built (file by file)

### Dependencies & Episode State Machine
- `pipeline/requirements.txt`: added `fastapi`, `jinja2`, and `uvicorn` (with `httpx` installed in `~/.venvs/yt-pipeline` for FastAPI `TestClient`).
- `pipeline/episode.py`: added `APPROVAL_SOURCES = ("cli", "panel")`, `source: str = "cli"` to `Episode.approve(self, gate: int, note: str = "", source: str = "cli")`, and `--source` (`choices=("cli", "panel")`, default `"cli"`) to the `approve` CLI subcommand. Persists `{"at": ..., "note": ..., "source": ...}` in `state.json` while keeping legacy `state.json` files without `source` loadable.
- `tests/test_episode.py`: added 4 tests covering `source="cli"` / `source="panel"`, note persistence, invalid source rejection, and legacy `state.json` loading.

### Panel Core (`pipeline/panel/`)
- `pipeline/panel/__init__.py`: package docstring.
- `pipeline/panel/read.py`: pure read-only loaders (`read_doctor`, `read_packs`, `read_board`, `read_episode`, `read_gate`, `next_step_command`) reusing `pipeline.doctor`, `pipeline.profile`, `pipeline.episode`, `pipeline.sources`, `pipeline.overnight`, `pipeline.shorts.render`, and `pipeline.package.ready`. Performs zero writes, runs zero subprocesses, reimplements zero state/readiness logic, and never exposes `config.toml` values, keys, or tokens.
- `pipeline/panel/run.py`: strict §2 command allowlist (`pipeline.episode` `new|profile|approve|reset-to|status|list`, `pipeline.filmcheck` `glyphs|frames|fonts`, `pipeline.sources`, `pipeline.doctor`, `pipeline.overnight --dry-run`) using `sys.executable` and `shell=False`. Enforces `--source panel` on `approve` and `--dry-run` on `overnight`; refuses anything outside the allowlist with `DisallowedCommandError`. Supports a stubbable `runner` callback for `TestClient` tests.
- `pipeline/panel/app.py`: FastAPI factory `create_app(cfg=None, runner=None, packs_dir=None, config_path=None)` and module `app` serving:
  - `/` (Board): `doctor` summary strip + `Run doctor` action, stable/experimental pack summary, and one card per episode (slug, 14-step state bar with 3 gates marked, profile with experimental packs in amber, last error, copyable next-step CLI command).
  - `/e/<slug>` (Episode, `?tab=overview|script|look|render|shorts|package`): Overview (history, approvals, `checks_off`, profile editor while `proposed`), Script (`script.json` lines with claim source links, runtime at pack `words_per_minute`, `pipeline.sources` action), Look (probe stills grid + `filmcheck frames` / `filmcheck glyphs` actions), Render (overnight `progress`, prep problems, output file links, `overnight --dry-run` action), Shorts (spans, hooks, rendered files), Package (title, description, chapters, tags, credits, thumbnail, `ready.validate` result).
  - `/e/<slug>/gate/<n>` (Gate 1/2/3): gate-specific evidence, Approve form (optional note, live command preview with `--source panel`), Send back form (`earlier_states` dropdown, required note, `reset-to` command preview).
  - `/new` (New episode): slug + category/language/style dropdowns showing only loadable packs (`packs.by_kind`), client-side check refusing a second non-stable pack before submit, and CLI `episode new` enforcement.
  - `/packs` (Packs): loadable packs with `pack.toml` data, status, and reference episode links, plus broken/unbuilt folders (`packs.broken`).
  - `/e/<slug>/media/<rel_path>`: safe episode media route serving only allowlisted media extensions inside `ep.folder`, rejecting path traversal, symlinks escaping the episode folder, credential files, and `.toml`/`.key`/`.json` files.
- `pipeline/panel/__main__.py`: CLI entrypoint (`python -m pipeline.panel [--port 8765] [--config PATH]`) hardcoded to bind strictly to `127.0.0.1` (`LOCALHOST_ONLY = "127.0.0.1"`).
- `pipeline/panel/static/htmx.min.js`: vendored htmx `2.0.4` (zero CDN links).
- `pipeline/panel/static/style.css`: responsive high-contrast light/dark stylesheet (`prefers-color-scheme`), 14-step bar, amber experimental pack badges, green/red exit status blocks.
- `pipeline/panel/templates/`: `base.html`, `_run_result.html`, `_state_bar.html`, `board.html`, `episode.html`, `gate.html`, `new.html`, `packs.html`, `error.html`.

### Panel Tests
- `tests/test_panel_read_run.py`: 30 tests for `read.py` (all screens, unmeasured WPM, `factual = false`, zero writes, zero `config.toml` secret exposure) and `run.py` (exact argv builders, allowlist rejections, `shell=False`, end-to-end CLI execution in `tmp_path`).
- `tests/test_panel_app.py`: 10 tests covering all screens on `tmp_path` episodes, media traversal/secret refusal, every action via stubbed runner with exact argv assertions (including `--source panel`), Send-back required-note enforcement, non-allowlist command refusal, end-to-end CLI refusals & approval persistence, `pipeline.secrets_scan` across every rendered HTML page, and `127.0.0.1`-only binding in `__main__.py`.

## 2. Test Count & Verification

- Full suite (`~/.venvs/yt-pipeline/bin/python -m pytest -q`, with `pytest.ini` default `-m "not e2e"`): **451 passed, 1 deselected** (`e2e`), 1 warning (`StarletteDeprecationWarning` from `fastapi.testclient`), in 96.06s.
- New/modified panel & episode tests (`tests/test_panel_read_run.py`, `tests/test_panel_app.py`, `tests/test_episode.py`): **84 passed** (30 + 10 + 44) in 4.67s.
- `pipeline.secrets_scan` across all modified and added files: **exit 0** (clean).

## 3. Screenshots

Captured at `1440x900` via headless Google Chrome against a temporary `/tmp` test workspace (with a temporary experimental `hi-IN` pack, `jio-400m` at Gate 1 `researched`, `upi-rails` at Gate 2 `scene_built`, and `hindi-explain` with a sample `sources` failure):

- Board (`/`): `docs/specs/control-panel-shots/board.png`
- Episode (`/e/jio-400m?tab=overview`): `docs/specs/control-panel-shots/episode.png`
- Gate (`/e/jio-400m/gate/1`): `docs/specs/control-panel-shots/gate.png`

## 4. Rules Not Followed / Deviations

None — all rules in `docs/specs/control-panel-brief.md` and `docs/specs/2026-12-08-control-panel-spec.md` were followed:
- Zero pipeline state/readiness logic duplicated in the panel.
- Zero `config.toml` values, keys, or tokens rendered; verified with `pipeline.secrets_scan` on every route's HTML output.
- No upload, publish, spend, episode deletion, or pack editing controls exist.
- Only `fastapi`, `jinja2`, `uvicorn` (in `pipeline/requirements.txt`) and `httpx` (in `~/.venvs/yt-pipeline` for `TestClient`) were added; form POST bodies are parsed via `urllib.parse.parse_qs` so `python-multipart` was not needed.
- `config.toml`, `~/.claude/plugins`, and real `episodes/` were untouched.

## 5. Spec §11 Open Questions — Assumptions & Answers Applied

1. **Approval note optional, or required on Send back only?**
   Applied the proposed rule: **optional on Approve** (`note` defaults to `""` and is passed to `pipeline.episode approve ... [--note ...] --source panel`), and **required on Send back** (enforced both in the Gate form via `required` and in `POST /e/<slug>/gate/<n>/reset-to`, returning HTTP 400 cleanly without running `reset-to` if blank). Note that `pipeline.episode reset-to <slug> <state>` does not accept `--note` and `state.json` format was kept unchanged per §10, so the Send-back note is echoed in the panel's action output rather than written to `state.json`.
2. **Should Phase A include the overnight Start button, or keep it for Phase B?**
   Kept for **Phase B** as proposed. Phase A includes only the copyable `python -m pipeline.overnight --episode <slug>` command and the `--dry-run` plan button (`python -m pipeline.overnight --dry-run --episode <slug>`).
