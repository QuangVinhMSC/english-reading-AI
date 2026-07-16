"""OpenAI **key & environment** management (live-reloadable).

AI calls no longer go through this module — they go through ``llm`` (LangChain's
``ChatOpenAI``). What stays here is everything about the *key*: loading ``.env``,
reporting whether a usable key is active, masking it for display, writing a new
one, and re-reading ``.env`` after a Google Drive pull.

The desktop app may pull a ``.env`` (with the real key) from Drive *after* startup.
``ChatOpenAI`` reads ``OPENAI_API_KEY`` from the environment when ``llm`` builds it
per call, so calling :func:`reload` (which overrides the environment from ``.env``)
makes a new key take effect without restarting the app.
"""
import os
import re
from pathlib import Path

from dotenv import load_dotenv

BASE = Path(__file__).parent
load_dotenv(BASE / ".env")


def supports_temperature(model: str) -> bool:
    """False for models that reject an explicit ``temperature`` other than 1.

    The GPT-5 family and the o-series reasoning models only accept the default
    temperature; passing e.g. ``0.0`` makes the call 400. ``langchain-openai`` also
    drops it for these models, so this is a defensive belt-and-braces guard.
    """
    m = (model or "").lower()
    return not (m.startswith("gpt-5") or re.match(r"^o\d", m))


def reload() -> None:
    """Re-read .env, overriding the environment, so a new key is picked up next call."""
    load_dotenv(BASE / ".env", override=True)


def key_ok() -> bool:
    """True when a usable (non-placeholder) OpenAI key is active."""
    key = (os.environ.get("OPENAI_API_KEY") or "").strip()
    return bool(key) and "REPLACE" not in key and key.startswith("sk-")


def key_masked() -> str:
    """A safe display of the active key, e.g. 'sk-…AB12'. Empty if not set."""
    key = (os.environ.get("OPENAI_API_KEY") or "").strip()
    if not key or "REPLACE" in key:
        return ""
    return f"sk-…{key[-4:]}" if len(key) > 8 else "sk-…"


def set_key(value: str) -> bool:
    """Write a key to .env (BOM-free) and activate it immediately. Returns key_ok."""
    value = (value or "").strip()
    (BASE / ".env").write_text(f"OPENAI_API_KEY={value}\n", encoding="utf-8")
    reload()
    return key_ok()
