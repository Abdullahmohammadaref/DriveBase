# Bank files from any bank: build plan

28 Nov 2026. Status: plan only, nothing built. Written by Claude Code after a long talk with the owner; every
decision below was made by him unless it says "builder decides". Read all of it before you start.

**Who builds it:** a new agent, on a new branch `bank-file-import`, made from `hardening`.
`hardening` must be committed first (ask the owner; he has said "not yet" so far). If it is not committed, stop and
ask: do not build on top of uncommitted work.

---

## In one minute (plain words)

**Today:** the bank import only understands StarMoney CSV files (semicolons, German column names from a fixed list,
German numbers). Any other file is refused. In a file without the bank's booking ID, two identical payments on the
same day (two €12 car washes) look like one, and the second is dropped. The desktop app watches a folder for
StarMoney exports.

**Should be:**
- The app reads **CAMT.053** (XML, also inside a ZIP), **MT940** and **any CSV** file. A CSV format it has never seen
  is taught once on a screen where the app pre-fills every choice and the user only checks a live preview; after that
  it is recognised automatically.
- **StarMoney is not special any more.** Its CSV is just one ready-made format. The word "StarMoney" disappears from
  the app (settings, upload window, texts).
- **Bank files folder (desktop app):** the app watches a folder. For every bank account it finds the account (IBAN or
  account number inside the file, or in the file name, or a word the user typed) and the format, and imports new files
  automatically. Settings show **one line per bank account**, not one per file. An unknown account shows once, in grey,
  and can only be switched on when it has a bank account (the app's payment method, e.g. "Sparkasse") and a known format.
- **Uploads** (website and desktop) use the same recognition: the app finds the account and format by itself; the user
  can correct them.
- **Doubles:** the bank's own booking reference is the key wherever the format has one. Without it, identical rows are
  **counted** (the second car wash gets "number 2"), so both are kept and a re-import adds nothing twice. Switching
  formats (StarMoney CSV now, CAMT later) does not create doubles either.

---

## Rules for the builder

- Follow `CLAUDE.md` (it overrides the other agent files). Highlights that matter here:
  - Tenant isolation: everything scoped to `request.user.business`; formats and bank account rules of business A are
    invisible (404) to business B. Expose `internal_id`/own ids, never another business's data.
  - Money is `Decimal`, never `float`. Amounts are rounded to cents with `ROUND_HALF_UP`, as today.
  - No hardcoded user-visible strings: every text in `frontend/src/locales/{de,en,tr,ar}.json`.
  - New data in **new tables only**; new fields nullable/blank. Do not add columns to `Business` (migration 0081
    imports the real Business model and breaks).
  - Thin Ninja handlers; logic in a module. Call the API through `frontend/src/lib/api.ts`; no `any` (the lint is at
    0 problems and the GitHub workflow now fails on any lint error).
  - Do not remove or rename endpoints without a migration plan: keep `POST /api/transactions/import/csv/` working
    (it becomes a thin wrapper, see Part E).
- Back up `backend/db.sqlite3` into `.agents/scratch/backup_<date>_before_bank_import/` before running migrations on it.
  Ask the owner before changing data in it beyond migrations.
- Never open, copy or commit `backend/manager/pdf_generators/*.py` (not needed here at all).
- Do not run the Playwright E2E tests without asking. If you run them, run them on a copy of the database with email
  off (see "How to test in the browser" below).
- Temporary scripts go in `.agents/scratch/`. Write walkthroughs to `.agents/artifacts/bank-file-import/`.
- Work in the phases below and stop for the owner's OK after each phase (he likes it that way). Commit only when he
  says so; never push (a push to `master` deploys).
- Run GitNexus `impact` before changing `Transaction`, `PaymentMethod` or `import_transactions_csv` and tell the owner
  the blast radius (Transaction is CRITICAL).
- Write to the owner in short plain sentences ("wrong today → should be", with an example).

---

## How it works today (code facts, checked 28 Nov 2026 on `hardening`)

**Server import:** `backend/manager/transaction_api.py`, `import_transactions_csv` (`POST /api/transactions/import/csv/`,
form fields `transactions_file`, `method` (a PaymentMethod id; the code stores its **name** in `Transaction.method`),
`is_auto_sync`).
- Decodes UTF-8 (BOM), else UTF-8, else CP1252. Reads with `pandas.read_csv(sep=';', dtype=str)`.
- Column lists (first match wins): date `Buchungstag | Buchungsdatum | Valutadatum | Wertstellungsdatum | Datum`;
  amount `Betrag | Betrag (EUR) | Umsatz`; currency `Betrag - Währung | Währungbetrag | Währung | Currency`;
  name `Begünstigter/Absender - Name | Name | Payee | Remitter | Begünstigter | Absender`;
  purpose `Verwendungszweckzeile 1 | Verwendungszweck | Buchungstext | Vorgang`; bank ID `camtTxId` (any case).
- `parse_german_amount` (German and English separators, thousands dots without decimals, cents with ROUND_HALF_UP;
  `legacy=True` reproduces the pre-25-Nov parser only to recognise old keys). `parse_german_date`.
- **Duplicate key is stored in `Transaction.datetime`** (a CharField, the name is historical):
  - with a bank ID: the ID; if the same ID comes with another amount: `"<id>|<amount>"`;
  - without: `"<date>|<amount>|<from_or_to>|<description[:50]>"`; plus a `legacy_key` with the old amount text.
  - Rows stored earlier under the composite key are matched once when a file with bank IDs is imported
    (`matched_old_rows`).
  - Identical rows inside one file are **skipped** (`seen_keys_in_file`) → the car-wash problem ("Your yes needed" 5,
    audit checks D4/D5 in `.agents/scratch/numbers_audit/` fail because of it).
- Existing rows found again: only `method` is updated to the chosen payment method. New rows: `status="review_required"`,
  `description` = purpose line 1, `currency` = label "Name (CODE)" (missing currencies are created), numbered inside the
  atomic block (B9 fix), one activity log entry for the whole import (system user when `is_auto_sync`).
- Tests touching it: `backend/manager/tests/test_sync.py` (auto-sync activity log, tenant isolation) and the scratch
  audit checks. There is no dedicated importer test file yet.

**Upload window:** `frontend/src/components/transactions/ImportTransactionsModal.tsx` (accepts `.csv`, a payment method
dropdown, texts mention StarMoney) → `useImportTransactions` in `frontend/src/hooks/useTransactions.ts`.

**Desktop folder sync:** `frontend/src/hooks/useStarMoneySync.ts`, settings card
`frontend/src/components/settings/StarMoneySyncSettingsCard.tsx` (shown in `BusinessSettingsPage.tsx`), the "unknown
export" prompt in `frontend/src/pages/TransactionsPage.tsx`, Tauri wrappers in `frontend/src/lib/desktop/platform.ts`,
Rust commands in `frontend/src-tauri/src/lib.rs`:
- `scan_starmoney_dir` lists only `.csv`/`.txt`, with size, `last_modified` (seconds) and a 4 KB text preview, newest
  first. `pick_starmoney_watch_dir`, `ensure_starmoney_dir`, `read_starmoney_csv_file`, `check_starmoney_csv_file`.
- Config is **local to the PC**: `save/load_starmoney_sync_config` → `<drivebase dir>/config/starmoney_sync.json`
  `{ watch_dir, mappings: [{ id, payment_method_id, payment_method_name, patterns, last_synced_at, last_synced_file,
  last_file_modified }], auto_import }` (older versions stored a plain array of mappings).
- A mapping matches a file when any word of `patterns` (or the payment method name) appears in the file **name or the
  4 KB preview** (account numbers / IBANs work that way). For each mapping the newest matching file is imported if its
  `last_modified` is newer than the last import. Older files of known banks are ignored. Files matching no mapping are
  "unmapped" and shown with a suggested account (leading digits of the name, or an IBAN/number in the preview).

---

## What to build

### Part A: one import pipeline on the server

New package `backend/manager/bank_import/`:

| File | What |
|---|---|
| `rows.py` | `BankRow` dataclass: `booking_date` (date), `value_date` (date or None), `amount` (Decimal, signed: + in, − out), `currency` (code, default EUR), `name` (other side), `iban` (other side, or ""), `purpose` (all purpose lines joined with a space), `purpose_first_line`, `bank_reference` (or ""), `own_account` (IBAN or account number of the dealer's account, or ""). Plus `BankFile`: `format_key`, `rows`, `own_accounts` (set), `problems` (row-level messages). |
| `detect.py` | Finds the format and the dealer's account (Part C). |
| `camt.py`, `mt940.py`, `csv_formats.py` | Parsers to `BankFile` (Part B). `csv_formats.py` also holds the built-in StarMoney CSV format, saved formats and the guessing rules. |
| `keys.py` | Duplicate keys and matching (Part G). |
| `service.py` | `inspect(business, filename, data)` and `import_file(request, data, filename, payment_method, format, source, is_auto_sync)`: parse → match → save, reusing today's saving code (moved here from `transaction_api.py`, behaviour unchanged: status, method name, currency labels and creation, numbering inside the atomic block, method update on found rows, one activity log). |

`transaction_api.import_transactions_csv` keeps its address and form fields and calls `service.import_file`
(auto-detect; StarMoney files must give exactly the same result as today; existing tests must pass unchanged).

**Keep `description` exactly as today for StarMoney CSV** (purpose line 1), because the stored duplicate keys use
`description[:50]`. For CAMT/MT940/new CSV formats `description` = the full joined purpose (builder decides whether
the key uses `purpose_first_line` or the full purpose; it must be the same every time for the same file).

### Part B: formats

**CAMT (camt.053, also camt.052; versions 001.02 up to the newest you can find examples of)**
- Parse with `lxml` (already installed for the e-invoices) and a safe parser:
  `etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False, remove_comments=True)`. Match elements by
  local name so every namespace version works.
- A `.zip` may hold several XML files: read each XML inside; guard against zip bombs (e.g. at most 200 files and
  50 MB unpacked in total; refuse with a clear message otherwise).
- Account: `Stmt/Acct/Id/IBAN` (or `Othr/Id`). One `BankRow` per `Ntry` (one booking as the bank shows it):
  - amount `Ntry/Amt` with currency attribute, sign from `CdtDbtInd` (`CRDT` +, `DBIT` −);
  - `BookgDt/Dt` (or `DtTm`), `ValDt/Dt`;
  - only booked entries: skip `Sts` = `PDNG`/`INFO` (camt.052 can contain them);
  - reference: `Ntry/AcctSvcrRef`, else `TxDtls/Refs/AcctSvcrRef`, else `NtryRef`; if none, "" (counting applies);
  - other side: `TxDtls/RltdPties/Dbtr|Cdtr` (Debtor for incoming, Creditor for outgoing) name and IBAN; also
    `Ultmt…` if the main one is empty;
  - purpose: all `RmtInf/Ustrd` lines of all `TxDtls` joined; fall back to `AddtlNtryInf`.
- Open question for the owner (do not decide alone): whether StarMoney's `camtTxId` equals CAMT's `AcctSvcrRef` for the
  same booking. If he can get one StarMoney CSV and one CAMT file from the bank for the same days, compare them; if they
  are equal, switching formats matches by reference directly; if not, the loose matching in Part G covers it.

**MT940**
- Text, usually CP1252/ISO-8859-1. One file may hold several statements (lines `-` between them).
- `:25:` account (BLZ/account number or IBAN) → own account. `:61:` booking line: value date `YYMMDD`, optional entry
  date `MMDD` (year from the value date; handle year change in December/January), mark `C`/`D`/`RC`/`RD` (RC/RD are
  reversals: RC = −, RD = +), optional funds code letter, amount with comma decimal, `N` + 3-letter type, customer
  reference, then `//` + bank reference. `:86:` details, often German structured: `?00` booking text, `?20`–`?29` and
  `?60`–`?63` purpose lines, `?30` BLZ/BIC, `?31` account/IBAN, `?32`–`?33` name. Unstructured `:86:` → whole text is
  the purpose.
- Reference: the bank reference after `//` if present; else the customer reference unless it is `NONREF`; else ""
  (counting applies).
- Write the parser yourself (no new library) unless the owner approves one; ask before adding any dependency.

**CSV**
- Built-in format "StarMoney CSV": today's column lists and `camtTxId`, recognised by its header row.
- Saved formats (Part D) chosen by header fingerprint.
- Unknown CSV → the teach screen (Part F) with these **guessing rules** (no machine learning; everything is a
  suggestion the user confirms; tell the owner exactly this if he asks):
  1. Encoding: UTF-8 (with/without BOM), else CP1252.
  2. Separator: try `;` `,` tab `|`; the right one gives the same number of columns on (nearly) every line.
  3. Header row: the first row whose cells are mostly text and the following rows mostly not (some banks put a few
     account lines above the table).
  4. Date columns: try `dd.mm.yyyy`, `dd.mm.yy`, `yyyy-mm-dd`, `dd/mm/yyyy`, `mm/dd/yyyy` on **every** value; a column
     where every non-empty value parses in one format is a date column in that format. Two date columns: header words
     decide (`Buchung…`, `Booking`, `Datum` → booking date; `Valuta`, `Wert…`, `Value` → value date).
  5. Money columns: clean every value (keep digits, `,` `.` `+` `-`, a trailing minus counts as minus; drop `€`, `EUR`,
     `$`, spaces and other letters); a column where every non-empty cleaned value is a number is a money column.
     Decimal mark: in `1.234,56` the last separator has exactly 2 digits after it → `,` is the decimal mark; `1,234.56`
     the other way. If every value is ambiguous (e.g. only `1.234`), the screen asks one question with that example.
  6. Two money columns where each row has a value in only one of them → money in / money out ("Haben"/"Soll"); header
     words decide which is which; the user can swap.
  7. A column holding only `S`/`H`, `D`/`C`, `+`/`-` (or `Soll`/`Haben`) → sign column for an unsigned amount column.
  8. Name and purpose: text columns; header words help (`Name`, `Empfänger`, `Auftraggeber`, `Begünstigter`, `Payee` →
     name; `Verwendungszweck`, `Buchungstext`, `Purpose`, `Reference` → purpose; several purpose columns are joined).
     Otherwise the column with the longest texts is the purpose.
  9. Bank reference: a column whose values are all different, never empty, and not a date or amount.
  10. Own account: a column holding one repeated IBAN/account number (`Auftragskonto`, `IBAN Auftragskonto`,
      `Kontonummer`).
  11. Currency: a column of 3-letter codes.
- A saved CSV format may have no own-account information; then it can be linked to one bank account once (Part D).

### Part C: detection (one implementation, on the server)

**Format**, in this order: ZIP or XML with a CAMT document element → CAMT; text with `:20:` and `:61:` lines → MT940;
CSV whose header fingerprint matches a saved format of this business → that format; CSV with the StarMoney header set →
StarMoney CSV; otherwise "unknown CSV" (teach screen). The format found in the content always wins over what the user
or the bank account rule expected.

**Bank account (payment method)**, in this order: account inside the file (CAMT IBAN, MT940 `:25:`, CSV own-account
column) matched against the rules' account ids → account number or IBAN in the file name → a word from a rule's
`name_words` in the file name → the saved format's linked bank account → unknown (the user picks; uploads can always
override). Normalise IBANs and account numbers (no spaces, upper case; an account number also matches an IBAN that ends
with it).

### Part D: server data (new tables only; one migration)

- `BankAccountRule`: `business` FK, `payment_method` FK (the "bank account" in the app is a `PaymentMethod`), unique per
  business + payment method; `account_ids` (text: IBANs/account numbers, comma separated, normalised), `name_words`
  (text), `is_active` (bool), `created_at`, `updated_at`.
- `BankFileFormat`: `business` FK, `name`, `header_fingerprint` (hash of the normalised header row; unique per business),
  `headers` (JSON list), `settings` (JSON: encoding, separator, header row index, date format, decimal mark, column roles:
  booking date, value date, amount | money in + money out | amount + sign column with sign values, name, purpose columns,
  bank reference, own account, currency), `payment_method` FK nullable (for formats without account information),
  `created_by`, timestamps.
- `BankFileImport` (history, and "already handled"): `business`, `file_name`, `sha256`, `format_key` (e.g. `camt`,
  `mt940`, `starmoney_csv`, `csv:<format id>`), `payment_method` FK nullable, `source` (`upload` | `folder`),
  `status` (`imported` | `skipped`), counts (created, updated, skipped, errors), `imported_by` FK nullable, `imported_at`.
  Index on (`business`, `sha256`). Settings show "last import" per bank account from here; the desktop asks it whether a
  file was handled already, so two PCs do not import the same file twice (doubles would be skipped anyway).

### Part E: API (new router `backend/manager/bank_import_api.py`, mounted at `/bank-files`)

All endpoints: `require_transactions_access` (same as importing today), scoped to the business.
- `POST /bank-files/inspect` (file) → format found (or unknown + guesses + first raw rows + parsed preview), own account(s)
  found, bank account matched (or none), `already_imported` (sha256 seen), problems.
- `POST /bank-files/import` (file, optional `payment_method_id`, optional `format_id`, `source`, `is_auto_sync`) → today's
  `ImportTransactionsResponse` plus the format used. Refuses with clear codes (`unknown_format`, `unknown_account`) instead
  of guessing silently. Records a `BankFileImport`.
- `GET/POST/PATCH/DELETE /bank-files/formats`; `POST /bank-files/formats/preview` (file + settings → parsed rows, for the
  live preview while teaching).
- `GET /bank-files/accounts` (rules + last import each), `PUT /bank-files/accounts/{payment_method_id}` (create/update a
  rule; switching it active needs a payment method and at least one way to recognise it).
- `POST /api/transactions/import/csv/` stays (wrapper over `service.import_file`, auto-detect, `method` = payment method).

### Part F: screens

**Upload window** (`ImportTransactionsModal`): accept `.csv,.txt,.xml,.zip,.sta,.mt940`. After a file is chosen, call
`inspect`; show the detected format and bank account pre-selected (the user can change the bank account); unknown CSV →
open the teach screen; then import and show the counts. No "StarMoney" wording.

**Teach screen** (new component, e.g. `frontend/src/components/transactions/BankFormatDialog.tsx`): the first raw rows
as a table; dropdowns for every column role, pre-filled from the guesses; separator, encoding, date format and decimal
mark pre-filled; the one ambiguity question only when needed (with the example value); a live preview of the first rows
as they would be saved ("12.03.2026 · −49,99 € · Telekom · Rechnung 4711") that updates on every change; a name field;
Save creates the format (and links a bank account if the format has no account information), then the import runs.

**Settings → "Bank files"** (replaces `StarMoneySyncSettingsCard`):
- Desktop app only: the folder (choose / create, as today).
- One line per bank account rule: bank account, account ids, name words, last format seen, last import (date, counts),
  active switch.
- Unknown accounts found in the folder: **one grey line per account id** (not per file): "DE98… · 14 files, newest
  27.11. · needs bank account and format". The switch is disabled until a bank account and a known format are set
  (unknown CSV → teach screen from the newest file of that account).
- Saved CSV formats: list, rename, delete (deleting a format does not touch imported rows).

**Desktop folder sync** (rename `useStarMoneySync` → `useBankFileSync`; keep its auto-import behaviour):
- Rust: rename the commands to bank-file names and scan `.csv .txt .xml .zip .sta .mt940` (keep the 4 KB preview and
  `last_modified`). The desktop app ships frontend and Rust together, so renaming is safe within one release.
- Local config: `<drivebase dir>/config/bank_files.json` with the folder, `auto_import` and the list of handled files
  (name + size + modified time). On first start, read the old `starmoney_sync.json` (both shapes) and turn its mappings
  into `BankAccountRule`s on the server: `payment_method_id`; words of `patterns` that look like IBANs/account numbers →
  `account_ids`, the rest → `name_words`; `is_active` true. Do this once and keep the old file.
- Grouping for the settings list uses a cheap local check (file name + 4 KB preview: IBAN/account number, CAMT/MT940
  markers). Files are sent to `inspect`/`import` only when they are about to be imported or when the user opens a grey
  account.
- **Which files are imported:** every file not handled before (by the local list, and by `sha256` on the server) whose
  account rule is active and whose format is known. Order does not matter, because doubles are skipped. **First
  activation of an account:** import only its newest file (by `last_modified`) and mark the older files of that account
  as handled (`status=skipped`), like today; the user can import older files by hand.
- Website: no folder (browsers cannot watch folders); uploads only.
- `TransactionsPage`'s "unknown export" prompt follows the new names and texts (or links to settings).

### Part G: duplicate keys and counting identical rows

Matching for each row of a file, in **two passes**:
1. **Exact pass** (all rows first): bank reference → stored row with that key (today's `"<ref>|<amount>"` rule kept);
   rows without a reference → the composite key with its **occurrence number**: the first identical row in the file
   keeps today's key exactly (so rows stored before this change still match), the second gets `"<key>|#2"`, the third
   `"|#3"`, and so on (counted in file order). Also look up today's `legacy_key` for occurrence 1.
2. **Loose pass** (only rows still unmatched that have a new bank reference): a stored row with the same booking date,
   the same amount and the same normalised name (lower case, letters and digits only, first 30 characters), counted by
   occurrence the same way, that was **not** matched in this import already → the same booking (this covers switching
   formats). Each stored row can be matched at most once per import.
- Remove today's "skip identical rows in the same file" rule; counting replaces it.
- Found rows: update `method` as today; new rows: created as today with their key in `Transaction.datetime`.
- Afterwards audit checks D4/D5 should pass. Tell the owner this settles "Your yes needed" item 5 (he chose: keep both).

### Part H: tests (backend `manager/tests/test_bank_import.py`, plus frontend lint/build)

Write the sample files by hand from the standards (no real dealer data in the repo):
- StarMoney CSV through the new pipeline gives the same rows and keys as before (compare with the current importer on
  the existing test data); the old endpoint still works; `test_sync.py` passes unchanged.
- Counting: two identical rows without a reference → 2 rows; importing the same file again → 0 new; a file stored with
  today's keys before the change → re-import adds nothing.
- CAMT 001.02 and 001.08 files: amounts and signs, booked-only, multiple `TxDtls`, purpose joining, IBAN account;
  a ZIP with two XML files; a ZIP bomb guard; an XML with an entity/DTD is refused or ignored safely.
- MT940: structured and unstructured `:86:`, `RC`/`RD`, two statements in one file, year change, `NONREF`.
- CSV guessing: semicolon/German numbers, comma/English numbers, money in/out columns, sign column, header rows above
  the table, trailing minus, ambiguous `1.234` flagged.
- Format switch: StarMoney CSV imported, then a CAMT file for the same days → 0 new rows.
- Detection order and account recognition (inside file, file name, name word, format link, unknown).
- Tenant isolation: formats, rules and import history of business A are 404 for business B; an employee without
  transactions access gets 403.
- Saved format: create → the next file with the same header is recognised.

### Part I: finish

- All texts in de/en/tr/ar; remove the StarMoney wording keys that are no longer used.
- Docs: `PROJECT_MAP.md`, `README.md` (new router, tables, Rust command names), a walkthrough per phase in
  `.agents/artifacts/bank-file-import/`, and a status line in `.agents/artifacts/numbers-audit/NEXT-STEPS.md`
  (item 5 settled; bank files done).
- Done means: backend tests pass (`cd backend; ..\acar_venv\Scripts\python.exe manage.py test manager.tests`), frontend
  `npm run build` and `npm run lint` pass (0 problems), `manage.py makemigrations --check` is clean, the browser check
  below shows no console errors, GitNexus `detect_changes` reviewed before the commit.

---

## Phases (stop for the owner's OK after each)

1. **Server core:** `bank_import` package, `BankRow`, keys with counting and the two-pass matching, StarMoney CSV moved
   onto the new pipeline, old endpoint as a wrapper. Existing tests unchanged and green; new counting tests.
2. **CAMT and MT940:** parsers, ZIP handling, detection, `inspect` and `import` endpoints, `BankFileImport`. Tests.
3. **Any CSV:** guessing rules, `BankFileFormat`, preview endpoint, the teach screen, the new upload window.
4. **Bank files folder:** `BankAccountRule`, the settings card, `useBankFileSync`, Rust command changes, moving the old
   local StarMoney config over, StarMoney wording removed.
5. **Finish:** texts in four languages, docs, full checks, browser check, the owner's OK, commit when he says so.

Size: an agent can do all five phases in one working day, with the owner's OK between phases. Phase 3 (any CSV and
the teaching screen) is the biggest; phase 1 is the smallest.

---

## How to test in the browser without touching real data

The owner's own servers usually run on ports 8000 and 5173 with the real local database and real email. Do not use
them for tests. Instead (this worked on 27–28 Nov):
- Copy `backend/db.sqlite3` into a scratch folder, write a settings file there that imports `drivebase.settings`,
  points `DATABASES` at the copy, sets `EMAIL_BACKEND` to locmem and adds the spare frontend port to
  `CSRF_TRUSTED_ORIGINS`/`CORS_ALLOWED_ORIGINS`; run `migrate` on it.
- Start the backend on a spare port (e.g. 8013) and Vite with a small config that reuses `frontend/vite.config` with the
  proxy target changed (see the pattern in `.agents/scratch/live_copy/vite.audit.config.mts`), via
  `.claude/launch.json` entries and `preview_start`.
- Sign in without a password: create a session for a manager **on the copy** with Django's `SessionStore` and set the
  `sessionid` cookie in the browser tab.
- Delete the copy, the launch entries and any session file afterwards.

---

## Decisions already made by the owner (do not reopen)

- Support CAMT **and** MT940 and any CSV; StarMoney is only one ready-made CSV format; no "StarMoney" in the app.
- Automatic recognition by **bank account rule**, not by switching on every file by hand.
- Settings list one line per bank account; unknown accounts in grey; activation needs a bank account and a format; no
  notifications.
- Uploads keep working (website) and use the same recognition. Uploaded files are not copied into the folder.
- Counting identical rows: keep both.
- StarMoney's own "Text", "SSX" and "DBF" export types are not supported.
- FinTS/HBCI (direct bank connection without files) is **not** part of this; maybe a later project.

## Not decided (ask the owner, do not decide alone)

- Any new Python or npm library (none should be needed: `lxml`, `pandas` and the standard library cover it).
- Whether StarMoney's `camtTxId` equals CAMT's `AcctSvcrRef` (needs one real file pair from the dealer's bank).
- Anything that would change rows already stored in the dealer's database.
