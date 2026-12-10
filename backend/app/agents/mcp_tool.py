"""MCP (Model Context Protocol) servers as tool sources.

A library Tool of type "mcp" describes one MCP server. Its tools are discovered from the server and
optionally filtered to `enabled_tools`. During an agent run one session per server is kept open for the
whole run (via an AsyncExitStack), so stdio servers are spawned once per run, not once per call.
"""

import asyncio
import os
import logging
from contextlib import AsyncExitStack
from typing import Any

from langchain_core.tools import BaseTool
from langchain_mcp_adapters.sessions import create_session
from langchain_mcp_adapters.tools import load_mcp_tools

from ..models import McpConfig, Tool
from .http_tool import _sub_env

log = logging.getLogger(__name__)

CONNECT_TIMEOUT = float(os.getenv("MCP_CONNECT_TIMEOUT", "60"))  # first `npx`/`uvx` run may need to download the server

# stdio servers only inherit a minimal env (HOME, PATH, ...). Forward certificate and proxy settings so servers
# (and `npx`/`uvx` downloading them) work behind TLS-inspecting corporate proxies.
_PASSTHROUGH_ENV = (
    "SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE", "NODE_EXTRA_CA_CERTS",
    "UV_NATIVE_TLS", "NPM_CONFIG_CAFILE",
    "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "no_proxy",
)


def build_connection(cfg: McpConfig) -> dict[str, Any]:
    if cfg.transport == "stdio":
        if not cfg.command.strip():
            raise ValueError("A command is required for stdio MCP servers")
        env = {k: os.environ[k] for k in _PASSTHROUGH_ENV if os.environ.get(k)}
        env.update({k: _sub_env(v) for k, v in cfg.env.items()})  # server-specific values win
        conn: dict[str, Any] = {
            "transport": "stdio",
            "command": _sub_env(cfg.command.strip()),
            "args": [_sub_env(a) for a in cfg.args],
        }
        if env:
            conn["env"] = env
        return conn
    if not cfg.url.strip():
        raise ValueError("A URL is required for HTTP/SSE MCP servers")
    from ..services.security import check_url

    check_url(_sub_env(cfg.url.strip()), "MCP connection")
    conn = {"transport": cfg.transport, "url": _sub_env(cfg.url.strip())}
    if cfg.headers:
        conn["headers"] = {k: _sub_env(v) for k, v in cfg.headers.items()}
    return conn


async def discover_tools(cfg: McpConfig) -> list[dict]:
    """Connect to the server once and list its tools (name, description, input schema)."""

    async def _list():
        async with create_session(build_connection(cfg)) as session:
            await session.initialize()
            result = await session.list_tools()
            return [{"name": t.name, "description": t.description or "", "input_schema": t.inputSchema or {}} for t in result.tools]

    return await asyncio.wait_for(_list(), CONNECT_TIMEOUT)


async def open_mcp_tools(t: Tool, stack: AsyncExitStack) -> list[BaseTool]:
    """Open a session that lives as long as `stack` and return the server's (filtered) tools."""
    cfg = McpConfig.model_validate(t.config)
    # asyncio.timeout (not wait_for) keeps the session's anyio scopes in the current task.
    async with asyncio.timeout(CONNECT_TIMEOUT):
        session = await stack.enter_async_context(create_session(build_connection(cfg)))
        await session.initialize()
    tools = await load_mcp_tools(session, server_name=t.name)
    if cfg.enabled_tools:
        allowed = set(cfg.enabled_tools)
        tools = [x for x in tools if x.name in allowed]
    return tools


async def call_mcp_tool(cfg: McpConfig, tool_name: str, args: dict[str, Any]) -> str:
    """One-off call (used by the Test button)."""

    async def _call():
        async with create_session(build_connection(cfg)) as session:
            await session.initialize()
            result = await session.call_tool(tool_name, args)
            parts = []
            for block in result.content:
                text = getattr(block, "text", None)
                parts.append(text if text is not None else block.model_dump_json())
            prefix = "ERROR: " if result.isError else ""
            return prefix + "\n".join(parts)

    return await asyncio.wait_for(_call(), CONNECT_TIMEOUT)
