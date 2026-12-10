"""Run an agent once, outside the chat UI (evals, public API, triggers), with tracing."""

from contextlib import AsyncExitStack
from typing import Any, Optional

from fastapi import HTTPException
from langchain_core.messages import AIMessage
from sqlmodel import Session

from ..config import DEFAULT_MODELS, MAX_AGENT_STEPS
from ..db import engine
from ..models import Agent, Plugin
from ..services.tracing import Tracer
from .builder import BuildContext, build_agent_graph, message_text


async def run_agent(agent_id: str, message: str, kind: str, *, checkpointer: Any = None, thread_id: Optional[str] = None) -> dict:
    """Returns {"output", "structured", "run_id", "status", "error", "cost_usd", "duration_ms", "warnings"}.
    With a checkpointer and thread_id the conversation continues across calls."""
    with Session(engine) as db:
        agent = db.get(Agent, agent_id)
        if not agent:
            raise HTTPException(404, "Agent not found")
        if agent.plugin_id:
            p = db.get(Plugin, agent.plugin_id)
            if p and not p.enabled:
                raise HTTPException(400, f"Agent belongs to the disabled plugin '{p.name}'")
        provider, model = agent.provider, agent.model or DEFAULT_MODELS.get(agent.provider, "")
    tracer = Tracer(agent_id, kind, thread_id or "", message, provider=provider, model=model)
    output, structured, error, warnings = "", None, "", []
    try:
        async with AsyncExitStack() as stack:
            with Session(engine) as db:
                ctx = BuildContext(session=db, stack=stack)
                graph = await build_agent_graph(db.get(Agent, agent_id), ctx, checkpointer=checkpointer)
                warnings = ctx.warnings
            config: dict = {"recursion_limit": MAX_AGENT_STEPS, "callbacks": [tracer]}
            if checkpointer is not None and thread_id:
                config["configurable"] = {"thread_id": thread_id}
            state = await graph.ainvoke({"messages": [{"role": "user", "content": message}]}, config)
        final = next((m for m in reversed(state.get("messages", [])) if isinstance(m, AIMessage)), None)
        output = message_text(final) if final else ""
        structured = state.get("structured_response")
        if structured is not None and hasattr(structured, "model_dump"):
            structured = structured.model_dump()
    except HTTPException as exc:
        error = str(exc.detail)
    except Exception as exc:  # noqa: BLE001
        from .llm import describe_model_error

        error = describe_model_error(exc, provider)
    run = tracer.finish(output, error=error)
    return {"output": output, "structured": structured, "run_id": run.id, "status": run.status, "error": error,
            "cost_usd": run.cost_usd, "duration_ms": run.duration_ms, "warnings": warnings}
