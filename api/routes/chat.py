from fastapi import APIRouter
from pydantic import BaseModel

import model_config
from openai_client import client

router = APIRouter()


class ChatMessage(BaseModel):
    role: str  # "user" | "assistant"
    content: str


class ChatRequest(BaseModel):
    messages: list[ChatMessage]
    passage: str = ""
    selection: str = ""
    explanation: str = ""  # serialized original explanation for grounding follow-ups


@router.post("/chat")
def chat(req: ChatRequest):
    system = (
        "You are a friendly English tutor for a Vietnamese IELTS learner. "
        "Answer in Vietnamese unless asked otherwise. Be concise. "
        "Use the passage as shared context.\n\n"
        f"PASSAGE:\n{req.passage[:4000]}"
        + (f'\n\nLEARNER SELECTED: "{req.selection}"' if req.selection else "")
        + (
            "\n\nThe learner is asking follow-up questions about this explanation."
            f"\nORIGINAL EXPLANATION:\n{req.explanation}"
            if req.explanation else ""
        )
    )
    msgs = [{"role": "system", "content": system}] + [m.model_dump() for m in req.messages]
    resp = client.chat.completions.create(
        model=model_config.get("chat"),
        messages=msgs,
    )
    return {"reply": resp.choices[0].message.content}
