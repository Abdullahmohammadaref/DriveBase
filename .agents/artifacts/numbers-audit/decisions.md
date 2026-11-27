# Numbers audit: decisions and answers

Last updated 25 November 2026. **Document fixes (NEXT-STEPS items 1–8), screen money fixes (items 9–18), choices/import fixes (items 19–22) and screen fixes (items 23–25) were made on this PC on 25 November, not committed; no other app code has been changed.**

**Start with [NEXT-STEPS.md](NEXT-STEPS.md):** what to fix now, what you decide, what to ask the dealer. This file keeps the reasons.

Related files:
- [retired-metrics.md](retired-metrics.md): code of the metrics we agreed to cut.
- [REPORT.md](../../scratch/numbers_audit/REPORT.md): evidence and every finding (private, ignored by git).
- [tax-wording-analysis.md](../../scratch/numbers_audit/tax-wording-analysis.md): which tax sentence each document prints (private).

Context: one dealer for now, more later. The seeded local data is temporary.

## 1. Decision log

**Agreed** = you said yes. **Proposed** = my suggestion, waiting for your OK.

| Topic | Decision | Status |
|---|---|---|
| 9 misread bank rows in local data | Ignore, seeded data is temporary | No action |
| Documents take price and payment method from the **vehicle**, never from bank transactions | Fix | Agreed |
| Broken "Â§" in documents | Remove the stray "Â" (4 places) | Agreed |
| Cost (COGS) | Expenses must increase cost; today they lower it | Confirmed wrong |
| VAT subtracted twice in "Total Profit" | Wrong; the metric is cut | Agreed |
| Unsold asking prices counted as revenue | Count sold cars only | Agreed |
| Dashboard and vehicles page show different profit | Must be fixed: one definition everywhere | Agreed (definition in 2.7 proposed) |
| Metrics | Cut VAT liability, Total Profit, break-even, ROI, profit distribution, repeated tables. Keep the code on file | Agreed |
| Also cut gross profit (second profit figure) and "top performers"? | Cut; code in retired-metrics.md | Agreed, built 26 Nov |
| mobile.de is simulated | Intentional until the dealer's API credentials arrive | Agreed |
| Tax sentences that contradict each other | You will analyse later | Parked |
| Repeated bank rows | Match on the bank's own ID (`camtTxId`) plus the amount when the file has it; old rows still recognised. Files without the ID unchanged | Agreed 26 Nov, built 26 Nov |
| Cleared fields, invoice numbers, 0 % on mobile.de | Cleared fields empty unless the stage needs them; invoice numbers never repeat (counter table); 0 % stays 0 % and "test mode" shown. When a car gets its number is still open | Agreed 26 Nov, built 26 Nov |
| Amount in words | Generate from the price (2.4) | Proposed; cents format open |
| A choice in use can only be deactivated (no cascade purge) and stays visible on old records | Rules in 2.6 | Agreed |
| Locking used tax percentages, renames carrying through, deleting legal entities and vehicles | See 2.6. Built: used rate's % locked; bank/currency/category renames rewrite old transaction text; filters match the choice itself; cars and people with history only deactivated (a sold car counts as history, even without bank rows: agreed 26 Nov) | Agreed 26 Nov, built 26 Nov |
| VAT lines on documents | Decide after seeing the Access contracts (2.5) | Waiting on you |
| Month-end / year-end exports | Ask the dealer first (4) | Open |
| E-invoices | Build the feature properly regardless of his turnover; no need to ask | Agreed |
| Access samples received | Compared; details in the private file `.agents/scratch/numbers_audit/access-comparison.md`. Several documents differ from Access (fixed damage text, swapped non-EU invoice lines, missing delivery date). VAT added on top matches Access for one case, so first settle whether the typed price is net or gross | Findings, fix not started |

## 2. Answers and details

### 2.1 Repeated bank rows
- **Today:** a row counts as already imported when date, amount, name and the **first 50 characters** of the purpose match.
- **Your original rule** (old importer in `views.py`): match on the bank's ID, column `camtTxId`, which looks like `2025-09-09-04.31.22.123456` (date and time to the microsecond). The new importer dropped this.
- **Tested effect:** two real payments that look alike are saved once; a booking already stored with its bank ID is imported a second time.
- **Your sample StarMoney file:** all 55 amounts import exactly, importing it again adds nothing, and all 55 rows have their own bank ID.
- **Proposal:** match on `camtTxId` when the file has it. Otherwise compare date, amount, name and full purpose, and count them (2 in the file and 1 in the app: add 1).
- **Also noticed:** the old importer used the column `Remitterdivergent` (the real sender, when different) as the name; the new one ignores it (filled on 5 of the 55 sample rows).

### 2.2 Cleared fields, invoice numbers, 0 % on mobile.de
- **Cleared field:** empty the sale price and the footer says saved, but the old price is still stored, returns when the car is reopened, and goes into documents. Same for dates. Removing a buyer gives a save error.
- **Invoice numbers:** any car gets one on its next edit, sold or not. The next number is "how many exist + 1", so after deleting a car a number can repeat. Invoice numbers must be unique.
- **0 % on mobile.de:** the app reads 0 % as "empty", substitutes 19 % and marks the ad "VAT claimable". A business buyer would expect VAT to reclaim. It matters once the real connection is on.

### 2.3 Going live with mobile.de
The real connector is written but has never run against mobile.de.
1. Enter seller ID, API username and API password (three values) in Business Settings.
2. Set `MOBILE_DE_SIMULATOR=False` on the server; try `MOBILE_DE_USE_SANDBOX=True` first if mobile.de grants a sandbox.
3. Before switching, clear the made-up ad IDs and view counts on cars "published" in test mode. Otherwise the real service is asked to update ads that do not exist.
4. Fix the 0 % to 19 % bug first.
5. Until then, label the listing screen "test mode".

### 2.4 Amount in words
- Hard-coded in the binding order. The sale agreement and receipt already generate it with the installed library `num2words` (fixed rules, no AI), so the same call solves it.
- Cents are dropped today. The library can write "... Euro und fünfzig Cent". Pick the format the Access contracts use.
- Library quirk (all numbers below 1,000,000 tested): 101,000–101,999, 201,000–201,999 and so on come out as "...einstausend" and must be corrected to "...eintausend".

### 2.5 Gross or net on the documents
The screen calls the typed price **gross**: 25,000 means 21,008.40 net + 3,991.60 VAT.

| Document | Money shown today |
|---|---|
| Binding order | typed price; fixed words |
| Sales agreement | one price (today from a linked bank payment if there is one); no net or VAT |
| Receipt / invoice | one price (same source). EU button and 19 %: adds 19 % on top and a total. Non-EU and 19 %: calls the price net |
| Purchase contract | buy price, "19 %", total = price × 1.19 (English placeholder) |
| Identity check | no money |

So for one EU sale the agreement can say 25,000 and the invoice 29,750. Which is right depends on how he types prices. Usual German layout for a 19 % sale: net, VAT, gross total. For a margin-tax sale: one price, no VAT shown. Confirm with the Access examples and the tax adviser.

### 2.6 Deleting and deactivating choices
**What the app does today:** unused choice: deleted permanently. Used choice: you pick **Deactivate** (default) or **Cascade purge** (manager only).

**Problems:**
- A deactivated choice vanishes from records that already use it: the box looks empty, and for tax the car page calculates 0 %. (Tested: colour, tax, payment method.)
- A bank or currency used only by imported rows counts as unused and is deleted for good. (Tested.)
- Cascade changes history: it strips tax from sold cars, and crashes for a category used by car expenses. (Tested.) For a legal entity it also deletes bank rows with that name (read in the code, not tested).
- Editing a tax percentage changes cars already sold. Renaming a bank hides older rows from its filter. (Tested.)

**Agreed on 25 November 2026** (all choices, including tax rates, banks, categories and currencies):
1. Old records never change unless you edit that record.
2. Unused: can be deleted.
3. In use: deactivate only, with no cascade purge. Not offered for new entries, still shown as "inactive" on old records.

What building it involves (not started):
- "In use" must count every use, including names stored as text on transactions.
- Edit pages must receive a record's current choices even when they are deactivated, marked as inactive.
- Remove "Cascade Purge All" for choices on the screen, and refuse it on the server.
- Checks C5, C8 and I2 to I5 should pass afterwards.

**Still proposed:**
- No cascade purge for legal entities either.
- A tax percentage is locked once used; add a new rate instead. Lock the protected 0 % on the server too.
- A rename carries through to old records.
- `.agents/idea.md` says vehicles and legal entities are never deleted, but the app offers permanent delete. Suggestion: allow it only for entries with no history.

### 2.7 Cost, profit, revenue
- Example: bought for 10,000 net, repaired for 500. The car cost 10,500; the app shows 9,500.
- Proposed single definition for every screen, sold cars only: **revenue** = net sale price; **cost** = net buy price + expenses − earnings; **profit** = revenue − cost.
- Unsold cars can be shown separately as "stock at cost" and "stock at asking price".
- Why the two profits differ today: the dashboard ignores expenses; the vehicles page counts unsold priced cars and deleted expenses.
- Open: are expenses typed with or without VAT, and how is margin-tax VAT counted?
- The example figures in the audit came from seeded data, but these are errors in the logic and would affect real data too.

## 3. Access contracts (waiting on you)
Send one per case: purchase, German sale with 19 %, margin sale, EU business sale, non-EU export, binding order, receipt. Black out names and bank details. Save them in `.agents/scratch/access_contracts/` (ignored by git). I will compare amounts, wording and layout, and list possible problems to raise with him, for a tax adviser to confirm.

## 4. Month-end, year-end and exports

"Stocking" is most likely **Inventur**, the year-end stocktaking.

### Today
A transactions list PDF and a single-transaction PDF. The vehicles page has no export. The export does receive all active filters.

### Is the transactions PDF enough? Not yet (viewed with made-up data)
- Dates wrap, so the last digit of the year is on its own line.
- Applied filters are not printed. A category-filtered export showed 0,00 € income and −92.500,00 € balance under a heading with only the date range.
- No net or VAT columns, no totals per tax rate.
- "Netto-Saldo" is actually a gross balance.
- Rows are numbered with database IDs.
- No "page x of y" and no opening or closing balance. It is a list, not a bank statement, although the file is named "Kontoauszug".
- The single-transaction PDF omits net and VAT.

### What a German dealer usually needs (confirm with him and the tax adviser)

| Need | When | In the app |
|---|---|---|
| Bank rows with net, VAT, gross | monthly or quarterly VAT return (due the 10th) | partly |
| Sales list with invoice numbers | each period | no |
| Purchase list | each period | no |
| Margin record per car (purchase price, sale price, tax base), required by §25a (6) | ongoing | no |
| Stock list on 31 December with purchase cost (if full books are kept) | year-end | no; can be built from buy and sale dates |
| Daily cash book | if cash is accepted | no |
| One-page vehicle file | on request | no; optional |

Format: ask the tax adviser (PDF to read, CSV/Excel or DATEV to import).

### Two legal points that affect the app
- **E-invoices.** From 1 January 2027, invoices to German businesses must be structured e-invoices if the seller's 2026 turnover was above 800,000 €; from 2028 for all. A plain PDF is not one. Sales to private people are not affected. I saw no mention of margin-tax sales, so ask the adviser.
- **Keeping documents.** Invoices must be kept unchanged (8 years since 2025). The app rebuilds each document from current data, so an issued invoice can change after an edit. Store a copy of every issued document.

Sources: [§27 UStG](https://www.gesetze-im-internet.de/ustg_1980/__27.html), [§14 UStG](https://www.gesetze-im-internet.de/ustg_1980/__14.html), [§25a UStG](https://www.gesetze-im-internet.de/ustg_1980/__25a.html), [Haufe on margin records](https://www.haufe.de/finance/buchfuehrung-kontierung/differenzbesteuerung-nachweise-und-aufzeichnungspflichten_186_309998.html), [IHK Karlsruhe on retention](https://www.ihk.de/karlsruhe/fachthemen/steuerrecht/wissenswertes/aufbewahrung-geschaeftsunterlagen-2458728). The stocktaking, VAT-return date and cash-book points are general knowledge, not looked up today.

## 5. Questions for the dealer or tax adviser
1. Do the prices you type include VAT? And repair expenses?
2. Which cars are sold under margin tax (§25a)? What should a sale to a German buyer say?
3. What did you print or send from Access at month-end and year-end? One example of each, please.
4. In which format does your tax adviser want data?
5. Do customers pay cash, and where is the cash book kept?
6. Which numbers in Access did you actually look at?
7. What date should documents carry: the print day or the sale day?

## 6. Suggested order once fixing starts
1. Needs no further answer: price source on documents, binding-order words (whole euros as the other documents do today), "Â§", transaction net/gross box, cost sign, revenue from sold cars, repeated-row matching, cleared fields, deactivated choices and delete protection.
2. After the Access examples and tax answers: VAT lines, tax sentences, German buyers, cents in words.
3. One profit definition and removal of the cut metrics.
4. Exports, stored document copies, e-invoice.
