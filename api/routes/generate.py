import asyncio
import json
import queue as stdlib_queue
import threading
import uuid

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

import drive_sync
from generate_passage import PipelineConfig, run_pipeline

router = APIRouter()


class GenerationCancelled(Exception):
    """Raised inside the pipeline (via on_step) to abort a running generation."""


# Active jobs: job_id -> cancel Event. A job registers on start and is removed when
# its pipeline thread finishes (success, error, or cancellation).
_jobs: dict[str, threading.Event] = {}


@router.post("/generate/{job_id}/cancel")
async def cancel_generation(job_id: str):
    cancel = _jobs.get(job_id)
    if cancel is None:
        raise HTTPException(status_code=404, detail="No such generation job")
    cancel.set()
    return {"cancelling": True, "job_id": job_id}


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
    job_id = uuid.uuid4().hex
    cancel = threading.Event()
    _jobs[job_id] = cancel

    def on_step(step: int, total: int, label: str, detail: str = "", **extra) -> None:
        # Cancel at step boundaries — this stops the remaining expensive model calls.
        # The final step is allowed through so an already-saved passage still streams.
        if cancel.is_set() and step < total:
            raise GenerationCancelled()
        data = {"step": step, "total": total, "label": label, "detail": detail}
        data.update(extra)
        q.put(data)

    def run() -> None:
        try:
            run_pipeline(config, on_step)
            drive_sync.trigger_sync()  # new passage + decayed weights → sync
        except GenerationCancelled:
            q.put({"cancelled": True})
        except Exception as exc:
            q.put({"error": str(exc)})
        finally:
            _jobs.pop(job_id, None)
            q.put(None)

    threading.Thread(target=run, daemon=True).start()

    async def event_stream():
        yield f"data: {json.dumps({'job_id': job_id})}\n\n"
        while True:
            try:
                item = q.get_nowait()
            except stdlib_queue.Empty:
                await asyncio.sleep(0.05)
                continue
            if item is None:
                break
            yield f"data: {json.dumps(item)}\n\n"
            if "error" in item or "cancelled" in item:
                break

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
