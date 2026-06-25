import asyncio
import json
import queue as stdlib_queue
import threading
from typing import Optional

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

import drive_sync
from generate_passage import PipelineConfig, run_pipeline

router = APIRouter()


@router.get("/generate")
async def generate_endpoint(
    grammar_level: str = "lv5",
    vocab_level: str = "lv5",
    word_count: int = 500,
    domain: str = "",
):
    config = PipelineConfig(
        grammar_level=grammar_level,
        vocabulary_level=vocab_level,
        word_count=word_count,
        domain=domain or None,
    )

    q: stdlib_queue.Queue = stdlib_queue.Queue()

    def on_step(step: int, total: int, label: str, detail: str = "", **extra) -> None:
        data = {"step": step, "total": total, "label": label, "detail": detail}
        data.update(extra)
        q.put(data)

    def run() -> None:
        try:
            run_pipeline(config, on_step)
            drive_sync.trigger_sync()  # new passage + decayed weights → sync
        except Exception as exc:
            q.put({"error": str(exc)})
        finally:
            q.put(None)

    threading.Thread(target=run, daemon=True).start()

    async def event_stream():
        while True:
            try:
                item = q.get_nowait()
            except stdlib_queue.Empty:
                await asyncio.sleep(0.05)
                continue
            if item is None:
                break
            yield f"data: {json.dumps(item)}\n\n"
            if "error" in item:
                break

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
