import os

from . import config as _config  # noqa: F401  (loads backend/.env; creates no HTTP clients)

# Verify TLS with the OS trust store (macOS Keychain / Windows cert store) instead of Python's bundled list,
# so corporate TLS-inspection proxies (Zscaler, Cloudflare Gateway, Netskope, ...) and internal CAs that the
# machine already trusts work for URL sources, tools, MCP servers and model APIs. Must run before any HTTP client
# is created. Set USE_SYSTEM_CERTS=false to opt out.
if os.getenv("USE_SYSTEM_CERTS", "true").lower() == "true":
    import truststore

    truststore.inject_into_ssl()

import logging  # noqa: E402
from contextlib import asynccontextmanager  # noqa: E402

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from sqlmodel import Session

from .config import CHECKPOINT_DB_PATH, CORS_ORIGINS, DEFAULT_MODELS, DEFAULT_PROVIDER, provider_status
from .db import engine, init_db
from .mcp_server import mcp
from .routers import admin, agents, builder, evals, knowledge, library, plugins, public, publish, runs, workflows

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    from .services.security import load_secrets_into_env

    load_secrets_into_env()
    from .services.tracing import mark_stale_runs

    mark_stale_runs()
    with Session(engine) as session:
        library.seed_builtin_tools(session)
    import asyncio

    from .services import knowledge, scheduler

    # Give existing knowledge semantic search, then keep URL sources fresh — both off the request path.
    asyncio.get_running_loop().run_in_executor(None, knowledge.backfill_embeddings)

    async def refresh_knowledge():
        await asyncio.to_thread(knowledge.refresh_due_sources)

    scheduler.register("knowledge-refresh", refresh_knowledge)
    app.state.scheduler = scheduler.start()
    from .services import triggers

    scheduler.register("triggers", triggers.run_due)
    async with AsyncSqliteSaver.from_conn_string(str(CHECKPOINT_DB_PATH)) as checkpointer, mcp.session_manager.run():
        await checkpointer.setup()
        app.state.checkpointer = checkpointer
        yield


app = FastAPI(title="Agent Builder API", version="0.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

app.include_router(knowledge.router)
app.include_router(library.tools_router)
app.include_router(library.skills_router)
app.include_router(agents.router)
app.include_router(plugins.router)
app.include_router(builder.router)
app.include_router(runs.router)
app.include_router(evals.router)
app.include_router(admin.router)
app.include_router(publish.router)
app.include_router(workflows.router)
app.include_router(public.router)

# Agents as an MCP server at /mcp (Streamable HTTP). Accept both /mcp and /mcp/.
app.mount("/mcp", mcp.streamable_http_app())


class _PublicCors:
    """The public API and widget are called from other websites: allow any origin there (keys still enforce
    per-key origin lists). Also lets MCP clients use /mcp without a trailing slash."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope["path"]
        if path == "/mcp":
            scope = dict(scope, path="/mcp/", raw_path=b"/mcp/")
        if not (path.startswith("/v1/") or path == "/widget.js"):
            return await self.app(scope, receive, send)
        cors = [(b"access-control-allow-origin", b"*"), (b"access-control-allow-headers", b"authorization, content-type, x-api-key, x-agent-builder-widget"),
                (b"access-control-allow-methods", b"GET, POST, OPTIONS")]
        if scope["method"] == "OPTIONS":
            await send({"type": "http.response.start", "status": 204, "headers": cors})
            return await send({"type": "http.response.body", "body": b""})

        async def send_with_cors(message):
            if message["type"] == "http.response.start":
                headers = [h for h in message.get("headers", []) if h[0].lower() not in (b"access-control-allow-origin",)]
                message = dict(message, headers=headers + cors)
            await send(message)

        await self.app(scope, receive, send_with_cors)


# ---------------------------------------------------------------- login & roles

import re as _re  # noqa: E402

from fastapi import Request  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402

_OPEN = ("/api/health", "/api/auth/status", "/api/auth/login")
_ADMIN = ("/api/users", "/api/secrets", "/api/settings")
# what a viewer may do besides reading: chat, approve their own chats' tool calls, search knowledge, sign out
_VIEWER_POST = _re.compile(r"^/api/(agents/[^/]+/(chat|resume)|knowledge-bases/[^/]+/search|auth/logout)$")


@app.middleware("http")
async def require_login(request: Request, call_next):
    path = request.url.path
    if not path.startswith("/api/") or request.method == "OPTIONS":
        return await call_next(request)  # public API (/v1), widget, MCP, docs use API keys or are public
    from .services import security

    token = request.headers.get("authorization", "")[7:] if request.headers.get("authorization", "").lower().startswith("bearer ") else request.query_params.get("token", "")
    user = security.user_for_token(token) if token else None
    request.state.user = user
    if path in _OPEN or not security.auth_enabled():
        return await call_next(request)
    if path == "/api/users" and request.method == "POST" and security.users_count() == 0:
        return await call_next(request)
    if not user:
        return JSONResponse({"detail": "Please sign in"}, status_code=401)
    if path.startswith(_ADMIN) and user.role != "admin":
        return JSONResponse({"detail": "Only admins can do this"}, status_code=403)
    if user.role == "viewer" and request.method not in ("GET", "HEAD"):
        if not (_VIEWER_POST.match(path) or (request.method == "DELETE" and path.startswith("/api/conversations/"))):
            return JSONResponse({"detail": "Viewers can chat but not change agents or the library"}, status_code=403)
    return await call_next(request)


app.add_middleware(_PublicCors)


@app.get("/api/config")
def get_config():
    return {"providers": provider_status(), "default_models": DEFAULT_MODELS, "default_provider": DEFAULT_PROVIDER}


@app.get("/api/providers/check")
def check_providers(force: bool = False):
    """Is each provider configured AND reachable from this machine (keys valid, not blocked by the network)?"""
    from .agents.llm import check_provider

    return {p: check_provider(p, force=force) for p in ("anthropic", "openai")}


@app.get("/api/health")
def health():
    return {"ok": True}
