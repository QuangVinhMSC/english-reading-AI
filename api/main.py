import os
import sys
import threading
import time
from pathlib import Path

import openai
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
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
# The page holds a WebSocket open to the server. Unlike a timer heartbeat, the
# socket survives a backgrounded/throttled/frozen tab (the page isn't unloaded),
# so we never kill the server just because the user switched away. When the tab or
# browser is actually closed the socket drops immediately, so we can exit promptly
# (a small grace lets a page reload reconnect first).

_STARTUP_GRACE = 90.0        # seconds to wait for the first connection
_CLOSE_GRACE   = 8.0         # seconds after the last socket drops → assume closed
_live_conns = 0
_seen_conn = False
_last_disconnect = time.time()
_start_time = time.time()


@app.post("/api/heartbeat")
async def heartbeat():
    # Kept as a no-op so older cached clients don't 404; liveness is now the socket.
    return {"ok": True}


@app.websocket("/ws/alive")
async def alive(ws: WebSocket):
    global _live_conns, _seen_conn, _last_disconnect
    await ws.accept()
    _live_conns += 1
    _seen_conn = True
    try:
        while True:
            await ws.receive_text()  # blocks until the browser closes the socket
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        _live_conns -= 1
        _last_disconnect = time.time()


def _watchdog() -> None:
    while True:
        time.sleep(2.0)
        now = time.time()
        if _live_conns > 0:
            continue
        if _seen_conn:
            if now - _last_disconnect > _CLOSE_GRACE:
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
