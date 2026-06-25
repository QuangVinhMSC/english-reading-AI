"""Config tab + user-controlled Drive setup endpoints (update 9).

The frontend Config tab drives all of this: signing in to Drive, comparing local
vs remote data, choosing to Sync (replace local) or Upload (seed Drive), and
managing the OpenAI API key (manual entry or loaded from the pulled .env).
"""
import threading

from fastapi import APIRouter
from pydantic import BaseModel

import drive_sync
import model_config
import openai_client

router = APIRouter()


# ── API key management ──────────────────────────────────────────────────────────

class KeyRequest(BaseModel):
    key: str


# NOTE: endpoints that shell out to rclone are plain `def` (not async) so FastAPI
# runs them in a threadpool — a blocking pull must not stall the event loop, or the
# heartbeat stops and the close-to-quit watchdog would kill the app.
@router.get("/config/state")
def config_state():
    connected = drive_sync.configured()
    # One quick lsf covers both has-data and has-env (no DB download here). The
    # heavy compare only runs when needs_compare is set (a fresh sign-in).
    listing = drive_sync.remote_listing() if connected else set()
    has_data = any(db in listing for db in drive_sync.DBS)
    return {
        "key_ok": openai_client.key_ok(),
        "key_masked": openai_client.key_masked(),
        "drive_connected": connected,
        "drive_has_data": has_data,
        "has_remote_env": ".env" in listing,
        # Only meaningful when the remote actually has data to compare against.
        "needs_compare": connected and has_data and drive_sync.needs_compare(),
    }


@router.post("/config/key")
async def config_set_key(req: KeyRequest):
    ok = openai_client.set_key(req.key)
    return {"key_ok": ok, "key_masked": openai_client.key_masked()}


# ── Model selection (per-feature) ───────────────────────────────────────────────

class ModelsRequest(BaseModel):
    models: dict[str, str] | None = None
    available: list[str] | None = None


@router.get("/config/models")
def config_models():
    return model_config.state()


@router.post("/config/models")
def config_set_models(req: ModelsRequest):
    return model_config.save(req.models, req.available)


@router.post("/config/key-from-drive")
def config_key_from_drive():
    drive_sync.pull_to(drive_sync.TEMP, [".env"])   # ensure the remote .env is local
    env = drive_sync.TEMP / ".env"
    if not env.exists():
        return {"key_ok": False, "error": "No .env on Drive yet."}
    key = ""
    for line in env.read_text(encoding="utf-8-sig").splitlines():
        if line.strip().startswith("OPENAI_API_KEY="):
            key = line.split("=", 1)[1].strip().strip('"').strip("'")
            break
    ok = openai_client.set_key(key) if key else False
    return {"key_ok": ok, "key_masked": openai_client.key_masked()}


# ── Drive setup (sign-in, compare, sync, upload) ────────────────────────────────

@router.get("/drive/state")
async def drive_state():
    return {"connected": drive_sync.configured()}


@router.post("/drive/signin")
async def drive_signin():
    if drive_sync.configured():
        return {"started": False, "connected": True}
    # A fresh sign-in may link a Drive whose data differs from this machine's, so
    # force a one-time compare on the next Config load (set synchronously here to
    # avoid racing the background OAuth thread). Cleared once the user reconciles.
    drive_sync.mark_needs_compare(True)
    # OAuth opens a browser and blocks; run it in the background and let the
    # frontend poll /api/drive/state. No pull/push here — that's explicit (below).
    threading.Thread(target=drive_sync.connect, daemon=True).start()
    return {"started": True}


@router.post("/drive/signout")
def drive_signout():
    """Disconnect Drive (remove rclone credentials). Local data is kept."""
    drive_sync.signout()
    return {"ok": True, "connected": drive_sync.configured()}


@router.get("/drive/has-data")
def drive_has_data():
    if not drive_sync.configured():
        return {"connected": False, "has_data": False, "has_env": False}
    return {
        "connected": True,
        "has_data": drive_sync.drive_has_data(),
        "has_env": drive_sync.remote_has_env(),
    }


@router.post("/drive/pull-temp")
def drive_pull_temp():
    """Pull only the DBs to temp for a fast comparison; passages come at Sync time."""
    return {"ok": drive_sync.pull_to(drive_sync.TEMP, drive_sync.DBS)}


@router.post("/drive/apply-remote")
def drive_apply_remote():
    """Full pull (DBs + passages + .env) into temp, then replace local and activate
    any pulled key. This is the heavy step, run only when the user confirms Sync."""
    drive_sync.pull_to(drive_sync.TEMP)            # full set
    drive_sync.apply_remote(drive_sync.TEMP)
    openai_client.reload()
    return {"ok": True, "key_ok": openai_client.key_ok()}


@router.post("/drive/upload-initial")
def drive_upload_initial():
    """Seed an empty Drive with the current local data (incl. .env)."""
    drive_sync.push()
    return {"ok": True}
