# hi-IN: Hindi, with the English words Indians actually say

- Write the script in Devanagari. Keep English loanwords that a Hindi speaker uses as is
  ("startup", "market cap", "IPO"), in Latin script, rather than translating them into formal Hindi.
- Every line in `script.json` carries an explicit `beat` (`hook`, `turn`, `tension`, `numbers`,
  `contrast`, `insight`, `close`, `narration`): the beat classifier only understands English.
- Numbers: say them the way the narrator would ("चार सौ करोड़"), and keep the on-screen figure in
  digits with its source.
- End sentences with the danda (।); the TTS shaper treats it like a full stop.

## Before this pack can leave experimental

1. **Fonts.** Captions and on-screen text need a Devanagari font. Put one OFL font per role in
   `fonts/` (for example Noto Sans Devanagari as `body.ttf`, `cond.ttf`, `labelm.ttf`, with its
   OFL licence), and `filmcheck fonts` copies them into the film. Until then `filmcheck glyphs`
   fails every Devanagari caption, as it should.
2. **Speaking rate.** Measure `words_per_minute` on the first narrated episode
   (`python -m pipeline.profile measure-wpm --episode <slug> --write`).
3. **A reference episode** through all three gates, and the owner's promotion.
