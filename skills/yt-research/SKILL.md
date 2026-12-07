---
name: yt-research
description: >-
  Sources-first research for one business case-study episode: a fact sheet,
  an episode sources.md where every claim has a URL, and a script.json whose
  numbers and claims all cite a source. Use for "research this topic",
  "find the sources", "fact-check the script", or when an episode is in the
  proposed state and Gate 1 needs facts it can pass.
---

# yt-research

A claim with no source does not get into the script. The Gate 1 check enforces that in code, so
this skill works backwards from it: find the source first, write the line second.

All commands run from the repo root with the pipeline venv. `<slug>` is the bare slug or the full
folder name (`2026-W50-jio-400m`).

```bash
PY=~/.venvs/yt-pipeline/bin/python
$PY -m pipeline.sources --episode <slug>     # exits 0 when clean, 1 with one line per problem, 2 on an episode error
```

## Before you write

1. Read the episode: `$PY -m pipeline.episode status <slug>`. It should be `proposed` (first pass)
   or `researched` (a fix pass). The files live in `episodes/<folder>/`.
2. Read `~/.claude/youtube/voice.md` if it exists.
3. Never invent a number, a date, a quote or a source. If a figure would help and you cannot find a
   page that states it, write the line without it or ask the owner.

## What counts as a source

- Primary first: company filings, annual reports, regulator and exchange releases, court records,
  the company's own announcements.
- Then reputable reporting that names its own primary source. A number that only an aggregator or a
  blog repeats is not a source until you trace it back.
- Never: a paywalled article you could not read, a screenshot, another channel's video, a social
  post presented as a document.
- Open each page and read it. Record the page you read, not a search result. If two sources
  disagree, say so in the fact sheet and pick the primary one.

## 1. The fact sheet

Build a short working list: the one turning point of the story, the five to ten numbers the story
rests on, the dates in order, the people and companies involved, and what is contested. Put it in
`episodes/<folder>/reports/fact-sheet.md`. Each number carries its source id.

## 2. sources.md

One source per line, in exactly this format (the check rejects anything else, and duplicate ids):

```
- [S1] Reliance Jio Q4 FY17 results | https://www.ril.com/... | accessed 2026-12-07
- [S2] TRAI subscriber report, March 2017 | https://www.trai.gov.in/... | accessed 2026-12-06
```

Rules: ids are `S1`, `S2`, ... and never reused; a title, an `https://` URL and the ISO date you
actually read the page; the file may keep a `# Sources` heading and blank lines, nothing else.

## 3. Mark every script line

Order of work: find the sources first (sections 1 and 2), then `/yt-script` writes the lines into
the episode's root `script.json`, then this skill marks each line and runs the check. If the lines
do not exist yet, stop after section 2 and hand back; the marking runs once they do. The root
`episodes/<folder>/script.json` is the canonical script (the check and Gate 1 read it).

`script.json` is the cinematic-film script: `takes`, each with `lines` that have `id`, `text`,
`spoken`, `hero`, `typed`. This skill adds `sources` and sometimes `claim`:

```json
{"id": 3, "text": "Rivals lost customers by the million.", "spoken": "...", "hero": "", "typed": "",
 "claim": true, "sources": ["S2", "S3"]}
```

- A line needs `sources` when its `text`, `spoken` or `typed` contains a digit **or** it has
  `"claim": true`. `typed` is the on-screen text the viewer reads ("$2.1B RAISED"), so a figure
  there needs a source as much as one in the narration. `hero` is not checked. Set
  `"claim": true` on every factual statement that has no digit in it (who did what, what caused
  what, rankings, "first", "largest").
- `sources` is a list of ids that exist in sources.md, even for one id.
- Opinion, framing and transitions need neither. Do not mark them to be safe: the owner reads the
  marks at Gate 1.
- A number spelled out in words ("twenty sixteen") has no digit, so the check cannot see it; keep
  `text`, `spoken` and `typed` in agreement so the digit form in `text` carries the source.
- Quote only words that were really written or said. A recreated document is labelled a recreation.

## 4. Run the check, and fix until it exits 0

```bash
$PY -m pipeline.sources --episode <slug>
```

Each output line is `line <id>: <problem>` or a sources.md format error. Fix the line or the
source, never the check: a missing source means find one or cut the claim. Repeat until the exit
code is 0. Called from `/yt-week`, do not advance the state: `/yt-week` does that after
`/yt-script`. Called alone on a `proposed` episode, you may run
`$PY -m pipeline.episode advance <slug> researched` once the check is clean (it fails if the
episode is already `researched`; that is fine).

## If the script changes later

Gate 1 approval is only valid for the text it approved. Any change to a line's text or numbers after
Gate 1 means: `python -m pipeline.episode reset-to <slug> researched`, re-run the check above, and
get Gate 1 again. `/yt-week` does this; do it too if you are called alone.

## What to hand back

- the turning point in one sentence
- the number of sources, and how many are primary
- any claim you cut or softened because no source held it
- the check's last output (exit 0)

## The gate

Nothing here publishes and nothing here approves Gate 1; the owner does that in `/yt-week`. The last
line of every run is the question: **ship it, or change it?**
