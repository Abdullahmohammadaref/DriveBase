# DriveBase — Claude Code Guide

Multi-tenant vehicle management platform for used-car dealerships in Germany, replacing a Microsoft Access app.
Backend: Python 3.12, Django 5.2, Django Ninja (not DRF), SQLite. Frontend: React 19, TypeScript, Vite 7, Tailwind 4, shadcn/ui, TanStack Query, React Hook Form + Zod, i18next. Desktop app: Tauri (`frontend/src-tauri/`).

Another agent (Gemini / Antigravity) also works in this repo, configured by `GEMINI.md`. This file is Claude's entrypoint. Leave `GEMINI.md`, `AGENTS.md` and `.agentrules` unchanged unless asked. Where they differ from this file, follow this file.

## Safety

- **Pushing to `master` deploys to production** (`.github/workflows/deploy.yml`, which also runs migrations on the server). Pushing a `v*` tag publishes a desktop release. Commit or push only when the user asks.
- Another agent may have uncommitted work here. Do not discard, stash or reset changes you did not make.
- `backend/db.sqlite3` holds local working data. Ask before deleting, resetting, restoring or bulk-editing it.
- `backend/.env` contains real SMTP credentials and the dev settings send real email. Do not read or print it; use `backend/.env.production.template` for variable names.
- `backend/manager/pdf_generators/*.py` is confidential: gitignored here and deployed from a separate private repo. Never add it to this repo. Edits there do not reach production through a push of this repo.

## Commands (PowerShell, from the repo root)

The virtualenv is `acar_venv/`.

| Task | Command |
| :--- | :--- |
| Backend server (:8000) | `cd backend; ..\acar_venv\Scripts\python.exe manage.py runserver` |
| Django check | `cd backend; ..\acar_venv\Scripts\python.exe manage.py check` |
| Backend tests | `cd backend; ..\acar_venv\Scripts\python.exe manage.py test manager.tests` |
| Frontend dev (:5173, proxies to :8000) | `cd frontend; npm run dev` |
| Type check + build | `cd frontend; npm run build` |
| Lint | `cd frontend; npm run lint` |
| E2E (needs both servers) | `cd frontend; npx playwright test` |

E2E tests run against the live local database, so ask before running them.

Before calling work done: backend changes pass the backend tests; frontend changes pass `npm run build`.

## Hard rules

1. **Tenant isolation:** scope every query and mutation to `request.user.business`, and check ownership before mutating. Expose the per-business `internal_id`, never the database pk.
2. **Money:** `Decimal`, never `float`. Gross = net × (1 + rate); net = gross / (1 + rate). Handle `TaxPercentage.is_no_tax`.
3. **i18n:** no hardcoded user-visible strings. Use `t('key')` and add the key to all of `frontend/src/locales/{de,en,tr,ar}.json` (`de` default, `ar` is RTL). Model `verbose_name` uses `gettext_lazy`.
4. **PDFs:** six German legal documents (ReportLab, `num2words` in German). Never change layout or coordinates without explicit approval.
5. **Migrations:** never edit an applied one. New model fields are nullable/blank.
6. **API:** thin Ninja handlers, CSRF stays on, never return password hashes, approval tokens or session IDs. Do not remove or rename endpoints without a migration plan.
7. **Frontend:** call the API through `frontend/src/lib/api.ts`, no `any`, no new state library without approval.
8. Preserve existing comments, docstrings and TODOs.
9. **UX:** high information density, dropdowns over free text, light mode on large desktop screens.

## Where things are

- `backend/manager/` is the only Django app. `models.py` is the **source of truth** for data. Routers (`*_api.py`) are mounted in `backend/drivebase/urls.py`. The old Django template pages (`views.py`, `manager/urls.py`) were removed on 27 Nov 2026; everything goes through the Ninja routers.
- `frontend/src/`: `App.tsx` (routes, `/:business_slug/:locale/...`), `pages/`, `components/`, `hooks/`, `lib/`, `types/`.

Read what the task needs (this replaces "read everything first" in the other agent files; these documents are large):

| Need | File |
| :--- | :--- |
| Find a file or module | `PROJECT_MAP.md` (may lag the code) |
| Patterns for API, components, forms | `.agents/developer_guide.md` |
| Product behaviour, business rules | `.agents/idea.md` |
| UI tokens and components | `.agents/design-system/` |
| Full coding conventions | `.agentrules` §3–§8 |
| Past plans and decisions | `.agents/plans/`, `.agents/artifacts/` |
| Setup and API overview | `README.md` |

`schema.prisma` is a local, gitignored reference copy that is missing newer models. Check `models.py` instead.

## Project skills

Skills live in `.agents/skills/<name>/SKILL.md`. They are not auto-loaded in Claude Code: read the file when the task matches.

| Task | Skills |
| :--- | :--- |
| Django models, ORM, security | `django-expert`, `django-patterns`, `django-security` |
| API design | `api-design`, `backend-engineering` |
| Database schema | `database-engineering`, `database-schema-designer`, `data-modeling` |
| React and UI | `react-writing-code`, `react-components`, `react-ui-patterns`, `frontend-design`, `tailwind-css` |
| Forms | `designing-zod-schemas` |
| i18n / RTL | `i18n`, `localization-i18n` |
| Tests | `drivebase-testing-framework`, `react-testing`, `typescript-testing` |
| Backup restore | `dealership-data-restore` |
| PDF, mobile.de, tenancy | `nano-pdf`, `mobile-de-api`, `multi-tenant-architecture` |
| Refactoring | `clean-code`, `refactoring-patterns` |

Generic advice in a skill (for example Django REST Framework) loses to the rules above.

## Code intelligence

Use one engine per question.

| Need | Tool |
| :--- | :--- |
| Read source, locate symbols, trace calls, fix bugs (default) | `codegraph_explore` |
| Before changing a model, shared function or API contract; renames | GitNexus: `impact`, `context`, `rename`, `detect_changes` |
| Architecture, coupling, god nodes, PR triage | Graphify: `god_nodes`, `get_community`, `query_graph` |

The other docs call the GitNexus tools `gitnexus_impact` etc.; here they appear as `mcp__gitnexus__impact` etc. GitNexus how-to guides are in `.claude/skills/gitnexus/`.

- Run `impact` (direction `upstream`) before editing shared symbols and tell the user the blast radius; warn first if risk is HIGH or CRITICAL. Skip it for styling, translations and isolated leaf components.
- Run `detect_changes` before any commit.
- Rename symbols with GitNexus `rename`, not find-and-replace.
- Refresh an engine before querying it, and again after editing code:
  - `codegraph sync`
  - `npx gitnexus analyze --index-only` (without this flag it rewrites `CLAUDE.md` and `AGENTS.md`)
  - `python -m graphify update .` (system Python, not `acar_venv`)
- If an engine's tools are unavailable, say so and continue with CodeGraph and search.

## Housekeeping

- Temporary scripts go in `.agents/scratch/`, never the root, `backend/` or `scripts/`.
- Save plans and walkthroughs to `.agents/artifacts/<topic>/`. Do not edit existing artifacts unless asked.
- After structural changes, update `README.md` and `PROJECT_MAP.md` (and `schema.prisma` for model changes).
- A fresh git worktree lacks gitignored files (`pdf_generators`, `.env`, database, `acar_venv`, `node_modules`), so the backend will not run there.
