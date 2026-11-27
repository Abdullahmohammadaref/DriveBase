# Dealer documents, phase 2: the "Generate Documents" window

27 November 2026. Branch `document-templates`. Nothing committed.

## What changed, in plain words

- **The buttons come from the server.** The window asks the server which documents and buttons the business has for this car. The first dealer sees the same buttons as before, in the same order, with the same icons and colours.
- **The region question only when needed.** It shows only if one of the business's documents depends on where the car goes. The first dealer gets the same two answers as before ("Verkauf in EU-Land", "Verkauf außerhalb der EU"). A business whose PDF forms depend on the region gets three: within Germany, another EU country, outside the EU.
- **"Fill in first" from each document.** The grey button lists what is missing for that business's documents. For the first dealer it is the same four values as before. Example: car 90, not sold yet → "Verkauf: Datum, Verkauf: Zahlungsart, Käufer: Name".
- **Saved original or new version.** When a saved original exists and something changed since, the window asks before opening:
  > „Quittung / Rechnung" wurde am 27.11.2026 zuerst gedruckt. Die Fahrzeugdaten haben sich seitdem geändert.
  > Das gespeicherte Original zeigt die alten Daten.
  > [Gespeichertes Original drucken] [Mit aktuellen Daten drucken]

  The saved original is the first, highlighted button. When the layout changed, the second button says "Mit neuem Layout drucken".
- **Same preview window, tabs and Print button** as before.
- **All new text in German, English, Turkish and Arabic**, including a label for every app value (also used by the fields page in phase 3).

## Tried in the browser (on a copy of the local database)

1. Car 91 → "Verkaufsdokumente" → the same two region answers → "Verkauf außerhalb der EU" → the same three buttons → "Quittung / Rechnung" opens two tabs, with the outside-EU invoice ("NETTO-EXPORT-PREIS").
2. Back → "Verkauf in EU-Land" → "Quittung / Rechnung" → the question above appears. "Gespeichertes Original drucken" opens the outside-EU invoice that was printed first. "Mit aktuellen Daten drucken" opens the EU invoice with VAT.
3. Car 90 (not sold) → the sale button is grey and lists the three missing values.
4. The same window in English.

The copy and its test login were deleted afterwards. The real local database has no saved copies from this.

## How to try it yourself

Start the backend and the frontend as usual, open a car, click "Dokumente erstellen". The first print of each invoice is now saved. Change the region or the price and open the invoice again to see the question.

## Small differences you may notice

- The "fill in" list uses the new value names. Today: "Käufer (Rechtsträger)". Now: "Käufer: Name".
- Choosing the other region after a first print counts as changed data, so the question appears. Example: the invoice was first printed for "outside EU"; choosing "EU" now asks which version to print.
