# Bank files, phase 1: server core

28 Nov 2026, branch `bank-file-import` (made from `hardening` at f88afe5). Nothing committed. No migration, no change to
`backend/db.sqlite3` (all tests run on a throwaway test database).

## What changed, in plain words

**Two identical payments on one day**
- Wrong before: a file with two €12 car washes on 05.03. (same name, same purpose, no bank ID) saved only one. The
  second was dropped as a "duplicate".
- Now: both are saved. The first keeps the key it always had, the second gets "number 2" (`…|Autowaesche|#2`).
  Importing the same file again adds nothing. Rows saved before this change are still recognised, so a re-import of
  an old file adds only the car wash that was dropped back then.
- Same fix for two payments whose purpose differs only after the 50th character (audit check D5).

**A booking whose bank reference changed** (e.g. later switching from StarMoney CSV to CAMT files)
- Wrong before: a new reference meant a new row, so the same booking could be saved twice.
- Now: if the reference is new, the app looks for a saved imported row with the same booking date, the same amount
  and the same name (upper/lower case, spaces and punctuation ignored). Identical bookings are counted the same way
  (two saved car washes + a file with three → one new). Rows typed in by hand are never matched.

**Everything else stays the same for StarMoney CSV files:** same rows, same keys, same descriptions, same currency
labels, same numbers, same messages, same activity log entry. The upload window and the desktop folder sync still
call `POST /api/transactions/import/csv/`, which is now a thin wrapper.

## Where the code is

| File | What |
|---|---|
| `backend/manager/bank_import/rows.py` | `BankRow`, `BankFile`, `BankFileError` (what every parser produces) |
| `backend/manager/bank_import/csv_formats.py` | StarMoney CSV reader, amount/date readers (moved from `transaction_api.py`) |
| `backend/manager/bank_import/detect.py` | which format a file is (phase 1: StarMoney CSV or unknown) |
| `backend/manager/bank_import/keys.py` | duplicate keys, counting, the two-pass matching |
| `backend/manager/bank_import/service.py` | `import_file`: parse → match → save (saving code moved unchanged) |
| `backend/manager/transaction_api.py` | `import_transactions_csv` is now ~95 lines instead of ~485 |
| `backend/manager/tests/test_bank_import.py` | 28 tests |

## Proof you can rerun

```powershell
cd backend; ..\acar_venv\Scripts\python.exe manage.py test manager.tests.test_bank_import manager.tests.test_sync
```

- `StarMoneySameAsBeforeTests` (16 tests) were written first and **passed against the old importer** before any code
  moved. They pass unchanged on the new code.
- `CountingTests` and `LooseMatchTests` (12 tests): 8 of them failed on the old importer (as they should), all pass now.
- `test_sync.py` passes unchanged.
- Audit checks D1–D7 (`.agents/scratch/numbers_audit/`) all pass; D4 and D5 failed before.
- Full backend suite (`manage.py test manager.tests`): 318 tests, all pass.

## Small differences on purpose (all were bugs)

- A date that does not exist (`32.13.2026`) is now one row error. Before, it made the whole import fail with
  "Failed to save transactions".
- Column names with spaces around them (`" Betrag "`) are now recognised. Before, every row failed.
- A row with an error no longer creates a new currency; a currency cell with only spaces no longer creates an empty
  currency.
- The same bank ID twice in one file with two different amounts is now handled the same way every time (second row
  saved under "ID|amount").

## Builder decisions (the plan left them open)

- The same bank reference twice in one file with the same amount counts as one booking listed twice (as before).
  This protects against overlapping files, e.g. two CAMT files for the same day inside one ZIP.
- The duplicate key always uses the saved description (`description[:50]`). For StarMoney that is purpose line 1, as
  before. For CAMT/MT940/new CSV formats it will be the full purpose.
- When a new reference matches an old row stored under the date|amount|name|purpose key, `|#2`, `|#3` keys are tried
  too, so rows saved after this change are recognised the same way.

## Questions for the owner

1. **Switching to a file type without bank references.** The plan's loose matching only runs for rows that have a
   reference. So: CAMT now (references) and later a CSV without references → the same bookings would be saved twice.
   Option: also match rows without a reference, but only against saved rows that have a reference. Yes or no?
2. **"StarMoney" in the activity log.** The log still says "StarMoney Import: Sparkasse" / "StarMoney Auto-Sync".
   `test_sync.py` checks for "StarMoney Auto-Sync", and the plan says it must pass unchanged. Phase 4 removes the word
   from the app. OK to change that one test line in phase 4 (e.g. to "Bank file auto-import")?

## Blast radius (GitNexus)

- GitNexus calls `import_transactions_csv` CRITICAL, but its list is noise (it counts the whole file, e.g. document
  functions). By search, the real callers are 2 frontend calls (`useImportTransactions`, `useStarMoneySync`) and 2
  test files (`test_sync.py`, the scratch audit checks). The endpoint's address, form fields and answer are unchanged.
- `Transaction` (CRITICAL, 36 direct users) and `PaymentMethod` were **not** changed.
