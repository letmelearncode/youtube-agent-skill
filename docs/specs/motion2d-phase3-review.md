# motion2d phase 3: review of the hand-back (commits ec89a10..7727899)

Verdict: **not accepted yet: fix the five items under "Must fix", then hand back again.** The
engineering is sound and the claims reproduce; the faults are in how some poses look.

## What reproduced

- `pytest -q`: 378 passed.
- On a fresh copy of `templates/motion2d_cast`: `prepare` 0 problems, `selfcheck` ok at 960x540,
  `lint` clean, `bench` at 2560x1440 mean 11.15 ms, p95 14.5 ms (budget 15 ms mean).
- No changes to `motion2d/core` or `motion2d/lib`. No `random`, time or gradient use; no literal
  colours in `motion2d/chars`.
- Independent check of feet (sole world position every 1/60 s, not the gait's own `planted` flag):
  planted feet hold exactly (0.0 drift) through walks and runs.
- Independent check of pointing: aim error 0.3-2.1 degrees; within reach the fingertip lands on the
  target, beyond reach the arm aims straight at it.

## Must fix

1. **Handshake hands do not meet.** At t=60 the two hands stop about 20 units apart, and Arthur's
   arm crosses his whole torso to get there. Solve both arms to one shared grip point between the
   two characters and draw the clasp. Add a test: the two hand points are within 6 units of each
   other at scale 1.
2. **Headwear is not seated on the head.** Lin's cap and Jamshedji's topi float above the hair with
   a visible gap (t=18, t=60), and in `slump` (t=28) the topi leaves the head entirely. Attach
   headwear in the head bone's frame, at the crown from the hair style's top. Add a test that the
   headwear's lower edge touches the head outline in every pose.
3. **A raised near arm crosses the face.** In `cheer` and `wave` (Arthur and Zoya at t=28, Ananya at
   t=18) the forearm covers half the face. Keep a raised arm's path outside the face outline (adjust
   the pose angles), or draw the near arm behind the head while the hand is above the shoulder.
   `facepalm` and `think` are the only poses where the hand belongs on the face.
4. **The sari splits into trouser legs.** In walk and run (Ananya, t=28) each leg is wrapped in
   sari cloth separately, which reads as orange trousers. Draw the sari as one drape over both legs
   (the hem widens with the stride; feet show below it), like a long skirt.
5. **A foot skids when a run or walk ends.** In the last 0.18 s blend-out a planted foot moves about
   8 units in one frame (`kenji` run, t=2.45 of a run from 0.5 to 2.5). Keep the planted foot
   locked through the blend-out, then settle into the pose.

## Should fix

- The poses world's badge names one pose ("CHEER") while each character shows a different pose.
  Label each character's pose under them, or show one pose at a time across all eight.
- Six of eight characters wear glasses. Use glasses on two or three, so they work as a cue.
- The `jamshedji` / `jamsetji` preset is named after a real person. Library presets should be
  generic; an episode names its own cast (spec §4.4: `cast.person("jamsetji", ...)` in the scene).
- Tests should measure from the drawn result, not reuse the code under test: the walk and point
  tests rebuild positions from `walk_gait` and `fk_at` themselves. Keep them, and add the two tests
  above that compare points the renderer actually uses.

## For the owner (taste, not faults)

- Heads are about 1/7 of body height, so at 1080p with eight on screen faces are small and
  expressions are hard to read. Business Casual-style characters run nearer 1/5. A larger head
  (a `head_scale` on `CharacterSpec`, default 1.25) would read better, especially in Shorts.
- Not caricature: features, eyes and proportions are the same across Indian, East Asian, Western
  and African characters; difference comes from skin, hair, clothes and headwear only.

## Housekeeping

- `docs/specs/2026-12-08-generative-ai-video-spec.md` is untracked in this worktree. It is not
  phase 3 work: keep it out of `feat/motion2d-chars` and commit it on its own branch.

## Re-review of `ddd369d` (2026-12-08, 15:36 hand-back)

Verdict: **the five must-fix items are resolved; accepted by the reviewer**. The owner's look at the
cast sheet is still to come.

- `pytest -q`: 379 passed. On a fresh copy of the template, `prepare`, `selfcheck` and `lint` are
  clean. Bench per the hand-back: mean 8.95 ms at 2560x1440.
- Stills at t=18, 28 and 60 (1920x1080):
  - The handshake hands meet in a drawn clasp.
  - The topi, cap and top hat sit on the head, including the topi in slump.
  - `cheer` and `wave` arms clear the face.
  - The sari is one drape in walk and slump.
- The foot lock at the blend-out is covered by the new 60 fps test (`kenji` run, 2.32–2.68 s). I
  did not repeat an independent per-frame measure this time.

Still open (should fix, not blocking):
- The poses world's badge names one pose while the characters show different poses.
- Five of eight characters wear glasses.
- The `jamshedji` preset is still a real person's name; library presets should be generic.
