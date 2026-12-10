from typing import Optional

from fastapi import APIRouter, Depends
from sqlmodel import Session, func, select

from ..db import get_session
from ..models import Agent, Run, Workflow
from .common import get_or_404

router = APIRouter(prefix="/api/runs", tags=["runs"])


@router.get("")
def list_runs(agent_id: Optional[str] = None, kind: Optional[str] = None, limit: int = 100, session: Session = Depends(get_session)):
    q = select(Run).order_by(Run.started_at.desc()).limit(min(limit, 500))
    if agent_id:
        q = q.where(Run.agent_id == agent_id)
    if kind:
        q = q.where(Run.kind == kind)
    names = {a.id: a.name for a in session.exec(select(Agent)).all()}
    names.update({w.id: f"Workflow · {w.name}" for w in session.exec(select(Workflow)).all()})
    names["__builder__"] = "Builder Assistant"
    out = []
    for r in session.exec(q).all():
        d = r.model_dump(exclude={"steps"})
        d["agent_name"] = names.get(r.agent_id, r.agent_id)
        d["step_count"] = len(r.steps or [])
        out.append(d)
    return out


@router.get("/stats")
def stats(agent_id: Optional[str] = None, session: Session = Depends(get_session)):
    q = select(func.count(), func.sum(Run.input_tokens), func.sum(Run.output_tokens), func.sum(Run.cost_usd), func.avg(Run.duration_ms))
    if agent_id:
        q = q.where(Run.agent_id == agent_id)
    n, tin, tout, cost, avg = session.exec(q).one()
    errors = session.exec(select(func.count()).select_from(Run).where(Run.status == "error", *( [Run.agent_id == agent_id] if agent_id else []))).one()
    return {"runs": n or 0, "input_tokens": tin or 0, "output_tokens": tout or 0, "cost_usd": round(cost or 0, 4), "avg_duration_ms": int(avg or 0), "errors": errors}


@router.get("/{run_id}")
def get_run(run_id: str, session: Session = Depends(get_session)):
    r = get_or_404(session, Run, run_id)
    d = r.model_dump()
    a = session.get(Agent, r.agent_id)
    w = session.get(Workflow, r.agent_id) if not a else None
    d["agent_name"] = a.name if a else (f"Workflow · {w.name}" if w else ("Builder Assistant" if r.agent_id == "__builder__" else r.agent_id))
    return d
