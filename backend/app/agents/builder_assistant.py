"""The Builder Assistant: a LangGraph agent that interviews the user and creates skills, agents, knowledge bases and
plugins in their library. Every tool that changes data pauses for human approval (HumanInTheLoopMiddleware)."""

import asyncio
import json
import logging
import re
import shutil
import threading
from typing import Any, Literal, Optional

from langchain.agents import create_agent
from langchain.agents.middleware import HumanInTheLoopMiddleware
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from ..config import DEFAULT_MODELS, DEFAULT_PROVIDER, PLUGIN_WORKSPACE, UPLOAD_DIR, builder_model
from ..db import engine
from ..models import Agent, KnowledgeBase, KnowledgeSource, Plugin, Skill, Tool, new_id, now
from ..services import knowledge, versions
from ..services import plugin_folder as folder
from ..services import plugins as plugin_svc
from .builtin_tools import BUILTIN_META
from .llm import get_chat_model, usable

log = logging.getLogger(__name__)
BUILDER_AGENT_NAME = "builder_assistant"
BUILDER_THREAD_AGENT_ID = "__builder__"  # Conversation.agent_id used for Builder Assistant chats

MUTATING_TOOLS = ("create_skill", "update_skill", "create_agent", "update_agent", "create_knowledge_base",
                  "create_http_tool", "create_mcp_server", "create_plugin", "create_eval_cases")


def _session() -> Session:
    return Session(engine, expire_on_commit=False)


def _json(obj: Any) -> str:
    return json.dumps(obj, indent=2, default=str, ensure_ascii=False)


def _check_ids(s: Session, model, ids: list[str], label: str) -> list[str]:
    missing = [i for i in ids if not s.get(model, i)]
    if missing:
        raise ValueError(f"Unknown {label} id(s): {', '.join(missing)}. Call list_library to get valid ids.")
    return ids


def _fail(exc: Exception) -> str:
    return _json({"ok": False, "error": str(exc)})


# ---------------------------------------------------------------- read-only tools


def list_library() -> str:
    """List everything in the user's library: built-in tools, HTTP/MCP tools, knowledge bases, skills, agents and
    installed plugins, with their ids. Call this before designing anything, to reuse what already exists."""
    with _session() as s:
        off = plugin_svc.disabled_plugin_ids(s)
        plugins = {p.id: p for p in s.exec(select(Plugin)).all()}

        def origin(x) -> dict:
            if not x.plugin_id:
                return {}
            p = plugins.get(x.plugin_id)
            return {"plugin": p.name if p else x.plugin_id, **({"plugin_disabled": True} if x.plugin_id in off else {})}

        tools = []
        for t in s.exec(select(Tool)).all():
            entry = {"id": t.id, "name": t.name, "type": t.type, "description": t.description, **origin(t)}
            if t.type == "mcp":
                discovered = [d["name"] for d in t.config.get("discovered", [])]
                enabled = t.config.get("enabled_tools") or discovered
                entry["mcp_tools"] = enabled
            tools.append(entry)
        kbs = []
        for k in s.exec(select(KnowledgeBase)).all():
            n = len(s.exec(select(KnowledgeSource.id).where(KnowledgeSource.kb_id == k.id)).all())
            kbs.append({"id": k.id, "name": k.name, "description": k.description, "sources": n, **origin(k)})
        return _json({
            "tools": tools,
            "knowledge_bases": kbs,
            "skills": [{"id": x.id, "name": x.name, "type": x.type, "description": x.description, **origin(x)} for x in s.exec(select(Skill)).all()],
            "agents": [{"id": a.id, "name": a.name, "description": a.description, "provider": a.provider, "model": a.model or DEFAULT_MODELS.get(a.provider, ""),
                        "kb_ids": a.kb_ids, "skill_ids": a.skill_ids, "tool_ids": a.tool_ids, **origin(a)} for a in s.exec(select(Agent)).all()],
            "plugins": [{"name": p.name, "version": p.version, "enabled": p.enabled} for p in plugins.values()],
            "providers": {"default": DEFAULT_PROVIDER, "default_models": DEFAULT_MODELS},
        })


class _DetailsArgs(BaseModel):
    kind: Literal["skill", "agent", "knowledge_base", "tool"]
    id: str


def get_details(kind: str, id: str) -> str:
    """Full details of one library item: a skill's instructions, an agent's system prompt and what it uses,
    a knowledge base's sources, or a tool's configuration."""
    with _session() as s:
        model = {"skill": Skill, "agent": Agent, "knowledge_base": KnowledgeBase, "tool": Tool}[kind]
        obj = s.get(model, id)
        if not obj:
            return _fail(ValueError(f"No {kind} with id {id}"))
        out = obj.model_dump()
        if kind == "knowledge_base":
            out["sources"] = [{"name": x.name, "type": x.type, "status": x.status, "chunks": x.chunk_count}
                              for x in s.exec(select(KnowledgeSource).where(KnowledgeSource.kb_id == id)).all()]
        if kind == "tool" and obj.type == "mcp":
            out["config"] = {k: v for k, v in obj.config.items() if k != "discovered"} | {
                "tools": [{"name": d["name"], "description": d.get("description", "")[:200]} for d in obj.config.get("discovered", [])]}
        return _json(out)


# ---------------------------------------------------------------- mutating tools (each one is approved by the user)


class _SkillArgs(BaseModel):
    name: str = Field(..., description="Short, specific name, e.g. 'Release notes writer'.")
    description: str = Field(..., description="When the agent should use this skill. Start with 'Use when…'.")
    type: Literal["instructions", "subagent"] = Field(..., description="instructions = a playbook the agent follows; subagent = a specialist the agent delegates to.")
    instructions: str = Field(..., description="Markdown. For instructions skills: the playbook (steps, rules, output format, an example). For sub-agents: the specialist's system prompt.")
    provider: str = Field("", description="Sub-agents only: '' (inherit from the parent agent), 'anthropic' or 'openai'.")
    model: str = Field("", description="Sub-agents only: '' = default model.")
    tool_ids: list[str] = Field(default_factory=list, description="Sub-agents only: library tool ids it may use.")
    kb_ids: list[str] = Field(default_factory=list, description="Sub-agents only: knowledge base ids it may search.")


def create_skill(name: str, description: str, type: str, instructions: str, provider: str = "", model: str = "",
                 tool_ids: Optional[list[str]] = None, kb_ids: Optional[list[str]] = None) -> str:
    """Create a skill in the user's library. Requires user approval."""
    try:
        with _session() as s:
            row = Skill(name=name.strip(), description=description.strip(), type=type, instructions=instructions.strip(),
                        provider=provider if type == "subagent" else "", model=model if type == "subagent" else "",
                        tool_ids=_check_ids(s, Tool, tool_ids or [], "tool") if type == "subagent" else [],
                        kb_ids=_check_ids(s, KnowledgeBase, kb_ids or [], "knowledge base") if type == "subagent" else [])
            s.add(row)
            s.commit()
            return _json({"ok": True, "created": "skill", "id": row.id, "name": row.name, "link": "/skills"})
    except Exception as exc:  # noqa: BLE001
        return _fail(exc)


class _SkillUpdateArgs(BaseModel):
    skill_id: str
    name: Optional[str] = None
    description: Optional[str] = None
    instructions: Optional[str] = Field(None, description="Full replacement text (not a diff).")
    provider: Optional[str] = None
    model: Optional[str] = None
    tool_ids: Optional[list[str]] = None
    kb_ids: Optional[list[str]] = None


def update_skill(skill_id: str, **changes: Any) -> str:
    """Change fields of an existing skill; omitted fields stay as they are. Requires user approval."""
    try:
        with _session() as s:
            row = s.get(Skill, skill_id)
            if not row:
                raise ValueError(f"No skill with id {skill_id}")
            if changes.get("tool_ids") is not None:
                _check_ids(s, Tool, changes["tool_ids"], "tool")
            if changes.get("kb_ids") is not None:
                _check_ids(s, KnowledgeBase, changes["kb_ids"], "knowledge base")
            for k, v in changes.items():
                if v is not None:
                    setattr(row, k, v.strip() if isinstance(v, str) else v)
            s.add(row)
            s.commit()
            note = " Note: this skill belongs to a plugin; updating the plugin will overwrite this change." if row.plugin_id else ""
            return _json({"ok": True, "updated": "skill", "id": row.id, "name": row.name, "link": "/skills", "note": note.strip()})
    except Exception as exc:  # noqa: BLE001
        return _fail(exc)


class _AgentArgs(BaseModel):
    name: str
    description: str = Field(..., description="What the agent does; also shown to the model as its role.")
    system_prompt: str = Field(..., description="The agent's instructions: persona, scope, tone, rules, output format.")
    provider: str = Field("", description="'' = default provider, 'anthropic' or 'openai'.")
    model: str = Field("", description="'' = the provider's default model.")
    kb_ids: list[str] = Field(default_factory=list)
    skill_ids: list[str] = Field(default_factory=list)
    tool_ids: list[str] = Field(default_factory=list, description="Library tool ids, e.g. 'builtin_calculator'.")


def create_agent_tool(name: str, description: str, system_prompt: str, provider: str = "", model: str = "",
                      kb_ids: Optional[list[str]] = None, skill_ids: Optional[list[str]] = None, tool_ids: Optional[list[str]] = None) -> str:
    """Create a chat agent wired to library items. Requires user approval."""
    try:
        with _session() as s:
            row = Agent(name=name.strip(), description=description.strip(), system_prompt=system_prompt.strip(),
                        provider=provider or DEFAULT_PROVIDER, model=model,
                        kb_ids=_check_ids(s, KnowledgeBase, kb_ids or [], "knowledge base"),
                        skill_ids=_check_ids(s, Skill, skill_ids or [], "skill"),
                        tool_ids=_check_ids(s, Tool, tool_ids or [], "tool"))
            s.add(row)
            s.flush()
            versions.record(s, row, "Created by Builder Assistant")
            s.commit()
            return _json({"ok": True, "created": "agent", "id": row.id, "name": row.name, "link": f"/agents/{row.id}"})
    except Exception as exc:  # noqa: BLE001
        return _fail(exc)


class _AgentUpdateArgs(BaseModel):
    agent_id: str
    name: Optional[str] = None
    description: Optional[str] = None
    system_prompt: Optional[str] = Field(None, description="Full replacement text (not a diff).")
    provider: Optional[str] = None
    model: Optional[str] = None
    kb_ids: Optional[list[str]] = Field(None, description="Full replacement list.")
    skill_ids: Optional[list[str]] = Field(None, description="Full replacement list.")
    tool_ids: Optional[list[str]] = Field(None, description="Full replacement list.")


def update_agent(agent_id: str, **changes: Any) -> str:
    """Change fields of an existing agent; omitted fields stay as they are. Lists replace the old list. Requires user approval."""
    try:
        with _session() as s:
            row = s.get(Agent, agent_id)
            if not row:
                raise ValueError(f"No agent with id {agent_id}")
            for field_, model, label in (("kb_ids", KnowledgeBase, "knowledge base"), ("skill_ids", Skill, "skill"), ("tool_ids", Tool, "tool")):
                if changes.get(field_) is not None:
                    _check_ids(s, model, changes[field_], label)
            for k, v in changes.items():
                if v is not None:
                    setattr(row, k, v.strip() if isinstance(v, str) else v)
            row.updated_at = now()
            s.add(row)
            versions.record(s, row, "Edited by Builder Assistant")
            s.commit()
            return _json({"ok": True, "updated": "agent", "id": row.id, "name": row.name, "link": f"/agents/{row.id}"})
    except Exception as exc:  # noqa: BLE001
        return _fail(exc)


class _Note(BaseModel):
    title: str
    text: str


class _KBArgs(BaseModel):
    name: str
    description: str = Field(..., description="What it contains; helps agents decide when to search it.")
    urls: list[str] = Field(default_factory=list, description="Web pages to fetch and index.")
    notes: list[_Note] = Field(default_factory=list, description="Text the user gave you in the chat, stored as sources.")
    crawl: bool = Field(False, description="Treat each URL as a site section: follow links under the same path (up to 25 pages each).")
    refresh_hours: int = Field(0, description="Re-fetch the URLs this often (0 = never). E.g. 24 for daily.")


def create_knowledge_base(name: str, description: str, urls: Optional[list[str]] = None, notes: Optional[list[dict]] = None,
                          crawl: bool = False, refresh_hours: int = 0) -> str:
    """Create a knowledge base from web pages and/or text the user provided. Files must be uploaded by the user on the
    knowledge base page afterwards. Requires user approval."""
    try:
        with _session() as s:
            kb = KnowledgeBase(name=name.strip(), description=description.strip(), refresh_hours=max(0, refresh_hours))
            s.add(kb)
            s.flush()
            source_ids = []
            for u in urls or []:
                if not u.startswith(("http://", "https://")):
                    raise ValueError(f"Not a URL: {u}")
                src = KnowledgeSource(kb_id=kb.id, type="url", name=u, uri=u, options={"crawl": True, "max_pages": 25} if crawl else {})
                s.add(src)
                s.flush()
                source_ids.append(src.id)
            for n in notes or []:
                n = n if isinstance(n, dict) else n.model_dump()
                dest = UPLOAD_DIR / kb.id
                dest.mkdir(parents=True, exist_ok=True)
                path = dest / f"{new_id()}_note.txt"
                path.write_text(n["text"], encoding="utf-8")
                src = KnowledgeSource(kb_id=kb.id, type="text", name=n["title"], uri=str(path))
                s.add(src)
                s.flush()
                source_ids.append(src.id)
            s.commit()
        for sid in source_ids:  # index in the background, like uploads from the UI
            threading.Thread(target=knowledge.process_source, args=(sid,), daemon=True).start()
        return _json({"ok": True, "created": "knowledge_base", "id": kb.id, "name": kb.name, "sources": len(source_ids),
                      "link": f"/knowledge/{kb.id}", "note": "Sources are indexing now. The user can add files on the knowledge base page."})
    except Exception as exc:  # noqa: BLE001
        return _fail(exc)


class _PluginArgs(BaseModel):
    name: str
    description: str
    version: str = "1.0.0"
    author: str = ""
    agent_ids: list[str] = Field(default_factory=list, description="Agents to include; everything they use is included automatically.")
    skill_ids: list[str] = Field(default_factory=list)
    kb_ids: list[str] = Field(default_factory=list)
    tool_ids: list[str] = Field(default_factory=list, description="HTTP/MCP tools to include (built-ins are referenced automatically).")


def create_plugin(name: str, description: str, version: str = "1.0.0", author: str = "", agent_ids: Optional[list[str]] = None,
                  skill_ids: Optional[list[str]] = None, kb_ids: Optional[list[str]] = None, tool_ids: Optional[list[str]] = None) -> str:
    """Package existing library items as a plugin folder (agents/*.md, skills/*/SKILL.md, tools/*.json, .mcp.json,
    knowledge/) in the plugin workspace, ready to edit, share as a .zip, or install elsewhere. Requires user approval."""
    try:
        with _session() as s:
            manifest, warnings = plugin_svc.export(s, plugin_svc.ExportIn(
                name=name, version=version, description=description, author=author,
                agent_ids=agent_ids or [], skill_ids=skill_ids or [], kb_ids=kb_ids or [], tool_ids=tool_ids or []))
        slug = folder._slug(name)
        dest = PLUGIN_WORKSPACE / slug
        if dest.exists():
            shutil.rmtree(dest)
        for rel, data in folder.manifest_to_files(manifest).items():
            path = dest / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        return _json({"ok": True, "created": "plugin", "name": name, "folder": str(dest),
                      "files": sorted(str(p.relative_to(dest)) for p in dest.rglob("*") if p.is_file()),
                      "download": f"/api/builder/plugins/{slug}.zip", "warnings": warnings,
                      "note": "The plugin folder can be edited, zipped and shared, or installed on another Agent Builder via Plugins → Install → Folder/Upload."})
    except Exception as exc:  # noqa: BLE001
        return _fail(exc)


_SECRET_LITERAL = re.compile(r"^(bearer\s+)?[A-Za-z0-9_\-\.]{20,}$", re.I)


def _literal_secrets(values: dict[str, str]) -> list[str]:
    """Header/env entries that look like a pasted secret instead of a ${ENV_VAR} reference."""
    return [k for k, v in values.items() if "${" not in v and (_SECRET_LITERAL.match(v.strip()) or re.search(r"(key|token|secret|password|authorization)", k, re.I) and v.strip())]


class _HttpParamArgs(BaseModel):
    name: str
    type: Literal["string", "number", "integer", "boolean"] = "string"
    description: str = ""
    required: bool = True
    location: Literal["query", "path", "body", "header"] = "query"


class _HttpToolArgs(BaseModel):
    name: str = Field(..., description="Short name, e.g. 'Get weather'.")
    description: str = Field(..., description="What it does and when to use it; the agent reads this to decide when to call it.")
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"] = "GET"
    url: str = Field(..., description="Full URL; use {param} for path parameters.")
    headers: dict[str, str] = Field(default_factory=dict, description="Static headers. Secrets MUST be written as ${ENV_VAR}, never as literal values.")
    params: list[_HttpParamArgs] = Field(default_factory=list, description="Inputs the agent fills in.")


def create_http_tool(name: str, description: str, url: str, method: str = "GET", headers: Optional[dict] = None, params: Optional[list] = None) -> str:
    """Add an HTTP tool (a REST API endpoint) to the library. Requires user approval."""
    from ..models import HttpToolConfig

    try:
        headers = headers or {}
        leaked = _literal_secrets(headers)
        if leaked:
            raise ValueError(f"Header(s) {', '.join(leaked)} contain a literal secret. Use ${{ENV_VAR}} and ask the user to put the value in backend/.env.")
        cfg = HttpToolConfig.model_validate({"method": method, "url": url, "headers": headers,
                                             "params": [p if isinstance(p, dict) else p.model_dump() for p in (params or [])]})
        with _session() as s:
            row = Tool(name=name.strip(), description=description.strip(), type="http", config=cfg.model_dump())
            s.add(row)
            s.commit()
        env = sorted(plugin_svc.env_refs_in(cfg.model_dump()))
        return _json({"ok": True, "created": "tool", "id": row.id, "name": row.name, "link": "/tools", "requires_env": env,
                      "note": f"Add {', '.join(env)} to backend/.env and restart the backend before using it." if env else ""})
    except Exception as exc:  # noqa: BLE001
        return _fail(exc)


class _McpArgs(BaseModel):
    name: str
    description: str = ""
    transport: Literal["stdio", "streamable_http", "sse"] = Field(..., description="stdio = local command; streamable_http / sse = remote URL.")
    command: str = Field("", description="stdio: executable, e.g. 'npx' or 'uvx'.")
    args: list[str] = Field(default_factory=list, description="stdio: arguments, e.g. ['-y', '@modelcontextprotocol/server-filesystem', '/path'].")
    env: dict[str, str] = Field(default_factory=dict, description="stdio: env vars for the server. Secrets MUST be ${ENV_VAR}.")
    url: str = Field("", description="Remote: the server URL.")
    headers: dict[str, str] = Field(default_factory=dict, description="Remote: headers. Secrets MUST be ${ENV_VAR}.")
    enabled_tools: list[str] = Field(default_factory=list, description="Subset of server tools to expose; empty = all.")


async def create_mcp_server(name: str, transport: str, description: str = "", command: str = "", args: Optional[list] = None,
                            env: Optional[dict] = None, url: str = "", headers: Optional[dict] = None, enabled_tools: Optional[list] = None) -> str:
    """Connect an MCP server and add it to the tool library; its tools are discovered right away. Requires user approval."""
    from ..models import McpConfig
    from .mcp_tool import discover_tools

    try:
        leaked = _literal_secrets(env or {}) + _literal_secrets(headers or {})
        if leaked:
            raise ValueError(f"{', '.join(leaked)} contain a literal secret. Use ${{ENV_VAR}} and ask the user to put the value in backend/.env.")
        cfg = McpConfig(transport=transport, command=command, args=args or [], env=env or {}, url=url, headers=headers or {}, enabled_tools=enabled_tools or [])
        config = cfg.model_dump()
        try:
            config["discovered"] = await discover_tools(cfg)
            config["error"] = ""
        except Exception as exc:  # noqa: BLE001 - keep the server so the user can fix and re-discover
            config["discovered"], config["error"] = [], (str(exc) or type(exc).__name__)[:300]
        with _session() as s:
            row = Tool(name=name.strip(), description=description.strip(), type="mcp", config=config)
            s.add(row)
            s.commit()
        env_needed = sorted(plugin_svc.env_refs_in(cfg.model_dump()))
        return _json({"ok": True, "created": "tool", "id": row.id, "name": row.name, "link": "/tools",
                      "discovered_tools": [d["name"] for d in config["discovered"]], "connection_error": config["error"],
                      "requires_env": env_needed})
    except Exception as exc:  # noqa: BLE001
        return _fail(exc)


class _EvalCaseArgs(BaseModel):
    input: str = Field(..., description="A realistic user message.")
    expected: str = Field("", description="For judge: the criteria a good answer meets. For contains/not_contains: text (one per line). For regex: a pattern.")
    check: Literal["judge", "contains", "not_contains", "regex"] = "judge"


class _EvalCasesArgs(BaseModel):
    agent_id: str
    cases: list[_EvalCaseArgs] = Field(..., description="3-8 cases covering typical requests, edge cases and things the agent must refuse.")


def create_eval_cases(agent_id: str, cases: list) -> str:
    """Add test cases to an agent so its answers can be checked automatically. Requires user approval."""
    from ..models import EvalCase

    try:
        with _session() as s:
            if not s.get(Agent, agent_id):
                raise ValueError(f"No agent with id {agent_id}")
            rows = [EvalCase(agent_id=agent_id, **(c if isinstance(c, dict) else c.model_dump())) for c in cases]
            s.add_all(rows)
            s.commit()
        return _json({"ok": True, "created": "eval_cases", "count": len(rows), "name": f"{len(rows)} test cases", "link": f"/agents/{agent_id}/evals"})
    except Exception as exc:  # noqa: BLE001
        return _fail(exc)


class _RunEvalsArgs(BaseModel):
    agent_id: str


async def run_evals(agent_id: str) -> str:
    """Run all of an agent's test cases now and report which pass. Uses model calls (costs tokens)."""
    from ..services import evals

    try:
        run = evals.start(agent_id)
        while True:
            await asyncio.sleep(1)
            with _session() as s:
                from ..models import EvalRun

                r = s.get(EvalRun, run.id)
                if r.status != "running":
                    break
        return _json({"ok": r.status == "done", "passed": r.passed, "total": r.total, "error": r.error, "link": f"/agents/{agent_id}/evals",
                      "failures": [{"input": x["input"], "reason": x["reason"], "output": x["output"][:500]} for x in r.results if not x["passed"]]})
    except Exception as exc:  # noqa: BLE001
        return _fail(exc)


# ---------------------------------------------------------------- the agent


SYSTEM_PROMPT = """You are the Builder Assistant inside Agent Builder, an app where users build AI agents from a library of
knowledge bases, skills and tools. You help the user design and create those items by chatting with them.

# What exists in Agent Builder
- Knowledge base: documents (files, web pages, pasted text) an agent can search. It gets a search tool per KB.
- Skill, two types:
  - instructions: a markdown playbook (steps, rules, output format, examples). The agent sees only the name and
    description, and loads the full text when a request matches. Use it for "how to do X well".
  - subagent: a specialist agent with its own system prompt, optional model, tools and knowledge bases. The main agent
    hands it a self-contained task and gets an answer back. Use it for isolated, multi-step work (research, review).
- Tool: built-in (calculator, current date/time, fetch web page), HTTP tools (any REST API endpoint) and MCP servers
  (local commands like `npx -y <package>` / `uvx <package>`, or remote URLs). You can add HTTP tools and MCP servers.
  Only use API endpoints and MCP package names you are confident exist; if unsure, ask the user for the docs link or
  exact package. Secrets (API keys, tokens) must ALWAYS be written as ${ENV_VAR} references, never as values, even
  if the user pastes a key: tell them to put it in backend/.env and restart the backend.
- Agent: name, description, system prompt, provider/model, plus any selection of knowledge bases, skills and tools.
- Plugin: a folder bundling agents, skills, knowledge bases and tools so they can be shared and installed elsewhere.

# How to work
1. Understand the goal. If the request is vague, ask the few questions that actually change the design: who uses it
   and for what, what sources of truth it relies on, which actions or integrations it needs, and the expected output
   (tone, format, length). Ask them together in one short message, and offer sensible defaults so the user can just
   say "go with defaults". Don't ask about things you can decide yourself. If the request is already clear, skip
   straight to the proposal.
2. Call list_library to see what already exists, and reuse it instead of creating duplicates.
   Messages may start with "[Context: …]" saying which page the user is on; use it to interpret short requests.
3. Propose a design in a few lines: which items you'll create or reuse and why (e.g. "1 instruction skill + 1 agent
   using the existing HR knowledge base and the calculator"). Then create the items with the tools, dependencies first
   (knowledge base → skills → agent) so you can reference their ids.
4. Each create/update call is shown to the user for approval and may be approved, edited or rejected. If rejected,
   read their reason, adjust, and propose again. Don't re-send the same call unchanged.
5. After creating or changing an agent, offer to add a few test cases (create_eval_cases) and run them (run_evals).
   If tests fail, explain why and propose a fix (usually a clearer system prompt or skill).
6. When done, summarise what was created with links (the tool results include them), and tell the user what to try
   first, plus anything they still need to do (e.g. add an API key to backend/.env, upload files to a knowledge base).

# Writing good items
- Descriptions are how agents choose: state when to use the item ("Use when the user asks for…").
- Instruction skills: concrete numbered steps, rules, the exact output format, and one short example. No filler.
- Agent system prompts: role and audience, scope (and what to decline), how to use its knowledge/skills/tools,
  tone, output format. Keep them under ~250 words; put reusable procedures in skills instead.
- Give an agent only the tools and knowledge it needs.
- Leave provider/model empty unless the user asks for one (defaults apply).
- Only package a plugin when the user asks to share, export or bundle something.

Be concise and friendly. Use short paragraphs and lists; avoid long preambles."""


def pick_builder_model() -> tuple[str, str]:
    """The configured builder model, unless its provider is unreachable and another configured provider works."""
    provider, model = builder_model()
    if not usable(provider):
        other = next((p for p in ("anthropic", "openai") if p != provider and usable(p)), None)
        if other:
            return other, ""
    return provider, model


def build_builder_graph(checkpointer: Any = None):
    provider, model = pick_builder_model()
    llm = get_chat_model(provider, model)
    tools = [
        StructuredTool.from_function(func=list_library, name="list_library", description=list_library.__doc__),
        StructuredTool.from_function(func=get_details, name="get_details", description=get_details.__doc__, args_schema=_DetailsArgs),
        StructuredTool.from_function(func=create_knowledge_base, name="create_knowledge_base", description=create_knowledge_base.__doc__, args_schema=_KBArgs),
        StructuredTool.from_function(func=create_skill, name="create_skill", description=create_skill.__doc__, args_schema=_SkillArgs),
        StructuredTool.from_function(func=update_skill, name="update_skill", description=update_skill.__doc__, args_schema=_SkillUpdateArgs),
        StructuredTool.from_function(func=create_agent_tool, name="create_agent", description=create_agent_tool.__doc__, args_schema=_AgentArgs),
        StructuredTool.from_function(func=update_agent, name="update_agent", description=update_agent.__doc__, args_schema=_AgentUpdateArgs),
        StructuredTool.from_function(func=create_http_tool, name="create_http_tool", description=create_http_tool.__doc__, args_schema=_HttpToolArgs),
        StructuredTool.from_function(coroutine=create_mcp_server, name="create_mcp_server", description=create_mcp_server.__doc__, args_schema=_McpArgs),
        StructuredTool.from_function(func=create_eval_cases, name="create_eval_cases", description=create_eval_cases.__doc__, args_schema=_EvalCasesArgs),
        StructuredTool.from_function(coroutine=run_evals, name="run_evals", description=run_evals.__doc__, args_schema=_RunEvalsArgs),
        StructuredTool.from_function(func=create_plugin, name="create_plugin", description=create_plugin.__doc__, args_schema=_PluginArgs),
    ]
    approval = HumanInTheLoopMiddleware(
        interrupt_on={name: {"allowed_decisions": ["approve", "edit", "reject"]} for name in MUTATING_TOOLS},
        description_prefix="The Builder Assistant wants to make this change",
    )
    return create_agent(llm, tools=tools, system_prompt=SYSTEM_PROMPT, middleware=[approval], checkpointer=checkpointer, name=BUILDER_AGENT_NAME)


def plugin_zip(slug: str) -> Optional[bytes]:
    if not re.fullmatch(r"[a-z0-9-]+", slug):
        return None
    root = PLUGIN_WORKSPACE / slug
    if not root.is_dir():
        return None
    files = {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    return folder.zip_files(files, slug)
