import asyncio
import json
import os
import re
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, ValidationError
from sqlmodel import Session, select

from ..config import BASE_DIR, DATA_DIR, UPLOAD_DIR
from ..db import engine, get_session
from ..models import Agent, Conversation, KnowledgeSource, Plugin, Skill, Tool, new_id
from ..services import knowledge
from ..services import plugin_folder as folder
from ..services import plugins as svc
from .common import get_or_404, remove_references
from .library import _discover_into

router = APIRouter(prefix="/api/plugins", tags=["plugins"])

EXAMPLES_DIR = BASE_DIR.parent / "examples" / "plugins"
MAX_MANIFEST_BYTES = 80 * 1024 * 1024
PLUGINS_DIR = DATA_DIR / "plugins"  # installed copies of folder plugins
STAGING_DIR = DATA_DIR / "plugin-staging"  # uploaded / downloaded / cloned plugins awaiting install


class GitSource(BaseModel):
    url: str
    ref: str = ""  # branch or tag; default branch if empty
    subdir: str = ""  # folder inside the repo that contains the plugin (if the repo holds several)


class SourceIn(BaseModel):
    """Exactly one source: a JSON manifest, a URL (.json or .zip), a bundled example, an uploaded zip,
    a git repository, or a folder path on the backend machine."""

    manifest: Optional[dict[str, Any]] = None
    url: Optional[str] = None
    example: Optional[str] = None
    upload: Optional[str] = None
    git: Optional[GitSource] = None
    path: Optional[str] = None


class InstallIn(SourceIn):
    replace: bool = False  # replace an installed plugin with the same name (update)


class PackIn(BaseModel):
    manifest: dict[str, Any]


class PluginPatch(BaseModel):
    enabled: bool


@dataclass
class Loaded:
    manifest: svc.PluginManifest
    source: str
    format: str = "json"  # json | folder | claude
    folder: Optional[Path] = None  # plugin root on disk, for folder plugins
    notes: list[str] = field(default_factory=list)
    temp: Optional[Path] = None  # staging dir to delete when done


def _cleanup_staging() -> None:
    cutoff = time.time() - 24 * 3600
    for d in STAGING_DIR.glob("*"):
        if d.is_dir() and d.stat().st_mtime < cutoff:
            shutil.rmtree(d, ignore_errors=True)


def _staged(upload_id: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{12}", upload_id or ""):
        raise HTTPException(400, "Invalid upload id")
    d = STAGING_DIR / upload_id
    if not d.is_dir():
        raise HTTPException(404, "Upload not found or expired — upload the file again")
    return d


def _parse_manifest(raw: Any) -> svc.PluginManifest:
    if not isinstance(raw, dict) or raw.get("format") != svc.FORMAT:
        raise HTTPException(400, f"Not an Agent Builder plugin (expected \"format\": \"{svc.FORMAT}\", or a plugin folder)")
    try:
        return svc.PluginManifest.model_validate(raw)
    except ValidationError as exc:
        raise HTTPException(400, _validation_msg(exc)) from exc


def _validation_msg(exc: ValidationError) -> str:
    first = exc.errors()[0]
    loc = ".".join(str(x) for x in first["loc"])
    return f"Invalid plugin: {first['msg']}" + (f" (at {loc})" if loc else "")


def _from_folder(base: Path, source: str, temp: Optional[Path] = None) -> Loaded:
    try:
        root = folder.find_root(base)
        manifest, notes, fmt = folder.load_folder(root)
    except folder.FolderError as exc:
        raise HTTPException(400, str(exc)) from exc
    except ValidationError as exc:
        raise HTTPException(400, _validation_msg(exc)) from exc
    return Loaded(manifest, source, fmt, root, notes, temp)


async def _load(body: SourceIn) -> Loaded:
    given = [k for k in ("manifest", "url", "example", "upload", "git", "path") if getattr(body, k) is not None]
    if len(given) != 1:
        raise HTTPException(400, "Provide exactly one of: manifest, url, example, upload, git, path")
    if body.manifest is not None:
        return Loaded(_parse_manifest(body.manifest), "file")
    if body.upload:
        return _from_folder(_staged(body.upload), "upload")
    if body.path:
        p = Path(body.path).expanduser()
        if not p.is_dir():
            raise HTTPException(400, f"Folder not found on the backend machine: {p}")
        return _from_folder(p, f"path:{p}")
    if body.example:
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", body.example) or body.example.startswith("."):
            raise HTTPException(404, f"Unknown example plugin '{body.example}'")
        d, f = EXAMPLES_DIR / body.example, EXAMPLES_DIR / f"{body.example}.json"
        if d.is_dir():
            return _from_folder(d, f"example:{body.example}")
        if f.is_file():
            return Loaded(_parse_manifest(json.loads(f.read_text())), f"example:{body.example}")
        raise HTTPException(404, f"Unknown example plugin '{body.example}'")
    if body.git:
        from ..services.security import check_url

        if body.git.url.strip().startswith("https://"):
            try:
                check_url(body.git.url.strip(), "git clone")
            except PermissionError as exc:
                raise HTTPException(403, str(exc)) from exc
        tmp = STAGING_DIR / new_id()
        try:
            await asyncio.to_thread(folder.git_clone, body.git.url.strip(), tmp / "repo", body.git.ref.strip())
            base = (tmp / "repo" / body.git.subdir.strip("/")).resolve() if body.git.subdir else tmp / "repo"
            if not base.is_relative_to((tmp / "repo").resolve()) or not base.is_dir():
                raise HTTPException(400, f"Folder '{body.git.subdir}' not found in the repository")
            return _from_folder(base, f"git:{body.git.url.strip()}" + (f"#{body.git.subdir}" if body.git.subdir else ""), temp=tmp)
        except folder.FolderError as exc:
            shutil.rmtree(tmp, ignore_errors=True)
            raise HTTPException(400, str(exc)) from exc
        except HTTPException:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
    # url: a .json plugin file or a .zip of a plugin folder
    url = body.url.strip()
    if not url.startswith(("http://", "https://")):
        raise HTTPException(400, "URL must start with http:// or https://")
    from ..services.security import check_url

    try:
        check_url(url, "plugin download")
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    try:
        async with httpx.AsyncClient(timeout=60, follow_redirects=True) as client:
            resp = await client.get(url)
            resp.raise_for_status()
    except httpx.HTTPError as exc:
        raise HTTPException(400, f"Could not download plugin: {exc}") from exc
    if len(resp.content) > MAX_MANIFEST_BYTES:
        raise HTTPException(400, "Plugin file is too large")
    if resp.content[:2] == b"PK":  # zip archive
        tmp = STAGING_DIR / new_id()
        tmp.mkdir(parents=True)
        try:
            folder.safe_extract_zip(resp.content, tmp)
        except folder.FolderError as exc:
            shutil.rmtree(tmp, ignore_errors=True)
            raise HTTPException(400, str(exc)) from exc
        try:
            return _from_folder(tmp, f"url:{url}", temp=tmp)
        except HTTPException:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
    try:
        raw = resp.json()
    except ValueError as exc:
        raise HTTPException(400, "URL did not return a plugin (.json file or .zip of a plugin folder)") from exc
    return Loaded(_parse_manifest(raw), f"url:{url}")


def _plugin_out(session: Session, p: Plugin, with_items: bool = False) -> dict:
    out = p.model_dump()
    out["requires_env"] = [{"name": n, "set": bool(os.getenv(n))} for n in p.requires_env]
    if with_items:
        items = svc.plugin_items(session, p.id)
        out["items"] = {k: [{"id": x.id, "name": x.name, **({"type": x.type} if hasattr(x, "type") else {})} for x in v] for k, v in items.items()}
    return out


async def _uninstall(session: Session, plugin: Plugin, checkpointer) -> None:
    items = svc.plugin_items(session, plugin.id)
    for agent in items["agents"]:
        for conv in session.exec(select(Conversation).where(Conversation.agent_id == agent.id)).all():
            await checkpointer.adelete_thread(conv.id)
            session.delete(conv)
        session.delete(agent)
    for skill in items["skills"]:
        remove_references(session, "skill_ids", skill.id)
        session.delete(skill)
    for tool in items["tools"]:
        remove_references(session, "tool_ids", tool.id)
        session.delete(tool)
    kb_ids = [kb.id for kb in items["knowledge_bases"]]
    for kb in items["knowledge_bases"]:
        for src in session.exec(select(KnowledgeSource).where(KnowledgeSource.kb_id == kb.id)).all():
            session.delete(src)
        remove_references(session, "kb_ids", kb.id)
        session.delete(kb)
    root_dir = plugin.root_dir
    session.delete(plugin)
    session.commit()
    if root_dir and Path(root_dir).resolve().is_relative_to(PLUGINS_DIR.resolve()):
        shutil.rmtree(root_dir, ignore_errors=True)
    # After commit: the FTS index is written through another connection, which would block on our write lock.
    for kb_id in kb_ids:
        knowledge.delete_kb_chunks(kb_id)
        shutil.rmtree(UPLOAD_DIR / kb_id, ignore_errors=True)


def _relink(session: Session, old_id: str, new_id: str) -> None:
    """Replace references to an old plugin version's items with the same-named items of the new version."""
    old, new = svc.plugin_items(session, old_id), svc.plugin_items(session, new_id)
    mapping: dict[str, str] = {}
    for kind in ("knowledge_bases", "tools", "skills"):
        by_name = {x.name: x.id for x in new[kind]}
        mapping.update({x.id: by_name[x.name] for x in old[kind] if x.name in by_name})
    for model in (Agent, Skill):
        for row in session.exec(select(model).where((model.plugin_id == None) | (model.plugin_id.notin_([old_id, new_id])))).all():  # noqa: E711
            changed = False
            for field in ("kb_ids", "tool_ids", "skill_ids"):
                ids = getattr(row, field, None)
                if ids and any(i in mapping for i in ids):
                    setattr(row, field, list(dict.fromkeys(mapping.get(i, i) for i in ids)))
                    changed = True
            if changed:
                session.add(row)
    session.commit()


async def _discover_background(tool_ids: list[str]) -> None:
    for tid in tool_ids:
        with Session(engine) as s:
            t = s.get(Tool, tid)
            if t:
                await _discover_into(t)
                s.add(t)
                s.commit()


# ---------------------------------------------------------------- routes


@router.get("")
def list_plugins(session: Session = Depends(get_session)):
    return [_plugin_out(session, p) for p in session.exec(select(Plugin).order_by(Plugin.installed_at.desc())).all()]


@router.get("/examples")
def list_examples():
    """Bundled examples: plugin folders (with .agent-plugin/ or .claude-plugin/) or .json files in examples/plugins/."""
    out = []
    if not EXAMPLES_DIR.exists():
        return out
    for path in sorted(EXAMPLES_DIR.iterdir()):
        try:
            if path.is_dir():
                m, _, fmt = folder.load_folder(folder.find_root(path, max_depth=0))
                out.append({"id": path.name, "name": m.name, "description": m.description, "version": m.version, "format": fmt})
            elif path.suffix == ".json":
                m = json.loads(path.read_text())
                out.append({"id": path.stem, "name": m.get("name", path.stem), "description": m.get("description", ""), "version": m.get("version", ""), "format": "json"})
        except (OSError, ValueError, folder.FolderError, ValidationError):
            continue
    return out


@router.post("/upload")
async def upload_plugin(file: UploadFile = File(...)):
    """Stage a .zip of a plugin folder. Returns an upload id to pass to /preview and /install."""
    _cleanup_staging()
    data = await file.read()
    if len(data) > MAX_MANIFEST_BYTES:
        raise HTTPException(400, "Plugin zip is too large")
    upload_id = new_id()
    dest = STAGING_DIR / upload_id
    dest.mkdir(parents=True)
    try:
        folder.safe_extract_zip(data, dest)
        folder.find_root(dest)
    except folder.FolderError as exc:
        shutil.rmtree(dest, ignore_errors=True)
        raise HTTPException(400, str(exc)) from exc
    return {"upload": upload_id}


@router.post("/preview")
async def preview_plugin(body: SourceIn, session: Session = Depends(get_session)):
    loaded = await _load(body)
    try:
        out = svc.preview(session, loaded.manifest)
    finally:
        if loaded.temp:
            shutil.rmtree(loaded.temp, ignore_errors=True)
    out["format"] = loaded.format
    out["notes"] = loaded.notes
    if loaded.folder is not None:
        out["files"] = sorted(p.relative_to(loaded.folder).as_posix() for p in loaded.folder.rglob("*") if p.is_file() and ".git" not in p.parts)[:300]
    return out


@router.post("/install")
async def install_plugin(body: InstallIn, request: Request, background: BackgroundTasks, session: Session = Depends(get_session)):
    loaded = await _load(body)
    root_dir: Optional[Path] = None
    try:
        manifest = loaded.manifest
        existing = session.exec(select(Plugin).where(Plugin.name == manifest.name)).first()
        if existing and not body.replace:
            raise HTTPException(409, f"Plugin '{manifest.name}' v{existing.version} is already installed. Install again with replace to update it.")
        if loaded.folder is not None:
            # keep a copy of the plugin's files: MCP servers may run scripts from it via ${PLUGIN_ROOT}
            root_dir = PLUGINS_DIR / f"{folder._slug(manifest.name)}-{new_id()}"
            PLUGINS_DIR.mkdir(parents=True, exist_ok=True)
            folder.copy_plugin_files(loaded.folder, root_dir)
            manifest = svc.PluginManifest.model_validate(folder.substitute_root(manifest.model_dump(), str(root_dir)))
        try:
            plugin, to_index, to_discover = svc.install(session, manifest, loaded.source, fmt=loaded.format, root_dir=str(root_dir or ""))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    except BaseException:
        if root_dir:
            shutil.rmtree(root_dir, ignore_errors=True)
        raise
    finally:
        if loaded.temp:
            shutil.rmtree(loaded.temp, ignore_errors=True)
        if body.upload:
            shutil.rmtree(STAGING_DIR / body.upload, ignore_errors=True)
    if existing:  # update: point user-made agents/skills at the new items, then remove the old version
        _relink(session, existing.id, plugin.id)
        await _uninstall(session, existing, request.app.state.checkpointer)
    for sid in to_index:
        background.add_task(knowledge.process_source, sid)
    if to_discover:
        background.add_task(_discover_background, to_discover)
    out = _plugin_out(session, plugin, with_items=True)
    out["notes"] = loaded.notes
    return out


@router.post("/pack")
def pack_plugin(body: PackIn):
    """Convert a JSON plugin (e.g. from /export) into a plugin folder, returned as a .zip."""
    manifest = _parse_manifest(body.manifest)
    files = folder.manifest_to_files(manifest.model_dump())
    slug = folder._slug(manifest.name)
    data = folder.zip_files(files, slug)
    return Response(data, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{slug}-{manifest.version}.zip"'})


@router.post("/export")
def export_plugin(body: svc.ExportIn, session: Session = Depends(get_session)):
    try:
        manifest, warnings = svc.export(session, body)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    slug = "".join(c if c.isalnum() else "-" for c in body.name.lower()).strip("-") or "plugin"
    return {"manifest": manifest, "warnings": warnings, "filename": f"{slug}-{body.version}.plugin.json"}


@router.get("/{plugin_id}")
def get_plugin(plugin_id: str, session: Session = Depends(get_session)):
    return _plugin_out(session, get_or_404(session, Plugin, plugin_id), with_items=True)


@router.patch("/{plugin_id}")
def set_enabled(plugin_id: str, body: PluginPatch, session: Session = Depends(get_session)):
    p = get_or_404(session, Plugin, plugin_id)
    p.enabled = body.enabled
    session.add(p)
    session.commit()
    return _plugin_out(session, p, with_items=True)


@router.delete("/{plugin_id}")
async def uninstall_plugin(plugin_id: str, request: Request, session: Session = Depends(get_session)):
    await _uninstall(session, get_or_404(session, Plugin, plugin_id), request.app.state.checkpointer)
    return {"ok": True}
