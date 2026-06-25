import json
import re
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import drive_sync
import model_config
from api.routes import passages as passages_state
from openai_client import client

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
def get_questions(slug: str):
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
def evaluate_answers(slug: str, req: EvaluateAnswersRequest):
    cache_path = PASSAGES_DIR / f"{slug}.questions.json"
    if not cache_path.exists():
        raise HTTPException(status_code=404, detail="Questions not found — generate them first")

    questions = json.loads(cache_path.read_text(encoding="utf-8"))["questions"]

    # Open-ended answers are graded against the passage itself (not the cached
    # answer key), so a flawed generated key can't mark a passage-correct answer wrong.
    passage_path = PASSAGES_DIR / f"{slug}.txt"
    passage_text = passage_path.read_text(encoding="utf-8") if passage_path.exists() else ""

    results = []
    text_indices = []

    for q in questions:
        qid = str(q["id"])
        user_ans = req.answers.get(qid, "").strip()

        explanation = (q.get("explanation") or "").strip() or "No explanation provided."
        if q.get("options") is not None:
            correct = user_ans.lower() == q["answer"].strip().lower()
            results.append({
                "id": q["id"],
                "correct": correct,
                "user_answer": user_ans,
                "correct_answer": q["answer"],
                "explanation": explanation,
                "quote": q.get("quote", ""),
            })
        else:
            text_indices.append(len(results))
            results.append({
                "id": q["id"],
                "correct": False,
                "user_answer": user_ans,
                "correct_answer": q["answer"],
                "explanation": explanation,
                "quote": q.get("quote", ""),
                "question": q["question"],
            })

    if text_indices:
        text_items = [results[i] for i in text_indices]
        _grade_text_answers(text_items, passage_text)
        for i, idx in enumerate(text_indices):
            results[idx]["correct"] = text_items[i]["correct"]
            results[idx]["explanation"] = text_items[i]["explanation"]
            results[idx]["quote"] = text_items[i]["quote"]
            results[idx].pop("question", None)

    score = sum(1 for r in results if r["correct"])
    total = len(results)

    payload = {
        "score": score,
        "total": total,
        "percent": round(score / total * 100) if total else 0,
        "results": results,
    }

    # Persist answers + score so they survive restarts, and sync to Drive.
    state = passages_state.read_state(slug)
    state["answers"] = req.answers
    state["results"] = payload
    passages_state.write_state(slug, state)
    drive_sync.trigger_sync()

    return payload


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
        model=model_config.get("questions"),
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


def _norm(s: str) -> str:
    """Lowercase, straighten curly quotes, and collapse whitespace for matching."""
    s = s.replace("’", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", s).strip().lower()


def _split_paragraphs(passage: str) -> list[str]:
    """Split the passage on blank lines (paragraphs A, B, C, … are blank-separated)."""
    return [p.strip() for p in re.split(r"\n\s*\n", passage) if p.strip()]


def _paragraph_for(quote: str, paragraphs: list[str], passage: str) -> str:
    """Return the paragraph that contains the question's quote.

    The quote is verbatim passage text, so it reliably locates the relevant
    paragraph. Falls back to the whole passage when there's no quote or no match.
    """
    snippet = _norm(quote)[:40]
    if snippet:
        for p in paragraphs:
            if snippet in _norm(p):
                return p
    return passage


def _grade_text_answers(items: list[dict], passage: str) -> None:
    """Grade open-ended answers against the passage, not the cached answer key.

    Each question is judged against only its own related paragraph (located via the
    question's quote), all in a single batched call. The model returns a
    passage-grounded reason plus a supporting verbatim quote, which replace the
    originally generated explanation/quote so every answer carries an explanation.
    """
    if not items:
        return

    paragraphs = _split_paragraphs(passage)
    blocks = "\n\n---\n\n".join(
        f'{i + 1}. PARAGRAPH:\n{_paragraph_for(it.get("quote", ""), paragraphs, passage)}\n\n'
        f'Question: {it.get("question", "")}\n'
        f'User answer: "{it["user_answer"]}"'
        for i, it in enumerate(items)
    )

    prompt = f"""You are grading a learner's short answers to reading-comprehension questions.
Each item below has its own PARAGRAPH from the reading passage. Judge each answer ONLY against
its paragraph: is it a correct answer to that question according to the paragraph? Accept
synonyms, paraphrases, and minor spelling errors when the core meaning matches. Do not require
exact wording. Mark empty answers incorrect.

For EVERY item give a short "reason" (one sentence, grounded in the paragraph) and a "quote":
a verbatim phrase or sentence copied from that paragraph that supports your judgment.

{blocks}

Return ONLY valid JSON with one entry per item:
{{"grades": [{{"index": 1, "correct": true, "reason": "...", "quote": "...verbatim paragraph text..."}}, ...]}}"""

    response = client.chat.completions.create(
        model=model_config.get("grading"),
        messages=[
            {"role": "system", "content": "You grade answers strictly against the paragraph shown for each one. Return only valid JSON."},
            {"role": "user", "content": prompt},
        ],
        response_format={"type": "json_object"},
        temperature=0.0,
    )
    grades = json.loads(response.choices[0].message.content).get("grades", [])
    by_index = {g.get("index"): g for g in grades if isinstance(g, dict)}
    for i, it in enumerate(items):
        g = by_index.get(i + 1, {})
        it["correct"] = bool(g.get("correct", False))
        reason = (g.get("reason") or "").strip()
        quote = (g.get("quote") or "").strip()
        # Guarantee every answer keeps an explanation, even if the model omits one.
        if reason:
            it["explanation"] = reason
        elif not it.get("explanation"):
            it["explanation"] = "Graded against the related paragraph."
        if quote:
            it["quote"] = quote
