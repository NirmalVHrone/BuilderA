# Plugins

A **plugin** bundles agents, knowledge bases, skills and tools so they can be installed in one step and shared with
anyone else running Agent Builder. Like a Claude Code plugin, it is normally a **folder of JSON and Markdown files**
you can edit by hand and keep in git. Agent Builder can also **install Claude Code plugins directly**.

| A plugin can contain | Folder location |
|---|---|
| Chat agents | `agents/<id>.md` |
| Instruction skills | `skills/<id>/SKILL.md` |
| Sub-agent skills | `subagents/<id>.md` |
| HTTP tools | `tools/<id>.json` |
| MCP servers | `.mcp.json` |
| Knowledge bases | `knowledge/<id>/` |

**Secrets are never inside a plugin.** Tools reference them as `${ENV_VAR}`. Whoever installs the plugin adds the
values to their own `backend/.env`.

Two formats are supported, and you can convert freely between them:

| Format | What it is | Best for |
|---|---|---|
| **Plugin folder** (default) | A directory of `.json` and `.md` files, shared as a folder, `.zip`, or git repo | Writing by hand, code review, version control |
| **Single file** | One `.json` document with everything inlined | Email, pasting, quick transfers |

---

## Plugin folder format

```
hr-policy-assistant/
├── .agent-plugin/
│   └── plugin.json                  manifest (required)
├── agents/
│   └── hr-assistant.md              a chat agent
├── skills/
│   └── policy-answer/
│       ├── SKILL.md                 an instruction skill
│       └── examples.md              optional reference files
├── subagents/
│   └── researcher.md                a sub-agent skill
├── tools/
│   └── tavily-search.json           an HTTP tool
├── .mcp.json                        MCP servers
├── knowledge/
│   └── hr-policies/
│       ├── KNOWLEDGE.md             knowledge-base settings
│       ├── leave-policy.md          ┐
│       ├── travel-policy.pdf        ├ every other file is a source
│       └── handbook/benefits.docx   ┘
└── README.md                        optional, ignored by the installer
```

Every part except the manifest is optional. The **`<id>`** (file or folder name) is how items refer to each other.

### `.agent-plugin/plugin.json`

```json
{
  "name": "HR Policy Assistant",
  "version": "1.0.0",
  "description": "HR knowledge base, an answer-format skill and a ready-to-use HR agent.",
  "author": "People Team",
  "homepage": "https://wiki.example.com/hr-bot",
  "requires_env": []
}
```

| Field | Required | Notes |
|---|---|---|
| `name` | yes | The plugin's identity: installing a plugin with the same name again **updates** it. |
| `version` | no | Shown in the UI. Defaults to `0.1.0`. |
| `description`, `author`, `homepage` | no | `author` may also be an object `{"name": …}` (Claude Code style). |
| `requires_env` | no | Env vars the plugin needs. Any `${VAR}` used in tools is detected automatically. |

### Agents: `agents/<id>.md`

YAML frontmatter, then the **system prompt** as the body.

```markdown
---
name: HR Assistant
description: Answers employee questions about leave, travel and expenses.
provider: anthropic            # anthropic | openai (default anthropic)
model: ""                      # blank = provider default; also: opus, sonnet, haiku
knowledge: [hr-policies]       # knowledge/<id> folders
skills: [policy-answer, researcher]   # skills/<id>, subagents/<id>, commands/<id>
tools: [tavily-search, builtin:calculator]
---

You are a friendly, precise HR assistant. Keep answers short.
```

### Instruction skills: `skills/<id>/SKILL.md`

The same format as Claude skills:

```markdown
---
name: Policy answer format
description: Use for every answer about a company policy.
---

## How to answer policy questions
1. Search the HR knowledge base first.
2. Start with a one-sentence direct answer…
```

Other **text** files in the skill folder (`.md`, `.txt`, `.json`, `.yaml`, `.csv`, up to 200 KB) are appended to the
instructions as reference sections. Scripts and binary files are listed in the import notes but not used, because
skills can't execute code here.

### Sub-agents: `subagents/<id>.md`

Same shape as Claude Code's `agents/*.md`. The body is the sub-agent's system prompt.

```markdown
---
name: Web researcher
description: Delegate questions that need several web sources.
model: haiku                    # optional; blank or "inherit" = same as the parent agent
tools: [tavily-search, builtin:fetch_webpage]
knowledge: []
---

You are a meticulous web researcher…
```

### HTTP tools: `tools/<id>.json`

```json
{
  "name": "Web search",
  "description": "Search the web for current information.",
  "method": "POST",
  "url": "https://api.tavily.com/search",
  "headers": {"Authorization": "Bearer ${TAVILY_API_KEY}"},
  "params": [
    {"name": "query", "type": "string", "description": "The search query", "required": true, "location": "body"}
  ]
}
```

Fields are the same as in the HTTP tool form (see the [user guide](user-guide.md#http-tools)).

### MCP servers: `.mcp.json`

The **Claude Code format**, so existing configs can be copied in as-is:

```json
{
  "mcpServers": {
    "filesystem": {
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-filesystem", "/data"]
    },
    "my-server": {
      "command": "python3",
      "args": ["${PLUGIN_ROOT}/servers/my_server.py"],
      "env": {"API_KEY": "${MY_API_KEY}"}
    },
    "github": {
      "type": "http",
      "url": "https://api.githubcopilot.com/mcp/",
      "headers": {"Authorization": "Bearer ${GITHUB_TOKEN}"}
    }
  }
}
```

- `type`: omit (or `stdio`) for local commands; `http` for Streamable HTTP; `sse` for SSE.
- `${PLUGIN_ROOT}` (or Claude's `${CLAUDE_PLUGIN_ROOT}`) is the folder where the plugin's files are installed. Use it
  to ship a server script inside the plugin.
- Optional extras: `"name"`, `"description"`, `"enabled_tools": ["tool_a", "tool_b"]`.
- A flat map without the `mcpServers` wrapper is also accepted.

Reference a server from an agent or sub-agent by its key, e.g. `tools: [filesystem]`. That gives the agent all of the
server's enabled tools.

### Knowledge bases: `knowledge/<id>/`

```markdown
---
name: HR Policies
description: Leave, travel, expenses and remote work policies.
urls:
  - https://intranet.example.com/holidays
---
```

- Every other file in the folder, including subfolders, becomes a source if its type is supported (PDF, DOCX, TXT, MD,
  CSV, JSON, HTML, XML, YAML, …).
- `urls` are fetched when the plugin is installed.
- Without a `KNOWLEDGE.md`, the folder name is used as the knowledge base name.

### Referring to items

| In frontmatter | Refers to |
|---|---|
| `knowledge: [<id>]` | `knowledge/<id>/` |
| `skills: [<id>]` | `skills/<id>/`, `subagents/<id>.md`, or `commands/<id>.md` (written as `command-<id>`) |
| `tools: [<id>]` | `tools/<id>.json`, or an MCP server key in `.mcp.json` |
| `tools: [builtin:calculator]` | built-in tools: `calculator`, `current_datetime`, `fetch_webpage` (the `builtin:` prefix is optional) |

Lists can be YAML lists or comma-separated strings. Unknown references don't stop the install: they are skipped and
listed in the import notes on the review screen.

---

## Installing Claude Code plugins

A folder with **`.claude-plugin/plugin.json`** is read as a Claude Code plugin. This is how each part maps:

| Claude Code | Becomes in Agent Builder |
|---|---|
| `skills/<name>/SKILL.md` | Instruction skill (text reference files included) |
| `agents/<name>.md` (subagents) | **Sub-agent skill**. `model: sonnet/opus/haiku` maps to the current Claude model. |
| `commands/<name>.md` | Instruction skill named after the command |
| `.mcp.json`, or `mcpServers` in `plugin.json` | MCP servers, with `${CLAUDE_PLUGIN_ROOT}` supported |
| Built-in tool names in `tools:` (`Read`, `Grep`, `Bash`, …) | Ignored. They are Claude Code's own tools and have no equivalent here. |
| `hooks/` | Not supported yet, so skipped |

Claude Code plugins don't contain chat agents, so after installing one, create an agent and tick the plugin's skills
and tools. Every Claude Code plugin in Anthropic's official repository (57 at the time of writing) passes the import.
The review screen lists exactly what was converted or skipped.

Example: **Install plugin → Git repo**, URL `https://github.com/anthropics/claude-plugins-official`, plugin folder
`external_plugins/github`.

---

## Installing

**Plugins → Install plugin**, then pick a source:

| Tab | Accepts |
|---|---|
| **Upload** | A `.zip` of a plugin folder (Agent Builder or Claude Code), or a single-file `.json` |
| **URL** | A link to a `.zip` or `.json`, e.g. a GitHub release asset |
| **Git repo** | Repository URL, optional branch/tag, and the plugin's folder inside the repo if it holds several |
| **Folder** | A path on the machine running the backend. Handy while you write a plugin. |
| **Paste JSON** | Single-file plugin contents |
| **Examples** | Click **Install** on a bundled example (from `examples/plugins/`) |

You always get a **review screen** first. It shows:
- the format: folder, Claude Code plugin, or JSON;
- every agent, knowledge base, skill and tool that will be added;
- where tools connect, and for local MCP servers, **the exact command that will run on your machine**;
- required env vars, marked *set* or *missing*;
- **import notes**: anything converted or skipped;
- the plugin's file list.

After **Install**, items appear in your library with a 🧩 badge. Knowledge sources start indexing, and MCP servers
are connected in the background. For folder plugins, the files are copied to `backend/data/plugins/<name>-<id>/`; this
is what `${PLUGIN_ROOT}` points to.

### Bundled examples (`examples/plugins/`)

| Example | Contents | Needs |
|---|---|---|
| `hr-policy-assistant/` | HR Policies knowledge base (3 policy files), *Policy answer format* skill, *HR Assistant* agent | nothing |
| `web-research/` | *Web search* HTTP tool (Tavily), *Web researcher* sub-agent, *Research Assistant* agent | `TAVILY_API_KEY` |

Any plugin folder or `.json` you add to `examples/plugins/` appears under Examples.

---

## Writing a plugin

1. Start from an example: copy `examples/plugins/hr-policy-assistant/`, or export an existing setup (below).
2. Edit the files. Change `name` in `plugin.json` so it doesn't clash with the original.
3. **Install plugin → Folder** with the folder's path, then check the review screen and its import notes.
4. After each edit, install again. The same name means it **updates** in place, and your own agents stay linked.
5. Share it as a `.zip`, a git repo, or a `.json` (export it in that format).

---

## Managing installed plugins

| Action | Effect |
|---|---|
| **Enable / disable** | Disabled: none of its items are given to *any* agent, including your own agents that use them, and its own agents can't be chatted with. Nothing is deleted. |
| **View contents** | Lists everything it installed. |
| **Uninstall** | Deletes everything it installed, including its agents' conversations and its copied files, and removes those items from your own agents. |
| **Update** | Install a plugin with the same `name`. See below. |

What an update does:
1. Creates the new version's items.
2. Re-links your own agents and skills to the new items with the same name.
3. Removes the old version, including its files and its own agents' conversations.

Edits you made in the UI to the plugin's own items are lost on update. To customise a plugin, build your own agent
that *uses* its items, or edit the plugin files and bump the version.

---

## Exporting

**Plugins → Export**:
1. Name, version, author, description.
2. **Format**: *Plugin folder (.zip)*, the default, or *Single file (.json)*.
3. Tick agents, knowledge bases, skills and tools. Everything a selected agent or skill uses is added automatically.
4. **Export** downloads the file, then shows any warnings:
   - **Hard-coded secret:** a header like `Authorization`, an env var like `API_KEY`, or a `?key=` URL parameter
     has a literal value. Change it to `${NAME}` and export again before sharing.
   - **Large knowledge files:** embedded files make the plugin big.

In the exported folder, pasted-text sources become `.md` files and knowledge-base URLs go into `KNOWLEDGE.md`
`urls:`.

---

## Single-file format (JSON)

The single-file format holds the same data in one JSON document. Items reference each other by `ref`, and file
contents are base64-encoded.

```jsonc
{
  "format": "agent-builder-plugin",    // required, exact value
  "format_version": 1,
  "name": "Web Research", "version": "1.0.0", "description": "…", "author": "…", "homepage": "…",
  "requires_env": ["TAVILY_API_KEY"],
  "knowledge_bases": [{"ref": "kb1", "name": "…", "description": "…", "sources": [
      {"type": "url", "name": "…", "url": "https://…"},
      {"type": "text", "name": "FAQ", "text": "…"},
      {"type": "file", "name": "guide.pdf", "filename": "guide.pdf", "content_base64": "JVBERi0…"}]}],
  "tools": [{"ref": "search", "name": "…", "description": "…", "type": "http", "config": {/* HTTP tool config */}},
            {"ref": "fs", "name": "…", "type": "mcp", "config": {"transport": "stdio", "command": "npx", "args": [], "env": {},
                                                             "url": "", "headers": {}, "enabled_tools": []}}],
  "skills": [{"ref": "fmt", "name": "…", "description": "…", "type": "instructions", "instructions": "…"},
             {"ref": "res", "name": "…", "type": "subagent", "instructions": "…", "provider": "", "model": "",
              "tool_refs": ["search", "builtin:fetch_webpage"], "kb_refs": []}],
  "agents": [{"ref": "a1", "name": "…", "description": "…", "system_prompt": "…", "provider": "anthropic", "model": "",
              "kb_refs": ["kb1"], "skill_refs": ["fmt", "res"], "tool_refs": ["search", "builtin:current_datetime"]}]
}
```

To convert between the two formats, export in the other format. Through the API, `POST /api/plugins/pack` turns a
JSON plugin into a folder `.zip`.

### Validation (both formats)
- Refs must be unique, and every referenced item must exist (in folders, unknown references are skipped with a note).
- Tool configs must be valid HTTP or MCP configs.
- Files must be ≤ 50 MB each with a supported extension. Zips are limited to 200 MB unpacked; absolute paths, `..`
  and symlinks are rejected.
- Installation is all-or-nothing: if any item fails, nothing is kept.

---

## Security

Installing a plugin is like installing software. Only install plugins from people you trust.

- **Local MCP servers run commands on your machine** with the backend's permissions, including scripts shipped in the
  plugin folder. The review screen shows each command, so read it.
- HTTP and remote MCP tools send the data an agent gives them to the listed hosts.
- URL knowledge sources are fetched by the backend on install.
- The **Folder** source reads any path the backend can access, and **Git** runs `git clone` on the backend. Both
  assume the local, single-user setup.
- A plugin can't read your `.env`, but its tools can *use* the variables it declares. Check `requires_env` before
  adding secrets for it.
