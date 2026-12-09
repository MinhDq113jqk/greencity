from __future__ import annotations

import asyncio
import json
import time
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from app.core.policy import UserContext, get_current_user_context
from app.services.realtime_events import RealtimeEventBroker

router = APIRouter(prefix="/realtime", tags=["Realtime"])

Context = Annotated[UserContext, Depends(get_current_user_context)]
DEFAULT_KEEPALIVE_SECONDS = 20.0
DEFAULT_MAX_STREAM_SECONDS = 300.0


@router.get("/events")
async def stream_realtime_events(request: Request, context: Context):
    context.assert_active_site()
    broker: RealtimeEventBroker = request.app.state.realtime_broker
    keepalive_seconds = float(getattr(request.app.state, "realtime_keepalive_seconds", DEFAULT_KEEPALIVE_SECONDS))
    max_stream_seconds = float(getattr(request.app.state, "realtime_stream_max_seconds", DEFAULT_MAX_STREAM_SECONDS))
    loop = asyncio.get_running_loop()
    auth_session_id = getattr(request.state, "auth_session_id", None)
    subscription = broker.subscribe(context, loop, auth_session_id=auth_session_id)

    async def event_stream():
        deadline = time.monotonic() + max_stream_seconds
        try:
            yield 'event: ready\ndata: {"ok":true}\n\n'
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or await request.is_disconnected():
                    break
                wait_timeout = min(keepalive_seconds, remaining)
                try:
                    payload = await asyncio.wait_for(subscription.queue.get(), timeout=wait_timeout)
                except TimeoutError:
                    if await request.is_disconnected():
                        break
                    yield ": keepalive\n\n"
                    continue
                if payload is None:
                    break
                yield f"event: update\ndata: {json.dumps(payload, separators=(',', ':'))}\n\n"
        except asyncio.CancelledError:
            raise
        finally:
            broker.unsubscribe(subscription)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "private, no-store",
            "X-Accel-Buffering": "no",
        },
    )
