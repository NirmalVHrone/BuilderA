import json
import logging
from contextlib import AsyncExitStack

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from langgraph.types import Command
from pydantic import BaseModel
from sqlmodel import Session, select

from ..agents.builder import MAIN_AGENT_NAME, BuildContext, build_agent_graph, serialize_messages
from ..agents.streaming import interrupt_payload, run_events, sse
from ..services.tracing import Tracer
from ..agents.llm import describe_model_error, get_chat_model
from ..config import DEFAULT_MODELS, MAX_AGENT_STEPS
from ..db import engine, get_session
from ..models import Agent, AgentIn, AgentVersion, ChatIn, EvalCase, EvalRun, Memory, Conversation, KnowledgeBase, Plugin, Skill, Tool, now
from ..services import versions
from .common import get_or_404

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["agents"])



def _validate_refs(session: Session, body: AgentIn) -> None:
    if body.response_schema and body.response_schema.get("type") != "object":
        raise HTTPException(400, 'Response schema must be a JSON Schema object, e.g. {"type": "object", "properties": {...}}')
    for model, ids, label in ((KnowledgeBase, body.kb_ids, "knowledge base"), (Skill, body.skill_ids, "skill"), (Tool, body.tool_ids, "tool")):
        for i in ids:
            if not session.get(model, i):
                raise HTTPException(400, f"Unknown {label} id '{i}'")


def _agent_out(a: Agent, session: Session | None = None) -> dict:
    out = a.model_dump()
    out["effective_model"] = a.model or DEFAULT_MODELS.get(a.provider, "")
    if session is not None:
        out["version"] = versions.current_version(session, a.id)
    return out


@router.get("/agents")
def list_agents(session: Session = Depends(get_session)):
    return [_agent_out(a, session) for a in session.exec(select(Agent).order_by(Agent.updated_at.desc())).all()]


@router.post("/agents")
def create_agent(body: AgentIn, session: Session = Depends(get_session)):
    _validate_refs(session, body)
    a = Agent(**body.model_dump())
    a.name = a.name.strip()
    session.add(a)
    session.flush()
    versions.record(session, a, "Created")
    session.commit()
    session.refresh(a)
    return _agent_out(a, session)


@router.get("/agents/{agent_id}")
def get_agent(agent_id: str, session: Session = Depends(get_session)):
    return _agent_out(get_or_404(session, Agent, agent_id), session)


@router.put("/agents/{agent_id}")
def update_agent(agent_id: str, body: AgentIn, session: Session = Depends(get_session)):
    a = get_or_404(session, Agent, agent_id)
    _validate_refs(session, body)
    for k, v in body.model_dump().items():
        setattr(a, k, v)
    a.updated_at = now()
    session.add(a)
    versions.record(session, a, "Edited")
    session.commit()
    session.refresh(a)
    return _agent_out(a, session)


@router.delete("/agents/{agent_id}")
async def delete_agent(agent_id: str, request: Request, session: Session = Depends(get_session)):
    a = get_or_404(session, Agent, agent_id)
    checkpointer = request.app.state.checkpointer
    for conv in session.exec(select(Conversation).where(Conversation.agent_id == agent_id)).all():
        await checkpointer.adelete_thread(conv.id)
        session.delete(conv)
    for model in (AgentVersion, EvalCase, EvalRun, Memory):  # run history (Run) is kept as an audit trail
        for row in session.exec(select(model).where(model.agent_id == agent_id)).all():
            session.delete(row)
    session.delete(a)
    session.commit()
    return {"ok": True}


# ---------------------------------------------------------------- versions


@router.get("/agents/{agent_id}/versions")
def list_versions(agent_id: str, session: Session = Depends(get_session)):
    agent = get_or_404(session, Agent, agent_id)
    current = versions.snapshot_of(agent)
    rows = session.exec(select(AgentVersion).where(AgentVersion.agent_id == agent_id).order_by(AgentVersion.version.desc())).all()
    return [{"version": v.version, "note": v.note, "created_at": v.created_at, "snapshot": v.snapshot,
             "changes_vs_current": versions.diff(v.snapshot, current)} for v in rows]


@router.post("/agents/{agent_id}/versions/{version}/restore")
def restore_version(agent_id: str, version: int, session: Session = Depends(get_session)):
    agent = get_or_404(session, Agent, agent_id)
    v = session.exec(select(AgentVersion).where(AgentVersion.agent_id == agent_id, AgentVersion.version == version)).first()
    if not v:
        raise HTTPException(404, "Version not found")
    for k, val in v.snapshot.items():
        if hasattr(agent, k):
            setattr(agent, k, val)
    agent.updated_at = now()
    session.add(agent)
    versions.record(session, agent, f"Restored v{version}")
    session.commit()
    session.refresh(agent)
    return _agent_out(agent, session)


# ---------------------------------------------------------------- memory


@router.get("/agents/{agent_id}/memories")
def list_memories(agent_id: str, session: Session = Depends(get_session)):
    return session.exec(select(Memory).where(Memory.agent_id == agent_id).order_by(Memory.created_at.desc())).all()


@router.delete("/memories/{memory_id}")
def delete_memory(memory_id: str, session: Session = Depends(get_session)):
    session.delete(get_or_404(session, Memory, memory_id))
    session.commit()
    return {"ok": True}


@router.delete("/agents/{agent_id}/memories")
def clear_memories(agent_id: str, session: Session = Depends(get_session)):
    for m in session.exec(select(Memory).where(Memory.agent_id == agent_id)).all():
        session.delete(m)
    session.commit()
    return {"ok": True}


# ---------------------------------------------------------------- conversations


@router.get("/agents/{agent_id}/conversations")
def list_conversations(agent_id: str, session: Session = Depends(get_session)):
    return session.exec(select(Conversation).where(Conversation.agent_id == agent_id).order_by(Conversation.updated_at.desc())).all()


@router.get("/conversations/{conv_id}/messages")
async def get_messages(conv_id: str, request: Request, session: Session = Depends(get_session)):
    get_or_404(session, Conversation, conv_id)
    tup = await request.app.state.checkpointer.aget_tuple({"configurable": {"thread_id": conv_id}})
    messages = tup.checkpoint.get("channel_values", {}).get("messages", []) if tup else []
    return serialize_messages(messages)


@router.delete("/conversations/{conv_id}")
async def delete_conversation(conv_id: str, request: Request, session: Session = Depends(get_session)):
    conv = get_or_404(session, Conversation, conv_id)
    await request.app.state.checkpointer.adelete_thread(conv_id)
    session.delete(conv)
    session.commit()
    return {"ok": True}


# ---------------------------------------------------------------- chat (SSE stream)


async def pending_interrupts(checkpointer, thread_id: str) -> list:
    """Interrupts (approvals) waiting in a thread, read from the checkpoint without building the agent."""
    tup = await checkpointer.aget_tuple({"configurable": {"thread_id": thread_id}})
    out = []
    for write in (tup.pending_writes if tup else None) or []:
        if len(write) >= 3 and write[1] == "__interrupt__":
            value = write[2]
            out.extend(value if isinstance(value, (list, tuple)) else [value])
    return out


def _action_count(interrupts: list) -> int:
    return sum(len((getattr(i, "value", None) or {}).get("action_requests", [])) for i in interrupts)


def _agent_stream(agent_id: str, conv_id: str, payload, request: Request, input_text: str, kind: str = "chat") -> StreamingResponse:
    checkpointer = request.app.state.checkpointer
    with Session(engine) as s:
        agent = s.get(Agent, agent_id)
        agent_provider = agent.provider
        agent_model = agent.model or DEFAULT_MODELS.get(agent.provider, "")
    config = {"configurable": {"thread_id": conv_id}, "recursion_limit": MAX_AGENT_STEPS}

    async def stream():
        yield sse("conversation", {"id": conv_id})
        # The graph is built inside the streaming task: MCP sessions (owned by `stack`) must be opened
        # and closed in the same task, and stay open for the whole run.
        try:
            async with AsyncExitStack() as stack:
                with Session(engine) as db:
                    ctx = BuildContext(session=db, stack=stack)
                    graph = await build_agent_graph(db.get(Agent, agent_id), ctx, checkpointer=checkpointer)
                for w in ctx.warnings:
                    yield sse("warning", {"message": w})
                tracer = Tracer(agent_id, kind, conv_id, input_text, provider=agent_provider, model=agent_model)
                async for event in run_events(graph, payload, config, request, MAIN_AGENT_NAME, tracer):
                    yield event
        except HTTPException as exc:
            yield sse("error", {"message": str(exc.detail)})
        except Exception as exc:  # noqa: BLE001
            log.exception("Agent run failed")
            yield sse("error", {"message": describe_model_error(exc, agent_provider)})
        finally:
            with Session(engine) as s:
                c = s.get(Conversation, conv_id)
                if c:
                    c.updated_at = now()
                    s.add(c)
                    s.commit()
        yield sse("done", {})

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def _check_enabled(session: Session, agent: Agent) -> None:
    if agent.plugin_id:
        plugin = session.get(Plugin, agent.plugin_id)
        if plugin and not plugin.enabled:
            raise HTTPException(400, f"This agent belongs to the plugin '{plugin.name}', which is disabled. Enable it on the Plugins page.")


@router.post("/agents/{agent_id}/chat")
async def chat(agent_id: str, body: ChatIn, request: Request, session: Session = Depends(get_session)):
    agent = get_or_404(session, Agent, agent_id)
    if not body.message.strip():
        raise HTTPException(400, "Message is empty")
    _check_enabled(session, agent)
    # Fail fast on config errors (e.g. missing API key) before a conversation is created.
    get_chat_model(agent.provider, agent.model)

    if body.conversation_id:
        conv = get_or_404(session, Conversation, body.conversation_id)
        if conv.agent_id != agent_id:
            raise HTTPException(400, "Conversation belongs to another agent")
    else:
        conv = Conversation(agent_id=agent_id, title=body.message.strip()[:60])
        session.add(conv)
        session.commit()
        session.refresh(conv)

    pending = await pending_interrupts(request.app.state.checkpointer, conv.id)
    if pending:  # a tool call is waiting for approval and the user typed instead: reject it, with the message as the reason
        payload = Command(resume={"decisions": [{"type": "reject", "message": f"The user replied instead of approving: {body.message}"}] * _action_count(pending)})
    else:
        payload = {"messages": [{"role": "user", "content": body.message}]}
    return _agent_stream(agent_id, conv.id, payload, request, body.message)


class ResumeIn(BaseModel):
    conversation_id: str
    decisions: list[dict]


@router.post("/agents/{agent_id}/resume")
async def resume(agent_id: str, body: ResumeIn, request: Request, session: Session = Depends(get_session)):
    agent = get_or_404(session, Agent, agent_id)
    _check_enabled(session, agent)
    conv = get_or_404(session, Conversation, body.conversation_id)
    if conv.agent_id != agent_id:
        raise HTTPException(400, "Conversation belongs to another agent")
    pending = await pending_interrupts(request.app.state.checkpointer, conv.id)
    if not pending:
        raise HTTPException(409, "Nothing is waiting for approval in this conversation")
    if len(body.decisions) != _action_count(pending):
        raise HTTPException(400, f"Expected {_action_count(pending)} decision(s), got {len(body.decisions)}")
    summary = ", ".join(str(d.get("type")) for d in body.decisions)
    return _agent_stream(agent_id, conv.id, Command(resume={"decisions": body.decisions}), request, f"(approval: {summary})")


@router.get("/conversations/{conv_id}/pending")
async def get_pending(conv_id: str, request: Request, session: Session = Depends(get_session)):
    get_or_404(session, Conversation, conv_id)
    pending = await pending_interrupts(request.app.state.checkpointer, conv_id)
    return interrupt_payload(pending[0]) if pending else None
