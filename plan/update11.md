# Update 11 — Single-page app: kept-alive tabs (true DOM merge)

## Problem (from draft)

1. **Tabs reload and lose state on every switch.** Generation in progress is lost
   when leaving the Generate tab; the Config tab re-initializes each open. The app
   is 5 separate HTML pages with full-page navigation, so every switch reloads from
   scratch.
2. (Sign Out missing) and 3. (API Management missing) were verified **present** in
   the current build — they were a stale-frontend/old-build artifact, not a code
   regression. No code change needed; see the no-cache work in [update10.md] +
   `api/main.py`. This update only addresses **#1**.

## Decision (confirmed with user)

- **Full SPA**, not a targeted fix.
- **True DOM merge**, not an iframe shell: merge all 5 pages into one document with
  `<section>` panels that stay in the DOM; switching shows/hides. Cleanest result;
  highest regression risk — so this plan front-loads the de-collision work.

Once panels live in one never-reloaded document, the two examples fix themselves:
the Generate panel's `EventSource` and progress log persist while hidden, and the
Config panel keeps its state. No backend/job-resume work required.

## Target architecture

Single document `frontend/index.html` (the SPA shell), served at every page route.

```
<nav>  Generate | Library | Stats | Config | [Reader ✕] | …Drive btn  </nav>
<main>
  <section id="pane-generate"> …index body…   </section>
  <section id="pane-library">  …passages body… </section>
  <section id="pane-stats">    …stats body…    </section>
  <section id="pane-config">   …config body…   </section>
  <section id="pane-reader">   …reader body…   </section>
</main>
```

- **One nav** (built once). The per-page `<nav>` blocks are removed; nav lives only
  in the shell. The existing `app.js` `setupNav()` / `renderReaderTab()` /
  drive-button logic moves to operate on this single nav.
- **Client-side router** (hash-based): `#/generate` (default), `#/library`,
  `#/stats`, `#/config`, `#/reader/<slug>`. `route()` shows the matching section,
  hides the rest, highlights the nav item, and **lazy-inits** the panel once.
- **Kept-alive:** sections are hidden with `hidden`/`display:none`, never removed —
  so SSE, scroll position, form inputs, and JS state survive switches.

## De-collision plan (the risky part)

Each panel's script becomes an **IIFE module** exposing only what inline handlers
need, via a per-panel namespace object. Concretely:

| Panel | Namespace | Inline handlers to rewire |
|-------|-----------|---------------------------|
| Generate | `Gen` | 1 (`startGeneration`) |
| Library | `Lib` | 4 (`openPassage`, `closeModal` ×2, card click) |
| Stats | `Stats` | 0 |
| Config | `Cfg` | 7 (key/drive/models/sync buttons) |
| Reader | `Rdr` | 12 (boost/explain/listen/follow-up/answers/tabs) |

- **24 inline `on*=""` handlers** → rewired to `Namespace.fn(...)` (e.g.
  `onclick="startGeneration()"` → `onclick="Gen.start()"`).
- **Colliding globals** (`load` in Library+Stats; `escapeHtml`, render helpers)
  become module-private inside their IIFE — no global clash.
- **Duplicate element IDs** `p_title` / `p_text` / `p_badges` (shared by the old
  index and reader): rename the **Generate** panel's to `gen_title/gen_text/gen_badges`
  (smaller footprint than reader). `reader_tab_slot` exists once now (shell nav).
- **Document-level listeners** must not fire on the wrong panel:
  - Reader `mouseup`/`mousedown` (selection popup) → bind to `#pane-reader` (or guard
    `if (activePane!=='reader') return;`).
  - Library Escape→`closeModal` → guard to when the Library modal is open.

## Lazy init (don't run everything at load)

Today each page auto-runs its init (`load()`, `loadConfig()`, `loadModels()`,
`loadPassage()`…) on DOM load. In the SPA all panels exist at once, so:

- Each module exposes `init()` and does **not** auto-run.
- `route()` calls `Namespace.init()` **once** on first activation (tracked by an
  `inited` set), then just shows the pane on later visits (state already there).
- Generate has nothing to fetch up front; Library/Stats/Config init on first open;
  Reader inits when a slug is routed to.

## Reader specifics (per-slug)

- The Reader panel takes a **slug** (from `#/reader/<slug>`). `Rdr.open(slug)`:
  if the same slug is already loaded → just show the pane (kept alive, Req 1);
  if a different slug → reset reader state and load the new one.
- "Open in Reader →" links (Generate result, Library cards, Library modal) and the
  persistent reader tab call `router.go('/reader/'+slug)` instead of
  `location.href`, so no full navigation.
- The existing explanation-session tabs / Q&A state stay in-panel and thus persist.

## app.js split (shell vs shared)

- **Stays global / shared** (used by panels): `badge`, `levelBadge`, `cefrBadge`,
  `domainBadge`, `statsCard`, `_donut`, `requireKey`.
- **Becomes shell chrome, runs once:** nav build + active-link highlight,
  `renderReaderTab`/`closeReaderTab` (drive the router now, not `location.href`),
  drive sign-in button, heartbeat, status pill, key banner. These already live in
  `app.js`; they just bind to the single shell nav/body instead of per-page.
- `requireKey()` and other `location.href="/config"` redirects → `router.go('/config')`
  (no reload).

## Backend (`api/main.py`)

- Serve the **same shell** for `/`, `/passages`, `/stats`, `/config`, and
  `/reader/{slug}` so existing deep links still work; the shell reads the initial
  URL once and converts it to the matching hash route (e.g. `/reader/<slug>` →
  `#/reader/<slug>`), then uses hash routing thereafter.
- No API route changes. `/static` + no-cache middleware unchanged.

## Risks & mitigations

- **Regression surface is the whole frontend.** Mitigate by merging panel-by-panel
  and smoke-testing each (curl + a browser pass) before the next.
- **Reader is 1,026 lines** with selection popups bound to `document`. The mouseup/
  mousedown rebinding to `#pane-reader` is the highest-touch edit — test selection,
  boost, explain, and follow-up carefully.
- **Tailwind CDN / `<head>`** included once in the shell (drop the 4 duplicate
  CDN/script tags).
- **History/back button:** hash routing gives sensible back/forward for free.

## Test plan

1. Generate a passage, switch to Library/Stats mid-generation, switch back →
   progress log + live SSE intact; passage still renders on completion. (Req 1a)
2. Open Config, change a field, switch away and back → state preserved, no reload
   flash, no re-fetch. (Req 1b)
3. Open a passage in Reader, select a word (popup), start an explanation session,
   switch to Stats and back → session tab + selection state intact.
4. Library "Open in Reader →", Generate "Open in Reader →", and the persistent
   Reader tab all switch panels without a full page load.
5. Deep links: hitting `/reader/<slug>` or `/config` directly lands on the right
   panel. Back/forward navigates panels.
6. No key → AI actions route to Config panel (no reload); banner bottom-right.
7. Confirm no console errors (collisions/duplicate IDs) on any panel.

## Out of scope

- Backend job-resume (unneeded — the live SSE survives in the kept-alive panel).
- Multiple simultaneous Reader passages (single reader panel; opening another
  replaces it).
- Visual redesign — panels keep their current markup/styles.
