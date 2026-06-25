# Update 6 — Rich single-word explanation panel

## Goal

Upgrade the single-word branch of the explain feature so a word lookup returns a
full "dictionary entry" experience instead of the current 5 flat fields. Target
the eight components below, in this display order:

1. **Headword** — base (lemma) form of the word.
2. **IPA pronunciation** — phonetic transcription.
3. **Audio pronunciation** — button that plays the word.
4. **Part of speech** — as used in this sentence.
5. **Contextual sentence meaning** — natural Vietnamese translation of the *whole
   sentence* containing the word, with the portion corresponding to the target
   word visually highlighted on both the English and the Vietnamese side.
6. **Meaning-formation explanation (optional)** — only shown when the word is used
   in an uncommon / idiomatic / context-specific sense (semantic shift,
   collocation, phrasal verb, grammar construction). Omitted for ordinary usage.
7. **CEFR level** — estimated A1–C2.
8. **Synonyms & alternative usage** — common synonyms with a note on when each can
   or cannot substitute (nuance, register, typical context).

Scope: this update touches **only the `mode == "word"` path**. The phrase/sentence
path stays as-is.

## Current state (for reference)

- Backend: `api/routes/explain.py:19` — `POST /api/explain`. Word branch returns
  `{type, word, ipa, pos, vietnamese, example, notes}`.
- Frontend: `frontend/reader.html` — `triggerExplain()` (~line 486),
  `renderExplanation()` (~line 505), `field()` helper (~line 569),
  `speak()` for audio.

## Backend changes — `api/routes/explain.py`

Replace the word-mode prompt and JSON schema. New schema:

```json
{
  "type": "word",
  "headword": "...(base/lemma form, e.g. 'run' for 'running')",
  "surface": "...(the word exactly as it appears in the passage)",
  "ipa": "/.../",
  "pos": "...(part of speech as used HERE: noun, verb, adjective, ...)",
  "cefr": "...(A1|A2|B1|B2|C1|C2)",
  "sentence_en": "...(the full sentence from the passage that contains the word)",
  "sentence_vi": "...(natural Vietnamese translation of that whole sentence)",
  "target_en": "...(the exact substring of sentence_en to highlight — the word as it appears)",
  "target_vi": "...(the exact substring of sentence_vi that realizes the word's meaning)",
  "meaning_note": "...(why the word takes this meaning IF idiomatic/shifted/collocation/phrasal; else empty string)",
  "synonyms": [
    {"word": "...", "note": "...(when it can/can't substitute; nuance, register, context)"}
  ]
}
```

Prompt requirements to spell out to the model:

- `headword` must be the dictionary lemma, not the inflected surface form.
- `sentence_en` must be copied verbatim from the passage (so the frontend can
  locate it), and `target_en` must be an exact substring of it.
- `target_vi` must be an exact substring of `sentence_vi` so the frontend can
  highlight it by string match. If no clean contiguous span exists, return the
  closest word(s); never invent text not present in `sentence_vi`.
- `meaning_note` = empty string when the word is used in its ordinary sense.
- `synonyms`: 0–4 items; empty array allowed when none are close.
- Keep `response_format=json_object`, `temperature≈0.3`, model `gpt-4o`.

Keep backward-compat tolerance on the frontend (see below) rather than versioning
the endpoint.

## Frontend changes — `frontend/reader.html`

Rewrite the `data.type === "word"` block of `renderExplanation()`. Layout
top-to-bottom:

1. **Header row**: headword (bold) + IPA (mono, muted) on the left; POS chip +
   CEFR chip + audio button on the right. Audio calls
   `speak(data.headword || data.surface)`. CEFR chip color-coded by band
   (A=green, B=amber, C=violet) is a nice-to-have, plain chip is fine.
2. **Contextual sentence** card:
   - English line: render `sentence_en` with `target_en` wrapped in a highlight
     span (e.g. `bg-yellow-200 rounded px-0.5`).
   - Vietnamese line: render `sentence_vi` with `target_vi` wrapped in the same
     highlight style.
   - Implement a small `highlightSubstring(full, part)` helper: HTML-escape
     `full`, then wrap the first case-insensitive occurrence of escaped `part`
     in a `<mark>`-style span. If `part` is empty or not found, render the plain
     escaped text (graceful fallback).
3. **Meaning-formation** card — render only when `meaning_note` is a non-empty
   string. Reuse the existing `field()` helper or a styled callout.
4. **Synonyms** section — render only when `synonyms` is a non-empty array. One
   row per synonym: the synonym word (medium weight) + its usage note (muted,
   smaller). Skip the whole section if empty.

Backward compatibility: if the response lacks the new keys (old cached shape),
fall back to the previous rendering (`data.word`, `data.vietnamese`,
`data.example`, `data.notes`). Cheap guard: `const hw = data.headword || data.word;`
and conditionally render new sections only when their keys exist.

Keep `esc()` usage for all interpolated model text to avoid HTML injection — the
new `highlightSubstring` helper must escape before inserting the highlight span.

## Edge cases / notes

- **Word not found in passage**: model may still return a `sentence_en`; if
  `target_en` isn't a substring, `highlightSubstring` falls back to plain text —
  acceptable.
- **Multi-occurrence**: highlight only the first match (simplest, good enough).
- **Audio**: existing `speak()` (Web Speech API) is unchanged; just point it at
  the headword. No new audio backend needed.
- **No caching** exists for explain results today; this update doesn't add any.
  Each lookup is a fresh GPT-4o call (same as now).

## Test plan

1. Run `uvicorn api.main:app --reload`, open a passage in the reader.
2. Select a single ordinary word (e.g. "significant") → verify headword/IPA/POS/
   CEFR, highlighted sentence on both languages, **no** meaning-formation card,
   synonyms listed.
3. Select a word used idiomatically / as part of a phrasal verb → verify the
   meaning-formation card appears.
4. Select an inflected form (e.g. "developing") → verify headword shows the lemma
   ("develop") and audio plays the lemma.
5. Confirm phrase and sentence selections are unaffected.

## Out of scope

- Phrase/sentence explanation path.
- Persisting/caching word explanations.
- Real recorded audio (TTS file) — Web Speech stays.
