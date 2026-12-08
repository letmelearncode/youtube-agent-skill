"""Calibration: an eval is trusted only once it scores the owner's rejected outputs below the
approved ones.

An episode's labelled set lives in <episode>/reports/evals/labelled/labels.json:

    {"items": [{"group": "scene", "label": "rejected", "path": "stills/s4-03.png",
                "note": "first take, called low quality at Gate 2"}, ...]}

group names what is compared (scene, shorts, captions); label is "rejected" or "approved";
path is relative to the labelled/ folder. Each group separates when the rejected stills' mean
visual score is below the approved stills' mean and the chance that a random approved still
outscores a random rejected one (AUC) is at least MIN_AUC.

The facts eval has no owner-rejected script to calibrate on (Gate 1 has never been refused), so
perturb_facts() makes one: it shifts every number of a copy of the script by a few percent and
checks the facts score falls. That is a synthetic check, and the report says so.

build_w50() made the labelled set of 2026-W50 from the copies an earlier session left in its
scratchpad; it is kept so the set can be rebuilt from labelled/src/.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

from PIL import Image

from pipeline.evals import facts, visuals

MIN_AUC = 0.75
LABELS = "labels.json"


def auc(rejected: list[float], approved: list[float]) -> float | None:
    if not rejected or not approved:
        return None
    wins = sum((a > r) + 0.5 * (a == r) for r in rejected for a in approved)
    return round(wins / (len(rejected) * len(approved)), 3)


def check(labelled: Path, measure=visuals.measure_file) -> dict:
    """Score every labelled still and say, per group, whether rejected scores below approved."""
    items = json.loads((labelled / LABELS).read_text())["items"]
    groups: dict = {}
    for it in items:
        m = measure(labelled / it["path"])
        g = groups.setdefault(it["group"], {"rejected": [], "approved": []})
        g[it["label"]].append({"path": it["path"], "score": m.score,
                               "components": m.components})
    out = {}
    for name, g in groups.items():
        r = [x["score"] for x in g["rejected"]]
        a = [x["score"] for x in g["approved"]]
        mr = round(sum(r) / len(r), 1) if r else None
        ma = round(sum(a) / len(a), 1) if a else None
        area = auc(r, a)
        out[name] = {
            "rejected_mean": mr, "approved_mean": ma, "auc": area,
            "n_rejected": len(r), "n_approved": len(a),
            "separates": bool(r and a and mr < ma and area >= MIN_AUC),
            "worst_rejected": max(g["rejected"], key=lambda x: x["score"]) if r else None,
            "worst_approved": min(g["approved"], key=lambda x: x["score"]) if a else None,
        }
    return out


_DIGITS = re.compile(r"\d{1,3}(?:,\d{2,3})+|\d+")


def _shift(text: str) -> str:
    def bump(m):
        raw = m.group(0)
        v = int(raw.replace(",", ""))
        nv = v + max(1, round(v * 0.07))
        return f"{nv:,}" if "," in raw else str(nv)
    return _DIGITS.sub(bump, text)


def perturb_facts(script: dict, page_text: dict) -> dict:
    """Facts score of the script as written and of a copy with every number shifted ~7%."""
    def pct(results):
        checked = [r for r in results if r.status != "unverified"]
        total = sum(len(r.numbers) for r in checked)
        miss = sum(len(r.missing) for r in checked)
        return round(100 * (total - miss) / total, 1) if total else None
    bad = copy.deepcopy(script)
    for take in bad.get("takes", []):
        for line in take.get("lines", []):
            for f in ("text", "typed"):
                if isinstance(line.get(f), str):
                    line[f] = _shift(line[f])
    original = pct(facts.check_lines(script, page_text))
    perturbed = pct(facts.check_lines(bad, page_text))
    return {"synthetic": True, "original": original, "perturbed": perturbed,
            "separates": original is not None and perturbed is not None and perturbed < original}


# ---------------------------------------------------------------- 2026-W50's labelled set
W50_NOTES = {
    "scene_rejected": "first take of the scene (contact sheets s3-s5, 04:45 IST 8 Dec), the one "
                      "the owner called low quality; rebuilt before Gate 2",
    "scene_approved": "the rebuilt take approved at Gate 2 (contact sheets q1-q3, 05:10 IST)",
    "shorts_rejected": "crop-mode Short: the landscape frame letterboxed over blurred bands",
    "shorts_approved": "portrait-layout Shorts approved at Gate 3 (frames of out/shorts/*.mp4)",
    "captions_rejected": "burned caption with the rupee sign drawn as a box (final.mp4 at 280 s, "
                         "before the font fix)",
    "captions_approved": "the same moment after the font fix (out/final.mp4 at 280 s)",
}


def _tiles(sheet: Path, tile=(640, 360), cols=2):
    """The stills of a contact sheet made by the earlier session's sheet.py (2 x 640x360,
    file name drawn in red at the top left, which is painted over)."""
    im = Image.open(sheet).convert("RGB")
    out = []
    for r in range(im.height // tile[1]):
        for c in range(cols):
            t = im.crop((c * tile[0], r * tile[1], (c + 1) * tile[0], (r + 1) * tile[1]))
            t.paste(t.crop((0, 24, 130, 48)), (0, 0))
            if max(t.convert("L").getextrema()) < 20:   # the empty cell after an odd count
                continue
            out.append(t)
    return out


def build_w50(labelled: Path) -> int:
    """Write labelled/stills/*.png and labels.json from labelled/src/. Returns the item count."""
    src, stills = labelled / "src", labelled / "stills"
    stills.mkdir(parents=True, exist_ok=True)
    items = []

    def add(group, label, img, name):
        img.save(stills / name)
        items.append({"group": group, "label": label, "path": f"stills/{name}",
                      "note": W50_NOTES[f"{group}_{label}"]})

    for label, sheets in (("rejected", ("s3", "s4", "s5")), ("approved", ("q1", "q2", "q3"))):
        for s in sheets:
            for k, t in enumerate(_tiles(src / f"{s}.jpg")):
                add("scene", label, t, f"scene-{s}-{k:02d}.png")
    for s in ("s1", "s2"):
        add("shorts", "rejected", Image.open(src / f"{s}.jpg").convert("RGB"), f"shorts-crop-{s}.png")
    for p in sorted(src.glob("short?_t*.png")):
        add("shorts", "approved", Image.open(p).convert("RGB"), f"shorts-portrait-{p.stem}.png")
    add("captions", "rejected", Image.open(src / "f280.jpg").convert("RGB"), "caption-box-t280.png")
    add("captions", "approved", Image.open(src / "final_t280.png").convert("RGB"),
        "caption-fixed-t280.png")
    (labelled / LABELS).write_text(json.dumps({"episode": "2026-W50-quick-commerce-kiranas",
                                               "items": items}, indent=2))
    return len(items)
