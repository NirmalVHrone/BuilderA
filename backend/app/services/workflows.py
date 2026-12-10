"""Workflow engine: validates a node/edge graph and compiles it to a LangGraph StateGraph.

Node types and config:
    input      —                                   start; its output is the run input
    agent      {agent_id, prompt}                  runs a library agent; output = its answer (JSON text if structured)
    llm        {provider, model, prompt}           one model call without tools
    router     {provider, model, instructions, routes: [labels]}   a model picks one route; edges carry the labels
    condition  {value, op, compare}                checks a value; edges labelled "true" / "false"
    output     {template}                          the final result (several outputs allowed; the one reached wins)

Templates: {{input}}, {{<node_id>}} (that node's output), {{<node_id>.field}} (a field of a JSON output).
"""

import json
import operator
import re
import time
from typing import Annotated, Any, Optional, TypedDict

from langgraph.graph import END, START, StateGraph

NODE_TYPES = ("input", "agent", "llm", "router", "condition", "output")
CONDITION_OPS = ("contains", "not_contains", "equals", "regex", "not_empty")
_VAR = re.compile(r"\{\{\s*([\w.-]+)\s*\}\}")


class WorkflowError(ValueError):
    pass


def _merge(a: dict, b: dict) -> dict:
    return {**a, **b}


class WFState(TypedDict):
    input: str
    outputs: Annotated[dict, _merge]
    steps: Annotated[list, operator.add]
    final: str


def render(template: str, state: WFState) -> str:
    def sub(m: re.Match) -> str:
        key = m.group(1)
        if key == "input":
            return state["input"]
        node, _, field = key.partition(".")
        value = state["outputs"].get(node)
        if value is None:
            return ""
        if field:
            try:
                data = json.loads(value)
                for part in field.split("."):
                    data = data.get(part) if isinstance(data, dict) else None
                return "" if data is None else (data if isinstance(data, str) else json.dumps(data))
            except (ValueError, AttributeError):
                return ""
        return value

    return _VAR.sub(sub, template or "")


# ---------------------------------------------------------------- validation


def validate(nodes: list[dict], edges: list[dict]) -> list[str]:
    """Return a list of problems (empty = valid)."""
    problems: list[str] = []
    ids = {n["id"] for n in nodes}
    by_id = {n["id"]: n for n in nodes}
    types = [n.get("type") for n in nodes]
    if types.count("input") != 1:
        problems.append("A workflow needs exactly one Input node.")
    if "output" not in types:
        problems.append("Add at least one Output node.")
    for n in nodes:
        t, cfg, name = n.get("type"), n.get("config") or {}, n.get("label") or n["id"]
        if t not in NODE_TYPES:
            problems.append(f"{name}: unknown node type {t!r}.")
        if t == "agent" and not cfg.get("agent_id"):
            problems.append(f"{name}: choose an agent.")
        if t == "llm" and not (cfg.get("prompt") or "").strip():
            problems.append(f"{name}: write a prompt.")
        if t == "router" and len([r for r in cfg.get("routes") or [] if r.strip()]) < 2:
            problems.append(f"{name}: a router needs at least two routes.")
        if t == "condition" and cfg.get("op", "contains") not in CONDITION_OPS:
            problems.append(f"{name}: unknown condition {cfg.get('op')!r}.")
    for e in edges:
        if e["source"] not in ids or e["target"] not in ids:
            problems.append("An edge points to a node that no longer exists.")
            continue
        if by_id[e["target"]].get("type") == "input":
            problems.append("Nothing can connect into the Input node.")
        if by_id[e["source"]].get("type") == "output":
            problems.append(f"{by_id[e['source']].get('label') or e['source']}: Output nodes can't have outgoing connections.")
    for n in nodes:
        out = [e for e in edges if e["source"] == n["id"]]
        name = n.get("label") or n["id"]
        if n.get("type") == "router":
            routes = [r.strip() for r in (n.get("config") or {}).get("routes") or [] if r.strip()]
            for e in out:
                if (e.get("label") or "") not in routes:
                    problems.append(f"{name}: each outgoing connection must be labelled with one of its routes ({', '.join(routes)}).")
                    break
            missing = [r for r in routes if r not in {e.get("label") for e in out}]
            if missing:
                problems.append(f"{name}: route(s) not connected: {', '.join(missing)}.")
        elif n.get("type") == "condition":
            labels = sorted(e.get("label") or "" for e in out)
            if labels != ["false", "true"]:
                problems.append(f"{name}: connect exactly one 'true' and one 'false' branch.")
        elif n.get("type") != "output" and not out:
            problems.append(f"{name}: not connected to anything.")
        elif n.get("type") not in ("output",) and len(out) > 1:
            problems.append(f"{name}: has {len(out)} outgoing connections; only routers and conditions can branch.")
    # cycles
    graph = {n["id"]: [e["target"] for e in edges if e["source"] == n["id"]] for n in nodes}
    state: dict[str, int] = {}

    def visit(v: str) -> bool:
        state[v] = 1
        for w in graph.get(v, []):
            if state.get(w) == 1 or (state.get(w) is None and visit(w)):
                return True
        state[v] = 2
        return False

    if any(state.get(v) is None and visit(v) for v in graph):
        problems.append("The workflow has a loop; connections must flow forward.")
    return list(dict.fromkeys(problems))


# ---------------------------------------------------------------- execution


def _text(msg: Any) -> str:
    content = getattr(msg, "content", msg)
    if isinstance(content, str):
        return content
    return "".join(b.get("text", "") for b in content if isinstance(b, dict))


def compile_workflow(nodes: list[dict], edges: list[dict], default_provider: str):
    problems = validate(nodes, edges)
    if problems:
        raise WorkflowError(" ".join(problems))
    from ..agents.llm import get_chat_model
    from ..agents.runner import run_agent

    by_id = {n["id"]: n for n in nodes}

    def make(node: dict):
        nid, ntype, cfg = node["id"], node["type"], node.get("config") or {}
        label = node.get("label") or ntype

        async def fn(state: WFState) -> dict:
            t0 = time.monotonic()
            error, output, extra = "", "", {}
            try:
                if ntype == "input":
                    output = state["input"]
                elif ntype == "agent":
                    r = await run_agent(cfg["agent_id"], render(cfg.get("prompt") or "{{input}}", state) or state["input"], "workflow")
                    if r["error"]:
                        raise RuntimeError(r["error"])
                    output = json.dumps(r["structured"]) if r["structured"] is not None else r["output"]
                    extra = {"run_id": r["run_id"], "cost_usd": r["cost_usd"]}
                elif ntype == "llm":
                    llm = get_chat_model(cfg.get("provider") or default_provider, cfg.get("model") or None)
                    output = _text(await llm.ainvoke(render(cfg["prompt"], state)))
                elif ntype == "router":
                    routes = [r.strip() for r in cfg.get("routes") or [] if r.strip()]
                    llm = get_chat_model(cfg.get("provider") or default_provider, cfg.get("model") or None)
                    prompt = (f"{cfg.get('instructions') or 'Classify the request.'}\n\nRequest:\n{render(cfg.get('value') or '{{input}}', state)}\n\n"
                              f"Reply with exactly one of these labels and nothing else: {', '.join(routes)}")
                    answer = _text(await llm.ainvoke(prompt)).strip().strip(".").lower()
                    output = next((r for r in routes if r.lower() == answer), None) or next((r for r in routes if r.lower() in answer), routes[-1])
                elif ntype == "condition":
                    value = render(cfg.get("value") or "{{input}}", state)
                    op, cmp = cfg.get("op", "contains"), cfg.get("compare", "")
                    result = {
                        "contains": cmp.lower() in value.lower(),
                        "not_contains": cmp.lower() not in value.lower(),
                        "equals": value.strip().lower() == cmp.strip().lower(),
                        "regex": bool(re.search(cmp, value, re.I | re.S)) if cmp else False,
                        "not_empty": bool(value.strip()),
                    }[op]
                    output = "true" if result else "false"
                elif ntype == "output":
                    output = render(cfg.get("template") or "", state) or next(
                        (state["outputs"][e["source"]] for e in edges if e["target"] == nid and e["source"] in state["outputs"]), "")
            except Exception as exc:  # noqa: BLE001
                error = str(exc) or type(exc).__name__
            step = {"type": "node", "node_id": nid, "node_type": ntype, "name": label, "output_preview": output[:2000], "error": error,
                    "duration_ms": int((time.monotonic() - t0) * 1000), **extra}
            if error:
                raise WorkflowStepError(step)
            update: dict = {"outputs": {nid: output}, "steps": [step]}
            if ntype == "output":
                update["final"] = output
            return update

        return fn

    g = StateGraph(WFState)
    for n in nodes:
        g.add_node(n["id"], make(n))
    start = next(n["id"] for n in nodes if n["type"] == "input")
    g.add_edge(START, start)
    for n in nodes:
        out = [e for e in edges if e["source"] == n["id"]]
        if n["type"] in ("router", "condition"):
            mapping = {e["label"]: e["target"] for e in out}
            g.add_conditional_edges(n["id"], (lambda s, nid=n["id"]: s["outputs"][nid]), mapping)
        elif n["type"] == "output":
            g.add_edge(n["id"], END)
        else:
            for e in out:
                g.add_edge(n["id"], e["target"])
    return g.compile(), by_id


class WorkflowStepError(Exception):
    def __init__(self, step: dict):
        super().__init__(step["error"])
        self.step = step


def initial_state(text: str) -> WFState:
    return {"input": text, "outputs": {}, "steps": [], "final": ""}


def summarize(steps: list[dict]) -> Optional[float]:
    costs = [s.get("cost_usd") for s in steps if s.get("node_type") == "agent"]
    return round(sum(c for c in costs if c), 6) if costs and all(c is not None for c in costs) else None
