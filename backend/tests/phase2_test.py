import os as _os, tempfile as _tf
TMP = _os.environ.get("AB_TEST_TMP") or _tf.mkdtemp(prefix="ab-tests-")
import os, sys, json, shutil
SP = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, SP)
os.environ.update(DATA_DIR=TMP + "/data_p2g"); shutil.rmtree(TMP + "/data_p2g", ignore_errors=True)
sys.path.insert(0, os.getcwd())
import fakemodel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
calls = {"n": 0}
def script(messages):
    calls["n"] += 1
    last = messages[-1]
    h = fakemodel.last_human(messages).content
    if isinstance(last, ToolMessage):
        if "loop" in h and sum(isinstance(m, ToolMessage) for m in messages) < 6:
            return AIMessage("", tool_calls=[{"id": f"x{calls['n']}", "name": "calculator", "args": {"expression": "1+1"}}])
        return AIMessage(f"Tool said: {last.content[:80]}")
    if "post" in h: return AIMessage("", tool_calls=[{"id": "p1", "name": "create_post", "args": {"title": "hello"}}])
    if "calc" in h or "loop" in h: return AIMessage("", tool_calls=[{"id": "c1", "name": "calculator", "args": {"expression": "2+3"}}])
    return AIMessage(f"ECHO: {h}")
fakemodel.patch(script)
from fastapi.testclient import TestClient
from app.main import app
ok = lambda c, m: print(("PASS " if c else "FAIL ") + m)
def events(r): return [(b.split("\n")[0][7:], json.loads(b.split("\n")[1][6:])) for b in r.text.strip().split("\n\n")]
def text(ev): return "".join(d["text"] for e, d in ev if e == "token")
with TestClient(app) as c:
    t = c.post("/api/tools", json={"name": "Create post", "description": "Create a post", "config": {"method": "POST", "url": "https://jsonplaceholder.typicode.com/posts", "params": [{"name": "title", "location": "body"}]}}).json()
    g = {"approval_http_methods": ["POST"], "blocked_topics": ["salary of"], "blocked_message": "I can't discuss salaries.", "pii": ["email", "phone"], "max_tool_calls": 2}
    a = c.post("/api/agents", json={"name": "Guarded", "tool_ids": [t["id"], "builtin_calculator"], "guardrails": g}).json()
    # approval on POST tool
    ev = events(c.post(f"/api/agents/{a['id']}/chat", json={"message": "please post it"}))
    conv = ev[0][1]["id"]
    appr = [d for e, d in ev if e == "approval"]
    ok(appr and appr[0]["action_requests"][0]["name"] == "create_post", "POST tool pauses for approval")
    ok(c.get(f"/api/conversations/{conv}/pending").json()["action_requests"][0]["args"] == {"title": "hello"}, "pending approval readable from history")
    ev = events(c.post(f"/api/agents/{a['id']}/resume", json={"conversation_id": conv, "decisions": [{"type": "approve"}]}))
    ok("Tool said: HTTP 201" in text(ev), f"approved tool ran: {text(ev)[:40]}")
    ok(c.get(f"/api/conversations/{conv}/pending").json() is None, "nothing pending after resume")
    # reject
    events(c.post(f"/api/agents/{a['id']}/chat", json={"message": "post again", "conversation_id": conv}))
    ev = events(c.post(f"/api/agents/{a['id']}/resume", json={"conversation_id": conv, "decisions": [{"type": "reject", "message": "not now"}]}))
    ok("rejected" in text(ev) and "not now" in text(ev), "rejection reason reaches the model")
    # calculator is NOT gated (GET-less builtin) -> runs directly
    ev = events(c.post(f"/api/agents/{a['id']}/chat", json={"message": "calc please"}))
    ok(not [e for e, _ in ev if e == "approval"] and "Tool said: 5" in text(ev), "non-matching tools run without approval")
    # blocked topic: model must not be called
    n0 = calls["n"]
    ev = events(c.post(f"/api/agents/{a['id']}/chat", json={"message": "What is the SALARY OF my manager?"}))
    ok(calls["n"] == n0 and text(ev) == "I can't discuss salaries.", "blocked topic: refusal streamed, model not called")
    conv_b = ev[0][1]["id"]
    msgs = c.get(f"/api/conversations/{conv_b}/messages").json()
    ok(msgs[-1]["content"] == "I can't discuss salaries.", f"blocked message stored: {msgs[-1]['content']}")
    # PII redaction before the model
    ev = events(c.post(f"/api/agents/{a['id']}/chat", json={"message": "my email is jane.doe@example.com and phone +91 98765 43210"}))
    out = text(ev)
    ok("jane.doe@example.com" not in out and "98765" not in out, f"PII redacted before model: {out[:110]}")
    # tool-call limit
    ev = events(c.post(f"/api/agents/{a['id']}/chat", json={"message": "loop forever"}))
    results = [d["content"] for e, d in ev if e == "tool_result"]
    ok(len(results) >= 3 and "limit" in results[-1].lower(), f"tool-call limit enforced after 2: {results[-1][:70] if results else None}")
    # glob approval
    a2 = c.post("/api/agents", json={"name": "Glob", "tool_ids": ["builtin_calculator"], "guardrails": {"approval_tools": ["calc*"]}}).json()
    ev = events(c.post(f"/api/agents/{a2['id']}/chat", json={"message": "calc"}))
    ok([d for e, d in ev if e == "approval"], "glob 'calc*' requires approval")
    # guardrails survive versions + plugin folder round trip
    exp = c.post("/api/plugins/export", json={"name": "G", "agent_ids": [a["id"]]}).json()["manifest"]
    ok(exp["agents"][0]["guardrails"] == g, "export keeps guardrails")
    import io, zipfile
    z = c.post("/api/plugins/pack", json={"manifest": exp}).content
    md = zipfile.ZipFile(io.BytesIO(z)).read("g/agents/guarded.md").decode()
    ok("approval_http_methods" in md and "blocked_topics" in md, "folder frontmatter has guardrails")
    exp["name"] = "G2"
    up = c.post("/api/plugins/upload", files={"file": ("g.zip", c.post("/api/plugins/pack", json={"manifest": exp}).content, "application/zip")}).json()
    inst = c.post("/api/plugins/install", json={"upload": up["upload"]}).json()
    ag = next(x for x in c.get("/api/agents").json() if x["plugin_id"] == inst["id"])
    ok(ag["guardrails"]["approval_http_methods"] == ["POST"] and ag["guardrails"]["max_tool_calls"] == 2, "installed plugin agent has guardrails")
