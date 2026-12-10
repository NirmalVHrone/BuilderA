# Agent Builder

Build AI agents from a shared library of **knowledge bases**, **skills** and **tools**, then chat with them, test
them, publish them and chain them into workflows.

**Stack:** Next.js 16 · FastAPI · LangGraph / LangChain 1.x · SQLite. Everything runs and stores data locally.
Models: Anthropic Claude (default `claude-opus-5-5`) or OpenAI.

## Quick start

Requires [uv](https://docs.astral.sh/uv/) and Node.js 20+.

```bash
git clone https://github.com/NirmalVHrone/BuilderA.git
cd BuilderA
./scripts/bootstrap.sh      # installs dependencies, creates backend/.env and frontend/.env.local
./dev.sh                    # backend :8000 + frontend :3000
```

Open **http://localhost:3000** and add a model key under **Settings → Secrets** (`ANTHROPIC_API_KEY` or
`OPENAI_API_KEY`). It works immediately. The sidebar shows whether each provider is actually reachable.

Then try one of:
- **Plugins → Examples → HR Policy Assistant → Install**, then chat with the *HR Assistant* agent.
- **Build with AI**: describe what you want, and the assistant builds it with you, with your approval for each change.
- Create a knowledge base, add documents, create an agent that uses it, and chat.

API docs: http://localhost:8000/docs

## What you can do

**Build**
- **Knowledge bases:**
  - **Sources:** files (PDF, DOCX, TXT, MD, CSV, JSON, HTML, …), URLs, whole-site crawls, Notion and Confluence pages, or pasted text.
  - **Search:** hybrid (keywords plus meaning, using a local embedding model), with scheduled re-fetching.
- **Skills:** *instruction* playbooks the agent loads when relevant, or *sub-agents* with their own prompt, model,
  tools and knowledge.
- **Tools:** built-ins (calculator, date/time, fetch web page), any REST API as an **HTTP tool**, or any **MCP
  server** (local or remote).
- **Agents:** instructions, model, any selection from the library, plus guardrails, long-term memory and
  structured (JSON) output.
- **Workflows:** a visual canvas that chains agents, prompts, routers and conditions (runs on LangGraph).
- **Build with AI:** a Builder Assistant that interviews you and creates agents, skills, tools, knowledge bases and
  plugins. Every change waits for your approval.

**Trust**
- **Guardrails:** approval before risky tools, masking of personal data, call limits, blocked topics.
- **Runs & traces:** every run with its steps, tokens and cost.
- **Evals:** test cases per agent (AI judge, contains, doesn't contain, regex).
- **History:** every version of an agent, with diff and restore.

**Share & publish**
- **Plugins:** bundle agents, knowledge, skills and tools as a folder of `.json`/`.md` files. Claude Code plugins
  install directly.
- **Publish:** REST API with keys, an embeddable website chat widget, agents as an **MCP server** (Claude Code,
  Claude Desktop), scheduled and webhook triggers, Slack.

**Team**
- Sign-in with admin / editor / viewer roles, encrypted secrets, outbound network allow-list.

## API keys and secrets

The easiest place is **Settings → Secrets**. Values are encrypted on the server, never shown again, and take effect
without a restart. Use the same place for tool secrets, and reference them in tool settings as `${NAME}`, e.g.
`Authorization: Bearer ${TAVILY_API_KEY}`.

Alternatively put them in `backend/.env` (read at startup). Never put keys in `frontend/.env.local`: everything
there is sent to the browser. Details: [docs/setup.md](docs/setup.md).

## Documentation

| Doc | For |
|---|---|
| [ONBOARDING.md](ONBOARDING.md) | Setting up on another machine, moving your content, working with Claude Code |
| [docs/setup.md](docs/setup.md) | Installation, every setting, data storage, troubleshooting |
| [docs/user-guide.md](docs/user-guide.md) | Using the app: knowledge bases, skills, tools, agents, chat |
| [docs/builder-assistant.md](docs/builder-assistant.md) | The "Build with AI" assistant |
| [docs/quality.md](docs/quality.md) | Runs, traces and cost; evals; agent versions |
| [docs/guardrails.md](docs/guardrails.md) | Guardrails and approvals, long-term memory, structured output |
| [docs/workflows.md](docs/workflows.md) | The visual workflow builder |
| [docs/plugins.md](docs/plugins.md) | Plugin formats, Claude Code compatibility, installing and sharing |
| [docs/publishing.md](docs/publishing.md) | API keys, REST API, website widget, MCP server, triggers, Slack |
| [docs/security-and-admin.md](docs/security-and-admin.md) | Sign-in & roles, secrets, network policy |
| [docs/architecture.md](docs/architecture.md) | How it works inside |
| [docs/api.md](docs/api.md) | REST, SSE, public `/v1` and MCP API reference |
| [docs/extending.md](docs/extending.md) | Adding tools, model providers, file types and more |

## Project layout

```
backend/
  app/            FastAPI app: routers/, services/, agents/ (LangGraph), models.py, main.py
  tests/          12 test suites + run_all.py (scripted model, no API keys needed)
frontend/
  src/            Next.js app: app/ (pages), components/, lib/api.ts (API client)
examples/plugins/ example plugins
docs/             documentation
scripts/          bootstrap.sh (setup), backup-data.sh / restore-data.sh (move your content)
.claude/skills/   Claude Code project skills (run-app, test, add-feature)
CLAUDE.md         project guide that Claude Code loads automatically
dev.sh            runs backend + frontend
```

Local data (databases, uploaded files, `secrets.key`) lives in `backend/data/` and is not committed.
Back it up with `./scripts/backup-data.sh`.

## Development

```bash
cd backend && uv run python tests/run_all.py                       # backend: ~200 checks, about 2 minutes
cd frontend && npx tsc --noEmit && npm run lint && npm run build   # frontend: types, lint, build
```

Working with Claude Code: open the project folder and it reads `CLAUDE.md` (project map, commands, conventions,
known gotchas). For a new feature, ask it to follow the `add-feature` skill.

## Status & limitations

- Runs on one server with SQLite. That's fine for a team; put it behind HTTPS before exposing it beyond your network.
- Sign-in is off until you create the first admin (**Settings → Users & sign-in**).
- Semantic search downloads a small local model (~30 MB) once; set `EMBEDDINGS=off` to use keywords only.
- Some company networks block `api.openai.com`. The sidebar shows this; use Anthropic or an approved proxy
  (`OPENAI_BASE_URL`).
- Tested with scripted models: an end-to-end run with a real model is still to do. Slack, Notion and Confluence
  are tested against local mock servers.
