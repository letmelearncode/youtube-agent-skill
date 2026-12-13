---
name: yt-shorts
description: >-
  Find the Shorts hiding inside a long video and write them, using the
  transcript to pick self-contained moments. Use for "cut this into shorts",
  "clip this", "repurpose this video", "what should I clip".
---

# yt-shorts

A Short cut out of a long video is not a clip of the best moment. It is a moment that **survives
without the video around it**, which is a much smaller set.

## Picking

Read the transcript and find spans of 20-55 seconds where all three are true:

1. It opens on a complete thought. If the first sentence needs the previous minute, it is not a Short.
2. There is a turn in it - a claim, then something that complicates or proves it.
3. It ends on a line, not a trail-off.

Rank the candidates and show the user the top five with their timecodes and first line, so they can
reject one without reading the whole transcript.

## Writing each one

- **A NEW first line.** The long video's line assumes context this viewer does not have. Write the
  replacement and run it through `../yt-script/hookscore.py`.
- **On-screen text for the first two seconds**, different words from the spoken line.
- **A loop point**: what the last line sets up so the first line answers it.
- Vertical framing note - what gets cropped out of a 16:9 frame and whether that matters. In the
  cinematic pipeline, do not accept the crop: give the span's clusters a portrait layout
  (`templates/film/portrait.py`) and run `python -m pipeline.filmcheck frames --episode <slug>`
  until it exits 0.
- **Upload text**, in the pipeline written to `meta/shorts_upload.json`: a title of at most 100
  characters ending in `#Shorts`, a description of two or three lines that names the source of every
  number on screen and links the full video as `{video_url}`, and a few tags.

## Standalone `genvideo` Shorts (up to 180 s)

When an episode uses `--style genvideo --mode standalone_short` (see `packs/styles/genvideo/STYLE.md`):
- There is no parent 16:9 film or `{video_url}` link: the Short (`15–180 s`, `out/shorts/short1.mp4`) **is** the episode.
- `meta/shorts.json` holds one span (`t0 = 0.0`, `t1 = total_duration`) and optional 2-second `hook`.
- `meta/shorts_upload.json` must include `film/credits.md`'s synthetic-media disclosure block verbatim (no `{video_url}` placeholder).
- Run `python -m pipeline.filmcheck safe --episode <slug> --size 1080x1920` so stat cards and burned captions stay outside top 14%, bottom 30%, and right 12%.

## The gate

Nothing here publishes. This skill writes and you publish. Every output ends in a block the user
copies, and the last line of every run is the question: **ship it, or change it?**
