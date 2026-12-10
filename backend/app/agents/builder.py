"""Assemble a LangGraph agent from an Agent record and its selected knowledge bases, skills and tools."""

import json
import logging
import re
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from typing import Any

from langchain.agents import create_agent
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from ..models import Agent, KnowledgeBase, Skill, Tool
from ..services import knowledge
from ..services.plugins import disabled_plugin_ids
from .builtin_tools import get_builtin
from .http_tool import build_http_tool, tool_slug
from .llm import get_chat_model
from .mcp_tool import open_mcp_tools

log = logging.getLogger(__name__)
MAIN_AGENT_NAME = "main_agent"


@dataclass
class BuildContext:
    """Per-run state: DB session, the exit stack that owns MCP sessions, and non-fatal warnings."""

    session: Session
    stack: AsyncExitStack
    warnings: list[str] = field(default_factory=list)
    mcp_cache: dict[str, list[BaseTool]] = field(default_factory=dict)  # tool_id -> tools (one session per server per run)


def message_text(msg: BaseMessage) -> str:
    content = msg.content
    if isinstance(content, str):
        return content
    parts = []
    for block in content or []:
        if isinstance(block, str):
            parts.append(block)
        elif isinstance(block, dict) and block.get("type") == "text":
            parts.append(block.get("text", ""))
    return "".join(parts)


def tool_content(msg: BaseMessage) -> str:
    """Text of a ToolMessage; MCP tools return a list of content blocks."""
    if isinstance(msg.content, str):
        return msg.content
    text = message_text(msg)
    return text or json.dumps(msg.content, default=str)


# ---------------------------------------------------------------- knowledge tools


class _KBSearchArgs(BaseModel):
    query: str = Field(..., description="Search query: keywords or a natural-language question.")
    top_k: int = Field(5, ge=1, le=15, description="Number of passages to return.")


def build_kb_tool(kb: KnowledgeBase) -> StructuredTool:
    def _search(query: str, top_k: int = 5) -> str:
        hits = knowledge.search([kb.id], query, top_k)
        if not hits:
            return "No matching passages found. Try different or broader keywords."
        return "\n\n---\n\n".join(f"[source: {h['source']}]\n{h['content']}" for h in hits)

    desc = f"Search the knowledge base '{kb.name}'"
    if kb.description:
        desc += f" ({kb.description})"
    desc += ". Returns the most relevant passages with their source. Use it before answering questions this knowledge base covers."
    return StructuredTool.from_function(func=_search, name=tool_slug(kb.name, "search_kb_"), description=desc, args_schema=_KBSearchArgs)


# ---------------------------------------------------------------- library tools


async def build_library_tools(ctx: BuildContext, tool_ids: list[str]) -> list[BaseTool]:
    if not tool_ids:
        return []
    off = disabled_plugin_ids(ctx.session)
    rows = [t for t in ctx.session.exec(select(Tool).where(Tool.id.in_(tool_ids))).all() if t.plugin_id not in off]
    out: list[BaseTool] = []
    for t in rows:
        if t.type == "builtin":
            bt = get_builtin(t.builtin_key)
            if bt:
                out.append(bt.model_copy())  # copy so per-agent renames never touch the shared instance
        elif t.type == "http":
            out.append(build_http_tool(t))
        elif t.type == "mcp":
            if t.id not in ctx.mcp_cache:
                try:
                    ctx.mcp_cache[t.id] = await open_mcp_tools(t, ctx.stack)
                except Exception as exc:  # noqa: BLE001 - a broken server must not take the whole agent down
                    log.warning("MCP server %s unavailable: %r", t.name, exc)
                    ctx.warnings.append(f"MCP server '{t.name}' is unavailable and was skipped: {exc or type(exc).__name__}")
                    ctx.mcp_cache[t.id] = []
            server = tool_slug(t.name)
            out.extend(x.model_copy(update={"metadata": {**(x.metadata or {}), "mcp_server": server}}) for x in ctx.mcp_cache[t.id])
    return out


def build_kb_tools(session: Session, kb_ids: list[str]) -> tuple[list[BaseTool], list[KnowledgeBase]]:
    if not kb_ids:
        return [], []
    off = disabled_plugin_ids(session)
    kbs = [k for k in session.exec(select(KnowledgeBase).where(KnowledgeBase.id.in_(kb_ids))).all() if k.plugin_id not in off]
    return [build_kb_tool(kb) for kb in kbs], list(kbs)


# ---------------------------------------------------------------- skills


class _LoadSkillArgs(BaseModel):
    skill_name: str = Field(..., description="Exact name of the skill to load.")


def build_load_skill_tool(skills: list[Skill]) -> StructuredTool:
    by_name = {s.name.lower(): s for s in skills}

    def _load(skill_name: str) -> str:
        s = by_name.get(skill_name.strip().lower())
        if not s:
            return f"Unknown skill '{skill_name}'. Available: {', '.join(x.name for x in skills)}"
        return f"# Skill: {s.name}\n\n{s.instructions}"

    return StructuredTool.from_function(
        func=_load,
        name="load_skill",
        description="Load the full instructions of one of your skills. Call this before performing a task that a skill covers, then follow the instructions.",
        args_schema=_LoadSkillArgs,
    )


class _DelegateArgs(BaseModel):
    task: str = Field(..., description="Complete, self-contained description of the task, including all context the specialist needs.")


async def build_subagent_tool(skill: Skill, ctx: BuildContext, parent: Agent) -> StructuredTool:
    provider = skill.provider or parent.provider
    model = skill.model or (parent.model if provider == parent.provider else "")
    tools = await build_library_tools(ctx, skill.tool_ids)
    kb_tools, _ = build_kb_tools(ctx.session, skill.kb_ids)
    llm = get_chat_model(provider, model)
    system = skill.instructions or f"You are a specialist sub-agent: {skill.description}"
    system += "\n\nYou are invoked by another agent. Complete the task and reply with a concise, complete result."
    sub = create_agent(llm, tools=[*tools, *kb_tools], system_prompt=system, name=tool_slug(skill.name, "sub_"))

    async def _delegate(task: str) -> str:
        result = await sub.ainvoke({"messages": [{"role": "user", "content": task}]}, {"recursion_limit": 30})
        msgs = result.get("messages", [])
        final = next((m for m in reversed(msgs) if isinstance(m, AIMessage)), None)
        return message_text(final) if final else "(sub-agent returned no answer)"

    return StructuredTool.from_function(
        coroutine=_delegate,
        name=tool_slug(skill.name, "delegate_to_"),
        description=f"Delegate a task to the '{skill.name}' specialist sub-agent. {skill.description}".strip(),
        args_schema=_DelegateArgs,
    )


# ---------------------------------------------------------------- system prompt + graph


def build_system_prompt(agent: Agent, kbs: list[KnowledgeBase], instr_skills: list[Skill], sub_skills: list[Skill]) -> str:
    parts = [agent.system_prompt.strip() or f"You are {agent.name}, a helpful AI assistant."]
    if agent.description:
        parts.append(f"## Your role\n{agent.description}")
    if kbs:
        lines = "\n".join(f"- {kb.name}: {kb.description or 'no description'}" for kb in kbs)
        parts.append(
            "## Knowledge bases\nYou can search these knowledge bases with your search_kb_* tools. "
            "Ground answers in retrieved passages when the question is covered, and cite the source names. "
            f"If nothing relevant is found, say so rather than guessing.\n{lines}"
        )
    if instr_skills:
        lines = "\n".join(f"- {s.name}: {s.description}" for s in instr_skills)
        parts.append(
            "## Skills\nYou have these skills. When a request matches one, call load_skill with its name first, "
            f"then follow its instructions.\n{lines}"
        )
    if sub_skills:
        lines = "\n".join(f"- {s.name}: {s.description}" for s in sub_skills)
        parts.append(
            "## Specialist sub-agents\nDelegate work matching a specialist's area with the matching delegate_to_* tool, "
            f"passing all needed context in the task.\n{lines}"
        )
    return "\n\n".join(parts)


async def build_agent_graph(agent: Agent, ctx: BuildContext, checkpointer: Any = None):
    """Build the agent. MCP sessions opened here stay open until `ctx.stack` is closed."""
    session = ctx.session
    llm = get_chat_model(agent.provider, agent.model)
    tools = await build_library_tools(ctx, agent.tool_ids)
    kb_tools, kbs = build_kb_tools(session, agent.kb_ids)
    off = disabled_plugin_ids(session)
    skills = [s for s in session.exec(select(Skill).where(Skill.id.in_(agent.skill_ids))).all() if s.plugin_id not in off] if agent.skill_ids else []
    instr = [s for s in skills if s.type == "instructions"]
    subs = [s for s in skills if s.type == "subagent"]
    all_tools: list[BaseTool] = [*tools, *kb_tools]
    if getattr(agent, "memory", False):
        from .memory import memory_tools

        all_tools.extend(memory_tools(agent.id))
    if instr:
        all_tools.append(build_load_skill_tool(instr))
    for s in subs:
        all_tools.append(await build_subagent_tool(s, ctx, agent))

    # de-duplicate tool names: MCP tools get their server name as prefix, anything else a numeric suffix
    seen: dict[str, int] = {}
    for t in all_tools:
        server = (t.metadata or {}).get("mcp_server")
        if t.name in seen and server and f"{server}__{t.name}"[:64] not in seen:
            t.name = f"{server}__{t.name}"[:64]
            seen[t.name] = 1
        elif t.name in seen:
            seen[t.name] += 1
            t.name = f"{t.name[:56]}_{seen[t.name]}"
        else:
            seen[t.name] = 1

    system = build_system_prompt(agent, kbs, instr, subs)
    if getattr(agent, "memory", False):
        from .memory import memory_prompt

        system += "\n\n" + memory_prompt(agent.id)
    from .guardrails import build_middleware

    middleware = build_middleware(agent.guardrails or {}, all_tools)
    response_format = None
    if getattr(agent, "response_schema", None):
        from langchain.agents.structured_output import ProviderStrategy

        schema = {"title": "response", **agent.response_schema}  # native structured output (no forced tool calls)
        response_format = ProviderStrategy(schema)
        system += "\n\nYour final answer must be a JSON object matching the required schema."
    return create_agent(llm, tools=all_tools, system_prompt=system, middleware=middleware, response_format=response_format,
                        checkpointer=checkpointer, name=MAIN_AGENT_NAME)


def serialize_messages(messages: list[BaseMessage]) -> list[dict]:
    """Convert LangChain messages to a UI-friendly transcript."""
    out: list[dict] = []
    for m in messages:
        if m.type == "human":
            # page context added by the Builder side panel is for the model only
            out.append({"role": "user", "content": re.sub(r"^\[Context: [^\]\n]*\]\n", "", message_text(m))})
        elif m.type == "ai":
            calls = [{"id": c.get("id"), "name": c.get("name"), "args": c.get("args")} for c in getattr(m, "tool_calls", []) or []]
            text = message_text(m)
            if text or calls:
                out.append({"role": "assistant", "content": text, "tool_calls": calls})
        elif m.type == "tool":
            content = tool_content(m)
            out.append({"role": "tool", "name": getattr(m, "name", ""), "tool_call_id": getattr(m, "tool_call_id", ""), "content": content})
    return out
