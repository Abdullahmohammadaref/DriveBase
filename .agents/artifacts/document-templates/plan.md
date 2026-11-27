# Each dealer brings their own documents: plan

Written 27 November 2026. Updated the same day with your answers to the 7 questions (section 10). **Plan only. Nothing is built yet.** File references and code details are kept in the appendix at the end, so the main text stays readable.

---

## In one minute

- **Today:** the six contracts and invoices are Python code written for the first dealer. Every business gets those same six. A new dealer with other documents would need you to write new code and deploy it.
- **Should be:** each business has its own list of documents, stored as data in the app. Each document has a name, says when it shows (buy or sale, private or company buyer, Germany / EU / outside EU, tax type), how many copies to print, and a template file.
- **Template files: fillable PDF forms** (your choice). The dealer's own PDF gets named boxes. The app writes the car's data into the boxes. The result looks exactly like the dealer's PDF.
- **Box names are the dealer's own words,** in any language, like on the choices page. Each name is linked to a value from the app ("Käufer Name" → buyer's name).
- **The dealer always gets a PDF** in the same preview window as today, and clicks Print. Nothing changes there.
- **The first dealer:** keeps the current code, plugged in as a document of kind "code". A setup command fills in their documents and buttons, and a side-by-side check proves the PDFs did not change.
- **Saved invoice copies:** built now. The first print of an invoice is saved. If the layout changed since then, the app asks: print the saved original, or the new layout?
- **Still manual for you:** approving registrations and deactivating accounts, as today. No payment integration.

---

## 1. How documents work today

### What the dealer sees

On a car, the dealer opens the "Generate Documents" window:

1. **Purchase Contract**: opens one PDF straight away.
2. **Sale Documents**: asks "Sale to EU country" or "Sale outside EU", then offers three buttons:
   - **Sales Agreement**: makes 2 PDFs (the agreement and the identity check).
   - **Receipt**: makes 2 PDFs (the invoice and the identity check). Only this one uses the EU / outside EU answer.
   - **Binding Order**: makes 1 PDF.

The buttons stay grey until four things are filled in: price, date, payment method, and the buyer (or seller).

A sixth document, the sale contract, is not in this window. It opens from a link in the vehicles table.

The PDFs open in the app's own preview window, one tab per PDF. The dealer clicks Print.

### What happens behind the button

- The server has one fixed address per document (six in total), plus one that packs chosen documents into a ZIP file.
- Each address calls one Python function from the private folder. That folder is not in this repo. The deploy copies it from your second, private repo onto the server.
- The invoice code holds several versions inside it (Germany, EU, outside EU). The window offers EU and outside EU. The e-invoice asks for the Germany version and passes in the invoice number.
- The amount in words uses a German number-to-words library. That library misspells some numbers (101.500 € came out as "einhundert**eins**tausend…"). The private code has a fix for this.

### What is wrong with that for more dealers

| # | Wrong today | Should be |
|---|---|---|
| 1 | Every business gets the first dealer's six documents. Example: a second dealer clicks "Purchase Contract" and gets the first dealer's layout and wording. | Each business sees only its own documents. A business with none sees "No documents set up yet". |
| 2 | Documents are code. A dealer with 3 documents means 3 new Python files from you, plus a deploy. | You upload 3 PDF forms in the app. No deploy. |
| 3 | The buttons are fixed in the screen: always Purchase Contract, then Sales Agreement / Receipt / Binding Order. | The buttons come from the dealer's own list. A dealer with 1 document sees 1 button. A dealer with 15 sees their 15, grouped the way they want. |
| 4 | The EU / outside EU question comes up for every sale, even though only the invoice uses it. | The question comes up only when one of the dealer's documents depends on it. |
| 5 | The "fill in first" check is the same four fields for every document. Example: a dealer's contract prints the car's registration document number. If that is empty, the PDF has a blank line and nobody is told. | The app knows which boxes each document has and warns: "To unlock, fill in: registration document number". |
| 6 | The documents only exist on a server where the private files were copied in. A new server, or a fresh copy of the code, has no documents and the buttons fail. | The templates live in the database with the dealer's other data. They are in the daily backup. |
| 7 | The e-invoice PDF is the first dealer's invoice. A second dealer's e-invoice would carry the first dealer's invoice layout. | Each business marks one of its documents as "the invoice". The e-invoice uses that one. |
| 8 | Re-printing an old invoice makes it again from today's code and today's data. If either changed, the "same" invoice looks different. | The first print is saved. Re-printing offers the saved original (section 6). |

---

## 2. The idea: a document list per business

### An example

Dealer B brings three documents:

| Name (dealer's own words) | Used on | Shows when | Copies |
|---|---|---|---|
| Kaufvertrag | Sale | Always | 2 ("Exemplar Käufer", "Exemplar Verkäufer") |
| Rechnung | Sale | Always | 1 |
| Ausfuhr-Erklärung | Sale | Car goes outside the EU | 1 |

When a car goes to Switzerland, the window shows all three. When it stays in Germany, it shows the first two.

### What each document holds

- **Name**: the dealer's own name for it, for example "Kaufvertrag". This is the dealer's data, so it is not translated.
- **Used on**: buy or sale.
- **Shows when**: three fixed questions. Each one is "any" or one answer. A document shows only when all three match.
  - **Other side**: private person or company. The app reads this from the buyer (on a sale) or seller (on a buy).
  - **Where the car goes**: Germany, another EU country, or outside the EU. The window asks, as today. Later the app can pre-select it from the buyer's country.
  - **Tax**: normal VAT, margin scheme (§ 25a), or no VAT. The app reads this from the car's tax choice, using the same rule the screens use for net and VAT. That rule is still an open question for you, so the documents follow whatever you decide there.
- **Copies**: how many times the document goes into the PDF. Each copy can print its own label, like "Exemplar Käufer".
- **Order**: where it shows in the list.
- **Template file**: the PDF form (or, for the first dealer, which piece of code).
- **Is the invoice**: yes for at most one sale document per business. The e-invoice uses it.
- **Keep a saved copy**: on by default for the invoice, can be switched on for any document (section 6).
- **Status**: draft (only you or the manager can preview it) or active (shows on cars).

### Buttons (optional)

A button is a named group of documents that come out in one click. Today's "Receipt" button is a group: invoice plus identity check.

- One document can be in several buttons. Today the identity check is in both "Sales Agreement" and "Receipt".
- A button hides itself when none of its documents match the car.
- A business that sets up no buttons gets one button per document.

### What adding conditions later means

The three questions are fixed in code, for all dealers. If a dealer one day needs a new kind of condition (for example "car is older than 10 years"), you add it once and every dealer can use it. That is product work, not per-dealer work.

---

## 3. Template files: fillable PDF forms

### What it is

A fillable PDF form is a normal PDF with named boxes on top. Example: the dealer's Kaufvertrag PDF, with a box over the "Käufer:" line named "Käufer Name". You add the boxes once, with a PDF editor. The app then writes the car's data into the boxes and makes the finished PDF.

The boxes are "flattened" at the end. That means the text becomes part of the page, so it cannot be edited and looks the same in every viewer and printer.

### Why PDF forms (your choice, and a good one)

| What matters | PDF form |
|---|---|
| Looks exactly like the dealer's paper | Yes. It *is* their PDF. Lines, logos, fonts and spacing do not move at all. |
| Printing | The dealer gets a PDF in the preview, clicks Print. Same as today. |
| Server | Nothing extra to install. The PDF library is already there (the e-invoice uses it). |
| Speed | Instant. |
| Setup work for a new dealer | Draw the boxes in a PDF editor and name them. About 15–45 minutes per document. |

### What a PDF form cannot do, and how the plan handles it

| Limit | How we handle it |
|---|---|
| A whole paragraph cannot appear or disappear. Example: a warranty paragraph only for private buyers. | Upload one PDF per case and let the conditions pick the right one. Example: "Kaufvertrag privat" shows for private buyers, "Kaufvertrag Firma" for companies. |
| Short sentences that change by case. Example: the § 25a line on margin-scheme invoices. | A box linked to "text by case". The dealer types the sentence for each case once (normal VAT: empty; margin: "Gebrauchtgegenstand / Sonderregelung (§ 25a UStG)"; no VAT: their own sentence). |
| Ticks. Example: "☐ Privat ☐ Gewerblich". | A tick box linked to a yes/no value ("buyer is a company"). |
| Long text may not fit a box. Example: an amount in words like "zweihundertdreiundfünfzigtausendneunhundertneunundneunzig". | The box can shrink its text to fit, or have two lines. The preview warns when a value is too long for its box. |

### Word files: kept as a later option, not built now

The first version of this plan suggested Word files with blanks, turned into PDFs on the server. Their only real advantage is paragraphs that show or hide inside one file. The price: the server grows by roughly 300–500 MB, each click takes 1–3 seconds, and the look can move slightly (a line break somewhere else). Since you want the PDFs exact to the last detail, PDF forms come first. Word can be added later if a dealer has documents with many case-by-case paragraphs.

Either way, the dealer would never see a Word file. They always get a PDF.

### Safety of uploaded PDF files

A template is a file from outside. So:

- Size limit (for example 10 MB) and a check that the file really is a PDF.
- Scripts inside the PDF are removed on upload, and the finished PDF never contains any.
- In the first version only you (the superuser) upload templates. Dealer managers get the upload button later (phase 3).

---

## 4. Fields: the dealer names them

### How it works (like the choices page)

Each business has a **Fields** list. A field has:

- **A name, in the dealer's own words and language.** Examples: "Käufer Name", "Alıcı Adı", "Fahrgestellnummer".
- **What it is linked to,** picked from a dropdown of the values the app has (the list below).
- **For some values, how it looks.** Example: a date as "27.11.2026" or "27. November 2026".

The boxes in a dealer's PDF are named with these field names. The same field can be used in all the dealer's documents.

### On upload

1. The app reads every box name in the PDF.
2. Box names that match a field are linked automatically.
3. For a new box name, the upload screen shows a dropdown right next to it: "What should go in 'Kfz-Kennzeichen'?" Picking a value creates the field. No need to rename boxes in the PDF.
4. The document cannot be activated while a box is unlinked.

The app works out "fill in first" from the fields a document uses. Example: a document with a "Fahrgestellnummer" box warns when the car has no VIN.

### The values the app has

This list is fixed in the app. The names shown in the dropdown are translated into German, English, Turkish and Arabic. New values are added once, in code, for all dealers.

| Group | Values | Example output |
|---|---|---|
| Dealer (from business settings) | name, street and number, postal code, city, country, phone, fax, email, tax number, VAT ID, managing director, court, register number, bank name, IBAN, BIC, logo (picture) | `Autohaus Beispiel GmbH`, `DE123456789` |
| Buyer (sale documents) | name, street and number, postal code, city, country, phone, email, tax number | `Max Mustermann`, `10115`, `Berlin` |
| Seller (buy documents) | the same | `Erika Musterfrau` |
| Car | make, model, body type, full name, VIN, registration document number, license plate, first registration, year, km, color, fuel, transmission, power kW, power PS, next inspection (HU), damage, condition, car number | `Volkswagen Golf Limousine`, `WVWZZZ1KZAW000001`, `86.500` |
| Purchase | date, delivery date, payment method, price gross, price net, VAT, VAT rate, price in words, cents | `9.500,00`, `19`, `neuntausendfünfhundert`, `00` |
| Sale | date, delivery date, payment method, price gross, price net, VAT, VAT rate, price in words, cents, invoice number | `12.345,67`, `zwölftausenddreihundertfünfundvierzig`, `67`, `Rng-0042` |
| Print | today's date, copy number, number of copies, copy label | `27.11.2026`, `1`, `2`, `Exemplar Käufer` |
| Yes/no (for tick boxes) | buyer is a company, seller is a company, buy had VAT, normal VAT, margin scheme, no VAT, Germany, EU, outside EU | ☑ or ☐ |
| Text by case | the dealer types one text per case: by tax (normal / margin / none), by region (Germany / EU / outside EU), or by buyer type (private / company) | `Gebrauchtgegenstand / Sonderregelung (§ 25a UStG)` |
| Fixed text | the dealer types it once | `Gerichtsstand ist Berlin.` |

Rules behind the values:

- All maths happens in the app, with exact money numbers (never rounded floating point). The PDF only receives finished text.
- Money looks like `12.345,67` (no € sign, so the dealer's PDF prints "€" or "EUR" next to the box as it likes).
- Net, VAT and gross come from the car's own numbers, the same ones the screens show. So the margin rule (VAT only on the margin when the car was bought without VAT) is in the documents automatically.
- **Amount in words** comes in two parts ("price in words" and "cents"), so each dealer can print it their way. The app writes a new, public helper for the words, with the "einhunderteintausend" fix and tests for the numbers that used to go wrong (101.500, 201.000 and so on).

The legal wording stays in the dealer's PDF and in their "text by case" entries. The app gives facts. It does not write legal sentences for the dealer.

### The check and the preview

When a PDF is uploaded, the app:

1. **Opens it.** Is it really a PDF? Under the size limit? Does it have boxes?
2. **Lists every box** and links it to a field (above).
3. **Makes a preview** with a built-in sample car (sample buyer "Max Mustermann", a VW Golf, 12.345,67 €). Dropdowns switch the sample between private / company buyer, Germany / EU / outside EU, and normal VAT / margin / no VAT, so every version can be seen. The preview has "MUSTER" across each page (the e-invoice preview already does the same with "ENTWURF").
4. **Warns about values too long for their box.** Example: "In the sample, 'Käufer Adresse' is too long for its box. Make the box wider, give it two lines, or let it shrink the text."
5. **Optional:** preview with one of the dealer's real cars, also stamped.

A template stays a **draft** until someone presses "Activate" after looking at the preview. Older uploads are kept, so a bad upload can be rolled back with one click.

---

## 5. Storage and privacy

### Yes, the file itself goes in the database

Not just a link to it. SQLite can hold whole files (as "blobs"). The app already does this: every issued e-invoice PDF is stored inside the database today. A template PDF goes in the same way, with the business it belongs to.

| # | Wrong today | Should be |
|---|---|---|
| 1 | The public files folder (logos, car photos) can be opened by anyone who has the link. No login needed. | Templates never go in that folder. |
| 2 | The first dealer's documents live in a second, private repo and are copied in on every deploy. | Templates live in the database, tied to their business. |

Why this is good:

- There is no public link to a template. Every read goes through a logged-in request that checks the business.
- The daily database backup already includes them. Nothing new to back up.
- No new folder or server setting to forget.
- Size is small: 15 templates of about 300 KB each is about 5 MB per dealer. Saved invoice copies add about 100–300 KB per sold car.

### Who can do what

| Who | Can |
|---|---|
| Manager of that business | Upload, download, change, preview, activate, delete its own templates and fields. |
| Employee of that business | Make documents for cars. Cannot download the template file itself. |
| Any other business | Nothing. To them the template does not exist ("not found"). |
| You (superuser), during onboarding | Upload and set up templates for a business through the admin pages. The security fixes (not live yet) close those pages to everyone except your own IP addresses. |

Upload, change, activate and delete each write an entry in the activity log. Template content is never written to the server logs.

Nothing goes into git, so there is nothing to hide with `.gitignore`.

### How this replaces the private repo over time

1. **For now:** the private repo stays. The deploy keeps copying the first dealer's code as today (your answer to question 6).
2. **Later, if you decide to:** the first dealer's six documents are rebuilt as PDF forms and compared side by side with today's PDFs.
3. **After your OK:** their documents switch to the PDF forms. The code versions stay switched off for a month as a fallback.
4. **Then:** the deploy step that copies the private files, and the private repo copy, can go.

One thing must be sorted out first. The private folder also holds the transaction PDFs (one transaction, and the list export). Those are the app's own reports, the same for every dealer, not dealer documents. They need a home before the private repo can go, for example in this repo if they hold nothing confidential. Your call.

---

## 6. Keeping the first dealer working, and saved copies

### The "code" kind

A document can be of kind "code". Instead of a file, it names one of the six existing functions. When the dealer clicks, the app calls that function exactly as today, with the same inputs. So the PDFs stay exactly the same.

- Only you can create "code" documents. A business without them never reaches this code. That fixes problem 1 in section 1.
- If the private files are missing on a server, the button says "Not available on this server" and nothing crashes.

### The setup, filled in for you, with proof

You asked to see that the new system gives this dealer the same setup and the same PDFs, down to the smallest detail. So phase 1 includes:

1. **A setup command** that fills in this dealer's documents and buttons as data:
   - Buy: **Purchase Contract** (one PDF).
   - Sale: **Sales Agreement** (agreement and identity check), **Receipt** (invoice and identity check), **Binding Order**.
   - The sale contract as a document, so the link in the vehicles table keeps working.
   - The invoice marked "is the invoice" (so the e-invoice keeps working) and "keep a saved copy".
   - The invoice still gets the EU / outside EU answer, so the question still comes up for this dealer.
2. **A side-by-side check.** For a set of real cars from your local database, every document is made twice: once the old way, once through the new system. Each page of both is turned into a picture and compared dot by dot. The result is a short report: "6 documents × N cars: all pages identical", or exactly which page differs. You can rerun it yourself. (The raw PDF files differ by their hidden creation time, so the pictures are compared, not the files.)

The project rule stays: **no change to the first dealer's layout without your explicit OK.**

### Saved copies of printed invoices (built now)

- The first time an invoice is printed for a car, the app saves that exact PDF. It also notes which layout made it: the template version, or for "code" documents a fingerprint of the private code file, so a deploy that changes the code counts as a new layout.
- Next time someone opens that car's invoice:
  - **Nothing changed:** the saved copy opens, as normal.
  - **The layout changed since then:** the app asks:
    > This invoice was first printed on 12.03.2026 with an older layout.
    > [Print saved original] [Print with new layout]
  - **The car's data changed since then** (for example the price was corrected): the same question, with a note "The saved original shows the old data".
- "Print saved original" is the first, highlighted button, because an issued invoice should stay unchanged for years. "Print with new layout" makes a fresh PDF and does not replace the saved original.
- The same works for any document where "keep a saved copy" is switched on.
- The e-invoice already stores its own PDF. It keeps doing that.

### The old addresses

The six old document addresses (and the ZIP address) keep working for one release. They now look up that business's "code" document. A business without one gets "not found". Once the window uses the new addresses, the old ones can be removed.

---

## 7. Onboarding a new dealer

1. **Dealer registers. You approve** (as today).
2. **You collect their documents** and ask, for each one: buy or sale? When is it used (private / company buyer, Germany / EU / outside EU, tax)? How many copies, and with which labels? Any sentences that change by case?
3. **Make a PDF of each one** if it is not a PDF yet. Word: "Save as PDF". Paper: scan it, or better, type it up once and save as PDF.
4. **Add the boxes** in a PDF editor and give them names. Adobe Acrobat (paid) finds most boxes by itself. Free editors can do it by hand.
5. **Upload** in the app. Link any new box names to app values with the dropdowns. Type the "text by case" sentences.
6. **Preview** with the sample car in every version, then with one of the dealer's real cars. Fix boxes that are too small.
7. **Set it up:** conditions, copies, labels, order, buttons, which one is the invoice. Mostly dropdowns.
8. **Activate.** The dealer prints a test set on a real car and says OK.

Rough time per document: 15–45 minutes, mostly drawing boxes and checking the preview.

### What stays manual for you

- Approving registrations.
- Deactivating accounts.
- Uploading and activating templates in the first version (managers can do it themselves from phase 3).
- Adding an app value that does not exist yet. That is code, but done once for every dealer.

No payment integration is planned. Billing a dealer for setup help, if you want to, happens outside the app.

### When code is still needed

- A new value the app does not have yet (for example the buyer's date of birth).
- A new kind of condition.
- A document that needs a calculation the app does not do (for example financing instalments).

### Optional, later

- **Boxes placed in the app:** click on a page of the dealer's PDF to place a box, instead of using a PDF editor. Bigger work. Only if setting up boxes turns out to be the slow part.
- **A starter set** for dealers with no documents of their own. They should have their own lawyer check the wording.

---

## 8. Phases

**Phase 1: server side. The first dealer sees no change.** About a week.
- New tables: documents, uploaded files (with history), buttons, fields, saved copies.
- The values list, the new amount-in-words helper, the conditions.
- PDF forms: read the boxes, fill them, flatten them, join copies, warn about values too long for a box.
- The "code" kind, the setup command for the first dealer, and the side-by-side check with its report.
- Saved copies with the "saved original or new layout" question.
- New addresses: list the documents for a car, make one PDF, make a ZIP, upload, check, preview, fields, values list.
- Old addresses route through the new code. The e-invoice uses "is the invoice".
- Admin pages, so you can upload and set up templates.
- Tests (see appendix).

**Phase 2: the "Generate Documents" window.** A few days.
- Buttons come from the server.
- The region question only when needed.
- "Fill in first" from the fields each document uses.
- The "saved original or new layout" question.
- The same preview window and tabs as today, and the same Print button.
- All new text in German, English, Turkish and Arabic.

**Phase 3: Documents and Fields sections in business settings, for managers.** A few days.
- Documents: list, upload, link boxes, preview with the variant dropdowns, conditions, copies, labels, buttons, roll back.
- Fields: list, add, rename, link to an app value, "text by case" entries. Works like the choices page.

**Phase 4: optional, as needed.**
- Rebuild the first dealer's documents as PDF forms, compare, switch, retire the private repo.
- Word files, if a dealer has documents with many case-by-case paragraphs.
- Placing boxes in the app.
- An "EU member" choice on countries, so the region is pre-selected.
- Starter set.

---

## 9. Risks

| Risk | What could happen | What to do |
|---|---|---|
| Boxes and fonts | A filled value prints in a different font or size than the rest of the page. | Each box keeps the font set in the PDF editor. If a PDF's own font cannot be used for new text, the app draws the values itself at the box positions, with the same drawing tool the first dealer's code uses. Prove this in phase 1 on a real dealer form. |
| Long values | A long name or amount in words does not fit its box. | Shrink-to-fit or two-line boxes. The preview warns. |
| Many cases | A dealer with very different paragraphs per case needs several PDFs of one contract. | Conditions pick the right one. If a dealer ends up with too many copies, that is the moment to add Word files (phase 4). |
| Templates are files from outside | A PDF carries a script, or is huge. | Size limits, scripts removed. Only you upload at first. |
| Tax rule still open | The "tax" condition and the VAT numbers depend on how a sale is taxed, which you are still deciding. | Documents use the same single rule as the screens. When you decide, it changes in one place. |
| Saved copies vs. corrected data | Someone fixes a wrong price after printing, re-prints the saved original, and hands out the old price. | The question says clearly that the saved original shows the old data. A real correction of an issued invoice should be a cancellation and a new invoice. The e-invoice already works that way. |
| First dealer breaks | A wrong setup changes what they print. | "Code" documents call the same functions with the same inputs. The side-by-side check compares every page as a picture. |
| Legal wording | A dealer blames the app for wrong wording. | The wording is in the dealer's own PDF and texts. The app only fills in facts. Say so in your terms of use. |
| Business table | Adding columns to the business table breaks an old migration (this already happened with the cash book settings). | All new data goes in new tables. |

---

## 10. Your answers (27 Nov 2026)

| # | Question | Your answer | What the plan does |
|---|---|---|---|
| 1 | Template kind | PDF. | Fillable PDF forms. Word only later, if needed. The dealer always gets a PDF and clicks Print, as today. |
| 2 | Where templates are kept | Database, if it can hold files. | It can. The file itself goes in the database, like issued e-invoice PDFs already do. |
| 3 | Who uploads | You at first. Show that the first dealer's setup and PDFs can be copied exactly. | Only you upload in phases 1–2. A setup command fills in the first dealer's documents and buttons. A side-by-side check proves every page is identical. |
| 4 | Buttons from data | Yes. | Buttons are data. The first dealer keeps the same three. |
| 5 | Field names | In the dealer's own words and language, linked to app values, like the choices page. | A Fields list per business. Each field links to a value from the app's fixed list. |
| 6 | First dealer's code | Keep it for now, decide later. | "Code" kind. Rebuilding is phase 4, optional. |
| 7 | Saved invoice copies | Build it now. Let the user choose old or new layout when the layout changed. | Built in phases 1–2. The saved original is the default choice. |

---

## Appendix A: code facts (for building)

### Today

- **Server addresses:** `backend/manager/api.py` lines 3253–3374. Six `GET /vehicles/{internal_id}/pdf/<type>` endpoints (`buy-contract`, `sale-contract`, `identity-check`, `binding-order`, `sale-agreement`, `receipt?region=`) and `GET /vehicles/{internal_id}/pdf/download-zip?docs=a,b&region=` with the ZIP file names written in. Each checks the car belongs to `get_user_business(request)`, then calls the legacy function through `views.py`. No check on *which* business may use which generator.
- **`backend/manager/views.py` lines 10–21** imports the private functions. Importing `views` fails if the private folder is missing.
- **Private interface** (`backend/manager/pdf_generators/`, gitignored, deployed from the private repo; content not read for this plan):
  - `vehicle_pdfs.generate_vehicle_buy_contract_pdf(request, business_name, vehicle_internal_id)`
  - `vehicle_pdfs.generate_vehicle_sale_contract_pdf(request, business_name, vehicle_internal_id)`
  - `vehicle_pdfs.generate_identity_check_pdf(request, business_name, vehicle_internal_id)`
  - `vehicle_pdfs.generate_binding_order_pdf(request, business_name, vehicle_internal_id)`
  - `vehicle_pdfs.generate_sale_agreement_pdf(request, business_name, vehicle_internal_id)`
  - `vehicle_pdfs.generate_receipt_verkaufvertrag_pdf(request, business_name, vehicle_internal_id, region=None, invoice_number=None)`. Region values in use: `eu` and `outside_eu` (window), `de` (e-invoice).
  - Private helpers: `_amount_in_words(amount)`, `_net_from_gross(gross, tax)`, `_vehicle_condition_text(vehicle)`.
  - All return a Django `HttpResponse` with `Content-Type: application/pdf` (the e-invoice checks status 200 and that type).
  - Also in that folder, out of scope here: `transaction_pdfs.generate_transaction_pdf(request, business_name, transaction_internal_id)`, `generate_transaction_pdf_with_data(transaction, business)`, `generate_transactions_summary_pdf(business, transactions_queryset, start_date=None, end_date=None, filter_summary=None)`.
- **`backend/manager/pdf_helpers.py`:** `safe_display`, `get_vehicle_display_name`, `patch_vehicle_for_pdf` (adds `get_*_display()` for old code). Its float VAT branch no longer runs, because `Vehicle.buy_price_taxes` / `sale_price_taxes` are now properties. Do not copy that maths into the values builder.
- **E-invoice:** `backend/manager/einvoice.py`. `invoice_pdf()` calls the receipt generator with `region='de', invoice_number=number`. `with_draft_mark()` (stamps "ENTWURF", uses `pypdf` and `reportlab`) can be reused for the "MUSTER" preview. Issued PDFs are stored in `EInvoice.pdf` (a `BinaryField`), the same storage proposed for templates and saved copies.
- **Frontend:** `frontend/src/components/vehicles/ContractModal.tsx` (hard-coded steps and buttons; `as any` on lines 43 and 57); `frontend/src/components/vehicles/VehicleTable.tsx:335` (direct `sale-contract` link); `frontend/src/components/common/PdfPreviewModal` and `frontend/src/lib/desktop/pdfHandler.ts` (`resolvePdfUrl`, `PdfEntry {label, url}`) stay.
- **"Fill in first":** `backend/manager/vehicle_api.py` lines 147–163, `resolve_can_generate_buy_contract` / `resolve_can_generate_sale_contract`.
- **Models (`backend/manager/models.py`):** `Business` (name unique; do not add columns, see the note on `CashBookSettings`: migration 0081 imports the real `Business`), `LegalEntity.type` (`individual` / `company`), `TaxPercentage.is_no_tax`, `Vehicle.buy_has_no_vat`, `Vehicle.buy_price_net`, `Vehicle.sale_price_net` (margin rule), `Vehicle.buy_price_taxes`, `Vehicle.sale_price_taxes`, `Vehicle.next_sale_invoice_number()`, `Vehicle.sale_invoice_number`. `Country` has only a name (no EU flag).
- **Public files:** `nginx/nginx.conf` `location /media/` serves `/app/media/` with no auth and `Access-Control-Allow-Origin *`.
- **Deploy:** `.github/workflows/deploy.yml` lines 86–93 copy `pdf_generators/*.py` from `/home/ubuntu/drivebase-private`.
- **Server image:** `Dockerfile` is `python:3.12-slim-bookworm`, 2 gunicorn workers, 120 s timeout. `requirements.txt` already has `pypdf`, `reportlab`, `num2words`, `drafthorse`. PDF forms need nothing new on the server.
- **Backups:** `scripts/backup.sh` backs up `db.sqlite3` (daily, 30 days) and `media/` (7 days). Templates and saved copies in the database are covered without changes.
- **Desktop app:** Tauri talks to the same cloud server, so nothing changes there.

### Proposed shape (to refine in phase 1)

New tables, all with a `business` foreign key, per-business `internal_id` exposed in the API (never the pk), new fields nullable/blank, `verbose_name` with `gettext_lazy`:

- `DocumentTemplate`: business, internal_id, name, side (`buy` / `sale`), kind (`pdf_form` / `code`; later `docx`), code_key (for `code`), party_type (null = any / `individual` / `company`), region (null = any / `germany` / `eu` / `outside_eu`), tax_case (null = any / `normal` / `margin` / `none`), copies, copy_labels (one per line), sort_order, is_invoice (at most one per business, sale only), keep_saved_copy, status (`draft` / `active` / `inactive`), created/updated by and at.
- `DocumentTemplateFile`: template, file (`BinaryField`), file_name, size, sha256, box_names (JSON, read on upload), uploaded_by, uploaded_at, is_current. Keeps history for roll back.
- `DocumentField`: business, internal_id, name (dealer's words; unique per business), source (key from the fixed values list), format (for dates and similar), case texts (for "text by case": one text per case), fixed_text.
- `DocumentButton`: business, internal_id, name, side, sort_order, plus an ordered link to templates (one template can be in several buttons).
- `SavedDocument`: business, vehicle, template, pdf (`BinaryField`), layout_fingerprint (template file sha256, or sha256 of the private code file for `code`), data_fingerprint (hash of the values that went in), first_printed_at, printed_by. One per vehicle and template.

Code layout: a `documents_api.py` router mounted in `backend/drivebase/urls.py`, thin handlers. Logic in plain modules: values builder (car + business + region → dict of finished strings and yes/no flags, Decimal only, reusing `fmt_eur` / `fmt_date` from `accounting_reports.py` where they fit), German amount-in-words helper (with the "-eintausend" fix), PDF form filler, code renderer (a registry `code_key → function, needs_region`), saved-copy logic, and one service that picks matching templates and joins copies with `pypdf`.

API sketch:
- `GET /vehicles/{internal_id}/documents?side=sale&region=eu`: buttons and documents that match, each with "missing" fields, `needs_region`, and for saved copies `layout_changed` / `data_changed` with the first print date.
- `GET /vehicles/{internal_id}/documents/{template_id}/pdf?region=&version=saved|new`: one PDF (copies included).
- `GET /vehicles/{internal_id}/documents/zip?ids=1,2&region=`: replaces `download-zip`.
- Manager or superuser only: `GET/POST/PUT/DELETE /document-templates`, `POST /document-templates/{id}/file` (returns box names and which are unlinked), `POST /document-templates/{id}/activate`, `POST /document-templates/{id}/rollback`, `GET /document-templates/{id}/preview?party=&region=&tax=&vehicle=`, `GET/POST/PUT/DELETE /document-fields`, `GET /document-fields/sources` (the fixed list with labels), and the same CRUD for `/document-buttons`.
- All calls from the frontend go through `frontend/src/lib/api.ts`. CSRF stays on.

PDF form notes:
- Read boxes with `pypdf` (`PdfReader.get_fields()`, widget annotations per page for positions). Fill text boxes and tick boxes, then flatten.
- If filling with `pypdf` does not look right for a form (font, auto size), fall back to: read each box's rectangle, draw the value with `reportlab` at that position (font and size from the box, shrink-to-fit by `stringWidth`), merge onto the page with `pypdf`, drop the form layer. Decide in phase 1 on a real form.
- Too-long warning: measure the value with `reportlab.pdfbase.pdfmetrics.stringWidth` against the box width.
- On upload strip `/JavaScript`, `/OpenAction`, `/AA` entries.

Side-by-side check (phase 1, rerunnable script in `.agents/scratch/` or a management command):
- For N real cars of the first dealer, call each old generator directly and through the new service.
- Render each page to an image (for example with `pypdfium2`, used only by this check, not added to the server image) and compare pixels. Report identical / which page and how many pixels differ.
- Needs the local database and the private files, so it runs on your PC.

Tests to write (backend, `manager.tests`):
- Business B cannot list, download, preview or use business A's templates, fields, buttons, saved copies or "code" documents (404).
- Old addresses give 404 for a business without the matching "code" document; unchanged for the first dealer.
- E-invoice still builds for the first dealer through "is the invoice".
- Amount in words: 101.500, 201.000, 1.000.000, 0,99 and so on.
- Conditions: margin / normal / none, private / company, the three regions.
- Upload check: non-PDF, too big, no boxes, unlinked box blocks activation, scripts stripped.
- Copies and labels: page count = pages × copies.
- Saved copies: first print saves; same layout returns the saved bytes; changed template or code fingerprint sets `layout_changed`; "new" does not overwrite the saved original.
- Money values are Decimal end to end and match the car's own net and VAT.

Before building: run GitNexus `impact` on `invoice_pdf`, the six PDF endpoints, `ContractModal`, `VehicleListSchema` and the `Vehicle` net/VAT properties (it was not connected while this plan was written). Afterwards: `README.md`, `PROJECT_MAP.md`, and `schema.prisma` need the new tables.
