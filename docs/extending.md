# Extending Agent Builder

Common changes and exactly where to make them. Read [architecture.md](architecture.md) first for the big picture.

## Add a built-in tool

Built-in tools are plain LangChain tools in `backend/app/agents/builtin_tools.py`. They are seeded into the tool
library on startup (id `builtin_<key>`) and appear under **Tools → Built-in**.

1. Write the tool. The docstring becomes the description the model reads; type hints become its input schema.

   ```python
   import os
   import httpx
   from langchain_core.tools import tool

   @tool
   def web_search(query: str, max_results: int = 5) -> str:
       """Search the web for current information. Returns title, URL and snippet for each result.
       Use for recent events or anything not covered by the knowledge base."""
       key = os.getenv("TAVILY_API_KEY")
       if not key:
           return "Error: TAVILY_API_KEY is not set in backend/.env"
       r = httpx.post(
           "https://api.tavily.com/search",
           headers={"Authorization": f"Bearer {key}"},
           json={"query": query, "max_results": max_results},
           timeout=30,
       )
       r.raise_for_status()
       return "\n\n".join(f"{x['title']}\n{x['url']}\n{x.get('content', '')}" for x in r.json()["results"])
   ```

2. Register it in the two dicts at the bottom of the file:

   ```python
   BUILTIN_TOOLS = {..., "web_search": web_search}
   BUILTIN_META = {..., "web_search": ("Web search", "Search the web via Tavily.")}
   ```

3. Add any secret to `backend/.env` and restart the backend.

Guidelines:
- **Return strings**, and return errors as text (`"Error: …"`) rather than raising, so the model can recover.
- Keep output bounded — truncate large results (see `MAX_TOOL_OUTPUT`).
- Prefer `async def` + `httpx.AsyncClient` for slow I/O; sync tools are run in a thread pool automatically.
- Don't rename or remove a key once agents use it — stored agents reference `builtin_<key>`.

## Add a model provider

`backend/app/agents/llm.py::get_chat_model` maps a provider name to a LangChain chat model.

1. `uv add langchain-<provider>` (e.g. `langchain-google-genai`).
2. Add a branch in `get_chat_model` returning the chat model with `streaming=True`.
3. `config.py`: add a default model to `DEFAULT_MODELS` and the key check to `provider_status()`.
4. `models.py`: extend `Provider = Literal["anthropic", "openai", ...]`.
5. Frontend: add the option to the provider `<Select>` in `components/AgentForm.tsx` and `app/skills/page.tsx`, the
   label in `components/Sidebar.tsx`, and the `Provider` type in `lib/api.ts`.

The model must support tool calling (`bind_tools`).

## Support another file type for knowledge bases

`backend/app/services/knowledge.py`:
1. Add the extension to `SUPPORTED_EXTENSIONS`.
2. Add a branch to `extract_file_text(path)` that returns plain text (e.g. `.pptx` via `python-pptx`, `.xlsx` via
   `openpyxl`).
3. Frontend: add it to `ACCEPT` in `app/knowledge/[id]/view.tsx` and the hint text.

## Switch to semantic search

Retrieval is isolated in two functions in `services/knowledge.py`:

| Function | Today | Replace with |
|---|---|---|
| `index_chunks(kb_id, source_id, source_name, chunks)` | inserts into FTS5 `kb_chunks` | also embed each chunk and store vectors (e.g. `sqlite-vec`, Chroma, LanceDB) |
| `search(kb_ids, query, k)` | FTS5 `MATCH` + `bm25()` | embed the query, nearest-neighbour search filtered by `kb_id` |
| `delete_source_chunks`, `delete_kb_chunks` | delete from FTS5 | also delete vectors |

Keep the return shape of `search` (`[{content, source, score, kb_id, source_id}]`) and nothing else needs to change.
A hybrid (BM25 + vector, merged by reciprocal rank) usually beats either alone. Existing sources must be re-indexed
(↻) after switching.

## Add a new tool type

Example: a "SQL query" tool type.

1. **Model** — `models.py`: document the `config` shape on `Tool`; add a request schema (like `McpToolIn`).
2. **Runtime** — new module in `agents/` that turns a `Tool` row into one or more LangChain `BaseTool`s.
3. **Builder** — `agents/builder.py::build_library_tools`: add an `elif t.type == "<type>"` branch. Anything that
   needs a live connection for the whole run should be entered on `ctx.stack` (see the MCP branch).
4. **API** — `routers/library.py`: create/update endpoints, and a branch in `test_tool` and `_tool_out`.
5. **Frontend** — `lib/api.ts` types and calls; a form component (see `components/McpServer.tsx`); a section and card
   branch in `app/tools/page.tsx`; a badge in `components/AgentForm.tsx`.

## Change how agents are prompted

`agents/builder.py::build_system_prompt` composes the system prompt from the agent's instructions, description, and
the selected KBs/skills/sub-agents. Edit the section texts there to change default behaviour for every agent (e.g. a
stricter citation rule). Per-agent behaviour belongs in the agent's own *Instructions* field.

## Change agent limits and model settings

| Setting | Where |
|---|---|
| Max steps per message | `MAX_AGENT_STEPS` in `.env` |
| Claude effort, max output tokens | `agents/llm.py` (`ANTHROPIC_EFFORT`, `max_tokens`) |
| Sub-agent step limit | `recursion_limit` in `builder.py::build_subagent_tool` (30) |
| KB chunk size / overlap | `CHUNK_SIZE`, `CHUNK_OVERLAP` in `services/knowledge.py` (re-index after changing) |
| Tool output truncation | `MAX_TOOL_OUTPUT` (built-ins), `MAX_RESPONSE_CHARS` (HTTP), `MAX_TOOL_RESULT_PREVIEW` (SSE preview) |

## Development workflow

```bash
# backend
cd backend
uv run uvicorn app.main:app --reload --port 8000
uv run python -c "import app.main"          # quick import check

# frontend
cd frontend
npm run dev
npx tsc --noEmit && npm run lint && npm run build
```

Testing an agent without spending tokens: substitute a scripted chat model. Patch `app.agents.builder.get_chat_model`
(and `app.routers.agents.get_chat_model`, which checks the key up front) with a function returning a
`BaseChatModel` subclass whose `bind_tools` returns `self` and whose `_generate` returns a scripted sequence of
`AIMessage`s (with `tool_calls` for tool steps), then drive the API with `fastapi.testclient.TestClient`.

### Next.js 16 notes
This project uses Next.js 16, which differs from older versions. Its own docs are bundled at
`frontend/node_modules/next/dist/docs/`. In particular, client components on dynamic routes that read URL params
(`useParams`) must render inside `<Suspense>` — hence the `page.tsx` + `view.tsx` split.
