import os as _os, tempfile as _tf
TMP = _os.environ.get("AB_TEST_TMP") or _tf.mkdtemp(prefix="ab-tests-")
import hashlib
import hmac
import json
import os
import shutil
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

SP = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SP)
MOCK = "http://127.0.0.1:8958"
os.environ.update(DATA_DIR=TMP + "/data_p7", NOTION_API_URL=MOCK, NOTION_TOKEN="secret_n", CONFLUENCE_BASE_URL=MOCK, CONFLUENCE_EMAIL="a@b.c",
                  CONFLUENCE_API_TOKEN="tok", SLACK_API_URL=MOCK + "/api", SLACK_BOT_TOKEN="xoxb-1", SLACK_SIGNING_SECRET="sigsecret")
shutil.rmtree(TMP + "/data_p7", ignore_errors=True)
sys.path.insert(0, os.getcwd())

PAGE = "1a2b3c4d5e6f70819293a4b5c6d7e8f9"
CHILD = "ffffffffeeeeddddccccbbbbaaaa9999"
posted = []
seen_auth = {}


def dashed(x):
    return f"{x[:8]}-{x[8:12]}-{x[12:16]}-{x[16:20]}-{x[20:]}"


def rt(text):
    return [{"plain_text": text}]


class Mock(BaseHTTPRequestHandler):
    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        seen_auth[u.path.split("/")[1]] = self.headers.get("Authorization", "")
        if u.path == f"/v1/pages/{dashed(PAGE)}":
            return self._json({"properties": {"Name": {"type": "title", "title": rt("Onboarding guide")}}})
        if u.path == f"/v1/pages/{dashed(CHILD)}":
            return self._json({"properties": {"title": {"type": "title", "title": rt("Laptop setup")}}})
        if u.path == f"/v1/blocks/{dashed(PAGE)}/children":
            if "start_cursor" not in q:  # first page of results
                return self._json({"results": [
                    {"id": "b1", "type": "heading_1", "heading_1": {"rich_text": rt("Welcome")}, "has_children": False},
                    {"id": "b2", "type": "paragraph", "paragraph": {"rich_text": rt("Your first week includes a security training.")}, "has_children": True},
                ], "has_more": True, "next_cursor": "c2"})
            return self._json({"results": [
                {"id": "b3", "type": "bulleted_list_item", "bulleted_list_item": {"rich_text": rt("Badge pickup at reception")}, "has_children": False},
                {"id": CHILD, "type": "child_page", "child_page": {"title": "Laptop setup"}, "has_children": True},
            ], "has_more": False})
        if u.path == "/v1/blocks/b2/children":
            return self._json({"results": [{"id": "b2a", "type": "paragraph", "paragraph": {"rich_text": rt("Training is on Wednesday at 10:00.")}}], "has_more": False})
        if u.path == f"/v1/blocks/{dashed(CHILD)}/children":
            return self._json({"results": [{"id": "c1", "type": "paragraph", "paragraph": {"rich_text": rt("Enable disk encryption before connecting to VPN.")}}], "has_more": False})
        if u.path == "/v1/pages/00000000000000000000000000000000".replace("00000000000000000000000000000000", dashed("0" * 32)):
            return self._json({}, 404)
        if u.path == "/wiki/rest/api/content/12345":
            return self._json({"title": "Expense policy", "body": {"storage": {"value": "<h1>Expenses</h1><p>Meals are reimbursed up to 40 EUR per day.</p>"}}})
        if u.path == "/wiki/rest/api/content" and q.get("spaceKey") == ["ENG"]:
            return self._json({"results": [{"title": f"Runbook {i}", "body": {"storage": {"value": f"<p>Restart service {i} with the deploy tool.</p>"}}} for i in range(3)]})
        return self._json({"message": "not found"}, 404)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/api/chat.postMessage":
            posted.append({**body, "auth": self.headers.get("Authorization")})
            return self._json({"ok": True})
        return self._json({}, 404)

    def log_message(self, *a):
        pass


threading.Thread(target=HTTPServer(("127.0.0.1", 8958), Mock).serve_forever, daemon=True).start()

import fakemodel  # noqa: E402
from langchain_core.messages import AIMessage  # noqa: E402


def script(messages):
    h = fakemodel.last_human(messages).content
    turns = sum(1 for m in messages if m.type == "human")
    return AIMessage(f"[{turns}] You said: {h}")


fakemodel.patch(script)
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

ok = lambda c, m: print(("PASS " if c else "FAIL ") + m)  # noqa: E731


def wait(c, kb):
    for _ in range(40):
        d = c.get(f"/api/knowledge-bases/{kb}").json()
        if all(s["status"] != "processing" for s in d["sources"]):
            return d
        time.sleep(0.3)
    return d


def slack(c, payload, retry=False, bad=False):
    body = json.dumps(payload).encode()
    ts = str(int(time.time()))
    sig = "v0=" + hmac.new(b"wrong" if bad else b"sigsecret", f"v0:{ts}:".encode() + body, hashlib.sha256).hexdigest()
    headers = {"x-slack-request-timestamp": ts, "x-slack-signature": sig, "content-type": "application/json"}
    if retry:
        headers["x-slack-retry-num"] = "1"
    return c.post("/v1/slack/events", content=body, headers=headers)


with TestClient(app) as c:
    from app.services.connectors import notion_page_id

    ok(notion_page_id(f"https://www.notion.so/acme/Face-Bead-Cafe-{PAGE}?pvs=4") == dashed(PAGE), "Notion id parsed from a link whose title has hex-like words")
    kb = c.post("/api/knowledge-bases", json={"name": "Wiki"}).json()["id"]
    c.post(f"/api/knowledge-bases/{kb}/sources/connector", json={"type": "notion", "ref": f"https://www.notion.so/acme/Onboarding-{PAGE}"})
    d = wait(c, kb)
    s = d["sources"][0]
    ok(s["status"] == "ready" and s["options"]["pages"] == 2 and s["name"] == "Onboarding guide", f"Notion page + sub-page imported ({s.get('options')}, {s['error'][:80]})")
    ok(seen_auth.get("v1") == "Bearer secret_n", "Notion token sent")
    hits = c.post(f"/api/knowledge-bases/{kb}/search", json={"query": "when is the security training"}).json()
    ok(hits and "Wednesday" in hits[0]["content"], "nested block content searchable")
    hits = c.post(f"/api/knowledge-bases/{kb}/search", json={"query": "disk encryption VPN"}).json()
    ok(hits and hits[0]["source"] == "Laptop setup", f"sub-page labelled by its title: {hits[0]['source'] if hits else None}")
    ok(any("Badge pickup" in h["content"] for h in c.post(f"/api/knowledge-bases/{kb}/search", json={"query": "badge reception"}).json()), "second results page (pagination) imported")
    c.post(f"/api/knowledge-bases/{kb}/sources/connector", json={"type": "confluence", "ref": f"{MOCK}/wiki/spaces/FIN/pages/12345/Expense+policy"})
    c.post(f"/api/knowledge-bases/{kb}/sources/connector", json={"type": "confluence", "ref": "SPACE:ENG"})
    d = wait(c, kb)
    conf = [x for x in d["sources"] if x["type"] == "confluence"]
    ok(all(x["status"] == "ready" for x in conf) and sorted(x["options"]["pages"] for x in conf) == [1, 3], f"Confluence page + space imported: {[(x['name'], x['status'], x['error'][:60]) for x in conf]}")
    ok("40 EUR" in c.post(f"/api/knowledge-bases/{kb}/search", json={"query": "meal reimbursement"}).json()[0]["content"], "Confluence content searchable")
    os.environ.pop("NOTION_TOKEN")
    c.post(f"/api/knowledge-bases/{kb}/sources/connector", json={"type": "notion", "ref": PAGE})
    d = wait(c, kb)
    ok(any("Missing NOTION_TOKEN" in x["error"] for x in d["sources"]), "missing token explained")

    # Slack
    ok(slack(c, {"type": "url_verification", "challenge": "abc"}).json() == {"challenge": "abc"}, "URL verification challenge")
    ok(slack(c, {"type": "url_verification", "challenge": "abc"}, bad=True).status_code == 401, "bad signature rejected")
    agent = c.post("/api/agents", json={"name": "Helper"}).json()
    other = c.post("/api/agents", json={"name": "Ops"}).json()
    ev = {"type": "app_mention", "user": "U1", "text": "<@UBOT> what is our wifi?", "channel": "C1", "ts": "1700000000.000100"}
    slack(c, {"type": "event_callback", "event_id": "Ev1", "event": ev})
    ok(posted and "No agent is connected" in posted[-1]["text"], "no agent configured: explains in thread")
    c.put("/api/settings/slack", json={"default_agent_id": agent["id"], "channel_agents": {"C2": other["id"]}})
    slack(c, {"type": "event_callback", "event_id": "Ev2", "event": ev})
    ok(posted[-1]["text"] == "[1] You said: what is our wifi?" and posted[-1]["thread_ts"] == "1700000000.000100" and posted[-1]["auth"] == "Bearer xoxb-1", "mention answered in thread (mention stripped)")
    n = len(posted)
    slack(c, {"type": "event_callback", "event_id": "Ev2", "event": ev})
    slack(c, {"type": "event_callback", "event_id": "Ev3", "event": ev}, retry=True)
    slack(c, {"type": "event_callback", "event_id": "Ev4", "event": {**ev, "bot_id": "B1"}})
    ok(len(posted) == n, "duplicates, retries and bot messages ignored")
    slack(c, {"type": "event_callback", "event_id": "Ev5", "event": {**ev, "text": "and the password?", "ts": "1700000001.0", "thread_ts": "1700000000.000100"}})
    ok(posted[-1]["text"].startswith("[2]"), "follow-up in the same thread keeps the conversation")
    slack(c, {"type": "event_callback", "event_id": "Ev6", "event": {"type": "message", "channel_type": "im", "user": "U1", "text": "hi in DM", "channel": "D9", "ts": "1.0"}})
    ok(posted[-1]["text"] == "[1] You said: hi in DM", "direct message answered")
    runs = c.get(f"/api/runs?agent_id={agent['id']}").json()
    ok(any(r["kind"] == "slack" for r in runs), "Slack runs traced")
    st = c.get("/api/settings/slack").json()
    ok(st["configured"] == {"bot_token": True, "signing_secret": True} and st["channel_agents"] == {"C2": other["id"]}, "settings report configuration")
