import os as _os, tempfile as _tf
TMP = _os.environ.get("AB_TEST_TMP") or _tf.mkdtemp(prefix="ab-tests-")
import os, sys, itertools, json
SP = os.path.dirname(os.path.abspath(__file__))
os.environ["DATA_DIR"] = TMP + "/data_mcp2"
sys.path.insert(0, os.getcwd())
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
class Fake(BaseChatModel):
    script: list
    i: int = 0
    def bind_tools(self, tools, **kw):
        print("  model sees tools:", sorted(t.name if hasattr(t, "name") else t["name"] for t in tools)); return self
    @property
    def _llm_type(self): return "fake"
    def _generate(self, messages, stop=None, run_manager=None, **kw):
        m = self.script[min(self.i, len(self.script) - 1)]; self.i += 1
        return ChatResult(generations=[ChatGeneration(message=m)])
def fake_get(provider, model=None):
    return Fake(script=[
        AIMessage("", tool_calls=[{"id": "c1", "name": "greet", "args": {"name": "Nirmal"}}, {"id": "c2", "name": "add", "args": {"a": 2, "b": 40}}]),
        AIMessage("", tool_calls=[{"id": "c3", "name": "greet", "args": {"name": "again"}}]),
        AIMessage("All done."),
    ])
import app.agents.builder as b, app.routers.agents as ra
b.get_chat_model = fake_get; ra.get_chat_model = lambda *a, **k: None
from fastapi.testclient import TestClient
from app.main import app
py = sys.executable
with TestClient(app) as c:
    stdio = c.post("/api/tools/mcp", json={"name": "Demo stdio", "description": "demo", "config": {"transport": "stdio", "command": py, "args": [SP + "/fixtures/demo_mcp.py"], "env": {"GREETING": "Namaste"}}}).json()
    print("stdio discovered:", [t["name"] for t in stdio["config"]["discovered"]], "error:", stdio["config"]["error"])
    http = c.post("/api/tools/mcp", json={"name": "Demo http", "config": {"transport": "streamable_http", "url": "http://127.0.0.1:8931/mcp", "enabled_tools": ["add"]}}).json()
    print("http discovered:", [t["name"] for t in http["config"]["discovered"]], "error:", http["config"]["error"])
    bad = c.post("/api/tools/mcp", json={"name": "Broken", "config": {"transport": "stdio", "command": "/nonexistent/bin"}}).json()
    print("broken error:", bad["config"]["error"][:80])
    print("test call:", c.post(f"/api/tools/{stdio['id']}/test", json={"mcp_tool": "add", "args": {"a": 1, "b": 2}}).json())
    print("http test:", c.post(f"/api/tools/{http['id']}/test", json={"mcp_tool": "add", "args": {"a": 5, "b": 5}}).json())
    a = c.post("/api/agents", json={"name": "MCP agent", "tool_ids": [stdio["id"], http["id"], bad["id"]]}).json()
    r = c.post(f"/api/agents/{a['id']}/chat", json={"message": "go"})
    for block in r.text.strip().split("\n\n"):
        ev, data = block.split("\n", 1)
        print(" ", ev[7:], data[6:][:110])
    conv = c.get(f"/api/agents/{a['id']}/conversations").json()[0]["id"]
    print("history roles:", [m["role"] for m in c.get(f"/api/conversations/{conv}/messages").json()])
