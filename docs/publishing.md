# Publishing agents: API, widget, MCP, triggers, Slack

Each agent's **Publish** tab shows ready-to-copy snippets with your key filled in.

## API keys

The API, widget and MCP server use API keys (`ab_…`). Create them on **Publish → API keys**:

| Setting | Meaning |
|---|---|
| Can use | Only this agent (recommended), or all agents. |
| Allowed website origins | For the widget: browsers on other sites get `403`. Empty = any origin. |
| Requests per minute | Per key. Over the limit → `429`. |

The full key is shown once; only a hash is stored. **Revoke** stops a key immediately. *Last used* is tracked.

## REST API

```bash
curl -X POST http://localhost:8000/v1/agents/<agent_id>/chat \
  -H "Authorization: Bearer ab_…" -H "Content-Type: application/json" \
  -d '{"message": "How many sick days do I get?"}'
```
```json
{"conversation_id": "…", "answer": "…", "structured": null, "run_id": "…", "duration_ms": 1234, "cost_usd": 0.004}
```
- **Continue a conversation:** send `"conversation_id"` back with the next message.
- **Streaming:** add `"stream": true` to get the same server-sent events as the app (`token`, `tool_call`, `tool_result`, `run`, `done`).
- **Other endpoints:**
  - `GET /v1/agents` lists the agents a key can use;
  - `GET /v1/agents/<id>/info` returns an agent's name and description;
  - `GET /v1/agents/<id>/conversations/<conv_id>` returns the messages of an API or widget conversation.

## Website widget

```html
<script src="http://localhost:8000/widget.js"
  data-agent="<agent_id>" data-key="ab_…"
  data-title="Ask HR" data-color="#4f46e5" data-greeting="Hi! How can I help?" async></script>
```

A chat button appears in the bottom-right corner:
- answers stream in;
- the conversation continues across page loads (stored in the visitor's browser);
- **New** starts over;
- styles are isolated from the host page.

**Preview here** on the Publish tab runs the real widget on the page. Use a key limited to the agent and to your
site's origin: the key is visible in the page source.

## MCP server

Agents are exposed at `/mcp` (Streamable HTTP) with two tools:
- `list_agents`;
- `ask_agent(agent, message, conversation_id?)`, where `agent` is an id or exact name.

```bash
claude mcp add --transport http agent-builder http://localhost:8000/mcp --header "Authorization: Bearer ab_…"
```
Other clients use `{"type": "http", "url": "http://localhost:8000/mcp", "headers": {"Authorization": "Bearer ab_…"}}`. A
key limited to one agent only exposes that agent.

## Triggers

**Publish → Triggers** run the agent without anyone chatting:

| Type | How it fires | Message to the agent |
|---|---|---|
| **Schedule** | A cron expression in a time zone, e.g. `0 9 * * 1-5` in `Asia/Kolkata` = weekdays 09:00 IST. Presets available. | The fixed message you write. |
| **Webhook** | `POST /v1/hooks/<trigger_id>/<secret>` with a JSON body (the URL is shown on the card). Add `?wait=true` to get the answer in the response. | Your template, with `{{payload}}` (the whole body) and `{{field.path}}` filled from the JSON, e.g. *“New ticket from {{customer.name}}: {{subject}}”*. |

- **Send the result to:** optionally POST the result to a URL as `{trigger, agent_id, input, answer, structured, status, error, run_id}`.
- **Run now:** tests a trigger.
- **On each card:** the last run's status, a trace link, and the next scheduled time.
- **Scheduler:** checks once a minute, so schedules are accurate to about a minute.

## Slack

**Settings → Slack:**
1. Create a Slack app with bot scopes `app_mentions:read`, `chat:write` and `im:history`, and install it.
2. Save its **Bot token** and **Signing secret** as secrets: `SLACK_BOT_TOKEN`, `SLACK_SIGNING_SECRET`.
3. Event Subscriptions → Request URL `https://<your backend>/v1/slack/events`, bot events `app_mention` and
   `message.im`. Slack must be able to reach this URL, so for a laptop use a tunnel (e.g. ngrok or cloudflared).
4. Pick a **default agent**, and optionally **per-channel agents** (channel id → agent).

Behaviour:
- **Mentions and direct messages** get a reply in the thread.
- **Context:** each thread is its own conversation, so follow-ups in a thread keep context.
- **Ignored events:** Slack retries, duplicate events and bot messages.
- **Security:** every request's signature is checked, and requests older than 5 minutes are rejected.
- **Runs:** Slack runs appear under **Runs** as kind `slack`.
