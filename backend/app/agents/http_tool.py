"""Turn a user-defined HTTP tool (stored in the library) into a LangChain tool."""

import json
import os
import re
from urllib.parse import quote
from typing import Any, Optional

import httpx
from langchain_core.tools import StructuredTool
from pydantic import Field, create_model

from ..models import HttpToolConfig, Tool

MAX_RESPONSE_CHARS = 12000
_TYPES = {"string": str, "number": float, "integer": int, "boolean": bool}
_ENV_RE = re.compile(r"\$\{([A-Z0-9_]+)\}")


def tool_slug(name: str, prefix: str = "") -> str:
    slug = re.sub(r"[^a-zA-Z0-9_]+", "_", name.strip().lower()).strip("_") or "tool"
    return f"{prefix}{slug}"[:60]


def _sub_env(value: str) -> str:
    """Allow secrets like `Bearer ${MY_API_KEY}` in headers/URLs, resolved from the backend environment."""
    return _ENV_RE.sub(lambda m: os.getenv(m.group(1), ""), value)


def missing_env(*values: str) -> list[str]:
    """${VAR} references that are not set (in Settings → Secrets or backend/.env)."""
    return sorted({m for v in values for m in _ENV_RE.findall(v or "") if not os.getenv(m)})


async def execute_http(cfg: HttpToolConfig, args: dict[str, Any]) -> str:
    missing = missing_env(cfg.url, *cfg.headers.values())
    if missing:
        return f"Error: this tool needs {', '.join(missing)}, which is not set. Add it under Settings → Secrets."
    url = _sub_env(cfg.url)
    headers = {k: _sub_env(v).strip() for k, v in cfg.headers.items()}
    query: dict[str, Any] = {}
    body: dict[str, Any] = {}
    for p in cfg.params:
        if p.name not in args or args[p.name] is None:
            continue
        value = args[p.name]
        if p.location == "path":
            url = url.replace("{" + p.name + "}", quote(str(value), safe=""))
        elif p.location == "header":
            headers[p.name] = str(value)
        elif p.location == "body":
            body[p.name] = value
        else:
            query[p.name] = value
    from ..services.security import check_url

    try:
        check_url(url, "HTTP tool call")
    except PermissionError as exc:
        return str(exc)
    try:
        async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
            resp = await client.request(cfg.method, url, params=query or None, json=body or None, headers=headers)
    except httpx.HTTPError as exc:
        return f"Request failed: {exc}"
    text = resp.text
    try:
        text = json.dumps(resp.json(), indent=2, ensure_ascii=False)
    except ValueError:
        pass
    if len(text) > MAX_RESPONSE_CHARS:
        text = text[:MAX_RESPONSE_CHARS] + "\n...[truncated]"
    return f"HTTP {resp.status_code}\n{text}"


def build_http_tool(t: Tool) -> StructuredTool:
    cfg = HttpToolConfig.model_validate(t.config)
    fields: dict[str, Any] = {}
    for p in cfg.params:
        py_type = _TYPES.get(p.type, str)
        if p.required:
            fields[p.name] = (py_type, Field(..., description=p.description))
        else:
            fields[p.name] = (Optional[py_type], Field(None, description=p.description))
    ArgsModel = create_model(f"{tool_slug(t.name)}_args", **fields)

    async def _run(**kwargs: Any) -> str:
        return await execute_http(cfg, kwargs)

    return StructuredTool.from_function(
        coroutine=_run,
        name=tool_slug(t.name),
        description=t.description or f"{cfg.method} {cfg.url}",
        args_schema=ArgsModel,
        metadata={"http_method": cfg.method},
    )
