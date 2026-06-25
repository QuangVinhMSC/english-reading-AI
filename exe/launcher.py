"""Desktop launcher for the IELTS Reading app.

Starts the FastAPI/uvicorn server and opens the default browser.
When frozen by PyInstaller, bundled data files live next to the executable
inside the onedir folder; this resolves NLTK data from there.
"""
import os
import sys
import time
import threading
import webbrowser
from pathlib import Path

HOST = "127.0.0.1"
PORT = 8000


def base_dir() -> Path:
    """Directory containing bundled resources."""
    if getattr(sys, "frozen", False):
        # PyInstaller onedir: resources extracted next to the exe
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent


BASE = base_dir()


def _redirect_output() -> None:
    """Windowed (no-console) builds have no stdout/stderr — send logs to a file.

    The terminal is intentionally hidden; progress is shown in the web UI instead.
    Logs still land in app.log next to the app for troubleshooting.
    """
    if getattr(sys, "frozen", False):
        try:
            log = open(BASE / "app.log", "a", encoding="utf-8", buffering=1)
            sys.stdout = log
            sys.stderr = log
        except Exception:
            pass


_redirect_output()

# Make sure the project root is importable (api package, generate_passage)
sys.path.insert(0, str(BASE))

# Point NLTK at the bundled wordnet corpus before anything imports the lemmatizer
NLTK_DIR = BASE / "nltk_data"
os.environ["NLTK_DATA"] = str(NLTK_DIR)
try:
    import nltk
    nltk.data.path.insert(0, str(NLTK_DIR))
except Exception:
    pass


def load_env() -> None:
    """Load BASE/.env into os.environ, tolerating a UTF-8 BOM.

    Notepad and PowerShell often save .env as UTF-8-with-BOM, which
    python-dotenv mis-parses (the first key becomes "﻿OPENAI_API_KEY"),
    leaving OPENAI_API_KEY unset and crashing the OpenAI client at import.
    Reading with utf-8-sig strips the BOM. setdefault avoids clobbering any
    value already present in the real environment.
    """
    env_path = BASE / ".env"
    if not env_path.exists():
        return
    try:
        text = env_path.read_text(encoding="utf-8-sig")
    except Exception:
        return
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def open_browser() -> None:
    """Open the browser only once the server actually responds.

    Polling avoids the "This site can't be reached" flash that happens when the
    browser opens before uvicorn has finished starting (e.g. antivirus scanning
    the exe on first launch).
    """
    import urllib.request

    url = f"http://{HOST}:{PORT}/"
    deadline = time.time() + 60
    while time.time() < deadline:
        try:
            urllib.request.urlopen(url, timeout=1)
            break
        except Exception:
            time.sleep(0.25)
    webbrowser.open(url)


def main() -> None:
    # Start fast: the UI opens immediately. Drive sync (and applying a pulled
    # .env key) happens in the background from the app's startup event, and the
    # user connects Drive from the frontend — see api/main.py.
    load_env()
    import uvicorn
    from api.main import app

    threading.Thread(target=open_browser, daemon=True).start()
    print(f"\n  IELTS Reading app running at http://{HOST}:{PORT}")
    print("  The app closes automatically when you close the browser tab.\n")
    uvicorn.run(app, host=HOST, port=PORT, log_level="info")


if __name__ == "__main__":
    main()
