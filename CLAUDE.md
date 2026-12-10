# Agent Builder

A web app for building AI agents from a shared library of knowledge bases, skills and tools, then chatting with them,
testing them, publishing them (API, widget, MCP, Slack, triggers) and chaining them in visual workflows.

- **Backend:** FastAPI + LangChain 1.x / LangGraph (`backend/`, Python 3.13, managed with **uv**).
- **Frontend:** Next.js 16 App Router + React 19 + Tailwind 4 (`frontend/`).
- **Storage:** SQLite, local files under `backend/data/` (git-ignored).
- **User docs:** `docs/` (start with `README.md`). Keep them updated when behaviour changes.

## Commands

```bash
./scripts/bootstrap.sh                          # first-time setup on a new machine (deps + .env files)
./dev.sh                                        # backend :8000 (auto-reload) + frontend :3000

cd backend && uv run python tests/run_all.py    # ALL backend tests (~2 min, no API keys or network needed)
cd backend && uv run python tests/run_all.py phase2 plugin   # only suites whose name contains these words
cd backend && uv run python -c "import app.main"             # fast import/syntax check

cd frontend && npx tsc --noEmit && npm run lint && npm run build   # all must be clean before you're done
```

The user usually has `./dev.sh` running. Don't kill their servers on :8000/:3000. For your own throwaway servers,
use other ports and a separate `DATA_DIR`, as the tests do. The backend auto-reloads on `.py` changes, but **`.env`
is read only at startup**.

## Layout

```
backend/app/
  main.py            app, lifespan (DB init + migrations, secrets→env, embeddings backfill, scheduler, MCP session
                     manager, checkpointer), middleware: _PublicCors (/v1, /widget.js, /mcp) and require_login (roles)
  config.py          settings from backend/.env (loaded first; truststore injected in main.py before any HTTP client)
  db.py              engine, init_db, _migrate() (ADD COLUMN list for existing DBs), FTS5 kb_chunks + kb_vectors tables
  models.py          all SQLModel tables + request schemas
  mcp_server.py      agents exposed as an MCP server (FastMCP, mounted at /mcp)
  agents/
    builder.py       build_agent_graph(): turns an Agent row into a LangGraph agent (tools, KB search, skills,
                     sub-agents, memory, guardrail middleware, structured output); serialize_messages()
    llm.py           provider factory (Anthropic/OpenAI), connectivity check, describe_model_error()
    streaming.py     run_events(): shared SSE loop (token/tool_call/tool_result/approval/structured/run events)
    runner.py        run_agent(): one-shot run with tracing (evals, /v1 API, triggers, MCP, Slack, workflows)
    guardrails.py    approvals (HumanInTheLoopMiddleware), PII, call limits, TopicBlocker
    builder_assistant.py   "Build with AI" agent + its tools (every mutating tool is approval-gated)
    memory.py  http_tool.py  mcp_tool.py  builtin_tools.py
  services/
    knowledge.py     extract → chunk → index (FTS5 + vectors), hybrid search (BM25 + embeddings, RRF), crawl, refresh
    embeddings.py    local model2vec model (lazy, EMBEDDINGS=off to disable)
    tracing.py       Tracer (LangChain callback) → Run rows; prices/cost
    plugins.py  plugin_folder.py     JSON + folder (Claude Code compatible) plugins
    evals.py  versions.py  workflows.py  triggers.py  scheduler.py  publishing.py  security.py  connectors.py  slack.py
  routers/           one file per area: agents, knowledge, library (tools+skills), plugins, builder, runs, evals,
                     publish (keys, triggers), public (/v1, webhooks, slack, widget.js), workflows, admin (auth, users,
                     secrets, settings)
  static/widget.js   embeddable chat widget (vanilla JS, shadow DOM)
backend/tests/       suites + fakemodel.py (scripted chat model) + fixtures; run_all.py starts helper servers
frontend/src/
  lib/api.ts         typed API client: ALL backend calls go through here (adds the session token, SSE parsing)
  components/        ui.tsx (primitives), Chat.tsx (shared chat incl. approval cards), BuilderPanel.tsx (side panel +
                     useLibraryChanged), AgentForm, GuardrailsEditor, AdvancedSettings, AuthGate, TraceView, workflow/…
  app/               routes; dynamic routes are page.tsx (server, <Suspense>) + view.tsx (client)
examples/plugins/    bundled example plugins (folder format)
docs/                user + developer documentation
```

## Conventions

- **Data access:** routes use `Depends(get_session)`; that session is `expire_on_commit=False`, so returned objects
  keep their fields. Background code uses `Session(engine)`.
- **JSON columns** (`list`/`dict` with `sa_column=Column(JSON)`): never mutate in place. Copy, change, then reassign
  (`opts = dict(src.options)`), otherwise SQLAlchemy doesn't save the change.
- **New column on an existing table:** add it to the model **and** to `_ADDED_COLUMNS` in `db.py`. `create_all()`
  never alters existing tables, and the user has a real database.
- **New router:** include it in `main.py`. Admin-only routes go under `/api/users|secrets|settings`; check viewer
  permissions in `require_login`.
- **Outbound HTTP** (tools, fetches, connectors, deliveries): call `services.security.check_url()` first (network
  policy).
- **Secrets:** tools reference them as `${NAME}`; resolved from env, which stored secrets are copied into. Never store
  or log literal keys.
- **Agent runs outside chat:** use `agents.runner.run_agent()` (it traces). Chat-style streaming uses
  `streaming.run_events()` with a `Tracer`.
- **Frontend:** client components (`"use client"`), `api.ts` for every request, `cn()` + the primitives in `ui.tsx`.
  New library-changing UI should call `useLibraryChanged(reload)` so the Builder side panel updates pages live.
- **Docs:** user-facing changes → update the relevant `docs/*.md` (and `docs/api.md` for endpoints).

## Gotchas (each cost real debugging time)

**Models and LangChain**
- **Default model `claude-opus-5-5`** rejects forced `tool_choice` (any/tool) and `thinking: disabled`. For structured
  output use `ProviderStrategy(schema)`, which becomes native `output_config.format`; never `ToolStrategy`. Don't send
  `temperature`.
- **`ChatAnthropic`:** in `llm.py` it sets `output_config.effort` and the server-side refusal fallback
  (`betas` + `fallbacks: "default"`).
- **LangGraph streaming:** `messages` mode yields full `AIMessage`s (not chunks) for non-streaming models, so accept
  both. Sub-agent tokens are filtered by `lc_agent_name` / checkpoint namespace.
- **HumanInTheLoopMiddleware:**
  - after an *edit* decision the ToolMessage starts with a notice, and the real result follows `"Tool response:"`;
  - after resume, LangGraph re-emits the paused tool_call, so the UI de-duplicates by id;
  - a waiting approval is read from `checkpointer.aget_tuple(...).pending_writes` (channel `__interrupt__`).
- **MCP sessions** use anyio scopes, so they must be opened and closed in the same task. That's why agent graphs are
  built *inside* the streaming generator (`AsyncExitStack`). Use `asyncio.timeout`, not `wait_for`, around entering
  them.

**SQLite**
- Writing `kb_chunks`/`kb_vectors` uses a second connection. Never do it while a Session holds an uncommitted write:
  commit first, or it deadlocks (see `_uninstall` in `routers/plugins.py`).
- Vector inserts are `INSERT OR REPLACE`, because the startup backfill can race with new indexing.

**Network**
- The user's machine is behind a TLS-inspecting proxy (Cloudflare Gateway). `truststore.inject_into_ssl()` in
  `main.py` makes Python trust the OS keychain.
- **`api.openai.com` is blocked on that network**; Anthropic is reachable. `/api/providers/check` and the sidebar show
  this.
- `uv`/`npm` work, and Hugging Face downloads work.

**Frontend (Next 16 and libraries)**
- **Read `frontend/AGENTS.md`.** Next.js 16 differs from older versions; its docs are in
  `frontend/node_modules/next/dist/docs/`.
- **`useParams`/`usePathname`** must render inside `<Suspense>` (hence the `page.tsx` + `view.tsx` split).
- **`@xyflow/react` is v13:** `onNodesChange`/`onEdgesChange` receive an iterable *Changeset* (use `Array.from(ch)`),
  not an array.
- **ESLint (React compiler rules)** forbids synchronous `setState` in effects and impure calls (`Date.now()`) during
  render.

**Shell**
- The shell is **macOS bash 3.2**: avoid complex `$(...)` with heredocs. Write scripts to files when commands get
  long.

## Testing approach

- **Backend:** `backend/tests/*_test.py` patch `get_chat_model` with `fakemodel.Fake` (a scripted model that reports
  token usage, so cost is exercised). Each suite uses its own `DATA_DIR` under `$AB_TEST_TMP`, so your real data is
  never touched. Add a suite (and register it in `run_all.py`'s `SUITES`) for new features.
- **UI:** verify in a real browser. Playwright works with the installed Chrome:
  `uv run --with playwright python script.py` using `p.chromium.launch(channel="chrome")`.
  - For an isolated copy, run the backend on another port with a fake model, and build a copy of the frontend with
    `NEXT_PUBLIC_API_URL` pointing at it.
  - Copy `node_modules` with `cp -cR` (APFS clone); Turbopack rejects a symlinked `node_modules`.
- **Real models:** not yet exercised end to end. Once a working Anthropic key exists, run one real Builder → agent →
  eval flow.

## Open items / ideas
- A storage abstraction (repository layer) before any move to MongoDB/Postgres. Today ~290 ORM calls across 29 files
  use SQLModel directly, plus SQLite FTS5 (`knowledge.py`, `db.py`) and `AsyncSqliteSaver` (`main.py`).
- Slack/Notion/Confluence are tested against local mocks only.
