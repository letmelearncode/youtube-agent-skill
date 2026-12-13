"""Episode state machine: one folder per episode, state kept in state.json.

States advance one step at a time; entering script_approved, look_approved or
final_approved needs the matching human gate (1, 2, 3) approved first, and a
gate can only be approved in the state right before it (gate 1 at researched,
gate 2 at scene_built, gate 3 at shorts_rendered). Recorded errors and
sub-step progress belong to the current state: every successful transition
and every reset-to clears both.

Each episode has a profile (category, language, style; pipeline.profile), written to
profile.toml by `new` and fixed once the episode leaves `proposed`: to change it, reset-to
proposed, then `profile`. `new` refuses more than one pack that is not stable, and gate 3 refuses
any experimental pack (it can be built and judged, never shipped).

    python -m pipeline.episode new <slug> [--pipeline A] [--category C] [--language L] [--style S]
    python -m pipeline.episode profile <slug> [--category C] [--language L] [--style S]
    python -m pipeline.episode status <slug>
    python -m pipeline.episode list
    python -m pipeline.episode approve <slug> <gate> [--note TEXT] [--source cli|panel]
    python -m pipeline.episode advance <slug> <state>
    python -m pipeline.episode reset-to <slug> <state>
    python -m pipeline.episode link <slug> <youtube-url>
    python -m pipeline.episode voice <slug> owner|clone
    python -m pipeline.episode look <slug> <look-name>

Add `--config PATH` before the subcommand to use another config.toml.
<slug> may be the bare slug or the full folder name. Errors print and exit 2.
"""
import argparse
import json
import os
import re
import sys
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from pipeline.config import Config, load_config

STATES: tuple[str, ...] = (
    "proposed", "researched", "script_approved", "narrated", "scene_built",
    "look_approved", "packaged", "rendered", "shorts_rendered",
    "final_approved", "ready_to_upload", "uploaded_private", "published",
    "analysed",
)
GATES = {"script_approved": 1, "look_approved": 2, "final_approved": 3}
VOICES = ("owner", "clone", "gemini_tts")
FORMAT_MODES = ("long_form", "standalone_short")   # genvideo spec §7.2; absent in state.json = long_form
AI_PROVENANCE_KINDS = ("ai_video", "ai_image", "ai_tts")
APPROVAL_SOURCES = ("cli", "panel")
SUBDIRS = ("film", "raw", "out/shorts", "meta", "reports")
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
ACCEPTED_URL_FORMS = (
    "https://youtu.be/<id>, https://www.youtube.com/watch?v=<id>, "
    "https://youtube.com/shorts/<id>, https://studio.youtube.com/video/<id>/edit"
)


class EpisodeError(Exception):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _atomic_write(path: Path, text: str) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def parse_video_id(url: str) -> str:
    u = urlparse(url.strip())
    host = (u.hostname or "").lower()
    parts = [p for p in u.path.split("/") if p]
    vid = None
    if host == "youtu.be" and parts:
        vid = parts[0]
    elif host in ("youtube.com", "www.youtube.com", "m.youtube.com"):
        if u.path == "/watch":
            vid = (parse_qs(u.query).get("v") or [None])[0]
        elif len(parts) == 2 and parts[0] == "shorts":
            vid = parts[1]
    elif host == "studio.youtube.com" and len(parts) >= 2 and parts[0] == "video":
        vid = parts[1]
    if vid is None or not _ID_RE.match(vid):
        raise ValueError(f"cannot find a video id in {url!r}; accepted forms: {ACCEPTED_URL_FORMS}")
    return vid


class Episode:
    def __init__(self, folder: Path, data: dict):
        self._folder = folder
        self._d = data

    # -- construction -------------------------------------------------------
    @classmethod
    def create(cls, cfg: Config, slug: str, pipeline: str = "A",
               when: date | None = None, category: str | None = None,
               language: str | None = None, style: str | None = None,
               format_mode: str = "long_form") -> "Episode":
        from pipeline import profile
        if format_mode not in FORMAT_MODES:
            raise EpisodeError(f"format mode must be one of {FORMAT_MODES}, got {format_mode!r}")
        if not _SLUG_RE.match(slug):
            raise EpisodeError(f"invalid slug {slug!r}: use lowercase letters, digits and hyphens")
        iso = (when or date.today()).isocalendar()
        folder = cfg.episodes_dir / f"{iso.year}-W{iso.week:02d}-{slug}"
        if folder.exists():
            raise EpisodeError(f"episode folder already exists: {folder}")
        # Check the profile before creating anything, so a bad choice leaves no half-made folder.
        choice = {"category": category or profile.DEFAULTS["category"],
                  "language": language or profile.DEFAULTS["language"],
                  "style": style or profile.DEFAULTS["style"]}
        try:
            shaky = profile.resolve(choice).non_stable()
        except profile.ProfileError as e:
            raise EpisodeError(str(e)) from None
        if len(shaky) > 1:
            raise EpisodeError("one new axis per episode: " + " and ".join(p.label() for p in shaky)
                               + " are not stable; use at most one")
        for sub in SUBDIRS:
            (folder / sub).mkdir(parents=True)
        (folder / "sources.md").write_text("# Sources\n")
        _atomic_write(folder / "script.json", json.dumps({"takes": []}, indent=2) + "\n")
        now = _now()
        ep = cls(folder, {
            "slug": slug, "pipeline": pipeline, "state": "proposed", "voice": "owner",
            "look": None, "video_id": None, "published_at": None, "created": now,
            "history": [{"state": "proposed", "at": now}], "approvals": {}, "errors": [],
        })
        if format_mode != "long_form":
            ep._d["format_mode"] = format_mode        # long-form episodes keep their state.json unchanged
        ep._save()
        profile.write(folder, **choice)
        return ep

    @classmethod
    def load(cls, cfg: Config, slug_or_folder: str) -> "Episode":
        folder = cls._find(cfg, slug_or_folder)
        path = folder / "state.json"
        try:
            data = json.loads(path.read_text())
        except FileNotFoundError:
            raise EpisodeError(f"{path} not found") from None
        except json.JSONDecodeError as e:
            raise EpisodeError(f"{path} is not valid JSON: {e}") from None
        if not isinstance(data, dict) or data.get("state") not in STATES:
            got = data.get("state") if isinstance(data, dict) else data
            raise EpisodeError(
                f"{path} has unknown state {got!r}; expected one of: {', '.join(STATES)}")
        data.setdefault("voice", "owner")
        for key, default in (("history", []), ("approvals", {}), ("errors", [])):
            data.setdefault(key, default)
        return cls(folder, data)

    @staticmethod
    def _find(cfg: Config, name: str) -> Path:
        direct = Path(name)
        if direct.is_dir() and (direct / "state.json").exists():
            return direct
        exact = cfg.episodes_dir / name
        if exact.is_dir():
            return exact
        matches = sorted(cfg.episodes_dir.glob(f"*-{name}")) if cfg.episodes_dir.is_dir() else []
        matches = [m for m in matches if re.fullmatch(r"\d{4}-W\d{2}-" + re.escape(name), m.name)]
        if len(matches) == 1:
            return matches[0]
        if matches:
            raise EpisodeError(
                f"{name!r} is ambiguous: {', '.join(m.name for m in matches)}; use the folder name")
        raise EpisodeError(f"no episode {name!r} in {cfg.episodes_dir}")

    # -- properties ---------------------------------------------------------
    @property
    def folder(self) -> Path:
        return self._folder

    @property
    def state(self) -> str:
        return self._d["state"]

    @property
    def voice(self) -> str:
        return self._d["voice"]

    @property
    def look(self) -> str | None:
        return self._d.get("look")

    @property
    def video_id(self) -> str | None:
        return self._d.get("video_id")

    @property
    def published_at(self) -> datetime | None:
        raw = self._d.get("published_at")
        return datetime.fromisoformat(raw) if raw else None

    @property
    def progress(self) -> list[str]:
        """Names of sub-steps finished in the current state (cleared on every transition)."""
        return list(self._d.get("progress", []))

    # -- transitions --------------------------------------------------------
    def _save(self) -> None:
        _atomic_write(self._folder / "state.json", json.dumps(self._d, indent=2) + "\n")

    def _enter(self, to: str) -> None:
        """Validate and apply a transition in memory; caller saves."""
        if to not in STATES:
            raise EpisodeError(f"unknown state {to!r}; expected one of: {', '.join(STATES)}")
        i = STATES.index(self.state)
        if i + 1 >= len(STATES) or STATES[i + 1] != to:
            nxt = STATES[i + 1] if i + 1 < len(STATES) else "none (final state)"
            raise EpisodeError(f"cannot advance {self.state} -> {to}; next state is {nxt}")
        gate = GATES.get(to)
        if gate is not None and str(gate) not in self._d["approvals"]:
            raise EpisodeError(
                f"entering {to} needs gate {gate} approved first "
                f"(python -m pipeline.episode approve <slug> {gate})")
        now = _now()
        self._d["state"] = to
        self._d["history"].append({"state": to, "at": now})
        self._d["progress"] = []
        self._d["errors"] = []
        if to == "published" and not self._d.get("published_at"):
            self._d["published_at"] = now

    def advance(self, to: str) -> None:
        self._enter(to)
        self._save()

    def approve(self, gate: int, note: str = "", source: str = "cli") -> None:
        if source not in APPROVAL_SOURCES:
            raise EpisodeError(f"approval source must be one of {APPROVAL_SOURCES}, got {source!r}")
        if gate not in GATES.values():
            raise EpisodeError(f"unknown gate {gate!r}; gates are {sorted(GATES.values())}")
        gated = next(s for s, g in GATES.items() if g == gate)
        needed = STATES[STATES.index(gated) - 1]
        if self.state != needed:
            raise EpisodeError(f"gate {gate} can only be approved at {needed}; "
                               f"{self._folder.name} is {self.state}")
        if gate == 3:
            experimental = [p.label() for p in self.profile().packs() if p.status == "experimental"]
            if experimental:
                raise EpisodeError("gate 3 blocked: an experimental pack is never shipped ("
                                   + ", ".join(experimental) + "). Only the owner can promote it, "
                                   "in its pack.toml, after its reference episode passes all three gates")
        if gate == 1:
            from pipeline.hook import check_folder as hook_check
            from pipeline.sources import check_folder
            problems = check_folder(self._folder)
            if problems:
                raise EpisodeError("gate 1 blocked, sources check failed:\n" + "\n".join(problems))
            problems = hook_check(self._folder).problems
            if problems:
                raise EpisodeError("gate 1 blocked, hook check failed (python -m pipeline.hook):\n"
                                   + "\n".join(problems))
        self._d["approvals"][str(gate)] = {"at": _now(), "note": note, "source": source}
        self._save()

    def reset_to(self, state: str) -> None:
        if state not in STATES:
            raise EpisodeError(f"unknown state {state!r}; expected one of: {', '.join(STATES)}")
        target = STATES.index(state)
        if target > STATES.index(self.state):
            raise EpisodeError(f"cannot reset forward: {self.state} -> {state}")
        for name, gate in GATES.items():
            if STATES.index(name) > target:
                self._d["approvals"].pop(str(gate), None)
        self._d["state"] = state
        self._d["history"].append({"state": state, "at": _now(), "reset": True})
        self._d["progress"] = []
        self._d["errors"] = []
        self._save()

    def set_voice(self, mode: str) -> None:
        if mode not in VOICES:
            raise EpisodeError(f"voice must be one of {VOICES}, got {mode!r}")
        self._d["voice"] = mode
        self._save()

    def profile(self):
        """The episode's pipeline.profile.Profile (the defaults when it has no profile.toml)."""
        from pipeline import profile
        try:
            return profile.load(self._folder)
        except profile.ProfileError as e:
            raise EpisodeError(str(e)) from None

    def set_profile(self, category: str | None = None, language: str | None = None,
                    style: str | None = None):
        """Change the profile; only while proposed (reset-to proposed first, which clears the gates)."""
        from pipeline import profile
        if self.state != "proposed":
            raise EpisodeError(f"the profile is fixed once an episode leaves proposed; "
                               f"{self._folder.name} is {self.state}. Run reset-to proposed first "
                               "(it clears every gate)")
        current, _ = profile.read_choice(self._folder)
        try:
            return profile.write(self._folder, category or current["category"],
                                 language or current["language"], style or current["style"])
        except profile.ProfileError as e:
            raise EpisodeError(str(e)) from None

    def set_look(self, name: str) -> None:
        self._d["look"] = name
        self._save()

    def link(self, url: str) -> str:
        try:
            vid = parse_video_id(url)
        except ValueError as e:
            raise EpisodeError(str(e)) from None
        self._d["video_id"] = vid
        if self.state == "ready_to_upload":
            self._enter("uploaded_private")
        self._save()
        return vid

    def mark_progress(self, step: str) -> None:
        self._d.setdefault("progress", []).append(step)
        self._save()

    def fail(self, step: str, error: str) -> None:
        self._d["errors"].append({"step": step, "error": error, "at": _now()})
        self._save()

    # -- helpers ------------------------------------------------------------
    def meta(self, name: str) -> str:
        """Text of meta/<name>.txt (or meta/<name> if it has an extension); "" if absent."""
        path = self._folder / "meta" / (name if "." in name else f"{name}.txt")
        return path.read_text().strip() if path.is_file() else ""

    def meta_lines(self, name: str) -> list[str]:
        return [ln.strip() for ln in self.meta(name).splitlines() if ln.strip()]

    @property
    def format_mode(self) -> str:
        return self._d.get("format_mode", "long_form")

    @property
    def standalone_short(self) -> bool:
        return self.format_mode == "standalone_short"

    def uses_synthetic_media(self) -> bool:
        """True when YouTube's altered-or-synthetic disclosure applies (genvideo spec §9 item 1):
        a cloned or Gemini TTS voice, the genvideo style, or an AI entry in film/provenance.json."""
        if self.voice in ("clone", "gemini_tts"):
            return True
        try:
            if self.profile().style.name == "genvideo":
                return True
        except EpisodeError:
            pass
        path = self._folder / "film" / "provenance.json"
        try:
            doc = json.loads(path.read_text()) if path.is_file() else {}
        except (OSError, ValueError):
            return True        # unreadable provenance: disclose rather than guess
        entries = doc.get("assets", doc) if isinstance(doc, dict) else doc
        return isinstance(entries, list) and any(
            isinstance(e, dict) and e.get("kind") in AI_PROVENANCE_KINDS for e in entries)


# -- CLI --------------------------------------------------------------------
def _describe(ep: Episode) -> str:
    d = ep._d
    lines = [
        f"{ep.folder.name}: {ep.state}",
        f"  voice: {ep.voice}  look: {ep.look or '-'}  video_id: {ep.video_id or '-'}"
        + (f"  format: {ep.format_mode}" if ep.standalone_short else ""),
        f"  approvals: {', '.join(sorted(d['approvals'])) or '-'}",
    ]
    try:
        prof = ep.profile()
        lines.append(f"  profile: {prof.describe()}")
        lines += [f"  check off: {c}" for c in prof.checks_off()]
    except EpisodeError as e:
        lines.append(f"  profile: BROKEN: {e}")
    if d["errors"]:
        last = d["errors"][-1]
        lines.append(f"  last error ({last['step']}): {last['error']}")
    return "\n".join(lines)


def _run(args: argparse.Namespace) -> None:
    cfg = load_config(Path(args.config) if args.config else None)
    cmd = args.cmd
    if cmd == "new":
        ep = Episode.create(cfg, args.slug, pipeline=args.pipeline, category=args.category,
                            language=args.language, style=args.style, format_mode=args.mode)
        print(ep.folder)
        print(f"  profile: {ep.profile().describe()}")
        if ep.standalone_short:
            print("  format: standalone_short (a 9:16 Short with no long-form video)")
    elif cmd == "list":
        if cfg.episodes_dir.is_dir():
            for f in sorted(cfg.episodes_dir.iterdir()):
                if (f / "state.json").exists():
                    ep = Episode.load(cfg, str(f))
                    try:
                        prof = ep.profile().describe()
                    except EpisodeError as e:
                        prof = f"BROKEN profile: {e}"
                    print(f"{f.name}\t{ep.state}\t{prof}")
    else:
        ep = Episode.load(cfg, args.slug)
        if cmd == "status":
            print(_describe(ep))
        elif cmd == "approve":
            ep.approve(args.gate, args.note, source=args.source)
            print(f"gate {args.gate} approved for {ep.folder.name}")
        elif cmd == "advance":
            ep.advance(args.to)
            print(f"{ep.folder.name}: {ep.state}")
        elif cmd == "reset-to":
            ep.reset_to(args.to)
            print(f"{ep.folder.name}: {ep.state}")
        elif cmd == "link":
            print(f"{ep.folder.name}: video_id {ep.link(args.url)} ({ep.state})")
        elif cmd == "voice":
            ep.set_voice(args.mode)
            print(f"{ep.folder.name}: voice {ep.voice}")
        elif cmd == "look":
            ep.set_look(args.name)
            print(f"{ep.folder.name}: look {ep.look}")
        elif cmd == "profile":
            prof = ep.set_profile(args.category, args.language, args.style)
            print(f"{ep.folder.name}: profile {prof.describe()}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m pipeline.episode", description=__doc__.split("\n")[0])
    ap.add_argument("--config", help="path to config.toml")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("new"); p.add_argument("slug"); p.add_argument("--pipeline", default="A")
    p.add_argument("--mode", choices=FORMAT_MODES, default="long_form",
                   help="standalone_short: a 15-180 s 9:16 episode with no long-form video (genvideo spec §7.2)")
    for q in (p, prof := sub.add_parser("profile")):
        q.add_argument("--category"); q.add_argument("--language"); q.add_argument("--style")
    prof.add_argument("slug")
    sub.add_parser("list")
    sub.add_parser("status").add_argument("slug")
    p = sub.add_parser("approve"); p.add_argument("slug"); p.add_argument("gate", type=int)
    p.add_argument("--note", default=""); p.add_argument("--source", choices=APPROVAL_SOURCES, default="cli")
    p = sub.add_parser("advance"); p.add_argument("slug"); p.add_argument("to")
    p = sub.add_parser("reset-to"); p.add_argument("slug"); p.add_argument("to")
    p = sub.add_parser("link"); p.add_argument("slug"); p.add_argument("url")
    p = sub.add_parser("voice"); p.add_argument("slug"); p.add_argument("mode")
    p = sub.add_parser("look"); p.add_argument("slug"); p.add_argument("name")
    args = ap.parse_args(argv)
    try:
        _run(args)
    except EpisodeError as e:
        print(e)
        sys.exit(2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
