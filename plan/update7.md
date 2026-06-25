# Update 7 — Persistent explanation sessions (replace the chat widget)

## Goal

Replace the floating "Tutor Chat" widget with a **persistent explanation session
system** living in the right-hand panel. Every word/sentence explanation becomes a
self-contained session (a mini-chat) the user can keep asking follow-ups in.
Sessions persist as **tabs**, are restored on click, and are **reused** instead of
re-fetched when the same selection is explained again.

Four concrete requirements from the draft:

1. **Explanation sessions** — each Explain action opens a session that behaves like
   an independent mini-chat with its own preserved follow-up history.
2. **Simplified sentence explanation** — for non-word selections, output only two
   sections: **Translation** and **Grammar Explanation**. No vocab/word breakdown.
3. **Persistent tabs** — sessions don't vanish; they become tabs. Clicking a tab
   restores that session's full card + conversation.
4. **Session reuse** — before creating a session, check if the same word/sentence
   already has one; if so, reopen its tab with **no API call**.

## Current state (for reference)

- `frontend/reader.html`
  - Right panel = single explanation view: `#exp_idle` / `#exp_loading` /
    `#exp_content` (lines ~104–120).
  - Selection popup has Boost / Explain / Listen / **Chat** buttons (~124–159).
  - Floating chat: `#chat_widget` + `#chat_fab` (~164–181); JS `triggerChat`,
    `toggleChat`, `sendChat`, `appendChat`, `chatHistory` (~830–879).
  - `triggerExplain()` (~513) fetches `/api/explain` and `renderExplanation()`
    (~532) draws word (rich, update 6) or non-word (4-section) output.
- `api/routes/explain.py` — word branch = rich schema; **else branch** (phrase &
  sentence) returns `{vietnamese, contextual_meaning, grammar_structure, patterns,
  components}` → to be reduced to two fields.
- `api/routes/chat.py` — `POST /api/chat` `{messages, passage, selection}`, model
  `gpt-5.5`. Reused (extended) as the follow-up endpoint.

## Data model (frontend)

In-memory store, one set per open passage (the page is per-slug already):

```js
let sessions = [];   // ordered list of tabs
let activeId = null;

// session = {
//   id:      number,            // unique (counter)
//   key:     string,            // normalized dedupe key, see below
//   type:    "word" | "sentence",
//   title:   string,            // tab label (headword, or truncated sentence)
//   data:    object,            // structured explanation JSON from /api/explain
//   sentence:string,            // containing sentence (context for follow-ups)
//   history: [{role, content}], // follow-up turns ONLY (card is not a turn)
// }
```

**Dedupe key** (`key`): `type + "|" + normalize(selection)` where `normalize` =
lowercase, trim, collapse internal whitespace. Computed from the raw selection so
reuse is decided *before* any API call. "word" vs "sentence" mirrors the existing
`word_count === 1` split.

**Persistence (optional, nice-to-have):** mirror `sessions` to
`localStorage["exp_sessions_" + slug]` so tabs survive reload, consistent with how
QA state is already persisted per slug. Core requirement works in-memory; treat
persistence as a follow-on if time allows.

## Backend changes

### 1. `api/routes/explain.py` — simplify the non-word branch

Replace the `else` (phrase/sentence) schema with exactly two fields:

```json
{
  "type": "sentence",
  "text": "...",
  "translation": "...(natural, accurate Vietnamese translation of the whole sentence)",
  "grammar": "...(clear explanation of sentence structure, grammatical patterns, and any important constructions)"
}
```

- Applies to **both** phrase and sentence selections (anything not a single word);
  keep the existing `mode` computation but collapse phrase/sentence output to this
  shape. `type` can stay `"phrase"`/`"sentence"` — the frontend only branches on
  word vs non-word.
- Drop `contextual_meaning`, `patterns`, `components`.
- Word branch (update 6 rich schema) is unchanged.

### 2. `api/routes/chat.py` — follow-up endpoint for a session

Extend `ChatRequest` with the explanation context so follow-ups are grounded:

```python
class ChatRequest(BaseModel):
    messages: list[ChatMessage]
    passage: str = ""
    selection: str = ""
    explanation: str = ""   # serialized original explanation (JSON or text)
```

System prompt additions: keep the existing Vietnamese-tutor framing + passage, and
append the selected text and the original explanation, e.g.:

```
The learner is asking follow-up questions about this explanation.
SELECTED: "<selection>"
ORIGINAL EXPLANATION:
<explanation>
```

`messages` carries only the follow-up turns (the structured card is represented via
the `explanation` context, not as a chat message). Keep model `gpt-5.5`. Endpoint
path can stay `/api/chat` (semantics now "session follow-up").

## Frontend changes — `frontend/reader.html`

### A. Remove the old chat

- Delete the **Chat** button from `#sel_popup`.
- Delete `#chat_widget` and `#chat_fab` markup.
- Delete `chatHistory`, `triggerChat`, `toggleChat`, `sendChat`, `appendChat`.
- Remove the `#chat_widget` reference in the mouseup selection guard (line ~453);
  keep excluding `input, textarea, #sel_popup` and add the new follow-up input
  (`#exp_followup`) to the exclusion list so selecting inside it doesn't pop the
  toolbar.

### B. Restructure the right panel into tabs + body + input

```
<div class="panel flex-1 bg-gray-50">
  <div id="exp_tabs" class="hidden shrink-0 flex items-stretch overflow-x-auto
       border-b border-gray-200 bg-white"></div>      <!-- tab strip -->
  <div class="flex-1 overflow-y-auto">
    <div id="exp_idle">…existing placeholder…</div>
    <div id="exp_loading" class="hidden">…spinner…</div>
    <div id="exp_content" class="hidden p-5"></div>     <!-- card + follow-up thread -->
  </div>
  <form id="exp_followup" class="hidden shrink-0 p-2 border-t border-gray-100
        flex gap-2" onsubmit="sendFollowup(event)">
    <input id="exp_followup_input" … placeholder="Hỏi thêm về mục này…">
    <button>→</button>
  </form>
</div>
```

The panel keeps its `panel` flex-column class so tabs/input stay pinned and the
middle scrolls.

### C. Session lifecycle JS

- **`triggerExplain()`** (rewrite):
  1. Compute `key` from `currentSel` + word/non-word type.
  2. If a session with that `key` exists → `activateSession(id)` and return
     (no fetch). *(Req 4)*
  3. Else show loading, `POST /api/explain` (existing body incl. `sentence`),
     then `createSession(...)` and `activateSession(...)`.
- **`createSession(type, key, data)`** → push to `sessions`, build `title`
  (word: `data.headword || currentSel`; sentence: truncate selection to ~30 chars),
  `history: []`, store `sentence: currentContext`.
- **`activateSession(id)`** → set `activeId`, `renderTabs()`, `renderSession()`,
  show `#exp_content` + `#exp_followup`, focus input.
- **`closeSession(id)`** → remove from `sessions`; if it was active, activate the
  previous/next remaining tab, or go idle (`showExpState("idle")`, hide tabs +
  follow-up) when none remain.
- **`renderTabs()`** → render `#exp_tabs`; each tab shows title + a `×` close
  control (`closeSession`), active tab visually highlighted; hide the strip when
  `sessions` is empty.

### D. Rendering a session

`renderSession()` draws into `#exp_content`:

1. **Structured card** (reuse current markup):
   - word → the update-6 rich card (header/IPA/POS/CEFR/audio, contextual sentence
     with highlight, optional meaning-note, synonyms).
   - non-word → **two sections only**: Translation + Grammar Explanation (drop the
     old contextual/patterns/components fields).
2. **Follow-up thread** — render `session.history` as chat bubbles (reuse the old
   bubble styling from `appendChat`, now scoped to the session content), below the
   card.

### E. Follow-up flow

- **`sendFollowup(event)`**:
  1. Read input; ignore empty. Append `{role:"user", content}` to the active
     session's `history`; re-render thread; clear input.
  2. `POST /api/chat` with `messages: history`, `passage`, `selection`, and
     `explanation: JSON.stringify(session.data)`.
  3. Append `{role:"assistant", content: reply}`; re-render. Show a transient "…"
     bubble while awaiting, like the old chat.
  4. Persist sessions (if localStorage mirroring is enabled).

## Edge cases / notes

- **Loading vs tabs:** while a new session's `/api/explain` is in flight, show
  `#exp_loading` in the body; only create the tab on success. On error, surface the
  existing error state and create no tab.
- **Reuse precision:** dedupe is on the *surface* selection, not the lemma (lemma
  isn't known pre-fetch). Selecting "running" then "ran" yields two sessions — an
  acceptable simplification; note it.
- **Sentence boundary** for `currentContext` already exists (`sentenceAround`);
  follow-ups reuse it as context for word sessions.
- **Tab overflow:** many tabs → horizontal scroll on `#exp_tabs`
  (`overflow-x-auto`). No max-count eviction in scope (could cap later).
- **Selection inside the panel:** follow-up input must be in the mouseup exclusion
  list so typing/selecting there doesn't trigger the Boost/Explain popup.

## Test plan

1. `uvicorn api.main:app --reload`, open a passage.
2. Select a word → a tab opens with the rich card; select a second word → second
   tab; both clickable, content restored on switch. *(Req 1, 3)*
3. Re-select the first word → existing tab reactivates with **no network call**
   (verify in devtools). *(Req 4)*
4. In a session, ask a follow-up → reply appears as a bubble; switch tabs and back
   → the follow-up history is intact. *(Req 1)*
5. Select a full sentence → card shows **only** Translation + Grammar Explanation.
   *(Req 2)*
6. Close a tab → it disappears; closing the active tab activates a neighbor or
   returns to idle when none remain.
7. Confirm the old floating chat widget/FAB and the popup Chat button are gone.

## Out of scope

- Server-side session storage / cross-device sync (sessions are client-side).
- Streaming follow-up replies.
- Tab reordering, pinning, or eviction policy.
- Changes to the word (update-6) rich schema.
