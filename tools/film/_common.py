"""Shared start-up for the film tools: they run in the cinematic venv, next to the plugin's engine.

Each tool takes --project <ep>/film and --plugin <plugin>/scripts (pipeline.filmcheck passes both).
"""
import argparse
import importlib.util
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def parser(description: str) -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=description)
    ap.add_argument("--project", required=True, type=Path, help="the episode's film/ folder")
    ap.add_argument("--plugin", required=True, type=Path, help="the cinematic-film plugin's scripts/ folder")
    return ap


def setup(args) -> None:
    """Put the plugin's engine and this repo's pipeline package on the import path."""
    for p in (args.plugin, REPO_ROOT):
        if str(p) not in sys.path:
            sys.path.insert(0, str(p))


def load_scene(project: Path):
    """Import project/scene.py the way render.py does (which applies its engine patches)."""
    path = project / "scene.py"
    spec = importlib.util.spec_from_file_location("scene", path)
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(project))
    spec.loader.exec_module(mod)
    return mod
