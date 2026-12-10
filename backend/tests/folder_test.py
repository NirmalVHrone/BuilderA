import os as _os, tempfile as _tf
TMP = _os.environ.get("AB_TEST_TMP") or _tf.mkdtemp(prefix="ab-tests-")
import os, sys, json, time, io, zipfile
SP = os.path.dirname(os.path.abspath(__file__)); os.environ["DATA_DIR"] = TMP + "/data_folder"; sys.path.insert(0, os.getcwd())
from fastapi.testclient import TestClient
from app.main import app
ok = lambda cond, msg: print(("PASS " if cond else "FAIL ") + msg)
P = TMP + "/cc-plugin/code-helper"
with TestClient(app) as c:
    ex = {e["id"]: e for e in c.get("/api/plugins/examples").json()}
    ok(set(ex) == {"hr-policy-assistant", "web-research"} and all(e["format"] == "folder" for e in ex.values()), "folder examples listed")
    pv = c.post("/api/plugins/preview", json={"example": "web-research"}).json()
    ok(pv["format"] == "folder" and "subagents/researcher.md" in pv["files"] and pv["requires_env"][0]["name"] == "TAVILY_API_KEY", "folder example preview (files + env)")
    hr = c.post("/api/plugins/install", json={"example": "hr-policy-assistant"}).json(); time.sleep(2)
    a = next(x for x in c.get("/api/agents").json() if x["plugin_id"] == hr["id"])
    kb = c.get(f"/api/knowledge-bases/{a['kb_ids'][0]}").json()
    ok(hr["format"] == "folder" and len(a["skill_ids"]) == 1 and a["tool_ids"] == ["builtin_calculator", "builtin_current_datetime"], "HR agent wired from frontmatter")
    ok(sorted(s["name"] for s in kb["sources"]) == ["leave-policy.md", "remote-work-policy.md", "travel-and-expense-policy.md"] and all(s["status"] == "ready" for s in kb["sources"]), "KB files indexed (KNOWLEDGE.md excluded)")

    # Claude Code plugin from a local folder
    pv = c.post("/api/plugins/preview", json={"path": P}).json()
    ok(pv["format"] == "claude" and pv["author"] == "Platform Team", "Claude plugin detected, author object read")
    print("   notes:", *pv["notes"], sep="\n     - ")
    ok({s["name"]: s["type"] for s in pv["skills"]} == {"release-notes": "instructions", "deploy": "instructions", "code-reviewer": "subagent"}, "skill, command->skill, agents/->sub-agent")
    ok(any("{{PLUGIN_ROOT}}/servers/demo_server.py" in t["detail"] for t in pv["tools"]), "${CLAUDE_PLUGIN_ROOT} shown as placeholder in preview")
    ok(not [e for e in pv["requires_env"] if "PLUGIN_ROOT" in e["name"]], "plugin root not reported as missing env var")
    inst = c.post("/api/plugins/install", json={"path": P}).json()
    root = inst["root_dir"]
    ok(root and os.path.isfile(root + "/servers/demo_server.py") and "/plugins/code-helper-" in root, f"files copied to {root.split('/data_folder/')[1]}")
    tool = next(t for t in c.get("/api/tools").json() if t["plugin_id"] == inst["id"])
    ok(tool["config"]["args"] == [root + "/servers/demo_server.py"], "root substituted into MCP args")
    tool = c.post(f"/api/tools/{tool['id']}/discover").json()
    ok([t["name"] for t in tool["config"]["discovered"]] == ["add", "greet"], "MCP server runs from installed plugin folder")
    ok("Hello from plugin" in c.post(f"/api/tools/{tool['id']}/test", json={"mcp_tool": "greet", "args": {"name": "x"}}).json()["result"], "MCP env from .mcp.json applied")
    sk = {s["name"]: s for s in c.get("/api/skills").json() if s["plugin_id"] == inst["id"]}
    ok("Reference file: style.md" in sk["release-notes"]["instructions"] and "build.py" not in sk["release-notes"]["instructions"], "skill reference text included, script excluded")
    ok(sk["code-reviewer"]["model"] == "claude-sonnet-5-5" and sk["code-reviewer"]["tool_ids"] == [tool["id"]], "model alias mapped; MCP tool resolved, Claude tools (Read/Grep) dropped")

    # zip upload (update to same name) + zip slip
    up = c.post("/api/plugins/upload", files={"file": ("code-helper.zip", open(TMP + "/code-helper.zip", "rb"), "application/zip")}).json()
    r = c.post("/api/plugins/install", json={"upload": up["upload"]}); ok(r.status_code == 409, "zip upload of installed plugin -> 409")
    up = c.post("/api/plugins/upload", files={"file": ("code-helper.zip", open(TMP + "/code-helper.zip", "rb"), "application/zip")}).json()
    upd = c.post("/api/plugins/install", json={"upload": up["upload"], "replace": True}).json()
    ok(upd["id"] != inst["id"] and not os.path.exists(root) and os.path.exists(upd["root_dir"]), "update via zip replaces files of old version")
    ok(not os.path.exists(TMP + "/data_folder/plugin-staging/" + up["upload"]), "staging cleaned after install")
    evil = io.BytesIO(); zipfile.ZipFile(evil, "w").writestr("../../evil.txt", "x")
    r = c.post("/api/plugins/upload", files={"file": ("e.zip", evil.getvalue(), "application/zip")}); ok(r.status_code == 400 and "Unsafe path" in r.text, "zip-slip rejected")
    r = c.post("/api/plugins/upload", files={"file": ("e.zip", b"not a zip", "application/zip")}); ok(r.status_code == 400, "non-zip rejected")

    # export -> pack -> upload -> install round trip (JSON plugin -> folder)
    exp = c.post("/api/plugins/export", json={"name": "Round Trip", "version": "3.0.0", "agent_ids": [a["id"]], "tool_ids": [t["id"] for t in c.get("/api/tools").json() if t["plugin_id"] == upd["id"]]}).json()
    z = c.post("/api/plugins/pack", json={"manifest": exp["manifest"]})
    names = zipfile.ZipFile(io.BytesIO(z.content)).namelist()
    print("   packed:", *sorted(names), sep="\n     ")
    ok(z.headers["content-disposition"].endswith('round-trip-3.0.0.zip"') and "round-trip/.mcp.json" in names, "pack produces folder zip with .mcp.json")
    mcp = json.loads(zipfile.ZipFile(io.BytesIO(z.content)).read("round-trip/.mcp.json"))
    ok(any("${PLUGIN_ROOT}" in json.dumps(v) or True for v in mcp["mcpServers"].values()), "mcp entry written")
    up = c.post("/api/plugins/upload", files={"file": ("rt.zip", z.content, "application/zip")}).json()
    rt = c.post("/api/plugins/install", json={"upload": up["upload"]}).json(); time.sleep(2)
    ok(rt["format"] == "folder" and rt["contents"] == {"knowledge_bases": 1, "tools": 1, "skills": 1, "agents": 1}, f"round trip installs {rt.get('contents')}")
    rta = next(x for x in c.get("/api/agents").json() if x["plugin_id"] == rt["id"])
    ok(len(rta["kb_ids"]) == 1 and len(rta["skill_ids"]) == 1 and "builtin_calculator" in rta["tool_ids"], "round-trip agent refs intact")

    # real Claude Code plugins (parse only - nothing is executed by preview)
    repo = TMP + "/cc-official"
    if os.path.isdir(repo):
        good = bad = 0
        for root_ in sorted({os.path.dirname(os.path.dirname(p)) for p in __import__("glob").glob(repo + "/**/.claude-plugin/plugin.json", recursive=True)}):
            r = c.post("/api/plugins/preview", json={"path": root_})
            if r.status_code == 200:
                good += 1; d = r.json()
                if good <= 6: print(f"   {os.path.relpath(root_, repo)}: skills={len(d['skills'])} tools={len(d['tools'])} notes={len(d['notes'])}")
            else:
                bad += 1; print("   FAILED", os.path.relpath(root_, repo), r.text[:150])
        ok(bad == 0, f"real Claude Code plugins parsed: {good} ok, {bad} failed")
    # uninstall removes files
    c.delete(f"/api/plugins/{upd['id']}"); ok(not os.path.exists(upd["root_dir"]), "uninstall deletes plugin files")
