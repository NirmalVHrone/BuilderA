# API reference

Base URL: `http://localhost:8000`. All bodies are JSON unless noted. Errors return a non-2xx status with
`{"detail": "<message>"}`. Interactive docs with schemas: **http://localhost:8000/docs**.

IDs are 12-character hex strings, except built-in tools (`builtin_calculator`, `builtin_current_datetime`,
`builtin_fetch_webpage`).

## System

| Method | Path | Description |
|---|---|---|
| GET | `/api/health` | `{"ok": true}` |
| GET | `/api/providers/check?force=` | Per provider: `{configured, reachable, error, model, model_available}` — a real request to the provider (cached 60 s). |
| GET | `/api/config` | Which providers have keys, default models, default provider. |

```json
// GET /api/config
{"providers": {"anthropic": true, "openai": false},
 "default_models": {"anthropic": "claude-opus-5-5", "openai": "gpt-5"},
 "default_provider": "anthropic"}
```

## Knowledge bases

| Method | Path | Body | Returns |
|---|---|---|---|
| GET | `/api/knowledge-bases` | — | list of KBs (with `source_count`, `chunk_count`, `processing`) |
| POST | `/api/knowledge-bases` | `{name, description}` | KB with `sources` |
| GET | `/api/knowledge-bases/{id}` | — | KB with `sources` |
| PUT | `/api/knowledge-bases/{id}` | `{name, description}` | KB |
| DELETE | `/api/knowledge-bases/{id}` | — | deletes KB, sources, chunks, files; removes it from agents/skills |
| POST | `/api/knowledge-bases/{id}/sources/files` | **multipart** `files` (repeatable) | list of sources (`status: "processing"`) |
| POST | `/api/knowledge-bases/{id}/sources/url` | `{url, name?}` | source |
| POST | `/api/knowledge-bases/{id}/sources/text` | `{name, text}` | source |
| POST | `/api/knowledge-bases/{id}/sources/{source_id}/reindex` | — | source (re-processing) |
| DELETE | `/api/knowledge-bases/{id}/sources/{source_id}` | — | `{ok}` |
| POST | `/api/knowledge-bases/{id}/search` | `{query, top_k?=5}` | `[{content, source, score, kb_id, source_id}]` |

Source object:
```json
{"id": "b602cf0b7257", "kb_id": "f7e4c9adeffb", "type": "file", "name": "travel.md",
 "uri": "…/uploads/f7e4c9adeffb/…_travel.md", "status": "ready", "error": "", "chunk_count": 3,
 "created_at": "2026-12-09T10:00:00Z"}
```
`status` is `processing` → `ready` | `error`; poll `GET /api/knowledge-bases/{id}` until no source is processing.

```bash
curl -F files=@handbook.pdf -F files=@faq.docx http://localhost:8000/api/knowledge-bases/$KB/sources/files
```

## Tools

| Method | Path | Body | Notes |
|---|---|---|---|
| GET | `/api/tools` | — | all tools; each has `args_schema` (built-in/HTTP) |
| GET | `/api/tools/{id}` | — | |
| POST | `/api/tools` | `{name, description, config: HttpToolConfig}` | create **HTTP** tool |
| PUT | `/api/tools/{id}` | same | update HTTP tool (400 for other types) |
| POST | `/api/tools/mcp` | `{name, description, config: McpConfig}` | create **MCP** server; connects and discovers tools |
| PUT | `/api/tools/mcp/{id}` | same | update MCP server; re-discovers |
| POST | `/api/tools/{id}/discover` | — | re-discover an MCP server's tools |
| DELETE | `/api/tools/{id}` | — | built-ins can't be deleted; removes it from agents/skills |
| POST | `/api/tools/{id}/test` | `{args, mcp_tool?}` | run the tool once → `{result}`; `mcp_tool` is required for MCP servers |

`HttpToolConfig`:
```json
{"method": "GET",
 "url": "https://jsonplaceholder.typicode.com/todos/{id}",
 "headers": {"Authorization": "Bearer ${MY_API_KEY}"},
 "params": [{"name": "id", "type": "integer", "description": "Todo id", "required": true, "location": "path"}]}
```
`method`: `GET|POST|PUT|PATCH|DELETE` · `type`: `string|number|integer|boolean` · `location`: `query|path|body|header`.

`McpConfig`:
```json
{"transport": "stdio",               // "stdio" | "streamable_http" | "sse"
 "command": "npx", "args": ["-y", "tavily-mcp"], "env": {"TAVILY_API_KEY": "${TAVILY_API_KEY}"},
 "url": "", "headers": {},
 "enabled_tools": []}                 // empty = all discovered tools
```
After create/update/discover the stored config also contains `discovered: [{name, description, input_schema}]` and
`error` (empty string when the connection succeeded).

```bash
curl -X POST localhost:8000/api/tools/$TOOL/test -H 'content-type: application/json' \
     -d '{"mcp_tool": "tavily-search", "args": {"query": "latest LangGraph release"}}'
```

## Skills

| Method | Path | Body |
|---|---|---|
| GET | `/api/skills` | — |
| POST | `/api/skills` | `SkillIn` |
| GET | `/api/skills/{id}` | — |
| PUT | `/api/skills/{id}` | `SkillIn` |
| DELETE | `/api/skills/{id}` | — (removes it from agents) |

`SkillIn`:
```json
{"name": "Research analyst", "description": "Use for questions that need several sources",
 "type": "subagent",                         // "instructions" | "subagent"
 "instructions": "You are a meticulous research analyst…",
 "provider": "", "model": "",                // subagent only; "" = inherit from the parent agent
 "tool_ids": ["builtin_fetch_webpage"], "kb_ids": []}   // subagent only
```

## Agents

| Method | Path | Body |
|---|---|---|
| GET | `/api/agents` | — |
| POST | `/api/agents` | `AgentIn` |
| GET | `/api/agents/{id}` | — |
| PUT | `/api/agents/{id}` | `AgentIn` |
| DELETE | `/api/agents/{id}` | — (also deletes its conversations and their history) |

`AgentIn`:
```json
{"name": "HR Bot", "description": "Answers HR policy questions",
 "system_prompt": "Be concise and cite the policy.",
 "provider": "anthropic", "model": "",       // "" = provider default
 "kb_ids": ["f7e4c9adeffb"], "skill_ids": [], "tool_ids": ["builtin_calculator"]}
```
Responses add `id`, `created_at`, `updated_at` and `effective_model`. Unknown ids in the lists → 400.

## Plugins

| Method | Path | Body | Returns |
|---|---|---|---|
| GET | `/api/plugins` | — | installed plugins (`requires_env` with `set` flags, `contents` counts) |
| GET | `/api/plugins/examples` | — | `[{id, name, description, version}]` from `examples/plugins/` |
| GET | `/api/plugins/{id}` | — | plugin + `items` (ids/names of everything it installed) |
| POST | `/api/plugins/upload` | **multipart** `file` (.zip of a plugin folder) | `{upload}` — staging id (kept 24 h) |
| POST | `/api/plugins/preview` | one source (below) | review summary: items, tool hosts/commands, `requires_env`, `warnings`, `notes`, `format`, `files`, `already_installed` |
| POST | `/api/plugins/install` | same + `replace?: bool` | plugin with `items`. **409** if the same name is installed and `replace` is false; with `replace: true` it updates (see [plugins.md](plugins.md#managing-installed-plugins)). |
| PATCH | `/api/plugins/{id}` | `{enabled}` | plugin |
| DELETE | `/api/plugins/{id}` | — | uninstalls everything it installed |
| POST | `/api/plugins/export` | `{name, version, description?, author?, homepage?, agent_ids[], kb_ids[], skill_ids[], tool_ids[]}` | `{manifest, warnings, filename}` (single-file JSON) |
| POST | `/api/plugins/pack` | `{manifest}` | `application/zip` — the plugin as a folder |

Plugin sources (exactly one per request):

| Body | Meaning |
|---|---|
| `{"manifest": {…}}` | single-file JSON plugin |
| `{"url": "https://…"}` | `.json` file or `.zip` of a plugin folder |
| `{"upload": "<id>"}` | a zip staged with `/upload` |
| `{"git": {"url": "https://github.com/org/repo", "ref": "main", "subdir": "plugins/x"}}` | shallow-clones the repo |
| `{"path": "/abs/path/to/plugin"}` | a folder on the backend machine |
| `{"example": "hr-policy-assistant"}` | a bundled example |

Folder sources may be Agent Builder folders (`.agent-plugin/plugin.json`) or Claude Code plugins (`.claude-plugin/plugin.json`).

Invalid plugins return 400 with a readable reason (e.g. *agent 'X' references unknown knowledge base 'y'*).
Library objects (agents, KBs, skills, tools) include `plugin_id` (`null` for items you created).
File format: [plugins.md](plugins.md#single-file-format-json).

## Builder Assistant

| Method | Path | Body | Returns |
|---|---|---|---|
| GET | `/api/builder/status` | — | `{available, provider, model}` |
| POST | `/api/builder/chat` | `{message, conversation_id?, context?}` (`context`, e.g. "the Tools page", is shown to the model only) | **SSE** (events below, plus `approval`). If a change is awaiting approval, the message is sent as a rejection with that text as feedback. |
| POST | `/api/builder/resume` | `{conversation_id, decisions: [...]}` | **SSE** — continues after an approval. One decision per action, in order. 409 if nothing is pending. |
| GET | `/api/builder/conversations` | — | Builder conversations |
| GET | `/api/builder/conversations/{id}/messages` | — | `{messages, pending}` — transcript plus the approval waiting, if any |
| DELETE | `/api/builder/conversations/{id}` | — | |
| GET | `/api/builder/plugins/{slug}.zip` | — | a plugin folder the assistant created, zipped |

`approval` event data:
```json
{"interrupt_id": "…",
 "action_requests": [{"name": "create_skill", "args": {"name": "…", "type": "instructions", "instructions": "…"}, "description": "…"}],
 "review_configs": [{"action_name": "create_skill", "allowed_decisions": ["approve", "edit", "reject"]}]}
```
Decisions: `{"type": "approve"}`, `{"type": "edit", "edited_action": {"name": "create_skill", "args": {…}}}`,
`{"type": "reject", "message": "optional reason, shown to the assistant"}`.

## Conversations & chat

| Method | Path | Description |
|---|---|---|
| GET | `/api/agents/{id}/conversations` | Conversations, most recent first. |
| GET | `/api/conversations/{id}/messages` | Transcript (see below). |
| DELETE | `/api/conversations/{id}` | Deletes the conversation and its history. |
| POST | `/api/agents/{id}/chat` | Send a message; **Server-Sent Events** response. |

Chat request: `{"message": "How many sick days do I get?", "conversation_id": null}` — omit/`null` to start a new
conversation; its id arrives in the first event.

Pre-stream errors return normal JSON errors (e.g. 400 *No API key configured…*, 404 unknown agent).

SSE events, in order of appearance:

| Event | Data | Meaning |
|---|---|---|
| `conversation` | `{id}` | Always first. Use it as `conversation_id` for follow-ups. |
| `warning` | `{message}` | Non-fatal, e.g. an MCP server was unreachable and skipped. |
| `tool_call` | `{id, name, args}` | The agent called a tool. |
| `tool_result` | `{tool_call_id, name, content}` | Tool output (truncated to 4,000 chars in the stream; full output is kept in history). |
| `token` | `{text}` | A piece of the agent's reply text. Concatenate in order. |
| `approval` | see [Builder Assistant](#builder-assistant) | Builder only: the run paused for the user's decision. |
| `error` | `{message}` | The run failed. |
| `done` | `{}` | Always last. |

```bash
curl -N -X POST localhost:8000/api/agents/$AGENT/chat -H 'content-type: application/json' \
     -d '{"message": "How many sick days do I get?"}'
```
```
event: conversation
data: {"id": "62a923ec4b23"}

event: tool_call
data: {"id": "toolu_01", "name": "search_kb_hr_policies", "args": {"query": "sick leave days"}}

event: tool_result
data: {"tool_call_id": "toolu_01", "name": "search_kb_hr_policies", "content": "[source: Leave policy]\nSick leave is 12 days…"}

event: token
data: {"text": "You get 12 days of sick leave"}

event: done
data: {}
```

Transcript (`GET /api/conversations/{id}/messages`):
```json
[{"role": "user", "content": "How many sick days do I get?"},
 {"role": "assistant", "content": "", "tool_calls": [{"id": "toolu_01", "name": "search_kb_hr_policies", "args": {"query": "sick leave days"}}]},
 {"role": "tool", "name": "search_kb_hr_policies", "tool_call_id": "toolu_01", "content": "[source: Leave policy]…"},
 {"role": "assistant", "content": "You get 12 days of sick leave…", "tool_calls": []}]
```

---

## Runs (traces)

| Method | Path | Notes |
|---|---|---|
| GET | `/api/runs?agent_id=&kind=&limit=` | Runs, newest first (without steps). `kind`: chat, builder, eval, judge, api, widget, mcp, trigger, slack, workflow. |
| GET | `/api/runs/stats?agent_id=` | `{runs, errors, input_tokens, output_tokens, cost_usd, avg_duration_ms}` |
| GET | `/api/runs/{id}` | Run with `steps`: `{type: model\|tool\|node, name, start_ms, duration_ms, depth, input_tokens, output_tokens, cost_usd, input_preview, output_preview, tool_calls, error}` |

Chat streams end with a `run` event: `{id, status, duration_ms, input_tokens, output_tokens, cost_usd, model}`.

## Versions, evals, memory

| Method | Path | Body / notes |
|---|---|---|
| GET | `/api/agents/{id}/versions` | Versions (newest first) with `changes_vs_current` |
| POST | `/api/agents/{id}/versions/{n}/restore` | Restores as a new version |
| GET / POST | `/api/agents/{id}/evals/cases` | POST body: list of `{input, expected, check: judge\|contains\|not_contains\|regex}` |
| PUT / DELETE | `/api/evals/cases/{case_id}` | |
| POST | `/api/agents/{id}/evals/run` | Starts a run in the background → `EvalRun` (`status: running`) |
| GET | `/api/agents/{id}/evals/runs`, `/api/evals/runs/{run_id}` | `{status, passed, total, agent_version, cost_usd, results: [{input, output, passed, reason, run_id, …}]}` |
| GET | `/api/agents/{id}/memories` | Long-term memories |
| DELETE | `/api/memories/{id}`, `/api/agents/{id}/memories` | Delete one / all |

Agent objects also have `guardrails`, `memory`, `response_schema` and `version` ([guardrails.md](guardrails.md)).
Agent chat approvals: `GET /api/conversations/{id}/pending`, `POST /api/agents/{id}/resume {conversation_id, decisions}`.
Structured answers stream a `structured` event.

## Knowledge additions

| Method | Path | Body / notes |
|---|---|---|
| POST | `/api/knowledge-bases/{id}/sources/url` | Adds `crawl`, `max_pages`, `path_prefix` |
| POST | `/api/knowledge-bases/{id}/sources/connector` | `{type: notion\|confluence, ref, include_children}` |
| POST | `/api/knowledge-bases/{id}/search` | Adds `mode: hybrid\|keyword\|semantic`; hits include `matched_by` |
| GET | `/api/knowledge-bases-status` | Semantic search status `{enabled, model, error}` |

Knowledge bases have `refresh_hours` (0 = never).

## Publishing

| Method | Path | Notes |
|---|---|---|
| GET / POST | `/api/keys` | POST `{name, agent_id, allowed_origins, rate_limit_per_min}` → returns `key` once |
| DELETE | `/api/keys/{id}` | Revoke |
| GET / POST | `/api/agents/{id}/triggers` | `{name, kind: schedule\|webhook, cron, timezone, prompt, deliver_url, enabled}` |
| PUT / DELETE | `/api/triggers/{id}` | |
| POST | `/api/triggers/{id}/run` | Run now |
| POST | `/v1/agents/{id}/chat` | API key. `{message, conversation_id?, stream?}` ([publishing.md](publishing.md)) |
| GET | `/v1/agents`, `/v1/agents/{id}/info`, `/v1/agents/{id}/conversations/{conv}` | API key |
| POST | `/v1/hooks/{trigger_id}/{secret}?wait=` | Webhook trigger |
| POST | `/v1/slack/events` | Slack Events API (signature-checked) |
| GET | `/widget.js` | Embeddable widget |
| POST | `/mcp` | MCP server (Streamable HTTP), API key |

## Workflows

| Method | Path | Notes |
|---|---|---|
| GET / POST | `/api/workflows` | POST `{name, description?, nodes?, edges?}` (empty = Input → Output starter) |
| GET / PUT / DELETE | `/api/workflows/{id}` | GET/PUT return `problems` (validation messages) |
| POST | `/api/workflows/{id}/run` | `{input}` → SSE: `node` (per step), `error`, `result {output, run_id}`, `done`. 400 if invalid. |

Node/edge format: [workflows.md](workflows.md).

## Admin

| Method | Path | Notes |
|---|---|---|
| GET | `/api/auth/status` | `{auth_enabled, user}` |
| POST | `/api/auth/login`, `/api/auth/logout` | Login returns `{token, user}`; send `Authorization: Bearer <token>` on `/api/*` |
| GET / POST | `/api/users` | Admin. The first POST (no users yet) creates an admin and returns a `token`. |
| PATCH / DELETE | `/api/users/{id}` | Admin |
| GET / PUT | `/api/secrets` | Admin. PUT `{name, value}`; values are never returned |
| DELETE | `/api/secrets/{name}` | Admin |
| GET / PUT | `/api/settings/network` | Admin. `{allowlist, block_private}` |
| GET / PUT | `/api/settings/slack` | Admin. `{default_agent_id, channel_agents}` |

With sign-in on, every `/api/*` route except `/api/health`, `/api/auth/status` and `/api/auth/login` needs a session
token. `/v1`, `/mcp` and `/widget.js` use API keys instead.
