"""Public API (/v1): chat with published agents using an API key. Used by integrations and the embeddable widget."""

import hmac
import json
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel
from sqlmodel import Session, select

from ..agents.runner import run_agent
from ..config import BASE_DIR
from ..db import engine
from ..models import Agent, Conversation, Trigger
from ..services import publishing, triggers
from .agents import _agent_stream

router = APIRouter(tags=["public"])


class PublicChatIn(BaseModel):
    message: str
    conversation_id: Optional[str] = None
    stream: bool = False


def _conversation(agent_id: str, conv_id: Optional[str], message: str, channel: str) -> str:
    with Session(engine) as s:
        if conv_id:
            conv = s.get(Conversation, conv_id)
            if not conv or conv.agent_id != agent_id:
                raise HTTPException(404, "Conversation not found for this agent")
            return conv.id
        conv = Conversation(agent_id=agent_id, title=message.strip()[:60], channel=channel)
        s.add(conv)
        s.commit()
        return conv.id


@router.get("/v1/agents")
def list_public_agents(request: Request):
    key = publishing.verify(publishing.bearer(request), None, request.headers.get("origin"))
    with Session(engine) as s:
        q = select(Agent) if not key.agent_id else select(Agent).where(Agent.id == key.agent_id)
        return [{"id": a.id, "name": a.name, "description": a.description} for a in s.exec(q).all()]


@router.post("/v1/agents/{agent_id}/chat")
async def public_chat(agent_id: str, body: PublicChatIn, request: Request):
    """Send a message to an agent. Non-streaming returns JSON; `stream: true` returns the same SSE events as the app."""
    publishing.verify(publishing.bearer(request), agent_id, request.headers.get("origin"))
    if not body.message.strip():
        raise HTTPException(400, "Message is empty")
    with Session(engine) as s:
        if not s.get(Agent, agent_id):
            raise HTTPException(404, "Agent not found")
    channel = "widget" if request.headers.get("x-agent-builder-widget") else "api"
    conv_id = _conversation(agent_id, body.conversation_id, body.message, channel)
    if body.stream:
        return _agent_stream(agent_id, conv_id, {"messages": [{"role": "user", "content": body.message}]}, request, body.message, kind=channel)
    result = await run_agent(agent_id, body.message, channel, checkpointer=request.app.state.checkpointer, thread_id=conv_id)
    if result["error"]:
        raise HTTPException(502, result["error"])
    return {"conversation_id": conv_id, "answer": result["output"], "structured": result["structured"], "run_id": result["run_id"],
            "duration_ms": result["duration_ms"], "cost_usd": result["cost_usd"]}


@router.get("/v1/agents/{agent_id}/info")
def public_agent_info(agent_id: str, request: Request):
    """Name and description for the widget header."""
    publishing.verify(publishing.bearer(request), agent_id, request.headers.get("origin"))
    with Session(engine) as s:
        a = s.get(Agent, agent_id)
        if not a:
            raise HTTPException(404, "Agent not found")
        return {"id": a.id, "name": a.name, "description": a.description}


@router.get("/v1/agents/{agent_id}/conversations/{conv_id}")
async def public_history(agent_id: str, conv_id: str, request: Request):
    """Messages of a conversation started through the API or widget (user and assistant text only)."""
    from ..agents.builder import serialize_messages

    publishing.verify(publishing.bearer(request), agent_id, request.headers.get("origin"))
    with Session(engine) as s:
        conv = s.get(Conversation, conv_id)
        if not conv or conv.agent_id != agent_id or conv.channel not in ("api", "widget"):
            raise HTTPException(404, "Conversation not found")
    tup = await request.app.state.checkpointer.aget_tuple({"configurable": {"thread_id": conv_id}})
    msgs = serialize_messages(tup.checkpoint.get("channel_values", {}).get("messages", []) if tup else [])
    return [{"role": m["role"], "content": m["content"]} for m in msgs if m["role"] in ("user", "assistant") and m["content"]]


@router.post("/v1/hooks/{trigger_id}/{secret}")
async def webhook(trigger_id: str, secret: str, request: Request, background: BackgroundTasks, wait: bool = False):
    """Run a webhook trigger. The JSON body fills {{payload}} / {{field}} placeholders in the trigger's prompt."""
    with Session(engine) as s:
        t = s.get(Trigger, trigger_id)
        if not t or t.kind != "webhook" or not t.enabled or not hmac.compare_digest(t.secret, secret):
            raise HTTPException(404, "Unknown webhook")
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError):
        payload = {"body": (await request.body()).decode(errors="replace")}
    if wait:
        return await triggers.fire(trigger_id, payload)
    background.add_task(triggers.fire, trigger_id, payload)
    return {"accepted": True, "trigger": trigger_id}


@router.post("/v1/slack/events")
async def slack_events(request: Request, background: BackgroundTasks):
    """Slack Events API endpoint (app_mention and message.im). Replies are posted in the thread."""
    from ..services import slack

    body = await request.body()
    if not slack.verify(body, request.headers.get("x-slack-request-timestamp", ""), request.headers.get("x-slack-signature", "")):
        raise HTTPException(401, "Invalid Slack signature (check SLACK_SIGNING_SECRET)")
    data = json.loads(body or b"{}")
    if data.get("type") == "url_verification":
        return {"challenge": data.get("challenge")}
    if request.headers.get("x-slack-retry-num"):
        return {"ok": True}  # Slack retries when we're slow; the first delivery is already being handled
    event = data.get("event") or {}
    if data.get("type") == "event_callback" and slack.should_handle(event, data.get("event_id", "")):
        background.add_task(slack.handle_event, event, request.app.state.checkpointer)
    return {"ok": True}


@router.get("/widget.js", response_class=PlainTextResponse)
def widget_js():
    """Embeddable chat widget. Usage: <script src=".../widget.js" data-agent="ID" data-key="KEY" async></script>"""
    js = (BASE_DIR / "app" / "static" / "widget.js").read_text()
    return PlainTextResponse(js, media_type="application/javascript", headers={"Cache-Control": "public, max-age=300"})

