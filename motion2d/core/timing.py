"""Doc: a film project (film/) and its narration timing, passed to scene.build_film(doc).

Timing comes from film/audio/timing.json, the same file the documentary engine reads
({"total_duration", "segments": [{"id", "vo", "start", "end", ...}]}), with the same meaning:
doc.L(n) is line n's start, doc.E(n) its end, doc.W(n, word) when the word is spoken, by its share
of the line's letters. A new voice re-times the film without touching scene.py.

doc.layout is "portrait" when the render is taller than wide, else "landscape"; doc.size is the
render size (w, h). Both are set by whoever builds the film (the CLI), never sniffed from argv.
"""
from __future__ import annotations

import json
import re
from pathlib import Path


class TimingError(ValueError):
    pass


def layout_of(size: tuple[int, int]) -> str:
    w, h = size
    return "portrait" if h > w else "landscape"


class Doc:
    def __init__(self, project, size: tuple[int, int] = (1920, 1080), timing: dict | None = None):
        self.dir = Path(project).resolve()
        self.size = (int(size[0]), int(size[1]))
        self.layout = layout_of(self.size)
        if timing is None:
            path = self.dir / "audio" / "timing.json"
            if not path.is_file():
                raise TimingError(f"{path} not found: build the narration (or a scratch track) first")
            timing = json.loads(path.read_text())
        self.timing = timing
        try:
            self.seg = {int(s["id"]): s for s in timing["segments"]}
            self.duration = float(timing["total_duration"])
        except (KeyError, TypeError, ValueError) as e:
            raise TimingError(f"timing.json is missing a field: {e!r}") from None

    @property
    def portrait(self) -> bool:
        return self.layout == "portrait"

    def _line(self, i: int) -> dict:
        try:
            return self.seg[int(i)]
        except KeyError:
            raise TimingError(f"no narration line {i} (lines are {min(self.seg)}-{max(self.seg)})") from None

    def L(self, i: int) -> float:
        """Start of narration line i (seconds)."""
        return float(self._line(i)["start"])

    def E(self, i: int) -> float:
        """End of narration line i."""
        return float(self._line(i)["end"])

    def W(self, i: int, word: str, nth: int = 0) -> float:
        """When `word` is spoken in line i (search the SPOKEN text: "1929" is "nineteen twenty-nine")."""
        vo = self._line(i)["vo"]
        low = vo.lower()
        idx, start = -1, 0
        for _ in range(nth + 1):
            idx = low.find(word.lower(), start)
            if idx < 0:
                break
            start = idx + 1
        if idx < 0:
            raise TimingError(f"{word!r} (occurrence {nth}) is not in the spoken text of line {i}: {vo!r}")
        letters = len(re.sub(r"[^a-z]", "", low))
        before = len(re.sub(r"[^a-z]", "", low[:idx]))
        return self.L(i) + (self.E(i) - self.L(i)) * before / max(1, letters) + 0.04

    def lines(self) -> list[int]:
        return sorted(self.seg)

    def speaking(self, t: float) -> bool:
        """True while some narration line is being spoken at t."""
        return any(float(s["start"]) <= t <= float(s["end"]) for s in self.seg.values())
