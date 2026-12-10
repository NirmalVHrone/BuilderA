# Setup & configuration

## Prerequisites

| Tool | Version | Used for |
|---|---|---|
| [uv](https://docs.astral.sh/uv/) | any recent | Python env + dependencies for the backend (Python 3.13) |
| Node.js + npm | 20+ | Next.js frontend |
| `npx` / `uvx` | optional | Only if you connect MCP servers that are launched with them |

## Install and run

```bash
cd AgentBuilder

# 1. configuration
cp backend/.env.example backend/.env          # then add at least one API key (see below)
cp frontend/.env.example frontend/.env.local

# 2. start both apps
./dev.sh
```

`dev.sh` installs dependencies on first run (`uv sync`, `npm install`), then starts:

| App | URL |
|---|---|
| Frontend | http://localhost:3000 |
| Backend API | http://localhost:8000 |
| Interactive API docs (Swagger) | http://localhost:8000/docs |

Press **Ctrl+C** to stop both.

### Running the apps separately

```bash
# backend
cd backend
uv sync
uv run uvicorn app.main:app --reload --port 8000

# frontend (another terminal)
cd frontend
npm install
npm run dev
```

## Configuration files

```
AgentBuilder/
├── backend/
│   ├── .env            ← your real settings and secrets (git-ignored)
│   └── .env.example    ← commented template, safe to commit
└── frontend/
    ├── .env.local      ← frontend settings (git-ignored)
    └── .env.example    ← template
```

> **Never put API keys in `frontend/.env.local`.** Anything prefixed `NEXT_PUBLIC_` is shipped to the browser.
> All secrets belong in `backend/.env`.

The backend reads `.env` **only at startup** — restart it after every change.

### `backend/.env`

Format: one `NAME=value` per line, no spaces around `=`, no quotes.

#### Model providers (at least one key is required)

| Variable | Default | Description |
|---|---|---|
| `ANTHROPIC_API_KEY` | — | Enables Claude models. |
| `OPENAI_API_KEY` | — | Enables OpenAI models. |
| `DEFAULT_PROVIDER` | `anthropic` | Provider pre-selected when creating an agent (`anthropic` or `openai`). |
| `ANTHROPIC_DEFAULT_MODEL` | `claude-opus-5-5` | Used when an agent or sub-agent leaves *Model* blank. |
| `OPENAI_DEFAULT_MODEL` | `gpt-5` | Same for OpenAI. Set it to a model your account can use. |
| `ANTHROPIC_EFFORT` | `medium` | Claude reasoning effort: `low`, `medium`, `high`, `xhigh`, `max`. Higher = more thorough, slower, more tokens. |
| `OPENAI_BASE_URL` / `ANTHROPIC_BASE_URL` | — | Optional: send model calls to a different endpoint, such as a company-approved proxy or gateway. |
| `ANTHROPIC_REFUSAL_FALLBACK` | `true` | If a Claude model declines a request, Anthropic retries it on a fallback model server-side. Set `false` to disable. |

The sidebar (bottom-left) shows a green dot for each provider whose key is configured.

#### Runtime

| Variable | Default | Description |
|---|---|---|
| `MAX_AGENT_STEPS` | `40` | Maximum graph steps per user message (each model call and each tool call is a step). Stops runaway loops. |
| `MCP_CONNECT_TIMEOUT` | `60` | Seconds to wait for an MCP server to start / connect. The first `npx`/`uvx` launch may download packages. |
| `CORS_ORIGINS` | `http://localhost:3000` | Comma-separated list of frontend origins allowed to call the API. |
| `DATA_DIR` | `backend/data` | Where databases and uploaded files are stored. |

#### Builder Assistant

| Variable | Default | Description |
|---|---|---|
| `BUILDER_PROVIDER` | `DEFAULT_PROVIDER` | Provider for the Builder Assistant chat. Falls back to any provider with a key. |
| `BUILDER_MODEL` | provider default | Model for the Builder Assistant. A strong model gives noticeably better designs. |
| `PLUGIN_WORKSPACE` | `<repo>/my-plugins` | Where plugin folders created by the assistant are written. |

#### Knowledge, cost, secrets and integrations

| Variable | Default | Description |
|---|---|---|
| `EMBEDDINGS` | `local` | `local` = semantic search with a local model; `off` = keyword search only. |
| `EMBEDDING_MODEL` | `minishlab/potion-base-8M` | Hugging Face id of a model2vec model (downloaded once). |
| `MODEL_PRICES` | built-in Claude prices | JSON `{"model": [input $/MTok, output $/MTok]}` for cost in traces, e.g. `{"gpt-5": [1.25, 10]}`. |
| `SECRETS_KEY` | file `data/secrets.key` | Fernet key that encrypts stored secrets. |
| `NOTION_TOKEN` | — | Notion integration token (Notion knowledge sources). Can be set under Settings → Secrets. |
| `CONFLUENCE_BASE_URL`, `CONFLUENCE_EMAIL`, `CONFLUENCE_API_TOKEN` | — | Confluence knowledge sources. |
| `SLACK_BOT_TOKEN`, `SLACK_SIGNING_SECRET` | — | Slack integration ([publishing.md](publishing.md#slack)). |
| `NOTION_API_URL`, `SLACK_API_URL` | official APIs | Override API base URLs (proxies, tests). |

Any of these secrets can also be saved under **Settings → Secrets** instead of `.env`.

#### Network & certificates

| Variable | Default | Description |
|---|---|---|
| `USE_SYSTEM_CERTS` | `true` | Verify HTTPS with the operating system's trust store (macOS Keychain / Windows store) instead of Python's bundled list. Needed on networks with TLS inspection (Cloudflare Gateway, Zscaler, Netskope, …) or internal CAs. |
| `NODE_EXTRA_CA_CERTS`, `SSL_CERT_FILE`, `SSL_CERT_DIR`, `REQUESTS_CA_BUNDLE`, `CURL_CA_BUNDLE`, `UV_NATIVE_TLS`, `NPM_CONFIG_CAFILE`, `HTTP(S)_PROXY`, `NO_PROXY` | — | Forwarded to local (stdio) MCP servers, which otherwise only inherit `HOME`, `PATH`, etc. Set them here only if your shell doesn't already export them. |

#### Secrets for tools

Any extra variable can be referenced from tool settings as `${NAME}`. The value is substituted by the backend when the
tool runs, so the secret is never stored in the database or shown in the UI.

```bash
# backend/.env
TAVILY_API_KEY=tvly-xxxxxxxx
EXA_API_KEY=xxxxxxxx
GITHUB_TOKEN=ghp_xxxxxxxx
```

Where `${NAME}` is resolved:

| Tool type | Fields |
|---|---|
| HTTP tool | URL, header values |
| MCP server (stdio) | command, arguments, environment-variable values |
| MCP server (HTTP / SSE) | URL, header values |

An undefined variable resolves to an empty string — if a tool returns 401/403, check the name matches exactly.

### `frontend/.env.local`

| Variable | Default | Description |
|---|---|---|
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | Base URL of the backend. Rebuild/restart the frontend after changing it. |

## Data & storage

Everything is local, under `DATA_DIR` (default `backend/data/`):

| Path | Contents |
|---|---|
| `app.db` | SQLite: agents, knowledge bases, sources, skills, tools, conversations, and the full-text index of knowledge chunks (`kb_chunks`). |
| `checkpoints.db` | SQLite: LangGraph conversation state (full message history per conversation). |
| `uploads/<kb_id>/` | Original uploaded files and pasted-text notes. |
| `secrets.key` | Encryption key for stored secrets. **Back up together with `app.db`.** |
| `plugins/<name>-<id>/` | Files of installed folder plugins (what `${PLUGIN_ROOT}` points to). |
| `plugin-staging/` | Temporary: uploaded/downloaded/cloned plugins awaiting install (auto-cleaned). |

**Backup:** `./scripts/backup-data.sh` writes one archive with everything, including `secrets.key`; it's safe while
the app runs. **Move to another machine:** `./scripts/restore-data.sh <archive>` (see `ONBOARDING.md`). **Reset:** stop the backend and delete it — it is re-created
(with built-in tools re-seeded) on next start.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Sidebar shows a **red dot** under Model providers, e.g. *"Your network blocks api.openai.com (Cloudflare Gateway)"*; chats fail with the same message | The provider's API is blocked by your network. The sidebar runs a real connection check (`GET /api/providers/check`), not just "is a key set". Options: use a provider your network allows (add its key, e.g. `ANTHROPIC_API_KEY`), ask IT to allow the API host, or point the SDK at an approved endpoint/proxy with `OPENAI_BASE_URL` / `ANTHROPIC_BASE_URL`. |
| Red dot: *"rejected the API key"* | The key is wrong or revoked. Fix it in `backend/.env` and restart. |
| Amber dot: *"Default model 'X' is not available for this key"* | Set `OPENAI_DEFAULT_MODEL` / `ANTHROPIC_DEFAULT_MODEL` to a model your account has, or pick one per agent. |
| Sidebar shows *Backend not reachable* | Backend isn't running, or `NEXT_PUBLIC_API_URL` / `CORS_ORIGINS` don't match the actual URLs. |
| Chat error: *No API key configured for provider 'anthropic'* | Add the key to `backend/.env` and restart the backend. |
| Provider dot stays grey after adding a key | Backend not restarted, or the key was added to the wrong file (must be `backend/.env`). |
| Knowledge source shows **failed** | Hover/read the error under the source. Common: scanned PDF with no text layer, a URL that blocks bots or needs login. Use ↻ to retry. |
| MCP server shows **unreachable** | Open the server (✎) to see the connection error. Check the command exists on the backend machine (`which npx`), the URL, and that `${VARS}` are defined. Raise `MCP_CONNECT_TIMEOUT` for slow first starts. |
| Chat shows a yellow warning about an MCP server | That server failed to start for this message; the agent ran without its tools. |
| Agent stops mid-task with a recursion error | It hit `MAX_AGENT_STEPS`. Raise it, or narrow the task. |
| `[SSL: CERTIFICATE_VERIFY_FAILED] … self-signed certificate in certificate chain` on a URL source, `fetch_webpage`, an HTTP tool or a model call | The network re-signs HTTPS with a company certificate (TLS inspection). Keep `USE_SYSTEM_CERTS=true` (default) and restart the backend; the certificate must be trusted in the macOS Keychain (your IT normally installs it). If the site itself uses a private CA, add that CA to the Keychain. |
| Same SSL error inside a local MCP server (e.g. `npx tavily-mcp`) | Node/uv in the server process don't read the Keychain. Set `NODE_EXTRA_CA_CERTS` (Node) and/or `SSL_CERT_FILE` (Python/uv) to your company CA file in your shell or `backend/.env`; they are forwarded to the server. |
| HTTP tool returns 401/403 | Secret not set or misspelled — check the `${NAME}` reference against `backend/.env`, then restart. |
