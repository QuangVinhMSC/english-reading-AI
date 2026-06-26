"""Google Drive data sync via rclone (update 8).

The user's learning data — the three SQLite DBs, the ``passages/`` folder, and the
``.env`` — lives on their *private* Google Drive and is mirrored to the local
working copy next to the app.

Auth: Google Drive has no username/password API, so we rely on **rclone** with a
one-time OAuth token. The "credentials file" is the rclone config that holds that
token (``drive_config.conf``). Every rclone call is wrapped so a missing or
unconfigured rclone never breaks the app — it simply runs on local data.

Policy (single machine at a time, confirmed with user):
- On startup: if Drive already has data, pull Drive -> local; otherwise push the
  local seed data up to Drive.
- After a boost / decay / create-passage / admit-answers action: a debounced
  background push (local -> Drive). Non-blocking — the UI never waits.

We use ``rclone copy`` (never ``sync``) so a hiccup can never delete user data.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

BASE = Path(__file__).parent
TEMP = BASE / ".drive_temp"   # staging area for the remote copy (comparison/sync)

# rclone binary: prefer one bundled next to the app (frozen exe), else PATH.
def _rclone_bin() -> str | None:
    if getattr(sys, "frozen", False):
        bundled = Path(sys._MEIPASS) / "rclone.exe"  # type: ignore[attr-defined]
        if bundled.exists():
            return str(bundled)
    local = BASE / "rclone.exe"
    if local.exists():
        return str(local)
    return shutil.which("rclone")


CONFIG_FILE = BASE / "drive_config.conf"
REMOTE = "appdrive:IELTS-Reading-data"   # private data folder — NOT the public share

# Items mirrored between BASE and the remote. ".env" is included on purpose so the
# user's API key persists; it only ever goes to their private REMOTE folder.
SYNCED = ["words.db", "grammar.db", "newwords.db", ".env", "passages"]
DBS = ["words.db", "grammar.db", "newwords.db"]   # the small, fast subset (stats)

_DEBOUNCE_SECONDS = 3.0
_timer: threading.Timer | None = None
_lock = threading.Lock()

# Sync-state awareness (update 10). Because we push to Drive after every change,
# local normally already matches Drive — so the Config tab should show local data
# only, with no download. The one case where they can differ is a *fresh sign-in*
# this session (e.g. a new computer): then we must compare before trusting either
# side. ``_needs_compare`` is set on sign-in and cleared once we reconcile
# (push local up, or apply remote down).
_needs_compare = False


def needs_compare() -> bool:
    return _needs_compare


def mark_needs_compare(value: bool = True) -> None:
    global _needs_compare
    _needs_compare = value

# Optional callback so the UI can show sync progress. Set by the app at startup.
status_hook = None

# Hide the console window rclone would otherwise flash on Windows.
_NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def _status(msg: str) -> None:
    print(msg)
    hook = status_hook
    if hook is not None:
        try:
            hook(msg)
        except Exception:
            pass


def configured() -> bool:
    """True when rclone is available and a credentials config file exists."""
    return _rclone_bin() is not None and CONFIG_FILE.exists()


def connect() -> bool:
    """Run the Google OAuth flow and create the 'appdrive' remote.

    rclone opens the system browser for Google sign-in, runs a local callback
    server, and writes the token into CONFIG_FILE. Blocks until the user finishes
    (or times out).
    """
    rclone = _rclone_bin()
    if rclone is None:
        _status("Drive: rclone not found.")
        return False
    _status("Drive: opening Google sign-in in your browser…")
    try:
        proc = subprocess.run(
            [rclone, "--config", str(CONFIG_FILE),
             "config", "create", "appdrive", "drive"],
            capture_output=True, text=True, timeout=300, creationflags=_NO_WINDOW,
        )
    except Exception as exc:  # noqa: BLE001
        _status(f"Drive connect failed: {exc}")
        return False
    if proc.returncode != 0 or not configured():
        _status("Drive connect failed or was cancelled.")
        return False
    _status("Drive connected.")
    return True


def _run(args: list[str], capture: bool = False) -> subprocess.CompletedProcess | None:
    rclone = _rclone_bin()
    if rclone is None:
        return None
    cmd = [rclone, "--config", str(CONFIG_FILE), *args]
    try:
        return subprocess.run(
            cmd,
            capture_output=capture,
            text=True,
            timeout=300,
            creationflags=_NO_WINDOW,
        )
    except Exception as exc:  # noqa: BLE001 — sync must never crash the app
        print(f"[drive_sync] rclone error: {exc}")
        return None


def remote_listing() -> set[str]:
    """Top-level entries in the remote folder (one quick rclone lsf, no traverse)."""
    proc = _run(["lsf", REMOTE], capture=True)
    if proc is None or proc.returncode != 0 or not proc.stdout:
        return set()
    return {line.strip().rstrip("/") for line in proc.stdout.splitlines()}


def drive_has_data() -> bool:
    """True when the remote already holds at least one of the DB files."""
    return any(db in remote_listing() for db in DBS)


# Parallelize and avoid full-listing the remote (passages/ is large).
_PERF = ["--transfers", "8", "--checkers", "8"]


def _copy_files(src_root: str, dest_root: str, files: list[str]) -> None:
    """Copy specific top-level files between two roots in ONE rclone process.

    ``--files-from`` + ``--no-traverse`` makes rclone look each file up directly
    instead of listing the whole source — so pulling the 3 DBs never scans the big
    passages/ folder. Transfers run in parallel.
    """
    if not files:
        return
    import tempfile
    lst = Path(tempfile.gettempdir()) / f"rclone_files_{os.getpid()}.txt"
    lst.write_text("\n".join(files) + "\n", encoding="utf-8")
    try:
        _run(["copy", src_root, dest_root, "--files-from", str(lst),
              "--no-traverse", *_PERF])
    finally:
        try:
            lst.unlink()
        except OSError:
            pass


def push() -> None:
    """Copy data local -> Drive."""
    files = [i for i in SYNCED if "." in i and (BASE / i).exists()]
    dirs  = [i for i in SYNCED if "." not in i and (BASE / i).exists()]
    _status("Uploading to Drive…")
    _copy_files(str(BASE), REMOTE, files)
    for d in dirs:
        _run(["copy", str(BASE / d), f"{REMOTE}/{d}", "--fast-list", *_PERF])
    mark_needs_compare(False)   # local is now mirrored to Drive — they match.


def pull() -> None:
    """Copy data Drive -> local (Drive authoritative)."""
    pull_to(BASE)


def pull_to(dest: Path, items: list[str] | None = None) -> bool:
    """Copy remote items into ``dest`` (NOT necessarily the live local dir).
    ``items`` defaults to the full set; pass ``DBS`` for a fast stats-only pull."""
    if not configured():
        return False
    items = items if items is not None else SYNCED
    dest.mkdir(parents=True, exist_ok=True)
    files = [i for i in items if "." in i]
    dirs  = [i for i in items if "." not in i]
    _status("Downloading Drive data…")
    _copy_files(REMOTE, str(dest), files)
    for d in dirs:
        _run(["copy", f"{REMOTE}/{d}", str(dest / d), "--fast-list", *_PERF])
    _status("Drive data downloaded.")
    return True


def apply_remote(src: Path = TEMP) -> None:
    """Replace local data with the staged remote copy in ``src``."""
    _status("Applying Drive data locally…")
    for item in SYNCED:
        s = src / item
        d = BASE / item
        if not s.exists():
            continue
        if s.is_dir():
            shutil.rmtree(d, ignore_errors=True)
            shutil.copytree(s, d)
        else:
            shutil.copy2(s, d)
    mark_needs_compare(False)   # local now equals the remote we just applied.
    _status("Drive data applied.")


def remote_has_env() -> bool:
    """True when the remote holds a .env (so the key can be loaded from Drive)."""
    return ".env" in remote_listing()


def signout() -> None:
    """Disconnect Drive: remove the rclone credentials and any staged temp copy.

    Local learning data is untouched. After this, ``configured()`` is False, so the
    app runs local-only until the user signs in again (which can be a *different*
    Google account — that's how "switch Drive" works).
    """
    try:
        CONFIG_FILE.unlink(missing_ok=True)
    except OSError as exc:  # noqa: BLE001
        print(f"[drive_sync] signout error: {exc}")
    shutil.rmtree(TEMP, ignore_errors=True)
    mark_needs_compare(False)
    _status("Signed out of Drive — running on local data.")


def startup_sync() -> None:
    """On startup: pull if Drive has data, otherwise seed Drive from local."""
    if not configured():
        _status("Drive sync off — running on local data.")
        return
    try:
        if drive_has_data():
            _status("Syncing: downloading your data from Drive…")
            pull()
        else:
            _status("Syncing: uploading your data to Drive…")
            push()
        _status("Drive sync complete.")
    except Exception as exc:  # noqa: BLE001
        _status(f"Drive sync skipped: {exc}")


def delete_passage(slug: str) -> None:
    """Delete a passage and its sidecars from the remote, in the background.

    ``rclone copy`` never removes files, so a local delete alone would leave the
    passage lingering on Drive. We target only ``{slug}.*`` under passages/ so no
    other data can be touched. No-op (and never blocking) when Drive isn't set up.
    """
    if not configured() or not slug:
        return

    def _run_delete() -> None:
        with _lock:
            _run(["delete", f"{REMOTE}/passages", "--include", f"{slug}.*"])

    t = threading.Thread(target=_run_delete, daemon=True)
    t.start()


def _do_push() -> None:
    with _lock:
        _status("Syncing to Drive…")
        push()
        _status("Synced to Drive.")


def trigger_sync() -> None:
    """Schedule a debounced background push. Returns immediately (non-blocking).

    A burst of actions (e.g. several boosts) coalesces into a single push that
    fires ``_DEBOUNCE_SECONDS`` after the last call.
    """
    global _timer
    if not configured():
        return
    if _timer is not None:
        _timer.cancel()
    _timer = threading.Timer(_DEBOUNCE_SECONDS, _do_push)
    _timer.daemon = True
    _timer.start()
