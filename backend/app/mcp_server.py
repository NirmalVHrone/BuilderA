"""Agents exposed as an MCP server (Streamable HTTP at /mcp), so Claude Code, Claude Desktop or any MCP client can
ask them questions. Authenticated with an Agent Builder API key (Authorization: Bearer <key>)."""

from typing import Optional

from mcp.server.fastmcp import Context, FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from sqlmodel import Session, select

from .db import engine
from .models import Agent, Conversation
from .services import publishing

mcp = FastMCP(
    "agent-builder",
    instructions="Ask the user's Agent Builder agents questions. Call list_agents first, then ask_agent.",
    stateless_http=True,
    json_response=True,
    streamable_http_path="/",
    # Access is controlled by the API key; DNS-rebinding protection would reject non-localhost hosts.
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)


def _key(ctx: Context):
    request = ctx.request_context.request
    return publishing.verify(publishing.bearer(request), None, None)


@mcp.tool()
async def list_agents(ctx: Context) -> list[dict]:
    """List the agents this key can use, with their descriptions."""
    key = _key(ctx)
    with Session(engine) as s:
        q = select(Agent) if not key.agent_id else select(Agent).where(Agent.id == key.agent_id)
        return [{"id": a.id, "name": a.name, "description": a.description} for a in s.exec(q).all()]


@mcp.tool()
async def ask_agent(agent: str, message: str, ctx: Context, conversation_id: Optional[str] = None) -> dict:
    """Send a message to an agent (by id or exact name) and get its answer. Pass the returned conversation_id to continue the conversation."""
    from .agents.runner import run_agent

    key = _key(ctx)
    with Session(engine) as s:
        a = s.get(Agent, agent) or s.exec(select(Agent).where(Agent.name == agent)).first()
        if not a:
            raise ValueError(f"No agent named or with id {agent!r}. Call list_agents.")
        if key.agent_id and key.agent_id != a.id:
            raise ValueError("This key is not allowed to use that agent")
        if conversation_id:
            conv = s.get(Conversation, conversation_id)
            if not conv or conv.agent_id != a.id:
                raise ValueError("Unknown conversation_id for this agent")
        else:
            conv = Conversation(agent_id=a.id, title=message[:60], channel="mcp")
            s.add(conv)
            s.commit()
            s.refresh(conv)
        agent_id, conv_id = a.id, conv.id
    from .main import app as main_app  # imported here: main imports this module

    checkpointer = main_app.state.checkpointer
    result = await run_agent(agent_id, message, "mcp", checkpointer=checkpointer, thread_id=conv_id)
    if result["error"]:
        raise ValueError(result["error"])
    return {"answer": result["output"], "structured": result["structured"], "conversation_id": conv_id, "run_id": result["run_id"]}
