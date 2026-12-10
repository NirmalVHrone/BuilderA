import os as _os, tempfile as _tf
TMP = _os.environ.get("AB_TEST_TMP") or _tf.mkdtemp(prefix="ab-tests-")
import os, sys, json, shutil
SP = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, SP)
os.environ.update(DATA_DIR=TMP + "/data_p5"); shutil.rmtree(TMP + "/data_p5", ignore_errors=True)
sys.path.insert(0, os.getcwd())
import fakemodel
from langchain_core.messages import AIMessage, ToolMessage, SystemMessage
seen_system = []
def script(messages):
    sysmsg = next((m.content for m in messages if isinstance(m, SystemMessage)), "")
    seen_system.append(sysmsg if isinstance(sysmsg, str) else str(sysmsg))
    last = messages[-1]
    h = fakemodel.last_human(messages).content
    if isinstance(last, ToolMessage):
        if last.name == "recall": return AIMessage(f"From memory: {last.content}")
        return AIMessage("Noted, I'll remember that.")
    if h.startswith("I work in"): return AIMessage("", tool_calls=[{"id": "m1", "name": "remember", "args": {"fact": "The user works in the Finance team in Bengaluru."}}])
    if "where do I work" in h: return AIMessage("", tool_calls=[{"id": "m2", "name": "recall", "args": {"query": "user's team and office location"}}])
    if "classify" in h: return AIMessage(json.dumps({"category": "billing", "priority": 2, "summary": "Refund request"}))
    return AIMessage("ok")
fakemodel.patch(script)
from fastapi.testclient import TestClient
from app.main import app
ok = lambda c, m: print(("PASS " if c else "FAIL ") + m)
def events(r): return [(b.split("\n")[0][7:], json.loads(b.split("\n")[1][6:])) for b in r.text.strip().split("\n\n")]
def text(ev): return "".join(d["text"] for e, d in ev if e == "token")
with TestClient(app) as c:
    a = c.post("/api/agents", json={"name": "Mem", "memory": True}).json()
    events(c.post(f"/api/agents/{a['id']}/chat", json={"message": "I work in Finance, Bengaluru office"}))
    mems = c.get(f"/api/agents/{a['id']}/memories").json()
    ok(len(mems) == 1 and "Finance" in mems[0]["content"], "remember() stored a memory")
    ev = events(c.post(f"/api/agents/{a['id']}/chat", json={"message": "where do I work?"}))  # a NEW conversation
    ok("Finance team in Bengaluru" in text(ev), f"recall() finds it in a new conversation: {text(ev)[:70]}")
    ok("Long-term memory" in seen_system[-1] and "Finance team" in seen_system[-1], "recent memories are in the system prompt")
    c.delete(f"/api/memories/{mems[0]['id']}")
    ok(c.get(f"/api/agents/{a['id']}/memories").json() == [], "memory deleted from UI/API")
    b = c.post("/api/agents", json={"name": "NoMem"}).json()
    events(c.post(f"/api/agents/{b['id']}/chat", json={"message": "hello"}))
    ok("Long-term memory" not in seen_system[-1], "agents without memory get no memory tools/prompt")
    # structured output
    schema = {"type": "object", "properties": {"category": {"type": "string", "enum": ["billing", "tech", "other"]}, "priority": {"type": "integer"}, "summary": {"type": "string"}},
              "required": ["category", "priority", "summary"], "additionalProperties": False}
    s = c.post("/api/agents", json={"name": "Triage", "response_schema": schema}).json()
    ev = events(c.post(f"/api/agents/{s['id']}/chat", json={"message": "classify: I want a refund"}))
    st = [d for e, d in ev if e == "structured"]
    ok(st and st[0] == {"category": "billing", "priority": 2, "summary": "Refund request"}, f"structured event: {st}")
    from app.agents.runner import run_agent
    import asyncio
    r = asyncio.run(run_agent(s["id"], "classify: refund", "api"))
    ok(r["structured"] == {"category": "billing", "priority": 2, "summary": "Refund request"}, "run_agent returns structured result (API/triggers)")
    bad = c.post("/api/agents", json={"name": "Bad", "response_schema": {"type": "string"}})
    ok(bad.status_code == 400, "non-object schema rejected")
