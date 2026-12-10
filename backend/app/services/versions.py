"""Agent versions: a snapshot of an agent's configuration on every change, with diff and restore."""

from sqlmodel import Session, func, select

from ..models import Agent, AgentVersion

FIELDS = ("name", "description", "system_prompt", "provider", "model", "kb_ids", "skill_ids", "tool_ids", "guardrails", "memory", "response_schema")


def snapshot_of(agent: Agent) -> dict:
    return {f: getattr(agent, f) for f in FIELDS if hasattr(agent, f)}


def latest(session: Session, agent_id: str) -> AgentVersion | None:
    return session.exec(select(AgentVersion).where(AgentVersion.agent_id == agent_id).order_by(AgentVersion.version.desc())).first()


def record(session: Session, agent: Agent, note: str = "") -> AgentVersion | None:
    """Store a new version if the configuration changed since the last one. Caller commits."""
    snap = snapshot_of(agent)
    last = latest(session, agent.id)
    if last and last.snapshot == snap:
        return None
    v = AgentVersion(agent_id=agent.id, version=(last.version + 1) if last else 1, snapshot=snap, note=note)
    session.add(v)
    return v


def current_version(session: Session, agent_id: str) -> int:
    last = latest(session, agent_id)
    return last.version if last else 0


def diff(old: dict, new: dict) -> list[dict]:
    return [{"field": f, "before": old.get(f), "after": new.get(f)} for f in FIELDS if old.get(f) != new.get(f)]


def count(session: Session, agent_id: str) -> int:
    return session.exec(select(func.count()).select_from(AgentVersion).where(AgentVersion.agent_id == agent_id)).one()
