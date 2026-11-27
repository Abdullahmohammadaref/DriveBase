# Full app check before shipping (27 Nov 2026)

Checked on the `e-invoices` branch (it contains everything up to `approved-items`; the small
`dashboard-numbers` branch was reviewed when it was built). Nothing was changed while checking.

How I checked:
- Read the security settings, the nginx/Docker/deploy files, the login code and the API code.
- Called **every** read endpoint (51) on a **copy** of the local database, as the manager and as a
  plain employee, with email switched off. Script: `.agents/scratch/full_audit/sweep.py`.
- Opened every page in the browser and watched for errors (none).
- Ran Django's deploy check, the frontend lint, all 206 backend tests and the 69 audit checks.

Not checked: the live server itself (whether the backup job is installed, the real `.env.production`
values, disk space). I have no access to it.

Each item: **what is wrong → why it matters → fix**. Ordered by how much it matters.

---

## A. Fix before giving it to the dealer

### A1. The app does not know HOW a car is taxed when sold, so VAT is wrong for margin cars
- A car's record only has "sale tax rate". It does not store whether the sale is normal VAT, margin
  scheme (§ 25a), tax-free to an EU company, or tax-free export. That choice is only made when a
  document is printed (the EU / outside-EU button).
- Result, example: bought from a private person for 3.000, sold for 4.000.
  - If the sale tax is set to **"no tax"**: the invoice prints the § 25a line, which is right, but the
    app counts **VAT 0 and profit 1.000**. Really he owes 159,66 VAT on the margin; profit is 840,34.
    The new sales list for the tax adviser also shows VAT 0 for these cars.
  - If the sale tax is set to **19 %**: the app counts VAT 159,66 (the margin rule from 26 Nov), but
    the invoice it prints shows **19 % VAT on the full price: 638,66**. The tax office goes by the
    invoice: VAT shown on an invoice is owed (§ 14c UStG).
- The sale contract (Kaufvertrag) prints "§ 25a" on **every** car, even cars sold with normal VAT.
  This is part of the tax-wording topic you parked.
- Also allowed today: a car bought **with** VAT from a dealer and then sold as § 25a, which the law
  does not allow.
- **Fix:** one dropdown per sale: "Regelbesteuerung 19 %", "Differenzbesteuerung § 25a",
  "steuerfrei innergemeinschaftlich", "steuerfreie Ausfuhr". The documents, the profit, the
  dashboard, the exports and the e-invoice all follow that one field. Block § 25a when the buy had
  VAT. This also settles "Your yes needed" 6 (outside-EU texts).

### A2. The employee switches "transactions access" and "people & companies access" do nothing
- Verified with a plain employee on the database copy: with both switches **off** he still opens all
  bank transactions, all people and companies, the dashboard profits, the VAT and sales exports, the
  activity log, and can change the cash book start balance and issue/cancel e-invoices.
- The switches are only used by the desktop data sync. The API and the screens never check them.
- **Fix:** check them on the server for those endpoints (and hide the menu items). Decide which
  actions are manager-only: I suggest accounting exports, cash book settings, issuing and cancelling
  e-invoices.

### A3. Nothing stops password guessing on the login
- `/api/auth/request-login`, the password reset and the registration have no attempt limit.
  Someone can try thousands of passwords. Every correct guess also sends an email.
- `django-ratelimit` is already installed but not used anywhere.
- **Fix:** limit attempts per account and per IP (e.g. 5 per 15 minutes).

### A4. Backups: only 7 days, only on the same server, and none before a deploy
- `scripts/backup.sh` keeps 7 days, on the same machine. If the server dies, everything is gone.
- Invoices (and now e-invoices, which live inside the database) must be kept **8 years**.
- The deploy runs database migrations **without** copying the database first. This deploy adds three
  new tables.
- **Fix:** copy the database before `migrate` in `deploy.yml` (one line); copy backups off the
  server every day; keep one backup per month for 8+ years. Check on the server that the cron job
  really exists.

### A5. "Export business data" crashes (already on master)
- `GET /api/settings/business/export-data` returns a server error every time:
  `VehicleListingImage` is used in `settings_api.py` but never imported.
- So the manager's own data download does not work.
- **Fix:** add the import (one line) and a test.

### A6. Document dates come from the server clock, which runs on UTC
- The invoice, sale contract and identity check print "today" with `datetime.now()`. The server
  runs in UTC, so between midnight and 1–2 am German time they print **yesterday**.
- The invoice says "Leistungsdatum ist Rechnungsdatum", so the date matters. The e-invoice data uses
  German time, so near midnight the PDF and its data can disagree.
- **Fix:** use German time (`timezone.localdate()`) in the PDF files (private repo).

---

## B. Fix soon (before more dealers)

### B1. The email login link approves when it is opened
- `/api/auth/approve/{token}` approves on a plain page load. Many mail programs and virus scanners
  open links by themselves, which would approve the login (or an employee's login) without anyone
  clicking.
- **Fix:** the link opens a page with a "Confirm login" button; only the button approves.

### B2. The live server accepts logged-in requests from localhost pages
- `settings_prod.py` trusts `http://localhost:5173`, `:3000`, `:8000` (and 127.0.0.1) with cookies
  allowed (commit 59c8e13). Any program or web page running on those ports on the dealer's PC could
  read his data through his login.
- **Fix:** take the localhost entries out of production; add them through the env file only when
  testing.

### B3. Admin and translation pages are open to the internet; no HSTS
- nginx sends `/admin` and `/rosetta` to Django for anyone. That is a login page to guess at.
- Django's deploy check: `SECURE_HSTS_SECONDS` is not set (browsers are not told "always HTTPS").
- **Fix:** allow `/admin` only from your IP (or remove `rosetta`); set HSTS.

### B4. Deleting a branch deletes all its cars
- `Vehicle.branch` uses `on_delete=CASCADE`. The app has no "delete branch" button, but the
  Django admin does, and it would delete every car of that branch with its bank rows.
- **Fix:** change to `PROTECT` (a small migration).

### B5. E-invoice edge cases (my feature)
- A car with an e-invoice can be set back to "reserved" and then deleted. The delete hits the
  protected e-invoice and the server errors. **Fix:** count e-invoices as history.
- After an e-invoice is issued, price and buyer can still be changed without any warning, so the app
  and the issued invoice drift apart. **Fix:** a warning like "an e-invoice exists; cancel it first".
- The PDF part is not strict PDF/A-3 (fonts not embedded). The data inside passes the schema check;
  a strict checker could still complain.

### B6. The CSV exports can carry spreadsheet formulas
- Bank texts go into the CSV as they are. A text starting with `=`, `+`, `-` or `@` runs as a formula
  when the tax adviser opens it in Excel.
- **Fix:** put an apostrophe in front of such text cells (my accounting code).

### B7. The logo upload trusts what the browser says the file is
- Only the claimed file type is checked, and the original file name is kept. A manager could upload
  a web page named `.html` that is then served from the app's own address.
- **Fix:** open the file with Pillow and save it as PNG/JPEG with a new name.

### B8. People/companies can point to another dealer's city or country
- Creating or editing a person/company accepts any `address_city_id` / `address_country_id`
  without checking that it belongs to the same dealer.
- **Fix:** look them up with the dealer's business, like the car form does.

### B9. Numbers for new cars, bank rows and people can clash when two are saved at once
- New numbers are "highest + 1" without a lock. Two saves at the same moment get the same number and
  one fails with a server error. Rare with one dealer, likelier with several.
- SQLite has no busy timeout set, so a long bank import can make other saves fail with
  "database is locked".
- **Fix:** retry on clash (or a counter table like the invoice numbers); set an SQLite timeout and
  WAL mode. Consider PostgreSQL before adding more dealers.

### B10. Turkish and Arabic are switched off
- `lib/i18n.ts` only allows German and English. The `tr` and `ar` files are never used, and they are
  missing whole sections (e.g. expenses, dashboard texts were missing before 27 Nov).
- **Fix:** either remove them from the rules, or switch them on and fill the gaps.

### B11. No tests before a deploy
- `deploy.yml` builds and deploys without running the 206 backend tests.
- The image is rebuilt only if `requirements.txt` changed in the last pull; if a deploy fails half
  way, the next one may skip installing the new e-invoice libraries.
- Production pins `pypdf 6.7.2`; your PC has 6.7.4, so tests run on a different version.
- **Fix:** run the tests in the workflow (skip the private-PDF ones there); pin the same versions.

### B12. mobile.de password stored as plain text
- It is never sent back to the screen, but anyone with a database backup can read it.
- **Fix:** encrypt it with a key from the env file.

---

## C. Clean-up and easier ways

- **The old Django template app is still mounted** (`manager/urls.py`, `views.py` 231 KB: old login,
  delete-car, change-status pages). nginx does not send those paths to Django, so they are dead in
  production, but they run in development and skip all the new rules. Remove them.
- **Debug output in logs:** 51 `print(...)` lines (e.g. "[DEBUG] Fetching transactions…" on every
  list). Use the logger or remove them. None print passwords or tokens.
- **Frontend lint:** 273 problems, mostly "any" types (168). Two worth fixing: the activity log page
  creates a component during render (its state resets on every update), and 21 missing hook
  dependencies (stale values possible in TransactionForm and the auth polling).
- **Employees cannot add choices inline:** creating a choice is manager-only, so the "add" option in
  dropdowns fails for employees with a 403. Decide if that is wanted; then hide the option for them.
- **Desktop app:** no Content-Security-Policy (`"csp": null`). Permissions are small, so low risk.
- **Desktop offline copy** (`/api/sync/business-sqlite`) does not include the new tables (expense
  tax rates, e-invoices, cash book).
- **Domain:** production and the desktop updater use a free `duckdns.org` address. Use a real domain
  before shipping; if duckdns has a problem, the app and updates stop.
- **Password rules:** only "at least 8 characters"; Django's password checks are not applied.

---

## D. Still open from before (no change)

- "Your yes needed" 1 (damage sentence), 5 (bank files without ID; audit checks D4, D5 fail),
  6 (outside-EU texts; A1 above would settle it).
- Questions only the manager can answer (none available now).
- Before shipping: one printed set approved by him or his tax adviser; 2–4 weeks side by side with
  Access; delete the live data copy and `.claude/launch.json`.

## What passed

- All 206 backend tests and the frontend build pass; audit checks 67 of 69 (the 2 above).
- Every page opened without errors in the browser.
- One dealer cannot read or change another dealer's cars, bank rows, choices, expenses or
  e-invoices (checked in code and with requests). Settings and user management are manager-only.
- No password hashes, approval tokens or session IDs are returned by the API.
- Debug-only login helpers only exist when `DEBUG` is on; production has `DEBUG = False`, secure
  cookies and a required `SECRET_KEY`.
- Vehicle and logo images are re-encoded or size-checked; the desktop updater is signed.
