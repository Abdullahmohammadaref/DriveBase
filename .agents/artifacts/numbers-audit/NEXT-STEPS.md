# What happens next

Updated 26 November 2026. **Done on this PC, not committed or live yet:** the whole fix-now list, items 1–25, and the agreed decisions in section 2 (built 26 Nov). The documents and the export PDF go live through your private repo (copy `vehicle_pdfs.py` and `transaction_pdfs.py` from `backend/manager/pdf_generators/` there); the screen fixes go live when you commit and push this repo. Everything else is not changed yet.

**27 Nov:** all of the above is saved as 2 commits on the branch `numbers-audit-fixes` (not pushed, master unchanged). The exports (3.5) and the cash book (3.6) are committed on the branch `accounting-exports`. Your 27 Nov answers to "Your yes needed" are built on the branch `approved-items` (on top of `accounting-exports`), not committed yet: **approved, but not locked in** until that branch is merged. Backup of the database and the private PDF files from before: `.agents/scratch/backup_2026-11-27_before_exports/`.

**27 Nov, full app check:** 12 items from `.agents/artifacts/full-audit/REPORT.md` (A2–A6, B1–B6, B8) are fixed on the branch `security-fixes` (made from `e-invoices`, not merged, not pushed). B7 (logo upload) is left as it is on purpose (your call). Also added: a third employee switch "Accounting & e-invoices" so the manager can allow those for chosen employees (migration 0087). A1 (how a sale is taxed) is still open: you are thinking about it. What you have to do on the server is in section 5.

**28 Nov, branch `hardening`** (from `document-templates`, not committed): saves at the same moment can no longer get the same number, plus SQLite timeout and WAL; tests (and the frontend lint) run on GitHub before every deploy; the mobile.de password is stored encrypted; strict PDF/A-3 for e-invoices ("Your yes needed" 9, approved); clean-up of the old Django pages and debug lines; frontend lint 325 → 0 problems.

**28 Nov, branch `bank-file-import`** (from `hardening`, not committed): bank files from any bank are done: CAMT (XML/ZIP), MT940 and any CSV (taught once), bank account rules on the server, Settings → Bank files, the desktop bank files folder for all file types, no "StarMoney" in the app's texts. **"Your yes needed" 5 is settled** (your choice: keep both): identical rows without a bank ID are counted ("#2"), so both are kept and a re-import adds nothing; audit checks D4 and D5 now pass. Plan and walkthroughs: `.agents/artifacts/bank-file-import/`.

Three lists:
1. **Fix now**: you just say "go".
2. **Decisions**: most are agreed; five need one word from you.
3. **Dealer questions**: answered by you; what follows from each.

You can do all three at the same time.

---

## 1. Fix now

### Documents: done on this PC (25 Nov), not live yet
This code is in the private `pdf_generators` folder, so you deploy it from your private repo. The old file is saved in `.agents/scratch/pdf_backup_2026-11-25/`.

Also fixed: "beiliegegen" became "beiliegenden" on the binding order (an Access typo the app had copied).

Item 5 was **put back on 26 Nov**: all 3 documents (Verbindliche Bestellung, Kaufvertrag, Rechnung) again print the old sentence "Motorschaden/Unfallschaden/ Leistungsdatum ist Rechnungsdatum" under "Ausstattung/Sonstiges:", in the old place. **Waiting for your yes** before it changes again; you are looking into it.

Still open on the documents (waiting for the dealer's answers): the two swapped outside-EU invoices, the tax sentences and the date rule.

| # | Wrong today | Should be |
|---|---|---|
| 1 | Agreement and invoice print the amount of a **bank payment** linked to the car, not the sale price. Example: sold for 20.000 €, documents say 12.000 € | The car's sale price and payment method |
| 2 | Binding order always writes "siebentausendfünfhundert" (7.500) in words, whatever the price | Words made from the real price |
| 3 | The tool that writes prices in words misspells some numbers: 101.500 € becomes "einhundert**eins**tausend…" (same for 201.000–201.999 and so on) | "einhundert**ein**tausend…" |
| 4 | "Â§ 25a" | "§ 25a" |
| 5 | Every document says "Motorschaden/Unfallschaden" (engine damage / accident damage) for **every** car, even a car with no damage, because the sentence is typed into the code | **Waiting for your yes** (undone 26 Nov, old sentence is back). Idea: print that car's own information, like Access does, but keep "Leistungsdatum ist Rechnungsdatum" |
| 6 | Only 1 of the 4 invoice versions shows the delivery date | All 4 show it |
| 7 | Spelling: "nich" (should be "nicht"), "wollständigen" ("vollständigen"), "eines gebrauchtes" ("eines gebrauchten"; Access has this one wrong too) | Correct spelling |
| 8 | Agreement and invoice say "Volkswagen Golf". Access and the app's own order say "Volkswagen Golf Limousine" | Add the body type (Limousine, Kombi …) |

### Money on the screens: done on this PC (25 Nov), not committed yet

Changes you will notice:
- The vehicles list cards now count **sold cars only**, cost included, so revenue − cost = profit. The cost of unsold cars is no longer in any card; decision 5 below adds it back as "stock at cost".
- The dashboard lost its ROI card, and the margin that was shown under it.
- The server still calculates the removed numbers, but no screen shows them.

Still open (decision 5): margin divides gross profit by net sales, and dashboard profit ignores repair costs. **Answered 26 Nov: repairs in** (you: "if he buys a car for 3000 and fixes it for 500 and sells it for 4000 then he actually bought the car for 3500"), counted without VAT. Not built yet; see `.agents/artifacts/vehicle-expenses-earnings-proposal/proposal.md`.

| # | Wrong before | Now |
|---|---|---|
| 9 | Repair costs make a car's cost go **down**. Bought for 10.000, repair 500: app says cost 9.500 | 10.500 |
| 10 | Cars not sold yet count as sales, with their asking price | Only sold cars count |
| 11 | Deleted expenses still count | Deleted means not counted |
| 12 | Transaction page: a 1.000 € payment at 19 % shows "gross 1.190, tax −190" | 1.000 is what the bank moved: net 840,34 + VAT 159,66 |
| 13 | Transactions totals: the "USt.-Zahllast" box adds VAT received and VAT paid together | VAT received minus VAT paid, so net + VAT = total |
| 14 | The numbers we agreed to remove are still on screen | Remove them (their code is saved in retired-metrics.md) |
| 15 | Car cards show "€19990.00", the transaction form "€ 14,692.56" (English style) | German style: "19.990,00 €" |
| 16 | The margin box shows "NaN%" ("not a number") when no car in the list has a sale price | Show "—" |
| 17 | "Days in stock" counts one day too many in the afternoon | Correct count |
| 18 | The 12-month chart sometimes leaves out a month (on about 1 in 6 days we tested) | Always 12 months |

### Choices and bank imports: done on this PC (25 Nov), not committed yet

Changes you will notice:
- A turned-off choice still shows on the cars that use it, as "Grau Metallic (Inaktiv)". New cars can't pick it.
- The delete dialog for choices no longer offers "Cascade Purge All", and the server refuses it.
- Transaction totals count euro rows only. Filtering to dollars shows 0 €.
- One existing test was changed: it expected cascade purge to delete a country with its cities.

Not done / noticed:
- The transaction edit page still shows an empty box for a turned-off category, bank or currency. The saved value is not lost.
- Old rows that were imported with a wrong amount keep it. Re-importing the file does not add them again.
- The choices page does not list a dealer's own colour that is in use ("Grau Metallic" on the live copy). This is an older display problem, not fixed.

| # | Wrong before | Now |
|---|---|---|
| 19 | Turning off a choice (colour, tax rate, bank …) makes it disappear from cars that use it. A turned-off tax rate then counts as 0 % | Old cars keep it, marked "inactive" |
| 20 | A bank or currency used only by imported rows can be deleted for good. "Cascade purge" changes sold cars or crashes | A choice in use can only be turned off. No cascade purge |
| 21 | The server lets anyone edit the protected 0 % rate and accepts a 190 % rate | Refuse both |
| 22 | CSV import: "1.234" becomes 1,23 €. The same payment written "50,5" in one file and "50,50" in another is imported twice. Dollar amounts get added into euro totals | 1.234,00 €. Imported once. Euro totals hold euros only |

### Screens: done on this PC (25 Nov), not committed yet

Notes:
- Reloading or opening a page address now stays on that page (checked on the copy in the browser; not checked in the desktop app).
- Every text key the screens use now has a German text (47 were missing). English typed straight into the car page, header and filters was replaced. Other pages were not searched word by word.
- The export PDF fix is in the private folder too: copy `backend/manager/pdf_generators/transaction_pdfs.py` to your private repo. This repo also works with the old private file; the filters are then just not printed.
- Not done: the export's column heading "Unterkategorie" still breaks onto two lines (older). Turkish and Arabic still show English for most texts, as before.

| # | Wrong before | Now |
|---|---|---|
| 23 | Reloading a page (F5) or opening a link jumps to the dashboard | Stay on that page |
| 24 | German screens show English words ("Previous Fahrzeug", "Vehicle Photo") and programmer formulas ("Σ (saleNet − buyNet)") | All German, no formulas |
| 25 | Transaction PDF export: the year breaks onto a second line, and the filters you picked are not printed | Dates on one line, filters printed at the top |

### You do this on the live app (no code)
- Business settings: the e-mail is missing its last "e". It prints on every document.
- Before the dealer starts: delete your test car, test bank rows and the test tax rates "Einkommensteuer 10 %" and "Umsatzsteuer 16 %".
- Open a document preview in Chrome. It was black in my browser, so it may not be a real bug.

---

## 2. Decisions (updated 26 Nov with your answers)

**Built** = agreed and done on this PC (26 Nov), not committed yet. **Your yes needed** = my suggestion, waiting for one word from you.

### What you will notice after the 26 Nov build
- Empty a field the car's stage needs (e.g. the sale price of a sold car): the old value comes back and a red message says "Dieses Feld wird in dieser Phase benötigt. Der alte Wert wurde wiederhergestellt." Empty an optional field (e.g. delivery date): it really is emptied. Old cars that already have gaps can still be saved.
- Invoice numbers come from a small new counter table (migration 0082, runs by itself on deploy). The next number is the highest ever given out + 1.
- A **sold** car counts as history, like one with bank rows or expenses: it can only be turned off, never deleted, even with no bank rows (you agreed, 26 Nov).
- The delete window offers "Unlink and delete" and "Cascade purge" only for transactions now. Cars, people and companies with history can only be turned off; the server refuses the rest.
- The vehicles list shows "Netto-Gewinn" instead of "Gross Profit"; the vehicle page lost its gross-profit box; margin = net profit ÷ net sales everywhere; the dashboard lost "Top-Fahrzeuge".
- mobile.de window shows a yellow "Testmodus" badge while simulated. A car with no tax rate chosen is sent as 0 % (the form's default is the no-tax rate).
- Three project tests were changed because they expected the old delete behaviour (cascade purge of a car or a company with history). They now check that it is refused.

### Not done in this build
- ~~Files **without** the bank ID column: two identical rows on one day still become one row (as before). StarMoney files always have the ID, so this only matters for other exports.~~ **Done 28 Nov** on the branch `bank-file-import`: both rows are kept (counted).
- Merging old spellings in the database (e.g. "Euro (€)" into "Euro (EUR)"): needs a backup and your OK at that moment. The filters already find rows linked to the choice whatever their text.
- ~~Repairs in profit (decision 5).~~ **Built 27 Nov** on the branch `approved-items`: see "Your yes needed" 2.

| # | Topic | What we build | Status |
|---|---|---|---|
| 1 | Bank rows imported twice | Key = the bank's own row ID `camtTxId`. This **is** the unique date-time you mean (e.g. `2025-09-09-04.31.22.123456`, date and time to the microsecond), not the booking date. Plus the amount as a safety check. Keep today's behaviour: re-uploading leaves old rows alone and only switches the bank name (Sparkasse ↔ Volksbank) if it was wrong. Rows already in the database are still recognised. Same for manual upload and StarMoney auto-sync | **Built** (26 Nov) |
| 2 | Emptying a field | Optional field: emptying it really empties it. A field the car's current stage needs (e.g. buy price once "Verkaufsbereit"): refuse, show "needed in this stage", and put the old value back on screen | **Built** (26 Nov) |
| 3 | Invoice numbers | **Agreed:** numbers are unique no matter what: next = highest so far + 1, never reused, even after a car is deleted (today "count + 1" can repeat a number). **Open, your choice:** when a car gets its number. Today: on any save, also cars that are never sold, so numbers get used up on cars that never get an invoice and the list has gaps. Option: give it at the first invoice, so numbers follow the order invoices were issued and every number belongs to a real invoice. Benefit is small; gaps are allowed but a tax inspector may ask about them. **Decided 27 Nov:** at creation, see "Your yes needed" 3 | Uniqueness **built** (26 Nov); timing **built 27 Nov** on the branch `approved-items` |
| 4 | mobile.de VAT | 0 % stays 0 % and the ad says "VAT not shown" (normal for margin-tax cars). The price sent is the gross price the buyer pays. Screen says "test mode" while simulated | **Built** (26 Nov) |
| 5 | One profit rule everywhere | Sold cars only: sale price − buy price (both without VAT). Repair costs: **Answered 26 Nov: repairs in** (you: "if he buys a car for 3000 and fixes it for 500 and sells it for 4000 then he actually bought the car for 3500"), counted without VAT. Not built yet; see `.agents/artifacts/vehicle-expenses-earnings-proposal/proposal.md`. **Added 26 Nov (you said "do the fix"):** a car bought without VAT and sold with VAT only owes VAT on the margin. Buy 3.000, sell 4.000 at 19 %: VAT 159,66, profit 840,34 (before: VAT 638,66, profit 361,34). Car page, vehicles list and dashboard; documents unchanged | **Built** (26 Nov); repairs in: **approved and built 27 Nov** on the branch `approved-items` |
| 6 | Remove "gross profit" and "top performers" | Remove; code saved in retired-metrics.md | **Built** (26 Nov) |
| 7 | Tax rates and renames | A rate's **percentage** is locked once a car uses it (make a new rate instead). Renaming any choice is allowed; it only changes the label. For banks, categories and currencies the old transactions also get the new name, so filters keep finding them | **Built** (26 Nov) |
| 8 | Deleting people, companies, cars | Only when they have no history; no cascade purge for people and companies | **Built** (26 Nov) |
| 9 | Date on documents | Today: the binding order carries the sale date, the agreement and invoice carry the print day, every invoice shows the delivery date on its own line. Access printed the delivery date as the document date. You will look at it yourself | **Decided 27 Nov:** document dates stay as they are; the delivery date goes back to how it was before 25 Nov (see "Your yes needed" 4) |
| 10 | Filters that miss old rows | Example: the live copy has two euro spellings, "Euro (€)" (2 rows) and "Euro (EUR)" (59 rows); filtering by one hides the other. Make the filters match by the choice itself, then merge old spellings in the database once, after a backup | Filters **built** (26 Nov); merge waits for your OK |

## Your yes needed (updated 27 Nov with your answers)
Approved items are built on the branch `approved-items`, so they are **approved but not locked in** until that branch is merged. Items 1, 5 and 6 still wait for you (9 approved 28 Nov).

| # | What | Status (27 Nov) | Check |
|---|---|---|---|
| 1 | Damage sentence on the 3 documents | **Still needs your yes** (you said keep waiting, 27 Nov). Old sentence is in place. Say yes to print the car's own damage info instead (keeping "Leistungsdatum ist Rechnungsdatum"), or keep it as is | – |
| 2 | Repairs in profit | **Approved 27 Nov, built on the branch `approved-items` (not locked in yet).** Each expense/earning entry now has a tax rate (a required dropdown next to the amount; the amount is typed with VAT). Profit counts it without VAT: a part for 119 € at 19 % lowers profit by 100 €. Car page, vehicles list and dashboard use the same numbers. Old entries without a rate count as typed until someone picks a rate. A rate used by an entry keeps its percentage, like rates used by cars. New column: migration 0084 (applied to your local database) | G2 passes |
| 3 | When a car gets its invoice number | **Decided 27 Nov, built on the branch `approved-items`.** A car gets its number as soon as it is created (before: on its second save) and keeps it. Numbers only go up: next = highest ever given out + 1. Gaps are not filled and a deleted car's number is not given out again (your pick: "just do the higher than the higher one"). Older cars without a number get one on their next save | H1 changed to this rule; passes |
| 4 | Date on documents (decision 9) | **Decided 27 Nov, done.** Document dates stay as they are. "Lieferung/Abholung" is back to how it was before 25 Nov: only the outside-EU invoice with VAT prints the date, the other three show the label alone. Changed in the private PDF file (`vehicle_pdfs.py`), so it goes live through your private repo, not through the branch | A11 changed to this rule; passes |
| 5 | Bank files without the bank ID column | **Settled 28 Nov (keep both)**, built on the branch `bank-file-import`: identical rows are counted, the second gets "number 2"; re-imports add nothing | D4, D5 pass |
| 6 | Swap the two outside-EU invoice texts | **Still needs your yes; not touched.** You think I misread the Miro notes (27 Nov). Nothing changed | – |
| 7 | Transaction PDFs (private file) | **Approved 27 Nov, done** in the private file `transaction_pdfs.py` (goes live through your private repo). The PDF button for one transaction already existed; its "Netto-Betrag" and "Steuerbetrag" lines were missing because of a wrong rounding name in the code, now they show. The export PDF numbers rows with the transaction number (#1, #2 …) instead of the database id | E4, E5 pass |
| 9 | Strict PDF/A-3 for e-invoices (added 27 Nov) | **Approved 28 Nov, built on the branch `hardening`.** Fonts built in (Liberation Sans, same letter widths as Helvetica; text moves at most 0.035 mm) and an sRGB colour profile. A full veraPDF check was not run. Earlier note: The e-invoice PDF is not fully strict PDF/A-3 because its fonts are not built into the file. The data inside (what counts legally) passes the official check. Making the PDF strict means building a font into the private invoice file, which changes how the invoice looks slightly, so it needs your OK first. Say yes or no | – |
| 8 | Merge old spellings in the database (e.g. "Euro (€)" into "Euro (EUR)") | **Not approved; left alone.** Checked 27 Nov: it is a data thing, not a code bug. The live data has two currency choices both called "Euro", one with the code "€" and one with "EUR"; the 2 rows with "Euro (€)" were typed with the first one. The code writes the choice's own name and totals already count both as euro. To stop new ones without code: turn off the "Euro (€)" currency in Stammdaten | – |

Delivery date: you decided on 27 Nov to keep the old way (item 4); asking the manager is optional now.

## 3. Dealer questions: your answers and what follows

| # | Your answer | What follows |
|---|---|---|
| 3.1 | He types **gross** prices. Repair costs never affected his business numbers in Access | **EU invoice: fixed 26 Nov (you said "fix it")**, in the private PDF file, so deploy it from your private repo. Only the EU invoice with a taxed car changed, only its numbers, not its lines or layout. Before: Preis 19.990 + MwSt 1.999 = Gesamtpreis 21.989. Now: Preis 16.798,32 + zzgl. 19 % MwSt 3.191,68 = Gesamtpreis 19.990, same as the agreement. Margin-tax and tax-free invoices are unchanged. **Buy contract: fixed 26 Nov** (private PDF file too): the total is now the typed buy price (20.000), the first line its net part (16.806,72); before it showed 23.800. **Also fixed 26 Nov:** the old sale-contract PDF (private file; total = typed sale price, check A15) and the "price after tax" and "tax amount" numbers the server sends (in this repo, `models.py`; check B4; 2 project tests changed to match). Repairs never appear on any document. **Profit on screen:** **Answered 26 Nov: repairs in** (you: "if he buys a car for 3000 and fixes it for 500 and sells it for 4000 then he actually bought the car for 3500"), counted without VAT. **Built 27 Nov** on the branch `approved-items` (see "Your yes needed" 2) |
| 3.2 | You asked whether all samples show §25a | No. The printed samples are one case (German business buyer, §25a). Your Miro notes show three more: German sale with VAT added, EU sale without tax, outside-EU sale without tax. The app already picks the wording from the car's tax rate and the EU / outside-EU button, so we follow your Miro notes |
| 3.3 / 3.4 | Why care about Access? | Not about how Access is built: only to copy what his printed invoices say. Your notes show the two outside-EU variants the other way round to the app, so we swap them to match your notes. Original files for the other cases would only help to compare fine print; not needed now |
| 3.5 | Month-end / year-end: decide for him | **Built 27 Nov** (branch `accounting-exports`), new page "Buchhaltung": pick a month, quarter or year, then (a) VAT overview of the bank rows: net, VAT, gross per row and totals per tax rate; (b) sales list with invoice numbers, VAT on the margin where the car was bought without VAT; (c) stock list on the last day of the period, at buy price. Each as PDF and CSV (opens in Excel). Rows without a tax rate are listed as their own group and the PDF says how many. Adjust after his feedback |
| 3.6 | Yes, some payments are cash | **Built 27 Nov** (same branch, same page, tab "Kassenbuch"): cash rows per day with a running balance. He picks which payment method is cash (guessed from the name, e.g. "Barzahlung") and types the cash in the till on a start date once. Days below zero are shown in red. Marked as an overview, not the strict unchangeable cash book |
| 3.7 | Decide useful numbers for him | Dashboard suggestion: money tied up in stock (at buy price), cars older than the target days, sold cars and profit this month vs last month, average days to sell, 12-month trend. **27 Nov: you want this. Built on the branch `dashboard-numbers`** (from `approved-items`, not merged): new dashboard row with money in stock (buy price + repairs so far, without VAT; gross below), cars longer than the target days (setting in business settings, default 45) with the 8 oldest listed, and profit this month vs last month. Average days to sell and the 12-month trend were already there |
| 3.8 | Follow the samples | Keep the identity check as in Access. Things you may want to tell him yourself: the "not a politically exposed person" box is pre-ticked (the customer should tick it), page 2 mentions a transport certificate that a German sale does not have, his Access e-mail address is cut off, and several typos. The app already fixes the typos |

### To ask the manager (added 26 Nov)
**27 Nov: you cannot ask him, so none of these have answers.** Until they do: the cash book starts at 0 (a note on the page says so); finance sales are treated as one payment from the bank; the e-invoice deadline is unknown, so plan for the earliest one (1 January 2027). The live data copy has only 1 car, so his 2026 sales cannot be read from it.

- **His 2026 sales (added 27 Nov).** More than 800.000 €? Then invoices to business buyers must be e-invoices from 1 January 2027.
- **Cash (added 27 Nov).** How much cash was in the till on a date he can name? The cash book needs that one number to show the right balance.
- **Selling on finance (from the expenses & earnings review, 26 Nov).** When a car is sold on finance, does the bank pay you the full price at once? Do you ever buy cars on installments? If both answers are "full price at once" and "no", the app does not need to track open installments.
- **VAT on repairs.** Who files your VAT return, and do they get the parts invoices from you or from the bank statements?
- **Delivery date ("Lieferung/Abholung") on the invoice.** (27 Nov: you decided to go back to the old way, so this is optional now.) Before 25 Nov only the outside-EU invoice with tax showed it. Since 25 Nov all 4 invoice versions show it, because my 25 Nov comparison read your Miro notes as "on all four". You now say the Miro notes do **not** show it. Ask him which invoice versions should show it, then we match exactly. Until then it stays on all 4.

## 4. Later

- ~~Exports (3.5) and cash book (3.6).~~ **Built 27 Nov** on the branch `accounting-exports`; see 3.5 and 3.6.
- ~~Keeping invoices (save each generated PDF on the car).~~ **Dropped 27 Nov (your call):** the manager keeps the signed paper invoices unchanged, which satisfies §14b; the app's PDF is a template he can print as often as he likes, and the app never asks him to confirm or lock anything. The invoice number itself is set by the app and cannot be changed (shown as text in "Sale Details" since 27 Nov; the old input box did nothing).
- E-invoices for business customers (agreed). Needed from 2027 if he sold more than 800.000 € in 2026, from 2028 for everyone (his 2026 sales are unknown, so plan for 1 January 2027). **Built 27 Nov on the branch `e-invoices`** (from `approved-items`, not merged; libraries drafthorse + lxml approved by you):
  - Only for sold cars bought by a **German company**; private buyers keep the normal invoice. The car page shows what is missing (buyer not a company, no VAT ID of your business, …).
  - "Vorschau": the invoice with a big "ENTWURF", nothing stored. "Endgültig erstellen": a window with buyer, net, VAT, total and a box to tick; then the ZUGFeRD PDF (the normal invoice with the data inside, profile EN 16931, checked against the official schema) is stored **in the database** for good. It can never be changed or deleted, only downloaded.
  - Mistake: "Stornieren" makes a cancellation invoice (credit note) with a new number; both stay stored; then a new e-invoice can be made (new number).
  - New "Germany" version of the invoice in the private PDF file (you approved 27 Nov): with VAT it prints what the EU-with-VAT invoice prints; §25a without the tax-free export line. Goes live through your private repo.
  - Keep the database backups for at least 8 years: the e-invoice files are inside the database.
  - Not checked: the PDF is not a fully strict PDF/A-3 (its fonts are not embedded). The data inside is what counts legally and passes the schema check; a strict checker may still complain about the PDF part.

## 5. Before giving it to the dealer

1. All my test checks pass. After the 27 Nov answers, 2 of 69 backend checks still fail (both wait for "Your yes needed" 5, files without bank IDs); screen checks were 18/18 on 26 Nov and were not rerun.
2. He or his tax adviser approves one printed set of each document.
3. He uses Access and DriveBase side by side for 2–4 weeks with the same bank file. Monthly totals must match to the cent.
4. Delete the live data copy and `.claude/launch.json` when you stop testing on it.
5. On the server, after the `security-fixes` branch goes live (27 Nov):
   - Set up a copy of the backups outside the server: install rclone, connect it to a storage place, and put `BACKUP_RCLONE_REMOTE="name:folder"` into `/home/ubuntu/drivebase-backup.env`. Until then the backup log says "no copy outside this server".
   - If you use `/admin` on the live site: put your address into `nginx/admin-allow/my-ip.conf` on the server (see `nginx/admin-allow/README.md`). Otherwise it stays closed.
   - Check that `.env.production` does not list `localhost` in `CSRF_TRUSTED_ORIGINS` or `CORS_ALLOWED_ORIGINS`.
   - Copy the changed `vehicle_pdfs.py` (German date on the documents) to the private repo.
   - Tell the manager: in Business settings → Users each employee now has three boxes: Transactions, People & companies, Accounting & e-invoices. People & companies used to have no box and was never checked; now it is, so existing employees lose that list until he ticks the box.
   - After the `hardening` branch goes live: add `FIELD_ENCRYPTION_KEY=` with a new key to `.env.production` (how to make one is in `backend/.env.production.template`). Until then a key made from SECRET_KEY is used; keep both safe.
   - Check whether the Backblaze upload still runs (I could not reach the server over SSH from this PC). The deploy keeps any existing backup line in the crontab as it is.

---

## Other files (details and proof)

- [decisions.md](decisions.md): why we decided each thing.
- [REPORT.md](../../scratch/numbers_audit/REPORT.md): every problem with its place in the code, and how to rerun the checks.
- [access-comparison.md](../../scratch/numbers_audit/access-comparison.md): Access documents compared with the app's.
- [tax-wording-analysis.md](../../scratch/numbers_audit/tax-wording-analysis.md): the tax sentences (parked).
- [retired-metrics.md](retired-metrics.md): code of the removed numbers.

The files under `.agents/scratch/` are ignored by git because they hold real figures or details of the private documents.
