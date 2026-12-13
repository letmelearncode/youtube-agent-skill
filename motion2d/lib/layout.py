"""Layout helpers that stack by layout (spec §6 item 1, `stack`): one scene serves the film and the
Shorts.

    row = w.add(Row(960, 540, cell=(420, 520), gap=60, layout=doc.layout))
    for name in ("Jio", "Airtel", "Vi"):
        row.add(Badge(...))                 # children are placed at the cell centres, (0, 0) local

- Row: side by side in landscape; one centred column, top to bottom, in portrait (reading order).
- Column: top to bottom in both layouts.
- Grid(cols): `cols` across in landscape; `portrait_cols` across in portrait (default 1).

Children are re-placed on every add, so the group stays centred on (x, y). A child's own x, y are
overwritten: put an offset on a group inside the cell if you need one. Charts switch orientation
by their own argument: BarChart(..., horizontal=doc.portrait).
"""
from __future__ import annotations

from motion2d.core.node import Group, Node


class _Stack(Group):
    kind = "stack"

    def __init__(self, x, y, *, cell, gap: float = 40.0, layout: str = "landscape", **kw):
        super().__init__(x, y, **kw)
        if layout not in ("landscape", "portrait"):
            raise ValueError(f"layout is landscape or portrait, got {layout!r}")
        self.cell = (float(cell[0]), float(cell[1]))
        self.gap, self.layout = float(gap), layout

    def cols(self) -> int:
        raise NotImplementedError

    def add(self, child: Node) -> Node:
        super().add(child)
        self._place()
        return child

    def _place(self) -> None:
        n = len(self.children)
        cols = max(1, min(self.cols(), n))
        rows = (n + cols - 1) // cols
        cw, ch = self.cell
        width = cols * cw + (cols - 1) * self.gap
        height = rows * ch + (rows - 1) * self.gap
        for i, c in enumerate(self.children):
            r, k = divmod(i, cols)
            in_row = min(cols, n - r * cols)           # a short last row is centred too
            row_w = in_row * cw + (in_row - 1) * self.gap
            c.x = -row_w / 2 + cw / 2 + k * (cw + self.gap)
            c.y = -height / 2 + ch / 2 + r * (ch + self.gap)
        self.size = (width, height)


class Row(_Stack):
    def cols(self) -> int:
        return 1 if self.layout == "portrait" else len(self.children)


class Column(_Stack):
    def cols(self) -> int:
        return 1


class Grid(_Stack):
    def __init__(self, x, y, *, cols: int, portrait_cols: int = 1, **kw):
        if cols < 1 or portrait_cols < 1:
            raise ValueError("a grid needs at least one column")
        self._cols, self._pcols = int(cols), int(portrait_cols)
        super().__init__(x, y, **kw)

    def cols(self) -> int:
        return self._pcols if self.layout == "portrait" else self._cols
