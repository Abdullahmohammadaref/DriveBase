"""
Dealer documents (27 Nov 2026, see .agents/artifacts/document-templates/plan.md).

- values: the fixed list of app values and the builder (car + business + region -> finished text)
- words: German amount in words
- conditions: which documents match a car (other side, where the car goes, tax)
- pdf_forms: read, check, fill and flatten fillable PDF forms
- code_kind: the first dealer's existing generators, plugged in as documents of kind "code"
- service: picks documents for a car, makes PDFs (copies joined), saved copies, ZIP
- setup: fills in the first dealer's documents and buttons as data
"""
