# Update 12

Four issues to address, then implement and self-test against this spec.

---

## 1. App quits unexpectedly after inactivity / switching away

### Symptom
After a period of inactivity — or after switching to another app and coming back —
the program becomes unresponsive; reloading the page shows the server has actually
shut down (the browser window stayed open, but the backend process died).

### Root cause
`api/main.py` runs a **watchdog** in frozen (packaged) builds that exits the process
when heartbeats stop arriving:

- The frontend (`app.js`) sends `POST /api/heartbeat` every 2 s via `setInterval`.
- The watchdog calls `os._exit(0)` if no heartbeat arrives for `_HEARTBEAT_GRACE = 12 s`.

Browsers **throttle and eventually freeze timers in background / hidden tabs**
(Chrome/Edge: chained `setInterval` clamped to ~1/min after a tab is hidden a while,
and fully frozen after ~5 min of being backgrounded/occluded). When the user switches
away, heartbeats stop for far longer than 12 s, so the watchdog kills the server. The
page is still visible, but the backend is gone — exactly the reported behaviour.

A plain dev run (`uvicorn`) is unaffected because the watchdog only starts when
`sys.frozen` is true.

### Solution — WebSocket liveness instead of timer heartbeats
Replace the timer heartbeat with a **WebSocket** connection. A socket reliably
distinguishes the two cases the heartbeat could not:

- **Tab hidden / throttled / frozen** → the OS-level socket stays connected (the page
  isn't unloaded), so the watchdog correctly keeps the server alive.
- **Tab/browser closed (or reloaded)** → the socket drops immediately, so the watchdog
  can shut down promptly (with a small grace so a reload can reconnect).

`websockets` is already available both in the source env and bundled in
`exe/dist/.../_internal/websockets`, so no new packaging dependency is needed.

**Backend (`api/main.py`):**
- Add `@app.websocket("/ws/alive")`: accept, then block on receive until
  `WebSocketDisconnect`. Track a live-connection count and `_last_disconnect` time;
  set `_seen_conn` on the first connection.
- Rewrite `_watchdog` (frozen-only, unchanged trigger):
  - live connections > 0 → alive.
  - no connection ever seen and `now - _start > _STARTUP_GRACE` → exit (browser never
    opened).
  - all connections dropped and `now - _last_disconnect > _CLOSE_GRACE` (≈8 s) → exit.
- Keep `POST /api/heartbeat` as a harmless no-op (older cached clients won't 404).

**Frontend (`app.js`):**
- Replace the `setInterval(beat, 2000)` heartbeat with a self-reconnecting WebSocket to
  `/ws/alive` (reconnect ~1 s after an unexpected close). Keep the status-pill poller.

---

## 2. Answer grading fails when the model is GPT-5.5

### Root cause
The GPT-5 family (and the o-series reasoning models) reject an explicit `temperature`
other than the default `1` — the Chat Completions call returns a 400
("Unsupported value: 'temperature'").

Grading passes `temperature=0.0` (`api/routes/questions.py:_grade_text_answers`), so as
soon as the `grading` role is pointed at `gpt-5.5` the call throws and grading fails.
Passage generation "works fine" only because those calls don't pass `temperature` at
all. The same latent bug affects every role-based call that pins a temperature:
`questions` (0.4), `explain` (0.3), `grammar` (0.3), `evaluate` (0.3 / 0.0).

### Solution — temperature-aware client helper
Add a small wrapper in `openai_client.py`:

- `supports_temperature(model)` → `False` for `gpt-5*` and `o<digit>*` names.
- `create_chat(model, messages, *, temperature=None, **kwargs)` → only forwards
  `temperature` when the model supports it; otherwise drops it (model uses its default).

Route the role-based, temperature-bearing calls through `create_chat`:
`questions.py` (×2), `explain.py`, `grammar.py`, `evaluate.py` (×2). The two pinned
`gpt-4o-mini` calls in `generate_passage.py` keep working (that model supports
temperature) and are routed through the helper too for consistency.

Effect: with `gpt-5.5` selected, grading runs at the model default temperature instead
of erroring. Determinism is slightly reduced for that model — acceptable and the user's
explicit choice.

---

## 3. "Delete passage" button

Let the user remove passages they don't like.

**Backend (`api/routes/passages.py`):** `DELETE /api/passages/{slug}`
- 404 if `{slug}.txt` is missing.
- Delete the passage and every sidecar: `.txt`, `.grammar.json`,
  `.grammar-explained.json`, `.questions.json`, `.state.json`.
- Mirror the deletion to Drive (so a later `rclone copy` push doesn't leave the file
  lingering on Drive): add a guarded `drive_sync.delete_passage(slug)` that runs
  `rclone delete REMOTE/passages --include "{slug}.*"` in a background thread; a no-op
  when Drive isn't configured.

**Frontend (`panel-library.js`):**
- Add a small delete (🗑) control on each library card and in the preview modal.
- Confirm before deleting; on success reload the grid; if the deleted slug is the open
  Reader tab, close that tab (`localStorage` `open_reader`).

---

## 4. "Stop generation" button

Let the user halt an in-progress passage generation.

**Backend (`api/routes/generate.py`):**
- Track jobs in a module dict `{job_id: threading.Event}`.
- `GET /api/generate` creates a `job_id` + cancel `Event`, registers it, and emits the
  `job_id` as the first SSE event before pipeline steps.
- The `on_step` callback raises a `GenerationCancelled` exception when the event is set
  (skip the final step so an already-saved passage still streams). The pipeline thread
  catches it and emits `{"cancelled": true}`. Cancellation takes effect at the next step
  boundary — which stops the remaining expensive model calls (draft / evaluate /
  regenerate).
- `POST /api/generate/{job_id}/cancel` sets the event. Jobs are removed when finished.

**Frontend (`panel-generate.js` + `index.html`):**
- Capture `job_id` from the first event; store the `EventSource` in the module.
- Show a **Stop** button while generating; clicking it `POST`s the cancel, closes the
  `EventSource`, logs "Stopped", and resets the Generate button.
- Handle the `{"cancelled": true}` event the same way.

---

## Self-test checklist
- App boots under `uvicorn`; `/`, `/api/status` respond; no watchdog in dev.
- `/ws/alive` accepts a WebSocket connection and stays open.
- `create_chat` drops `temperature` for `gpt-5*` / `o1*` and keeps it for `gpt-4o*`
  (unit-level check of `supports_temperature`).
- `DELETE /api/passages/{slug}` removes the file + sidecars and 404s for a bad slug.
- `POST /api/generate/{job_id}/cancel` halts a running generation (verified by log /
  cancelled event) without leaving a wedged thread.
- Frontend: Generate shows Stop; Library cards show Delete with confirm.
