import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

sys.path.insert(0, str(Path(__file__).parent.parent))

from api.routes import chat, evaluate, explain, generate, grammar, passages, questions, stats

app = FastAPI(title="IELTS Passage Generator")

app.include_router(generate.router, prefix="/api")
app.include_router(passages.router, prefix="/api")
app.include_router(questions.router, prefix="/api")
app.include_router(grammar.router, prefix="/api")
app.include_router(stats.router, prefix="/api")
app.include_router(explain.router, prefix="/api")
app.include_router(evaluate.router, prefix="/api")
app.include_router(chat.router, prefix="/api")

FRONTEND = Path(__file__).parent.parent / "frontend"


@app.get("/")
async def home():
    return FileResponse(FRONTEND / "index.html")


@app.get("/passages")
async def passages_page():
    return FileResponse(FRONTEND / "passages.html")


@app.get("/stats")
async def stats_page():
    return FileResponse(FRONTEND / "stats.html")


@app.get("/reader/{slug}")
async def reader_page(slug: str):
    return FileResponse(FRONTEND / "reader.html")


app.mount("/static", StaticFiles(directory=str(FRONTEND)), name="static")
