from pathlib import Path

from fastapi import APIRouter, HTTPException

router = APIRouter()

PASSAGES_DIR = Path(__file__).parent.parent.parent / "passages"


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
