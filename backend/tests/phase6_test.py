import os as _os, tempfile as _tf
TMP = _os.environ.get("AB_TEST_TMP") or _tf.mkdtemp(prefix="ab-tests-")
import json
import os
import shutil
import sqlite3
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

SP = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SP)
os.environ.update(DATA_DIR=TMP + "/data_p6")
os.environ.pop("ANTHROPIC_API_KEY", None)
os.environ.pop("TAVILY_API_KEY", None)
shutil.rmtree(TMP + "/data_p6", ignore_errors=True)
sys.path.insert(0, os.getcwd())
import fakemodel  # noqa: E402

fakemodel.patch()


class Echo(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"auth": self.headers.get("Authorization", "")}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


threading.Thread(target=HTTPServer(("127.0.0.1", 8957), Echo).serve_forever, daemon=True).start()

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

ok = lambda c, m: print(("PASS " if c else "FAIL ") + m)  # noqa: E731
with TestClient(app) as c:
    ok(c.get("/api/auth/status").json()["auth_enabled"] is False and c.get("/api/agents").status_code == 200, "no users: app is open")
    # secrets (while open)
    c.put("/api/secrets", json={"name": "echo_token", "value": "s3cr3t-value"})
    lst = {x["name"]: x for x in c.get("/api/secrets").json()}
    ok(lst["ECHO_TOKEN"]["stored"] and "value" not in lst["ECHO_TOKEN"], "secret stored; value never returned; name upper-cased")
    raw = sqlite3.connect(TMP + "/data_p6/app.db").execute("select value_encrypted from secret").fetchone()[0]
    ok("s3cr3t" not in raw and os.path.exists(TMP + "/data_p6/secrets.key"), "encrypted at rest with a local key file")
    t = c.post("/api/tools", json={"name": "Echo", "description": "x", "config": {"method": "GET", "url": "http://127.0.0.1:8957/x", "headers": {"Authorization": "Bearer ${ECHO_TOKEN}"}}}).json()
    r = c.post(f"/api/tools/{t['id']}/test", json={"args": {}}).json()["result"]
    ok("Bearer s3cr3t-value" in r, "${ECHO_TOKEN} resolved from the secret store")
    ok(c.get("/api/config").json()["providers"]["anthropic"] is False, "no Anthropic key yet")
    c.put("/api/secrets", json={"name": "ANTHROPIC_API_KEY", "value": "sk-ant-test"})
    ok(c.get("/api/config").json()["providers"]["anthropic"] is True, "provider key set from the Secrets page (no restart)")
    c.delete("/api/secrets/ECHO_TOKEN")
    r = c.post(f"/api/tools/{t['id']}/test", json={"args": {}}).json()["result"]
    ok("needs ECHO_TOKEN, which is not set" in r, f"deleted secret: tool explains what's missing: {r[:70]}")
    # network policy
    c.put("/api/secrets", json={"name": "ECHO_TOKEN", "value": "s3cr3t-value"})
    c.put("/api/settings/network", json={"allowlist": ["jsonplaceholder.typicode.com"], "block_private": False})
    r = c.post(f"/api/tools/{t['id']}/test", json={"args": {}}).json()["result"]
    ok("not in the outbound allow-list" in r, f"allow-list blocks other hosts: {r[:60]}")
    ok("Blocked" in c.post("/api/tools/builtin_fetch_webpage/test", json={"args": {"url": "https://example.com"}}).json()["result"], "fetch_webpage obeys allow-list")
    c.put("/api/settings/network", json={"allowlist": [], "block_private": True})
    r = c.post(f"/api/tools/{t['id']}/test", json={"args": {}}).json()["result"]
    ok("private network" in r, "private addresses blocked")
    kb = c.post("/api/knowledge-bases", json={"name": "k"}).json()["id"]
    c.post(f"/api/knowledge-bases/{kb}/sources/url", json={"url": "http://127.0.0.1:8957/"})
    time.sleep(1.5)
    src = c.get(f"/api/knowledge-bases/{kb}").json()["sources"][0]
    ok(src["status"] == "error" and "private network" in src["error"], "URL ingestion blocked too")
    c.put("/api/settings/network", json={"allowlist": ["127.0.0.1"], "block_private": True})
    r = c.post(f"/api/tools/{t['id']}/test", json={"args": {}}).json()["result"]
    ok("Blocked" not in r and "HTTP 200" in r, "allow-listed private host is allowed")
    c.put("/api/settings/network", json={"allowlist": [], "block_private": False})
    # turn on login
    agent = c.post("/api/agents", json={"name": "A"}).json()
    key = c.post("/api/keys", json={"name": "k"}).json()["key"]
    admin = c.post("/api/users", json={"email": "Admin@Example.com", "password": "correct-horse", "role": "viewer"}).json()
    ok(admin["role"] == "admin" and admin["token"], "first user becomes admin and is signed in")
    A = {"Authorization": f"Bearer {admin['token']}"}
    ok(c.get("/api/agents").status_code == 401 and c.get("/api/agents", headers=A).status_code == 200, "login now required")
    ok(c.get("/api/health").status_code == 200 and c.get("/api/auth/status").json()["auth_enabled"], "health + status stay open")
    ok(c.post("/api/users", json={"email": "x@y.z", "password": "12345678"}).status_code == 401, "can't create users without signing in")
    c.post("/api/users", json={"email": "ed@example.com", "password": "editor-pass", "role": "editor"}, headers=A)
    c.post("/api/users", json={"email": "vi@example.com", "password": "viewer-pass", "role": "viewer"}, headers=A)
    ok(c.post("/api/auth/login", json={"email": "vi@example.com", "password": "nope"}).status_code == 401, "wrong password rejected")
    E = {"Authorization": "Bearer " + c.post("/api/auth/login", json={"email": "ed@example.com", "password": "editor-pass"}).json()["token"]}
    V = {"Authorization": "Bearer " + c.post("/api/auth/login", json={"email": "vi@example.com", "password": "viewer-pass"}).json()["token"]}
    ok(c.post("/api/agents", json={"name": "B"}, headers=E).status_code == 200 and c.get("/api/secrets", headers=E).status_code == 403, "editor builds, but no secrets/users/settings")
    ok(c.get("/api/agents", headers=V).status_code == 200 and c.post("/api/agents", json={"name": "C"}, headers=V).status_code == 403, "viewer reads but can't change")
    ok(c.post(f"/api/agents/{agent['id']}/chat", json={"message": "hi"}, headers=V).status_code == 200, "viewer can chat")
    ok(c.get("/api/auth/status", headers=V).json()["user"]["role"] == "viewer", "status returns the signed-in user")
    r = c.post(f"/v1/agents/{agent['id']}/chat", json={"message": "hi"}, headers={"Authorization": f"Bearer {key}"})
    ok(r.status_code == 200, "public API still uses API keys when login is on")
    c.post("/api/auth/logout", headers=V)
    ok(c.get("/api/agents", headers=V).status_code == 401, "logout ends the session")
    admins = [u for u in c.get("/api/users", headers=A).json() if u["role"] == "admin"]
    ok(c.patch(f"/api/users/{admins[0]['id']}", json={"role": "editor"}, headers=A).status_code == 400, "can't remove the last admin")
