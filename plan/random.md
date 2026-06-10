# Plan: Upgrade generate_passage.py — Weighted Random Pipeline

## Goal

Replace the hardcoded topic selection with a database-driven random pipeline.
Words and grammars are sampled from `words.db` and `grammar.db` using a `weight`
column — higher weight means higher probability of being selected. Used items
have their weight decayed after each run (spaced-repetition style).

---

## Pipeline Overview

```
pick domain
    └─> sample_words (domain-specific, n=10)
    └─> sample_general_words (domain=21, n=10)
          └─> create_topic  [API call 1]
                returns: topic + word_ids (≥10 suitable words)
                    └─> sample_grammars (n=5)
                          └─> generate_with_grammar  [API call 2]
                                returns: passage + grammar_ids (1–2)
                                    └─> evaluate  [API call 3]
                                          └─> regenerate  [API call 4]
                                                └─> decay_weights
                                                      └─> save
```

---

## Part 1 — Weighted Sampling

### `bucket_counts(dist, n)`

Converts a percentage distribution into integer counts summing exactly to `n`
using the largest-remainder method.

Example for `lv2` vocabulary, `n=10`:
```
{"A1-A2": 20, "B1": 40, "B2": 30, "C1": 10, "C2": 0}
→ {"A1-A2": 2,  "B1": 4,  "B2": 3,  "C1": 1,  "C2": 0}
```

### `weighted_sample(rows, k)`

Samples up to `k` rows from a list without replacement, using the `weight`
column as probability. A weight of 0 is treated as 1 to avoid division issues.

### `sample_words(conn, domain_id, vocab_dist, n=10)`

Samples `n` words from `words.db` for the given `domain_id`, split across
CEFR levels according to `vocab_dist`. CEFR bucket mapping:

| Bucket | DB levels  |
|--------|------------|
| A1-A2  | A1, A2     |
| B1     | B1         |
| B2     | B2         |
| C1     | C1         |
| C2     | C2         |

### `sample_general_words(conn, vocab_dist, n=10)`

Same as `sample_words` but fixed to `domain=21` (general / cross-domain vocab).

### `sample_grammars(conn, grammar_dist, n=5)`

Samples `n` grammar items from `grammar.db` split across CEFR levels
according to `grammar_dist`.

---

## Part 2 — create_topic  (API call 1)

**Input:** domain name + 20 candidate words (10 domain + 10 general)

**Prompt asks the API to:**
1. Choose a specific topic within the domain suitable for IELTS Academic Reading.
2. Select at least 10 words from the candidate list that naturally fit the topic.

**Response format (JSON):**
```json
{"topic": "<specific topic>", "word_ids": [<id>, ...]}
```

**Returns:** `(topic: str, word_ids: list[int])`

---

## Part 3 — generate_with_grammar  (API call 2)

**Input prompt includes:**
- Topic and domain
- Grammar/vocabulary level and CEFR distributions
- Reading profile (conceptual complexity, inferential load, etc.)
- Selected words (from create_topic)
- 5 candidate grammar structures with their IDs

**Prompt asks the API to:**
1. Write the passage using the provided words naturally.
2. Select 1–2 grammar structures from the candidates that best suit the topic.

**Response format (JSON):**
```json
{"passage": "<passage text>", "grammar_ids": [<id>, ...]}
```

**Returns:** `(passage: str, grammar_ids: list[int])`

---

## Part 4 — Weight Decay

After a successful run, decay the weight of every sampled word and every
selected grammar so they appear less often in future runs.

### `decay_weights(words_conn, grammar_conn, word_ids, grammar_ids)`

```sql
UPDATE words   SET weight = weight * 0.8 WHERE id = ?
UPDATE grammar SET weight = weight * 0.8 WHERE id = ?
```

- `DECAY_RATE = 0.8` constant at the top of the script (easy to tune).
- Both `weight` columns are `REAL` — no integer truncation.
- No floor: weights approach 0 asymptotically, so items are never permanently
  excluded but become increasingly unlikely after repeated use.
- Both connections are committed after all updates.

### Decay table (starting weight = 1.0)

| Uses | Weight  | Relative probability vs fresh item |
|------|---------|-------------------------------------|
| 0    | 1.0     | 1×                                  |
| 1    | 0.8     | 0.8×                                |
| 2    | 0.64    | 0.64×                               |
| 5    | 0.328   | ~1/3×                               |
| 10   | ~0.107  | ~1/9×                               |
| 20   | ~0.012  | ~1/80×                              |

---

## File Changes

| File | Change |
|------|--------|
| `generate_passage.py` | Full upgrade — new sampling, create_topic, generate_with_grammar, decay_weights functions |
| `plan/random.md` | This document |

## Unchanged

- `evaluate()` and `regenerate()` — 3-step generate/evaluate/regenerate loop kept as-is
- `gram-vocab-scale.json` — CEFR distributions and reading profiles unchanged

## DB changes

- `words.db` / `grammar.db` — `weight` column migrated from `INTEGER` to `REAL DEFAULT 1.0`
