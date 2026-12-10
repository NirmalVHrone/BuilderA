"""Plugins: versioned bundles of knowledge bases, tools, skills and agents that install in one step.

A plugin file is a single JSON document (see `PluginManifest`). Items reference each other with plugin-local
`ref` strings; built-in tools are referenced as `builtin:<key>`. Secrets are never stored in a plugin: tool configs
reference them as `${ENV_VAR}` and the plugin lists them in `requires_env`.
"""

import base64
import binascii
import os
import re
import shutil
from pathlib import Path
from typing import Literal, Optional
from urllib.parse import urlparse

from pydantic import BaseModel, Field, ValidationError, model_validator
from sqlmodel import Session, select

from ..agents.builtin_tools import BUILTIN_TOOLS
from ..config import UPLOAD_DIR
from ..models import (
    Agent, HttpToolConfig, KnowledgeBase, KnowledgeSource, McpConfig, Plugin, Skill, Tool, new_id,
)
from . import knowledge

FORMAT = "agent-builder-plugin"
FORMAT_VERSION = 1
MAX_FILE_BYTES = 50 * 1024 * 1024
_ENV_REF = re.compile(r"\$\{([A-Z0-9_]+)\}")
_SECRETISH = re.compile(r"(key|token|secret|password|passwd|auth|bearer|credential)", re.I)

# ---------------------------------------------------------------- manifest schema


class PSource(BaseModel):
    type: Literal["url", "text", "file"]
    name: str
    url: str = ""
    text: str = ""
    filename: str = ""
    content_base64: str = ""


class PKnowledgeBase(BaseModel):
    ref: str
    name: str
    description: str = ""
    sources: list[PSource] = []


class PTool(BaseModel):
    ref: str
    name: str
    description: str = ""
    type: Literal["http", "mcp"]
    config: dict


class PSkill(BaseModel):
    ref: str
    name: str
    description: str = ""
    type: Literal["instructions", "subagent"]
    instructions: str = ""
    provider: str = ""
    model: str = ""
    tool_refs: list[str] = []
    kb_refs: list[str] = []


class PAgent(BaseModel):
    ref: str
    name: str
    description: str = ""
    system_prompt: str = ""
    provider: Literal["anthropic", "openai"] = "anthropic"
    model: str = ""
    kb_refs: list[str] = []
    skill_refs: list[str] = []
    tool_refs: list[str] = []
    guardrails: dict = {}
    memory: bool = False
    response_schema: dict = {}


class PluginManifest(BaseModel):
    format: Literal["agent-builder-plugin"] = FORMAT
    format_version: int = FORMAT_VERSION
    name: str = Field(..., min_length=1, max_length=100)
    version: str = "0.1.0"
    description: str = ""
    author: str = ""
    homepage: str = ""
    requires_env: list[str] = []
    knowledge_bases: list[PKnowledgeBase] = []
    tools: list[PTool] = []
    skills: list[PSkill] = []
    agents: list[PAgent] = []

    @model_validator(mode="after")
    def _check(self):
        if self.format_version > FORMAT_VERSION:
            raise ValueError(f"Plugin format v{self.format_version} is newer than supported (v{FORMAT_VERSION}). Update Agent Builder.")
        kb_refs = {k.ref for k in self.knowledge_bases}
        tool_refs = {t.ref for t in self.tools} | {f"builtin:{k}" for k in BUILTIN_TOOLS}
        skill_refs = {s.ref for s in self.skills}
        for label, refs in (("knowledge base", [k.ref for k in self.knowledge_bases]), ("tool", [t.ref for t in self.tools]), ("skill", [s.ref for s in self.skills]), ("agent", [a.ref for a in self.agents])):
            dupes = {r for r in refs if refs.count(r) > 1}
            if dupes:
                raise ValueError(f"Duplicate {label} ref(s): {', '.join(sorted(dupes))}")
        for t in self.tools:  # validate tool configs early, with a readable error
            try:
                (HttpToolConfig if t.type == "http" else McpConfig).model_validate(t.config)
            except ValidationError as exc:
                raise ValueError(f"Tool '{t.name}' has an invalid config: {exc.errors()[0]['msg']}") from exc
        for owner, kbs, tools, skills in [*((f"skill '{s.name}'", s.kb_refs, s.tool_refs, []) for s in self.skills), *((f"agent '{a.name}'", a.kb_refs, a.tool_refs, a.skill_refs) for a in self.agents)]:
            for r in kbs:
                if r not in kb_refs:
                    raise ValueError(f"{owner} references unknown knowledge base '{r}'")
            for r in tools:
                if r not in tool_refs:
                    raise ValueError(f"{owner} references unknown tool '{r}'")
            for r in skills:
                if r not in skill_refs:
                    raise ValueError(f"{owner} references unknown skill '{r}'")
        return self


# ---------------------------------------------------------------- helpers


def env_refs_in(obj) -> set[str]:
    """All ${VAR} names referenced anywhere inside a (nested) config."""
    if isinstance(obj, str):
        return set(_ENV_REF.findall(obj))
    if isinstance(obj, dict):
        return set().union(*(env_refs_in(v) for v in obj.values())) if obj else set()
    if isinstance(obj, list):
        return set().union(*(env_refs_in(v) for v in obj)) if obj else set()
    return set()


def required_env(m: PluginManifest) -> list[str]:
    return sorted(set(m.requires_env) | env_refs_in([t.config for t in m.tools]))


def disabled_plugin_ids(session: Session) -> set[str]:
    return set(session.exec(select(Plugin.id).where(Plugin.enabled == False)).all())  # noqa: E712


def _host(url: str) -> str:
    return urlparse(url).netloc or url


# ---------------------------------------------------------------- preview


def preview(session: Session, m: PluginManifest) -> dict:
    existing = session.exec(select(Plugin).where(Plugin.name == m.name)).first()
    warnings: list[str] = []
    tools = []
    for t in m.tools:
        if t.type == "mcp":
            cfg = McpConfig.model_validate(t.config)
            if cfg.transport == "stdio":
                detail = f"runs local command: {cfg.command} {' '.join(cfg.args)}".strip()
                warnings.append(f"MCP server '{t.name}' will run a command on this machine: `{cfg.command} {' '.join(cfg.args)}`")
            else:
                detail = f"connects to {_host(cfg.url)}"
        else:
            cfg = HttpToolConfig.model_validate(t.config)
            detail = f"{cfg.method} {_host(cfg.url)}"
        tools.append({"name": t.name, "type": t.type, "detail": detail})
    kbs = []
    for k in m.knowledge_bases:
        size = sum(len(s.content_base64) * 3 // 4 for s in k.sources if s.type == "file")
        kbs.append({"name": k.name, "sources": len(k.sources), "urls": sum(s.type == "url" for s in k.sources), "bytes": size})
    env = [{"name": n, "set": bool(os.getenv(n))} for n in required_env(m)]
    if any(not e["set"] for e in env):
        warnings.append("Some required environment variables are not set in backend/.env — related tools will fail until you add them and restart.")
    return {
        "name": m.name, "version": m.version, "description": m.description, "author": m.author, "homepage": m.homepage,
        "already_installed": {"id": existing.id, "version": existing.version} if existing else None,
        "knowledge_bases": kbs,
        "tools": tools,
        "builtin_tools": sorted({r.split(":", 1)[1] for x in [*m.skills, *m.agents] for r in x.tool_refs if r.startswith("builtin:")}),
        "skills": [{"name": s.name, "type": s.type} for s in m.skills],
        "agents": [{"name": a.name, "provider": a.provider, "model": a.model} for a in m.agents],
        "requires_env": env,
        "warnings": warnings,
    }


# ---------------------------------------------------------------- install / uninstall


def install(session: Session, m: PluginManifest, source: str, fmt: str = "json", root_dir: str = "") -> tuple[Plugin, list[str], list[str]]:
    """Create every item of the plugin. Returns (plugin, source ids to index, MCP tool ids to discover).
    The caller commits nothing itself; this function commits once at the end."""
    plugin = Plugin(name=m.name, version=m.version, description=m.description, author=m.author,
                    requires_env=required_env(m), source=source, format=fmt, root_dir=root_dir,
                    contents={"knowledge_bases": len(m.knowledge_bases), "tools": len(m.tools), "skills": len(m.skills), "agents": len(m.agents)})
    session.add(plugin)
    session.flush()

    kb_ids: dict[str, str] = {}
    to_index: list[str] = []
    written: list[Path] = []
    try:
        for k in m.knowledge_bases:
            kb = KnowledgeBase(name=k.name, description=k.description, plugin_id=plugin.id)
            session.add(kb)
            session.flush()
            kb_ids[k.ref] = kb.id
            dest_dir = UPLOAD_DIR / kb.id
            for s in k.sources:
                if s.type == "url":
                    src = KnowledgeSource(kb_id=kb.id, type="url", name=s.name or s.url, uri=s.url)
                elif s.type == "text":
                    dest_dir.mkdir(parents=True, exist_ok=True)
                    path = dest_dir / f"{new_id()}_note.txt"
                    path.write_text(s.text, encoding="utf-8")
                    written.append(path)
                    src = KnowledgeSource(kb_id=kb.id, type="text", name=s.name, uri=str(path))
                else:
                    filename = Path(s.filename or s.name).name
                    if Path(filename).suffix.lower() not in knowledge.SUPPORTED_EXTENSIONS:
                        raise ValueError(f"Unsupported file type in knowledge base '{k.name}': {filename}")
                    try:
                        data = base64.b64decode(s.content_base64, validate=True)
                    except binascii.Error as exc:
                        raise ValueError(f"File '{filename}' is not valid base64") from exc
                    if len(data) > MAX_FILE_BYTES:
                        raise ValueError(f"File '{filename}' exceeds 50 MB")
                    dest_dir.mkdir(parents=True, exist_ok=True)
                    path = dest_dir / f"{new_id()}_{filename}"
                    path.write_bytes(data)
                    written.append(path)
                    src = KnowledgeSource(kb_id=kb.id, type="file", name=s.name or filename, uri=str(path))
                session.add(src)
                session.flush()
                to_index.append(src.id)

        tool_ids: dict[str, str] = {f"builtin:{key}": f"builtin_{key}" for key in BUILTIN_TOOLS}
        to_discover: list[str] = []
        for t in m.tools:
            if t.type == "http":
                config = HttpToolConfig.model_validate(t.config).model_dump()
            else:
                config = McpConfig.model_validate(t.config).model_dump()
                config["discovered"] = t.config.get("discovered", [])
                config["error"] = ""
            row = Tool(name=t.name, description=t.description, type=t.type, config=config, plugin_id=plugin.id)
            session.add(row)
            session.flush()
            tool_ids[t.ref] = row.id
            if t.type == "mcp":
                to_discover.append(row.id)

        skill_ids: dict[str, str] = {}
        for s in m.skills:
            row = Skill(name=s.name, description=s.description, type=s.type, instructions=s.instructions,
                        provider=s.provider, model=s.model, plugin_id=plugin.id,
                        tool_ids=[tool_ids[r] for r in s.tool_refs], kb_ids=[kb_ids[r] for r in s.kb_refs])
            session.add(row)
            session.flush()
            skill_ids[s.ref] = row.id

        for a in m.agents:
            agent_row = Agent(name=a.name, description=a.description, system_prompt=a.system_prompt,
                              provider=a.provider, model=a.model, plugin_id=plugin.id,
                              kb_ids=[kb_ids[r] for r in a.kb_refs], skill_ids=[skill_ids[r] for r in a.skill_refs],
                              tool_ids=[tool_ids[r] for r in a.tool_refs],
                              guardrails=a.guardrails, memory=a.memory, response_schema=a.response_schema)
            session.add(agent_row)
            session.flush()
            from . import versions

            versions.record(session, agent_row, f"Installed from plugin {m.name} v{m.version}")
        session.commit()
    except Exception:
        session.rollback()
        for path in written:
            path.unlink(missing_ok=True)
        for kb_id in kb_ids.values():
            shutil.rmtree(UPLOAD_DIR / kb_id, ignore_errors=True)
        raise
    session.refresh(plugin)
    return plugin, to_index, to_discover


def plugin_items(session: Session, plugin_id: str) -> dict[str, list]:
    return {
        "knowledge_bases": session.exec(select(KnowledgeBase).where(KnowledgeBase.plugin_id == plugin_id)).all(),
        "tools": session.exec(select(Tool).where(Tool.plugin_id == plugin_id)).all(),
        "skills": session.exec(select(Skill).where(Skill.plugin_id == plugin_id)).all(),
        "agents": session.exec(select(Agent).where(Agent.plugin_id == plugin_id)).all(),
    }


# ---------------------------------------------------------------- export


class ExportIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    version: str = "0.1.0"
    description: str = ""
    author: str = ""
    homepage: str = ""
    agent_ids: list[str] = []
    kb_ids: list[str] = []
    skill_ids: list[str] = []
    tool_ids: list[str] = []


def _ref(name: str, used: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "item"
    ref, i = base, 2
    while ref in used:
        ref, i = f"{base}-{i}", i + 1
    used.add(ref)
    return ref


def export(session: Session, req: ExportIn) -> tuple[dict, list[str]]:
    """Build a manifest from the selected items plus everything they depend on. Returns (manifest, warnings)."""
    agents = [a for i in req.agent_ids if (a := session.get(Agent, i))]
    skill_ids = list(dict.fromkeys([*req.skill_ids, *(s for a in agents for s in a.skill_ids)]))
    skills = [s for i in skill_ids if (s := session.get(Skill, i))]
    tool_ids = list(dict.fromkeys([*req.tool_ids, *(t for a in agents for t in a.tool_ids), *(t for s in skills for t in s.tool_ids)]))
    kb_ids = list(dict.fromkeys([*req.kb_ids, *(k for a in agents for k in a.kb_ids), *(k for s in skills for k in s.kb_ids)]))
    tools = [t for i in tool_ids if (t := session.get(Tool, i))]
    kbs = [k for i in kb_ids if (k := session.get(KnowledgeBase, i))]

    warnings: list[str] = []
    used: set[str] = set()
    kb_ref = {k.id: _ref(k.name, used) for k in kbs}
    tool_ref = {t.id: (f"builtin:{t.builtin_key}" if t.type == "builtin" else _ref(t.name, used)) for t in tools}
    skill_ref = {s.id: _ref(s.name, used) for s in skills}

    out_kbs = []
    total_bytes = 0
    for k in kbs:
        sources = []
        for s in session.exec(select(KnowledgeSource).where(KnowledgeSource.kb_id == k.id)).all():
            if s.type == "url":
                sources.append({"type": "url", "name": s.name, "url": s.uri})
                continue
            path = Path(s.uri)
            if not path.exists():
                warnings.append(f"Skipped missing file for source '{s.name}' in '{k.name}'")
                continue
            if s.type == "text":
                sources.append({"type": "text", "name": s.name, "text": path.read_text(encoding="utf-8", errors="ignore")})
            else:
                data = path.read_bytes()
                total_bytes += len(data)
                filename = path.name.split("_", 1)[1] if "_" in path.name else path.name  # stored as <id>_<original>
                sources.append({"type": "file", "name": s.name, "filename": filename, "content_base64": base64.b64encode(data).decode()})
        out_kbs.append({"ref": kb_ref[k.id], "name": k.name, "description": k.description, "sources": sources})
    if total_bytes > 20 * 1024 * 1024:
        warnings.append(f"Embedded knowledge files total {total_bytes / 1024 / 1024:.1f} MB — the plugin file will be large.")

    out_tools = []
    for t in tools:
        if t.type == "builtin":
            continue
        config = {k: v for k, v in t.config.items() if k != "error"}
        literal_secrets = []
        if t.type == "http":
            literal_secrets += [h for h, v in config.get("headers", {}).items() if not _ENV_REF.search(v) and _SECRETISH.search(h)]
            if re.search(r"[?&](api_?key|key|token|access_token)=(?!\$\{)", config.get("url", ""), re.I):
                literal_secrets.append("URL query")
        else:
            literal_secrets += [h for h, v in config.get("headers", {}).items() if not _ENV_REF.search(v) and _SECRETISH.search(h)]
            literal_secrets += [e for e, v in config.get("env", {}).items() if not _ENV_REF.search(v) and _SECRETISH.search(e)]
            if re.search(r"[?&]\w*(key|token)\w*=(?!\$\{)", config.get("url", ""), re.I):
                literal_secrets.append("URL query")
        if literal_secrets:
            warnings.append(f"Tool '{t.name}' may contain a hard-coded secret in: {', '.join(literal_secrets)}. "
                            "Replace it with ${ENV_VAR} before sharing this file.")
        out_tools.append({"ref": tool_ref[t.id], "name": t.name, "description": t.description, "type": t.type, "config": config})

    out_skills = [{"ref": skill_ref[s.id], "name": s.name, "description": s.description, "type": s.type,
                   "instructions": s.instructions, "provider": s.provider, "model": s.model,
                   "tool_refs": [tool_ref[i] for i in s.tool_ids if i in tool_ref],
                   "kb_refs": [kb_ref[i] for i in s.kb_ids if i in kb_ref]} for s in skills]
    out_agents = [{"ref": _ref(a.name, used), "name": a.name, "description": a.description, "system_prompt": a.system_prompt,
                   "provider": a.provider, "model": a.model,
                   "kb_refs": [kb_ref[i] for i in a.kb_ids if i in kb_ref],
                   "skill_refs": [skill_ref[i] for i in a.skill_ids if i in skill_ref],
                   "tool_refs": [tool_ref[i] for i in a.tool_ids if i in tool_ref],
                   "guardrails": a.guardrails or {}, "memory": bool(a.memory), "response_schema": a.response_schema or {}} for a in agents]

    manifest = {
        "format": FORMAT, "format_version": FORMAT_VERSION,
        "name": req.name, "version": req.version, "description": req.description, "author": req.author, "homepage": req.homepage,
        "requires_env": sorted(env_refs_in([t["config"] for t in out_tools])),
        "knowledge_bases": out_kbs, "tools": out_tools, "skills": out_skills, "agents": out_agents,
    }
    PluginManifest.model_validate(manifest)  # guarantee the export can be re-imported
    if not (out_kbs or out_tools or out_skills or out_agents):
        raise ValueError("Nothing selected to export")
    return manifest, warnings
