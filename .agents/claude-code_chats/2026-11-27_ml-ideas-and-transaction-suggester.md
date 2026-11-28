# Chat record: ML ideas for DriveBase and the transaction suggester plan

Dates: 27–28 Nov 2026. Agent: Claude Code (Opus 5.5). Branch at the time: `document-templates` (lots of uncommitted work from other sessions; none of it came from this chat).

This is a condensed record for a future agent, not a word-for-word transcript. It keeps every question the user asked, every answer and finding, and every decision. Nothing was built and nothing was committed in this chat. The only files written are the plan files listed at the end, plus this record.

---

## 1. The user's first question (summarised)

The user asked which ML or AI features could make the dealer's (manager's) life easier, and wanted the answer from a machine-learning engineer's point of view. Three ideas:

1. **Buy decision model.** Predict (a) whether a car is worth buying to repair and resell, and (b) the maximum price to pay for it. The manager's real pain: cars bought at the wrong price sit unsold, lose value, and then get repaired for too much money.
   The user's doubts:
   - Where would the data come from? The manager has about 2,000 records in his old Microsoft Access app.
   - Would purchase details or vehicle specs be needed?
   - Prices differ between countries.
   - New models keep coming out, so the model would need constant retraining.
   - Crash severity would need a photo model, but there are no photos.
   The user's earlier attempt is at `D:\Files\code\final_projects\AI Applications\vehicle_price_prediction`, and their course notes are at `D:\Files\Obsidian Vault\courses\Coursera AI & MLOps`. They felt their project didn't really help and wondered whether the problem is unsolvable.
2. **Auto-classify imported bank transactions.** Rows would stay "review required", but with the fields already filled in. Example: find a person's name from the bank text in the legal entities linked to a sold car. The user thought of using a vector database for this.
3. **In-app chatbot.** For example: "how many Nissans do we have" (easy), "our sales this year" (harder), "pull out a document" (hard). The user thought of vector search.

The user wants plain, short answers (see memory `feedback-plain-writing`, `user-profile`).

## 2. What was checked

- **App data model** (`backend/manager/models.py`):
  - `Vehicle` has `buy_price`/`buy_date`/`buy_tax`, `sale_price`/`sale_date`/`sale_tax`, `kilometer`, `first_registration_date`, `damage_type`, make and model, `buyer`/`seller` → `LegalEntity`, `chassis_number`, `official_license_plate`, `sale_invoice_number`.
  - It also stores mobile.de stats: `mobile_de_detail_views`, `mobile_de_parkings`, `mobile_de_leads_count`, `mobile_de_price_rating` (from the Seller API `/pricerating` endpoint; in dev these are random fakes).
  - `VehicleExpenseEarning` holds per-car repair costs. `Business.target_annual_return` is 10% by default.
  - `Transaction` has `description` (Buchungstext), `from_or_to`, `amount`, category and subcategory (text plus FK), `tax` (a Decimal percent), `vehicle`, and `status`.
- **Local database** `backend/db.sqlite3` (read-only counts) is mostly **seeded test data**: business 1 has 91 cars and 624 transactions with only 35 distinct senders and template texts. Nothing real can be measured on it.
- **The user's price project** predicts the **asking price of undamaged cars in India** (CarDekho data, rupees). LightGBM scored test R² 0.83, but 5-fold cross-validation R² was 0.66, so it is unstable.
- **Courses** cover PyTorch, GenAI/LLMs, Hugging Face, MLOps, ML in Production, and Agentic AI (tool use / MCP, evals).
- **Access import:** no Access import code exists in the repo. Access can export tables to CSV/Excel, or the .accdb file can be read directly.
- **Bank import already exists:** a StarMoney CSV import (`transaction_api.py` `import_transactions_csv`). Imported rows land as `review_required`. The manager works through them with "review queue" arrows on the edit page. In `.agents/idea.md`, transactions are listed as "most important".

## 3. Answer given: feasibility of each idea

### Idea 1: buy decision. Can be solved, but the price model is the wrong piece.

- The price project feels useless because it predicts asking prices of clean Indian cars, and a typical error of about ±15% (about ±€1,200 on an €8,000 car) can wipe out the whole margin. An experienced dealer already guesses about that well.
- The decision is a **sum**: max buy price = expected sale price − repair cost − cost of waiting (money tied up × 10% a year × days in stock) − target margin.
  Example: sells for €9,500, repairs €1,400, 60 days ≈ €150, margin €1,000 → **max bid ≈ €6,950**.
- **Sale price:** don't train a model. Use live market comparables (similar cars on mobile.de; the app already syncs mobile.de's price rating for his ads), or the paid German valuation services (DAT, Schwacke). Live data means nothing needs retraining, and new models barely matter because he sells cars that are 3–15 years old. Not verified: whether his mobile.de account has search access, and what those services cost.
- **Repair cost** is his real pain, and only his own history can answer it. Key idea: add an "estimated repair cost" field at purchase time, then compare it with the real repair cost. That shows his bias, e.g. "you underestimate accident cars by 40%".
- **Days to sell:** from his history, grouped by segment and price band.
- **Photos / crash severity:** skip for now. No data and no labels. Start saving photos at purchase, and in about two years there will be photo + real repair cost pairs to train on.
- **About 2,000 Access records:** exporting them is easy. Usefulness depends on the columns. Group by segment, not by model (about 7 cars per model).
- Verdict: build a "bid calculator" with numbers learned from his history. ML can come later.

### Idea 2: transaction classification. The most doable; do it first.

Imports already land as "review required", confirmed rows are free labels, and bank texts repeat a lot. Order of steps:
1. Match to a car (name + amount, invoice number / VIN / plate in the text).
2. Same sender → same category.
3. A small text model for what's left.

No vector database is needed: the name idea is fuzzy name matching plus a database lookup. Measure it by the share of suggestions accepted without changes.

### Idea 3: chatbot. Doable, but later, and with tools, not vector search.

Questions like "how many Nissans" or "sales this year" are database questions. Use an LLM that calls safe functions you write (Agentic AI course, tool use). The risks:
- Wrong numbers, unless the tools reuse the dashboard's calculations.
- Tenant isolation, and employees without transaction access must not see money.
- Customer data sent to an outside AI company (GDPR).

### Other ideas suggested

- **Old-stock alert** using the mobile.de views, saves, leads and price rating the app already syncs (rule-based). Example: "74 days in stock, views falling, price rated too high → drop €500".
- **Photo of the registration papers** → fill VIN, first registration, kW, make and model (vision model).
- **Photo of a repair invoice** → create the expense with amount and VAT.
- **Write the mobile.de ad text** from the car's features.
- **Loss warning** before saving a sale.

### Suggested order

1. Transaction suggester
2. Old-stock alerts
3. Add the "estimated repair" field now, so data starts building up
4. Bid calculator
5. Chatbot

## 4. The user said "Yes, plan it" (the transaction suggester)

Files written:
- `.agents/artifacts/transaction-suggester/PLAN.md`: the plain version for the user.
- `.agents/artifacts/transaction-suggester/TECHNICAL.md`: the full technical plan for the builder. **Read it before building.**

Key findings that shaped the design (all verified in code):
- **The edit page auto-saves** every field change (`EditTransactionPage.tsx` `useAutoSave`, PUT). `update_transaction` **auto-confirms** a row when category, subcategory, tax, date, method, from_or_to, amount and currency are all filled.
- **Accounting reports include review-required rows** (they only exclude `inactive`, in `accounting_reports.py`).
- So guesses **must not go into the real fields** and **must not pre-fill the form**. Design: a new `TransactionSuggestion` table (OneToOne to Transaction). Only an explicit **Accept** endpoint writes the guess, and the existing auto-status then confirms the row.
- GitNexus `impact` on `Transaction`: **CRITICAL** (36 direct users). That's another reason for a separate table.
- The import keeps only **one** purpose line (`Verwendungszweckzeile 1`) and no counterparty IBAN. The dedup key uses `description[:50]`, so don't change `description`. If more data is wanted, add new nullable fields (optional phase 0b).
- **Category is stored in two places.** The form writes the category **name** to the text field `category`; there is no FK in `TransactionUpdate`. Accounting `transaction_category()` reads `category_fk` first. A row with a stale `category_fk` would show the old category in reports. Existing issue: count it on real data.
- No `scikit-learn` or `rapidfuzz` in requirements. Steps 1–2 can use the stdlib only (`unicodedata`, `difflib`).

Plan summary:
- **Phase 0** (before any UI): command `evaluate_transaction_suggestions --business <id> --db <copy>`.
  - Opens a **copy of the real data, read-only**. Never touches `backend/db.sqlite3`.
  - Replays confirmed rows in date order: suggest first, then learn, so there's no leakage.
  - Tunes thresholds on the oldest 70% and reports on the newest 30%.
  - Go/no-go: **≥95% precision** on rows that get a suggestion.
- **Phase 1:** engine package `backend/manager/suggestions/`, suggestions generated at the end of the CSV import (wrapped in try/except), accept/dismiss endpoints, and `SuggestionBar` above the category fields, where Accept jumps to the next review row. Plus i18n in de/en/tr/ar and the kill switch `TRANSACTION_SUGGESTIONS_ENABLED`.
- **Phase 2:** suggested category in grey in the list, and an accepted-vs-changed count.
- **Phase 3:** text model, only if phase 0 shows a big gap. No LLM API (GDPR, cost).

Open decisions for the user (recommendations in PLAN.md):
1. How to get real data: copy the server DB to the laptop outside the repo and delete it afterwards (recommended), or run on the server after a deploy. Note: pushing to `master` deploys to production.
2. Accept jumps to the next review row: recommended yes.
3. "Accept all sure guesses": not in v1.

## 5. Where it ended

- The user was asked whether to build phase 0 next and answered **"Not yet"**.
- Nothing is built. The next real step, when they come back, is getting a copy of the real data for the phase 0 replay.
- Memory notes were saved for future sessions: `project-ml-ideas` in the Claude Code memory folder.
