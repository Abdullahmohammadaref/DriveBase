# Claude Code chat: numbers audit, accounting, e-invoices, full app check, security fixes (25–28 Nov 2026)

A condensed record of one long Claude Code chat, written so another agent can take over. It is a summary, not word for word. Parts of the chat were already compacted. The details live in the files linked below. Read those before you change anything.

**Do not repeat the manager password from the chat anywhere.** It is left out on purpose.

---

## 1. Who the owner is and how to talk to him

- He is a developer, not a dealer. He builds DriveBase for one used-car dealer now, and wants several dealers later (SaaS).
- He wants short, plain answers. When something is wrong, say "wrong today → should be" with an example. No jargon or tax-law walls unless he asks.
- He often says "just answer me": then answer, don't start work.
- He wants proof he can rerun (tests, scripts), and honest "not checked" notes.
- He prefers one branch per feature, with a backup first.
- The dealer (manager) cannot be asked questions right now.

## 2. Start here (files that hold the details)

| File | What it holds |
|---|---|
| `.agents/artifacts/numbers-audit/NEXT-STEPS.md` | The page the owner reads: status of every fix, his decisions, open "yes needed" items, server to-dos (section 5) |
| `.agents/artifacts/numbers-audit/decisions.md` | Why each money decision was made |
| `.agents/artifacts/full-audit/REPORT.md` | Full app check (security, logic, data, deploy), items A1–A6, B1–B12, C, D |
| `.agents/artifacts/document-templates/plan.md` | Plan for per-dealer documents (built later in another chat, see `2026-11-27_dealer-documents.md`) |
| `GEMINI.md` section 0 | Short hand-over for the Gemini agent |
| `.agents/scratch/numbers_audit/`, `.agents/scratch/full_audit/`, `.agents/scratch/security_fixes/` | Rerunnable checks and one-off edit scripts (gitignored) |

## 3. Branches (nothing pushed; a push to `master` deploys to production)

```
master
 └─ numbers-audit-fixes      money fixes from the 25–26 Nov audit
     └─ accounting-exports   VAT overview, sales list, stock list (PDF/CSV), cash book
         └─ approved-items   owner's "yes" items: repairs in profit, invoice number at creation
             ├─ dashboard-numbers   stock money, cars over target days, this vs last month
             └─ e-invoices          ZUGFeRD e-invoices for German company buyers
                 └─ security-fixes  full app check fixes (commit 05f5b25)
                     └─ document-templates  per-dealer documents (commit 3784240, other chat)
```

The owner asked: "are you pushing?" Answer: only committing on branches, never pushing.

## 4. What happened, in order

### 25–26 Nov: numbers audit (money correctness)
- Audit of every number before shipping. Result: not ready. Fixes: documents (private PDF file), money on screens, choices and bank imports, screens and translations.
- Removed misleading metrics (ROI, total profit, break-even, VAT liability, gross profit, top performers). There is one profit and one margin now. The code of removed metrics is in `retired-metrics.md`.
- Margin rule: a car bought without VAT and sold with VAT only owes VAT on the margin (`Vehicle.sale_price_net`).
- Owner decisions: prices are typed gross, follow the Access samples / Miro notes, no locking of sold cars.

### 27 Nov: branches and features
- Backup, then branch `numbers-audit-fixes` (2 commits).
- `accounting-exports`: `accounting_api.py`, `accounting_reports.py`, `CashBookSettings` (migration 0083), `AccountingPage.tsx`.
- `approved-items` (the owner's 8 "yes needed" answers):
  - 2: repairs lower profit, counted without VAT (expense entries get a tax rate, migration 0084).
  - 3: invoice number at creation; numbers only go up, no gap filling.
  - 4: Lieferung/Abholung back to the pre-25-Nov rule (private file).
  - 7: transaction PDFs fixed (private file).
  - 8: not approved; it is data, not code.
  - Still open: 1 (damage sentence), 5 (bank files without ID), 6 (outside-EU texts; owner thinks the Miro notes were misread).
- `dashboard-numbers`: three new dashboard numbers.
- `e-invoices`: drafthorse + lxml (approved).
  - Preview with "ENTWURF", final issue needs a ticked box, stored in the DB for good and never changed.
  - Cancellation = credit note 381. New "Germany" invoice version in the private PDF file. Migration 0085.

### 27 Nov: full app check (`REPORT.md`)
- A1: the sale tax treatment is not stored (§25a VAT wrong in some cases). **Owner is still thinking; not built.**
- A2–A6, B1–B12, C: see the report.

### 27 Nov: security fixes (branch `security-fixes`, later committed as 05f5b25)
The owner asked for: A2, A3, A4, A5, A6, B1, B2, B3, B4, B5, B6, B8. **B7 (logo upload) is intentional: do not fix.**

- **A2 employee access:** server checks in `backend/manager/permissions.py`.
  - Three employee switches: transactions, people & companies, and accounting & e-invoices (`accounting_access`, migration 0087, added on the owner's request).
  - The settings page has a box for each. People & companies had no box before, so existing employees lose that list until the manager ticks it.
- **A3 login limits:** `backend/manager/rate_limit.py` (cache "ratelimit"; a file cache in production).
  - 5 wrong passwords per account, 20 per address, 5 login emails and 3 reset emails per account, per 15 minutes.
  - nginx also limits the login endpoints.
- **A4 backups:** `scripts/backup.sh` rewritten.
  - Checked copy, daily copies kept 30 days, monthly copies kept, optional rclone copy.
  - The deploy copies the DB before `migrate`, and adds the cron line only if none exists. The owner has a Backblaze upload on the server; it was not checked because SSH to host `acar` timed out from this PC.
- **A5:** export-data import fixed.
- **A6:** German date (`timezone.localdate()`) in the private PDF file and the dashboard.
- **B1:** the email link shows a Confirm page (`templates/auth/action_confirm.html`); only POST approves. E2E tests updated.
- **B2:** localhost origins removed from `settings_prod.py`.
- **B3:** nginx closes `/admin` and `/rosetta`. Open them by putting `allow <ip>;` in `nginx/admin-allow/my-ip.conf` on the server, then restart nginx. HSTS is added.
- **B4:** `Vehicle.branch` is PROTECT (migration 0086).
- **B5:**
  - A car with an e-invoice can't be hard-deleted.
  - The e-invoice box warns when price, tax or buyer changed after issue.
  - Strict PDF/A fonts: **waits for the owner's yes** ("Your yes needed" item 9; remind him).
- **B6:** CSV formula guard in `accounting_reports.csv_safe`.
- **B8:** people/companies can't use another dealer's city/country.
- **Proof:**
  - 231 backend tests pass; the frontend build passes.
  - nginx was tested in Docker with a fake backend.
  - The 8 login e2e tests pass on a DB copy (email off, spare ports).

### 27–28 Nov: other topics
- The owner asked about per-dealer documents for SaaS. A plan was written, then built in another chat (`2026-11-27_dealer-documents.md`).
- `GEMINI.md` got a "start here" section for hand-over.

## 5. Still open for the owner

- A1 sale tax treatment dropdown (thinking).
- "Your yes needed" 1, 5, 6, 9.
- Merging the branches into master (and deploying) when he is ready.
- Server to-dos after the deploy (NEXT-STEPS section 5):
  - rclone or a Backblaze check;
  - the admin allow file;
  - no localhost in `.env.production`;
  - copy the private PDF files to the private repo;
  - tell the manager about the employee boxes.
- Before shipping: one printed document set approved by the manager or his tax adviser, 2–4 weeks side by side with Access, then delete the live data copy (`.agents/scratch/live_copy/`) and `.claude/launch.json`.

## 6. Rules that held throughout

- Never read or print `backend/.env`.
- `backend/manager/pdf_generators/*.py` is confidential: never in this repo; it goes live through the private repo.
- Ask before deleting, resetting or bulk-editing `backend/db.sqlite3`. E2E tests run only with permission, and on a copy.
- Commit or push only when asked. Don't change PDF layout or contracts without explicit approval.
