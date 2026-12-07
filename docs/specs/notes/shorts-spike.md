# Shorts spike: does the plugin render 1080x1920 natively?

Verdict: **native framing works mechanically, so `MODE = "native"`** in `pipeline/shorts/render.py`.
The fallback (`crop`: 1920x1080 render, blurred-background letterbox) stays implemented and is
selected by editing that constant.

## What was run (scratchpad only, nothing from it is committed)

Folder: `/private/tmp/claude-501/s/170947439086/scratchpad/shorts-spike/`, plugin venv
`~/claude-folder/.venv-cinematic/bin/python`, plugin scripts from the 1.0.1 cache.

    new_project.py spike
    tts_say.py --project spike && split_takes.py --project spike && build_narration.py --project spike   # macOS `say`, 27.2 s
    prep_assets.py --project spike
    render.py --project spike --size 1080x1920 --probe 7,12,17
    render.py --project spike --size 1080x1920 --t0 5 --t1 20 --out out/short_spike.mp4 --audio audio/narration.m4a

The span render finished in 23 s: `ffprobe` shows h264 1080x1920 plus aac, 15.000 s. (Without
`prep_assets.py` the textures are missing and every frame comes out empty; a real episode has
them by the time it is `rendered`.) The template ships no `fonts/` folder (it uses system faces),
so the hook card falls back to `/System/Library/Fonts/Supplemental/Arial Bold.ttf`.

## The stills

- `.../shorts-spike/spike/out/probe/t0007.00.png`: the "GROW" card, centred, fully inside the frame.
- `.../shorts-spike/spike/out/probe/t0012.00.png`: the "PICK" card is whole, but the film title
  ("FROM CHERRY TO CUP") runs off the right edge and the previous card is cut at the left.
- `.../shorts-spike/spike/out/probe/t0017.00.png`: the "ROAST" card and the 200 C counter are whole,
  the title is cut at the left.

## Framing

The camera keeps the landscape film's world scale, so a 1080-wide portrait frame is a narrower
window onto the same world, not a re-layout. Single cards and counters sit near the vertical centre
and read fine, but occupy about a third of the frame width with large empty areas above and below.
Wide elements (the title, neighbouring cards in the row) are clipped. That is acceptable for
cut-down Shorts of a cards-and-numbers film, so native is used; the hook card sits centred
for the first 2 s. If a real episode's wide elements (maps, photo walls) clip badly, switch
`MODE` to `"crop"`.

## Environment finding

The local Homebrew ffmpeg (9.0.1) is built without freetype, so the `drawtext` filter does not
exist (`ffmpeg -filters | grep drawtext` is empty). The hook pass needs an ffmpeg with drawtext;
`tests/test_shorts.py::test_ffmpeg_burns_hook_with_colon_and_quote` runs the real burn when one is present.
