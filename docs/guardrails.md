# Guardrails, memory and structured output

Per-agent settings at the bottom of the agent form.

## Guardrails

| Guardrail | What it does |
|---|---|
| **Require approval: HTTP methods** | HTTP tools using the ticked methods (POST, PUT, PATCH, DELETE) pause the chat with an approval card before they run. |
| **Require approval: tool name patterns** | Tools whose names match a pattern pause the same way. Use `*` wildcards: `delete_*`, `github__*`, `*` (every tool). Tool names appear in traces. |
| **Protect personal data** | Email addresses, phone numbers, card numbers and IP addresses in the **user's message** are handled before the model sees them. Optionally also in **tool results**. |
| **Max tool calls / max model calls** | Per message. When the tool limit is hit, further tool calls are refused and the model is told to answer with what it has. When the model-call limit is hit, the run ends. |
| **Blocked topics** | If the message contains one of these phrases (case-insensitive), the agent replies with your fixed message **without calling the model**. |

Personal-data options: **replace** (`[REDACTED_EMAIL]`), **mask** (keeps the last characters), **hash**, or **block**
(refuse the message).

### Approvals in chat
An approval card shows the tool and its arguments, with three choices:
- **Approve** runs it.
- **Edit** lets you change the arguments first.
- **Reject** gives a reason, which goes back to the model.

Typing a reply instead of using the buttons counts as rejecting, with your text as the reason. Waiting approvals are
saved with the conversation, so you can come back later.

Approvals need a person. In the API, widget, triggers and Slack nobody can approve, so a paused run stops there; the
widget tells the user. Use approval-gated tools for in-app agents, or rely on other guardrails for unattended ones.

Guardrails are saved in agent versions, and plugins can ship them (`guardrails:` in an agent's frontmatter; see
[plugins.md](plugins.md)).

## Long-term memory

Turn on **Long-term memory** and the agent gets three tools:

| Tool | Use |
|---|---|
| `remember(fact)` | Saves a lasting fact: a preference, role, ongoing project, decision. |
| `recall(query)` | Finds earlier facts by meaning. |
| `forget(memory_id)` | Deletes a fact. |

The 20 most recent memories are also included in the agent's instructions on every run. Memories belong to the agent
and are shared by everyone who chats with it. The agent form lists them and lets you delete any.

## Structured output

Give an agent a **JSON Schema** (the form has templates: ticket triage, answer + sources, extract contact). Every
final answer is then a JSON object matching it:

- in chat it's shown as a formatted JSON block;
- the API returns it in `structured`;
- trigger deliveries include it;
- workflows can read fields with `{{node_id.field}}`.

Claude models use the provider's native structured output (`output_config.format`), so the schema is enforced while
generating, not by forcing a tool call. The top level must be `{"type": "object", …}`.
