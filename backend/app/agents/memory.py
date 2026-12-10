"""Long-term memory: agents with `memory` enabled can remember, recall and forget facts across conversations."""

import json

import numpy as np
from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from ..db import engine
from ..models import Memory
from ..services import embeddings

PROMPT_MEMORIES = 20  # most recent memories shown in the system prompt
MAX_MEMORIES = 500


class _RememberArgs(BaseModel):
    fact: str = Field(..., description="One self-contained fact worth keeping for future conversations, e.g. 'The user's team is Finance (Bengaluru).'")


class _RecallArgs(BaseModel):
    query: str = Field(..., description="What to look for in memory.")


class _ForgetArgs(BaseModel):
    memory_id: str


def memory_tools(agent_id: str) -> list[BaseTool]:
    def remember(fact: str) -> str:
        with Session(engine) as s:
            existing = [m.content.lower() for m in s.exec(select(Memory).where(Memory.agent_id == agent_id)).all()]
            if fact.strip().lower() in existing:
                return "Already remembered."
            if len(existing) >= MAX_MEMORIES:
                return f"Memory is full ({MAX_MEMORIES} facts). Forget something first."
            m = Memory(agent_id=agent_id, content=fact.strip())
            s.add(m)
            s.commit()
            return json.dumps({"ok": True, "memory_id": m.id})

    def recall(query: str) -> str:
        with Session(engine) as s:
            rows = s.exec(select(Memory).where(Memory.agent_id == agent_id)).all()
        if not rows:
            return "No memories yet."
        vecs = embeddings.encode([query] + [m.content for m in rows])
        if vecs is not None:
            sims = vecs[1:] @ vecs[0]
            order = np.argsort(-sims)[:8]
            picked = [rows[i] for i in order if sims[i] > 0.05] or [rows[i] for i in order[:3]]
        else:
            words = set(query.lower().split())
            picked = sorted(rows, key=lambda m: -len(words & set(m.content.lower().split())))[:8]
        return "\n".join(f"[{m.id}] {m.content}" for m in picked)

    def forget(memory_id: str) -> str:
        with Session(engine) as s:
            m = s.get(Memory, memory_id)
            if not m or m.agent_id != agent_id:
                return "No such memory."
            s.delete(m)
            s.commit()
            return "Forgotten."

    return [
        StructuredTool.from_function(func=remember, name="remember", args_schema=_RememberArgs,
                                     description="Save a lasting fact about the user or their work (preferences, role, ongoing projects, decisions) for future conversations. Don't save secrets or one-off details."),
        StructuredTool.from_function(func=recall, name="recall", args_schema=_RecallArgs,
                                     description="Search long-term memory for facts from earlier conversations."),
        StructuredTool.from_function(func=forget, name="forget", args_schema=_ForgetArgs,
                                     description="Delete a memory that is wrong or that the user asked you to forget."),
    ]


def memory_prompt(agent_id: str) -> str:
    with Session(engine) as s:
        rows = s.exec(select(Memory).where(Memory.agent_id == agent_id).order_by(Memory.created_at.desc()).limit(PROMPT_MEMORIES)).all()
    lines = "\n".join(f"- [{m.id}] {m.content}" for m in reversed(rows)) or "(nothing yet)"
    return ("## Long-term memory\nYou remember things across conversations. Use `remember` when the user shares a lasting fact or "
            "preference, `recall` to look up older facts, and `forget` when asked to. Recent memories:\n" + lines)
