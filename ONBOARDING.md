# Onboarding: Agent Builder on a new machine

Agent Builder is a web app for building AI agents from knowledge bases, skills and tools, then testing, publishing
and chaining them. It has a FastAPI + LangGraph backend, a Next.js frontend, and SQLite storage. This guide gets it
running on a new laptop, with your content, and with Claude Code already knowing the project.

## 1. Get the code

Copy the whole `AgentBuilder` folder, by git (recommended) or as a zip **without** `frontend/node_modules`,
`frontend/.next`, `backend/.venv` and `backend/data`. Secrets and local data are not part of the code; step 3 moves
your content separately.

## 2. Set up

Requires [uv](https://docs.astral.sh/uv/) and Node.js 20+.

```bash
cd AgentBuilder
./scripts/bootstrap.sh      # installs dependencies, creates backend/.env and frontend/.env.local
./dev.sh                    # http://localhost:3000  (API docs: http://localhost:8000/docs)
```

Add a model key: **Settings → Secrets → `ANTHROPIC_API_KEY`** (works immediately), or put it in `backend/.env` and
restart. The sidebar shows whether each provider is actually reachable. Some company networks block
`api.openai.com`.

## 3. Bring your content (optional)

On the **old** machine:
```bash
./scripts/backup-data.sh                       # → backups/agentbuilder-data-<date>.tar.gz
```
On the **new** machine (with the app stopped):
```bash
./scripts/restore-data.sh path/to/agentbuilder-data-<date>.tar.gz
```

The backup includes everything:
- agents and their versions;
- knowledge bases with their files and search indexes;
- skills, tools, plugins and workflows;
- conversations and runs, evals, triggers, API keys and users;
- encrypted secrets **plus `secrets.key`**, so treat the file like a password.

Folder plugins whose MCP servers run scripts from the plugin folder may need reinstalling if the project path changed.

To share only *some* agents, use **Plugins → Export** instead and install the file on the other side.

## 4. Open Claude Code

Run `claude` in the `AgentBuilder` folder. It automatically reads `CLAUDE.md`:
- what the app does, and where everything lives;
- the commands, and the conventions;
- the gotchas found while building it (Next.js 16 and React Flow v13 quirks, SQLite locking, the Opus 5.5 rules for
  tool choice and structured output, corporate TLS proxies…);
- how to test.

Project skills in `.claude/skills/`:

| Skill | For |
|---|---|
| `run-app` | Start the app, health checks, an isolated copy for UI testing |
| `test` | Run the ~200 backend checks (`backend/tests/run_all.py`), frontend checks, write new suites |
| `add-feature` | End-to-end checklist: model + migration → API → client → UI → plugins → tests → docs |

Good first prompts:
- "Run all the tests and tell me if anything is broken."
- "Explain how a chat message flows through the backend."
- "Add <feature> — follow the add-feature skill."

## 5. Where to read more

| Doc | Topic |
|---|---|
| `README.md` | Overview and quick start |
| `docs/setup.md` | Every setting, data files, troubleshooting |
| `docs/user-guide.md` | Using the app |
| `docs/architecture.md` | How it works |
| `docs/api.md` | REST, SSE, `/v1` and MCP API |
| `docs/quality.md`, `guardrails.md`, `publishing.md`, `workflows.md`, `plugins.md`, `builder-assistant.md`, `security-and-admin.md` | Feature guides |
| `docs/extending.md` | Adding tools, providers, file types, … |

## Known gaps
- No real-model run has been tested end to end yet. All tests use a scripted model.
- Slack, Notion and Confluence are tested against local mocks, not the real services.
- Storage is SQLite only. Moving to MongoDB/Postgres would start with a storage layer (see `CLAUDE.md` → Open items).
