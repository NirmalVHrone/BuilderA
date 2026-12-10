"""Admin endpoints for publishing agents: API keys, triggers."""

from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, select

from ..db import get_session
from ..models import Agent, ApiKey, Trigger
from ..services import publishing, triggers
from .common import get_or_404

router = APIRouter(prefix="/api", tags=["publish"])


class KeyIn(BaseModel):
    name: str
    agent_id: str = ""
    allowed_origins: list[str] = []
    rate_limit_per_min: int = 60


def _key_out(k: ApiKey) -> dict:
    return k.model_dump(exclude={"key_hash"})


@router.get("/keys")
def list_keys(agent_id: Optional[str] = None, session: Session = Depends(get_session)):
    q = select(ApiKey).where(ApiKey.revoked == False).order_by(ApiKey.created_at.desc())  # noqa: E712
    if agent_id:
        q = q.where((ApiKey.agent_id == agent_id) | (ApiKey.agent_id == ""))
    return [_key_out(k) for k in session.exec(q).all()]


@router.post("/keys")
def create_key(body: KeyIn, session: Session = Depends(get_session)):
    if body.agent_id:
        get_or_404(session, Agent, body.agent_id)
    row, key = publishing.create_key(session, body.name, body.agent_id, body.allowed_origins, body.rate_limit_per_min)
    return {**_key_out(row), "key": key}  # the only time the full key is returned


@router.delete("/keys/{key_id}")
def revoke_key(key_id: str, session: Session = Depends(get_session)):
    k = get_or_404(session, ApiKey, key_id)
    k.revoked = True
    session.add(k)
    session.commit()
    return {"ok": True}


class TriggerIn(BaseModel):
    name: str
    kind: Literal["schedule", "webhook"]
    cron: str = ""
    timezone: str = "UTC"
    prompt: str = ""
    deliver_url: str = ""
    enabled: bool = True


def _check(body: TriggerIn) -> None:
    if body.kind == "schedule":
        try:
            triggers.validate_cron(body.cron, body.timezone)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(400, str(exc)) from exc
        if not body.prompt.strip():
            raise HTTPException(400, "A scheduled trigger needs a message to send to the agent")
    if body.deliver_url and not body.deliver_url.startswith(("http://", "https://")):
        raise HTTPException(400, "Delivery URL must start with http:// or https://")


@router.get("/agents/{agent_id}/triggers")
def list_triggers(agent_id: str, session: Session = Depends(get_session)):
    return session.exec(select(Trigger).where(Trigger.agent_id == agent_id).order_by(Trigger.created_at)).all()


@router.post("/agents/{agent_id}/triggers")
def create_trigger(agent_id: str, body: TriggerIn, session: Session = Depends(get_session)):
    get_or_404(session, Agent, agent_id)
    _check(body)
    t = Trigger(agent_id=agent_id, **body.model_dump(), secret=triggers.new_secret() if body.kind == "webhook" else "")
    if t.kind == "schedule":
        t.next_run_at = triggers.next_run(t.cron, t.timezone)
    session.add(t)
    session.commit()
    session.refresh(t)
    return t


@router.put("/triggers/{trigger_id}")
def update_trigger(trigger_id: str, body: TriggerIn, session: Session = Depends(get_session)):
    t = get_or_404(session, Trigger, trigger_id)
    _check(body)
    for k, v in body.model_dump().items():
        setattr(t, k, v)
    if t.kind == "webhook" and not t.secret:
        t.secret = triggers.new_secret()
    t.next_run_at = triggers.next_run(t.cron, t.timezone) if t.kind == "schedule" else None
    session.add(t)
    session.commit()
    session.refresh(t)
    return t


@router.delete("/triggers/{trigger_id}")
def delete_trigger(trigger_id: str, session: Session = Depends(get_session)):
    session.delete(get_or_404(session, Trigger, trigger_id))
    session.commit()
    return {"ok": True}


@router.post("/triggers/{trigger_id}/run")
async def run_trigger_now(trigger_id: str, session: Session = Depends(get_session)):
    get_or_404(session, Trigger, trigger_id)
    return await triggers.fire(trigger_id, {"test": True})
