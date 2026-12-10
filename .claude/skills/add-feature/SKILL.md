---
name: add-feature
description: Checklist for adding or changing a feature in Agent Builder end to end (model + migration, API, client, UI, tests, docs) without breaking the user's existing data.
---

# Add a feature end to end

1. **Data model** (`backend/app/models.py`): new tables are created automatically. New **columns on existing
   tables** must also go in `_ADDED_COLUMNS` in `backend/app/db.py`; the user has a live database.
2. **Logic** in `backend/app/services/` (or `agents/` for agent behaviour). Agent runs outside chat go through
   `agents/runner.py:run_agent` (traced). Outbound HTTP: call `services.security.check_url()` first.
3. **API** in `backend/app/routers/<area>.py`; include new routers in `main.py`. Decide the role: admin-only paths
   live under `/api/users|secrets|settings`, and viewers can only read and chat (see `require_login` in `main.py`).
4. **Client**: add types and calls to `frontend/src/lib/api.ts`. Never call `fetch` directly from components.
5. **UI**: reuse `components/ui.tsx`. Dynamic routes use `page.tsx` (Suspense) + `view.tsx`. Lists that the Builder
   can change call `useLibraryChanged(reload)`. If the Builder Assistant should be able to do it, add an
   approval-gated tool in `agents/builder_assistant.py` (and list it in `MUTATING_TOOLS`).
6. **Plugins**: if it's part of an agent/skill/tool definition, carry it through `services/plugins.py` (manifest,
   install, export) and `services/plugin_folder.py` (frontmatter read/write).
7. **Tests**: add or extend a suite in `backend/tests/` (see the `test` skill), then run `tests/run_all.py` and the
   frontend checks.
8. **Verify in a browser** (see the `run-app` skill) for anything visible.
9. **Docs**: update the relevant `docs/*.md`, plus `docs/api.md` for endpoints and `CLAUDE.md` for new conventions or
   gotchas.
