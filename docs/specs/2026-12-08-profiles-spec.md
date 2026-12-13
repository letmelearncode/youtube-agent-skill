# Spec: Episode profiles (category, language, style)

Status: APPROVED by the owner, 2026-12-08 ("Approve, start phase 1") · extends `2026-12-07-content-pipeline-spec.md`

## 1. Objective

### What and why

The pipeline was built for one kind of film: English business case studies, drawn by the
cinematic-film engine. Most of it does not depend on that. The state machine, the three gates, the
sources check, packaging, the overnight queue, upload and the retention loop work for any topic.
A handful of places hard-code the rest (section 2).

This spec adds **profiles**. Each episode picks three things when it is created:

- a **category**: what kind of channel content it is (business, science, history, ...)
- a **language**: what is spoken and captioned (en-IN, hi-IN, ...)
- a **style**: how it is drawn (documentary today; sketch, animation later)

Each value comes from a **pack**, a small folder with a fixed contract. Adding a category, language
or style means adding a pack and getting it through the same gates. It does not mean editing the
pipeline.

### What "without degrading quality" means here (testable)

1. **The default does not move.** An episode created with no profile flags behaves exactly as
   today. The W50 film, built before and after the change, has identical `film.cam_keys`, the same
   `len(film.items)` and an identical `out/captions.srt`. The upload body is identical apart from
   the new `defaultLanguage` / `defaultAudioLanguage` fields (section 5.5).
2. **No pack is used before it is proven.** A pack is `experimental` until a reference episode made
   with it has passed all three gates. An experimental pack is refused at Gate 3 (it can be built
   and judged, never shipped). Only the owner can promote it, in `packs/<kind>/<name>/pack.toml`.
3. **Checks never weaken silently.** A pack can only turn a check off by declaring it (for example
   `factual = false`). The declaration shows in `episode status` and at every gate. Where a check
   cannot judge (no hook-scoring rules for a language), it says "no score" instead of scoring
   against another language's rules.
4. **One new axis per episode.** An episode may use at most one pack that is not yet `stable`, so a
   quality drop always has one cause. `episode new` enforces this.
5. **Every stable pack has a reference episode** in `packs/<kind>/<name>/reference/`. These are
   the golden set the evals session scores against.

### Not in scope

- Translating or dubbing an existing episode. A Hindi episode is written in Hindi from the start.
  Dubbing can come later as its own spec.
- Several languages in one film.
- AI images in v1 styles. The v1 rule (spec 6d) holds for `documentary` and `motion2d`: sketch and
  animation styles draw in code. The one exception is the `genvideo` style pack of
  `2026-12-08-generative-ai-video-spec.md` (v2), which carries its own disclosure, provenance and
  cost rules. (Owner decision, 2026-12-08: "Yes, record all three".)
- Pipeline B (recorded footage). Profiles apply to it later: category and language carry over,
  and style does not apply.

## 2. What is hard-coded today

| What | Where | Becomes |
| --- | --- | --- |
| Upload category Education `"27"` | `pipeline/youtube/upload.py:28`, `upload_shorts.py:79` | category pack `youtube_category_id` |
| Caption track `"en"`, `"English"` | `pipeline/youtube/upload.py:70` | language pack `caption_language`, `caption_name` |
| TTS default `en-IN` and its accent prefix | `pipeline/voice/gemini_tts.py:43, 472` | language pack `tts_locale`, `tts_style` |
| 150 words per minute | `skills/yt-script/SKILL.md`, `skills/yt-week/SKILL.md` | language pack `words_per_minute`, measured |
| English hook and title rules | `skills/yt-script/hookscore.py`, `skills/yt-package/title.py` | language pack `scorers` (or none) |
| Caption and scene fonts (Bebas Neue and the look's defaults) | the plugin's looks, `film/fonts/` | language pack `fonts`, exported by `filmcheck fonts` |
| "business case study" framing, source policy | `skills/yt-week`, `skills/yt-research` | category pack `brief.md`, `sources.toml` |
| One renderer: cinematic-film | `pipeline/overnight.py` plan, `yt-week` section 7 | style pack `engine` |
| `--pipeline A`, an unused field | `pipeline/episode.py:97, 339` | kept as is; profiles are separate |

## 3. The profile

`python -m pipeline.episode new <slug> [--category C] [--language L] [--style S]`. The defaults
are `business`, `en-IN` and `documentary`. It writes `<ep>/profile.toml` once:

```toml
category = "business"
language = "en-IN"
style = "documentary"
```

- The profile is fixed once the episode passes `proposed`. To change it, `reset-to proposed`, which
  also clears every gate.
- `pipeline.profile.load(ep)` returns a `Profile` holding the three resolved packs. It is the only
  reader. Code never opens a pack file directly.
- `episode status` and `episode list` show the profile, and any pack that is experimental or turns a
  check off.
- An episode with no `profile.toml` (W50 and older) loads as the defaults. Nothing is migrated.

## 4. Packs

Everything lives under `packs/` in the repo:

```
packs/
  categories/<name>/   pack.toml  brief.md  sources.toml  reference/
  languages/<bcp47>/   pack.toml  voice.md  fonts/  scorers/  reference/
  styles/<name>/       pack.toml  engine.py  layouts/  reference/
```

Every `pack.toml` has `status = "experimental" | "stable"`, `owner_promoted_at`, and
`reference_episode` (required for `stable`). `pipeline.profile` validates every pack against its
contract at load time, and `doctor` validates them all. A broken pack fails loudly; it never falls
back to a default.

### 4.1 Category pack

```toml
status = "stable"
youtube_category_id = "27"        # Education
factual = true                    # false turns off the Gate 1 sources check, and says so
default_shorts = 3
```

- `brief.md`: what this channel covers and for whom, what a good topic looks like, and what to
  avoid. yt-week Monday mode and yt-research read it in place of today's hard-coded framing.
- `sources.toml`: which sources count as primary for this category (filings and regulators for
  business; peer-reviewed papers and agencies for science; archives and court records for history)
  and which never count. yt-research reads it, and `pipeline.sources` checks a source's domain
  against `never` lists.

The first pack, `business`, is today's behaviour copied out of the skills.

### 4.2 Language pack

```toml
status = "experimental"
bcp47 = "hi-IN"
script = "Devanagari"
tts_locale = "hi-IN"
tts_style = ""                    # replaces the hard-coded accent prefix
caption_language = "hi"
caption_name = "Hindi"
youtube_default_language = "hi"
words_per_minute = 0              # 0 = not measured yet; runtime shows "unmeasured"
scorers = []                      # [] = no hook/title scoring rules for this language
```

- `fonts/`: one font per role (`body.ttf`, `cond.ttf`, `display.ttf`, ...) that covers the script.
  The existing `filmcheck fonts` copies them into `film/fonts/`, and `filmcheck glyphs` already
  fails any caption character with no glyph, so a missing font cannot ship.
- `voice.md`: the language-specific half of the owner's voice guide. The general half stays in
  `~/.claude/youtube/voice.md`.
- `words_per_minute` is **measured, never guessed**: `python -m pipeline.profile measure-wpm
  --episode <slug>` reads `film/audio/timing.json` from a narrated episode and writes the rate.
  Until it has a value, Gate 1 shows the runtime as unmeasured.
- `scorers/`: optional per-language rules for `hookscore.py` and `title.py`. With none, both print
  `no scoring rules for hi-IN` and exit 0, and Gate 1 shows hooks unscored. They are never scored
  with the English rules.
- `en-IN` is the first pack. It is today's values copied out of the code.

### 4.3 Style pack

A style is a render engine behind one interface. `engine.py` defines a class with exactly these
methods. The overnight run and yt-week call only these:

| Method | Does | Today's cinematic engine runs |
| --- | --- | --- |
| `scaffold(project, title)` | create `film/` | `new_project.py` |
| `prepare(project)` | prepare assets | `prep_assets.py` |
| `probe(project, times, size)` | stills for the look-at-it loop | `render.py --probe` |
| `strip(project, t0, t1, n, size)` | contact sheet of a move | `render.py --strip` |
| `render(project, out, size, t0=None, t1=None, audio=None)` | the film or a span | `render.py` |
| `captions(project, out, srt_only=False)` | burned captions or SRT | `burn_captions.py` |
| `items_at(project, t, size)` | item rectangles, for `filmcheck frames` (`t` may be a list: one JSON line per moment) | `tools/film/items_at.py` |

```toml
status = "stable"
engine = "engine.py:CinematicEngine"
reference_doc = "<plugin_dir>/SKILL.md"   # what the agent must read before writing the scene
portrait = "templates/film/portrait.py"
```

- `documentary` is the first pack. It wraps the cinematic-film plugin, which stays read-only.
- A new style (sketch, whiteboard, 2D animation) is a new engine. It has to provide every method,
  including `probe` and `items_at`: a style that cannot be looked at, or checked for clipping, is
  not a style this pipeline can ship.
- A new engine is a substantial project of its own, about the size of the cinematic plugin. It gets
  its own spec, and this spec only fixes its interface.

## 5. Changes to existing code

All behind `pipeline.profile`. Defaults reproduce today exactly.

1. `pipeline/profile.py` (new): `Profile`, `load(ep)`, pack validation, `measure-wpm`, `list`.
2. `pipeline/episode.py`: `new` takes `--category/--language/--style`, writes `profile.toml`, and
   refuses two non-stable packs. `reset-to proposed` is allowed to change the profile. `status`
   shows the profile.
3. `pipeline/doctor.py`: validates every pack and reports experimental ones.
4. `pipeline/overnight.py`: builds its plan from `profile.style.engine` instead of plugin paths.
5. `pipeline/youtube/upload.py`, `upload_shorts.py`: take the category id, caption language and
   name from the profile, and add `defaultLanguage` and `defaultAudioLanguage` to the snippet.
   Gate 3 refuses an experimental pack.
6. `pipeline/voice/gemini_tts.py`: the locale and style prefix come from the profile; the
   hard-coded `en-IN` default is removed.
7. `pipeline/filmcheck.py`: `fonts` copies the language pack's fonts first, then the scene's
   roles. `frames` calls `engine.items_at`.
8. `pipeline/sources.py`: skipped (and says so) when `factual = false`. It checks the category's
   `never` domains.
9. `skills/yt-script/hookscore.py`, `skills/yt-package/title.py`: `--language`, using its scorers or
   printing "no score".
10. Skills: yt-week, yt-research, yt-script, yt-package, yt-seo and yt-shorts read the profile and the
    pack files instead of fixed English and business text. `AGENTS.md` gets a "Profiles" section.

## 6. Phases

Each phase is its own branch and PR, and ends with the default-unchanged test (criterion 1)
passing.

1. **Profile scaffold.** `pipeline/profile.py`, `packs/categories/business`, `packs/languages/en-IN`
   and `packs/styles/documentary`, with today's values; the code changes in section 5 wired to them.
   No new behaviour. Done when every existing test passes, the W50 rebuild is identical, and doctor
   lists three stable packs.
2. **First new language** (proposed: `hi-IN`). Fonts, TTS locale check, captions, scorers off,
   measured rate. One reference episode: business, hi-IN, documentary, through all three gates with
   a native-speaker reviewer, then promoted by the owner.
3. **First new category** (owner's choice). `brief.md`, `sources.toml` and a reference episode in
   en-IN documentary.
4. **First new style.** Its own spec first: the engine, its look-at-it loop, its portrait layout.
   Then a reference episode in an existing category and language.

## 7. Testing

- Unit: pack validation (missing keys, unknown status, a `stable` pack without a reference),
  profile loading for episodes with and without `profile.toml`, the two-non-stable-packs refusal,
  the Gate 3 refusal of experimental packs, upload bodies per profile, scorers printing "no score",
  sources skipped only when `factual = false`.
- Regression: the default-unchanged check from criterion 1 as an end-to-end test (deselected by
  default like the others).
- Per pack: `filmcheck glyphs` and `fonts` on the reference episode; the evals session's scores on
  the reference episode recorded in `reference/scores.json`, and a later change to the pack must
  not lower them.

## 8. Boundaries

- Always: the default profile reproduces today; every pack is validated; checks that are off are
  shown at every gate.
- Ask first: promoting a pack to stable (owner only); adding a pack kind beyond these three;
  any change to the engine interface.
- Never: edit the cinematic-film plugin; use AI images in any pack except `genvideo`; ship an experimental pack; score one
  language with another's rules; guess a speaking rate.

## 9. Open questions for the owner

1. **Which language first?** Hindi is proposed. It needs a reviewer who reads Hindi for Gates 1
   and 3 on the reference episode. Who is that?
2. **Voice for a new language.** Will you record Hindi takes yourself, or is it a clone week? Gemini
   TTS support for `hi-IN` and how it sounds must be checked before phase 2 starts. ElevenLabs
   cloning in Hindi needs the same check.
3. **One channel or several?** Mixing languages or categories on one channel splits the audience
   and its signals. Profiles work either way, but if they go to separate channels, the OAuth token
   and `api_audited` become per channel. That would be an addition to this spec.
4. **Which category second,** and which style after documentary (sketch, whiteboard, 2D animation)?
