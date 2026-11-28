# Claude Code chat, 27–28 Nov 2026: dealer documents (all 4 phases) and the commits

A condensed record of this chat for the next agent (not word for word). The details live in the repo files named below.

## What the user asked

Build the "dealer documents" feature from `.agents/artifacts/document-templates/plan.md`, following `CLAUDE.md`, one phase at a time, with a stop and the user's OK after each phase. Rules the user set:
- New branch `document-templates` from the then-current tip of `security-fixes`. Don't touch master, don't push, commit only when asked.
- `backend/manager/pdf_generators/*.py` is confidential: call it, never open, copy or commit it. Never change the first dealer's PDF layout.
- Tenant isolation everywhere (business B gets 404 for business A's things), internal_id not pk, Decimal money, new data in new tables only (no Business columns; migration 0081 imports the real Business model), files in the database (BinaryField), old `/vehicles/{id}/pdf/*` addresses and the e-invoice keep working, all texts in de/en/tr/ar, no `any`, API calls through `frontend/src/lib/api.ts`.
- Back up `backend/db.sqlite3` into `.agents/scratch/` before migrations. Ask before E2E tests. Don't read `backend/.env`.
- Write to the user in short plain sentences ("wrong today → should be", with an example), without file names or code terms unless asked.

## What was built (all on branch `document-templates`)

Walkthroughs for each phase: `.agents/artifacts/document-templates/phase-1.md` … `phase-4.md`.

**Phase 1, server.** New tables (migration 0088): DocumentTemplate, DocumentTemplateFile, DocumentField, DocumentButton(+Item), SavedDocument. Code in `backend/manager/documents/` (values, words, conditions, pdf_forms, code_kind, service, samples, setup) and `documents_api.py`. Kind "code" calls the first dealer's private generators unchanged. Command `setup_code_documents` created their 6 documents and 4 buttons. Command `check_code_documents` compared old vs new PDFs as pictures: 819 documents, 830 pages, all identical (80 could not be made either way: sale contract and binding order crash in the private code for unsold cars). Old addresses and the e-invoice now go through the business's own documents. New amount-in-words helper ("einhunderteintausend" fix).

**Phase 2, window.** "Generate Documents" (`ContractModal.tsx`) builds buttons, region question and "fill in first" list from the server, and asks "saved original or new version" when something changed. The first dealer sees the same window as before.

**Phase 3, settings.** Managers set up documents, buttons and fields in business settings (`frontend/src/components/settings/documents/`). Built-in ("code") documents stay administrator-only.

**Phase 4, extras (user chose all four).** Migration 0089.
- Region suggested from the buyer's country (`DocumentCountryRegion`, own table because migration 0081 seeds countries with the real model).
- Boxes placed in the app on any PDF (pdf.js 4.10.38).
- Switch-over tools: a document can "replace" a built-in one; switch / switch back; `compare_replacement_documents` makes side-by-side pictures. **Waits for the first dealer's blank PDFs from the user.**
- Word templates: `{{field name}}`, `{{wenn …}}…{{sonst}}…{{ende}}`, filled with python-docx and turned into PDF by LibreOffice. Dockerfile installs LibreOffice and fonts; `python-docx==1.2.0` in requirements; LibreOffice was installed on the user's PC (winget).
- Not built: a starter set of contracts (needs a lawyer).

Checks at the end: 288 backend tests pass, frontend lint clean on new code, build passes. Every phase was clicked through in the browser on a deleted copy of the local database (test user via the DEBUG-only `/api/auth/debug-login`, because the real login needs an email approval).

## Local database

Migrations 0086–0089 applied to `backend/db.sqlite3`. Backups: `.agents/scratch/backup_2026-11-27_before_document_templates/` and `.agents/scratch/backup_2026-11-27_before_documents_phase4/`. The first dealer (local business id 1) got its setup; no test data was left in the real database.

## Commits (user said "Yes, commit")

On `document-templates`, after splitting the 10 files that held both pieces of work part by part:
1. `05f5b25` fix(security): full app check fixes and accounting access switch
2. `3784240` feat(documents): per-business dealer documents (PDF forms, Word files, built-in kind for the first dealer)

Then `security-fixes` was moved forward to `05f5b25` (user said "Yes, move it"). Nothing pushed; master untouched.
Left uncommitted on purpose: `GEMINI.md` (changed by someone else), `.mcp.json`, `.claude/launch.json`, `.agents/skills/unslop/`.

## Open items for the next agent

- **Before going live:** run `python manage.py setup_code_documents --business "<name>"` on the server right after migrating, or the first dealer's document buttons answer "not found". The user hasn't decided whether to add this to the deploy.
- First-dealer switch-over needs their blank PDFs (or Word files) from the user.
- Check each Word template's preview once on the server (LibreOffice swaps fonts like Calibri for look-alikes).
- A document not in any button doesn't show in the window when the business has buttons for that side (the UI warns about this).
- Earlier open items from other work are in `.agents/artifacts/numbers-audit/NEXT-STEPS.md`.
