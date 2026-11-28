# Transaction suggestions: technical plan

27 Nov 2026. Companion to `PLAN.md` (plain version). Line numbers are from the working tree on branch `document-templates` and will drift.

## 1. What exists today (verified by reading the code)

| Fact | Where |
| :--- | :--- |
| StarMoney CSV import creates rows with `status="review_required"` and empty `category`, `subcategory`, `tax`, `vehicle`. It uses `bulk_create`, so `Transaction.save()` does not run. | `backend/manager/transaction_api.py` `import_transactions_csv` (~1016–1480) |
| The import keeps only one purpose column: the first found of `Verwendungszweckzeile 1`, `Verwendungszweck`, `Buchungstext`, `Vorgang`. It stores no counterparty IBAN. | same, `desc_col` (~1123) |
| Duplicate key = `date|amount|from_or_to|description[:50]`, or the bank's `camtTxId` when present. Changing what goes into `description` would break re-import dedup. | same (~1324–1366) |
| `update_transaction` (PUT) auto-sets `confirmed` when category, subcategory, tax, date, method, from_or_to, amount and currency are all filled, and `review_required` otherwise. | `transaction_api.py` ~769–842 |
| The edit page auto-saves every field change (PUT, debounced), and each dropdown change saves immediately. | `frontend/src/pages/EditTransactionPage.tsx` ~87, `components/transactions/TransactionForm.tsx` ~347–371, ~795–810 |
| The form saves the category and subcategory **names** into the text fields `category` / `subcategory`. `TransactionUpdate` has no FK fields. | `TransactionForm.tsx` ~795–810, `transaction_schemas.py` ~126 |
| Accounting reports read `category_fk` first and fall back to the text, and they include `review_required` rows (only `inactive` is excluded). | `accounting_reports.py` `transaction_category` ~85, `active = base.exclude(status='inactive')` ~106, ~333 |
| `Transaction.tax` is a Decimal **percentage**, not an FK. The form maps it to a `TaxPercentage` option by value. | `models.py` ~1659, `TransactionForm.tsx` ~300–330 |
| Categories, subcategories, tax options and payment methods are per business and user-defined. | `models.py` `Category`, `Subcategory`, `TaxPercentage` |
| `Vehicle` has `buyer`/`seller` → `LegalEntity` (`name` only, no IBAN), `buy_price`/`buy_date`/`buy_tax`, `sale_price`/`sale_date`/`sale_tax`, `sale_invoice_number`, `chassis_number` (VIN, 17), `official_license_plate`. | `models.py` `Vehicle` |
| `VehicleExpenseEarning` (type, amount with VAT, category, subcategory, tax FK) is "NOT linked to bank transactions yet". | `models.py` ~2002 |
| `delete_helpers` already treats `from_or_to__iexact=LegalEntity.name` as a link, so exact name matching is an existing convention. | `delete_helpers.py` ~139 |
| Dependencies: `pandas`, `numpy`. No `scikit-learn`, no `rapidfuzz`. | `backend/requirements.txt` |
| GitNexus `impact` on the `Transaction` model (upstream): **CRITICAL**, 36 direct users, index 2 commits behind. Hence suggestions go in a new table, not new columns on `Transaction`. | — |
| Local `backend/db.sqlite3` is mostly seeded test data: business 1 has 624 transactions with 35 distinct senders and template texts. Nothing can be measured on it. | read-only count, 27 Nov |

## 2. Design

### 2.1 Storage: new model `TransactionSuggestion` (additive migration)

```
TransactionSuggestion
  business        FK Business, CASCADE
  transaction     OneToOne Transaction, CASCADE, related_name="suggestion"
  category        FK Category, SET_NULL, null
  subcategory     FK Subcategory, SET_NULL, null      # must belong to category
  tax             Decimal(10,2), null                 # same meaning as Transaction.tax (percent)
  vehicle         FK Vehicle, SET_NULL, null
  confidence      PositiveSmallInteger (0–100)        # internal, for threshold + evaluation
  source          Char: vehicle_match | same_sender | text_model
  reason_code     Char: buyer_name_amount | seller_name_amount | invoice_in_text |
                        vin_in_text | plate_in_text | repair_amount | same_sender
  reason_data     JSON (e.g. {"vehicle_internal_id": 57, "matches": 12, "of": 12})
  engine_version  Char (e.g. "v1")
  created_at      DateTime auto_now_add
  outcome         Char null: accepted | changed | dismissed
  outcome_at      DateTime null
  fields_right    JSON null: {"category": true, "subcategory": true, "tax": true, "vehicle": false}
```

- All `verbose_name` values use `gettext_lazy`. All new fields are nullable or have defaults (rule 5).
- Why a separate table: guesses must not reach reports or trigger auto-confirm (§1). Measuring needs "suggested vs final". `Transaction` is CRITICAL in GitNexus.
- Not included in the backup ZIP export (`settings_api.py` ~876 lists models explicitly). Suggestions can be regenerated. Write this down in the restore skill.

### 2.2 Engine: `backend/manager/suggestions/` (pure Python, no new dependency for steps 1–2)

```
suggestions/
  normalize.py      # names and text
  engine.py         # SuggestionEngine
  vehicle_match.py  # step 1
  sender_index.py   # step 2
  service.py        # generate_for(business, transactions), accept(), dismiss(), record_outcome()
```

**normalize.py**
- Names: casefold, `ä→ae ö→oe ü→ue ß→ss`, strip accents (`unicodedata`), drop punctuation, drop legal suffixes (`gmbh`, `mbh`, `ag`, `ug`, `kg`, `ohg`, `e k`, `co`, `&`), sort tokens. "MUELLER HANS" and "Hans Müller" become `hans mueller`.
- Similarity: token-set ratio with `difflib.SequenceMatcher`. Add `rapidfuzz` only if profiling shows it is needed.
- Text: same transliteration. Also a compact form with spaces and hyphens removed, for VIN and plate search.

**SuggestionEngine** (one code path for production and replay, so the measured numbers are the numbers that ship)
- `SuggestionEngine(business, using="default")`
- `.load_vehicles()` builds indexes: amount (cents) → vehicles, for buy and sale, both as stored and as `price × (1 + rate)` unless `is_no_tax` (the replay tells which convention matches the bank amount). Also normalized buyer/seller name → vehicles, `sale_invoice_number` set, VIN (full and last 8), normalized plate, and open `VehicleExpenseEarning` expenses by amount.
- `.learn(tx)` adds a confirmed row to the sender index: key `(normalized from_or_to, sign(amount))` → Counter of `(category_id, subcategory_id, tax)`, plus per-key "vehicle-linked" category stats. That gives "which category this dealer uses for a car sale / purchase", learned rather than hard-coded, so it works with any category names or language.
- `.suggest(tx) -> Suggestion | None` tries step 1, then step 2. It returns the first result above its threshold.
- Production: `engine.load_vehicles()`, then `learn()` over all confirmed rows (one `.values()` query), then `suggest()` on each new row.

**Step 1: vehicle match** (euro rows only; skip non-EUR currency for amount matching)
- Sale (`amount > 0`) candidates: amount equals the sale price ±€1 (either convention), and/or buyer-name similarity ≥ 0.85, and/or the invoice number, VIN or plate appears in the text. Date window: `sale_date − 60d … sale_date + 30d` (tuned in the replay).
- Purchase (`amount < 0`): the same with seller, buy price and buy date.
- Repair (`amount < 0`): an active expense `VehicleExpenseEarning` with amount = |amount| within ±45 days. Category, subcategory and tax are taken from that expense.
- Accept only when **exactly one** vehicle has the best score (ties mean no vehicle). Skip vehicles that already have a confirmed transaction with the same amount (already booked).
- Category/subcategory: from the learned "vehicle-linked, same sign" stats. Tax: `vehicle.sale_tax` / `buy_tax` percentage, or the expense's tax. If no category history exists, suggest the vehicle only.

**Step 2: same sender**
- Needs at least 2 earlier confirmed rows from the same normalized sender with the same sign, and at least 90% agreement on `(category, subcategory, tax)`. Both thresholds are tuned in the replay.
- Never suggest an inactive category or subcategory, or a subcategory that does not belong to the category.

**Confidence:** per-rule precision measured in the replay (calibrated), not an invented number. The UI shows the reason, not the percentage.

### 2.3 Where suggestions are created

- At the end of `import_transactions_csv`, after the atomic block: build the engine once, then suggest for the newly created rows and for any older `review_required` rows without a suggestion (a free backfill). Re-query the created rows by `business` + `internal_id` range instead of relying on `bulk_create` returning pks.
- Wrap the whole step in `try/except` and log failures. A suggester bug must never fail an import.
- Kill switch: `TRANSACTION_SUGGESTIONS_ENABLED` in settings (default True). When off: no generation, and `suggestion` is null in the API.
- Management command `suggest_transactions --business <id>` for an immediate backfill.

### 2.4 API (thin handlers in `transaction_api.py`, logic in `suggestions/service.py`)

- `TransactionDetail.suggestion: Optional[TransactionSuggestionOut]`, only when `status == "review_required"` and `outcome` is null. Fields: `category_id`, `category_name`, `subcategory_id`, `subcategory_name`, `tax`, `vehicle_internal_id` (**never the pk**, rule 1), `vehicle_label`, `reason_code`, `reason_data`.
- `POST /transactions/{internal_id}/suggestion/accept`:
  - scope to `request.user.business` and call `require_transactions_access`
  - write `category` = name **and** `category_fk`, `subcategory` = name **and** `subcategory_fk`, `tax`, and `vehicle` if set
  - save so the existing auto-status gives `confirmed`
  - set `outcome="accepted"`, call `log_activity`, return `TransactionDetail` (it already carries `next_review_required_internal_id`)
- `POST /transactions/{internal_id}/suggestion/dismiss`: sets `outcome="dismissed"`.
- `record_outcome(tx)`: called where a row becomes `confirmed` through PUT or `/status` (not a signal; `bulk_*` would skip it anyway). It compares the final values to the suggestion and sets `changed` or `accepted` plus `fields_right`.
- Phase 2: `serialize_transaction_list` adds `suggested_category` / `suggested_subcategory` for review rows.

### 2.5 Frontend

- `types/transaction.ts`: a `TransactionSuggestion` type, and `suggestion?: TransactionSuggestion | null` on `TransactionDetail`. No `any`.
- `hooks/useTransactions.ts`: `useAcceptSuggestion`, `useDismissSuggestion` through `lib/api.ts`. Invalidate the detail and list keys.
- `components/transactions/SuggestionBar.tsx`: one dense line above the Category / Subcategory / Tax grid in `TransactionForm` (edit mode, `review_required`, suggestion present). Accept, then navigate to `next_review_required_internal_id` if there is one. Logical spacing (`ms-`/`me-`) for RTL.
- **Do not pre-fill the form fields with the guess.** Auto-save would write it and auto-confirm the row (§1). Accept is the only path that writes it.
- i18n: `transactions.suggestion.{title,accept,dismiss,accepted}` and `transactions.suggestion.reason.<reason_code>` with interpolation, in `de`, `en`, `tr`, `ar`.

## 3. Phase 0: evaluation (before any UI)

Command: `manage.py evaluate_transaction_suggestions --business <id> --db <path-to-copy> [--split 0.7] [--out report.md]`

- `--db` opens the copy **read-only** (`file:…?mode=ro`, `OPTIONS={"uri": True}`) as a second connection alias. It never touches `backend/db.sqlite3`.
- Replay: confirmed rows sorted by `(date, internal_id)`. For each row, `suggest(tx)` first, then `learn(tx)`, so no row sees its own label.
- Tune thresholds on the oldest 70% (by date). Report on the newest 30%.
- Known optimism: vehicle records are in their final state (buyer and sale price already filled in when the payment is replayed). Say this in the report. Restrict candidates to vehicles whose `buy_date` is before the row date + window.
- Report:
  - coverage and precision, overall and per source
  - per-field precision (category, subcategory, tax, vehicle)
  - top confusions (suggested → actual)
  - threshold sweep (precision vs coverage)
  - the rows that got no guess, grouped by sender frequency, to decide on phase 3
  - a count of rows where the `category` text ≠ `category_fk.name` (the existing issue in PLAN.md)
- Go / no-go: precision ≥ 95% on suggested rows. Coverage is secondary.

## 4. Tests (`backend/manager/tests/test_transaction_suggestions.py`)

- normalize: "MUELLER HANS" = "Hans Müller"; "Autohaus Schmidt GmbH & Co. KG" = "AUTOHAUS SCHMIDT".
- vehicle match: buyer name + amount gives the car. Two equal candidates give no car. Outside the date window gives no car. Non-EUR amounts are skipped.
- repair: an expense with the same amount gives that car and the expense's category and tax.
- same sender: majority above the threshold gives a suggestion. Mixed history gives none. Inactive categories are never suggested.
- tenant isolation: business B's rows, vehicles and categories never appear in business A's suggestions. Accept and dismiss return 404 for another business's transaction. Employees without transaction access are refused.
- accept: writes text **and** FK, the row becomes `confirmed`, outcome is `accepted`, an activity log entry exists.
- outcome: confirming manually with different values records `changed` and the right `fields_right`.
- reports: a review row that has a suggestion shows **no** category in the accounting report.
- import: creates suggestions, and still succeeds when the engine raises.
- replay: a row's own label is never used to predict it.

Run with `cd backend; ..\acar_venv\Scripts\python.exe manage.py test manager.tests`. Frontend: `npm run build` and `npm run lint`.

## 5. Optional phase 0b: keep more from the bank file

New nullable `Transaction` fields, written only by the importer and read only by the suggester. Readers are unaffected, but GitNexus rates `Transaction` CRITICAL, so run `impact` again first.
- `purpose_full` (Text): all `Verwendungszweckzeile N` columns joined. Leave `description` unchanged so the dedup key stays stable.
- `counterparty_iban` (Char 34): if the export has an IBAN column. Becomes the strongest sender key.

Check the column names in a real StarMoney export first. They are assumed here, not verified.

## 6. Phase 3 (only if the replay shows a large uncovered share)

- Option A: `scikit-learn` TF-IDF (character n-grams over sender + purpose) plus logistic regression, per business, trained at import time. It is a new dependency, so it needs approval and makes the Docker image bigger.
- Option B: no new dependency. Nearest neighbours by token overlap over confirmed rows.
- Not an LLM API: customer names would leave the server (GDPR), it costs money per row, and it is not needed for this kind of data.

## 7. Housekeeping when built

- `codegraph sync`, `npx gitnexus analyze --index-only`, `python -m graphify update .` after the code changes. Run `detect_changes` before committing.
- Update `README.md` and `PROJECT_MAP.md` (new package, model, endpoints, command). Update the local `schema.prisma`.
- Do not edit applied migrations. One new migration for `TransactionSuggestion`.
