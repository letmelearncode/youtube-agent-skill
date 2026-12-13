"""Pure read-only data loaders for the local control panel.

Every function in this module reads existing pipeline files or calls existing
read-only pipeline helpers. It performs zero writes, runs zero subprocesses,
reimplements zero pipeline state/readiness rules, and never exposes values,
keys, or tokens from config.toml.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pipeline import doctor, overnight, profile, sources
from pipeline.config import Config
from pipeline.episode import GATES, STATES, Episode, EpisodeError
from pipeline.package import ready
from pipeline.shorts import render as shorts_render

GATE_TARGET_STATE: dict[int, str] = {gate: state for state, gate in GATES.items()}
GATE_BEFORE_STATE: dict[int, str] = {
    gate: STATES[STATES.index(state) - 1] for gate, state in GATE_TARGET_STATE.items()
}
_GATE_BY_BEFORE_STATE: dict[str, int] = {
    before: gate for gate, before in GATE_BEFORE_STATE.items()
}

STATE_STEPS: tuple[dict[str, Any], ...] = tuple(
    {
        "name": state,
        "index": idx,
        "gate": GATES.get(state),
        "gate_before": _GATE_BY_BEFORE_STATE.get(state),
    }
    for idx, state in enumerate(STATES)
)

_SHORT_MP4_RE = re.compile(r"^short(\d+)\.mp4$")
_PROBE_EXTS = {".jpg", ".jpeg", ".png"}

_NEXT_STEP_TEMPLATES: dict[str, str] = {
    "proposed": "/yt-research then /yt-script, then: python -m pipeline.episode advance {folder} researched",
    "researched": "python -m pipeline.episode approve {folder} 1",
    "script_approved": "python -m pipeline.voice.clone --episode {folder}",
    "narrated": "python -m pipeline.filmcheck glyphs --episode {folder}",
    "scene_built": "python -m pipeline.episode approve {folder} 2",
    "look_approved": "/yt-package then /yt-shorts, then: python -m pipeline.episode advance {folder} packaged",
    "packaged": "python -m pipeline.overnight --episode {folder}",
    "rendered": "python -m pipeline.shorts.render --episode {folder}",
    "shorts_rendered": "python -m pipeline.episode approve {folder} 3",
    "final_approved": "python -m pipeline.package.ready --episode {folder}",
    "ready_to_upload": "python -m pipeline.episode link {folder} <youtube-url>",
    "uploaded_private": "python -m pipeline.daily --dry-run",
    "published": "python -m pipeline.youtube.retention --episode {folder}",
    "analysed": "cat episodes/{folder}/reports/retention.txt",
}


def next_step_command(ep_folder_name: str, state: str) -> str:
    """Return a copyable CLI/skill command line for the episode's current state."""
    tmpl = _NEXT_STEP_TEMPLATES.get(state, "python -m pipeline.episode status {folder}")
    return tmpl.format(folder=ep_folder_name)


@dataclass(frozen=True)
class DoctorCheckItem:
    name: str
    ok: bool
    warn: bool
    status: str
    fix: str


@dataclass(frozen=True)
class DoctorSummary:
    ok: bool
    ok_count: int
    warn_count: int
    fail_count: int
    checks: list[DoctorCheckItem]


@dataclass(frozen=True)
class PackInfo:
    kind: str
    name: str
    label: str
    status: str
    stable: bool
    reference_episode: str | None
    data: dict[str, Any]


@dataclass(frozen=True)
class BrokenPackInfo:
    kind: str
    name: str
    problem: str
    is_unbuilt: bool


@dataclass(frozen=True)
class PacksSummary:
    packs: list[PackInfo]
    broken: list[BrokenPackInfo]
    by_kind: dict[str, list[PackInfo]]
    stable_packs: list[PackInfo]
    experimental_packs: list[PackInfo]
    defaults: dict[str, str]


@dataclass(frozen=True)
class ProfileSummary:
    category: PackInfo
    language: PackInfo
    style: PackInfo
    explicit: bool
    describe: str
    non_stable: list[PackInfo]
    has_experimental: bool
    checks_off: list[str]
    words_per_minute: int


@dataclass(frozen=True)
class EpisodeSummary:
    folder_name: str
    slug: str
    state: str
    state_index: int
    pipeline: str
    voice: str
    look: str | None
    video_id: str | None
    created: str | None
    published_at: str | None
    approvals: dict[str, dict[str, Any]]
    progress: list[str]
    last_error: dict[str, Any] | None
    next_step: str
    profile: ProfileSummary | None
    profile_error: str | None
    error: str | None = None


@dataclass(frozen=True)
class BoardData:
    doctor: DoctorSummary
    packs: PacksSummary
    episodes: list[EpisodeSummary]
    states: tuple[str, ...]
    gates: dict[str, int]
    state_steps: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class SourceItem:
    id: str
    title: str
    url: str
    accessed: str


@dataclass(frozen=True)
class ScriptLineItem:
    id: int | str | None
    text: str
    spoken: str
    hero: str
    typed: str
    claim: bool
    source_ids: list[str]
    sources: list[SourceItem]
    missing_sources: list[str]


@dataclass(frozen=True)
class ScriptTakeItem:
    take: str
    lines: list[ScriptLineItem]


@dataclass(frozen=True)
class ScriptSection:
    takes: list[ScriptTakeItem]
    word_count: int
    words_per_minute: int
    estimated_runtime_seconds: float | None
    estimated_runtime_display: str
    sources: list[SourceItem]
    sources_error: str | None
    sources_problems: list[str]
    sources_skip_reason: str | None
    script_error: str | None


@dataclass(frozen=True)
class MediaFile:
    rel_path: str
    name: str
    size_bytes: int


@dataclass(frozen=True)
class LookSection:
    look: str | None
    probe_stills: list[MediaFile]
    has_film_dir: bool
    has_shorts_spans: bool


@dataclass(frozen=True)
class RenderSection:
    progress: list[str]
    prep_problems: list[str]
    files: list[MediaFile]
    dry_run_command: str


@dataclass(frozen=True)
class ShortSpanItem:
    index: int
    t0: float | None
    t1: float | None
    duration: float | None
    hook: str
    rendered_file: MediaFile | None
    hook_image: MediaFile | None
    done: bool


@dataclass(frozen=True)
class ShortsSection:
    spans: list[ShortSpanItem]
    validation_problems: list[str]
    film_duration: float | None
    error: str | None


@dataclass(frozen=True)
class PackageSection:
    title: str
    description: str
    chapters: list[str]
    tags: list[str]
    credits: str
    thumbnail: MediaFile | None
    thumbnail_spec: dict[str, Any] | None
    final_video: MediaFile | None
    captions: MediaFile | None
    upload_checklist: str | None
    ready_problems: list[str]
    ready_valid: bool


@dataclass(frozen=True)
class EpisodeDetail:
    summary: EpisodeSummary
    history: list[dict[str, Any]]
    errors: list[dict[str, Any]]
    earlier_states: list[str]
    can_change_profile: bool
    script: ScriptSection
    look: LookSection
    render: RenderSection
    shorts: ShortsSection
    package: PackageSection
    states: tuple[str, ...]
    gates: dict[str, int]
    state_steps: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class GateDetail:
    episode: EpisodeDetail
    gate: int
    needed_state: str
    target_state: str
    is_at_gate: bool
    already_approved: bool
    approval_record: dict[str, Any] | None
    experimental_packs: list[str]
    checks_off: list[str]
    earlier_states: list[str]


def _pack_to_info(pack: profile.Pack) -> PackInfo:
    ref = pack.get("reference_episode")
    return PackInfo(
        kind=pack.kind,
        name=pack.name,
        label=pack.label(),
        status=pack.status,
        stable=pack.stable,
        reference_episode=str(ref) if ref else None,
        data=dict(pack.data),
    )


def _profile_to_summary(prof: profile.Profile) -> ProfileSummary:
    cat = _pack_to_info(prof.category)
    lang = _pack_to_info(prof.language)
    style = _pack_to_info(prof.style)
    non_stable = [_pack_to_info(p) for p in prof.non_stable()]
    return ProfileSummary(
        category=cat,
        language=lang,
        style=style,
        explicit=prof.explicit,
        describe=prof.describe(),
        non_stable=non_stable,
        has_experimental=bool(non_stable),
        checks_off=prof.checks_off(),
        words_per_minute=int(prof.language["words_per_minute"]),
    )


def _media_file(ep_folder: Path, path: Path) -> MediaFile | None:
    if not path.is_file():
        return None
    return MediaFile(
        rel_path=path.relative_to(ep_folder).as_posix(),
        name=path.name,
        size_bytes=path.stat().st_size,
    )


def _build_episode_summary(ep: Episode, packs_dir: Path | None = None) -> EpisodeSummary:
    d = ep._d
    prof_summary: ProfileSummary | None = None
    prof_err: str | None = None
    try:
        prof = profile.load(ep, packs_dir=packs_dir)
        prof_summary = _profile_to_summary(prof)
    except (profile.ProfileError, EpisodeError) as exc:
        prof_err = str(exc)
    errors = list(d.get("errors", []))
    last_error = dict(errors[-1]) if errors else None
    approvals = {str(k): dict(v) for k, v in d.get("approvals", {}).items() if isinstance(v, dict)}
    return EpisodeSummary(
        folder_name=ep.folder.name,
        slug=str(d.get("slug") or ep.folder.name),
        state=ep.state,
        state_index=STATES.index(ep.state),
        pipeline=str(d.get("pipeline") or "A"),
        voice=ep.voice,
        look=ep.look,
        video_id=ep.video_id,
        created=d.get("created"),
        published_at=d.get("published_at"),
        approvals=approvals,
        progress=ep.progress,
        last_error=last_error,
        next_step=next_step_command(ep.folder.name, ep.state),
        profile=prof_summary,
        profile_error=prof_err,
    )


def read_doctor(cfg: Config) -> DoctorSummary:
    """Read environment doctor checks without running any external mutations."""
    items: list[DoctorCheckItem] = []
    ok_count = 0
    warn_count = 0
    fail_count = 0
    overall_ok = True
    for check in doctor.checks(cfg):
        show_fix = bool(
            check.fix
            and (not check.ok or check.name in doctor.INFORMATIONAL or check.name in doctor.SHOW_FIX)
        )
        if not check.ok:
            status = "FAIL"
            fail_count += 1
            if check.name not in doctor.INFORMATIONAL:
                overall_ok = False
        elif check.warn:
            status = "WARN"
            warn_count += 1
        else:
            status = "ok"
            ok_count += 1
        items.append(
            DoctorCheckItem(
                name=check.name,
                ok=check.ok,
                warn=check.warn,
                status=status,
                fix=check.fix if show_fix else "",
            )
        )
    return DoctorSummary(
        ok=overall_ok,
        ok_count=ok_count,
        warn_count=warn_count,
        fail_count=fail_count,
        checks=items,
    )


def read_packs(packs_dir: Path | None = None) -> PacksSummary:
    """Read all valid, broken, and unbuilt packs via pipeline.profile.all_packs."""
    packs: list[PackInfo] = []
    broken: list[BrokenPackInfo] = []
    by_kind: dict[str, list[PackInfo]] = {kind: [] for kind in profile.KINDS}
    for entry in profile.all_packs(packs_dir):
        if isinstance(entry, profile.Pack):
            info = _pack_to_info(entry)
            packs.append(info)
            by_kind.setdefault(info.kind, []).append(info)
        else:
            kind, name, problem = entry
            broken.append(
                BrokenPackInfo(
                    kind=kind,
                    name=name,
                    problem=problem,
                    is_unbuilt=problem.startswith("no pack.toml"),
                )
            )
    return PacksSummary(
        packs=packs,
        broken=broken,
        by_kind=by_kind,
        stable_packs=[p for p in packs if p.stable],
        experimental_packs=[p for p in packs if not p.stable],
        defaults=dict(profile.DEFAULTS),
    )


def read_board(cfg: Config, packs_dir: Path | None = None) -> BoardData:
    """Read Board screen data: doctor strip, packs summary, and all episodes."""
    episodes: list[EpisodeSummary] = []
    if cfg.episodes_dir.is_dir():
        for folder in sorted(cfg.episodes_dir.iterdir()):
            if not (folder.is_dir() and (folder / "state.json").is_file()):
                continue
            try:
                ep = Episode.load(cfg, str(folder))
                episodes.append(_build_episode_summary(ep, packs_dir=packs_dir))
            except (EpisodeError, OSError, ValueError) as exc:
                episodes.append(
                    EpisodeSummary(
                        folder_name=folder.name,
                        slug=folder.name,
                        state="unknown",
                        state_index=-1,
                        pipeline="A",
                        voice="owner",
                        look=None,
                        video_id=None,
                        created=None,
                        published_at=None,
                        approvals={},
                        progress=[],
                        last_error=None,
                        next_step=f"python -m pipeline.episode status {folder.name}",
                        profile=None,
                        profile_error=None,
                        error=str(exc),
                    )
                )
    return BoardData(
        doctor=read_doctor(cfg),
        packs=read_packs(packs_dir),
        episodes=episodes,
        states=STATES,
        gates=dict(GATES),
        state_steps=STATE_STEPS,
    )


def _read_script_section(ep: Episode, wpm: int) -> ScriptSection:
    sources_map: dict[str, sources.Source] = {}
    sources_error: str | None = None
    sources_path = ep.folder / "sources.md"
    if sources_path.is_file():
        try:
            sources_map = sources.parse_sources(sources_path.read_text())
        except (sources.SourcesError, OSError) as exc:
            sources_error = str(exc)
    else:
        sources_error = f"{sources_path} not found"

    sources_list = [
        SourceItem(id=s.id, title=s.title, url=s.url, accessed=s.accessed.isoformat())
        for s in sources_map.values()
    ]

    try:
        sources_problems = sources.check_folder(ep.folder)
        skip_reason = None if sources_problems else sources.skip_reason(ep.folder)
    except (profile.ProfileError, EpisodeError, OSError) as exc:
        sources_problems = [str(exc)]
        skip_reason = None

    script_path = ep.folder / "script.json"
    if not script_path.is_file() and (ep.folder / "film" / "script.json").is_file():
        script_path = ep.folder / "film" / "script.json"

    takes: list[ScriptTakeItem] = []
    script_error: str | None = None
    word_count = 0
    if not script_path.is_file():
        script_error = f"{ep.folder / 'script.json'} not found"
    else:
        try:
            raw_script = json.loads(script_path.read_text())
            if not isinstance(raw_script, dict):
                raise ValueError("script.json must be a JSON object")
            for raw_take in raw_script.get("takes", []):
                if not isinstance(raw_take, dict):
                    continue
                take_name = str(raw_take.get("take") or "")
                line_items: list[ScriptLineItem] = []
                for raw_line in raw_take.get("lines", []):
                    if not isinstance(raw_line, dict):
                        continue
                    text = str(raw_line.get("text") or "")
                    spoken = str(raw_line.get("spoken") or "")
                    hero = str(raw_line.get("hero") or "")
                    typed = str(raw_line.get("typed") or "")
                    spoken_for_count = spoken.strip() or text.strip()
                    word_count += len(spoken_for_count.split())
                    raw_cited = raw_line.get("sources") or []
                    source_ids = [str(s) for s in raw_cited] if isinstance(raw_cited, list) else []
                    resolved = [
                        SourceItem(
                            id=sources_map[sid].id,
                            title=sources_map[sid].title,
                            url=sources_map[sid].url,
                            accessed=sources_map[sid].accessed.isoformat(),
                        )
                        for sid in source_ids
                        if sid in sources_map
                    ]
                    missing = [sid for sid in source_ids if sid not in sources_map]
                    line_items.append(
                        ScriptLineItem(
                            id=raw_line.get("id"),
                            text=text,
                            spoken=spoken,
                            hero=hero,
                            typed=typed,
                            claim=bool(raw_line.get("claim")),
                            source_ids=source_ids,
                            sources=resolved,
                            missing_sources=missing,
                        )
                    )
                takes.append(ScriptTakeItem(take=take_name, lines=line_items))
        except (OSError, ValueError, TypeError) as exc:
            script_error = f"cannot read script.json: {exc}"

    if wpm > 0:
        est_seconds = word_count / wpm * 60.0
        total_s = round(est_seconds)
        est_display = f"{total_s // 60}:{total_s % 60:02d}"
    else:
        est_seconds = None
        est_display = "unmeasured"

    return ScriptSection(
        takes=takes,
        word_count=word_count,
        words_per_minute=wpm,
        estimated_runtime_seconds=est_seconds,
        estimated_runtime_display=est_display,
        sources=sources_list,
        sources_error=sources_error,
        sources_problems=sources_problems,
        sources_skip_reason=skip_reason,
        script_error=script_error,
    )


def _read_look_section(ep: Episode) -> LookSection:
    probe_dir = ep.folder / "film" / "out" / "probe"
    stills: list[MediaFile] = []
    if probe_dir.is_dir():
        for path in sorted(probe_dir.iterdir()):
            if path.is_file() and path.suffix.lower() in _PROBE_EXTS:
                mf = _media_file(ep.folder, path)
                if mf is not None:
                    stills.append(mf)
    return LookSection(
        look=ep.look,
        probe_stills=stills,
        has_film_dir=(ep.folder / "film").is_dir(),
        has_shorts_spans=(ep.folder / "meta" / "shorts.json").is_file(),
    )


def _read_render_section(ep: Episode) -> RenderSection:
    try:
        prep_problems = overnight.prep_problems(ep)
    except OSError as exc:
        prep_problems = [str(exc)]
    files: list[MediaFile] = []
    for rel in ("out/film_raw.mp4", "out/final.mp4", "out/captions.srt", "out/thumbnail.jpg"):
        mf = _media_file(ep.folder, ep.folder / rel)
        if mf is not None:
            files.append(mf)
    return RenderSection(
        progress=ep.progress,
        prep_problems=prep_problems,
        files=files,
        dry_run_command=f"python -m pipeline.overnight --dry-run --episode {ep.folder.name}",
    )


def _read_shorts_section(ep: Episode) -> ShortsSection:
    shorts_json = ep.folder / "meta" / "shorts.json"
    shorts_dir = ep.folder / "out" / "shorts"
    raw_spans: list[dict[str, Any]] = []
    error: str | None = None
    validation_problems: list[str] = []
    film_duration: float | None = None

    if shorts_json.is_file():
        try:
            loaded = json.loads(shorts_json.read_text())
            if not isinstance(loaded, list) or not all(isinstance(s, dict) for s in loaded):
                error = f"{shorts_json.name} must be a list of span objects"
            else:
                raw_spans = loaded
                if not raw_spans:
                    error = f"{shorts_json.name} is empty"
        except (OSError, ValueError) as exc:
            error = f"cannot read {shorts_json.name}: {exc}"

    timing_path = ep.folder / "film" / "audio" / "timing.json"
    if timing_path.is_file():
        try:
            film_duration = shorts_render.film_length(ep)
        except EpisodeError as exc:
            validation_problems.append(str(exc))

    if raw_spans and film_duration is not None:
        validation_problems.extend(shorts_render.validate_spans(raw_spans, film_duration))

    span_items: list[ShortSpanItem] = []
    for idx, span in enumerate(raw_spans, 1):
        t0 = span.get("t0")
        t1 = span.get("t1")
        t0_f = float(t0) if isinstance(t0, (int, float)) and not isinstance(t0, bool) else None
        t1_f = float(t1) if isinstance(t1, (int, float)) and not isinstance(t1, bool) else None
        dur = (t1_f - t0_f) if (t0_f is not None and t1_f is not None) else None
        rendered = _media_file(ep.folder, shorts_dir / f"short{idx}.mp4")
        hook_img = _media_file(ep.folder, shorts_dir / f"short{idx}_hook.png")
        span_items.append(
            ShortSpanItem(
                index=idx,
                t0=t0_f,
                t1=t1_f,
                duration=dur,
                hook=str(span.get("hook") or ""),
                rendered_file=rendered,
                hook_image=hook_img,
                done=f"short{idx}" in ep.progress,
            )
        )

    # Include any extra rendered shortN.mp4 files on disk beyond meta/shorts.json length.
    if shorts_dir.is_dir():
        extra_files: list[tuple[int, Path]] = []
        for path in shorts_dir.iterdir():
            m = _SHORT_MP4_RE.match(path.name)
            if m and path.is_file():
                idx = int(m.group(1))
                if idx > len(span_items):
                    extra_files.append((idx, path))
        for idx, path in sorted(extra_files):
            span_items.append(
                ShortSpanItem(
                    index=idx,
                    t0=None,
                    t1=None,
                    duration=None,
                    hook="",
                    rendered_file=_media_file(ep.folder, path),
                    hook_image=_media_file(ep.folder, shorts_dir / f"short{idx}_hook.png"),
                    done=f"short{idx}" in ep.progress,
                )
            )

    return ShortsSection(
        spans=span_items,
        validation_problems=validation_problems,
        film_duration=film_duration,
        error=error,
    )


def _read_package_section(ep: Episode) -> PackageSection:
    credits_path = ep.folder / "film" / "credits.md"
    credits = credits_path.read_text().strip() if credits_path.is_file() else ""
    upload_md = ep.folder / "UPLOAD.md"
    upload_checklist = upload_md.read_text() if upload_md.is_file() else None

    thumb_spec: dict[str, Any] | None = None
    thumb_json = ep.folder / "meta" / "thumbnail.json"
    if thumb_json.is_file():
        try:
            loaded = json.loads(thumb_json.read_text())
            if isinstance(loaded, dict):
                thumb_spec = loaded
        except (OSError, ValueError):
            thumb_spec = None

    try:
        ready_problems = ready.validate(ep)
    except (EpisodeError, profile.ProfileError, OSError) as exc:
        ready_problems = [str(exc)]

    return PackageSection(
        title=ep.meta("title.txt"),
        description=ep.meta("description.md"),
        chapters=ep.meta_lines("chapters.txt"),
        tags=ep.meta_lines("tags.txt"),
        credits=credits,
        thumbnail=_media_file(ep.folder, ep.folder / "out" / "thumbnail.jpg"),
        thumbnail_spec=thumb_spec,
        final_video=_media_file(ep.folder, ep.folder / "out" / "final.mp4"),
        captions=_media_file(ep.folder, ep.folder / "out" / "captions.srt"),
        upload_checklist=upload_checklist,
        ready_problems=ready_problems,
        ready_valid=len(ready_problems) == 0,
    )


def read_episode(
    cfg: Config,
    slug_or_folder: str,
    packs_dir: Path | None = None,
) -> EpisodeDetail:
    """Read all Episode screen sections and tabs for one episode."""
    ep = Episode.load(cfg, slug_or_folder)
    summary = _build_episode_summary(ep, packs_dir=packs_dir)
    wpm = summary.profile.words_per_minute if summary.profile else 0
    earlier_states = list(STATES[: summary.state_index])
    return EpisodeDetail(
        summary=summary,
        history=[dict(h) for h in ep._d.get("history", []) if isinstance(h, dict)],
        errors=[dict(e) for e in ep._d.get("errors", []) if isinstance(e, dict)],
        earlier_states=earlier_states,
        can_change_profile=(ep.state == "proposed"),
        script=_read_script_section(ep, wpm=wpm),
        look=_read_look_section(ep),
        render=_read_render_section(ep),
        shorts=_read_shorts_section(ep),
        package=_read_package_section(ep),
        states=STATES,
        gates=dict(GATES),
        state_steps=STATE_STEPS,
    )


def read_gate(
    cfg: Config,
    slug_or_folder: str,
    gate: int,
    packs_dir: Path | None = None,
) -> GateDetail:
    """Read Gate screen data (evidence + gate status) for gate 1, 2, or 3."""
    if isinstance(gate, bool) or gate not in GATE_TARGET_STATE:
        raise EpisodeError(f"unknown gate {gate!r}; gates are {sorted(GATE_TARGET_STATE)}")
    detail = read_episode(cfg, slug_or_folder, packs_dir=packs_dir)
    needed_state = GATE_BEFORE_STATE[gate]
    target_state = GATE_TARGET_STATE[gate]
    approval_record = detail.summary.approvals.get(str(gate))
    prof = detail.summary.profile
    experimental = [p.label for p in prof.non_stable if p.status == "experimental"] if prof else []
    checks_off = list(prof.checks_off) if prof else []
    return GateDetail(
        episode=detail,
        gate=gate,
        needed_state=needed_state,
        target_state=target_state,
        is_at_gate=(detail.summary.state == needed_state),
        already_approved=(approval_record is not None),
        approval_record=approval_record,
        experimental_packs=experimental,
        checks_off=checks_off,
        earlier_states=detail.earlier_states,
    )
