"""Triggers: run an agent on a cron schedule or when a webhook is called, optionally delivering the result."""

import json
import logging
import re
import secrets
from datetime import datetime, timezone
from typing import Any, Optional
from zoneinfo import ZoneInfo

import httpx
from croniter import croniter
from sqlmodel import Session, select

from ..db import engine
from ..models import Trigger, now

log = logging.getLogger(__name__)


def new_secret() -> str:
    return secrets.token_urlsafe(24)


def validate_cron(expr: str, tz: str) -> None:
    if not croniter.is_valid(expr):
        raise ValueError(f"Invalid cron expression: {expr!r} (e.g. '0 9 * * 1-5' = weekdays at 09:00)")
    ZoneInfo(tz)  # raises for unknown zones


def next_run(expr: str, tz: str, after: Optional[datetime] = None) -> datetime:
    zone = ZoneInfo(tz)
    base = (after or datetime.now(timezone.utc)).astimezone(zone)
    return croniter(expr, base).get_next(datetime).astimezone(timezone.utc)


def _lookup(data: Any, path: str) -> Any:
    for part in path.split("."):
        if isinstance(data, dict):
            data = data.get(part)
        elif isinstance(data, list) and part.isdigit() and int(part) < len(data):
            data = data[int(part)]
        else:
            return None
    return data


def render(template: str, payload: Any) -> str:
    """Fill {{payload}} (whole JSON body) and {{a.b.c}} (a field) placeholders."""
    def sub(m: re.Match) -> str:
        key = m.group(1).strip()
        value = payload if key == "payload" else _lookup(payload, key)
        if value is None:
            return ""
        return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)

    if not template:
        return json.dumps(payload, ensure_ascii=False) if payload is not None else ""
    return re.sub(r"\{\{\s*([\w.]+)\s*\}\}", sub, template)


async def fire(trigger_id: str, payload: Any = None) -> dict:
    from ..agents.runner import run_agent

    with Session(engine) as s:
        t = s.get(Trigger, trigger_id)
        if not t:
            return {"error": "trigger not found"}
        agent_id, prompt, deliver = t.agent_id, render(t.prompt, payload), t.deliver_url
        name = t.name
    result = await run_agent(agent_id, prompt or "(no input)", "trigger")
    delivered = ""
    if deliver:
        from .security import check_url

        try:
            check_url(deliver, "trigger delivery")
            async with httpx.AsyncClient(timeout=20) as client:
                r = await client.post(deliver, json={"trigger": name, "trigger_id": trigger_id, "agent_id": agent_id, "input": prompt,
                                                     "answer": result["output"], "structured": result["structured"],
                                                     "status": result["status"], "error": result["error"], "run_id": result["run_id"]})
                delivered = f"delivered (HTTP {r.status_code})"
        except (httpx.HTTPError, PermissionError) as exc:
            delivered = f"delivery failed: {exc}"
    with Session(engine) as s:
        t = s.get(Trigger, trigger_id)
        if t:
            t.last_run_at, t.last_run_id = now(), result["run_id"]
            t.last_status = ("ok" if not result["error"] else f"error: {result['error'][:200]}") + (f" · {delivered}" if delivered else "")
            if t.kind == "schedule" and t.cron:
                t.next_run_at = next_run(t.cron, t.timezone)
            s.add(t)
            s.commit()
    return {"answer": result["output"], "structured": result["structured"], "run_id": result["run_id"], "status": result["status"], "error": result["error"], "delivery": delivered}


async def run_due() -> None:
    """Scheduler job: fire enabled schedule triggers whose next run time has passed."""
    due = []
    current = datetime.now(timezone.utc)
    with Session(engine) as s:
        for t in s.exec(select(Trigger).where(Trigger.kind == "schedule", Trigger.enabled == True)).all():  # noqa: E712
            nxt = t.next_run_at.replace(tzinfo=timezone.utc) if t.next_run_at and t.next_run_at.tzinfo is None else t.next_run_at
            if nxt is None:
                t.next_run_at = next_run(t.cron, t.timezone)
                s.add(t)
            elif nxt <= current:
                due.append(t.id)
        s.commit()
    for tid in due:
        await fire(tid)
