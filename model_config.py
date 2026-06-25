"""Per-feature model selection, persisted to ``model_config.json``.

Each user-facing AI feature has a *role*. The Config tab lets the user assign any
model name (chosen from an editable list of available models) to each role.
Values are read at call time so a change in the Config tab takes effect on the
next request without restarting the app.
"""
import json
from pathlib import Path

BASE = Path(__file__).parent
CONFIG_PATH = BASE / "model_config.json"

# role -> default model (the values previously hardcoded across the routes)
DEFAULTS = {
    "passage":   "gpt-5.5",      # core passage-generation steps
    "questions": "gpt-4o",       # comprehension question writing
    "grading":   "gpt-4o-mini",  # grading open-ended answers against the passage
    "explain":   "gpt-4o",       # word / phrase / sentence explanation
    "grammar":   "gpt-4o",       # grammar-structure explanation
    "evaluate":  "gpt-4o",       # Vietnamese-translation evaluation
    "chat":      "gpt-5.5",      # chat tutor
}

# Human-readable labels shown in the Config tab, in display order.
ROLE_LABELS = {
    "passage":   "Passage generation",
    "questions": "Questions",
    "grading":   "Answer grading",
    "explain":   "Word / phrase explain",
    "grammar":   "Grammar explain",
    "evaluate":  "Translation evaluation",
    "chat":      "Chat tutor",
}

DEFAULT_AVAILABLE = ["gpt-5.5", "gpt-4o", "gpt-4o-mini", "gpt-4o-2024-08-06"]

_cache: dict | None = None


def _dedupe(names: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for n in names:
        if isinstance(n, str) and n.strip() and n.strip() not in seen:
            seen.add(n.strip())
            out.append(n.strip())
    return out


def _load() -> dict:
    global _cache
    if _cache is None:
        data: dict = {}
        if CONFIG_PATH.exists():
            try:
                data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                data = {}
        stored = data.get("models") or {}
        models = {r: (stored.get(r) or DEFAULTS[r]) for r in DEFAULTS}
        available = _dedupe(data.get("available") or DEFAULT_AVAILABLE) or list(DEFAULT_AVAILABLE)
        _cache = {"models": models, "available": available}
    return _cache


def get(role: str) -> str:
    """Active model for a role (falls back to the role's default, then gpt-4o)."""
    return _load()["models"].get(role) or DEFAULTS.get(role, "gpt-4o")


def state() -> dict:
    cfg = _load()
    return {"models": dict(cfg["models"]), "available": list(cfg["available"]), "labels": ROLE_LABELS}


def save(models: dict | None, available: list | None) -> dict:
    """Persist user selections. Unknown roles and blank entries are ignored."""
    global _cache
    cur = _load()
    new_models = dict(cur["models"])
    for role, name in (models or {}).items():
        if role in DEFAULTS and isinstance(name, str) and name.strip():
            new_models[role] = name.strip()
    new_available = _dedupe(available) if available else list(cur["available"])
    if not new_available:
        new_available = list(DEFAULT_AVAILABLE)
    payload = {"models": new_models, "available": new_available}
    CONFIG_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    _cache = payload
    return state()
