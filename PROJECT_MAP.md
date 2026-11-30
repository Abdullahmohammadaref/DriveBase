# 🗺️ DriveBase — Project Map

> **Last updated:** 2026-11-25 (data model, PDF and deployment entries only)
> This file maps every module and file in the codebase. Read this before making changes.
> For data model details, see [`models.py`](./backend/manager/models.py).
> For project overview, see [`README.md`](./README.md).

---

## Repository Root

```
drivebase/
├── GEMINI.md                # Master root agent beacon, stack overview, and AI resource map
├── AGENTS.md                # Root agent guidelines pointing to GEMINI.md + GitNexus
├── .agentrules              # AI agent behavioral rules (MANDATORY reading)
├── .agents/skills/          # 65+ AI skill packs for guided development
├── .agents/scratch/         # Isolated workspace for temporary agent scripts
├── README.md                # Project overview, setup, API docs
├── schema.prisma            # Partial Prisma reference (local, gitignored)
├── PROJECT_MAP.md           # ← You are here
├── docs-plan_tax_liability_breakeven_cleanup.md # Tax Liability, Dynamic Break-Even, Holding Cost Cleanup docs
├── docs-fixes-and-new-field.md  # Documentation for Key Number management and Choices stability fixes
├── docs-ui-changes.md       # Documentation for UI stability, choices management hierarchy, and dashboard refinements
├── docs-ui-tweaks.md        # Documentation for legacy UI improvements
├── docs-ui-tweak-fix-2.md   # COGS + Total Profit formula fix (netExpensesEarnings replaces totalTxnCost)
├── docs-edit_vehicle_cogs_profit_fix.md # Edit vehicle COGS sign fix + Gross/Net/Total Profit formula restructuring
├── docs-deployment.md       # Documentation for deployment infrastructure
├── .gitignore
├── Dockerfile               # Production Django container (Python 3.12-slim + Gunicorn)
├── docker-compose.yml       # Django + Nginx orchestration
├── nginx/nginx.conf         # Reverse proxy, SSL, HSTS, login rate limit, /admin closed, static/media, SPA fallback
├── nginx/admin-allow/       # Server-only allow files for /admin (README.md explains)
├── .github/workflows/deploy.yml  # CI/CD — auto-deploy to production on push to master
├── scripts/backup.sh        # Daily + pre-deploy SQLite/media backup: 30 days, monthly copies kept, optional rclone copy
├── backend/                 # Django backend (Python)
└── frontend/                # React SPA (TypeScript)
```

---

## Backend — Django 5.2 + Django Ninja

### Django Project Config (`backend/drivebase/`)

| File | Purpose |
|---|---|
| `settings.py` | Main Django configuration (DB, auth, CORS, i18n, CSRF, middleware, static files) |
| `urls.py` | Root URL routing — mounts Django Ninja API at `/api/`, Rosetta at `/rosetta/`; `/login` (name `user-login`) only redirects to the React login page (the old Django pages were removed 27 Nov 2026) |
| `wsgi.py` | WSGI entry point for production deployment |
| `asgi.py` | ASGI entry point (unused in current deployment) |

### Main App (`backend/manager/`)

This is the **only Django app**. All models, APIs, and views live here.

#### Data Layer

| File | Purpose | Key Contents |
|---|---|---|
| `models.py` | **ALL data models** (1,870+ lines) | `Business`, `Branch`, `User`, `LegalEntity`, `Vehicle`, `Transaction`, `AuthActionRequest`, `ActivityLog`, `KeyNumber`, `SaleInvoiceCounter` (highest invoice number per business), `CashBookSettings` (cash payment method and opening balance per business), `EInvoice` (issued e-invoices and cancellations; file kept in the database, never changed or deleted), dealer documents: `DocumentTemplate`, `DocumentTemplateFile` (uploaded PDF forms with history, in the database), `DocumentField`, `DocumentButton` + `DocumentButtonItem`, `SavedDocument` (first printed copy), `DocumentCountryRegion` (country → Germany/EU/outside EU), bank files: `BankAccountRule` (account numbers / file-name words / folder switch per payment method), `BankFileFormat` (CSV formats taught once, by header-row fingerprint), `BankFileImport` (import history, SHA-256 "already handled") + 11 dynamic choice models (`PaymentMethod`, `VehicleType`, `BodyType`, `Make`, `VehicleModel`, `Color`, `FuelType`, `DamageType`, `DoorsChoice`, `TaxPercentage`, `Category`, `Subcategory`, `Currency`) |
| `migrations/` | Django migration files | Auto-generated — never edit applied migrations |

#### API Layer (Django Ninja)

| File | Purpose | Endpoints |
|---|---|---|
| `api.py` | Core API — legal entities, dynamic choices, PDF generation | `/api/legal-entities/`, `/api/choices/`, `/api/pdf/` |
| `auth_api.py` | Authentication — login, logout, password reset, email verification | `/api/auth/login/`, `/api/auth/poll-status/`, `/api/auth/approve/` |
| `vehicle_api.py` | Vehicle CRUD operations | `/api/vehicles/` |
| `transaction_api.py` | Transaction CRUD + financial summaries; `import/csv/` is a thin wrapper over `bank_import.service.import_file` (kept for older desktop builds) | `/api/transactions/` |
| `bank_import_api.py` | Bank files: inspect, import, saved CSV formats (+ live preview), bank account rules, "handled" / "skip" for the desktop folder. Logic in `bank_import/`: `rows.py` (BankRow/BankFile), `camt.py` (camt.052/053, ZIP, safe XML), `mt940.py`, `csv_formats.py` (StarMoney CSV, reading by settings), `csv_guess.py` (guessing rules), `detect.py` (format + bank account), `keys.py` (duplicate keys, counting, two-pass matching), `service.py`, `accounts.py` (rules, handled, skip) | `/api/bank-files/` |
| `settings_api.py` | Business settings, user management, branch management | `/api/settings/` |
| `activity_logs_api.py` | Activity log retrieval (read-only) | `/api/activity-logs/` |
| `dashboard_api.py` | Aggregated dashboard KPIs, monthly trends, financial breakdown | `/api/dashboard/` |
| `einvoice_api.py` | E-invoices for German company buyers: status, draft preview, issue, download, cancel; logic in `einvoice.py` (ZUGFeRD XML via drafthorse, stored in `EInvoice`); the PDF is the business's document marked "is the invoice" | `/api/vehicles/{id}/e-invoices` |
| `documents_api.py` | Dealer documents: documents that match a car, one PDF (saved original or new layout), ZIP, Prompt-at-Print values (`?prompts=`), Brand-Kit styling & letterhead upload/download/delete; setup of documents, uploaded PDF/Word forms, legal attestation on activation, fields, buttons, preview, check. Logic in `documents/` | `/api/vehicles/{id}/documents`, `/api/document-templates`, `/api/document-fields`, `/api/document-buttons`, `/api/document-brand-kit` |
| `accounting_api.py` | Exports for the tax adviser (VAT overview, sales list, stock list as PDF/CSV) and cash book overview; lists built in `accounting_reports.py` | `/api/accounting/` |
| `permissions.py` | Who may see what: managers everything; employees need "transactions access" / "people & companies access" / "accounting access" (accounting pages, cash book, issuing/cancelling e-invoices) | (used by the API files) |
| `rate_limit.py` | Login, password reset and registration attempt limits (cache "ratelimit") | (used by `auth_api.py`) |

#### Schema / Validation Layer

| File | Purpose |
|---|---|
| `schemas.py` | Pydantic schemas for vehicles, legal entities, choices, users, business settings |
| `transaction_schemas.py` | Pydantic schemas for transactions (request + response) |

#### PDF Generation

| File | Purpose |
|---|---|
| `pdf_generators/vehicle_pdfs.py` | Vehicle PDF generators (private, gitignored); the first dealer's six documents, used as documents of kind "code" |
| `pdf_generators/transaction_pdfs.py` | Transaction PDF generators (private, gitignored) |
| `pdfa.py` | Strict PDF/A-3 for e-invoices: Helvetica drawn with the built-in Liberation Sans (same letter widths) and an sRGB colour profile |
| `pdf_helpers.py` | Compatibility helpers that adapt model fields for the PDF generators |
| `documents/` | Dealer documents: `values.py` (app values, `fixed.template`, `bool` case texts, `prompt.*` runtime inputs, Decimal), `brand_kit_invoice.py` (shared ReportLab Platypus DIN-5008 flowable `brand_kit_invoice` engine + clean letterhead sanitization), `words.py` (German amount in words), `conditions.py`, `pdf_forms.py` (read/check/fill/flatten PDF forms with Arial-Black & `/DA` colors), `code_kind.py` (legacy rollback fallback), `service.py` (matching, PDFs, saved copies, ZIP, Prompt-at-Print, attestation), `samples.py` (preview car), `setup.py` (`setup_code_documents` + `seed_saas_starter_documents` on manager activation) |
| `management/commands/setup_code_documents.py` | Fills in the first dealer's documents and buttons as data |
| `documents/word_files.py`, `documents/regions.py` | Phase 4: hardened Word templates (ZIP entry/size limits, rejects external `.rels` & embeddings, `{{placeholders}}`, `{{wenn}}` paragraphs, LibreOffice to PDF) and buyer region rules (`DocumentCountryRegion`) |
| `management/commands/compare_replacement_documents.py` | Side-by-side pictures of a built-in document and the document meant to replace it, plus multi-region & PDF/A checks for `brand_kit_invoice` (local only) |
| frontend `components/settings/BankFilesSettingsCard.tsx` | Settings → Bank files: one line per bank account rule, saved CSV formats; in the desktop app also the folder, automatic import and the accounts found in the folder that are not set up yet (replaces `StarMoneySyncSettingsCard`) |
| frontend `components/settings/documents/` | Brand-Kit card (`BrandKitCard.tsx`), Documents, Buttons, and Fields cards in business settings (managers): Brand-Kit styling & letterhead, upload, link boxes, legal-ownership attestation, preview, activate, Prompt-at-Print fields; `components/vehicles/ContractModal.tsx` renders the "Generate Documents" window with dynamic Prompt inputs |
| `management/commands/check_code_documents.py` | Side-by-side check: old vs new PDFs, every page compared as a picture (local only) |

#### Authentication

| File | Purpose |
|---|---|
| `rate_limit.py` | Attempt limits for login, password reset and registration |
| `secret_box.py` | Encryption of secrets stored in the database (mobile.de password), key `FIELD_ENCRYPTION_KEY` |

#### Admin

| File | Purpose |
|---|---|
| `admin.py` | Django admin registration for all models |

#### Tests

| File | Purpose | Coverage |
|---|---|---|
| `tests/__init__.py` | Test package init | — |
| `tests/test_setup.py` | Shared test fixtures & base class | Creates 2 businesses, 2 managers, 2 employees with full test data |
| `tests/test_api.py` | API endpoint tests | CRUD operations, response codes, data validation |
| `tests/test_models.py` | Model logic tests | Auto-ID generation, computed properties, financial calculations |
| `tests/test_security.py` | Security & RBAC tests | Multi-tenant isolation, permission checks, CSRF enforcement |
| `tests/test_bank_import.py` | Bank files | StarMoney CSV unchanged, counting identical rows, loose matching, CAMT/MT940/ZIP, detection, CSV guessing, saved formats, rules, handled/skip, tenant isolation, 403 |

### Supporting Files

| File/Dir | Purpose |
|---|---|
| `manage.py` | Django management CLI |
| `requirements.txt` | Python dependencies |
| `.env` | Environment variables (SECRET_KEY, SMTP credentials) — **never commit** |
| `db.sqlite3` | SQLite database (development) — **never commit** |
| `locale/` | Backend translation files (.po/.mo) for German, English, Turkish, Arabic |
| `media/` | Uploaded files (business logos, vehicle images) |
| `templates/` | Django HTML templates (email templates, legacy pages) |
| `static/` | Global static assets (e.g., `fonts/ariblk.ttf`) |

---

## Frontend — React 19 + TypeScript + Vite 7

### Build & Config

| File | Purpose |
|---|---|
| `package.json` | Dependencies and scripts (`dev`, `build`, `lint`) |
| `vite.config.ts` | Vite configuration (proxy to Django backend, path aliases) |
| `tsconfig.json` | TypeScript root config |
| `tsconfig.app.json` | App-specific TypeScript config (strict mode) |
| `eslint.config.js` | ESLint rules |
| `components.json` | shadcn/ui component configuration |
| `index.html` | HTML entry point |
| `src-tauri/` | Desktop app (Tauri, Rust): `src/lib.rs` holds the commands, e.g. the bank files folder (`scan_bank_files_dir`, `read_bank_file`, `save/load_bank_files_config`, `load_old_starmoney_sync_config`) |

### Source (`frontend/src/`)

#### Entry Points

| File | Purpose |
|---|---|
| `main.tsx` | App bootstrap — renders `<App />` into DOM |
| `App.tsx` | Root component — routing, auth provider, locale setup, i18n |
| `index.css` | Global styles, design tokens, TailwindCSS directives |
| `App.css` | App-level component styles |

#### Pages (`src/pages/`)

| File | Route | Purpose |
|---|---|---|
| `DashboardPage.tsx` | `/:slug/:locale/` | Business dashboard overview |
| `VehiclesPage.tsx` | `/:slug/:locale/vehicles` | Vehicle inventory list (table + card views) |
| `VehicleFormPage.tsx` | `/:slug/:locale/vehicles/new` | Create/edit vehicle form |
| `TransactionsPage.tsx` | `/:slug/:locale/transactions` | Transaction list with filters |
| `AddTransactionPage.tsx` | `/:slug/:locale/transactions/new` | New transaction form |
| `EditTransactionPage.tsx` | `/:slug/:locale/transactions/:id` | Edit transaction |
| `LegalEntitiesPage.tsx` | `/:slug/:locale/legal-entities` | Buyer/seller directory |
| `UserManagementPage.tsx` | `/:slug/:locale/users` | User CRUD (manager only) |
| `BusinessSettingsPage.tsx` | `/:slug/:locale/settings` | Business profile, bank, etc. |
| `ChoicesManagementPage.tsx` | `/:slug/:locale/choices` | Dynamic choice CRUD |
| `ActivityLogsPage.tsx` | `/:slug/:locale/activity-logs` | Audit trail viewer |
| `AccountingPage.tsx` | `/:slug/:locale/accounting` | Exports for the tax adviser and cash book overview |

##### Auth Pages (`src/pages/auth/`)

| File | Purpose |
|---|---|
| `LoginPage.tsx` | Login entry — role selection (manager vs employee) |
| `ManagerLoginPage.tsx` | Manager email + password login (triggers magic link) |
| `EmployeeLoginPage.tsx` | Employee username login (triggers manager approval) |
| `CheckEmailPage.tsx` | "Check your email" interstitial with polling |
| `ApprovalPages.tsx` | Manager-side approval/rejection of employee logins |
| `RecoveryPages.tsx` | Password reset + email change flows |

#### Components (`src/components/`)

##### UI Primitives (`src/components/ui/`) — shadcn/ui + Radix

| Component | File |
|---|---|
| AlertDialog | `alert-dialog.tsx` |
| Avatar | `avatar.tsx` |
| Badge | `badge.tsx` |
| Button | `button.tsx` |
| Calendar | `calendar.tsx` |
| Card | `card.tsx` |
| Dialog | `dialog.tsx` |
| DropdownMenu | `dropdown-menu.tsx` |
| DynamicSelect | `dynamic-select.tsx` |
| FilterSelect | `filter-select.tsx` |
| Form | `form.tsx` |
| Input | `input.tsx` |
| Label | `label.tsx` |
| Popover | `popover.tsx` |
| ScrollArea | `scroll-area.tsx` |
| SearchableSelect | `searchable-select.tsx` |
| Select | `select.tsx` |
| Separator | `separator.tsx` |
| Sheet | `sheet.tsx` |
| Skeleton | `skeleton.tsx` |
| Table | `table.tsx` |
| Textarea | `textarea.tsx` |
| Tooltip | `tooltip.tsx` |

##### Layout (`src/components/layout/`)

| File | Purpose |
|---|---|
| `AppLayout.tsx` | Main app shell — sidebar + header + content area |
| `Header.tsx` | Top navigation bar with user menu, notifications |
| `Sidebar.tsx` | Collapsible sidebar navigation |
| `LanguageSwitcher.tsx` | Locale selector (DE/EN/TR/AR) |
| `NotificationsDropdown.tsx` | Notification bell dropdown |
| `ProtectedRoute.tsx` | Auth guard — redirects to login if unauthenticated |

##### Auth (`src/components/auth/`)

| File | Purpose |
|---|---|
| `AuthLayout.tsx` | Centered card layout for auth pages |

##### Vehicles (`src/components/vehicles/`)

| File | Purpose |
|---|---|
| `VehicleForm.tsx` | Full vehicle create/edit form (65 KB — largest component) |
| `VehicleTable.tsx` | Vehicle list table with sorting/filtering |
| `VehicleCard.tsx` | Vehicle card view (grid layout) |
| `VehicleFilters.tsx` | Status, make, body type, and date range filters |
| `ContractModal.tsx` | PDF contract generation dialog |
| `FinancialSummary.tsx` | Vehicle-level financial summary card |
| `FinancialMetricsStrip.tsx` | Compact inline financial KPI grid (COGS, margin, ROI, etc.) |
| `VehicleExpensesEarningsCard.tsx` | Inline expense/earning entry card with add dialog and pill list |
| `VehicleImageUpload.tsx` | Vehicle photo upload with drag-and-drop support |
| `StatusBanner.tsx` | Vehicle lifecycle status banner |

##### Transactions (`src/components/transactions/`)

| File | Purpose |
|---|---|
| `TransactionForm.tsx` | Transaction create/edit form (43 KB) |
| `TransactionTable.tsx` | Transaction list table |
| `TransactionFilters.tsx` | Category, date, status filters |
| `FinancialSummaryTable.tsx` | Gross/net/tax breakdown table |
| `ImportTransactionsModal.tsx` | Bank file upload: inspect → format and bank account pre-selected → import; a new CSV format opens the teach screen |
| `BankFormatDialog.tsx` | Teach screen for a new CSV format: column roles pre-filled from the guess, live preview, save |
| `RelatedTransactionsTable.tsx` | Vehicle-linked transactions inline table |
| `index.ts` | Barrel export |

##### Legal Entities (`src/components/legal-entities/`)

| File | Purpose |
|---|---|
| `EntityForm.tsx` | Legal entity create/edit form |

##### Shared Components (root of `src/components/`)

| File | Purpose |
|---|---|
| `AutoSaveIndicator.tsx` | Shows auto-save status (saving/saved/error) |
| `RecordNavigation.tsx` | Prev/next navigation between records |
| `ScrollToTop.tsx` | Scroll-to-top button |
| `StickyFooter.tsx` | Fixed footer bar for form pages |
| `SplitViewArrows.tsx` | Component to adjust split view proportions dynamically |
| `PerPageInput.tsx` | Table row limit selector component |
| `PageInput.tsx` | Direct page jump input component |

#### Hooks (`src/hooks/`)

| File | Purpose | Key Functions |
|---|---|---|
| `useVehicles.ts` | Vehicle API hooks | `useVehicleList`, `useVehicle`, `useCreateVehicle`, `useUpdateVehicle` |
| `useTransactions.ts` | Transaction API hooks | `useTransactions`, `useCreateTransaction`, `useUpdateTransaction` |
| `useLegalEntities.ts` | Legal entity API hooks | `useLegalEntities`, `useCreateEntity`, `useUpdateEntity` |
| `useActivityLogs.ts` | Activity log hooks | `useActivityLogs` |
| `useAutoSave.ts` | Auto-save debounced form persistence | `useAutoSave` |
| `useAuthPolling.ts` | Polls `AuthActionRequest` status during login | `useAuthPolling` |
| `useDashboard.ts` | Dashboard API hook | `useDashboard` |
| `useAccounting.ts` | Cash book hooks and export download | `useCashBook`, `useUpdateCashBookSettings`, `openAccountingExport` |
| `useBankFiles.ts` | Bank files API (inspect, import, formats, rules, handled, skip) and error texts by code | `useInspectBankFile`, `useImportBankFile`, `useBankAccountRules`, `useBankFormats`, `bankFileErrorText` |
| `useBankFileSync.ts` | Desktop bank files folder: scan every 3 s, import new files of switched-on accounts, first activation, unknown accounts, one-time move of the old StarMoney settings (was `useStarMoneySync`) | `useBankFileSync` |

#### Lib / Utilities (`src/lib/`)

| File | Purpose |
|---|---|
| `api.ts` | Axios instance — base URL, CSRF token injection, cookie handling |
| `auth.tsx` | `AuthProvider` context — login, logout, session check |
| `i18n.ts` | i18next configuration — locale detection, namespace setup |
| `utils.ts` | General utilities — `cn()` classname merger, date formatters |
| `paginationPrefs.ts` | Shared utilities to persist and retrieve user pagination settings using cookies |
| `vehicleFinancials.ts` | Financial calculation utilities (COGS, margin, ROI, break-even, netExpensesEarnings, taxLiability) |
| `validations.ts` | Zod validation schemas for forms |
| `bankFileMatching.ts` | Desktop bank files folder: local checks on file name + first 4 KB (kind, account, matching rule), account number matching, SHA-256 |
| `desktop/platform.ts` | Tauri wrappers (`isTauri`, server URL, bank files folder commands, local database and media) |

#### Types (`src/types/`)

| File | Purpose |
|---|---|
| `vehicle.ts` | `Vehicle`, `VehicleFilters`, `VehicleFormData` interfaces |
| `transaction.ts` | `Transaction`, `TransactionFilters`, `TransactionFormData` interfaces |
| `dashboard.ts` | `DashboardData`, `MonthlyDataPoint`, `TopVehicle` interfaces |
| `accounting.ts` | `CashBook`, `CashDay`, `Period`, `ExportFormat` |
| `bankFiles.ts` | `BankFileInspectResult`, `CsvSettings`, `CsvGuess`, `BankFileFormat`, `BankAccountRule`, … |

#### Locales (`src/locales/`)

| File | Language | Direction |
|---|---|---|
| `de.json` | German (default) | LTR |
| `en.json` | English | LTR |
| `tr.json` | Turkish | LTR |
| `ar.json` | Arabic | RTL |

---

## Deployment Infrastructure

### Docker

| File | Purpose |
|---|---|
| `Dockerfile` | Python 3.12-slim container — installs system deps (Pillow, ReportLab), pip deps, copies backend, runs Gunicorn on port 8000 |
| `docker-compose.yml` | Orchestrates `django` (Gunicorn) + `nginx` (reverse proxy) services with volume mounts for DB, media, locale, SSL certs |

### Nginx

| File | Purpose |
|---|---|
| `nginx/nginx.conf` | HTTP→HTTPS redirect, Let's Encrypt ACME, HSTS, proxies `/api/` to Django (login endpoints rate-limited), `/admin/` and `/rosetta/` only for addresses in `nginx/admin-allow/*.conf`, serves `/media/` and `/static/` directly, React SPA fallback for `/*` |

### Production Settings

| File | Purpose |
|---|---|
| `backend/drivebase/settings_prod.py` | Imports from `settings.py`, overrides: `DEBUG=False`, enforces `SECRET_KEY` from env, adds WhiteNoise middleware, secure cookies, env-based CORS/CSRF |
| `backend/.env.production.template` | Template showing required env vars — committed to git, real `.env.production` is gitignored |

### CI/CD

| File | Purpose |
|---|---|
| `.github/workflows/deploy.yml` | GitHub Actions — on push to `master`: build React, copy it to the server, pull both repos, rebuild the Docker image if dependencies changed, migrate, restart, collectstatic |

### Backup

| File | Purpose |
|---|---|
| `scripts/backup.sh` | Daily cron (installed by the deploy) and pre-deploy copy before migrations — checked SQLite copy + media tarball; daily DB 30 days, media 7 days, first copy of each month kept (DB for good), optional off-server copy via rclone (`/home/ubuntu/drivebase-backup.env`) |

---

## Data Model Summary

> Full schema is in [`models.py`](./backend/manager/models.py). Here is a partial entity overview:

### Core Entities

| Entity | Table | Description |
|---|---|---|
| `Business` | `manager_business` | Multi-tenant root — ALL data scoped here |
| `Branch` | `manager_branch` | Physical locations within a business |
| `User` | `manager_user` | Custom AbstractUser with `is_manager`, permissions |
| `LegalEntity` | `manager_legalentity` | Buyers/sellers — individuals or companies |
| `Vehicle` | `manager_vehicle` | Vehicle inventory with full lifecycle |
| `Transaction` | `manager_transaction` | Financial records linked to vehicles |
| `VehicleExpenseEarning` | `manager_vehicleexpenseearning` | Lightweight vehicle-scoped expense/earning entries |

### Auth & Audit

| Entity | Table | Description |
|---|---|---|
| `AuthActionRequest` | `manager_authactionrequest` | Cross-device auth flows (magic link, approval polling) |
| `ActivityLog` | `manager_activitylog` | User activity audit trail |

### Dynamic Choice Models (13)

All follow the pattern: `{ id, name, business_id, is_active }` with `@@unique([name, businessId])`.

| Entity | Table | Extra Fields |
|---|---|---|
| `PaymentMethod` | `manager_paymentmethod` | — |
| `VehicleType` | `manager_vehicletype` | — |
| `BodyType` | `manager_bodytype` | — |
| `Make` | `manager_manufacturer` | Legacy table name |
| `VehicleModel` | `manager_manufacturermodel` | `makeId` (FK → Make, column: `manufacturer_id`) |
| `Color` | `manager_color` | — |
| `FuelType` | `manager_fueltype` | — |
| `DamageType` | `manager_damagetype` | — |
| `DoorsChoice` | `manager_doorschoice` | — |
| `TaxPercentage` | `manager_taxpercentage` | `percentage` (Decimal), `is_no_tax` (Boolean) |
| `Category` | `manager_category` | — |
| `Subcategory` | `manager_subcategory` | `categoryId` (FK → Category) |
| `Currency` | `manager_currency` | `code` (e.g., "EUR") |

---

## Key Architectural Patterns

### Multi-Tenancy
- Every model has a `business` FK (except `AuthActionRequest`)
- All API queries filter by `request.user.business`
- `internal_id` is auto-generated per business, unique within that scope

### Dual Authentication Flow
```
Manager Login:  Credentials → Magic Link email → Click → Session
Employee Login: Username → Approval email to manager → Manager approves → Session
```
Both use `AuthActionRequest` model with polling via `/api/auth/poll-status/`

### Legacy Compatibility (Transaction model)
The `Transaction` model carries **both** legacy CharField choices and FK replacements:
- `method` (CharField) ↔ `payment_method_id` (FK)
- `currency` (CharField) ↔ `currency_fk_id` (FK)
- `category` (CharField) ↔ `category_fk_id` (FK)
- `subcategory` (CharField) ↔ `subcategory_fk_id` (FK)

Legacy fields are used by PDF generation views. FK fields are used by the modern API.

### Financial Calculations
- All money fields use `Decimal` (never `float`)
- Tax: `gross = net × (1 + rate)` / `net = gross / (1 + rate)`
- Vehicle has computed properties: `buy_price_net`, `sale_price_net`, `net_profit`
- COGS = buyNet + netExpensesEarnings (from vehicle expense/earning entries, signed: earnings − expenses)
- Gross COGS = buyGross + netExpensesEarnings
- Gross Profit = (saleGross − buyGross) + netExpensesEarnings
- Net Profit = (saleNet − buyNet) + netExpensesEarnings
- VAT Liability = |saleTaxAmount − buyTaxAmount|
- Total Profit = Net Profit − VAT Liability
- Margin = (Gross Profit ÷ saleNet) × 100
- ROI = (Gross Profit ÷ COGS) × 100
- Transaction has class methods for gross/net/tax aggregations across querysets
