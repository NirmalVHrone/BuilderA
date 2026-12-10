"""Knowledge-base ingestion (extract -> chunk -> index) and retrieval (SQLite FTS5 / BM25)."""

import csv
import io
import json
import logging
import re
from pathlib import Path

import httpx
import numpy as np
from bs4 import BeautifulSoup
from sqlmodel import Session, select

from ..db import engine
from ..models import KnowledgeBase, KnowledgeSource, now
from . import embeddings

log = logging.getLogger(__name__)

CHUNK_SIZE = 1200
CHUNK_OVERLAP = 200
SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md", ".markdown", ".csv", ".json", ".html", ".htm", ".xml", ".yaml", ".yml", ".log", ".py", ".js", ".ts"}
USER_AGENT = "Mozilla/5.0 (compatible; AgentBuilder/0.1)"


# ---------------------------------------------------------------- extraction


def html_to_text(html: str) -> tuple[str, str]:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "footer", "header", "svg", "form"]):
        tag.decompose()
    title = (soup.title.string or "").strip() if soup.title and soup.title.string else ""
    text = soup.get_text("\n")
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return title, text.strip()


def extract_file_text(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        return "\n\n".join((page.extract_text() or "") for page in reader.pages)
    if ext == ".docx":
        import docx

        d = docx.Document(str(path))
        parts = [p.text for p in d.paragraphs]
        for table in d.tables:
            for row in table.rows:
                parts.append(" | ".join(c.text for c in row.cells))
        return "\n".join(parts)
    raw = path.read_text(encoding="utf-8", errors="ignore")
    if ext in {".html", ".htm"}:
        return html_to_text(raw)[1]
    if ext == ".json":
        try:
            return json.dumps(json.loads(raw), indent=2, ensure_ascii=False)
        except json.JSONDecodeError:
            return raw
    if ext == ".csv":
        rows = list(csv.reader(io.StringIO(raw)))
        if not rows:
            return ""
        header, body = rows[0], rows[1:]
        # one line per row with "col: value" pairs so each chunk stays self-describing
        return "\n".join("; ".join(f"{h}: {v}" for h, v in zip(header, r)) for r in body) or raw
    return raw


def fetch_url_text(url: str) -> tuple[str, str]:
    from .security import check_url

    check_url(url, "URL fetch")
    with httpx.Client(follow_redirects=True, timeout=30, headers={"User-Agent": USER_AGENT}) as client:
        resp = client.get(url)
        resp.raise_for_status()
        ctype = resp.headers.get("content-type", "")
        if "application/pdf" in ctype:
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(resp.content))
            return url, "\n\n".join((p.extract_text() or "") for p in reader.pages)
        if "html" in ctype or resp.text.lstrip().startswith("<"):
            title, text = html_to_text(resp.text)
            return title or url, text
        return url, resp.text


# ---------------------------------------------------------------- chunking


def chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    text = re.sub(r"[ \t]+", " ", text).strip()
    if not text:
        return []
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[str] = []
    current = ""
    for para in paragraphs:
        while len(para) > size:  # hard-split very long paragraphs
            if current:
                chunks.append(current)
                current = ""
            chunks.append(para[:size])
            para = para[size - overlap :]
        if len(current) + len(para) + 2 <= size:
            current = f"{current}\n\n{para}" if current else para
        else:
            if current:
                chunks.append(current)
            tail = current[-overlap:] if current else ""
            current = f"{tail}\n\n{para}" if tail else para
    if current:
        chunks.append(current)
    return chunks


# ---------------------------------------------------------------- crawling

MAX_CRAWL_PAGES = 200


def crawl(start_url: str, max_pages: int = 25, path_prefix: str = "") -> list[tuple[str, str, str]]:
    """Breadth-first crawl of pages on the same host (optionally under a path prefix). Returns [(url, title, text)]."""
    from urllib.parse import urldefrag, urljoin, urlparse

    start = urlparse(start_url)
    prefix = path_prefix or start.path.rsplit("/", 1)[0] + "/"
    max_pages = max(1, min(int(max_pages or 25), MAX_CRAWL_PAGES))
    queue, seen, pages = [start_url], {urldefrag(start_url)[0]}, []
    with httpx.Client(follow_redirects=True, timeout=20, headers={"User-Agent": USER_AGENT}) as client:
        from .security import check_url

        check_url(start_url, "crawl")
        while queue and len(pages) < max_pages:
            url = queue.pop(0)
            try:
                resp = client.get(url)
                if resp.status_code >= 400 or "html" not in resp.headers.get("content-type", ""):
                    continue
            except httpx.HTTPError:
                continue
            title, text = html_to_text(resp.text)
            if text.strip():
                pages.append((url, title or url, text))
            for a in BeautifulSoup(resp.text, "html.parser").find_all("a", href=True):
                link = urldefrag(urljoin(str(resp.url), a["href"]))[0]
                u = urlparse(link)
                if u.scheme in ("http", "https") and u.netloc == start.netloc and u.path.startswith(prefix) and link not in seen:
                    if re.search(r"\.(pdf|png|jpe?g|gif|svg|zip|css|js|ico|mp4|webp)$", u.path, re.I):
                        continue
                    seen.add(link)
                    queue.append(link)
    return pages


# ---------------------------------------------------------------- indexing

_vector_cache: dict[str, tuple[np.ndarray, np.ndarray]] = {}  # kb_id -> (chunk rowids, matrix)


def _invalidate(kb_id: str | None = None) -> None:
    if kb_id is None:
        _vector_cache.clear()
    else:
        _vector_cache.pop(kb_id, None)


def index_chunks(kb_id: str, source_id: str, source_name: str, chunks: list[str] | list[tuple[str, str]]) -> None:
    """Index chunks for one source (replacing old ones). Items are text, or (text, page_name) for crawled sites."""
    items = [(c, source_name) if isinstance(c, str) else c for c in chunks]
    rowids = []
    with engine.begin() as conn:
        conn.exec_driver_sql("DELETE FROM kb_vectors WHERE source_id = ?", (source_id,))
        conn.exec_driver_sql("DELETE FROM kb_chunks WHERE source_id = ?", (source_id,))
        for text, name in items:
            cur = conn.exec_driver_sql("INSERT INTO kb_chunks (content, kb_id, source_id, source_name) VALUES (?, ?, ?, ?)", (text, kb_id, source_id, name))
            rowids.append(cur.lastrowid)
    _embed_rows(kb_id, source_id, rowids, [t for t, _ in items])
    _invalidate(kb_id)


def _embed_rows(kb_id: str, source_id: str, rowids: list[int], texts: list[str]) -> None:
    vecs = embeddings.encode(texts) if texts else None
    if vecs is None:
        return
    with engine.begin() as conn:
        conn.exec_driver_sql(
            "INSERT OR REPLACE INTO kb_vectors (chunk_rowid, kb_id, source_id, vec) VALUES (?, ?, ?, ?)",
            [(r, kb_id, source_id, v.tobytes()) for r, v in zip(rowids, vecs)],
        )


def backfill_embeddings() -> int:
    """Embed chunks indexed before semantic search existed (or while it was unavailable). Returns chunks embedded."""
    if not embeddings.available():
        return 0
    with engine.connect() as conn:
        rows = conn.exec_driver_sql(
            "SELECT c.rowid, c.kb_id, c.source_id, c.content FROM kb_chunks c "
            "WHERE c.rowid NOT IN (SELECT chunk_rowid FROM kb_vectors)"
        ).fetchall()
    for i in range(0, len(rows), 256):
        batch = rows[i:i + 256]
        vecs = embeddings.encode([r[3] for r in batch])
        with engine.begin() as conn:
            conn.exec_driver_sql("INSERT OR REPLACE INTO kb_vectors (chunk_rowid, kb_id, source_id, vec) VALUES (?, ?, ?, ?)",
                                 [(r[0], r[1], r[2], v.tobytes()) for r, v in zip(batch, vecs)])
    _invalidate()
    if rows:
        log.info("Embedded %d existing knowledge chunks", len(rows))
    return len(rows)


def delete_source_chunks(source_id: str) -> None:
    with engine.begin() as conn:
        kb = conn.exec_driver_sql("SELECT kb_id FROM kb_chunks WHERE source_id = ? LIMIT 1", (source_id,)).fetchone()
        conn.exec_driver_sql("DELETE FROM kb_vectors WHERE source_id = ?", (source_id,))
        conn.exec_driver_sql("DELETE FROM kb_chunks WHERE source_id = ?", (source_id,))
    _invalidate(kb[0] if kb else None)


def delete_kb_chunks(kb_id: str) -> None:
    with engine.begin() as conn:
        conn.exec_driver_sql("DELETE FROM kb_vectors WHERE kb_id = ?", (kb_id,))
        conn.exec_driver_sql("DELETE FROM kb_chunks WHERE kb_id = ?", (kb_id,))
    _invalidate(kb_id)


def process_source(source_id: str) -> None:
    """Background job: extract text for a source, chunk it and index it."""
    with Session(engine) as session:
        src = session.get(KnowledgeSource, source_id)
        if not src:
            return
        try:
            opts = dict(src.options or {})  # copy: JSON columns only save when a new object is assigned
            if src.type in ("notion", "confluence"):
                from . import connectors

                pages = connectors.fetch_notion(src.uri, opts.get("include_children", True)) if src.type == "notion" else connectors.fetch_confluence(src.uri)
                items = [(chunk, title[:200] or src.name) for title, text in pages for chunk in chunk_text(text)]
                if not items:
                    raise ValueError("No text found in those pages.")
                if src.name in (src.uri, "") and pages:
                    src.name = pages[0][0][:200] or src.uri
                index_chunks(src.kb_id, src.id, src.name, items)
                src.chunk_count = len(items)
                opts["pages"] = len(pages)
                src.options = dict(opts)
            elif src.type == "url" and opts.get("crawl"):
                pages = crawl(src.uri, opts.get("max_pages", 25), opts.get("path_prefix", ""))
                if not pages:
                    raise ValueError("No pages could be fetched from this site.")
                items = [(chunk, title[:200]) for url, title, text in pages for chunk in chunk_text(text)]
                index_chunks(src.kb_id, src.id, src.name, items)
                src.chunk_count = len(items)
                opts["pages"] = len(pages)
                src.options = dict(opts)
            else:
                if src.type == "file":
                    text = extract_file_text(Path(src.uri))
                elif src.type == "url":
                    title, text = fetch_url_text(src.uri)
                    if src.name == src.uri and title:
                        src.name = title[:200]
                else:  # text
                    text = Path(src.uri).read_text(encoding="utf-8")
                chunks = chunk_text(text)
                if not chunks:
                    raise ValueError("No text could be extracted from this source.")
                index_chunks(src.kb_id, src.id, src.name, chunks)
                src.chunk_count = len(chunks)
            src.status = "ready"
            src.error = ""
            src.synced_at = now()
        except Exception as exc:  # noqa: BLE001
            log.exception("Ingestion failed for %s", source_id)
            src.status = "error"
            src.error = str(exc)[:500]
        session.add(src)
        session.commit()


def refresh_due_sources() -> int:
    """Re-fetch URL sources of knowledge bases with a refresh interval whose last sync is older than it."""
    from datetime import timedelta

    due = []
    with Session(engine) as session:
        for kb in session.exec(select(KnowledgeBase).where(KnowledgeBase.refresh_hours > 0)).all():
            cutoff = now() - timedelta(hours=kb.refresh_hours)
            for src in session.exec(select(KnowledgeSource).where(KnowledgeSource.kb_id == kb.id, KnowledgeSource.type.in_(["url", "notion", "confluence"]))).all():
                synced = src.synced_at.replace(tzinfo=cutoff.tzinfo) if src.synced_at and src.synced_at.tzinfo is None else src.synced_at
                if src.status != "processing" and (synced is None or synced < cutoff):
                    src.status = "processing"
                    session.add(src)
                    due.append(src.id)
        session.commit()
    for sid in due:
        process_source(sid)
    return len(due)


# ---------------------------------------------------------------- retrieval

_TOKEN_RE = re.compile(r"[\w]+", re.UNICODE)
_STOPWORDS = {"the", "a", "an", "and", "or", "of", "to", "in", "is", "are", "what", "how", "for", "on", "with", "does", "do", "i", "me", "my", "it"}
RRF_K = 60


def _keyword_hits(kb_ids: list[str], query: str, limit: int) -> list[int]:
    tokens = [t for t in _TOKEN_RE.findall(query.lower()) if t not in _STOPWORDS] or _TOKEN_RE.findall(query.lower())
    if not tokens:
        return []
    match = " OR ".join(f'"{t}"' for t in tokens[:32])
    placeholders = ",".join("?" for _ in kb_ids)
    sql = f"SELECT rowid FROM kb_chunks WHERE kb_chunks MATCH ? AND kb_id IN ({placeholders}) ORDER BY bm25(kb_chunks) LIMIT ?"
    with engine.connect() as conn:
        return [r[0] for r in conn.exec_driver_sql(sql, (match, *kb_ids, limit)).fetchall()]


def _vectors(kb_id: str) -> tuple[np.ndarray, np.ndarray]:
    if kb_id not in _vector_cache:
        with engine.connect() as conn:
            rows = conn.exec_driver_sql("SELECT chunk_rowid, vec FROM kb_vectors WHERE kb_id = ?", (kb_id,)).fetchall()
        ids = np.array([r[0] for r in rows], dtype=np.int64)
        mat = np.vstack([np.frombuffer(r[1], dtype=np.float32) for r in rows]) if rows else np.zeros((0, 1), dtype=np.float32)
        _vector_cache[kb_id] = (ids, mat)
    return _vector_cache[kb_id]


def _semantic_hits(kb_ids: list[str], query: str, limit: int) -> list[tuple[int, float]]:
    q = embeddings.encode([query])
    if q is None:
        return []
    scored: list[tuple[int, float]] = []
    for kb_id in kb_ids:
        ids, mat = _vectors(kb_id)
        if len(ids) and mat.shape[1] == q.shape[1]:
            sims = mat @ q[0]
            top = np.argsort(-sims)[:limit]
            scored.extend((int(ids[i]), float(sims[i])) for i in top)
    return sorted(scored, key=lambda x: -x[1])[:limit]


def search(kb_ids: list[str], query: str, k: int = 5, mode: str = "hybrid") -> list[dict]:
    """Hybrid retrieval: keyword (BM25) and semantic (embedding) results merged with reciprocal-rank fusion.
    `mode` = hybrid | keyword | semantic. Falls back to keyword when embeddings are unavailable."""
    if not kb_ids or not query.strip():
        return []
    pool = max(k * 4, 20)
    kw = _keyword_hits(kb_ids, query, pool) if mode in ("hybrid", "keyword") else []
    sem = _semantic_hits(kb_ids, query, pool) if mode in ("hybrid", "semantic") else []
    scores: dict[int, float] = {}
    how: dict[int, set] = {}
    for rank, rid in enumerate(kw):
        scores[rid] = scores.get(rid, 0) + 1 / (RRF_K + rank + 1)
        how.setdefault(rid, set()).add("keyword")
    for rank, (rid, sim) in enumerate(sem):
        if sim < 0.05:  # ignore unrelated chunks
            continue
        scores[rid] = scores.get(rid, 0) + 1 / (RRF_K + rank + 1)
        how.setdefault(rid, set()).add("semantic")
    top = sorted(scores, key=lambda r: -scores[r])[:k]
    if not top:
        return []
    placeholders = ",".join("?" for _ in top)
    with engine.connect() as conn:
        rows = {r[0]: r for r in conn.exec_driver_sql(f"SELECT rowid, content, kb_id, source_id, source_name FROM kb_chunks WHERE rowid IN ({placeholders})", tuple(top)).fetchall()}
    return [{"content": rows[r][1], "kb_id": rows[r][2], "source_id": rows[r][3], "source": rows[r][4],
             "score": round(scores[r] * 1000, 2), "matched_by": sorted(how[r])} for r in top if r in rows]
