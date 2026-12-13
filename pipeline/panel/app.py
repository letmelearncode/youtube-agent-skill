"""FastAPI web application for the local YouTube pipeline control panel.

The panel is a view and a remote control:
- Reads data exclusively via pipeline.panel.read (zero writes, zero config secrets).
- Executes actions exclusively via pipeline.panel.run (allowlisted argv, shell=False).
- Serves episode media only from validated paths inside ep.folder with allowlisted extensions.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from pipeline import secrets_scan
from pipeline.config import Config, load_config
from pipeline.episode import Episode, EpisodeError
from pipeline.panel import read, run
from pipeline.panel.run import DisallowedCommandError, RunResult

PANEL_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = PANEL_DIR / "templates"
STATIC_DIR = PANEL_DIR / "static"

VALID_TABS = ("overview", "script", "look", "render", "shorts", "package")
ALLOWED_MEDIA_EXTS = frozenset({
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".mp4",
    ".mov",
    ".webm",
    ".srt",
    ".vtt",
})


async def _parse_form(request: Request) -> dict[str, str]:
    """Parse application/x-www-form-urlencoded POST bodies without python-multipart."""
    raw = (await request.body()).decode("utf-8", errors="replace")
    parsed = parse_qs(raw, keep_blank_values=True)
    return {k: v[-1] if v else "" for k, v in parsed.items()}


def _is_partial_htmx(request: Request) -> bool:
    return (
        request.headers.get("hx-request", "").lower() == "true"
        and request.headers.get("hx-target", "") == "action-result"
    )


def _preview_cmd(builder: Callable[..., list[str]], *args: Any, **kwargs: Any) -> str:
    try:
        return run.format_command(builder(*args, **kwargs))
    except DisallowedCommandError:
        return ""


def _action_result_ctx(
    result: RunResult | None = None,
    *,
    error_message: str | None = None,
    note_echo: str | None = None,
    created_slug: str | None = None,
) -> dict[str, Any]:
    if result is None and error_message is None:
        return {}
    return {
        "action_result": {
            "result": result,
            "error_message": error_message,
            "note_echo": note_echo,
            "created_slug": created_slug,
        }
    }


def _safe_media_path(ep_folder: Path, rel_path: str) -> tuple[Path | None, int, str]:
    """Validate an episode-relative media path against traversal and extension rules."""
    if not rel_path or rel_path.startswith("/") or "\\" in rel_path or "\x00" in rel_path:
        return None, 403, "invalid media path"
    rel_parts = Path(rel_path).parts
    if any(part in ("", ".", "..") for part in rel_parts):
        return None, 403, "path traversal is forbidden"
    if secrets_scan.bad_name(rel_path):
        return None, 403, "credential files cannot be served"

    root = ep_folder.resolve()
    target = (root / rel_path).resolve()
    if not target.is_relative_to(root):
        return None, 403, "path traversal is forbidden"
    if target.suffix.lower() not in ALLOWED_MEDIA_EXTS:
        return None, 403, f"file extension {target.suffix!r} is not an allowed media type"
    if not target.is_file():
        return None, 404, "media file not found"
    return target, 200, ""


def _episode_link_map(episodes: list[read.EpisodeSummary]) -> dict[str, str]:
    """Map folder_name -> slug when unique, else folder_name."""
    slug_counts: dict[str, int] = {}
    for ep in episodes:
        slug_counts[ep.slug] = slug_counts.get(ep.slug, 0) + 1
    return {
        ep.folder_name: (ep.slug if slug_counts.get(ep.slug, 0) == 1 and not ep.error else ep.folder_name)
        for ep in episodes
    }


def create_app(
    cfg: Config | None = None,
    runner: Callable[[list[str]], RunResult] | None = None,
    packs_dir: Path | None = None,
    config_path: Path | str | None = None,
) -> FastAPI:
    """Create the FastAPI control panel application."""
    cfg_arg: Path | str | None = config_path
    resolved_cfg = cfg if cfg is not None else load_config(Path(cfg_arg) if cfg_arg else None)

    app = FastAPI(title="YT Pipeline Control Panel", docs_url=None, redoc_url=None)
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

    def _base_ctx(request: Request, *, title: str, active_nav: str = "") -> dict[str, Any]:
        return {
            "request": request,
            "page_title": title,
            "active_nav": active_nav,
        }

    def _render_error(
        request: Request,
        *,
        status_code: int,
        title: str,
        message: str,
    ) -> HTMLResponse:
        ctx = {
            **_base_ctx(request, title=title),
            "status_code": status_code,
            "error_title": title,
            "error_message": message,
        }
        return templates.TemplateResponse(request, "error.html", ctx, status_code=status_code)

    def _render_board(
        request: Request,
        *,
        status_code: int = 200,
        action_ctx: dict[str, Any] | None = None,
    ) -> HTMLResponse:
        board = read.read_board(resolved_cfg, packs_dir=packs_dir)
        ep_links = _episode_link_map(board.episodes)
        ctx = {
            **_base_ctx(request, title="Board", active_nav="board"),
            "board": board,
            "ep_links": ep_links,
            "doctor_cmd_preview": _preview_cmd(run.doctor_cmd, config=cfg_arg),
            **(action_ctx or {}),
        }
        return templates.TemplateResponse(request, "board.html", ctx, status_code=status_code)

    def _render_episode(
        request: Request,
        detail: read.EpisodeDetail,
        *,
        tab: str = "overview",
        status_code: int = 200,
        action_ctx: dict[str, Any] | None = None,
    ) -> HTMLResponse:
        if tab not in VALID_TABS:
            tab = "overview"
        ep_target = detail.summary.folder_name
        packs = read.read_packs(packs_dir=packs_dir)
        prof = detail.summary.profile
        profile_cmd_preview = _preview_cmd(
            run.episode_profile_cmd,
            ep_target,
            category=prof.category.name if prof else packs.defaults.get("category"),
            language=prof.language.name if prof else packs.defaults.get("language"),
            style=prof.style.name if prof else packs.defaults.get("style"),
            config=cfg_arg,
        )
        ctx = {
            **_base_ctx(request, title=f"Episode · {detail.summary.slug}", active_nav="board"),
            "detail": detail,
            "ep": detail.summary,
            "ep_id": ep_target,
            "tab": tab,
            "valid_tabs": VALID_TABS,
            "packs": packs,
            "profile_cmd_preview": profile_cmd_preview,
            "sources_cmd_preview": _preview_cmd(run.sources_cmd, ep_target, config=cfg_arg),
            "filmcheck_frames_preview": _preview_cmd(
                run.filmcheck_cmd, "frames", ep_target, config=cfg_arg
            ),
            "filmcheck_glyphs_preview": _preview_cmd(
                run.filmcheck_cmd, "glyphs", ep_target, config=cfg_arg
            ),
            "dry_run_cmd_preview": _preview_cmd(
                run.overnight_dry_run_cmd, episode=ep_target, config=cfg_arg
            ),
            **(action_ctx or {}),
        }
        return templates.TemplateResponse(request, "episode.html", ctx, status_code=status_code)

    def _render_gate(
        request: Request,
        gate_detail: read.GateDetail,
        *,
        status_code: int = 200,
        action_ctx: dict[str, Any] | None = None,
    ) -> HTMLResponse:
        ep_target = gate_detail.episode.summary.folder_name
        default_reset_state = (
            gate_detail.earlier_states[-1] if gate_detail.earlier_states else "proposed"
        )
        ctx = {
            **_base_ctx(
                request,
                title=f"Gate {gate_detail.gate} · {gate_detail.episode.summary.slug}",
                active_nav="board",
            ),
            "gate": gate_detail,
            "detail": gate_detail.episode,
            "ep": gate_detail.episode.summary,
            "ep_id": ep_target,
            "approve_cmd_preview": _preview_cmd(
                run.episode_approve_cmd, ep_target, gate_detail.gate, config=cfg_arg
            ),
            "reset_cmd_preview": _preview_cmd(
                run.episode_reset_to_cmd, ep_target, default_reset_state, config=cfg_arg
            ),
            "filmcheck_frames_preview": _preview_cmd(
                run.filmcheck_cmd, "frames", ep_target, config=cfg_arg
            ),
            "filmcheck_glyphs_preview": _preview_cmd(
                run.filmcheck_cmd, "glyphs", ep_target, config=cfg_arg
            ),
            **(action_ctx or {}),
        }
        return templates.TemplateResponse(request, "gate.html", ctx, status_code=status_code)

    def _render_new(
        request: Request,
        *,
        form_values: dict[str, str] | None = None,
        status_code: int = 200,
        action_ctx: dict[str, Any] | None = None,
    ) -> HTMLResponse:
        packs = read.read_packs(packs_dir=packs_dir)
        vals = form_values or {}
        selected_cat = vals.get("category") or packs.defaults.get("category", "business")
        selected_lang = vals.get("language") or packs.defaults.get("language", "en-IN")
        selected_style = vals.get("style") or packs.defaults.get("style", "documentary")
        slug_val = vals.get("slug", "")
        preview_slug = slug_val.strip() or "<slug>"
        new_cmd_preview = _preview_cmd(
            run.episode_new_cmd,
            preview_slug,
            category=selected_cat,
            language=selected_lang,
            style=selected_style,
            config=cfg_arg,
        )
        ctx = {
            **_base_ctx(request, title="New episode", active_nav="new"),
            "packs": packs,
            "slug_value": slug_val,
            "selected_category": selected_cat,
            "selected_language": selected_lang,
            "selected_style": selected_style,
            "new_cmd_preview": new_cmd_preview,
            **(action_ctx or {}),
        }
        return templates.TemplateResponse(request, "new.html", ctx, status_code=status_code)

    def _respond_action(
        request: Request,
        fallback_render: Callable[[int, dict[str, Any]], HTMLResponse],
        *,
        result: RunResult | None = None,
        error_message: str | None = None,
        note_echo: str | None = None,
        created_slug: str | None = None,
        status_code: int = 200,
    ) -> HTMLResponse:
        action_ctx = _action_result_ctx(
            result,
            error_message=error_message,
            note_echo=note_echo,
            created_slug=created_slug,
        )
        if _is_partial_htmx(request):
            return templates.TemplateResponse(
                request,
                "_run_result.html",
                {"request": request, **action_ctx},
                status_code=status_code,
            )
        return fallback_render(status_code, action_ctx)

    # -- Board --------------------------------------------------------------

    @app.get("/", response_class=HTMLResponse)
    def board_page(request: Request) -> HTMLResponse:
        return _render_board(request)

    @app.post("/actions/doctor", response_class=HTMLResponse)
    def run_doctor_action(request: Request) -> HTMLResponse:
        try:
            result = run.run_doctor(config=cfg_arg, runner=runner)
            return _respond_action(
                request,
                lambda sc, ctx: _render_board(request, status_code=sc, action_ctx=ctx),
                result=result,
            )
        except DisallowedCommandError as exc:
            return _respond_action(
                request,
                lambda sc, ctx: _render_board(request, status_code=sc, action_ctx=ctx),
                error_message=str(exc),
                status_code=400,
            )

    # -- New episode --------------------------------------------------------

    @app.get("/new", response_class=HTMLResponse)
    def new_episode_page(request: Request) -> HTMLResponse:
        return _render_new(request)

    @app.post("/new", response_class=HTMLResponse)
    async def new_episode_submit(request: Request) -> HTMLResponse:
        form = await _parse_form(request)
        slug = form.get("slug", "").strip()
        category = form.get("category", "").strip() or None
        language = form.get("language", "").strip() or None
        style = form.get("style", "").strip() or None
        form_values = {
            "slug": slug,
            "category": category or "",
            "language": language or "",
            "style": style or "",
        }
        try:
            result = run.run_episode_new(
                slug,
                category=category,
                language=language,
                style=style,
                config=cfg_arg,
                runner=runner,
            )
            return _respond_action(
                request,
                lambda sc, ctx: _render_new(
                    request, form_values=form_values, status_code=sc, action_ctx=ctx
                ),
                result=result,
                created_slug=slug if result.ok else None,
            )
        except DisallowedCommandError as exc:
            return _respond_action(
                request,
                lambda sc, ctx: _render_new(
                    request, form_values=form_values, status_code=sc, action_ctx=ctx
                ),
                error_message=str(exc),
                status_code=400,
            )

    # -- Packs --------------------------------------------------------------

    @app.get("/packs", response_class=HTMLResponse)
    def packs_page(request: Request) -> HTMLResponse:
        packs = read.read_packs(packs_dir=packs_dir)
        ctx = {
            **_base_ctx(request, title="Packs", active_nav="packs"),
            "packs": packs,
        }
        return templates.TemplateResponse(request, "packs.html", ctx)

    # -- Episode ------------------------------------------------------------

    @app.get("/e/{slug}", response_class=HTMLResponse)
    def episode_page(request: Request, slug: str, tab: str = "overview") -> HTMLResponse:
        try:
            detail = read.read_episode(resolved_cfg, slug, packs_dir=packs_dir)
        except EpisodeError as exc:
            return _render_error(request, status_code=404, title="Episode not found", message=str(exc))
        return _render_episode(request, detail, tab=tab)

    @app.post("/e/{slug}/profile", response_class=HTMLResponse)
    async def episode_profile_action(request: Request, slug: str) -> HTMLResponse:
        try:
            detail = read.read_episode(resolved_cfg, slug, packs_dir=packs_dir)
        except EpisodeError as exc:
            return _render_error(request, status_code=404, title="Episode not found", message=str(exc))
        form = await _parse_form(request)
        category = form.get("category", "").strip() or None
        language = form.get("language", "").strip() or None
        style = form.get("style", "").strip() or None
        ep_target = detail.summary.folder_name
        try:
            result = run.run_episode_profile(
                ep_target,
                category=category,
                language=language,
                style=style,
                config=cfg_arg,
                runner=runner,
            )
            refreshed = read.read_episode(resolved_cfg, slug, packs_dir=packs_dir)
            return _respond_action(
                request,
                lambda sc, ctx: _render_episode(
                    request, refreshed, tab="overview", status_code=sc, action_ctx=ctx
                ),
                result=result,
            )
        except DisallowedCommandError as exc:
            return _respond_action(
                request,
                lambda sc, ctx: _render_episode(
                    request, detail, tab="overview", status_code=sc, action_ctx=ctx
                ),
                error_message=str(exc),
                status_code=400,
            )

    @app.post("/e/{slug}/actions/sources", response_class=HTMLResponse)
    def episode_sources_action(request: Request, slug: str) -> HTMLResponse:
        try:
            detail = read.read_episode(resolved_cfg, slug, packs_dir=packs_dir)
        except EpisodeError as exc:
            return _render_error(request, status_code=404, title="Episode not found", message=str(exc))
        try:
            result = run.run_sources(detail.summary.folder_name, config=cfg_arg, runner=runner)
            return _respond_action(
                request,
                lambda sc, ctx: _render_episode(
                    request, detail, tab="script", status_code=sc, action_ctx=ctx
                ),
                result=result,
            )
        except DisallowedCommandError as exc:
            return _respond_action(
                request,
                lambda sc, ctx: _render_episode(
                    request, detail, tab="script", status_code=sc, action_ctx=ctx
                ),
                error_message=str(exc),
                status_code=400,
            )

    @app.post("/e/{slug}/actions/filmcheck", response_class=HTMLResponse)
    async def episode_filmcheck_action(request: Request, slug: str) -> HTMLResponse:
        try:
            detail = read.read_episode(resolved_cfg, slug, packs_dir=packs_dir)
        except EpisodeError as exc:
            return _render_error(request, status_code=404, title="Episode not found", message=str(exc))
        form = await _parse_form(request)
        check = form.get("check", "").strip()
        size = form.get("size", "").strip() or None
        try:
            result = run.run_filmcheck(
                check, detail.summary.folder_name, size=size, config=cfg_arg, runner=runner
            )
            return _respond_action(
                request,
                lambda sc, ctx: _render_episode(
                    request, detail, tab="look", status_code=sc, action_ctx=ctx
                ),
                result=result,
            )
        except DisallowedCommandError as exc:
            return _respond_action(
                request,
                lambda sc, ctx: _render_episode(
                    request, detail, tab="look", status_code=sc, action_ctx=ctx
                ),
                error_message=str(exc),
                status_code=400,
            )

    @app.post("/e/{slug}/actions/dry-run", response_class=HTMLResponse)
    def episode_dry_run_action(request: Request, slug: str) -> HTMLResponse:
        try:
            detail = read.read_episode(resolved_cfg, slug, packs_dir=packs_dir)
        except EpisodeError as exc:
            return _render_error(request, status_code=404, title="Episode not found", message=str(exc))
        try:
            result = run.run_overnight_dry_run(
                episode=detail.summary.folder_name, config=cfg_arg, runner=runner
            )
            return _respond_action(
                request,
                lambda sc, ctx: _render_episode(
                    request, detail, tab="render", status_code=sc, action_ctx=ctx
                ),
                result=result,
            )
        except DisallowedCommandError as exc:
            return _respond_action(
                request,
                lambda sc, ctx: _render_episode(
                    request, detail, tab="render", status_code=sc, action_ctx=ctx
                ),
                error_message=str(exc),
                status_code=400,
            )

    @app.post("/e/{slug}/actions/{unknown_action}", response_class=HTMLResponse)
    def episode_unknown_action(request: Request, slug: str, unknown_action: str) -> HTMLResponse:
        try:
            detail = read.read_episode(resolved_cfg, slug, packs_dir=packs_dir)
        except EpisodeError as exc:
            return _render_error(request, status_code=404, title="Episode not found", message=str(exc))
        return _respond_action(
            request,
            lambda sc, ctx: _render_episode(
                request, detail, tab="overview", status_code=sc, action_ctx=ctx
            ),
            error_message=f"disallowed action {unknown_action!r}: not in §2 allowlist",
            status_code=400,
        )

    # -- Safe episode media route -------------------------------------------

    @app.get("/e/{slug}/media/{rel_path:path}")
    def episode_media(request: Request, slug: str, rel_path: str):
        try:
            ep = Episode.load(resolved_cfg, slug)
        except EpisodeError as exc:
            return _render_error(request, status_code=404, title="Episode not found", message=str(exc))
        target, status_code, err = _safe_media_path(ep.folder, rel_path)
        if target is None:
            return _render_error(
                request,
                status_code=status_code,
                title="Media refused" if status_code == 403 else "Media not found",
                message=err,
            )
        return FileResponse(target)

    # -- Gate ---------------------------------------------------------------

    @app.get("/e/{slug}/gate/{gate}", response_class=HTMLResponse)
    def gate_page(request: Request, slug: str, gate: int) -> HTMLResponse:
        try:
            gate_detail = read.read_gate(resolved_cfg, slug, gate, packs_dir=packs_dir)
        except EpisodeError as exc:
            return _render_error(request, status_code=404, title="Gate not found", message=str(exc))
        return _render_gate(request, gate_detail)

    @app.post("/e/{slug}/gate/{gate}/approve", response_class=HTMLResponse)
    async def gate_approve_action(request: Request, slug: str, gate: int) -> HTMLResponse:
        try:
            gate_detail = read.read_gate(resolved_cfg, slug, gate, packs_dir=packs_dir)
        except EpisodeError as exc:
            return _render_error(request, status_code=404, title="Gate not found", message=str(exc))
        form = await _parse_form(request)
        note = form.get("note", "").strip()
        ep_target = gate_detail.episode.summary.folder_name
        try:
            result = run.run_episode_approve(
                ep_target, gate, note=note, config=cfg_arg, runner=runner
            )
            refreshed = read.read_gate(resolved_cfg, slug, gate, packs_dir=packs_dir)
            return _respond_action(
                request,
                lambda sc, ctx: _render_gate(request, refreshed, status_code=sc, action_ctx=ctx),
                result=result,
            )
        except DisallowedCommandError as exc:
            return _respond_action(
                request,
                lambda sc, ctx: _render_gate(request, gate_detail, status_code=sc, action_ctx=ctx),
                error_message=str(exc),
                status_code=400,
            )

    @app.post("/e/{slug}/gate/{gate}/reset-to", response_class=HTMLResponse)
    async def gate_reset_action(request: Request, slug: str, gate: int) -> HTMLResponse:
        try:
            gate_detail = read.read_gate(resolved_cfg, slug, gate, packs_dir=packs_dir)
        except EpisodeError as exc:
            return _render_error(request, status_code=404, title="Gate not found", message=str(exc))
        form = await _parse_form(request)
        state = form.get("state", "").strip()
        note = form.get("note", "").strip()
        if not note:
            return _respond_action(
                request,
                lambda sc, ctx: _render_gate(request, gate_detail, status_code=sc, action_ctx=ctx),
                error_message="Send back requires a note explaining what to fix.",
                status_code=400,
            )
        if not state or state not in gate_detail.earlier_states:
            return _respond_action(
                request,
                lambda sc, ctx: _render_gate(request, gate_detail, status_code=sc, action_ctx=ctx),
                error_message=(
                    f"Cannot send back to {state!r}; valid earlier states: "
                    f"{', '.join(gate_detail.earlier_states) or 'none'}"
                ),
                status_code=400,
            )
        ep_target = gate_detail.episode.summary.folder_name
        try:
            result = run.run_episode_reset_to(
                ep_target, state, config=cfg_arg, runner=runner
            )
            refreshed = read.read_gate(resolved_cfg, slug, gate, packs_dir=packs_dir)
            return _respond_action(
                request,
                lambda sc, ctx: _render_gate(request, refreshed, status_code=sc, action_ctx=ctx),
                result=result,
                note_echo=note if result.ok else None,
            )
        except DisallowedCommandError as exc:
            return _respond_action(
                request,
                lambda sc, ctx: _render_gate(request, gate_detail, status_code=sc, action_ctx=ctx),
                error_message=str(exc),
                status_code=400,
            )

    return app


app = create_app()
