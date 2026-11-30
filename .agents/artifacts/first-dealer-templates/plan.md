# SaaS Dealer Documents & First Dealer Migration (`first-dealer-templates`)

Mirrored from conversation plan `ccb9138b-8fff-4656-a404-3c0c4d2078a8/implementation_plan.md` on 2026-11-29.

- **Shared Brand-Kit Invoice Engine (`kind='brand_kit_invoice'`):** Replaces hardcoded invoice Python (`receipt`) with one shared flowable ReportLab + PDF/A-3 + ZUGFeRD renderer customized via `DocumentBrandKit`.
- **First Dealer Contracts (`pdf_form`, strictly `business_id=1`):** Migrates Haselhorst's 5 non-invoice vehicle documents onto fillable `pdf_form` templates verified via `compare_replacement_documents`.
- **SaaS Onboarding & Extensibility:** `admin_activate` seeds an active Brand-Kit Invoice + non-legal Test Sheet (`TESTVORLAGE - NICHT FÜR DEN VERKAUF`), `pdf_form` & hardened `docx` remain open for self-serve custom docs with activation legal attestation, plus Prompt-at-Print custom fields (`prompt.*`).
