import os as _os, tempfile as _tf
TMP = _os.environ.get("AB_TEST_TMP") or _tf.mkdtemp(prefix="ab-tests-")
import os, sys, time, shutil, sqlite3
SP = os.path.dirname(os.path.abspath(__file__))
os.environ.update(DATA_DIR=TMP + "/data_p3"); shutil.rmtree(TMP + "/data_p3", ignore_errors=True)
sys.path.insert(0, os.getcwd())
from fastapi.testclient import TestClient
from app.main import app
ok = lambda c, m: print(("PASS " if c else "FAIL ") + m)
def wait_ready(c, kb):
    for _ in range(60):
        d = c.get(f"/api/knowledge-bases/{kb}").json()
        if d["sources"] and all(s["status"] != "processing" for s in d["sources"]): return d
        time.sleep(0.5)
    return d
with TestClient(app) as c:
    st = c.get("/api/knowledge-bases-status").json(); ok(st["enabled"], f"embeddings enabled ({st['model']})")
    kb = c.post("/api/knowledge-bases", json={"name": "HR"}).json()["id"]
    docs = {"Leave": "Every employee receives an annual leave entitlement of 24 days, accrued monthly.",
            "Travel": "Hotel bookings are capped at 150 USD per night in standard cities.",
            "Security": "Laptops must use full-disk encryption and a screen lock after five minutes."}
    for name, text in docs.items():
        c.post(f"/api/knowledge-bases/{kb}/sources/text", json={"name": name, "text": text})
    wait_ready(c, kb)
    q = "how much PTO vacation time do I get"
    kw = c.post(f"/api/knowledge-bases/{kb}/search", json={"query": q, "mode": "keyword"}).json()
    sem = c.post(f"/api/knowledge-bases/{kb}/search", json={"query": q, "mode": "semantic"}).json()
    hy = c.post(f"/api/knowledge-bases/{kb}/search", json={"query": q}).json()
    ok(not kw, f"keyword search finds nothing for '{q}' ({len(kw)} hits)")
    ok(sem and sem[0]["source"] == "Leave", f"semantic search top hit: {sem[0]['source'] if sem else None}")
    ok(hy and hy[0]["source"] == "Leave" and "semantic" in hy[0]["matched_by"], f"hybrid top hit: {hy[0]['source']} via {hy[0]['matched_by']}")
    hy2 = c.post(f"/api/knowledge-bases/{kb}/search", json={"query": "hotel cap per night"}).json()
    ok(hy2[0]["source"] == "Travel" and set(hy2[0]["matched_by"]) == {"keyword", "semantic"}, f"exact terms: both signals agree ({hy2[0]['matched_by']})")
    # backfill: drop vectors to simulate knowledge indexed before this feature
    db = sqlite3.connect(TMP + "/data_p3/app.db"); db.execute("DELETE FROM kb_vectors"); db.commit()
    from app.services import knowledge
    knowledge._invalidate()
    ok(not c.post(f"/api/knowledge-bases/{kb}/search", json={"query": q, "mode": "semantic"}).json(), "without vectors semantic finds nothing")
    n = knowledge.backfill_embeddings()
    ok(n == 3 and c.post(f"/api/knowledge-bases/{kb}/search", json={"query": q, "mode": "semantic"}).json()[0]["source"] == "Leave", f"backfill embedded {n} old chunks")
    # crawl
    kb2 = c.post("/api/knowledge-bases", json={"name": "Docs site"}).json()["id"]
    c.post(f"/api/knowledge-bases/{kb2}/sources/url", json={"url": "http://127.0.0.1:8955/docs/index.html", "crawl": True, "max_pages": 10})
    d = wait_ready(c, kb2)
    s = d["sources"][0]
    ok(s["status"] == "ready" and s["options"]["pages"] == 3, f"crawled {s['options'].get('pages')} pages under /docs/ (blog + external skipped)")
    hit = c.post(f"/api/knowledge-bases/{kb2}/search", json={"query": "when are invoices sent"}).json()[0]
    ok(hit["source"] == "Billing", f"crawled page found by search, labelled by page title: {hit['source']}")
    c.post(f"/api/knowledge-bases/{kb2}/sources/url", json={"url": "http://127.0.0.1:8955/docs/index.html", "crawl": True, "max_pages": 2})
    d = wait_ready(c, kb2); ok(d["sources"][0]["options"]["pages"] == 2, "max_pages respected")
    # scheduled refresh
    kb3 = c.post("/api/knowledge-bases", json={"name": "Fresh", "refresh_hours": 1}).json()
    ok(kb3["refresh_hours"] == 1, "refresh interval saved")
    c.post(f"/api/knowledge-bases/{kb3['id']}/sources/url", json={"url": "http://127.0.0.1:8955/docs/billing.html"})
    wait_ready(c, kb3["id"])
    ok(knowledge.refresh_due_sources() == 0, "fresh source not re-fetched")
    db.execute("UPDATE knowledgesource SET synced_at = '2020-01-01 00:00:00' WHERE kb_id = ?", (kb3["id"],)); db.commit()
    open(TMP + "/site/docs/billing.html", "w").write("<html><head><title>Billing</title></head><body><p>Invoices now arrive on the 5th of each month.</p></body></html>")
    ok(knowledge.refresh_due_sources() == 1, "stale source re-fetched by scheduler job")
    hit = c.post(f"/api/knowledge-bases/{kb3['id']}/search", json={"query": "invoices"}).json()[0]
    ok("5th" in hit["content"], "refreshed content is searchable")
