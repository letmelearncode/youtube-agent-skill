"""The motion2d style behind the style interface (profiles spec §4.3, motion2d spec §5).

A thin adapter: each method returns commands that run `motion2d/cli.py` in the motion2d interpreter
(config key `motion2d_python`, by default the cinematic venv, which has skia), so the pipeline venv
never imports skia and every step runs under the overnight time limits. Nothing runs here.

`prepare` folds in the sound, as the documentary engine does (owner's decision, 2026-12-08):
  prep  motion2d prepare: the pack's fonts into film/fonts/, the build and its lints (build.json)
  cues  motion2d cues: film/sfx_cues.json in the plugin's format, from each item's declared cue
  sfx   the plugin's build_sfx.py, unchanged
  mix   the plugin's mix_soundtrack.py, unchanged (with the score, when there is one)
Captions are the plugin's burn_captions.py, unchanged: it reads film/fonts/, which prep filled. A
kit Short (build.json "kit": its Headline is the caption, spec §6.1) burns none: the video is copied
as it is, and the SRT is still written.
"""
import json
from pathlib import Path

from pipeline.config import REPO_ROOT
from pipeline.film import film_cmd

Step = tuple[str, list[str]]
CLI = REPO_ROOT / "motion2d" / "cli.py"
TEMPLATE = REPO_ROOT / "templates" / "motion2d"


class Motion2DEngine:
    def __init__(self, cfg):
        self.cfg = cfg

    @property
    def python(self) -> Path:
        return self.cfg.motion2d_python or self.cfg.cinematic_python

    def _cli(self, command: str, project: Path, *args: str) -> list[str]:
        return [str(self.python), str(CLI), command, "--project", str(project), *args]

    def scaffold(self, project: Path, title: str) -> list[Step]:
        # cp -R <template>/ <project>: the template's contents become film/. The title goes in the
        # scene by hand, as the documentary scaffold's --title only sets a heading.
        return [("scaffold", ["cp", "-R", f"{TEMPLATE}/", str(project)])]

    def prepare(self, project: Path, *, assets: bool = True) -> list[Step]:
        scores = sorted((Path(project) / "audio").glob("score.*"))
        music = ["--music", f"audio/{scores[0].name}"] if scores else []
        steps: list[Step] = [("prep", self._cli("prepare", project))] if assets else []
        return steps + [
            ("cues", self._cli("cues", project)),
            ("sfx", film_cmd(self.cfg, "build_sfx.py", project)),
            ("mix", film_cmd(self.cfg, "mix_soundtrack.py", project, *music)),
        ]

    def probe(self, project: Path, times, size: str) -> list[Step]:
        joined = ",".join(f"{float(t):g}" for t in times)
        return [("probe", self._cli("probe", project, "--times", joined, "--size", size))]

    def strip(self, project: Path, t0: float, t1: float, n: int, size: str) -> list[Step]:
        return [("strip", self._cli("strip", project, "--t0", f"{t0:g}", "--t1", f"{t1:g}",
                                    "--n", str(int(n)), "--size", size))]

    def render(self, project: Path, out, size: str, t0: float | None = None, t1: float | None = None,
               audio=None) -> list[Step]:
        args = ["--size", size, "--out", str(out)]
        if t0 is not None:
            args += ["--t0", f"{t0:g}"]
        if t1 is not None:
            args += ["--t1", f"{t1:g}"]
        if audio is not None:
            args += ["--audio", str(audio)]
        return [("render", self._cli("render", project, *args))]

    def captions(self, project: Path, out, srt_only: bool = False, *, video=None, audio=None) -> list[Step]:
        # burn_captions.py crashes on an absolute --out: pass it relative to film/.
        if srt_only:
            return [("captions", film_cmd(self.cfg, "burn_captions.py", project, "--srt-only", "--out", str(out)))]
        if video is None or audio is None:
            raise ValueError("burning captions needs the video and the audio it was rendered with")
        if self.is_kit(project):
            # burn_captions.py muxes the audio in; a copy must too. Paths are relative to film/.
            p = Path(project)
            return [("burn", ["ffmpeg", "-v", "error", "-y", "-i", str(p / video), "-i", str(p / audio),
                              "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-shortest",
                              str(p / out)])]
        return [("burn", film_cmd(self.cfg, "burn_captions.py", project, "--video", str(video),
                                  "--audio", str(audio), "--out", str(out)))]

    @staticmethod
    def is_kit(project: Path) -> bool:
        try:
            return bool(json.loads((Path(project) / "build.json").read_text()).get("kit"))
        except (OSError, ValueError):
            return False

    def items_at(self, project: Path, t, size: str) -> list[Step]:
        """One moment, or an iterable of them; motion2d prints one JSON line per moment."""
        times = [t] if isinstance(t, (int, float)) else list(t)
        joined = ",".join(f"{float(v):g}" for v in times)
        return [("items", self._cli("items", project, "--times", joined, "--size", size))]
