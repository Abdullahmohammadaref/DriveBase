/**
 * Bank files (plan: .agents/artifacts/bank-file-import/BANK_FILE_IMPORT_PLAN.md).
 * Mirrors backend/manager/bank_import_api.py.
 */

/** "camt", "mt940", "starmoney_csv" (the built-in CSV format), "unknown_csv" or "csv:<id>" (a saved format) */
export type BankFileFormatKey = string

export type CsvSeparator = ";" | "," | "\t" | "|"
export type CsvEncoding = "auto" | "utf-8" | "cp1252"
export type CsvDateFormat = "dd.mm.yyyy" | "dd.mm.yy" | "yyyy-mm-dd" | "dd/mm/yyyy" | "mm/dd/yyyy"
export type CsvDecimalMark = "," | "."
export type CsvAmountMode = "signed" | "in_out" | "sign_column"

/** Column numbers (0 = first column) of each role; null = not in the file */
export interface CsvColumns {
    booking_date: number | null
    value_date: number | null
    amount: number | null
    money_in: number | null
    money_out: number | null
    sign: number | null
    name: number | null
    purpose: number[]
    bank_reference: number | null
    own_account: number | null
    currency: number | null
}

export interface CsvSettings {
    encoding: CsvEncoding
    separator: CsvSeparator
    header_row: number
    date_format: CsvDateFormat
    decimal_mark: CsvDecimalMark
    amount_mode: CsvAmountMode
    /** sign_column mode: the values that mean money out (e.g. "S", "D") */
    sign_out_values: string[]
    columns: CsvColumns
}

export interface CsvGuess {
    settings: CsvSettings
    headers: string[]
    raw_rows: string[][]
    /** Only "1.234"-like amounts: which decimal mark? */
    question: { kind: string; example: string } | null
}

export interface BankFilePreviewRow {
    booking_date: string
    /** Decimal sent as text, e.g. "-49.99" */
    amount: string
    currency: string
    name: string
    purpose: string
    bank_reference: string
}

export type BankAccountMatchedBy = "file_account" | "file_name_account" | "name_word" | "format" | "ambiguous" | ""

export interface BankFileInspectResult {
    file_name: string
    sha256: string
    format_key: BankFileFormatKey
    format_id: number | null
    format_name: string | null
    row_count: number
    first_date: string | null
    last_date: string | null
    own_accounts: string[]
    payment_method_id: number | null
    payment_method_name: string | null
    matched_by: BankAccountMatchedBy
    already_imported: boolean
    last_imported_at: string | null
    new_count: number
    known_count: number
    preview: BankFilePreviewRow[]
    problems: string[]
    problem_count: number
    guess: CsvGuess | null
}

export interface BankFileImportResult {
    success: boolean
    message: string
    created_count: number
    updated_count: number
    skipped_count: number
    error_count: number
    format_key: BankFileFormatKey
    payment_method_id: number | null
    payment_method_name: string | null
}

export interface CsvSettingsPreview {
    headers: string[]
    raw_rows: string[][]
    rows: BankFilePreviewRow[]
    row_count: number
    problems: string[]
    problem_count: number
    own_accounts: string[]
}

export interface BankFileFormat {
    id: number
    name: string
    headers: string[]
    settings: CsvSettings
    payment_method_id: number | null
    payment_method_name: string | null
    created_at: string
}

export interface BankFileLastImport {
    file_name: string
    format_key: BankFileFormatKey
    format_name: string | null
    source: "upload" | "folder"
    imported_at: string
    created_count: number
    updated_count: number
    skipped_count: number
    error_count: number
}

/** How the bank files of one bank account (payment method) are recognised (phase 4) */
export interface BankAccountRule {
    payment_method_id: number
    payment_method_name: string
    payment_method_active: boolean
    account_ids: string[]
    name_words: string[]
    /** Desktop bank files folder: new files of this account are imported automatically */
    is_active: boolean
    last_import: BankFileLastImport | null
}

export interface BankAccountRuleInput {
    account_ids: string[]
    name_words: string[]
    is_active: boolean
}

export interface SkippedBankFile {
    sha256: string
    file_name: string
    payment_method_id: number | null
}
