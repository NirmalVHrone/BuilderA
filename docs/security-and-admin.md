# Sign-in, roles, secrets and network policy

All under **Settings** (admins only once sign-in is on).

## Sign-in and roles

Sign-in is **off** until you create the first user, so a fresh install works with no setup. **Settings → Users &
sign-in → Create admin & turn on sign-in** creates the first user as an admin and signs you in. From then on every
page needs a sign-in.

| Role | Can |
|---|---|
| **viewer** | See everything, chat with agents (including approving their tool calls), search knowledge bases, delete conversations. |
| **editor** | Everything a viewer can, plus create and change agents, knowledge, skills, tools, plugins, workflows, evals, keys and triggers, and use the Builder Assistant. |
| **admin** | Everything, plus users, secrets and settings. |

- **Sessions:** last 14 days. Changing a user's password signs them out everywhere.
- **Admins:** the last admin can't be removed or demoted.
- **Passwords:** hashed with scrypt.
- **Outside the app:** the public API, widget, MCP server, webhooks and Slack use their own credentials (API keys,
  webhook secrets, Slack signatures), not sign-in.

## Secrets

**Settings → Secrets** stores API keys and tokens encrypted on the server:
- **Values:** never shown again after saving. You can replace or delete them.
- **Available immediately:** saved secrets work as environment variables at once, with no restart. Model provider keys
  (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`) start working right away, and tools use any secret as `${NAME}` (HTTP tool
  URLs and headers, MCP server env and headers).
- **Precedence:** a stored secret overrides the same name in `backend/.env`. The list shows which names come from
  `.env`.
- **Missing secrets:** a tool whose `${NAME}` isn't set says which secret is missing.
- **Encryption key:** `backend/data/secrets.key`, created on first use, or set `SECRETS_KEY` (a Fernet key). Back it up
  with your data; without it stored secrets can't be decrypted.

## Network policy

**Settings → Network** limits where the backend may connect:

| Setting | Effect |
|---|---|
| **Allowed hosts** | If set, only these hosts (wildcards allowed, e.g. `*.example.com`) may be reached by HTTP tools, the fetch-webpage tool, URL and site-crawl knowledge sources, Notion/Confluence, remote MCP servers, plugin downloads and git clones, and trigger deliveries. |
| **Block private addresses** | Refuses `localhost`, `10.x`, `172.16–31.x`, `192.168.x`, link-local and similar addresses unless the host is allow-listed. This protects internal systems from being reached through tools. |

The model provider APIs (and `ANTHROPIC_BASE_URL` / `OPENAI_BASE_URL`) are always allowed. Blocked calls return a clear
error to the agent and the trace.

## Still to know
- **Local MCP servers:** they run as processes with the backend's permissions. Only admins/editors can add them, and
  the approval card shows the command.
- **API keys:** keys used in a widget are visible in the page; restrict them to one agent and to your site's origin.
- **Deployment:** for use beyond one machine, put the backend behind HTTPS.
