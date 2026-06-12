import json
import sqlite3
from pathlib import Path

from dotenv import load_dotenv
from fastapi import APIRouter
from openai import OpenAI
from pydantic import BaseModel

load_dotenv(Path(__file__).parent.parent.parent / ".env")
client = OpenAI()
router = APIRouter()
BASE = Path(__file__).parent.parent.parent


class EvaluateRequest(BaseModel):
    original: str
    translation: str


@router.post("/evaluate-translation")
async def evaluate_translation(req: EvaluateRequest):
    prompt = f"""You are an IELTS reading comprehension evaluator for Vietnamese learners.

Compare the original English passage with the user's Vietnamese translation and evaluate semantic comprehension.
Multiple valid phrasings can score high — judge understanding, not exact wording.

--- ORIGINAL ENGLISH PASSAGE ---
{req.original}

--- USER'S VIETNAMESE TRANSLATION ---
{req.translation}

Return ONLY valid JSON:
{{
  "score": <integer 0-100>,
  "main_idea": "...(how well the main idea was captured — in Vietnamese)",
  "detail_understanding": "...(accuracy of specific details — in Vietnamese)",
  "implied_accuracy": "...(accuracy of implied/inferred meanings — in Vietnamese)",
  "missing_concepts": ["...", "..."],
  "feedback": "...(overall feedback in Vietnamese)",
  "suggestions": "...(specific improvement suggestions in Vietnamese)",
  "misunderstood_words": ["word1", "word2", "..."]
}}

For misunderstood_words: list only English vocabulary items (single words or short fixed phrases) from the passage that appear misunderstood or omitted. Exclude grammar concepts and function words."""

    response = client.chat.completions.create(
        model="gpt-4o",
        messages=[
            {"role": "system", "content": "You are an expert IELTS comprehension evaluator. Return only valid JSON."},
            {"role": "user", "content": prompt},
        ],
        response_format={"type": "json_object"},
        temperature=0.3,
    )
    result = json.loads(response.choices[0].message.content)

    misunderstood = [w.strip().lower() for w in result.get("misunderstood_words", []) if w.strip()]
    if misunderstood:
        inserted = _handle_misunderstood_words(misunderstood)
        result["new_words_saved"] = inserted

    return result


def _handle_misunderstood_words(words: list[str]) -> int:
    """Skip words already in either DB; classify and insert unknown ones into newwords.db."""
    words_conn    = sqlite3.connect(BASE / "words.db")
    newwords_conn = sqlite3.connect(BASE / "newwords.db")
    try:
        ph = ",".join("?" * len(words))
        known = {r[0] for r in words_conn.execute(
            f"SELECT word FROM words WHERE word IN ({ph})", words
        ).fetchall()}
        known |= {r[0] for r in newwords_conn.execute(
            f"SELECT word FROM words WHERE word IN ({ph})", words
        ).fetchall()}

        new_words = [w for w in words if w not in known]
        if not new_words:
            return 0

        classified = _classify_words(new_words)
        count = 0
        for item in classified:
            newwords_conn.execute(
                "INSERT OR IGNORE INTO words (word, pos, cefr, domain, weight) VALUES (?,?,?,?,?)",
                (item["word"], item["pos"], item["cefr"], int(item["domain"]), 1.0),
            )
            count += 1
        newwords_conn.commit()
        return count
    finally:
        words_conn.close()
        newwords_conn.close()


def _classify_words(words: list[str]) -> list[dict]:
    prompt = f"""Classify each English word. Provide pos, CEFR level, and domain number.

pos options: noun, verb, adjective, adverb, determiner, preposition, conjunction, pronoun, other
cefr options: A1, A2, B1, B2, C1, C2
domain: 1=Science 2=Technology 3=Health 4=Psychology 5=Education 6=Environment 7=History
        8=Business 9=Economics 10=Sociology 11=Law 12=Politics 13=Crime 14=Culture 15=Art
        16=Media 17=Transportation 18=Sports 19=Travel 20=Architecture 21=General

Return ONLY valid JSON:
{{"words": [{{"word": "...", "pos": "...", "cefr": "...", "domain": <int>}}, ...]}}

Words: {json.dumps(words)}"""

    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": "You are a vocabulary classifier. Return only valid JSON."},
            {"role": "user", "content": prompt},
        ],
        response_format={"type": "json_object"},
        temperature=0.0,
    )
    return json.loads(response.choices[0].message.content).get("words", [])
