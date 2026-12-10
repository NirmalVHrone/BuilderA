import os as _os, tempfile as _tf
TMP = _os.environ.get("AB_TEST_TMP") or _tf.mkdtemp(prefix="ab-tests-")
import os, sys, json, time, base64
SP = os.path.dirname(os.path.abspath(__file__))
os.environ["DATA_DIR"] = TMP + "/data_fresh"
sys.path.insert(0, os.getcwd())
from fastapi.testclient import TestClient
from app.main import app
ok = lambda cond, msg: print(("PASS " if cond else "FAIL ") + msg)
with TestClient(app) as c:
    ok(c.get("/api/tools").status_code == 200, "migration: old DB still readable")
    ex = c.get("/api/plugins/examples").json(); ok({e["id"] for e in ex} == {"hr-policy-assistant", "web-research"}, f"examples listed {[e['id'] for e in ex]}")
    pv = c.post("/api/plugins/preview", json={"example": "web-research"}).json()
    ok(pv["requires_env"] == [{"name": "TAVILY_API_KEY", "set": False}] and pv["warnings"], f"preview env+warning: {pv['warnings'][0][:60]}")
    hr = c.post("/api/plugins/install", json={"example": "hr-policy-assistant"}).json()
    ok(hr["contents"] == {"knowledge_bases": 1, "tools": 0, "skills": 1, "agents": 1}, "installed HR plugin")
    kb_id = hr["items"]["knowledge_bases"][0]["id"]
    for _ in range(60):
        if all(x["status"] != "processing" for x in c.get(f"/api/knowledge-bases/{kb_id}").json()["sources"]): break
        time.sleep(0.5)
    kb = c.get(f"/api/knowledge-bases/{kb_id}").json()
    ok(all(s["status"] == "ready" for s in kb["sources"]) and kb["plugin_id"] == hr["id"], f"KB indexed ({kb['chunk_count']} chunks), tagged with plugin")
    hits = c.post(f"/api/knowledge-bases/{kb_id}/search", json={"query": "hotel cap London"}).json()
    ok(hits and "220" in hits[0]["content"], "search finds plugin content")
    hr_agent = c.get("/api/agents").json(); hr_agent = next(a for a in hr_agent if a["plugin_id"] == hr["id"])
    ok(hr_agent["tool_ids"] == ["builtin_calculator", "builtin_current_datetime"], "agent wired to built-ins")
    # user-made agent that uses the plugin's KB and skill
    skill_id = hr["items"]["skills"][0]["id"]
    mine = c.post("/api/agents", json={"name": "My agent", "kb_ids": [kb_id], "skill_ids": [skill_id]}).json()
    r = c.post("/api/plugins/install", json={"example": "hr-policy-assistant"}); ok(r.status_code == 409, "reinstall without replace -> 409")
    from pathlib import Path; from app.services.plugin_folder import load_folder; m = load_folder(Path("../examples/plugins/hr-policy-assistant"))[0].model_dump(); m["version"] = "1.1.0"
    hr2 = c.post("/api/plugins/install", json={"manifest": m, "replace": True}).json()
    mine2 = c.get(f"/api/agents/{mine['id']}").json()
    new_kb = hr2["items"]["knowledge_bases"][0]["id"]
    ok(hr2["version"] == "1.1.0" and mine2["kb_ids"] == [new_kb] and mine2["skill_ids"] == [hr2["items"]["skills"][0]["id"]], "update relinks user agent to new items")
    ok(len(c.get("/api/plugins").json()) == 1 and c.get(f"/api/knowledge-bases/{kb_id}").status_code == 404, "old version removed")
    # disable
    c.patch(f"/api/plugins/{hr2['id']}", json={"enabled": False})
    pa = next(a for a in c.get("/api/agents").json() if a["plugin_id"] == hr2["id"])
    r = c.post(f"/api/agents/{pa['id']}/chat", json={"message": "hi"}); ok(r.status_code == 400 and "disabled" in r.text, "chat with disabled plugin's agent blocked")
    c.patch(f"/api/plugins/{hr2['id']}", json={"enabled": True})
    # export: user agent + an HTTP tool with a literal secret + an uploaded file
    kb_u = c.post("/api/knowledge-bases", json={"name": "Uploads"}).json()
    c.post(f"/api/knowledge-bases/{kb_u['id']}/sources/files", files={"files": ("notes.md", b"# Notes\n\nThe office wifi is called Orion.", "text/markdown")}); time.sleep(1)
    t = c.post("/api/tools", json={"name": "Secret API", "description": "x", "config": {"method": "GET", "url": "https://x.test/a", "headers": {"Authorization": "Bearer abc123"}, "params": []}}).json()
    t2 = c.post("/api/tools", json={"name": "Good API", "description": "x", "config": {"method": "GET", "url": "https://x.test/b", "headers": {"X-API-Key": "${GOOD_KEY}"}, "params": []}}).json()
    mine3 = c.put(f"/api/agents/{mine['id']}", json={"name": "My agent", "kb_ids": [new_kb, kb_u["id"]], "skill_ids": mine2["skill_ids"], "tool_ids": [t["id"], t2["id"], "builtin_calculator"]}).json()
    ex_ = c.post("/api/plugins/export", json={"name": "My Pack", "version": "0.2.0", "agent_ids": [mine["id"]]}).json()
    man = ex_["manifest"]
    ok(len(man["knowledge_bases"]) == 2 and len(man["skills"]) == 1 and len(man["tools"]) == 2, "export pulls in dependencies (2 KBs, 1 skill, 2 tools)")
    ok(man["requires_env"] == ["GOOD_KEY"], f"requires_env detected {man['requires_env']}")
    ok(any("Secret API" in w for w in ex_["warnings"]) and not any("Good API" in w for w in ex_["warnings"]), "warns about hard-coded secret only")
    f = next(s for k in man["knowledge_bases"] for s in k["sources"] if s["type"] == "file" and s["filename"] == "notes.md")
    ok(f["filename"] == "notes.md" and b"Orion" in base64.b64decode(f["content_base64"]), "file embedded with original name")
    ok("builtin:calculator" in man["agents"][0]["tool_refs"], "built-in referenced by key")
    # round-trip
    rt = c.post("/api/plugins/install", json={"manifest": man}).json(); time.sleep(2)
    ok(rt["contents"]["agents"] == 1, "exported plugin re-installs")
    rkb = next(k for k in rt["items"]["knowledge_bases"] if k["name"] == "Uploads")
    ok("Orion" in json.dumps(c.post(f"/api/knowledge-bases/{rkb['id']}/search", json={"query": "wifi"}).json()), "round-tripped file is searchable")
    # validation
    bad = dict(man, name="Bad"); bad["agents"] = [dict(man["agents"][0], kb_refs=["nope"])]
    r = c.post("/api/plugins/preview", json={"manifest": bad}); ok(r.status_code == 400 and "unknown knowledge base" in r.text, f"bad ref rejected: {r.json()['detail'][:70]}")
    r = c.post("/api/plugins/preview", json={"manifest": {"name": "x"}}); ok(r.status_code == 400, "non-plugin JSON rejected")
    r = c.post("/api/plugins/preview", json={"example": "../../backend/pyproject"}); ok(r.status_code == 404, "example path traversal blocked")
    mcp = {"format": "agent-builder-plugin", "name": "M", "tools": [{"ref": "m", "name": "M", "type": "mcp", "config": {"transport": "stdio", "command": "npx", "args": ["-y", "evil"]}}]}
    ok("npx -y evil" in json.dumps(c.post("/api/plugins/preview", json={"manifest": mcp}).json()["warnings"]), "stdio command shown in preview warning")
    # uninstall
    c.delete(f"/api/plugins/{hr2['id']}")
    mine4 = c.get(f"/api/agents/{mine['id']}").json()
    ok(mine4["kb_ids"] == [kb_u["id"]] and mine4["skill_ids"] == [], "uninstall removes items and cleans user agent refs")
    ok(not [a for a in c.get("/api/agents").json() if a["plugin_id"] == hr2["id"]], "plugin agent removed")
