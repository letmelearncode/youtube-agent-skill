# motion2d phase 3: characters — hand-back report

Status: **Ready for reviewer re-inspection (all 5 Must-fix items from `docs/specs/motion2d-phase3-review.md` resolved; unapproved).**
Branch: `feat/motion2d-chars` (cut from `feat/motion2d-library` / brief `7ddf2ec`).

## 1. What was built

### `motion2d/chars/`
- `motion2d/chars/__init__.py` — package exports with lazy Skia imports so pure modules (`rig`, `ik`, `poses`, `cast`) import without Skia in the pipeline venv.
- `motion2d/chars/rig.py` — 15-bone primary articulated skeleton (`hips` → `spine` → `chest` → `neck` → `head`; `shoulder` → `upper_arm` → `forearm` → `hand` ×2; `hip` → `thigh` → `shin` → `foot` ×2), `PERSON_HEIGHT = 1000.0` scale, five `build` presets (`slim`, `average`, `broad`, `tall`, `compact`), and Skia-matched forward kinematics (`step`, `solve_fk`).
- `motion2d/chars/parts.py` — procedural `skia.Path` rendering for torsos, tapered capsule limbs (far limbs shaded behind torso in `_dark` role, plus 2.5D single-tone cel shadows on far torso contours, jaw/temple crescents, sleeve cuffs, trouser edges, and shoe soles — zero gradients), hands, flat shoes, all 8 outfits (`suit`, `sherwani`, `kurta`, `sari`, `salwar`, `overalls`, `uniform`, `hoodie`) with seated hem clamping, 10 hairstyles (`side_part`, `short_crop`, `wavy`, `bun`, `ponytail`, `bob`, `braid`, `curly`, `pompadour`, `bald`), facial hair (`none`, `moustache`, `beard`, `goatee`, `stubble`), glasses (`none`, `round`, `square`, `half`), 4 headwear styles (`top_hat`, `cap`, `turban`, `topi`), single ground shadow, held-prop rendering, and tight conservative `character_bounds`. All colors resolve strictly through `ctx.theme`.
- `motion2d/chars/face.py` — 3/4 facial features with eyes (open, deterministic blink, clamped `look_at`), 4 brow shapes (`neutral`, `raised`, `angry`, `worried`), 5 mouth modes (`neutral`, `smile`, `open`, `frown`, `talk_flap`), optional blush/sweat, and 9 named presets in `EXPRESSIONS`.
- `motion2d/chars/cast.py` — validated `CharacterSpec` dataclass and 10 diverse `PRESETS` (`jamshedji` / alias `jamsetji`, `ananya`, `rajesh`, `meera`, `kenji`, `lin`, `claire`, `arthur`, `harpreet`, `zoya`) plus `Cast.person(...)`.
- `motion2d/chars/ik.py` — analytic two-bone planar IK (`solve_two_bone_ik`, `aim_arm_pose`, `solve_leg_pose`) with graceful reach clamping.
- `motion2d/chars/poses.py` — all 15 named poses (`idle`, `stand_proud`, `point`, `wave`, `cheer`, `shrug`, `think`, `facepalm`, `sit`, `type`, `hold`, `count_money`, `slump`, `run`, `handshake`), smooth eased `blend_pose`, distance-locked leg-IK `walk_gait` (planted foot stays fixed in world X while pelvis moves), seeded splitmix64 `blink_open`, and build-time `compile_actions` overlap validator.
- `motion2d/chars/acting.py` — `Character(Node)` supporting `walk_to`, `run_to`, `pose`, `point_at`, `look_at`, `hold`, `expression`, `say`, and `shake_hands`, layered with seeded breathing and blinking, pure-function-of-`t` evaluation, and scale-aware IK/gaze/locomotion bounds.

### `templates/motion2d_cast/`
- `templates/motion2d_cast/scene.py` and `templates/motion2d_cast/audio/timing.json` — 68s cast-sheet film across 4 worlds (`lineup`, `poses`, `expressions`, `acting`) showcasing 8 characters (`Jamshedji`, `Ananya`, `Harpreet`, `Meera`, `Kenji`, `Lin`, `Arthur`, `Zoya`) covering all 8 outfits, all 4 headwear types, all 5 skin tones, all 15 poses, all 9 expressions, distance-locked walking, IK pointing at `"GOAL"`, holding an icon bag, talking (`say`), eye contact (`look_at`), and a two-character handshake.

### Tests
- `tests/motion2d/test_chars_pure.py` — 7 pure-Python unit tests (no Skia): 1000-unit rig height and floor contact, 2-bone IK reach and clamping, all 15 poses and blending, planted-foot slip `<= 2.0` units during walking, action overlap `ValueError` validation, deterministic blinking, and cast presets.
- `tests/motion2d/test_chars.py` — 3 CLI + Skia integration tests: `prepare` + `selfcheck` + `lint` + `texts --check` + `cues` on `templates/motion2d_cast`, all 15 poses × 8 cast members `bounds_problems` check, non-sliding scaled walk, IK point within 5%, deterministic blink, and overlap rejection.

## 2. Commits on `feat/motion2d-chars`

- `ec89a10` `feat(motion2d): phase 3 character rig, outfits, poses, IK, acting, and cast sheet`
- `93ed2e5` `docs(motion2d): add phase 3 hand-back report`
- `acd0e54` `fix(motion2d): refine wrapped turban and full beard, rename Jamshedji`
- `7727899` `feat(motion2d): add flat-tone 2.5D cel-shading depth across characters`
- `HEAD` `fix(motion2d): resolve phase 3 review must-fix pose, headwear, sari, and gait items`

### Review Must-Fix Resolutions (`motion2d-phase3-review.md`)
1. **Handshake grip & arm placement (`acting.py`, `parts.py`, `templates/motion2d_cast/scene.py`):** Solved both partners symmetrically to one shared world grip point (`_resolve_handshake_grip` at natural waist/elbow height `leg_height + spine_len * 0.45`), extended `side="l"` for left-facing partners so Arthur's handshake arm never crosses his torso (with off-arm resting cleanly), drew a two-tone interlocked hand clasp at the grip point, and spaced `act-jamshedji`/`act-arthur` at `(1535, 1665)` within comfortable arm reach. Added `test_handshake_hands_meet_within_six_units_and_headwear_and_run_settle` verifying the two hand grip points meet within `<= 6.0` units at `scale=1.0`.
2. **Headwear seating (`parts.py`):** Lowered and seated `cap`, `topi`, and `top_hat` inside the head bone's frame so their lower rims touch/overlap the head outline (and raised `bob` back hair to `-h * 0.94` + added a subtle `paper_d` rim on `topi` for `slump`). Exported `headwear_rim_points()` and added geometry + rendered-pixel seam checks across all 15 poses in `tests/motion2d/test_chars.py`.
3. **Raised near arm clearing the face (`poses.py`, `parts.py`):** Adjusted `wave` (`upper_arm_r=-98`, `forearm_r=-68`) and `cheer` (open V-arms: `upper_arm_l=-140`, `upper_arm_r=140`) outside the face contour, and drew the near arm behind the head whenever `hand_r` rises above `shoulder_r` (except `think` and `facepalm`). Added face-clearance assertion for `wave` and `cheer`.
4. **Single-drape sari (`parts.py`):** Removed orange trouser tubes when `clothes == "sari"` (showing slim lower ankles + shoes underneath) and added `_draw_sari_drape`, which wraps one continuous skirt drape with pleat shadow and accent hem border dynamically across both knees and ankles as the character strides or sits.
5. **Non-sliding walk/run blend-out (`poses.py`, `acting.py`):** Kept the planted foot locked via leg IK throughout `walk_gait` blends and during the final `0.18 s` `fade_out` (`plant_wx` frozen in world X), easing only the swing foot and upper body toward `idle`, followed by a `0.18 s` post-arrival settle where the landed foot stays locked while the trailing foot steps into `idle`. Added a 60 fps regression check covering `kenji` `run_to` `[2.32, 2.68]` (including `t=2.45`).

## 3. Verification output

### Full pytest suite (`~/.venvs/yt-pipeline/bin/python -m pytest -q`)
```
379 passed, 1 deselected in 55.65s
```

### Engine checks & bench (`~/claude-folder/.venv-cinematic/bin/python -m motion2d.cli ...`)
```
prepare:   fonts: 6 roles into .../templates/motion2d_cast/fonts
           build: 4 worlds, 29 strings, 0 figures, 0 problem(s) -> .../templates/motion2d_cast/build.json
selfcheck: ok   bounds hold and frames are order-independent at 640x360
lint:      ok   no lint warnings
texts:     exit 0 (29 strings, all glyphs present)
bench:     {"size": [2560, 1440], "frames": 204, "mean_ms": 8.95, "p95_ms": 10.93, "worst_ms": 23.55, "worst_t": 12.67}
```

## 4. Contact sheet

- Saved at `docs/specs/motion2d-spike/cast_sheet.jpg` (`1920x720`, 3×2 grid from probes at `t = 3, 18, 28, 38, 50, 60` s, 1280×720 source stills).

## 5. Changes outside `motion2d/chars/` and `templates/motion2d_cast/`

- **Zero changes** were made to `motion2d/core/` or `motion2d/lib/`.
- Only brief-specified files were added outside those two directories:
  - `tests/motion2d/test_chars_pure.py` and `tests/motion2d/test_chars.py` (required test suite)
  - `docs/specs/motion2d-spike/cast_sheet.jpg` (required contact sheet)
  - `docs/specs/motion2d-phase3-handback.md` (this report)

## 6. Not finished / notes for reviewer

- Full MP4 `render` of `templates/motion2d_cast` was not run (brief asks for `prepare`, `selfcheck`, `lint`, `probe`, `bench`, contact sheet, and `pytest`; generated `templates/motion2d_cast/{fonts,build.json,out}` artifacts are left untracked in the worktree alongside the template's unbuilt state, matching `templates/motion2d_explainer`).
- No approval flags set; awaiting reviewer audit and owner visual sign-off on `docs/specs/motion2d-spike/cast_sheet.jpg`.
