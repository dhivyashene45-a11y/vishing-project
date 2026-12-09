"""
GET /api/v1/investigator/events: Server-Sent Events for the dashboard (web-interface/events.php
proxies it, so the investigator's token never reaches the browser's JavaScript).

Events (no call data, see services/live_updates.py):
  event: hello   data: {"live": true|false}          once, after connecting
  event: change  data: {"topic", "collection", "changes", "seq"}
  event: ping    data: {}                             every PING_SECONDS, so both sides see a dead link
The stream ends after MAX_SECONDS; the browser reconnects (retry) and is authenticated again.
"""
import asyncio
import json
import time

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from ...core.firebase import current_investigator, get_db
from ...services.live_updates import hub

router = APIRouter()
PING_SECONDS = 15.0
MAX_SECONDS = 25 * 60.0


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@router.get("/investigator/events")
async def events(request: Request, user: dict = Depends(current_investigator)):
    await asyncio.to_thread(hub.start, get_db())
    queue = hub.subscribe()

    async def stream():
        end = time.monotonic() + MAX_SECONDS
        try:
            yield "retry: 5000\n\n"
            yield sse("hello", {"live": hub.live()})
            while time.monotonic() < end:
                if await request.is_disconnected():
                    break
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=min(PING_SECONDS, end - time.monotonic()))
                    yield sse("change", event)
                except asyncio.TimeoutError:
                    yield sse("ping", {"live": hub.live()})
        finally:
            hub.unsubscribe(queue)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
