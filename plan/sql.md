# Plan: Build CEFR Word SQL Database

## Goal
Merge `olp-en-cefrj/A1-B2.csv` and `olp-en-cefrj/C1-C2.csv` into a single SQLite database with columns:

| Column | Type | Source |
|--------|------|--------|
| `word` | TEXT | `headword` |
| `pos` | TEXT | `pos` |
| `cefr` | TEXT | `CEFR` |
| `domain` | INTEGER | derived (1–21) |
| `weight` | INTEGER | always `1` |

---

## Domain Number Mapping

Domains 1–20 are the top-level keys of `subdomains.json` **in order**:

| # | Domain |
|---|--------|
| 1 | Science |
| 2 | Technology |
| 3 | Health |
| 4 | Psychology |
| 5 | Education |
| 6 | Environment |
| 7 | History |
| 8 | Business |
| 9 | Economics |
| 10 | Sociology |
| 11 | Law |
| 12 | Politics |
| 13 | Crime |
| 14 | Culture |
| 15 | Art |
| 16 | Media |
| 17 | Transportation |
| 18 | Sports |
| 19 | Travel |
| 20 | Architecture |
| 21 | General (very common / cross-domain words) |

---

## Step 1 — Parse CSV files

### A1-B2.csv
Columns: `headword, pos, CEFR, CoreInventory 1, CoreInventory 2, Threshold`

Collect note text from columns 4, 5, and 6 (skip empty values). A single word can carry up to 3 note strings.

### C1-C2.csv
Columns: `headword, pos, CEFR, notes`

Collect note text from column 4 (may be empty).

### Merge
Concatenate both files into one list of records:
```
{ word, pos, cefr, notes: [str, ...] }
```
Duplicates (same word + pos) that appear in both files are rare but should be deduplicated — keep the entry with the higher CEFR level.

---

## Step 2 — Rule-based note → domain mapping

Before calling the OpenAI API, resolve domain from the note strings using a hard-coded lookup table. This avoids API calls for the majority of words that already carry a note.

Build a dictionary `NOTE_TO_DOMAIN`:

```python
NOTE_TO_DOMAIN = {
    # Education
    "Education": 5,
    "Books and literature": 5,
    # Science / Technology
    "Scientific development": 1,
    "Technical and legal language": 2,
    # Health
    "Food and drink": 3,
    # Business / Economics
    "Work and Jobs": 8,
    "Shopping": 9,
    # Sociology / Culture
    "Nationalities and countries": 10,
    "Leisure activities": 14,
    "Arts": 15,
    # Law / Crime
    "Law and order": 11,
    # Politics / News
    "News, lifestyles and current affairs": 12,
    # Media
    "Media": 16,
    # Transportation / Travel
    "Ways of travelling": 17,
    "Travel and services vocab": 19,
    # Sports
    "Sport and recreation": 18,
    # General
    "Idiomatic expressions": 21,
}
```

**Resolution rule:** if a word has multiple notes, take the first note that resolves to a domain. If none resolves, mark the word as `domain=None` (needs API).

---

## Step 3 — OpenAI API classification for unresolved words

Words with `domain=None` will be classified in batches using `gpt-4o-mini` (cheap, fast).

### Prompt design

System prompt:
```
You are a vocabulary classifier. Given a list of English words (with their part-of-speech tags), assign each word a domain number from the list below.
Use number 21 ("General") for very high-frequency, cross-domain words (e.g. articles, conjunctions, basic verbs like "be/have/go", basic adjectives like "big/small").

Domains:
1=Science, 2=Technology, 3=Health, 4=Psychology, 5=Education,
6=Environment, 7=History, 8=Business, 9=Economics, 10=Sociology,
11=Law, 12=Politics, 13=Crime, 14=Culture, 15=Art,
16=Media, 17=Transportation, 18=Sports, 19=Travel, 20=Architecture, 21=General

Return ONLY a JSON array in the same order as the input:
[{"word": "...", "pos": "...", "domain": <integer>}, ...]
```

User message per batch:
```json
[{"word": "abandon", "pos": "verb"}, {"word": "ability", "pos": "noun"}, ...]
```

### Batch strategy
- Batch size: **50 words per request** (stays well within token limits).
- Use `response_format: { type: "json_object" }` (or parse raw JSON).
- Retry up to 3 times on API error before logging as unresolved.
- Rate: respect `gpt-4o-mini` TPM limits; add a small delay between batches if needed.

### Fallback
If a word still has `domain=None` after all retries, default it to `21` (General) and log a warning.

---

## Step 4 — Build the SQLite database

### Schema

```sql
CREATE TABLE words (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    word    TEXT    NOT NULL,
    pos     TEXT    NOT NULL,
    cefr    TEXT    NOT NULL,
    domain  INTEGER NOT NULL,
    weight  INTEGER NOT NULL DEFAULT 1
);

CREATE INDEX idx_cefr   ON words(cefr);
CREATE INDEX idx_domain ON words(domain);
```

### Insert

```python
INSERT INTO words (word, pos, cefr, domain, weight)
VALUES (?, ?, ?, ?, 1)
```

---

## Step 5 — Script layout

```
build_db.py
├── parse_csvs()          → list[Record]
├── apply_rule_mapping()  → assigns domain where possible
├── classify_with_openai()→ fills remaining domain=None records
└── write_to_sqlite()     → creates words.db
```

### Environment / dependencies
```
pip install openai
```
Set `OPENAI_API_KEY` environment variable before running.
The key in @.env
Output file: `words.db` in the project root.

---

## Step 6 — Verification

After building the database, run these checks:

```sql
-- Total rows
SELECT COUNT(*) FROM words;

-- Distribution by CEFR
SELECT cefr, COUNT(*) FROM words GROUP BY cefr;

-- Distribution by domain
SELECT domain, COUNT(*) FROM words GROUP BY domain ORDER BY domain;

-- Any nulls or zeros in domain
SELECT COUNT(*) FROM words WHERE domain IS NULL OR domain = 0;

-- Check weight is always 1
SELECT DISTINCT weight FROM words;
```

Expected: no nulls in domain, all weights = 1, domain values between 1 and 21.
