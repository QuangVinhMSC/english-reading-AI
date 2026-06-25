import os
import sys
import threading
import time
from pathlib import Path

import openai
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

sys.path.insert(0, str(Path(__file__).parent.parent))

import drive_sync
import openai_client
from api.routes import chat, config, evaluate, explain, generate, grammar, passages, questions, stats

app = FastAPI(title="IELTS Passage Generator")


@app.middleware("http")
async def _no_cache(request: Request, call_next):
    # Local single-user app: never let the browser serve a stale frontend after an
    # update (otherwise a cached app.js/HTML keeps running old code). Cheap here.
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return response


API_KEY_HELP = (
    "OpenAI API key is missing or still the placeholder. "
    "Open _internal\\.env, set OPENAI_API_KEY to your real key "
    "(get one at https://platform.openai.com/account/api-keys), "
    "save it as plain UTF-8 without a BOM, then restart the app."
)


# ── Status surfaced to the frontend (the console is hidden) ─────────────────────

_status_msg = "Starting…"


def set_status(msg: str) -> None:
    global _status_msg
    _status_msg = msg
    print(f"[status] {msg}")


@app.get("/api/status")
async def get_status():
    return {"status": _status_msg, "key_ok": openai_client.key_ok(), "key_help": API_KEY_HELP}


# ── Shutdown when the frontend (browser) goes away ──────────────────────────────
# The page sends a heartbeat every couple of seconds. If they stop arriving the
# browser was closed, so we exit. A startup grace period avoids exiting before the
# browser has had a chance to open.

_HEARTBEAT_GRACE = 12.0      # seconds without a heartbeat → assume closed
_STARTUP_GRACE   = 90.0      # seconds to wait for the first heartbeat
_last_beat = time.time()
_seen_beat = False
_start_time = time.time()


@app.post("/api/heartbeat")
async def heartbeat():
    global _last_beat, _seen_beat
    _last_beat = time.time()
    _seen_beat = True
    return {"ok": True}


def _watchdog() -> None:
    while True:
        time.sleep(2.0)
        now = time.time()
        if _seen_beat:
            if now - _last_beat > _HEARTBEAT_GRACE:
                set_status("Frontend closed — shutting down.")
                os._exit(0)
        elif now - _start_time > _STARTUP_GRACE:
            # Browser never connected; don't linger as an invisible process.
            os._exit(0)


@app.on_event("startup")
def _startup() -> None:
    drive_sync.status_hook = set_status
    # No auto-pull: the app starts on LOCAL data only. All Drive interaction is
    # explicit via the Config tab (update 9).
    set_status("Ready." if openai_client.key_ok() else "No API key — open Config to set one.")
    # Close-when-frontend-closes is a packaged-desktop concern; don't auto-exit
    # during plain `uvicorn` dev runs (which often have no browser attached).
    if getattr(sys, "frozen", False):
        threading.Thread(target=_watchdog, daemon=True).start()


@app.exception_handler(openai.AuthenticationError)
async def _openai_auth_error(request: Request, exc: openai.AuthenticationError):
    # Safety net: tell the frontend to send the user to Config instead of failing.
    return JSONResponse(status_code=503, content={"error": API_KEY_HELP, "need_key": True})

app.include_router(generate.router, prefix="/api")
app.include_router(passages.router, prefix="/api")
app.include_router(questions.router, prefix="/api")
app.include_router(grammar.router, prefix="/api")
app.include_router(stats.router, prefix="/api")
app.include_router(explain.router, prefix="/api")
app.include_router(evaluate.router, prefix="/api")
app.include_router(chat.router, prefix="/api")
app.include_router(config.router, prefix="/api")

FRONTEND = Path(__file__).parent.parent / "frontend"


# Single-page app: every page route serves the same shell (index.html). The
# client-side router reads the URL once and shows the matching panel, then uses
# hash routing (#/generate, #/library, #/stats, #/config, #/reader/<slug>).
def _shell() -> FileResponse:
    return FileResponse(FRONTEND / "index.html")


@app.get("/")
async def home():
    return _shell()


@app.get("/passages")
async def passages_page():
    return _shell()


@app.get("/stats")
async def stats_page():
    return _shell()


@app.get("/config")
async def config_page():
    return _shell()


@app.get("/reader/{slug}")
async def reader_page(slug: str):
    return _shell()


app.mount("/static", StaticFiles(directory=str(FRONTEND)), name="static")
