import json
from pathlib import Path

from dotenv import load_dotenv
from fastapi import APIRouter
from openai import OpenAI
from pydantic import BaseModel

load_dotenv(Path(__file__).parent.parent.parent / ".env")
client = OpenAI()
router = APIRouter()


class ExplainRequest(BaseModel):
    text: str
    passage: str


@router.post("/explain")
async def explain(req: ExplainRequest):
    word_count = len(req.text.strip().split())
    mode = "word" if word_count == 1 else ("phrase" if word_count <= 6 else "sentence")

    if mode == "word":
        prompt = f"""You are an English vocabulary explainer for Vietnamese IELTS learners.

Word: "{req.text}"
Passage context (for example usage): "{req.passage[:600]}"

Return ONLY valid JSON:
{{
  "type": "word",
  "word": "{req.text}",
  "ipa": "...",
  "pos": "...(e.g. noun, verb, adjective)",
  "vietnamese": "...(primary Vietnamese meaning)",
  "example": "...(a sentence from the passage using this word)",
  "notes": "...(collocations, common usage, or empty string)"
}}"""
    else:
        prompt = f"""You are an English language explainer for Vietnamese IELTS learners.

Selected {"phrase" if mode == "phrase" else "sentence"}: "{req.text}"
Passage context: "{req.passage[:600]}"

Return ONLY valid JSON:
{{
  "type": "{mode}",
  "text": "{req.text}",
  "vietnamese": "...(natural Vietnamese translation)",
  "contextual_meaning": "...(what it means in this context)",
  "grammar_structure": "...(grammatical breakdown)",
  "patterns": "...(key language patterns used)",
  "components": "...(how each part contributes to the overall meaning)"
}}"""

    response = client.chat.completions.create(
        model="gpt-4o",
        messages=[
            {"role": "system", "content": "You are an expert English-Vietnamese language explainer. Return only valid JSON."},
            {"role": "user", "content": prompt},
        ],
        response_format={"type": "json_object"},
        temperature=0.3,
    )
    return json.loads(response.choices[0].message.content)
