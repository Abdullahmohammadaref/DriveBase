# Bank files, phase 4: bank accounts, settings, the desktop bank files folder

28 Nov 2026, branch `bank-file-import`. Nothing committed. Builds on phases 1–3.

## What is new, in plain words

**Bank account rules live on the server, the same for every PC.**
- Before: the folder sync's bank mappings were saved only on one PC (`starmoney_sync.json`).
- Now: each bank account (payment method) has one rule on the server: its account numbers / IBANs, words from the file
  name, and a switch "import from the folder automatically". Uploads use the rules too (phase 2).

**Settings → "Bank files"** (replaces the StarMoney card; on the website and in the desktop app):
- One line per bank account: account numbers, words in the file name, last import ("28.11.2026 · CAMT (XML) · 1 new"),
  the folder switch, delete. A new bank account is added with a dropdown.
- Switching on needs an account number or a word, else: "Add an account number or a word from the file name before
  switching the account on" (in the user's language).
- Saved CSV formats: rename, change or remove the bank account, delete (imported bookings stay).
- **Desktop app only:** the folder (choose / type, "folder ready"), "import new files automatically", "Check now".
  **Accounts found in the folder that have no rule:** one grey line per account (not per file), e.g.
  "DE98… · 14 files, newest 27.11.2026 · needs bank account and format". The switch stays off until a bank account is
  chosen and the format is known ("Check format" reads the newest file; a new CSV format opens the teach screen).

**The desktop folder sync** (`useBankFileSync`, was `useStarMoneySync`):
- Scans `.csv .txt .xml .zip .sta .mt940` every 3 seconds and when the window gets focus (as before).
- A file belongs to a rule by a cheap local check: an account number of the rule in the file name or the first 4 KB
  (CAMT IBAN, MT940 `:25:`), else a word of the rule. Files of no rule are grouped by the account they show.
- New files of switched-on rules are imported through the new endpoint (`/api/bank-files/import`, source "folder").
  "New" means: not in this PC's list **and** not handled on the server (SHA-256), so two PCs never import the same
  file twice.
- **First activation:** the first time a rule is on for this PC, only its newest file is imported; the older ones are
  marked as handled (on the server as "skipped"). This also works when the rule was switched on on another PC or on
  the website.
- A file that fails (e.g. a new CSV format) is not tried again every 3 seconds; the settings line shows the problem
  with a "Teach format" button, and "Check now" tries again.
- Transactions page: "Check bank files" button (when a rule is on), "importing…" banner, "new bank files ready" with
  "Import now" (when automatic import is off), and "a bank account in the folder is not set up yet" with a link to
  the settings.

**Moving the old settings over (once per PC, on first start):** the old `starmoney_sync.json` (both shapes) is read;
its folder and automatic-import switch are kept; each bank mapping becomes a server rule (IBANs/account numbers →
account numbers, other words → words; the payment method's own name is added as a word, because the old sync matched
it too), switched on. Files the old sync had imported (by its "last file modified") count as handled. The old file is
not changed or deleted.

**Rust (desktop):** commands renamed to bank-file names (`scan_bank_files_dir`, `read_bank_file`,
`pick_bank_files_dir`, `ensure_bank_files_dir`, `check_bank_file`, `pick_bank_file`, `save/load_bank_files_config`) and
`load_old_starmoney_sync_config` (read only). New local config file: `<drivebase dir>/config/bank_files.json`.
Frontend and Rust ship together, so the rename is safe within one release. Older desktop builds still work: the old
endpoint `POST /api/transactions/import/csv/` stays.

**No "StarMoney" in the app's texts any more:** all language files are free of it (7 texts removed in phase 3, 62
unused ones now, all checked unused in the code first). Error codes from the server are shown in the user's language
(11 new texts per language).

## Server endpoints (all: transactions access, scoped to the business)

| Endpoint | What |
|---|---|
| `GET /api/bank-files/accounts` | rules, each with its last import |
| `PUT /api/bank-files/accounts/{payment_method_id}` | create/update a rule (switching on needs an account number or a word) |
| `DELETE /api/bank-files/accounts/{payment_method_id}` | delete a rule (the bank account and its bookings stay) |
| `POST /api/bank-files/handled` | which of these SHA-256 fingerprints were handled already |
| `POST /api/bank-files/skip` | mark files as handled without importing them |

Logic: `backend/manager/bank_import/accounts.py`.

## Checked

- Backend: `manage.py test manager.tests` → **375 tests, all pass** (7 new for rules, handled, skip, tenant
  isolation, 403). `makemigrations --check`: no changes.
- Frontend: type check, `npm run lint` (0 problems), `npm run build` pass. Rust: `cargo check` passes.
- Matching module (`frontend/src/lib/bankFileMatching.ts`): 15 checks run in the browser against the source
  (IBAN/account/BLZ matching, CAMT/MT940/ZIP/CSV detection, rule choice, "a word never beats another account",
  SHA-256). All pass. (The frontend has no unit-test runner; adding vitest would be a new library.)
- Browser, on a copy of the database (German): added "Sparkasse"; switching on without a number was refused with the
  German message; IBAN typed with spaces was saved without; switched on; a CAMT upload without choosing a bank account
  found "Sparkasse" ("Erkannt am Konto in der Datei"), imported 1 booking, and the settings line then showed
  "28.11.2026 · CAMT (XML) · 1 neu"; a saved CSV format was listed and renamed. The copy, the session and the launch
  entries were deleted afterwards.

## Checked in the real desktop app (28 Nov 2026, isolated)

A local desktop dev build (`tauri dev`) ran against a copy of the database, never the live server:
- its own app identity (`com.drivebase.banktest`, so its own browser profile), `%APPDATA%` pointed at a scratch folder
  (so the real `%APPDATA%\DriveBase\config` was never read or written), the updater pointed at a dead local address,
  the page and API on the test server (`127.0.0.1:5198` → backend copy on 8013);
- a FAKE old `starmoney_sync.json` (test account 4711471100 → Sparkasse) and a scratch folder with hand-made files.

Results:
1. **Move-over:** the old mapping became a server rule (Sparkasse · 4711471100 · "sparkasse" · on); `bank_files.json`
   was written in the scratch folder; the file the old sync had imported counted as done; the newer file was imported.
2. **Live:** a new export dropped into the folder was imported within 7 seconds, without a click.
3. **Unknown account:** the CAMT file of DE0212… showed as a grey line (and on the transactions page with a link to the
   settings); choose "Volksbank" → "Check format" → "Format: CAMT (XML)" → switch on: rule saved, the file imported,
   the line became a normal "Volksbank" line.
4. **Second PC:** with this PC's `bank_files.json` deleted, the next start imported nothing again (the server's
   fingerprint check); all files counted as done.
5. **Unknown format:** a CSV in a new format was tried once only, then shown on the Sparkasse line ("Dieses
   Dateiformat kennt die App nicht…" + "Format anlernen"); the teach screen opened with the file read from disk; after
   saving "Testbank CSV" the file was imported and the problem line went away.
6. Afterwards: the real config folder still holds only `starmoney_sync.json`, with the same SHA-256 as before. The test
   app, its profile, the database copy, the scratch folder and the launch entries were deleted.

**Two bugs found by this test and fixed:**
- The page started the folder sync twice at the same moment (React does that in development; two hooks can too), so
  the old settings were moved over twice. Now one load/move-over runs at a time (`loadConfigOnce` in
  `useBankFileSync.ts`).
- Two saves of a new rule at the same moment gave a server error 500 (database unique rule). Now the second save updates
  the rule the first one created (`save_rule` in `bank_import/accounts.py`; new test
  `test_two_saves_of_a_new_rule_at_the_same_moment`). Full backend suite after the fixes: 376 tests, all pass.

## Builder decisions

- The desktop decides which account a folder file belongs to (from the file name and the first 4 KB, as the old sync
  did, words also in the first 4 KB) and sends that bank account with the import. Uploads keep the server's own
  recognition.
- Each PC keeps a list of rules whose first activation it has done, so "newest file only" also applies to rules
  switched on elsewhere.
- Rules and saved formats refresh after 30 seconds (the app's usual cache time is 5 minutes and survives a reload),
  so changes made on another PC show up soon.
- The "unknown account" prompt on the transactions page links to the settings instead of linking right there,
  because setting up an account now also needs the format.
- Two old desktop functions that nothing used (`pickStarMoneyCsvFile`, `checkStarMoneyCsvFile`) were renamed with the
  rest (`pickBankFile`, `checkBankFile`). The old hook and card files were replaced, not renamed with GitNexus,
  because their content is new.

## Questions for the owner

1. **Activity log wording:** imports of StarMoney CSV files still log "StarMoney Import: Sparkasse" (other formats log
   "Bank file import: …"). `test_sync.py` checks for "StarMoney Auto-Sync". Change both to "Bank file import" (one
   test line)? This is the last place the word shows up in the app.
2. The transactions page button still says **"CSV importieren" / "Import CSV"**: rename it to "Bankdatei importieren"
   (one line in the browser tests too)?
3. Still open: loose matching for rows without a bank reference; one real StarMoney CSV + CAMT file pair.
