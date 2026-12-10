---
name: test
description: Run Agent Builder's backend test suites and frontend checks, or write a new backend test suite with the scripted fake model.
---

# Test

## Run
- Everything: `cd backend && uv run python tests/run_all.py` (~2 min; 12 suites, ~200 checks; no API keys or network needed).
- A subset: `uv run python tests/run_all.py phase6 builder` (matches suite names).
- Frontend: `cd frontend && npx tsc --noEmit && npm run lint && npm run build`. All three must be clean.

A failing suite prints its FAIL lines (or the last 15 lines on a crash); temp files are kept for inspection.

## Write a new suite
1. Copy the shape of `backend/tests/phase5a_test.py`:
   - set `DATA_DIR` to `TMP + "/data_<name>"` and remove it at the start;
   - `import fakemodel` and `fakemodel.patch(script)`, where `script(messages)` returns the `AIMessage` the "model"
     should produce (text, or `tool_calls=[{"id", "name", "args"}]`);
   - use `fastapi.testclient.TestClient(app)` and print one `PASS <what>` / `FAIL <what>` line per check.
2. For SSE endpoints, parse events: `[(b.split("\n")[0][7:], json.loads(b.split("\n")[1][6:])) for b in r.text.strip().split("\n\n")]`.
3. External services: start a small `http.server` mock in a thread, and point the feature's `*_API_URL` env var at it
   (see `phase7_test.py`).
4. Register the suite in `SUITES` in `tests/run_all.py`.

Watch out: a FAIL can be a test assumption (e.g. selecting "the last textarea" hits the hidden side panel). Check
what the app actually did before changing app code.
