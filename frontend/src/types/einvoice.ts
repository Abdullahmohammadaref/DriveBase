/** E-invoices (27 Nov 2026). Money comes from the server as decimal strings. */

export interface EInvoice {
    number: string
    kind: "invoice" | "cancellation"
    issue_date: string
    created_at: string
    created_by: string | null
    buyer_name: string
    tax_category: "S" | "E" | string
    vat_rate: string | null
    net_amount: string
    vat_amount: string
    gross_amount: string
    cancels_number: string | null
    cancelled_by_number: string | null
    reason: string
}

export interface EInvoiceAmounts {
    tax_category: "S" | "E" | string
    vat_rate: string
    net_amount: string
    vat_amount: string
    gross_amount: string
}

export interface EInvoiceStatus {
    e_invoices: EInvoice[]
    /** problem codes, translated on screen with eInvoice.problems.<code> */
    problems: string[]
    can_issue: boolean
    buyer_name: string | null
    amounts: EInvoiceAmounts | null
    /** what changed on the car after its open e-invoice was issued: "amounts", "buyer" */
    changed_since_issue: string[]
}
