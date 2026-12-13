"""prepare (spec §5): copy the pack's fonts into the film's fonts/ folder by role, then build the film
once and run the build-time checks, writing build.json.

Roles written: display, label, body, mono (the scene's), plus cond and labelm, the roles the
plugin's captions read (cond = display, labelm = label), so captions draw with the scene's files
and `filmcheck fonts` / `glyphs` see exactly what the film uses. A role the scene binds itself
(film.fonts.bind) still wins over these files.

Before the build it fetches the Commons photos photos.json lists (motion2d.commons), into images/
with their licences, and writes their attribution into credits.md.
"""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

PACK = Path(__file__).resolve().parents[1] / "packs" / "styles" / "motion2d"
ROLE_FILES = {
    "display": "BricolageGrotesque-Bold.ttf",
    "label": "WorkSans-Bold.ttf",
    "body": "WorkSans-Regular.ttf",
    "mono": "IBMPlexMono-Regular.ttf",
    "cond": "BricolageGrotesque-Bold.ttf",     # captions: highlighter and redbar styles
    "labelm": "WorkSans-Bold.ttf",             # captions: clean style
}
LICENSES = {"BricolageGrotesque": "BricolageGrotesque-OFL.txt", "WorkSans": "WorkSans-OFL.txt",
            "IBMPlexMono": "IBMPlexMono-OFL.txt"}


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:16]


def copy_fonts(project: Path, log=print) -> dict:
    src_dir = PACK / "fonts"
    dst = Path(project) / "fonts"
    dst.mkdir(parents=True, exist_ok=True)
    roles = {}
    for role, name in ROLE_FILES.items():
        src = src_dir / name
        if not src.is_file():
            raise FileNotFoundError(f"pack font {src} missing")
        out = dst / f"{role}.ttf"
        for other in (dst / f"{role}.otf",):
            if other.exists():
                other.unlink()            # one file per role, so lookup is never ambiguous
        shutil.copyfile(src, out)
        family = name.split("-")[0]
        roles[role] = {"file": out.name, "source": name, "sha256_16": _sha(out), "license": LICENSES.get(family)}
    lic = dst / "licenses"
    lic.mkdir(exist_ok=True)
    for name in sorted(set(LICENSES.values())):
        shutil.copyfile(src_dir / name, lic / name)
    doc = {"pack": "motion2d", "roles": roles}
    (dst / "fonts.json").write_text(json.dumps(doc, indent=1) + "\n")
    log(f"fonts: {len(roles)} roles into {dst}")
    return doc


def fonts_match(project: Path) -> list[str]:
    """Differences between the film's role files and the pack's (for filmcheck fonts)."""
    out = []
    for role, name in ROLE_FILES.items():
        f = Path(project) / "fonts" / f"{role}.ttf"
        if not f.is_file():
            out.append(f"{f} missing (run prepare)")
        elif _sha(f) != _sha(PACK / "fonts" / name):
            out.append(f"{f} differs from the pack's {name}")
    return out


def prepare(project: Path, size=(1920, 1080), scene: str = "scene.py", log=print) -> dict:
    """Copy fonts, fetch Commons photos, build the film, run lint and the glyph check over every
    runtime string."""
    from motion2d.commons import fetch
    from motion2d.core.loader import build
    from motion2d.lib.kit import is_kit
    project = Path(project).resolve()
    fonts = copy_fonts(project, log)
    photos = fetch(project, log=log)
    film = build(project, size, scene)
    problems = list(film.lint())
    texts = film.texts(*size)
    for row in texts:
        miss = film.fonts.missing(row["role"], row["text"])
        if miss:
            problems.append(f"{row['role']} text {row['text']!r} at {row['t']}s: no glyph for {''.join(miss)!r}")
    figs = film.figures()
    unsourced = [f for f in figs if not f.get("source")]
    for f in unsourced:
        problems.append(f"number {f['text']!r} ({f['id'] or f['kind']} at {f['t']}s) has no source")
    report = {"size": list(size), "duration": film.duration, "fps": film.fps, "layout": film.layout,
              "worlds": [w.name for w in film.worlds], "transitions": len(film.transitions),
              "texts": len(texts), "figures": len(figs), "fonts": fonts["roles"], "photos": len(photos),
              "kit": is_kit(film), "problems": problems}
    (project / "build.json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n")
    for p in problems:
        log(f"FAIL {p}")
    log(f"build: {len(film.worlds)} worlds, {len(texts)} strings, {len(figs)} figures, "
        f"{len(problems)} problem(s) -> {project / 'build.json'}")
    return report
