import json
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from fastapi import APIRouter, HTTPException
from openai import OpenAI
from pydantic import BaseModel

load_dotenv(Path(__file__).parent.parent.parent / ".env")
client = OpenAI()
router = APIRouter()

PASSAGES_DIR = Path(__file__).parent.parent.parent / "passages"


def _question_count(word_count: int) -> int:
    if word_count <= 150:
        return 3
    elif word_count <= 250:
        return 5
    elif word_count <= 400:
        return 7
    elif word_count <= 600:
        return 9
    else:
        return 12


@router.post("/passages/{slug}/questions")
async def get_questions(slug: str):
    passage_path = PASSAGES_DIR / f"{slug}.txt"
    if not passage_path.exists():
        raise HTTPException(status_code=404, detail="Passage not found")

    cache_path = PASSAGES_DIR / f"{slug}.questions.json"
    if cache_path.exists():
        return json.loads(cache_path.read_text(encoding="utf-8"))

    text = passage_path.read_text(encoding="utf-8")
    word_count = len(text.split())
    n = _question_count(word_count)

    data = _generate_questions(text, n)
    data["slug"] = slug
    data["generated_at"] = datetime.now(timezone.utc).isoformat()

    cache_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


class EvaluateAnswersRequest(BaseModel):
    answers: dict[str, str]


@router.post("/passages/{slug}/evaluate-answers")
async def evaluate_answers(slug: str, req: EvaluateAnswersRequest):
    cache_path = PASSAGES_DIR / f"{slug}.questions.json"
    if not cache_path.exists():
        raise HTTPException(status_code=404, detail="Questions not found — generate them first")

    questions = json.loads(cache_path.read_text(encoding="utf-8"))["questions"]
    results = []
    text_indices = []

    for q in questions:
        qid = str(q["id"])
        user_ans = req.answers.get(qid, "").strip()

        if q.get("options") is not None:
            correct = user_ans.lower() == q["answer"].strip().lower()
            results.append({
                "id": q["id"],
                "correct": correct,
                "user_answer": user_ans,
                "correct_answer": q["answer"],
                "explanation": q["explanation"],
                "quote": q.get("quote", ""),
            })
        else:
            text_indices.append(len(results))
            results.append({
                "id": q["id"],
                "correct": False,
                "user_answer": user_ans,
                "correct_answer": q["answer"],
                "explanation": q["explanation"],
                "quote": q.get("quote", ""),
            })

    if text_indices:
        text_items = [results[i] for i in text_indices]
        _grade_text_answers(text_items)
        for i, idx in enumerate(text_indices):
            results[idx]["correct"] = text_items[i]["correct"]

    score = sum(1 for r in results if r["correct"])
    total = len(results)

    return {
        "score": score,
        "total": total,
        "percent": round(score / total * 100) if total else 0,
        "results": results,
    }


def _generate_questions(text: str, n: int) -> dict:
    prompt = f"""You are an IELTS reading comprehension question writer.

Generate exactly {n} questions for the passage below. Use a variety of these types:
main_idea, detail_comprehension, inference, vocabulary_in_context, reference,
cause_and_effect, author_purpose, true_false_not_given, sentence_completion,
summary_completion, short_answer.

Rules:
- For MCQ types (main_idea, inference, vocabulary_in_context, author_purpose, and optionally
  detail_comprehension / cause_and_effect / reference):
  set "options": ["A. ...", "B. ...", "C. ...", "D. ..."] and "answer": the letter only ("A", "B", "C", or "D").
- For true_false_not_given:
  set "options": ["True", "False", "Not Given"] and "answer": exactly "True", "False", or "Not Given".
- For sentence_completion, summary_completion, short_answer (and any open-ended variants):
  set "options": null and "answer": expected answer string (1-6 words taken from the passage).
- Write a clear "explanation" citing the passage section that justifies the answer.
- Add a "quote" field: copy the exact short phrase or sentence from the passage (≤ 30 words)
  that most directly supports the answer. This must be verbatim text from the passage.
- Mutual exclusion: include AT MOST ONE of {{main_idea, author_purpose}} in the whole set.
  Prefer main_idea for descriptive/expository passages and author_purpose for
  argumentative/persuasive ones. Never include both.
- For vocabulary_in_context questions, add "target_word": the exact single word from the
  passage whose meaning is being tested (copy it verbatim as it appears in the passage).
- Paraphrase: question stems and MCQ options must paraphrase the passage's wording, not
  copy phrases verbatim. The "quote" field is the ONLY place where verbatim passage text
  belongs. Re-express ideas with different vocabulary and sentence structure so the task
  tests comprehension, not word-matching. (For sentence_completion / short_answer the
  expected answer may still be passage words — that is the task design — but reword the stem.)
- Number questions starting from 1.

Return ONLY valid JSON:
{{
  "questions": [
    {{
      "id": 1,
      "type": "...",
      "question": "...",
      "options": [...] or null,
      "answer": "...",
      "target_word": "...(only for vocabulary_in_context; omit otherwise)",
      "explanation": "...",
      "quote": "...verbatim passage text..."
    }}
  ]
}}

--- PASSAGE ---
{text}"""

    response = client.chat.completions.create(
        model="gpt-4o",
        messages=[
            {"role": "system", "content": "You are an expert IELTS question writer. Return only valid JSON."},
            {"role": "user", "content": prompt},
        ],
        response_format={"type": "json_object"},
        temperature=0.4,
    )
    return _dedupe_main_purpose(json.loads(response.choices[0].message.content))


def _dedupe_main_purpose(data: dict) -> dict:
    """Keep at most one of {main_idea, author_purpose}; renumber ids contiguously."""
    seen = False
    kept = []
    for q in data.get("questions", []):
        if q.get("type") in ("main_idea", "author_purpose"):
            if seen:
                continue
            seen = True
        kept.append(q)
    for i, q in enumerate(kept, 1):
        q["id"] = i
    data["questions"] = kept
    return data


def _grade_text_answers(items: list[dict]) -> None:
    if not items:
        return

    pairs = "\n".join(
        f'{i + 1}. Expected: "{it["correct_answer"]}" | User: "{it["user_answer"]}"'
        for i, it in enumerate(items)
    )

    prompt = f"""Grade each answer pair. Accept synonyms, paraphrases, and minor spelling errors as correct if the core meaning matches. Mark empty answers as incorrect.

{pairs}

Return ONLY valid JSON:
{{"grades": [{{"index": 1, "correct": true}}, ...]}}"""

    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": "You are an answer grader. Return only valid JSON."},
            {"role": "user", "content": prompt},
        ],
        response_format={"type": "json_object"},
        temperature=0.0,
    )
    grades = json.loads(response.choices[0].message.content).get("grades", [])
    for g in grades:
        idx = g["index"] - 1
        if 0 <= idx < len(items):
            items[idx]["correct"] = bool(g.get("correct", False))
