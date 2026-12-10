"""Shared Server-Sent-Events streaming for LangGraph agent runs (agent chat and the Builder Assistant)."""

import json
from typing import Any, AsyncIterator

from fastapi import Request

from ..services.tracing import run_summary
from .builder import message_text, tool_content

MAX_TOOL_RESULT_PREVIEW = 4000


def sse(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


def _is_top_level_token(meta: dict, agent_name: str) -> bool:
    if meta.get("lc_agent_name") not in (None, agent_name):
        return False  # tokens from a sub-agent running inside a tool
    return "|" not in (meta.get("langgraph_checkpoint_ns") or "")


def interrupt_payload(intr: Any) -> dict:
    """An approval request (HumanInTheLoopMiddleware interrupt) in a UI-friendly shape."""
    value = getattr(intr, "value", intr) or {}
    return {
        "interrupt_id": getattr(intr, "id", None),
        "action_requests": value.get("action_requests", []),
        "review_configs": value.get("review_configs", []),
    }


async def run_events(graph, payload: Any, config: dict, request: Request, agent_name: str, tracer: Any = None) -> AsyncIterator[str]:
    """Stream one graph run as SSE: token, tool_call, tool_result and approval events, then `run` (trace summary).

    `payload` is the input state, or a `Command(resume=...)` when continuing after an approval.
    With a `tracer`, the run's steps, tokens and cost are recorded; it is finished here (also on errors).
    """
    if tracer is None:
        async for event in _run_events(graph, payload, config, request, agent_name, []):
            yield event
        return
    text: list[str] = []
    try:
        async for event in _run_events(graph, payload, {**config, "callbacks": [tracer]}, request, agent_name, text):
            yield event
    except BaseException as exc:
        tracer.finish("".join(text), error=str(exc) or type(exc).__name__)
        raise
    yield sse("run", run_summary(tracer.finish("".join(text))))


async def _run_events(graph, payload: Any, config: dict, request: Request, agent_name: str, text: list[str]) -> AsyncIterator[str]:
    async for mode, chunk in graph.astream(payload, config, stream_mode=["messages", "updates"]):
        if await request.is_disconnected():
            break
        if mode == "messages":
            msg, meta = chunk
            if getattr(msg, "type", "") in ("ai", "AIMessageChunk") and _is_top_level_token(meta, agent_name):
                piece = message_text(msg)
                if piece:
                    text.append(piece)
                    yield sse("token", {"text": piece})
            continue
        for node, update in (chunk or {}).items():
            if node == "__interrupt__":
                for intr in update or ():
                    yield sse("approval", interrupt_payload(intr))
                continue
            if not isinstance(update, dict):
                continue
            if update.get("structured_response") is not None:
                sr = update["structured_response"]
                yield sse("structured", sr.model_dump() if hasattr(sr, "model_dump") else sr)
            for m in update.get("messages", []) or []:
                if m.type == "ai":
                    for call in getattr(m, "tool_calls", []) or []:
                        yield sse("tool_call", {"id": call.get("id"), "name": call.get("name"), "args": call.get("args")})
                elif m.type == "tool":
                    content = tool_content(m)
                    if len(content) > MAX_TOOL_RESULT_PREVIEW:
                        content = content[:MAX_TOOL_RESULT_PREVIEW] + "\n...[truncated]"
                    yield sse("tool_result", {"tool_call_id": m.tool_call_id, "name": m.name, "content": content})
