"""Slack: answer @mentions and direct messages with an agent, replying in the thread.

Setup (Settings → Integrations): create a Slack app, add bot scopes `app_mentions:read`, `chat:write`, `im:history`,
subscribe to bot events `app_mention` and `message.im`, set the Request URL to <public backend URL>/v1/slack/events,
and store SLACK_BOT_TOKEN and SLACK_SIGNING_SECRET as secrets. SLACK_API_URL overrides https://slack.com/api.
"""

import hashlib
import hmac
import logging
import os
import re
import time
from collections import deque
from typing import Optional

import httpx
from sqlmodel import Session

from ..db import engine
from ..models import Conversation
from .security import get_setting

log = logging.getLogger(__name__)
SETTINGS_DEFAULT = {"default_agent_id": "", "channel_agents": {}}
_seen_events: deque = deque(maxlen=2000)


def configured() -> dict:
    return {"bot_token": bool(os.getenv("SLACK_BOT_TOKEN")), "signing_secret": bool(os.getenv("SLACK_SIGNING_SECRET"))}


def verify(body: bytes, timestamp: str, signature: str) -> bool:
    secret = os.getenv("SLACK_SIGNING_SECRET", "")
    if not secret or not timestamp or not signature:
        return False
    try:
        if abs(time.time() - int(timestamp)) > 300:
            return False  # replayed request
    except ValueError:
        return False
    base = f"v0:{timestamp}:".encode() + body
    expected = "v0=" + hmac.new(secret.encode(), base, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def agent_for(channel: str) -> Optional[str]:
    cfg = get_setting("slack", SETTINGS_DEFAULT)
    return (cfg.get("channel_agents") or {}).get(channel) or cfg.get("default_agent_id") or None


def should_handle(event: dict, event_id: str) -> bool:
    if event_id and event_id in _seen_events:
        return False
    if event.get("bot_id") or event.get("subtype"):
        return False  # our own replies, edits, joins…
    kind = event.get("type")
    if kind == "app_mention" or (kind == "message" and event.get("channel_type") == "im"):
        if event_id:
            _seen_events.append(event_id)
        return True
    return False


async def post_message(channel: str, text: str, thread_ts: str) -> None:
    api = os.getenv("SLACK_API_URL", "https://slack.com/api").rstrip("/")
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.post(f"{api}/chat.postMessage", headers={"Authorization": f"Bearer {os.getenv('SLACK_BOT_TOKEN', '')}"},
                              json={"channel": channel, "text": text[:39000], "thread_ts": thread_ts})
        data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        if not data.get("ok"):
            log.warning("Slack chat.postMessage failed: %s", data.get("error") or r.status_code)


async def handle_event(event: dict, checkpointer) -> None:
    from ..agents.runner import run_agent

    channel = event.get("channel", "")
    thread_ts = event.get("thread_ts") or event.get("ts", "")
    text = re.sub(r"<@[A-Z0-9]+>", "", event.get("text", "")).strip()
    agent_id = agent_for(channel)
    if not agent_id:
        await post_message(channel, "No agent is connected to this channel yet (Agent Builder → Settings → Integrations).", thread_ts)
        return
    if not text:
        return
    conv_id = "slack-" + re.sub(r"[^A-Za-z0-9]", "", f"{channel}{thread_ts}")[:40]
    with Session(engine) as s:
        if not s.get(Conversation, conv_id):
            s.add(Conversation(id=conv_id, agent_id=agent_id, title=text[:60], channel="slack"))
            s.commit()
    result = await run_agent(agent_id, text, "slack", checkpointer=checkpointer, thread_id=conv_id)
    reply = result["output"] or (f"Sorry, something went wrong: {result['error']}" if result["error"] else "(no answer)")
    await post_message(channel, reply, thread_ts)
