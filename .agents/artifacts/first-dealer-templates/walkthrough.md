# Walkthrough: Zero-Code Document Templates and SaaS Onboarding

**Branch:** `first-dealer-templates` (branched from `hardening`)
**Date:** 2026-11-30

## What Changed

1. **Shared Brand-Kit Invoice Engine (`brand_kit_invoice`):**
   - Added `DocumentBrandKit` (per-business accent color, custom footer text, physical stationery toggle, image/PDF letterhead with Pillow PNG/JPEG re-encoding and PDF script stripping) and `legal_attestation_accepted_at` / `legal_attestation_by` on `DocumentTemplate` (`backend/manager/models.py`, migration `0091_document_brand_kit_and_attestation`).
   - Added `backend/manager/documents/brand_kit_invoice.py` generating DIN-5008 flowable multi-page invoices matching `einvoice.amounts_for` Decimal totals, handling Germany / EU / Outside-EU statutory tax notices (`§ 25a UStG`, `§ 6a UStG`, `§ 6 UStG`, regular VAT), suppressing visual chrome for pre-printed stationery on regular print while remaining complete and PDF/A-3 self-contained (`embedded_helvetica()`) when `for_einvoice=True`.
   - Made `pdfa._font_lock` a re-entrant `threading.RLock()` with thread-local nesting guard so strict PDF/A-3 wrapping never deadlocks inside `einvoice._invoice_pdf_strict`.

2. **PDF Form Extensions, Prompt-at-Print & Word Hardening:**
   - Added `fixed.template` (`{{key}}`, `{{key:format}}`, `{{key|fallback}}`), `bool` `case_texts` (`true`/`false`), `prompt.text` / `prompt.date` / `prompt.bool` runtime inputs (`?prompts=` on PDF/ZIP/preview endpoints + `SavedDocument` fingerprint tracking), `en_long` dates, `dashed_lower` / `dashed_capitalized` money words, and additional dealer/sale fields in `backend/manager/documents/values.py`.
   - Registered `Arial-Black` and parsed `/DA` RGB/grayscale colors in `backend/manager/documents/pdf_forms.py`.
   - Hardened `.docx` uploads in `backend/manager/documents/word_files.py` (`MAX_ZIP_ENTRIES = 200`, `MAX_UNCOMPRESSED_BYTES = 25 MB`, rejection of external `.rels` relationships and `word/embeddings/`), plus `threading.Semaphore(1)` around LibreOffice conversion.

3. **SaaS Onboarding & Legal Ownership Attestation:**
   - Added `seed_saas_starter_documents(business, user)` in `backend/manager/documents/setup.py`, wired into manager activation (`action == 'admin_activate'` in `backend/manager/auth_api.py`). Seeds `DocumentBrandKit`, starter German `DocumentField`s, an active `Rechnung` (`brand_kit_invoice`), button `"Rechnung"`, and a draft non-contractual `"Testvorlage (Nicht für Verkauf)"` `pdf_form` test sheet.
   - Enforced mandatory legal-ownership attestation (`accepted_legal_attestation: true`) before activating custom `pdf_form` / `docx` templates in both API and UI.

4. **Frontend UI & Translations:**
   - Added `BrandKitCard.tsx` under Business Settings (`useDocumentSetup.ts`, `DocumentBrandKit` endpoints), updated `DocumentSetupCard.tsx`, `DocumentEditorDialog.tsx`, `DocumentFieldsCard.tsx`, `ContractModal.tsx` (dynamic Prompt-at-Print inputs), and updated `de`, `en`, `tr`, `ar` locale files.

5. **Haselhorst Private Migration (Local DB & Gitignored Scratch Bundle):**
   - Generated pixel-exact blank AcroForm templates locally in `.agents/scratch/first_dealer_templates/` (strictly gitignored).
   - Verified with `manage.py compare_replacement_documents --business "Haselhorst Automobile GmbH" --cars 20 --dpi 150`:
     - `Kaufvertrag (Ankauf)`: `0.0 %` dot difference across all 20 cars.
     - `Kaufvertrag Verkauf (Tabelle)`: `0.1 %` across all 20 cars (including both margin and 19% VAT vehicles).
     - `Identitätsprüfung`: `0.0 %` on both pages across all 20 cars.
     - `Verbindliche Bestellung`: `1.1 %` to `1.2 %` across all 20 cars.
     - `Kaufvertrag (Verkauf)`: `0.9 %` to `1.2 %` across all 20 cars.
     - `Rechnung` (`brand_kit_invoice`): `PDF/A-3 fonts OK` across all 20 cars x 3 regions (`germany`, `eu`, `outside_eu`), and `pdfa.check == []` on full e-invoice output.
   - Switched all 6 replacements active (`0` active `code` templates remaining for `business_id=1`, keeping inactive `code` templates for 1-click rollback) and exported standalone bundle to `.agents/scratch/first_dealer_templates/export/`.

## Verification

- `python backend/manage.py check`: `System check identified no issues (0 silenced).`
- `python backend/manage.py makemigrations --check --dry-run`: `No changes detected`
- `python backend/manage.py test manager.tests --verbosity=1`: `Ran 299 tests in 252.597s` -> `OK`
- `frontend`: `npm run lint` & `npm run build` (`tsc -b && vite build`) exited `0`.
