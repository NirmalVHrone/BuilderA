# Agent Builder

Build AI agents from a shared library of **knowledge bases**, **skills** and **tools**, then chat with them.

- **Knowledge bases** — upload files (PDF, DOCX, TXT, MD, CSV, JSON, HTML, …), add URLs or paste text; agents search them and cite sources.
- **Skills** — *instruction* playbooks the agent loads when relevant, or *sub-agents* (specialists with their own prompt, model, tools and knowledge) it can delegate to.
- **Tools** — built-ins (calculator, date/time, fetch web page), any REST API as an **HTTP tool**, or any **MCP server** (local stdio or remote HTTP).
- **Agents** — name, description, instructions, provider/model (Claude or OpenAI) + any selection from the library. Create as many as you like; each keeps its own conversations.
- **Quality** — every run traced (steps, tokens, cost), evals per agent, version history with restore.
- **Guardrails** — approval before risky tools, personal-data masking, call limits, blocked topics; plus long-term memory and structured (JSON) output.
- **Knowledge** — hybrid search (keywords + meaning, local embeddings), site crawling, scheduled refresh, Notion and Confluence import.
- **Publish** — REST API with keys, embeddable website widget, agents as an MCP server, scheduled & webhook triggers, Slack.
- **Workflows** — a visual canvas to chain agents, prompts, routers and conditions (runs on LangGraph).
- **Team** — sign-in with admin/editor/viewer roles, encrypted secrets, outbound network policy.
- **Build with AI** — a Builder Assistant chat (LangGraph) that asks about your goal, reuses your library, and creates skills, agents, knowledge bases and plugins for you. You approve every change.
- **Plugins** — bundle agents, knowledge bases, skills and tools as a folder of `.json`/`.md` files (like Claude Code plugins); install from a zip, git repo, URL or local folder; update, disable or share them. Claude Code plugins install directly. Two examples are included.

**Stack:** Next.js 16 · FastAPI · LangGraph / LangChain 1.x · SQLite (all data stored locally).

## Quick start

Requires [uv](https://docs.astral.sh/uv/) and Node.js 20+.

```bash
cp backend/.env.example backend/.env          # add ANTHROPIC_API_KEY and/or OPENAI_API_KEY
cp frontend/.env.example frontend/.env.local
./dev.sh
```

Open **http://localhost:3000** (API docs: http://localhost:8000/docs).

Then: create a knowledge base → add a few documents → create an agent that uses it → chat.
Or fastest: **Plugins → Examples → HR Policy Assistant → Install**, then chat with the *HR Assistant* agent.
Or just describe what you want in **Build with AI** and let the assistant build it with you.

## New machine / working with Claude Code

- **[ONBOARDING.md](ONBOARDING.md):** set up on another laptop, bring your content over (`scripts/backup-data.sh` →
  `scripts/restore-data.sh`), and start Claude Code.
- **`CLAUDE.md`:** loaded automatically by Claude Code. It covers the project map, commands, conventions and gotchas.
  Project skills are in `.claude/skills/` (run-app, test, add-feature).
- **Tests:** `cd backend && uv run python tests/run_all.py` runs ~200 checks with a scripted model, so no API keys are
  needed.

## Documentation

| Doc | For |
|---|---|
| [docs/setup.md](docs/setup.md) | Installation, every `.env` setting, secrets for tools, data storage, troubleshooting |
| [docs/user-guide.md](docs/user-guide.md) | Using the app: knowledge bases, skills, tools (HTTP & MCP, with Tavily/Exa examples), agents, chat |
| [docs/quality.md](docs/quality.md) | Runs, traces and cost; evals; agent versions |
| [docs/guardrails.md](docs/guardrails.md) | Guardrails, approvals, long-term memory, structured output |
| [docs/publishing.md](docs/publishing.md) | API keys, REST API, website widget, MCP server, triggers, Slack |
| [docs/workflows.md](docs/workflows.md) | The visual workflow builder |
| [docs/security-and-admin.md](docs/security-and-admin.md) | Sign-in & roles, secrets, network policy |
| [docs/builder-assistant.md](docs/builder-assistant.md) | The "Build with AI" chat: how it works, approvals, what it can create, tips |
| [docs/plugins.md](docs/plugins.md) | Plugin folder format (agents/*.md, skills/*/SKILL.md, .mcp.json, …), Claude Code compatibility, installing, writing and sharing plugins |
| [docs/architecture.md](docs/architecture.md) | How it works: components, data model, retrieval, agent assembly, chat streaming |
| [docs/api.md](docs/api.md) | REST + SSE API reference with examples |
| [docs/extending.md](docs/extending.md) | Adding built-in tools, providers, file types, semantic search, new tool types |

## Where to put API keys

Only in **`backend/.env`** — model keys and any secrets your tools need:

```bash
ANTHROPIC_API_KEY=...
OPENAI_API_KEY=...
TAVILY_API_KEY=...     # referenced in tool settings as ${TAVILY_API_KEY}
```

Restart the backend after editing. Details: [setup → configuration](docs/setup.md#backendenv).

## Project layout

```
backend/    FastAPI app (app/), dependencies (pyproject.toml), .env
frontend/   Next.js app (src/app, src/components, src/lib/api.ts)
examples/   example plugins (examples/plugins/<name>/ folders)
docs/       documentation
dev.sh      runs both
```

## Status & limitations

- Runs locally with SQLite; fine for a team on one server. Put it behind HTTPS before exposing it.
- Sign-in is off until you create the first admin (Settings).
- Semantic search uses a small local embedding model (downloaded once, ~30 MB); set `EMBEDDINGS=off` to use keywords only.
