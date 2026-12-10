from typing import Literal
import shutil
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel
from sqlmodel import Session, func, select

from ..config import UPLOAD_DIR
from ..db import get_session
from ..models import KnowledgeBase, KnowledgeBaseIn, KnowledgeSource, TextSourceIn, UrlSourceIn, new_id
from ..services import knowledge
from .common import get_or_404, remove_references

router = APIRouter(prefix="/api/knowledge-bases", tags=["knowledge"])

MAX_UPLOAD_BYTES = 50 * 1024 * 1024


def _kb_out(session: Session, kb: KnowledgeBase, with_sources: bool = False) -> dict:
    sources = session.exec(select(KnowledgeSource).where(KnowledgeSource.kb_id == kb.id).order_by(KnowledgeSource.created_at.desc())).all()
    out = kb.model_dump()
    out["source_count"] = len(sources)
    out["chunk_count"] = sum(s.chunk_count for s in sources)
    out["processing"] = any(s.status == "processing" for s in sources)
    if with_sources:
        out["sources"] = [s.model_dump() for s in sources]
    return out


@router.get("")
def list_kbs(session: Session = Depends(get_session)):
    kbs = session.exec(select(KnowledgeBase).order_by(KnowledgeBase.created_at.desc())).all()
    return [_kb_out(session, kb) for kb in kbs]


@router.post("")
def create_kb(body: KnowledgeBaseIn, session: Session = Depends(get_session)):
    kb = KnowledgeBase(name=body.name.strip(), description=body.description.strip(), refresh_hours=max(0, body.refresh_hours))
    session.add(kb)
    session.commit()
    session.refresh(kb)
    return _kb_out(session, kb, True)


@router.get("/{kb_id}")
def get_kb(kb_id: str, session: Session = Depends(get_session)):
    return _kb_out(session, get_or_404(session, KnowledgeBase, kb_id), True)


@router.put("/{kb_id}")
def update_kb(kb_id: str, body: KnowledgeBaseIn, session: Session = Depends(get_session)):
    kb = get_or_404(session, KnowledgeBase, kb_id)
    kb.name, kb.description, kb.refresh_hours = body.name.strip(), body.description.strip(), max(0, body.refresh_hours)
    session.add(kb)
    session.commit()
    return _kb_out(session, kb, True)


@router.delete("/{kb_id}")
def delete_kb(kb_id: str, session: Session = Depends(get_session)):
    kb = get_or_404(session, KnowledgeBase, kb_id)
    for src in session.exec(select(KnowledgeSource).where(KnowledgeSource.kb_id == kb_id)).all():
        session.delete(src)
    knowledge.delete_kb_chunks(kb_id)
    shutil.rmtree(UPLOAD_DIR / kb_id, ignore_errors=True)
    remove_references(session, "kb_ids", kb_id)
    session.delete(kb)
    session.commit()
    return {"ok": True}


# ---------------------------------------------------------------- sources


@router.post("/{kb_id}/sources/files")
async def add_files(kb_id: str, background: BackgroundTasks, files: list[UploadFile] = File(...), session: Session = Depends(get_session)):
    get_or_404(session, KnowledgeBase, kb_id)
    created = []
    for upload in files:
        filename = Path(upload.filename or "upload.txt").name
        ext = Path(filename).suffix.lower()
        if ext not in knowledge.SUPPORTED_EXTENSIONS:
            raise HTTPException(400, f"Unsupported file type '{ext}'. Supported: {', '.join(sorted(knowledge.SUPPORTED_EXTENSIONS))}")
        data = await upload.read()
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(400, f"{filename} exceeds the 50 MB limit")
        dest_dir = UPLOAD_DIR / kb_id
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / f"{new_id()}_{filename}"
        dest.write_bytes(data)
        src = KnowledgeSource(kb_id=kb_id, type="file", name=filename, uri=str(dest))
        session.add(src)
        session.commit()
        session.refresh(src)
        background.add_task(knowledge.process_source, src.id)
        created.append(src.model_dump())
    return created


@router.post("/{kb_id}/sources/url")
def add_url(kb_id: str, body: UrlSourceIn, background: BackgroundTasks, session: Session = Depends(get_session)):
    get_or_404(session, KnowledgeBase, kb_id)
    url = body.url.strip()
    if not url.startswith(("http://", "https://")):
        raise HTTPException(400, "URL must start with http:// or https://")
    options = {"crawl": True, "max_pages": max(1, min(body.max_pages, knowledge.MAX_CRAWL_PAGES)), "path_prefix": body.path_prefix.strip()} if body.crawl else {}
    src = KnowledgeSource(kb_id=kb_id, type="url", name=(body.name or url).strip(), uri=url, options=options)
    session.add(src)
    session.commit()
    session.refresh(src)
    background.add_task(knowledge.process_source, src.id)
    return src.model_dump()


class ConnectorSourceIn(BaseModel):
    type: Literal["notion", "confluence"]
    ref: str  # Notion page link/id; Confluence page link/id or SPACE:KEY
    name: str = ""
    include_children: bool = True  # Notion: also import sub-pages


@router.post("/{kb_id}/sources/connector")
def add_connector_source(kb_id: str, body: ConnectorSourceIn, background: BackgroundTasks, session: Session = Depends(get_session)):
    get_or_404(session, KnowledgeBase, kb_id)
    ref = body.ref.strip()
    if not ref:
        raise HTTPException(400, "Paste a page link")
    src = KnowledgeSource(kb_id=kb_id, type=body.type, name=(body.name or ref).strip(), uri=ref,
                          options={"include_children": body.include_children} if body.type == "notion" else {})
    session.add(src)
    session.commit()
    session.refresh(src)
    background.add_task(knowledge.process_source, src.id)
    return src.model_dump()


@router.post("/{kb_id}/sources/text")
def add_text(kb_id: str, body: TextSourceIn, background: BackgroundTasks, session: Session = Depends(get_session)):
    get_or_404(session, KnowledgeBase, kb_id)
    dest_dir = UPLOAD_DIR / kb_id
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{new_id()}_note.txt"
    dest.write_text(body.text, encoding="utf-8")
    src = KnowledgeSource(kb_id=kb_id, type="text", name=body.name.strip() or "Note", uri=str(dest))
    session.add(src)
    session.commit()
    session.refresh(src)
    background.add_task(knowledge.process_source, src.id)
    return src.model_dump()


@router.post("/{kb_id}/sources/{source_id}/reindex")
def reindex_source(kb_id: str, source_id: str, background: BackgroundTasks, session: Session = Depends(get_session)):
    src = get_or_404(session, KnowledgeSource, source_id)
    src.status, src.error = "processing", ""
    session.add(src)
    session.commit()
    background.add_task(knowledge.process_source, src.id)
    return src.model_dump()


@router.delete("/{kb_id}/sources/{source_id}")
def delete_source(kb_id: str, source_id: str, session: Session = Depends(get_session)):
    src = get_or_404(session, KnowledgeSource, source_id)
    knowledge.delete_source_chunks(source_id)
    if src.type in ("file", "text") and src.uri:
        Path(src.uri).unlink(missing_ok=True)
    session.delete(src)
    session.commit()
    return {"ok": True}


class SearchIn(BaseModel):
    query: str
    top_k: int = 5
    mode: str = "hybrid"  # hybrid | keyword | semantic


@router.post("/{kb_id}/search")
def search_kb(kb_id: str, body: SearchIn, session: Session = Depends(get_session)):
    get_or_404(session, KnowledgeBase, kb_id)
    return knowledge.search([kb_id], body.query, body.top_k, body.mode)


@router.get("-status")
def search_status():
    """Is semantic search available (embedding model loaded)?"""
    from ..services import embeddings

    return embeddings.status()
