"""Load a project's scene.py and build its film at a render size."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from motion2d.core.timing import Doc


class SceneError(RuntimeError):
    pass


def load_scene(project: Path, scene: str = "scene.py"):
    path = Path(project) / scene
    if not path.is_file():
        raise SceneError(f"{path} not found (scaffold makes one)")
    name = f"motion2d_scene_{abs(hash(str(path.resolve())))}"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    if str(path.parent) not in sys.path:
        sys.path.insert(0, str(path.parent))
    spec.loader.exec_module(mod)
    if not hasattr(mod, "build_film"):
        raise SceneError(f"{path} has no build_film(doc)")
    return mod


def build(project, size=(1920, 1080), scene: str = "scene.py"):
    """Build the film for a render of `size` (w, h); portrait when h > w."""
    project = Path(project).resolve()
    doc = Doc(project, size)
    film = load_scene(project, scene).build_film(doc)
    from motion2d.core.film import Film
    if not isinstance(film, Film):
        raise SceneError(f"build_film returned {type(film).__name__}, not a Film")
    return film.finish()
