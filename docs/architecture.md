# Architecture

## Overview

```
┌─────────────────────────┐   REST + SSE   ┌──────────────────────────────────────────────┐
│ Next.js 16 frontend     │ ─────────────▶ │ FastAPI backend                              │
│ (client components,     │                │                                              │
│  Tailwind)              │ ◀───────────── │  routers ─▶ services / agents (LangGraph)    │
└─────────────────────────┘                │      │              │            │            │
                                           │      ▼              ▼            ▼            │
                                           │  app.db (SQLite)  checkpoints.db  LLM APIs   │
                                           │  + FTS5 index     (LangGraph)     MCP servers│
                                           │  uploads/                         HTTP APIs  │
                                           └──────────────────────────────────────────────┘
```

| Layer | Tech |
|---|---|
| Frontend | Next.js 16 (App Router), React 19, Tailwind 4, `react-markdown`, `lucide-react` |
| API | FastAPI, Pydantic, SQLModel |
| Agent runtime | LangChain 1.x `create_agent` (a LangGraph graph), `langchain-anthropic`, `langchain-openai`, `langchain-mcp-adapters` |
| Storage | SQLite (`app.db`) with FTS5; LangGraph `AsyncSqliteSaver` (`checkpoints.db`); files on disk |

No external services are required other than the model provider(s).

## Repository layout

```
AgentBuilder/
├── dev.sh                       start backend + frontend
├── docs/                        this documentation
├── backend/
│   ├── pyproject.toml           dependencies (managed with uv)
│   ├── .env.example
│   └── app/
│       ├── main.py              FastAPI app, lifespan (DB init, built-in tool seeding, checkpointer)
│       ├── config.py            settings read from .env
│       ├── db.py                SQLite engine, pragmas, FTS5 table
│       ├── models.py            SQLModel tables + request schemas
│       ├── routers/
│       │   ├── knowledge.py     knowledge bases, sources, search
│       │   ├── library.py       tools (built-in / HTTP / MCP) and skills
│       │   ├── agents.py        agents, conversations, chat (SSE)
│       │   ├── plugins.py       plugin install / update / enable / uninstall / export
│       │   ├── builder.py       Builder Assistant chat, resume (approvals), conversations
│       │   └── common.py        get_or_404, reference cleanup on delete
│       ├── services/
│       │   ├── knowledge.py     text extraction, chunking, indexing, BM25 search
│       │   ├── plugins.py       plugin manifest schema, preview, install, export
│       │   └── plugin_folder.py folder / Claude Code plugin <-> manifest, zip, git
│       └── agents/
│           ├── builder.py       assembles an agent graph from its config
│           ├── llm.py           provider → chat model factory
│           ├── builtin_tools.py calculator, datetime, fetch_webpage
│           ├── http_tool.py     HTTP tool → LangChain tool; ${ENV} substitution
│           ├── mcp_tool.py      MCP connection, discovery, session-scoped tools
│           ├── builder_assistant.py  Builder Assistant agent: library tools + approval middleware
│           └── streaming.py     SSE event loop shared by all chats
└── frontend/
    └── src/
        ├── lib/api.ts           typed API client + SSE stream parser
        ├── components/          ui.tsx (primitives), Sidebar, AgentForm, McpServer
        └── app/
            ├── page.tsx                     agents list
            ├── agents/new, agents/[id]      create, chat (view.tsx), edit
            ├── knowledge, knowledge/[id]    KB list and detail
            ├── skills, tools                libraries
```

Dynamic routes (`[id]`) use a server `page.tsx` that wraps a client `view.tsx` in `<Suspense>`, as required by
Next.js 16 for components that read URL params.

## Data model (`app.db`)

```
KnowledgeBase 1 ── * KnowledgeSource            kb_chunks (FTS5 virtual table)
  id, name, description    id, kb_id, type,      content, kb_id, source_id, source_name
                           name, uri, status,
                           error, chunk_count

Tool                                   Skill
  id, name, description,                 id, name, description,
  type: builtin | http | mcp,            type: instructions | subagent,
  builtin_key, config (JSON)             instructions, provider, model,
                                         tool_ids[], kb_ids[]

Plugin
  id, name, version, description, author, enabled,
  requires_env[], contents{}, source, format, root_dir, installed_at

Agent                                  Conversation
  id, name, description, system_prompt,  id, agent_id, title, created_at, updated_at
  provider, model,
  kb_ids[], skill_ids[], tool_ids[]
```

- References between items are stored as JSON id lists. Deleting a KB/tool/skill removes its id from every agent and
  skill that referenced it (`routers/common.py::remove_references`).
- Built-in tools are seeded on startup with stable ids `builtin_<key>`.
- `Tool.config` shapes:
  - **http** — `{method, url, headers, params: [{name, type, description, required, location}]}`
  - **mcp** — `{transport, command, args, env, url, headers, enabled_tools, discovered: [{name, description, input_schema}], error}`
- `KnowledgeBase`, `Tool`, `Skill` and `Agent` have a nullable `plugin_id` (set for items a plugin installed).
  `db._migrate()` adds such columns to databases created by older versions.
- Message history is **not** in `app.db`; it lives in `checkpoints.db`, keyed by `thread_id = conversation.id`.

## Plugins

Folder plugins are converted to and from the same manifest by `services/plugin_folder.py`: `load_folder` reads
Agent Builder and Claude Code layouts (frontmatter via PyYAML with a lenient fallback, Claude model aliases, MCP
`${CLAUDE_PLUGIN_ROOT}` → placeholder), `manifest_to_files` renders a folder, plus safe zip extraction and shallow git
clone. On install a folder plugin's files are copied to `DATA_DIR/plugins/<name>-<id>/` (`Plugin.root_dir`), and the
placeholder is replaced with that path. Uploads, downloads and clones are staged in `DATA_DIR/plugin-staging/` and
deleted after use.

`services/plugins.py` holds the manifest schema (`PluginManifest`, validated with Pydantic including ref checks),
`preview`, `install` (single transaction; uploaded files are cleaned up on failure), `export` (dependency closure,
secret detection) and `disabled_plugin_ids`. `routers/plugins.py` adds loading from file/URL/example, update
(`_relink` re-points user agents/skills to same-named items of the new version, then the old version is uninstalled),
and background work after install (indexing sources, MCP discovery).

Disabled plugins are enforced in `builder.py`: their tools, KBs and skills are filtered out when any agent is built,
and the chat route rejects agents that belong to a disabled plugin.

## Builder Assistant

`agents/builder_assistant.py` builds a second LangGraph agent (`create_agent`) whose tools read the library
(`list_library`, `get_details`) and change it (`create_skill`, `update_skill`, `create_agent`, `update_agent`,
`create_knowledge_base`, `create_http_tool`, `create_mcp_server`, `create_plugin`). A `HumanInTheLoopMiddleware` is configured to interrupt on every
changing tool: the graph pauses *before* the tool runs, the interrupt is streamed to the UI as an `approval` event,
and `POST /api/builder/resume` continues the same thread with `Command(resume={"decisions": [...]})`
(approve / edit args / reject with a reason). State lives in the same SQLite checkpointer, so a pending approval
survives restarts and is returned with the conversation history.

`create_plugin` reuses the plugin exporter and `manifest_to_files` to write a plugin folder to `PLUGIN_WORKSPACE`.
`agents/streaming.py` holds the SSE loop shared by agent chats and the Builder Assistant. The frontend uses one
`components/Chat.tsx` for both, with the approval card enabled when the backend supports `resume`.
`components/BuilderPanel.tsx` wraps the main content (`BuilderShell` in the root layout): it provides
`useBuilderPanel().open({page})` for the page buttons, keeps the panel's chat mounted across navigation, and
`useLibraryChanged(reload)` lets list pages refresh when the chat dispatches a `library-changed` event after a
successful create/update.

## Knowledge ingestion & retrieval

```
upload / URL / text ─▶ KnowledgeSource(status=processing) ─▶ BackgroundTask: process_source
                                                                │
          extract_file_text / fetch_url_text  ◀─────────────────┘
          (pypdf, python-docx, BeautifulSoup, csv/json formatting)
                     │
          chunk_text (≈1200 chars, 200 overlap, paragraph-aware)
                     │
          index_chunks → INSERT INTO kb_chunks   ──▶ status=ready, chunk_count
```

`search(kb_ids, query, k)` tokenises the query, drops stop-words, builds an FTS5 `OR` query, filters by `kb_id`, and
orders by `bm25()`. It is the single seam to replace for semantic/vector search ([extending](extending.md#switch-to-semantic-search)).

## Agent assembly (`agents/builder.py`)

`build_agent_graph(agent, ctx)` runs **per chat message**, so edits to an agent or its library items apply
immediately.

1. **Model** — `llm.get_chat_model(provider, model)`:
   - Anthropic: `ChatAnthropic(max_tokens=32000, streaming, output_config={"effort": ANTHROPIC_EFFORT})`; for supported
     Claude models also the `server-side-fallback-2026-07-01` beta with `fallbacks="default"`.
   - OpenAI: `ChatOpenAI(streaming=True)`.
2. **Tools**, in order:
   | Source | Tool(s) |
   |---|---|
   | selected tools — built-in | copy of the built-in tool |
   | selected tools — HTTP | `StructuredTool` with a Pydantic args model generated from `params` |
   | selected tools — MCP | tools loaded from a session opened on `ctx.stack`, filtered by `enabled_tools` |
   | each KB | `search_kb_<slug>(query, top_k)` |
   | instruction skills (if any) | one `load_skill(skill_name)` |
   | each sub-agent skill | `delegate_to_<slug>(task)` wrapping a nested `create_agent` graph |
3. **Name de-duplication** — clashing MCP tools get `<server>__` prefixed; anything else gets `_2`, `_3`.
4. **System prompt** — concatenation of:
   1. the agent's instructions (or *"You are {name}, a helpful AI assistant."*),
   2. `## Your role` — the description,
   3. `## Knowledge bases` — names/descriptions + "search before answering, cite sources, say when nothing is found",
   4. `## Skills` — instruction-skill names/descriptions + "call load_skill first",
   5. `## Specialist sub-agents` — sub-agent names/descriptions.
5. `create_agent(model, tools, system_prompt, checkpointer, name="main_agent")`.

`BuildContext` carries the DB session, the `AsyncExitStack` that owns MCP sessions, non-fatal `warnings`, and a
per-run cache so an MCP server used by both the agent and a sub-agent is connected only once.

## Chat request flow

```
POST /api/agents/{id}/chat {message, conversation_id?}
  │ validate agent, check provider key (fails fast with 400)
  │ create Conversation if new
  ▼
StreamingResponse(stream())                       ── inside the streaming task ──
  event: conversation {id}
  async with AsyncExitStack() as stack:           MCP sessions open here …
      graph = build_agent_graph(...)
      event: warning {message}   (per unavailable MCP server)
      graph.astream(stream_mode=["messages","updates"], thread_id=conversation.id)
         messages → event: token {text}           (main agent only, not sub-agents)
         updates  → event: tool_call {id,name,args}
                    event: tool_result {tool_call_id,name,content}   (truncated to 4k chars)
                                                  … and close here
  event: error {message}   (on failure)
  event: done {}
```

The graph is built *inside* the streaming generator because MCP client sessions use anyio task scopes that must be
opened and closed in the same task, and must stay open for the whole run.

Token filtering: only chunks whose metadata `lc_agent_name` is `main_agent` and whose checkpoint namespace is top-level
are streamed, so a sub-agent's text doesn't leak into the main reply.

Conversation memory: LangGraph's checkpointer stores the full state after each step under `thread_id`. On the next
message only the new user message is sent; history is loaded from the checkpoint. `GET /conversations/{id}/messages`
reads the latest checkpoint and converts it to a UI transcript (`serialize_messages`).

## Frontend

- All pages are client components that call the API through `src/lib/api.ts`.
- `streamChat()` POSTs to the chat endpoint and parses the SSE stream from `fetch`'s body reader (EventSource can't
  POST).
- The chat view groups the flat transcript into turns: a user message, then an assistant turn made of ordered
  *parts* (text segments and tool calls with their results).

## TLS / certificates

`app/main.py` calls `truststore.inject_into_ssl()` before any HTTP client is created (unless
`USE_SYSTEM_CERTS=false`). Every Python TLS connection — URL ingestion, `fetch_webpage`, HTTP tools, remote MCP
servers, and the Anthropic/OpenAI SDKs — is then verified against the OS trust store, so TLS-inspecting proxies and
internal CAs trusted by the machine work without extra configuration. Local (stdio) MCP server processes are not
Python-in-process; `mcp_tool.build_connection` forwards certificate/proxy environment variables to them instead.

## Platform features (overview)

| Feature | Backend | Notes |
|---|---|---|
| Traces & cost | `services/tracing.py` (`Tracer`, a LangChain callback), `routers/runs.py` | One `Run` row per run, with steps; `run_events` attaches the tracer and emits a `run` SSE event. |
| Versions | `services/versions.py` | Snapshot on every real change (UI, Builder, plugin install, restore). |
| Evals | `services/evals.py`, `routers/evals.py`, `agents/runner.py` | `run_agent()` runs an agent once with tracing; also used by the API, triggers, MCP, Slack and workflows. |
| Guardrails | `agents/guardrails.py` | LangChain middleware: `HumanInTheLoopMiddleware`, `PIIMiddleware`, call-limit middleware, custom `TopicBlocker`. |
| Memory / structured output | `agents/memory.py`; `ProviderStrategy` in `builder.py` | Native structured output (no forced tool calls). |
| Semantic search | `services/embeddings.py` (model2vec), `kb_vectors` table | Hybrid BM25 + cosine with reciprocal-rank fusion; backfill at startup. |
| Crawl / refresh / connectors | `services/knowledge.py`, `services/connectors.py`, `services/scheduler.py` | Scheduler loop (1 min) runs knowledge refresh and triggers. |
| Publishing | `services/publishing.py` (keys), `routers/public.py` (`/v1`), `mcp_server.py` (FastMCP at `/mcp`), `static/widget.js`, `services/triggers.py` (croniter) | `_PublicCors` middleware allows any origin on `/v1` and `/widget.js`. |
| Slack | `services/slack.py` | Signature-checked events, thread = conversation. |
| Workflows | `services/workflows.py` (validation + compile to `StateGraph`), `routers/workflows.py` | Frontend: React Flow (`@xyflow/react`). |
| Sign-in, secrets, network | `services/security.py`, `routers/admin.py`, `require_login` middleware in `main.py` | Secrets are Fernet-encrypted and exposed as env vars; `check_url()` is called before every outbound request. |

## Security notes (current state)

See [security-and-admin.md](security-and-admin.md):
- sign-in with roles, which is off until the first admin is created;
- encrypted secrets;
- an outbound allow-list, with an optional block on private addresses;
- API keys with per-key agent scope, allowed origins and rate limits.

Remaining caveats:
- MCP stdio servers run with the backend's OS permissions.
- Everyone with access shares one library; there are no per-user workspaces.
- Serve over HTTPS when exposed.
