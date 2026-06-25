# Update 10 — Config polish: smaller key banner, sync-state-aware Drive section, sign-out

## Context

Three problems surfaced after [update9.md](update9.md) shipped the Config tab and
user-controlled Drive sync:

1. The "no API key" warning is a **full-width red bar pinned to the top** that
   overlays the nav and buttons.
2. The Drive **backup & sync** section **re-downloads from Drive on every visit** to
   the Config tab (the "Downloading Drive data for comparison…" delay), even though
   local data is pushed to Drive after every change — so the two sides are normally
   identical.
3. Once connected to a Drive there is **no way to sign out or switch** to a
   different Drive/account.

This update fixes all three without changing the Drive data model from update 8/9
(explicit, replace-only sync; single machine assumed).

## 1. Smaller key banner, moved to the bottom

`frontend/app.js` — the `#app_key_banner` element.

- **Before:** `fixed top-0 inset-x-0 … bg-red-600 … py-2 text-center` (full-width
  bar covering the nav).
- **After:** a small pill at `bottom-3 right-3` (`rounded-lg shadow-lg … text-xs`,
  `cursor-pointer`) reading `⚠ No API key — set one up →`, clicking it navigates to
  `/config`. The long help text moves to the element's `title` (tooltip).
- It sits opposite the status pill (which is `bottom-3 left-3`) so they never
  overlap, and it **hides on the Config page itself** (you're already where you'd
  fix it). `pollStatus()` toggles `hidden`/`flex` and skips the banner when
  `location.pathname === "/config"`.

## 2. Sync-state-aware Drive section (no re-download every visit)

### Why it reloaded

Opening Config is a full page load, so `loadConfig()` → `renderDriveSection()` runs
each visit. When the remote had data it always called **`/api/drive/pull-temp`** (an
rclone *download* of the 3 DBs into `.drive_temp/`) then fetched local + remote
stats to draw the comparison. That download is the per-visit delay — wasteful
because the local copy is pushed to Drive after every change, so the two cards are
almost always identical.

### Chosen approach (user-selected): track sync state

We know local already matches Drive in the common case (we just pushed). The only
time they can genuinely differ is a **fresh sign-in this session** (e.g. a new
computer linking a Drive that already holds data). So:

- `drive_sync.py` — module flag `_needs_compare` with `needs_compare()` and
  `mark_needs_compare(value=True)`.
  - **Set** on sign-in (see below).
  - **Cleared** whenever local and remote are reconciled: at the end of `push()`
    (local mirrored up) and `apply_remote()` (remote pulled down). So any
    background `trigger_sync()` push, the first-time upload, "keep local", and
    "use Drive" all clear it.
- `api/routes/config.py`
  - `GET /api/config/state` now does **one quick `lsf`** via
    `drive_sync.remote_listing()` (covers both `drive_has_data` and `has_remote_env`,
    no DB download) and returns a new `needs_compare` field
    (`connected and has_data and drive_sync.needs_compare()`).
  - `POST /api/drive/signin` calls `drive_sync.mark_needs_compare(True)`
    **synchronously** before launching the background OAuth thread, so the flag is
    set race-free regardless of when `connect()` finishes.
- `drive_sync.py` — `remote_listing() -> set[str]` (one `lsf`, no traverse);
  `drive_has_data()` / `remote_has_env()` now derive from it.

### Config UI branches (`frontend/config.html` → `renderDriveSection()`)

- **Not signed in** → prompt to sign in (unchanged).
- **Signed in, empty Drive** → first-time **Upload** (unchanged), under a signed-in
  header.
- **Signed in, `needs_compare`** (fresh sign-in, remote has data) → download remote
  to temp and show the side-by-side donuts, with **two** choices:
  - **Use Drive — replace local** (`/api/drive/apply-remote`).
  - **Keep this computer — overwrite Drive** (`/api/drive/upload-initial`, i.e.
    `push()`). *(New — previously you could only take Drive's copy.)*
- **Signed in, in sync** (the normal case) → show **local stats only, instantly**
  (`/api/stats?source=local`), no rclone download.

Net effect: switching tabs and returning to Config is instant; the comparison
download happens only the one time you sign in on a new machine, and stops once you
pick a side.

## 3. Sign out / switch account

- `drive_sync.py` — `signout()` deletes `drive_config.conf` (the rclone
  credentials) and clears `.drive_temp/`. **Local learning data is untouched.**
  After it, `configured()` is False, so the app runs local-only. Switching Drives =
  sign out, then sign in again (re-runs OAuth, which lets you pick a different
  Google account).
- `api/routes/config.py` — `POST /api/drive/signout` → `drive_sync.signout()`.
- `frontend/config.html` — a **"Sign out / switch account"** button in the signed-in
  header (`signedInHeader()`), shown on every signed-in Drive state. After sign-out
  it reloads Config state and calls `window.refreshDriveButton()` so the nav button
  reverts to "Sign in to Drive".

## Files touched

- `drive_sync.py` — `_needs_compare` flag + getters/setter; `remote_listing()`;
  clear the flag in `push()`/`apply_remote()`; `signout()`.
- `api/routes/config.py` — `needs_compare` in `/config/state` (single `lsf`);
  `mark_needs_compare(True)` in `/drive/signin`; new `POST /drive/signout`.
- `frontend/config.html` — `renderDriveSection()` rewrite (4 branches);
  `keepLocal()`, `signOutDrive()`, `signedInHeader()`.
- `frontend/app.js` — bottom-right pill banner that links to `/config` and hides on
  the Config page.

## Test plan

1. **Banner:** launch with no key → a small red pill sits bottom-right (nav/buttons
   fully visible); click it → lands on Config; on Config the pill is hidden. Set a
   key → pill disappears everywhere.
2. **No re-download:** with Drive connected and in sync, open Config → it shows the
   local card instantly (no "Downloading…" delay). Switch to another tab and back →
   still instant (verify no `/api/drive/pull-temp` in devtools).
3. **Fresh sign-in compare:** sign in on a machine whose local differs from a Drive
   that already has data → Config shows the side-by-side compare with **Use Drive**
   and **Keep this computer**. Pick one → it reconciles and the next Config visit
   shows local-only (no compare).
4. **Sign out / switch:** click **Sign out / switch account** → nav button reverts
   to "Sign in to Drive"; local data still present. Sign in again with a different
   Google account → links the new Drive.

## Out of scope

- Caching/merging beyond the single in-sync flag (still replace-only, single
  machine).
- Encrypting `.env` at rest on Drive.
- Multi-account simultaneous Drive support.
