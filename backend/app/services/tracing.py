"""Run tracing: a LangChain callback that records model calls (tokens, latency) and tool calls (duration, I/O)
for one agent run, plus cost estimation. Saved as a `Run` row."""

import json
import os
import time
from typing import Any, Optional
from uuid import UUID

from langchain_core.callbacks import AsyncCallbackHandler
from sqlmodel import Session

from ..db import engine
from ..models import Run, now

PREVIEW = 2000

# USD per million tokens (input, output). Override or extend with MODEL_PRICES='{"model": [in, out], ...}' in .env.
PRICES: dict[str, tuple[float, float]] = {
    "claude-fable-5-2": (8.0, 40.0), "claude-fable-5-1": (10.0, 50.0), "claude-opus-5-5": (4.0, 20.0),
    "claude-opus-5": (5.0, 25.0), "claude-opus-4-8": (5.0, 25.0), "claude-sonnet-5-5": (2.0, 10.0),
    "claude-sonnet-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50), "claude-haiku-4-5": (1.0, 5.0),
}
try:
    PRICES.update({k: tuple(v) for k, v in json.loads(os.getenv("MODEL_PRICES", "{}")).items()})
except ValueError:
    pass


def cost_of(model: str, input_tokens: int, output_tokens: int) -> Optional[float]:
    price = PRICES.get(model)
    if not price:
        return None
    return round((input_tokens * price[0] + output_tokens * price[1]) / 1_000_000, 6)


def _preview(obj: Any) -> str:
    if isinstance(obj, str):
        text = obj
    else:
        try:
            text = json.dumps(obj, default=str, ensure_ascii=False)
        except (TypeError, ValueError):
            text = str(obj)
    return text if len(text) <= PREVIEW else text[:PREVIEW] + "…"


class Tracer(AsyncCallbackHandler):
    """Collects the steps of one run. Create one per run, pass it in config["callbacks"], then call `finish`."""

    raise_error = False

    def __init__(self, agent_id: str, kind: str, conversation_id: str = "", input_text: str = "", provider: str = "", model: str = ""):
        self.run = Run(agent_id=agent_id, kind=kind, conversation_id=conversation_id, input=input_text[:PREVIEW],
                       provider=provider, model=model)
        self.t0 = time.monotonic()
        self._open: dict[UUID, dict] = {}
        self._depth: dict[UUID, int] = {}
        self.steps: list[dict] = []
        with Session(engine) as s:  # persist immediately so a running run is visible
            s.add(self.run)
            s.commit()
            s.refresh(self.run)

    # -- helpers
    def _start(self, run_id: UUID, parent_run_id: Optional[UUID], step: dict) -> None:
        depth = self._depth.get(parent_run_id, 0) if parent_run_id else 0
        if step["type"] == "tool":
            self._depth[run_id] = depth + 1  # anything started inside a tool (a sub-agent) is nested
        else:
            self._depth[run_id] = depth
        step.update(start_ms=int((time.monotonic() - self.t0) * 1000), depth=depth, _t=time.monotonic())
        self._open[run_id] = step

    def _end(self, run_id: UUID, **fields: Any) -> None:
        step = self._open.pop(run_id, None)
        if step is None:
            return
        step["duration_ms"] = int((time.monotonic() - step.pop("_t")) * 1000)
        step.update(fields)
        self.steps.append(step)

    # chains (graph nodes) only propagate depth
    async def on_chain_start(self, serialized, inputs, *, run_id, parent_run_id=None, **kw):
        self._depth[run_id] = self._depth.get(parent_run_id, 0) if parent_run_id else 0

    # -- model calls
    async def on_chat_model_start(self, serialized, messages, *, run_id, parent_run_id=None, metadata=None, **kw):
        md = metadata or {}
        model = md.get("ls_model_name") or (kw.get("invocation_params") or {}).get("model") or ""
        self._start(run_id, parent_run_id, {"type": "model", "name": model, "provider": md.get("ls_provider", ""),
                                            "agent": md.get("lc_agent_name", ""), "messages": sum(len(m) for m in messages)})

    async def on_llm_end(self, response, *, run_id, **kw):
        usage_in = usage_out = 0
        text = ""
        try:
            gen = response.generations[0][0]
            msg = getattr(gen, "message", None)
            um = getattr(msg, "usage_metadata", None) or {}
            usage_in, usage_out = int(um.get("input_tokens", 0)), int(um.get("output_tokens", 0))
            content = getattr(msg, "content", gen.text)
            text = content if isinstance(content, str) else "".join(b.get("text", "") for b in content if isinstance(b, dict))
            calls = [c.get("name") for c in (getattr(msg, "tool_calls", None) or [])]
        except (IndexError, AttributeError):
            calls = []
        step = self._open.get(run_id)
        cost = cost_of(step["name"], usage_in, usage_out) if step else None
        self._end(run_id, input_tokens=usage_in, output_tokens=usage_out, cost_usd=cost,
                  output_preview=_preview(text), tool_calls=calls)

    async def on_llm_error(self, error, *, run_id, **kw):
        self._end(run_id, error=str(error)[:500])

    # -- tool calls
    async def on_tool_start(self, serialized, input_str, *, run_id, parent_run_id=None, inputs=None, **kw):
        self._start(run_id, parent_run_id, {"type": "tool", "name": (serialized or {}).get("name") or kw.get("name", "tool"),
                                            "input_preview": _preview(inputs if inputs is not None else input_str)})

    async def on_tool_end(self, output, *, run_id, **kw):
        content = getattr(output, "content", output)
        self._end(run_id, output_preview=_preview(content))

    async def on_tool_error(self, error, *, run_id, **kw):
        self._end(run_id, error=str(error)[:500])

    # -- finish
    def finish(self, output: str = "", error: str = "") -> Run:
        for run_id in list(self._open):  # anything still open (e.g. interrupted for approval)
            self._end(run_id, error="not finished")
        steps = sorted(self.steps, key=lambda s: s["start_ms"])
        r = self.run
        r.steps = steps
        r.output = output[:PREVIEW * 5]
        r.error = error[:1000]
        r.status = "error" if error else "ok"
        r.duration_ms = int((time.monotonic() - self.t0) * 1000)
        r.input_tokens = sum(s.get("input_tokens", 0) for s in steps)
        r.output_tokens = sum(s.get("output_tokens", 0) for s in steps)
        costs = [s.get("cost_usd") for s in steps if s["type"] == "model"]
        r.cost_usd = round(sum(c for c in costs if c), 6) if costs and all(c is not None for c in costs) else None
        models = [s["name"] for s in steps if s["type"] == "model" and s.get("depth", 0) == 0]
        if models:
            r.model = models[0]  # the model that actually answered (may differ from the configured default)
        with Session(engine) as s:
            s.add(r)
            s.commit()
            s.refresh(r)
        return r


def run_summary(r: Run) -> dict:
    return {"id": r.id, "status": r.status, "duration_ms": r.duration_ms, "input_tokens": r.input_tokens,
            "output_tokens": r.output_tokens, "cost_usd": r.cost_usd, "model": r.model}


def mark_stale_runs() -> None:
    """Runs left 'running' by a restart are marked as errors at startup."""
    with Session(engine) as s:
        from sqlmodel import select

        for r in s.exec(select(Run).where(Run.status == "running")).all():
            r.status, r.error = "error", "Interrupted (server restarted)"
            s.add(r)
        s.commit()


