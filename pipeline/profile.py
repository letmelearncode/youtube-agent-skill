"""Episode profiles: each episode picks a category, a language and a style, each from a pack.

A pack is a folder under packs/<kind>/<name>/ with a pack.toml. The episode records its choice in
<ep>/profile.toml when it is created; an episode without one (W50 and older) loads as the defaults.
This module is the only reader of pack files: code asks it for a Profile and never opens a pack
itself. A broken pack fails loudly with a ProfileError; it never falls back to a default.

    python -m pipeline.profile list                         # every pack, its status, or why it is broken
    python -m pipeline.profile show --episode <slug>        # the episode's profile
    python -m pipeline.profile measure-wpm --episode <slug> [--write]

measure-wpm reads film/audio/timing.json of a narrated episode and prints the spoken rate; with
--write it records it as words_per_minute in the episode's language pack. A rate is measured, never
guessed: until a pack has one, runtimes in that language show as unmeasured.

Errors print and exit 2. Add `--config PATH` to use another config.toml.
"""
import argparse
import importlib.util
import json
import re
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

from pipeline.config import REPO_ROOT

PACKS_DIR = REPO_ROOT / "packs"
KINDS = {"category": "categories", "language": "languages", "style": "styles"}
DEFAULTS = {"category": "business", "language": "en-IN", "style": "documentary"}
STATUSES = ("experimental", "stable")
PROFILE_FILE = "profile.toml"

# The keys each kind of pack must declare, with their types.
REQUIRED: dict[str, dict[str, type | tuple[type, ...]]] = {
    "category": {"youtube_category_id": str, "factual": bool, "default_shorts": int},
    "language": {"bcp47": str, "script": str, "tts_locale": str, "tts_style": str,
                 "caption_language": str, "caption_name": str, "youtube_default_language": str,
                 "words_per_minute": int, "scorers": list},
    "style": {"engine": str},
}
# The methods every style engine must provide (profiles spec §4.3); the interface is fixed.
ENGINE_METHODS = ("scaffold", "prepare", "probe", "strip", "render", "captions", "items_at")


class ProfileError(ValueError):
    pass


@dataclass(frozen=True)
class Pack:
    kind: str
    name: str
    folder: Path
    data: dict

    @property
    def status(self) -> str:
        return self.data["status"]

    @property
    def stable(self) -> bool:
        return self.status == "stable"

    def __getitem__(self, key: str):
        return self.data[key]

    def get(self, key: str, default=None):
        return self.data.get(key, default)

    def label(self) -> str:
        return f"{self.kind} {self.name}"


def _check_type(value, want) -> bool:
    if want is int:          # a bool is an int in Python; a pack's count must be a real number
        return isinstance(value, int) and not isinstance(value, bool)
    return isinstance(value, want)


def load_pack(kind: str, name: str, packs_dir: Path | None = None) -> Pack:
    """Read and validate packs/<kind>/<name>/pack.toml."""
    if kind not in KINDS:
        raise ProfileError(f"unknown pack kind {kind!r}; expected one of: {', '.join(KINDS)}")
    root = (packs_dir or PACKS_DIR) / KINDS[kind]
    folder = root / name
    path = folder / "pack.toml"
    if not path.is_file():
        known = sorted(p.parent.name for p in root.glob("*/pack.toml")) if root.is_dir() else []
        raise ProfileError(f"no {kind} pack {name!r} (no {path}); known: {', '.join(known) or 'none'}")
    try:
        data = tomllib.loads(path.read_text())
    except tomllib.TOMLDecodeError as e:
        raise ProfileError(f"{path} is not valid TOML: {e}") from None
    problems = []
    status = data.get("status")
    if status not in STATUSES:
        problems.append(f"status must be one of {STATUSES}, got {status!r}")
    if status == "stable" and not (isinstance(data.get("reference_episode"), str)
                                   and data["reference_episode"].strip()):
        problems.append("a stable pack needs reference_episode")
    for key, want in REQUIRED[kind].items():
        if key not in data:
            problems.append(f"missing {key}")
        elif not _check_type(data[key], want):
            problems.append(f"{key} must be {getattr(want, '__name__', want)}, got {data[key]!r}")
    if kind == "style" and isinstance(data.get("engine"), str):
        file, _, cls = data["engine"].partition(":")
        if not cls or not (folder / file).is_file():
            problems.append(f"engine must be '<file>.py:<Class>' with the file in the pack, "
                            f"got {data['engine']!r}")
    if kind == "language" and isinstance(data.get("scorers"), list) \
            and not all(isinstance(s, str) for s in data["scorers"]):
        problems.append("scorers must be a list of rule-set names")
    if problems:
        raise ProfileError(f"{path}: " + "; ".join(problems))
    return Pack(kind, name, folder, data)


def all_packs(packs_dir: Path | None = None) -> list[Pack | tuple[str, str, str]]:
    """Every pack folder: a Pack when valid, else (kind, name, problem).

    A folder with no pack.toml (for example data kept for a style that is not built yet) is
    reported as not a pack, so it can never be chosen by mistake."""
    out: list[Pack | tuple[str, str, str]] = []
    for kind, sub in KINDS.items():
        root = (packs_dir or PACKS_DIR) / sub
        if not root.is_dir():
            continue
        for folder in sorted(p for p in root.iterdir() if p.is_dir()):
            if not (folder / "pack.toml").is_file():
                out.append((kind, folder.name, "no pack.toml: not a pack yet"))
                continue
            try:
                out.append(load_pack(kind, folder.name, packs_dir))
            except ProfileError as e:
                out.append((kind, folder.name, str(e)))
    return out


@dataclass(frozen=True)
class Profile:
    category: Pack
    language: Pack
    style: Pack
    explicit: bool          # False when the episode has no profile.toml and uses the defaults

    def packs(self) -> tuple[Pack, Pack, Pack]:
        return (self.category, self.language, self.style)

    def non_stable(self) -> list[Pack]:
        return [p for p in self.packs() if not p.stable]

    def checks_off(self) -> list[str]:
        """Checks this profile turns off or cannot run, shown at every gate (spec §1 criterion 3)."""
        off = []
        if self.category["factual"] is False:
            off.append(f"sources check off: category {self.category.name} declares factual = false")
        if not self.language["scorers"]:
            off.append(f"hooks and titles unscored: no scoring rules for {self.language.name}")
        if self.language["words_per_minute"] == 0:
            off.append(f"runtime unmeasured: no words_per_minute for {self.language.name} yet")
        return off

    def never_domains(self) -> list[str]:
        """Domains whose pages never count as a source in this category (its sources.toml `never`)."""
        path = self.category.folder / "sources.toml"
        if not path.is_file():
            return []
        try:
            data = tomllib.loads(path.read_text())
        except tomllib.TOMLDecodeError as e:
            raise ProfileError(f"{path} is not valid TOML: {e}") from None
        never = data.get("never", [])
        if not isinstance(never, list) or not all(isinstance(d, str) and d for d in never):
            raise ProfileError(f"{path}: never must be a list of domains")
        return [d.lower().lstrip(".") for d in never]

    def engine(self, cfg):
        """An instance of the style's engine class, given the pipeline config."""
        file, _, cls = self.style["engine"].partition(":")
        path = self.style.folder / file
        spec = importlib.util.spec_from_file_location(f"ytp_style_{self.style.name}", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        engine_cls = getattr(mod, cls, None)
        if engine_cls is None:
            raise ProfileError(f"{path} has no class {cls}")
        missing = [m for m in ENGINE_METHODS if not callable(getattr(engine_cls, m, None))]
        if missing:
            raise ProfileError(f"{path}:{cls} is missing engine methods: {', '.join(missing)}")
        return engine_cls(cfg)

    def describe(self) -> str:
        names = f"{self.category.name} / {self.language.name} / {self.style.name}"
        flags = [f"{p.label()} is {p.status}" for p in self.non_stable()]
        if not self.explicit:
            flags.append("defaults (no profile.toml)")
        return names + (f"  [{'; '.join(flags)}]" if flags else "")


def read_choice(folder: Path) -> tuple[dict[str, str], bool]:
    """The episode's chosen pack names, and whether they came from a profile.toml."""
    path = folder / PROFILE_FILE
    if not path.is_file():
        return dict(DEFAULTS), False
    try:
        data = tomllib.loads(path.read_text())
    except tomllib.TOMLDecodeError as e:
        raise ProfileError(f"{path} is not valid TOML: {e}") from None
    unknown = set(data) - set(DEFAULTS)
    if unknown:
        raise ProfileError(f"{path}: unknown keys {', '.join(sorted(unknown))}; "
                           f"expected {', '.join(DEFAULTS)}")
    choice = dict(DEFAULTS)
    for key, value in data.items():
        if not isinstance(value, str) or not value:
            raise ProfileError(f"{path}: {key} must be a pack name, got {value!r}")
        choice[key] = value
    return choice, True


def resolve(choice: dict[str, str], explicit: bool = True, packs_dir: Path | None = None) -> Profile:
    return Profile(*(load_pack(kind, choice[kind], packs_dir) for kind in DEFAULTS), explicit=explicit)


def load(ep_or_folder, packs_dir: Path | None = None) -> Profile:
    """The Profile of an episode (an Episode or its folder)."""
    folder = Path(getattr(ep_or_folder, "folder", ep_or_folder))
    choice, explicit = read_choice(folder)
    return resolve(choice, explicit, packs_dir)


def write(folder: Path, category: str | None = None, language: str | None = None,
          style: str | None = None, packs_dir: Path | None = None) -> Profile:
    """Validate a choice and write profile.toml; refuse more than one pack that is not stable."""
    choice = {"category": category or DEFAULTS["category"],
              "language": language or DEFAULTS["language"],
              "style": style or DEFAULTS["style"]}
    profile = resolve(choice, True, packs_dir)
    shaky = profile.non_stable()
    if len(shaky) > 1:
        raise ProfileError("one new axis per episode: " + " and ".join(p.label() for p in shaky)
                           + " are not stable; use at most one, so a quality drop has one cause")
    text = "".join(f'{k} = "{v}"\n' for k, v in choice.items())
    (folder / PROFILE_FILE).write_text(text)
    return profile


# ---------------------------------------------------------------- speaking rate
def spoken_rate(timing: dict) -> float:
    """Words per minute over the voiced segments of a timing.json (words in vo / voiced time)."""
    words = 0
    seconds = 0.0
    for seg in timing.get("segments", []):
        vo = seg.get("vo") or seg.get("caption") or ""
        start, end = seg.get("start"), seg.get("end")
        if not isinstance(vo, str) or not vo.strip() or not isinstance(start, (int, float)) \
                or not isinstance(end, (int, float)) or end <= start:
            continue
        words += len(vo.split())
        seconds += end - start
    if words == 0 or seconds <= 0:
        raise ProfileError("timing.json has no voiced segments with start, end and vo")
    return words / seconds * 60.0


def record_wpm(pack: Pack, wpm: int) -> None:
    """Write words_per_minute into a language pack's pack.toml, keeping the rest of the file."""
    path = pack.folder / "pack.toml"
    text = path.read_text()
    new, n = re.subn(r"(?m)^words_per_minute\s*=\s*\d+[^\n]*$",
                     f"words_per_minute = {wpm}               # measured by pipeline.profile measure-wpm",
                     text)
    if n != 1:
        raise ProfileError(f"{path}: expected one words_per_minute line, found {n}")
    path.write_text(new)


# ---------------------------------------------------------------- CLI
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m pipeline.profile", description=__doc__.split("\n")[0])
    ap.add_argument("--config", help="path to config.toml")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    sub.add_parser("show").add_argument("--episode", required=True)
    p = sub.add_parser("measure-wpm")
    p.add_argument("--episode", required=True)
    p.add_argument("--write", action="store_true", help="record the rate in the language pack")
    args = ap.parse_args(argv)
    if args.cmd == "list":
        bad = False
        for item in all_packs():
            if isinstance(item, Pack):
                print(f"{item.status:<12} {item.kind:<8} {item.name}")
            else:
                kind, name, problem = item
                print(f"{'-':<12} {kind:<8} {name}: {problem}")
                bad = bad or not problem.startswith("no pack.toml")
        return 2 if bad else 0
    from pipeline.config import load_config
    from pipeline.episode import Episode, EpisodeError
    cfg = load_config(Path(args.config) if args.config else None)
    try:
        ep = Episode.load(cfg, args.episode)
        profile = load(ep)
        if args.cmd == "show":
            print(f"{ep.folder.name}: {profile.describe()}")
            for line in profile.checks_off():
                print(f"  {line}")
            return 0
        timing = ep.folder / "film" / "audio" / "timing.json"
        try:
            rate = spoken_rate(json.loads(timing.read_text()))
        except FileNotFoundError:
            raise ProfileError(f"{timing} not found: narrate the episode first") from None
        print(f"{ep.folder.name}: {rate:.0f} words per minute ({profile.language.name})")
        if args.write:
            record_wpm(profile.language, round(rate))
            print(f"recorded in {profile.language.folder / 'pack.toml'}")
    except (EpisodeError, ProfileError) as e:
        print(e)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
