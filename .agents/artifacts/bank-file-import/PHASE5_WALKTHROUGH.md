# Bank files, phase 5: finish (summary of all phases)

28 Nov 2026, branch `bank-file-import` (made from `hardening` at f88afe5). **Nothing committed, nothing pushed.**
Walkthroughs of each phase: `PHASE1_WALKTHROUGH.md` … `PHASE4_WALKTHROUGH.md` in this folder.

## What the dealer gets, in one minute

- **Any bank file:** CAMT (XML or ZIP), MT940 and any CSV. A CSV format the app has never seen is taught once on a
  screen where everything is pre-filled and a live preview shows how the rows will be saved; after that it is
  recognised automatically. StarMoney's CSV is just one ready-made format; the word "StarMoney" is gone from the app's
  texts.
- **The app finds the bank account by itself** (account number inside the file or in the file name, or a word the user
  typed); uploads can always change it.
- **No doubles, no lost bookings:** the bank's own reference is the key where the file has one; identical rows without
  one are counted (two €12 car washes → both kept); importing a file again, or switching from StarMoney CSV to CAMT,
  adds nothing twice. "Your yes needed" 5 is settled (keep both); audit checks D4 and D5 pass.
- **Settings → Bank files:** one line per bank account (account numbers, words, last import, folder switch), saved CSV
  formats, and in the desktop app the folder and the accounts found there that are not set up yet (one grey line per
  account).
- **Desktop bank files folder:** new files of switched-on accounts are imported automatically; two PCs never import the
  same file twice; the first time an account is switched on, only its newest file is imported. The old StarMoney
  folder settings are moved over once on the first start (the old file is kept).

## Final checks (28 Nov 2026)

| Check | Result |
|---|---|
| `manage.py test manager.tests` | 376 tests, all pass (66 of them in `test_bank_import.py`) |
| `manage.py makemigrations --check` / `manage.py check` | no changes / no issues |
| `npm run lint` / `npm run build` | 0 problems / passes |
| `cargo check` (desktop) | passes |
| Browser, copy of the database | upload window and settings in English and German; the only console errors are 404s for the business logo (the copy has no media files) |
| Desktop app, isolated test build | move-over, live import, unknown account, second PC, unknown format: all work (see phase 4); found and fixed 2 bugs |
| Audit checks D1–D7 (`.agents/scratch/numbers_audit/`) | all pass (D4, D5 failed before) |
| GitNexus `detect_changes` | 18 tracked files; affected flows only on the transactions page, the upload window, the settings page and the desktop folder sync |

Docs updated: `README.md` (features, structure, desktop commands, API, data model, tests), `PROJECT_MAP.md`,
`.agents/artifacts/numbers-audit/NEXT-STEPS.md` (status line; item 5 settled), local `schema.prisma` (gitignored).

## What a commit would contain

- Backend: `backend/manager/bank_import/` (new), `bank_import_api.py` (new), `migrations/0091_bank_files.py` (new: three
  new tables only), `tests/test_bank_import.py` (new), `models.py`, `transaction_api.py`, `drivebase/urls.py`.
- Frontend: `BankFormatDialog.tsx`, `BankFilesSettingsCard.tsx`, `useBankFiles.ts`, `useBankFileSync.ts`,
  `bankFileMatching.ts`, `types/bankFiles.ts` (new); `ImportTransactionsModal.tsx`, `TransactionsPage.tsx`,
  `BusinessSettingsPage.tsx`, `lib/desktop/platform.ts`, four locale files; removed `useStarMoneySync.ts` and
  `StarMoneySyncSettingsCard.tsx`.
- Desktop: `frontend/src-tauri/src/lib.rs`.
- Docs: README, PROJECT_MAP, NEXT-STEPS, this folder (plan rename `PLAN.md` → `BANK_FILE_IMPORT_PLAN.md` was already
  staged before the work started, plus the five walkthroughs).
- **Not part of this work, left out:** `.agents/skills/unslop/`, `.mcp.json`, `.claude/launch.json` (untracked before
  the work started).

## When it goes live (for later; a push to `master` deploys)

1. **Server first.** The deploy runs migration 0091 (three new, empty tables). Uploads then accept CAMT/MT940/any CSV.
   Older desktop builds keep working: the old address `/api/transactions/import/csv/` stays.
2. **Then the desktop release** (`v*` tag). The new desktop app uses the new `/api/bank-files/...` addresses, so the
   server must have them first. On its first start on the dealer's PC it moves the old StarMoney settings over: its
   bank becomes a server rule (switched on), files the old sync imported count as done, newer files are imported.

## Your answers, built 29 Nov 2026

1. **Activity log:** every import is now logged as "Bank file import: …" / "Bank file auto-import: …", StarMoney CSV
   included (the format is in the log details). `test_sync.py` checks the new wording (one line, in both copies of its
   class). The word "StarMoney" no longer shows anywhere in the app.
2. **Button:** "Bankdatei importieren" / "Import bank file" (and Turkish, Arabic, which had no text before). The
   browser-test helper looks for the new text and also accepts the German dialog title "Buchungen importieren".
3. **Rows without a bank reference** now match loosely too (same day, amount and name), but **only against saved rows
   that have a reference**. So CAMT now and a CSV without references later adds nothing twice, while two rows without
   references are never glued together. New tests: `test_a_csv_without_references_after_camt_adds_nothing`,
   `test_rows_without_references_are_never_glued_together`.

Checks after these changes: 378 backend tests and audit checks D1–D7 pass; type check, lint (0 problems) and build pass.

## Still open (needs you, at the end)

4. One real StarMoney CSV + CAMT file pair from the bank for the same days would show whether `camtTxId` equals CAMT's
   `AcctSvcrRef`. The loose matching covers it either way.

## Noticed, not changed

- `frontend/src/locales/en.json` has the key `unexpectedError` twice in one section (harmless).
- `useImportTransactions` in `frontend/src/hooks/useTransactions.ts` is no longer used by any screen (the upload window
  uses the new endpoint). Left in place.
