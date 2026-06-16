# Update 3 — Grammar Points Panel

## Overview

Show the grammar structures used in each passage with detailed explanations. Grammar
point cards appear in the **center panel below the quiz results**, visible only after the
user submits their answers. Each card names the structure, gives its CEFR level and
category, explains it in depth (form, use, common mistakes), and shows a verbatim example
sentence pulled from the passage.

---

## Data Gap — Grammar IDs Are Not Persisted

During generation the pipeline picks `grammar_ids` and decays their weights, but never
writes them to disk alongside the passage. Fix this at generation time and handle
existing passages gracefully.

### Fix: write a `.grammar.json` sidecar at generation time

`generate_passage.py` — in `save()` (or just after `decay_weights()` in `run_pipeline()`),
write `passages/{slug}.grammar.json`:

```json
{
  "slug": "lv5_lv5_history_...",
  "grammar_ids": [12, 47, 93]
}
```

That's all this file stores. The explanations live in a separate cache (see API section).

### Fallback for passages without a sidecar

If `.grammar.json` does not exist, the endpoint asks the AI to identify 3–5 grammar
structures present in the passage text, using the passage's grammar level from the slug
as a guide. This covers the entire existing library without any backfill script.

---

## Database Schema (reference)

`grammar.db` — table `grammar`:

| column   | type    | notes                              |
|----------|---------|------------------------------------|
| id       | integer | primary key                        |
| grammar  | text    | short name / description           |
| level    | text    | CEFR level (B1, B2, C1, C2, …)    |
| category | text    | e.g. "conditionals", "passives"    |
| weight   | real    | sampling weight                    |

---

## API Changes

### New endpoint — get grammar points

```
GET /api/passages/{slug}/grammar
```

**Logic:**

1. Read `passages/{slug}.grammar.json` (sidecar) if it exists → extract `grammar_ids`.
2. Query `grammar.db`: `SELECT id, grammar, level, category FROM grammar WHERE id IN (...)`.
3. Check for `passages/{slug}.grammar-explained.json` (explanation cache).
   - If found, return it immediately.
4. Call AI with the passage text + grammar rows → get detailed explanations + examples.
5. Write result to `passages/{slug}.grammar-explained.json`.
6. Return response.

**Fallback (no sidecar):** skip steps 1–2; pass only the passage text and grammar level
to the AI and ask it to identify 3–5 structures itself.

**Response body:**

```json
{
  "slug": "lv5_lv5_history_...",
  "grammar_points": [
    {
      "id": 47,
      "name": "Passive voice with agent omission",
      "level": "B2",
      "category": "passives",
      "explanation": "Formed with be + past participle. The agent is omitted when unknown, unimportant, or obvious. Contrast with active voice: focus shifts from doer to action/recipient.",
      "form": "Subject + be (conjugated) + past participle [+ by agent]",
      "when_to_use": "Academic writing, news, formal reports — wherever the action matters more than the actor.",
      "common_mistakes": "Using 'by' when the agent is obvious; mixing active/passive mid-sentence without reason.",
      "example": "The treaty was signed in 1648, marking the end of decades of conflict."
    }
  ]
}
```

| field            | notes                                                   |
|------------------|---------------------------------------------------------|
| `name`           | human-readable structure name                           |
| `level`          | CEFR level from grammar.db (or AI-assigned)             |
| `category`       | grammar category                                        |
| `explanation`    | 2–4 sentence overview                                   |
| `form`           | structural formula / pattern                            |
| `when_to_use`    | register and context guidance                           |
| `common_mistakes`| 1–2 typical errors learners make                        |
| `example`        | verbatim sentence from the passage showing the point    |

**AI prompt outline:**

```
You are a grammar explainer for Vietnamese IELTS learners (B1–C1 level).

For each grammar structure below, find ONE example sentence from the passage that
clearly demonstrates it, then write a detailed explanation.

Grammar structures: [list]
Passage: [text]

Return only valid JSON matching the schema.
```

Model: `gpt-4o`. Cache the result; no re-generation on repeat visits.

---

## Reader UI Changes

### Right panel — no change

The right panel keeps its existing behaviour: idle until the user selects text, then
shows the word / phrase / sentence explanation. No tabs added.

### Center panel — Grammar Points section (post-submission only)

Grammar points are appended to the center panel **after** `#qa_results_list`, inside a
`<details>` element. They are invisible while the quiz is in progress and appear only
once the user submits.

The API call (`GET /api/passages/{slug}/grammar`) is fired at the same time as
`/evaluate-answers` so explanations are ready by the time the user finishes reading
the per-question results. Result is cached in JS memory for the session.

```
▾ Grammar in This Passage  (3 structures)
────────────────────────────────────────────────
┌────────────────────────────────────────────┐
│ B2  ·  passives                            │
│ Passive voice with agent omission          │
│                                            │
│ "The treaty was signed in 1648…"           │  ← amber bg, italic
│                                            │
│ ▸ Explanation                              │
│   Formed with be + past participle…        │
│                                            │
│ ▸ Form                                     │
│   Subject + be + past participle…          │
│                                            │
│ ▸ When to use                              │
│   Academic writing, formal reports…        │
│                                            │
│ ▸ Common mistakes                          │
│   Using 'by' when the agent is obvious…    │
└────────────────────────────────────────────┘
… (next card)
```

- Cards are **collapsed by default** (only name + example visible); click to expand.
- CEFR level badge uses the same colour system as passage-level badges.
- `<details open>` on first submit; collapsed state saved to `localStorage` keyed
  `grammar_open_{slug}` on subsequent visits.

---

## Generation Pipeline Change

In `run_pipeline()`, after step 9 (save), write the sidecar:

```python
grammar_sidecar = BASE / "passages" / f"{path.stem}.grammar.json"
grammar_sidecar.write_text(
    json.dumps({"slug": path.stem, "grammar_ids": grammar_ids}, ensure_ascii=False),
    encoding="utf-8",
)
```

This is a one-liner addition. No other pipeline logic changes.

---

## Implementation Order

1. **`generate_passage.py`** — write `.grammar.json` sidecar in `run_pipeline()`.
2. **`api/routes/grammar.py`** — new route file:
   - `GET /api/passages/{slug}/grammar`
   - sidecar lookup → grammar.db query → AI explanation → cache → return.
3. **`api/main.py`** — import and register `grammar.router`.
4. **`frontend/reader.html`** — add tab switcher to right panel; Grammar tab fetches
   and renders grammar cards on first activation.

---

## Part B — Vocabulary Progress & Post-Reading Decay Control

---

## Stats Page — % Appeared Column + Donut Chart

### Definition

A word has **appeared** if its `weight != 1.0` — either decayed below 1.0 from passage
use, or boosted above 1.0 by the user (both states mean the word has been encountered).
Words sitting exactly at `1.0` have never been sampled.

```
appeared_pct = COUNT(weight != 1.0) / COUNT(*) × 100   (per CEFR / domain group)
```

### Backend change — `api/routes/stats.py`

Add `appeared_pct` to every stats row:

```sql
SELECT cefr,
       COUNT(*),
       AVG(weight),
       ROUND(COUNT(CASE WHEN weight != 1.0 THEN 1 END) * 100.0 / COUNT(*), 1) AS appeared_pct
FROM words
GROUP BY cefr
ORDER BY cefr
```

New response shape (words.by_cefr example):

```json
{ "cefr": "B2", "count": 312, "avg_weight": 0.8821, "appeared_pct": 34.6 }
```

Apply the same to `by_domain` and `grammar.by_cefr`.

### Stats page UI — table column

Add **% Appeared** between Count and Avg Weight:

```
Level  Count  % Appeared  Avg Weight
B1     198    52.0%       ████░░  0.74
B2     312    34.6%       ████░░  0.88
C1     127    11.0%       ██████  0.96
```

The % Appeared cell uses a subtle inline bar (same `weightBar` pattern, green fill).

### Stats page UI — donut charts

Add a row of two equal-sized summary cards **above** the three tables:

```
┌──────────────────────────┐  ┌──────────────────────────┐
│   Vocabulary Coverage    │  │   Grammar Coverage       │
│                          │  │                          │
│    ╭────────────╮        │  │    ╭────────────╮        │
│    │    37%     │        │  │    │    54%     │        │
│    │  appeared  │        │  │    │  appeared  │        │
│    ╰────────────╯        │  │    ╰────────────╯        │
│                          │  │                          │
│  ● Appeared  1 204       │  │  ● Appeared    87        │
│  ○ Not yet   2 048       │  │  ○ Not yet     74        │
└──────────────────────────┘  └──────────────────────────┘
```

Both drawn with inline SVG `<circle>` stroke-dasharray donuts — same technique as the
Q&A score ring, no extra library needed.

| chart     | appeared colour | not-yet colour | data source                         |
|-----------|----------------|----------------|--------------------------------------|
| Vocab     | `#6366f1` indigo | `#e5e7eb`    | `words.db` — `weight != 1.0`         |
| Grammar   | `#10b981` emerald | `#e5e7eb`   | `grammar.db` — `weight != 1.0`       |

`/api/stats` already queries both DBs; add the two aggregate totals to the response:

```json
{
  "summary": {
    "vocab_appeared":   1204,
    "vocab_total":      3252,
    "grammar_appeared":   87,
    "grammar_total":     161
  }
}
```

---

## Reader — Post-Reading Vocabulary Decay Table

### When it appears

After the user **submits quiz answers** and the results panel is shown, a
**Vocabulary Review** section appears below the per-question results in the center panel.

It is collapsible (open by default on first submit, collapsed on subsequent visits using
`localStorage`).

### API — fetch passage vocabulary

```
GET /api/passages/{slug}/vocab
```

Scans the passage text at request time against `words.db` and `newwords.db` using the
same lemma-matching logic as `find_passage_word_ids()` in `generate_passage.py`. Returns
every matched word with its current weight and appeared status.

Response:

```json
{
  "words": [
    { "id": 47,  "word": "stagnation",  "pos": "noun",      "cefr": "C1", "weight": 0.64, "db": "words"    },
    { "id": 812, "word": "incentivise", "pos": "verb",      "cefr": "B2", "weight": 0.80, "db": "newwords" },
    { "id": 23,  "word": "policy",      "pos": "noun",      "cefr": "B1", "weight": 0.51, "db": "words"    }
  ]
}
```

Words are sorted by `weight ASC` (lowest weight first — most repeated at top).

### API — apply manual weight adjustments

```
POST /api/passages/{slug}/apply-decay
```

Request body:

```json
{
  "heavy":  [47, 23],
  "boost":  [812]
}
```

| action  | multiplier | when to use                                  |
|---------|-----------|----------------------------------------------|
| heavy   | × 0.5     | word is well known — deprioritise it further  |
| boost   | × 1.25    | word needs more practice — resurface it soon  |
| (none)  | no change | leave weight as-is (decay already applied)    |

Rules:
- Weight is clamped to `≤ 1.25` after adjustment; no lower floor.
- Applies to whichever DB the word belongs to (`words.db` or `newwords.db`).
- Can be called multiple times; each call is additive.

### Reader UI — Vocabulary Review section

Rendered below `#qa_results_list` inside the center panel, inside a `<details>` element
so it collapses neatly:

```
▾ Vocabulary Review  (23 words from this passage)
────────────────────────────────────────────────────────
Word            CEFR  Weight      Action
────────────────────────────────────────────────────────
stagnation      C1    ████░  0.64  [Heavy ▾]  [Boost ▴]
policy          B1    ███░░  0.51  [Heavy ▾]  [Boost ▴]
incentivise     B2    █████  0.80  [Heavy ▾]  [Boost ▴]
…
────────────────────────────────────────────────────────
                              [Apply Changes]
```

- Weight bar: same mini-bar from stats.html; colour: green > 0.8, yellow > 0.5, red ≤ 0.5.
- **Heavy** button: toggles the word into the "heavy" list (button turns red when active).
- **Boost** button: toggles the word into the "boost" list (button turns green when active).
- Heavy and Boost are mutually exclusive per word.
- **Apply Changes** button: `POST /api/passages/{slug}/apply-decay`, then refreshes the
  weight column in the table to show the new values. Disabled if no words are toggled.
- On revisit, the table re-fetches `/api/passages/{slug}/vocab` to show current weights;
  action selections are NOT persisted (each visit is a fresh choice).

---

## Updated Implementation Order

1. **`generate_passage.py`** — write `.grammar.json` sidecar in `run_pipeline()`.
2. **`api/routes/grammar.py`** — new route file: `GET /api/passages/{slug}/grammar`.
3. **`api/routes/stats.py`** — add `appeared_pct` to all stat queries; add `summary`
   block with vocab/grammar totals for donut charts.
4. **`api/routes/passages.py`** (or new `vocab.py`) — add:
   - `GET /api/passages/{slug}/vocab`
   - `POST /api/passages/{slug}/apply-decay` (clamp weight `≤ 1.25`, no floor)
5. **`api/main.py`** — register any new routers.
6. **`frontend/stats.html`** — add `% Appeared` column; add two donut chart cards
   (Vocabulary Coverage + Grammar Coverage) above the tables.
7. **`frontend/reader.html`** — after quiz submission, fire grammar fetch in parallel
   with evaluate-answers; render Grammar Points section + Vocabulary Review section
   below `#qa_results_list` in the center panel. Right panel unchanged.
