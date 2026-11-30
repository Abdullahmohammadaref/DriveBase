# Bank files, phase 2: CAMT, MT940, detection, inspect/import, history

28 Nov 2026, branch `bank-file-import`. Nothing committed. Builds on phase 1 (`PHASE1_WALKTHROUGH.md`).

## What is new, in plain words

**The server reads CAMT and MT940 files.**
- Before: only StarMoney CSV. A bank's own statement file (XML or MT940) was refused.
- Now: CAMT (camt.053 statements and camt.052 reports, every version, as XML or inside a ZIP) and MT940 (`.sta`)
  are read. Only booked entries count (a "pending" CAMT entry is left out). Example: a camt.053 file with 5 entries,
  one of them pending, gives 4 rows.
- The format comes from the content, not the file name: an MT940 file called `export.csv` is read as MT940.

**The server finds the bank account by itself** (from rules; the settings screen for rules comes in phase 4):
1. the account inside the file (CAMT IBAN, MT940 `:25:`, a StarMoney account column),
2. an IBAN or account number in the file name,
3. a word the user typed (e.g. "volksbank") in the file name,
4. the bank account linked to a saved CSV format (phase 3),
5. otherwise unknown: the user picks.
An account number matches an IBAN that ends with it, and MT940's "BLZ/account" matches the German IBAN made of them.

**Two new endpoints** (`backend/manager/bank_import_api.py`, at `/api/bank-files`):
- `POST /api/bank-files/inspect` (field `file`): format, bank account found, own account(s), number of rows, first
  and last date, how many rows are new and how many are already in the app, the first 10 rows, problems, and
  whether this exact file was imported before. Saves nothing.
- `POST /api/bank-files/import` (fields `file`, optional `payment_method_id`, `source` = upload | folder,
  `is_auto_sync`): imports it. With no bank account chosen and none found, it is refused with code
  `unknown_account` instead of guessing. Answer: the same counts as before, plus the format and bank account used.
- The old `POST /api/transactions/import/csv/` keeps working and now also takes CAMT/MT940 files.

**Import history:** every import (new and old endpoint) is written to the new table `BankFileImport` (file name,
SHA-256 fingerprint, format, bank account, source, counts, who), in the same database step as the rows. `inspect`
uses it to say "already imported". Phase 4 uses it for "last import" in settings and so that two PCs don't import
the same file twice.

**Switching formats:** a StarMoney CSV imported first, then the CAMT file for the same days → 0 new rows (tested).

## Where the code is

| File | What |
|---|---|
| `backend/manager/bank_import/camt.py` | CAMT reader, ZIP reading with limits, safe XML parsing |
| `backend/manager/bank_import/mt940.py` | MT940 reader (written here, no new library) |
| `backend/manager/bank_import/detect.py` | format detection and bank account recognition |
| `backend/manager/bank_import/service.py` | `inspect`, `import_file` (history, account), `save_bank_file` |
| `backend/manager/bank_import_api.py` | the two endpoints; mounted in `backend/drivebase/urls.py` |
| `backend/manager/models.py` | `BankAccountRule`, `BankFileFormat`, `BankFileImport` (new tables) |
| `backend/manager/migrations/0091_bank_files.py` | the one migration for all three tables |
| `backend/manager/tests/test_bank_import.py` | now 61 tests (33 new) |

## Safety

- XML: a parser that never resolves entities and never loads anything from the network. Files with a DOCTYPE or
  ENTITY declaration are refused (tested with a "billion laughs" file).
- ZIP: at most 200 files and 50 MB unpacked in total. The limit is checked while unpacking, not trusted from the ZIP's
  own size fields. Password-protected or broken ZIPs are refused with a clear message.
- Uploads over 50 MB are refused.
- Tenant isolation: business B never sees business A's history, rules or bank accounts (a foreign bank account id
  gives 404). An employee without transactions access gets 403 on both endpoints.

## Proof you can rerun

```powershell
cd backend; ..\acar_venv\Scripts\python.exe manage.py test manager.tests.test_bank_import manager.tests.test_sync
```

- Bank import + sync tests: 66 tests, all pass. Full backend suite: 351 tests, all pass.
- `manage.py makemigrations --check`: no changes.

## Your local database

- Backed up first to `.agents/scratch/backup_2026-11-28_before_bank_import/db.sqlite3` (SQLite's own backup, safe
  while the server runs).
- `migrate` applied two migrations: **0091** (the three new, empty tables) and **0090**, which came from the
  committed `hardening` work but had never been run on this database. 0090 encrypts the stored mobile.de password.
  It uses the same key as your server (`FIELD_ENCRYPTION_KEY`, or one made from `SECRET_KEY`), so the app still reads
  it. No other data changed.

## Builder decisions

- **All three tables now, in one migration** (Part D says one migration). The rules and formats tables stay empty
  until phases 3 and 4.
- **A reference used twice in one file:** if date, amount, name and purpose are the same, it is one booking listed
  twice (counted once). If they differ, it is a second booking and is kept (key `REF|#2`). Some banks reuse MT940
  reference numbers; this keeps such bookings.
- **"NONREF", "NOTPROVIDED"** and similar placeholders count as no reference.
- **MT940 purpose:** the bank cuts the purpose into 27-character pieces, also inside words, so the pieces are joined
  without spaces ("Kundenn" + "r 99" → "Kundennr 99").
- **MT942** (today's bookings, not final) is refused with a message. **camt.054** (notifications) is not a
  statement and is refused too.
- **Activity log:** StarMoney CSV keeps its old wording (`test_sync.py` checks it). CAMT/MT940 are logged as
  "Bank file import: Sparkasse" / "Bank file auto-import: Sparkasse".
- A rule whose account numbers differ from the account inside the file is not chosen because of a name word in the
  file name.
- History `imported_by` is the logged-in user even for automatic imports (the activity log still says System).

## Not yet

- The upload window still accepts only `.csv` and needs a bank account chosen (phase 3 changes it to use `inspect`).
- Saved CSV formats and the teach screen: phase 3. Rules settings, folder sync: phase 4.

## Questions for the owner (still open)

1. From phase 1: should rows **without** a bank reference also be matched loosely, only against saved rows that have
   one? Without that, switching from CAMT to a CSV without references would save bookings twice.
2. From phase 1: OK to change the one line in `test_sync.py` that checks for "StarMoney Auto-Sync", in phase 4?
3. From the plan: is StarMoney's `camtTxId` the same as CAMT's `AcctSvcrRef`? One StarMoney CSV and one CAMT file
   from the bank for the same days would tell. Today the loose matching covers it either way.
