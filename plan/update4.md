# Update 4 — Inline Word Boost via Text Selection

## Overview

The post-reading Vocabulary Review table (Heavy / Boost buttons) is removed entirely.
Weight boosting is now done inline: the user highlights a single word in the passage
text and clicks **Boost** in the selection popup. Automatic decay (×0.8 at generation
time) is unchanged. Manual heavy-decay is removed.

---

## What Changes vs. What Stays

| Feature | Before (Update 3) | After (Update 4) |
|---|---|---|
| Automatic decay on generation | ×0.8 | ×0.8 — **unchanged** |
| Vocabulary Review table | shown after submission | **removed** |
| Heavy decay (×0.5) | button in table | **removed** |
| Boost (×1.25) | button in table | **highlight word in passage → popup** |
| Explain popup button | always | always — unchanged |
| Listen popup button | always | always — unchanged |
| Boost popup button | absent | **new — single word only** |

---

## API Changes

### New endpoint — boost a single word

```
POST /api/words/boost
```

Request body:

```json
{ "word": "ascending" }
```

**Logic:**

1. Lemmatize the input word (try verb → noun → adjective → adverb, same as
   `lemmatize()` in `generate_passage.py`). Collect both the original form and
   the base form as candidates.
2. Search `words.db` then `newwords.db` for a row matching either candidate
   (`SELECT id, word, weight FROM words WHERE word IN (?, ?)`).
3. If found: `UPDATE words SET weight = MIN(weight * 1.25, 1.25) WHERE id = ?`
   in the correct DB; commit.
4. Return result.

Response (found):

```json
{
  "found": true,
  "input":      "ascending",
  "base_form":  "ascend",
  "matched":    "ascend",
  "new_weight": 1.0,
  "db":         "words"
}
```

Response (not found):

```json
{
  "found": false,
  "input":     "xyz",
  "base_form": "xyz"
}
```

The weight cap is `1.25` — same rule as before. No lower floor.

### Removed from UI (endpoint kept for potential future use)

`POST /api/passages/{slug}/apply-decay` is no longer called from the reader.
The endpoint can remain in the backend but is not part of the UI flow.

---

## Reader UI Changes

### Selection popup — add Boost button

The existing popup (`#sel_popup`) has Explain and Listen buttons. Add a **Boost**
button as the first item:

```
┌─────────────────────────────────────────────────┐
│  [↑ Boost]  [💡 Explain]  [🔊 Listen]           │
└─────────────────────────────────────────────────┘
```

- The Boost button is **hidden** when the selection contains more than one word
  (`currentSel.split(/\s+/).length > 1`). It appears only for single-word selections.
- The `mouseup` handler already sets `currentSel`; add a one-liner to toggle the
  button's visibility based on word count.

**Boost button states:**

| State | Appearance |
|---|---|
| Default | dark ghost button, same style as Explain/Listen |
| Loading | spinner, button disabled |
| Success (found) | green bg, "✓ Boosted", auto-closes popup after 1 s |
| Not found | muted text "Not in vocab", auto-closes after 1.5 s |

### Vocabulary Review section — removed

Remove `<details id="vocab_section">` and its contents from `#qa_results`.

### JS to remove

The following are no longer needed and should be deleted:

- `vocabWords` variable
- `pendingDecay` variable
- `renderVocabSection()`
- `vocabRow()`
- `miniWeightBar()`
- `toggleDecay()`
- `applyDecay()`
- The vocab fetch branch inside `fetchGrammarAndVocab()`

### JS to update

Rename `fetchGrammarAndVocab()` → `fetchGrammar()` and remove the vocab fetch:

```javascript
function fetchGrammar() {
  fetch(`/api/passages/${slug}/grammar`).then(r => r.json())
    .then(data => { grammarPoints = data.grammar_points || []; renderGrammarSection(); })
    .catch(() => {});
}
```

All call sites (`submitAnswers`, `loadQuestions`) update accordingly.

### New JS — triggerBoost()

```javascript
async function triggerBoost() {
  const word = currentSel.trim();
  hidePopup();
  if (!word || word.split(/\s+/).length > 1) return;

  // Show brief feedback in a toast
  showBoostToast("boosting…");

  const data = await fetch("/api/words/boost", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ word }),
  }).then(r => r.json()).catch(() => null);

  if (!data) {
    showBoostToast("Error", "red"); return;
  }
  if (data.found) {
    showBoostToast(`↑ ${data.base_form} boosted`, "green");
  } else {
    showBoostToast(`"${word}" not in vocab`, "gray");
  }
}
```

### Toast for boost feedback

Reuse (or extend) the existing toast mechanism. The boost toast is small, appears at
the bottom-left of the passage panel, auto-dismisses after 2 s:

```
┌────────────────────────┐
│ ↑ ascend boosted       │   ← green
└────────────────────────┘
```

---

## Files to Change

| File | Change |
|---|---|
| `api/routes/passages.py` | add `POST /api/words/boost` (or new `api/routes/words.py`) |
| `api/main.py` | register new router if extracted to `words.py` |
| `frontend/reader.html` | add Boost button to popup; remove vocab section HTML; remove vocab JS; rename fetch function |

---

## Implementation Order

1. **`api/routes/passages.py`** — add `POST /api/words/boost` endpoint.
2. **`frontend/reader.html`**:
   a. Add Boost button to `#sel_popup` (hidden by default; shown on single-word select).
   b. Remove `<details id="vocab_section">` HTML block.
   c. Remove vocab variables and functions.
   d. Rename `fetchGrammarAndVocab` → `fetchGrammar`; remove vocab fetch.
   e. Add `triggerBoost()` and `showBoostToast()`.
   f. Update `mouseup` handler to show/hide Boost button based on word count.
