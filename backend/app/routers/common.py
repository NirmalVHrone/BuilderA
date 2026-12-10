from fastapi import HTTPException
from sqlmodel import Session, select

from ..models import Agent, Skill


def get_or_404(session: Session, model, obj_id: str):
    obj = session.get(model, obj_id)
    if not obj:
        raise HTTPException(status_code=404, detail=f"{model.__name__} not found")
    return obj


def remove_references(session: Session, field: str, obj_id: str) -> None:
    """Drop a deleted KB / tool / skill id from every agent and skill that referenced it."""
    holders = [Agent] if field == "skill_ids" else [Agent, Skill]
    for model in holders:
        for row in session.exec(select(model)).all():
            ids = getattr(row, field) or []
            if obj_id in ids:
                setattr(row, field, [i for i in ids if i != obj_id])
                session.add(row)
