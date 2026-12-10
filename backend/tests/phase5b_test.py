import os as _os, tempfile as _tf
TMP = _os.environ.get("AB_TEST_TMP") or _tf.mkdtemp(prefix="ab-tests-")
import os, sys, json, shutil
SP = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, SP)
os.environ.update(DATA_DIR=TMP + "/data_p5b", ANTHROPIC_API_KEY="sk-dummy", DEFAULT_PROVIDER="anthropic"); shutil.rmtree(TMP + "/data_p5b", ignore_errors=True)
sys.path.insert(0, os.getcwd())
import fakemodel
from langchain_core.messages import AIMessage, HumanMessage
def script(messages):
    h = fakemodel.last_human(messages)
    text = h.content if h else str(messages[-1].content)
    if "Reply with exactly one of these labels" in text:
        return AIMessage("Billing." if "invoice" in text.lower() or "refund" in text.lower() else "tech")
    if text.startswith("BILL:"): return AIMessage(json.dumps({"team": "billing", "reply": "We will refund you."}))
    if text.startswith("TECH:"): return AIMessage("Try restarting the app.")
    if text.startswith("POLISH:"): return AIMessage("Dear customer, " + text[7:].strip())
    if text.startswith("FAIL"): raise RuntimeError("model exploded")
    return AIMessage("?")
fakemodel.patch(script)
import app.agents.llm as llm
llm.get_chat_model = lambda *a, **k: fakemodel.Fake(script=script)
from fastapi.testclient import TestClient
from app.main import app
ok = lambda c, m: print(("PASS " if c else "FAIL ") + m)
def events(r): return [(b.split("\n")[0][7:], json.loads(b.split("\n")[1][6:])) for b in r.text.strip().split("\n\n")]
with TestClient(app) as c:
    bill = c.post("/api/agents", json={"name": "Billing bot", "response_schema": {"type": "object", "properties": {"team": {"type": "string"}, "reply": {"type": "string"}}, "required": ["team", "reply"]}}).json()
    tech = c.post("/api/agents", json={"name": "Tech bot"}).json()
    w = c.post("/api/workflows", json={"name": "Support triage"}).json()
    ok(len(w["nodes"]) == 2 and len(w["edges"]) == 1, "new workflow starts with Input → Output")
    nodes = [
        {"id": "input", "type": "input", "label": "Input", "position": {"x": 0, "y": 0}, "config": {}},
        {"id": "route", "type": "router", "label": "Which team?", "position": {"x": 0, "y": 0}, "config": {"instructions": "Classify the support request", "routes": ["billing", "tech"]}},
        {"id": "bill", "type": "agent", "label": "Billing", "position": {"x": 0, "y": 0}, "config": {"agent_id": bill["id"], "prompt": "BILL: {{input}}"}},
        {"id": "tech", "type": "agent", "label": "Tech", "position": {"x": 0, "y": 0}, "config": {"agent_id": tech["id"], "prompt": "TECH: {{input}}"}},
        {"id": "check", "type": "condition", "label": "Mentions refund?", "position": {"x": 0, "y": 0}, "config": {"value": "{{bill.reply}}", "op": "contains", "compare": "refund"}},
        {"id": "polish", "type": "llm", "label": "Polish", "position": {"x": 0, "y": 0}, "config": {"prompt": "POLISH: {{bill.reply}}"}},
        {"id": "out1", "type": "output", "label": "Billing answer", "position": {"x": 0, "y": 0}, "config": {"template": "{{polish}}"}},
        {"id": "out2", "type": "output", "label": "Tech answer", "position": {"x": 0, "y": 0}, "config": {"template": "{{tech}}"}},
        {"id": "out3", "type": "output", "label": "No refund", "position": {"x": 0, "y": 0}, "config": {"template": "{{bill.reply}}"}},
    ]
    edges = [{"id": "1", "source": "input", "target": "route", "label": ""}, {"id": "2", "source": "route", "target": "bill", "label": "billing"},
             {"id": "3", "source": "route", "target": "tech", "label": "tech"}, {"id": "4", "source": "bill", "target": "check", "label": ""},
             {"id": "5", "source": "check", "target": "polish", "label": "true"}, {"id": "6", "source": "check", "target": "out3", "label": "false"},
             {"id": "7", "source": "polish", "target": "out1", "label": ""}, {"id": "8", "source": "tech", "target": "out2", "label": ""}]
    # validation messages
    bad = c.put(f"/api/workflows/{w['id']}", json={"name": "x", "nodes": nodes, "edges": edges[:-1] + [{"id": "9", "source": "out2", "target": "input", "label": ""}]}).json()
    probs = " | ".join(bad["problems"])
    ok("route(s) not connected: tech" not in probs and "Nothing can connect into the Input" in probs and "Output nodes can't" in probs, f"validation explains problems: {bad['problems'][:3]}")
    r = c.post(f"/api/workflows/{w['id']}/run", json={"input": "hi"})
    ok(r.status_code == 400, "invalid workflow refuses to run")
    good = c.put(f"/api/workflows/{w['id']}", json={"name": "Support triage", "nodes": nodes, "edges": edges}).json()
    ok(good["problems"] == [], "valid workflow has no problems")
    ev = events(c.post(f"/api/workflows/{w['id']}/run", json={"input": "I was charged twice on my invoice"}))
    path = [d["node_id"] for e, d in ev if e == "node"]
    res = next(d for e, d in ev if e == "result")
    ok(path == ["input", "route", "bill", "check", "polish", "out1"], f"billing path: {path}")
    ok(res["output"] == "Dear customer, We will refund you.", f"output uses {{{{bill.reply}}}} JSON field + polish: {res['output']}")
    ev = events(c.post(f"/api/workflows/{w['id']}/run", json={"input": "The app crashes on start"}))
    path = [d["node_id"] for e, d in ev if e == "node"]
    ok(path == ["input", "route", "tech", "out2"] and next(d for e, d in ev if e == "result")["output"] == "Try restarting the app.", f"tech path: {path}")
    run = c.get(f"/api/runs/{res['run_id']}").json()
    ok(run["kind"] == "workflow" and run["agent_name"] == "Workflow · Support triage" and any(s["type"] == "node" for s in run["steps"]), "workflow run traced with node steps")
    # failing node
    nodes2 = [nodes[0], {"id": "boom", "type": "llm", "label": "Boom", "position": {"x": 0, "y": 0}, "config": {"prompt": "FAIL now"}},
              {"id": "o", "type": "output", "label": "Out", "position": {"x": 0, "y": 0}, "config": {}}]
    w2 = c.post("/api/workflows", json={"name": "Fails", "nodes": nodes2, "edges": [{"id": "a", "source": "input", "target": "boom"}, {"id": "b", "source": "boom", "target": "o"}]}).json()
    ev = events(c.post(f"/api/workflows/{w2['id']}/run", json={"input": "x"}))
    err = [d for e, d in ev if e == "error"]
    ok(err and "Boom: model exploded" in err[0]["message"] and ev[-1][0] == "done", f"failing node reported: {err[0]['message'] if err else None}")
