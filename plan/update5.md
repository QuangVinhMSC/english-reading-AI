# Update 5 — Per-Word Actions, Persistent Reader Tab, Chat Box, Smarter Questions

## Overview

Six independent improvements to the reader experience and question pipeline:

1. **Actions work everywhere in the reader** — Boost / Explain / Listen / Chat work on text
   selected *anywhere* in the reader tab (passage, questions, grammar panel, explanation
   panel), not only inside the passage. The interaction method is unchanged — still
   select-then-popup; only the area where the popup is allowed grows.
2. **Persistent Reader tab** — the open passage lives in a closable nav tab that survives
   switching to Generate / Library / Stats.
3. **No `main_idea` + `author_purpose` overlap** — a passage gets at most one of the two.
4. **Bold the tested words** — words whose meaning is asked in `vocabulary_in_context`
   questions are rendered **bold** in the passage.
5. **Chat box** — a GPT-backed chat widget docked bottom-right of the reader, seeded from
   the current selection, opened via a new **Chat** button in the selection popup.
6. **Paraphrased questions + boost from question text** — questions must paraphrase the
   passage (not copy it), and any word inside a question can be boosted. (Decay stays
   automatic — ×0.8 at generation time — there is no manual decay action.)

Each section below is self-contained and can be implemented / shipped independently.

---

## Requirement 1 — Actions available everywhere in the reader (not just the passage)

### Problem
The selection popup only appears for selections **inside `#p_text`** — the `mouseup`
handler bails out unless `passageEl.contains(sel.anchorNode)` (`reader.html:414-416`).
So Boost / Explain / Listen cannot be used on words in the **questions**, the **grammar
explanations**, the **explanation panel**, or anywhere else in the reader tab.

### Approach
**Keep the existing interaction exactly as is** — the user still selects text and the popup
appears. The only change is *scope*: accept selections anywhere inside the reader's
three-panel container, excluding form fields (the answer `<input>`s), the chat widget, and
the popup itself. No click-to-select, no tokenization — the same method that exists today,
just allowed across more of the page.

### Frontend change (`frontend/reader.html`)

1. Tag the existing three-panel wrapper as the allowed scope. Add `id="reader_scope"` to
   the panels container (`<div class="flex flex-1 min-h-0 overflow-hidden">`, `reader.html:28`).

2. Replace the passage-only guard inside the `mouseup` handler:

```javascript
// before:
//   const passageEl = document.getElementById("p_text");
//   if (!passageEl.contains(sel.anchorNode)) { hidePopup(); return; }

// after:
const scope = document.getElementById("reader_scope");
const node  = sel.anchorNode;
const el    = node.nodeType === 1 ? node : node.parentElement;
if (!scope.contains(node) ||
    (el && el.closest("input, textarea, #chat_widget, #sel_popup"))) {
  hidePopup(); return;
}
```

- Everything else in the handler stays: `currentSel`, the single-word Boost toggle
  (`reader.html:421-424`), popup positioning, viewport nudging.
- The popup buttons are unchanged. Boost stays single-word-only; Explain / Listen / Chat
  work on word / phrase / sentence.

### Note on which actions make sense where
Boost (and Decay, Req 6) only hit the English vocab DBs, so selecting Vietnamese text in
the explanation panel just yields a harmless "not in vocab" toast. Explain / Listen / Chat
work on any selected text.

### Acceptance
- Selecting a word in a **question**, a **grammar explanation**, or the **explanation
  panel** shows the same popup with Explain / Listen / Chat (and Boost for single words).
- Selecting text inside an answer `<input>` does **not** trigger the popup.
- Passage selection behaves exactly as before — method unchanged.

---

## Requirement 2 — Persistent, closable Reader tab

### Problem
The app is multi-page (`/`, `/passages`, `/stats`, `/reader/{slug}` are separate HTML
documents with full reloads). There is no concept of a tab; opening a passage and then
clicking **Library** loses the reading context — coming back means re-finding the passage.

### Approach
Keep the currently-open passage in `localStorage` and render a **Reader** chip in the nav
of *every* page. Because navigation is full-page, the chip is reconstructed from
`localStorage` on each load, giving the illusion of a persistent tab that survives tab
switches. The chip links to `/reader/{slug}`; an `×` clears it.

`localStorage` key:

```json
// key: "open_reader"
{ "slug": "lv2_lv2_media_...", "topic": "The Impact Of Digital Media..." }
```

### Shared nav snippet (add to all four pages' `<nav>`)

```html
<span id="reader_tab_slot" class="contents"></span>
```

Add to `frontend/app.js` (loaded by every page) a function that renders it:

```javascript
function renderReaderTab() {
  const slot = document.getElementById("reader_tab_slot");
  if (!slot) return;
  const open = JSON.parse(localStorage.getItem("open_reader") || "null");
  if (!open) { slot.innerHTML = ""; return; }
  const active = location.pathname === `/reader/${open.slug}`;
  slot.innerHTML = `
    <span class="mx-1 text-gray-200">|</span>
    <span class="inline-flex items-center gap-1.5 text-sm rounded-md px-2 py-0.5
      ${active ? "bg-blue-50 text-blue-700" : "text-gray-500 hover:text-gray-800"}">
      <a href="/reader/${open.slug}" class="truncate max-w-[12rem]">📖 ${open.topic}</a>
      <button onclick="closeReaderTab(event)" class="text-gray-400 hover:text-red-500">✕</button>
    </span>`;
}
function closeReaderTab(e) {
  e.preventDefault(); e.stopPropagation();
  localStorage.removeItem("open_reader");
  if (location.pathname.startsWith("/reader/")) location.href = "/passages";
  else renderReaderTab();
}
document.addEventListener("DOMContentLoaded", renderReaderTab);
```

- **Set it** when a reader page loads: in `reader.html`'s `loadPassage()`, after fetching
  `data`, write `localStorage.setItem("open_reader", JSON.stringify({slug, topic: data.topic}))`.
- Opening a *different* passage overwrites the chip (only one reader tab at a time — keeps
  scope small; multi-tab can be a later update).

### Files
| File | Change |
|---|---|
| `frontend/app.js` | add `renderReaderTab()`, `closeReaderTab()`, DOMContentLoaded hook |
| `frontend/index.html`, `passages.html`, `stats.html`, `reader.html` | add `#reader_tab_slot` to nav |
| `frontend/reader.html` | persist `open_reader` in `loadPassage()` |

### Acceptance
- Open a passage → a 📖 chip appears in the nav on every page.
- Switch to Library / Generate / Stats → chip persists; clicking it reopens the passage.
- `×` removes the chip everywhere; if pressed while in the reader, redirects to Library.

---

## Requirement 3 — `main_idea` excludes `author_purpose`

### Problem
`main_idea` and `author_purpose` overlap heavily; a single short passage shouldn't be
tested on both.

### Backend change (`api/routes/questions.py`, `_generate_questions` prompt)

Add an explicit rule to the prompt (after the existing "Rules:" block):

```
- Mutual exclusion: include AT MOST ONE of {main_idea, author_purpose} in the whole set.
  Prefer main_idea for descriptive/expository passages and author_purpose for
  argumentative/persuasive ones. Never include both.
```

As a defensive guard (LLM may still slip), drop the duplicate after parsing in
`_generate_questions`:

```python
def _dedupe_main_purpose(data: dict) -> dict:
    seen = False
    kept = []
    for q in data.get("questions", []):
        if q.get("type") in ("main_idea", "author_purpose"):
            if seen:
                continue
            seen = True
        kept.append(q)
    # renumber so ids stay 1..n contiguous
    for i, q in enumerate(kept, 1):
        q["id"] = i
    data["questions"] = kept
    return data
```

Call it on the parsed result before returning. Note: this can reduce the count below `n`;
acceptable, and simpler than re-prompting.

### Acceptance
- Generated `*.questions.json` never contains both a `main_idea` and an `author_purpose`
  question.

---

## Requirement 4 — Bold the words whose meaning is tested

### Problem
`vocabulary_in_context` questions ask the meaning of a specific word, but the reader gives
no visual cue which word in the passage is the target.

### Backend change (`api/routes/questions.py`)
Add a `target_word` field to the question schema, required for `vocabulary_in_context`
(and `reference`, optionally). Update the prompt JSON shape and rules:

```
- For vocabulary_in_context questions, add "target_word": the exact single word from the
  passage whose meaning is being tested (verbatim, lowercase base form not required —
  copy it as it appears).
```

```json
{ "id": 1, "type": "vocabulary_in_context", "question": "...", "target_word": "ascending", ... }
```

### Frontend change (`frontend/reader.html`)
Since Req 1 no longer tokenizes the passage, bold the target words by wrapping their
occurrences in `<strong>` via a per-paragraph `innerHTML` replace (whole-word,
case-insensitive):

```javascript
function highlightTestedWords() {
  const targets = questions.filter(q => q.target_word).map(q => q.target_word);
  if (!targets.length) return;
  const re = new RegExp(`\\b(${targets.map(escapeRe).join("|")})\\b`, "gi");
  document.querySelectorAll("#p_text p").forEach(p => {
    p.innerHTML = p.innerHTML.replace(re,
      m => `<strong class="font-bold text-gray-900">${m}</strong>`);
  });
}
function escapeRe(s){ return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); }
```

- `\b…\b` restricts to whole words; the existing `A.`/`B.` letter spans aren't matched, so
  they survive untouched. The inline `<strong>` doesn't interfere with text selection
  (Req 1).
- Call `highlightTestedWords()` once both the passage DOM and `questions` exist. Since both
  load from `init`, either `await loadPassage()` before `loadQuestions()`, or gate it on a
  small "both loaded" flag, then call it at the end of `loadQuestions`.

### Acceptance
- The exact word a `vocabulary_in_context` question asks about is bold in the passage.
- Bolding survives `resetQuiz` (it doesn't rebuild the passage DOM).

---

## Requirement 5 — Chat box in the reader

### Problem
There is no free-form way to ask follow-up questions ("why is this sentence in passive
voice?", "give me 3 synonyms"). Explain is one-shot and structured.

### New backend endpoint (`api/routes/chat.py`, registered in `api/main.py`)

```python
class ChatMessage(BaseModel):
    role: str   # "user" | "assistant"
    content: str

class ChatRequest(BaseModel):
    messages: list[ChatMessage]
    passage: str = ""
    selection: str = ""

@router.post("/chat")
async def chat(req: ChatRequest):
    system = (
        "You are a friendly English tutor for a Vietnamese IELTS learner. "
        "Answer in Vietnamese unless asked otherwise. Be concise. "
        "Use the passage as shared context.\n\n"
        f"PASSAGE:\n{req.passage[:4000]}"
        + (f"\n\nLEARNER SELECTED: \"{req.selection}\"" if req.selection else "")
    )
    msgs = [{"role": "system", "content": system}] + [m.model_dump() for m in req.messages]
    resp = client.chat.completions.create(
        model="gpt-5.5", messages=msgs,
    )
    return {"reply": resp.choices[0].message.content}
```

- `gpt-5.5` is the chat model; conversation history is sent each turn (stateless server,
  history held in the browser). Note: gpt-5.5 only supports the default temperature, so the
  `temperature` param is omitted.
- Register: `app.include_router(chat.router, prefix="/api")` in `api/main.py`.

### Selection popup — add Chat button (`frontend/reader.html`)
Add a fourth button to `#sel_popup`, after Listen (visible for any selection):

```html
<button id="chat_btn" onclick="triggerChat()"
  class="flex items-center gap-1.5 px-3 py-1.5 text-white text-xs font-medium hover:bg-gray-700 rounded-md transition-colors">
  <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
    <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2"
      d="M8 10h.01M12 10h.01M16 10h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0zM3 12c0 1.6.4 3.1 1.1 4.4L3 21l4.6-1.1A9 9 0 0021 12"/>
  </svg>
  Chat
</button>
```

### Chat widget (docked bottom-right of the reader)
A collapsible panel, separate from the bottom-left boost toast so they don't collide:

```html
<!-- Chat widget -->
<div id="chat_widget" class="hidden fixed bottom-6 right-6 z-50 w-80 max-h-[60vh] flex flex-col
     bg-white rounded-xl shadow-2xl border border-gray-200">
  <div class="flex items-center justify-between px-3 py-2 border-b border-gray-100">
    <span class="text-sm font-semibold text-gray-700">💬 Tutor Chat</span>
    <button onclick="toggleChat(false)" class="text-gray-400 hover:text-gray-600">—</button>
  </div>
  <div id="chat_log" class="flex-1 overflow-y-auto p-3 space-y-2 text-sm"></div>
  <form id="chat_form" class="p-2 border-t border-gray-100 flex gap-2" onsubmit="sendChat(event)">
    <input id="chat_input" class="flex-1 border border-gray-200 rounded-lg px-2 py-1 text-sm
      focus:outline-none focus:border-blue-400" placeholder="Hỏi gì đó…" />
    <button class="px-3 bg-blue-600 text-white rounded-lg text-sm">→</button>
  </form>
</div>
<!-- Floating launcher (when widget hidden) -->
<button id="chat_fab" onclick="toggleChat(true)"
  class="fixed bottom-6 right-6 z-40 w-12 h-12 rounded-full bg-blue-600 text-white shadow-lg
  hover:bg-blue-700 flex items-center justify-center text-xl">💬</button>
```

### Chat JS (`frontend/reader.html`)

```javascript
let chatHistory = [];   // [{role, content}]

function triggerChat() {
  hidePopup();
  toggleChat(true);
  // seed the input with the selection but let the user edit/send
  const input = document.getElementById("chat_input");
  input.value = currentSel ? `Giải thích: "${currentSel}"` : "";
  input.focus();
}

function toggleChat(show) {
  document.getElementById("chat_widget").classList.toggle("hidden", !show);
  document.getElementById("chat_fab").classList.toggle("hidden", show);
}

async function sendChat(e) {
  e.preventDefault();
  const input = document.getElementById("chat_input");
  const text = input.value.trim();
  if (!text) return;
  input.value = "";
  appendChat("user", text);
  chatHistory.push({ role: "user", content: text });
  const typing = appendChat("assistant", "…");
  try {
    const data = await fetch("/api/chat", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ messages: chatHistory, passage: passageText, selection: currentSel }),
    }).then(r => r.json());
    typing.textContent = data.reply;
    chatHistory.push({ role: "assistant", content: data.reply });
  } catch { typing.textContent = "⚠️ Lỗi kết nối."; }
}

function appendChat(role, text) {
  const log = document.getElementById("chat_log");
  const bubble = document.createElement("div");
  bubble.className = role === "user"
    ? "ml-auto max-w-[85%] bg-blue-600 text-white rounded-lg px-2.5 py-1.5"
    : "mr-auto max-w-[85%] bg-gray-100 text-gray-800 rounded-lg px-2.5 py-1.5 whitespace-pre-wrap";
  bubble.textContent = text;
  log.appendChild(bubble);
  log.scrollTop = log.scrollHeight;
  return bubble;
}
```

- Chat history is per-page-load (not persisted) — keeps scope small. Optionally persist to
  `localStorage` under `chat_${slug}` in a later pass.

### Files
| File | Change |
|---|---|
| `api/routes/chat.py` | **new** — `POST /api/chat` |
| `api/main.py` | register chat router |
| `frontend/reader.html` | Chat popup button, chat widget + FAB, chat JS |

### Acceptance
- A **Chat** button appears in the selection popup for any selection.
- Clicking it opens the bottom-right widget seeded with the selection text.
- Sending a message returns a GPT reply that is aware of the passage; conversation continues.

---

## Requirement 6 — Paraphrased questions + boost/decay from question text

### 6a. Paraphrase, don't copy
Add to the `_generate_questions` prompt rules:

```
- Paraphrase: question stems and MCQ options must paraphrase the passage's wording, not
  copy phrases verbatim. The "quote" field is the ONLY place where verbatim passage text
  belongs. Re-express ideas with different vocabulary and sentence structure so the task
  tests comprehension, not word-matching.
```

(For `sentence_completion` / `short_answer`, the *answer* may still be passage words — that
is the task design — but the *stem* should be reworded.)

### 6b. Boost any word in a question (decay stays automatic)
Decay is **not** a manual action — it continues to run automatically (×0.8 at generation
time, unchanged). The only requirement here is that **Boost** works on words in questions.

**Question text is already selectable** — Req 1 widened the popup to the whole reader, so
highlighting a word inside a question already shows the action bar with the existing
**Boost** button. No new endpoint or button is needed.

### Files
| File | Change |
|---|---|
| `frontend/reader.html` | (none beyond Req 1 — Boost already available reader-wide) |
| `api/routes/questions.py` | add paraphrase rule to prompt |

### Acceptance
- New `*.questions.json` stems read as paraphrases, not copied passage phrases.
- Selecting a single word inside a question shows the **Boost** button; it hits the DB and
  toasts the result. No Decay button appears.

---

## Consolidated File-Change Summary

| File | Reqs | Change |
|---|---|---|
| `frontend/reader.html` | 1,2,4,5,6 | widen selection scope to whole reader (`#reader_scope`); persist open_reader; bold tested words; Chat button + widget |
| `frontend/app.js` | 2 | `renderReaderTab()`, `closeReaderTab()` |
| `frontend/index.html`, `passages.html`, `stats.html` | 2 | add `#reader_tab_slot` to nav |
| `api/routes/questions.py` | 3,4,6a | mutual-exclusion rule + `_dedupe_main_purpose`; `target_word` field; paraphrase rule |
| `api/routes/chat.py` | 5 | **new** `POST /api/chat` |
| `api/main.py` | 5 | register chat router |

## Suggested Implementation Order
1. **Req 3 + 4 + 6a** (questions.py prompt + dedupe + target_word) — backend only, regenerate
   one passage's questions to verify shape.
2. **Req 6b** (`/api/words/decay`) and **Req 5 backend** (`/api/chat`) — endpoints, smoke
   with `curl`.
3. **Req 1** (widen `mouseup` selection scope to `#reader_scope`) — small, and it's what
   makes acting on question/grammar words possible for Req 4 and 6.
4. **Req 4 frontend** (bold tested words), **Req 6b frontend** (Decay button).
5. **Req 5 frontend** (Chat button + widget).
6. **Req 2** (persistent Reader tab across all pages) — last, touches every page's nav.

## Open Decisions (sensible defaults chosen; flag if you disagree)
- **One reader tab at a time** (Req 2) — opening a new passage replaces the chip rather than
  stacking multiple tabs. Multi-tab is a larger change; deferred.
- **Chat model = `gpt-5.5`** (same model used for passage generation), replies in
  Vietnamese, history kept in-browser only (not persisted across reloads).
- **Decay is automatic only** (×0.8 at generation time, the pipeline's `DECAY_RATE`) — no
  manual decay action. Boost stays manual, cap 1.25.
- **`_dedupe_main_purpose` may yield fewer than `n` questions** rather than re-prompting.
