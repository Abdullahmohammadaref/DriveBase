# Dealer documents, phase 3: Documents and Fields in business settings

27 November 2026. Branch `document-templates`. Nothing committed.

## What changed, in plain words

- **Managers set up their own documents now.** Before, only the administrator could upload or change them. Built-in documents (the first dealer's six) stay administrator-only: a manager sees them, can preview them with one of their cars, but cannot change, activate or delete them.
- **A "Documents" card** in business settings lists every document with its side, conditions, copies and status, plus small warnings ("2 Boxen nicht verknüpft", "In keiner Schaltfläche").
- **Opening a document** shows, in one window:
  - its settings: name, buy or sale, order, the three conditions, copies, copy labels, "this is the invoice", "keep a saved original";
  - the PDF form: upload a new version, download, and go back to an older version with one click;
  - every box in the PDF: linked ones with a green tick, open ones with a dropdown "Was soll in „Kennzeichen“ stehen?" and a Link button (this creates the field);
  - a preview with the sample car, switchable between private/company, the three regions and the three tax cases, or with one of the dealer's own cars; values too long for their box are listed;
  - Activate (blocked until every box is linked, with the reason shown), Set inactive, Delete (refused while saved originals exist).
- **Buttons** are set up in the same card: name, side, order, and the documents in it, in order.
- **A "Fields" card** works like the choices page: one row per field, with name, linked value, date or number format, the texts for "text by case", or the fixed text. A field an active document uses cannot be renamed or deleted (the message says to set the document inactive first).
- Filled PDFs now carry the document's name as title, so the preview shows "Testvertrag" instead of a random code. The first dealer's built-in PDFs are untouched.
- All new text in German, English, Turkish and Arabic.

## Tried in the browser (on a copy of the local database, as a plain manager)

1. New document "Testvertrag" → upload a PDF form with five boxes → version 1 shows, five open boxes.
2. Link four boxes → activation still blocked: "Nicht alle Boxen sind mit einem Wert verknüpft." Link the fifth → the block is gone.
3. Preview with a company buyer and margin scheme → "Muster GmbH", 12.345,67, the amount in words shrunk to fit, a tick, and the "MUSTER" stamp.
4. Activate → "Aktiv: das Dokument erscheint jetzt bei passenden Fahrzeugen."
5. Fields card: type the fixed text "Verkauft wie besichtigt." and save → it shows in the next preview. Rename "Käufer Name" → refused with the message above.
6. Built-in "Kaufvertrag (Ankauf)" → read-only note, greyed-out settings, preview only with a car number.
7. The new document showed "In keiner Schaltfläche" → made a button "Testvertrag drucken" → the documents window for car 91 now offers it as a fourth sale button.

The copy, the test login and the test form were deleted afterwards. Your real local database has no test document, field or user.

## Good to know

- **Without a button, a document does not show in the documents window** when the business has buttons for that side. Today: the first dealer has buttons, so a new document needs to be put in one. The list and the editor say so.
- **A new upload puts an active document back to draft** until it is activated again.
- **The dealer's PDF editor decides the font size.** A box set to "auto" shrinks long text; a box with a fixed size reports the value as too long instead.
