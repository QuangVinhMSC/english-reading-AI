# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What This Project Does

An IELTS Academic Reading practice tool for Vietnamese learners. It generates passages at configurable CEFR levels (lv1–lv5, mapping to B1+–C1), then presents interactive Q&A, grammar explanations, rich word/phrase/sentence explanation, and translation evaluation — all via a local web UI.

The app is designed to run **fully without an API key**: every page works, and AI actions redirect the user to the **Config tab** instead of failing. The user's learning data can also live on their **private Google Drive** and be synced to the local working copy.

## Running the App

```powershell
# Start the server (from project root)
uvicorn api.main:app --reload

# Open http://localhost:8000
```

An `OPENAI_API_KEY` is **not required to start**. Set it either in a `.env` file at the project root or live, at runtime, in the Config tab (`/config`) — see [Config & Key Management](#config--key-management). The `.env` must be plain UTF-8 **without a BOM** (a BOM breaks `python-dotenv`).

## Key Commands

```powershell
# Generate a passage from CLI (uses settings at top of generate_passage.py)
python generate_passage.py

# Reset all word/grammar weights back to 1.0 (dev/manual only — the UI button was removed)
python refresh_weights.py

# Rebuild words.db from scratch (destructive — deletes existing DB)
# Requires olp-en-cefrj/A1-B2.csv and C1-C2.csv
python build_db.py
```

## Architecture

### Shared OpenAI Client (`openai_client.py`)

All AI calls go through a single live-reloadable client: `from openai_client import client`. Because a plain `OpenAI()` captures the key at construction, `client` is a lazy proxy that rebuilds the underlying client whenever `OPENAI_API_KEY` changes — so a key set in the Config tab (or pulled from Drive) takes effect **without restarting**. Helpers: `reload()` (re-read `.env`, override env), `key_ok()` (usable, non-placeholder `sk-…` key), `key_masked()` (e.g. `sk-…AB12`), `set_key(value)` (write `.env` BOM-free + reload).

### Per-Feature Model Selection (`model_config.py`)

Each AI feature has a *role* mapped to a model name, persisted to `model_config.json` and read at call time (Config-tab changes apply on the next request). Routes call `model_config.get("<role>")` instead of hardcoding model names. Roles and defaults:

| Role | Default | Used by |
|------|---------|---------|
| `passage` | `gpt-5.5` | passage generation steps (`generate_passage.py`) |
| `questions` | `gpt-4o` | comprehension question writing |
| `grading` | `gpt-4o-mini` | grading open-ended answers |
| `explain` | `gpt-4o` | word/phrase/sentence explanation |
| `grammar` | `gpt-4o` | grammar-structure explanation |
| `evaluate` | `gpt-4o` | Vietnamese-translation evaluation |
| `chat` | `gpt-5.5` | follow-up tutor chat |

(A couple of small internal helper calls in `generate_passage.py` still pin `gpt-4o-mini` directly.)

### Generation Pipeline (`generate_passage.py`)

`run_pipeline(config, on_step)` is the core function — 9 steps:

1. Pick domain (random or specified)
2. Sample candidate words from `words.db` weighted by CEFR distribution
3. Pick a topic and select relevant words (model: `passage` role)
4. Sample candidate grammar structures from `grammar.db`
5. Generate draft passage (returns JSON with `passage` + `grammar_ids`)
6. Evaluate the draft
7. Regenerate with improvements
8. Decay weights of used items by `DECAY_RATE=0.8`; classify and insert new words into `newwords.db`
9. Save passage as `passages/{grammar_lv}_{vocab_lv}_{domain}_{topic}.txt` + sidecar `.grammar.json`

The weight decay system ensures diversity — words/grammar used recently get lower sampling probability, naturally broadening coverage over time.

### FastAPI Backend (`api/`)

`api/main.py` mounts all routes under `/api`, serves the frontend, and adds:
- `GET /api/status` — current status message + `key_ok` (consumed by the status pill).
- `POST /api/heartbeat` + a **watchdog**: the page heartbeats every couple seconds; in a frozen (packaged) build, missing heartbeats mean the browser closed, so the process exits. Disabled under plain `uvicorn` dev runs.
- Startup hook: wires `drive_sync.status_hook`, runs on **local data only** (no auto-pull — all Drive interaction is explicit via Config).
- An `openai.AuthenticationError` handler returning `{ "error": ..., "need_key": true }` (503) so the frontend can redirect to `/config` instead of surfacing an error.

Routes:
- `generate.py` — `GET /api/generate` streams pipeline progress as SSE (background thread); triggers a Drive push on success.
- `passages.py` — list/get passages, scan vocab; **per-passage state** (`GET`/`PUT /api/passages/{slug}/state`); boost (`POST /api/words/boost`, accepts optional `slug` to record boosted words) / decay (`POST /api/passages/{slug}/apply-decay`). Mutations trigger a background Drive push.
- `questions.py` — generate/cache comprehension questions; `POST /api/passages/{slug}/evaluate-answers` (MCQ graded locally, text answers by the `grading` model). Writes results into the passage state file and triggers a Drive push.
- `grammar.py` — explain grammar structures in a passage, cached as `.grammar-explained.json`.
- `explain.py` — explain a selection. **Word** selections return a rich dictionary-style entry (headword/lemma, IPA, POS, CEFR, full-sentence EN/VI with highlighted target span, optional meaning-formation note, synonyms). **Phrase/sentence** selections return just two fields: `translation` + `grammar`.
- `evaluate.py` — evaluate a user's Vietnamese translation of a passage; auto-saves misunderstood words to `newwords.db`.
- `chat.py` — `POST /api/chat`, the follow-up endpoint backing explanation sessions (grounded with `passage`, `selection`, and the original `explanation`).
- `stats.py` — `compute_stats(base: Path)` powers `GET /api/stats?source=local|remote` (`remote` reads from `.drive_temp/`, used for the Drive comparison view). The old reset-weights endpoint was removed.
- `config.py` — Config tab + Drive setup (see below).

### Config & Key Management

`config.py` (mounted under `/api`) serves the Config tab and user-controlled Drive flow:
- `GET /api/config/state` → `{ key_ok, key_masked, drive_connected, drive_has_data, has_remote_env }`.
- `POST /api/config/key {key}` → write `.env` (BOM-free) + reload; activates immediately.
- `POST /api/config/key-from-drive` → read `OPENAI_API_KEY` from the pulled remote `.env` and activate.
- `GET`/`POST /api/config/models` → read/save per-feature model selections (`model_config`).
- Drive: `GET /api/drive/state`, `POST /api/drive/signin` (OAuth only, runs in a thread; frontend polls state), `GET /api/drive/has-data`, `POST /api/drive/pull-temp` (DBs only, for fast compare), `POST /api/drive/apply-remote` (full pull → replace local → reload key), `POST /api/drive/upload-initial` (seed an empty Drive).

### Google Drive Sync (`drive_sync.py`)

Mirrors the user's data to their **private** Drive folder `appdrive:IELTS-Reading-data/` (kept distinct from any public distribution folder). Auth is **rclone** with a one-time OAuth token stored in `drive_config.conf`; every rclone call is guarded so a missing/unconfigured rclone never breaks the app (it just runs local-only). Uses `rclone copy` (never `sync`) so a hiccup can't delete data.

- `SYNCED = ["words.db", "grammar.db", "newwords.db", ".env", "passages"]` (`.env` synced on purpose, only to the private folder, so the key persists).
- `connect()` OAuth; `configured()`, `drive_has_data()`, `remote_has_env()`; `push()` / `pull()` / `pull_to(dest, items)` (DB-only fast path via `--files-from`/`--no-traverse`); `apply_remote(src)` replaces local from a staged copy.
- `trigger_sync()` — **debounced (3s) background push** fired after boost/decay/create-passage/admit-answers; coalesces bursts; non-blocking.
- `.drive_temp/` is a staging area for the remote copy used by the comparison/sync flow (gitignored).

Sync is **explicit and replace-only** (no auto two-way sync, no merge, single machine assumed).

### Databases

Three SQLite databases, all at project root:

| File | Table | Key columns |
|------|-------|-------------|
| `words.db` | `words` | `id, word, pos, cefr, domain, weight` |
| `grammar.db` | `grammar` | `id, grammar, level, category, weight` |
| `newwords.db` | `words` | same schema as `words.db` — holds words discovered during generation/translation |

`weight` starts at `1.0` and decays by `0.8×` each time an item appears in a passage. Boosting sets `weight = MIN(weight × 1.25, 1.25)`.

### CEFR Level Configuration (`gram-vocab-scale.json`)

Maps each level (`lv1`–`lv5`) to CEFR bucket percentages for grammar and vocabulary sampling, plus a `reading_profile` that shapes the generation prompt (conceptual complexity, inferential load, information density, argument structure).

### Frontend (`frontend/`)

Vanilla JS + Tailwind CSS (CDN), no build step.

- `index.html` — passage generator with SSE progress stream
- `passages.html` — library of generated passages
- `reader.html` — three-panel reader: passage text | Q&A | explanation panel. The explanation panel uses **persistent sessions as tabs**: each Explain opens a session (rich card for words; translation + grammar for sentences) with its own follow-up chat thread; re-selecting the same text reopens its tab with no API call.
- `stats.html` — charts of word/grammar coverage by CEFR and domain
- `config.html` — the Config tab: API-key card (masked input, Confirm, load-from-Drive), per-feature model selection, and the Drive sign-in → compare (local vs remote, reusing the stats donuts/tables) → Sync/Upload flow.
- `app.js` — injects the **Config** nav link + **Sign in to Drive** button on every page; provides `apiFetch()` (redirects to `/config` on a `need_key` response) and `requireKey()` (guards AI actions before calling the API); hosts the shared stats renderers (`fillDonut`/`fillTable`/`weightBar`/`appearedBar`) used by both Stats and the Config comparison.

### Sidecar & Config Files

Each passage `slug.txt` can have:
- `slug.grammar.json` — `{slug, grammar_ids}` written at generation time
- `slug.grammar-explained.json` — cached grammar explanations (first `/api/passages/{slug}/grammar` call)
- `slug.questions.json` — cached questions (first `POST /api/passages/{slug}/questions`)
- `slug.state.json` — durable per-passage quiz state: `{ answers, results, boosted_words }` (survives restart, rides along with Drive sync)

Project-root state files: `model_config.json` (per-feature models), `drive_config.conf` (rclone OAuth token), `.drive_temp/` (Drive comparison staging).

### Passage Slug Format

`{grammar_lv}_{vocab_lv}_{domain}_{topic}` — e.g. `lv2_lv2_health_nutritional_benefits_of_undersea_foods`

`passages.py:parse_slug()` splits on `_` with `maxsplit=3` to recover the four components.

## Domain System

21 domains (1–20 subject domains + 21 = General). The same numbering is used in both `words.db` and the generation pipeline. Domain 21 (General) holds high-frequency cross-domain words.
