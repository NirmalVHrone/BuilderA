import os as _os, tempfile as _tf
TMP = _os.environ.get("AB_TEST_TMP") or _tf.mkdtemp(prefix="ab-tests-")
import os, sys, json, io, zipfile, shutil
SP = os.path.dirname(os.path.abspath(__file__))
os.environ.update(DATA_DIR=TMP + "/data_builder", PLUGIN_WORKSPACE=TMP + "/workspace", ANTHROPIC_API_KEY="sk-dummy")
shutil.rmtree(TMP + "/data_builder", ignore_errors=True); shutil.rmtree(TMP + "/workspace", ignore_errors=True)
sys.path.insert(0, os.getcwd())
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult

def last_tool(msgs):
    for m in reversed(msgs):
        if isinstance(m, ToolMessage): return m
        if isinstance(m, HumanMessage): return None

class Scripted(BaseChatModel):
    def bind_tools(self, tools, **kw): return self
    @property
    def _llm_type(self): return "scripted"
    def _generate(self, messages, stop=None, run_manager=None, **kw):
        human = [m for m in messages if isinstance(m, HumanMessage)][-1].content
        t = last_tool(messages)
        call = lambda name, args, i: AIMessage("", tool_calls=[{"id": f"c{i}-{len(messages)}", "name": name, "args": args}])
        if t is None:
            if "HR" in human: return ChatResult(generations=[ChatGeneration(message=AIMessage("Who will use it, and which policies should it cover? Or say *defaults*."))])
            if "defaults" in human: return ChatResult(generations=[ChatGeneration(message=call("list_library", {}, 1))])
            if "bundle" in human: return ChatResult(generations=[ChatGeneration(message=call("create_plugin", {"name": "HR Pack", "description": "HR bot", "agent_ids": [self._agent]}, 9))])
            if "skill please" in human: return ChatResult(generations=[ChatGeneration(message=call("create_skill", {"name": "Tmp", "description": "x", "type": "instructions", "instructions": "x"}, 7))])
            return ChatResult(generations=[ChatGeneration(message=AIMessage("ok"))])
        body = t.content.split("Tool response:", 1)[-1].strip()
        try: data = json.loads(body)
        except ValueError: data = {}
        if t.name == "list_library":
            return ChatResult(generations=[ChatGeneration(message=call("create_skill", {"name": "Policy answers", "description": "Use for policy questions.", "type": "instructions", "instructions": "1. Search\n2. Answer\n3. Cite"}, 2))])
        if t.name == "create_skill" and data.get("ok"):
            Scripted._skill = data["id"]
            return ChatResult(generations=[ChatGeneration(message=call("create_agent", {"name": "HR Bot", "description": "Answers HR questions", "system_prompt": "Be helpful.", "skill_ids": [data["id"]], "tool_ids": ["builtin_calculator"]}, 3))])
        if t.name == "create_agent" and data.get("ok"):
            Scripted._agent = data["id"]
            return ChatResult(generations=[ChatGeneration(message=AIMessage(f"Done! Created [HR Bot]({data['link']})."))])
        return ChatResult(generations=[ChatGeneration(message=AIMessage(f"Noted: {t.content[:600]}"))])

import app.agents.llm as _llm
_llm.check_provider = lambda p, force=False: {"configured": True, "reachable": True, "error": "", "model": "x", "model_available": True}
import app.agents.builder_assistant as ba
ba.get_chat_model = lambda *a, **k: Scripted()
from fastapi.testclient import TestClient
from app.main import app
ok = lambda cond, msg: print(("PASS " if cond else "FAIL ") + msg)
def events(r):
    out = []
    for block in r.text.strip().split("\n\n"):
        lines = block.split("\n"); out.append((lines[0][7:], json.loads(lines[1][6:])))
    return out
with TestClient(app) as c:
    ok(c.get("/api/builder/status").json()["available"], "status: builder available")
    ev = events(c.post("/api/builder/chat", json={"message": "I want an HR agent"}))
    conv = ev[0][1]["id"]
    ok(any(e == "token" and "defaults" in d["text"] for e, d in ev), "asks clarifying question")
    ev = events(c.post("/api/builder/chat", json={"message": "go with defaults", "conversation_id": conv}))
    names = [d.get("name") for e, d in ev if e == "tool_call"]
    appr = [d for e, d in ev if e == "approval"]
    ok(names == ["list_library", "create_skill"] and appr and appr[0]["action_requests"][0]["name"] == "create_skill", "reads library, then pauses on create_skill")
    ok(appr[0]["review_configs"][0]["allowed_decisions"] == ["approve", "edit", "reject"], "approve/edit/reject offered")
    ok(c.get("/api/skills").json() == [], "nothing created before approval")
    h = c.get(f"/api/builder/conversations/{conv}/messages").json()
    ok(h["pending"] and h["pending"]["action_requests"][0]["args"]["name"] == "Policy answers", "history reports pending approval")
    # edit: rename the skill before it runs
    args = dict(appr[0]["action_requests"][0]["args"], name="Policy answer format")
    ev = events(c.post("/api/builder/resume", json={"conversation_id": conv, "decisions": [{"type": "edit", "edited_action": {"name": "create_skill", "args": args}}]}))
    skills = c.get("/api/skills").json()
    ok([s["name"] for s in skills] == ["Policy answer format"], "edited args were used")
    appr = [d for e, d in ev if e == "approval"]
    ok(appr and appr[0]["action_requests"][0]["name"] == "create_agent" and appr[0]["action_requests"][0]["args"]["skill_ids"] == [skills[0]["id"]], "then pauses on create_agent using the new skill id")
    ev = events(c.post("/api/builder/resume", json={"conversation_id": conv, "decisions": [{"type": "approve"}]}))
    agents = c.get("/api/agents").json()
    ok(len(agents) == 1 and agents[0]["skill_ids"] == [skills[0]["id"]] and agents[0]["tool_ids"] == ["builtin_calculator"], "agent created on approve")
    ok(any(e == "token" and f"/agents/{agents[0]['id']}" in d["text"] for e, d in ev), "final message links to the agent")
    r = c.post("/api/builder/resume", json={"conversation_id": conv, "decisions": [{"type": "approve"}]}); ok(r.status_code == 409, "resume with nothing pending -> 409")
    # reject with feedback
    ev = events(c.post("/api/builder/chat", json={"message": "skill please", "conversation_id": conv}))
    ev = events(c.post("/api/builder/resume", json={"conversation_id": conv, "decisions": [{"type": "reject", "message": "not needed"}]}))
    ok(len(c.get("/api/skills").json()) == 1 and any(e == "token" and "not needed" in d["text"] for e, d in ev), "reject: nothing created, model sees reason")
    # typing while an approval is pending = reject with that text
    events(c.post("/api/builder/chat", json={"message": "skill please", "conversation_id": conv}))
    ev = events(c.post("/api/builder/chat", json={"message": "actually make it shorter", "conversation_id": conv}))
    print("   rejection seen by model:", next(d["text"] for e, d in ev if e == "token")[:300])
    ok(len(c.get("/api/skills").json()) == 1 and any(e == "token" and "make it shorter" in d["text"] for e, d in ev), "typing during approval rejects with feedback")
    ok(c.get(f"/api/builder/conversations/{conv}/messages").json()["pending"] is None, "no stale pending approval")
    # wrong decision count
    events(c.post("/api/builder/chat", json={"message": "skill please", "conversation_id": conv}))
    r = c.post("/api/builder/resume", json={"conversation_id": conv, "decisions": []}); ok(r.status_code == 400, "decision count validated")
    c.post("/api/builder/resume", json={"conversation_id": conv, "decisions": [{"type": "reject"}]})
    # plugin
    events(c.post("/api/builder/chat", json={"message": "bundle it as a plugin", "conversation_id": conv}))
    ev = events(c.post("/api/builder/resume", json={"conversation_id": conv, "decisions": [{"type": "approve"}]}))
    res = json.loads(next(d["content"] for e, d in ev if e == "tool_result" and d["name"] == "create_plugin"))
    ok(res["ok"] and "agents/hr-bot.md" in res["files"] and "skills/policy-answer-format/SKILL.md" in res["files"], f"plugin folder written: {res['files']}")
    z = c.get(res["download"]); ok(z.status_code == 200 and "hr-pack/agents/hr-bot.md" in zipfile.ZipFile(io.BytesIO(z.content)).namelist(), "plugin zip downloadable")
    ok(c.post("/api/plugins/preview", json={"path": res["folder"]}).json()["agents"][0]["name"] == "HR Bot", "created plugin folder installs-ready (preview OK)")
    # conversations
    ok([x["id"] for x in c.get("/api/builder/conversations").json()] == [conv], "builder conversations listed")
    ok(not [x for x in c.get(f"/api/agents/{agents[0]['id']}/conversations").json()], "builder threads not mixed into agent chats")
    ok(c.get("/api/builder/plugins/..%2Fetc.zip").status_code == 404, "download path traversal blocked")
