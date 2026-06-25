import sqlite3
from pathlib import Path

from fastapi import APIRouter

router = APIRouter()

BASE = Path(__file__).parent.parent.parent

DOMAIN_NAMES = {
    1: "Science", 2: "Technology", 3: "Health", 4: "Psychology",
    5: "Education", 6: "Environment", 7: "History", 8: "Business",
    9: "Economics", 10: "Sociology", 11: "Law", 12: "Politics",
    13: "Crime", 14: "Culture", 15: "Art", 16: "Media",
    17: "Transportation", 18: "Sports", 19: "Travel", 20: "Architecture",
    21: "General",
}

_APPEARED_EXPR = "COUNT(CASE WHEN weight != 1.0 THEN 1 END) * 100.0 / COUNT(*)"


_EMPTY_STATS = {
    "summary": {"vocab_total": 0, "vocab_appeared": 0, "grammar_total": 0, "grammar_appeared": 0},
    "words": {"by_cefr": [], "by_domain": []},
    "grammar": {"by_cefr": []},
    "newwords": {"total": 0, "by_cefr": []},
}


@router.get("/stats")
def get_stats(source: str = "local"):
    base = (BASE / ".drive_temp") if source == "remote" else BASE
    # Guard: a comparison source may be missing its DBs.
    if not all((base / db).exists() for db in ("words.db", "grammar.db", "newwords.db")):
        return _EMPTY_STATS
    return compute_stats(base)


def compute_stats(base: Path) -> dict:
    words_conn    = sqlite3.connect(base / "words.db")
    grammar_conn  = sqlite3.connect(base / "grammar.db")
    newwords_conn = sqlite3.connect(base / "newwords.db")
    try:
        words_by_cefr = [
            {
                "cefr": r[0], "count": r[1],
                "appeared_pct": round(r[2], 1), "avg_weight": round(r[3], 4),
            }
            for r in words_conn.execute(
                f"SELECT cefr, COUNT(*), {_APPEARED_EXPR}, AVG(weight) "
                "FROM words GROUP BY cefr ORDER BY cefr"
            ).fetchall()
        ]
        words_by_domain = [
            {
                "domain": DOMAIN_NAMES.get(r[0], str(r[0])), "count": r[1],
                "appeared_pct": round(r[2], 1), "avg_weight": round(r[3], 4),
            }
            for r in words_conn.execute(
                f"SELECT domain, COUNT(*), {_APPEARED_EXPR}, AVG(weight) "
                "FROM words GROUP BY domain ORDER BY domain"
            ).fetchall()
        ]
        grammar_by_cefr = [
            {
                "cefr": r[0], "count": r[1],
                "appeared_pct": round(r[2], 1), "avg_weight": round(r[3], 4),
            }
            for r in grammar_conn.execute(
                f"SELECT level, COUNT(*), {_APPEARED_EXPR}, AVG(weight) "
                "FROM grammar GROUP BY level ORDER BY level"
            ).fetchall()
        ]
        newwords_total = newwords_conn.execute("SELECT COUNT(*) FROM words").fetchone()[0]
        newwords_by_cefr = [
            {"cefr": r[0], "count": r[1]}
            for r in newwords_conn.execute(
                "SELECT cefr, COUNT(*) FROM words GROUP BY cefr ORDER BY cefr"
            ).fetchall()
        ]

        vr = words_conn.execute(
            "SELECT COUNT(*), COUNT(CASE WHEN weight != 1.0 THEN 1 END) FROM words"
        ).fetchone()
        gr = grammar_conn.execute(
            "SELECT COUNT(*), COUNT(CASE WHEN weight != 1.0 THEN 1 END) FROM grammar"
        ).fetchone()

        return {
            "summary": {
                "vocab_total":      vr[0],
                "vocab_appeared":   vr[1],
                "grammar_total":    gr[0],
                "grammar_appeared": gr[1],
            },
            "words":    {"by_cefr": words_by_cefr, "by_domain": words_by_domain},
            "grammar":  {"by_cefr": grammar_by_cefr},
            "newwords": {"total": newwords_total, "by_cefr": newwords_by_cefr},
        }
    finally:
        words_conn.close()
        grammar_conn.close()
        newwords_conn.close()
