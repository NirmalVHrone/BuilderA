---
name: run-app
description: Start Agent Builder locally, check it is healthy, or run an isolated copy (fake model, separate data and ports) for UI testing without touching the user's running app.
---

# Run the app

## Normal use
1. First time on this machine: `./scripts/bootstrap.sh`.
2. `./dev.sh` starts the backend on :8000 (auto-reload) and the frontend on :3000.
3. Health: `curl -s localhost:8000/api/health`. Model access: `curl -s localhost:8000/api/providers/check`. This shows
   whether each provider key is set **and** reachable (some networks block api.openai.com).

If :8000/:3000 are already in use, the user is probably running `./dev.sh`. **Don't kill it**; use their app, or an
isolated copy as below.

## Isolated copy (for UI tests or experiments)
1. Backend with a scripted model on another port and a throwaway data dir: copy `backend/tests/launch_p4.py`, and change
   `PORT`, `DATA_DIR` and the script function to what you need. `CORS_ORIGINS` must include the frontend copy's origin.
2. Frontend copy:
   ```bash
   mkdir -p $TMP/fe && cp -R frontend/{src,public,package.json,package-lock.json,next.config.ts,tsconfig.json,eslint.config.mjs,next-env.d.ts} $TMP/fe/
   cp -cR frontend/node_modules $TMP/fe/node_modules        # APFS clone; Turbopack rejects symlinks
   cd $TMP/fe && NEXT_PUBLIC_API_URL=http://localhost:<port> npx next build && NEXT_PUBLIC_API_URL=http://localhost:<port> npx next start -p 3100
   ```
3. Drive it with Playwright using the installed Chrome: `uv run --with playwright python script.py` with
   `p.chromium.launch(channel="chrome", headless=True)`. Check for `pageerror` events and take screenshots.
4. Stop your servers and delete the temp copy afterwards.
