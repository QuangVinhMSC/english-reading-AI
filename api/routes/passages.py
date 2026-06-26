import json
import re
import sqlite3
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import drive_sync
from generate_passage import lemmatize

router = APIRouter()

PASSAGES_DIR = Path(__file__).parent.parent.parent / "passages"
BASE = Path(__file__).parent.parent.parent


# ── Per-passage state (answers / score / boosted words) ─────────────────────────

def state_path(slug: str) -> Path:
    return PASSAGES_DIR / f"{slug}.state.json"


def read_state(slug: str) -> dict:
    path = state_path(slug)
    if not path.exists():
        return {"answers": {}, "results": None, "boosted_words": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"answers": {}, "results": None, "boosted_words": []}
    data.setdefault("answers", {})
    data.setdefault("results", None)
    data.setdefault("boosted_words", [])
    return data


def write_state(slug: str, state: dict) -> None:
    state_path(slug).write_text(
        json.dumps(state, ensure_ascii=False), encoding="utf-8"
    )


def parse_slug(stem: str) -> dict:
    parts = stem.split("_", 3)
    if len(parts) < 4:
        return {"grammar_level": "?", "vocab_level": "?", "domain": "?", "topic": stem}
    return {
        "grammar_level": parts[0],
        "vocab_level":   parts[1],
        "domain":        parts[2].capitalize(),
        "topic":         parts[3].replace("_", " ").title(),
    }


@router.get("/passages")
async def list_passages():
    if not PASSAGES_DIR.exists():
        return []
    result = []
    for p in sorted(PASSAGES_DIR.glob("*.txt"), key=lambda f: f.stat().st_mtime, reverse=True):
        text = p.read_text(encoding="utf-8")
        result.append({
            "slug":       p.stem,
            "word_count": len(text.split()),
            **parse_slug(p.stem),
        })
    return result


@router.get("/passages/{slug}")
async def get_passage(slug: str):
    path = PASSAGES_DIR / f"{slug}.txt"
    if not path.exists():
        raise HTTPException(status_code=404, detail="Passage not found")
    text = path.read_text(encoding="utf-8")
    return {"slug": slug, "text": text, "word_count": len(text.split()), **parse_slug(slug)}


# Sidecars written alongside a passage's .txt (see CLAUDE.md "Sidecar & Config Files").
_SIDECAR_SUFFIXES = [
    ".txt", ".grammar.json", ".grammar-explained.json", ".questions.json", ".state.json",
]


@router.delete("/passages/{slug}")
async def delete_passage(slug: str):
    path = PASSAGES_DIR / f"{slug}.txt"
    if not path.exists():
        raise HTTPException(status_code=404, detail="Passage not found")
    removed = []
    for suffix in _SIDECAR_SUFFIXES:
        f = PASSAGES_DIR / f"{slug}{suffix}"
        if f.exists():
            f.unlink()
            removed.append(f.name)
    drive_sync.delete_passage(slug)   # mirror the deletion to Drive (background, guarded)
    return {"deleted": True, "slug": slug, "removed": removed}


# ── Vocab endpoints ────────────────────────────────────────────────────────────

@router.get("/passages/{slug}/vocab")
async def get_vocab(slug: str):
    path = PASSAGES_DIR / f"{slug}.txt"
    if not path.exists():
        raise HTTPException(status_code=404, detail="Passage not found")
    passage = path.read_text(encoding="utf-8")
    words = _scan_vocab(passage)
    return {"words": words}


class WordRef(BaseModel):
    id: int
    db: str  # "words" or "newwords"


class ApplyDecayRequest(BaseModel):
    heavy: list[WordRef] = []
    boost: list[WordRef] = []


class BoostRequest(BaseModel):
    word: str
    slug: str = ""  # when set, record the word in that passage's boosted list


class StateRequest(BaseModel):
    answers: dict = {}
    results: dict | None = None


def _record_boosted_word(slug: str, word: str) -> None:
    """Append a boosted word (deduped) to a passage's state file."""
    if not slug or not (PASSAGES_DIR / f"{slug}.txt").exists():
        return
    state = read_state(slug)
    if word not in state["boosted_words"]:
        state["boosted_words"].append(word)
        write_state(slug, state)


@router.get("/passages/{slug}/state")
async def get_state(slug: str):
    return read_state(slug)


@router.put("/passages/{slug}/state")
async def put_state(slug: str, req: StateRequest):
    if not (PASSAGES_DIR / f"{slug}.txt").exists():
        raise HTTPException(status_code=404, detail="Passage not found")
    state = read_state(slug)
    state["answers"] = req.answers
    state["results"] = req.results
    write_state(slug, state)
    drive_sync.trigger_sync()
    return {"saved": True}


@router.post("/words/boost")
async def boost_word(req: BoostRequest):
    word = req.word.strip().lower()
    base = lemmatize(word)
    candidates = list({word, base})
    for db_name in ("words", "newwords"):
        conn = sqlite3.connect(BASE / f"{db_name}.db")
        try:
            ph = ",".join("?" * len(candidates))
            row = conn.execute(
                f"SELECT id, word, weight FROM words WHERE word IN ({ph}) LIMIT 1",
                candidates,
            ).fetchone()
            if row:
                wid, matched, old_weight = row
                new_weight = min(old_weight * 1.25, 1.25)
                conn.execute("UPDATE words SET weight = ? WHERE id = ?", (new_weight, wid))
                conn.commit()
                _record_boosted_word(req.slug, matched)
                drive_sync.trigger_sync()
                return {
                    "found": True,
                    "input": req.word,
                    "base_form": base,
                    "matched": matched,
                    "new_weight": round(new_weight, 4),
                    "db": db_name,
                }
        finally:
            conn.close()
    return {"found": False, "input": req.word, "base_form": base}


@router.post("/passages/{slug}/apply-decay")
async def apply_decay(slug: str, req: ApplyDecayRequest):
    if not (PASSAGES_DIR / f"{slug}.txt").exists():
        raise HTTPException(status_code=404, detail="Passage not found")

    db_conns: dict[str, sqlite3.Connection] = {}
    try:
        for item in req.heavy:
            conn = db_conns.setdefault(item.db, sqlite3.connect(BASE / f"{item.db}.db"))
            conn.execute(
                "UPDATE words SET weight = weight * 0.5 WHERE id = ?", (item.id,)
            )
        for item in req.boost:
            conn = db_conns.setdefault(item.db, sqlite3.connect(BASE / f"{item.db}.db"))
            conn.execute(
                "UPDATE words SET weight = MIN(weight * 1.25, 1.25) WHERE id = ?", (item.id,)
            )
        for conn in db_conns.values():
            conn.commit()
    finally:
        for conn in db_conns.values():
            conn.close()

    drive_sync.trigger_sync()
    return {"updated": len(req.heavy) + len(req.boost)}


def _scan_vocab(passage: str) -> list[dict]:
    normalized = passage.lower()
    raw_tokens = set(re.sub(r"[^a-z\s]", "", normalized).split())
    all_forms = raw_tokens | {lemmatize(t) for t in raw_tokens}

    seen: dict[tuple, dict] = {}

    for db_name in ("words", "newwords"):
        conn = sqlite3.connect(BASE / f"{db_name}.db")
        try:
            if all_forms:
                ph = ",".join("?" * len(all_forms))
                for r in conn.execute(
                    f"SELECT id, word, pos, cefr, weight FROM words WHERE word IN ({ph})",
                    list(all_forms),
                ).fetchall():
                    seen[(r[0], db_name)] = {
                        "id": r[0], "word": r[1], "pos": r[2],
                        "cefr": r[3], "weight": round(r[4], 4), "db": db_name,
                    }
            for r in conn.execute(
                "SELECT id, word, pos, cefr, weight FROM words WHERE word LIKE '% %'"
            ).fetchall():
                if r[1].lower() in normalized:
                    seen[(r[0], db_name)] = {
                        "id": r[0], "word": r[1], "pos": r[2],
                        "cefr": r[3], "weight": round(r[4], 4), "db": db_name,
                    }
        finally:
            conn.close()

    words = list(seen.values())
    words.sort(key=lambda w: w["weight"])
    return words
