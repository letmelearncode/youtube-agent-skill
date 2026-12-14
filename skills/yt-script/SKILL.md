---
name: yt-script
description: >-
  Write a YouTube video script from a raw idea - hook options off 21
  formulas, scored, then the full spoken script with the retention beats
  marked. Use whenever the user wants a video script, a hook, an opening
  line, "what should I say", "write my next video", or is about to record
  and does not have the first fifteen seconds yet.
---

# yt-script

One idea into a script somebody finishes.

Two tools live in this folder and both actually run. Use them. Do not eyeball the hook.

```bash
python3 hookscore.py hooks.txt              # rank your hook options
python3 hookscore.py --hook "one line"      # score a single one
```

## Before you write

1. Read `~/.claude/youtube/voice.md` if it exists. That is the user's voice profile: how they talk
   on camera, the words they never use, who they are talking to, what they will not claim. If it
   does not exist, ask for **three of their own videos**, read or transcribe them, infer the voice,
   and write the file. A script in the wrong voice is worse than no script, because they have to
   read it out loud.
2. Never invent a number, a result or a source. If a figure would strengthen it and you do not have
   one, ask for it or write the line without it.

## The shape

**The first 15 seconds is the whole job.** It does three things or the video leaks: confirm the
click the title promised, open a question the viewer cannot close, and prove the payoff exists.

**Open on the conflict. Hold the history until after 0:30.** The channel's first film opened on its
fact, then switched to the 1868 backstory at 0:20: 91% were watching at 0:00, 45% at 0:10 and 18%
at 1:00. The second film kept 73% at 0:10, but over half its views were a paid promotion, and the
first film's views came mostly from the subscriber feed, so treat the numbers as a hint, not proof.
The target is at least 65% still watching at 0:10. Code enforces the structure: `python -m pipeline.hook --episode
<slug>` (also run by Gate 1) refuses a line that starts a flashback between 0:08 and 0:30 ("In
1868...", "years ago", "let's go back") and any channel intro in the first 15 s. It warns when the
hook scores WEAK. Lines before 0:08 are the hook and may open on a date.

1. **Hook.** Write FIVE against [the 21 formulas](hooks.json), run them through `hookscore.py`,
   keep the top two, and show the user both with their scores. Never hand over one hook.
2. **The turn** (0:15-0:45). Say what the video is going to do, in one sentence, and start doing it.
   No channel intro, no "before we get started", no subscribe pitch, and no flashback before 0:30.
   Those are the most common causes of the 0:30 cliff.
3. **The body.** One idea per beat. Mark each beat with what is ON SCREEN, not just what is said -
   a talking head with nothing to look at is a podcast.
4. **The payoff.** Deliver the thing the hook promised, explicitly, and say that you are delivering
   it: "that is the prompt, it is in the description".
5. **The close.** One ask. Not three.

## For `genvideo` episodes (v2)

When writing `script.json` for `--style genvideo` (see `packs/styles/genvideo/STYLE.md` and `pipeline/genvideo/schema.py`):
- Every line in `takes[].lines[]` needs `id`, `spoken`/`text`, `shot_archetype` (`waterline_cross_section`, `grounded_site_realism`, `tabletop_analogy`, `failure_physics`, `scale_comparison`, `hud_stat_card`, `archival_recreation`), `duration_hint_s` (`2.0–8.0 s`), and `provider_tier` (`hero`, `i2v`, or `hud`; `<= 12` AI clips per Short).
- Every AI beat (`hero`/`i2v`) needs a `visual_prompt` with **no** real person names/likenesses, camera-rig words (`tripod`, `gimbal`, `dslr`), or watermark/stock terms.
- `hi-IN` / Hinglish lines require an explicit `beat` (`hook`, `turn`, `tension`, `numbers`, `contrast`, `insight`, `close`, `narration`).
- Validate before Gate 1 with `python -m pipeline.genvideo.cli validate --project <ep>/film` alongside `pipeline.sources`.

## The countdown format (comparison and "who was richest" videos)

One reference (a 17-minute countdown that reached 61K views with 158 subscribers) is a hypothesis, not a
rule, but its shape is worth copying on our own subjects. It runs on the motion2d style (the explainer kit:
`templates/motion2d_countdown`) and a triptych thumbnail (`yt-package`):

1. **0:00-0:10, the scale gag.** The viewer as a character beside a stack, one number each, drawn to one
   scale: "100 years at 1 lakh a day is still a short stack". The gag is the hook (aim for 65% still
   watching at 0:10), and the hook gate keeps backstory out of the first 30 seconds.
2. **0:10-1:30, today, then the promise.** The present baseline (a heat-map, two stat cards that swap
   places), then teaser cards for each chapter ("1937 · a paperweight worth 500 crore") and the promise that
   the answer comes at the end.
3. **The chapters.** Each is a person and a year on a chapter card, one number, one surprising fact, one
   source. Going back in time, 1.5 to 3 minutes each, nine at most.
4. **The verdict.** A ranked list; the entries that cannot be measured stay a greyed question mark, said
   plainly ("beyond math"), never ranked.
5. **The reframe.** The balance scale: the viewer's own time, health and choices against a treasure.

Every number has a source id; the description carries every source and says which images are drawn,
recreated or AI-generated. Portraits are Commons or public domain; no AI portrait of a real person and no
press photo of a living one.

## What to hand back

- the two best hooks with their scored panels
- the script, beat by beat, with `[ON SCREEN: ...]` on every beat
- the runtime estimate at 150 words per minute
- one line naming which formula the winning hook used and why it fits this idea

## The gate

Nothing here publishes. This skill writes and you publish. Every output ends in a block the user
copies, and the last line of every run is the question: **ship it, or change it?**
