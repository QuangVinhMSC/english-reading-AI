import json
import sqlite3
from pathlib import Path

from dotenv import load_dotenv
from fastapi import APIRouter, HTTPException
from openai import OpenAI

load_dotenv(Path(__file__).parent.parent.parent / ".env")
client = OpenAI()
router = APIRouter()

PASSAGES_DIR = Path(__file__).parent.parent.parent / "passages"
BASE = Path(__file__).parent.parent.parent


@router.get("/passages/{slug}/grammar")
async def get_grammar(slug: str):
    if not (PASSAGES_DIR / f"{slug}.txt").exists():
        raise HTTPException(status_code=404, detail="Passage not found")

    cache_path = PASSAGES_DIR / f"{slug}.grammar-explained.json"
    if cache_path.exists():
        return json.loads(cache_path.read_text(encoding="utf-8"))

    passage_text = (PASSAGES_DIR / f"{slug}.txt").read_text(encoding="utf-8")
    grammar_level = slug.split("_", 1)[0]  # e.g. "lv5"

    grammar_rows = _load_grammar_rows(slug)
    data = _explain_grammar(passage_text, grammar_rows, grammar_level)
    data["slug"] = slug

    cache_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


def _load_grammar_rows(slug: str) -> list[dict]:
    sidecar = PASSAGES_DIR / f"{slug}.grammar.json"
    if not sidecar.exists():
        return []
    grammar_ids = json.loads(sidecar.read_text(encoding="utf-8")).get("grammar_ids", [])
    if not grammar_ids:
        return []
    conn = sqlite3.connect(BASE / "grammar.db")
    try:
        ph = ",".join("?" * len(grammar_ids))
        rows = conn.execute(
            f"SELECT id, grammar, level, category FROM grammar WHERE id IN ({ph})",
            grammar_ids,
        ).fetchall()
        return [{"id": r[0], "grammar": r[1], "level": r[2], "category": r[3]} for r in rows]
    finally:
        conn.close()


def _explain_grammar(passage: str, grammar_rows: list[dict], grammar_level: str) -> dict:
    if grammar_rows:
        structures_text = "\n".join(
            f"- id={g['id']}  [{g['level']}] {g['grammar']}  ({g['category']})"
            for g in grammar_rows
        )
        structures_instruction = (
            f"Explain these specific grammar structures as they appear in the passage:\n{structures_text}"
        )
    else:
        structures_instruction = (
            f"Identify 3–5 grammar structures present in this passage "
            f"(grammar level: {grammar_level}), then explain each one."
        )

    prompt = f"""You are a grammar explainer for Vietnamese IELTS learners (B1–C1 level).

{structures_instruction}

For each structure:
1. Find ONE verbatim sentence from the passage that best demonstrates it.
2. Write a detailed explanation covering: what it is, how it is formed, when to use it, and common mistakes.

Return ONLY valid JSON:
{{
  "grammar_points": [
    {{
      "id": <integer or null>,
      "name": "<human-readable structure name>",
      "level": "<CEFR level, e.g. B2>",
      "category": "<grammar category>",
      "explanation": "<2-4 sentence overview>",
      "form": "<structural formula / pattern>",
      "when_to_use": "<register and context guidance>",
      "common_mistakes": "<1-2 typical learner errors>",
      "example": "<verbatim sentence copied from the passage>"
    }}
  ]
}}

--- PASSAGE ---
{passage}"""

    response = client.chat.completions.create(
        model="gpt-4o",
        messages=[
            {"role": "system", "content": "You are an expert English grammar explainer. Return only valid JSON."},
            {"role": "user", "content": prompt},
        ],
        response_format={"type": "json_object"},
        temperature=0.3,
    )
    return json.loads(response.choices[0].message.content)
