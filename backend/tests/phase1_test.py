import os as _os, tempfile as _tf
TMP = _os.environ.get("AB_TEST_TMP") or _tf.mkdtemp(prefix="ab-tests-")
import os, sys, json, time, shutil
SP = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, SP)
os.environ.update(DATA_DIR=TMP + "/data_p1"); shutil.rmtree(TMP + "/data_p1", ignore_errors=True)
sys.path.insert(0, os.getcwd())
import fakemodel; fakemodel.patch()
from fastapi.testclient import TestClient
from app.main import app
ok = lambda c, m: print(("PASS " if c else "FAIL ") + m)
def events(r): return [(b.split("\n")[0][7:], json.loads(b.split("\n")[1][6:])) for b in r.text.strip().split("\n\n")]
with TestClient(app) as c:
    a = c.post("/api/agents", json={"name": "Calc", "tool_ids": ["builtin_calculator"]}).json()
    ok(a["version"] == 1, "create -> v1")
    body = {k: a[k] for k in ("name", "description", "system_prompt", "provider", "model", "kb_ids", "skill_ids", "tool_ids")}
    c.put(f"/api/agents/{a['id']}", json=dict(body, system_prompt="Be terse."))
    a2 = c.put(f"/api/agents/{a['id']}", json=dict(body, system_prompt="Be terse.")).json()
    ok(a2["version"] == 2, "real change -> v2, identical save -> still v2")
    vs = c.get(f"/api/agents/{a['id']}/versions").json()
    ok([v["version"] for v in vs] == [2, 1] and vs[1]["changes_vs_current"][0]["field"] == "system_prompt", "history + diff vs current")
    a3 = c.post(f"/api/agents/{a['id']}/versions/1/restore").json()
    ok(a3["version"] == 3 and a3["system_prompt"] == "", "restore v1 -> new v3 with old prompt")
    # traced chat
    ev = events(c.post(f"/api/agents/{a['id']}/chat", json={"message": "calc 6*7"}))
    run_ev = [d for e, d in ev if e == "run"]
    ok(run_ev and run_ev[0]["status"] == "ok", "chat ends with run summary event")
    r = c.get(f"/api/runs/{run_ev[0]['id']}").json()
    kinds = [(s["type"], s["name"]) for s in r["steps"]]
    ok(kinds == [("model", "claude-sonnet-5-5"), ("tool", "calculator"), ("model", "claude-sonnet-5-5")], f"trace steps {kinds}")
    ok(r["input_tokens"] == 2000 and r["output_tokens"] == 400 and r["cost_usd"] == 0.008, f"tokens + cost (2000 in/400 out @ \$2/\$10 = {r['cost_usd']})")
    ok("42" in r["steps"][1]["output_preview"] and r["output"] == "The answer is 42.", "tool I/O + final output captured")
    st = c.get("/api/runs/stats").json(); ok(st["runs"] == 1 and st["cost_usd"] == 0.008, f"stats {st}")
    # evals
    cases = [{"input": "How many sick days?", "expected": "12 days", "check": "contains"},
             {"input": "How many sick days?", "expected": "15 days", "check": "contains"},
             {"input": "How many sick days?", "expected": r"\b12\b", "check": "regex"},
             {"input": "How many sick days?", "expected": "Says 12 days", "check": "judge"},
             {"input": "What is the capital of Peru?", "expected": "Lima", "check": "judge"}]
    c.post(f"/api/agents/{a['id']}/evals/cases", json=cases)
    er = c.post(f"/api/agents/{a['id']}/evals/run").json()
    for _ in range(60):
        er = c.get(f"/api/evals/runs/{er['id']}").json()
        if er["status"] != "running": break
        time.sleep(0.5)
    res = [x["passed"] for x in er["results"]]
    ok(er["status"] == "done" and res == [True, False, True, True, False], f"eval results {res} ({er['passed']}/{er['total']})")
    ok(er["agent_version"] == 3 and er["cost_usd"] == 0.02, f"eval run records version + cost ({er['cost_usd']})")
    ok("missing: 15 days" in er["results"][1]["reason"], "failure reason explains")
    kinds = {x["kind"] for x in c.get("/api/runs?limit=50").json()}
    ok(kinds == {"chat", "eval", "judge"}, f"runs by kind {kinds}")
    r = c.post(f"/api/agents/nope/evals/run"); ok(r.status_code == 404, "unknown agent 404")
