"""Tool library and skill library."""

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from ..agents.builtin_tools import BUILTIN_TOOLS, get_builtin
from ..agents.http_tool import execute_http
from ..agents.mcp_tool import call_mcp_tool, discover_tools
from ..db import get_session
from ..models import HttpToolConfig, McpConfig, McpToolIn, Skill, SkillIn, Tool, ToolIn, ToolTestIn
from .common import get_or_404, remove_references

tools_router = APIRouter(prefix="/api/tools", tags=["tools"])
skills_router = APIRouter(prefix="/api/skills", tags=["skills"])


def _tool_out(t: Tool) -> dict:
    out = t.model_dump()
    if t.type == "builtin":
        bt = get_builtin(t.builtin_key)
        out["args_schema"] = bt.args if bt else {}
    elif t.type == "mcp":
        out["args_schema"] = {}
    else:
        out["args_schema"] = {p["name"]: {"type": p.get("type", "string"), "description": p.get("description", "")} for p in t.config.get("params", [])}
    return out


# ---------------------------------------------------------------- tools


@tools_router.get("")
def list_tools(session: Session = Depends(get_session)):
    rows = session.exec(select(Tool).order_by(Tool.type, Tool.created_at.desc())).all()
    return [_tool_out(t) for t in rows]


@tools_router.post("")
def create_tool(body: ToolIn, session: Session = Depends(get_session)):
    t = Tool(name=body.name.strip(), description=body.description.strip(), type="http", config=body.config.model_dump())
    session.add(t)
    session.commit()
    session.refresh(t)
    return _tool_out(t)


async def _discover_into(t: Tool) -> None:
    """Refresh the cached tool list of an MCP server (stored in config.discovered / config.error)."""
    cfg = McpConfig.model_validate(t.config)
    config = cfg.model_dump()
    try:
        config["discovered"] = await discover_tools(cfg)
        config["error"] = ""
    except Exception as exc:  # noqa: BLE001
        config["discovered"] = t.config.get("discovered", [])
        config["error"] = (str(exc) or type(exc).__name__)[:500]
    t.config = config


@tools_router.post("/mcp")
async def create_mcp_tool(body: McpToolIn, session: Session = Depends(get_session)):
    t = Tool(name=body.name.strip(), description=body.description.strip(), type="mcp", config=body.config.model_dump())
    await _discover_into(t)
    session.add(t)
    session.commit()
    session.refresh(t)
    return _tool_out(t)


@tools_router.put("/mcp/{tool_id}")
async def update_mcp_tool(tool_id: str, body: McpToolIn, session: Session = Depends(get_session)):
    t = get_or_404(session, Tool, tool_id)
    if t.type != "mcp":
        raise HTTPException(400, "Not an MCP tool")
    t.name, t.description = body.name.strip(), body.description.strip()
    t.config = {**t.config, **body.config.model_dump()}
    await _discover_into(t)
    session.add(t)
    session.commit()
    return _tool_out(t)


@tools_router.post("/{tool_id}/discover")
async def rediscover_mcp_tool(tool_id: str, session: Session = Depends(get_session)):
    t = get_or_404(session, Tool, tool_id)
    if t.type != "mcp":
        raise HTTPException(400, "Not an MCP tool")
    await _discover_into(t)
    session.add(t)
    session.commit()
    return _tool_out(t)


@tools_router.get("/{tool_id}")
def get_tool(tool_id: str, session: Session = Depends(get_session)):
    return _tool_out(get_or_404(session, Tool, tool_id))


@tools_router.put("/{tool_id}")
def update_tool(tool_id: str, body: ToolIn, session: Session = Depends(get_session)):
    t = get_or_404(session, Tool, tool_id)
    if t.type != "http":
        raise HTTPException(400, "Only HTTP tools can be edited here")
    t.name, t.description, t.config = body.name.strip(), body.description.strip(), body.config.model_dump()
    session.add(t)
    session.commit()
    return _tool_out(t)


@tools_router.delete("/{tool_id}")
def delete_tool(tool_id: str, session: Session = Depends(get_session)):
    t = get_or_404(session, Tool, tool_id)
    if t.type == "builtin":
        raise HTTPException(400, "Built-in tools cannot be deleted")
    remove_references(session, "tool_ids", tool_id)
    session.delete(t)
    session.commit()
    return {"ok": True}


@tools_router.post("/{tool_id}/test")
async def test_tool(tool_id: str, body: ToolTestIn, session: Session = Depends(get_session)):
    t = get_or_404(session, Tool, tool_id)
    try:
        if t.type == "builtin":
            bt = get_builtin(t.builtin_key)
            result = await bt.ainvoke(body.args)
        elif t.type == "mcp":
            if not body.mcp_tool:
                raise HTTPException(400, "Choose which MCP tool to call")
            result = await call_mcp_tool(McpConfig.model_validate(t.config), body.mcp_tool, body.args)
        else:
            result = await execute_http(HttpToolConfig.model_validate(t.config), body.args)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"Tool error: {exc or type(exc).__name__}") from exc
    return {"result": str(result)}


# ---------------------------------------------------------------- skills


@skills_router.get("")
def list_skills(session: Session = Depends(get_session)):
    return session.exec(select(Skill).order_by(Skill.created_at.desc())).all()


@skills_router.post("")
def create_skill(body: SkillIn, session: Session = Depends(get_session)):
    s = Skill(**body.model_dump())
    s.name = s.name.strip()
    session.add(s)
    session.commit()
    session.refresh(s)
    return s


@skills_router.get("/{skill_id}")
def get_skill(skill_id: str, session: Session = Depends(get_session)):
    return get_or_404(session, Skill, skill_id)


@skills_router.put("/{skill_id}")
def update_skill(skill_id: str, body: SkillIn, session: Session = Depends(get_session)):
    s = get_or_404(session, Skill, skill_id)
    for k, v in body.model_dump().items():
        setattr(s, k, v)
    session.add(s)
    session.commit()
    session.refresh(s)
    return s


@skills_router.delete("/{skill_id}")
def delete_skill(skill_id: str, session: Session = Depends(get_session)):
    s = get_or_404(session, Skill, skill_id)
    remove_references(session, "skill_ids", skill_id)
    session.delete(s)
    session.commit()
    return {"ok": True}


def seed_builtin_tools(session: Session) -> None:
    from ..agents.builtin_tools import BUILTIN_META

    for key in BUILTIN_TOOLS:
        tid = f"builtin_{key}"
        name, desc = BUILTIN_META[key]
        row = session.get(Tool, tid)
        if not row:
            session.add(Tool(id=tid, name=name, description=desc, type="builtin", builtin_key=key))
        else:
            row.name, row.description = name, desc
            session.add(row)
    session.commit()
