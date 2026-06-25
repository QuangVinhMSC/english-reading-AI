import json

from fastapi import APIRouter
from pydantic import BaseModel

import model_config
from openai_client import client

router = APIRouter()


class ExplainRequest(BaseModel):
    text: str
    passage: str
    sentence: str = ""


@router.post("/explain")
def explain(req: ExplainRequest):
    word_count = len(req.text.strip().split())
    mode = "word" if word_count == 1 else ("phrase" if word_count <= 6 else "sentence")

    if mode == "word":
        sentence = req.sentence.strip()
        if sentence:
            context_block = f'''The word appears in THIS sentence (use it verbatim as sentence_en):
"{sentence}"

Wider passage (for reference only): "{req.passage[:600]}"'''
            sentence_field = '"sentence_en": "...(copy the given sentence VERBATIM)",'
        else:
            context_block = f'Passage context: "{req.passage[:1200]}"'
            sentence_field = '"sentence_en": "...(the full sentence from the passage that contains the word, copied VERBATIM)",'

        prompt = f"""You are an English vocabulary explainer for Vietnamese IELTS learners.

Word: "{req.text}"
{context_block}

Explain the word AS IT IS USED in that sentence. Return ONLY valid JSON:
{{
  "type": "word",
  "headword": "...(dictionary base/lemma form, e.g. 'develop' for 'developing', 'run' for 'running'. NOT the inflected form)",
  "surface": "...(the word exactly as it appears in the sentence)",
  "ipa": "/.../  (IPA transcription of the headword)",
  "pos": "...(part of speech AS USED HERE: noun, verb, adjective, adverb, ...)",
  "cefr": "...(one of A1, A2, B1, B2, C1, C2)",
  {sentence_field}
  "sentence_vi": "...(natural Vietnamese translation of that whole sentence)",
  "target_en": "...(the exact substring of sentence_en to highlight — the word as it appears, must be an exact substring of sentence_en)",
  "target_vi": "...(the exact substring of sentence_vi that realizes this word's meaning — must be an exact substring of sentence_vi; if no clean contiguous span exists, return the closest word(s); NEVER invent text not present in sentence_vi)",
  "meaning_note": "...(ONLY if the word is used in an uncommon, idiomatic, or context-specific sense — semantic shift, collocation, phrasal verb, or grammatical construction — explain WHY it takes that meaning. If the word is used in its ordinary sense, return an empty string)",
  "synonyms": [
    {{"word": "...", "note": "...(when it can or cannot substitute here; nuance, register, typical context)"}}
  ]
}}

Rules:
- headword must be the lemma, not the inflected surface form.
- sentence_en must be the sentence that actually contains the word, copied verbatim.
- target_en must be an exact substring of sentence_en; target_vi must be an exact substring of sentence_vi.
- meaning_note must be "" (empty string) for ordinary usage.
- synonyms: 0 to 4 items; return an empty array [] when none are close."""
    else:
        prompt = f"""You are an English language explainer for Vietnamese IELTS learners.

Selected {"phrase" if mode == "phrase" else "sentence"}: "{req.text}"
Passage context: "{req.passage[:600]}"

Return ONLY valid JSON with exactly these two explanation sections:
{{
  "type": "{mode}",
  "text": "{req.text}",
  "translation": "...(a natural, accurate Vietnamese translation of the entire selection)",
  "grammar": "...(in Vietnamese, a clear explanation of the sentence structure, grammatical patterns, and any important constructions used)"
}}

Do NOT include any vocabulary breakdown or per-word analysis."""

    response = client.chat.completions.create(
        model=model_config.get("explain"),
        messages=[
            {"role": "system", "content": "You are an expert English-Vietnamese language explainer. Return only valid JSON."},
            {"role": "user", "content": prompt},
        ],
        response_format={"type": "json_object"},
        temperature=0.3,
    )
    return json.loads(response.choices[0].message.content)
