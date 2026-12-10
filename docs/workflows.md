# Workflows

A workflow chains steps on a canvas, for example: *classify a request → send it to the right agent → polish the
reply*. It runs as a LangGraph graph.

**Workflows → New workflow** opens the editor:

| Area | Use |
|---|---|
| Left palette | Add a step. |
| Canvas | Drag from a step's right dot to another step to connect them. Drag steps to arrange. |
| Right panel | Settings of the selected step, or the label of the selected connection. |
| Bottom bar | Test input → **Run**. Steps turn green as they finish, red on error; branches not taken fade. The result and a trace link appear below. |

**Save** shows any problems (missing connections, unlabelled branches, loops); **Run** saves first and won't start
until the problems are fixed.

## Steps

| Step | Settings | Result |
|---|---|---|
| **Input** | — | The run input. Every workflow has exactly one. |
| **Agent** | An agent from your library + the message to send (default `{{input}}`) | The agent's answer. If the agent has a structured-output schema, its JSON. |
| **Prompt** | A prompt, optional provider/model | One model call without tools. |
| **Router** | How to decide, the routes (one per line), the text to classify | One of the route names. Connect one line per route and label each line. |
| **Condition** | Text to check, the test (contains, doesn't contain, equals, regex, is not empty), a value | `true` / `false`. Connect a `true` and a `false` line. |
| **Output** | Result template (blank = previous step's result) | The workflow's result. You may have several (one per branch); the one reached is returned. |

## Templates

Any text field can use:
- `{{input}}`: the workflow input;
- `{{step_id}}`: another step's result (each step's id is shown under its name);
- `{{step_id.field}}`: a field from a step's JSON result, e.g. `{{billing.reply}}`.

## Rules
- Steps flow forward: no loops. Only routers and conditions branch, and other steps have one outgoing connection.
- Each Agent step runs the agent as a fresh conversation and has its own trace. The workflow's own trace (kind
  `workflow`) lists every step with its result and duration, plus the model calls of Prompt and Router steps, and the
  total cost.

API: see [api.md](api.md#workflows).
