import os as _os, tempfile as _tf
TMP = _os.environ.get("AB_TEST_TMP") or _tf.mkdtemp(prefix="ab-tests-")
import asyncio
import json
import os
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx

SP = os.path.dirname(os.path.abspath(__file__))
API = "http://127.0.0.1:8771"
ok = lambda c, m: print(("PASS " if c else "FAIL ") + m)  # noqa: E731

# a receiver for trigger deliveries
received = []


class Receiver(BaseHTTPRequestHandler):
    def do_POST(self):
        received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(200)
        self.end_headers()

    def log_message(self, *a):
        pass


threading.Thread(target=HTTPServer(("127.0.0.1", 8956), Receiver).serve_forever, daemon=True).start()

c = httpx.Client(base_url=API, timeout=30)
a = c.post("/api/agents", json={"name": "Echo"}).json()
b = c.post("/api/agents", json={"name": "Other"}).json()

# ---- keys
k = c.post("/api/keys", json={"name": "site", "agent_id": a["id"], "allowed_origins": ["https://intranet.example.com"], "rate_limit_per_min": 5}).json()
key = k["key"]
ok(key.startswith("ab_") and "key_hash" not in k, "key created, plaintext returned once, hash hidden")
ok(all("key" not in x for x in c.get("/api/keys").json()), "list never exposes keys")
H = {"Authorization": f"Bearer {key}"}
r = c.post(f"/v1/agents/{a['id']}/chat", json={"message": "hello"}, headers=H).json()
ok(r["answer"] == "ECHO[1]: hello" and r["conversation_id"], f"non-streaming chat: {r['answer']}")
r2 = c.post(f"/v1/agents/{a['id']}/chat", json={"message": "again", "conversation_id": r["conversation_id"]}, headers=H).json()
ok(r2["answer"] == "ECHO[2]: again", "conversation continues (2nd turn sees history)")
hist = c.get(f"/v1/agents/{a['id']}/conversations/{r['conversation_id']}", headers=H).json()
ok([m["role"] for m in hist] == ["user", "assistant", "user", "assistant"], "history endpoint")
s = c.post(f"/v1/agents/{a['id']}/chat", json={"message": "stream me", "stream": True}, headers=H).text
ok("event: token" in s and "ECHO[1]: stream me" in s and "event: run" in s, "streaming chat (SSE)")
ok(c.post(f"/v1/agents/{a['id']}/chat", json={"message": "x"}).status_code == 401, "no key -> 401")
ok(c.post(f"/v1/agents/{a['id']}/chat", json={"message": "x"}, headers={"Authorization": "Bearer ab_wrong"}).status_code == 401, "bad key -> 401")
ok(c.post(f"/v1/agents/{b['id']}/chat", json={"message": "x"}, headers=H).status_code == 403, "agent-scoped key on other agent -> 403")
ok(c.post(f"/v1/agents/{a['id']}/chat", json={"message": "x"}, headers={**H, "Origin": "https://evil.example"}).status_code == 403, "disallowed origin -> 403")
pre = c.options(f"/v1/agents/{a['id']}/chat", headers={"Origin": "https://intranet.example.com", "Access-Control-Request-Method": "POST"})
ok(pre.status_code == 204 and pre.headers.get("access-control-allow-origin") == "*", "CORS preflight from another site")
codes = [c.post(f"/v1/agents/{a['id']}/chat", json={"message": "x"}, headers=H).status_code for _ in range(3)]
ok(429 in codes, f"rate limit 5/min enforced: {codes}")
c.delete(f"/api/keys/{k['id']}")
ok(c.post(f"/v1/agents/{a['id']}/chat", json={"message": "x"}, headers=H).status_code == 401, "revoked key -> 401")
w = c.get("/widget.js")
ok(w.status_code == 200 and "data-agent" in w.text and w.headers["content-type"].startswith("application/javascript"), "widget.js served")
db = sqlite3.connect(TMP + "/data_p4/app.db")
ok({x[0] for x in db.execute("select channel from conversation")} == {"api"}, "API conversations tagged channel=api")

# ---- MCP
allkey = c.post("/api/keys", json={"name": "mcp"}).json()["key"]


async def mcp_test():
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    async with streamablehttp_client(f"{API}/mcp", headers={"Authorization": f"Bearer {allkey}"}) as (rs, ws, _):
        async with ClientSession(rs, ws) as session:
            await session.initialize()
            tools = [t.name for t in (await session.list_tools()).tools]
            ok(sorted(tools) == ["ask_agent", "list_agents"], f"MCP tools: {tools}")
            res = await session.call_tool("list_agents", {})
            names = sorted(x["name"] for x in json.loads(res.content[0].text)) if res.content and res.content[0].text.startswith("[") else [json.loads(c_.text)["name"] for c_ in res.content]
            ok(sorted(names) == ["Echo", "Other"], f"list_agents via MCP: {names}")
            res = await session.call_tool("ask_agent", {"agent": "Echo", "message": "from claude"})
            data = json.loads(res.content[0].text)
            ok(data["answer"] == "ECHO[1]: from claude", f"ask_agent via MCP: {data['answer']}")
            res = await session.call_tool("ask_agent", {"agent": "Echo", "message": "follow up", "conversation_id": data["conversation_id"]})
            ok(json.loads(res.content[0].text)["answer"] == "ECHO[2]: follow up", "MCP conversation continues")
    try:
        async with streamablehttp_client(f"{API}/mcp", headers={"Authorization": "Bearer nope"}) as (rs, ws, _):
            async with ClientSession(rs, ws) as session:
                await session.initialize()
                res = await session.call_tool("list_agents", {})
                ok(res.isError, "MCP with bad key -> tool error")
    except Exception as exc:  # noqa: BLE001
        ok(True, f"MCP with bad key rejected ({type(exc).__name__})")


asyncio.run(mcp_test())

# ---- triggers
r = c.post(f"/api/agents/{a['id']}/triggers", json={"name": "bad", "kind": "schedule", "cron": "every day", "prompt": "x"})
ok(r.status_code == 400 and "cron" in r.text.lower(), "invalid cron rejected")
t = c.post(f"/api/agents/{a['id']}/triggers", json={"name": "Daily digest", "kind": "schedule", "cron": "0 9 * * 1-5", "timezone": "Asia/Kolkata",
                                                     "prompt": "Summarise today", "deliver_url": "http://127.0.0.1:8956/hook"}).json()
ok(t["next_run_at"] and "03:30" in t["next_run_at"], f"next run 09:00 IST = 03:30 UTC: {t['next_run_at']}")
db.execute("update trigger set next_run_at='2020-01-01 00:00:00' where id=?", (t["id"],))
db.commit()
for _ in range(80):  # scheduler ticks every 60 s
    tt = next(x for x in c.get(f"/api/agents/{a['id']}/triggers").json() if x["id"] == t["id"])
    if tt["last_run_at"]:
        break
    time.sleep(1)
ok(tt["last_status"].startswith("ok") and "delivered" in tt["last_status"], f"scheduler fired the due trigger: {tt['last_status']}")
ok(received and received[-1]["answer"] == "ECHO[1]: Summarise today" and received[-1]["trigger"] == "Daily digest", "result delivered to URL")
wh = c.post(f"/api/agents/{a['id']}/triggers", json={"name": "Ticket", "kind": "webhook", "prompt": "New ticket from {{customer.name}}: {{subject}}"}).json()
url = f"/v1/hooks/{wh['id']}/{wh['secret']}"
r = c.post(url + "?wait=true", json={"customer": {"name": "Asha"}, "subject": "Login broken"}).json()
ok(r["answer"] == "ECHO[1]: New ticket from Asha: Login broken", f"webhook template filled: {r['answer']}")
ok(c.post(f"/v1/hooks/{wh['id']}/wrong", json={}).status_code == 404, "webhook with wrong secret -> 404")
r = c.post(url, json={"subject": "async"})
ok(r.json() == {"accepted": True, "trigger": wh["id"]}, "webhook without wait returns immediately")
kinds = {x["kind"] for x in c.get("/api/runs?limit=100").json()}
ok({"api", "mcp", "trigger"} <= kinds, f"runs recorded by kind: {sorted(kinds)}")
