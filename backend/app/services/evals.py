"""Evals: test cases per agent, graded by text checks or an LLM judge."""

import asyncio
import json
import logging
import re

from sqlmodel import Session, select

from ..db import engine
from ..models import Agent, EvalCase, EvalRun, now
from . import versions

log = logging.getLogger(__name__)
_running: set[asyncio.Task] = set()

JUDGE_PROMPT = """You are grading an AI assistant's answer against the test's criteria.

Question asked:
{question}

Criteria the answer must meet:
{criteria}

The assistant's answer:
{answer}

Decide strictly whether the answer meets ALL criteria. Reply with only a JSON object:
{{"pass": true or false, "reason": "one short sentence"}}"""


def _lines(text: str) -> list[str]:
    return [x.strip() for x in text.splitlines() if x.strip()]


async def grade(case: EvalCase, answer: str, provider: str, model: str, agent_id: str) -> tuple[bool, str]:
    low = answer.lower()
    if case.check == "contains":
        missing = [x for x in _lines(case.expected) if x.lower() not in low]
        return (not missing, "contains all expected text" if not missing else f"missing: {', '.join(missing)}")
    if case.check == "not_contains":
        found = [x for x in _lines(case.expected) if x.lower() in low]
        return (not found, "none of the forbidden text" if not found else f"contains: {', '.join(found)}")
    if case.check == "regex":
        try:
            ok = re.search(case.expected, answer, re.I | re.S) is not None
        except re.error as exc:
            return False, f"invalid regex: {exc}"
        return ok, "matches pattern" if ok else "does not match pattern"
    # LLM judge (same provider/model as the agent)
    from ..agents.llm import get_chat_model
    from .tracing import Tracer

    tracer = Tracer(agent_id, "judge", "", case.input, provider=provider, model=model)
    try:
        llm = get_chat_model(provider, model)
        msg = await llm.ainvoke(JUDGE_PROMPT.format(question=case.input, criteria=case.expected or "A correct, helpful answer.", answer=answer or "(empty)"),
                                config={"callbacks": [tracer]})
        text = msg.content if isinstance(msg.content, str) else "".join(b.get("text", "") for b in msg.content if isinstance(b, dict))
        tracer.finish(text)
        m = re.search(r"\{.*\}", text, re.S)
        data = json.loads(m.group(0)) if m else {}
        return bool(data.get("pass")), str(data.get("reason", "")) or text[:200]
    except Exception as exc:  # noqa: BLE001
        tracer.finish("", error=str(exc))
        return False, f"judge failed: {exc}"


async def execute(run_id: str) -> None:
    from ..agents.runner import run_agent

    with Session(engine) as s:
        run = s.get(EvalRun, run_id)
        agent = s.get(Agent, run.agent_id)
        cases = s.exec(select(EvalCase).where(EvalCase.agent_id == run.agent_id).order_by(EvalCase.created_at)).all()
        provider, model = agent.provider, agent.model
    results, costs = [], []
    try:
        for case in cases:
            r = await run_agent(run.agent_id, case.input, "eval")
            if r["error"]:
                passed, reason = False, f"run failed: {r['error']}"
            else:
                answer = r["output"] or (json.dumps(r["structured"]) if r["structured"] is not None else "")
                passed, reason = await grade(case, answer, provider, model, run.agent_id)
            costs.append(r["cost_usd"])
            results.append({"case_id": case.id, "input": case.input, "check": case.check, "expected": case.expected,
                            "output": r["output"][:4000], "passed": passed, "reason": reason, "run_id": r["run_id"],
                            "duration_ms": r["duration_ms"], "cost_usd": r["cost_usd"]})
            with Session(engine) as s:  # save progress after every case
                er = s.get(EvalRun, run_id)
                er.results, er.passed = list(results), sum(x["passed"] for x in results)
                s.add(er)
                s.commit()
        status, error = "done", ""
    except Exception as exc:  # noqa: BLE001
        log.exception("Eval run failed")
        status, error = "error", str(exc)
    with Session(engine) as s:
        er = s.get(EvalRun, run_id)
        er.results, er.passed, er.status, er.error, er.finished_at = results, sum(x["passed"] for x in results), status, error, now()
        er.cost_usd = round(sum(c for c in costs if c), 6) if costs and all(c is not None for c in costs) else None
        s.add(er)
        s.commit()


def start(agent_id: str) -> EvalRun:
    with Session(engine, expire_on_commit=False) as s:
        n = len(s.exec(select(EvalCase.id).where(EvalCase.agent_id == agent_id)).all())
        if n == 0:
            raise ValueError("This agent has no eval cases yet")
        run = EvalRun(agent_id=agent_id, total=n, agent_version=versions.current_version(s, agent_id))
        s.add(run)
        s.commit()
    task = asyncio.get_running_loop().create_task(execute(run.id))
    _running.add(task)
    task.add_done_callback(_running.discard)
    return run
