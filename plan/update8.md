# Update 8 — Google Drive data sync + durable per-passage state

## Context

The app currently stores all learning data **locally only**: `words.db`,
`grammar.db`, `newwords.db`, and the `passages/` folder live next to the exe
(`_internal/` in the onedir build), and quiz answers/scores live in the browser's
`localStorage`. Two problems follow:

1. Data isn't portable or backed up — reinstalling or moving machines loses
   everything.
2. Quiz answers/score "reset" on restart because they only ever lived in
   `localStorage` (and boosted words were never recorded per passage at all).

This update makes the user's data **live on their private Google Drive**, syncs it
to the local working copy, and moves answer/score/boosted-word state to durable
per-passage files that ride along with the sync.

### Decisions (confirmed with user)

- **Auth:** Google Drive has no username/password API, so we use **rclone with a
  one-time OAuth token** (rclone is already a project dependency). The
  "credentials file" is the rclone config holding that token. One-time browser
  consent is acceptable.
- **Single machine at a time** → no merge logic. **On startup: if Drive has data,
  pull Drive → local; otherwise upload local → Drive.** Drive is authoritative at
  startup; the local copy is the working set during the session.
- **Sync triggers:** only on **boost, decay, create-passage, admit-answers**, and
  each runs **in the background (no waiting)**.
- **`.env` IS included** in the synced set (user wants the API key to persist). It
  syncs to the user's **private** data folder — kept separate from the public
  distribution folder. (See security note.)

## Requirements → implementation map

| # | Draft requirement | Approach |
|---|---|---|
| 1 | Save the 3 DBs + `passages/` on Drive | rclone copy to `appdrive:IELTS-Reading-data/` |
| 2 | A credentials file the program uses to connect | rclone config file (OAuth token) + one-time setup helper |
| 3 | On start, synchronize Drive ↔ local `_internal` | startup pull/push (see below) |
| 4 | First run (no Drive data) → upload local, seed Drive | startup branch |
| 5 | decay/boost/create trigger sync | background push after each action (+ admit-answers) |
| 6 | Remove the reset-weights button | delete button + JS + endpoint |
| 7 | Show boosted-word list per passage in the reader | per-passage state file + reader UI |
| 8 | Keep answers/score/boosted state across restart | move state from localStorage → server-side per-passage files |

## New module: `drive_sync.py` (project root)

Lives at root so both `exe/launcher.py` and the `api` package can import it
(`BASE = Path(__file__).parent`, matching `generate_passage.py`).

Config:
- `RCLONE = ` bundled `rclone.exe` path (next to exe in the bundle; fall back to
  `rclone` on PATH for dev).
- `CONFIG_FILE = BASE / "drive_config.conf"` — the rclone config (credentials).
- `REMOTE = "appdrive:IELTS-Reading-data"` — **separate** from the public
  `gdrive:IELTS-Reading-app/` share folder used for the distributable zip.
- `SYNCED = ["words.db", "grammar.db", "newwords.db", ".env", "passages"]`.

Functions (all shell out to rclone via `subprocess`, each wrapped in try/except so
a missing/unconfigured rclone never breaks the app):
- `configured() -> bool` — rclone binary + `drive_config.conf` both exist.
- `drive_has_data() -> bool` — `rclone lsf REMOTE` (with `--config CONFIG_FILE`)
  lists at least one of the DB files.
- `pull()` — for each item: `rclone copy REMOTE/<item> BASE` (Drive → local).
- `push()` — for each item: `rclone copy BASE/<item> REMOTE/<item>` (local → Drive).
  Use **`copy`, not `sync`**, so a hiccup can never delete user data.
- `startup_sync()` — `if not configured(): return`; `elif drive_has_data(): pull()`
  `else: push()`.
- `trigger_sync()` — **debounced background push.** A module-level
  `threading.Timer` (e.g. 3s) that resets on each call so a burst of boosts
  coalesces into one push; the push runs on a daemon thread holding a lock. Returns
  immediately (non-blocking, requirement #5).

## Startup hook

Call `drive_sync.startup_sync()` from `api/main.py` in a FastAPI
`@app.on_event("startup")` handler (covers both `uvicorn` dev runs and the exe
launcher, which both import `api.main:app`). Blocking here is fine — it only runs
once and prints progress to the console. Guarded so failure → app still starts on
local data.

## Action-triggered sync (background)

Add `drive_sync.trigger_sync()` calls at the end of each mutating action:
- `api/routes/passages.py` → `boost_word`, `apply_decay`.
- `api/routes/questions.py` → `evaluate_answers` (admit answers; line ~56), after
  state is saved.
- `api/routes/generate.py` → in the pipeline thread `run()` success path (after
  `run_pipeline` returns), create-passage.

## Per-passage state files (requirements 7 & 8)

Replace browser-only quiz state with a server-side sidecar synced via `passages/`:

`passages/{slug}.state.json`:
```json
{
  "answers":  { "1": "B", "2": "Not Given" },
  "results":  { ...the graded result object from evaluate-answers... },
  "boosted_words": ["exacerbate", "monitor"]
}
```

New endpoints (add to `api/routes/passages.py`, with a `state_path(slug)` helper):
- `GET /api/passages/{slug}/state` → the JSON (or `{}` defaults if absent).
- `PUT /api/passages/{slug}/state` → write answers/results (called on answer change
  and after grading).
- Boosted words: extend `BoostRequest` with optional `slug`. When present,
  `boost_word` appends the matched base form (deduped) to that passage's
  `state.json` `boosted_words` **and** calls `trigger_sync()`.

`questions.py:evaluate_answers` also writes `results` into the state file (so score
survives restart), then `trigger_sync()`.

### Frontend — `frontend/reader.html`

- On load: `GET /api/passages/{slug}/state`; restore `userAnswers`, render results
  if `results` present, and render the boosted-words list. This **fixes the
  "answers empty on restart" bug** by sourcing state from the synced file instead
  of `localStorage`.
- On answer change / submit: `PUT` the state (debounced) instead of (or in addition
  to) the old `localStorage.setItem`. The `QA_ANS_KEY`/`QA_RES_KEY` localStorage
  writes can stay as a fast cache but are no longer the source of truth.
- `triggerBoost()` (~line 744): include `slug` in the `/api/words/boost` body; on
  success, update and re-render the boosted-words list locally.
- **Boosted-words UI:** add a small section in the reader (e.g. a chip list under
  the passage title badges in the left panel, `#boosted_words`) showing
  `state.boosted_words`, updated live when a word is boosted.

## Remove reset-weights (requirement 6)

- `frontend/stats.html` — delete the `#reset_btn` button (~line 25) and the
  `resetWeights()` function (~line 221).
- `api/routes/stats.py` — delete the `POST /api/refresh-weights` endpoint (~line
  90). The standalone `refresh_weights.py` CLI stays for manual/dev resets.

## Packaging — `exe/app.spec` & setup

- **Bundle `rclone.exe`** (add to `binaries`/`datas` at bundle root) so end users
  don't need rclone installed. Keep the existing `.env` bundling.
- Ship a **one-time setup helper** in `dist/`: `Setup-Drive.bat` that runs
  `rclone.exe --config _internal\drive_config.conf config create appdrive drive`
  (opens Google consent in the browser, writes the token into `drive_config.conf`).
  Document it in `exe/README.md`.
- `launcher.py` (optional nicety): if `drive_config.conf` is missing, print a clear
  "Drive sync not set up — run Setup-Drive.bat" line and continue local-only.

## Security note (.env on Drive)

The user explicitly wants `.env` (with the real `OPENAI_API_KEY`) synced so the key
persists. This is acceptable **only because** it is the user's own key going to
their own **private** `appdrive:IELTS-Reading-data/` folder. It MUST NOT be the
public `gdrive:IELTS-Reading-app/` distribution folder (which ships a placeholder
`.env`). Keeping the two Drive paths distinct is a hard requirement.

## Edge cases / risks

- **rclone missing/unconfigured:** every sync call is guarded; the app runs fully
  on local data and just skips sync.
- **First run:** Drive empty → `push()` seeds it from the bundled local data.
- **SQLite copy race:** `rclone copy` of a `.db` mid-write is a small risk for a
  single user; debounced push (3s after last action) makes it unlikely. Optional
  hardening: `PRAGMA wal_checkpoint` before push (note, not required).
- **`copy` vs `sync`:** using `copy` means deletions don't propagate (e.g. a
  passage deleted locally still lingers on Drive). Acceptable and safer; revisit
  only if deletion mirroring is needed.
- **Debounce window:** rapid boosts coalesce into one push — intended.

## Test plan

1. Dev run (`uvicorn api.main:app`) with rclone configured to a test remote:
   - Empty remote → startup uploads local DBs + passages + `.env`; verify with
     `rclone lsf appdrive:IELTS-Reading-data`.
   - Boost a word, decay, generate a passage, submit answers → each produces a
     background push (verify remote mtimes change; app never blocks).
2. Delete local `_internal` data, restart → startup pulls from Drive; passages and
   weights return.
3. Reader: complete a quiz, restart the app → answers + score still shown (state
   came from the synced file, not localStorage).
4. Boost two words in a passage → both appear in that passage's boosted-words list;
   reopen the passage later → list persists.
5. Stats page: confirm the Reset All Weights button is gone and `/api/refresh-
   weights` 404s.
6. Build the exe, run `Setup-Drive.bat` once (OAuth), confirm sync works from the
   packaged app.

## Out of scope

- Multi-machine concurrent use / conflict merging (single machine assumed).
- Real-time/continuous sync (only the four actions trigger it).
- Deletion mirroring on Drive (using additive `copy`).
- Encrypting `.env` at rest on Drive.
