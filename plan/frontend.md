# Frontend Plan

## Goal

A web UI for the IELTS passage generator. Users configure a generation run, watch it progress step-by-step, read the final passage, and browse previously generated passages.

---

## Tech Stack

- **Backend API**: FastAPI (Python) — thin wrapper over the existing `generate_passage.py` pipeline
- **Frontend**: Vanilla HTML + JS (no build step) or lightweight Vue 3 (CDN)
- **Streaming**: Server-Sent Events (SSE) to push live pipeline progress to the browser
- **Storage**: existing `words.db`, `grammar.db`, `newwords.db`, `passages/` folder

---

## Pages / Views

### 1. Generate (`/`)

Main page. Two sections side by side:

**Left — Config panel**
- Grammar level selector: lv1 → lv5 (shows CEFR label e.g. "lv3 — B2")
- Vocabulary level selector: lv1 → lv5
- Word count input (default 500)
- Domain selector: "Random" (default) or pick one of the 20 domains
- Generate button

**Right — Live progress log**

Streams each pipeline step as it completes:

```
[1/9] Domain selected     : History (id=7)
[2/9] Candidates sampled  : 20 words (10 domain + 10 general)
[3/9] Topic created       : The Mysteries of Ancient Tombs
[4/9] Words selected      : 14 words
[5/9] Grammars sampled    : 5 candidates
[6/9] Draft generated     : 512 words
[7/9] Evaluation done
[8/9] Final passage ready : 498 words
[9/9] Saved → passages/lv5_lv5_history_...txt
```

After step 9, the final passage appears below the log, formatted with paragraph labels A–H.

---

### 2. Passage Library (`/passages`)

Grid or list of all `.txt` files in `passages/`. Each card shows:
- Filename parsed into: grammar level · vocab level · domain · topic
- Word count
- Click to open the passage reader view

**Passage reader** (modal or dedicated route `/passages/<slug>`):
- Full passage text, paragraphs labeled A–H
- Sidebar: grammar level, vocab level, domain, CEFR range badges

---

### 3. Database Stats (`/stats`) — optional / nice to have

Two small tables side by side:

| words.db | count | avg weight |
|---|---|---|
| by CEFR (A1–C2) | … | … |
| by Domain | … | … |

| grammar.db | count | avg weight |
|---|---|---|
| by CEFR | … | … |

"Reset weights" button → calls `POST /api/refresh-weights`.

---

## API Endpoints (FastAPI)

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/generate` (SSE) | Stream pipeline events; query params: `grammar_level`, `vocab_level`, `word_count`, `domain` |
| `GET` | `/api/passages` | List all saved passages (metadata only) |
| `GET` | `/api/passages/{slug}` | Return full passage text |
| `GET` | `/api/stats` | words.db + grammar.db summary |
| `POST` | `/api/refresh-weights` | Reset all weights to 1.0 |

---

## SSE Event Format

Each pipeline step emits one JSON event:

```
data: {"step": 3, "total": 9, "label": "Topic created", "detail": "The Mysteries of Ancient Tombs"}
```

Final step also includes:

```
data: {"step": 9, "total": 9, "label": "Saved", "detail": "...", "passage": "<full text>"}
```

---

## File Structure

```
english-reading/
├── api/
│   ├── main.py          # FastAPI app, mounts /api routes
│   └── routes/
│       ├── generate.py  # SSE generation endpoint
│       ├── passages.py  # passage library endpoints
│       └── stats.py     # DB stats + refresh-weights
├── frontend/
│   ├── index.html       # Generate page
│   ├── passages.html    # Library page
│   ├── stats.html       # Stats page
│   └── app.js           # Shared JS (SSE client, nav, fetch helpers)
└── generate_passage.py  # existing pipeline (refactored to accept callbacks)
```

---

## Refactor Required in `generate_passage.py`

`main()` currently prints to stdout. The API needs to hook into each step. Plan:

- Extract `main()` into `run_pipeline(config, on_step)` where `on_step(step, label, detail)` is a callback
- `api/routes/generate.py` passes an SSE-emitting callback
- CLI usage passes a `print`-based callback (backwards compatible)

---

## Implementation Order

1. Refactor `generate_passage.py` → `run_pipeline()` with callback
2. Build FastAPI app skeleton + SSE generate endpoint
3. Generate page (config panel + live log + passage display)
4. Passage library page
5. Stats page + refresh-weights button
