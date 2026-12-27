"""LangGraph StateGraph + persistent checkpointer + SSE event streaming."""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncGenerator
from typing import Any
from uuid import uuid4

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langgraph.errors import GraphRecursionError
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from app.agent.llm import get_llm
from app.agent.prompts import build_system_prompt
from app.agent.tools import build_mcp_langchain_tools
from app.core.config import get_settings
from app.core.db import get_session_factory, normalize_sync_database_url
from app.models.entities import User
from app.services import commerce

logger = logging.getLogger(__name__)

# Checkpointer lifecycle managed by FastAPI lifespan
_checkpointer: BaseCheckpointSaver | None = None
_postgres_cm: Any = None


async def init_checkpointer() -> BaseCheckpointSaver:
    """Initialize AsyncPostgresSaver when configured, falling back to MemorySaver."""
    global _checkpointer, _postgres_cm
    settings = get_settings()

    sync_url = normalize_sync_database_url(settings.database_url_sync or settings.database_url)
    if settings.checkpointer_backend.lower() == "postgres" and sync_url.startswith("postgresql"):
        try:
            from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

            _postgres_cm = AsyncPostgresSaver.from_conn_string(sync_url)
            saver = await _postgres_cm.__aenter__()
            await saver.setup()
            _checkpointer = saver
            logger.info("Initialized LangGraph AsyncPostgresSaver checkpointer.")
            return saver
        except Exception as exc:
            logger.warning(
                "AsyncPostgresSaver unavailable (%s); falling back to MemorySaver.",
                exc,
            )

    _checkpointer = MemorySaver()
    logger.info("Initialized LangGraph MemorySaver checkpointer.")
    return _checkpointer


async def close_checkpointer() -> None:
    global _checkpointer, _postgres_cm
    if _postgres_cm is not None:
        try:
            await _postgres_cm.__aexit__(None, None, None)
        except Exception:
            logger.exception("Error closing AsyncPostgresSaver")
        _postgres_cm = None
    _checkpointer = None


def get_checkpointer() -> BaseCheckpointSaver:
    global _checkpointer
    if _checkpointer is None:
        _checkpointer = MemorySaver()
    return _checkpointer


def build_genie_graph(
    user: User,
    checkpointer: BaseCheckpointSaver | None = None,
    *,
    preference_summary: str = "",
):
    """Build a compiled LangGraph StateGraph bound to the active user and MCP tools."""
    tools = build_mcp_langchain_tools(user.id)
    llm = get_llm(streaming=True).bind_tools(tools)
    system_prompt = build_system_prompt(user, preference_summary=preference_summary)

    async def agent_node(state: MessagesState) -> dict[str, Any]:
        messages = [SystemMessage(content=system_prompt), *state["messages"]]
        response = await llm.ainvoke(messages)
        return {"messages": [response]}

    graph = StateGraph(MessagesState)
    graph.add_node("agent", agent_node)
    graph.add_node("tools", ToolNode(tools))
    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", tools_condition, {"tools": "tools", END: END})
    graph.add_edge("tools", "agent")

    return graph.compile(checkpointer=checkpointer or get_checkpointer())


def _parse_tool_output(raw_output: Any) -> dict[str, Any]:
    if isinstance(raw_output, dict):
        return raw_output
    text = raw_output.content if hasattr(raw_output, "content") else raw_output
    if isinstance(text, str):
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return {"raw": text}
    return {"raw": str(text)}


def _classify_tool_result(parsed: dict[str, Any]) -> tuple[str, str | None]:
    status = parsed.get("status")
    if status == "blocked":
        err = parsed.get("error") or {}
        return "blocked", err.get("code")
    if status == "error":
        err = parsed.get("error") or {}
        return "error", err.get("code")
    return "ok", None


def _scoped_thread_id(user_id: str, thread_id: str) -> str:
    """Namespace LangGraph checkpointer keys by user_id to prevent cross-user thread access."""
    return f"{user_id}:{thread_id}"


async def list_user_threads(user_id: str, limit: int = 20) -> list[dict[str, Any]]:
    """List persisted chat threads belonging strictly to user_id from the checkpointer."""
    prefix = f"{user_id}:"
    raw_thread_ids: list[str] = []
    settings = get_settings()

    if settings.checkpointer_backend.lower() == "postgres" and settings.database_url_sync.startswith(
        "postgresql"
    ):
        try:
            from sqlalchemy import text

            async with get_session_factory()() as session:
                res = await session.execute(
                    text(
                        """
                        SELECT thread_id, MAX(checkpoint_id) AS latest_cp
                        FROM checkpoints
                        WHERE thread_id LIKE :prefix
                        GROUP BY thread_id
                        ORDER BY latest_cp DESC
                        LIMIT :limit
                        """
                    ),
                    {"prefix": f"{prefix}%", "limit": limit},
                )
                raw_thread_ids = [row.thread_id for row in res.all()]
        except Exception:
            logger.debug("Falling back to in-memory thread listing for %s", user_id)

    if not raw_thread_ids:
        saver = get_checkpointer()
        storage = getattr(saver, "storage", None)
        if isinstance(storage, dict):
            raw_thread_ids = [tid for tid in storage if isinstance(tid, str) and tid.startswith(prefix)][:limit]

    threads: list[dict[str, Any]] = []
    for full_tid in raw_thread_ids:
        public_tid = full_tid[len(prefix) :]
        if not public_tid:
            continue
        saver = get_checkpointer()
        cp_tuple = await saver.aget_tuple({"configurable": {"thread_id": full_tid}})
        updated_at = None
        if cp_tuple is not None:
            updated_at = cp_tuple.checkpoint.get("ts")
        msgs = await load_thread_history(user_id, public_tid)
        if not msgs:
            continue
        first_user = next((m["content"] for m in msgs if m["role"] == "user" and m["content"]), "")
        title = first_user.strip().replace("\n", " ")
        if len(title) > 52:
            title = f"{title[:49]}…"
        threads.append(
            {
                "thread_id": public_tid,
                "title": title or "New conversation",
                "message_count": len(msgs),
                "updated_at": updated_at,
            }
        )
    threads.sort(key=lambda t: t.get("updated_at") or "", reverse=True)
    return threads


async def delete_user_thread(user_id: str, thread_id: str) -> None:
    """Delete a persisted chat thread belonging strictly to user_id."""
    full_tid = _scoped_thread_id(user_id, thread_id)
    settings = get_settings()

    if settings.checkpointer_backend.lower() == "postgres" and settings.database_url_sync.startswith(
        "postgresql"
    ):
        from sqlalchemy import text

        async with get_session_factory()() as session:
            for table in ("checkpoint_writes", "checkpoint_blobs", "checkpoints"):
                await session.execute(
                    text(f"DELETE FROM {table} WHERE thread_id = :tid"),
                    {"tid": full_tid},
                )
            await session.commit()
        return

    saver = get_checkpointer()
    storage = getattr(saver, "storage", None)
    if isinstance(storage, dict):
        storage.pop(full_tid, None)
    writes = getattr(saver, "writes", None)
    if isinstance(writes, dict):
        for key in [k for k in writes if isinstance(k, tuple) and k and k[0] == full_tid]:
            writes.pop(key, None)


async def load_thread_history(user_id: str, thread_id: str) -> list[dict[str, Any]]:
    """Read persisted messages and tool traces for a user's thread from the checkpointer."""
    saver = get_checkpointer()
    config = {"configurable": {"thread_id": _scoped_thread_id(user_id, thread_id)}}
    checkpoint_tuple = await saver.aget_tuple(config)
    if checkpoint_tuple is None:
        return []

    raw_messages = checkpoint_tuple.checkpoint.get("channel_values", {}).get("messages", [])
    if not raw_messages:
        return []

    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

    ui_messages: list[dict[str, Any]] = []
    pending_traces: dict[str, dict[str, Any]] = {}
    current_traces: list[dict[str, Any]] = []

    for idx, msg in enumerate(raw_messages):
        if isinstance(msg, HumanMessage):
            # Flush any stray traces before a new user turn
            current_traces = []
            pending_traces = {}
            text = msg.content if isinstance(msg.content, str) else str(msg.content)
            ui_messages.append(
                {
                    "id": f"h_{idx}",
                    "role": "user",
                    "content": text,
                    "toolTraces": [],
                    "timestamp": "",
                }
            )
        elif isinstance(msg, AIMessage):
            tool_calls = getattr(msg, "tool_calls", None) or []
            for tc in tool_calls:
                tc_id = str(tc.get("id") or f"tc_{idx}_{len(current_traces)}")
                trace = {
                    "id": tc_id,
                    "name": tc.get("name", "tool"),
                    "args": tc.get("args", {}),
                    "status": "ok",
                    "error_code": None,
                    "result": None,
                }
                pending_traces[tc_id] = trace
                current_traces.append(trace)

            text = ""
            if isinstance(msg.content, str):
                text = msg.content
            elif isinstance(msg.content, list):
                text = "".join(
                    part.get("text", "")
                    for part in msg.content
                    if isinstance(part, dict) and part.get("type") == "text"
                )
            if text.strip():
                ui_messages.append(
                    {
                        "id": f"a_{idx}",
                        "role": "assistant",
                        "content": text,
                        "toolTraces": current_traces,
                        "timestamp": "",
                    }
                )
                current_traces = []
                pending_traces = {}
        elif isinstance(msg, ToolMessage):
            parsed = _parse_tool_output(msg)
            status, error_code = _classify_tool_result(parsed)
            tc_id = str(getattr(msg, "tool_call_id", ""))
            trace = pending_traces.get(tc_id)
            if trace is not None:
                trace["status"] = status
                trace["error_code"] = error_code
                trace["result"] = parsed
            else:
                current_traces.append(
                    {
                        "id": tc_id or f"t_{idx}",
                        "name": getattr(msg, "name", "tool") or "tool",
                        "args": {},
                        "status": status,
                        "error_code": error_code,
                        "result": parsed,
                    }
                )

    return ui_messages


async def stream_genie_events(
    user: User,
    message: str,
    *,
    thread_id: str | None = None,
    checkpointer: BaseCheckpointSaver | None = None,
) -> AsyncGenerator[dict[str, str], None]:
    """Run Genie agent and yield structured SSE events."""
    active_thread_id = thread_id or f"thr_{uuid4().hex}"
    pref_summary = ""
    try:
        async with get_session_factory()() as session:
            prefs = await commerce.get_user_preferences(session, user)
            pref_summary = prefs.get("summary", "")
    except Exception:
        logger.debug("Skipping preference memory lookup for user %s", user.id)

    graph = build_genie_graph(user, checkpointer=checkpointer, preference_summary=pref_summary)
    config = {
        "configurable": {"thread_id": _scoped_thread_id(user.id, active_thread_id)},
        "recursion_limit": 36,
    }
    input_state = {"messages": [HumanMessage(content=message)]}

    tool_calls_count = 0
    try:
        async for event in graph.astream_events(input_state, config=config, version="v2"):
            kind = event.get("event")

            if kind == "on_chat_model_stream":
                chunk = event.get("data", {}).get("chunk")
                if chunk is None:
                    continue
                content = getattr(chunk, "content", "")
                if isinstance(content, str) and content:
                    yield {"event": "token", "data": json.dumps({"content": content})}
                elif isinstance(content, list):
                    for part in content:
                        if isinstance(part, dict) and part.get("type") == "text" and part.get("text"):
                            yield {"event": "token", "data": json.dumps({"content": part["text"]})}

            elif kind == "on_tool_start":
                tool_calls_count += 1
                run_id = str(event.get("run_id", uuid4().hex))
                tool_name = event.get("name", "unknown")
                tool_input = event.get("data", {}).get("input", {})
                yield {
                    "event": "tool_start",
                    "data": json.dumps(
                        {
                            "id": run_id,
                            "name": tool_name,
                            "args": tool_input,
                        }
                    ),
                }

            elif kind == "on_tool_end":
                run_id = str(event.get("run_id", ""))
                tool_name = event.get("name", "unknown")
                raw_output = event.get("data", {}).get("output")
                parsed = _parse_tool_output(raw_output)
                status, error_code = _classify_tool_result(parsed)

                yield {
                    "event": "tool_end",
                    "data": json.dumps(
                        {
                            "id": run_id,
                            "name": tool_name,
                            "status": status,
                            "error_code": error_code,
                            "result": parsed,
                        }
                    ),
                }

                # Push live UI sync events on successful cart/order mutations
                if status == "ok" and tool_name == "add_to_cart" and "cart" in parsed:
                    yield {"event": "cart_updated", "data": json.dumps({"cart": parsed["cart"]})}
                elif status == "ok" and tool_name == "view_cart":
                    yield {"event": "cart_updated", "data": json.dumps({"cart": parsed})}
                elif status == "ok" and tool_name == "place_order" and "order" in parsed:
                    yield {"event": "order_placed", "data": json.dumps({"order": parsed["order"]})}
                    # Cart is cleared atomically when order is placed
                    yield {
                        "event": "cart_updated",
                        "data": json.dumps(
                            {
                                "cart": {
                                    "user_id": user.id,
                                    "restaurant_id": None,
                                    "restaurant_name": None,
                                    "restaurant_is_open": None,
                                    "items": [],
                                    "item_count": 0,
                                    "total_inr": 0,
                                    "eta_mins": None,
                                    "requires_high_value_ack": False,
                                    "warnings": [],
                                }
                            }
                        ),
                    }

        yield {
            "event": "done",
            "data": json.dumps({"thread_id": active_thread_id, "tool_calls": tool_calls_count}),
        }
    except GraphRecursionError:
        logger.warning("Genie hit recursion limit for thread %s (tools=%d)", active_thread_id, tool_calls_count)
        friendly = (
            "I checked several restaurants and menus without finding an exact match for every constraint. "
            "Could you try relaxing one filter (for example, a slightly higher ETA or budget, or naming a cuisine)?"
        )
        yield {"event": "token", "data": json.dumps({"content": friendly})}
        yield {
            "event": "done",
            "data": json.dumps({"thread_id": active_thread_id, "tool_calls": tool_calls_count}),
        }
    except Exception as exc:
        logger.exception("Error during Genie stream for thread %s", active_thread_id)
        err_text = str(exc)
        if "503" in err_text or "UNAVAILABLE" in err_text or "high demand" in err_text.lower():
            friendly = (
                "Genie is briefly busy because the AI provider is experiencing high demand. "
                "Please send your message again in a few seconds!"
            )
            yield {"event": "error", "data": json.dumps({"message": friendly})}
        elif "429" in err_text or "RESOURCE_EXHAUSTED" in err_text:
            friendly = (
                "Too many requests right now (free-tier rate limit). "
                "Please wait ~15 seconds and try again!"
            )
            yield {"event": "error", "data": json.dumps({"message": friendly})}
        else:
            yield {"event": "error", "data": json.dumps({"message": err_text})}
        yield {
            "event": "done",
            "data": json.dumps({"thread_id": active_thread_id, "tool_calls": tool_calls_count}),
        }
