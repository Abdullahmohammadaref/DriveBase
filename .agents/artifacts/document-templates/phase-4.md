# Dealer documents, phase 4: the optional extras

27 November 2026. Branch `document-templates`. Nothing committed. You chose all four parts; the fifth (a starter set of contracts) was left out because its legal wording needs a lawyer.

## 1. EU flag on countries, region suggested in the window

- **Today (before):** the dealer picks "EU" or "outside EU" for every sale by hand.
- **Now:** the window highlights the answer from the buyer's country and says so. Example: car 91, buyer in Deutschland → "Verkauf in EU-Land" is marked "Vorschlag", with "Vorschlag aus dem Land des Käufers bzw. Verkäufers: Deutschland. Bitte prüfen." The dealer still clicks.
- The Documents card has a list "Wohin das Fahrzeug geht, nach Land": each country is "Automatisch" (guessed from its name) or marked Germany / other EU country / outside the EU. All 27 EU countries in the app's country list are recognised; every other country counts as outside the EU.
- A German buyer counts as an EU sale when the window only offers EU / outside EU (as for the first dealer).
- Stored in its own small table, because an old setup step breaks if the countries table gets a new column.

## 2. Boxes placed in the app

- **Before:** a PDF without form boxes was refused; boxes had to be drawn in a PDF editor.
- **Now:** any PDF can be uploaded. "Boxen in der App platzieren" shows the page; the dealer draws a box with the mouse, names it (their own words, with the existing field names offered), and picks text or tick box, font size (or "automatic"), alignment and several lines. Saved boxes are filled exactly like PDF-editor boxes.
- A document without any box cannot be activated. Placed boxes carry over to a new upload of the PDF; changing them counts as a new layout for saved originals.
- Uses pdf.js (pinned 4.10.38) to draw the page in the browser. Nothing new on the server.

## 3. First dealer: compare and switch tools

- A document can be marked "Dieses Dokument ersetzt …" (administrator only), pointing to one of the built-in documents.
- `python manage.py compare_replacement_documents --business "Haselhorst Automobile GmbH"` makes both for a few sold cars and saves side-by-side pictures (old left, new right) with the share of dots that differ, for checking by eye. They are never identical; they are made differently.
- "Umstellen" (administrator): the new document takes over the built-in one's buttons, its invoice mark and its saved originals; the built-in one becomes inactive. The old addresses (including the sale-contract link in the vehicles table) and the e-invoice use the new document. "Wieder das eingebaute nehmen" undoes it.
- **Still needed from you:** the dealer's blank documents as PDFs (or Word files). Without them nothing can be rebuilt; the tools are ready.

## 4. Word files

- A document can be a Word file (.docx). The dealer writes `{{Käufer Name}}` where a value goes, and puts paragraphs that only apply in some cases between a line `{{wenn Käufer ist Firma}}` and a line `{{ende}}` (`{{sonst}}` for the other case). Placeholders may be split by Word; they work in tables, headers and footers. Word's own formatting stays (a bold placeholder prints bold).
- The filled file is turned into a PDF by LibreOffice, so the dealer still gets a PDF and clicks Print. It takes a few seconds per document.
- Macro files (.docm content) are refused. Without LibreOffice on the server, Word documents say "Auf diesem Server nicht verfügbar".
- Server: the Dockerfile now installs LibreOffice Writer and metric-compatible fonts (about 300–500 MB more). Python: `python-docx==1.2.0` added to requirements. On this PC LibreOffice was installed for testing.

## Tried in the browser (on a copy of the local database, as an administrator)

1. Car 91 → sale documents → "Verkauf in EU-Land" highlighted as suggestion from Deutschland.
2. New Word document → uploaded a test .docx → seven placeholders listed → linked → preview: dealer name in the header, buyer "Muster GmbH" in bold, only the company paragraph, price table filled, "MUSTER" stamp.
3. New PDF without boxes → placed two boxes with the mouse ("Käufer Name", "Kilometerstand") → linked → preview: "Max Mustermann" and "86.500" on the lines.
4. Marked it as replacing "Verbindliche Bestellung" → "Umstellen": built-in one inactive, the button now prints the new one → "Wieder das eingebaute nehmen": back as before.
5. Countries list: guesses shown per country, can be changed.

The copy, the test login and the test files were deleted. Your real database only got the new (empty) tables.

## Good to know

- **Word look on the server:** LibreOffice renders Word files very closely but not always to the pixel; fonts like Calibri are replaced by look-alikes. Check the preview of each Word template once on the server.
- **Before going live** (unchanged): run `setup_code_documents` on the server after the migration.
