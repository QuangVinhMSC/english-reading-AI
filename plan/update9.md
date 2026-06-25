# Update 9 — Config tab, user-controlled Drive sync, key-less operation

## Context

Update 8 added Google Drive sync, and a follow-up made it a one-click **Connect
Drive** button that **auto-pulls and auto-applies** on sign-in. This update
replaces that "magic auto-sync" with a **deliberate, user-controlled flow** and a
dedicated **Config tab**:

- The app must open fast and be **fully usable without an API key**; AI actions
  send the user to Config instead of erroring.
- Signing in to Drive no longer auto-syncs. Instead the user **compares** local vs
  remote data and explicitly chooses **Sync** (replace local with Drive) or, for a
  first-time user, **Upload** (seed Drive).
- API key management moves into Config: a masked input with **Drive** (load the key
  from the pulled `.env`) and **Confirm** (activate the key) actions.

This supersedes parts of [update8.md](update8.md) (the auto-sync-on-connect
behavior) and builds on what already exists: `openai_client.py` (live-reloadable
key), `drive_sync.py` (`connect/pull/push/startup_sync`), `/api/status`,
`/api/drive/{state,connect}`, the status pill, and the stats visualizations.

## Requirements → design

### 1. Fast startup (<2s), usable without a key
- Already largely done: launcher starts the server immediately; no blocking sync.
- **Change:** remove the startup background auto-pull (update8 follow-up). On
  startup the app uses **local data only**; all Drive interaction is explicit via
  Config. Keep action-triggered background **push** (boost/decay/generate/answers)
  as ongoing backup once Drive is connected.

### 2. Behavior without an API key — redirect to Config, never fail
- `openai_client._key_looks_valid()` already exists. Surface it via
  `GET /api/config/state`.
- **Frontend guard:** before any AI action (generate, explain, questions, chat,
  translation eval) check `key_ok`; if false, `location.href = "/config"` instead
  of calling the API.
- **Backend safety net:** keep the `openai.AuthenticationError` handler but return
  `{ "error": "...", "need_key": true }` (status 200 or 409). A shared `apiFetch()`
  wrapper in `app.js` detects `need_key` and redirects to `/config`.
- The red key banner becomes a one-line "Set up your API key →" link to `/config`.

### 3. Google Drive sign-in → redirect to Config
- Rename/repurpose `POST /api/drive/connect` → **`POST /api/drive/signin`**: runs
  OAuth only (`drive_sync.connect()`), **no pull/push**. Returns when done.
- The nav button becomes **"Sign in to Drive"**. On success the frontend
  `location.href = "/config"`.

### 4. Config tab — API key management
New page `frontend/config.html` served at `/config` (route in `api/main.py`), with a
nav link injected by `app.js` (like the Drive button) on every page.

UI (top → bottom):
- **Status row:** Drive = Signed in / Not signed in; Key = Active / Not set.
- **API key card:**
  - Two buttons above the input: **Drive** and **Confirm**.
    - **Drive** — `POST /api/config/key-from-drive`: reads `OPENAI_API_KEY` from the
      pulled remote `.env` (the temp copy, see §5) and fills/activates it. Disabled
      when no remote `.env` exists (first-time, §6).
    - **Confirm** — `POST /api/config/key {key}`: writes the input value to local
      `.env` (BOM-free) and calls `openai_client.reload()` so it's active
      immediately. If Drive has **no** data, also triggers the initial upload (§6)
      so the key is part of the first backup.
  - **Masked password input** (`type="password"`, `***`) for manual entry.

Backend (`api/routes/config.py`, new):
- `GET /api/config/state` → `{ key_ok, key_masked, drive_connected, drive_has_data, has_remote_env }`.
- `POST /api/config/key {key}` → validate, write `.env` (BOM-free via
  `utf-8`/no-BOM), `openai_client.reload()`, return `{ key_ok }`.
- `POST /api/config/key-from-drive` → read key from `BASE/.drive_temp/.env`, write
  local `.env`, reload.

`key_masked`: show e.g. `sk-…last4` so the user can tell a key is set without
exposing it.

### 5. Drive already has data — compare, then Sync
After sign-in, Config checks `drive_has_data`:
- **Pull to a temp location** (not local): `POST /api/drive/pull-temp` →
  `drive_sync.pull_to(BASE/".drive_temp")`. Never touches the live DBs/passages.
- **Comparison view:** show **local vs remote** side by side, reusing the stats
  visualizations:
  - `GET /api/stats?source=local` and `GET /api/stats?source=remote` (param selects
    `BASE` vs `BASE/.drive_temp`). Requires refactoring `stats.py` into
    `compute_stats(base: Path)` and the two coverage donuts + CEFR/domain tables.
  - Extract `fillDonut / fillTable / weightBar / appearedBar` from `stats.html`
    into `app.js` so both Stats and the Config comparison render identically.
- **Sync button** → `POST /api/drive/apply-remote`: replace local `words.db`,
  `grammar.db`, `newwords.db`, `passages/`, and `.env` with the `.drive_temp`
  versions (move/overwrite), then `openai_client.reload()`, then clear
  `.drive_temp`. Confirm dialog first ("This replaces your local data").

### 6. Drive has no data — Upload (first-time)
- When `drive_has_data` is false:
  - Show an **Upload** button → `POST /api/drive/upload-initial`
    (`drive_sync.push()`), seeding `appdrive:IELTS-Reading-data/` with local data.
  - The **Drive** key button is **disabled** (no remote `.env` yet).
  - Confirming a manually entered key (§4) includes it in this upload (the local
    `.env` now holds the real key, and `push()` uploads `.env`).
- The Upload button appears **only** while the remote is empty; after upload,
  re-query state so the UI switches to the "has data" affordances.

## Backend summary (files)

- `drive_sync.py` — add `TEMP = BASE / ".drive_temp"`, `pull_to(dest)`,
  `apply_remote()` (temp → local), keep `push()` for upload-initial. `connect()`
  stays (OAuth only).
- `api/routes/config.py` (new) — `state`, `key`, `key-from-drive`.
- `api/routes/drive.py` (new) or extend `main.py` — `signin`, `has-data`,
  `pull-temp`, `apply-remote`, `upload-initial`. (Currently these live in
  `main.py`; moving to a router keeps `main.py` lean.)
- `api/routes/stats.py` — `compute_stats(base)`; `/api/stats?source=local|remote`.
- `api/main.py` — `/config` route; drop startup auto-pull; keep status/heartbeat/
  watchdog; AuthenticationError handler returns `need_key`.
- AI routes (explain, questions, generate, chat, evaluate) — no change needed if
  the frontend guards + `need_key` net are in place.

## Frontend summary (files)

- `frontend/config.html` (new) — the Config tab (key card + Drive comparison/upload).
- `frontend/app.js` — inject **Config** nav link + **Sign in to Drive** button;
  add `apiFetch()` (redirects to `/config` on `need_key`); move shared stats
  renderers here; add a `requireKey()` helper used by AI triggers.
- `frontend/reader.html`, `index.html` — route AI actions through `requireKey()` /
  `apiFetch()` so they redirect to Config instead of showing errors.

## Data / temp model

- `BASE/.drive_temp/` — staging for the remote copy used in comparison and as the
  source for Sync. Gitignored. Cleared after Sync or on demand.
- `.env` always written **BOM-free** (see [[dotenv-bom-gotcha]]).
- Drive remote path unchanged: `appdrive:IELTS-Reading-data/` (private).

## Reuse (don't rebuild)
- `openai_client.reload()` for live key changes.
- `drive_sync.connect/pull/push/drive_has_data/configured` + status hook → status pill.
- Stats donuts/tables (`fillDonut/fillTable/weightBar/appearedBar`) for the compare.
- Existing `/api/status` + status pill for sign-in/pull/upload progress.

## Test plan
1. Launch with no key → UI opens <2s, all tabs work; clicking Explain/Generate
   redirects to **Config** (no error).
2. Config → type a key → **Confirm** → key active (`key_ok`), AI works; banner gone.
3. **Sign in to Drive** → browser OAuth → redirected to Config.
4. Drive has data → comparison shows local vs remote donuts/tables; **Sync** →
   confirm → local replaced; key from remote `.env` applies live (no restart).
5. Fresh Google account (empty remote) → **Upload** shown, Drive-key button
   disabled; Confirm a manual key → key uploaded with the initial backup; after
   upload the Upload button disappears.
6. Reopen app → starts on local data only (no auto-pull); Drive actions remain
   explicit.

## Out of scope
- Automatic/continuous two-way sync or conflict merge (sync is explicit, replace-only).
- Multi-account Drive.
- Encrypting `.env` at rest on Drive.
