from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, select

from ..db import get_session
from ..models import Agent, EvalCase, EvalRun
from ..services import evals
from .common import get_or_404

router = APIRouter(prefix="/api", tags=["evals"])


class CaseIn(BaseModel):
    input: str
    expected: str = ""
    check: Literal["contains", "not_contains", "regex", "judge"] = "judge"


@router.get("/agents/{agent_id}/evals/cases")
def list_cases(agent_id: str, session: Session = Depends(get_session)):
    return session.exec(select(EvalCase).where(EvalCase.agent_id == agent_id).order_by(EvalCase.created_at)).all()


@router.post("/agents/{agent_id}/evals/cases")
def add_cases(agent_id: str, body: list[CaseIn], session: Session = Depends(get_session)):
    get_or_404(session, Agent, agent_id)
    rows = [EvalCase(agent_id=agent_id, **c.model_dump()) for c in body if c.input.strip()]
    session.add_all(rows)
    session.commit()
    return rows


@router.put("/evals/cases/{case_id}")
def update_case(case_id: str, body: CaseIn, session: Session = Depends(get_session)):
    c = get_or_404(session, EvalCase, case_id)
    c.input, c.expected, c.check = body.input, body.expected, body.check
    session.add(c)
    session.commit()
    return c


@router.delete("/evals/cases/{case_id}")
def delete_case(case_id: str, session: Session = Depends(get_session)):
    session.delete(get_or_404(session, EvalCase, case_id))
    session.commit()
    return {"ok": True}


@router.post("/agents/{agent_id}/evals/run")
async def run_evals(agent_id: str, session: Session = Depends(get_session)):
    get_or_404(session, Agent, agent_id)
    try:
        return evals.start(agent_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/agents/{agent_id}/evals/runs")
def list_eval_runs(agent_id: str, session: Session = Depends(get_session)):
    return session.exec(select(EvalRun).where(EvalRun.agent_id == agent_id).order_by(EvalRun.started_at.desc()).limit(50)).all()


@router.get("/evals/runs/{run_id}")
def get_eval_run(run_id: str, session: Session = Depends(get_session)):
    return get_or_404(session, EvalRun, run_id)
