# genvideo style

Short-form (9:16, up to 180 s) explainers whose pictures are generated clips, cut to the narration,
with code-drawn stat cards and captions on top. Read this before writing a genvideo script.

## One beat per narration line

Every line of `script.json` is one beat. Its window runs from the line's start to the next line's
start, so the picture changes with the voice. Each line sets:

- `shot_archetype`: `waterline_cross_section`, `grounded_site_realism`, `tabletop_analogy`,
  `failure_physics`, `scale_comparison`, `hud_stat_card` or `archival_recreation`.
- `provider_tier`: `hero` (best model), `i2v` (default, cheaper) or `hud` (drawn in code, free).
  At most `max_ai_clips` (12) beats per Short may be `hero` or `i2v`.
- `duration_hint_s`: 2-8 s. A clip is sped or slowed only within 0.85x-1.15x, then trimmed or held.
- `visual_prompt` (every AI beat): subject, action, setting, light, framing. Never a real person,
  never a likeness ("in the style of", "looks like"), never a camera rig, logo or watermark.
- `typed` (optional): the stat card text, e.g. "₹18,000 crore". It needs a source like any number.
- `sfx_cue` (optional): `{"cue": "impact_boom", "at": "word:collapsed", "gain_db": -3}`.

`archival_recreation` beats get a RECREATION tag on screen, always.

## Layout (fractions of the frame)

| Piece | Portrait (9:16) | Landscape |
| --- | --- | --- |
| stat card | 0.08-0.86 x, 0.20-0.31 y | 0.05-0.50 x, 0.08-0.22 y |
| captions | 0.08-0.86 x, 0.57-0.68 y | 0.10-0.90 x, 0.78-0.92 y |
| RECREATION tag | top-left, may sit in the top band | top-left |

Portrait keeps every card and caption out of the Shorts UI (top 14%, bottom 30%, right 12%):
`python -m pipeline.filmcheck safe` checks it.

## Sound

Gemini TTS narration with tight gaps (0.15 s in a scene, 0.40 s at a change), code-made SFX and a
tension bed ducked under the voice, mastered to -13 LUFS, -1 dBTP.

## Disclosure

Every genvideo upload sets the synthetic-media flag and carries the credits block written by
`provenance.py`. Clip origin unknown means it is disclosed as AI.

## Spend

Overnight and every dry run set `GENVIDEO_NO_SPEND=1`: no provider call happens there. Clips are
made in an attended step, after the owner approves the keyframes and the amount.
