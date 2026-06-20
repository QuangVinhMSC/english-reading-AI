from pathlib import Path

from dotenv import load_dotenv
from fastapi import APIRouter
from openai import OpenAI
from pydantic import BaseModel

load_dotenv(Path(__file__).parent.parent.parent / ".env")
client = OpenAI()
router = APIRouter()


class ChatMessage(BaseModel):
    role: str  # "user" | "assistant"
    content: str


class ChatRequest(BaseModel):
    messages: list[ChatMessage]
    passage: str = ""
    selection: str = ""


@router.post("/chat")
async def chat(req: ChatRequest):
    system = (
        "You are a friendly English tutor for a Vietnamese IELTS learner. "
        "Answer in Vietnamese unless asked otherwise. Be concise. "
        "Use the passage as shared context.\n\n"
        f"PASSAGE:\n{req.passage[:4000]}"
        + (f'\n\nLEARNER SELECTED: "{req.selection}"' if req.selection else "")
    )
    msgs = [{"role": "system", "content": system}] + [m.model_dump() for m in req.messages]
    resp = client.chat.completions.create(
        model="gpt-5.5",
        messages=msgs,
    )
    return {"reply": resp.choices[0].message.content}
