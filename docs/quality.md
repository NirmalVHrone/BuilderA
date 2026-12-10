# Quality: runs, traces, cost, evals and versions

Tools to see what agents actually do, measure whether they get better or worse, and undo changes.

## Runs and traces

Every agent run is recorded: chat messages, Builder Assistant turns, eval cases, API and widget calls, MCP calls,
triggers, Slack messages and workflow runs.

- **Under each reply in chat** you see `duration · tokens · cost · trace`.
- **Runs** (sidebar) lists all runs with totals: runs, errors, average duration, tokens and cost. Filter by agent
  (also via an agent's **Runs** tab) or by kind (`chat`, `builder`, `eval`, `judge`, `api`, `widget`, `mcp`,
  `trigger`, `slack`, `workflow`).
- **Trace view** (click a run): a timeline of every step, including steps inside sub-agents (indented):

  | Step | Shows |
  |---|---|
  | Model call | model, input/output tokens, cost, the tools it chose to call, its text |
  | Tool call | input, output, duration, errors |
  | Workflow step | node name, output, duration |

### Cost

Cost = tokens × the model's price. Built-in prices (USD per million tokens, input / output):

| Model | Price |
|---|---|
| claude-opus-5-5 | $4 / $20 |
| claude-sonnet-5-5 | $2 / $10 |
| claude-haiku-5-5 | $0.10 / $0.50 |
| claude-fable-5-2 | $8 / $40 |
| claude-opus-5, claude-opus-4-8 | $5 / $25 |

Other models show “–” unless you add prices in `backend/.env`:

```bash
MODEL_PRICES={"gpt-5": [1.25, 10], "my-model": [0.5, 1.5]}
```

## Evals

An agent's **Evals** tab holds test cases. Each test case is a user message plus a check:

| Check | Passes when |
|---|---|
| **AI judge** | The agent's own model decides the answer meets your criteria (e.g. *“States 12 days and mentions the medical certificate”*). |
| **Contains** | Every line of *Expected* appears in the answer (case-insensitive). |
| **Does not contain** | None of the lines appear. Useful for “must not reveal salaries”. |
| **Matches regex** | The answer matches the pattern. |

**Run all** runs every case as a fresh conversation, then shows *passed / total*, each failure with its reason and
answer, a trace link per case, the cost, and which **agent version** was tested. Earlier runs stay listed so you can
compare.

Typical loop: write 5–10 cases (typical questions, edge cases, things to refuse) → run → change the prompt or a skill
→ run again → keep the change only if the score holds or improves.

The **Builder Assistant** can write test cases (`create_eval_cases`, with your approval) and run them (`run_evals`).
After creating an agent it offers to do this, then explains failures and proposes fixes.

## Versions (History)

Every saved change to an agent creates a version, whether from the form, the Builder Assistant, a plugin install or
a restore. Saving without changes creates nothing. The agent's **History** tab:

- lists versions with what caused them (*Edited*, *Created by Builder Assistant*, *Installed from plugin …*);
- shows, for any older version, the fields that differ from the current one, side by side;
- **Restore** puts an old configuration back, as a new version, so a restore can itself be undone.

Versioned fields: name, description, instructions, provider/model, knowledge bases, skills, tools, guardrails, memory,
structured-output schema.
