# Dealer documents, phase 1: what was built and how to try it

27 November 2026. Branch `document-templates` (made from `security-fixes`). Nothing committed.

## What changed, in plain words

- **Each business has its own documents now, stored as data.** A document has a name, buy or sale, when it shows (private/company, Germany/EU/outside EU, tax), copies with labels, and either a PDF form or one of the first dealer's existing generators ("code").
- **The first dealer keeps their PDFs.** A setup command filled in their six documents and four buttons. The old document addresses now go through the new system and call the same private code with the same inputs.
- **Proof:** for all 91 of the first dealer's cars in the local database, every document was made the old way and the new way, and every page was compared as a picture. Result: 819 documents, 830 pages, all identical. 80 documents could not be made either way (same error both times; see "Found along the way").
- **The e-invoice** now uses the business's document marked "is the invoice". For the first dealer that is their invoice, made exactly as before. A business without one sees "No document is set up as the invoice for this business".
- **PDF forms work:** boxes are read on upload, scripts are removed, values are written in, and the form layer is removed so the result is flat. Long values shrink (when the box size is "auto") or are reported as too long. Copies are joined, each with its own label.
- **Saved copies:** the first print of a document with "keep a saved copy" is saved. Next time: nothing changed → the saved original; layout or data changed → the app asks (the question on screen comes in phase 2).
- **Fields:** box names in the dealer's own words, each linked to an app value from a fixed list (dealer, buyer, seller, car, purchase, sale, print, yes/no, text by case, fixed text).
- **Amount in words** has its own helper now. Example: 101.500 → "einhunderteintausendfünfhundert" (the library wrote "einhunderteins­tausend…"). Checked against the library for every number up to one million.
- **Admin pages** for you: Documents (with upload), Document fields, Document buttons, Saved documents.

## How to try it

All from the repo root in PowerShell.

1. Setup (already run on your local database; a second run changes nothing):
   `cd backend; ..\acar_venv\Scripts\python.exe manage.py setup_code_documents --business "Haselhorst Automobile GmbH"`
2. Side-by-side check (about 7 minutes for all cars; add `--cars 5` for a quick run). It prints the summary and writes a report with pictures of any differing page to `.agents/scratch/document_check/<date-time>/`:
   `cd backend; ..\acar_venv\Scripts\python.exe manage.py check_code_documents --business "Haselhorst Automobile GmbH"`
3. In the app: open "Generate Documents" on a car and click the buttons. The PDFs are the same as before.
4. As superuser: `http://localhost:8000/admin/` → Documents. Upload a PDF form on a document, link its boxes under Document fields, set status to active.
5. The new addresses are listed under "Documents" at `http://localhost:8000/api/docs`.
6. Tests: `cd backend; ..\acar_venv\Scripts\python.exe manage.py test manager.tests.test_documents`

## Found along the way

- **Two sale documents crash for cars that are not sold yet**, before and after alike. Example: car 90 has no buyer and no sale date; its sale contract and binding order cannot be made. The window keeps those buttons grey, but the "Download PDF" link in the vehicles table is always shown. Today it gives an error page; now it answers "PDF could not be made" and the error goes to the server log. The fix belongs in the private code.
- **Turkish letters** (Ş, ğ, ı) cannot be printed with the standard PDF fonts. In PDF forms the app prints such a value with a second font that ships with the PDF library. Example: "Şahin" prints correctly, in a slightly different font from the rest of the line. Nothing to install on the server.

## Before this goes live

- Run the setup command on the server right after the migration. Without it, the first dealer's document buttons answer "not found".
- A real dealer PDF form has not been tried yet. The fill was tested with forms made for the tests.

## Rules kept

- Business B gets "not found" for every document, file, field, button and saved copy of business A (tests).
- Only new tables; no new columns on the business table. Files live in the database.
- Money is Decimal; net, VAT and gross come from the car's own numbers.
- The private generator code was called, never opened or copied.
