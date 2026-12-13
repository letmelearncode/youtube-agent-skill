"""The genvideo style behind the style interface (profiles spec §4.3, genvideo spec §4).

A thin adapter: each method returns commands that run `pipeline/genvideo/cli.py` in the
pipeline venv (Pillow and ffmpeg; no skia). Nothing runs here.

`prepare` (phase 2) checks the script, checks that every AI beat already has its clip, builds the
SFX cues and the -13 LUFS mix, and rewrites provenance and credits. It never calls a provider:
clips are made in an attended step (phase 3), and overnight sets GENVIDEO_NO_SPEND=1 regardless.
"""
import sys
from pathlib import Path

Step = tuple[str, list[str]]
REPO_ROOT = Path(__file__).resolve().parents[3]
TEMPLATE = REPO_ROOT / "templates" / "genvideo"
CLI = REPO_ROOT / "pipeline" / "genvideo" / "cli.py"


class GenVideoEngine:
    def __init__(self, cfg):
        self.cfg = cfg

    def _cli(self, command: str, project: Path, *args: str) -> list[str]:
        return [sys.executable, str(CLI), command, "--project", str(project), *args]

    def scaffold(self, project: Path, title: str) -> list[Step]:
        p = str(project)
        return [("scaffold", ["mkdir", "-p", f"{p}/assets/keyframes", f"{p}/assets/clips", f"{p}/audio/lines",
                              f"{p}/out/probe"]),
                ("template", ["cp", "-R", f"{TEMPLATE}/", p])]

    def prepare(self, project: Path, *, assets: bool = True) -> list[Step]:
        cap = getattr(self.cfg, "genvideo_cost_cap_usd", 15.0)
        steps: list[Step] = [("validate", self._cli("validate", project, "--cap-usd", f"{cap:g}"))]
        if assets:
            steps += [("fonts", self._cli("fonts", project)), ("clips", self._cli("clips", project))]
        return steps + [("mix", self._cli("mix", project)), ("provenance", self._cli("provenance", project))]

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
        if srt_only:
            return [("captions", self._cli("captions", project, "--srt-only", "--out", str(out)))]
        if video is None or audio is None:
            raise ValueError("burning captions needs the video and the audio it was rendered with")
        return [("burn", self._cli("captions", project, "--video", str(video), "--audio", str(audio),
                                   "--out", str(out)))]

    def items_at(self, project: Path, t, size: str) -> list[Step]:
        times = [t] if isinstance(t, (int, float)) else list(t)
        joined = ",".join(f"{float(v):g}" for v in times)
        return [("items", self._cli("items", project, "--times", joined, "--size", size))]
