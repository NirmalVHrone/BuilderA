from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlmodel import Session, select

from ..agents.streaming import sse
from ..config import DEFAULT_PROVIDER
from ..db import engine, get_session
from ..models import Workflow, now
from ..services import workflows as wf
from ..services.tracing import Tracer
from .common import get_or_404

router = APIRouter(prefix="/api/workflows", tags=["workflows"])


class WorkflowIn(BaseModel):
    name: str
    description: str = ""
    nodes: list[dict] = []
    edges: list[dict] = []


class RunIn(BaseModel):
    input: str


def _starter() -> tuple[list[dict], list[dict]]:
    nodes = [
        {"id": "input", "type": "input", "label": "Input", "position": {"x": 80, "y": 160}, "config": {}},
        {"id": "output", "type": "output", "label": "Output", "position": {"x": 520, "y": 160}, "config": {"template": ""}},
    ]
    return nodes, [{"id": "e-input-output", "source": "input", "target": "output", "label": ""}]


@router.get("")
def list_workflows(session: Session = Depends(get_session)):
    return session.exec(select(Workflow).order_by(Workflow.updated_at.desc())).all()


@router.post("")
def create_workflow(body: WorkflowIn, session: Session = Depends(get_session)):
    nodes, edges = (body.nodes, body.edges) if body.nodes else _starter()
    w = Workflow(name=body.name.strip() or "Untitled workflow", description=body.description, nodes=nodes, edges=edges)
    session.add(w)
    session.commit()
    session.refresh(w)
    return w


@router.get("/{wf_id}")
def get_workflow(wf_id: str, session: Session = Depends(get_session)):
    w = get_or_404(session, Workflow, wf_id)
    return {**w.model_dump(), "problems": wf.validate(w.nodes, w.edges)}


@router.put("/{wf_id}")
def update_workflow(wf_id: str, body: WorkflowIn, session: Session = Depends(get_session)):
    w = get_or_404(session, Workflow, wf_id)
    w.name, w.description, w.nodes, w.edges, w.updated_at = body.name.strip() or w.name, body.description, body.nodes, body.edges, now()
    session.add(w)
    session.commit()
    session.refresh(w)
    return {**w.model_dump(), "problems": wf.validate(w.nodes, w.edges)}


@router.delete("/{wf_id}")
def delete_workflow(wf_id: str, session: Session = Depends(get_session)):
    session.delete(get_or_404(session, Workflow, wf_id))
    session.commit()
    return {"ok": True}


@router.post("/{wf_id}/run")
async def run_workflow(wf_id: str, body: RunIn, request: Request, session: Session = Depends(get_session)):
    """Run the workflow. Streams `node` events as each node finishes, then `result` and `done`."""
    w = get_or_404(session, Workflow, wf_id)
    try:
        graph, _ = wf.compile_workflow(w.nodes, w.edges, DEFAULT_PROVIDER)
    except wf.WorkflowError as exc:
        raise HTTPException(400, str(exc)) from exc
    name = w.name

    async def stream():
        tracer = Tracer(wf_id, "workflow", "", body.input, model="")
        steps: list[dict] = []
        final, error = "", ""
        elapsed = 0
        try:
            async for update in graph.astream(wf.initial_state(body.input), {"callbacks": [tracer], "recursion_limit": 100}, stream_mode="updates"):
                for node_id, data in (update or {}).items():
                    for step in (data or {}).get("steps", []):
                        step["start_ms"], elapsed = elapsed, elapsed + step["duration_ms"]
                        step["depth"] = 0
                        steps.append(step)
                        yield sse("node", step)
                    if (data or {}).get("final"):
                        final = data["final"]
        except wf.WorkflowStepError as exc:
            exc.step["start_ms"], exc.step["depth"] = elapsed, 0
            steps.append(exc.step)
            error = f"{exc.step['name']}: {exc.step['error']}"
            yield sse("node", exc.step)
        except Exception as exc:  # noqa: BLE001
            error = str(exc) or type(exc).__name__
        tracer.steps.extend(steps)  # node steps alongside the model calls the tracer captured
        run = tracer.finish(final, error=error)
        node_cost = wf.summarize(steps)
        if node_cost is not None:
            with Session(engine) as s:
                r = s.get(type(run), run.id)
                r.cost_usd = round((r.cost_usd or 0) + node_cost, 6)
                s.add(r)
                s.commit()
        if error:
            yield sse("error", {"message": error})
        yield sse("result", {"output": final, "run_id": run.id, "workflow": name})
        yield sse("done", {})

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
