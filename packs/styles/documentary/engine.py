"""The documentary style: the cinematic-film plugin behind the style interface (profiles spec §4.3).

Each method returns the commands that do its work as (step, argv) pairs and runs nothing. The
caller runs them under its own time limits (pipeline.overnight) or prints them (--dry-run). The
plugin stays read-only: every command is one of its scripts, or a tool in tools/film/ that imports
its engine.

`prepare` covers both halves of getting a film ready (the owner's decision of 2026-12-08: the
interface stays at seven methods and the sound cues fold into prepare):
- the assets: prep_assets.py (board textures and graded photos);
- the sound: render.py --cues, build_sfx.py, mix_soundtrack.py (with the score, when there is one).
`prepare(project, assets=False)` leaves out the assets step, for a caller that has already checked
them (the overnight pre-flight does).
"""
from pathlib import Path

from pipeline.film import film_cmd
from pipeline.filmcheck import tool_cmd

Step = tuple[str, list[str]]

# The plugin's documentary levels (references/sound.md): the score is felt, not followed, and ducks
# hard under the narrator, landing near -30 LUFS in a -15 LUFS mix. The mixer's own defaults leave
# it about 2.5 dB louder (measured on the first Tata film: -28.2 against -30.6 LUFS).
SCORE_LEVELS = ("--music-db", "-4", "--sfx-db", "-3", "--duck-ratio", "3", "--duck-threshold", "0.03",
                "--music-level", "0.07", "--music-eq-dip", "4")


class CinematicEngine:
    def __init__(self, cfg):
        self.cfg = cfg

    def _film(self, script: str, project: Path, *args: str) -> list[str]:
        return film_cmd(self.cfg, script, project, *args)

    def scaffold(self, project: Path, title: str) -> list[Step]:
        path = self.cfg.plugin_dir / "scripts" / "new_project.py"
        if not path.is_file():
            raise FileNotFoundError(f"cinematic-film script not found: {path}")
        return [("scaffold", [str(self.cfg.cinematic_python), str(path), str(project), "--title", title])]

    def prepare(self, project: Path, *, assets: bool = True) -> list[Step]:
        scores = sorted((Path(project) / "audio").glob("score.*"))
        music = ["--music", f"audio/{scores[0].name}", *SCORE_LEVELS] if scores else []
        steps: list[Step] = [("prep", self._film("prep_assets.py", project))] if assets else []
        return steps + [
            ("cues", self._film("render.py", project, "--cues")),
            ("sfx", self._film("build_sfx.py", project)),
            ("mix", self._film("mix_soundtrack.py", project, *music)),
        ]

    def probe(self, project: Path, times, size: str) -> list[Step]:
        joined = ",".join(f"{float(t):g}" for t in times)
        return [("probe", self._film("render.py", project, "--probe", joined, "--size", size))]

    def strip(self, project: Path, t0: float, t1: float, n: int, size: str) -> list[Step]:
        return [("strip", self._film("render.py", project, "--strip", f"{t0:g}:{t1:g}:{int(n)}",
                                     "--size", size))]

    def render(self, project: Path, out, size: str, t0: float | None = None, t1: float | None = None,
               audio=None) -> list[Step]:
        args = ["--size", size, "--out", str(out)]
        if t0 is not None:
            args += ["--t0", f"{t0:g}"]
        if t1 is not None:
            args += ["--t1", f"{t1:g}"]
        if audio is not None:
            args += ["--audio", str(audio)]
        return [("render", self._film("render.py", project, *args))]

    def captions(self, project: Path, out, srt_only: bool = False, *, video=None, audio=None) -> list[Step]:
        # burn_captions.py crashes on an absolute --out (it calls .parent on a str): pass it relative
        # to film/, as pipeline.overnight does.
        if srt_only:
            return [("captions", self._film("burn_captions.py", project, "--srt-only", "--out", str(out)))]
        if video is None or audio is None:
            raise ValueError("burning captions needs the video and the audio it was rendered with")
        return [("burn", self._film("burn_captions.py", project, "--video", str(video),
                                    "--audio", str(audio), "--out", str(out)))]

    def items_at(self, project: Path, t, size: str) -> list[Step]:
        """One moment, or an iterable of them; the tool prints one JSON line per moment."""
        times = [t] if isinstance(t, (int, float)) else list(t)
        joined = ",".join(f"{float(v):g}" for v in times)
        return [("items", tool_cmd(self.cfg, "items_at.py", project, "--t", joined, "--size", size))]
