# Bank files, phase 3: any CSV, the teach screen, the new upload window

28 Nov 2026, branch `bank-file-import`. Nothing committed. Builds on phases 1 and 2.

## What is new, in plain words

**Any CSV file can be imported.**
- Before: a CSV that was not StarMoney was refused ("missing essential columns").
- Now: the app guesses how the file is built and opens the **teach screen**, with every choice filled in. The user
  checks a live preview ("05.03.2026 · −49,99 € · Telekom GmbH · Rechnung 4711"), types a name and saves. The import
  then runs. The next file with the same header row is recognised automatically: no teaching, no questions.

**How the guess works** (fixed rules, no machine learning; everything is a suggestion the user checks):
encoding (UTF-8, else Windows), separator (the one that gives the same number of columns on almost every line),
header row (first row of words followed by rows with dates or amounts, so account lines above the table are skipped),
date columns (every value fits one date format; "Valuta"/"Wert…" = value date), money columns (every value is a
number; the last separator with 1–2 digits after it is the decimal mark), money in/out columns ("Soll"/"Haben"),
sign columns (S/H, D/C, +/−), name and purpose by header words (else the longest texts are the purpose), bank
reference (all different, never empty), own account (one repeated IBAN), currency (3-letter codes). If every amount
looks like "1.234", the screen asks one question with that example.

**The new upload window** (Transactions → Import CSV):
- Takes `.csv .txt .xml .zip .sta .mt940`. No "StarMoney" anywhere.
- After choosing a file it shows: format, number of bookings, date range, how many are new and how many are already in
  the app, the account in the file, rows that cannot be read, and "this exact file was imported on …".
- The bank account is pre-selected when the app finds it (and says how: account in the file, account number or word
  in the file name, or the bank account saved with the format). The user can change it.
- A new CSV format opens the teach screen by itself.
- The result is shown in the user's language: "3 new, 0 updated, 0 unchanged, 0 errors".

**Server, new endpoints** (all scoped to the business, transactions access):
`GET/POST /api/bank-files/formats`, `PATCH/DELETE /api/bank-files/formats/{id}` (rename, change or remove the
bank account, delete; deleting keeps the imported rows), `POST /api/bank-files/formats/preview` (live preview).
`inspect` now returns the guess for an unknown CSV, and the saved format's name for a known one.
The old endpoint `POST /api/transactions/import/csv/` reads saved formats too, so the desktop folder sync can use
them.

## Checked in the browser (copy of the database, email off)

On a copy of `db.sqlite3` (backend port 8013, frontend 5198, signed in with a session made on the copy):
1. An unknown CSV with three account lines above the table: the teach screen opened by itself and every choice was
   right (header row 5, booking and value date, name, purpose, amount, currency).
2. Decimal mark switched to "point": the preview showed "no row can be read" and the three rows by number. Back to
   "comma": the rows were right again.
3. Name and bank account entered, "Save format and import": format saved, file read again, import done.
   "Saved CSV format: Test-Bank CSV · Bookings: 3 · 3 new" and "3 new, 0 updated, 0 unchanged, 0 errors". The rows
   appeared in the list.
4. The same file again: recognised at once, "0 new, 3 already there", "This exact file was imported on 28.11.2026".
5. In German with a CAMT file: all texts German, the pending entry left out, the account in the file shown,
   "Bitte das Bankkonto wählen." (no rule yet).
Console: no errors except a 404 for the business logo (the copy has no media files). Afterwards the copy, the session
and the launch entries were deleted.

## Where the code is

| File | What |
|---|---|
| `backend/manager/bank_import/csv_guess.py` | the guessing rules |
| `backend/manager/bank_import/csv_formats.py` | reading a CSV by settings, strict amount/date reading, header fingerprint |
| `backend/manager/bank_import/detect.py` | saved formats recognised by header row (before StarMoney) |
| `backend/manager/bank_import/service.py` | `inspect` with guesses, `preview_settings`, `create_format` |
| `backend/manager/bank_import_api.py` | format endpoints and the preview endpoint |
| `frontend/src/components/transactions/ImportTransactionsModal.tsx` | the new upload window |
| `frontend/src/components/transactions/BankFormatDialog.tsx` | the teach screen |
| `frontend/src/hooks/useBankFiles.ts`, `frontend/src/types/bankFiles.ts` | API calls (through `lib/api.ts`) and types |
| `frontend/src/locales/{de,en,tr,ar}.json` | new section `bankFiles` (89 texts in each language) |

## Proof you can rerun

```powershell
cd backend; ..\acar_venv\Scripts\python.exe manage.py test manager.tests.test_bank_import manager.tests.test_sync
```
```powershell
cd frontend; npm run lint; npm run build
```

- Bank import + sync tests: 83, all pass. Full backend suite: 368 tests, all pass.
- `makemigrations --check`: no changes (phase 3 needed no new table).
- Lint: 0 problems. Build: passes.

## Builder decisions

- **Strict amounts:** with the wrong decimal mark, "-49,99" is reported as an unreadable row instead of becoming
  −4.999,00 €. "1.234.56" is never an amount. The preview shows the problem right away.
- **Bank account on the teach screen:** always needed for this import. It is saved with the format only when the
  format has no own-account column (otherwise the account inside each file decides).
- **No `format_id` on import:** the file's header row decides the format, and a business can have only one format
  per header row, so there is nothing to choose.
- **Texts:** the 7 old upload-window texts (2 with "StarMoney") are removed in all four languages. The title stays
  "Buchungen importieren" / "Import transactions", because the browser tests look for it. Counts are written as
  "Buchungen: 3" so Turkish and Arabic need no plural forms.
- **Colours:** the old upload window used colour names that do not exist in the app (`success-500` …), so its green
  frame and message were never shown. The new window uses the app's own `success` / `warning` colours.

## Noticed, not changed

- `frontend/src/locales/en.json` has the key `unexpectedError` twice in one section. It's harmless (the second one
  wins), but worth a clean-up some day.

## Not yet

- Settings → "Bank files" (rules, saved formats list, folder), desktop folder sync, the old "unknown export" prompt:
  phase 4.

## Questions for the owner

1. The button on the transactions page still says **"CSV importieren" / "Import CSV"**, though it now takes CAMT and
   MT940 too. Rename it to "Bankdatei importieren" / "Import bank file"? The browser tests look for "Import CSV", so
   one line there would change too.
2. Still open from phases 1–2: loose matching for rows without a reference; the "StarMoney" line in `test_sync.py`
   (phase 4); one real StarMoney CSV + CAMT file pair to compare references.
