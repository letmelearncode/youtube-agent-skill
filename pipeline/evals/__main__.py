"""Quality evals for one episode: facts, visuals and audio, each scored 0-100.

    python -m pipeline.evals --episode <slug>
    python -m pipeline.evals --episode <slug> --only facts --offline
    python -m pipeline.evals --episode <slug> --stills film/out/probe   # probe stills before a render

Writes <episode>/reports/evals.json (every measurement) and reports/evals.txt (the summary it
also prints). These are scores, not gates: nothing here blocks a state change. A score is worth
trusting for an eval whose calibration says "separates" (see pipeline.evals.calibrate and the
labelled set in reports/evals/labelled/).

Visual stills come from, in order: --stills DIR (PNG/JPG, relative to the episode folder or
absolute); else one frame per narration line from out/final.mp4 plus three frames per Short;
else film/out/probe/*.png. Frames are saved under reports/evals/stills/.

Model rubric (optional): the run writes reports/evals/model_rubric.json, one prompt per still
for a model that can see images. Put that model's JSON replies in reports/evals/model_scores.json
as {"<still file name>": {reply}, ...} and the next run folds them into the visual section.

Exit 0 after writing the report, 2 on an episode or input error.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from pipeline.evals import audio, calibrate, facts, visuals

SECTIONS = ("facts", "visuals", "audio")
SHORT_SAMPLES = (0.1, 0.5, 0.9)
FRAME_SIZE = {"landscape": "960:540", "portrait": "540:960"}


# ---------------------------------------------------------------- stills
def _frame(video: Path, t: float, size: str, out: Path, run=subprocess.run) -> bool:
    out.parent.mkdir(parents=True, exist_ok=True)
    r = run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1",
             "-vf", f"scale={size}", str(out)], capture_output=True, text=True, timeout=300)
    return r.returncode == 0 and out.is_file()


def _duration(video: Path, run=subprocess.run) -> float | None:
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
             str(video)], capture_output=True, text=True, timeout=120)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return None


def collect_stills(folder: Path, stills_dir: str | None = None, run=subprocess.run) -> list[dict]:
    """[{path, kind, line, t}] of the stills to score (see module docstring)."""
    out_dir = folder / "reports" / "evals" / "stills"
    if stills_dir:
        d = Path(stills_dir)
        d = d if d.is_absolute() else folder / d
        return [{"path": p, "kind": "given", "line": None, "t": None}
                for p in sorted(d.iterdir()) if p.suffix.lower() in (".png", ".jpg", ".jpeg")]
    final = folder / "out" / "final.mp4"
    timing_path = folder / "film" / "audio" / "timing.json"
    stills: list[dict] = []
    if final.is_file() and timing_path.is_file():
        for seg in json.loads(timing_path.read_text()).get("segments", []):
            t = (seg["start"] + seg["end"]) / 2
            p = out_dir / f"line{seg['id']:03d}.png"
            if p.is_file() or _frame(final, t, FRAME_SIZE["landscape"], p, run):
                stills.append({"path": p, "kind": "film", "line": seg["id"], "t": round(t, 2),
                               "caption": seg.get("caption")})
        for short in sorted((folder / "out" / "shorts").glob("*.mp4")):
            dur = _duration(short, run)
            if not dur:
                continue
            for f in SHORT_SAMPLES:
                p = out_dir / f"{short.stem}-{int(f * 100):02d}.png"
                if p.is_file() or _frame(short, dur * f, FRAME_SIZE["portrait"], p, run):
                    stills.append({"path": p, "kind": "short", "line": None, "t": round(dur * f, 2)})
    if not stills and not final.is_file():          # a standalone Short: sample the Short itself
        for short in sorted((folder / "out" / "shorts").glob("short[0-9]*.mp4")):
            if short.stem.endswith("_raw"):
                continue
            dur = _duration(short, run)
            for f in SHORT_SAMPLES if dur else ():
                p = out_dir / f"{short.stem}-{int(f * 100):02d}.png"
                if p.is_file() or _frame(short, dur * f, FRAME_SIZE["portrait"], p, run):
                    stills.append({"path": p, "kind": "short", "line": None, "t": round(dur * f, 2)})
    if not stills:
        probe = folder / "film" / "out" / "probe"
        if probe.is_dir():
            stills = [{"path": p, "kind": "probe", "line": None, "t": None}
                      for p in sorted(probe.glob("*.png"))]
    return stills


def visual_section(folder: Path, stills: list[dict], measure=visuals.measure_file) -> dict:
    evals_dir = folder / "reports" / "evals"
    model_replies = {}
    replies_path = evals_dir / "model_scores.json"
    if replies_path.is_file():
        model_replies = json.loads(replies_path.read_text())
    rows, prompts = [], {}
    for s in stills:
        m = measure(s["path"])
        row = {"still": s["path"].name, "kind": s["kind"], "line": s["line"], "t": s["t"],
               **{k: v for k, v in m.to_dict().items() if k != "path"}}
        reply = model_replies.get(s["path"].name)
        if reply is not None:
            row["model_score"] = visuals.model_score(reply)
        rows.append(row)
        prompts[s["path"].name] = {"path": str(s["path"]),
                                   "prompt": visuals.VISUAL_RUBRIC.format(
                                       line=s.get("caption") or "(not known)")}
    if prompts:
        evals_dir.mkdir(parents=True, exist_ok=True)
        (evals_dir / "model_rubric.json").write_text(json.dumps(prompts, indent=2, ensure_ascii=False))

    def mean(xs):
        xs = [x for x in xs if x is not None]
        return round(sum(xs) / len(xs), 1) if xs else None
    by_kind = {k: mean(r["score"] for r in rows if r["kind"] == k)
               for k in sorted({r["kind"] for r in rows})}
    model = [r["model_score"] for r in rows if r.get("model_score") is not None]
    return {
        "score": mean(r["score"] for r in rows),
        "by_kind": by_kind,
        "model_score": mean(model) if model else None,
        "model_scored": len(model),
        "stills": len(rows),
        "lowest": sorted(rows, key=lambda r: r["score"])[:5],
        "glyph_boxes": [r["still"] for r in rows if r["glyph_boxes"]],
        "dead_bands": [r["still"] for r in rows if r["dead_band"] > 0.1],
        "rows": rows,
    }


# ---------------------------------------------------------------- summary
def summary(slug: str, report: dict) -> str:
    out = [f"Evals for {slug} ({report['at'][:16]} UTC)"]
    f = report.get("facts")
    if f:
        if "error" in f:
            out.append(f"facts    error: {f['error']}")
        else:
            out.append(f"facts    {f['score']}  {f['numbers_found']}/{f['numbers_checked']} numbers "
                       f"found on the cited page; {len(f['lines_unverified'])} lines unverified")
            for mm in f["mismatches"]:
                out.append(f"         line {mm['line']}: {', '.join(mm['missing'])} not on "
                           f"{', '.join(mm['sources'])}")
            blocked = [s for s, st in f["sources"].items()
                       if st not in ("cached", "fetched", "manual")]
            if blocked:
                out.append(f"         not read: {', '.join(blocked)} (save the page text as "
                           f"reports/evals/sources/<id>.txt)")
    v = report.get("visuals")
    if v:
        if "error" in v:
            out.append(f"visuals  error: {v['error']}")
        else:
            kinds = ", ".join(f"{k} {s}" for k, s in v["by_kind"].items())
            out.append(f"visuals  {v['score']}  over {v['stills']} stills ({kinds})"
                       + (f"; model {v['model_score']} on {v['model_scored']}" if v["model_scored"] else ""))
            for r in v["lowest"][:3]:
                out.append(f"         low: {r['still']} {r['score']} (empty {r['emptiness']:.0%}, "
                           f"detail {r['detail']:.0%}, text {r['text_px']} px, "
                           f"contrast {r['contrast']})")
            if v["glyph_boxes"]:
                out.append(f"         glyph boxes in: {', '.join(v['glyph_boxes'][:8])}")
            if v["dead_bands"]:
                out.append(f"         dead bands in: {', '.join(v['dead_bands'][:8])}")
    a = report.get("audio")
    if a:
        if "error" in a:
            out.append(f"audio    error: {a['error']}")
        else:
            loud = ", ".join(f"{k} {m['lufs']} LUFS / {m['true_peak']} dBTP"
                             for k, m in a["loudness"].items() if m)
            out.append(f"audio    {a['score']}  {loud}; {len(a['gap_problems'])} gap problems, "
                       f"{len(a['dropouts'])} dropouts in {a['gaps_checked']} gaps")
            for g in a["gap_problems"][:5]:
                out.append(f"         after line {g['after_line']}: {g['kind']} {g['seconds']} s")
            for d in a["dropouts"][:5]:
                out.append(f"         line {d['line']}: {d['seconds']} s of silence at {d['from']} s")
    c = report.get("calibration")
    if c:
        parts = [f"{g} {'separates' if r['separates'] else 'DOES NOT separate'} "
                 f"({r['rejected_mean']} vs {r['approved_mean']}, AUC {r['auc']})"
                 for g, r in c.get("visuals", {}).items()]
        if c.get("facts"):
            pf = c["facts"]
            parts.append(f"facts (synthetic) {pf['original']} -> {pf['perturbed']} with numbers shifted")
        out.append("calibration  " + "; ".join(parts))
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    from pipeline.config import load_config
    from pipeline.episode import Episode, EpisodeError

    ap = argparse.ArgumentParser(prog="python -m pipeline.evals", description=__doc__.split("\n")[0])
    ap.add_argument("--episode", required=True)
    ap.add_argument("--only", help="comma-separated sections: facts,visuals,audio")
    ap.add_argument("--offline", action="store_true", help="facts: use cached pages only")
    ap.add_argument("--stills", help="visuals: score the stills in this folder instead")
    ap.add_argument("--build-labels", action="store_true",
                    help="rebuild 2026-W50's labelled set from reports/evals/labelled/src")
    ap.add_argument("--config")
    args = ap.parse_args(argv)
    cfg = load_config(Path(args.config) if args.config else None)
    try:
        ep = Episode.load(cfg, args.episode)
    except EpisodeError as e:
        print(e)
        return 2
    folder = ep.folder.resolve()
    only = set(args.only.split(",")) if args.only else set(SECTIONS)
    if only - set(SECTIONS):
        print(f"unknown section(s): {', '.join(sorted(only - set(SECTIONS)))}")
        return 2
    labelled = folder / "reports" / "evals" / "labelled"
    if args.build_labels:
        print(f"labelled set: {calibrate.build_w50(labelled)} stills")

    report: dict = {"episode": folder.name, "at": datetime.now(timezone.utc).isoformat()}
    page_text = None
    if "facts" in only:
        try:
            report["facts"] = facts.run(folder, offline=args.offline)
        except (OSError, ValueError) as e:
            report["facts"] = {"error": str(e)}
    if "visuals" in only:
        try:
            report["visuals"] = visual_section(folder, collect_stills(folder, args.stills))
        except (OSError, ValueError) as e:
            report["visuals"] = {"error": str(e)}
    if "audio" in only:
        try:
            report["audio"] = audio.run(folder)
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            report["audio"] = {"error": str(e)}

    cal: dict = {}
    if "visuals" in only and (labelled / calibrate.LABELS).is_file():
        cal["visuals"] = calibrate.check(labelled)
    if "facts" in only and "error" not in report.get("facts", {"error": 1}):
        from pipeline.sources import parse_sources
        sources = parse_sources((folder / "sources.md").read_text())
        cache = folder / "reports" / "evals" / "sources"
        page_text = {sid: facts.fetch_text(src, cache, offline=True)[0]
                     for sid, src in sources.items()}
        cal["facts"] = calibrate.perturb_facts(json.loads((folder / "script.json").read_text()),
                                               page_text)
    if cal:
        report["calibration"] = cal

    reports = folder / "reports"
    reports.mkdir(exist_ok=True)
    (reports / "evals.json").write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str))
    text = summary(folder.name, report)
    (reports / "evals.txt").write_text(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
