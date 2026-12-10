"""Builder Assistant chat: a LangGraph agent that creates skills, agents, knowledge bases and plugins,
pausing for the user's approval before every change."""

import logging
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from langgraph.types import Command
from pydantic import BaseModel
from sqlmodel import Session, select

from ..agents.builder import serialize_messages
from ..agents.builder_assistant import BUILDER_AGENT_NAME, BUILDER_THREAD_AGENT_ID, build_builder_graph, pick_builder_model, plugin_zip
from ..agents.llm import check_provider, describe_model_error
from ..agents.streaming import interrupt_payload, run_events, sse
from ..services.tracing import Tracer
from ..config import MAX_AGENT_STEPS
from ..db import engine, get_session
from ..models import Conversation, now
from .common import get_or_404

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/builder", tags=["builder"])


class BuilderChatIn(BaseModel):
    message: str
    conversation_id: Optional[str] = None
    context: Optional[str] = None  # e.g. "the Tools page" — where the user opened the assistant


class Decision(BaseModel):
    type: Literal["approve", "edit", "reject"]
    edited_action: Optional[dict[str, Any]] = None  # {"name": tool name, "args": {...}} for "edit"
    message: Optional[str] = None  # reason, for "reject"


class ResumeIn(BaseModel):
    conversation_id: str
    decisions: list[Decision]


def _config(conv_id: str) -> dict:
    return {"configurable": {"thread_id": conv_id}, "recursion_limit": MAX_AGENT_STEPS}


def _builder_conversation(session: Session, conv_id: str) -> Conversation:
    conv = get_or_404(session, Conversation, conv_id)
    if conv.agent_id != BUILDER_THREAD_AGENT_ID:
        raise HTTPException(400, "Not a Builder Assistant conversation")
    return conv


def _graph(request: Request):
    return build_builder_graph(checkpointer=request.app.state.checkpointer)


async def _pending(graph, conv_id: str) -> list:
    state = await graph.aget_state(_config(conv_id))
    return list(state.interrupts or [])


def _stream(graph, payload: Any, conv_id: str, request: Request, input_text: str = "") -> StreamingResponse:
    async def gen():
        yield sse("conversation", {"id": conv_id})
        try:
            provider, model = pick_builder_model()
            tracer = Tracer(BUILDER_THREAD_AGENT_ID, "builder", conv_id, input_text, provider=provider, model=model)
            async for event in run_events(graph, payload, _config(conv_id), request, BUILDER_AGENT_NAME, tracer):
                yield event
        except HTTPException as exc:
            yield sse("error", {"message": str(exc.detail)})
        except Exception as exc:  # noqa: BLE001
            log.exception("Builder run failed")
            yield sse("error", {"message": describe_model_error(exc, pick_builder_model()[0])})
        finally:
            with Session(engine) as s:
                c = s.get(Conversation, conv_id)
                if c:
                    c.updated_at = now()
                    s.add(c)
                    s.commit()
        yield sse("done", {})

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/status")
def status():
    from ..config import DEFAULT_MODELS

    provider, model = pick_builder_model()
    check = check_provider(provider)
    return {"available": check["reachable"], "provider": provider, "model": model or DEFAULT_MODELS.get(provider, ""), "error": check["error"]}


@router.post("/chat")
async def chat(body: BuilderChatIn, request: Request, session: Session = Depends(get_session)):
    message = body.message.strip()
    if not message:
        raise HTTPException(400, "Message is empty")
    graph = _graph(request)  # fails fast (400) when no provider key is configured
    if body.conversation_id:
        conv = _builder_conversation(session, body.conversation_id)
    else:
        conv = Conversation(agent_id=BUILDER_THREAD_AGENT_ID, title=message[:60])
        session.add(conv)
        session.commit()
    pending = await _pending(graph, conv.id)
    if pending:
        # A change is waiting for approval and the user typed instead: treat the message as "reject, with feedback".
        n = sum(len(getattr(i, "value", {}).get("action_requests", [])) for i in pending)
        payload: Any = Command(resume={"decisions": [{"type": "reject", "message": f"The user replied instead of approving: {message}"}] * n})
    else:
        content = f"[Context: the user is on {body.context.strip()[:100]}]\n{message}" if body.context else message
        payload = {"messages": [{"role": "user", "content": content}]}
    return _stream(graph, payload, conv.id, request, message)


@router.post("/resume")
async def resume(body: ResumeIn, request: Request, session: Session = Depends(get_session)):
    _builder_conversation(session, body.conversation_id)
    graph = _graph(request)
    pending = await _pending(graph, body.conversation_id)
    if not pending:
        raise HTTPException(409, "Nothing is waiting for approval in this conversation")
    expected = sum(len(getattr(i, "value", {}).get("action_requests", [])) for i in pending)
    if len(body.decisions) != expected:
        raise HTTPException(400, f"Expected {expected} decision(s), got {len(body.decisions)}")
    decisions = [d.model_dump(exclude_none=True) for d in body.decisions]
    summary = ", ".join(d["type"] for d in decisions)
    return _stream(graph, Command(resume={"decisions": decisions}), body.conversation_id, request, f"(approval: {summary})")


@router.get("/conversations")
def conversations(session: Session = Depends(get_session)):
    return session.exec(select(Conversation).where(Conversation.agent_id == BUILDER_THREAD_AGENT_ID).order_by(Conversation.updated_at.desc())).all()


@router.get("/conversations/{conv_id}/messages")
async def messages(conv_id: str, request: Request, session: Session = Depends(get_session)):
    _builder_conversation(session, conv_id)
    checkpointer = request.app.state.checkpointer
    tup = await checkpointer.aget_tuple({"configurable": {"thread_id": conv_id}})
    msgs = tup.checkpoint.get("channel_values", {}).get("messages", []) if tup else []
    pending = None
    try:
        intr = await _pending(_graph(request), conv_id)
        pending = interrupt_payload(intr[0]) if intr else None
    except HTTPException:
        pass  # no model key configured: history still loads, without the pending approval
    return {"messages": serialize_messages(msgs), "pending": pending}


@router.delete("/conversations/{conv_id}")
async def delete_conversation(conv_id: str, request: Request, session: Session = Depends(get_session)):
    conv = _builder_conversation(session, conv_id)
    await request.app.state.checkpointer.adelete_thread(conv_id)
    session.delete(conv)
    session.commit()
    return {"ok": True}


@router.get("/plugins/{slug}.zip")
def download_plugin(slug: str):
    data = plugin_zip(slug)
    if data is None:
        raise HTTPException(404, "Plugin folder not found")
    return Response(data, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{slug}.zip"'})
