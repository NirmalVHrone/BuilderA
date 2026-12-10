# Build with AI: the Builder Assistant

The Builder Assistant is a chat that builds things in Agent Builder for you. You describe what you want in plain
language. It asks what it needs to know, reuses what's already in your library, and drafts the skills, agents,
knowledge bases or plugin. **Nothing is created until you approve it.**

Two ways to open it:

| Where | How it opens |
|---|---|
| **Build with AI** button on the Agents, Skills, Tools, Knowledge bases and Plugins pages | A **side panel** on the right. The page stays visible beside it, and new items appear in the list as soon as you approve them. Suggestions match the page, and the assistant is told which page you're on, so "add a weather tool" on the Tools page is understood. |
| **Build with AI** at the top of the sidebar | The full-page chat, with the conversation list on the left. |

The panel keeps its conversation while you move between pages. Close it with ✕ or **Esc**. ⤢ opens the same
conversation on the full page, and the dropdown in the panel header switches between recent conversations.

---

## A typical session

1. **You:** "I want an agent that answers employee questions about our HR policies."
2. **Assistant:** asks the few questions that change the design, with defaults you can accept:
   *Who uses it? Which policies (do you have documents or links)? Should it calculate things like leave balances? Tone?*
3. **You:** answer, or just say "go with defaults".
4. **Assistant:** reads your library, then proposes a plan, e.g. *"1 knowledge base from these 2 URLs, 1
   instruction skill for the answer format, 1 agent using both plus the calculator."*
5. **Approval cards** appear one change at a time, in dependency order: knowledge base → skills → agent. Each card
   shows the full draft (names instead of ids, instructions rendered as Markdown) with three choices:

   | Choice | What happens |
   |---|---|
   | **Approve** | The change is made exactly as shown. |
   | **Edit** | Change any field in the JSON draft, then submit. Your version is what runs, and the assistant is told you edited it. |
   | **Reject** | Nothing is created. Add a reason ("make the tone more formal") and the assistant revises and proposes again. |

   You can also just **type a reply** instead of using the buttons. It counts as rejecting the pending change, with
   your message as the feedback.
6. **Done:** the assistant summarises what it created. Each created item has an **Open** link in the chat, and it
   tells you what to try first and anything left for you to do (e.g. upload files, add an API key).

Conversations are saved (left panel), including any approval that is still waiting. Reopen one to continue, or to
ask for changes later ("make the HR agent cite the policy name in bold").

---

## What it can do

| Capability | Notes |
|---|---|
| **Read your library** | Built-in, HTTP and MCP tools (including each MCP server's tool names), knowledge bases, skills, agents, plugins. It reuses these instead of duplicating them. |
| **Create / update skills** | Instruction playbooks (steps, rules, output format, example) and sub-agents (system prompt, optional model, tools, knowledge). |
| **Create / update agents** | System prompt, provider/model, and the knowledge bases, skills and tools it should use. |
| **Add HTTP tools** | Any REST endpoint: method, URL, headers, typed parameters. API keys are always written as `${ENV_VAR}`. A pasted literal key is refused, and the assistant tells you which variable to add to `backend/.env`. |
| **Connect MCP servers** | Local (`npx …`, `uvx …`) or remote URL. Tools are discovered immediately; if the server can't be reached it's still added, with the error shown, so you can fix it and re-discover. The approval card shows the exact command that will run. |
| **Create knowledge bases** | From URLs you give it, and from text you paste into the chat. Sources index in the background. Files are uploaded by you afterwards, on the knowledge base page. |
| **Create plugins** | Packages agents/skills/knowledge/tools as a **plugin folder** in `my-plugins/<name>/` (editable, git-friendly), with a **Download .zip** link in the chat. See [plugins.md](plugins.md). |

What it can't do (yet), and what it will do instead:
- **Upload files**: it creates the knowledge base and asks you to add the files.
- **Delete things**: delete in the UI.

---

## Example prompts

- "Create an agent that answers employee questions about our HR policies."
- "Make a skill that turns a list of changes into release notes, grouped by Features / Fixes / Breaking."
- "Build a research agent that delegates multi-source questions to a web-researcher sub-agent." (It will use your
  web search tool if you have one, or tell you how to add one.)
- "Here's our refund policy: <paste>. Make a support agent that uses it."
- "Review my agents and suggest improvements." Then approve the `update_agent` changes you like.
- "Package the HR agent and everything it uses as a plugin called HR Pack."
- On the Tools page: "Add an HTTP tool for the Tavily search API" or "Connect the filesystem MCP server for ~/Documents/policies".

---

## Settings

In `backend/.env` (restart the backend after changing):

| Variable | Default | Purpose |
|---|---|---|
| `BUILDER_PROVIDER` | `DEFAULT_PROVIDER` | `anthropic` or `openai`. Falls back to any provider that has a key. |
| `BUILDER_MODEL` | provider default | The model used by the assistant. Stronger models produce better designs. |
| `PLUGIN_WORKSPACE` | `<repo>/my-plugins` | Where created plugin folders are written. |

The chat header shows which model is in use. If no provider key is configured, the page says so.

---

## How it works

The assistant is a LangGraph agent (`backend/app/agents/builder_assistant.py`) with:

- **Read tools:** `list_library` and `get_details`. These run immediately.
- **Change tools:** `create_skill`, `update_skill`, `create_agent`, `update_agent`, `create_knowledge_base`,
  `create_http_tool`, `create_mcp_server` and `create_plugin`. Each is guarded by LangGraph's `HumanInTheLoopMiddleware`, which pauses the graph *before* the
  tool runs and saves the paused state in the conversation's checkpoint.
- **A system prompt** that tells it how to interview (ask only questions that change the design, and offer
  defaults), to reuse the library, to create dependencies first, and to write good descriptions, skills and agent
  prompts.

When the graph pauses, the UI receives an `approval` event and shows the card. Your decision is sent to
`POST /api/builder/resume`, which continues the same LangGraph thread. Every change tool validates the ids it's given
and returns a structured result, including errors such as "unknown tool id", so the assistant can correct itself.
API details: [api.md](api.md#builder-assistant).
