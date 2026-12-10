# User guide

Agent Builder has a **library** of reusable building blocks and **agents** that combine them.

```
            Library                                   Agent
 ┌──────────────────────────┐          ┌──────────────────────────────┐
 │ Knowledge bases          │──select─▶│ name, description            │
 │ Skills (instr./sub-agent)│──select─▶│ instructions (system prompt) │
 │ Tools (built-in/HTTP/MCP)│──select─▶│ provider + model             │
 └──────────────────────────┘          └──────────────┬───────────────┘
                                                      ▼
                                               Chat (streaming)
```

Build library items first, then create agents that pick from them. One library item can be used by any number of
agents; editing it updates every agent that uses it.

---

## 1. Knowledge bases

A knowledge base (KB) is a collection of documents an agent can search.

### Create one
**Knowledge bases → New knowledge base** → name + description.
Write the description for the *model*: it is shown to the agent and helps it decide when to search
(e.g. *"HR policies: leave, travel, expenses, benefits"*).

### Add sources
Open the KB and use one of the three tabs:

| Tab | Accepts | Notes |
|---|---|---|
| **Upload files** | PDF, DOCX, TXT, MD, CSV, JSON, HTML, XML, YAML, LOG, PY, JS, TS — up to 50 MB each, multiple at once, drag-and-drop | Scanned PDFs without a text layer yield no text. CSV rows are stored as `column: value` pairs so each chunk is self-describing. |
| **Add URL** | Any `http(s)` page or PDF link | The page is fetched once, at add time. Navigation, scripts and footers are stripped. Use ↻ to re-fetch later. |
| **Paste text** | Free text with a title | Good for FAQs, snippets, policies that only exist in chat/email. |

Each source is processed in the background: **indexing → ready (N chunks)** or **failed** (with the reason).

| Action | Button |
|---|---|
| Re-process a source (e.g. a URL whose page changed) | ↻ |
| Remove a source and its chunks | 🗑 |
| Try what the agent would retrieve | **Test retrieval** box at the bottom |

### Notion and Confluence
The **Notion / Confluence** tab imports pages:
- **Notion:** paste a page link. Sub-pages are included if you tick the box. Needs `NOTION_TOKEN`, and the page must be shared with your Notion integration.
- **Confluence:** paste a page link, a page id, or `SPACE:KEY` for a whole space. Needs `CONFLUENCE_BASE_URL`, `CONFLUENCE_EMAIL` and `CONFLUENCE_API_TOKEN`.

Add the secrets under **Settings → Secrets**. Each page is labelled by its title in search results.

### Crawling a site and keeping URLs fresh
- **Add URL → Crawl the site section** follows links on the same site under the start page's folder (up to the page limit you set, max 200), so you can import a whole docs section in one go.
- **Re-fetch URLs** (top right of a knowledge base): never / every 6 hours / daily / weekly. URL, crawl, Notion and Confluence sources are re-fetched automatically on that schedule.

### How search works
Text is split into ~1,200-character chunks (200-character overlap, split on paragraph boundaries). Each chunk is
stored in a full-text index **and** as an embedding vector from a small local model. Search combines both:

- **keywords** (BM25), which are best for exact names, codes and numbers;
- **meaning** (embeddings), so *"vacation"* also finds *"annual leave"*.

The two result lists are merged with reciprocal-rank fusion. **Test retrieval** shows which signal matched each
passage, and lets you try keyword-only or meaning-only search. If the embedding model can't load (e.g. offline on the
very first start), search falls back to keywords and says so. Tips:
- Put synonyms/acronyms your users will use in the documents or the KB description.
- Use **Test retrieval** to check that typical questions find the right passages.
- Smaller, focused KBs ("Leave policy", "Travel policy") beat one giant KB.

---

## 2. Skills

Skills are reusable know-how. There are two kinds.

### Instruction skills
A markdown playbook — steps, rules, output formats, examples.

- The agent sees only each skill's **name and description** up front.
- When a request matches, it calls `load_skill` to read the full instructions, then follows them.
- So: keep the **description** specific about *when* to use it ("Use when the user asks for release notes"), and put
  the detail in the instructions.

Example:
```markdown
## Steps
1. Ask for the version number if it wasn't given.
2. Group changes under Features, Fixes, Breaking changes.
3. One line per change, past tense, no ticket numbers.

## Output format
### v<version> — <date>
...
```

### Sub-agent skills
A specialist agent the main agent can hand work to.

| Field | Meaning |
|---|---|
| System prompt | The specialist's own instructions. |
| Provider / Model | Optional. Blank = same provider/model as the agent using it. Useful to run a cheaper/faster model for routine sub-tasks. |
| Tools / Knowledge bases | The specialist's own toolset — independent of the parent agent's. |

The main agent gets a `delegate_to_<skill name>` tool. It passes a self-contained task description; the sub-agent runs
to completion and returns its final answer. In the chat you see one tool call with the result, not the sub-agent's
internal steps.

Use sub-agents to keep the main agent's toolset small, to isolate a noisy task (e.g. research that reads many pages),
or to give a narrow job a tailored prompt.

---

## 3. Tools

Tools are actions an agent can take. Open **Tools** to manage them; every tool has a 🧪 **Test** button.

### Built-in tools
Ship with the app; cannot be edited or deleted.

| Tool | Does |
|---|---|
| **Calculator** | Evaluates math expressions (`+ - * / // % **`, `sqrt`, `log`, `sin`, `round`, `pi`, `e`, …). Safe — no code execution. |
| **Current date & time** | Current UTC date, time and weekday. |
| **Fetch web page** | Downloads a given URL (HTML or PDF) and returns readable text (first ~12k characters). It does **not** search the web. |

### HTTP tools
Wrap any REST endpoint. **Tools → New HTTP tool**:

| Field | Notes |
|---|---|
| Name | Becomes the tool name the model sees (lower-cased, `_` for spaces). |
| Description | **The most important field** — the model reads it to decide when and how to call the tool. |
| Method, URL | Use `{param}` in the URL for path parameters, e.g. `https://api.example.com/users/{user_id}`. |
| Headers | Static headers. Use `${ENV_VAR}` for secrets (see [setup](setup.md#secrets-for-tools)). |
| Parameters | Inputs the model fills in: name, type (`string`, `number`, `integer`, `boolean`), location (`query`, `path`, `body`, `header`), required, description. |

Body parameters are sent as a flat JSON object. Responses are pretty-printed if JSON and truncated at ~12k characters.

**Limitation:** every body field must come from the model — fixed values and nested JSON are not supported. For APIs
that need them, use an MCP server or a built-in tool ([extending](extending.md#add-a-built-in-tool)).

**Example — Tavily web search**

| Field | Value |
|---|---|
| Name | `Web search` |
| Description | `Search the web for current information. Returns titles, URLs and content snippets. Use for recent events or anything not in the knowledge base.` |
| Method / URL | `POST` `https://api.tavily.com/search` |
| Header | `Authorization` = `Bearer ${TAVILY_API_KEY}` |
| Param | `query` — string, body, required — "the search query" |
| Param | `max_results` — integer, body, optional — "number of results, 1-10" |

### MCP servers
Connect any [Model Context Protocol](https://modelcontextprotocol.io) server and give agents all of its tools.
**Tools → Connect MCP server**:

| Transport | Fill in | Typical use |
|---|---|---|
| **stdio** | Command, arguments (one per line), environment variables | Servers launched locally with `npx`, `uvx`, `python`, … |
| **Streamable HTTP** | URL, headers | Hosted/remote MCP servers (most common for SaaS). |
| **SSE** | URL, headers | Older remote servers. |

On **Connect & discover tools** the backend connects, lists the server's tools and saves them. Then tick which tools
agents may use (all are enabled by default) and **Save**. Use **Re-discover** after the server adds tools.

Examples (check each provider's docs for current package names / URLs):

| Server | Transport | Command / URL | Args | Env |
|---|---|---|---|---|
| Filesystem | stdio | `npx` | `-y` `@modelcontextprotocol/server-filesystem` `/path/to/dir` | — |
| Web fetch | stdio | `uvx` | `mcp-server-fetch` | — |
| Tavily | stdio | `npx` | `-y` `tavily-mcp` | `TAVILY_API_KEY` = `${TAVILY_API_KEY}` |
| Exa | stdio | `npx` | `-y` `exa-mcp-server` | `EXA_API_KEY` = `${EXA_API_KEY}` |
| Hosted server | Streamable HTTP | provider's MCP URL | — | header `Authorization` = `Bearer ${TOKEN}` |

Behaviour during a chat:
- The server is connected **once per message** and reused for every call in that run.
- If a server can't be reached, the agent still runs without its tools and the chat shows a yellow warning.
- If two servers (or a server and another tool) expose the same tool name, the later one is renamed
  `<server_name>__<tool>`.

> **Security:** stdio servers run as local processes with the backend's permissions (files, network). Only add
> commands you trust.

### Choosing a tool type

| You want… | Use |
|---|---|
| A service that publishes an MCP server (Exa, Tavily, GitHub, Slack, Notion, …) | MCP server |
| A simple REST endpoint with flat inputs | HTTP tool |
| Custom logic, combining APIs, or something every agent should have | Built-in tool ([extending](extending.md#add-a-built-in-tool)) |

---

## 4. Agents

**Agents → New agent**:

| Section | Notes |
|---|---|
| Name | Shown in the UI. |
| Description | What the agent does. Also given to the model as its role. |
| Instructions / system prompt | Persona, tone, rules, output format. Optional. |
| Provider / Model | Blank model = the provider's default from `backend/.env`. "— no key" means that provider isn't configured. |
| Knowledge bases / Skills / Tools | Tick any items from the library. |

What the agent receives, concretely:

| You select | Agent gets |
|---|---|
| Knowledge base *HR Policies* | tool `search_kb_hr_policies(query, top_k)` + a system-prompt note telling it to search before answering and cite sources |
| Instruction skills | tool `load_skill(skill_name)` + a list of skill names/descriptions in the system prompt |
| Sub-agent skill *Research analyst* | tool `delegate_to_research_analyst(task)` |
| Built-in / HTTP tool | that tool |
| MCP server | each enabled tool of that server |

Fewer, well-described tools give better results than many vague ones.

Edit an agent any time (✎); changes apply from the next message. Deleting an agent deletes its conversations.

---

## 5. Chatting

Open an agent (**Chat**).

- **Enter** sends, **Shift+Enter** adds a new line, ■ stops a running response.
- Replies stream in as they're generated. Each tool call appears as a collapsible row — click it to see the exact
  input and result. Labels: *Knowledge*, *Skill*, *Sub-agent*, *Tool*.
- Conversations are saved automatically (left panel). Click one to continue it; the agent remembers the full history.
  **New conversation** starts fresh.

How a message is processed: the model reads the conversation, optionally calls tools (several in parallel if useful),
reads the results, and repeats until it can answer — up to `MAX_AGENT_STEPS` steps.

---

## 6. Agent tabs

Each agent has tabs:

| Tab | What it's for |
|---|---|
| **Chat** | Talk to the agent. |
| **Evals** | Test cases and runs ([quality.md](quality.md)). |
| **Runs** | Every run with its trace and cost ([quality.md](quality.md)). |
| **History** | Versions and restore ([quality.md](quality.md)). |
| **Publish** | API, widget, MCP, triggers ([publishing.md](publishing.md)). |
| **Edit** | Change the agent, including guardrails, memory and structured output ([guardrails.md](guardrails.md)). |

**Workflows** (sidebar) chain several agents and steps on a canvas ([workflows.md](workflows.md)). **Settings**
holds users, secrets, Slack and network policy ([security-and-admin.md](security-and-admin.md)).

---

## 7. Build with AI

**Build with AI** is a chat with the Builder Assistant: a side panel from the button on the Agents, Skills, Tools,
Knowledge bases and Plugins pages, or the full page from the top of the sidebar. Describe
what you want ("an agent that answers questions about our HR policies"); it asks a few questions, checks your library,
proposes a design, and drafts the skills, agents, knowledge bases or plugin. Every change appears as a card you
**approve, edit or reject** before anything is created. Full guide: [builder-assistant.md](builder-assistant.md).

---

## 8. Plugins

Plugins bundle agents, knowledge bases, skills and tools into one installable file. Install the bundled examples or
a colleague's export from **Plugins**; items appear in your library with a 🧩 badge. Disable a plugin to withhold all
its items from every agent; uninstall to remove them. To share your own setup, use **Plugins → Export**.
Full guide: [plugins.md](plugins.md).

---

## Tips for good agents

1. **Describe everything for the model.** KB descriptions, skill descriptions and tool descriptions are how the agent
   decides what to use.
2. **Start small.** One KB and two or three tools; add more once the basics work.
3. **Test the parts.** Test retrieval on KBs and 🧪 on tools before blaming the agent.
4. **Say what "done" looks like** in the instructions: length, format, whether to cite sources.
5. **Read the tool calls** in the chat when an answer is wrong — usually the search query or a tool input shows why.
