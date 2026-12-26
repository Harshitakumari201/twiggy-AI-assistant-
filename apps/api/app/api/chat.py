"""SSE chat endpoint backed by LangGraph Genie."""

import json
from collections.abc import AsyncGenerator

from fastapi import APIRouter, Depends, Query
from sse_starlette.sse import EventSourceResponse

from app.agent.graph import (
    delete_user_thread,
    list_user_threads,
    load_thread_history,
    stream_genie_events,
)
from app.agent.llm import has_llm_api_key
from app.core.security import get_current_user
from app.models.entities import User
from app.schemas.dto import ChatStreamRequest

router = APIRouter(prefix="/api/chat", tags=["chat"])


@router.get("/threads")
async def chat_threads(
    user: User = Depends(get_current_user),
) -> dict:
    """List previous chat threads owned by the authenticated user."""
    threads = await list_user_threads(user.id)
    return {"threads": threads}


@router.delete("/threads/{thread_id}")
async def remove_chat_thread(
    thread_id: str,
    user: User = Depends(get_current_user),
) -> dict:
    """Delete a previous chat thread owned by the authenticated user."""
    await delete_user_thread(user.id, thread_id)
    return {"status": "deleted", "thread_id": thread_id}


@router.get("/history")
async def chat_history(
    thread_id: str = Query(..., min_length=1, max_length=128),
    user: User = Depends(get_current_user),
) -> dict:
    """Return persisted messages and tool traces for the authenticated user's thread."""
    messages = await load_thread_history(user.id, thread_id)
    return {"thread_id": thread_id, "messages": messages}


@router.post("/stream")
async def chat_stream(
    payload: ChatStreamRequest,
    user: User = Depends(get_current_user),
) -> EventSourceResponse:
    if not has_llm_api_key():
        async def missing_key_stream() -> AsyncGenerator[dict[str, str], None]:
            msg = (
                "No LLM API key is configured. Set `GEMINI_API_KEY` (or switch `LLM_PROVIDER` "
                "to `groq`/`openrouter` with the matching key) in `.env` and restart the API."
            )
            yield {"event": "error", "data": json.dumps({"message": msg})}
            yield {"event": "done", "data": json.dumps({"thread_id": payload.thread_id or "", "tool_calls": 0})}

        return EventSourceResponse(missing_key_stream())

    return EventSourceResponse(
        stream_genie_events(user, payload.message, thread_id=payload.thread_id)
    )
