"""Shared OpenAI client whose API key can change at runtime.

The desktop app may pull a `.env` (with the real key) from Google Drive *after*
startup. Because a plain ``OpenAI()`` captures the key at construction, we wrap it
in a tiny proxy that rebuilds the underlying client whenever ``OPENAI_API_KEY``
changes. After a Drive pull, call :func:`reload` to re-read ``.env`` and force a
rebuild so the new key takes effect without restarting the app.
"""
import os
import re
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

BASE = Path(__file__).parent
load_dotenv(BASE / ".env")

_client: OpenAI | None = None
_key: str | None = None


def _resolve() -> OpenAI:
    global _client, _key
    key = os.environ.get("OPENAI_API_KEY", "")
    if _client is None or key != _key:
        _client = OpenAI()
        _key = key
    return _client


class _LazyClient:
    """Forwards attribute access to a freshly-resolved OpenAI client."""

    def __getattr__(self, name):
        return getattr(_resolve(), name)


client = _LazyClient()


def supports_temperature(model: str) -> bool:
    """False for models that reject an explicit ``temperature`` other than 1.

    The GPT-5 family and the o-series reasoning models only accept the default
    temperature; passing e.g. ``0.0`` makes the Chat Completions call 400.
    """
    m = (model or "").lower()
    return not (m.startswith("gpt-5") or re.match(r"^o\d", m))


def create_chat(model, messages, *, temperature=None, **kwargs):
    """``chat.completions.create`` that omits ``temperature`` when unsupported.

    Lets every feature keep its preferred temperature while still working when the
    user points a role at a GPT-5 / reasoning model (which would otherwise error).
    """
    if temperature is not None and supports_temperature(model):
        kwargs["temperature"] = temperature
    return _resolve().chat.completions.create(model=model, messages=messages, **kwargs)


def reload() -> None:
    """Re-read .env (overriding the environment) and rebuild on next use."""
    global _client
    load_dotenv(BASE / ".env", override=True)
    _client = None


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
