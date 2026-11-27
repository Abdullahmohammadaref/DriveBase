/**
 * Accounting exports and cash book overview (27 Nov 2026).
 * Money comes from the server as decimal strings.
 */

export type ExportFormat = "pdf" | "csv"

export interface Period {
    date_from: string // YYYY-MM-DD
    date_to: string
}

export interface CashRow {
    internal_id: number | null
    text: string
    category: string
    amount: string
    balance: string
    needs_review: boolean
}

export interface CashDay {
    date: string
    cash_in: string
    cash_out: string
    end_balance: string
    rows: CashRow[]
}

export interface CashBook {
    date_from: string
    date_to: string
    cash_payment_method: { id: number; name: string } | null
    /** true when the cash payment method was picked by its name, not saved by the user */
    cash_payment_method_guessed: boolean
    opening_balance: string | null
    opening_date: string | null
    opening_missing: boolean
    start_balance: string
    total_in: string
    total_out: string
    end_balance: string
    negative_days: number
    days: CashDay[]
}

export interface CashBookSettingsPayload {
    cash_payment_method_id: number | null
    opening_balance: string | null
    opening_date: string | null
}
